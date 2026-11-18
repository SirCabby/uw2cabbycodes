"""Ultima Underworld II PLAYER.DAT model.

All offsets are absolute file offsets (the seed byte is offset 0). Sources:
the disassembly of UW2EDIT 1.1, the Underworld Adventures format spec
(uw-formats.txt) and the UnderworldGodot engine, cross-checked on real saves
(e.g. max HP = 30 + STR*level/5 and max weight = 300 + 13*STR hold exactly).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Optional

from . import crypto
from . import objects as O
from .inventory import INV_OFF, Inventory

NAME_OFF = 0x01
NAME_LEN = 13               # characters; byte 14 stays a terminator
MIN_FILE_SIZE = INV_OFF


class SaveFormatError(Exception):
    pass


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    offset: int
    size: int = 1               # bytes read as a little-endian integer
    shift: int = 0
    bits: Optional[int] = None  # None = whole value
    maximum: Optional[int] = None
    tip: str = ""

    @property
    def mask(self) -> int:
        return (1 << (self.bits if self.bits is not None else self.size * 8)) - 1

    @property
    def max_value(self) -> int:
        return self.maximum if self.maximum is not None else self.mask


_ATTR_TIP = "Normal maximum in the game is 30."
_SKILL_TIP = "Normal maximum in the game is 30."

FIELDS: dict[str, Field] = {}


def _f(*args, **kw):
    f = Field(*args, **kw)
    FIELDS[f.key] = f
    return f


_f("str", "Strength", 0x1F, tip=_ATTR_TIP)
_f("dex", "Dexterity", 0x20, tip=_ATTR_TIP)
_f("int", "Intelligence", 0x21, tip=_ATTR_TIP)
SKILL_KEYS = []
for _i, _n in enumerate(O.SKILL_NAMES):
    SKILL_KEYS.append(_f(f"skill_{_n.lower()}", _n, 0x22 + _i, tip=_SKILL_TIP).key)
_f("hp", "Vitality", 0x36, tip="Current hit points.")
_f("max_hp", "Max vitality", 0x37, tip="The game recalculates this on level-up: 30 + STR x level / 5.")
_f("mana", "Mana", 0x38)
_f("max_mana", "Max mana", 0x39, tip="The game recalculates this: (Mana skill + 1) x INT / 8.")
_f("hunger", "Food", 0x3A, tip="Satiation; 255 = completely full.")
_f("fatigue", "Fatigue", 0x3B, tip="0 = fully rested.")
_f("level", "Level", 0x3E, maximum=O.MAX_LEVEL)
_f("weight", "Carried weight", 0x4B, size=2, maximum=0x7FFF,
   tip="Weight of everything carried, in tenths of a stone. The game updates this "
       "incrementally, so it must match the inventory.")
_f("max_weight", "Max weight", 0x4D, size=2, maximum=0x7FFF,
   tip="300 + 13 x STR (tenths of a stone).")
_f("exp", "Experience", 0x4F, size=4, maximum=O.EXP_CAP, tip="Stored in tenths of a point.")
_f("skill_points", "Skill points", 0x53, tip="Unspent skill points (train at a shrine).")
_f("skill_points_total", "Skill points earned", 0x54,
   tip="Total skill points ever earned; the game awards one per 150 experience.")
_f("x", "X position", 0x55, size=2)
_f("y", "Y position", 0x57, size=2)
_f("z", "Z position", 0x59, size=2)
_f("heading", "Heading", 0x5B, size=2)
_f("dungeon_level", "Dungeon level", 0x5D)
_f("poison", "Poison", 0x61, shift=1, bits=4, tip="0 = not poisoned.")
_f("active_spells", "Active spell count", 0x61, size=2, shift=5, bits=4)
_f("rune_shelf_count", "Runes on the shelf", 0x62, shift=1, bits=2)
_f("intoxication", "Intoxication", 0x62, size=2, shift=6, bits=6, tip="0 = sober.")
_f("automap", "Automap enabled", 0x63, shift=4, bits=1)
_f("light_level", "Light level", 0x65, shift=4, bits=4)
_f("right_handed", "Right-handed", 0x66, shift=0, bits=1)
_f("female", "Female", 0x66, shift=1, bits=1)
_f("body", "Body type", 0x66, shift=2, bits=3, maximum=4)
_f("char_class", "Class", 0x66, shift=5, bits=3)
_f("difficulty", "Difficulty", 0x302, tip="0 = normal, 1 = easy.", maximum=1)
_f("game_clock", "Game clock", 0x36A, size=4)

RUNES_OFF = 0x45
RUNE_SHELF_OFF = 0x48
ACTIVE_SPELLS_OFF = 0x3F
QUEST_BITS_OFF = 0x67           # quests 0-127: bit (q % 4) of byte 0x67 + 4*(q // 4)
QUEST_BYTES_OFF = 0xE7          # quests 128+: one byte each
NUM_QUEST_BYTES = 0xFA - 0xE7   # 19 byte-sized quest variables (128-146)
GAME_VARS_OFF = 0xFA            # game variables: every other byte
NUM_GAME_VARS = 128
XCLOCK_OFF = 0x36E
NUM_XCLOCKS = 16
WORLDS_VISITED_OFF = 0xF4

CLOCK_TICKS_PER_MINUTE = 0x3C00
CLOCK_TICKS_PER_DAY = 0x1502E80


class PlayerDat:
    def __init__(self, raw: bytes):
        if len(raw) < MIN_FILE_SIZE:
            raise SaveFormatError(f"PLAYER.DAT is too short ({len(raw)} bytes)")
        self.original = bytes(raw)
        self.orig_seed = raw[0]
        hdr = bytearray(raw[:INV_OFF])
        hdr[crypto.ENC_START:crypto.ENC_END] = crypto.decrypt(raw[crypto.ENC_START:crypto.ENC_END], raw[0])
        self.data = hdr
        self.orig_header = bytes(hdr)
        self.inventory = Inventory.parse(hdr, raw)

    @classmethod
    def load(cls, path) -> "PlayerDat":
        with open(path, "rb") as fh:
            return cls(fh.read())

    # -- validation -----------------------------------------------------------
    def warnings(self) -> list[str]:
        w = []
        name = self.data[NAME_OFF:NAME_OFF + NAME_LEN + 1]
        if crypto.seed_for_name(self.data[NAME_OFF]) != self.orig_seed:
            w.append("The key byte does not match the character name; this may not be a UW2 save.")
        if not self.name or not all(32 <= c < 127 for c in name.split(b"\0")[0]):
            w.append("The character name is not readable text; this may not be a UW2 save.")
        if not 1 <= self.get("level") <= O.MAX_LEVEL:
            w.append(f"Character level {self.get('level')} is outside 1-16.")
        if self.inventory.problems:
            w.append("Inventory: " + "; ".join(self.inventory.problems))
        return w

    def looks_valid(self) -> bool:
        name = self.data[NAME_OFF:NAME_OFF + NAME_LEN].split(b"\0")[0]
        return bool(name) and all(32 <= c < 127 for c in name)

    # -- raw access -------------------------------------------------------------
    def read_int(self, offset: int, size: int = 1) -> int:
        return int.from_bytes(self.data[offset:offset + size], "little")

    def write_int(self, offset: int, value: int, size: int = 1):
        self.data[offset:offset + size] = (value & ((1 << (8 * size)) - 1)).to_bytes(size, "little")

    def get(self, key: str) -> int:
        f = FIELDS[key]
        return (self.read_int(f.offset, f.size) >> f.shift) & f.mask

    def set(self, key: str, value: int):
        f = FIELDS[key]
        value = int(value)
        if not 0 <= value <= f.max_value:
            raise ValueError(f"{f.label} must be between 0 and {f.max_value}")
        whole = self.read_int(f.offset, f.size)
        whole = (whole & ~(f.mask << f.shift)) | ((value & f.mask) << f.shift)
        self.write_int(f.offset, whole, f.size)

    # -- name -------------------------------------------------------------------
    @property
    def name(self) -> str:
        raw = bytes(self.data[NAME_OFF:NAME_OFF + NAME_LEN])
        return raw.split(b"\0")[0].decode("latin-1")

    @name.setter
    def name(self, value: str):
        enc = value.encode("latin-1", errors="replace")
        if not enc:
            raise ValueError("the name cannot be empty")
        if len(enc) > NAME_LEN:
            raise ValueError(f"the name can be at most {NAME_LEN} characters")
        if not all(32 <= c < 127 for c in enc):
            raise ValueError("use plain ASCII letters in the name")
        self.data[NAME_OFF:NAME_OFF + NAME_LEN] = enc.ljust(NAME_LEN, b"\0")

    # -- runes --------------------------------------------------------------------
    def has_rune(self, i: int) -> bool:
        return bool((self.data[RUNES_OFF + i // 8] >> (7 - i % 8)) & 1)

    def set_rune(self, i: int, on: bool):
        off, bit = RUNES_OFF + i // 8, 1 << (7 - i % 8)
        self.data[off] = (self.data[off] | bit) if on else (self.data[off] & ~bit & 0xFF)

    def rune_shelf(self) -> list[int]:
        return [self.data[RUNE_SHELF_OFF + k] for k in range(3)]

    def set_rune_shelf(self, runes: list[int]):
        runes = [r for r in runes if 0 <= r < 24][:3]
        for k in range(3):
            self.data[RUNE_SHELF_OFF + k] = runes[k] if k < len(runes) else O.RUNE_NONE
        self.set("rune_shelf_count", len(runes))

    # -- quests & variables -------------------------------------------------------
    def quest(self, q: int) -> int:
        if q < 128:
            return (self.data[QUEST_BITS_OFF + (q // 4) * 4] >> (q % 4)) & 1
        return self.data[QUEST_BYTES_OFF + q - 128]

    def set_quest(self, q: int, value: int):
        if q < 128:
            off, bit = QUEST_BITS_OFF + (q // 4) * 4, 1 << (q % 4)
            self.data[off] = (self.data[off] | bit) if value else (self.data[off] & ~bit & 0xFF)
        else:
            self.data[QUEST_BYTES_OFF + q - 128] = value & 0xFF

    def game_var(self, i: int) -> int:
        return self.data[GAME_VARS_OFF + i * 2]

    def set_game_var(self, i: int, value: int):
        self.data[GAME_VARS_OFF + i * 2] = value & 0xFF

    def xclock(self, i: int) -> int:
        return self.data[XCLOCK_OFF + i]

    def set_xclock(self, i: int, value: int):
        self.data[XCLOCK_OFF + i] = value & 0xFF

    # -- derived values -------------------------------------------------------------
    def formula_max_hp(self) -> int:
        return min(255, 30 + (self.get("str") * self.get("level")) // 5)

    def formula_max_mana(self) -> int:
        return min(255, ((self.get("skill_mana") + 1) * self.get("int")) >> 3)

    def formula_max_weight(self) -> int:
        return 300 + 13 * self.get("str")

    def game_time(self) -> tuple[int, int, int]:
        """(day, hour, minute) from the game clock."""
        clock = self.get("game_clock")
        day = clock // CLOCK_TICKS_PER_DAY
        minutes = (clock // CLOCK_TICKS_PER_MINUTE) % (24 * 60)
        return day + 1, minutes // 60, minutes % 60

    def location(self) -> str:
        return O.describe_level(self.get("dungeon_level"))

    def tile(self) -> tuple[int, int]:
        return self.get("x") >> 8, self.get("y") >> 8

    # -- output -------------------------------------------------------------------
    def to_bytes(self) -> bytes:
        hdr = bytearray(self.data)
        inv_bytes = self.inventory.serialize(hdr)
        if hdr[NAME_OFF] == self.orig_header[NAME_OFF]:
            seed = self.orig_seed
        else:
            seed = crypto.seed_for_name(hdr[NAME_OFF])
        hdr[0] = seed
        out = bytearray(hdr)
        out[crypto.ENC_START:crypto.ENC_END] = crypto.encrypt(bytes(hdr[crypto.ENC_START:crypto.ENC_END]), seed)
        return bytes(out) + inv_bytes

    def is_modified(self) -> bool:
        return self.to_bytes() != self.original

    def summary(self) -> str:
        cls = O.CLASS_NAMES[self.get("char_class")]
        return (f"{self.name}, level {self.get('level')} {cls} - "
                f"{self.location()}")
