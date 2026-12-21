from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import sleep

import pytest

from backend.common import vector_store


def test_concurrent_first_requests_share_one_model_allocation(monkeypatch):
    allocations = []
    barrier = Barrier(8)

    def constructor():
        allocations.append(object())
        sleep(0.03)
        return allocations[-1]

    monkeypatch.setattr(vector_store, "_faiss_store_instance", None)
    monkeypatch.setattr(vector_store, "FaissStore", constructor)

    def request(_):
        barrier.wait(timeout=3)
        return vector_store.get_faiss_store()

    with ThreadPoolExecutor(max_workers=8) as pool:
        stores = list(pool.map(request, range(8)))
    assert len(allocations) == 1
    assert all(store is stores[0] for store in stores)


def test_initialization_failure_releases_lock_and_remains_retryable(monkeypatch):
    attempts = []
    ready = object()

    def constructor():
        attempts.append(None)
        if len(attempts) == 1:
            raise RuntimeError("development_test unavailable model")
        return ready

    monkeypatch.setattr(vector_store, "_faiss_store_instance", None)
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
    store = vector_store.FaissStore.__new__(vector_store.FaissStore)
    store._faiss = faiss
    store.index = faiss.IndexFlatL2(3)
    store.index.add(np.array([[1, 0, 0], [0, 1, 0]], dtype="float32"))
    store.id_map = [701, 702]  # local numeric unit fixture, not application news rows
    store.id_set = set(store.id_map)
    store.loaded = True
    store.save()
    store.index, store.id_map, store.id_set, store.loaded = None, [], set(), False
    store.load()
    assert store.loaded and store.index.ntotal == 2
    assert store.id_map == [701, 702]
    assert store.search_by_vector([1, 0, 0], top_k=1)[0]["news_id"] == 701

    serialized = index_path.read_bytes()
    index_path.write_bytes(b"development_test invalid index")
    store.loaded = False
    with pytest.raises(RuntimeError):
        store.load()
    assert not store.loaded
    index_path.write_bytes(serialized)
    store.load()
    assert store.loaded
