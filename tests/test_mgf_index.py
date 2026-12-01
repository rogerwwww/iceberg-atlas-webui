from concurrent.futures import ThreadPoolExecutor
import json
import os
import threading
import time

from webui.mgf_index import MGFIndexCache


def test_cache_follows_open_file_and_recovers(tmp_path):
    cache = MGFIndexCache()
    path = tmp_path / "C.mgf"
    idx = path.with_suffix(".mgf.idx")
    assert cache.load(path) is None
    idx.write_text('{"A":[[0,1]]}')
    original = cache.load(path)
    assert original == {"A": [[0, 1]]}
    assert cache.load(path) is original

    replacement = tmp_path / "new"
    replacement.write_text('{"B":[[0,2]]}')
    os.utime(replacement, ns=(idx.stat().st_atime_ns, idx.stat().st_mtime_ns))
    replacement.replace(idx)
    assert cache.load(path) == {"B": [[0, 2]]}
    idx.write_text("broken")
    assert cache.load(path) is None
    idx.write_text('{"C":[]}')
    assert cache.load(path) == {"C": []}
    idx.unlink()
    assert cache.load(path) is None


def test_eviction_and_oversized_files(tmp_path):
    paths = [tmp_path / f"{i}.mgf" for i in range(4)]
    for path in paths:
        path.with_suffix(".mgf.idx").write_text('{"key":[]}')
    for cache in (MGFIndexCache(max_entries=2), MGFIndexCache(max_bytes=20)):
        a, b = (cache.load(p) for p in paths[:2])
        assert cache.load(paths[0]) is a
        cache.load(paths[2])
        assert cache.load(paths[1]) is not b
    paths[3].with_suffix(".mgf.idx").write_text('{"long key for this index":[]}')
    assert cache.load(paths[3]) is not cache.load(paths[3])


def test_simultaneous_requests_share_decode(tmp_path, monkeypatch):
    path = tmp_path / "C.mgf"
    path.with_suffix(".mgf.idx").write_text('{"A":[]}')
    cache = MGFIndexCache()
    barrier = threading.Barrier(8)
    loads = []
    real_load = json.load

    def slow_load(handle):
        loads.append(handle.name)
        time.sleep(0.03)
        return real_load(handle)

    def request(_):
        barrier.wait()
        return cache.load(path)

    monkeypatch.setattr(json, "load", slow_load)
    with ThreadPoolExecutor(8) as workers:
        indexes = list(workers.map(request, range(8)))
    assert all(index is indexes[0] for index in indexes)
    assert len(loads) == 1
