# -*- coding: utf-8 -*-
"""
Progress Callback —— 人审回调与分流

目标：在“人工审核”阶段结束后，根据人工判断：
- 若允许继续使用智能体：
  - 情况 A（来自“嵌入式问答/高风险筛查”触发人工审核）：
    立即转入“低风险组”的处理流程（马上开始心理咨询），保存目录遵循“当前阶段+1”。
  - 情况 B（来自“心理咨询 / 加强随访 / 专业转诊”因敏感词触发人工审核）：
    回到触发人工审核的“当前步骤”继续对话：
      * 心理咨询：继续心理咨询（保存目录=当前阶段+1）
      * 加强随访：继续加强随访（保存目录=当前阶段+1，退出时推送按轮次）
      * 专业转诊：继续专业转诊（Professional Referral Records/{姓名-编号}/）
- 若不允许继续：直接进入“专业转诊”并结束。

用法：
from Progress_Callback import resume_after_human_review
resume_after_human_review("张三", "AB12CD34", source_module="Psychology-Embedded Q&A")

source_module 取值建议（大小写不敏感，做了宽松匹配）：
- "Psychology-Embedded Q&A" / "embedded_qa" / "high_risk"
- "psychological_counseling_dialogue" / "counseling" / "psychological counseling"
- "Enhanced Follow-up" / "follow_up" / "efu"
- "Professional Referral" / "referral"
"""
from __future__ import annotations

import os
from importlib.machinery import SourceFileLoader

# 审核状态持久化
try:
    from treatment_progress import set_human_review_status
except Exception:
    set_human_review_status = None  # type: ignore


def _norm(src: str) -> str:
    s = (src or '').strip().lower()
    mapping = {
        'psychology-embedded q&a': 'embedded',
        'embedded_qa': 'embedded',
        'high_risk': 'embedded',
        'hrqa': 'embedded',
        'psychological_counseling_dialogue': 'counseling',
        'psychological counseling': 'counseling',
        'counseling': 'counseling',
        'enhanced follow-up': 'follow_up',
        'follow_up': 'follow_up',
        'efu': 'follow_up',
        'professional referral': 'referral',
        'referral': 'referral',
    }
    return mapping.get(s, s)


def _ask_allow_continue() -> bool:
    print("\n=== 人工审核结果确认 ===")
    while True:
        ans = input("是否允许该患者继续使用智能体进行心理治疗？(y/n)：").strip().lower()
        if ans in ['y', 'yes', '是', 'yess']:
            return True
        if ans in ['n', 'no', '否']:
            return False
        print("请输入 y 或 n。")


def _start_low_risk_dialog_flow(name: str, pid: str):
    try:
        risk_mod = SourceFileLoader('risk_identification', os.path.join(os.path.dirname(__file__), 'Risk_Identification.py')).load_module()
        if hasattr(risk_mod, '_start_low_risk_dialog_flow'):
            risk_mod._start_low_risk_dialog_flow(name, pid)
        else:
            print('[提示] 未找到低风险对话入口 _start_low_risk_dialog_flow。')
    except Exception as e:
        print('[提示] 启动低风险对话失败：', e)


def _resume_follow_up(name: str, pid: str):
    try:
        efu = SourceFileLoader('enhanced_follow_up', os.path.join(os.path.dirname(__file__), 'Enhanced_Follow-up.py')).load_module()
        # 进入随访会话并循环，直至用户退出
        session = efu.init_follow_up_session(name, pid, save_session_file=True)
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
                    config=None,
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
        print('[提示] 启动加强随访失败：', e)


def _resume_professional_referral(name: str, pid: str):
    try:
        pref = SourceFileLoader('professional_referral', os.path.join(os.path.dirname(__file__), 'Professional_Referral.py')).load_module()
        if hasattr(pref, 'run_professional_referral'):
            pref.run_professional_referral(name, pid)
        else:
            print('[提示] 未找到专业转诊入口 run_professional_referral。')
    except Exception as e:
        print('[提示] 启动专业转诊失败：', e)


def _resume_counseling(name: str, pid: str):
    # 直接沿用低风险对话入口（等价于继续心理咨询阶段）
    _start_low_risk_dialog_flow(name, pid)


def plan_next_after_human_review(allow: bool, source_module: str) -> str:
    """纯后端规划函数：根据是否允许继续与来源模块，给出下一步页面标识。
    返回：'psychological' | 'followup' | 'referral'
    """
    src = _norm(source_module)
    if not allow:
        return 'referral'
    if src == 'embedded':
        return 'psychological'
    if src == 'counseling':
        return 'psychological'
    if src == 'follow_up':
        return 'followup'
    if src == 'referral':
        return 'referral'
    return 'psychological'


def resume_after_human_review(patient_name: str, patient_id: str, source_module: str) -> None:
    """人审回调：根据人工审核意见与触发来源恢复流程或转诊。

    参数：
    - patient_name, patient_id：患者身份
    - source_module：触发人工审核的来源模块（字符串，大小写不敏感）。
    """
    allow = _ask_allow_continue()
    next_page = plan_next_after_human_review(allow, source_module)

    # 清除“正在人工审核”状态（无论何种决策）
    try:
        if set_human_review_status:
            set_human_review_status(patient_name, patient_id, False)
    except Exception:
        pass

    if next_page == 'referral':
        print("\n[人审结果] 不允许继续使用智能体 → 进入专业转诊。")
        _resume_professional_referral(patient_name, patient_id)
        return

    if next_page == 'followup':
        print("\n[回退] 来自加强随访 → 继续随访")
        _resume_follow_up(patient_name, patient_id)
        return

    # 其余均进入/继续心理咨询
    if next_page == 'psychological':
        if _norm(source_module) == 'embedded':
            print("\n[回退] 来自高风险筛查 → 直接进入低风险流程（心理咨询）")
            _start_low_risk_dialog_flow(patient_name, patient_id)
        else:
            print("\n[回退] 来自心理咨询 → 继续心理咨询")
            _resume_counseling(patient_name, patient_id)
        return

    # 未识别来源时的兜底策略：默认回到心理咨询
    print("\n[回退] 未识别来源模块，默认继续心理咨询。")
    _resume_counseling(patient_name, patient_id)

