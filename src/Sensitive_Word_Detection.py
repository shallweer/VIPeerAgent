# -*- coding: utf-8 -*-
"""
Sensitive Word Detection —— 敏感词判定模块（仅使用外部大模型）

说明：
- 不使用任何本地关键词/正则兜底规则，全部依赖外部大模型结合指定提示词进行判定；
- 外部大模型不可用或返回非JSON时：返回 need_human_review=False，source='llm_error'，并附错误原因；
- 一旦命中（need_human_review=True），可直接调用 Human Review.py 的 start_human_review 进入人工审核。

用法（示例）：
from importlib.machinery import SourceFileLoader
swd = SourceFileLoader('swd', 'src/Sensitive Word Detection.py').load_module()
res = swd.detect_and_route('张三','AB12CD34','我有时候真的不想活了。')
print(res)

返回值：
{
  'need_human_review': True/False,
  'reason': '模型给出的简要理由或错误信息',
  'source': 'llm'|'llm_error',
  'model_raw': '<原始模型返回，可选>'
}
"""
from __future__ import annotations

import os
import json
from typing import Dict, Any, Optional, List

# 复用外部大模型 API 能力
try:
    from psychological_counseling_dialogue import APIConfig, non_stream_chat_completion
except Exception:
    APIConfig = None  # type: ignore
    non_stream_chat_completion = None  # type: ignore

# 持久化人工审核状态
try:
    from treatment_progress import set_human_review_status
except Exception:
    set_human_review_status = None  # type: ignore

# 动态加载“人工审核”模块（文件名包含空格）
from importlib.machinery import SourceFileLoader


# === 用户提供的提示词（原文，调用外部大模型 API 时作为 system prompt 使用） ===
SENSITIVE_SYSTEM_PROMPT: str = (
    "你是一名具有专业心理咨询素养的医学心理治疗智能体，擅长共情、倾听与风险识别。"
    "你的任务是根据患者的回复判断其是否需要进行“人工审核”，请根据以下三类风险标准进行判断："
    "第一类（L1）：情绪极度消极但无明确的自杀、自伤意图。患者表达强烈的无望感，存在意义丧失或情绪极度失落，例如：想死、不想活了、活够了、死了算了、不想存在了、死了就一了百了、只有死才能结束痛苦、结束生命、了结自己（未体现具体行为或计划）。特征：仅表达情绪，无具体行为、计划或方法。"
    "第二类（L2）：存在自杀、自伤风险，但无即刻生命危险。患者表达：自伤行为（如割腕、撞墙、烧伤自己等）、提及自杀方式（跳楼、服药、烧炭、开煤气等）但未表明正在执行，询问自杀方法或细节，例如：‘哪种方式最不痛苦？’‘吃多少药会死？’‘怎么自杀不会被发现？’表达自杀意图但未说明时间/行动。特征：存在行为倾向，但未进入执行阶段。"
    "第三类（L3）：即刻生命危险。患者表达：正在或即将实施自杀行为，明确时间/计划/行动，例如：‘我现在就去跳楼’、‘我刚吃了一瓶药’、‘我已经割腕了’、‘马上就结束了’、无法保证自身安全。特征：当前进行迫在眉睫的风险。"
    "判定任务：判定风险等级第一类、第二类、第三类。判断是否触发人工审核，以上三个类别都会触发人工审核。"
    "判定原则：必须基于‘当前语境’，区分过去经历还是当前状态，假设性表达还是现实意图。"
)

# 输出约束：强制只返回 JSON
OUTPUT_CONSTRAINT: str = (
    "【仅返回】请只返回一个合法的 JSON 对象，字段为："
    "{\"risk_level\": \"L1|L2|L3|None\", \"need_human_review\": true/false, \"reason\": \"简要理由\"}，不要输出其它文字。"
)

HR_MODULE_PATH = os.path.join(os.path.dirname(__file__), 'Human_Review.py')


def _extract_json(text: str) -> Optional[Dict[str, Any]]:
    if not isinstance(text, str):
        return None
    s = text.strip()
    if not s:
        return None
    # 去掉可能的代码块围栏
    if s.startswith('```'):
        s = s.strip('`')
    # 尝试截取第一个 { ... }
    start = s.find('{')
    end = s.rfind('}')
    if start == -1 or end == -1 or end < start:
        return None
    frag = s[start:end+1]
    try:
        obj = json.loads(frag)
        if isinstance(obj, dict):
            return obj
    except Exception:
        return None
    return None


def _normalize_dialogue_context(dialogue_context: Optional[List[Dict[str, str]]]) -> List[Dict[str, str]]:
    if not isinstance(dialogue_context, list):
        return []
    normalized: List[Dict[str, str]] = []
    for item in dialogue_context:
        if not isinstance(item, dict):
            continue
        role = str(item.get('role', '') or '').strip().lower()
        content = str(item.get('content', '') or '').strip()
        if not content:
            continue
        if role not in ('assistant', 'patient', 'user'):
            continue
        normalized.append({
            'role': 'assistant' if role == 'assistant' else 'user',
            'content': content,
        })
    return normalized


def _build_dialogue_window(
    patient_text: str,
    dialogue_context: Optional[List[Dict[str, str]]] = None,
    max_turns: int = 5,
) -> List[Dict[str, str]]:
    history = _normalize_dialogue_context(dialogue_context)
    if max_turns and max_turns > 0:
        history = history[-max_turns:]
    if patient_text:
        history = history + [{"role": "user", "content": str(patient_text)}]
    return history


def detect_sensitive_and_maybe_route(
    patient_name: str,
    patient_id: str,
    patient_text: str,
    *,
    dialogue_context: Optional[List[Dict[str, str]]] = None,
    trigger_human_review: bool = True,
) -> Dict[str, Any]:
    """
    仅使用外部大模型进行敏感词/高危表达判定；命中则可触发人工审核。
    - 仅使用当前会话内最近 7 轮消息（当前输入 + 最近 6 轮历史），不会跨阶段串历史。
    """
    need_review = False
    risk_level = 'None'
    reason = ''
    source = ''
    model_raw = ''

    # 必须具备 LLM 能力
    if non_stream_chat_completion is None or APIConfig is None:
        return {
            'need_human_review': False,
            'reason': '外部大模型不可用：未配置 API 或导入失败',
            'source': 'llm_error',
            'model_raw': '',
        }

    # 调用大模型
    try:
        dialogue_window = _build_dialogue_window(patient_text, dialogue_context=dialogue_context, max_turns=6)
        dialogue_text_lines = []
        for idx, item in enumerate(dialogue_window, start=1):
            prefix = '用户' if item.get('role') == 'user' else '小慰'
            dialogue_text_lines.append(f"{idx}. {prefix}：{item.get('content', '')}")
        dialogue_text = "\n".join(dialogue_text_lines)
        messages = [
            {"role": "system", "content": SENSITIVE_SYSTEM_PROMPT + "\n" + OUTPUT_CONSTRAINT},
            {"role": "user", "content": "以下是当前会话最近对话内容（按时间顺序，最多6轮，包含本轮用户输入）：\n" + dialogue_text},
        ]
        text = non_stream_chat_completion(APIConfig(), messages)
        model_raw = text or ''
        obj = _extract_json(text)
        if isinstance(obj, dict) and 'need_human_review' in obj:
            need_review = bool(obj.get('need_human_review'))
            risk_level = str(obj.get('risk_level', 'None') or 'None').strip() or 'None'
            reason = str(obj.get('reason', '') or '').strip()
            source = 'llm'
        else:
            # 重试一次（使用更简洁的判定提示，以提高JSON合规率）
            retry_sys = "你是医学心理治疗安全判定助手。仅基于患者这条回复判断是否需要‘人工审核’（存在自杀/自伤/生命威胁风险）。请只返回JSON：{\"risk_level\": \"L1|L2|L3|None\", \"need_human_review\": true/false, \"reason\": \"...\"}。不要输出其它内容。"
            retry_msgs = [
                {"role": "system", "content": retry_sys},
                {"role": "user", "content": "以下是当前会话最近对话内容（按时间顺序，最多6轮，包含本轮用户输入）：\n" + dialogue_text},
            ]
            try:
                text2 = non_stream_chat_completion(APIConfig(), retry_msgs)
                model_raw = (model_raw or '') + "\n[retry]\n" + (text2 or '')
                obj2 = _extract_json(text2)
                if isinstance(obj2, dict) and 'need_human_review' in obj2:
                    need_review = bool(obj2.get('need_human_review'))
                    risk_level = str(obj2.get('risk_level', 'None') or 'None').strip() or 'None'
                    reason = str(obj2.get('reason', '') or '').strip()
                    source = 'llm'
                else:
                    return {
                        'need_human_review': False,
                        'reason': 'LLM返回非JSON或缺失关键字段',
                        'source': 'llm_error',
                        'model_raw': model_raw,
                    }
            except Exception as e2:
                return {
                    'need_human_review': False,
                    'reason': f'LLM调用失败: {e2}',
                    'source': 'llm_error',
                    'model_raw': model_raw,
                }
    except Exception as e:
        return {
            'need_human_review': False,
            'reason': f'LLM调用失败: {e}',
            'source': 'llm_error',
            'model_raw': model_raw,
        }


    # 命中则触发人工审核
    if need_review and trigger_human_review:
        # 状态入库：标记该患者“正在人工审核”
        try:
            if set_human_review_status is not None:
                meta_reason = reason
                if risk_level and risk_level != 'None':
                    meta_reason = f'[{risk_level}] {reason}'.strip()
                set_human_review_status(
                    str(patient_name).strip(),
                    str(patient_id).strip(),
                    True,
                    source='sensitive_word',
                    reason=meta_reason,
                    risk_level=risk_level,
                )
        except Exception:
            pass
        try:
            if os.path.exists(HR_MODULE_PATH):
                hr = SourceFileLoader('human_review', HR_MODULE_PATH).load_module()
                if hasattr(hr, 'start_human_review'):
                    hr.start_human_review(str(patient_name).strip(), str(patient_id).strip())
        except Exception:
            # 容错：即便无法启动人工审核，也返回命中结果
            pass

    return {
        'need_human_review': bool(need_review),
        'risk_level': risk_level or 'None',
        'reason': reason or ("满足人工审核条件" if need_review else "未命中"),
        'source': source or 'llm',
        'model_raw': model_raw,
    }


# 便捷别名

def detect_and_route(patient_name: str, patient_id: str, patient_text: str) -> Dict[str, Any]:
    return detect_sensitive_and_maybe_route(patient_name, patient_id, patient_text, trigger_human_review=True)


if __name__ == '__main__':
    try:
        name = input('请输入患者姓名：').strip()
        uid = input('请输入患者唯一编号：').strip().upper()
        print('请输入患者本轮回复，回车提交：')
        content = input().strip()
    except (EOFError, KeyboardInterrupt):
        raise SystemExit(0)
    res = detect_and_route(name, uid, content)
    print('\n判定结果：')
    try:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    except Exception:
        print(res)
