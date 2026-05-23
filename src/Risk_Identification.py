"""
风险识别模块
当患者BSI-53得分<63时，使用预测模型判断患者属于高风险组还是低风险组
"""
import os
import sys
import json
from datetime import datetime
import numpy as np
import pandas as pd

# 寻找 Predictive_Model_Calculator 目录（优先 src 内，其次项目根）
SRC_DIR = os.path.dirname(__file__)
ROOT_DIR = os.path.dirname(SRC_DIR)
_candidates = [
    os.path.join(SRC_DIR, "Predictive_Model_Calculator"),
    os.path.join(ROOT_DIR, "Predictive_Model_Calculator"),
]
CALCULATOR_DIR = next((p for p in _candidates if os.path.isdir(p)), _candidates[0])
sys.path.insert(0, CALCULATOR_DIR)

try:
    from bp_infer import predict_proba, FEATURE_NAMES
except ImportError:
    print("警告：无法导入预测模型，请确保 Predictive_Model_Calculator 目录存在且包含 bp_infer.py")
    predict_proba = None
    FEATURE_NAMES = ["SLE.D1", "SLE.D4", "SLE.D5", "SS.D3", "EI.D2", "EI.D3"]

# 尝试导入心理咨询对话模块（低风险组）
try:
    from psychological_counseling_dialogue import (
        init_low_risk_dialogue,
        chat_once_and_record,
        APIConfig,
        get_low_risk_opening_message,
    )
except Exception:
    init_low_risk_dialogue = None
    chat_once_and_record = None
    APIConfig = None
    def get_low_risk_opening_message():
        return ""

# 为了加载文件名包含空格的“增强随访”模块
from importlib.machinery import SourceFileLoader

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

COMPLETED_FORMS_DIR = 'Completed_Questionnaires'
SCORING_FORMS_DIR = 'Questionnaire_Scoring_Forms'
THRESHOLD = 0.5  # 高风险/低风险判定阈值

# 特征值映射：每个特征值对应的问卷和题目序号
# Item对应序号，例如Item18对应序号18
FEATURE_MAPPING = {
    "SLE.D1": {
        "questionnaire": "生活事件自评量表(ASLEC)",
        "scoring_file": "生活事件自评量表(ASLEC)得分规则.xlsx",
        "item_numbers": [18, 19, 20, 21, 23, 24, 26],  # Item18, Item19, Item20, Item21, Item23, Item24, Item26
        "description": "Being punished（受惩罚）"
    },
    "SLE.D4": {
        "questionnaire": "生活事件自评量表(ASLEC)",
        "scoring_file": "生活事件自评量表(ASLEC)得分规则.xlsx",
        "item_numbers": [3, 9, 22, 25],  # Item3, Item9, Item22, Item25
        "description": "Learning pressure（学习压力）"
    },
    "SLE.D5": {
        "questionnaire": "生活事件自评量表(ASLEC)",
        "scoring_file": "生活事件自评量表(ASLEC)得分规则.xlsx",
        "item_numbers": [5, 6, 7, 8, 10],  # Item5, Item6, Item7, Item8, Item10
        "description": "Adaptation problem（适应问题）"
    },
    "SS.D3": {
        "questionnaire": "T0阶段-领悟社会支持量表(PSSS)",
        "scoring_file": "T0阶段-领悟社会支持量表(PSSS)得分规则.xlsx",
        "item_numbers": [13, 14, 15],  # Item13, Item14, Item15
        "description": "Utilisation of social support（社会支持利用度）"
    },
    "EI.D2": {
        "questionnaire": "情绪智力量表(WLEIS)",
        "scoring_file": "情绪智力量表(WLEIS)得分规则.xlsx",
        "item_numbers": [5, 6, 7, 8],  # Item5, Item6, Item7, Item8
        "description": "Regulation of emotion in oneself（自我情绪调节）"
    },
    "EI.D3": {
        "questionnaire": "情绪智力量表(WLEIS)",
        "scoring_file": "情绪智力量表(WLEIS)得分规则.xlsx",
        "item_numbers": [9, 10, 11, 12],  # Item9, Item10, Item11, Item12
        "description": "Use of emotion to facilitate performance（利用情绪促进表现）"
    }
}


def get_item_score_from_questionnaire(patient_folder_path, patient_name, patient_id, 
                                       questionnaire_name, item_number, scoring_df):
    """
    从患者填写的问卷中获取指定题目的答案，并从得分规则中获取对应得分
    
    参数:
        patient_folder_path: 患者文件夹路径
        patient_name: 患者姓名
        patient_id: 患者编号
        questionnaire_name: 问卷名称
        item_number: 题目序号（整数，如18对应Item18）
        scoring_df: 得分规则DataFrame
    
    返回:
        题目的得分（浮点数），如果找不到则返回0
    """
    # 构建问卷文件路径
    questionnaire_file_name = f"{patient_name}-{patient_id}-{questionnaire_name}.xlsx"
    questionnaire_file_path = os.path.join(patient_folder_path, questionnaire_file_name)
    
    if not os.path.exists(questionnaire_file_path):
        return 0, None, None
    
    try:
        # 读取患者填写的问卷
        df = pd.read_excel(questionnaire_file_path)
        
        # 通过序号查找题目（序号可能是数字或字符串）
        item_row = None
        for index, row in df.iterrows():
            question_num = row.get('序号')
            # 尝试转换为数字进行比较
            try:
                num_value = float(question_num)
                if abs(num_value - item_number) < 0.001:  # 处理浮点数比较
                    item_row = row
                    break
            except (ValueError, TypeError):
                # 如果无法转换为数字，尝试字符串匹配
                if str(question_num).strip() == str(item_number):
                    item_row = row
                    break
        
        if item_row is None:
            return 0, None, None

        question_text = str(item_row.get('题目', '')).strip() or "（题目未找到）"
        
        # 获取患者答案
        patient_answer = str(item_row.get('答案', '')).strip()
        if not patient_answer:
            return 0, question_text, patient_answer
        
        # 在得分规则中查找匹配的答案（只匹配答案内容）
        matching_rows = scoring_df[
            scoring_df['答案'].astype(str).str.strip() == patient_answer
        ]
        
        if not matching_rows.empty:
            score = matching_rows.iloc[0]['得分']
            try:
                return float(score), question_text, patient_answer
            except (ValueError, TypeError):
                return 0, question_text, patient_answer
        else:
            return 0, question_text, patient_answer
            
    except Exception as e:
        print(f"读取问卷文件时出错（题目序号{item_number}）: {e}")
        return 0, None, None


def calculate_feature_score(patient_folder_path, patient_name, patient_id, feature_code):
    """
    计算某个特征值的得分（对应题目的得分之和）
    
    参数:
        patient_folder_path: 患者文件夹路径
        patient_name: 患者姓名
        patient_id: 患者编号
        feature_code: 特征代码（如"SLE.D1"）
    
    返回:
        特征值得分（浮点数）
    """
    if feature_code not in FEATURE_MAPPING:
        return 0
    
    mapping = FEATURE_MAPPING[feature_code]
    questionnaire_name = mapping["questionnaire"]
    scoring_file_name = mapping.get("scoring_file") or f"{questionnaire_name}得分规则.xlsx"
    item_numbers = mapping["item_numbers"]
    
    # 读取得分规则文件
    scoring_file_path = os.path.join(SCORING_FORMS_DIR, scoring_file_name)
    
    if not os.path.exists(scoring_file_path):
        print(f"警告：未找到得分规则文件 '{scoring_file_name}'")
        return 0
    
    try:
        scoring_df = pd.read_excel(scoring_file_path)
        # 确保答案列的数据类型一致
        scoring_df['答案'] = scoring_df['答案'].astype(str).str.strip()
    except Exception as e:
        print(f"读取得分规则文件时出错: {e}")
        return 0
    
    # 计算所有题目的得分之和
    total_score = 0
    item_details = []
    for item_number in item_numbers:
        item_score, question_text, patient_answer = get_item_score_from_questionnaire(
            patient_folder_path, patient_name, patient_id,
            questionnaire_name, item_number, scoring_df
        )
        item_details.append({
            "number": item_number,
            "question": question_text,
            "answer": patient_answer,
            "score": item_score
        })
        total_score += item_score
    
    return total_score, item_details


def extract_all_features(patient_folder_path, patient_name, patient_id):
    """
    从患者填写的问卷中提取所有6个特征值
    
    参数:
        patient_folder_path: 患者文件夹路径
        patient_name: 患者姓名
        patient_id: 患者编号
    
    返回:
        包含6个特征值的字典
    """
    features = {}
    feature_item_details = {}
    
    for feature_code in FEATURE_NAMES:
        feature_score, item_details = calculate_feature_score(
            patient_folder_path, patient_name, patient_id, feature_code
        )
        features[feature_code] = feature_score
        feature_item_details[feature_code] = item_details
    
    return features, feature_item_details


def _risk_dir() -> str:
    base = os.path.join(ROOT_DIR, 'Patient_Risk_Identification')
    os.makedirs(base, exist_ok=True)
    return base


def _save_risk_log(patient_name: str, patient_id: str, payload: dict) -> str:
    label = f"{patient_name}-{patient_id}"
    path = os.path.join(_risk_dir(), f"{label}.json")
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    return path


def predict_risk_group(patient_name, patient_id, patient_folder_path):
    """
    使用预测模型判断患者属于高风险组还是低风险组，并将“风险识别”计算过程保存到
    Patient_Risk_Identification/{患者名称-编号}.json

    返回:
        (risk_group, probability, features)
    """
    if predict_proba is None:
        print("错误：预测模型未加载，无法进行风险预测。")
        return None, None, None

    log_lines: list[str] = []
    def _pl(s: str):
        log_lines.append(str(s))
        try:
            print(s)
        except Exception:
            pass

    _pl("\n" + "="*50)
    _pl("早期干预 - 风险预测")
    _pl("="*50)

    # 提取6个特征值
    _pl("正在从患者问卷中提取特征值...")
    features, feature_item_details = extract_all_features(patient_folder_path, patient_name, patient_id)

    # 检查是否所有特征值都已提取
    missing_features = [k for k, v in features.items() if v == 0]
    if len(missing_features) == len(FEATURE_NAMES):
        _pl("错误：无法提取任何特征值，请确保患者已填写以下问卷：")
        questionnaires = set()
        for feat in FEATURE_NAMES:
            if feat in FEATURE_MAPPING:
                questionnaires.add(FEATURE_MAPPING[feat]['questionnaire'])
        for q in questionnaires:
            _pl(f"  - {q}")
        # 保存日志（即使失败也记录原因）
        _save_risk_log(patient_name, patient_id, {
            'ts': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'patient': patient_name,
            'id': patient_id,
            'threshold': THRESHOLD,
            'features': features,
            'feature_details': feature_item_details,
            'probability': None,
            'risk_group': None,
            'content': "\n".join(log_lines),
        })
        return None, None, None

    # 显示提取的特征值
    _pl("\n提取的特征值：")
    for feat in FEATURE_NAMES:
        if feat in FEATURE_MAPPING:
            desc = FEATURE_MAPPING[feat]['description']
            _pl(f"  {feat} ({desc}):")
            for detail in feature_item_details.get(feat, []):
                num = detail["number"]
                question = detail.get("question")
                question = question if question not in [None, "", "nan"] else "（题目未找到）"
                answer = detail.get("answer")
                answer = answer if answer not in [None, "", "nan"] else "（答案为空）"
                score = detail.get("score")
                score_text = f"{score:.2f}" if isinstance(score, (int, float)) else "无效/未找到"
                _pl(f"    序号 {num}: {question}")
                _pl(f"      患者答案：{answer}")
                _pl(f"      得分：{score_text}")
            _pl(f"    → 合计：{features[feat]:.2f}")

    # 构建特征向量（按照FEATURE_NAMES的顺序）
    feature_vector = np.array([[features[feat] for feat in FEATURE_NAMES]], dtype=np.float32)

    # 调用预测模型
    try:
        probability = float(predict_proba(feature_vector))
        risk_group = "高风险组" if probability >= THRESHOLD else "低风险组"

        _pl(f"\n预测结果：")
        _pl(f"  风险组别：{risk_group}")
        _pl(f"  高风险概率：{probability:.4f}")
        _pl(f"  判定阈值：{THRESHOLD:.2f}")

        # 保存完整日志
        _save_risk_log(patient_name, patient_id, {
            'ts': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'patient': patient_name,
            'id': patient_id,
            'threshold': THRESHOLD,
            'features': features,
            'feature_details': feature_item_details,
            'probability': probability,
            'risk_group': risk_group,
            'content': "\n".join(log_lines),
        })

        return risk_group, probability, features

    except Exception as e:
        _pl(f"预测过程中出错: {e}")
        import traceback
        traceback.print_exc()
        _save_risk_log(patient_name, patient_id, {
            'ts': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'patient': patient_name,
            'id': patient_id,
            'threshold': THRESHOLD,
            'features': features,
            'feature_details': feature_item_details,
            'probability': None,
            'risk_group': None,
            'content': "\n".join(log_lines),
        })
        return None, None, None


def _load_high_risk_qa_module():
    """加载高风险组问卷模块（Psychology-Embedded Q&A）。"""
    try:
        from importlib.machinery import SourceFileLoader
        module_path = os.path.join(os.path.dirname(__file__), "Psychology-Embedded_Q&A.py")
        if not os.path.exists(module_path):
            print("提示：未找到 'Psychology-Embedded_Q&A.py'，将跳过高风险组筛查流程。")
            return None
        hrqa = SourceFileLoader('psychology_embedded_qa', module_path).load_module()
        return hrqa
    except Exception as e:
        print("提示：加载高风险组问卷模块失败：", e)
        return None


def _start_high_risk_qa_flow(patient_name: str, patient_id: str):
    """启动高风险组问卷筛查流程（自杀倾向 + 自伤行为 + 躯体化症状评估）。"""
    hrqa = _load_high_risk_qa_module()
    if hrqa is None:
        print("提示：无法加载高风险组问卷模块，流程终止。")
        return
    
    try:
        # 调用高风险组流程（包含三个阶段的筛查和最终的心理咨询）
        hrqa.start_high_risk_flow(patient_name, patient_id)
    except Exception as e:
        print(f"高风险组流程执行失败：{e}")
        import traceback
        traceback.print_exc()


def _start_enhanced_follow_up_flow(patient_name: str, patient_id: str):
    """在心理咨询对话结束后，直接进入“加强随访”交互流程。"""
    efu = _load_enhanced_follow_up_module()
    if efu is None:
        return

    try:
        # 初始化随访会话（写入随机开放式开场问题，并保存到 Enhanced Follow-up Records/...）
        session = efu.init_follow_up_session(
            patient_name=patient_name,
            patient_id=patient_id,
            save_session_file=True,
            session_filename=None,
            opener=None,
        )
        # 控制台提示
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
                # 在异常方式结束时也推送文章
                try:
                    push = efu.push_articles_on_exit(session)
                    print(push.get("text", ""))
                    print("(随访记录已保存至)", push.get("saved_path", ""))
                except Exception:
                    pass
                print("\n随访结束。")
                break
            if user_text == "" or user_text.lower() in ["退出", "exit", "quit", "q"]:
                # 推送两篇文章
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


def _start_low_risk_dialog_flow(patient_name: str, patient_id: str):
    """交互式启动心理咨询对话：创建文件并立即进入对话循环。"""
    if init_low_risk_dialogue is None or chat_once_and_record is None:
        print("提示：心理咨询对话模块未加载，无法进行对话。")
        return

    # 创建会话与文件（仅含开场白）
    session = init_low_risk_dialogue(
        patient_name=patient_name,
        patient_id=patient_id,
        save_session_file=True,
        session_filename="对话记录.json",
    )
    path = session.save_to_records(session_filename=session.session_filename)
    print(f"已创建心理咨询对话文件：{path}")

    # 控制台显示固定开场白
    opening = get_low_risk_opening_message() or ""
    if opening:
        try:
            print("\n小慰：" + opening)
        except Exception:
            # 控制台编码异常时忽略打印
            pass

    # 进入对话循环
    print("\n现在可以开始心理咨询对话。输入内容后回车发送；输入 '退出' 结束本次对话。")
    while True:
        try:
            user_text = input("患者：").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n对话结束。")
            break
        if user_text == "" or user_text.lower() in ["退出", "exit", "quit", "q"]:
            print("对话结束。")
            break
        try:
            result = chat_once_and_record(
                session=session,
                user_text=user_text,
                config=APIConfig(),
                print_stream=True,
                session_filename="对话记录.json",
            )
            print("\n(已保存至)", result.get("saved_path", ""))
        except Exception as e:
            print(f"对话调用失败：{e}")
            # 不中断循环，允许继续尝试
            continue

    # 心理咨询阶段结束后，直接进入“加强随访”
    _start_enhanced_follow_up_flow(patient_name, patient_id)


def start_early_intervention(patient_name, patient_id, patient_folder_path):
    """
    启动早期干预流程
    
    参数:
        patient_name: 患者姓名
        patient_id: 患者编号
        patient_folder_path: 患者文件夹路径
    """
    print("\n" + "="*50)
    print("进入早期干预环节")
    print("="*50)
    
    # 第一步：使用预测模型判断风险组别
    risk_group, probability, features = predict_risk_group(patient_name, patient_id, patient_folder_path)
    
    if risk_group is None:
        print("\n无法完成风险预测，请检查患者是否已填写所有必需的问卷。")
        return
    
    print(f"\n患者被判定为：{risk_group}")

    # 低风险组：直接进入心理咨询对话流程（交互），随后自动进入加强随访
    if risk_group == "低风险组":
        _start_low_risk_dialog_flow(patient_name, patient_id)
        return

    # 高风险组：进入 Psychology-Embedded Q&A 三阶段流程（自杀倾向 + 自伤行为 + 躯体化症状评估）
    if risk_group == "高风险组":
        _start_high_risk_qa_flow(patient_name, patient_id)
        return

    # 其他情况：结束流程
    return
