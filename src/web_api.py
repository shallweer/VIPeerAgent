# -*- coding: utf-8 -*-
"""
FastAPI 适配层（仅患者端）
- 不改变既有后端业务逻辑（问卷命名、目录结构、得分与分流函数保持原状）
- 提供报名/登录/问卷/阶段推进/四类对话的最小API
运行：
  uvicorn src.web_api:app --host 0.0.0.0 --port 8000 --reload
"""
from __future__ import annotations

import os
import io
import json
import random
import string
from typing import List, Dict, Optional, Tuple

from fastapi import FastAPI, HTTPException, Body
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# ===== 文章推送页恢复：payload读写（存到 Patient_Treatment_Progress JSON） =====

def _save_article_push_payload(name: str, patient_id: str, payload: dict) -> None:
    data, path = init_progress_if_absent(name, patient_id, default_stage='T0')
    if not isinstance(payload, dict):
        payload = {}
    data['article_push_payload'] = payload
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _get_article_push_payload(name: str, patient_id: str) -> dict:
    data, _ = init_progress_if_absent(name, patient_id, default_stage='T0')
    payload = data.get('article_push_payload') or {}
    return payload if isinstance(payload, dict) else {}


def _clear_article_push_payload(name: str, patient_id: str) -> None:
    _save_article_push_payload(name, patient_id, {})

import pandas as pd

from importlib.machinery import SourceFileLoader
import sys

# 确保可以按 main.py 内的绝对导入（treatment_progress 等）
SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)


# 导入治疗流程与工具
from .treatment_progress import (
    sanitize_filename,
    ensure_patient_stage_structure,
    init_progress_if_absent,
    progress_json_path,
    get_current_stage,
    set_current_stage,
    set_last_flow,
    get_last_flow,
    clear_last_flow,
    set_human_review_status,
    set_module_finished,
    get_next_module_unlock_status,
    get_human_review_status,
)
from .treatment_progress_flow_status import get_flow_status

# 动态加载 main.py 以复用内部工具函数（不直接触发 CLI 流程）
from . import main as _main

# 常量目录
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(PROJECT_ROOT)
DESIGN_FORMS_DIR = os.path.join(ROOT_DIR, 'Questionnaire_Design_Forms')
SCORING_FORMS_DIR = os.path.join(ROOT_DIR, 'Questionnaire_Scoring_Forms')
COMPLETED_DIR = os.path.join(ROOT_DIR, 'Completed_Questionnaires')
PCD_DIR = os.path.join(ROOT_DIR, 'Psychological_Counseling_Dialogue_Records')
EFU_DIR = os.path.join(ROOT_DIR, 'Enhanced_Follow-up_Records')
PEQ_DIR = os.path.join(ROOT_DIR, 'Psychology-Embedded_Q&A_Records')
PR_DIR  = os.path.join(ROOT_DIR, 'Professional_Referral_Records')
PROFILE_DIR = os.path.join(ROOT_DIR, 'Patient_Profile')
PTP_DIR = os.path.join(ROOT_DIR, 'Patient_Treatment_Progress')

Q_BSI = 'BSI-53(53 项简明症状评估量表)'
Q_BASIC = '基本信息表'
Q_PSSS_T0 = 'T0阶段-领悟社会支持量表(PSSS)'
Q_WLEIS = '情绪智力量表(WLEIS)'
Q_ASLEC = '生活事件自评量表(ASLEC)'
Q_CDRISC = '心理弹性量表(CD-RISC)'
Q_CSIS = '压力情境应对量表-中文简表(CSIS-SFC)'

STAGES = ['T0','T1','T2','T3','T4']

app = FastAPI(title='Medical Psychotherapy Agent - Web API', version='1.0')
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)

# ========== 新增：登录后入口决策接口 ==========

class EntryRoutePayload(BaseModel):
    name: str
    patient_id: str


@app.post('/api/entry_route')
def entry_route(payload: EntryRoutePayload):
    """根据患者当前状态决定登录后应该进入的界面。

    逻辑优先级：
    1）若 in_human_review=True → 直接进入人工审核/专业转诊界面（route='human_review')
    2）若整体流程已结束 → 返回 finished（route='finished')
    3）否则 → 正常进入智能体对话界面（route='dialogue')
    """
    name = payload.name.strip()
    pid = payload.patient_id.strip().upper()
    if not name or not pid:
        raise HTTPException(400, detail='姓名和编号均不能为空')

    # 读取或初始化进度
    progress, _ = init_progress_if_absent(name, pid, default_stage='T0')

    # 1）检查是否处于人工审核 / 专业转诊流程中
    in_review, hr_meta = get_human_review_status(name, pid)
    if in_review:
        return {
            'ok': True,
            'route': 'human_review',
            'meta': hr_meta or {},
        }

    # 2）检查整体流程是否已结束
    status, finish_reason = get_flow_status(name, pid)
    if status == 'finished':
        return {
            'ok': True,
            'route': 'finished',
            'finish_reason': finish_reason,
        }

    # 3）默认返回对话入口
    return {
        'ok': True,
        'route': 'dialogue',
        'current_stage': progress.get('current_stage', 'T0'),
    }

# --------- 管理端：流程控制 ---------
@app.get('/api/admin/flow-control/list')
def list_flow_control():
    patients = []
    if not os.path.exists(PTP_DIR):
        return patients
    for f in os.listdir(PTP_DIR):
        if not f.endswith('.json'):
            continue
        try:
            # 直接读取文件，不要调用 init_progress_if_absent（避免重新创建已删除的患者）
            file_path = os.path.join(PTP_DIR, f)
            if not os.path.exists(file_path):
                continue
            with open(file_path, 'r', encoding='utf-8') as fp:
                data = json.load(fp)
            if not isinstance(data, dict):
                continue
            name = data.get('patient', '')
            pid = data.get('id', '')
            if not name or not pid:
                # 如果 JSON 中没有 name/pid，从文件名提取
                name, pid = f.rsplit('-', 1)
                pid = pid.rsplit('.', 1)[0]
            
            # 获取流程控制字段
            current_stage = data.get('current_flow_stage', '')
            current_module = data.get('current_flow_module', '')
            
            # 如果字段为空，尝试从 last_flow 中获取
            if not current_stage or not current_module:
                last_flow = data.get('last_flow', {})
                if isinstance(last_flow, dict):
                    current_stage = last_flow.get('stage', '')
                    current_module = last_flow.get('module', '')
            
            # 如果仍然为空，使用当前阶段和默认模块
            if not current_stage:
                current_stage = data.get('current_stage', 'T0')
            if not current_module:
                current_module = 'questionnaire'  # 默认为问卷环节
            
            # 尝试获取下一模块状态
            try:
                status = get_next_module_unlock_status(name, pid, current_stage, current_module)
            except Exception as e:
                # 如果获取失败（比如规则不存在），使用默认值
                status = {
                    'next_module': '-',
                    'unlock_at': '-',
                    'delay_days': 0
                }
            
            # 获取当前模块的完成时间
            timeline = data.get('timeline', {})
            finish_time = timeline.get(current_stage, {}).get(current_module, '-')
            
            patients.append({
                'label': f'{name}-{pid}',
                'current_flow_stage': current_stage,
                'current_flow_module': current_module,
                'next_module': status.get('next_module', '-'),
                'unlock_at': status.get('unlock_at', '-'),
                'delay_days': status.get('delay_days', 0),
                'finish_time': finish_time
            })
        except Exception as e:
            print(f"[流程控制] 处理患者 {f} 时出错: {e}")
            continue
    return patients

class FlowControlUpdatePayload(BaseModel):
    unlock_at: Optional[str] = None  # 直接设置解锁时间 'YYYY-MM-DD HH:MM:SS'

@app.post('/api/admin/flow-control/update')
def update_flow_control(label: str, payload: FlowControlUpdatePayload):
    try:
        name, pid = label.rsplit('-', 1)
        data, path = init_progress_if_absent(name, pid)
        
        # 获取当前模块的完成时间
        current_stage = data.get('current_flow_stage', '')
        current_module = data.get('current_flow_module', '')
        timeline = data.get('timeline', {})
        finish_time_str = timeline.get(current_stage, {}).get(current_module)
        
        if not finish_time_str:
            raise HTTPException(400, detail='当前模块尚未完成，无法设置解锁时间')
        
        # 验证设置的时间不能早于完成时间
        if payload.unlock_at:
            try:
                from datetime import datetime
                unlock_dt = datetime.strptime(payload.unlock_at, '%Y-%m-%d %H:%M:%S')
                finish_dt = datetime.strptime(finish_time_str, '%Y-%m-%d %H:%M:%S')
                if unlock_dt < finish_dt:
                    raise HTTPException(400, detail=f'解锁时间不能早于完成时间（{finish_time_str}）')
            except ValueError:
                raise HTTPException(400, detail='时间格式错误，应为：YYYY-MM-DD HH:MM:SS')
        
        if 'overrides' not in data:
            data['overrides'] = {}
        
        # 保存自定义解锁时间
        data['overrides'][f"{current_stage}-{current_module}"] = {
            'unlock_at': payload.unlock_at
        }
        
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return {'ok': True}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, detail=str(e))

# --------- 工具：手机号归一化 ---------
import re as _re_mod

def _normalize_phone(s: str) -> str:
    if not isinstance(s, str):
        s = str(s or '')
    # 仅保留数字，去掉+86等
    digits = ''.join(ch for ch in s if ch.isdigit())
    # 去前导 86
    if digits.startswith('86') and len(digits) > 11:
        digits = digits[2:]
    return digits

# ---------- 断点续做：最近流程 ----------
@app.get('/api/last-flow')
def last_flow(name: str, patient_id: str):
    # 人审中的优先
    data, _ = init_progress_if_absent(name, patient_id, default_stage='T0')
    # 若整体流程已结束，则直接返回结束界面
    status = str(data.get('status') or 'ongoing')
    if status == 'finished':
        msg = COMPLETION_MESSAGE
        reason = str(data.get('finish_reason') or '')
        if reason == 'referral':
            msg = '本次评估结果显示，您当前的心理困扰程度较高，我们已经为您推荐了专业的线下机构或热线资源。后续如有需要，建议优先联系专业机构获得进一步帮助。\n\n感谢您配合本次评估，祝您早日好转。'
        return {'next': 'done', 'message': msg}

    hr = data.get('human_review') or {}
    if isinstance(hr, dict) and (hr.get('status') == 'pending'):
        return {'next': 'review-wait'}
    
    # 读取 last_flow
    try:
        lf = get_last_flow(name, patient_id)
    except Exception:
        lf = {}
    module = str((lf or {}).get('module') or '')
    stage = str((lf or {}).get('stage') or data.get('current_stage') or 'T0')
    questionnaire = str((lf or {}).get('questionnaire') or '')
    
    # 检查时间锁（对所有模块）
    try:
        current_flow_stage = data.get('current_flow_stage', '')
        current_flow_module = data.get('current_flow_module', '')
        if current_flow_stage and current_flow_module:
            unlock_status = get_next_module_unlock_status(name, patient_id, current_flow_stage, current_flow_module)

            # 断点续做优先：若用户上次停留在嵌入式问答/随访/转诊/推送页，则优先回到该界面
            # 目的：避免被流程时间锁逻辑覆盖（例如 current_flow_module='questionnaire' 但 last_flow='qa'）
            if module == 'qa':
                return {'next': 'qa'}
            if module == 'followup':
                return {'next': 'followup'}
            if module == 'referral':
                return {'next': 'referral'}
            if module == 'article_push':
                ap = _get_article_push_payload(name, patient_id)
                return {'next': 'article_push', 'payload': ap}

            # 已解锁：进入下一环节
            if unlock_status.get('unlocked'):
                next_module = unlock_status.get('next_module', '')
                if next_module == 'followup':
                    return {'next': 'followup'}
                elif next_module == 'consultation':
                    return {'next': 'psychological', 'display_stage': stage}
                elif next_module == 'questionnaire':
                    next_stage = unlock_status.get('next_stage', '')
                    return {'next': 'stage', 'stage': next_stage}

            # 未解锁：
            # 关键修复：当处于 article_push（推送文章后等待）阶段时，必须进入等待页，
            # 禁止回退/跳转到任何问卷或心理咨询，以免绕过 4 天间隔。
            if current_flow_module == 'article_push':
                # 若用户退出时正处于“文章推送”界面，则应回到推送页（并原样恢复内容）。
                if module == 'article_push':
                    ap = _get_article_push_payload(name, patient_id)
                    return {
                        'next': 'article_push',
                        'payload': ap,
                        'status': unlock_status,
                    }

                # 若当前处于文章推送等待期，但用户退出前在心理咨询界面：
                # 需求：回到“上一阶段（current_stage-1）”的心理咨询记录，而不是当前阶段。
                # 例如：current_stage=T2（文章推送），应回到 T1 的心理咨询。
                if module in ['psychological', 'consultation']:
                    order = ['T0','T1','T2','T3','T4']
                    s = stage if stage in order else (data.get('current_stage') or 'T0')
                    try:
                        idx = order.index(s)
                    except Exception:
                        idx = 0
                    prev_stage = order[idx-1] if idx > 0 else order[0]
                    return {'next': 'psychological', 'display_stage': prev_stage}

                # 其它情况：默认回到心理咨询（按 last_flow.stage 显示）
                return {'next': 'psychological', 'display_stage': stage}

            # 其它未解锁情况：优先回到用户退出时所在界面（保证断点续做）
            if module == 'qa':
                return {'next': 'qa'}
            if module == 'followup':
                return {'next': 'followup'}
            if module == 'referral':
                return {'next': 'referral'}
            if module == 'article_push':
                ap = _get_article_push_payload(name, patient_id)
                return {'next': 'article_push', 'payload': ap, 'status': unlock_status}
            if module in ['psychological', 'consultation']:
                return {'next': 'psychological', 'display_stage': stage}

            # 未解锁时：优先回到用户退出时所在的界面（保证断点续做）
            if module == 'qa':
                return {'next': 'qa'}
            if module == 'followup':
                return {'next': 'followup'}
            if module == 'referral':
                return {'next': 'referral'}
            if module == 'article_push':
                ap = _get_article_push_payload(name, patient_id)
                return {'next': 'article_push', 'payload': ap, 'status': unlock_status}
            if module in ['psychological', 'consultation']:
                return {'next': 'psychological', 'display_stage': stage}

            # 兜底：回到心理咨询
            return {'next': 'psychological', 'display_stage': stage}
    except Exception as e:
        print(f"Error checking unlock status: {e}")

    # 如果 last_flow 显示当前正在“文章推送”界面，则优先回到推送页（并带上恢复payload）
    if module == 'article_push':
        ap = _get_article_push_payload(name, patient_id)
        return {
            'next': 'article_push',
            'payload': ap,
        }

    # 如果没有流程控制信息，根据 last_flow 判断
    # 注意：consultation 是“心理咨询已完成（确认to-do-list）但仍可继续聊天”的状态，
    # 登录后应回到心理咨询界面（并显示下一环节解锁时间）。
    if module in ['consultation', 'psychological']:
        # 返回心理咨询，并携带“应显示的阶段”以便前端回到退出时所在阶段的对话记录
        return {'next': 'psychological', 'display_stage': stage}

    # 最近流程存在：直接映射到前端路由
    if module == 'questionnaire' and questionnaire:
        return {'next': 'questionnaire', 'stage': stage, 'questionnaire': questionnaire}
    if module == 'stage':
        return {'next': 'stage', 'stage': stage}
    if module == 't0':
        return {'next': 't0'}
    if module == 'psychological':
        return {'next': 'psychological'}
    if module == 'followup':
        return {'next': 'followup'}
    if module == 'qa':
        return {'next': 'qa'}
    if module == 'referral':
        return {'next': 'referral'}
    if module == 'article_push':
        ap = _get_article_push_payload(name, patient_id)
        return {'next': 'article_push', 'payload': ap}
    # 无最近流程：根据阶段与缺失问卷推断
    cur = str(data.get('current_stage') or 'T0')
    risk_group = data.get('risk_group')

    # 兜底：如果T0完成，根据风险组决定
    if cur == 'T0' and risk_group:
        return {'next': 'qa' if risk_group == '高风险组' else 'psychological'}

    if cur == 'T0':
        return {'next': 't0'}
    try:
        miss = _main.list_missing_questionnaires(name, patient_id, cur)
    except Exception:
        miss = []
    if miss:
        return {'next': 'stage', 'stage': cur}
    # 默认回到阶段列表
    return {'next': 'stage', 'stage': cur}

# ---------------------- 工具函数 ----------------------

def _patient_key(name: str, pid: str) -> str:
    return f"{sanitize_filename(name)}-{sanitize_filename(pid)}"

def _stage_folder_name(stage: str) -> str:
    return f"{stage}阶段"

def _t0_dir(name: str, pid: str) -> str:
    return os.path.join(COMPLETED_DIR, _patient_key(name, pid), _stage_folder_name('T0'))


def _read_design_df(q_name: str) -> pd.DataFrame:
    path = os.path.join(DESIGN_FORMS_DIR, f"{q_name}.xlsx")
    if not os.path.exists(path):
        raise HTTPException(404, detail=f'未找到设计表：{q_name}.xlsx')
    try:
        return pd.read_excel(path)
    except Exception as e:
        raise HTTPException(500, detail=f'读取设计表失败：{e}')


def _write_completed_excel(name: str, pid: str, stage: str, q_name: str, answers: Dict[str, str]) -> str:
    df = _read_design_df(q_name)
    # 规范列
    required_columns = ["序号", "题型", "题目", "选项", "答案"]
    for c in required_columns:
        if c not in df.columns:
            raise HTTPException(400, detail=f'设计表缺少列：{c}')
    # 构造答案列（按序号字符串匹配）
    ans_list: List[str] = []
    for _, row in df.iterrows():
        qn = str(row.get('序号', '')).strip()
        ans = str(answers.get(qn, '')).strip()
        ans_list.append(ans)
    df['答案'] = ans_list
    # 写入文件
    stage_dir = os.path.join(COMPLETED_DIR, _patient_key(name, pid), _stage_folder_name(stage))
    os.makedirs(stage_dir, exist_ok=True)
    out_path = os.path.join(stage_dir, f"{name}-{pid}-{q_name}.xlsx")
    try:
        df.to_excel(out_path, index=False)
    except Exception as e:
        raise HTTPException(500, detail=f'保存问卷失败：{e}')
    return out_path


def _calc_bsi_total_from_answers(answers: Dict[str, str]) -> float:
    scoring_path = os.path.join(SCORING_FORMS_DIR, f"{Q_BSI}得分规则.xlsx")
    if not os.path.exists(scoring_path):
        raise HTTPException(500, detail='缺少BSI得分规则文件')
    try:
        sdf = pd.read_excel(scoring_path)
        sdf['答案'] = sdf['答案'].astype(str).str.strip()
    except Exception as e:
        raise HTTPException(500, detail=f'读取BSI得分规则失败：{e}')
    total = 0.0
    for _, v in answers.items():
        a = str(v).strip()
        if not a:
            continue
        m = sdf[sdf['答案'] == a]
        if not m.empty:
            try:
                total += float(m.iloc[0]['得分'])
            except Exception:
                pass
    return float(total)


def _generate_unique_id(length: int = 8) -> str:
    alphabet = string.ascii_uppercase + string.digits
    for _ in range(10000):
        uid = ''.join(random.choice(alphabet) for _ in range(length))
        path = os.path.join(PTP_DIR, f"{uid}.json")
        # 实际唯一性基于 姓名-编号 文件是否存在
        if not os.path.exists(path):
            return uid
    raise HTTPException(500, detail='生成唯一编号失败')


def _get_dialogue_stage_plus_one(name: str, pid: str) -> str:
    cur = get_current_stage(name, pid)
    try:
        idx = STAGES.index(cur)
    except ValueError:
        idx = 0
    next_idx = idx + 1 if idx + 1 < len(STAGES) else idx
    return STAGES[next_idx]


def _read_json_array(path: str) -> List[Dict]:
    if not os.path.exists(path):
        return []
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_json_array(path: str, data: List[Dict]) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path

# ---------------------- Pydantic 模型 ----------------------

class EnrollPayload(BaseModel):
    name: str
    basic_answers: Dict[str, str]  # key=序号字符串, value=答案文本
    bsi_answers: Dict[str, str]    # 同上

class EnrollDecision(BaseModel):
    bsi_total: float
    decision: str  # 'gte63' | 'lt63'

class EnrollCommitPayload(BaseModel):
    name: str
    patient_id: Optional[str] = None  # 若前端希望自定义可扩展，这里仍由后端生成
    basic_answers: Dict[str, str]
    bsi_answers: Dict[str, str]

# ---------------------- 校验工具 ----------------------

def _find_basic_age_key() -> Optional[str]:
    """从基本信息表设计中自动定位“年龄”题目的序号（优先包含“年龄”字样）。"""
    try:
        df = pd.read_excel(os.path.join(DESIGN_FORMS_DIR, f"{Q_BASIC}.xlsx"))
        if '题目' in df.columns and '序号' in df.columns:
            cand = df[df['题目'].astype(str).str.contains('年龄')]
            if not cand.empty:
                return str(cand.iloc[0]['序号']).strip()
    except Exception:
        pass
    return None

def _extract_age_from_basic(basic_answers: Dict[str, str]) -> Optional[int]:
    """从基本信息表答案推断年龄。
    优先读取“年龄”题目；若无，则尝试“出生年份/出生日期/生日”等关键词（仅用于兜底）。"""
    import re as _re
    from datetime import datetime
    # 1) 直接按“年龄”序号取值
    age_key = _find_basic_age_key()
    if age_key and age_key in basic_answers:
        raw = str(basic_answers.get(age_key) or '').strip()
        m = _re.search(r"(\d{1,3})", raw)
        if m:
            try:
                age = int(m.group(1))
                if 0 < age < 120:
                    return age
            except Exception:
                pass
    # 2) 兜底：扫描所有键值，查找可能的“出生年份/日期/生日”等
    #    - 出生年份：YYYY
    #    - 出生日期/生日：YYYY-MM-DD/ YYYY/MM/DD/ YYYY.MM.DD/ YYYYMMDD
    now = datetime.now()
    year_now = now.year
    for k, v in (basic_answers or {}).items():
        ks = str(k)
        val = str(v or '').strip()
        if not val:
            continue
        # 出生年份
        if any(s in ks for s in ['出生年份', '出生年']):
            m = _re.search(r"(19\d{2}|20\d{2})", val)
            if m:
                try:
                    y = int(m.group(1))
                    age = year_now - y
                    if 0 < age < 120:
                        return age
                except Exception:
                    pass
        # 出生日期/生日
        if any(s in ks for s in ['出生日期', '生日', '出生', '出生年月']):
            # 规范出年
            m = _re.search(r"(19\d{2}|20\d{2})", val)
            if m:
                try:
                    y = int(m.group(1))
                    age = year_now - y
                    if 0 < age < 120:
                        return age
                except Exception:
                    pass
    return None

def _find_basic_phone_key() -> Optional[str]:
    try:
        df = pd.read_excel(os.path.join(DESIGN_FORMS_DIR, f"{Q_BASIC}.xlsx"))
        if '题目' in df.columns and '序号' in df.columns:
            cand = df[df['题目'].astype(str).str.contains('联系电话|联系方式|手机|电话', regex=True)]
            if not cand.empty:
                return str(cand.iloc[0]['序号']).strip()
    except Exception:
        pass
    return None

def _find_basic_email_key() -> Optional[str]:
    try:
        df = pd.read_excel(os.path.join(DESIGN_FORMS_DIR, f"{Q_BASIC}.xlsx"))
        if '题目' in df.columns and '序号' in df.columns:
            cand = df[df['题目'].astype(str).str.contains('邮箱|email|Email|E-mail', regex=True, case=False)]
            if not cand.empty:
                return str(cand.iloc[0]['序号']).strip()
    except Exception:
        pass
    return None

def _find_basic_name_key() -> Optional[str]:
    try:
        df = pd.read_excel(os.path.join(DESIGN_FORMS_DIR, f"{Q_BASIC}.xlsx"))
        if '题目' in df.columns and '序号' in df.columns:
            cand = df[df['题目'].astype(str).str.contains('姓名')]
            if not cand.empty:
                return str(cand.iloc[0]['序号']).strip()
    except Exception:
        pass
    return None


def _validate_enroll_answers(basic_answers: Dict[str, str], bsi_answers: Dict[str, str]):
    # 基本信息：需包含“姓名”题的答案，或至少序号1非空（同时要求整份问卷必须答完）
    name_key = _find_basic_name_key()
    name_answer = ''
    if name_key and name_key in basic_answers:
        name_answer = str(basic_answers.get(name_key) or '').strip()
    elif '1' in basic_answers:
        name_answer = str(basic_answers.get('1') or '').strip()
    if not name_answer:
        raise HTTPException(400, detail='基本信息表缺少“姓名”，请填写后再提交')

    # 基本信息表完整性校验：所有题目必须作答
    try:
        basic_df = pd.read_excel(os.path.join(DESIGN_FORMS_DIR, f"{Q_BASIC}.xlsx"))
    except Exception:
        raise HTTPException(500, detail='读取 基本信息表 设计表失败')
    if '序号' not in basic_df.columns:
        raise HTTPException(500, detail='基本信息表 设计表缺少“序号”列')
    basic_missing: list[str] = []
    for _, row in basic_df.iterrows():
        qn = str(row.get('序号', '')).strip()
        ans = str(basic_answers.get(qn, '')).strip()
        if not ans:
            basic_missing.append(qn)
    if basic_missing:
        raise HTTPException(400, detail=f'基本信息表未完成，缺少题目：{"、".join(basic_missing[:10])}{" 等" if len(basic_missing)>10 else ""}')

    # 基本信息表：手机号与邮箱格式校验（若设计表中存在对应题目）
    try:
        phone_key = _find_basic_phone_key()
        if phone_key and (phone_key in basic_answers):
            raw_phone = str(basic_answers.get(phone_key) or '').strip()
            phone_digits = _normalize_phone(raw_phone)
            if len(phone_digits) != 11:
                raise HTTPException(400, detail='基本信息表中的“联系电话”需填写11位手机号')
        email_key = _find_basic_email_key()
        if email_key and (email_key in basic_answers):
            raw_email = str(basic_answers.get(email_key) or '').strip()
            # 最低要求：包含 @，并且 @ 后还有内容
            if ('@' not in raw_email) or raw_email.endswith('@'):
                raise HTTPException(400, detail='基本信息表中的“邮箱”格式不正确（需包含 @）')
    except HTTPException:
        raise
    except Exception:
        # 不影响流程的非关键异常吞掉，避免因解析失败整体报错
        pass

    # BSI-53：必须所有题目都有答案
    try:
        bsi_df = pd.read_excel(os.path.join(DESIGN_FORMS_DIR, f"{Q_BSI}.xlsx"))
    except Exception:
        raise HTTPException(500, detail='读取 BSI-53 设计表失败')
    if '序号' not in bsi_df.columns:
        raise HTTPException(500, detail='BSI-53 设计表缺少“序号”列')
    missing_q: list[str] = []
    for _, row in bsi_df.iterrows():
        qn = str(row.get('序号', '')).strip()
        ans = str(bsi_answers.get(qn, '')).strip()
        if not ans:
            missing_q.append(qn)
    if missing_q:
        raise HTTPException(400, detail=f'BSI-53 未完成，缺少题目：{"、".join(missing_q[:10])}{" 等" if len(missing_q)>10 else ""}')

class LoginPayload(BaseModel):
    name: str
    patient_id: str


class ArticlePushEnterPayload(BaseModel):
    name: str
    patient_id: str


class ArticlePushLeavePayload(BaseModel):
    name: str
    patient_id: str
    action: str = 'ack'  # ack: 用户点击“好的，我知道了”（离开推送页）

class RetrieveIdPayload(BaseModel):
    phone: str

class QuestionnaireSubmit(BaseModel):
    name: str
    patient_id: str
    stage: str = 'T0'  # 前端可能会传，但保存将以 current_stage 为准
    questionnaire: str
    answers: Dict[str, str]

class StageCompleteResult(BaseModel):
    next: str
    risk_group: Optional[str] = None
    bsi_total: Optional[float] = None
    message: Optional[str] = None

class SendMessagePayload(BaseModel):
    name: str
    patient_id: str
    text: str
    substage: Optional[str] = None  # qa 用：suicide/self_harm/somatization
    stage: Optional[str] = None     # 心理咨询：可指定要写入对话记录的阶段（如显示上一阶段时）

# ---------------------- API 实现 ----------------------

@app.post('/api/enroll/preview-bsi', response_model=EnrollDecision)
def enroll_preview(payload: EnrollPayload):
    # 在内存计算 BSI 总分（不落盘）
    total = _calc_bsi_total_from_answers(payload.bsi_answers)
    decision = 'gte63' if total >= 63 else 'lt63'
    # 年龄预校验：若存在且不在 14~25，则直接视为“不纳入”（沿用前台原有的报名不成功提示逻辑）
    try:
        age = _extract_age_from_basic(payload.basic_answers)
        if (age is not None) and (not (14 <= age <= 25)):
            decision = 'gte63'
    except Exception:
        pass
    # 控制台同步打印，便于核对
    print('\n[报名预览] BSI-53 总分：', total, ' 决策：', decision)
    return EnrollDecision(bsi_total=total, decision=decision)


@app.post('/api/enroll/commit')
def enroll_commit(payload: EnrollCommitPayload):
    # 表单完整性与姓名必填校验
    _validate_enroll_answers(payload.basic_answers, payload.bsi_answers)

    # 计算 BSI 总分并判断是否纳入
    total = _calc_bsi_total_from_answers(payload.bsi_answers)
    if total >= 63:
        raise HTTPException(400, detail='不符合纳入标准（BSI≥63），不创建文件与编号')

    # 年龄纳入标准：14-25岁（含边界）
    age = _extract_age_from_basic(payload.basic_answers)
    if age is None:
        raise HTTPException(400, detail='基本信息表缺少“年龄”或格式不正确，请填写后再提交')
    if not (14 <= age <= 25):
        raise HTTPException(400, detail='不符合纳入标准（年龄需在14-25岁，包含14与25），不创建文件与编号')

    # 仅从“基本信息表”中解析姓名，不接受占位符
    detected_name = None
    try:
        df = pd.read_excel(os.path.join(DESIGN_FORMS_DIR, f"{Q_BASIC}.xlsx"))
        if '题目' in df.columns and '序号' in df.columns:
            candidates = df[df['题目'].astype(str).str.contains('姓名')]
            if not candidates.empty:
                idx_key = str(candidates.iloc[0]['序号']).strip()
                if idx_key in payload.basic_answers:
                    detected_name = str(payload.basic_answers.get(idx_key) or '').strip()
        if not detected_name and '1' in payload.basic_answers:
            detected_name = str(payload.basic_answers.get('1') or '').strip()
    except Exception:
        pass
    name = (detected_name or '').strip()
    # 姓名有效性校验：禁止使用占位符或仅符号（如 '-'、'—'、'_'、'未命名'），要求包含至少一个中英文字符
    import re as _re
    if (not name) or (name in ['-', '—', '_', '未命名']) or (not _re.search(r"[A-Za-z\u4e00-\u9fff]", name)):
        raise HTTPException(400, detail='基本信息表缺少“姓名”或姓名无效，请填写真实姓名后再提交')

    pid = payload.patient_id.strip().upper() if payload.patient_id else _generate_unique_id()

    # 初始化阶段JSON与目录结构（T0）
    init_progress_if_absent(name, pid, default_stage='T0')
    ensure_patient_stage_structure(name, pid)

    # 落盘两份问卷（T0）
    _write_completed_excel(name, pid, 'T0', Q_BASIC, payload.basic_answers)
    _write_completed_excel(name, pid, 'T0', Q_BSI, payload.bsi_answers)

    # 初始化流程控制字段：报名成功后，患者进入T0阶段的问卷环节
    try:
        set_last_flow(name, pid, module='questionnaire', stage='T0', questionnaire=Q_BSI)
    except Exception:
        pass

    print(f"[报名成功] {name}-{pid} 已创建，已保存 基本信息表 与 BSI-53。")
    return {
        'patient_id': pid,
        'name': name,
        'message': '报名成功，已创建T0并保存两份问卷',
        'bsi_total': total,
    }


@app.post('/api/auth/login')
def login(payload: LoginPayload):
    # 必须“姓名+唯一编号”同时精确匹配（与报名时保存的文件名一致）
    name = payload.name.strip()
    pid = payload.patient_id.strip().upper()
    ptp = progress_json_path(name, pid)
    if not os.path.exists(ptp):
        raise HTTPException(404, detail='输入的姓名或唯一编号可能有误，请重新输入')
    # 命中后读取归一化姓名（用于显示），但不放宽匹配规则
    try:
        with open(ptp, 'r', encoding='utf-8') as f:
            data = json.load(f)
        norm_name = str(data.get('patient') or name).strip()
    except Exception:
        norm_name = name

    # 登录后返回整体流程状态，供前端决定入口界面
    status, finish_reason = get_flow_status(norm_name, pid)

    # 兼容修复：若流程已完成，但旧数据未写入 status=finished（只写了 finish_reason），则视为 finished
    if status != 'finished':
        try:
            ptp_path = progress_json_path(norm_name, pid)
            with open(ptp_path, 'r', encoding='utf-8') as f2:
                pdata = json.load(f2)
            if isinstance(pdata, dict) and str(pdata.get('finish_reason') or '') in ['completed', 'referral']:
                status = 'finished'
                finish_reason = str(pdata.get('finish_reason') or '')
        except Exception:
            pass

    return {
        'ok': True,
        'name': norm_name,
        'patient_id': pid,
        'status': status,
        'finish_reason': finish_reason,
    }

@app.post('/api/auth/retrieve-id')
def retrieve_id(payload: RetrieveIdPayload):
    """根据手机号查询报名成功的患者唯一编号。
    遍历 Completed_Questionnaires/{姓名-编号}/T0阶段/{姓名-编号-基本信息表}.xlsx，
    在“题目”包含“手机/电话/联系方式/联系电话”的行中，匹配“答案”归一化后的数字串。
    命中后返回 {name, patient_id}。
    """
    phone_norm = _normalize_phone(payload.phone)
    if not phone_norm or len(phone_norm) < 6:
        raise HTTPException(400, detail='请输入有效的手机号')
    try:
        root = COMPLETED_DIR
        if not os.path.isdir(root):
            raise HTTPException(404, detail='未找到报名数据目录')
        for key in os.listdir(root):
            patient_dir = os.path.join(root, key)
            if not os.path.isdir(patient_dir):
                continue
            stage_dir = os.path.join(patient_dir, _stage_folder_name('T0'))
            if not os.path.isdir(stage_dir):
                continue
            # 寻找 “*-基本信息表.xlsx”
            try:
                for fn in os.listdir(stage_dir):
                    if not fn.endswith(f"-{Q_BASIC}.xlsx"):
                        continue
                    file_path = os.path.join(stage_dir, fn)
                    # 从文件名解析姓名与编号（去掉 -基本信息表.xlsx 后，按最后一个连字符分割）
                    base = os.path.splitext(fn)[0]
                    suffix = f"-{Q_BASIC}"
                    if not base.endswith(suffix):
                        continue
                    prefix = base[: -len(suffix)]
                    if '-' not in prefix:
                        continue
                    name_part, pid_part = prefix.rsplit('-', 1)
                    pid_part = pid_part.strip().upper()
                    # 读取并比对手机号
                    try:
                        df = pd.read_excel(file_path)
                    except Exception:
                        continue
                    # 统一列
                    cols = list(df.columns)
                    if ('题目' in cols) and ('答案' in cols):
                        # 优先在“题目”含手机号相关关键词的行中匹配
                        mask = df['题目'].astype(str).str.contains('手机|电话|联系方式|联系电话', na=False)
                        candidates = df[mask] if mask.any() else df
                        for _, row in candidates.iterrows():
                            ans = str(row.get('答案', '')).strip()
                            if not ans:
                                continue
                            if _normalize_phone(ans) == phone_norm:
                                # 命中后再检查进度文件是否存在以确认编号有效
                                ptp = progress_json_path(name_part, pid_part)
                                if os.path.exists(ptp):
                                    # 返回归一化姓名（若能读取）
                                    try:
                                        with open(ptp, 'r', encoding='utf-8') as f:
                                            data = json.load(f)
                                        norm_name = str(data.get('patient') or name_part).strip()
                                    except Exception:
                                        norm_name = name_part
                                    return {'name': norm_name, 'patient_id': pid_part}
            except Exception:
                continue
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(500, detail='查询失败，请稍后重试')
    # 未找到
    raise HTTPException(404, detail='未找到与该手机号匹配的记录')


@app.get('/api/questionnaires/t0-missing')
def list_t0_missing(name: str, patient_id: str):
    missing = _main.list_missing_questionnaires(name, patient_id, 'T0')
    # 从缺失列表中移除“基本信息表、BSI-53”，因为已在报名阶段完成
    filtered = [q for q in missing if q not in [Q_BASIC, Q_BSI]]
    # 记录最近流程：T0 阶段剩余问卷列表（用于断点续做）
    try:
      set_last_flow(name, patient_id, module='t0', stage='T0')
    except Exception:
      pass
    return {'missing': filtered}


@app.get('/api/questionnaires/design')
def questionnaire_design(name: str, pname: Optional[str] = None, patient_id: Optional[str] = None, stage: Optional[str] = None):
    # 若提供了患者与阶段信息，则记录最近流程为“正在填写该问卷”
    if pname and patient_id:
        try:
            set_last_flow(pname, patient_id, module='questionnaire', stage=stage or get_current_stage(pname, patient_id), questionnaire=name)
        except Exception:
            pass
    df = _read_design_df(name)
    # 转为前端渲染结构
    items: List[Dict] = []
    for _, row in df.iterrows():
        items.append({
            '序号': str(row.get('序号', '')),
            '题型': str(row.get('题型', '')),
            '题目': str(row.get('题目', '')),
            '选项': [s.strip() for s in str(row.get('选项', '')).split('；')] if str(row.get('题型','')) == '选择题' else [],
        })
    return {'items': items}


@app.get('/api/questionnaires/missing')
def questionnaire_missing(name: str, patient_id: str, stage: str):
    if stage not in STAGES:
        raise HTTPException(400, detail='非法阶段')
    missing = _main.list_missing_questionnaires(name, patient_id, stage)
    # 记录最近流程：阶段问卷列表（便于断点续做）
    try:
        set_last_flow(name, patient_id, module='stage', stage=stage)
    except Exception:
        pass
    return {'missing': missing}


def _validate_full_questionnaire(q_name: str, answers: Dict[str, str]):
    # 通用：所有问卷提交时必须完成全部题目
    try:
        df = _read_design_df(q_name)
    except HTTPException as e:
        # 直接透传“未找到设计表”等错误
        raise e
    except Exception:
        raise HTTPException(500, detail=f'读取问卷设计表失败：{q_name}')
    if '序号' not in df.columns:
        raise HTTPException(500, detail=f'问卷设计表缺少“序号”列：{q_name}')
    missing: list[str] = []
    for _, row in df.iterrows():
        qn = str(row.get('序号', '')).strip()
        ans = str(answers.get(qn, '')).strip()
        if not ans:
            missing.append(qn)
    if missing:
        raise HTTPException(400, detail=f'问卷未完成（{q_name}），缺少题目：{"、".join(missing[:10])}{" 等" if len(missing)>10 else ""}')


@app.post('/api/questionnaires/submit')
def questionnaire_submit(payload: QuestionnaireSubmit):
    # 通用完整性校验
    _validate_full_questionnaire(payload.questionnaire, payload.answers)
    # 强制按 current_stage 落盘（忽略前端传来的 stage 参数）
    real_stage = get_current_stage(payload.name, payload.patient_id)
    path = _write_completed_excel(payload.name, payload.patient_id, real_stage, payload.questionnaire, payload.answers)
    print(f"[问卷提交] {os.path.basename(path)} 已保存到阶段：{real_stage}。")

    # 立即计分：除“基本信息表”外，其余问卷在提交后立即根据规则计算得分并保存
    try:
        if payload.questionnaire != Q_BASIC:
            _main._auto_score_stage(payload.name, payload.patient_id, real_stage)
    except Exception:
        pass

    # 新增：若本次提交的是 BSI-53 且处于 T1~T4，则立即计算并在 >=63 时直接进入专业转诊
    try:
        if payload.questionnaire == Q_BSI and real_stage in ['T1','T2','T3','T4']:
            total = _main.compute_bsi_total_for_stage(payload.name, payload.patient_id, real_stage)
            if isinstance(total, (int, float)) and total >= 63:
                try:
                    set_last_flow(payload.name, payload.patient_id, module='referral', stage=real_stage)
                except Exception:
                    pass
                return {'saved_path': path, 'saved_stage': real_stage, 'next': 'referral', 'bsi_total': float(total)}
    except Exception as e:
        print('[提示] BSI 立即转诊判断失败：', e)

    # 提交后：若本阶段仍有缺失，则将 last_flow 设置为“阶段列表”，以便下次继续补齐；若已补齐则清空 last_flow
    try:
        miss = _main.list_missing_questionnaires(payload.name, payload.patient_id, real_stage)
        if miss:
            if str(real_stage).upper() == 'T0':
                set_last_flow(payload.name, payload.patient_id, module='t0', stage='T0')
            else:
                set_last_flow(payload.name, payload.patient_id, module='stage', stage=real_stage)
        else:
            clear_last_flow(payload.name, payload.patient_id)
    except Exception:
        pass
    return {'saved_path': path, 'saved_stage': real_stage}


@app.post('/api/stage/t0/complete', response_model=StageCompleteResult)
def stage_t0_complete(name: str, patient_id: str):
    # 记录：T0-问卷完成
    try:
        set_module_finished(name, patient_id, 'T0', 'questionnaire')
    except Exception:
        pass
    # 自动计分（T0）
    _main._auto_score_stage(name, patient_id, 'T0')  # 保持控制台打印
    # 计算BSI
    bsi = _main.compute_bsi_total_for_stage(name, patient_id, 'T0')
    if bsi is None:
        raise HTTPException(400, detail='无法计算BSI-53总分')
    print(f"[T0] BSI-53 总分：{bsi}")
    if bsi >= 63:
        print('[T0] BSI≥63 → 建议进入专业转诊界面。')
        try:
            clear_last_flow(name, patient_id)
        except Exception:
            pass
        return StageCompleteResult(next='referral', bsi_total=bsi)

    # BSI<63：预测风险组
    try:
        risk_mod = SourceFileLoader('risk_identification', os.path.join('src', 'Risk_Identification.py')).load_module()
        t0_dir = os.path.join(COMPLETED_DIR, _patient_key(name, patient_id), _stage_folder_name('T0'))
        risk_group, prob, features = risk_mod.predict_risk_group(name, patient_id, t0_dir)
        if not risk_group:
            raise HTTPException(500, detail='风险组判定失败')
        # 写入进度JSON（仅risk_group，不推进阶段）
        data, _ = init_progress_if_absent(name, patient_id, default_stage='T0')
        data['risk_group'] = risk_group
        with open(progress_json_path(name, patient_id), 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"[T0] 风险组：{risk_group}")
        # 清除最近流程（T0 已完成）
        try:
            clear_last_flow(name, patient_id)
        except Exception:
            pass
        # T0 问卷完成后直接进入 T0 心理咨询（低风险）或嵌入式问答（高风险），不推进阶段
        next_page = 'psychological' if risk_group == '低风险组' else 'qa'
        return StageCompleteResult(next=next_page, risk_group=risk_group, bsi_total=bsi)
    except HTTPException:
        raise
    except Exception as e:
        print('[T0] 分流失败：', e)
        raise HTTPException(500, detail='T0分流失败')


# -------------- 对话：心理咨询 --------------
try:
    pcd_mod = SourceFileLoader('pcd', os.path.join('src', 'psychological_counseling_dialogue.py')).load_module()
except Exception as e:
    pcd_mod = None


def _pcd_records_path(name: str, pid: str) -> str:
    # 使用“当前阶段”目录保存心理咨询对话；若当前为 T0（心理咨询不在 T0），则读写 T1
    cur = get_current_stage(name, pid)
    folder = os.path.join(PCD_DIR, _patient_key(name, pid), _stage_folder_name(cur))
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, '对话记录.json')


def _pcd_records_path_by_stage(name: str, pid: str, stage: str) -> str:
    """根据指定阶段获取心理咨询对话记录路径"""
    folder = os.path.join(PCD_DIR, _patient_key(name, pid), _stage_folder_name(stage))
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, '对话记录.json')


@app.get('/api/dialogue/psychological/history')
def pcd_history(name: str, patient_id: str):
    path = _pcd_records_path(name, patient_id)
    qa = _read_json_array(path)
    if not qa and pcd_mod is not None:
        # 初始化开场白
        try:
            session = pcd_mod.init_low_risk_dialogue(name, patient_id, save_session_file=False)
            session.save_to_records(session_filename='对话记录.json')
            qa = _read_json_array(path)
            print(f"[心理咨询] 已为 {name}-{patient_id} 初始化开场白，记录数：{len(qa)}")
        except Exception as e:
            print(f"[心理咨询] 初始化开场白失败：{e}")
            import traceback
            traceback.print_exc()
    # 记录最近流程：心理咨询（不再推进阶段，保持在当前阶段）
    try:
        set_last_flow(name, patient_id, module='psychological', stage=get_current_stage(name, patient_id))
    except Exception:
        pass
    # 返回当前阶段，供前端立即同步显示
    try:
        cur = get_current_stage(name, patient_id)
    except Exception:
        cur = 'T0'
    
    # 获取下一环节的解锁时间（仅当“当前阶段的心理咨询”已完成且记录在时间线中才展示）
    next_unlock_info = None
    try:
        data, _ = init_progress_if_absent(name, patient_id)
        current_flow_stage = data.get('current_flow_stage', '')
        current_flow_module = data.get('current_flow_module', '')
        timeline = data.get('timeline', {}) if isinstance(data.get('timeline'), dict) else {}
        # 返回解锁信息的条件：
        # 1) 当前模块为 consultation，且该阶段咨询已有完成记录（to-do-list 已确认）
        # 2) 当前模块为 article_push（推文推送完成后等待 4 天再进入问卷）
        if (
            (
                current_flow_module == 'consultation'
                and current_flow_stage == cur
                and timeline.get(current_flow_stage, {}).get('consultation')
            )
            or current_flow_module == 'article_push'
        ):
            unlock_status = get_next_module_unlock_status(name, patient_id, current_flow_stage or cur, current_flow_module)
            next_unlock_info = {
                'next_module': unlock_status.get('next_module', ''),
                'next_stage': unlock_status.get('next_stage', ''),
                'unlock_at': unlock_status.get('unlock_at', ''),
                'unlocked': unlock_status.get('unlocked', False)
            }
    except Exception:
        pass
    
    return {
        'records': qa, 
        'current_stage': cur,
        'next_unlock_info': next_unlock_info
    }


@app.get('/api/dialogue/psychological/history-by-stage')
def pcd_history_by_stage(name: str, patient_id: str, stage: str):
    """读取指定阶段的心理咨询对话记录（用于推送后显示上一阶段的对话）"""
    if stage not in STAGES:
        raise HTTPException(400, detail='非法阶段')
    
    path = _pcd_records_path_by_stage(name, patient_id, stage)
    qa = _read_json_array(path)
    
    # 返回当前实际阶段（不是显示阶段）
    try:
        cur = get_current_stage(name, patient_id)
    except Exception:
        cur = 'T0'
    
    # 获取下一环节的解锁时间（基于显示阶段 stage + 当前流程状态）
    next_unlock_info = None
    try:
        data, _ = init_progress_if_absent(name, patient_id)
        current_flow_stage = data.get('current_flow_stage', '')
        current_flow_module = data.get('current_flow_module', '')
        timeline = data.get('timeline', {}) if isinstance(data.get('timeline'), dict) else {}

        # 只在“该显示阶段的心理咨询已完成（consultation）”或“文章推送等待期”时返回解锁信息
        show_unlock = False
        if current_flow_module == 'consultation' and current_flow_stage == stage and timeline.get(current_flow_stage, {}).get('consultation'):
            show_unlock = True
        if current_flow_module == 'article_push':
            show_unlock = True

        if show_unlock:
            unlock_status = get_next_module_unlock_status(name, patient_id, current_flow_stage or stage, current_flow_module)
            next_unlock_info = {
                'next_module': unlock_status.get('next_module', ''),
                'next_stage': unlock_status.get('next_stage', ''),
                'unlock_at': unlock_status.get('unlock_at', ''),
                'unlocked': unlock_status.get('unlocked', False)
            }
    except Exception:
        pass
    
    return {
        'records': qa,
        'current_stage': cur,  # 返回实际阶段
        'display_stage': stage,  # 返回显示阶段
        'next_unlock_info': next_unlock_info
    }


@app.post('/api/dialogue/psychological/send')
def pcd_send(payload: SendMessagePayload):
    if pcd_mod is None:
        raise HTTPException(500, detail='心理咨询模块未加载')
    # 从历史构建会话
    # 若显式指定了阶段（例如：从推文返回后显示上一阶段 T0 的记录），则按该阶段读取与写入
    target_stage = (payload.stage or '').strip().upper()
    if target_stage in STAGES:
        path = _pcd_records_path_by_stage(payload.name, payload.patient_id, target_stage)
        session = pcd_mod.DialogueSession(
            patient_name=payload.name,
            patient_id=payload.patient_id,
            fixed_stage=target_stage,  # 强制将新对话写回该阶段
        )
    else:
        path = _pcd_records_path(payload.name, payload.patient_id)
        session = pcd_mod.DialogueSession(patient_name=payload.name, patient_id=payload.patient_id)
    qa = _read_json_array(path)
    # 回放历史
    label = f"{payload.name}-{payload.patient_id}"
    for pair in qa:
        a = str(pair.get('小慰', '') or '')
        u = str(pair.get(label, '') or '')
        if a:
            session.add_assistant(a)
        if u:
            session.add_patient(u)

    # 统一调用对话生成，内部会处理高危言论并生成合适的回复
    result = pcd_mod.chat_once_and_record(
        session=session,
        user_text=payload.text,
        config=pcd_mod.APIConfig(),
        print_stream=True,
        session_filename='对话记录.json',
        enable_profile_context=True,
        enable_profile_update=True,
    )

    # 外部再进行一次独立的“敏感词/高危表达”判定，用于强制触发人工审核流程
    try:
        swd = SourceFileLoader('swd', os.path.join('src', 'Sensitive_Word_Detection.py')).load_module()
        det = swd.detect_sensitive_and_maybe_route(payload.name, payload.patient_id, payload.text, trigger_human_review=False)
    except Exception:
        det = {'need_human_review': False}

    # 确定是否需要人工审核
    # 来源1：外部敏感词检测模块；来源2：对话生成模块内部判断
    # 第一层（仅结果，不route）：
    # - det 来自 Sensitive_Word_Detection（trigger_human_review=False）
    # - result.get('human_review_triggered') 来自对话模块内部检测（该内部检测仍可能 route；为一致性也纳入二层消歧）
    # 第一层命中判定：
    # - 外部 Sensitive_Word_Detection（trigger_human_review=False）
    # - 对话模块内部 human_review_triggered（可能仍存在）
    #   这里为了与“第一层不直接route”的总原则一致：仅把它当成“需要二层复核”的信号
    need_review_1st = bool((isinstance(det, dict) and det.get('need_human_review')) or bool(result.get('human_review_triggered')))

    confirm_review = False
    disamb = None
    if need_review_1st:
        # 二层消歧判定：同模块历史 + 当前输入（N=6）
        try:
            disamb_mod = SourceFileLoader('disamb', os.path.join('src', 'Disambiguation_Check.py')).load_module()
            history_path = _pcd_records_path(payload.name, payload.patient_id)
            disamb = disamb_mod.check(
                module='psychological',
                patient_name=payload.name,
                patient_id=payload.patient_id,
                current_user_text=payload.text,
                history_path=history_path,
                history_rounds=6,
            )
            confirm_review = bool(isinstance(disamb, dict) and disamb.get('confirm_review'))
        except Exception:
            # 兜底保守：进入人工审核
            confirm_review = True

    if confirm_review:
        # 标记进入人工审核状态（只由二层最终决定）
        try:
            # 触发人工审核时：记录应回到的心理咨询显示阶段 = 当前阶段（current_stage）
            # 因为此刻用户正在该阶段的心理咨询中
            _set_review_state(payload.name, payload.patient_id, status='pending', source='sensitive_word', return_display_stage=get_current_stage(payload.name, payload.patient_id))
            set_human_review_status(payload.name, payload.patient_id, True, source='sensitive_word', reason=(det.get('reason') if isinstance(det, dict) else '') or '')
        except Exception:
            pass
    else:
        # 二层消歧未确认进入人工审核：确保不在管理端“审核列表”出现
        try:
            set_human_review_status(payload.name, payload.patient_id, False)
        except Exception:
            pass

    return {
        'assistant_reply': result.get('assistant_reply', ''),
        'saved_path': result.get('saved_path'),
        'human_review': bool(confirm_review),
        'sensitive_reason': (det.get('reason') if isinstance(det, dict) else '') or result.get('sensitive_reason'),
        'disambiguation': disamb,
    }


@app.post('/api/dialogue/psychological/end')
def pcd_end(payload: LoginPayload):
    # 获取当前阶段
    cur = get_current_stage(payload.name, payload.patient_id)

    # T4 阶段：结束对话直接跳转到最终结束页，并标记整体流程结束
    if cur == 'T4':
        try:
            # 将 T4 的咨询模块标记为完成
            set_module_finished(payload.name, payload.patient_id, cur, 'consultation')
        except Exception as e:
            print(f"[T4 End] 标记模块完成失败: {e}")
        # 标记整体流程已结束（completed）
        try:
            from .treatment_progress_flow_status import mark_flow_finished
            mark_flow_finished(payload.name, payload.patient_id, reason='completed')
        except Exception:
            try:
                # 兼容相对导入失败
                from treatment_progress_flow_status import mark_flow_finished  # type: ignore
                mark_flow_finished(payload.name, payload.patient_id, reason='completed')
            except Exception:
                pass
        # 返回结束指令和文案
        return {'next': 'done', 'message': COMPLETION_MESSAGE}
    
    # T0~T3：需要检查是否已制定当前阶段的 to-do-list
    # 读取用户档案，检查 to-do-list
    profile_path = os.path.join(PROFILE_DIR, f"{payload.name}-{payload.patient_id}.json")
    has_todo = False
    todo_tasks = []
    try:
        if os.path.exists(profile_path):
            with open(profile_path, 'r', encoding='utf-8') as f:
                profile = json.load(f)
            todo_list = profile.get('to-do-list 项目与完成情况', [])
            if isinstance(todo_list, list):
                for item in todo_list:
                    if isinstance(item, dict):
                        stage_tag = str(item.get('制定阶段', '')).strip()
                        task = str(item.get('任务', '')).strip()
                        # 修改：检查当前阶段的任务，而不是下一阶段
                        if stage_tag == cur and task:
                            has_todo = True
                            todo_tasks.append(task)
    except Exception:
        pass
    
    # 若未制定当前阶段的 to-do-list，返回提示引导制定
    if not has_todo:
        prompt = "在结束对话之前，我们还需要一起制定\"To do list\"任务卡，您可以把想要制定的具体任务告诉我哦。如果您不知道的话，可以告诉小慰你现在最想做或者觉得可以放松的事情是什么呢？"
        
        # 将引导语保存到对话记录中
        try:
            path = _pcd_records_path(payload.name, payload.patient_id)
            qa = _read_json_array(path)
            qa.append({'小慰': prompt, f'{payload.name}-{payload.patient_id}': ''})
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(qa, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"[心理咨询] 保存引导语失败: {e}")
        
        return {'next': 'need_todo', 'prompt': prompt, 'target_stage': cur}
    
    # 已制定：返回确认提示，但不立即推进阶段，等待用户确认
    tasks_text = "、".join(todo_tasks[:3]) + ("等" if len(todo_tasks) > 3 else "")
    confirm_prompt = f"在本次对话结束之前，我们再确认一下刚刚一起制定的to-do-list任务，我们将在未来的一周之内完成\"{tasks_text}\"，您有信心完成吗？"
    
    # 将确认提示保存到对话记录中
    try:
        path = _pcd_records_path(payload.name, payload.patient_id)
        qa = _read_json_array(path)
        qa.append({'小慰': confirm_prompt, f'{payload.name}-{payload.patient_id}': ''})
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(qa, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[心理咨询] 保存确认提示失败: {e}")
    

    
    return {
        'next': 'confirm_todo', 
        'confirm_prompt': confirm_prompt,
        'todo_tasks': todo_tasks,
        'current_stage': cur
    }


@app.post('/api/dialogue/psychological/confirm-todo')
def pcd_confirm_todo(payload: LoginPayload):
    """用户确认to-do-list后，显示弹窗并保持在心理咨询页面，保持在当前阶段，3天后才能进入随访"""
    cur = get_current_stage(payload.name, payload.patient_id)
    
    # 记录：心理咨询完成
    try:
        set_module_finished(payload.name, payload.patient_id, cur, 'consultation')
    except Exception:
        pass

    # 不推进阶段！保持在当前阶段，让患者可以继续对话
    # 只更新 last_flow，标记心理咨询已完成
    try:
        set_last_flow(payload.name, payload.patient_id, module='consultation', stage=cur)
    except Exception:
        pass
    
    # 将后续提示保存到对话记录中
    followup_info = '此次对话三天后，您记得来跟小慰聊一下您的进展。在这期间，你也可以随时找我聊天呢。'
    try:
        path = _pcd_records_path(payload.name, payload.patient_id)
        qa = _read_json_array(path)
        qa.append({'小慰': followup_info, f'{payload.name}-{payload.patient_id}': ''})
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(qa, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[心理咨询] 保存后续提示失败: {e}")
    
    # 返回完成提示，前端显示弹窗后保持在心理咨询页面
    return {
        'next': 'stay',
        'message': '本环节已经完成，您可以继续与小慰聊天~',
        'followup_info': followup_info
    }


# ===== 文章推送页：断点恢复与离开确认 =====

@app.post('/api/article-push/enter')
def article_push_enter(payload: ArticlePushEnterPayload):
    """前端进入“文章推送”页面时调用：
    - 记录 last_flow=article_push，确保退出再登录回到推送页
    - 不修改 timeline（避免影响解锁时间计算）
    """
    try:
        set_last_flow(payload.name, payload.patient_id, module='article_push', stage=get_current_stage(payload.name, payload.patient_id))
    except Exception:
        pass
    return {'ok': True, 'payload': _get_article_push_payload(payload.name, payload.patient_id)}


@app.get('/api/article-push/payload')
def article_push_payload(name: str, patient_id: str):
    """获取推送页展示内容（用于重新登录后原样恢复）。"""
    return {'ok': True, 'payload': _get_article_push_payload(name, patient_id)}


@app.post('/api/article-push/leave')
def article_push_leave(payload: ArticlePushLeavePayload):
    """用户点击“好的，我知道了”离开推送页：
    - 清空 payload
    - 清空 last_flow（避免下次登录仍回到推送页）
    说明：不在这里推进流程，流程推进与解锁仍由 timeline/current_flow_module 控制。
    """
    try:
        _clear_article_push_payload(payload.name, payload.patient_id)
    except Exception:
        pass
    try:
        clear_last_flow(payload.name, payload.patient_id)
    except Exception:
        pass
    return {'ok': True}


# -------------- 对话：加强随访 --------------
try:
    efu_mod = SourceFileLoader('efu', os.path.join('src', 'Enhanced_Follow-up.py')).load_module()
except Exception as e:
    efu_mod = None


def _efu_records_path(name: str, pid: str) -> str:
    # 使用“当前阶段”目录保存随访记录（与保存逻辑一致，确保首次进入可读取到开场白）
    cur = get_current_stage(name, pid)
    folder = os.path.join(EFU_DIR, _patient_key(name, pid), _stage_folder_name(cur))
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, '加强随访对话记录.json')


@app.get('/api/dialogue/followup/history')
def efu_history(name: str, patient_id: str):
    # 先根据流程规则，必要时将阶段推进到“随访对应的阶段”（如 T1 咨询 -> T2 随访）
    cur = get_current_stage(name, patient_id)
    try:
        data, _ = init_progress_if_absent(name, patient_id, default_stage='T0')
        current_flow_stage = data.get('current_flow_stage', '')
        current_flow_module = data.get('current_flow_module', '')
        if current_flow_stage and current_flow_module:
            status = get_next_module_unlock_status(name, patient_id, current_flow_stage, current_flow_module)
            next_stage = status.get('next_stage')
            next_module = status.get('next_module')
            # 当流程规则指向“随访”且已解锁时，将 current_stage 推进到规则中的 next_stage
            if status.get('unlocked') and next_module == 'followup' and next_stage in STAGES and next_stage != cur:
                set_current_stage(name, patient_id, next_stage)
                cur = next_stage
    except Exception as e:
        print(f"[加强随访] 根据流程规则推进阶段失败: {e}")
    
    # 检查当前阶段的随访记录是否存在（使用更新后的阶段）
    path = _efu_records_path(name, patient_id)
    qa = _read_json_array(path)
    is_first_entry = (not qa)

    if is_first_entry and efu_mod is not None:
        # 首次进入，初始化随访会话并保存
        session = efu_mod.init_follow_up_session(name, patient_id, save_session_file=True)
        efu_mod.save_followup_records(session)
        qa = _read_json_array(path)

    # 记录最近流程：加强随访
    try:
        set_last_flow(name, patient_id, module='followup', stage=cur)
    except Exception:
        pass
    
    return {'records': qa, 'current_stage': cur}


@app.post('/api/dialogue/followup/send')
def efu_send(payload: SendMessagePayload):
    if efu_mod is None:
        raise HTTPException(500, detail='加强随访模块未加载')
    # 从历史构建会话
    path = _efu_records_path(payload.name, payload.patient_id)
    qa = _read_json_array(path)
    session = pcd_mod.DialogueSession(patient_name=payload.name, patient_id=payload.patient_id)
    # 回放历史
    label = f"{payload.name}-{payload.patient_id}"
    for pair in qa:
        a = str(pair.get('小慰', '') or '')
        u = str(pair.get(label, '') or '')
        if a:
            session.add_assistant(a)
        if u:
            session.add_patient(u)
    # 一轮随访：内部已包含敏感词识别逻辑；即使触发人工审核也会正常生成本轮回复
    result = efu_mod.chat_follow_up_once(
        session=session,
        user_text=payload.text,
        config=pcd_mod.APIConfig(),
        print_stream=False,
        session_filename='加强随访对话记录.json',
        enable_profile_context=True,
        enable_profile_update=True,
    )
    # 保存为随访记录文件
    efu_mod.save_followup_records(session)
    # 第一层命中由对话模块内部检测给出（human_review_triggered）。
    # 为减少误伤：在进入等待界面前，统一走二层消歧判定。
    need_review_1st = bool(result.get('human_review_triggered'))

    confirm_review = False
    disamb = None
    if need_review_1st:
        try:
            disamb_mod = SourceFileLoader('disamb', os.path.join('src', 'Disambiguation_Check.py')).load_module()
            history_path = _efu_records_path(payload.name, payload.patient_id)
            disamb = disamb_mod.check(
                module='followup',
                patient_name=payload.name,
                patient_id=payload.patient_id,
                current_user_text=payload.text,
                history_path=history_path,
                history_rounds=6,
            )
            confirm_review = bool(isinstance(disamb, dict) and disamb.get('confirm_review'))
        except Exception:
            confirm_review = True

    if confirm_review:
        try:
            _set_review_state(payload.name, payload.patient_id, status='pending', source='follow_up', return_display_stage=get_current_stage(payload.name, payload.patient_id))
            set_human_review_status(payload.name, payload.patient_id, True, source='follow_up', reason='随访对话触发人工审核（经二层消歧确认）')
        except Exception:
            pass
    else:
        # 二层消歧未确认进入人工审核：确保不在管理端“审核列表”出现
        try:
            set_human_review_status(payload.name, payload.patient_id, False)
        except Exception:
            pass

    return {'assistant_reply': result.get('assistant_reply', ''), 'human_review': bool(confirm_review), 'disambiguation': disamb}


@app.post('/api/dialogue/followup/end')
def efu_end(payload: LoginPayload):
    if efu_mod is None:
        raise HTTPException(500, detail='加强随访模块未加载')
    
    cur = get_current_stage(payload.name, payload.patient_id)
    
    # 记录：随访完成
    try:
        set_module_finished(payload.name, payload.patient_id, cur, 'followup')
    except Exception:
        pass

    # 推送两篇文章：在已有随访会话历史基础上追加推文文本，避免覆盖此前对话记录
    # 1) 读取现有随访记录
    path = _efu_records_path(payload.name, payload.patient_id)
    qa = _read_json_array(path)
    # 2) 回放为会话
    session = pcd_mod.DialogueSession(patient_name=payload.name, patient_id=payload.patient_id)
    label = f"{payload.name}-{payload.patient_id}"
    for pair in (qa or []):
        a = str(pair.get('小慰', '') or '')
        u = str(pair.get(label, '') or '')
        if a:
            session.add_assistant(a)
        if u:
            session.add_patient(u)
    # 3) 退出随访时追加推文文本，并保存到同一随访记录文件
    push = efu_mod.push_articles_on_exit(session)
    
    # 记录：文章推送完成
    try:
        set_module_finished(payload.name, payload.patient_id, cur, 'article_push')
    except Exception:
        pass

    # 获取推送信息
    urls = push.get('pushed_articles', []) if isinstance(push, dict) else []
    push_text = push.get('text', '') if isinstance(push, dict) else ''

    # 计算应该显示的阶段（上一个阶段的心理咨询对话）
    # 因为在efu_history中首次进入随访时已经推进了阶段，所以当前阶段已经是新阶段
    # 但前端需要显示上一个阶段的心理咨询对话记录
    try:
        idx = STAGES.index(cur)
        display_stage = STAGES[max(0, idx - 1)]  # 上一个阶段（仅用于前端显示）
    except ValueError:
        display_stage = 'T0'
    
    # 将推送页所需展示内容持久化，确保“退出再登录”可原样恢复推送页
    # - payload 与 last_flow 分离：payload 保存展示内容；last_flow 保存当前所在模块
    try:
        _save_article_push_payload(payload.name, payload.patient_id, {
            'push_text': push_text,
            'urls': urls,
            'display_stage': display_stage,
            'hide_end_button': True,
            'current_stage': cur,
        })
    except Exception:
        pass

    # 记录断点：当前处于“文章推送”界面（用于退出再登录返回该界面）
    try:
        set_last_flow(payload.name, payload.patient_id, module='article_push', stage=cur)
    except Exception:
        pass

    # 返回推送信息，告知前端跳转到推文推送页面（保持现有前端流程兼容）
    return {
        'next': 'psychological',
        'display_stage': display_stage,
        'current_stage': cur,
        'push_text': push_text,
        'urls': urls,
        'hide_end_button': True
    }


@app.post('/api/stage/complete', response_model=StageCompleteResult)
def stage_complete(name: str, patient_id: str, stage: str):
    if stage not in STAGES or stage == 'T0':
        raise HTTPException(400, detail='阶段不合法或不支持通过该接口完成')
    # 记录：阶段问卷完成
    try:
        set_module_finished(name, patient_id, stage, 'questionnaire')
    except Exception:
        pass

    # 若仍有缺失直接返回提示
    missing = _main.list_missing_questionnaires(name, patient_id, stage)
    if missing:
        raise HTTPException(400, detail=f'{stage} 阶段仍有未完成问卷')
    # 自动计分
    _main._auto_score_stage(name, patient_id, stage)
    # 计算 BSI
    bsi = _main.compute_bsi_total_for_stage(name, patient_id, stage)
    if bsi is None:
        raise HTTPException(500, detail=f'无法计算 {stage} BSI 总分')
    print(f"[{stage}] BSI-53 总分：{bsi}")
    # BSI 高分 → 专业转诊
    if bsi >= 63:
        print(f'[{stage}] BSI≥63 → 建议进入专业转诊界面。')
        return StageCompleteResult(next='referral', bsi_total=bsi)
    # 取风险组（优先使用 T0 持久化）
    data, _ = init_progress_if_absent(name, patient_id, default_stage='T0')
    risk_group = data.get('risk_group')
    if not risk_group:
        try:
            risk_mod = SourceFileLoader('risk_identification', os.path.join('src', 'Risk_Identification.py')).load_module()
            t0_dir = os.path.join(COMPLETED_DIR, _patient_key(name, patient_id), _stage_folder_name('T0'))
            risk_group, _, _ = risk_mod.predict_risk_group(name, patient_id, t0_dir)
            if risk_group:
                data['risk_group'] = risk_group
                with open(progress_json_path(name, patient_id), 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
    if not risk_group:
        raise HTTPException(500, detail='未能获得 T0 风险组，流程中断')
    # T1~T4 问卷完成后：不推进 current_stage，直接进入本阶段的心理咨询
    # （T4 问卷完成后也进入 T4 心理咨询，不再直接结束）
    # 若已完成一次“嵌入式问答”并被允许继续，则后续阶段即使为高风险组也不再进入嵌入式问答
    try:
        data2, _p = init_progress_if_absent(name, patient_id, default_stage='T0')
        qa_done = bool(data2.get('embedded_qa_done', False))
    except Exception:
        qa_done = False
    if stage == 'T1' and (risk_group != '低风险组') and (not qa_done):
        next_page = 'qa'
    else:
        next_page = 'psychological'
    return StageCompleteResult(next=next_page, risk_group=risk_group, bsi_total=bsi)

# -------------- 对话：嵌入式问答（简化：按子阶段保存/回复） --------------
_hrqa = SourceFileLoader('hrqa', os.path.join('src', 'Psychology-Embedded_Q&A.py')).load_module()

_DEF_QA_FILES = {
    'suicide': '自杀倾向筛查-对话记录.json',
    'self_harm': '自伤行为筛查-对话记录.json',
    'somatization': '躯体化症状评估-对话记录.json',
}


def _qa_records_path(name: str, pid: str, substage: str) -> str:
    # 固定保存到 T1 阶段（嵌入式问答仅存在于 T1）
    folder = os.path.join(PEQ_DIR, _patient_key(name, pid), _stage_folder_name('T1'))
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, _DEF_QA_FILES.get(substage, _DEF_QA_FILES['suicide']))


@app.get('/api/dialogue/qa/history')
def qa_history(name: str, patient_id: str, substage: str = 'suicide'):
    path = _qa_records_path(name, patient_id, substage)
    qa = _read_json_array(path)
    return {'records': qa}

# ===== 新：嵌入式问答 单窗口顺序对话 =====

def _qa2_folder(name: str, pid: str) -> str:
    # 固定保存到 T1 阶段（嵌入式问答仅存在于 T1）
    folder = os.path.join(PEQ_DIR, _patient_key(name, pid), _stage_folder_name('T1'))
    os.makedirs(folder, exist_ok=True)
    return folder

def _qa2_records_path(name: str, pid: str) -> str:
    return os.path.join(_qa2_folder(name, pid), '嵌入式问答-对话记录.json')

def _qa2_state_path(name: str, pid: str) -> str:
    return os.path.join(_qa2_folder(name, pid), '_qa2_state.json')


def _qa2_read_state(name: str, pid: str) -> Dict:
    p = _qa2_state_path(name, pid)
    if os.path.exists(p):
        try:
            with open(p, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    return {'stage': 'suicide', 'som_idx': 0}


def _qa2_write_state(name: str, pid: str, state: Dict) -> None:
    p = _qa2_state_path(name, pid)
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def _qa2_load_session(name: str, pid: str) -> 'pcd_mod.DialogueSession':
    session = pcd_mod.DialogueSession(patient_name=name, patient_id=pid)
    path = _qa2_records_path(name, pid)
    qa = _read_json_array(path)
    label = f"{name}-{pid}"
    for pair in qa:
        a = str(pair.get('小慰', '') or '')
        u = str(pair.get(label, '') or '')
        if a:
            session.add_assistant(a)
        if u:
            session.add_patient(u)
    return session


def _qa2_save_session(name: str, pid: str, session: 'pcd_mod.DialogueSession') -> str:
    # 直接写入到 嵌入式问答 目录，避免 DialogueSession 默认写入“心理咨询”目录的问题
    qa_list = []
    try:
        if hasattr(session, 'to_qa_list'):
            qa_list = session.to_qa_list()  # type: ignore
    except Exception:
        qa_list = []
    path = _qa2_records_path(name, pid)
    _save_json_array(path, qa_list)
    return path


@app.get('/api/dialogue/qa2/history')
def qa2_history(name: str, patient_id: str):
    state = _qa2_read_state(name, patient_id)
    path = _qa2_records_path(name, patient_id)
    qa = _read_json_array(path)
    label = f"{name}-{patient_id}"
    if not qa:
        # 初始化：写入开场白与第一问为两条独立记录，避免序列化时丢失开场白
        init_list = [
            {'小慰': _hrqa.EMBEDDED_QA_OPENING_TEXT, label: ''},
            {'小慰': _hrqa.SUICIDE_SCREENING_QUESTION, label: ''},
        ]
        _save_json_array(path, init_list)
        state = {'stage': 'suicide', 'som_idx': 0}
        _qa2_write_state(name, patient_id, state)
        qa = _read_json_array(path)
    else:
        # 兼容修复：若历史缺少开场白且第一条是第一问，则补上开场白到首行
        try:
            has_opening = any(isinstance(row, dict) and str(row.get('小慰','')).strip() == str(_hrqa.EMBEDDED_QA_OPENING_TEXT).strip() for row in (qa or []))
            if not has_opening and isinstance(qa, list) and len(qa) > 0:
                first_assistant = str((qa[0] or {}).get('小慰','')).strip()
                if first_assistant == str(_hrqa.SUICIDE_SCREENING_QUESTION).strip():
                    qa.insert(0, {'小慰': _hrqa.EMBEDDED_QA_OPENING_TEXT, label: ''})
                    _save_json_array(path, qa)
        except Exception:
            pass
    # 记录最近流程：嵌入式问答
    try:
        set_last_flow(name, patient_id, module='qa', stage=get_current_stage(name, patient_id))
    except Exception:
        pass
    # 若当前仍为 T0（T0问卷已完成且进入首次“嵌入式问答”），将当前阶段推进到 T1

    # 返回当前阶段，供前端同步显示
    try:
        cur = get_current_stage(name, patient_id)
    except Exception:
        cur = 'T0'
    return {'records': qa, 'state': state, 'current_stage': cur}


@app.post('/api/dialogue/qa2/send')
def qa2_send(payload: SendMessagePayload):
    if pcd_mod is None or _hrqa is None:
        raise HTTPException(500, detail='模型模块未加载')
    name, pid, text = payload.name, payload.patient_id, payload.text
    state = _qa2_read_state(name, pid)
    session = _qa2_load_session(name, pid)
    cfg = pcd_mod.APIConfig()

    current = state.get('stage') or 'suicide'
    if current == 'suicide':
        res = _hrqa.suicide_screening_once(session=session, user_text=text, config=cfg, print_stream=False, session_filename='嵌入式问答-对话记录.json')
        _qa2_save_session(name, pid, session)
        label, reason = _hrqa._classify_stage_via_llm(session, _hrqa.SUICIDE_SYSTEM_PROMPT, cfg)
        if label == '阳性':
            try:
                _hrqa._save_stage_result(session, '自杀倾向筛查', label, reason or '')
            except Exception:
                pass
            # 保持“嵌入式问答”原有方式不变：阳性直接进入人工审核等待界面
            try:
                set_human_review_status(name, pid, True, source='embedded_qa', reason=str(reason or '自杀倾向筛查阳性'))
            except Exception:
                pass
            try:
                _set_review_state(name, pid, status='pending', source='embedded')
            except Exception:
                pass
            return {'assistant_reply': res.get('assistant_reply', ''), 'human_review': True}
        if label == '阴性':
            try:
                _hrqa._save_stage_result(session, '自杀倾向筛查', label, reason or '')
            except Exception:
                pass
            # 进入下一阶段并输出下一问
            session.add_assistant(_hrqa.SELF_HARM_SCREENING_QUESTION)
            _qa2_save_session(name, pid, session)
            state['stage'] = 'self_harm'
            _qa2_write_state(name, pid, state)
            return {'assistant_reply': res.get('assistant_reply', ''), 'human_review': False}
        return {'assistant_reply': res.get('assistant_reply', ''), 'human_review': False}

    if current == 'self_harm':
        res = _hrqa.self_harm_screening_once(session=session, user_text=text, config=cfg, print_stream=False, session_filename='嵌入式问答-对话记录.json')
        _qa2_save_session(name, pid, session)
        label, reason = _hrqa._classify_stage_via_llm(session, _hrqa.SELF_HARM_SYSTEM_PROMPT, cfg)
        if label == '阳性':
            try:
                _hrqa._save_stage_result(session, '自伤行为筛查', label, reason or '')
            except Exception:
                pass

            # 保持“嵌入式问答”原有方式不变：阳性直接进入人工审核等待界面
            try:
                set_human_review_status(name, pid, True, source='embedded_qa', reason=str(reason or '自伤行为筛查阳性'))
            except Exception:
                pass
            try:
                _set_review_state(name, pid, status='pending', source='embedded')
            except Exception:
                pass
            return {'assistant_reply': res.get('assistant_reply', ''), 'human_review': True}
        if label == '阴性':
            try:
                _hrqa._save_stage_result(session, '自伤行为筛查', label, reason or '')
            except Exception:
                pass
            # 进入躯体化 Q1
            session.add_assistant(_hrqa.SOMATIZATION_Q1)
            _qa2_save_session(name, pid, session)
            state['stage'] = 'somatization'
            state['som_idx'] = 0
            _qa2_write_state(name, pid, state)
            return {'assistant_reply': res.get('assistant_reply', ''), 'human_review': False}
        return {'assistant_reply': res.get('assistant_reply', ''), 'human_review': False}

    # 躯体化四问
    if current == 'somatization':
        # 将患者回答写入并保存
        session.add_patient(text or '')
        _qa2_save_session(name, pid, session)
        idx = int(state.get('som_idx') or 0)
        idx += 1
        if idx < 4:
            # 输出下一问
            next_q = [_hrqa.SOMATIZATION_Q1, _hrqa.SOMATIZATION_Q2, _hrqa.SOMATIZATION_Q3, _hrqa.SOMATIZATION_Q4][idx]
            session.add_assistant(next_q)
            _qa2_save_session(name, pid, session)
            state['som_idx'] = idx
            _qa2_write_state(name, pid, state)
            return {'assistant_reply': '', 'human_review': False}
        else:
            # 四问完毕 → LLM 判定
            label_info = _hrqa._classify_somatization_via_llm(session, cfg)
            if isinstance(label_info, tuple) and len(label_info) == 3:
                all_done, lab, reason = label_info
            else:
                all_done, lab, reason = True, None, None
            if all_done and lab == '阳性':
                try:
                    _hrqa._save_stage_result(session, '躯体化症状评估', lab, reason or '')
                except Exception:
                    pass
                try:
                    # 标记“正在人工审核”（供管理端列表识别）
                    set_human_review_status(name, pid, True, source='embedded_qa', reason=str(reason or '躯体化症状评估阳性'))
                except Exception:
                    pass
                try:
                    _set_review_state(name, pid, status='pending', source='embedded')
                except Exception:
                    pass
                return {'assistant_reply': '', 'human_review': True}
            # 阴性或无法判定 → 进入心理咨询（标记已完成一次嵌入式问答）
            try:
                _hrqa._save_stage_result(session, '躯体化症状评估', lab or '阴性', reason or '按阴性处理')
            except Exception:
                pass
            # 标记已完成一次嵌入式问答
            try:
                data2, p2 = init_progress_if_absent(name, pid, default_stage='T0')
                data2['embedded_qa_done'] = True
                with open(progress_json_path(name, pid), 'w', encoding='utf-8') as f:
                    json.dump(data2, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
            return {'assistant_reply': '', 'human_review': False, 'next': 'psychological'}

    return {'assistant_reply': '', 'human_review': False}


@app.post('/api/dialogue/qa/send')
def qa_send(payload: SendMessagePayload):
    """嵌入式问答一轮 + LLM 判定阳性/阴性。
    - 自杀/自伤：使用 _hrqa._classify_stage_via_llm
    - 躯体化：使用 _hrqa._classify_somatization_via_llm（仅在四问齐全时判定）
    命中阳性 → 标记 human_review pending（source='embedded'）并让前端进入等待页。
    """
    if pcd_mod is None or _hrqa is None:
        raise HTTPException(500, detail='模型模块未加载')
    sub = (payload.substage or 'suicide').strip()
    path = _qa_records_path(payload.name, payload.patient_id, sub)
    qa = _read_json_array(path)

    # 构造会话（重放历史）
    session = pcd_mod.DialogueSession(patient_name=payload.name, patient_id=payload.patient_id)
    label_k = f"{payload.name}-{payload.patient_id}"
    for pair in qa:
        a = str(pair.get('小慰', '') or '')
        u = str(pair.get(label_k, '') or '')
        if a:
            session.add_assistant(a)
        if u:
            session.add_patient(u)

    # 先执行一轮问答并写入该子阶段文件
    cfg = pcd_mod.APIConfig()
    filename = _DEF_QA_FILES.get(sub, _DEF_QA_FILES['suicide'])
    if sub == 'suicide':
        res = _hrqa.suicide_screening_once(session=session, user_text=payload.text, config=cfg, print_stream=False, session_filename=filename)
        stage_name = '自杀倾向筛查'
        # 判定阳/阴
        label, reason = _hrqa._classify_stage_via_llm(session, _hrqa.SUICIDE_SYSTEM_PROMPT, cfg)
    elif sub == 'self_harm':
        res = _hrqa.self_harm_screening_once(session=session, user_text=payload.text, config=cfg, print_stream=False, session_filename=filename)
        stage_name = '自伤行为筛查'
        label, reason = _hrqa._classify_stage_via_llm(session, _hrqa.SELF_HARM_SYSTEM_PROMPT, cfg)
    else:
        res = _hrqa.somatization_screening_once(session=session, user_text=payload.text, config=cfg, print_stream=False, session_filename=filename)
        stage_name = '躯体化症状评估'
        all_done, label, reason = _hrqa._classify_somatization_via_llm(session, cfg)
        # 未完成四问时不做阳性处理
        if all_done is not True:
            label = None

    # 持久化判定结果（若有）
    try:
        if label in ['阳性', '阴性']:
            _hrqa._save_stage_result(session, stage_name, label, reason or '')
    except Exception:
        pass

    # 命中阳性 → 进入人工审核
    if label == '阳性':
        try:
            _set_review_state(payload.name, payload.patient_id, status='pending', source='embedded')
            # 同步写入 in_human_review 标记
            set_human_review_status(payload.name, payload.patient_id, True, source='embedded_qa', reason=str(reason or stage_name + '阳性'))
        except Exception:
            pass
        return {'assistant_reply': res.get('assistant_reply', ''), 'human_review': True}

    return {'assistant_reply': res.get('assistant_reply', ''), 'human_review': False}


@app.post('/api/dialogue/qa/end')
def qa_end(payload: SendMessagePayload):
    # 简化处理：结束后进入心理咨询
    return {'next': 'psychological'}


# -------------- 对话：专业转诊（简化为对话与记录） --------------
_pr = SourceFileLoader('pr', os.path.join('src', 'Professional_Referral.py')).load_module()


def _pr_records_path(name: str, pid: str) -> str:
    folder = os.path.join(PR_DIR, _patient_key(name, pid))
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, '专业转诊对话记录.json')

def _pr_state_path(name: str, pid: str) -> str:
    folder = os.path.join(PR_DIR, _patient_key(name, pid))
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, '_state.json')


def _pr_read_state(name: str, pid: str) -> Dict:
    p = _pr_state_path(name, pid)
    if os.path.exists(p):
        try:
            with open(p, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    return {'stage': 'q1', 'crowd': '', 'loc_raw': '', 'province': '', 'city': '', 'fee_pref': ''}


def _pr_write_state(name: str, pid: str, st: Dict) -> None:
    p = _pr_state_path(name, pid)
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(st, f, ensure_ascii=False, indent=2)


@app.get('/api/dialogue/referral/history')
def pr_history(name: str, patient_id: str):
    path = _pr_records_path(name, patient_id)
    qa = _read_json_array(path)
    if not qa:
        # 开场白 + 第一问
        qa = [
            {'小慰': _pr.OPENING_TEXT, f'{name}-{patient_id}': ''},
            {'小慰': _pr.Q1_TEXT, f'{name}-{patient_id}': ''},
        ]
        _save_json_array(path, qa)
        # 初始化状态机为 q1
        _pr_write_state(name, patient_id, {
            'stage': 'q1', 'crowd': '', 'loc_raw': '', 'province': '', 'city': '', 'fee_pref': ''
        })
    # 记录最近流程：专业转诊
    try:
        set_last_flow(name, patient_id, module='referral', stage=get_current_stage(name, patient_id))
    except Exception:
        pass
    # 返回当前阶段，供前端同步显示
    try:
        cur = get_current_stage(name, patient_id)
    except Exception:
        cur = 'T0'
    return {'records': qa, 'current_stage': cur}


@app.post('/api/dialogue/referral/send')
def pr_send(payload: SendMessagePayload):
    path = _pr_records_path(payload.name, payload.patient_id)
    qa = _read_json_array(path)
    label = f"{payload.name}-{payload.patient_id}"
    st = _pr_read_state(payload.name, payload.patient_id)
    stage = st.get('stage') or 'q1'

    # 写入患者输入
    qa.append({'小慰': '', label: payload.text})

    # 敏感词识别：保持“专业转诊”原有方式不变（第一层命中即进入人工审核等待界面）
    try:
        swd = SourceFileLoader('swd', os.path.join('src', 'Sensitive_Word_Detection.py')).load_module()
        det = swd.detect_and_route(payload.name, payload.patient_id, payload.text)
        if isinstance(det, dict) and det.get('need_human_review'):
            _save_json_array(path, qa)
            try:
                _set_review_state(payload.name, payload.patient_id, status='pending', source='sensitive_word')
                set_human_review_status(payload.name, payload.patient_id, True, source='sensitive_word', reason=det.get('reason') or '')
            except Exception:
                pass
            return {'assistant_reply': '', 'human_review': True}
    except Exception:
        pass

    # 未触发人审：继续转诊状态机流程

    # 状态机：Q1 → Q2 → Q3 → 推荐
    if stage == 'q1':
        st['crowd'] = payload.text.strip()
        qa.append({'小慰': _pr.Q2_TEXT, label: ''})
        st['stage'] = 'q2'
        _save_json_array(path, qa)
        _pr_write_state(payload.name, payload.patient_id, st)
        return {'assistant_reply': _pr.Q2_TEXT}

    if stage == 'q2':
        st['loc_raw'] = payload.text.strip()
        # 位置解析：先 LLM，再回退本地解析
        try:
            prov, city = _pr._resolve_location_via_llm(st['loc_raw'])
        except Exception:
            prov, city = '', ''
        if not prov and not city:
            try:
                p_raw, c_raw = _pr._normalize_location(st['loc_raw'])
                prov, city = _pr._to_dataset_format(p_raw, c_raw)
            except Exception:
                prov, city = '', ''
        st['province'], st['city'] = prov or '', city or ''
        qa.append({'小慰': _pr.Q3_TEXT, label: ''})
        st['stage'] = 'q3'
        _save_json_array(path, qa)
        _pr_write_state(payload.name, payload.patient_id, st)
        return {'assistant_reply': _pr.Q3_TEXT}

    if stage == 'q3':
        st['fee_pref'] = payload.text.strip()
        qa.append({'小慰': _pr.ENDING_TEXT, label: ''})
        # 生成推荐
        prefs = {
            '患者': payload.name,
            '编号': payload.patient_id,
            '人群类型': st.get('crowd',''),
            '位置原文': st.get('loc_raw',''),
            '省份': st.get('province',''),
            '城市': st.get('city',''),
            '费用偏好': st.get('fee_pref',''),
        }
        # 保存偏好 JSON
        try:
            pref_dir = os.path.join(PR_DIR, _patient_key(payload.name, payload.patient_id))
            os.makedirs(pref_dir, exist_ok=True)
            pref_path = os.path.join(pref_dir, '专业转诊偏好.json')
            with open(pref_path, 'w', encoding='utf-8') as f:
                json.dump(prefs, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
        # 读取机构并弱筛选
        try:
            df = _pr._read_institutions()
            df_sel = _pr._weak_filter_region_only(df, province=prefs['省份'], city=prefs['城市'])
            recs = _pr._call_llm_select_top5(prefs, df_sel)
        except Exception:
            recs = []
        # 将推荐整理成对话文本
        if recs:
            lines = ['为您推荐以下机构：']
            for i, r in enumerate(recs[:5], 1):
                lines.append(f"[{i}] {r.get('医院/机构名称','')}")
                lines.append(f"  省份：{r.get('省份','')}  城市：{r.get('城市','')}")
                lines.append(f"  热线名称：{r.get('热线名称','')}")
                lines.append(f"  服务人群：{r.get('服务人群','')}")
                lines.append(f"  服务时间：{r.get('服务时间','')}")
                lines.append(f"  热线号码：{r.get('热线号码','')}")
                lines.append(f"  是否免费：{r.get('是否免费','')}")
                lines.append(f"  数据来源：{r.get('数据来源','')}")
                lines.append("")  # 机构之间空一行，便于阅读
            reply = "\n" + "\n".join(lines)
        else:
            reply = '暂未找到可推荐的机构（可能是机构清单未就绪或地区不匹配）。'
        qa.append({'小慰': reply, label: ''})
        _save_json_array(path, qa)
        st['stage'] = 'done'
        _pr_write_state(payload.name, payload.patient_id, st)
        return {'assistant_reply': reply}

    # 若已完成：简单回覆
    qa.append({'小慰': '我们已完成转诊流程，如需重新开始请告知。', label: ''})
    _save_json_array(path, qa)
    return {'assistant_reply': '我们已完成转诊流程，如需重新开始请告知。'}


# -------------- 结束页文案 --------------
COMPLETION_MESSAGE = (
    "感谢你过去这段时间的真诚分享。我们的智能体心理咨询对话，到这里就暂时告一段落了。\n\n"
    "这段特别的对话旅程虽然结束了，但我们的研究支持还在继续。为了全面评估这次对话的长期效果，在接下来的一周内，我们的研究助理会通过你预留的联系方式与你取得联系。\n\n"
    "届时，会邀请你线上完成几份简短的后续评估问卷，这能帮助我们了解你近期的感受和变化。同时，可能还会有一个简单的随访交流。希望您能保持通讯畅通。\n\n"
    "再次衷心感谢你一路的坚持。你的每一次参与，都为这项帮助更多青少年的研究提供了无比珍贵的支持。祝你一切顺利！"
)

@app.post('/api/dialogue/referral/end')
def pr_end(payload: LoginPayload):
    # 标记整体流程已结束：专业转诊
    try:
        from .treatment_progress_flow_status import mark_flow_finished
        mark_flow_finished(payload.name, payload.patient_id, reason='referral')
    except Exception:
        try:
            from treatment_progress_flow_status import mark_flow_finished  # type: ignore
            mark_flow_finished(payload.name, payload.patient_id, reason='referral')
        except Exception:
            pass

    # 返回完成状态与结束页文案，前端据此进入“运行结束”界面
    return {'next': 'done', 'message': COMPLETION_MESSAGE}


# -------------- 进度/阶段显示 --------------
@app.get('/api/progress')
def progress(name: str, patient_id: str):
    data, _ = init_progress_if_absent(name, patient_id, default_stage='T0')
    return data


class SetStagePayload(BaseModel):
    name: str
    patient_id: str
    stage: str


@app.post('/api/progress/set-stage')
def set_stage_api(payload: SetStagePayload):
    """设置患者当前阶段（用于推送后回退到上一阶段）"""
    if payload.stage not in STAGES:
        raise HTTPException(400, detail=f'非法阶段：{payload.stage}')
    try:
        set_current_stage(payload.name, payload.patient_id, payload.stage)
        return {'ok': True, 'stage': payload.stage}
    except Exception as e:
        raise HTTPException(500, detail=f'设置阶段失败：{e}')


# -------------- 人工审核状态与审批 --------------

from datetime import datetime


def _read_progress_json(name: str, patient_id: str) -> Tuple[Dict, str]:
    data, _ = init_progress_if_absent(name, patient_id, default_stage='T0')
    return data, progress_json_path(name, patient_id)


def _write_progress_json(path: str, data: Dict) -> None:
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _set_review_state(name: str, patient_id: str, *, status: str, source: Optional[str] = None, next_page: Optional[str] = None, return_display_stage: Optional[str] = None) -> Dict:
    data, path = _read_progress_json(name, patient_id)
    rv = data.get('human_review') or {}
    if status == 'pending':
        # pending: 不要覆盖历史字段（尤其是 allow/next），只更新必要字段，避免丢失 return_display_stage
        rv = rv if isinstance(rv, dict) else {}
        rv.update({
            'status': 'pending',
            'source': source or rv.get('source') or '',
            'set_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        })
        # 在 pending 阶段不强制清空 next/allow（保留既有值，或留空），仅在显式传入时更新
        if 'next' not in rv:
            rv['next'] = None
        if 'allow' not in rv:
            rv['allow'] = None
        if return_display_stage:
            rv['return_display_stage'] = return_display_stage
        else:
            rv['return_display_stage'] = rv.get('return_display_stage') or ''
    elif status == 'resolved':
        rv.update({
            'status': 'resolved',
            'resolved_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'next': next_page,
        })
        # 保留 return_display_stage 不被覆盖，除非显式传入
        if return_display_stage is not None:
            rv['return_display_stage'] = return_display_stage
    else:
        rv.update({'status': status})
    data['human_review'] = rv
    _write_progress_json(path, data)
    return rv


@app.get('/api/review/status')
def review_status(name: str, patient_id: str):
    data, _ = _read_progress_json(name, patient_id)
    rv = data.get('human_review') or {}
    status = rv.get('status') or 'none'
    # 若 human_review 中没有 source，则从 human_review_meta 中读取
    src = rv.get('source')
    if not src:
        meta = data.get('human_review_meta') or {}
        src = meta.get('source')
    return {
        'status': status,
        'source': src,
        'next': rv.get('next'),
        'allow': rv.get('allow'),
        'return_display_stage': rv.get('return_display_stage') or '',
    }


class ReviewResolvePayload(BaseModel):
    name: str
    patient_id: str
    allow: bool


@app.post('/api/review/resolve')
def review_resolve(payload: ReviewResolvePayload):
    # 由管理端调用：依据后端智能体“回退规划”决定患者回到哪里
    try:
        pcb = SourceFileLoader('progress_cb', os.path.join('src', 'Progress_Callback.py')).load_module()
        data, _ = _read_progress_json(payload.name, payload.patient_id)
        source = (data.get('human_review') or {}).get('source') or 'counseling'
        next_page = 'psychological'
        if hasattr(pcb, 'plan_next_after_human_review'):
            next_page = pcb.plan_next_after_human_review(bool(payload.allow), str(source))
        rv = _set_review_state(payload.name, payload.patient_id, status='resolved', next_page=next_page)
        # 审核结束后，根据 allow 结果更新 in_human_review 状态
        try:
            set_human_review_status(payload.name, payload.patient_id, False)
        except Exception:
            pass
        return {'ok': True, 'next': next_page, 'review': rv}
    except Exception as e:
        raise HTTPException(500, detail=f'审核决策失败：{e}')
