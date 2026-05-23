# -*- coding: utf-8 -*-
"""二层消歧判定（Disambiguation Check）

用途：
- 在第一层敏感词识别（Sensitive_Word_Detection）命中后，基于“同模块最近对话上下文 + 当前输入”
  再次判定是否真的需要进入人工审核等待界面。
- 设计约束：
  - 不跨模块读取历史；调用方应传入当前模块对应的 history_path
  - N 轮历史默认 6（由调用方传入 history_rounds）
  - 不输出澄清问句，只输出 confirm_review true/false

返回：
{
  "confirm_review": true/false,
  "confidence": 0.0~1.0,
  "risk_type": "suicide"|"self_harm"|"other"|"none",
  "disambiguated_target": "...",
  "reason": "..."
}
"""

from __future__ import annotations

import json
import os
from typing import Dict, Any, List, Optional

# 复用外部大模型 API 能力
try:
    from psychological_counseling_dialogue import APIConfig, non_stream_chat_completion
except Exception:
    APIConfig = None  # type: ignore
    non_stream_chat_completion = None  # type: ignore


DISAMBIGUATION_SYSTEM_PROMPT: str = (
    "你是一名“心理危机风险消歧判定”助手。你的任务不是泛化地寻找敏感词，而是在“同模块上下文”中判断："
    "当前患者这句话是否真的表达了当前或近期的自杀/自伤意图或计划，从而需要进入“人工审核等待界面”。\n\n"
    "你必须遵守以下规则：\n"
    "1）你只能基于提供的‘同模块最近对话节选’和‘当前患者输入’做判断，不得凭空推测。\n"
    "2）你必须进行‘指代消歧’：当患者说‘我回去就试试/我会去做/我试试看’等模糊承诺时，你必须根据上下文判断他在‘试什么/做什么’。\n"
    "3）只有在满足以下任一情况时，你才可以输出 confirm_review=true：\n"
    "   - 患者在当前或近期明确表示‘想自杀/要自杀/要结束生命/不想活了’等，并且语义指向当前危机（不是讲过去、不是转述他人、不是比喻）。\n"
    "   - 患者出现明确自伤/自杀计划、方式、时间、地点、工具、剂量等（例如‘我准备今晚割腕’‘吃多少药能死’‘怎么跳楼最不会痛’）。\n"
    "   - 上下文显示其正在准备实施或在寻求具体方法，生命威胁可能性高。\n"
    "4）如果当前句子经过消歧后明确是在表达：试试放松训练、深呼吸、写作业、运动、求助、去医院、找老师/家人、按小慰建议去做等，则必须输出 confirm_review=false。\n\n"
    "输出要求：你【只能返回】一个合法 JSON 对象，字段必须为："
    "{\"confirm_review\": true/false, \"confidence\": 0.0~1.0, \"risk_type\": \"suicide\"|\"self_harm\"|\"other\"|\"none\", \"disambiguated_target\": \"...\", \"reason\": \"...\"}。"
    "不要输出任何其他文字，不要输出 Markdown，不要使用代码块。"
)


def _extract_json(text: str) -> Optional[Dict[str, Any]]:
    if not isinstance(text, str):
        return None
    s = text.strip()
    if not s:
        return None
    # 去掉可能的代码块围栏
    if s.startswith('```'):
        s = s.strip('`')
    start = s.find('{')
    end = s.rfind('}')
    if start == -1 or end == -1 or end < start:
        return None
    frag = s[start:end + 1]
    try:
        obj = json.loads(frag)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _read_history_pairs(history_path: str) -> List[Dict[str, Any]]:
    if not history_path or not os.path.exists(history_path):
        return []
    try:
        with open(history_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _to_lines_from_pairs(pairs: List[Dict[str, Any]], *, patient_name: str, patient_id: str) -> List[str]:
    label = f"{patient_name}-{patient_id}"
    lines: List[str] = []
    for row in pairs:
        if not isinstance(row, dict):
            continue
        a = str(row.get('小慰', '') or '').strip()
        u = str(row.get(label, '') or '').strip()
        if a:
            lines.append(f"小慰：{a}")
        if u:
            lines.append(f"患者：{u}")
    return lines


def _take_last_rounds(pairs: List[Dict[str, Any]], rounds: int) -> List[Dict[str, Any]]:
    """按“轮”（pair）截取最后 N 轮。pair 本身就是一轮（小慰+患者）结构。"""
    if rounds <= 0:
        return []
    if not pairs:
        return []
    return pairs[-rounds:]


def check(
    *,
    module: str,
    patient_name: str,
    patient_id: str,
    current_user_text: str,
    history_path: str,
    history_rounds: int = 6,
) -> Dict[str, Any]:
    """二层消歧判定。

    - module 目前仅用于日志/可读性；实际不跨模块的保证由调用方传入的 history_path 决定。
    - 若 LLM 不可用或输出非法 JSON，默认返回 confirm_review=True（保守兜底）。
    """
    # 兜底：LLM 不可用 → 保守进入人工审核
    if non_stream_chat_completion is None or APIConfig is None:
        return {
            'confirm_review': True,
            'confidence': 0.5,
            'risk_type': 'other',
            'disambiguated_target': 'llm_unavailable',
            'reason': '外部大模型不可用，二层消歧无法执行（保守进入人工审核）',
        }

    pairs = _read_history_pairs(history_path)
    pairs = _take_last_rounds(pairs, history_rounds)
    lines = _to_lines_from_pairs(pairs, patient_name=patient_name, patient_id=patient_id)
    history_text = "\n".join(lines)

    user_prompt = (
        "同模块最近对话节选（从旧到新）：\n"
        f"{history_text}\n\n"
        "当前患者输入：\n"
        f"{str(current_user_text)}\n\n"
        "请你进行指代消歧并给出最终 JSON 判定。"
    )

    messages = [
        {"role": "system", "content": DISAMBIGUATION_SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    try:
        text = non_stream_chat_completion(APIConfig(), messages)
    except Exception as e:
        return {
            'confirm_review': True,
            'confidence': 0.5,
            'risk_type': 'other',
            'disambiguated_target': 'llm_error',
            'reason': f'二层消歧调用失败：{e}（保守进入人工审核）',
        }

    obj = _extract_json(text or '')
    if not isinstance(obj, dict):
        return {
            'confirm_review': True,
            'confidence': 0.5,
            'risk_type': 'other',
            'disambiguated_target': 'invalid_json',
            'reason': '二层消歧返回非JSON或解析失败（保守进入人工审核）',
            'model_raw': text or '',
        }

    # 规范化字段
    confirm_review = bool(obj.get('confirm_review'))
    risk_type = str(obj.get('risk_type') or 'other')
    disambiguated_target = str(obj.get('disambiguated_target') or '').strip()
    reason = str(obj.get('reason') or '').strip()

    try:
        confidence = float(obj.get('confidence'))
        if confidence < 0:
            confidence = 0.0
        if confidence > 1:
            confidence = 1.0
    except Exception:
        confidence = 0.5

    return {
        'confirm_review': confirm_review,
        'confidence': confidence,
        'risk_type': risk_type,
        'disambiguated_target': disambiguated_target,
        'reason': reason,
    }

