"""Small thread-safe FIFO cache; model calls never hold its lock."""
from threading import Lock


class DiagnosisCache:
    def __init__(self, capacity=256):
        if capacity < 1:
            raise ValueError("capacity must be positive")
        self.capacity, self._items, self._lock = capacity, {}, Lock()

    def get(self, key):
        with self._lock:
            return self._items.get(key)

    def put(self, key, value):
        with self._lock:
            if key not in self._items and len(self._items) >= self.capacity:
                del self._items[next(iter(self._items))]
            self._items[key] = value

    def clear(self):
        with self._lock:
            self._items.clear()

    def __len__(self):
        with self._lock:
            return len(self._items)
