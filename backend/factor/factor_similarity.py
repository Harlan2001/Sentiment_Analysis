"""比较候选因子与当前标准库的相似度，返回最接近的代码和综合得分。"""

from functools import lru_cache

import jieba
import numpy as np

from backend.common.vector_store import get_embedding_model

# 按分类和代码顺序读取，目录变更或事务回滚后，下一次读取自然切换缓存键。
FactorCatalog = tuple[tuple[str, str, str], ...]


@lru_cache(maxsize=1)
def _catalog_features(catalog: FactorCatalog):
    """批量编码整个目录，避免为同一批候选重复分词和计算标准因子向量。"""
    texts = [f"{name} {code} {category}" for code, name, category in catalog]
    vectors = get_embedding_model().encode(texts, normalize_embeddings=True)
    keywords = [
        (set(jieba.cut(name.lower())), set(jieba.cut(code.lower()))) for code, name, _ in catalog
    ]
    return vectors, keywords


def closest_factor(text: str, catalog: FactorCatalog) -> tuple[str | None, float]:
    """按原有的七成语义相似度、三成关键词重合度计分，同分时保留目录中的首项。"""
    if not catalog:
        return None, 0.0
    vectors, keywords = _catalog_features(catalog)
    query = get_embedding_model().encode([text], normalize_embeddings=True)[0]
    words = set(jieba.cut(text.lower()))

    scores = []
    for vector, (names, codes) in zip(vectors, keywords, strict=True):
        overlap = len(words & names) + len(words & codes)
        union = len(words | names | codes)
        cosine = float(np.dot(query, vector))
        scores.append(0.7 * cosine + 0.3 * (overlap / union if union else 0.0))
    best = int(np.argmax(scores))
    return catalog[best][0], scores[best]
