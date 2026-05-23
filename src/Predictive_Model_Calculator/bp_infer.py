# bp_infer.py —— 推理模块（与论文口径一致：X+Y一起标准化时自动补列）
import os
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import joblib

# ===== 与训练一致的网络结构 =====
class BPNet(nn.Module):
    def __init__(self, input_num, hide_num, output_num):
        super(BPNet, self).__init__()
        self.fc1 = nn.Linear(input_num, hide_num)
        self.fc2 = nn.Linear(hide_num, output_num)
    def forward(self, x):
        x = torch.relu(self.fc1(x))
        x = torch.sigmoid(self.fc2(x))
        return x

INPUT_NODES = 6
HIDDEN_NODES = 3
OUTPUT_NODES = 1

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCALER_PATH = os.path.join(BASE_DIR, "scaler.pkl")
MODEL_PATH  = os.path.join(BASE_DIR, "bp_model.pt")

if not os.path.exists(SCALER_PATH):
    raise FileNotFoundError("未找到 scaler.pkl")
if not os.path.exists(MODEL_PATH):
    raise FileNotFoundError("未找到 bp_model.pt")

# ===== 加载 =====
scaler = joblib.load(SCALER_PATH)
model = BPNet(INPUT_NODES, HIDDEN_NODES, OUTPUT_NODES)
state = torch.load(MODEL_PATH, map_location="cpu")
model.load_state_dict(state)
model.eval()

# ===== 列名与顺序 =====
FEATURE_NAMES_6 = ["SLE.D1", "SLE.D4", "SLE.D5", "SS.D3", "EI.D2", "EI.D3"]
OUTCOME_NAME    = "Outcome"

# [MOD] 读取scaler信息，判断是否需要“补Outcome列”
_scaler_names = list(getattr(scaler, "feature_names_in_", []))
N_EXPECT = int(getattr(scaler, "n_features_in_", 6))

if _scaler_names:
    if N_EXPECT == 6:
        FEATURE_NAMES = _scaler_names
        PAD_WITH_OUTCOME = False
    elif N_EXPECT == 7:
        FEATURE_NAMES = _scaler_names[:6]
        PAD_WITH_OUTCOME = True
    else:
        raise ValueError(f"不支持的列数：{N_EXPECT}")
else:
    FEATURE_NAMES = FEATURE_NAMES_6
    PAD_WITH_OUTCOME = (N_EXPECT == 7)

def _transform_like_training(x6: np.ndarray) -> np.ndarray:
    """
    [MOD] 若scaler在7列上fit：拼接Outcome占位列-> DataFrame(7列) transform -> 取前6列
    若scaler在6列上fit：直接对6列transform
    """
    x6 = np.asarray(x6, dtype=np.float32)
    assert x6.ndim == 2 and x6.shape[1] == 6, "输入必须是 (n,6)"

    if PAD_WITH_OUTCOME:
        pad = np.zeros((x6.shape[0], 1), dtype=np.float32)
        cols = FEATURE_NAMES + [OUTCOME_NAME]
        df = pd.DataFrame(np.concatenate([x6, pad], axis=1), columns=cols)
        x_scaled_full = scaler.transform(df).astype(np.float32)
        x_scaled = x_scaled_full[:, :6]
    else:
        df = pd.DataFrame(x6, columns=FEATURE_NAMES)
        x_scaled = scaler.transform(df).astype(np.float32)

    return x_scaled

@torch.no_grad()
def predict_proba(x6: np.ndarray):
    x_scaled = _transform_like_training(x6)
    probs = model(torch.from_numpy(x_scaled)).squeeze().numpy()
    return float(probs) if np.ndim(probs) == 0 else probs
