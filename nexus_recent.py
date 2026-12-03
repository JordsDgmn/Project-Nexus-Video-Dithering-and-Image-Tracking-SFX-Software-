"""Persist successfully opened source videos in the local project runtime."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from preview_proxy import runtime_folder


class RecentFiles:
    limit = 10

    def __init__(self, path=None):
        self.path = path if path is not None else runtime_folder() / "recent-files.json"

    def read(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ()
        if not isinstance(data, list):
            return ()
        return tuple(Path(item) for item in data[:self.limit] if isinstance(item, str) and item)

    def remember(self, path):
        path = Path(path).resolve()
        key = os.path.normcase(os.fspath(path))
        items = (path, *(item for item in self.read() if os.path.normcase(os.fspath(item)) != key))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                    prefix=".recent-", suffix=".tmp", delete=False) as stream:
                temp = Path(stream.name)
                json.dump([str(item) for item in items[:self.limit]], stream, ensure_ascii=False)
            temp.replace(self.path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    def clear(self):
        self.path.unlink(missing_ok=True)
