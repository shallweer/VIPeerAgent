import pandas as pd
import os

# 定义文件夹路径
COMPLETED_FORMS_DIR = 'Completed_Questionnaires'
SCORING_FORMS_DIR = 'Questionnaire_Scoring_Forms'


def calculate_score():
    """计算患者问卷得分"""
    
    # 确保得分规则目录存在
    if not os.path.exists(SCORING_FORMS_DIR):
        print(f"错误：找不到得分规则文件夹 '{SCORING_FORMS_DIR}'。")
        return
    
    # 1. 获取患者信息
    print("=== 问卷得分计算 ===")
    patient_name = input("请输入患者姓名：").strip()
    if not patient_name:
        print("错误：姓名不能为空。")
        return
    
    # 清理患者姓名中的特殊字符
    invalid_chars = ['<', '>', ':', '"', '/', '\\', '|', '?', '*']
    for char in invalid_chars:
        patient_name = patient_name.replace(char, '_')
    
    patient_id = input("请输入患者唯一编号：").strip().upper()
    if not patient_id:
        print("错误：唯一编号不能为空。")
        return
    
    # 2. 查找患者文件夹
    patient_folder_name = f"{patient_name}-{patient_id}"
    patient_folder_path = os.path.join(COMPLETED_FORMS_DIR, patient_folder_name)
    
    if not os.path.exists(patient_folder_path):
        print(f"错误：未找到患者文件夹 '{patient_folder_name}'。")
        return
    
    # 3. 列出患者已填写的问卷
    try:
        completed_questionnaires = [f for f in os.listdir(patient_folder_path) if f.endswith('.xlsx')]
        if not completed_questionnaires:
            print(f"患者 '{patient_name}' 尚未填写任何问卷。")
            return
    except Exception as e:
        print(f"读取患者文件夹时出错: {e}")
        return
    
    print(f"\n患者 '{patient_name}' 已填写的问卷：")
    for i, q_name in enumerate(completed_questionnaires):
        # 提取问卷名称（去除患者名称和编号前缀）
        q_base = q_name.replace(f"{patient_name}-{patient_id}-", "").replace(".xlsx", "")
        print(f"{i + 1}. {q_base}")
    
    # 4. 选择要计算得分的问卷
    try:
        choice = int(input("\n请选择要计算得分的问卷编号：")) - 1
        if not 0 <= choice < len(completed_questionnaires):
            print("无效的选择。")
            return
        selected_questionnaire = completed_questionnaires[choice]
    except ValueError:
        print("请输入一个有效的数字编号。")
        return
    
    # 5. 提取问卷名称（用于匹配得分规则文件）
    questionnaire_base_name = selected_questionnaire.replace(f"{patient_name}-{patient_id}-", "").replace(".xlsx", "")
    
    _score_questionnaire(
        patient_name=patient_name,
        patient_id=patient_id,
        questionnaire_base_name=questionnaire_base_name,
        patient_folder_path=patient_folder_path,
        auto_mode=False
    )


def auto_calculate_score(patient_name, patient_id, questionnaire_base_name, patient_folder_path):
    """
    自动计算指定问卷的得分（用于问卷填写完成后的自动流程）
    """
    return _score_questionnaire(
        patient_name=patient_name,
        patient_id=patient_id,
        questionnaire_base_name=questionnaire_base_name,
        patient_folder_path=patient_folder_path,
        auto_mode=True
    )


def _score_questionnaire(patient_name, patient_id, questionnaire_base_name, patient_folder_path, auto_mode=False):
    """
    核心的问卷得分计算逻辑
    auto_mode=True 时表示来自自动流程：跳过交互式选择与保存提示，直接保存结果
    """
    if questionnaire_base_name == "基本信息表":
        print("提示：基本信息表无需计算得分，已跳过。")
        return None
    
    if not os.path.exists(SCORING_FORMS_DIR):
        print(f"错误：找不到得分规则文件夹 '{SCORING_FORMS_DIR}'。")
        return None
    
    questionnaire_filename = f"{patient_name}-{patient_id}-{questionnaire_base_name}.xlsx"
    questionnaire_path = os.path.join(patient_folder_path, questionnaire_filename)
    if not os.path.exists(questionnaire_path):
        print(f"错误：未找到问卷文件 '{questionnaire_filename}'。")
        return None
    
    try:
        completed_df = pd.read_excel(questionnaire_path)
    except Exception as e:
        print(f"读取问卷文件时出错: {e}")
        return None
    
    scoring_file_name = f"{questionnaire_base_name}得分规则.xlsx"
    scoring_file_path = os.path.join(SCORING_FORMS_DIR, scoring_file_name)
    if not os.path.exists(scoring_file_path):
        print(f"错误：未找到得分规则文件 '{scoring_file_name}'。")
        return None
    
    try:
        scoring_df = pd.read_excel(scoring_file_path)
    except Exception as e:
        print(f"读取得分规则文件时出错: {e}")
        return None
    
    required_scoring_columns = ["序号", "答案", "得分"]
    if not all(col in scoring_df.columns for col in required_scoring_columns):
        print(f"得分规则文件格式不正确，缺少必需的列。必需列: {required_scoring_columns}")
        return None
    
    print(f"\n--- 开始计算问卷得分：{questionnaire_base_name} ---")
    
    total_score = 0
    question_scores = []
    
    scoring_df['答案'] = scoring_df['答案'].astype(str).str.strip()
    
    for _, row in completed_df.iterrows():
        question_num = str(row['序号']).strip()
        patient_answer = str(row['答案']).strip()
        
        matching_rows = scoring_df[scoring_df['答案'] == patient_answer]
        
        if not matching_rows.empty:
            score = matching_rows.iloc[0]['得分']
            try:
                score = float(score)
            except (ValueError, TypeError):
                print(f"警告：题目 {question_num} 的答案 '{patient_answer}' 对应的得分 '{matching_rows.iloc[0]['得分']}' 无法转换为数字，已设为0。")
                score = 0
            total_score += score
            question_scores.append({'序号': question_num, '答案': patient_answer, '得分': score})
        else:
            question_scores.append({'序号': question_num, '答案': patient_answer, '得分': 0})
            print(f"警告：题目 {question_num} 的答案 '{patient_answer}' 在得分规则中未找到匹配项，得分为0。")
    
    if 'BSI-53' in questionnaire_base_name or '53 项简明症状评估量表' in questionnaire_base_name:
        _print_bsi_followup_message(total_score, patient_name, patient_id, patient_folder_path)
    
    print(f"\n{'='*50}")
    print("问卷得分计算结果")
    print(f"{'='*50}")
    print(f"患者：{patient_name} ({patient_id})")
    print(f"问卷：{questionnaire_base_name}")
    print(f"总分：{total_score}")
    print("\n各题得分详情：")
    for q_score in question_scores:
        print(f"  题目 {q_score['序号']}: 答案='{q_score['答案']}', 得分={q_score['得分']}")
    
    if auto_mode:
        _save_score_result(patient_folder_path, patient_name, patient_id, questionnaire_base_name, question_scores, total_score)
    else:
        save_choice = input("\n是否保存得分结果？(y/n)：").strip().lower()
        if save_choice in ['y', 'yes', '是', 'Y']:
            _save_score_result(patient_folder_path, patient_name, patient_id, questionnaire_base_name, question_scores, total_score)
    
    return total_score


def _save_score_result(patient_folder_path, patient_name, patient_id, questionnaire_base_name, question_scores, total_score):
    score_folder_path = os.path.join(patient_folder_path, "得分结果")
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
        print(f"得分结果已保存到：{score_output_path}")
    except Exception as e:
        print(f"保存得分结果时出错: {e}")


def _print_bsi_followup_message(total_score, patient_name, patient_id, patient_folder_path):
    if total_score < 63:
        print("BSI-53总分低于63：进入早期干预环节。")
        # 导入风险识别模块
        from Risk_Identification import start_early_intervention
        start_early_intervention(patient_name, patient_id, patient_folder_path)
    elif total_score >= 63:
        print("BSI-53总分大于等于63：进入专业转诊环节。")
        # 动态加载并启动专业转诊环节（文件名包含空格，使用 SourceFileLoader）
        try:
            from importlib.machinery import SourceFileLoader
            module_path = os.path.join(os.path.dirname(__file__), "Professional_Referral.py")
            if not os.path.exists(module_path):
                print("提示：未找到 'Professional_Referral.py'，请确认已放置于 src 目录。")
                return
            pref = SourceFileLoader('professional_referral', module_path).load_module()
            if hasattr(pref, 'run_professional_referral'):
                pref.run_professional_referral(patient_name, patient_id)
            else:
                print("提示：Professional Referral 模块中未找到 run_professional_referral 函数。")
        except Exception as e:
            print("启动专业转诊环节失败：", e)

