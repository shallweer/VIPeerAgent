# eval_batch.py —— 批量评估：ACC/AUC/F1/敏感度/特异度，并导出预测结果
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, roc_auc_score, f1_score, confusion_matrix
from bp_infer import predict_proba, FEATURE_NAMES  # 来自你刚才的bp_infer.py

THRESHOLD = 0.5
#TEST_FILE = "test.xlsx"   # ← 测试集Excel文件名
#TEST_FILE = "DATA_Wave1_train_SHAP.xlsx"   # ← 训练集Excel文件名
#TEST_FILE = "val.xlsx"   # ← 外部验证集Excel文件名
TEST_FILE = "val11.xlsx"   # ← 外部验证集（outcome均为0）Excel文件名
TARGET_COL = "Outcome"                    # 标签列名（和你截图一致）

def main():
    df = pd.read_excel(TEST_FILE)
    # 取与训练一致的6列特征顺序
    X = df[FEATURE_NAMES].astype(np.float32).values
    y = df[TARGET_COL].astype(np.float32).values

    # 批量概率
    probs = predict_proba(X)              # shape=(n,)
    preds = (probs >= THRESHOLD).astype(np.float32)

    # 指标
    acc = accuracy_score(y, preds)
    auc = roc_auc_score(y, probs) if len(np.unique(y)) > 1 else np.nan
    f1  = f1_score(y, preds)

    cm = confusion_matrix(y, preds, labels=[0,1])
    tn, fp, fn, tp = cm.ravel()
    sensitivity = tp / (tp + fn) if (tp + fn) else np.nan  # 召回/灵敏度
    specificity = tn / (tn + fp) if (tn + fp) else np.nan  # 特异度

    print("\n=== Metrics (threshold = {:.2f}) ===".format(THRESHOLD))
    print(f"ACC        : {acc:.4f}")
    print(f"AUC        : {auc:.4f}")
    print(f"F1         : {f1:.4f}")
    print(f"Sensitivity: {sensitivity:.4f}")
    print(f"Specificity: {specificity:.4f}")
    print("Confusion Matrix [ [TN FP], [FN TP] ]:")
    print(cm)

    # 导出带概率与预测的结果
    out = df.copy()
    out["prob"] = probs
    out["pred"] = preds
    out.to_excel("eval_predictions.xlsx", index=False)
    print('\nSaved: eval_predictions.xlsx')

if __name__ == "__main__":
    main()
