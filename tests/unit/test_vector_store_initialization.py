"""验证向量索引的单次加载、异常重试和中文路径读写。"""

import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.common import vector_store


@pytest.fixture(autouse=True)
def isolated_loaders(monkeypatch):
    monkeypatch.setattr(vector_store, "_faiss_store_instance", None)
    monkeypatch.setattr(vector_store, "_embedding_model", None)


def test_concurrent_news_and_factor_requests_share_one_model(monkeypatch):
    barrier = Barrier(8)

    def load_model(*args, **kwargs):
        sleep(0.03)
        return object()

    loader = Mock(side_effect=load_model)
    monkeypatch.setitem(
        sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=loader)
    )
    store = Mock(side_effect=lambda: SimpleNamespace(model=vector_store.get_embedding_model()))
    monkeypatch.setattr(vector_store, "FaissStore", store)

    def request(i):
        barrier.wait(timeout=3)
        if i % 2:
            return vector_store.get_embedding_model()
        return vector_store.get_faiss_store().model

    with ThreadPoolExecutor(max_workers=8) as pool:
        models = list(pool.map(request, range(8)))
    loader.assert_called_once()
    store.assert_called_once()
    assert all(model is models[0] for model in models)


def test_initialization_failure_releases_lock_and_remains_retryable(monkeypatch):
    attempts = []
    ready = object()

    def constructor():
        attempts.append(None)
        if len(attempts) == 1:
            raise RuntimeError("development_test unavailable model")
        return ready

    monkeypatch.setattr(vector_store, "FaissStore", constructor)
    with pytest.raises(RuntimeError, match="unavailable model"):
        vector_store.get_faiss_store()
    assert vector_store.get_faiss_store() is ready
    assert vector_store.get_faiss_store() is ready
    assert len(attempts) == 2


def test_index_roundtrip_with_unicode_path_and_id_map(tmp_path, monkeypatch):
    import numpy as np

    faiss = pytest.importorskip("faiss")
    index_path = tmp_path / "开发测试" / "索引.index"
    map_path = index_path.with_suffix(".json")
    monkeypatch.setattr(vector_store, "INDEX_PATH", index_path)
    monkeypatch.setattr(vector_store, "ID_MAP_PATH", map_path)
    model = Mock()
    loader = Mock(return_value=model)
    monkeypatch.setitem(
        sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=loader)
    )
    store = vector_store.FaissStore()
    assert store.size() == 0 and store.search("无索引") == []
    loader.assert_not_called()
    store.index = faiss.IndexFlatL2(3)
    store.index.add(np.array([[1, 0, 0], [0, 1, 0]], dtype="float32"))
    store.id_map = [701, 702]  # 本地测试编号，未使用业务新闻数据。
    store.save()
    store = vector_store.FaissStore()
    assert store.size() == 2
    loader.assert_called_once()
    assert loader.call_args.kwargs == {"local_files_only": True}
    assert store.id_map == [701, 702]
    assert store.search_by_vector([1, 0, 0], top_k=1)[0]["news_id"] == 701

    serialized = index_path.read_bytes()
    index_path.write_bytes(b"development_test invalid index")
    with pytest.raises(RuntimeError):
        vector_store.get_faiss_store()
    assert vector_store._faiss_store_instance is None
    index_path.write_bytes(serialized)
    assert vector_store.get_faiss_store().size() == 2


def test_search_avoids_encoding_empty_index_and_normalizes_text(tmp_path, monkeypatch):
    import numpy as np

    monkeypatch.setattr(vector_store, "INDEX_PATH", tmp_path / "missing.index")
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    store = vector_store.FaissStore()
    assert store.search_by_vector([1, 0]) == []
    assert store.search("测试") == []
    assert store.model is None

    store.model = Mock()
    store.index = Mock(ntotal=1)
    store.model.encode.return_value = [[1, 0]]
    store.id_map = [314]
    store.index.search.return_value = (np.array([[0.5, 0]]), np.array([[0, -1]]))
    assert store.search("测试", top_k=2) == [{"news_id": 314, "score": 0.5}]
    store.model.encode.assert_called_once_with(
        ["测试"], normalize_embeddings=True, convert_to_numpy=True
    )
