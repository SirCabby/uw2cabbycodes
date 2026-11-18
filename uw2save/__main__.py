"""Command-line interface:  python3 -m uw2save COMMAND ...

  list  [PATH]                  list the save slots
  show  SLOT                    print the character and inventory
  set   SLOT key=value ...      change fields (backup is made first)
  check [PATH]                  verify that every save reads and writes back identically
  fields                        list the field names usable with "set"

SLOT may be a slot folder (e.g. ../SAVE1) or a PLAYER.DAT path.
"""

from __future__ import annotations

import os
import sys

from . import objects as O
from .gamedata import GameData
from .playerdat import FIELDS, PlayerDat
from .savegame import SaveSlot, find_save_root, list_slot_dirs


def _slot(path: str) -> SaveSlot:
    if os.path.isfile(path):
        path = os.path.dirname(path)
    return SaveSlot(path)


def _root(args) -> str:
    root = find_save_root(args[0] if args else os.getcwd())
    if not root:
        sys.exit("no SAVE1..SAVE4 folders found; pass the game's save folder")
    return root


def cmd_list(args):
    root = _root(args)
    print(f"Save folder: {root}")
    for d in list_slot_dirs(root):
        s = SaveSlot(d)
        print(f"  {s.folder:6} {s.desc!r:32} {s.player.summary()}")


def cmd_show(args):
    if not args:
        sys.exit("usage: show SLOT")
    s = _slot(args[0])
    pd = s.player
    gd = GameData.load(search_from=s.path)
    print(f"{s.folder}: {s.desc!r}")
    print(f"  {pd.name} - level {pd.get('level')} {gd.class_name(pd.get('char_class'))}, {pd.location()}")
    print(f"  STR {pd.get('str')}  DEX {pd.get('dex')}  INT {pd.get('int')}   "
          f"HP {pd.get('hp')}/{pd.get('max_hp')}  Mana {pd.get('mana')}/{pd.get('max_mana')}")
    print(f"  Experience {pd.get('exp') / 10:.1f}   skill points {pd.get('skill_points')}")
    print("  Skills: " + ", ".join(f"{n} {pd.get('skill_' + n.lower())}" for n in O.SKILL_NAMES))
    print("  Runes: " + " ".join(O.RUNE_NAMES[i] for i in range(24) if pd.has_rune(i)))
    print(f"  Carried weight {pd.get('weight') / 10:.1f} / {pd.get('max_weight') / 10:.1f} stones")
    print("  Inventory:")
    inv = pd.inventory
    for k, item in enumerate(inv.slots):
        if item is None:
            continue
        for it, depth in item.walk():
            label = O.SLOT_NAMES[k] if depth == 0 else ""
            ench = gd.enchantment_name(it)
            qty = f" x{it.quantity}" if it.has_quantity and it.quantity != 1 else ""
            print(f"    {label:15} {'  ' * depth}{gd.item_name(it.item_id, it.quantity)}{qty}"
                  f"{' of ' + ench if ench else ''}  (quality {it.quality})")
    for w in pd.warnings():
        print("  WARNING:", w)


def cmd_set(args):
    if len(args) < 2:
        sys.exit("usage: set SLOT key=value [key=value ...]")
    s = _slot(args[0])
    for pair in args[1:]:
        key, _, value = pair.partition("=")
        if key == "name":
            s.player.name = value
        elif key == "desc":
            s.desc = value
        elif key == "runes" and value == "all":
            for i in range(24):
                s.player.set_rune(i, True)
        elif key in FIELDS:
            s.player.set(key, int(value, 0))
        else:
            sys.exit(f"unknown field {key!r}; see 'fields'")
    if not s.modified:
        print("nothing changed")
        return
    backup = s.save()
    print(f"saved {s.player_path}\nbackup in {backup}")


def cmd_check(args):
    root = _root(args)
    ok = True
    for d in list_slot_dirs(root):
        s = SaveSlot(d)
        pd = s.player
        same = pd.to_bytes() == pd.original
        pd.inventory.structure_changed = True
        try:
            canon = PlayerDat(pd.to_bytes()).to_bytes() == pd.to_bytes()
        except Exception as e:  # noqa: BLE001
            canon = False
            print("   ", e)
        warnings = PlayerDat(pd.original).warnings()
        status = "OK" if same and canon and not warnings else "PROBLEM"
        ok &= status == "OK"
        print(f"{s.folder}: {status}  round-trip={same} rebuild={canon}  {pd.summary()}")
        for w in warnings:
            print("    ", w)
    sys.exit(0 if ok else 1)


def cmd_fields(_args):
    for k, f in FIELDS.items():
        print(f"  {k:22} {f.label} (0-{f.max_value})")
    print("  name                   character name\n  desc                   save description\n"
          "  runes=all              give every rune")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmds = {"list": cmd_list, "show": cmd_show, "set": cmd_set, "check": cmd_check, "fields": cmd_fields}
    if argv[0] not in cmds:
        sys.exit(f"unknown command {argv[0]!r}\n{__doc__}")
    cmds[argv[0]](argv[1:])


if __name__ == "__main__":
    main()
