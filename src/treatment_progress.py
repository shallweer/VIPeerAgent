# -*- coding: utf-8 -*-
"""
治疗阶段与目录管理模块（Patient Treatment Progress）

职责：
- 为每位患者维护一个阶段进度 JSON：Patient Treatment Progress/{姓名-编号}.json
- 统一在各数据根目录下，为患者创建 “{姓名-编号}/{T?阶段}” 的阶段化目录结构：
  - Completed Questionnaires：T0-T4
  - Psychological Counseling Dialogue Records：T1-T4
  - Enhanced Follow-up Records：T1-T4
  - Psychology-Embedded Q&A Records：T1-T4
  - Professional Referral Records：仅 {姓名-编号} 不分阶段
- 提供工具函数：读取/设置当前阶段、获取阶段目录、初始化结构

阶段定义：T0, T1, T2, T3, T4
阶段文件夹命名："T0阶段" ... "T4阶段"
"""
from __future__ import annotations

import os
import json
from typing import Tuple, Dict, Optional
from datetime import datetime, timedelta

STAGES = ["T0", "T1", "T2", "T3", "T4"]
DIALOGUE_STAGES = ["T0", "T1", "T2", "T3", "T4"]

# 根目录常量
PTP_DIR = 'Patient_Treatment_Progress'
CQ_DIR = 'Completed_Questionnaires'
PCD_DIR = 'Psychological_Counseling_Dialogue_Records'
EFU_DIR = 'Enhanced_Follow-up_Records'
PEQ_DIR = 'Psychology-Embedded_Q&A_Records'
PR_DIR = 'Professional_Referral_Records'


def sanitize_filename(name: str) -> str:
    for ch in ['<', '>', ':', '"', '/', '\\', '|', '?', '*']:
        name = name.replace(ch, '_')
    return name.strip()


def patient_key(name: str, pid: str) -> str:
    return f"{sanitize_filename(name)}-{sanitize_filename(pid)}"


def _ensure_dir(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path

# ====== 上次进行到的流程（用于断点续做） ======

def set_last_flow(name: str, pid: str, *, module: str, stage: Optional[str] = None, questionnaire: Optional[str] = None, substage: Optional[str] = None) -> str:
    # 只在文件存在时更新，不要自动创建（避免重建已删除的患者）
    path = progress_json_path(name, pid)
    if not os.path.exists(path):
        return path
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        return path
    
    data['last_flow'] = {
        'module': str(module),           # questionnaire | psychological | followup | qa | referral | stage
        'stage': stage or data.get('current_stage', 'T0'),
        'questionnaire': questionnaire or '',
        'substage': substage or '',
        'ts': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


def get_last_flow(name: str, pid: str) -> Dict:
    # 只在文件存在时读取，不要自动创建
    path = progress_json_path(name, pid)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        return {}
    lf = data.get('last_flow') or {}
    return lf if isinstance(lf, dict) else {}
    lf = data.get('last_flow') or {}
    return lf if isinstance(lf, dict) else {}


def clear_last_flow(name: str, pid: str) -> str:
    data, path = init_progress_if_absent(name, pid)
    data['last_flow'] = {}
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


def stage_folder_name(stage: str) -> str:
    return f"{stage}阶段"


def progress_json_path(name: str, pid: str) -> str:
    _ensure_dir(PTP_DIR)
    return os.path.join(PTP_DIR, f"{patient_key(name, pid)}.json")


def init_progress_if_absent(name: str, pid: str, default_stage: str = "T0") -> Tuple[Dict, str]:
    path = progress_json_path(name, pid)
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict) and data.get('current_stage') in STAGES:
                # 补齐缺失字段（如 followup_push_count、人工审核状态）
                changed = False
                if 'followup_push_count' not in data:
                    data['followup_push_count'] = 0
                    changed = True
                if 'in_human_review' not in data:
                    data['in_human_review'] = False
                    changed = True
                if 'human_review_meta' not in data:
                    data['human_review_meta'] = {
                        'source': '',      # 触发来源：sensitive_word / embedded_qa / counseling / follow_up / referral
                        'reason': '',      # 简要原因
                        'risk_level': '',  # 触发风险等级：L1 / L2 / L3 / None
                        'since': ''        # 进入人工审核的时间戳
                    }
                    changed = True
                if 'last_flow' not in data:
                    data['last_flow'] = {}
                    changed = True
                if 'article_push_payload' not in data:
                    data['article_push_payload'] = {}
                    changed = True
                if 'status' not in data:
                    data['status'] = 'ongoing'
                    changed = True
                if 'finish_reason' not in data:
                    data['finish_reason'] = ''
                    changed = True
                if 'timeline' not in data:
                    data['timeline'] = {}
                    changed = True
                if 'current_flow_module' not in data:
                    data['current_flow_module'] = ''
                    changed = True
                if 'current_flow_stage' not in data:
                    data['current_flow_stage'] = ''
                    changed = True

                if changed:
                    with open(path, 'w', encoding='utf-8') as wf:
                        json.dump(data, wf, ensure_ascii=False, indent=2)
                return data, path
        except Exception:
            pass
    # 初始化
    data = {
        "patient": str(name),
        "id": str(pid),
        "current_stage": default_stage if default_stage in STAGES else "T0",
        "history": [
            {"stage": default_stage if default_stage in STAGES else "T0", "set_at": datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
        ],
        "followup_push_count": 0,  # 已推送次数（0..4）
        "article_push_payload": {},  # 文章推送页恢复所需的payload（push_text/urls/display_stage/hide_end_button等）
        "status": "ongoing",        # overall status: ongoing | finished
        "finish_reason": "",        # completed | referral 等
        "in_human_review": False,
        "human_review_meta": {
            'source': '',
            'reason': '',
            'risk_level': '',
            'since': ''
        },
        "timeline": {},
        "current_flow_module": "",
        "current_flow_stage": ""
    }
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return data, path


def get_current_stage(name: str, pid: str) -> str:
    data, _ = init_progress_if_absent(name, pid, default_stage="T0")
    stage = str(data.get('current_stage', 'T0'))
    return stage if stage in STAGES else "T0"


def set_current_stage(name: str, pid: str, stage: str) -> Tuple[str, str]:
    if stage not in STAGES:
        raise ValueError("非法阶段：应为 T0-T4")
    data, path = init_progress_if_absent(name, pid)
    data['current_stage'] = stage
    hist = data.get('history')
    if not isinstance(hist, list):
        hist = []
    hist.append({"stage": stage, "set_at": datetime.now().strftime('%Y-%m-%d %H:%M:%S')})
    data['history'] = hist
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return stage, path


def ensure_patient_stage_structure(name: str, pid: str) -> Dict[str, str]:
    """为该患者在各根目录下初始化阶段子目录结构。
    返回每个根目录下患者目录的路径。
    """
    key = patient_key(name, pid)
    # Completed Questionnaires - T0~T4
    cq_patient = _ensure_dir(os.path.join(CQ_DIR, key))
    for s in STAGES:
        _ensure_dir(os.path.join(cq_patient, stage_folder_name(s)))

    # Dialogues - T0~T4（心理咨询从T0开始，随访和嵌入式问答从T1开始）
    pcd_patient = _ensure_dir(os.path.join(PCD_DIR, key))
    for s in DIALOGUE_STAGES:
        _ensure_dir(os.path.join(pcd_patient, stage_folder_name(s)))

    # 随访和嵌入式问答仍然从T1开始
    efu_patient = _ensure_dir(os.path.join(EFU_DIR, key))
    for s in ["T1", "T2", "T3", "T4"]:
        _ensure_dir(os.path.join(efu_patient, stage_folder_name(s)))

    peq_patient = _ensure_dir(os.path.join(PEQ_DIR, key))
    for s in ["T1", "T2", "T3", "T4"]:
        _ensure_dir(os.path.join(peq_patient, stage_folder_name(s)))

    # Professional Referral - no stages
    pr_patient = _ensure_dir(os.path.join(PR_DIR, key))

    return {
        'cq_patient': cq_patient,
        'pcd_patient': pcd_patient,
        'efu_patient': efu_patient,
        'peq_patient': peq_patient,
        'pr_patient': pr_patient,
    }


def get_stage_dir_for_questionnaire(name: str, pid: str, stage: Optional[str] = None) -> str:
    s = stage or get_current_stage(name, pid)
    if s not in STAGES:
        s = 'T0'
    ensure_patient_stage_structure(name, pid)
    return os.path.join(CQ_DIR, patient_key(name, pid), stage_folder_name(s))


def get_stage_dir_for_dialogue(base_dir: str, name: str, pid: str, stage: Optional[str] = None) -> str:
    s = stage or get_current_stage(name, pid)
    # 对话允许 T0-T4；若当前阶段不在范围内，则默认使用 T0
    if s not in DIALOGUE_STAGES:
        s = 'T0'
    ensure_patient_stage_structure(name, pid)
    return os.path.join(base_dir, patient_key(name, pid), stage_folder_name(s))

# ===== 随访推送计数（用于控制第1~4次推送） =====

def get_followup_push_count(name: str, pid: str) -> int:
    data, path = init_progress_if_absent(name, pid)
    try:
        return int(data.get('followup_push_count', 0))
    except Exception:
        return 0


def increment_followup_push_count(name: str, pid: str) -> int:
    data, path = init_progress_if_absent(name, pid)
    try:
        cnt = int(data.get('followup_push_count', 0))
    except Exception:
        cnt = 0
    cnt = cnt + 1
    if cnt > 4:
        cnt = 4
    data['followup_push_count'] = cnt
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return cnt

# ===== 人工审核状态管理 =====

def get_human_review_status(name: str, pid: str) -> tuple:
    """返回 (in_human_review: bool, meta: dict)"""
    data, path = init_progress_if_absent(name, pid)
    in_review = bool(data.get('in_human_review', False))
    meta = data.get('human_review_meta') or {}
    if not isinstance(meta, dict):
        meta = {}
    return in_review, meta


def set_human_review_status(name: str, pid: str, in_review: bool, *, source: Optional[str] = None, reason: Optional[str] = None, risk_level: Optional[str] = None) -> str:
    """设置人工审核状态；返回写入的JSON路径。
    - in_review=True 时：更新 meta.source, meta.reason, meta.risk_level，并写入 since=当前时间
    - in_review=False 时：将 since 置空；source/reason/risk_level 保留最近一次记录以便追溯
    """
    from datetime import datetime
    data, path = init_progress_if_absent(name, pid)
    data['in_human_review'] = bool(in_review)
    meta = data.get('human_review_meta') or {}
    if not isinstance(meta, dict):
        meta = {}
    if in_review:
        if source is not None:
            meta['source'] = str(source)
        if reason is not None:
            meta['reason'] = str(reason)
        if risk_level is not None:
            meta['risk_level'] = str(risk_level)
        meta['since'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    else:
        # 清空进入时间
        meta['since'] = ''
    data['human_review_meta'] = meta
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


# ===== 治疗流程时间锁 =====

FLOW_RULES = {
    ('T0', 'questionnaire'): {'next_stage': 'T0', 'next_module': 'consultation', 'delay_days': 0},
    ('T0', 'consultation'):  {'next_stage': 'T1', 'next_module': 'followup', 'delay_days': 3},

    # T1-T4 统一流程: 随访 -> 4天 -> 问卷 -> 咨询 -> 3天 -> 随访
    ('T1', 'followup'):      {'next_stage': 'T1', 'next_module': 'questionnaire', 'delay_days': 4},
    ('T1', 'questionnaire'): {'next_stage': 'T1', 'next_module': 'consultation', 'delay_days': 0},
    ('T1', 'consultation'):  {'next_stage': 'T2', 'next_module': 'followup', 'delay_days': 3},
    ('T1', 'article_push'):  {'next_stage': 'T1', 'next_module': 'questionnaire', 'delay_days': 4},

    ('T2', 'followup'):      {'next_stage': 'T2', 'next_module': 'questionnaire', 'delay_days': 4},
    ('T2', 'questionnaire'): {'next_stage': 'T2', 'next_module': 'consultation', 'delay_days': 0},
    ('T2', 'consultation'):  {'next_stage': 'T3', 'next_module': 'followup', 'delay_days': 3},
    ('T2', 'article_push'):  {'next_stage': 'T2', 'next_module': 'questionnaire', 'delay_days': 4},

    ('T3', 'followup'):      {'next_stage': 'T3', 'next_module': 'questionnaire', 'delay_days': 4},
    ('T3', 'questionnaire'): {'next_stage': 'T3', 'next_module': 'consultation', 'delay_days': 0},
    ('T3', 'consultation'):  {'next_stage': 'T4', 'next_module': 'followup', 'delay_days': 3},
    ('T3', 'article_push'):  {'next_stage': 'T3', 'next_module': 'questionnaire', 'delay_days': 4},

    ('T4', 'followup'):      {'next_stage': 'T4', 'next_module': 'questionnaire', 'delay_days': 4},
    ('T4', 'questionnaire'): {'next_stage': 'T4', 'next_module': 'consultation', 'delay_days': 0},
    ('T4', 'consultation'):  {'next_stage': 'END', 'next_module': 'END', 'delay_days': 0},
    ('T4', 'article_push'):  {'next_stage': 'T4', 'next_module': 'questionnaire', 'delay_days': 4},
}

def set_module_finished(name: str, pid: str, stage: str, module: str):
    data, path = init_progress_if_absent(name, pid)
    timeline = data.get('timeline', {})
    data['current_flow_module'] = module
    data['current_flow_stage'] = stage
    if stage not in timeline:
        timeline[stage] = {}
    # 只在首次完成时记录时间，避免后续重复更新
    if module not in timeline[stage]:
        timeline[stage][module] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    data['timeline'] = timeline
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def get_next_module_unlock_status(name: str, pid: str, current_stage: str, current_module: str) -> dict:
    rule = FLOW_RULES.get((current_stage, current_module))
    if not rule:
        return {'unlocked': True, 'reason': 'No rule for current module', 'delay_days': 0, 'next_stage': '-', 'next_module': '-'}

    data, _ = init_progress_if_absent(name, pid)
    timeline = data.get('timeline', {})
    
    # 检查当前模块是否已记录完成时间
    current_module_finish_time_str = timeline.get(current_stage, {}).get(current_module)
    if not current_module_finish_time_str:
        return {
            'unlocked': False, 
            'reason': f'Current module {current_module} has not finished',
            'delay_days': rule['delay_days'],
            'next_stage': rule['next_stage'],
            'next_module': rule['next_module']
        }

    try:
        finish_time = datetime.strptime(current_module_finish_time_str, '%Y-%m-%d %H:%M:%S')
    except ValueError:
        return {
            'unlocked': False, 
            'reason': 'Invalid finish time format',
            'delay_days': rule['delay_days'],
            'next_stage': rule['next_stage'],
            'next_module': rule['next_module']
        }

    delay_days = rule['delay_days']
    unlock_time = None
    
    # 检查是否有自定义设置
    if 'overrides' in data and f"{current_stage}-{current_module}" in data['overrides']:
        override = data['overrides'][f"{current_stage}-{current_module}"]
        # 优先使用直接设置的解锁时间
        if 'unlock_at' in override:
            try:
                unlock_time = datetime.strptime(override['unlock_at'], '%Y-%m-%d %H:%M:%S')
            except Exception:
                pass
        # 其次使用延迟天数
        if unlock_time is None and 'delay_days' in override:
            delay_days = override['delay_days']
    
    # 如果没有直接设置解锁时间，使用延迟天数计算
    if unlock_time is None:
        unlock_time = finish_time + timedelta(days=delay_days)
    now = datetime.now()

    if now >= unlock_time:
        return {
            'unlocked': True,
            'next_stage': rule['next_stage'],
            'next_module': rule['next_module'],
            'delay_days': delay_days
        }
    else:
        remaining = unlock_time - now
        return {
            'unlocked': False,
            'reason': f"Waiting for {delay_days} days after {current_module}",
            'next_stage': rule['next_stage'],
            'next_module': rule['next_module'],
            'remaining_seconds': int(remaining.total_seconds()),
            'unlock_at': unlock_time.strftime('%Y-%m-%d %H:%M:%S'),
            'delay_days': delay_days
        }
