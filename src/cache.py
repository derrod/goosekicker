"""Simple Filesystem cache with maximum size"""

import logging

from asyncio import Lock
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class Cache:
    def __init__(self, cache_dir: Path, cache_size: int):
        self.cache_dir = cache_dir
        self.cache_size = cache_size * 1024 * 1024
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        # lock to prevent files being deleted during get()
        self.lock = Lock()

    async def get(self, avatar_hash: str) -> Optional[bytes]:
        async with self.lock:
            rendered_path = self.cache_dir / f'{avatar_hash}.avif'
            if rendered_path.exists():
                return rendered_path.read_bytes()
            else:
                return None

    async def put(self, file_path: Path):
        async with self.lock:
            return file_path.replace(self.cache_dir / file_path.name)

    async def cleanup(self):
        """Iterate through files in the cache, if the size is above target, delete the oldest ones until we're under."""
        async with self.lock:
            files = []

            for file in self.cache_dir.iterdir():
                stat = file.stat()
                size = stat.st_size
                mtime = stat.st_mtime
                files.append((file, size, mtime))

            if sum(size for _, size, _ in files) > self.cache_size:
                files.sort(key=lambda x: x[2])

                removed, removed_bytes = 0, 0
                while sum(size for _, size, _ in files) > self.cache_size:
                    file, size, _ = files.pop(0)
                    file.unlink()
                    removed += 1
                    removed_bytes += size

                logger.info(f'Cache cleanup: Removed {removed} files, {removed_bytes} bytes')
