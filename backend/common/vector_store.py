"""按需加载本地句向量模型和 FAISS 索引，按相似度返回新闻编号。"""

import json
import os
from threading import RLock

import numpy as np

from backend.config.config import ID_MAP_PATH, INDEX_PATH, MODEL_DIR

_MODEL_NAME = "all-MiniLM-L6-v2"
_embedding_model = None
_faiss_store_instance = None
# 索引构造时会再次申请模型，允许同一线程重入，避免并发首访加载多份模型。
_load_lock = RLock()


def get_embedding_model():
    """新闻检索与因子匹配共用本地句向量模型，不在导入模块时加载模型依赖。"""
    global _embedding_model
    with _load_lock:
        if _embedding_model is None:
            from sentence_transformers import SentenceTransformer

            _embedding_model = SentenceTransformer(
                str(MODEL_DIR / _MODEL_NAME), local_files_only=True
            )
        return _embedding_model


def get_faiss_store() -> "FaissStore":
    """同一进程只读取一次新闻索引，构造失败时允许下次重试。"""
    global _faiss_store_instance
    with _load_lock:
        if _faiss_store_instance is None:
            _faiss_store_instance = FaissStore()
        return _faiss_store_instance


class FaissStore:
    """索引和新闻编号映射必须同序，向量检索的序号才能对应原始新闻。"""

    def __init__(self):
        """先读索引，只有存在可搜索的向量时才加载本地模型。"""
        self.index = None
        self.id_map = []
        self.model = None
        if not (os.path.exists(INDEX_PATH) and os.path.exists(ID_MAP_PATH)):
            return

        import faiss

        # 由 Python 打开文件，兼容 Windows 上含中文的路径。
        with open(INDEX_PATH, "rb") as stream:
            self.index = faiss.read_index(faiss.PyCallbackIOReader(stream.read))
        with open(ID_MAP_PATH, encoding="utf-8") as stream:
            self.id_map = json.load(stream)
        if self.index.ntotal:
            self.model = get_embedding_model()

    def search(self, query: str, top_k: int = 5):
        """按索引构建时的归一化方式编码文本，按相似度取前若干条。"""
        if self.model is None:
            return []
        vector = self.model.encode([query], normalize_embeddings=True, convert_to_numpy=True)
        return self.search_by_vector(vector, top_k)

    def search_by_vector(self, vector, top_k=5):
        """查询单个向量，过滤 FAISS 在候选不足时填充的 -1。"""
        if not self.size():
            return []
        query = np.asarray(vector, dtype="float32").reshape(1, -1)
        scores, indices = self.index.search(query, top_k)
        return [
            {"news_id": self.id_map[idx], "score": float(score)}
            for score, idx in zip(scores[0], indices[0])
            if idx != -1
        ]

    def save(self):
        """保存索引到本地文件"""
        if self.index is None:
            return

        import faiss

        os.makedirs(os.path.dirname(INDEX_PATH), exist_ok=True)

        with open(INDEX_PATH, "wb") as stream:
            faiss.write_index(self.index, faiss.PyCallbackIOWriter(stream.write))

        with open(ID_MAP_PATH, "w", encoding="utf-8") as f:
            json.dump(self.id_map, f, ensure_ascii=False)

    def size(self) -> int:
        """尚未生成本地索引时按空库处理。"""
        return self.index.ntotal if self.index is not None else 0
