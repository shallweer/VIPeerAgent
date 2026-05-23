# -*- coding: utf-8 -*-
"""将 `Psychological_Dialogue_Dataset` 批量导入向量索引（优先 Chroma，失败则本地 JSON 索引兜底）。"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Iterable, Tuple

try:
    import chromadb
except Exception:  # pragma: no cover
    chromadb = None  # type: ignore

from vector_retrieval import (
    CHROMA_ROOT,
    DATASET_ROOT,
    PUBLIC_TOPIC_SLUGS,
    _iter_text_files,
    _iter_docx_files,
    _safe_collection_name,
    _reset_chroma_root,
    _reset_local_index_root,
    build_chunked_dialogue_documents,
)

MENTOR_STAGE_DIRS = {
    "T0": os.path.join(DATASET_ROOT, "同伴导师对话文本", "T0（1697轮次对话）21个案例"),
    "T1-T3": os.path.join(DATASET_ROOT, "同伴导师对话文本", "T1-T3 2941轮次"),
    "T4": os.path.join(DATASET_ROOT, "同伴导师对话文本", "T4（549轮次）"),
}

PUBLIC_DIRS = {
    "家庭类": os.path.join(DATASET_ROOT, "公开数据集", "家庭类 7146轮次，401个案例"),
    "情绪类": os.path.join(DATASET_ROOT, "公开数据集", "情绪类8815轮次，475个案例"),
    "人际交往类": os.path.join(DATASET_ROOT, "公开数据集", "人际交往类15080轮次，886个案例"),
    "自我成长类": os.path.join(DATASET_ROOT, "公开数据集", "自我成长类 13355轮次，749个案例"),
}


def _collection_name(source_type: str, bucket: str, topic: str = "") -> str:
    if source_type == "同伴导师对话文本":
        return f"mentor_{bucket}"
    if source_type == "公开数据集":
        return f"public_{PUBLIC_TOPIC_SLUGS.get(topic, topic) or 'all'}"
    return "misc"


def _ensure_client():
    if chromadb is None:
        return None
    try:
        return chromadb.PersistentClient(path=CHROMA_ROOT)
    except Exception:
        return None


def _read_dataset_text(path: str) -> str:
    try:
        with open(path, 'r', encoding='utf-8') as f:
            txt = f.read().strip()
        return txt
    except Exception:
        return ""


def _read_docx_text(path: str) -> str:
    try:
        from docx import Document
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
        paras = []
        for p in root.findall(".//w:p", ns):
            texts = [node.text for node in p.findall(".//w:t", ns) if node.text]
            joined = "".join(texts).strip()
            if joined:
                paras.append(joined)
        return "\n".join(paras).strip()
    except Exception:
        return ""


def _normalize_case_text(raw: str) -> str:
    raw = _safe_text(raw, 12000)
    return raw


def _extract_case_docs_from_text_file(path: str) -> List[str]:
    txt = _read_dataset_text(path)
    if not txt:
        return []
    try:
        data = json.loads(txt)
        if isinstance(data, list):
            docs = []
            for item in data:
                if isinstance(item, dict):
                    role = str(item.get('role', '') or '').strip()
                    content = str(item.get('content', '') or '').strip()
                    if content:
                        docs.append(f"{role}:{content}" if role else content)
            if docs:
                return ["\n".join(docs)]
    except Exception:
        pass
    return [txt]


def _load_case_documents(root: str, extensions: Tuple[str, ...]) -> Iterable[Tuple[str, str, str]]:
    iterators = []
    if ".txt" in extensions:
        iterators.append((_iter_text_files(root), ".txt"))
    if ".docx" in extensions:
        iterators.append((_iter_docx_files(root), ".docx"))
    for iterator, ext in iterators:
        for path in iterator:
            case_id = os.path.splitext(os.path.basename(path))[0]
            if ext == ".txt":
                docs = _extract_case_docs_from_text_file(path)
            else:
                docs = [_read_docx_text(path)]
            for doc in docs:
                if doc:
                    yield case_id, doc, path


def ingest_mentor_corpus() -> None:
    client = _ensure_client()
    from vector_retrieval import ingest_collection, build_chunked_dialogue_documents
    for bucket, root in MENTOR_STAGE_DIRS.items():
        if not os.path.isdir(root):
            continue
        collection_name = _collection_name("同伴导师对话文本", bucket)
        rows = []
        for case_id, doc, path in _load_case_documents(root, (".docx",)):
            chunked_docs = build_chunked_dialogue_documents(
                raw_text=doc,
                source_type="同伴导师对话文本",
                case_id=case_id,
                path=path,
                stage_bucket=bucket,
                topic="-",
            )
            rows.extend(chunked_docs)
        safe_name = _safe_collection_name(collection_name)
        ingest_collection(safe_name, rows)


def ingest_public_corpus() -> None:
    client = _ensure_client()
    from vector_retrieval import ingest_collection, build_chunked_dialogue_documents
    for topic, root in PUBLIC_DIRS.items():
        if not os.path.isdir(root):
            continue
        collection_name = _collection_name("公开数据集", "all", topic)
        rows = []
        for case_id, doc, path in _load_case_documents(root, (".txt",)):
            chunked_docs = build_chunked_dialogue_documents(
                raw_text=doc,
                source_type="公开数据集",
                case_id=case_id,
                path=path,
                stage_bucket="all",
                topic=topic,
            )
            rows.extend(chunked_docs)
        safe_name = _safe_collection_name(collection_name)
        ingest_collection(safe_name, rows)


def ingest_all() -> None:
    _reset_chroma_root()
    _reset_local_index_root()
    ingest_mentor_corpus()
    ingest_public_corpus()


if __name__ == "__main__":
    ingest_all()
    print("导入完成。")
