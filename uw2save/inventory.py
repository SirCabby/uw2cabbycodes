"""Inventory model for UW2 PLAYER.DAT.

Plaintext layout after the encrypted character block:

    0x37E  Int16      number of inventory records + 1
    0x380  8 bytes    the player's own object ("an adventurer"); the link field
                      of its 4th word (0x386, bits 6-15) points at record 1,
                      the head of the inventory.
    0x388  19 bytes   mobile-object data for the player object
    0x3A3  19 * Int16 paperdoll + backpack slots; bits 6-15 = record index
    0x3E3  8 * n      inventory records (standard 8-byte object format)

Records form one tree: top-level items (everything in a slot) are chained via
their "next" field starting at record 1, and every item that is not a
quantity/special item may own a chain of children through its "link" field
(container contents, a wand's spell, ...). The game writes the records in
depth-first order; we preserve the original order byte-for-byte unless the
structure is changed, in which case the tree is re-serialised the same way.
"""

from __future__ import annotations

import struct
from typing import Iterator, Optional

from . import objects as O

COUNT_OFF = 0x37E
PLAYER_OBJ_OFF = 0x380
HEAD_LINK_OFF = 0x386
SLOTS_OFF = 0x3A3
INV_OFF = 0x3E3
RECORD_SIZE = 8
MAX_RECORDS = 254           # keep "count + 1" within one byte


class InventoryError(Exception):
    pass


class InvItem:
    """One 8-byte object record. Raw words are kept so no bits are ever lost."""

    __slots__ = ("w0", "w1", "w2", "w3", "children", "orig_index")

    def __init__(self, w0=0, w1=0, w2=0, w3=0, orig_index=None):
        self.w0, self.w1, self.w2, self.w3 = w0 & 0xFFFF, w1 & 0xFFFF, w2 & 0xFFFF, w3 & 0xFFFF
        self.children: list[InvItem] = []
        self.orig_index = orig_index

    @classmethod
    def new(cls, item_id: int, quality: int = 40, quantity: Optional[int] = 1) -> "InvItem":
        it = cls()
        it.item_id = item_id
        it.quality = quality
        if quantity is None:
            it.is_quant = False
            it.link = 0
        else:
            it.is_quant = True
            it.link = max(0, min(511, quantity))
        return it

    def clone(self) -> "InvItem":
        c = InvItem(self.w0, self.w1, self.w2, self.w3)
        c.children = [ch.clone() for ch in self.children]
        return c

    # -- word 0 ----------------------------------------------------------------
    @property
    def item_id(self) -> int:
        return self.w0 & 0x1FF

    @item_id.setter
    def item_id(self, v: int):
        self.w0 = (self.w0 & ~0x1FF) | (v & 0x1FF)

    @property
    def flags(self) -> int:          # bits 9-11
        return (self.w0 >> 9) & 7

    @flags.setter
    def flags(self, v: int):
        self.w0 = (self.w0 & ~(7 << 9)) | ((v & 7) << 9)

    def _bit(self, word: str, bit: int) -> bool:
        return bool((getattr(self, word) >> bit) & 1)

    def _set_bit(self, word: str, bit: int, on: bool):
        w = getattr(self, word)
        setattr(self, word, (w | (1 << bit)) if on else (w & ~(1 << bit)))

    flag2 = property(lambda s: s._bit("w0", 11), lambda s, v: s._set_bit("w0", 11, v))
    enchanted = property(lambda s: s._bit("w0", 12), lambda s, v: s._set_bit("w0", 12, v))
    doordir = property(lambda s: s._bit("w0", 13), lambda s, v: s._set_bit("w0", 13, v))
    invisible = property(lambda s: s._bit("w0", 14), lambda s, v: s._set_bit("w0", 14, v))
    is_quant = property(lambda s: s._bit("w0", 15), lambda s, v: s._set_bit("w0", 15, v))

    # -- word 1: position; for inventory items the heading bits hold the
    #    identification state (bit 2 = attempted, bits 0-1 = lore result) --
    @property
    def heading(self) -> int:
        return (self.w1 >> 7) & 7

    @heading.setter
    def heading(self, v: int):
        self.w1 = (self.w1 & ~(7 << 7)) | ((v & 7) << 7)

    @property
    def identified(self) -> bool:
        return self.heading == 7

    @identified.setter
    def identified(self, on: bool):
        self.heading = 7 if on else 0

    # -- word 2 ----------------------------------------------------------------
    @property
    def quality(self) -> int:
        return self.w2 & 0x3F

    @quality.setter
    def quality(self, v: int):
        self.w2 = (self.w2 & ~0x3F) | (max(0, min(63, v)) & 0x3F)

    @property
    def next_raw(self) -> int:
        return (self.w2 >> 6) & 0x3FF

    # -- word 3 ----------------------------------------------------------------
    @property
    def owner(self) -> int:
        return self.w3 & 0x3F

    @owner.setter
    def owner(self, v: int):
        self.w3 = (self.w3 & ~0x3F) | (v & 0x3F)

    @property
    def link(self) -> int:
        return (self.w3 >> 6) & 0x3FF

    @link.setter
    def link(self, v: int):
        self.w3 = (self.w3 & 0x3F) | ((v & 0x3FF) << 6)

    # -- derived -----------------------------------------------------------------
    @property
    def quantity(self) -> int:
        """Stack size as the game counts it (for weight etc.)."""
        if self.is_quant:
            return self.link if self.link < 0x200 else 1
        return 1

    @property
    def has_quantity(self) -> bool:
        return self.is_quant and self.link < 0x200

    @property
    def special(self) -> Optional[int]:
        """Special property (link - 512) for is_quant items that have one."""
        if self.is_quant and self.link >= 0x200:
            return self.link - 0x200
        return None

    def set_quantity(self, n: int):
        if self.children:
            raise InventoryError("an item that holds other items cannot be a stack")
        self.is_quant = True
        self.link = max(0, min(0x1FF, n))

    def set_special(self, value: Optional[int]):
        if value is None:
            if self.is_quant and self.link >= 0x200:
                self.link = 1
            return
        if self.children:
            raise InventoryError("an item that holds other items cannot carry a special property")
        self.is_quant = True
        self.link = 0x200 | (value & 0x1FF)

    def walk(self, depth=0) -> Iterator[tuple["InvItem", int]]:
        yield self, depth
        for ch in self.children:
            yield from ch.walk(depth + 1)

    def __repr__(self):
        return (f"InvItem(id={self.item_id:#05x} q={self.quality} link={self.link} "
                f"quant={int(self.is_quant)} children={len(self.children)})")


class Inventory:
    def __init__(self):
        self.top: list[InvItem] = []                 # top-level chain, in order
        self.slots: list[Optional[InvItem]] = [None] * O.NUM_SLOTS
        self.slot_low_bits = [0] * O.NUM_SLOTS       # bits 0-5 of each slot word
        self.records: list[InvItem] = []             # original record order
        self.tail = b""                              # stray bytes after the last record
        self.consistent = True
        self.problems: list[str] = []
        self.structure_changed = False

    # -- parsing ---------------------------------------------------------------
    @classmethod
    def parse(cls, header: bytes, raw: bytes) -> "Inventory":
        inv = cls()
        body = raw[INV_OFF:]
        n = len(body) // RECORD_SIZE
        inv.tail = bytes(body[n * RECORD_SIZE:])
        inv.records = [InvItem(*struct.unpack_from("<4H", body, i * RECORD_SIZE), orig_index=i + 1)
                       for i in range(n)]

        def rec(idx: int) -> Optional[InvItem]:
            return inv.records[idx - 1] if 1 <= idx <= n else None

        visited: set[int] = set()

        def chain(head: int, where: str) -> list[InvItem]:
            out = []
            idx = head
            while idx:
                it = rec(idx)
                if it is None:
                    inv.problems.append(f"{where}: link to missing record #{idx}")
                    break
                if idx in visited:
                    inv.problems.append(f"{where}: record #{idx} is linked twice (loop?)")
                    break
                visited.add(idx)
                out.append(it)
                idx = it.next_raw
            for it in out:
                if not it.is_quant and it.link:
                    it.children = chain(it.link, f"contents of #{it.orig_index}")
            return out

        head = struct.unpack_from("<H", header, HEAD_LINK_OFF)[0] >> 6
        if n and head != 1:
            inv.problems.append(f"inventory head points at #{head}, expected #1")
        inv.top = chain(head if head else (1 if n else 0), "top level")

        for k in range(O.NUM_SLOTS):
            word = struct.unpack_from("<H", header, SLOTS_OFF + k * 2)[0]
            inv.slot_low_bits[k] = word & 0x3F
            idx = word >> 6
            if idx:
                it = rec(idx)
                if it is None:
                    inv.problems.append(f"{O.SLOT_NAMES[k]} points at missing record #{idx}")
                else:
                    inv.slots[k] = it
                    if it not in inv.top:
                        inv.problems.append(f"{O.SLOT_NAMES[k]} item #{idx} is not on the top level")

        orphans = [r.orig_index for r in inv.records if r.orig_index not in visited]
        if orphans:
            inv.problems.append(f"unreachable records: {orphans}")
        for k_item in inv.top:
            if k_item not in inv.slots:
                inv.problems.append(f"top-level item #{k_item.orig_index} is not in any slot")
        count = struct.unpack_from("<H", header, COUNT_OFF)[0]
        if count != n + 1:
            inv.problems.append(f"record count field is {count}, expected {n + 1}")
        inv.consistent = not inv.problems
        return inv

    # -- queries ---------------------------------------------------------------
    def walk(self) -> Iterator[tuple[InvItem, int]]:
        for it in self.top:
            yield from it.walk(0)

    def all_items(self) -> list[InvItem]:
        return [it for it, _ in self.walk()]

    def __len__(self):
        return sum(1 for _ in self.walk())

    def parent_of(self, item: InvItem) -> Optional[InvItem]:
        for it, _ in self.walk():
            if item in it.children:
                return it
        return None

    def slot_of(self, item: InvItem) -> Optional[int]:
        for k, s in enumerate(self.slots):
            if s is item:
                return k
        return None

    def free_pack_slot(self) -> Optional[int]:
        for k in range(O.FIRST_PACK_SLOT, O.NUM_SLOTS):
            if self.slots[k] is None:
                return k
        return None

    def contains(self, item: InvItem) -> bool:
        return any(it is item for it, _ in self.walk())

    # -- structural edits ------------------------------------------------------
    def _require_consistent(self):
        if not self.consistent:
            raise InventoryError("this inventory has structural problems; only in-place edits are allowed")

    def _check_capacity(self, adding: int):
        if len(self) + adding > MAX_RECORDS:
            raise InventoryError(f"the inventory is limited to {MAX_RECORDS} objects")

    def detach(self, item: InvItem):
        """Remove an item (and its contents) from wherever it is."""
        self._require_consistent()
        if item in self.top:
            self.top.remove(item)
            for k, s in enumerate(self.slots):
                if s is item:
                    self.slots[k] = None
        else:
            parent = self.parent_of(item)
            if parent is None:
                raise InventoryError("item is not in this inventory")
            parent.children.remove(item)
        self.structure_changed = True

    def delete(self, item: InvItem):
        self.detach(item)

    def place_in_slot(self, item: InvItem, slot: int):
        """Put an item (new or existing) into an empty paperdoll/backpack slot."""
        self._require_consistent()
        if self.slots[slot] is not None and self.slots[slot] is not item:
            raise InventoryError(f"{O.SLOT_NAMES[slot]} is already occupied")
        if self.contains(item):
            if item in self.top:
                old = self.slot_of(item)
                if old is not None:
                    self.slots[old] = None
                self.slots[slot] = item
                return               # moving between slots keeps the record order
            self.detach(item)
        else:
            self._check_capacity(sum(1 for _ in item.walk()))
        self.top.append(item)
        self.slots[slot] = item
        self.structure_changed = True

    def put_into(self, item: InvItem, container: InvItem, index: Optional[int] = None):
        """Put an item into another item's contents chain."""
        self._require_consistent()
        if container.is_quant:
            raise InventoryError("that item cannot hold other items")
        if any(x is container for x, _ in item.walk()):
            raise InventoryError("cannot put an item inside itself")
        if self.contains(item):
            self.detach(item)
        else:
            self._check_capacity(sum(1 for _ in item.walk()))
        if index is None:
            container.children.append(item)
        else:
            container.children.insert(index, item)
        self.structure_changed = True

    def swap_slots(self, a: int, b: int):
        self.slots[a], self.slots[b] = self.slots[b], self.slots[a]

    # -- serialisation ---------------------------------------------------------
    def _in_place_possible(self) -> bool:
        if self.structure_changed:
            return False
        if not self.consistent:
            return True
        return all(it.orig_index is not None for it, _ in self.walk())

    def serialize(self, header: bytearray) -> bytes:
        """Return the record bytes; updates count/head/slot words in ``header``."""
        if self._in_place_possible():
            out = bytearray()
            for r in self.records:
                out += struct.pack("<4H", r.w0, r.w1, r.w2, r.w3)
            for k in range(O.NUM_SLOTS):
                it = self.slots[k]
                idx = it.orig_index if it is not None else 0
                struct.pack_into("<H", header, SLOTS_OFF + k * 2, (idx << 6) | self.slot_low_bits[k])
            return bytes(out) + self.tail

        self._require_consistent()
        order: list[InvItem] = [it for it, _ in self.walk()]
        if len(order) > MAX_RECORDS:
            raise InventoryError(f"too many objects ({len(order)} > {MAX_RECORDS})")
        index = {id(it): i + 1 for i, it in enumerate(order)}
        words = {id(it): [it.w0, it.w1, it.w2, it.w3] for it in order}

        def link_chain(items: list[InvItem]):
            for k, it in enumerate(items):
                nxt = index[id(items[k + 1])] if k + 1 < len(items) else 0
                w = words[id(it)]
                w[2] = (w[2] & 0x3F) | (nxt << 6)
                if it.children:
                    if it.is_quant:
                        raise InventoryError(f"{it!r} is a stack but holds other items")
                    w[3] = (w[3] & 0x3F) | (index[id(it.children[0])] << 6)
                    link_chain(it.children)
                elif not it.is_quant:
                    w[3] &= 0x3F

        link_chain(self.top)
        out = bytearray()
        for it in order:
            out += struct.pack("<4H", *words[id(it)])
        n = len(order)
        struct.pack_into("<H", header, COUNT_OFF, n + 1)
        head_word = struct.unpack_from("<H", header, HEAD_LINK_OFF)[0]
        struct.pack_into("<H", header, HEAD_LINK_OFF, (head_word & 0x3F) | ((1 if n else 0) << 6))
        for k in range(O.NUM_SLOTS):
            it = self.slots[k]
            idx = index.get(id(it), 0) if it is not None else 0
            struct.pack_into("<H", header, SLOTS_OFF + k * 2, (idx << 6) | self.slot_low_bits[k])
        return bytes(out)
