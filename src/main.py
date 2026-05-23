# -*- coding: utf-8 -*-
"""
虚拟同伴智能体 - 总控入口（T0-T4阶段编排）

功能概述：
- 按 T0→T4 阶段组织问卷与对话流程；
- 统一阶段化存储：问卷(T0-T4)；对话(T1-T4)；转诊（不分阶段）；
- T0：基于当前阶段(BSI-53<63)仅判定一次风险组（高/低风险），并持久化到 Patient Treatment Progress；
- T1-T4：BSI-53<63 时复用 T0 风险组分流（心理咨询+随访 或 嵌入式问答）；
- 任一阶段 BSI-53≥63：进入专业转诊并结束；
- 当 T4 阶段问卷全部完成后，直接结束治疗流程；

依赖：
- treatment_progress.py：阶段JSON与阶段目录管理
- Questionnaire_Completion.py：问卷填写入口（已按阶段保存）
- Risk_Identification.py：T0风险组预测 + 对话/筛查流程
- Professional Referral.py：专业转诊
"""
from __future__ import annotations

import os
import json
from typing import List, Tuple, Optional, Dict

from importlib.machinery import SourceFileLoader

from treatment_progress import (
    init_progress_if_absent,
    ensure_patient_stage_structure,
    get_current_stage,
    set_current_stage,
    get_stage_dir_for_questionnaire,
)
from treatment_progress_flow_status import mark_flow_finished

# 目录常量
SCORING_FORMS_DIR = 'Questionnaire_Scoring_Forms'
CQ_DIR = 'Completed_Questionnaires'

# 问卷基名常量
Q_BSI = 'BSI-53(53 项简明症状评估量表)'
Q_PSSS_T0 = 'T0阶段-领悟社会支持量表(PSSS)'
Q_PSSS_Tn = 'T1-T4阶段-领悟社会支持量表(PSSS)'
Q_BASIC = '基本信息表'
Q_WLEIS = '情绪智力量表(WLEIS)'
Q_ASLEC = '生活事件自评量表(ASLEC)'
Q_CDRISC = '心理弹性量表(CD-RISC)'
Q_CSIS = '压力情境应对量表-中文简表(CSIS-SFC)'


def required_questionnaires(stage: str) -> List[str]:
    if stage == 'T0':
        return [Q_BSI, Q_PSSS_T0, Q_BASIC, Q_WLEIS, Q_ASLEC, Q_CDRISC, Q_CSIS]
    # T1-T4
    return [Q_BSI, Q_PSSS_Tn, Q_WLEIS, Q_ASLEC, Q_CDRISC, Q_CSIS]


def _read_excel(path: str):
    import pandas as pd
    return pd.read_excel(path)


def _save_score_result(stage_dir: str, patient_name: str, patient_id: str, questionnaire_base_name: str, question_scores: List[Dict], total_score: float):
    import pandas as pd
    score_folder_path = os.path.join(stage_dir, "得分结果")
    os.makedirs(score_folder_path, exist_ok=True)
    score_df = pd.DataFrame(question_scores)
    summary_row = pd.DataFrame([{'序号': '汇总', '答案': '-', '得分': total_score}])
    score_df = pd.concat([score_df, summary_row], ignore_index=True)
    score_output_path = os.path.join(
        score_folder_path,
        f"{patient_name}-{patient_id}-{questionnaire_base_name}-得分.xlsx"
    )
    try:
        with pd.ExcelWriter(score_output_path, engine='openpyxl') as writer:
            score_df.to_excel(writer, sheet_name='得分详情', index=False)
            summary_df = pd.DataFrame({
                '项目': ['患者姓名', '患者编号', '问卷名称', '总分'],
                '内容': [patient_name, patient_id, questionnaire_base_name, total_score]
            })
            summary_df.to_excel(writer, sheet_name='汇总信息', index=False)
    except Exception as e:
        print(f"[提示] 保存得分结果失败：{e}")


def _auto_score_stage(patient_name: str, patient_id: str, stage: str) -> None:
    """对当前阶段目录下本阶段需要的问卷进行自动计分（除基本信息表）。"""
    import pandas as pd
    stage_dir = get_stage_dir_for_questionnaire(patient_name, patient_id, stage)
    need = required_questionnaires(stage)
    for q in need:
        if q == '基本信息表':
            continue
        questionnaire_path = os.path.join(stage_dir, f"{patient_name}-{patient_id}-{q}.xlsx")
        if not os.path.exists(questionnaire_path):
            continue
        scoring_file_path = os.path.join(SCORING_FORMS_DIR, f"{q}得分规则.xlsx")
        if not os.path.exists(scoring_file_path):
            print(f"[提示] 跳过计分（缺少得分规则）：{q}")
            continue
        try:
            completed_df = _read_excel(questionnaire_path)
            scoring_df = _read_excel(scoring_file_path)
            scoring_df['答案'] = scoring_df['答案'].astype(str).str.strip()
            total_score = 0.0
            question_scores: List[Dict] = []
            for _, row in completed_df.iterrows():
                question_num = str(row.get('序号', '')).strip()
                patient_answer = str(row.get('答案', '')).strip()
                match = scoring_df[scoring_df['答案'] == patient_answer]
                if not match.empty:
                    try:
                        score = float(match.iloc[0]['得分'])
                    except Exception:
                        score = 0.0
                else:
                    score = 0.0
                total_score += score
                question_scores.append({'序号': question_num, '答案': patient_answer, '得分': score})
            _save_score_result(stage_dir, patient_name, patient_id, q, question_scores, total_score)
        except Exception as e:
            print(f"[提示] 计分失败：{q}，原因：{e}")


def compute_bsi_total_for_stage(patient_name: str, patient_id: str, stage: str) -> Optional[float]:
    """仅计算当前阶段目录下的 BSI-53 总分（不触发其它行为）。失败返回 None。"""
    import pandas as pd
    stage_dir = get_stage_dir_for_questionnaire(patient_name, patient_id, stage)
    bsi_file = os.path.join(stage_dir, f"{patient_name}-{patient_id}-{Q_BSI}.xlsx")
    if not os.path.exists(bsi_file):
        return None
    scoring_file = os.path.join(SCORING_FORMS_DIR, f"{Q_BSI}得分规则.xlsx")
    if not os.path.exists(scoring_file):
        print(f"[错误] 未找得到分规则文件：{scoring_file}")
        return None
    try:
        df_ans = _read_excel(bsi_file)
        df_score = _read_excel(scoring_file)
        df_score['答案'] = df_score['答案'].astype(str).str.strip()
        total = 0.0
        for _, row in df_ans.iterrows():
            ans = str(row.get('答案', '')).strip()
            if not ans:
                continue
            m = df_score[df_score['答案'] == ans]
            if not m.empty:
                try:
                    total += float(m.iloc[0]['得分'])
                except Exception:
                    pass
        return total
    except Exception as e:
        print("[错误] 计算 BSI-53 总分失败：", e)
        return None


def list_missing_questionnaires(patient_name: str, patient_id: str, stage: str) -> List[str]:
    need = required_questionnaires(stage)
    stage_dir = get_stage_dir_for_questionnaire(patient_name, patient_id, stage)
    missing: List[str] = []
    for q in need:
        fp = os.path.join(stage_dir, f"{patient_name}-{patient_id}-{q}.xlsx")
        if not os.path.exists(fp):
            missing.append(q)
    return missing


DESIGN_FORMS_DIR = 'Questionnaire_Design_Forms'

def _fill_one_questionnaire(patient_name: str, patient_id: str, stage: str, questionnaire_base_name: str) -> bool:
    """无选择列表，直接按设计表逐题提问并保存到当前阶段目录。返回是否成功。"""
    import pandas as pd
    stage_dir = get_stage_dir_for_questionnaire(patient_name, patient_id, stage)
    design_path = os.path.join(DESIGN_FORMS_DIR, f"{questionnaire_base_name}.xlsx")
    if not os.path.exists(design_path):
        print(f"[警告] 设计文件不存在：{design_path}，已跳过。")
        return False
    try:
        df = pd.read_excel(design_path)
    except Exception as e:
        print(f"[错误] 读取设计文件失败：{e}")
        return False
    required_columns = ["序号", "题型", "题目", "选项", "答案"]
    if not all(col in df.columns for col in required_columns):
        print(f"[错误] 设计文件缺少必要列：{required_columns}，已跳过。")
        return False

    print(f"\n—— 开始填写：{questionnaire_base_name} ——")
    answers: List[str] = []
    for _, row in df.iterrows():
        qn = row['序号']
        qtype = str(row['题型'])
        qtext = str(row['题目'])
        opts = str(row['选项'])
        print(f"\n{qn}. {qtext}")
        ans = ''
        if qtype == '选择题':
            option_list = [o.strip() for o in opts.split('；')]
            for i, opt in enumerate(option_list):
                print(f"  {i+1}. {opt}")
            while True:
                try:
                    ch = input("请输入您的选择（数字）：").strip()
                    idx = int(ch) - 1
                    if 0 <= idx < len(option_list):
                        ans = option_list[idx]
                        break
                    else:
                        print("无效的选择，请重新输入。")
                except Exception:
                    print("无效的输入，请输入数字。")
        elif qtype == '填空题':
            ans = input("请输入您的答案：").strip()
        else:
            print(f"[提示] 未知题型：{qtype}，此题留空。")
            ans = ''
        answers.append(ans)

    df['答案'] = answers
    os.makedirs(stage_dir, exist_ok=True)
    out_path = os.path.join(stage_dir, f"{patient_name}-{patient_id}-{questionnaire_base_name}.xlsx")
    try:
        df.to_excel(out_path, index=False)
        print(f"[成功] 已保存到：{out_path}")
        # 注意：总控流程要求“在该阶段所有缺失问卷均完成后再进行判定”，因此此处不触发自动计分。
        return True
    except Exception as e:
        print(f"[错误] 保存失败：{e}")
        return False


def _fill_missing_questionnaires(patient_name: str, patient_id: str, stage: str, missing: List[str]) -> None:
    # 逐份问卷依次填写
    for q in missing:
        ok = _fill_one_questionnaire(patient_name, patient_id, stage, q)
        if not ok:
            print(f"[提示] 问卷《{q}》填写失败或跳过。")


def _load_risk_module():
    return SourceFileLoader('risk_identification', os.path.join('src', 'Risk_Identification.py')).load_module()


def _run_professional_referral(patient_name: str, patient_id: str):
    try:
        pref = SourceFileLoader('professional_referral', os.path.join('src', 'Professional_Referral.py')).load_module()
        if hasattr(pref, 'run_professional_referral'):
            pref.run_professional_referral(patient_name, patient_id)
    except Exception as e:
        print('[提示] 启动专业转诊失败：', e)


def get_progress_json(name: str, pid: str) -> Tuple[Dict, str]:
    # 读取或创建进度 JSON
    from treatment_progress import progress_json_path, init_progress_if_absent
    data, _ = init_progress_if_absent(name, pid, default_stage='T0')
    return data, progress_json_path(name, pid)


def save_progress_json(path: str, data: Dict):
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print('[提示] 保存阶段进度失败：', e)


def _ensure_stage_and_dirs(patient_name: str, patient_id: str):
    init_progress_if_absent(patient_name, patient_id, default_stage='T0')
    ensure_patient_stage_structure(patient_name, patient_id)


def _prompt_fill_missing(patient_name: str, patient_id: str, stage: str) -> None:
    missing = list_missing_questionnaires(patient_name, patient_id, stage)
    if not missing:
        return
    print("\n[提示] 当前阶段缺失以下问卷：")
    for q in missing:
        print(" -", q)
    ans = input("是否现在进入问卷填写以补齐？(y/n)：").strip().lower()
    if ans in ['y', 'yes', '是', 'Y']:
        # 确保当前阶段设置为 stage，按该阶段逐份问卷依次填写
        set_current_stage(patient_name, patient_id, stage)
        _fill_missing_questionnaires(patient_name, patient_id, stage, missing)
    else:
        print("已跳过补齐，后续流程可能无法继续。")


def _ensure_stage_complete(patient_name: str, patient_id: str, stage: str) -> bool:
    while True:
        missing = list_missing_questionnaires(patient_name, patient_id, stage)
        if not missing:
            return True
        _prompt_fill_missing(patient_name, patient_id, stage)
        # 再检查一次
        if not list_missing_questionnaires(patient_name, patient_id, stage):
            return True
        ans = input("仍有缺失，是否继续补齐？(y/n)：").strip().lower()
        if ans not in ['y', 'yes', '是', 'Y']:
            return False


def _t0_flow(patient_name: str, patient_id: str) -> bool:
    """处理 T0 阶段：问卷完成→计算 BSI→分流（<63：预测+分流；>=63：转诊）
    返回：是否继续后续阶段（True 继续到 T1；False 终止）
    """
    # 确保 T0 问卷齐备
    if not _ensure_stage_complete(patient_name, patient_id, 'T0'):
        print('[提示] T0 问卷未完整，流程终止。')
        return False

    # 所有问卷齐备后执行自动计分（本阶段全部问卷）
    _auto_score_stage(patient_name, patient_id, 'T0')

    # 计算 T0 BSI
    bsi = compute_bsi_total_for_stage(patient_name, patient_id, 'T0')
    if bsi is None:
        print('[提示] 无法计算 T0 BSI 总分，流程终止。')
        return False
    print(f"[T0] BSI-53 总分：{bsi}")

    if bsi >= 63:
        print('[T0] BSI≥63 → 启动专业转诊，流程结束。')
        _run_professional_referral(patient_name, patient_id)
        # 标记整体流程已结束：专业转诊
        mark_flow_finished(patient_name, patient_id, reason='referral')
        return False

    # BSI<63 → 使用预测模型判断风险组并持久化
    try:
        risk_mod = _load_risk_module()
        # T0 阶段目录作为问卷根
        t0_dir = get_stage_dir_for_questionnaire(patient_name, patient_id, 'T0')
        risk_group, prob, features = risk_mod.predict_risk_group(patient_name, patient_id, t0_dir)
        if not risk_group:
            print('[提示] 无法完成风险组判定，流程终止。')
            return False
        # 持久化风险组
        data, path = get_progress_json(patient_name, patient_id)
        data['risk_group'] = risk_group
        save_progress_json(path, data)
        print(f"[T0] 风险组：{risk_group}")

        # 分流：低风险→心理咨询；高风险→嵌入式问答
        if risk_group == '低风险组':
            print('[T1] 进入心理咨询 + 加强随访')
            if hasattr(risk_mod, '_start_low_risk_dialog_flow'):
                risk_mod._start_low_risk_dialog_flow(patient_name, patient_id)
        else:
            print('[T1] 进入嵌入式问答（高风险组筛查流程）')
            risk_mod._start_high_risk_qa_flow(patient_name, patient_id)

        # 对话执行完毕后再推进阶段为 T1（避免首次对话被保存到 T2）
        set_current_stage(patient_name, patient_id, 'T1')
        return True
    except Exception as e:
        print('[提示] T0 分流执行失败：', e)
        return False


def _tN_flow(patient_name: str, patient_id: str, stage: str) -> bool:
    """处理 T1~T4 阶段：问卷完成→计算 BSI→分流（<63：复用 T0 风险组；>=63：转诊）
    返回：是否继续后续阶段（True 继续；False 终止）
    """
    if not _ensure_stage_complete(patient_name, patient_id, stage):
        print(f'[提示] {stage} 问卷未完整，流程终止。')
        return False

    # 所有问卷齐备后执行自动计分（本阶段全部问卷）
    _auto_score_stage(patient_name, patient_id, stage)

    bsi = compute_bsi_total_for_stage(patient_name, patient_id, stage)
    if bsi is None:
        print(f'[提示] 无法计算 {stage} BSI 总分，流程终止。')
        return False
    print(f"[{stage}] BSI-53 总分：{bsi}")

    if bsi >= 63:
        print(f'[{stage}] BSI≥63 → 启动专业转诊，流程结束。')
        _run_professional_referral(patient_name, patient_id)
        # 标记整体流程已结束：专业转诊
        mark_flow_finished(patient_name, patient_id, reason='referral')
        return False

    # BSI<63：复用 T0 的风险组
    data, path = get_progress_json(patient_name, patient_id)
    risk_group = data.get('risk_group')
    if not risk_group:
        # 兜底：若缺失，则回到 T0 目录再判一次（非预期，仅安全兜底）
        try:
            risk_mod = _load_risk_module()
            t0_dir = get_stage_dir_for_questionnaire(patient_name, patient_id, 'T0')
            risk_group, _, _ = risk_mod.predict_risk_group(patient_name, patient_id, t0_dir)
            if risk_group:
                data['risk_group'] = risk_group
                save_progress_json(path, data)
        except Exception:
            pass

    if not risk_group:
        print('[提示] 未能获得 T0 风险组，流程终止。')
        return False

    # 设置当前阶段为 stage（对话落在本阶段目录）
    set_current_stage(patient_name, patient_id, stage)

    # 若为 T4：完成问卷后直接结束流程（不再开启对话）
    if stage == 'T4':
        print('[T4] 问卷已完成且 BSI<63，治疗流程到此结束。')
        # 标记整体流程已结束：完成全部阶段
        mark_flow_finished(patient_name, patient_id, reason='completed')
        return False

    # T1-T3：按风险组分流
    try:
        risk_mod = _load_risk_module()
        if risk_group == '低风险组':
            print(f'[{stage}] 进入心理咨询 + 加强随访')
            if hasattr(risk_mod, '_start_low_risk_dialog_flow'):
                risk_mod._start_low_risk_dialog_flow(patient_name, patient_id)
        else:
            print(f'[{stage}] 进入嵌入式问答（高风险组筛查流程）')
            if hasattr(risk_mod, '_start_high_risk_qa_flow'):
                risk_mod._start_high_risk_qa_flow(patient_name, patient_id)
        return True
    except Exception as e:
        print(f'[提示] {stage} 分流执行失败：', e)
        return False


def run():
    print('='*50)
    print('虚拟同伴智能体 - 总控入口（T0-T4）')
    print('='*50)
    name = input('请输入患者姓名：').strip()
    pid = input('请输入患者唯一编号：').strip().upper()
    if not name or not pid:
        print('姓名与编号均不能为空。')
        return

    # 初始化阶段 JSON 与目录结构
    _ensure_stage_and_dirs(name, pid)

    # 从当前阶段开始依次推进
    current = get_current_stage(name, pid)
    stages = ['T0', 'T1', 'T2', 'T3', 'T4']
    try:
        start_index = stages.index(current)
    except ValueError:
        start_index = 0

    i = start_index
    while i < len(stages):
        s = stages[i]
        print('\n' + '='*36)
        print(f'进入阶段：{s}')
        print('='*36)
        cont = False
        if s == 'T0':
            cont = _t0_flow(name, pid)
            if not cont:
                break
            # 成功执行后推进到 T1
            i = stages.index('T1')
            continue
        else:
            cont = _tN_flow(name, pid, s)
            if not cont:
                break
            # 正常推进到下一阶段
            i += 1

    print('\n流程结束。')


if __name__ == '__main__':
    run()

