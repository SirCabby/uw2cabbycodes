"""GUI tests, run headless (QT_QPA_PLATFORM=offscreen). Needs PySide6 or PyQt6.

Works on a temporary copy of the 1993 "super character" save from
uw2super.exe in $UW2_SAVES (default: the folder above the project), so real
saves are never touched.
"""

import os
import shutil
import sys
import tempfile
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
SAVES_ROOT = os.environ.get("UW2_SAVES") or os.path.dirname(PROJECT)
SUPER_ZIP = os.path.join(SAVES_ROOT, "uw2super.exe")
sys.path.insert(0, PROJECT)

try:
    from uw2gui.qt import QtCore, QtWidgets
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

from uw2save import objects as O                      # noqa: E402
from uw2save.gamedata import GameData, discover_source, probe_path  # noqa: E402
from uw2save.inventory import InvItem                  # noqa: E402
from uw2save.playerdat import PlayerDat, SKILL_KEYS    # noqa: E402

_APP = None


def app():
    global _APP
    if _APP is None:
        _APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    return _APP


@unittest.skipUnless(HAVE_QT, "Qt for Python not installed")
@unittest.skipUnless(os.path.isfile(SUPER_ZIP), "uw2super.exe not found")
class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app()
        game = os.environ.get("UW2_GAME")
        src = probe_path(game) if game else discover_source(SAVES_ROOT)
        cls.gd = GameData.from_source(src) if src else GameData.builtin()
        if not cls.gd.has_item_names:
            raise unittest.SkipTest("no game data or built-in tables for item names")

    def setUp(self):
        from uw2gui import app as A, theme
        theme.apply(app(), "dark")
        self.tmp = tempfile.mkdtemp(prefix="uw2editor-gui-")
        slot_dir = os.path.join(self.tmp, "SAVE1")
        os.makedirs(slot_dir)
        with zipfile.ZipFile(SUPER_ZIP) as z:
            z.extractall(slot_dir)
        self.settings = QtCore.QSettings(os.path.join(self.tmp, "test.ini"), QtCore.QSettings.Format.IniFormat)
        self.win = A.MainWindow(A.Context(self.gd), self.settings)
        self.assertTrue(self.win.open_root(self.tmp))
        self.slot = self.win.slot
        self.pd = self.slot.player
        # never block on dialogs during tests
        self._q, self._w = QtWidgets.QMessageBox.question, QtWidgets.QMessageBox.warning
        self.warnings = []
        QtWidgets.QMessageBox.question = staticmethod(lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Yes)
        QtWidgets.QMessageBox.warning = staticmethod(lambda *a, **k: self.warnings.append(a[2] if len(a) > 2 else a))

    def tearDown(self):
        QtWidgets.QMessageBox.question, QtWidgets.QMessageBox.warning = self._q, self._w
        self.win.slot = None
        self.win._loaded_slots.clear()
        self.win.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_loaded(self):
        self.assertEqual(self.win.h_title.text(), "David")
        self.assertEqual(self.win.slot_list.count(), 1)
        self.assertFalse(self.win.save_btn.isEnabled())

    def test_character_edits_and_derived_values(self):
        page = self.win.pages["character"]
        page.attrs["str"].setValue(30)
        self.assertEqual(self.pd.get("str"), 30)
        self.assertTrue(self.win.save_btn.isEnabled())
        self.assertFalse(page.derived_banner.isHidden())          # max weight / HP now differ
        page.recalculate_derived()
        self.assertEqual(self.pd.get("max_weight"), 300 + 13 * 30)
        self.assertEqual(self.pd.get("max_hp"), 30 + 30 * 15 // 5)
        self.assertTrue(page.derived_banner.isHidden())
        page.exp.setValue(9600)
        self.assertEqual(self.pd.get("exp"), 96000)
        self.assertFalse(page.exp_apply.isHidden())
        page.level_from_exp()
        self.assertEqual(self.pd.get("level"), 16)
        page.name.setText("Iolo")
        page.name.editingFinished.emit()
        self.assertEqual(self.pd.name, "Iolo")
        self.assertEqual(self.pd.to_bytes()[0], 0xAA ^ ord("I"))
        page.name.textEdited.emit("Shamino")          # typed, then saved without leaving the field
        self.assertEqual(self.pd.name, "Shamino")
        page.name.textEdited.emit("")                 # an empty name is never applied
        self.assertEqual(self.pd.name, "Shamino")

    def test_skills_and_runes(self):
        skills = self.win.pages["skills"]
        skills.all_value.setValue(25)
        skills.set_all()
        self.assertTrue(all(self.pd.get(k) == 25 for k in SKILL_KEYS))
        runes = self.win.pages["runes"]
        runes.buttons[0].setChecked(False)
        self.assertFalse(self.pd.has_rune(0))
        runes.shelf[1].setCurrentIndex(runes.shelf[1].findData(21))   # Vas in the middle slot
        self.assertEqual(self.pd.rune_shelf(), [21, O.RUNE_NONE, O.RUNE_NONE])  # packed left
        self.assertEqual(runes.shelf[0].currentData(), 21)

    def test_inventory_edit_add_delete_and_weight(self):
        page = self.win.pages["inventory"]
        inv = self.pd.inventory
        helm = inv.slots[O.SLOT_HELM]
        page._slot_clicked(O.SLOT_HELM)
        self.assertIs(page.editor.item, helm)
        self.assertEqual(page.editor.enchant.currentText(), "Unsurpassed Protection")
        page.editor.quality_spin.setValue(63)
        self.assertEqual(helm.quality, 63)
        idx = page.editor.enchant.findText("Minor Protection")
        page.editor.enchant.setCurrentIndex(idx)
        self.assertEqual(self.gd.enchantment_name(helm), "Minor Protection")

        stored0 = self.pd.get("weight")
        # free a pack slot, then add a stack of 3 apples there
        bedroll = inv.slots[O.FIRST_PACK_SLOT + 7]
        page._selected = bedroll
        page.delete()
        self.assertEqual(self.pd.get("weight"), stored0 - self.gd.mass(0x121))
        apples = InvItem.new(0xB3, quantity=3)
        self.assertTrue(page._place(apples, ("slot", O.FIRST_PACK_SLOT + 7)))
        page._after_change(True)
        self.assertEqual(self.pd.get("weight"), stored0 - self.gd.mass(0x121) + 3 * self.gd.mass(0xB3))
        page.select(apples)
        page.editor.quantity.setValue(5)
        self.assertEqual(apples.quantity, 5)
        page.fix_weight()
        self.assertEqual(self.pd.get("weight"), page.computed_weight())

        # wand: change spell and charges via the child spell object
        wand = inv.slots[O.FIRST_PACK_SLOT]
        page.select(wand)
        self.assertEqual(page.editor.enchant.currentText(), "Acid Spit")
        page.editor.enchant.setCurrentIndex(page.editor.enchant.findText("Create Food"))
        page.editor.charges.setValue(20)
        spell = wand.children[0]
        self.assertEqual((spell.special, spell.quality), (0, 20))

        again = PlayerDat(self.pd.to_bytes())
        self.assertTrue(again.inventory.consistent, again.inventory.problems)
        self.assertEqual(again.inventory.slots[O.FIRST_PACK_SLOT + 7].quantity, 5)

    def _with_picker(self, search, quantity=1, dest_text=None):
        """Make ItemPicker.exec pick the first item matching ``search`` instead of blocking."""
        from uw2gui import page_inventory as PI

        def fake_exec(dlg):
            dlg.search.setText(search)
            dlg.quantity.setValue(quantity)
            if dest_text is not None:
                dlg.dest.setCurrentIndex(dlg.dest.findText(dest_text))
            return 1

        orig = PI.ItemPicker.exec
        PI.ItemPicker.exec = fake_exec
        return lambda: setattr(PI.ItemPicker, "exec", orig)

    def test_add_item_dialog_flows(self):
        page = self.win.pages["inventory"]
        inv = self.pd.inventory
        page._selected = inv.slots[O.FIRST_PACK_SLOT + 7]          # free "Pack 8"
        page.delete()
        undo = self._with_picker("apple", quantity=4)
        try:
            page.add_item()                                        # default: the free pack slot
        finally:
            undo()
        apples = inv.slots[O.FIRST_PACK_SLOT + 7]
        self.assertEqual((apples.item_id, apples.quantity), (0xB3, 4))
        self.assertIs(page.editor.item, apples)

        pack = [t for t in inv.top if t.item_id == 0x82][0]
        n = len(pack.children)
        page.select(pack)
        undo = self._with_picker("0x3", quantity=2)               # daggers never stack
        try:
            page.add_item()                                        # default: into the selected bag
        finally:
            undo()
        self.assertEqual(len(pack.children), n + 2)
        self.assertTrue(all(c.item_id == 0x03 and not c.is_quant for c in pack.children[-2:]))
        again = PlayerDat(self.pd.to_bytes())
        self.assertTrue(again.inventory.consistent, again.inventory.problems)

    def test_change_type_respects_slots(self):
        page = self.win.pages["inventory"]
        helm = self.pd.inventory.slots[O.SLOT_HELM]
        undo = self._with_picker("chain cowl")
        try:
            page.change_type(helm)
        finally:
            undo()
        self.assertEqual(helm.item_id, 0x2D)
        undo = self._with_picker("longsword")
        try:
            page.change_type(helm)                                 # a sword cannot be worn as a helm
        finally:
            undo()
        self.assertEqual(helm.item_id, 0x2D)
        self.assertTrue(self.warnings)

    def test_item_picker_search(self):
        from uw2gui.dialogs import ItemPicker
        dlg = ItemPicker(self.win.ctx, self.win)
        dlg.search.setText("longsword")
        visible = [dlg.list.item(i).data(QtCore.Qt.ItemDataRole.UserRole)
                   for i in range(dlg.list.count()) if not dlg.list.item(i).isHidden()]
        self.assertEqual(visible, [0x05])
        self.assertEqual(dlg.selected_id(), 0x05)
        dlg.search.setText("0x8f")
        self.assertEqual(dlg.selected_id(), 0x8F)
        dlg.close()

    def test_item_picker_greys_out_slots_that_do_not_fit(self):
        from uw2gui.dialogs import ItemPicker
        dests = [("Helm (empty)", ("slot", O.SLOT_HELM)), ("Pack 8 (empty)", ("slot", O.FIRST_PACK_SLOT + 7))]
        dlg = ItemPicker(self.win.ctx, self.win, destinations=dests, default_dest=dests[0][1],
                         fits=lambda iid, d: self.gd.fits_slot(iid, d[1]))
        dlg.search.setText("chain cowl")
        self.assertEqual(dlg.destination(), ("slot", O.SLOT_HELM))
        dlg.search.setText("longsword")                       # a sword cannot be worn as a helm
        self.assertFalse(dlg.dest.model().item(0).isEnabled())
        self.assertEqual(dlg.destination(), ("slot", O.FIRST_PACK_SLOT + 7))
        dlg.close()

    def test_save_writes_file_and_backup(self):
        self.win.pages["character"].attrs["dex"].setValue(28)
        self.win.desc.setText("Edited")
        self.win._desc_edited("Edited")
        self.win.save()
        path = self.slot.player_path
        with open(path, "rb") as fh:
            disk = PlayerDat(fh.read())
        self.assertEqual(disk.get("dex"), 28)
        with open(self.slot.desc_path, "rb") as fh:
            self.assertEqual(fh.read(), b"Edited")
        backups = self.slot.list_backups()
        self.assertEqual(len(backups), 1)
        with open(os.path.join(backups[0], "PLAYER.DAT"), "rb") as fh:
            self.assertEqual(PlayerDat(fh.read()).get("dex"), 16)
        self.assertFalse(self.win.save_btn.isEnabled())


if __name__ == "__main__":
    unittest.main()
