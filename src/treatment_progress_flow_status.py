# -*- coding: utf-8 -*-
"""治疗流程整体状态读写辅助

提供方便的函数，用于标记某个患者的整体流程已结束，以及读取当前流程状态。
"""
from __future__ import annotations

from typing import Tuple, Dict

from treatment_progress import init_progress_if_absent, progress_json_path
import json


def mark_flow_finished(name: str, pid: str, reason: str) -> str:
    """将该患者整体流程标记为已结束。

    :param name: 患者姓名
    :param pid: 患者编号
    :param reason: 结束原因，如 'completed'、'referral' 等
    :return: JSON 文件路径
    """
    data, path = init_progress_if_absent(name, pid)
    data['status'] = 'finished'
    data['finish_reason'] = reason
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


def get_flow_status(name: str, pid: str) -> Tuple[str, str]:
    """返回 (status, finish_reason)。

    status: ongoing | finished
    finish_reason: completed | referral | ''
    """
    data, _ = init_progress_if_absent(name, pid)
    status = data.get('status', 'ongoing') or 'ongoing'
    reason = data.get('finish_reason', '') or ''
    return str(status), str(reason)

