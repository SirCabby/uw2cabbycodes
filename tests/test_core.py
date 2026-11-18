"""Core-library tests. Run:  python3 -m unittest discover -s tests

Uses real save games (read-only) from the folder named by $UW2_SAVES - by
default the folder above the project - including the 1993 "super character"
archive uw2super.exe if it is there, and the game data from $UW2_GAME or found
next to the saves. Tests that need missing files are skipped. The Makefile sets
both variables from config.mk.
"""

import os
import shutil
import struct
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
SAVES_ROOT = os.environ.get("UW2_SAVES") or os.path.dirname(PROJECT)
sys.path.insert(0, PROJECT)

from uw2save import crypto, objects as O                      # noqa: E402
from uw2save.gamedata import GameData, discover_source, probe_path  # noqa: E402
from uw2save.inventory import InvItem, Inventory, InventoryError  # noqa: E402
from uw2save.playerdat import PlayerDat                         # noqa: E402
from uw2save.savegame import SaveSlot, find_save_root, list_slot_dirs  # noqa: E402

SUPER_ZIP = os.path.join(SAVES_ROOT, "uw2super.exe")


def real_saves():
    root = find_save_root(SAVES_ROOT)
    out = {}
    if root:
        for d in list_slot_dirs(root):
            with open(os.path.join(d, "PLAYER.DAT"), "rb") as fh:
                out[os.path.basename(d)] = fh.read()
    if os.path.isfile(SUPER_ZIP):
        out["super"] = zipfile.ZipFile(SUPER_ZIP).read("PLAYER.DAT")
    return out


SAVES = real_saves()
_GD = None


def gamedata():
    global _GD
    if _GD is None:
        game = os.environ.get("UW2_GAME")
        src = probe_path(game) if game else discover_source(SAVES_ROOT)
        _GD = GameData.from_source(src) if src else None
    return _GD


class CryptoTests(unittest.TestCase):
    def test_magic_array_matches_spec_example(self):
        # example table from the Underworld Adventures format spec, seed 0x98
        expected = bytes.fromhex("dcabb1b7bd8dc925d5db94e741f36e9b"
                                 "050b1117a2b7292f6aa941470053b05f")
        self.assertEqual(bytes(crypto.magic_array(0x98)[:32]), expected)

    def test_symmetric(self):
        plain = bytes(range(256)) * 4
        plain = plain[:crypto.ENC_LEN]
        for seed in (0, 0x55, 0xE0, 0xFF):
            self.assertEqual(crypto.decrypt(crypto.encrypt(plain, seed), seed), plain)


@unittest.skipUnless(SAVES, "no save games found")
class RoundTripTests(unittest.TestCase):
    def test_unmodified_saves_are_byte_identical(self):
        for name, raw in SAVES.items():
            with self.subTest(save=name):
                pd = PlayerDat(raw)
                self.assertEqual(pd.to_bytes(), raw)
                self.assertFalse(pd.is_modified())

    def test_rebuilt_inventory_matches_game_layout(self):
        """Re-serialising the tree must give exactly what the game wrote."""
        for name, raw in SAVES.items():
            with self.subTest(save=name):
                pd = PlayerDat(raw)
                self.assertTrue(pd.inventory.consistent, pd.inventory.problems)
                pd.inventory.structure_changed = True
                self.assertEqual(pd.to_bytes(), raw)

    def test_invariants(self):
        for name, raw in SAVES.items():
            with self.subTest(save=name):
                pd = PlayerDat(raw)
                self.assertEqual(raw[0], crypto.seed_for_name(pd.data[1]))
                self.assertTrue(pd.looks_valid())
                self.assertEqual(pd.get("max_weight"), pd.formula_max_weight())
                self.assertEqual(pd.get("max_hp"), pd.formula_max_hp())
                self.assertEqual(pd.get("max_mana"), pd.formula_max_mana())
                n = (len(raw) - 0x3E3) // 8
                self.assertEqual(struct.unpack_from("<H", raw, 0x37E)[0], n + 1)
                self.assertEqual(len(pd.inventory), n)


@unittest.skipUnless("super" in SAVES, "uw2super.exe not found")
class SuperSaveTests(unittest.TestCase):
    def setUp(self):
        self.pd = PlayerDat(SAVES["super"])

    def test_fields(self):
        pd = self.pd
        self.assertEqual(pd.name, "David")
        self.assertEqual([pd.get(k) for k in ("str", "dex", "int")], [21, 16, 23])
        self.assertEqual(pd.get("level"), 15)
        self.assertEqual((pd.get("hp"), pd.get("max_hp")), (68, 93))
        self.assertEqual((pd.get("mana"), pd.get("max_mana")), (69, 89))
        self.assertEqual(pd.get("exp"), 94675)
        self.assertEqual(pd.get("skill_sword"), 30)
        self.assertEqual(O.CLASS_NAMES[pd.get("char_class")], "Paladin")
        self.assertTrue(all(pd.has_rune(i) for i in range(24)))
        self.assertEqual(pd.rune_shelf(), [O.RUNE_NONE] * 3)
        self.assertEqual(pd.location(), "Britannia, level 1")

    def test_set_and_reread(self):
        pd = self.pd
        pd.set("str", 30)
        pd.set("skill_axe", 25)
        pd.set("exp", 120000)
        pd.set_rune(5, False)
        pd.set_rune_shelf([21, 17, 15])
        again = PlayerDat(pd.to_bytes())
        self.assertEqual(again.get("str"), 30)
        self.assertEqual(again.get("skill_axe"), 25)
        self.assertEqual(again.get("exp"), 120000)
        self.assertFalse(again.has_rune(5))
        self.assertTrue(again.has_rune(4))
        self.assertEqual(again.rune_shelf(), [21, 17, 15])
        self.assertEqual(again.get("rune_shelf_count"), 3)
        self.assertEqual(again.name, "David")
        # everything outside the touched bytes is unchanged
        changed = [i for i in range(len(again.data)) if again.data[i] != PlayerDat(SAVES["super"]).data[i]]
        self.assertTrue(set(changed) <= {0x1F, 0x26, 0x4F, 0x50, 0x51, 0x52, 0x45, 0x48, 0x49, 0x4A, 0x62})

    def test_rename_changes_seed(self):
        pd = self.pd
        pd.name = "Zed"
        raw = pd.to_bytes()
        self.assertEqual(raw[0], 0xAA ^ ord("Z"))
        again = PlayerDat(raw)
        self.assertEqual(again.name, "Zed")
        self.assertEqual(again.get("str"), 21)
        with self.assertRaises(ValueError):
            pd.name = "x" * 14
        pd.name = "Dan"                       # same first letter keeps the seed
        self.assertEqual(pd.to_bytes()[0], SAVES["super"][0])

    def test_value_range_checks(self):
        with self.assertRaises(ValueError):
            self.pd.set("level", 17)
        with self.assertRaises(ValueError):
            self.pd.set("str", 256)

    def test_inventory_structure(self):
        inv = self.pd.inventory
        self.assertTrue(inv.consistent)
        helm = inv.slots[O.SLOT_HELM]
        self.assertEqual(helm.item_id, 0x2E)
        keyring = inv.slots[O.SLOT_LSHOULDER]
        self.assertEqual(keyring.item_id, 0x8C)
        self.assertEqual(len(keyring.children), 18)
        wand = inv.slots[O.FIRST_PACK_SLOT]
        self.assertEqual(wand.item_id, 0x98)
        self.assertEqual(wand.children[0].item_id, 0x120)

    def test_add_item_to_pack_and_container(self):
        pd = self.pd
        inv = pd.inventory
        n0 = len(inv)
        inv.slots[O.FIRST_PACK_SLOT + 7] = None     # empty "Pack 8" (bedroll) for the test
        bedroll = [t for t in inv.top if t.item_id == 0x121][0]
        inv.top.remove(bedroll)
        inv.structure_changed = True
        ruby = InvItem.new(0xA2, quantity=5)
        inv.place_in_slot(ruby, O.FIRST_PACK_SLOT + 7)
        pack = [t for t in inv.top if t.item_id == 0x82][0]
        apple = InvItem.new(0xB3, quantity=2)
        inv.put_into(apple, pack)
        raw = pd.to_bytes()
        again = PlayerDat(raw)
        self.assertTrue(again.inventory.consistent, again.inventory.problems)
        self.assertEqual(len(again.inventory), n0 - 1 + 2)
        it = again.inventory.slots[O.FIRST_PACK_SLOT + 7]
        self.assertEqual((it.item_id, it.quantity), (0xA2, 5))
        pack2 = [t for t in again.inventory.top if t.item_id == 0x82][0]
        self.assertEqual(pack2.children[-1].item_id, 0xB3)
        self.assertEqual(struct.unpack_from("<H", raw, 0x37E)[0], len(again.inventory) + 1)
        # the game always writes records in depth-first order; so must we
        again.inventory.structure_changed = True
        self.assertEqual(again.to_bytes(), raw)

    def test_delete_and_move(self):
        pd = self.pd
        inv = pd.inventory
        keyring = inv.slots[O.SLOT_LSHOULDER]
        first_key = keyring.children[0]
        inv.delete(first_key)
        lantern = inv.slots[O.SLOT_RSHOULDER]
        pack = [t for t in inv.top if t.item_id == 0x82][0]
        inv.put_into(lantern, pack)
        self.assertIsNone(inv.slots[O.SLOT_RSHOULDER])
        again = PlayerDat(pd.to_bytes())
        self.assertTrue(again.inventory.consistent, again.inventory.problems)
        self.assertEqual(len(again.inventory.slots[O.SLOT_LSHOULDER].children), 17)
        self.assertIsNone(again.inventory.slots[O.SLOT_RSHOULDER])
        pack2 = [t for t in again.inventory.top if t.item_id == 0x82][0]
        self.assertEqual(pack2.children[-1].item_id, 0x94)

    def test_guards(self):
        inv = self.pd.inventory
        pack = [t for t in inv.top if t.item_id == 0x82][0]
        with self.assertRaises(InventoryError):
            inv.put_into(pack, pack)
        with self.assertRaises(InventoryError):
            pack.set_quantity(3)
        with self.assertRaises(InventoryError):
            inv.place_in_slot(InvItem.new(0xA0), O.SLOT_HELM)   # occupied


@unittest.skipUnless("super" in SAVES, "uw2super.exe not found")
class GameDataTests(unittest.TestCase):
    def setUp(self):
        self.gd = gamedata()
        if self.gd is None:
            self.skipTest("game data not found")
        self.pd = PlayerDat(SAVES["super"])

    def test_names_and_weights(self):
        gd = self.gd
        self.assertEqual(gd.item_name(0x2E), "helmet")
        self.assertEqual(gd.item_name(0x23, 2), "pairs of leather leggings")
        self.assertEqual(gd.mass(0x22), 80)
        self.assertEqual(gd.class_name(5), "Paladin")
        self.assertEqual(gd.armour_category(0x2E), 8)

    def test_enchantments(self):
        gd, inv = self.gd, self.pd.inventory
        self.assertEqual(gd.enchantment_name(inv.slots[O.SLOT_HELM]), "Unsurpassed Protection")
        self.assertEqual(gd.enchantment_name(inv.slots[O.SLOT_RHAND]), "Stone Strike")
        self.assertEqual(gd.enchantment_name(inv.slots[O.SLOT_RRING]), "Regeneration")
        self.assertEqual(gd.enchantment_name(inv.slots[O.FIRST_PACK_SLOT]), "Acid Spit")   # wand
        names = dict(gd.enchantment_options(0x05, False))
        self.assertIn("Great Accuracy", names)
        names = dict(gd.enchantment_options(0x120, True))
        self.assertEqual(names["Create Food"], 0)
        self.assertEqual(names["Acid Spit"], 72)

    def test_icons(self):
        icon = self.gd.icon(0x2E)
        self.assertIsNotNone(icon)
        self.assertEqual(len(icon.rgba), icon.width * icon.height * 4)

    def test_builtin_matches_game(self):
        try:
            import uw2save.builtin_data  # noqa: F401
        except ImportError:
            self.skipTest("built-in tables not generated (make builtin)")
        b = GameData.builtin()
        for i in range(512):
            self.assertEqual(b.item_name(i), self.gd.item_name(i))
            self.assertEqual(b.mass(i), self.gd.mass(i))

    def test_weight_of_fresh_game_matches(self):
        """Computed weight equals the stored weight for saves without drift."""
        for name, raw in SAVES.items():
            pd = PlayerDat(raw)
            total = sum(self.gd.mass(it.item_id) * it.quantity for it in pd.inventory.all_items())
            if name == "SAVE1" and pd.get("level") == 1:
                self.assertEqual(total, pd.get("weight"))


@unittest.skipUnless(list_slot_dirs(find_save_root(SAVES_ROOT) or ""), "no save slots found")
class SlotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="uw2editor-test-")
        root = find_save_root(SAVES_ROOT)
        src = list_slot_dirs(root)[0]
        self.slot_dir = os.path.join(self.tmp, "SAVE3")
        shutil.copytree(src, self.slot_dir)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_save_backup_restore(self):
        slot = SaveSlot(self.slot_dir)
        self.assertFalse(slot.modified)
        before = slot.player.original
        slot.player.set("skill_lore", 29)
        slot.desc = "Edited by test"
        self.assertTrue(slot.modified)
        backup = slot.save()
        self.assertTrue(os.path.isfile(os.path.join(backup, "PLAYER.DAT")))
        with open(os.path.join(backup, "PLAYER.DAT"), "rb") as fh:
            self.assertEqual(fh.read(), before)
        fresh = SaveSlot(self.slot_dir)
        self.assertEqual(fresh.player.get("skill_lore"), 29)
        self.assertEqual(fresh.desc, "Edited by test")
        self.assertFalse(fresh.modified)
        fresh.restore(backup)
        self.assertEqual(fresh.player.original, before)
        self.assertFalse(any(n.endswith(".tmp-uw2editor") for n in os.listdir(self.slot_dir)))


if __name__ == "__main__":
    unittest.main()
