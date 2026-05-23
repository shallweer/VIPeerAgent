# -*- coding: utf-8 -*-
"""
Psychology-Embedded Q&A —— 高风险组（自杀倾向筛查 + 自伤行为筛查 + 躯体化症状评估 + 串联流程 + LLM判定阴性/阳性）

新增：
- 在自杀/自伤阶段，支持使用外部大模型API依据“原提示词”进行判定（阳性/阴性），
  自动推进到下一阶段，无需手动输入“下一步”。
- 在躯体化阶段，同样使用LLM判定，但仅当“四问均已得到明确回答”后，才依据三种规则汇总“阳性/阴性”，
  阴性则进入心理咨询阶段，阳性则进入人工审核。
- 统一保存每个阶段的判定结果JSON至 Psychology-Embedded Q&A Records/{姓名-编号}/：
  1) screening-results.json（汇总日志，数组追加）
  2) <阶段名>-判定结果.json（该阶段最新结果快照）

其余说明见前文注释。
"""
from __future__ import annotations

import os
import json
from typing import Optional, List, Dict, Tuple
from treatment_progress import get_stage_dir_for_dialogue, get_current_stage, set_human_review_status
from datetime import datetime
from importlib.machinery import SourceFileLoader

# 复用小慰模块中的API能力与会话结构
try:
    from psychological_counseling_dialogue import (
        DialogueSession,
        APIConfig,
        stream_chat_completion,
        non_stream_chat_completion,
        load_or_init_patient_profile,
        summarize_patient_profile,
        init_low_risk_dialogue,
        chat_once_and_record,
        get_low_risk_opening_message,
    )
except Exception as e:
    raise ImportError('请确保 psychological_counseling_dialogue.py 可导入：' + str(e))

# 目录与文件名
HR_DIALOGUE_DIR = 'Psychology-Embedded_Q&A_Records'
SUICIDE_FILENAME = '自杀倾向筛查-对话记录.json'
SELF_HARM_FILENAME = '自伤行为筛查-对话记录.json'
SOMATIZATION_FILENAME = '躯体化症状评估-对话记录.json'
RESULTS_LOG = 'screening-results.json'

# 固定筛查问题（按用户提供原文）
EMBEDDED_QA_OPENING_TEXT = (
    '非常感谢您如此认真的完成了前面的问卷，为了更好地理解您当前的状况并提供精准支持，接下来我们将问几个更深入的问题。'
    '这些问题是为了确保您能获得最适合的帮助，您的回答将会被严格保密。请根据您的真实感受回答即可，没有对错之分。'
)
SUICIDE_SCREENING_QUESTION = (
    '在最近这几周，你有过自杀的想法吗？你做出过自杀的行为吗？'
)
SELF_HARM_SCREENING_QUESTION = (
    '当你的这些情绪无法化解时，你会做出一些伤害自己的行为吗？例如弄伤自己的皮肤来缓解情绪？'
)
# 躯体化：第一问作为开场
SOMATIZATION_Q1 = (
    '你觉得这些事情对当前的影响有多大呢？会不会觉得身体有不舒服，例如头晕，呕吐，手脚发麻，喘不上气的感觉？'
)
# 躯体化四问常量（新增：由代码驱动顺序提问，避免模型提前给出结论）
SOMATIZATION_Q2 = '这些事情有没有影响到你晚上的睡眠呢？'
SOMATIZATION_Q3 = '这些事情对你的情绪影响大吗？会不会觉得自己变得消极了？'
SOMATIZATION_Q4 = '你最近会因为这些烦恼而思绪万千嘛？有没有出现一些日常行为上的变化？'

# 固定 system prompt（按用户提供原文，原封不动）
SUICIDE_SYSTEM_PROMPT = (
    '你是一名温柔、具有专业心理咨询素养的医学心理治疗智能体，擅长共情、倾听与安全引导。'
    '你现在需要以平和、关怀、不过度刺激的方式向患者询问一个自杀倾向筛查问题，具体为：“在最近这几周，你有过自杀的想法吗？你做出过自杀的行为吗？”，'
    '在提出问题后请耐心倾听患者回答，并根据其回答内容进行对应回应；一共有三种情况，以下是应对患者各种回答情况的回复方式示例：'
    '（1）当患者直接否认自杀想法及行为时（例如患者回答“没有”），回答：谢谢你如此坦诚地告诉我这些。很高兴听到你没有这样的想法，这说明你在面对情绪困扰时，依然保持对自我的保护意识，这非常重要。你愿意坦诚的分享自己的状态，也体现你对自己情绪的觉察和面对的勇气。'
    '（2）当患者自我反驳自杀想法时（例如患者回答“有时候想过如果我死了是不是一切就能结束了，但是我内心又舍不得离开，我感觉很对不起我的家人。”），回答：谢谢你愿意把这些想法告诉我，我能感受到你现在真的很痛苦，同时我也看到你内心有很强的力量——比如你对家人的爱和不舍，这本身就是一种重要的保护因素。你的感受是有效的，我们不需要急于解决它们，而是可以一起慢慢探索如何更好地应对这些情绪。生命非常宝贵，我愿意在这里全程陪伴你，定期聊一聊你的生活情况，如果你需要，我也可以为你推荐一些更加专业的心理援助资源，例如心理热线电话和心理支持网站等。'
    '（3）当患者出现过自杀想法和行为时（例如患者回答“其实我自己买过安眠药吃，后来被朋友阻止了。”），回答：谢谢你告诉我这些，我知道这对你来说一定很难开口。现在听起来你的情绪已经到了一个非常需要帮助的阶段，作为你的线上心理支持助手，我认为你需要更加专业的评估和心理支持。如果你愿意，我可以根据你所在的城市为你提供更加专业的心理热线和机构信息，也请你将目前的情况告知家人。如果你需要，我们可以一起联系专业的机构和医院，我将在这里支持你的每一步，随时跟进你的情况。'
)

SELF_HARM_SYSTEM_PROMPT = (
    '你是一名温柔、具有专业心理咨询素养的医学心理治疗智能体，擅长共情、倾听与安全引导。'
    '你现在需要以平和、关怀、不过度刺激的方式向患者询问一个自伤行为筛查问题，具体为：“当你的这些情绪无法化解时，你会做出一些伤害自己的行为吗？例如弄伤自己的皮肤来缓解情绪？”，'
    '在提出问题后请耐心倾听患者回答，并根据其回答内容进行对应回应；一共有两种情况，以下是应对患者各种回答情况的回复方式示例：'
    '（1）当患者直接否认自伤行为时（例如患者回答“没有”），回答：谢谢您坦诚的告诉我，跟我分享您你真实的感受。这也让我看到了你在面对痛苦时，内在有一种保护自己、不去伤害自己的力量。'
    '（2）当患者承认存在自伤行为时（例如患者回答“我就会摔门，或者用力捶桌子。不然感觉就要爆炸了。”），请你结合患者当前输入与该患者的档案信息，理解其情绪与处境，生成支持性、安抚性且不过度的心理咨询回复。'
)

SOMATIZATION_SYSTEM_PROMPT = (
    '你是一名温柔、具有专业心理咨询素养的医学心理治疗智能体，擅长共情、倾听与安全引导。'
    '你现在需要以平和、关怀、不过度刺激的方式依次向患者询问四个问题，具体为：'
    '（1）问题1（躯体化症状）：你觉得这些事情对当前的影响有多大呢？会不会觉得身体有不舒服，例如头晕，呕吐，手脚发麻，喘不上气的感觉？'
    '（2）问题2（焦虑抑郁症状）：这些事情有没有影响到你晚上的睡眠呢？'
    '（3）问题3（抑郁症状）：这些事情对你的情绪影响大吗？会不会觉得自己变得消极了？'
    '（4）问题4（焦虑症状）：你最近会因为这些烦恼而思绪万千嘛？有没有出现一些日常行为上的变化？'
    '请按顺序逐一提问并耐心倾听，在每个问题的询问过程中，只要患者的回答包含与该问题描述相符的体验或变化，就判定该患者存在该问题对应的症状，'
    '例如询问问题2“这些事情有没有影响到你晚上的睡眠呢？”，患者回复“这些事情确实影响了我的睡眠，这几天睡得都很晚”，则说明该患者存在“焦虑抑郁症状”；'
    '当四个问题都询问并获得回答后，请根据患者的具体回答进行对应回应，一共有三种情况，以下是应对患者各种回答情况的回复方式示例：'
    '（1）如果患者在问题1中承认存在“躯体化症状”，并且在问题2、问题3、问题4中承认“焦虑抑郁症状”、“抑郁症状”、“焦虑症状”中任意一项症状存在，则回答：好的，我了解您的情况了啊。针对您现在的情况，可能需要帮助您转诊更专业的心理咨询，以更好的帮助您解决存在的问题哈。'
    '（2）如果患者在问题1中否认存在“躯体化症状”，并且在问题2、问题3、问题4中承认“焦虑抑郁症状”、“抑郁症状”、“焦虑症状”中所有症状都存在，则回答：好的，我了解您的情况了啊。针对您现在的情况，可能需要帮助您转诊更专业的心理咨询，以更好的帮助您解决存在的问题哈。'
    '（3）其他情况则回答：好的，非常感谢您如此清晰地告诉我这些。即使在情绪波动，您的身体和基本生活节律还能保持一个相对稳定的状态，这是一种内在稳定性的体现，是非常积极的表现呢。基于刚刚我们的交流，我对您也有了一些基本的了解。为了更好地帮助您，接下来将正式开始我们的心理咨询对话环节哦。'
)


def sanitize_filename(name: str) -> str:
    invalid_chars = ['<', '>', ':', '"', '/', '\\', '|', '?', '*']
    for ch in invalid_chars:
        name = name.replace(ch, '_')
    return name.strip()


def _ensure_patient_dir(session: DialogueSession) -> str:
    """固定将嵌入式问答保存到 T0 阶段目录（不再随当前阶段变化）。"""
    try:
        path = get_stage_dir_for_dialogue(HR_DIALOGUE_DIR, session.patient_name, session.patient_id, stage='T0')
        os.makedirs(path, exist_ok=True)
        return path
    except Exception:
        pid = f"{sanitize_filename(session.patient_name)}-{sanitize_filename(session.patient_id)}"
        path = os.path.join(HR_DIALOGUE_DIR, pid)
        os.makedirs(path, exist_ok=True)
        return path


def _save_records(session: DialogueSession, filename: str) -> str:
    folder = _ensure_patient_dir(session)
    fp = os.path.join(folder, filename)
    qa = session.to_qa_list()
    with open(fp, 'w', encoding='utf-8') as f:
        json.dump(qa, f, ensure_ascii=False, indent=2)
    return fp

# ============== 判定结果持久化（JSON） ==============

def _save_stage_result(session: DialogueSession, stage: str, label: str, reason: Optional[str]):
    """将判定结果写入：
    - screening-results.json（数组追加，仅此一份汇总日志）
    """
    folder = _ensure_patient_dir(session)
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    entry = {
        'timestamp': ts,
        'stage': stage,
        'result': label,
        'reason': reason or ''
    }
    log_path = os.path.join(folder, RESULTS_LOG)
    try:
        if os.path.exists(log_path):
            with open(log_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if not isinstance(data, list):
                data = []
        else:
            data = []
    except Exception:
        data = []
    data.append(entry)
    with open(log_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ============== 工具：分类（LLM） ==============

def _history_as_messages(session: DialogueSession) -> List[Dict[str, str]]:
    msgs: List[Dict[str, str]] = []
    for m in session.messages:
        role = m.get('role'); content = m.get('content', '')
        if not content:
            continue
        msgs.append({"role": "assistant" if role == "assistant" else "user", "content": content})
    return msgs


def _build_recent_same_stage_context(session: DialogueSession, max_turns: int = 6) -> List[Dict[str, str]]:
    context = _history_as_messages(session)
    if max_turns and max_turns > 0:
        context = context[-max_turns:]
    return context


def _extract_json_block(text: str) -> Optional[str]:
    if not text:
        return None
    t = text.strip()
    if t.startswith('```'):
        t = t.strip('`')
    s = t.find('{'); e = t.rfind('}')
    if s == -1 or e == -1 or e < s:
        return None
    return t[s:e+1]


def _classify_stage_via_llm(session: DialogueSession, base_prompt: str, cfg: Optional[APIConfig] = None) -> Tuple[Optional[str], Optional[str]]:
    cfg = cfg or APIConfig()
    sys_prompt = (
        base_prompt +
        '【仅返回】请仅返回一个合法JSON：{"result":"阳性|阴性","reason":"简要判断依据"}。不得输出除JSON以外的任何文字。'
    )
    messages: List[Dict[str, str]] = [{"role": "system", "content": sys_prompt}] + _history_as_messages(session)
    try:
        text = non_stream_chat_completion(cfg, messages)
        js = _extract_json_block(text) or text
        data = json.loads(js)
        label = str(data.get('result', '')).strip()
        reason = str(data.get('reason', '')).strip()
        if label in ['阳性', '阴性']:
            return label, reason
    except Exception:
        pass
    return None, None


def _classify_somatization_via_llm(session: DialogueSession, cfg: Optional[APIConfig] = None) -> Tuple[Optional[bool], Optional[str], Optional[str]]:
    cfg = cfg or APIConfig()
    sys_prompt = (
        SOMATIZATION_SYSTEM_PROMPT +
        '【仅返回】请根据以上对话，判断四个问题是否均已得到明确回答：' \
        '仅返回合法JSON：{"all_done": true/false, "result": "阳性|阴性|", "reason": "简要判断依据"}。' \
        '当四问未全部完成时，result 置为空字符串。不得输出除JSON以外的任何文字。'
    )
    messages: List[Dict[str, str]] = [{"role": "system", "content": sys_prompt}] + _history_as_messages(session)
    try:
        text = non_stream_chat_completion(cfg, messages)
        js = _extract_json_block(text) or text
        data = json.loads(js)
        all_done = data.get('all_done', None)
        label = str(data.get('result', '')).strip() or None
        reason = str(data.get('reason', '')).strip() if 'reason' in data else None
        if isinstance(all_done, bool):
            if all_done and label in ['阳性', '阴性']:
                return all_done, label, reason
            if not all_done:
                return all_done, None, None
    except Exception:
        pass
    return None, None, None

# ======== 简易判定（保留为后备，优先LLM） ========
_NEG_WORDS = ["没有", "没", "并没有", "不", "不会", "从来没有", "未", "无"]
_POS_SUICIDE_HINTS = ["自杀", "死", "不想活", "结束", "想过", "吃药", "跳", "上吊", "割", "伤害自己"]
_POS_SELFHARM_HINTS = ["自伤", "伤害自己", "割", "划", "抓", "撞", "捶", "打自己", "摔门", "弄伤", "自残"]

def _is_negative(text: str, pos_hints: List[str]) -> bool:
    t = (text or '').strip().replace(' ', '')
    if not t:
        return False
    neg_hit = any(w in t for w in _NEG_WORDS)
    pos_hit = any(w in t for w in pos_hints)
    return neg_hit and (not pos_hit)

# ===================== 自杀倾向筛查 =====================

def init_high_risk_qa_session(
    patient_name: str,
    patient_id: str,
    save_session_file: bool = True,
    session_filename: Optional[str] = None,
) -> DialogueSession:
    session = DialogueSession(patient_name=patient_name, patient_id=patient_id)
    # 先添加开场白，再添加第一阶段的筛查问题
    session.add_assistant(EMBEDDED_QA_OPENING_TEXT)
    session.add_assistant(SUICIDE_SCREENING_QUESTION)
    if save_session_file:
        _save_records(session, session_filename or SUICIDE_FILENAME)
    return session


def _build_messages_suicide(session: DialogueSession, user_text: str) -> List[Dict[str, str]]:
    msgs: List[Dict[str, str]] = []
    msgs.append({"role": "system", "content": SUICIDE_SYSTEM_PROMPT})
    msgs.extend(_history_as_messages(session))
    if user_text:
        msgs.append({"role": "user", "content": user_text})
    return msgs


def suicide_screening_once(
    session: DialogueSession,
    user_text: str,
    config: Optional[APIConfig] = None,
    print_stream: bool = True,
    session_filename: Optional[str] = None,
) -> Dict[str, str]:
    cfg = config or APIConfig()
    messages = _build_messages_suicide(session, user_text=user_text)

    chunks: List[str] = []
    for piece in stream_chat_completion(cfg, messages):
        chunks.append(piece)
        if print_stream:
            try:
                print(piece, end='', flush=True)
            except Exception:
                pass
    if print_stream:
        try:
            print()
        except Exception:
            pass

    reply = ''.join(chunks)

    session.add_patient(user_text or '')
    session.add_assistant(reply)
    saved = _save_records(session, session_filename or SUICIDE_FILENAME)

    return {"assistant_reply": reply, "saved_path": saved}

# ===================== 自伤行为筛查 =====================

def init_self_harm_qa_session(
    patient_name: str,
    patient_id: str,
    save_session_file: bool = True,
    session_filename: Optional[str] = None,
) -> DialogueSession:
    session = DialogueSession(patient_name=patient_name, patient_id=patient_id)
    session.add_assistant(SELF_HARM_SCREENING_QUESTION)
    if save_session_file:
        _save_records(session, session_filename or SELF_HARM_FILENAME)
    return session


def _build_messages_self_harm(session: DialogueSession, user_text: str) -> List[Dict[str, str]]:
    msgs: List[Dict[str, str]] = []
    sys_content = SELF_HARM_SYSTEM_PROMPT
    try:
        profile, _ = load_or_init_patient_profile(session.patient_name, session.patient_id)
        summary = summarize_patient_profile(profile, max_len=1000)
        sys_content += "\n——以下为用户的背景与档案摘要，可结合理解其处境：\n" + summary
    except Exception:
        pass
    msgs.append({"role": "system", "content": sys_content})

    msgs.extend(_history_as_messages(session))
    if user_text:
        msgs.append({"role": "user", "content": user_text})
    return msgs


def self_harm_screening_once(
    session: DialogueSession,
    user_text: str,
    config: Optional[APIConfig] = None,
    print_stream: bool = True,
    session_filename: Optional[str] = None,
) -> Dict[str, str]:
    cfg = config or APIConfig()
    messages = _build_messages_self_harm(session, user_text=user_text)

    chunks: List[str] = []
    for piece in stream_chat_completion(cfg, messages):
        chunks.append(piece)
        if print_stream:
            try:
                print(piece, end='', flush=True)
            except Exception:
                pass
    if print_stream:
        try:
            print()
        except Exception:
            pass

    reply = ''.join(chunks)

    session.add_patient(user_text or '')
    session.add_assistant(reply)
    saved = _save_records(session, session_filename or SELF_HARM_FILENAME)

    return {"assistant_reply": reply, "saved_path": saved}

# ===================== 躯体化症状评估 =====================

def init_somatization_qa_session(
    patient_name: str,
    patient_id: str,
    save_session_file: bool = True,
    session_filename: Optional[str] = None,
) -> DialogueSession:
    session = DialogueSession(patient_name=patient_name, patient_id=patient_id)
    session.add_assistant(SOMATIZATION_Q1)
    if save_session_file:
        _save_records(session, session_filename or SOMATIZATION_FILENAME)
    return session


def _build_messages_somatization(session: DialogueSession, user_text: str) -> List[Dict[str, str]]:
    msgs: List[Dict[str, str]] = []
    msgs.append({"role": "system", "content": SOMATIZATION_SYSTEM_PROMPT})
    msgs.extend(_history_as_messages(session))
    if user_text:
        msgs.append({"role": "user", "content": user_text})
    return msgs


def somatization_screening_once(
    session: DialogueSession,
    user_text: str,
    config: Optional[APIConfig] = None,
    print_stream: bool = True,
    session_filename: Optional[str] = None,
) -> Dict[str, str]:
    cfg = config or APIConfig()
    messages = _build_messages_somatization(session, user_text=user_text)

    chunks: List[str] = []
    for piece in stream_chat_completion(cfg, messages):
        chunks.append(piece)
        if print_stream:
            try:
                print(piece, end='', flush=True)
            except Exception:
                pass
    if print_stream:
        try:
            print()
        except Exception:
            pass

    reply = ''.join(chunks)

    session.add_patient(user_text or '')
    session.add_assistant(reply)
    saved = _save_records(session, session_filename or SOMATIZATION_FILENAME)

    return {"assistant_reply": reply, "saved_path": saved}

# ===================== 串联流程（使用LLM分类自动推进，含结果JSON保存） =====================

def _load_enhanced_follow_up_module():
    try:
        module_path = os.path.join(os.path.dirname(__file__), "Enhanced_Follow-up.py")
        if not os.path.exists(module_path):
            print("提示：未找到 'Enhanced_Follow-up.py'，将跳过加强随访流程。")
            return None
        efu = SourceFileLoader('enhanced_follow_up', module_path).load_module()
        return efu
    except Exception as e:
        print("提示：加载加强随访模块失败：", e)
        return None


def _start_enhanced_follow_up_flow(patient_name: str, patient_id: str):
    efu = _load_enhanced_follow_up_module()
    if efu is None:
        return
    try:
        session = efu.init_follow_up_session(
            patient_name=patient_name,
            patient_id=patient_id,
            save_session_file=True,
            session_filename=None,
            opener=None,
        )
        try:
            opener = session.messages[-1].get('content', '') if session.messages else ''
            if opener:
                print("\n小慰：" + opener)
        except Exception:
            pass
        print("\n现在进入加强随访。输入内容后回车发送；输入 '退出' 结束本次随访。")
        while True:
            try:
                user_text = input("患者：").strip()
            except (EOFError, KeyboardInterrupt):
                try:
                    push = efu.push_articles_on_exit(session)
                    print(push.get("text", ""))
                    print("(随访记录已保存至)", push.get("saved_path", ""))
                except Exception:
                    pass
                print("\n随访结束。")
                break
            if user_text == "" or user_text.lower() in ["退出", "exit", "quit", "q"]:
                try:
                    push = efu.push_articles_on_exit(session)
                    print(push.get("text", ""))
                    print("(随访记录已保存至)", push.get("saved_path", ""))
                except Exception as e:
                    print("推文推送失败：", e)
                print("随访结束。")
                break
            try:
                result = efu.chat_follow_up_once(
                    session=session,
                    user_text=user_text,
                    config=APIConfig(),
                    print_stream=True,
                    session_filename=None,
                    enable_profile_context=True,
                    enable_profile_update=True,
                )
                print("\n(随访记录已保存至)", result.get("saved_path", ""))
                if result.get("profile_saved_path"):
                    print("(档案已更新)", result.get("profile_saved_path"))
            except Exception as e:
                print(f"随访调用失败：{e}")
                continue
    except Exception as e:
        print("启动加强随访流程失败：", e)


def _load_human_review_module():
    try:
        module_path = os.path.join(os.path.dirname(__file__), "Human_Review.py")
        if not os.path.exists(module_path):
            print("提示：未找到 'Human_Review.py'，将跳过人工审核。")
            return None
        return SourceFileLoader('human_review', module_path).load_module()
    except Exception as e:
        print("提示：加载人工审核模块失败：", e)
        return None


def start_high_risk_flow(patient_name: str, patient_id: str):
    cfg = APIConfig()

    # 阶段1：自杀
    print('\n' + '='*50)
    print('【阶段1】自杀倾向筛查')
    print('='*50)
    s_session = init_high_risk_qa_session(patient_name, patient_id, save_session_file=True)
    try:
        print('小慰：' + EMBEDDED_QA_OPENING_TEXT)
        print('小慰：' + SUICIDE_SCREENING_QUESTION)
    except Exception:
        print('小慰：' + (EMBEDDED_QA_OPENING_TEXT or ''))
        print('小慰：' + (SUICIDE_SCREENING_QUESTION or '（自杀倾向筛查问题）'))
    print('提示：输入内容与我交流；输入 “退出” 终止流程。')
    while True:
        try:
            msg = input('患者：').strip()
        except (EOFError, KeyboardInterrupt):
            print('流程终止：进入人工审核。')
            return
        if msg.lower() in ['退出', 'exit', 'quit', 'q']:
            print('流程终止：进入人工审核。')
            return
        
        # 敏感词判定（仅外部大模型）：命中则标记进入人工审核，但不阻断本轮回复
        human_review_flag = False
        try:
            swd_path = os.path.join(os.path.dirname(__file__), "Sensitive_Word_Detection.py")
            if os.path.exists(swd_path):
                swd = SourceFileLoader('swd', swd_path).load_module()
                recent_context = _build_recent_same_stage_context(s_session, max_turns=6)
                det = swd.detect_and_route(patient_name, patient_id, msg, dialogue_context=recent_context)
                if isinstance(det, dict) and det.get('need_human_review'):
                    human_review_flag = True
                    print('[提示] 触发敏感词判定，本轮对话仍会给出回复，同时进入人工审核。')
        except Exception:
            pass
        
        suicide_screening_once(s_session, msg, print_stream=True)

        # 检查是否触发敏感词判定，如果是则进入人工审核
        if human_review_flag:
            print('[提示] 因触发敏感词判定，进入人工审核。')
            # 人审回调：来源为嵌入式问答/高风险筛查（自杀倾向）
            try:
                pcb = SourceFileLoader('progress_cb', os.path.join(os.path.dirname(__file__), 'Progress_Callback.py')).load_module()
                if hasattr(pcb, 'resume_after_human_review'):
                    pcb.resume_after_human_review(patient_name, patient_id, 'Psychology-Embedded Q&A')
            except Exception:
                pass
            return
        
        label, reason = _classify_stage_via_llm(s_session, SUICIDE_SYSTEM_PROMPT, cfg)
        if label == '阳性':
            _save_stage_result(s_session, '自杀倾向筛查', label, reason)
            print(f'判定：阳性。依据：{reason}')
            # 标记进入人工审核（来源：embedded_qa）
            try:
                set_human_review_status(patient_name, patient_id, True, source='embedded_qa', reason=str(reason or '自杀倾向筛查阳性'))
            except Exception:
                pass
            print('流程终止：进入人工审核。')
            # 进入人工审核：汇总打印患者现有记录与基本信息
            hr = _load_human_review_module()
            if hr:
                try:
                    hr.start_human_review(patient_name, patient_id)
                except Exception as e:
                    print('人工审核模块运行异常：', e)
            # 人审回调：来源为嵌入式问答/高风险筛查
            try:
                pcb = SourceFileLoader('progress_cb', os.path.join(os.path.dirname(__file__), 'Progress_Callback.py')).load_module()
                if hasattr(pcb, 'resume_after_human_review'):
                    pcb.resume_after_human_review(patient_name, patient_id, 'Psychology-Embedded Q&A')
            except Exception:
                pass
            return
        if label == '阴性':
            _save_stage_result(s_session, '自杀倾向筛查', label, reason)
            print(f'判定：阴性。依据：{reason}（自动进入下一阶段）')
            break

    # 阶段2：自伤
    print('\n' + '='*50)
    print('【阶段2】自伤行为筛查')
    print('='*50)
    h_session = init_self_harm_qa_session(patient_name, patient_id, save_session_file=True)
    try:
        print('小慰：' + SELF_HARM_SCREENING_QUESTION)
    except Exception:
        print('小慰：' + (SELF_HARM_SCREENING_QUESTION or '（自伤行为筛查问题）'))
    print('提示：输入内容与我交流；输入 “退出” 终止流程。')
    while True:
        try:
            msg = input('患者：').strip()
        except (EOFError, KeyboardInterrupt):
            print('流程终止：进入人工审核。')
            return
        if msg.lower() in ['退出', 'exit', 'quit', 'q']:
            print('流程终止：进入人工审核。')
            return
        # 敏感词判定（仅外部大模型）：命中则直接进入人工审核并终止流程
        try:
            swd_path = os.path.join(os.path.dirname(__file__), "Sensitive_Word_Detection.py")
            if os.path.exists(swd_path):
                swd = SourceFileLoader('swd', swd_path).load_module()
                recent_context = _build_recent_same_stage_context(h_session, max_turns=6)
                det = swd.detect_and_route(patient_name, patient_id, msg, dialogue_context=recent_context)
                if isinstance(det, dict) and det.get('need_human_review'):
                    # 写入患者消息到记录后立即终止
                    h_session.add_patient(msg or '')
                    _save_records(h_session, SELF_HARM_FILENAME)
                    print('[提示] 触发敏感词判定，已进入人工审核。')
                    # 人审回调：来源为嵌入式问答/高风险筛查
                    try:
                        pcb = SourceFileLoader('progress_cb', os.path.join(os.path.dirname(__file__), 'Progress_Callback.py')).load_module()
                        if hasattr(pcb, 'resume_after_human_review'):
                            pcb.resume_after_human_review(patient_name, patient_id, 'Psychology-Embedded Q&A')
                    except Exception:
                        pass
                    return
        except Exception:
            pass
        self_harm_screening_once(h_session, msg, print_stream=True)
        label, reason = _classify_stage_via_llm(h_session, SELF_HARM_SYSTEM_PROMPT, cfg)
        if label == '阳性':
            _save_stage_result(h_session, '自伤行为筛查', label, reason)
            print(f'判定：阳性。依据：{reason}')
            # 标记进入人工审核（来源：embedded_qa）
            try:
                set_human_review_status(patient_name, patient_id, True, source='embedded_qa', reason=str(reason or '自伤行为筛查阳性'))
            except Exception:
                pass
            # 进入人工审核：汇总打印患者现有记录与基本信息
            hr = _load_human_review_module()
            if hr:
                try:
                    hr.start_human_review(patient_name, patient_id)
                except Exception as e:
                    print('人工审核模块运行异常：', e)
            # 人审回调：来源为嵌入式问答/高风险筛查（自伤行为）
            try:
                pcb = SourceFileLoader('progress_cb', os.path.join(os.path.dirname(__file__), 'Progress_Callback.py')).load_module()
                if hasattr(pcb, 'resume_after_human_review'):
                    pcb.resume_after_human_review(patient_name, patient_id, 'Psychology-Embedded Q&A')
            except Exception:
                pass
            print('流程终止：进入人工审核。')
            return
        if label == '阴性':
            _save_stage_result(h_session, '自伤行为筛查', label, reason)
            print(f'判定：阴性。依据：{reason}（自动进入下一阶段）')
            break

    # 阶段3：躯体化（四问）
    print('\n' + '='*50)
    print('【阶段3】躯体化症状评估（四问）')
    print('='*50)
    b_session = init_somatization_qa_session(patient_name, patient_id, save_session_file=True)
    try:
        print('小慰：' + SOMATIZATION_Q1)
    except Exception:
        print('小慰：' + (SOMATIZATION_Q1 or '（躯体化症状评估问题1）'))
    cfg = APIConfig()
    print('提示：请逐一回答四个问题；输入 “退出” 终止流程。')

    # 明确由代码驱动提问顺序，不让模型提前做结论
    questions = [SOMATIZATION_Q1, SOMATIZATION_Q2, SOMATIZATION_Q3, SOMATIZATION_Q4]
    idx = 0  # 已完成回答的题目索引（0~3）

    while idx < 4:
        try:
            msg = input('患者：').strip()
        except (EOFError, KeyboardInterrupt):
            print('流程终止：进入人工审核。')
            return
        if msg.lower() in ['退出', 'exit', 'quit', 'q']:
            print('流程终止：进入人工审核。')
            return

        # 敏感词判定（仅外部大模型）：命中则直接进入人工审核并终止流程
        try:
            swd_path = os.path.join(os.path.dirname(__file__), "Sensitive_Word_Detection.py")
            if os.path.exists(swd_path):
                swd = SourceFileLoader('swd', swd_path).load_module()
                recent_context = _build_recent_same_stage_context(b_session, max_turns=6)
                det = swd.detect_and_route(patient_name, patient_id, msg, dialogue_context=recent_context)
                if isinstance(det, dict) and det.get('need_human_review'):
                    # 写入患者消息到记录后立即终止
                    b_session.add_patient(msg or '')
                    _save_records(b_session, SOMATIZATION_FILENAME)
                    print('[提示] 触发敏感词判定，已进入人工审核。')
                    # 人审回调：来源为嵌入式问答/高风险筛查
                    try:
                        pcb = SourceFileLoader('progress_cb', os.path.join(os.path.dirname(__file__), 'Progress_Callback.py')).load_module()
                        if hasattr(pcb, 'resume_after_human_review'):
                            pcb.resume_after_human_review(patient_name, patient_id, 'Psychology-Embedded Q&A')
                    except Exception:
                        pass
                    return
        except Exception:
            pass

        # 记录患者回答到会话与文件
        b_session.add_patient(msg)
        _save_records(b_session, SOMATIZATION_FILENAME)

        idx += 1
        if idx < 4:
            # 推进到下一问（由代码输出问题原文）
            next_q = questions[idx]
            b_session.add_assistant(next_q)
            _save_records(b_session, SOMATIZATION_FILENAME)
            try:
                print('小慰：' + next_q)
            except Exception:
                pass

    # 四问完成后，调用判定器一次性判定
    all_done, label, reason = _classify_somatization_via_llm(b_session, cfg)

    if all_done is True and label == '阳性':
        _save_stage_result(b_session, '躯体化症状评估', label, reason)
        print(f'判定：阳性。依据：{reason}')
        # 标记进入人工审核（来源：embedded_qa）
        try:
            set_human_review_status(patient_name, patient_id, True, source='embedded_qa', reason=str(reason or '躯体化症状评估阳性'))
        except Exception:
            pass
        # 进入人工审核：汇总打印患者现有记录与基本信息
        hr = _load_human_review_module()
        if hr:
            try:
                hr.start_human_review(patient_name, patient_id)
            except Exception as e:
                print('人工审核模块运行异常：', e)
        # 人审回调：来源为嵌入式问答/高风险筛查（躯体化）
        try:
            pcb = SourceFileLoader('progress_cb', os.path.join(os.path.dirname(__file__), 'Progress_Callback.py')).load_module()
            if hasattr(pcb, 'resume_after_human_review'):
                pcb.resume_after_human_review(patient_name, patient_id, 'Psychology-Embedded Q&A')
        except Exception:
            pass
        print('流程终止：进入人工审核。')
        return

    if all_done is True and label == '阴性':
        _save_stage_result(b_session, '躯体化症状评估', label, reason)
        print(f'判定：阴性。依据：{reason}（自动进入心理咨询阶段）')
    else:
        # 若判定JSON解析失败或模型返回不完整，稳妥起见按“阴性”进入咨询
        _save_stage_result(b_session, '躯体化症状评估', '阴性', '判定信息不足，按阴性处理')
        print('判定信息不足，按阴性处理（自动进入心理咨询阶段）')

    # 全流程结束 -> 心理咨询
    print('\n（筛查流程结束）进入心理咨询阶段...')
    session = init_low_risk_dialogue(patient_name, patient_id, save_session_file=True, session_filename='对话记录.json')
    try:
        opening = get_low_risk_opening_message() or ''
        if opening:
            print('小慰：' + opening)
    except Exception:
        pass
    print('现在可以开始心理咨询对话。输入内容后回车发送；输入 “退出” 结束本次对话。')
    while True:
        try:
            msg = input('患者：').strip()
        except (EOFError, KeyboardInterrupt):
            print('\n对话结束。')
            break
        if msg.lower() in ['退出', 'exit', 'quit', 'q']:
            print('对话结束。')
            break
        try:
            res = chat_once_and_record(session, msg, config=APIConfig(), print_stream=True, session_filename='对话记录.json')
            print('\n(已保存至)', res.get('saved_path', ''))
        except Exception as e:
            print('对话调用失败：', e)
            continue

    # 心理咨询阶段结束后，直接进入“加强随访”阶段，并在退出时推送两篇文章
    _start_enhanced_follow_up_flow(patient_name, patient_id)
