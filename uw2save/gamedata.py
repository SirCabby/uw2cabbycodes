"""Game data needed by the editor: item names, weights, enchantment names, icons.

Read at run time from the player's own copy of Ultima Underworld II - either
an installed DATA folder or directly out of a CD image such as GOG's
``game.gog``. When no game files can be found, a built-in table of item
names/weights is used and icons are simply not shown.
"""

from __future__ import annotations

import os
import struct
from typing import Callable, Optional

from . import objects as O
from .iso9660 import IsoError, IsoImage

UW2_PALS_SIZE = 11 * 768
REQUIRED = ("STRINGS.PAK", "COMOBJ.DAT", "OBJECTS.DAT")
OPTIONAL = ("OBJECTS.GR", "PALS.DAT", "ALLPALS.DAT")
IMAGE_EXTS = (".gog", ".iso", ".bin", ".img")


# -- string resources ---------------------------------------------------------

class StringsPak:
    """Huffman-compressed STRINGS.PAK; blocks are decoded on demand."""

    def __init__(self, data: bytes):
        self.d = data
        nn = struct.unpack_from("<H", data, 0)[0]
        self.nodes = [struct.unpack_from("<BBBB", data, 2 + i * 4) for i in range(nn)]
        p = 2 + nn * 4
        nb = struct.unpack_from("<H", data, p)[0]
        p += 2
        self.blocks = {}
        for _ in range(nb):
            bid, off = struct.unpack_from("<HI", data, p)
            p += 6
            self.blocks[bid] = off
        self._cache: dict[int, list[str]] = {}

    def block(self, bid: int) -> list[str]:
        if bid in self._cache:
            return self._cache[bid]
        d, nodes = self.d, self.nodes
        root = len(nodes) - 1
        off = self.blocks.get(bid)
        if off is None:
            return []
        ns = struct.unpack_from("<H", d, off)[0]
        offs = struct.unpack_from(f"<{ns}H", d, off + 2)
        base = off + 2 + ns * 2
        out = []
        for so in offs:
            pos, bit, chars = base + so, 0, []
            while pos < len(d):
                node = root
                while nodes[node][2] != 0xFF or nodes[node][3] != 0xFF:
                    b = (d[pos] >> (7 - bit)) & 1
                    bit += 1
                    if bit == 8:
                        bit, pos = 0, pos + 1
                    node = nodes[node][3] if b else nodes[node][2]
                ch = nodes[node][0]
                if ch == 0x7C:  # '|'
                    break
                chars.append(ch)
            out.append(bytes(chars).decode("latin-1"))
        self._cache[bid] = out
        return out


# -- images -------------------------------------------------------------------

def _nibbles(data: bytes, off: int, count: int) -> list[int]:
    out = []
    for i in range(count):
        b = data[off + i // 2] if off + i // 2 < len(data) else 0
        out.append((b >> 4) & 0xF if i % 2 == 0 else b & 0xF)
    return out


def _rle4(nib: list[int], total: int, auxmap: list[int]) -> list[int]:
    out: list[int] = []
    p = 0

    def nb():
        nonlocal p
        v = nib[p] if p < len(nib) else 0
        p += 1
        return v

    def count():
        c = nb()
        if c == 0:
            c = (nb() << 4) | nb()
            if c == 0:
                c = (((nb() << 4) | nb()) << 4) | nb()
        return c

    state, repeat, cnt = 0, 0, 0
    while len(out) < total and p < len(nib):
        if state == 0:                      # repeat record header
            cnt = count()
            if cnt == 1:
                state = 2
            elif cnt == 2:
                repeat = count() - 1
            else:
                state = 1
        elif state == 1:                    # repeat record body
            out.extend([auxmap[nb()]] * min(cnt, total - len(out)))
            if repeat == 0:
                state = 2
            else:
                state, repeat = 0, repeat - 1
        else:                               # run record
            cnt = count()
            for _ in range(min(cnt, total - len(out))):
                out.append(auxmap[nb()])
            state = 0
    out.extend([0] * (total - len(out)))
    return out


class Icon:
    __slots__ = ("width", "height", "rgba")

    def __init__(self, width: int, height: int, rgba: bytes):
        self.width, self.height, self.rgba = width, height, rgba


def decode_gr(gr: bytes, pals: bytes, allpals: bytes) -> list[Optional[Icon]]:
    palette = [(pals[i * 3] * 255 // 63, pals[i * 3 + 1] * 255 // 63, pals[i * 3 + 2] * 255 // 63)
               for i in range(256)]
    n = struct.unpack_from("<H", gr, 1)[0]
    offsets = [struct.unpack_from("<I", gr, 3 + i * 4)[0] for i in range(n)] + [len(gr)]
    icons: list[Optional[Icon]] = []
    for i in range(n):
        off = offsets[i]
        if off >= len(gr) or off == offsets[i + 1]:
            icons.append(None)
            continue
        kind, w, h = gr[off], gr[off + 1], gr[off + 2]
        try:
            if kind == 0x4:
                px = list(gr[off + 5:off + 5 + w * h])
            elif kind in (0x8, 0xA):
                aux = gr[off + 3]
                ln = struct.unpack_from("<H", gr, off + 4)[0]
                amap = list(allpals[aux * 16:aux * 16 + 16]) or list(range(16))
                if kind == 0x8:
                    px = _rle4(_nibbles(gr, off + 6, ln), w * h, amap)
                else:
                    px = [amap[x] for x in _nibbles(gr, off + 6, w * h)]
            else:
                icons.append(None)
                continue
        except (IndexError, struct.error):
            icons.append(None)
            continue
        rgba = bytearray()
        for c in px:
            if c == 0:
                rgba += b"\0\0\0\0"
            else:
                r, g, b = palette[c]
                rgba += bytes((r, g, b, 255))
        icons.append(Icon(w, h, bytes(rgba)))
    return icons


# -- data sources ----------------------------------------------------------------

def find_ci(base: str, *parts: str) -> Optional[str]:
    """Case-insensitive path lookup below ``base``."""
    cur = base
    for part in parts:
        try:
            entries = os.listdir(cur)
        except OSError:
            return None
        match = next((e for e in entries if e.lower() == part.lower()), None)
        if match is None:
            return None
        cur = os.path.join(cur, match)
    return cur


class DirSource:
    def __init__(self, path: str):
        self.path = path
        self.label = path

    def read(self, name: str) -> Optional[bytes]:
        p = find_ci(self.path, name)
        if p and os.path.isfile(p):
            with open(p, "rb") as fh:
                return fh.read()
        return None


class IsoSource:
    def __init__(self, iso_path: str, data_dir: str):
        self.iso_path, self.data_dir = iso_path, data_dir
        self.label = f"{iso_path} ({data_dir})"

    def read(self, name: str) -> Optional[bytes]:
        try:
            with IsoImage(self.iso_path) as iso:
                return iso.read(f"{self.data_dir}/{name}")
        except (OSError, IsoError, FileNotFoundError):
            return None


def _looks_like_uw2(read: Callable[[str], Optional[bytes]]) -> bool:
    pals = read("PALS.DAT")
    if pals is not None:
        return len(pals) == UW2_PALS_SIZE
    return read("BYT.ARK") is not None


def _dir_candidates(start: str) -> list[str]:
    return [start] + [p for p in (find_ci(start, "DATA"), find_ci(start, "UW2", "DATA")) if p]


def probe_path(path: str):
    """Return a data source for ``path`` (a DATA dir, install dir or CD image)."""
    if os.path.isfile(path):
        try:
            with IsoImage(path) as iso:
                for d in ("UW2/DATA", "DATA"):
                    if all(iso.exists(f"{d}/{f}") for f in REQUIRED):
                        src = IsoSource(path, d)
                        if _looks_like_uw2(lambda n, iso=iso, d=d: iso.read(f"{d}/{n}") if iso.exists(f"{d}/{n}") else None):
                            return src
        except (OSError, IsoError):
            return None
        return None
    if os.path.isdir(path):
        for d in _dir_candidates(path):
            src = DirSource(d)
            if all(find_ci(d, f) for f in REQUIRED) and _looks_like_uw2(src.read):
                return src
    return None


def discover_source(start: str, levels_up: int = 4):
    """Search ``start`` and its parents for UW2 data files or a CD image."""
    cur = os.path.abspath(start)
    if os.path.isfile(cur):
        cur = os.path.dirname(cur)
    for _ in range(levels_up + 1):
        src = probe_path(cur)
        if src:
            return src
        try:
            entries = sorted(os.listdir(cur))
        except OSError:
            entries = []
        for e in entries:
            full = os.path.join(cur, e)
            if os.path.isfile(full) and e.lower().endswith(IMAGE_EXTS) and os.path.getsize(full) > 1_000_000:
                src = probe_path(full)
                if src:
                    return src
            elif os.path.isdir(full) and e.lower() in ("uw2", "underworld2", "uw2data"):
                src = probe_path(full)
                if src:
                    return src
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return None


# -- the façade the editor uses -------------------------------------------------

class GameData:
    def __init__(self, *, names, masses, quality_types, quality_classes, pickable, conditions,
                 spells, class_names, armour_categories, containers, icons=None, source="built-in"):
        self.names: list[str] = names
        self.masses: list[int] = masses
        self.quality_types: list[int] = quality_types
        self.quality_classes: list[int] = quality_classes
        self.pickable: list[bool] = pickable
        self.conditions: list[str] = conditions
        self.spells: list[str] = spells
        self.class_names: list[str] = class_names
        self.armour_categories: list[int] = armour_categories
        self.containers: list[tuple[int, int, int]] = containers
        self.icons: list[Optional[Icon]] = icons or []
        self.source = source

    # -- construction ---------------------------------------------------------------
    @classmethod
    def from_source(cls, src) -> "GameData":
        sp = StringsPak(src.read("STRINGS.PAK"))
        com = src.read("COMOBJ.DAT")
        objd = src.read("OBJECTS.DAT")
        tables = parse_tables(sp, com, objd)
        gr, pals, allpals = (src.read(n) for n in OPTIONAL)
        icons = []
        if gr and pals and allpals:
            try:
                icons = decode_gr(gr, pals, allpals)
            except (IndexError, struct.error):
                icons = []
        return cls(**tables, icons=icons, source=src.label)

    @classmethod
    def builtin(cls) -> "GameData":
        """Fallback when the game files cannot be found.

        Uses the tables generated by tools/gen_builtin.py (extracted from the
        game, so not kept in git) when present; otherwise objects are shown by
        number until the game files are located.
        """
        try:
            from . import builtin_data as B
        except ImportError:
            return cls(names=[""] * 512, masses=[0] * 512, quality_types=[0] * 512,
                       quality_classes=[0] * 512, pickable=[True] * 512, conditions=[], spells=[],
                       class_names=list(O.CLASS_NAMES), armour_categories=[0] * 32,
                       containers=[(255, 255, 255)] * 16, source="built-in: none")
        return cls(names=list(B.NAMES), masses=list(B.MASSES), quality_types=list(B.QUALITY_TYPES),
                   quality_classes=list(B.QUALITY_CLASSES), pickable=[bool(x) for x in B.PICKABLE],
                   conditions=list(B.CONDITIONS), spells=list(B.SPELLS), class_names=list(B.CLASS_NAMES),
                   armour_categories=list(B.ARMOUR_CATEGORIES), containers=[tuple(c) for c in B.CONTAINERS],
                   source="built-in tables (no game files found)")

    @property
    def has_item_names(self) -> bool:
        return any(self.names)

    @classmethod
    def load(cls, path: Optional[str] = None, search_from: Optional[str] = None) -> "GameData":
        src = None
        if path:
            src = probe_path(path)
        if src is None and search_from:
            src = discover_source(search_from)
        if src is not None:
            try:
                return cls.from_source(src)
            except Exception:  # damaged/odd files: fall back rather than fail
                pass
        return cls.builtin()

    @property
    def has_game_files(self) -> bool:
        return not self.source.startswith("built-in")

    # -- names ------------------------------------------------------------------------
    def _raw_name(self, item_id: int) -> str:
        return self.names[item_id] if 0 <= item_id < len(self.names) else ""

    def item_name(self, item_id: int, quantity: int = 1) -> str:
        raw = self._raw_name(item_id)
        if not raw:
            return f"object {item_id:#05x}"
        singular, _, plural = raw.partition("&")
        text = plural if (quantity != 1 and plural) else singular
        return text.split("_", 1)[1] if "_" in text else text

    def item_article(self, item_id: int) -> str:
        raw = self._raw_name(item_id).partition("&")[0]
        return raw.split("_", 1)[0] if "_" in raw else ""

    def mass(self, item_id: int) -> int:
        return self.masses[item_id] if 0 <= item_id < len(self.masses) else 0

    def can_pick_up(self, item_id: int) -> bool:
        return self.pickable[item_id] if 0 <= item_id < len(self.pickable) else False

    def condition(self, item_id: int, quality: int) -> str:
        if quality <= 0:
            cls_ = 0
        elif quality == 1:
            cls_ = 0 if (item_id & 0x1F8) == 0x90 else 1
        elif self.quality_classes[item_id] == 3:
            cls_ = 5
        else:
            cls_ = 1 + (quality >> 4)
        idx = self.quality_types[item_id] * 6 + cls_
        return self.conditions[idx] if 0 <= idx < len(self.conditions) else ""

    def class_name(self, i: int) -> str:
        return self.class_names[i] if 0 <= i < len(self.class_names) else f"Class {i}"

    def spell_name(self, index: int) -> str:
        return self.spells[index] if 0 <= index < len(self.spells) else ""

    def icon(self, item_id: int) -> Optional[Icon]:
        return self.icons[item_id] if 0 <= item_id < len(self.icons) else None

    def armour_category(self, item_id: int) -> Optional[int]:
        if 0x20 <= item_id < 0x40:
            return self.armour_categories[item_id - 0x20]
        return None

    def container_info(self, item_id: int) -> Optional[tuple[int, int, int]]:
        if 0x80 <= item_id <= 0x8F:
            return self.containers[item_id - 0x80]
        return None

    def fits_slot(self, item_id: int, slot: int) -> bool:
        need = O.RESTRICTED_SLOTS.get(slot)
        if need is None:
            return True
        return self.armour_category(item_id) == need

    # -- enchantments -----------------------------------------------------------------
    def enchantment_string_index(self, item_id: int, special: int, flag2: bool) -> Optional[int]:
        v = special & 0x1FF
        if flag2:
            major = v >> 6
            major = -1 if major == 0 else major + 0xC
            minor = v & 0x3F
        else:
            major, minor = v >> 4, v & 0xF
        if major == 0xC:
            return 0x1C0 + (16 if O.minor_class(item_id) >= 2 else 0) + minor
        if major == 9:
            return None  # cursed
        if flag2:
            return (minor + (major << 4)) if major > 0 else 0x100 + minor
        return minor + (major << 4)

    def enchantment_name(self, item) -> str:
        """Name of the enchantment carried by an inventory item ('' if none)."""
        target = None
        if item.is_quant:
            if item.enchanted and item.special is not None and O.major_class(item.item_id) != 5:
                target = item
        else:
            for ch in item.children:
                if O.is_spell_object(ch.item_id) and ch.special is not None:
                    target = ch
                    break
        if target is None:
            return ""
        idx = self.enchantment_string_index(item.item_id, target.special, target.flag2)
        if idx is None:
            return "cursed"
        return self.spell_name(idx) or "unnamed enchantment"

    def enchantment_options(self, item_id: int, flag2: bool) -> list[tuple[str, int]]:
        """(label, special value) choices that the game names for this kind of item."""
        opts: list[tuple[str, int]] = []
        seen = set()
        if not flag2:
            if O.is_weapon(item_id) or O.is_armour(item_id):
                for minor in range(16):
                    v = 0xC0 | minor
                    idx = self.enchantment_string_index(item_id, v, False)
                    name = self.spell_name(idx)
                    if name and "Unknown" not in name:
                        opts.append((name, v))
                        seen.add(name)
            for v in range(0, 0xC0):
                if v >> 4 == 9:
                    continue
                name = self.spell_name(v)
                if name and name not in seen:
                    opts.append((name, v))
                    seen.add(name)
        else:
            for s in list(range(0x100, 0x140)) + list(range(0xD0, 0x100)):
                name = self.spell_name(s)
                if not name or name in seen:
                    continue
                v = s - 0x100 if s >= 0x100 else 0x40 + (s - 0xD0)
                opts.append((name, v))
                seen.add(name)
        return opts


def parse_tables(sp: StringsPak, com: bytes, objd: bytes) -> dict:
    names = sp.block(4)
    names = (names + [""] * 512)[:512]
    masses, qtypes, qclasses, pickable = [], [], [], []
    for i in range(512):
        o = 2 + i * 11
        if o + 11 <= len(com):
            masses.append((com[o + 1] | (com[o + 2] << 8)) >> 4)
            qclasses.append((com[o + 6] >> 2) & 3)
            qtypes.append(com[o + 0xA] & 0xF)
            pickable.append(bool((com[o + 3] >> 5) & 1))
        else:
            masses.append(0); qclasses.append(0); qtypes.append(0); pickable.append(False)
    armour = [objd[0xB2 + k * 4 + 3] for k in range(32)]
    containers = [tuple(objd[0xD32 + k * 3:0xD32 + k * 3 + 3]) for k in range(16)]
    block2 = sp.block(2)
    class_names = [block2[0x17 + k] for k in range(8)] if len(block2) > 0x1F else list(O.CLASS_NAMES)
    return dict(names=names, masses=masses, quality_types=qtypes, quality_classes=qclasses,
                pickable=pickable, conditions=sp.block(5)[:96], spells=(sp.block(6) + [""] * 512)[:512],
                class_names=class_names, armour_categories=armour, containers=containers)
