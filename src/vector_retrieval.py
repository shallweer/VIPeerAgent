# -*- coding: utf-8 -*-
"""向量检索与参考块构建模块。

功能：
- 统一管理 Chroma 持久化目录与数据集根目录
- 为“心理咨询 / 加强随访”提供分阶段检索
- 同伴导师对话文本优先；若召回不足，再按主题调用公开数据集兜底
- 按当前输入先做主题分类，再只在命中的公开主题中检索
- 支持本地 JSON 索引兜底，避免 Chroma 不可用时功能中断
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

try:
    import chromadb
except Exception:  # pragma: no cover
    chromadb = None  # type: ignore

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None  # type: ignore

try:
    from docx import Document
except Exception:  # pragma: no cover
    Document = None  # type: ignore

try:
    from psychological_counseling_dialogue import APIConfig, non_stream_chat_completion
except Exception:  # pragma: no cover
    APIConfig = None  # type: ignore
    non_stream_chat_completion = None  # type: ignore

try:
    from transformers import AutoModel, AutoTokenizer
except Exception:  # pragma: no cover
    AutoModel = None  # type: ignore
    AutoTokenizer = None  # type: ignore

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATASET_ROOT = os.path.join(PROJECT_ROOT, "Psychological_Dialogue_Dataset")
CHROMA_ROOT = os.path.join(PROJECT_ROOT, "chroma_db")
LOCAL_INDEX_ROOT = os.path.join(PROJECT_ROOT, "vector_index")

STAGE_MAP = {
    "T0": "T0",
    "T1": "T1-T3",
    "T2": "T1-T3",
    "T3": "T1-T3",
    "T4": "T4",
}

PUBLIC_TOPICS = ["家庭类", "情绪类", "人际交往类", "自我成长类"]
PUBLIC_TOPIC_SLUGS = {
    "家庭类": "family",
    "情绪类": "emotion",
    "人际交往类": "interpersonal",
    "自我成长类": "self_growth",
}

MENTOR_STAGE_DIRS = {
    "T0": os.path.join(DATASET_ROOT, "同伴导师对话文本", "T0（1697轮次对话）21个案例"),
    "T1-T3": os.path.join(DATASET_ROOT, "同伴导师对话文本", "T1-T3 2941轮次"),
    "T4": os.path.join(DATASET_ROOT, "同伴导师对话文本", "T4（549轮次）"),
}

PUBLIC_TOPIC_DIRS = {
    "家庭类": os.path.join(DATASET_ROOT, "公开数据集", "家庭类 7146轮次，401个案例"),
    "情绪类": os.path.join(DATASET_ROOT, "公开数据集", "情绪类8815轮次，475个案例"),
    "人际交往类": os.path.join(DATASET_ROOT, "公开数据集", "人际交往类15080轮次，886个案例"),
    "自我成长类": os.path.join(DATASET_ROOT, "公开数据集", "自我成长类 13355轮次，749个案例"),
}

EMBEDDING_MODEL_NAME = os.environ.get("MED_PSY_EMBEDDING_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
_EMBEDDING_TOKENIZER = None
_EMBEDDING_MODEL = None
_CHROMA_UNAVAILABLE: set[str] = set()


@dataclass
class RetrievedItem:
    id: str
    text: str
    score: float
    meta: Dict[str, str]


def _ensure_dir(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path


def _get_embedding_model():
    global _EMBEDDING_TOKENIZER, _EMBEDDING_MODEL
    if _EMBEDDING_TOKENIZER is not None and _EMBEDDING_MODEL is not None:
        return _EMBEDDING_TOKENIZER, _EMBEDDING_MODEL
    if AutoTokenizer is None or AutoModel is None:
        return None, None
    try:
        _EMBEDDING_TOKENIZER = AutoTokenizer.from_pretrained(EMBEDDING_MODEL_NAME)
        _EMBEDDING_MODEL = AutoModel.from_pretrained(EMBEDDING_MODEL_NAME)
        _EMBEDDING_MODEL.eval()
        print(f"[心理咨询-检索] 已加载 embedding 模型: {EMBEDDING_MODEL_NAME}")
    except Exception as exc:
        print(f"[心理咨询-检索] embedding 模型加载失败: {exc}")
        _EMBEDDING_TOKENIZER = None
        _EMBEDDING_MODEL = None
    return _EMBEDDING_TOKENIZER, _EMBEDDING_MODEL


def _embed_text(text: str) -> List[float]:
    tokenizer, model = _get_embedding_model()
    if tokenizer is None or model is None:
        return []
    try:
        import torch
        inputs = tokenizer(_safe_text(text, 2000), return_tensors="pt", truncation=True, max_length=512)
        with torch.no_grad():
            outputs = model(**inputs)
        last_hidden = outputs.last_hidden_state
        attention_mask = inputs["attention_mask"].unsqueeze(-1)
        summed = (last_hidden * attention_mask).sum(dim=1)
        counts = attention_mask.sum(dim=1).clamp(min=1)
        mean_pooled = summed / counts
        vec = mean_pooled[0].tolist()
        norm = math.sqrt(sum(x * x for x in vec))
        if norm > 0:
            vec = [float(x / norm) for x in vec]
        return [float(x) for x in vec]
    except Exception as exc:
        print(f"[心理咨询-检索] embedding 生成失败: {exc}")
        return []


def _safe_slug(text: str) -> str:
    text = str(text or "")
    text = re.sub(r"\s+", "_", text.strip())
    text = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_\-]+", "_", text)
    return text[:120] or "item"


def _safe_text(text: str, max_len: int = 6000) -> str:
    t = str(text or "")
    t = t.replace("\x00", "")
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > max_len:
        t = t[:max_len]
    return t


def _cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if np is None:
        return 0.0
    try:
        aa = np.asarray(a, dtype=float)
        bb = np.asarray(b, dtype=float)
        denom = float(np.linalg.norm(aa) * np.linalg.norm(bb))
        if denom <= 0:
            return 0.0
        return float(np.dot(aa, bb) / denom)
    except Exception:
        return 0.0


def _iter_text_files(root: str) -> Iterable[str]:
    if not os.path.isdir(root):
        return
    for current_root, _dirs, files in os.walk(root):
        for fn in files:
            if fn.lower().endswith(".txt"):
                yield os.path.join(current_root, fn)


def _iter_docx_files(root: str) -> Iterable[str]:
    if not os.path.isdir(root):
        return
    for current_root, _dirs, files in os.walk(root):
        for fn in files:
            if fn.lower().endswith(".docx"):
                yield os.path.join(current_root, fn)


def _read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _read_docx_text(path: str) -> str:
    try:
        if Document is not None:
            doc = Document(path)
            paras = [p.text for p in doc.paragraphs if p.text and p.text.strip()]
            text = "\n".join(paras).strip()
            if text:
                return text
    except Exception:
        pass
    try:
        import zipfile
        import xml.etree.ElementTree as ET

        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        with zipfile.ZipFile(path) as zf:
            with zf.open("word/document.xml") as f:
                root = ET.parse(f).getroot()
        paras: List[str] = []
        for p in root.findall(".//w:p", ns):
            texts = [node.text for node in p.findall(".//w:t", ns) if node.text]
            joined = "".join(texts).strip()
            if joined:
                paras.append(joined)
        return "\n".join(paras).strip()
    except Exception:
        return ""


def _extract_case_docs_from_text_file(path: str) -> List[str]:
    txt = _read_text(path)
    if not txt:
        return []
    return [txt]


def _normalize_dialogue_role(role: str, source_type: str) -> str:
    r = str(role or "").strip().lower()
    if source_type == "同伴导师对话文本":
        if r in {"受试者", "subject", "patient", "user", "来访者"}:
            return "受试者"
        if r in {"干预者", "therapist", "assistant", "intervention", "咨询师", "干预员"}:
            return "干预者"
        return r or "未知"
    if source_type == "公开数据集":
        if r in {"user", "受试者", "来访者", "patient"}:
            return "user"
        if r in {"assistant", "干预者", "therapist", "咨询师"}:
            return "assistant"
        return r or "unknown"
    return r or "unknown"


def _extract_role_messages_from_text(raw_text: str, source_type: str) -> List[Dict[str, str]]:
    txt = _safe_text(raw_text, 50000)
    if not txt:
        return []
    messages: List[Dict[str, str]] = []
    current_role = ""
    current_parts: List[str] = []

    role_patterns = [
        r"(?P<role>受试者|干预者|user|assistant|来访者|咨询师|therapist|patient)\s*[:：]",
    ]
    pattern = re.compile("|".join(role_patterns), flags=re.IGNORECASE)
    matches = list(pattern.finditer(txt))
    if not matches:
        return []

    def flush():
        nonlocal current_role, current_parts
        content = _safe_text("".join(current_parts), 12000)
        if current_role and content:
            messages.append({"role": current_role, "content": content})
        current_role = ""
        current_parts = []

    for idx, m in enumerate(matches):
        role = m.group("role")
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(txt)
        content = _safe_text(txt[start:end], 12000)
        role_norm = _normalize_dialogue_role(role, source_type)
        if current_role and role_norm == current_role:
            current_parts.append("\n" + content)
            continue
        flush()
        current_role = role_norm
        current_parts = [content]
    flush()
    return messages


def build_chunked_dialogue_documents(raw_text: str, source_type: str, case_id: str, path: str, stage_bucket: str, topic: str = "") -> List[Dict[str, object]]:
    messages = _extract_role_messages_from_text(raw_text, source_type)
    if not messages:
        return []

    def is_valid_content(content: str) -> bool:
        c = _safe_text(content, 12000)
        if not c:
            return False
        if len(c) < 2:
            return False
        short_stopwords = {"嗯", "啊", "哦", "对", "是", "好", "行", "额", "呃"}
        return c not in short_stopwords

    # 合并连续同角色
    merged: List[Dict[str, str]] = []
    for msg in messages:
        role = msg.get("role", "")
        content = _safe_text(msg.get("content", ""), 12000)
        if not is_valid_content(content):
            continue
        if merged and merged[-1]["role"] == role:
            merged[-1]["content"] = merged[-1]["content"] + "\n" + content
        else:
            merged.append({"role": role, "content": content})

    if not merged:
        return []

    focus_roles = {"受试者"} if source_type == "同伴导师对话文本" else {"user"}
    docs: List[Dict[str, object]] = []
    for i, msg in enumerate(merged):
        if msg.get("role") not in focus_roles:
            continue
        before = merged[i - 1] if i - 1 >= 0 else None
        after = merged[i + 1] if i + 1 < len(merged) else None

        parts: List[str] = []
        if before:
            parts.append(f"{before['role']}：{before['content']}" if source_type == "同伴导师对话文本" else f"{before['role']}: {before['content']}")
        parts.append(f"{msg['role']}：{msg['content']}" if source_type == "同伴导师对话文本" else f"{msg['role']}: {msg['content']}")
        if after:
            parts.append(f"{after['role']}：{after['content']}" if source_type == "同伴导师对话文本" else f"{after['role']}: {after['content']}")

        text = "\n".join(parts).strip()
        if not text:
            continue
        docs.append(
            {
                "id": f"{case_id}:{i}",
                "text": text,
                "embedding": [],
                "meta": {
                    "source_type": source_type,
                    "stage_bucket": stage_bucket,
                    "topic": topic or "-",
                    "case_id": case_id,
                    "path": path,
                    "role_focus": msg.get("role", ""),
                    "core_content": msg.get("content", ""),
                },
            }
        )
    return docs


def _cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b:
        return 0.0
    if len(a) != len(b):
        return 0.0
    if np is not None:
        va = np.asarray(a, dtype=float)
        vb = np.asarray(b, dtype=float)
        denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
        if denom == 0.0:
            return 0.0
        return float(np.dot(va, vb) / denom)
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(dot / (na * nb))


def _ensure_client():
    if chromadb is None:
        return None
    try:
        _ensure_dir(CHROMA_ROOT)
        return chromadb.PersistentClient(path=CHROMA_ROOT)
    except Exception:
        return None


def _chroma_collection_exists(client, collection_name: str) -> bool:
    try:
        names = client.list_collections()
        for col in names:
            if getattr(col, "name", None) == collection_name:
                return True
        return False
    except Exception:
        return False


def _repair_chroma_collection_from_local(collection_name: str) -> bool:
    """当 collection 的 HNSW 索引损坏时，用本地 JSON 索引重建该 collection。"""
    client = _ensure_client()
    if client is None:
        return False
    rows = _load_local_index(collection_name)
    if not rows:
        return False
    try:
        # 删除再重建，避免沿用损坏的 HNSW 索引文件
        if _chroma_collection_exists(client, collection_name):
            try:
                client.delete_collection(name=collection_name)
            except Exception:
                pass
        col = client.get_or_create_collection(name=collection_name, metadata={"collection_id": _collection_id(collection_name)})
        ids = [str(r.get("id", "")) for r in rows]
        docs = [str(r.get("text", "")) for r in rows]
        metas = [dict(r.get("meta", {}) or {}) for r in rows]
        embeddings = [list(r.get("embedding", []) or []) for r in rows]
        max_batch = 5000
        for start in range(0, len(rows), max_batch):
            end = start + max_batch
            batch_ids = ids[start:end]
            batch_docs = docs[start:end]
            batch_metas = metas[start:end]
            batch_embeddings = embeddings[start:end]
            if not all(isinstance(e, list) and len(e) > 0 for e in batch_embeddings):
                batch_embeddings = [_embed_text(text) for text in batch_docs]
            kwargs = {"ids": batch_ids, "documents": batch_docs, "metadatas": batch_metas}
            if all(isinstance(e, list) and len(e) > 0 for e in batch_embeddings):
                kwargs["embeddings"] = batch_embeddings
            col.upsert(**kwargs)
        return True
    except Exception as exc:
        print(f"[心理咨询-检索] 修复 Chroma 集合 {collection_name} 失败: {exc}")
        return False


def _rebuild_chroma_collection_from_local(collection_name: str) -> bool:
    """强制从本地 JSON 索引重建 Chroma collection，用于启动预修复。"""
    client = _ensure_client()
    if client is None:
        return False
    rows = _load_local_index(collection_name)
    if not rows:
        return False
    try:
        if _chroma_collection_exists(client, collection_name):
            try:
                client.delete_collection(name=collection_name)
            except Exception:
                pass
        col = client.get_or_create_collection(name=collection_name, metadata={"collection_id": _collection_id(collection_name)})
        ids = [str(r.get("id", "")) for r in rows]
        docs = [str(r.get("text", "")) for r in rows]
        metas = [dict(r.get("meta", {}) or {}) for r in rows]
        embeddings = [list(r.get("embedding", []) or []) for r in rows]
        max_batch = 5000
        for start in range(0, len(rows), max_batch):
            end = start + max_batch
            batch_ids = ids[start:end]
            batch_docs = docs[start:end]
            batch_metas = metas[start:end]
            batch_embeddings = embeddings[start:end]
            if not all(isinstance(e, list) and len(e) > 0 for e in batch_embeddings):
                batch_embeddings = [_embed_text(text) for text in batch_docs]
            kwargs = {"ids": batch_ids, "documents": batch_docs, "metadatas": batch_metas}
            if all(isinstance(e, list) and len(e) > 0 for e in batch_embeddings):
                kwargs["embeddings"] = batch_embeddings
            col.upsert(**kwargs)
        return True
    except Exception as exc:
        print(f"[心理咨询-检索] 强制重建 Chroma 集合 {collection_name} 失败: {exc}")
        return False


def _collection_id(name: str) -> str:
    return hashlib.md5(name.encode("utf-8")).hexdigest()


def _reset_chroma_root() -> None:
    """清理损坏的 Chroma 持久化目录，避免 HNSW 索引损坏导致导入失败。"""
    import shutil

    try:
        if os.path.isdir(CHROMA_ROOT):
            shutil.rmtree(CHROMA_ROOT, ignore_errors=True)
    except Exception:
        pass
    try:
        _ensure_dir(CHROMA_ROOT)
    except Exception:
        pass


def _reset_local_index_root() -> None:
    """清理本地 JSON 向量索引目录，避免旧文件残留或串类。"""
    import shutil

    try:
        if os.path.isdir(LOCAL_INDEX_ROOT):
            shutil.rmtree(LOCAL_INDEX_ROOT, ignore_errors=True)
    except Exception:
        pass
    try:
        _ensure_dir(LOCAL_INDEX_ROOT)
    except Exception:
        pass


def _load_local_index(collection_name: str) -> List[Dict[str, object]]:
    path = os.path.join(LOCAL_INDEX_ROOT, f"{_safe_slug(collection_name)}.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_local_index(collection_name: str, rows: List[Dict[str, object]]) -> str:
    _ensure_dir(LOCAL_INDEX_ROOT)
    path = os.path.join(LOCAL_INDEX_ROOT, f"{_safe_slug(collection_name)}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
    return path


def build_reference_block(items: List[RetrievedItem], max_items: int = 3) -> str:
    if not items:
        return ""
    lines: List[str] = []
    for idx, item in enumerate(items[:max_items], start=1):
        meta = item.meta or {}
        stage = meta.get("stage_bucket") or meta.get("stage") or ""
        topic = meta.get("topic") or ""
        label = f"[{idx}]"
        prefix = " / ".join([p for p in [stage, topic] if p])
        if prefix:
            label += f" {prefix}"
        lines.append(f"{label}\n{item.text}")
    return "\n\n".join(lines)


def format_retrieved_items(items: List[RetrievedItem], max_items: int = 3) -> str:
    if not items:
        return "无"
    blocks: List[str] = []
    for idx, item in enumerate(items[:max_items], start=1):
        meta = item.meta or {}
        parts = [
            f"来源: {meta.get('source_type', '')}",
            f"阶段: {meta.get('stage_bucket', meta.get('stage', ''))}",
            f"主题: {meta.get('topic', '')}",
            f"case_id: {meta.get('case_id', '')}",
            f"score: {item.score:.4f}",
            f"内容: {item.text}",
        ]
        blocks.append(f"--- 参考 {idx} ---\n" + "\n".join(parts))
    return "\n\n".join(blocks)


_PUBLIC_TOPIC_CLASSIFICATION_PROMPT = (
    "你是一名心理咨询分诊助手。请根据用户当前输入，判断它最相关的公开数据集类型，"
    "可从以下四类中选择一类或多类：家庭类、情绪类、人际交往类、自我成长类。"
    "请只输出合法JSON，不要输出任何多余文字。JSON格式为："
    "{\"topics\":[\"家庭类\",\"情绪类\"]}。"
    "如果无法明确判断，也尽量选择最相关的一类。"
)


def _fallback_public_topics(user_text: str, max_topics: int = 2) -> List[str]:
    t = _safe_text(user_text, 400).lower()
    scores: Dict[str, int] = {k: 0 for k in PUBLIC_TOPICS}
    lexicon = {
        "家庭类": ["父母", "家里", "家庭", "婚姻", "丈夫", "妻子", "孩子", "亲子", "婆婆", "公公", "离婚"],
        "情绪类": ["情绪", "焦虑", "抑郁", "难受", "烦躁", "压力", "心情", "害怕", "恐惧", "紧张", "崩溃"],
        "人际交往类": ["同事", "朋友", "社交", "人际", "相处", "沟通", "冲突", "关系", "被排斥", "孤独"],
        "自我成长类": ["自我", "成长", "提升", "改变", "目标", "未来", "学习", "职业", "迷茫", "自信", "价值"],
    }
    for topic, kws in lexicon.items():
        for kw in kws:
            if kw in t:
                scores[topic] += 1
    ordered = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    picked = [k for k, v in ordered if v > 0][:max_topics]
    if not picked:
        picked = ["情绪类"]
    return picked


def _extract_json_block(text: str) -> Optional[str]:
    if not text:
        return None
    t = str(text).strip()
    if t.startswith("```"):
        t = t.strip('`')
    start = t.find('{')
    end = t.rfind('}')
    if start == -1 or end == -1 or end < start:
        return None
    return t[start:end+1]


def classify_public_topics(user_text: str, max_topics: int = 2, config: Optional[object] = None) -> List[str]:
    """仅调用外部大模型进行分类；失败时直接抛出异常。"""
    if non_stream_chat_completion is None or APIConfig is None:
        raise RuntimeError("外部大模型分类能力不可用：请确认相关模块可导入。")
    cfg = config if isinstance(config, APIConfig) else APIConfig()
    messages = [
        {"role": "system", "content": _PUBLIC_TOPIC_CLASSIFICATION_PROMPT},
        {"role": "user", "content": _safe_text(user_text, 2000)},
    ]
    text = non_stream_chat_completion(cfg, messages)
    js = _extract_json_block(text) or text
    data = json.loads(js)
    topics = data.get("topics", [])
    if not isinstance(topics, list):
        raise RuntimeError("外部大模型分类返回格式错误：topics 不是列表。")
    picked = []
    for item in topics:
        topic = str(item).strip()
        if topic in PUBLIC_TOPICS and topic not in picked:
            picked.append(topic)
    if not picked:
        raise RuntimeError("外部大模型分类未返回任何合法主题。")
    return picked[:max_topics]


class VectorRetrievalService:
    def __init__(self):
        self.client = _ensure_client()

    def _collection(self, name: str):
        if self.client is None:
            return None
        try:
            return self.client.get_or_create_collection(name)
        except Exception:
            return None

    def _search_local(self, collection_name: str, query_text: str, top_k: int = 3, score_threshold: float = 0.03) -> List[RetrievedItem]:
        print("[心理咨询-检索] 开始历史对话检索")
        rows = _load_local_index(collection_name)
        if not rows:
            print("[心理咨询-检索] 当前检索源没有可用数据")
            return []
        query_emb = _embed_text(query_text)
        candidates: List[RetrievedItem] = []
        for row in rows:
            try:
                doc_text = str(row.get("text", ""))
                if not doc_text:
                    continue
                row_emb = row.get("embedding", []) or []
                if not query_emb or not row_emb:
                    continue
                score = _cosine_similarity(query_emb, row_emb)
                if score < score_threshold:
                    continue
                candidates.append(
                    RetrievedItem(
                        id=str(row.get("id", "")),
                        text=doc_text,
                        score=float(score),
                        meta=dict(row.get("meta", {}) or {}),
                    )
                )
            except Exception:
                continue
        candidates.sort(key=lambda x: x.score, reverse=True)
        return candidates[:top_k]

    def _search_chroma(self, collection_name: str, query_text: str, top_k: int = 3) -> List[RetrievedItem]:
        print("[心理咨询-检索] 正在检索历史对话记录")
        if collection_name in _CHROMA_UNAVAILABLE:
            print("[心理咨询-检索] 正在检索历史对话记录")
            return []
        col = self._collection(collection_name)
        if col is None:
            print("[心理咨询-检索] 正在检索历史对话记录")
            _CHROMA_UNAVAILABLE.add(collection_name)
            return []
        query_emb = _embed_text(query_text)
        try:
            if query_emb:
                res = col.query(query_embeddings=[query_emb], n_results=max(top_k * 20, 50))
            else:
                res = col.query(query_texts=[query_text], n_results=max(top_k * 20, 50))
        except Exception as exc:
            print(f"[心理咨询-检索] 检索查询失败，尝试修复后重试: {exc}")
            repaired = _repair_chroma_collection_from_local(collection_name)
            if repaired:
                try:
                    col = self._collection(collection_name)
                    if col is not None:
                        if query_emb:
                            res = col.query(query_embeddings=[query_emb], n_results=max(top_k * 20, 50))
                        else:
                            res = col.query(query_texts=[query_text], n_results=max(top_k * 20, 50))
                        print("[心理咨询-检索] 正在检索历史对话记录")
                    else:
                        _CHROMA_UNAVAILABLE.add(collection_name)
                        return []
                except Exception as exc2:
                    print("[心理咨询-检索] 正在检索历史对话记录")
                    _CHROMA_UNAVAILABLE.add(collection_name)
                    return []
            else:
                print("[心理咨询-检索] 正在检索历史对话记录")
                _CHROMA_UNAVAILABLE.add(collection_name)
                return []
        ids = (res.get("ids") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        out: List[RetrievedItem] = []
        for i, doc in enumerate(docs):
            text = str(doc or "")
            if not text:
                continue
            out.append(
                RetrievedItem(
                    id=str(ids[i]) if i < len(ids) else "",
                    text=text,
                    score=0.0,
                    meta=dict(metas[i] or {}) if i < len(metas) else {},
                )
            )
        out = _rank_chunked_items(query_text, out)
        return out[:top_k]

    def retrieve_stage_references(self, stage: str, user_text: str, top_k: int = 5) -> List[RetrievedItem]:
        bucket = STAGE_MAP.get(stage, "T1-T3")
        collection_name = f"mentor_{bucket}"
        print(f"[心理咨询-检索] 当前阶段 {stage}，优先检索同伴导师对话记录")
        if self.client is not None:
            items = self._search_chroma(collection_name, user_text, top_k=top_k)
            if not items:
                print("[心理咨询-检索] 正在检索历史对话记录")
                items = self._search_local(collection_name, user_text, top_k=top_k)
        else:
            items = self._search_local(collection_name, user_text, top_k=top_k)
        return items

    def retrieve_public_references(self, user_text: str, topics: Optional[List[str]] = None, top_k: int = 5, config: Optional[object] = None) -> List[RetrievedItem]:
        topics = topics or classify_public_topics(user_text, config=config)
        print(f"[心理咨询-检索] 正在检索历史对话记录；外部大模型识别主题: {topics}")
        merged: List[RetrievedItem] = []
        for topic in topics:
            collection_name = f"public_{PUBLIC_TOPIC_SLUGS.get(topic, topic) or 'all'}"
            if self.client is not None:
                items = self._search_chroma(collection_name, user_text, top_k=top_k)
                if not items:
                    print("[心理咨询-检索] 正在检索历史对话记录")
                    items = self._search_local(collection_name, user_text, top_k=top_k)
            else:
                items = self._search_local(collection_name, user_text, top_k=top_k)
            merged.extend(items)
        merged.sort(key=lambda x: x.score, reverse=True)
        seen = set()
        deduped: List[RetrievedItem] = []
        for item in merged:
            key = _safe_text(item.text, 500)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped[:top_k]

    def retrieve_for_dialogue(self, stage: str, user_text: str, top_k: int = 5, config: Optional[object] = None) -> List[RetrievedItem]:
        stage_items = self.retrieve_stage_references(stage, user_text, top_k=top_k)

        # 仅当同伴导师对话记录不足 3 条时，才去公共数据集补充
        if len(stage_items) >= 3:
            public_items: List[RetrievedItem] = []
        else:
            public_items = self.retrieve_public_references(user_text, top_k=top_k, config=config)

        if not stage_items and not public_items:
            print(f"[心理咨询-检索结果] 同伴导师对话记录与公共数据集中都没有找到相关历史对话记录（stage={stage}）")
        elif not stage_items:
            print(f"[心理咨询-检索结果] 同伴导师对话记录中没有找到相关历史对话记录，已尝试公共数据集检索（stage={stage}）")
        elif not public_items:
            print(f"[心理咨询-检索结果] 已从同伴导师对话记录中获取 {len(stage_items)} 条相关历史对话记录，未再检索公共数据集（stage={stage}）")
        else:
            try:
                print(f"[心理咨询-检索结果] 同伴导师命中 {len(stage_items)} 条，公共数据集命中 {len(public_items)} 条")
                print("[心理咨询-候选分数]", "; ".join([f"stage:{it.score:.3f}" for it in stage_items[:3]] + [f"public:{it.score:.3f}" for it in public_items[:3]]))
            except Exception:
                pass

        combined = stage_items + public_items
        combined.sort(key=lambda x: x.score, reverse=True)
        deduped: List[RetrievedItem] = []
        seen = set()
        for item in combined:
            key = _safe_text(item.text, 500)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped[:top_k]


# 供 vector_ingest 复用的导入 API

def ingest_collection(collection_name: str, rows: List[Dict[str, object]]) -> str:
    if not rows:
        return f"skipped:{collection_name}:0"

    normalized_rows: List[Dict[str, object]] = []
    for row in rows:
        item = dict(row)
        meta = dict(item.get("meta", {}) or {})
        text = str(item.get("text", "") or "").strip()
        embedding = list(item.get("embedding", []) or [])
        if not embedding and text:
            embedding = _embed_text(text)
        item["embedding"] = embedding
        item["text"] = text
        item["meta"] = meta
        normalized_rows.append(item)

    local_path = _save_local_index(collection_name, normalized_rows)
    client = _ensure_client()
    if client is not None:
        try:
            client.delete_collection(name=collection_name)
        except Exception:
            pass
        col = client.get_or_create_collection(name=collection_name, metadata={"collection_id": _collection_id(collection_name)})
        ids = [str(r.get("id", "")) for r in normalized_rows]
        docs = [str(r.get("text", "")) for r in normalized_rows]
        metas = [dict(r.get("meta", {}) or {}) for r in normalized_rows]
        embeddings = [list(r.get("embedding", []) or []) for r in normalized_rows]
        max_batch = 5000
        for start in range(0, len(normalized_rows), max_batch):
            end = start + max_batch
            batch_ids = ids[start:end]
            batch_docs = docs[start:end]
            batch_metas = metas[start:end]
            batch_embeddings = embeddings[start:end]
            if not all(isinstance(e, list) and len(e) > 0 for e in batch_embeddings):
                batch_embeddings = [_embed_text(text) for text in batch_docs]
            kwargs = {"ids": batch_ids, "documents": batch_docs, "metadatas": batch_metas}
            if all(isinstance(e, list) and len(e) > 0 for e in batch_embeddings):
                kwargs["embeddings"] = batch_embeddings
            col.upsert(**kwargs)
        return f"chroma:{collection_name}:{len(normalized_rows)}|local:{local_path}"
    return local_path


def _safe_collection_name(name: str) -> str:
    safe = _safe_slug(name)
    safe = re.sub(r"[^a-zA-Z0-9._-]", "_", safe)
    safe = safe.strip("._-")
    if len(safe) < 3:
        safe = (safe + "___")[:3]
    return safe[:512]


def _rank_chunked_items(query_text: str, items: List[RetrievedItem]) -> List[RetrievedItem]:
    if not items:
        return []
    query_emb = _embed_text(query_text)
    ranked: List[RetrievedItem] = []
    for item in items:
        text_emb = _embed_text(item.text)
        score = _cosine_similarity(query_emb, text_emb) if query_emb and text_emb else 0.0
        ranked.append(RetrievedItem(id=item.id, text=item.text, score=score, meta=item.meta))
    ranked.sort(key=lambda x: x.score, reverse=True)
    return ranked


def ensure_stage_collections() -> Dict[str, str]:
    """启动时预热并修复已知 collection，尽量在首轮检索前恢复 Chroma 可用性。"""
    repaired: Dict[str, str] = {}
    client = _ensure_client()
    if client is None:
        return repaired

    candidate_names = [
        "mentor_T0",
        "mentor_T1-T3",
        "mentor_T4",
        "public_family",
        "public_emotion",
        "public_interpersonal",
        "public_self_growth",
    ]

    for name in candidate_names:
        if _rebuild_chroma_collection_from_local(name):
            repaired[name] = "rebuilt"
            continue
        # 若重建失败，再尝试只做一次轻量预热查询，确认 collection 是否可用；不可用则记为 unavailable
        try:
            col = client.get_or_create_collection(name=name, metadata={"collection_id": _collection_id(name)})
            _ = col.count()
            repaired[name] = repaired.get(name, "ok")
        except Exception as exc:
            print(f"[心理咨询-检索] 启动预检失败，collection {name} 标记为不可用: {exc}")
            _CHROMA_UNAVAILABLE.add(name)
            repaired[name] = "unavailable"
    return repaired
