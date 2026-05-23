import pandas as pd
import os
from datetime import datetime
import uuid
from score_calculator import calculate_score, auto_calculate_score
from treatment_progress import (
    init_progress_if_absent,
    ensure_patient_stage_structure,
    get_current_stage,
    get_stage_dir_for_questionnaire,
)

# 定义文件夹路径
DESIGN_FORMS_DIR = 'Questionnaire_Design_Forms'
COMPLETED_FORMS_DIR = 'Completed_Questionnaires'

def main():
    """主函数，运行整个问卷流程"""

    # 确保输出目录存在
    if not os.path.exists(COMPLETED_FORMS_DIR):
        os.makedirs(COMPLETED_FORMS_DIR)

    # 0. 询问是否之前填写过问卷
    print("=== 患者信息登记 ===")
    while True:
        has_filled = input("您之前是否填写过问卷？(y/n)：").strip().lower()
        if has_filled in ['y', 'yes', '是', 'Y']:
            # 使用已有患者信息
            patient_name = input("请输入您的姓名：").strip()
            if not patient_name:
                print("错误：姓名不能为空。")
                continue
            
            # 清理患者姓名中的特殊字符
            invalid_chars = ['<', '>', ':', '"', '/', '\\', '|', '?', '*']
            for char in invalid_chars:
                patient_name = patient_name.replace(char, '_')
            
            patient_id = input("请输入您的唯一编号：").strip().upper()
            if not patient_id:
                print("错误：唯一编号不能为空。")
                continue
            
            # 验证文件夹是否存在
            patient_folder_name = f"{patient_name}-{patient_id}"
            patient_folder_path = os.path.join(COMPLETED_FORMS_DIR, patient_folder_name)
            
            if os.path.exists(patient_folder_path):
                print(f"\n欢迎回来，{patient_name}！")
                print(f"您的唯一编号：{patient_id}")
                print(f"患者信息：{patient_name}-{patient_id}\n")
                # 初始化治疗阶段进度与目录结构
                init_progress_if_absent(patient_name, patient_id, default_stage="T0")
                ensure_patient_stage_structure(patient_name, patient_id)
                break
            else:
                print(f"错误：未找到对应的患者文件夹 '{patient_folder_name}'。")
                print("请确认姓名和唯一编号是否正确，或选择创建新患者。\n")
                continue
        
        elif has_filled in ['n', 'no', '否', 'N']:
            # 创建新患者
            patient_name = input("请输入您的姓名：").strip()
            if not patient_name:
                print("错误：姓名不能为空。")
                continue
            
            # 清理患者姓名中的特殊字符
            invalid_chars = ['<', '>', ':', '"', '/', '\\', '|', '?', '*']
            for char in invalid_chars:
                patient_name = patient_name.replace(char, '_')
            
            # 生成唯一编码（使用UUID的前8位）
            patient_id = str(uuid.uuid4())[:8].upper()
            print(f"您的唯一编号：{patient_id}")
            print(f"患者信息：{patient_name}-{patient_id}\n")
            
            # 创建患者专属文件夹
            patient_folder_name = f"{patient_name}-{patient_id}"
            patient_folder_path = os.path.join(COMPLETED_FORMS_DIR, patient_folder_name)
            if not os.path.exists(patient_folder_path):
                os.makedirs(patient_folder_path)
            # 初始化治疗阶段进度与目录结构
            init_progress_if_absent(patient_name, patient_id, default_stage="T0")
            ensure_patient_stage_structure(patient_name, patient_id)
            break
        else:
            print("请输入 y（是）或 n（否）")

    # 循环填写问卷
    while True:
        # 1. 列出并选择问卷
        try:
            questionnaires = [f for f in os.listdir(DESIGN_FORMS_DIR) if f.endswith('.xlsx')]
            if not questionnaires:
                print(f"在 '{DESIGN_FORMS_DIR}' 文件夹中没有找到任何问卷 (.xlsx 文件)。")
                break
        except FileNotFoundError:
            print(f"错误：找不到问卷设计文件夹 '{DESIGN_FORMS_DIR}'。")
            break

        print("\n请选择您要填写的问卷：")
        for i, q_name in enumerate(questionnaires):
            print(f"{i + 1}. {q_name}")

        try:
            choice = int(input("请输入问卷编号：")) - 1
            if not 0 <= choice < len(questionnaires):
                print("无效的选择。")
                continue
            selected_questionnaire = questionnaires[choice]
        except ValueError:
            print("请输入一个有效的数字编号。")
            continue

        # 2. 加载并填写问卷
        try:
            q_path = os.path.join(DESIGN_FORMS_DIR, selected_questionnaire)
            df = pd.read_excel(q_path)
        except FileNotFoundError:
            print(f"错误：无法读取文件 '{selected_questionnaire}'。")
            continue
        except Exception as e:
            print(f"读取 Excel 文件时发生错误: {e}")
            continue

        # 确保所有必需的列都存在
        required_columns = ["序号", "题型", "题目", "选项", "答案"]
        if not all(col in df.columns for col in required_columns):
            print(f"问卷 '{selected_questionnaire}' 格式不正确，缺少必需的列。")
            print(f"必需列: {required_columns}")
            continue

        answers = []
        print(f"\n--- 开始填写问卷：{selected_questionnaire.replace('.xlsx', '')} ---")

        for index, row in df.iterrows():
            question_num = row['序号']
            question_type = row['题型']
            question_text = row['题目']
            options = str(row['选项'])

            print(f"\n{question_num}. {question_text}")

            user_answer = ''
            if question_type == '选择题':
                # 选择题：将选项按"；"分隔并展示
                option_list = [opt.strip() for opt in options.split('；')]
                for i, opt in enumerate(option_list):
                    print(f"  {i + 1}. {opt}")
                
                while True:
                    try:
                        ans_choice = int(input("请输入您的选择（数字）：")) - 1
                        if 0 <= ans_choice < len(option_list):
                            user_answer = option_list[ans_choice]
                            break
                        else:
                            print("无效的选择，请输入列表中的数字。")
                    except ValueError:
                        print("无效的输入，请输入一个数字。")
            
            elif question_type == '填空题':
                # 填空题：选项为"无"，提供输入框让患者输入答案
                user_answer = input("请输入您的答案：")
            else:
                print(f"警告：未知的题型 '{question_type}'，此题将跳过。")
                user_answer = '' # 或者保持为空

            answers.append(user_answer)

        # 3. 保存结果
        df['答案'] = answers

        # 构建输出文件名：患者名称-患者唯一编号-填写的问卷名称
        questionnaire_base_name = os.path.splitext(selected_questionnaire)[0]
        output_filename = f"{patient_name}-{patient_id}-{questionnaire_base_name}.xlsx"
        # 按治疗阶段保存到阶段文件夹
        stage_dir = get_stage_dir_for_questionnaire(patient_name, patient_id)
        if not os.path.exists(stage_dir):
            os.makedirs(stage_dir, exist_ok=True)
        output_path = os.path.join(stage_dir, output_filename)

        try:
            df.to_excel(output_path, index=False)
            print(f"\n--- 问卷已完成 ---")
            print(f"您的答案已成功保存到：{output_path}")
            
            if questionnaire_base_name != "基本信息表":
                auto_calculate_score(
                    patient_name=patient_name,
                    patient_id=patient_id,
                    questionnaire_base_name=questionnaire_base_name,
                    patient_folder_path=stage_dir
                )
            else:
                print("提示：基本信息表无需计算得分，已跳过自动计算。")
        except Exception as e:
            print(f"保存文件时出错: {e}")
            continue

        # 4. 询问是否继续填写
        print("\n" + "="*50)
        while True:
            continue_choice = input("是否继续填写其他问卷？(y/n)：").strip().lower()
            if continue_choice in ['y', 'yes', '是', 'Y']:
                break
            elif continue_choice in ['n', 'no', '否', 'N']:
                print("\n感谢您的填写，祝您健康！")
                return
            else:
                print("请输入 y（继续）或 n（结束）")

if __name__ == '__main__':
    # 主菜单
    print("="*50)
    print("医学心理治疗智能体 - 精准识别系统")
    print("="*50)
    print("1. 填写问卷")
    print("2. 计算问卷得分")
    print("="*50)
    
    while True:
        choice = input("请选择功能（1或2）：").strip()
        if choice == '1':
            main()
            break
        elif choice == '2':
            calculate_score()
            break
        else:
            print("无效的选择，请输入 1 或 2")
