"""本机磁盘存储。API 和 Worker 必须共享同一个目录。"""

import asyncio
import re
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.core.config import PROJECT_ROOT


class LocalStorage:
    bucket = region = "local"

    @property
    def root(self) -> Path:
        return Path(os.environ.get("RAG_STORAGE_DIR", PROJECT_ROOT / "data"))

    def _path(self, key: str) -> Path:
        if not re.fullmatch(r"documents/[0-9a-f]{64}\.[a-z]+", key):
            raise ValueError("无效的本地对象名")
        return self.root / key

    async def put_object(self, *, key: str, body: bytes, content_type: str) -> None:
        dest = self._path(key)

        def write():
            dest.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
                tmp.write(body)
            Path(tmp.name).replace(dest)

        await asyncio.to_thread(write)

    async def get_object(self, key: str) -> bytes:
        return await asyncio.to_thread(self._path(key).read_bytes)

    async def delete_object(self, key: str) -> None:
        await asyncio.to_thread(self._path(key).unlink, missing_ok=True)
