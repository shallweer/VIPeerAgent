# -*- coding: utf-8 -*-
"""
管理后台 API（只读 + 动作透传）
- 不修改既有后端业务逻辑，仅作为文件读取与既有流程入口的适配层
- 认证：硬编码 admin/sysuxwadmin，登录返回内存令牌；其它接口用 Authorization: Bearer <token>

运行：
  uvicorn src.admin_api:app --host 0.0.0.0 --port 8001 --reload
"""
from __future__ import annotations

import os
import io
import json
import uuid
from datetime import datetime
from typing import Dict, List, Optional, Tuple
import shutil
from datetime import datetime

from fastapi import FastAPI, HTTPException, Body, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import pandas as pd
from importlib.machinery import SourceFileLoader

# 审核状态持久化
try:
    from .treatment_progress import set_human_review_status
except Exception:
    # 兼容直接运行为脚本的相对导入失败
    from treatment_progress import set_human_review_status  # type: ignore

# 目录常量（与项目根目录相对）
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CQ_DIR   = os.path.join(PROJECT_ROOT, 'Completed_Questionnaires')
PCD_DIR  = os.path.join(PROJECT_ROOT, 'Psychological_Counseling_Dialogue_Records')
EFU_DIR  = os.path.join(PROJECT_ROOT, 'Enhanced_Follow-up_Records')
PEQ_DIR  = os.path.join(PROJECT_ROOT, 'Psychology-Embedded_Q&A_Records')
PR_DIR   = os.path.join(PROJECT_ROOT, 'Professional_Referral_Records')
PROFILE_DIR = os.path.join(PROJECT_ROOT, 'Patient_Profile')
RISK_DIR = os.path.join(PROJECT_ROOT, 'Patient_Risk_Identification')
PTP_DIR  = os.path.join(PROJECT_ROOT, 'Patient_Treatment_Progress')

STAGES = ["T0","T1","T2","T3","T4"]

# ---------------- 认证（内存令牌） ----------------
TOKENS: Dict[str, str] = {}  # token -> username (保留内存变量以兼容，但实际使用持久化文件)
TOKENS_DIR = os.path.join(PROJECT_ROOT, 'Visualized_Interactive_Interface', 'admin_tokens')
TOKENS_FILE = os.path.join(TOKENS_DIR, 'admin_tokens.json')

def _load_tokens() -> Dict[str, str]:
    try:
        with open(TOKENS_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def _save_tokens(tokens: Dict[str, str]) -> None:
    try:
        # 确保目录存在
        os.makedirs(TOKENS_DIR, exist_ok=True)
        with open(TOKENS_FILE, 'w', encoding='utf-8') as f:
            json.dump(tokens, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

class LoginReq(BaseModel):
    username: str
    password: str

class LoginResp(BaseModel):
    token: str
    username: str

app = FastAPI(title='Medical Psychotherapy Agent - Admin API', version='1.0')
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)


def _require_admin(authorization: Optional[str]) -> str:
    if not authorization or not authorization.startswith('Bearer '):
        raise HTTPException(status_code=401, detail='未授权')
    token = authorization.split(' ', 1)[1].strip()
    # 使用持久化令牌校验（支持服务重启后继续使用）
    tokens = _load_tokens()
    user = tokens.get(token)
    if user != 'admin':
        raise HTTPException(status_code=401, detail='Token无效或已过期')
    return user


@app.post('/admin/login', response_model=LoginResp)
def admin_login(req: LoginReq):
    # 将管理员密码修改为 sysuxwadmin
    if req.username == 'admin' and req.password == 'sysuxwadmin':
        token = str(uuid.uuid4())
        # 将生成的令牌持久化，避免服务重启后失效
        tokens = _load_tokens()
        tokens[token] = 'admin'
        _save_tokens(tokens)
        return LoginResp(token=token, username='admin')
    raise HTTPException(status_code=401, detail='用户名或密码错误')


@app.get('/admin/me')
def admin_me(Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    return {"username": "admin"}


# ---------------- 工具函数 ----------------

def _label_to_name_id(label: str) -> Tuple[str, str]:
    if '-' not in label:
        return label, ''
    # 仅切最后一个 '-'，以兼容姓名中包含'-'
    name, pid = label.rsplit('-', 1)
    return name, pid


def _safe_listdir(path: str) -> List[str]:
    try:
        return os.listdir(path)
    except Exception:
        return []


def _read_json(path: str) -> Optional[dict]:
    if not os.path.exists(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


def _scan_patients_from_progress() -> List[dict]:
    res: List[dict] = []
    if not os.path.isdir(PTP_DIR):
        return res
    for fn in _safe_listdir(PTP_DIR):
        if not fn.endswith('.json'):
            continue
        p = os.path.join(PTP_DIR, fn)
        data = _read_json(p) or {}
        label = os.path.splitext(fn)[0]
        res.append({
            'label': label,
            'patient': data.get('patient', ''),
            'id': data.get('id', ''),
            'current_stage': data.get('current_stage', 'T0'),
            'risk_group': data.get('risk_group', ''),
            'history': data.get('history', []),
            'followup_push_count': data.get('followup_push_count', 0),
        })
    # 排序
    res.sort(key=lambda x: x['label'])
    return res


# ---------------- 患者列表与信息 ----------------

@app.get('/admin/patients')
def list_patients(Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    return _scan_patients_from_progress()

@app.delete('/admin/patients/{label}')
def delete_patient(label: str, Authorization: Optional[str] = Header(None)):
    """删除该患者的所有数据文件（问卷/对话/档案/进度/转诊等）。"""
    _require_admin(Authorization)
    deleted: List[str] = []
    errors: List[str] = []

    # 目录类型：整目录删除
    dir_roots = [CQ_DIR, PCD_DIR, EFU_DIR, PEQ_DIR, PR_DIR]
    for root in dir_roots:
        p = os.path.join(root, label)
        try:
            if os.path.isdir(p):
                # 使用更强制的删除方式（Windows 兼容）
                def _force_remove_readonly(func, path, exc_info):
                    """处理只读文件的删除"""
                    import stat
                    if not os.access(path, os.W_OK):
                        os.chmod(path, stat.S_IWUSR)
                        func(path)
                    else:
                        raise
                
                shutil.rmtree(p, onerror=_force_remove_readonly)
                deleted.append(p)
        except Exception as e:
            errors.append(f'{p}: {e}')

    # 单文件类型：档案与进度
    files = [
        os.path.join(PROFILE_DIR, f'{label}.json'),
        os.path.join(PTP_DIR, f'{label}.json'),
        os.path.join(RISK_DIR, f'{label}.json'),
    ]
    for fp in files:
        try:
            if os.path.exists(fp):
                os.remove(fp)
                deleted.append(fp)
        except Exception as e:
            errors.append(f'{fp}: {e}')

    # 如果有任何错误，都应该报告（即使部分删除成功）
    if errors:
        # 如果完全失败，抛出异常
        if not deleted:
            raise HTTPException(500, detail='删除失败：' + '; '.join(errors[:3]))
        # 如果部分失败，返回警告状态
        return { 
            'status': 'partial', 
            'deleted': deleted, 
            'errors': errors,
            'message': f'部分删除成功，但有 {len(errors)} 个文件/目录删除失败'
        }
    return { 'status': 'success', 'deleted': deleted, 'errors': [] }


@app.get('/admin/patients/{label}/info')
def get_patient_info(label: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    name, pid = _label_to_name_id(label)
    ptp = os.path.join(PTP_DIR, f'{label}.json')
    data = _read_json(ptp)
    if not data:
        raise HTTPException(404, detail='未找到患者进度文件')
    return data


@app.get('/admin/patients/{label}/profile')
def get_patient_profile(label: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    path = os.path.join(PROFILE_DIR, f'{label}.json')
    data = _read_json(path)
    if data is None:
        raise HTTPException(404, detail='未找到患者档案')
    return data


@app.get('/admin/patients/{label}/progress')
def get_patient_progress(label: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    path = os.path.join(PTP_DIR, f'{label}.json')
    data = _read_json(path)
    if data is None:
        raise HTTPException(404, detail='未找到治疗进度')
    return data

# ---------------- 风险识别日志 ----------------

@app.get('/admin/patients/{label}/risk')
def get_patient_risk_log(label: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    path = os.path.join(RISK_DIR, f'{label}.json')
    data = _read_json(path)
    if data is None:
        raise HTTPException(404, detail='未找到风险识别日志')
    return data


# ---------------- 问卷与得分 ----------------

@app.get('/admin/patients/{label}/questionnaires')
def list_questionnaires(label: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    base = os.path.join(CQ_DIR, label)
    result: Dict[str, List[dict]] = {}
    for stage in STAGES:
        stage_dir = os.path.join(base, f'{stage}阶段')
        items: List[dict] = []
        if os.path.isdir(stage_dir):
            for fn in _safe_listdir(stage_dir):
                if not fn.lower().endswith('.xlsx'):
                    continue
                if fn.endswith('~$'):
                    continue
                # 跳过得分目录
                if fn == '得分结果':
                    continue
                fp = os.path.join(stage_dir, fn)
                st = os.stat(fp)
                items.append({
                    'file': fn,
                    'questionnaire': fn.replace(f'{label}-', '').replace('.xlsx', ''),
                    'size': st.st_size,
                    'mtime': datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
                })
        result[stage] = items
    return result


@app.get('/admin/patients/{label}/questionnaires/{stage}/{q_base}')
def get_questionnaire_content(label: str, stage: str, q_base: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    stage_dir = os.path.join(CQ_DIR, label, f'{stage}阶段')
    xlsx = os.path.join(stage_dir, f'{label}-{q_base}.xlsx')
    if not os.path.exists(xlsx):
        raise HTTPException(404, detail='未找到该问卷文件')
    try:
        df = pd.read_excel(xlsx)
        rows = json.loads(df.to_json(force_ascii=False, orient='records'))
        return { 'rows': rows }
    except Exception as e:
        raise HTTPException(500, detail=f'读取问卷失败：{e}')


@app.get('/admin/patients/{label}/questionnaires/{stage}/{q_base}/score')
def get_questionnaire_score(label: str, stage: str, q_base: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    stage_dir = os.path.join(CQ_DIR, label, f'{stage}阶段')
    score_dir = os.path.join(stage_dir, '得分结果')
    if not os.path.isdir(score_dir):
        raise HTTPException(404, detail='未找到得分结果')
    # 文件名约定：{patient}-{id}-{q_base}-得分.xlsx
    xlsx = os.path.join(score_dir, f'{label}-{q_base}-得分.xlsx')
    if not os.path.exists(xlsx):
        raise HTTPException(404, detail='未找到该问卷的得分结果')
    try:
        # 读取“得分详情”与“汇总信息”两个sheet（若存在）
        xl = pd.ExcelFile(xlsx)
        result = {}
        for sheet in xl.sheet_names:
            df = xl.parse(sheet)
            result[sheet] = json.loads(df.to_json(force_ascii=False, orient='records'))
        return result
    except Exception as e:
        raise HTTPException(500, detail=f'读取得分结果失败：{e}')


# ---------------- 对话记录 ----------------

def _load_json_array(path: str) -> Optional[list]:
    if not os.path.exists(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            return data if isinstance(data, list) else None
    except Exception:
        return None


@app.get('/admin/patients/{label}/dialogues/counseling')
def get_dialogues_counseling(label: str, stage: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    stage_dir = os.path.join(PCD_DIR, label, f'{stage}阶段')
    fp = os.path.join(stage_dir, '对话记录.json')
    data = _load_json_array(fp)
    if not data:
        # +1 阶段兜底，兼容历史上保存到“当前阶段+1”的数据
        try:
            idx = STAGES.index(stage)
            if idx+1 < len(STAGES):
                alt = STAGES[idx+1]
                fp2 = os.path.join(PCD_DIR, label, f'{alt}阶段', '对话记录.json')
                data2 = _load_json_array(fp2)
                if data2:
                    return { 'stage': alt, 'records': data2 }
        except Exception:
            pass
    return { 'stage': stage, 'records': data or [] }


@app.get('/admin/patients/{label}/dialogues/followup')
def get_dialogues_followup(label: str, stage: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    stage_dir = os.path.join(EFU_DIR, label, f'{stage}阶段')
    fp = os.path.join(stage_dir, '加强随访对话记录.json')
    data = _load_json_array(fp)
    return { 'stage': stage, 'records': data or [] }


@app.get('/admin/patients/{label}/dialogues/embedded')
def get_dialogues_embedded(label: str, stage: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    # 统一以 T1 作为嵌入式问答阶段；若 T1 无记录，再扫描其它阶段做兼容读取
    def _read_stage(s: str):
        stage_dir = os.path.join(PEQ_DIR, label, f'{s}阶段')
        combined_fp = os.path.join(stage_dir, '嵌入式问答-对话记录.json')
        suicide_fp = os.path.join(stage_dir, '自杀倾向筛查-对话记录.json')
        selfharm_fp = os.path.join(stage_dir, '自伤行为筛查-对话记录.json')
        somat_fp = os.path.join(stage_dir, '躯体化症状评估-对话记录.json')
        results_fp = os.path.join(stage_dir, 'screening-results.json')
        return (
            _load_json_array(combined_fp) or [],
            _load_json_array(suicide_fp) or [],
            _load_json_array(selfharm_fp) or [],
            _load_json_array(somat_fp) or [],
            _read_json(results_fp) or []
        )
    # 优先读取 T1 阶段
    combined, suicide, selfharm, somat, results = _read_stage('T1')
    if combined or suicide or selfharm or somat:
        return {
            'stage': 'T1',
            'combined': combined if combined else ((suicide or []) + (selfharm or []) + (somat or [])),
            'results': results
        }
    # 若 T1 无记录，兼容读取其它阶段（历史数据）
    base = os.path.join(PEQ_DIR, label)
    if os.path.isdir(base):
        for s in STAGES:
            if s == 'T1':
                continue
            c2, s2, h2, so2, r2 = _read_stage(s)
            if c2 or s2 or h2 or so2:
                return {
                    'stage': s,
                    'combined': c2 if c2 else ((s2 or []) + (h2 or []) + (so2 or [])),
                    'results': r2
                }
    return { 'stage': 'T1', 'combined': [], 'results': [] }


@app.get('/admin/patients/{label}/dialogues/referral')
def get_dialogues_referral(label: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    fp = os.path.join(PR_DIR, label, '专业转诊对话记录.json')
    data = _read_json(fp)
    return { 'records': data or [] }


# ---------------- 人工审核 ----------------

@app.get('/admin/review/patients')
def list_review_patients(Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    result: List[dict] = []
    # 统一从 Patient Treatment Progress 读取 in_human_review 状态
    if not os.path.isdir(PTP_DIR):
        return result

    def _source_label(src: str) -> str:
        src = str(src or '').strip().lower()
        if src == 'sensitive_word':
            return '敏感词触发'
        if src == 'embedded':
            return '嵌入式问答触发'
        if src == 'follow_up':
            return '加强随访触发'
        if src == 'counseling':
            return '心理咨询触发'
        if src == 'referral':
            return '转诊触发'
        return src or '-'

    for fn in _safe_listdir(PTP_DIR):
        if not fn.endswith('.json'):
            continue
        label = os.path.splitext(fn)[0]
        path = os.path.join(PTP_DIR, fn)
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        if bool(data.get('in_human_review', False)):
            meta = data.get('human_review_meta') or {}
            if not isinstance(meta, dict):
                meta = {}
            result.append({
                'label': label,
                'current_stage': data.get('current_stage', ''),
                'since': meta.get('since', ''),
                'source': meta.get('source', ''),
                'source_label': _source_label(meta.get('source', '')),
                'risk_level': meta.get('risk_level', ''),
                'reason': meta.get('reason', ''),
            })
    # 排序：按 since 时间倒序（无 since 的排末尾）
    def _since_key(x):
        s = x.get('since') or ''
        return s
    result.sort(key=_since_key, reverse=True)
    return result


@app.get('/admin/review/patients/{label}')
def get_review_detail(label: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    # 基本信息
    base_info = _read_json(os.path.join(PTP_DIR, f'{label}.json')) or {}
    # 汇总对话（各模块所有阶段）
    def _collect_dialogues(dir_root: str, filename: str) -> Dict[str, list]:
        out: Dict[str, list] = {}
        base = os.path.join(dir_root, label)
        if not os.path.isdir(base):
            return out
        for stage in _safe_listdir(base):
            stage_dir = os.path.join(base, stage)
            if not os.path.isdir(stage_dir):
                continue
            fp = os.path.join(stage_dir, filename)
            arr = _load_json_array(fp) or []
            out[stage] = arr
        return out

    counseling = _collect_dialogues(PCD_DIR, '对话记录.json')
    followup   = _collect_dialogues(EFU_DIR, '加强随访对话记录.json')
    embedded   = {}
    # 嵌入式问答包含多文件（优先使用合并记录“嵌入式问答-对话记录.json”，不存在则三段拼接）
    base = os.path.join(PEQ_DIR, label)
    if os.path.isdir(base):
        for stage in _safe_listdir(base):
            stage_dir = os.path.join(base, stage)
            combined = _load_json_array(os.path.join(stage_dir, '嵌入式问答-对话记录.json')) or []
            s1 = _load_json_array(os.path.join(stage_dir, '自杀倾向筛查-对话记录.json')) or []
            s2 = _load_json_array(os.path.join(stage_dir, '自伤行为筛查-对话记录.json')) or []
            s3 = _load_json_array(os.path.join(stage_dir, '躯体化症状评估-对话记录.json')) or []
            if not combined:
                combined = ([] if not s1 else s1) + ([] if not s2 else s2) + ([] if not s3 else s3)
            embedded[stage] = {
                'combined': combined,
                'screening_results': _read_json(os.path.join(stage_dir, 'screening-results.json')) or []
            }
    referral = _read_json(os.path.join(PR_DIR, label, '专业转诊对话记录.json')) or []

    def _source_label(src: str) -> str:
        src = str(src or '').strip().lower()
        if src == 'sensitive_word':
            return '敏感词触发'
        if src == 'embedded':
            return '嵌入式问答触发'
        if src == 'follow_up':
            return '加强随访触发'
        if src == 'counseling':
            return '心理咨询触发'
        if src == 'referral':
            return '转诊触发'
        return src or '-'

    review_meta = base_info.get('human_review_meta') or {}
    if not isinstance(review_meta, dict):
        review_meta = {}
    review_meta['source_label'] = _source_label(review_meta.get('source', ''))

    return {
        'basic': base_info,
        'review_meta': review_meta,
        'counseling': counseling,
        'followup': followup,
        'embedded': embedded,
        'referral': referral,
    }


@app.post('/admin/review/patients/{label}/approve')
def review_approve(label: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    name, pid = _label_to_name_id(label)
    # 读取当前 progress JSON 的触发来源，用于规划回退位置
    # 优先从 human_review_meta.source 读取（触发来源），其次从 human_review.source 读取
    ptp_path = os.path.join(PTP_DIR, f'{label}.json')
    data = _read_json(ptp_path) or {}
    meta = data.get('human_review_meta') or {}
    raw_src = str(meta.get('source') or '').strip().lower()
    # 结合 last_flow.module 推断来源模块（用于将 sensitive_word 映射为 follow_up/psychological 等）
    lf = data.get('last_flow') or {}
    lf_mod = str(lf.get('module') or '').strip().lower()
    def _infer_source(raw: str, last_mod: str) -> str:
        if raw in ('embedded_qa','embedded','high_risk','hrqa'):
            return 'embedded'
        if raw in ('follow_up','counseling','referral'):
            return raw
        # 对于敏感词或未知来源，依据最近流程模块判断
        if last_mod in ('followup','efu'):
            return 'follow_up'
        if last_mod in ('psychological','counseling','psychological_counseling_dialogue'):
            return 'counseling'
        if last_mod in ('qa','embedded','embedded_qa','high_risk','hrqa'):
            return 'embedded'
        if last_mod in ('referral','professional_referral'):
            return 'referral'
        return 'psychological'
    src = _infer_source(raw_src, lf_mod)

    # 规划下一步（与后端一致）：允许继续 → 根据来源返回心理咨询/随访/转诊等
    next_page = 'psychological'
    try:
        pcb = SourceFileLoader('progress_cb', os.path.join(os.path.dirname(__file__), 'Progress_Callback.py')).load_module()
        if hasattr(pcb, 'plan_next_after_human_review'):
            next_page = pcb.plan_next_after_human_review(True, src)
    except Exception:
        pass

    # 写入 resolved 状态，供患者端轮询后立即回到对应位置
    try:
        hr = {
            'status': 'resolved',
            'resolved_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'next': next_page,
            'source': src,
            'allow': True,
            'risk_level': meta.get('risk_level', ''),
        }
        data['human_review'] = hr
        # 若来源为“嵌入式问答”，审核允许后标记已完成一次嵌入式问答，后续阶段不再进入嵌入式问答
        if src == 'embedded':
            data['embedded_qa_done'] = True
        # 显式清除“待审中”标记（双重保障：字段+工具函数）
        data['in_human_review'] = False
        meta = data.get('human_review_meta') or {}
        if isinstance(meta, dict):
            meta['since'] = ''
            data['human_review_meta'] = meta
        if set_human_review_status:
            set_human_review_status(name, pid, False)
        with open(ptp_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return { 'status': 'success', 'message': '已允许继续，待审状态已清除。', 'next': next_page }
    except Exception as e:
        raise HTTPException(500, detail=f'处理失败：{e}')


@app.post('/admin/review/patients/{label}/reject')
def review_reject(label: str, Authorization: Optional[str] = Header(None)):
    _require_admin(Authorization)
    name, pid = _label_to_name_id(label)
    # 直接写入 resolved，并指示患者端回到“专业转诊”
    ptp_path = os.path.join(PTP_DIR, f'{label}.json')
    data = _read_json(ptp_path) or {}
    meta = data.get('human_review_meta') or {}
    if not isinstance(meta, dict):
        meta = {}
    try:
        hr = {
            'status': 'resolved',
            'resolved_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'next': 'referral',
            'source': 'referral',
            'allow': False,
            'risk_level': meta.get('risk_level', ''),
        }
        data['human_review'] = hr
        # 显式清除“待审中”标记（双重保障：字段+工具函数）
        data['in_human_review'] = False
        meta['since'] = ''
        data['human_review_meta'] = meta
        if set_human_review_status:
            set_human_review_status(name, pid, False)
        with open(ptp_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return { 'status': 'success', 'message': '已进入专业转诊流程。', 'next': 'referral' }
    except Exception as e:
        raise HTTPException(500, detail=f'处理失败：{e}')
