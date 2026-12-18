"""Single-instance pilot. Encrypted incremental file checkpoints in Neon."""
from __future__ import annotations

import hashlib
import logging
import sqlite3
import threading
import zlib
from contextlib import closing
from pathlib import Path

import certifi
import psycopg
from cryptography.fernet import Fernet

log = logging.getLogger(__name__)


DATABASE_FILES = {"registry.sqlite3", "workspace.db"}


def _file_stamp(path: Path) -> tuple[int, ...]:
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def snapshot(path: Path) -> bytes:
    if path.name in DATABASE_FILES:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as src, closing(
            sqlite3.connect(":memory:")
        ) as dest:
            src.backup(dest)
            return dest.serialize()
    return path.read_bytes()


class Checkpoints:
    def __init__(self, root: Path, url: str, key: str):
        self.root = root.resolve()
        self.url = url
        self.cipher = Fernet(key)
        self.lock = threading.Lock()
        self.known: dict[str, bytes] = {}
        self.file_stamps: dict[str, tuple[int, ...]] = {}
        self.version = -1
        self.ready = False
        self.retired = False
        self.stop = threading.Event()

    def connect(self):
        return psycopg.connect(self.url, sslmode="verify-full", sslrootcert=certifi.where(),
                               connect_timeout=12, options="-c statement_timeout=20000")

    def restore(self) -> None:
        # Cloud runs with an ephemeral working directory. Never mix local pilot records into it.
        if self.root.exists() and any(self.root.iterdir()):
            raise RuntimeError("Restore requires an empty working directory")
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS pilot_state (id int PRIMARY KEY, revision bigint NOT NULL, marker bytea NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS pilot_files (name text PRIMARY KEY, payload bytea NOT NULL)")
            db.execute("INSERT INTO pilot_state VALUES (1,0,%s) ON CONFLICT DO NOTHING",
                       (self.cipher.encrypt(b"freight-cloud-v1"),))
            self.version, marker = db.execute(
                "UPDATE pilot_state SET revision=revision+1 WHERE id=1 RETURNING revision,marker"
            ).fetchone()
            if self.cipher.decrypt(marker) != b"freight-cloud-v1":
                raise RuntimeError("Invalid checkpoint")
            for name, encrypted in db.execute("SELECT name,payload FROM pilot_files"):
                path = (self.root / name).resolve()
                if not path.is_relative_to(self.root) or path == self.root:
                    raise RuntimeError("Invalid checkpoint path")
                bound, compressed = self.cipher.decrypt(encrypted).split(b"\0", 1)
                if bound.decode() != name:
                    raise RuntimeError("Invalid checkpoint binding")
                data = zlib.decompress(compressed)
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                path.write_bytes(data)
                self.known[name] = hashlib.sha256(data).digest()
        self.ready = True

    def save(self) -> None:
        with self.lock:
            if self.retired or self.version < 0:
                raise RuntimeError("Inactive writer")
            try:
                self._save()
                self.ready = True
            except Exception:
                self.ready = False
                raise

    def _save(self) -> None:
        current = {}
        stamps = {}
        changes = []
        for path in self.root.rglob("*"):
            if not path.is_file() or path.is_symlink() or path.name.endswith(("-wal","-shm","-journal")):
                continue
            name = path.relative_to(self.root).as_posix()
            if path.parent == self.root and name != "registry.sqlite3":
                continue
            # SQLite can change through WAL without a new main-file timestamp.
            if path.name in DATABASE_FILES:
                data = snapshot(path)
            else:
                stamp = _file_stamp(path)
                stamps[name] = stamp
                if stamp == self.file_stamps.get(name):
                    current[name] = self.known[name]
                    continue
                data = snapshot(path)
                if stamp != _file_stamp(path):
                    raise RuntimeError("File changed during checkpoint")
            current[name] = hashlib.sha256(data).digest()
            if self.known.get(name) != current[name]:
                enc = self.cipher.encrypt(name.encode() + b"\0" + zlib.compress(data, 3))
                changes.append((name, enc))
        missing = self.known.keys() - current.keys()
        if not changes and not missing:
            self.file_stamps = stamps
            return
        if "registry.sqlite3" in missing or any(s.endswith("/workspace.db") for s in missing):
            raise RuntimeError("Refusing to drop a workspace")
        with self.connect() as db:
            claimed = db.execute("UPDATE pilot_state SET revision=revision+1 WHERE id=1 AND revision=%s",
                                 (self.version,))
            if not claimed.rowcount:
                self.retired = True
                raise RuntimeError("Another writer owns the pilot")
            with db.cursor() as cur:
                if changes:
                    cur.executemany("INSERT INTO pilot_files VALUES (%s,%s) ON CONFLICT(name) DO UPDATE SET payload=EXCLUDED.payload", changes)
                if missing:
                    cur.executemany("DELETE FROM pilot_files WHERE name=%s", [(s,) for s in missing])
        self.version += 1
        self.known = current
        self.file_stamps = stamps

    def monitor(self) -> None:
        while not self.stop.wait(15):
            try:
                self.save()
            except Exception as exc:
                log.error("Workspace checkpoint unavailable (%s)", type(exc).__name__)
                if self.retired:
                    return
