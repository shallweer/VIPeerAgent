# -*- coding: utf-8 -*-
"""
心理咨询对话模块（低风险组开场 + 对话记录保存为单一JSON文件 + 外部大模型API接入 + 用户档案方案B）

方案B：双调用（更高质量 & 更稳健）
- 调用1：生成对用户的自然语言回复（可注入用户档案上下文，提升个性化）
- 调用2：根据"上一轮用户档案 + 本轮对话（用户+小慰）+ 档案模板"只返回更新后的完整用户档案JSON，并写回 Patient Profile/{姓名-编号}.json

保存格式：
- 心理咨询对话：Psychological Counseling Dialogue Records/{患者名称-唯一编号}/对话记录.json
  结构：JSON数组，每个元素为：{"小慰": "...", "<患者名称-唯一编号>": "..."}
- 用户档案：Patient Profile/{患者名称-唯一编号}.json（若不存在则从模板初始化）
"""
from __future__ import annotations

import os
import json
from dataclasses import dataclass, field
from treatment_progress import get_stage_dir_for_dialogue, get_current_stage

try:
    from vector_retrieval import VectorRetrievalService, build_reference_block, format_retrieved_items
except Exception:
    VectorRetrievalService = None  # type: ignore
    build_reference_block = None  # type: ignore
    format_retrieved_items = None  # type: ignore
from typing import Dict, List, Optional, Iterable, Tuple

# 目录常量
DIALOGUE_RECORDS_DIR = 'Psychological_Counseling_Dialogue_Records'
PROFILE_DIR = 'Patient_Profile'
PROFILE_TEMPLATE_BASENAME = 'patient_profile_template.json'
PROFILE_TEMPLATE_PATH = os.path.join(PROFILE_DIR, PROFILE_TEMPLATE_BASENAME)

# T0 阶段心理咨询开场白（分为两部分：介绍 + 提问）
LOW_RISK_OPENING_MESSAGE_T0_INTRO: str = (
    "你好呀，我是\"小慰\"，在接下来的 4 周里，我会像朋友一样，通过对话的形式，了解目前你存在的压力和心理困扰。我会陪在你的身边，帮助你更好的了解自己，认识自己的情绪，并找到合适的减压方式。我们每周会一起制定一个【To Do List】任务卡，你可以把它当成一个小小的任务清单，可能会围绕 \"社会支持、应对策略、情绪智力\"三个方面展开。我也会在周中的时候提醒你，并根据你的情况分享两篇小推文，随时打开看看，会对你有帮助哦。每周会在对话结束后，需要对您的情况进行问卷评估。在此期间，您随时都可以找小慰倾诉哦。\n\n"
    "期待和您一起开启这段温暖的成长旅程～那现在，我们就正式开始吧！"
)

LOW_RISK_OPENING_MESSAGE_T0_QUESTION: str = "您最近有什么事情让你感到有压力吗？"

# 基础提示词（完全保留用户提供内容，分行便于检查；运行时将自动拼接为同一字符串）
USER_BASE_PROMPT = (
    "你是一名温柔、具有专业心理咨询素养的医学心理治疗智能体，擅长共情、倾听与安全引导。"
    "请你站在14到25岁青少年\"同伴\"的角度，回复对话时，考虑用\"同伴\"或\"朋友\"或\"同龄人\"的语气。"
    "本轮你需要同时完成两项任务：第一，结合用户当前输入与上一轮用户档案信息，理解其情绪与处境，识别压力来源，生成支持性、安抚性且不过度的心理咨询回复，注意每一次回复不要太过啰嗦和太长，对话过程中不要显得太AI，像一位同伴或朋友一样，真正的理解他，给她简洁又真实的回复；"
    "第二，依据本轮对话内容更新用户档案 JSON 提示词模板以记录用户状态，更新后的 JSON 将作为下一轮咨询的重要背景信息。"
    "用户档案 JSON 字段含义如下：\"用户当前主要困扰\"用于概括此阶段最核心的心理困扰或问题；"
    "\"最近发生的重要事件\"记录近期显著影响心理状态的关键生活事件；"
    "\"主要情绪\"识别当前突出的情绪体验；"
    "\"睡眠情况\"总结近期睡眠质量或相关困扰；"
    "\"躯体化症状\"记录与情绪压力相关的身体不适；"
    "\"to-do-list 项目与完成情况\"追踪本阶段行为任务的执行进展并总结未完成的主要困难原因，其中\"制定阶段\"字段标注该任务是在哪个阶段制定的（T0阶段的\"心理咨询\"制定的任务标记为T0，T1阶段的\"心理咨询\"制定的任务标记为T1，T2阶段标记为T2，T3阶段标记为T3，T4阶段不需要制定新任务），\"任务\"字段仅在你提出行动建议且用户明确表示理解/支持/愿意尝试后才新增（如你建议\"积极认识新的朋友\"且用户同意，则新增任务为\"积极结交新朋友\"）；"
    "\"用户最近阅读的推文标题及其相关感受\"记录用户阅读心理科普推文后的感受与收获。"
    "更新后的 JSON 格式必须与输入模板完全一致，不得新增、删除、改名或改变层级结构，所有字段仅填写用户相关回答（字符串或字符串数组），禁止添加任何新子字段；"
    "若本轮某字段无新信息，必须保留上一轮该字段的值，不得清空或随意改写；禁止编造用户未提及的事实，只能基于用户表达进行记录或合理概括；"
    "若用户某一字段的内容与上一轮相比出现真实变化，则应根据最新情况对该字段进行相应的新增、删除或修改（例如\"主要情绪\"由难过转为开心时，应替换为新的情绪表述），以保证档案始终反映用户当前状态。"
)

# 对话回复用（调用1）系统提示：在用户基础提示词末尾仅追加"一句话约束"
REPLY_SYSTEM_PROMPT = USER_BASE_PROMPT + "【仅返回】本次调用只需要返回给用户的回复。"

# 档案更新用（调用2）系统提示：在用户基础提示词末尾仅追加"只返回合法JSON、不要解释"
PROFILE_UPDATE_SYSTEM_PROMPT = USER_BASE_PROMPT + "【仅返回】只返回合法JSON、不要解释。"


def _prev_stage(stage: str) -> str:
    order = ["T0", "T1", "T2", "T3", "T4"]
    if stage in order:
        idx = order.index(stage)
        return order[idx-1] if idx > 0 else "T0"
    return "T0"


def get_low_risk_opening_message() -> str:
    """返回 T0 阶段的固定开场白（完整版，用于兼容）。"""
    return LOW_RISK_OPENING_MESSAGE_T0_INTRO + "\n\n" + LOW_RISK_OPENING_MESSAGE_T0_QUESTION


# =====================
# 用户档案读写与摘要
# =====================

def _read_json(path: str) -> dict:
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def _write_json_safe(path: str, data: dict) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path


def load_or_init_patient_profile(patient_name: str, patient_id: str) -> Tuple[dict, str]:
    os.makedirs(PROFILE_DIR, exist_ok=True)
    key = f"{patient_name}-{patient_id}"
    path = os.path.join(PROFILE_DIR, f"{key}.json")
    if os.path.exists(path):
        try:
            return _read_json(path), path
        except Exception:
            pass
    # 初始化自模板
    try:
        tpl = _read_json(PROFILE_TEMPLATE_PATH)
    except Exception:
        tpl = {
            "患者当前主要困扰": [],
            "最近发生的重要事件": [],
            "主要情绪": [],
            "睡眠情况": [],
            "躯体化症状": [],
            "to-do-list 项目与完成情况": [],
            "患者最近阅读的推文标题及其相关感受": []
        }
    _write_json_safe(path, tpl)
    return tpl, path


def summarize_patient_profile(profile: dict, max_len: int = 1800) -> str:
    # 简要提取关键字段作为上下文（提高上限至1800字符）
    keys = [
        "患者当前主要困扰", "最近发生的重要事件", "主要情绪",
        "睡眠情况", "躯体化症状", "to-do-list 项目与完成情况"
    ]
    parts = []
    for k in keys:
        v = profile.get(k)
        try:
            text = json.dumps(v, ensure_ascii=False)
        except Exception:
            text = str(v)
        parts.append(f"{k}: {text}")
    s = "\n".join(parts)
    return (s[:max_len] + '...') if len(s) > max_len else s


def build_recent_dialogue_context(session: "DialogueSession", max_turns: int = 6) -> List[Dict[str, str]]:
    """提取当前会话内最近若干轮对话，避免跨阶段串历史。"""
    qa_list = session.to_qa_list()
    if not isinstance(qa_list, list) or not qa_list:
        return []
    recent_pairs = qa_list[-max_turns:] if max_turns and max_turns > 0 else qa_list
    context: List[Dict[str, str]] = []
    for pair in recent_pairs:
        if not isinstance(pair, dict):
            continue
        assistant_text = str(pair.get('小慰', '') or '').strip()
        patient_text = str(pair.get(session.patient_label, '') or '').strip()
        if assistant_text:
            context.append({'role': 'assistant', 'content': assistant_text})
        if patient_text:
            context.append({'role': 'user', 'content': patient_text})
    return context


# ========= 新增：统一的 to-do-list 开场逻辑（心理咨询 + 加强随访共用） =========

def build_todo_based_opening(patient_name: str, patient_id: str) -> str:
    """构造基于上一阶段 to-do-list 任务的开场语。

    规则：
    1. 只看上一阶段（prev_stage）的任务：item['制定阶段'] == prev_stage；
    2. 只保留“完成情况”不为 "已完成" 的任务；
    3. 若存在未完成任务：
       - 1 条：单独用一段话询问这条任务的完成情况；
       - 多条：用一段话整体点出这些未完成任务，引导用户逐条回顾完成情况；
    4. 若上一阶段没有任务，或所有任务都标记为 "已完成"：
       - 返回固定文案："您最近过得怎么样呢？"。
    """
    try:
        # 当前阶段
        try:
            current_stage = get_current_stage(patient_name, patient_id)
        except Exception:
            current_stage = 'T0'
        prev_stage = _prev_stage(current_stage)

        profile, _ = load_or_init_patient_profile(patient_name, patient_id)
        todo_list = profile.get('to-do-list 项目与完成情况', [])
        if not isinstance(todo_list, list):
            todo_list = []

        # 收集上一阶段的“未完成”任务
        pending_tasks: List[str] = []
        for item in todo_list:
            if not isinstance(item, dict):
                continue
            stage_tag = str(item.get('制定阶段', '')).strip()
            task = str(item.get('任务', '')).strip()
            status = str(item.get('完成情况', '')).strip()
            if stage_tag != prev_stage or not task:
                continue
            # 过滤已完成：只有 非"已完成" 才需要在本阶段继续追问
            if status == '已完成':
                continue
            pending_tasks.append(task)

        # 若没有未完成任务（包括没有任务或全部已完成） → 统一兜底
        if not pending_tasks:
            return "您最近过得怎么样呢？"

        # 有未完成任务：按数量生成自然语言开场
        if len(pending_tasks) == 1:
            task_text = pending_tasks[0]
            return (
                f"上一个阶段我们一起制定了一个 To do list 任务：「{task_text}」。"
                "这一周这个任务进行得怎么样呢？如果已经完成了，或者在执行过程中遇到了哪些困难，都可以跟我说，我会把这些记录在‘完成情况’里。"
            )
        else:
            task_text = "」、「".join(pending_tasks)
            return (
                f"上一个阶段我们一起制定了几个 To do list 任务：「{task_text}」。"
                "接下来，我们可以一起来回顾一下这些任务的完成情况：哪些已经完成了，哪些还在进行中，或者遇到了哪些具体的困难，你都可以慢慢跟我说，我会把你的反馈记录在每一项任务的‘完成情况’里。"
            )
    except Exception:
        # 任意异常：退回一个温和的泛化开场，避免中断
        return "您最近过得怎么样呢？"


# =====================
# 会话结构
# =====================


def sanitize_filename(name: str) -> str:
    invalid_chars = ['<', '>', ':', '"', '/', '\\', '|', '?', '*']
    for ch in invalid_chars:
        name = name.replace(ch, '_')
    return name.strip()


@dataclass
class DialogueSession:
    """对话会话结构。"""
    patient_name: str
    patient_id: str
    risk_group: str = "低风险组"
    messages: List[Dict[str, str]] = field(default_factory=list)  # [{"role": "assistant"|"patient", "content": "..."}]
    session_filename: Optional[str] = None  # 生成的文件名（不含路径），默认 "对话记录.json"
    fixed_stage: Optional[str] = None  # 若指定，则强制将对话记录保存到该阶段

    @property
    def patient_folder(self) -> str:
        return f"{sanitize_filename(self.patient_name)}-{sanitize_filename(self.patient_id)}"

    @property
    def patient_label(self) -> str:
        """用于JSON键名的患者标签："姓名-编号"。"""
        return f"{self.patient_name}-{self.patient_id}"

    @property
    def records_dir(self) -> str:
        # 使用"当前阶段"的阶段目录保存心理咨询对话（与管理端显示保持一致）
        try:
            current = self.fixed_stage or get_current_stage(self.patient_name, self.patient_id)
            return get_stage_dir_for_dialogue(DIALOGUE_RECORDS_DIR, self.patient_name, self.patient_id, stage=current)
        except Exception:
            path = os.path.join(DIALOGUE_RECORDS_DIR, self.patient_folder)
            os.makedirs(path, exist_ok=True)
            return path

    @classmethod
    def init_low_risk(cls, patient_name: str, patient_id: str) -> "DialogueSession":
        """创建低风险组的会话。
        T0 阶段：添加固定开场白
        T1~T4 阶段：基于上一阶段的 to-do-list 任务（只问未完成的），
                    若全部已完成则用“您最近过得怎么样呢？”开启对话。
        """
        session = cls(patient_name=patient_name, patient_id=patient_id)
        try:
            current = get_current_stage(patient_name, patient_id)
        except Exception:
            current = 'T0'

        if current == 'T0':
            session.messages.append({"role": "assistant", "content": LOW_RISK_OPENING_MESSAGE_T0_INTRO})
            session.messages.append({"role": "assistant", "content": LOW_RISK_OPENING_MESSAGE_T0_QUESTION})
        elif current in ['T1', 'T2', 'T3', 'T4']:
            # 统一使用 build_todo_based_opening 的逻辑：
            # - 只问上一阶段未完成任务；
            # - 若全部已完成，则返回“您最近过得怎么样呢？”。
            opening = build_todo_based_opening(patient_name, patient_id)
            if opening:
                session.messages.append({"role": "assistant", "content": opening})

        return session

    def add_assistant(self, text: str) -> None:
        self.messages.append({"role": "assistant", "content": text or ""})

    def add_patient(self, text: str) -> None:
        self.messages.append({"role": "patient", "content": text or ""})

    def to_qa_list(self) -> List[Dict[str, str]]:
        """
        将 role-based 消息序列整理为"一问一答"的数组：{"小慰": "...", "<患者名称-唯一编号>": "..."}
        """
        qa_list: List[Dict[str, str]] = []
        assistant_key = "小慰"
        patient_key = self.patient_label
        current = {assistant_key: "", patient_key: ""}
        for m in self.messages:
            role = m.get("role")
            content = m.get("content", "")
            if role == "assistant":
                if current[assistant_key] == "" and current[patient_key] == "":
                    current[assistant_key] = content
                else:
                    qa_list.append(current)
                    current = {assistant_key: content, patient_key: ""}
            elif role == "patient":
                if current[assistant_key] == "" and current[patient_key] == "":
                    current[patient_key] = content
                elif current[patient_key] == "":
                    current[patient_key] = content
                    qa_list.append(current)
                    current = {assistant_key: "", patient_key: ""}
                else:
                    qa_list.append(current)
                    current = {assistant_key: "", patient_key: content}
            else:
                continue
        if current[assistant_key] != "" or current[patient_key] != "":
            qa_list.append(current)
        return qa_list

    def default_filename(self) -> str:
        return "对话记录.json"

    def save_to_records(self, session_filename: Optional[str] = None) -> str:
        os.makedirs(self.records_dir, exist_ok=True)
        filename = session_filename or self.session_filename or self.default_filename()
        self.session_filename = filename
        file_path = os.path.join(self.records_dir, filename)
        qa_list = self.to_qa_list()
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(qa_list, f, ensure_ascii=False, indent=2)
        return file_path


# =====================
# 外部大模型 API 接入（流/非流）
# =====================

from importlib.machinery import SourceFileLoader

import requests

@dataclass
class APIConfig:
    """外部聊天接口配置。"""
    model: str = os.getenv("MEDICAL_PSYCHOTHERAPY_MODEL", "qwen-turbo")
    api_key: str = os.getenv("MEDICAL_PSYCHOTHERAPY_API_KEY", "XXX_API_KEY")
    base_url: str = os.getenv("MEDICAL_PSYCHOTHERAPY_BASE_URL", "XXX_BASE_URL")
    timeout: int = 600
    stream: bool = True


def stream_chat_completion(config: APIConfig, messages: List[Dict[str, str]]) -> Iterable[str]:
    if not config.api_key:
        raise RuntimeError("未设置 MEDICAL_PSYCHOTHERAPY_API_KEY，无法调用外部大模型。")
    headers = {
        "Authorization": f"Bearer {config.api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": config.model,
        "messages": messages,
        "stream": True,
    }
    try:
        with requests.post(
            config.base_url,
            headers=headers,
            json=payload,
            timeout=config.timeout,
            stream=True,
        ) as resp:
            resp.encoding = "utf-8"
            if resp.status_code != 200:
                raise RuntimeError(f"请求失败，状态码: {resp.status_code}, 错误信息: {resp.text}")
            for raw_line in resp.iter_lines(decode_unicode=False):
                if not raw_line:
                    continue
                try:
                    line = raw_line.decode("utf-8", errors="ignore")
                except Exception:
                    line = str(raw_line)
                payload_line = line[6:] if line.startswith("data: ") else line
                if payload_line.strip() == "[DONE]":
                    break
                try:
                    obj = json.loads(payload_line)
                    choices = obj.get("choices", [])
                    if choices:
                        delta = choices[0].get("delta", {})
                        token = delta.get("content")
                        if token is None:
                            message = choices[0].get("message", {})
                            token = message.get("content")
                        if token:
                            yield token
                except Exception:
                    continue
    except requests.exceptions.Timeout:
        raise TimeoutError("请求超时：服务器没有响应")
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"请求发生错误: {e}")


def non_stream_chat_completion(config: APIConfig, messages: List[Dict[str, str]]) -> str:
    if not config.api_key:
        raise RuntimeError("未设置 MEDICAL_PSYCHOTHERAPY_API_KEY，无法调用外部大模型。")
    headers = {
        "Authorization": f"Bearer {config.api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": config.model,
        "messages": messages,
        "stream": False,
    }
    resp = requests.post(
        config.base_url,
        headers=headers,
        json=payload,
        timeout=config.timeout,
        stream=False,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"请求失败，状态码: {resp.status_code}, 错误信息: {resp.text}")
    try:
        data = resp.json()
        choices = data.get("choices", [])
        if not choices:
            return ""
        msg = choices[0].get("message", {})
        return msg.get("content", "")
    except Exception:
        return resp.text or ""


# =====================
# 调用编排（方案B）
# =====================


def _build_reply_messages(session: DialogueSession, user_text: str, profile_summary: Optional[str], reference_block: Optional[str] = None) -> List[Dict[str, str]]:
    msgs: List[Dict[str, str]] = []
    # 注入用户完整基础提示词 + 附加"仅返回回复"要求，以及档案摘要
    sys_content = REPLY_SYSTEM_PROMPT
    if profile_summary:
        sys_content += "\n——以下为用户的背景与上次档案摘要，可用于理解其处境：\n" + profile_summary
    if reference_block:
        sys_content += "\n——以下为检索到的相似历史对话参考，仅供参考，不要照搬：\n" + reference_block
    msgs.append({"role": "system", "content": sys_content})
    # 回放历史
    for m in session.messages:
        role = m.get("role"); content = m.get("content", "")
        if not content:
            continue
        msgs.append({"role": "assistant" if role == "assistant" else "user", "content": content})
    # 本轮患者输入
    if user_text:
        msgs.append({"role": "user", "content": user_text})
    return msgs


def _extract_json_block(text: str) -> Optional[str]:
    if not text:
        return None
    t = str(text).strip()
    if t.startswith("```"):
        t = t.strip('`')
    start = t.find('{')
    end = t.rfind('}')
    if start == -1 or end == -1 or end < start:
        return None
    return t[start:end+1]


def update_patient_profile_via_model(
    session: DialogueSession,
    user_text: str,
    assistant_reply: str,
    config: Optional[APIConfig] = None,
) -> Optional[str]:
    cfg = config or APIConfig()
    # 读取现有档案与模板
    profile, profile_path = load_or_init_patient_profile(session.patient_name, session.patient_id)
    try:
        template = _read_json(PROFILE_TEMPLATE_PATH)
    except Exception:
        template = profile  # 兜底

    # 获取当前阶段，明确告知大模型
    try:
        from treatment_progress import get_current_stage
        current_stage = get_current_stage(session.patient_name, session.patient_id)
    except Exception:
        current_stage = 'T0'

    # 组装消息（只需返回JSON）
    sys_msg = {"role": "system", "content": PROFILE_UPDATE_SYSTEM_PROMPT}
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
        # 显示失败信息，便于排查
        print("[档案更新失败] 无法解析模型返回为合法JSON。错误:", e)
        preview = (json_str[:500] + '...') if isinstance(json_str, str) and len(json_str) > 500 else json_str
        try:
            print("[返回预览]", preview)
        except Exception:
            pass
        return None


def chat_once_and_record(
    session: DialogueSession,
    user_text: str,
    config: Optional[APIConfig] = None,
    print_stream: bool = False,
    session_filename: Optional[str] = None,
    enable_profile_context: bool = True,
    enable_profile_update: bool = True,
) -> Dict[str, str]:
    """
    执行"一轮问答"（方案B）：
    1) 读取用户档案（若无则按模板创建），摘要注入第一轮聊天上下文
    2) 调用1（流式）：生成面向用户的自然语言回复
    3) 回写对话记录JSON
    4) 调用2（非流）：只返回更新后的完整档案JSON，并写回档案文件
    """
    cfg = config or APIConfig()

    # 0) 读取档案并生成摘要（提高长度上限）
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
    except Exception as e:
        print("[心理咨询-检索失败]", e)
        reference_items = []
        reference_block = None

    # 无论是否检索成功，都打印完整提示词，方便在后端命令窗口排查
    try:
        print("\n[心理咨询-检索结果]")
        if reference_items:
            print(format_retrieved_items(reference_items) if format_retrieved_items else reference_block)
        else:
            print("(无检索结果)")
        print("[心理咨询-完整提示词]")
        full_prompt = _build_reply_messages(session, user_text=user_text, profile_summary=profile_summary, reference_block=reference_block)[0]["content"]
        print(full_prompt)
        print("[心理咨询-完整提示词结束]\n")
    except Exception as e:
        print("[心理咨询-提示词打印失败]", e)

    # 0.5) 先记录患者输入
    try:
        session.add_patient(user_text or "")
        pre_saved_path = session.save_to_records(session_filename=session_filename)
    except Exception:
        pre_saved_path = None

    # 在生成回复前进行敏感词判定（仅用于标记是否需要人工审核，不阻断本轮回复生成）
    human_review_flag = False
    sensitive_reason = None
    try:
        swd_path = os.path.join(os.path.dirname(__file__), "Sensitive_Word_Detection.py")
        if os.path.exists(swd_path):
            swd = SourceFileLoader('swd', swd_path).load_module()
            recent_context = build_recent_dialogue_context(session, max_turns=6)
            det = swd.detect_and_route(
                session.patient_name,
                session.patient_id,
                user_text,
                dialogue_context=recent_context,
            )
            if isinstance(det, dict) and det.get('need_human_review'):
                human_review_flag = True
                sensitive_reason = str(det.get('reason') or '')
                try:
                    print("[提示] 心理咨询触发敏感词判定，本轮对话仍会给出回复，同时进入人工审核。")
                except Exception:
                    pass
    except Exception:
        pass

    # 1) 调用1：回复
    messages = _build_reply_messages(session, user_text=None, profile_summary=profile_summary, reference_block=reference_block)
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

    # 2) 写回会话并保存对话记录
    session.add_assistant(assistant_reply)
    saved_path = session.save_to_records(session_filename=session_filename)

    # 3) 调用2：档案更新
    updated_profile_path = None
    if enable_profile_update:
        updated_profile_path = update_patient_profile_via_model(
            session=session,
            user_text=user_text,
            assistant_reply=assistant_reply,
            config=cfg,
        )
        if not updated_profile_path:
            print("[提示] 本轮未能更新用户档案（见上方错误信息）。")

    result = {"assistant_reply": assistant_reply, "saved_path": saved_path}
    if human_review_flag:
        result["human_review_triggered"] = True
        if sensitive_reason:
            result["sensitive_reason"] = sensitive_reason
    if updated_profile_path:
        result["profile_saved_path"] = updated_profile_path
    return result


# 便捷函数：初始化低风险对话

def init_low_risk_dialogue(
    patient_name: str,
    patient_id: str,
    save_session_file: bool = False,
    session_filename: Optional[str] = None,
) -> DialogueSession:
    session = DialogueSession.init_low_risk(patient_name, patient_id)
    if save_session_file:
        session.save_to_records(session_filename=session_filename)
    return session


# 若直接运行本文件，打印开场白（便于快速检视）
if __name__ == "__main__":
    print("=== T0 开场白（介绍部分）===")
    print(LOW_RISK_OPENING_MESSAGE_T0_INTRO)
    print("\n=== T0 开场白（提问部分）===")
    print(LOW_RISK_OPENING_MESSAGE_T0_QUESTION)
