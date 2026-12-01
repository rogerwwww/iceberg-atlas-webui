"""Worker-local cache of parsed MGF byte-offset indexes."""

from collections import OrderedDict
from concurrent.futures import Future
import json
import os
from pathlib import Path
from threading import Lock


Index = dict[str, list[list[int]]]


class MGFIndexCache:
    def __init__(self, max_bytes=16 * 1024 * 1024, max_entries=128):
        # Budget by serialized size. Python containers use additional memory.
        self.max_bytes = max_bytes
        self.max_entries = max_entries
        self._bytes = 0
        self._entries = OrderedDict()
        self._pending = {}
        self._lock = Lock()

    def load(self, mgf_path: Path) -> Index | None:
        try:
            with mgf_path.with_suffix(".mgf.idx").open("r") as handle:
                stat = os.fstat(handle.fileno())
                key = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
                with self._lock:
                    if key in self._entries:
                        self._entries.move_to_end(key)
                        return self._entries[key]
                    pending = self._pending.get(key)
                    owner = pending is None
                    if owner:
                        pending = self._pending[key] = Future()

                if not owner:
                    return pending.result()
                try:
                    data = json.load(handle)
                    if not isinstance(data, dict):
                        raise ValueError("Expected an MGF index object")
                    with self._lock:
                        if stat.st_size <= self.max_bytes:
                            self._entries[key] = data
                            self._bytes += stat.st_size
                            while self._bytes > self.max_bytes or len(self._entries) > self.max_entries:
                                evicted, _ = self._entries.popitem(last=False)
                                self._bytes -= evicted[2]
                    pending.set_result(data)
                    return data
                except BaseException as exc:
                    pending.set_exception(exc)
                    raise
                finally:
                    with self._lock:
                        del self._pending[key]
        except (OSError, ValueError, RecursionError):
            # Missing or unreadable sidecars use the existing MGF scan fallback.
            return None


load_mgf_index = MGFIndexCache().load
