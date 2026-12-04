"""跨平台进程锁：防止并发 pipeline 写同一 state。"""
from __future__ import annotations

import os
import time
from pathlib import Path


class PipelineLock:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.fd = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(2):
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_RDWR)
                os.write(self.fd, str(os.getpid()).encode())
                os.write(self.fd, b"\n" + time.strftime("%Y-%m-%d %H:%M:%S").encode())
                return
            except FileExistsError:
                try:
                    pid = int(self.path.read_text("utf-8").splitlines()[0])
                    os.kill(pid, 0)
                except (OSError, ValueError, IndexError):
                    self.path.unlink(missing_ok=True)
                    continue
                raise RuntimeError(f"pipeline 已在运行（pid={pid}）")

    def release(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
            self.path.unlink(missing_ok=True)

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()
