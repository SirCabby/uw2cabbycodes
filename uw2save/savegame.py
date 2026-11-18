"""Save-slot handling: finding slots, reading/writing them safely, backups."""

from __future__ import annotations

import datetime as _dt
import os
import re
import shutil
from typing import Optional

from .gamedata import find_ci
from .playerdat import PlayerDat

SLOT_RE = re.compile(r"^save([1-9])$", re.IGNORECASE)
BACKUP_DIR_NAME = "uw2editor-backups"
DESC_MAX = 30
KEEP_BACKUPS = 25


def _atomic_write(path: str, data: bytes):
    tmp = path + ".tmp-uw2editor"
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def find_save_root(path: str) -> Optional[str]:
    """Given a save folder, a PLAYER.DAT or a game folder, find the dir holding SAVEn slots."""
    path = os.path.abspath(path)
    if os.path.isfile(path):
        path = os.path.dirname(path)
    candidates = [path, os.path.dirname(path)]
    for sub in ("UNDEROM2", "UW2", "cloud_saves"):
        p = find_ci(path, sub)
        if p:
            candidates.append(p)
            q = find_ci(p, "UNDEROM2")
            if q:
                candidates.append(q)
    for cand in candidates:
        if list_slot_dirs(cand):
            return cand
    return None


def list_slot_dirs(root: str) -> list[str]:
    try:
        entries = os.listdir(root)
    except OSError:
        return []
    out = []
    for e in entries:
        m = SLOT_RE.match(e)
        full = os.path.join(root, e)
        if m and os.path.isdir(full) and find_ci(full, "PLAYER.DAT"):
            out.append(full)
    return sorted(out, key=lambda p: int(SLOT_RE.match(os.path.basename(p)).group(1)))


class SaveSlot:
    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        self.folder = os.path.basename(self.path)
        m = SLOT_RE.match(self.folder)
        self.number = int(m.group(1)) if m else 0
        self.player_path = find_ci(self.path, "PLAYER.DAT") or os.path.join(self.path, "PLAYER.DAT")
        self.desc_path = find_ci(self.path, "DESC") or os.path.join(self.path, "DESC")
        self.reload()

    def reload(self):
        self.player = PlayerDat.load(self.player_path)
        self.mtime = os.path.getmtime(self.player_path)
        self.orig_desc = self._read_desc()
        self.desc = self.orig_desc

    def _read_desc(self) -> str:
        try:
            with open(self.desc_path, "rb") as fh:
                return fh.read().split(b"\0")[0].decode("latin-1")
        except OSError:
            return ""

    @property
    def modified(self) -> bool:
        return self.desc != self.orig_desc or self.player.is_modified()

    def changed_on_disk(self) -> bool:
        try:
            return os.path.getmtime(self.player_path) != self.mtime
        except OSError:
            return True

    # -- backups -------------------------------------------------------------------
    @property
    def backup_root(self) -> str:
        return os.path.join(os.path.dirname(self.path), BACKUP_DIR_NAME, self.folder)

    def backup(self) -> str:
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = os.path.join(self.backup_root, stamp)
        n = 1
        while os.path.exists(dest):
            n += 1
            dest = os.path.join(self.backup_root, f"{stamp}-{n}")
        os.makedirs(dest)
        for src in (self.player_path, self.desc_path):
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(dest, os.path.basename(src)))
        self._prune_backups()
        return dest

    def _prune_backups(self):
        backups = self.list_backups()
        for old in backups[KEEP_BACKUPS:]:
            shutil.rmtree(old, ignore_errors=True)

    def list_backups(self) -> list[str]:
        """Backup folders, newest first."""
        try:
            entries = [os.path.join(self.backup_root, e) for e in os.listdir(self.backup_root)]
        except OSError:
            return []
        return sorted((e for e in entries if os.path.isdir(e)), reverse=True)

    def restore(self, backup_dir: str):
        self.backup()
        for name in os.listdir(backup_dir):
            src = os.path.join(backup_dir, name)
            dest = find_ci(self.path, name) or os.path.join(self.path, name)
            with open(src, "rb") as fh:
                _atomic_write(dest, fh.read())
        self.reload()

    # -- saving --------------------------------------------------------------------
    def save(self, make_backup: bool = True) -> Optional[str]:
        """Write PLAYER.DAT (and DESC if changed). Returns the backup folder, if any."""
        data = self.player.to_bytes()
        check = PlayerDat(data)                      # re-parse what we are about to write
        if check.to_bytes() != data:
            raise RuntimeError("internal error: the encoded save does not re-read identically")
        desc_bytes = self.desc.encode("latin-1", errors="replace")[:DESC_MAX]
        backup = self.backup() if make_backup else None
        if data != self.player.original:
            _atomic_write(self.player_path, data)
        if self.desc != self.orig_desc:
            _atomic_write(self.desc_path, desc_bytes)
        self.reload()
        return backup
