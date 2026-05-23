# -*- coding: utf-8 -*-
"""
增强随访（Enhanced Follow-up）模块

目的：
- 在"心理咨询阶段"结束后，进入"加强随访"阶段，以开放式问题了解患者本周状态，鼓励其自由分享。
- 与 psychological_counseling_dialogue 模块一致：
  - 复用外部大模型 API 配置（模型名、BaseURL、API KEY）
  - 复用患者档案（Patient Profile/{姓名-编号}.json）读取、摘要注入与"方案B"档案更新（第二次非流式调用，仅返回JSON）
  - 对话记录保存到 Enhanced Follow-up Records/{姓名-编号}/加强随访对话记录.json（单文件覆盖保存，结构与 Psychological Counseling Dialogue Records 相同）
  - 推文推送：仅在随访阶段"退出"时推送，每次推送两条"查看链接"（一共四次推送，每次两条）
  - 推送链接来源：只从 Pushed Psychotherapy Articles/推文查看链接.xlsx 读取（列：推送阶段、查看链接）；不再回退到本机文件方案

本文件中“开启随访对话”的逻辑已对齐心理咨询模块：
- 优先基于“上一阶段制定的 to-do-list 完成情况”来开启对话；
- 若存在未完成任务：逐条用自然语言询问该任务的完成情况；
- 若上一阶段所有任务均为“已完成”：使用“您最近过得怎么样呢？”开启对话；
- 同一任务只会询问一次：一旦在档案中被标记为“已完成”，后续阶段（无论是心理咨询还是加强随访）都不再重复询问该任务。
"""
from __future__ import annotations

import os
import json
import re
import random
from typing import Optional, List, Dict, Tuple
from urllib.parse import quote
from treatment_progress import (
    get_stage_dir_for_dialogue,
    get_current_stage,
    get_followup_push_count,
    increment_followup_push_count,
)

try:
    from vector_retrieval import VectorRetrievalService, build_reference_block, format_retrieved_items
except Exception:
    VectorRetrievalService = None  # type: ignore
    build_reference_block = None  # type: ignore
    format_retrieved_items = None  # type: ignore

# 复用心理咨询模块的能力（API、会话结构、档案读写、档案更新基座）
try:
    from psychological_counseling_dialogue import (
        DialogueSession,
        APIConfig,
        stream_chat_completion,
        non_stream_chat_completion,
        load_or_init_patient_profile,
        summarize_patient_profile,
        _read_json,
        _write_json_safe,
        build_todo_based_opening,  # 与“心理咨询”共用的 to-do-list 开局逻辑
    )
except Exception as e:
    raise ImportError("请先确保 psychological_counseling_dialogue.py 存在且可导入。错误：" + str(e))


# =========================================================
# 1. 新增：推文 URL 与标题映射表
# =========================================================
URL_TITLE_MAP: Dict[str, str] = {
    "https://mp.weixin.qq.com/s/XgsljIoRET7GreogvayLUQ": "压力管理 | 压力不山大",
    "https://mp.weixin.qq.com/s": "压力释放指南",
    "https://mp.weixin.qq.com/s/NAx4d3hsq2yIuPhRoK41gA": "抑郁情绪——心灵的感冒",
    "https://mp.weixin.qq.com/s/FDExZk_1BrzJkns6mLXJgw": "应对方式 || 告别焦虑",
    "https://mp.weixin.qq.com/s/dYqGSF0yxjytVb3peoucrg": "朝夕相关的情绪智力",
    "https://mp.weixin.qq.com/s/QxWA6wGRRo1iCdelhZpw8A": "揭开情绪智力的面纱",
    "https://mp.weixin.qq.com/s/ciUCsbfxj0QLIpRj75VqLw": "形影不离的社会支持",
    "https://mp.weixin.qq.com/s/5rrbYyDWJNY8veF6LBs6qA": "多样化的社会支持",
}


def _lookup_title_by_url(url: str) -> Optional[str]:
    """根据 URL 从映射表中查找标题（支持完整/前缀匹配）。"""
    if not url:
        return None
    if url in URL_TITLE_MAP:
        return URL_TITLE_MAP[url]
    for k, v in URL_TITLE_MAP.items():
        if url.startswith(k):
            return v
    return None


# 目录与文件命名
ENHANCED_FOLLOWUP_DIR = 'Enhanced_Follow-up_Records'
DIALOGUE_FILENAME_DEFAULT = "加强随访对话记录.json"
PROFILE_DIR = 'Patient_Profile'
PROFILE_TEMPLATE_BASENAME = 'patient_profile_template.json'
PROFILE_TEMPLATE_PATH = os.path.join(PROFILE_DIR, PROFILE_TEMPLATE_BASENAME)
PROJECT_ROOT = os.path.dirname(os.path.dirname(__file__))
PUSHED_ARTICLES_DIR = os.path.join(PROJECT_ROOT, 'Pushed_Psychotherapy_Articles')
EXCEL_LINKS_PATH = os.path.join(PUSHED_ARTICLES_DIR, '推文查看链接.xlsx')

# 加强随访阶段提示词：与“心理咨询”阶段完全一致（复用同一基座）
# - 对话回复：使用心理咨询模块的 REPLY_SYSTEM_PROMPT
# - 档案更新：使用心理咨询模块的 PROFILE_UPDATE_SYSTEM_PROMPT
try:
    from psychological_counseling_dialogue import (
        REPLY_SYSTEM_PROMPT as FOLLOW_UP_SYSTEM_PROMPT,
        PROFILE_UPDATE_SYSTEM_PROMPT as FOLLOW_UP_PROFILE_UPDATE_SYSTEM_PROMPT,
    )
except Exception:
    # 兜底：若导入失败（不应发生），仍回退到本文件的最小可用提示词
    FOLLOW_UP_SYSTEM_PROMPT = "你是一名温柔、具有专业心理咨询素养的医学心理治疗智能体，擅长共情、倾听与安全引导。"
    FOLLOW_UP_PROFILE_UPDATE_SYSTEM_PROMPT = "你是一名温柔、具有专业心理咨询素养的医学心理治疗智能体，擅长共情、倾听与安全引导。【仅返回】只返回合法JSON、不要解释。"

# 随访兜底开场问题候选（当上一阶段没有 to-do-list 时）
OPENERS: List[str] = [
    "最近一周/上周过得怎么样呢？",
    "最近心里感受怎么样呢？",
    "to do list 推进得还顺利吗？",
    "最近情绪怎么样呢？",
    "最近你的压力有什么变化吗？",
]


def sanitize_filename(name: str) -> str:
    invalid_chars = ['<', '>', ':', '"', '/', '\\', '|', '?', '*']
    for ch in invalid_chars:
        name = name.replace(ch, '_')
    return name.strip()


def _ensure_followup_patient_dir(session: DialogueSession) -> str:
    try:
        current = get_current_stage(session.patient_name, session.patient_id)
        path = get_stage_dir_for_dialogue(ENHANCED_FOLLOWUP_DIR, session.patient_name, session.patient_id, stage=current)
        os.makedirs(path, exist_ok=True)
        return path
    except Exception:
        pid = f"{sanitize_filename(session.patient_name)}-{sanitize_filename(session.patient_id)}"
        path = os.path.join(ENHANCED_FOLLOWUP_DIR, pid)
        os.makedirs(path, exist_ok=True)
        return path


def save_followup_records(session: DialogueSession, session_filename: Optional[str] = None) -> str:
    folder = _ensure_followup_patient_dir(session)
    filename = session_filename or DIALOGUE_FILENAME_DEFAULT
    fp = os.path.join(folder, filename)
    qa_list = session.to_qa_list()
    with open(fp, 'w', encoding='utf-8') as f:
        json.dump(qa_list, f, ensure_ascii=False, indent=2)
    return fp


# =============== 推文推送（仅在"退出"时推送，严格仅使用表格链接） ===============

STATE_FILENAME = "_state.json"
PUSH_MESSAGE = (
    "我还给您准备了两篇小推文，里面的内容可能对于您稳定情绪，缓解压力有一定作用有所帮助，您要记得阅读哦!"
)


def _map_round_from_stage(stage_text: str) -> Optional[int]:
    if stage_text is None:
        return None
    s = str(stage_text).strip()
    if not s:
        return None
    mapping = {
        "第一次推送": 1, "第二次推送": 2, "第三次推送": 3, "第四次推送": 4,
        "第一": 1, "第二": 2, "第三": 3, "第四": 4,
        "一": 1, "二": 2, "三": 3, "四": 4,
    }
    if s in mapping:
        return mapping[s]
    m = re.search(r"(?:T|第|推送|轮|次)?\s*(\d)\s*", s, flags=re.IGNORECASE)
    if m:
        try:
            n = int(m.group(1))
            if 1 <= n <= 4:
                return n
        except Exception:
            pass
    cn_map = {"一": 1, "二": 2, "三": 3, "四": 4}
    for k, v in cn_map.items():
        if k in s:
            return v
    return None


def _extract_all_urls(text: str) -> List[str]:
    if not isinstance(text, str):
        text = str(text)
    urls = re.findall(r"https?://\S+", text)
    seen = set()
    ordered: List[str] = []
    for u in urls:
        if u not in seen:
            seen.add(u)
            ordered.append(u)
    return ordered


def _read_excel_links_for_round(round_no: int) -> List[str]:
    try:
        import pandas as pd
    except Exception:
        return None
    if not os.path.exists(EXCEL_LINKS_PATH):
        return None
    try:
        df = pd.read_excel(EXCEL_LINKS_PATH)
    except Exception:
        return None
    if df is None or df.empty:
        return None
    norm_cols = {str(c).strip(): c for c in df.columns}

    def _pick(col_names: List[str]) -> Optional[str]:
        for n in col_names:
            if n in norm_cols:
                return norm_cols[n]
        lower_map = {str(k).strip().lower().replace(' ', ''): v for k, v in norm_cols.items()}
        for n in col_names:
            key = n.lower().replace(' ', '')
            if key in lower_map:
                return lower_map[key]
        return None

    stage_col = _pick(["推送阶段", "阶段", "轮次", "推送", "stage", "Stage"])
    link_col = _pick(["查看链接", "下载链接", "链接", "URL", "url", "地址", "下载地址", "link"])
    if stage_col is None or link_col is None:
        return None
    try:
        df['_round_'] = df[stage_col].apply(_map_round_from_stage)
    except Exception:
        return None
    sub = df[df['_round_'] == round_no]
    if sub.empty:
        return []
    urls: List[str] = []
    seen = set()
    for _, row in sub.iterrows():
        cell_text = str(row.get(link_col, '')).strip()
        for u in _extract_all_urls(cell_text):
            if u not in seen:
                seen.add(u)
                urls.append(u)
    return urls[:2]


# =========================================================
# 2. 构建推送文本
# =========================================================

def build_push_articles_text_from_links(urls: List[str]) -> str:
    """根据本次轮次的两条查看链接生成推送文本。"""
    if not urls:
        return PUSH_MESSAGE
    lines = [PUSH_MESSAGE]
    for i, u in enumerate(urls[:2], start=1):
        title = _lookup_title_by_url(u)
        if title:
            # 找到标题，使用 Markdown 格式: [标题](链接)
            lines.append(f"- [{title}]({u})")
        else:
            # 未找到标题，保持原样输出，并加上序号
            lines.append(f"- 查看链接{i}: {u}")
    return "\n" + "\n".join(lines)


def push_articles_on_exit(session: DialogueSession) -> Dict[str, object]:
    """在"退出"随访时调用：严格只使用 '推文查看链接.xlsx' 按轮次(1-4)推送查看链接。"""
    try:
        pushed = get_followup_push_count(session.patient_name, session.patient_id)
    except Exception:
        pushed = 0
    round_no = pushed + 1
    if round_no > 4:
        round_no = 4

    urls: List[str] = _read_excel_links_for_round(round_no)
    if not urls:
        print(f"[提示] 未在'推文查看链接.xlsx'中找到指定轮次（第{round_no}次推送）的查看链接，将仅输出提示文案。")

    text = build_push_articles_text_from_links(urls)
    session.add_assistant(text)
    saved_path = save_followup_records(session, session_filename=DIALOGUE_FILENAME_DEFAULT)

    try:
        increment_followup_push_count(session.patient_name, session.patient_id)
    except Exception:
        pass

    res: Dict[str, object] = {"text": text, "saved_path": saved_path, "pushed_articles": urls, "round": round_no}
    return res


# ================== 会话入口与流程 ==================


def init_follow_up_session(
    patient_name: str,
    patient_id: str,
    save_session_file: bool = True,
    session_filename: Optional[str] = None,
    opener: Optional[str] = None,
) -> DialogueSession:
    """初始化随访会话：
    - 优先使用与心理咨询相同的 to-do-list 开局逻辑（上一阶段任务完成情况）；
    - 若上一阶段没有任务或全部已完成，则退回到一个泛化的“最近过得怎么样”式开场。"""
    session = DialogueSession(patient_name=patient_name, patient_id=patient_id)

    # 优先：直接复用心理咨询模块中用于基于 to-do-list 开启对话的逻辑
    # 该函数内部会：
    #  - 找到上一阶段的 to-do-list 任务；
    #  - 过滤掉“完成情况=已完成”的任务；
    #  - 若存在未完成任务：生成类似“上次我们一起定的 xxx，这一周你有去尝试吗？”的自然语言开场；
    #  - 若全部已完成或不存在任务：返回一个默认开场句（如“您最近过得怎么样呢？”）。
    try:
        opening_text = build_todo_based_opening(patient_name, patient_id)
    except Exception:
        opening_text = None

    if not opening_text:
        # 兜底：随机选择一条开放式提问
        ask = opener if opener else random.choice(OPENERS)
    else:
        ask = opening_text

    session.add_assistant(ask)

    if save_session_file:
        save_followup_records(session, session_filename=session_filename or DIALOGUE_FILENAME_DEFAULT)
    return session


def _build_follow_up_messages(
    session: DialogueSession,
    user_text: str,
    profile_summary: Optional[str],
    reference_block: Optional[str] = None,
) -> List[Dict[str, str]]:
    sys_content = FOLLOW_UP_SYSTEM_PROMPT
    if profile_summary:
        sys_content += "\n——以下为用户的背景与档案摘要，可用于理解其处境：\n" + profile_summary
    if reference_block:
        sys_content += "\n——以下为检索到的相似历史对话参考，仅供参考，不要照搬：\n" + reference_block
    msgs: List[Dict[str, str]] = [{"role": "system", "content": sys_content}]
    for m in session.messages:
        role = m.get("role")
        content = m.get("content", "")
        if not content:
            continue
        msgs.append({"role": "assistant" if role == "assistant" else "user", "content": content})
    if user_text:
        msgs.append({"role": "user", "content": user_text})
    return msgs


def _extract_json_block(text: str) -> Optional[str]:
    if not text:
        return None
    t = text.strip()
    if t.startswith("```"):
        t = t.strip('`')
    start = t.find('{')
    end = t.rfind('}')
    if start == -1 or end == -1 or end < start:
        return None
    return t[start:end + 1]


def update_followup_patient_profile(
    session: DialogueSession,
    user_text: str,
    assistant_reply: str,
    config: Optional[APIConfig] = None,
) -> Optional[str]:
    cfg = config or APIConfig()
    profile, profile_path = load_or_init_patient_profile(session.patient_name, session.patient_id)
    try:
        template = _read_json(PROFILE_TEMPLATE_PATH)
    except Exception:
        template = profile

    # 获取当前阶段，明确告知大模型
    try:
        current_stage = get_current_stage(session.patient_name, session.patient_id)
    except Exception:
        current_stage = 'T0'

    sys_msg = {"role": "system", "content": FOLLOW_UP_PROFILE_UPDATE_SYSTEM_PROMPT}
    user_msg = {
        "role": "user",
        "content": (
            f"【重要】当前治疗阶段：{current_stage}。如果本轮对话中制定了新的to-do-list任务，请将'制定阶段'字段设置为'{current_stage}'。\n\n" +
            "上一轮用户档案如下（请作为更新基线）：\n" + json.dumps(profile, ensure_ascii=False, indent=2) +
            "\n\n用户档案模板（保持字段完全一致）：\n" + json.dumps(template, ensure_ascii=False, indent=2) +
            "\n\n本轮对话：\n" + f"用户：{user_text}\n小慰：{assistant_reply}\n"
        )
    }
    messages = [sys_msg, user_msg]
    text = non_stream_chat_completion(cfg, messages)
    json_str = _extract_json_block(text) or text
    try:
        updated = json.loads(json_str)
        _write_json_safe(profile_path, updated)
        return profile_path
    except Exception as e:
        print("[档案更新失败] 无法解析模型返回为合法JSON。错误:", e)
        preview = (json_str[:500] + '...') if isinstance(json_str, str) and isinstance(json_str, str) and len(json_str) > 500 else json_str
        try:
            print("[返回预览]", preview)
        except Exception:
            pass
        return None


def _build_recent_same_stage_context(session: DialogueSession, max_turns: int = 6) -> List[Dict[str, str]]:
    context: List[Dict[str, str]] = []
    for m in session.messages:
        role = m.get('role')
        content = str(m.get('content', '') or '').strip()
        if not content:
            continue
        if role not in ('assistant', 'patient'):
            continue
        context.append({'role': 'assistant' if role == 'assistant' else 'user', 'content': content})
    if max_turns and max_turns > 0:
        context = context[-max_turns:]
    return context


def chat_follow_up_once(
    session: DialogueSession,
    user_text: str,
    config: Optional[APIConfig] = None,
    print_stream: bool = False,
    session_filename: Optional[str] = None,
    enable_profile_context: bool = True,
    enable_profile_update: bool = True,
) -> Dict[str, str]:
    cfg = config or APIConfig()
    profile_summary = None
    if enable_profile_context:
        profile, _p = load_or_init_patient_profile(session.patient_name, session.patient_id)
        profile_summary = summarize_patient_profile(profile, max_len=1800)

    reference_block = None
    reference_items = []
    try:
        if VectorRetrievalService is not None:
            stage = get_current_stage(session.patient_name, session.patient_id)
            reference_items = VectorRetrievalService().retrieve_for_dialogue(stage, user_text, config=cfg)
            reference_block = build_reference_block(reference_items) if build_reference_block else None
            print("\n[加强随访-检索结果]")
            print(format_retrieved_items(reference_items) if format_retrieved_items else reference_block)
            print("[加强随访-完整提示词]")
            print(_build_follow_up_messages(session, user_text=user_text, profile_summary=profile_summary, reference_block=reference_block)[0]["content"])
    except Exception:
        reference_items = []
        reference_block = None
    # 敏感词判定：仅用来标记是否需要人工审核，不再阻断本轮回复生成
    human_review_flag = False
    try:
        from importlib.machinery import SourceFileLoader
        swd_path = os.path.join(os.path.dirname(__file__), "Sensitive_Word_Detection.py")
        if os.path.exists(swd_path):
            swd = SourceFileLoader('swd', swd_path).load_module()
            recent_context = _build_recent_same_stage_context(session, max_turns=6)
            det = swd.detect_and_route(
                session.patient_name,
                session.patient_id,
                user_text,
                dialogue_context=recent_context,
            )
            if isinstance(det, dict) and det.get('need_human_review'):
                human_review_flag = True
                try:
                    print("[提示] 加强随访触发敏感词判定，本轮对话仍会给出回复，同时进入人工审核。")
                except Exception:
                    pass
    except Exception:
        pass

    messages = _build_follow_up_messages(session, user_text=user_text, profile_summary=profile_summary, reference_block=reference_block)
    chunks: List[str] = []
    for piece in stream_chat_completion(cfg, messages):
        chunks.append(piece)
        if print_stream:
            try:
                print(piece, end="", flush=True)
            except Exception:
                pass
    if print_stream:
        try:
            print()
        except Exception:
            pass
    assistant_reply = "".join(chunks)
    session.add_patient(user_text or "")
    session.add_assistant(assistant_reply)
    saved_path = save_followup_records(session, session_filename=session_filename or DIALOGUE_FILENAME_DEFAULT)
    updated_profile_path = None
    if enable_profile_update:
        updated_profile_path = update_followup_patient_profile(
            session=session,
            user_text=user_text,
            assistant_reply=assistant_reply,
            config=cfg,
        )
        if not updated_profile_path:
            print("[提示] 本轮随访未能更新用户档案（见上方错误信息）。")
    result: Dict[str, object] = {"assistant_reply": assistant_reply, "saved_path": saved_path}
    if human_review_flag:
        result["human_review_triggered"] = True
    if updated_profile_path:
        result["profile_saved_path"] = updated_profile_path
    return result


if __name__ == "__main__":
    sess = DialogueSession(patient_name="测试姓名", patient_id="TEST1234")
    # 使用新的 to-do-list 开局逻辑进行测试
    sess = init_follow_up_session("测试姓名", "TEST1234", save_session_file=False)
    print("小慰：", sess.messages[-1]["content"])
