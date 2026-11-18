"""Tiny read-only ISO 9660 reader.

Enough to pull the Ultima Underworld II data files straight out of a CD image
such as GOG's ``game.gog``, without extracting anything to disk. Handles plain
2048-byte-sector images and raw 2352-byte-sector (MODE1/2352 .bin) images.
"""

import os
import struct


class IsoError(Exception):
    pass


class IsoImage:
    def __init__(self, path: str):
        self.path = path
        self._fh = open(path, "rb")
        self._sector_size, self._data_offset = self._detect_layout()
        pvd = self._read_sector(16)
        if pvd[1:6] != b"CD001" or pvd[0] != 1:
            raise IsoError(f"{path}: not an ISO 9660 image")
        root = pvd[156:156 + 34]
        self._root = self._parse_record(root)
        self._dir_cache = {}

    def close(self):
        self._fh.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- low level -----------------------------------------------------------
    def _detect_layout(self):
        size = os.fstat(self._fh.fileno()).st_size
        for sector_size, offset in ((2048, 0), (2352, 16), (2336, 8)):
            pos = 16 * sector_size + offset
            if pos + 6 > size:
                continue
            self._fh.seek(pos)
            head = self._fh.read(6)
            if head[1:6] == b"CD001":
                return sector_size, offset
        raise IsoError(f"{self.path}: no ISO 9660 volume descriptor found")

    def _read_sector(self, lba: int) -> bytes:
        self._fh.seek(lba * self._sector_size + self._data_offset)
        return self._fh.read(2048)

    def _read_extent(self, lba: int, length: int) -> bytes:
        if self._sector_size == 2048:
            self._fh.seek(lba * 2048)
            return self._fh.read(length)
        out = bytearray()
        while len(out) < length:
            out += self._read_sector(lba)
            lba += 1
        return bytes(out[:length])

    @staticmethod
    def _parse_record(rec: bytes):
        lba = struct.unpack_from("<I", rec, 2)[0]
        size = struct.unpack_from("<I", rec, 10)[0]
        flags = rec[25]
        name_len = rec[32]
        name = rec[33:33 + name_len].decode("latin-1")
        return {"lba": lba, "size": size, "dir": bool(flags & 2), "name": name}

    def _list_dir(self, rec):
        key = rec["lba"]
        if key in self._dir_cache:
            return self._dir_cache[key]
        data = self._read_extent(rec["lba"], rec["size"])
        entries = {}
        pos = 0
        while pos < len(data):
            ln = data[pos]
            if ln == 0:
                # records never straddle sectors; skip to the next one
                pos = (pos // 2048 + 1) * 2048
                continue
            entry = self._parse_record(data[pos:pos + ln])
            pos += ln
            name = entry["name"]
            if name in ("\x00", "\x01"):
                continue
            name = name.split(";")[0].rstrip(".").upper()
            entries[name] = entry
        self._dir_cache[key] = entries
        return entries

    # -- public API ----------------------------------------------------------
    def _lookup(self, path: str):
        rec = self._root
        parts = [p for p in path.replace("\\", "/").split("/") if p]
        for part in parts:
            if not rec["dir"]:
                return None
            rec = self._list_dir(rec).get(part.upper())
            if rec is None:
                return None
        return rec

    def exists(self, path: str) -> bool:
        return self._lookup(path) is not None

    def is_dir(self, path: str) -> bool:
        rec = self._lookup(path)
        return bool(rec and rec["dir"])

    def listdir(self, path: str = "") -> list[str]:
        rec = self._lookup(path)
        if not rec or not rec["dir"]:
            return []
        return sorted(self._list_dir(rec).keys())

    def read(self, path: str) -> bytes:
        rec = self._lookup(path)
        if rec is None or rec["dir"]:
            raise FileNotFoundError(f"{path} not found in {self.path}")
        return self._read_extent(rec["lba"], rec["size"])
