# -*- coding: utf-8 -*-
"""
Human Review —— 人工审核模块（汇总全阶段/全模块对话 + 基本信息）

输出内容：
- 患者基本信息（Completed Questionnaires/{姓名-编号}/.../基本信息表.xlsx）
- T0~T4 各阶段的对话记录（按模块分类并标识）：
  - 心理咨询（Psychological Counseling Dialogue Records/{姓名-编号}/{T?阶段}/）
  - 加强随访（Enhanced Follow-up Records/{姓名-编号}/{T?阶段}/）
  - 嵌入式问答（Psychology-Embedded Q&A Records/{姓名-编号}/{T?阶段}/）
  - 专业转诊（Professional Referral Records/{姓名-编号}/ 专业转诊对话记录.json，仅一次，不分阶段）
无记录也需标识并输出空的对话记录（[]）。

使用：
from Human\ Review import start_human_review
start_human_review("张三", "AB12CD34")
"""
from __future__ import annotations

import os
import json
from typing import Optional, List, Dict, Tuple

try:
    import pandas as pd
except Exception:
    pd = None

# 根目录常量
COMPLETED_FORMS_DIR = 'Completed_Questionnaires'
PCD_DIR = 'Psychological_Counseling_Dialogue_Records'
EFU_DIR = 'Enhanced_Follow-up_Records'
PEQ_DIR = 'Psychology-Embedded_Q&A_Records'
PR_DIR  = 'Professional_Referral_Records'

# 阶段
STAGES = ["T0", "T1", "T2", "T3", "T4"]

# 文件名常量
SUICIDE_FILENAME = '自杀倾向筛查-对话记录.json'
SELF_HARM_FILENAME = '自伤行为筛查-对话记录.json'
SOMATIZATION_FILENAME = '躯体化症状评估-对话记录.json'
BASIC_INFO_BASENAME = '基本信息表.xlsx'
PR_DIALOGUE_FILENAME = '专业转诊对话记录.json'


def sanitize_filename(name: str) -> str:
    invalid = ['<', '>', ':', '"', '/', '\\', '|', '?', '*']
    for ch in invalid:
        name = name.replace(ch, '_')
    return name.strip()


def patient_folder_name(patient_name: str, patient_id: str) -> str:
    return f"{sanitize_filename(patient_name)}-{sanitize_filename(patient_id)}"


def _load_json_array(path: str) -> Optional[List[Dict[str, str]]]:
    if not os.path.exists(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, list) else None
    except Exception:
        return None


def _print_dialogue(title: str, qa_list: Optional[List[Dict[str, str]]], patient_label: str) -> None:
    print('\n' + '=' * 50)
    print(title)
    print('=' * 50)
    if not qa_list:
        print('[]')
        return
    for idx, item in enumerate(qa_list, 1):
        assistant_text = str(item.get('小慰', '') or '').strip()
        patient_text = str(item.get(patient_label, '') or '').strip()
        prefix = f"[第{idx}轮]"
        if assistant_text:
            print(f"{prefix} 小慰：{assistant_text}")
        if patient_text:
            print(f"{prefix} {patient_label}：{patient_text}")


def _find_basic_info_paths(patient_name: str, patient_id: str) -> List[str]:
    paths: List[str] = []
    base = os.path.join(COMPLETED_FORMS_DIR, patient_folder_name(patient_name, patient_id))
    if not os.path.isdir(base):
        return paths
    try:
        for sub in os.listdir(base):
            stage_dir = os.path.join(base, sub)
            if not os.path.isdir(stage_dir):
                continue
            expected = f"{patient_name}-{patient_id}-{BASIC_INFO_BASENAME}"
            p = os.path.join(stage_dir, expected)
            if os.path.exists(p):
                paths.append(p)
            else:
                # 搜索该阶段目录下任意以 基本信息表.xlsx 结尾的文件
                for fn in os.listdir(stage_dir):
                    if fn.endswith(BASIC_INFO_BASENAME):
                        paths.append(os.path.join(stage_dir, fn))
    except Exception:
        pass
    return paths


def _print_basic_info(patient_name: str, patient_id: str) -> None:
    print('\n' + '=' * 50)
    print('患者基本信息')
    print('=' * 50)
    if pd is None:
        print('[提示] 无法读取表格：未安装 pandas/openpyxl')
        return
    paths = _find_basic_info_paths(patient_name, patient_id)
    if not paths:
        print('[提示] 未找到基本信息表。')
        return
    # 取最新修改时间的那一份
    paths.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    p = paths[0]
    try:
        df = pd.read_excel(p)
    except Exception:
        print('[提示] 基本信息表读取失败。')
        return
    if '题目' not in df.columns or '答案' not in df.columns:
        print('[提示] 基本信息表格式不符合要求。')
        return
    for _, row in df.iterrows():
        q = str(row.get('题目', '') or '').strip()
        a = str(row.get('答案', '') or '').strip()
        if q == '' and a == '':
            continue
        print(f"- {q}: {a}")


def _print_stage_dialogues(patient_name: str, patient_id: str) -> None:
    label = f"{patient_name}-{patient_id}"
    pf = patient_folder_name(patient_name, patient_id)

    for stage in STAGES:
        print('\n' + '#' * 60)
        print(f"阶段：{stage}")
        print('#' * 60)
        # 心理咨询
        pcd_stage = os.path.join(PCD_DIR, pf, f"{stage}阶段")
        if os.path.isdir(pcd_stage):
            files = [f for f in os.listdir(pcd_stage) if f.endswith('.json')]
            if files:
                for fn in files:
                    qa = _load_json_array(os.path.join(pcd_stage, fn))
                    _print_dialogue(f"[心理咨询] 文件：{fn}", qa, label)
            else:
                _print_dialogue("[心理咨询]（无对话记录）", [], label)
        else:
            _print_dialogue("[心理咨询]（无对话记录）", [], label)

        # 加强随访
        efu_stage = os.path.join(EFU_DIR, pf, f"{stage}阶段")
        if os.path.isdir(efu_stage):
            # 约定文件名：加强随访对话记录.json（若未来支持多份，可改为遍历 *.json）
            fp = os.path.join(efu_stage, '加强随访对话记录.json')
            qa = _load_json_array(fp)
            _print_dialogue("[加强随访]", qa or [], label)
        else:
            _print_dialogue("[加强随访]（无对话记录）", [], label)

        # 嵌入式问答（自杀 / 自伤 / 躯体化）
        peq_stage = os.path.join(PEQ_DIR, pf, f"{stage}阶段")
        if os.path.isdir(peq_stage):
            qa_s = _load_json_array(os.path.join(peq_stage, SUICIDE_FILENAME))
            qa_h = _load_json_array(os.path.join(peq_stage, SELF_HARM_FILENAME))
            qa_b = _load_json_array(os.path.join(peq_stage, SOMATIZATION_FILENAME))
            _print_dialogue("[嵌入式问答-自杀倾向]", qa_s or [], label)
            _print_dialogue("[嵌入式问答-自伤行为]", qa_h or [], label)
            _print_dialogue("[嵌入式问答-躯体化症状]", qa_b or [], label)
        else:
            _print_dialogue("[嵌入式问答-自杀倾向]（无对话记录）", [], label)
            _print_dialogue("[嵌入式问答-自伤行为]（无对话记录）", [], label)
            _print_dialogue("[嵌入式问答-躯体化症状]（无对话记录）", [], label)

    # 专业转诊（不分阶段）
    print('\n' + '#' * 60)
    print('专业转诊（不分阶段）')
    print('#' * 60)
    pr_path = os.path.join(PR_DIR, pf, PR_DIALOGUE_FILENAME)
    qa_pr = _load_json_array(pr_path)
    _print_dialogue("[专业转诊]", qa_pr or [], label)


def start_human_review(patient_name: str, patient_id: str) -> None:
    patient_name = str(patient_name).strip()
    patient_id = str(patient_id).strip()
    label = f"{patient_name}-{patient_id}"

    print('\n' + '#' * 60)
    print(f"人工审核 - 患者：{label}")
    print('#' * 60)

    _print_basic_info(patient_name, patient_id)
    _print_stage_dialogues(patient_name, patient_id)

    print('\n' + '#' * 60)
    print('以上为人工审核所需信息输出完毕。')
    print('#' * 60)


if __name__ == '__main__':
    try:
        name = input('请输入患者姓名：').strip()
        uid = input('请输入患者唯一编号：').strip().upper()
    except (EOFError, KeyboardInterrupt):
        raise SystemExit(0)
    if not name or not uid:
        print('姓名与编号均不能为空。')
    else:
        start_human_review(name, uid)

