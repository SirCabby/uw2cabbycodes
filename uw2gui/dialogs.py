"""Dialogs: item picker / add item, backups, about."""

from __future__ import annotations

import datetime as _dt
import os
from typing import Optional

from uw2save import objects as O

from .qt import QtCore, QtGui, QtWidgets, Qt
from .widgets import Combo, SpinBox, button, label

CATEGORIES = [
    ("Weapons", [(0x00, 0x0E), (0x10, 0x12), (0x18, 0x1A), (0x1F, 0x1F)]),
    ("Armour and clothing", [(0x20, 0x34)]),
    ("Rings and shields", [(0x35, 0x3F)]),
    ("Containers", [(0x80, 0x8F)]),
    ("Light sources", [(0x90, 0x97)]),
    ("Wands", [(0x98, 0x9F)]),
    ("Treasure", [(0xA0, 0xAF)]),
    ("Food and drink", [(0xB0, 0xBF)]),
    ("Junk and scenery", [(0xC0, 0xDF)]),
    ("Runes and potions", [(0xE0, 0xFF)]),
    ("Keys", [(0x100, 0x10F)]),
    ("Quest items", [(0x110, 0x11F)]),
    ("Tools and misc", [(0x120, 0x12F)]),
    ("Books, scrolls, maps", [(0x130, 0x13F)]),
]
ALL_RANGE = [(0, 0x1FF)]


def category_of(item_id: int) -> str:
    for name, ranges in CATEGORIES:
        if any(a <= item_id <= b for a, b in ranges):
            return name
    return "Other objects"


class ItemPicker(QtWidgets.QDialog):
    """Pick an object type; in 'add' mode also choose amount, quality and destination."""

    def __init__(self, ctx, parent=None, *, title="Choose an item", current: Optional[int] = None,
                 destinations: Optional[list[tuple[str, object]]] = None, default_dest=None, fits=None):
        super().__init__(parent)
        self.ctx = ctx
        self._fits = fits
        self.setWindowTitle(title)
        self.resize(820, 600)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(10)

        top = QtWidgets.QHBoxLayout()
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search items by name or number (e.g. sword, 0x5f)...")
        self.search.setClearButtonEnabled(True)
        self.category = Combo([("All carryable items", None)] + [(n, n) for n, _ in CATEGORIES] +
                              [("Other objects (creatures, doors, traps...)", "Other objects")])
        self.category.setMinimumWidth(230)
        top.addWidget(self.search, 1)
        top.addWidget(self.category)
        lay.addLayout(top)

        self.list = QtWidgets.QListWidget()
        self.list.setViewMode(QtWidgets.QListView.ViewMode.IconMode)
        self.list.setResizeMode(QtWidgets.QListView.ResizeMode.Adjust)
        self.list.setMovement(QtWidgets.QListView.Movement.Static)
        self.list.setIconSize(QtCore.QSize(32, 32))
        self.list.setGridSize(QtCore.QSize(108, 78))
        self.list.setWordWrap(True)
        self.list.setUniformItemSizes(True)
        self.list.setSpacing(4)
        lay.addWidget(self.list, 1)

        self.info = label("", "dim")
        lay.addWidget(self.info)

        self.add_mode = destinations is not None
        form = QtWidgets.QHBoxLayout()
        self.quantity = SpinBox(1, 511)
        self.quantity.setValue(1)
        self.quality = SpinBox(0, 63)
        self.quality.setValue(40)
        self._dests = list(destinations or [])
        self.dest = Combo([(text, i) for i, (text, _) in enumerate(self._dests)])
        self._preferred = 0                    # the default or the user's own choice
        for i, (_, d) in enumerate(self._dests):
            if d is default_dest or d == default_dest:
                self.dest.setCurrentIndex(i)
                self._preferred = i
                break
        self.dest.activated.connect(lambda i: setattr(self, "_preferred", i))
        if self.add_mode:
            form.addWidget(label("Quantity"))
            form.addWidget(self.quantity)
            form.addSpacing(12)
            form.addWidget(label("Quality"))
            form.addWidget(self.quality)
            form.addSpacing(12)
            form.addWidget(label("Put it in"))
            form.addWidget(self.dest, 1)
        else:
            form.addStretch(1)
        self.buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("Add" if self.add_mode else "Choose")
        form.addWidget(self.buttons)
        lay.addLayout(form)

        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.list.itemDoubleClicked.connect(lambda _: self.accept())
        self.list.currentItemChanged.connect(self._update_info)
        self.search.textChanged.connect(self._filter)
        self.category.currentIndexChanged.connect(self._filter)

        gd = ctx.gd
        for item_id in range(0x200):
            name = gd.item_name(item_id)
            if gd.has_item_names and not gd.names[item_id]:
                continue                     # unused object number
            it = QtWidgets.QListWidgetItem(ctx.icons.icon(item_id, 32), name)
            it.setData(Qt.ItemDataRole.UserRole, item_id)
            it.setToolTip(f"{name}\nobject {item_id:#05x} - {category_of(item_id)}\n"
                          f"weight {gd.mass(item_id) / 10:.1f} stones")
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            self.list.addItem(it)
        self._filter()
        if current is not None:
            self.category.set_data_silently(None if gd.can_pick_up(current) else "Other objects")
            self._filter()
            for i in range(self.list.count()):
                if self.list.item(i).data(Qt.ItemDataRole.UserRole) == current:
                    self.list.setCurrentRow(i)
                    self.list.scrollToItem(self.list.item(i))
                    break
        self.search.setFocus()

    def _matches(self, item_id: int, text: str, cat) -> bool:
        gd = self.ctx.gd
        if cat is None:
            if not gd.can_pick_up(item_id) or O.is_npc(item_id) or item_id >= 0x140:
                return False
        elif category_of(item_id) != cat:
            return False
        if not text:
            return True
        text = text.lower()
        if text.startswith("0x"):
            try:
                return item_id == int(text, 16)
            except ValueError:
                return False
        if text.isdigit():
            return item_id == int(text)
        return text in gd.item_name(item_id).lower() or text in gd.item_name(item_id, 2).lower()

    def _filter(self):
        text = self.search.text().strip()
        cat = self.category.currentData()
        first = None
        for i in range(self.list.count()):
            it = self.list.item(i)
            hide = not self._matches(it.data(Qt.ItemDataRole.UserRole), text, cat)
            it.setHidden(hide)
            if not hide and first is None:
                first = it
        cur = self.list.currentItem()
        if (cur is None or cur.isHidden()) and first is not None:
            self.list.setCurrentItem(first)

    def _update_info(self, cur, _prev=None):
        if cur is None:
            self.info.setText("")
            return
        item_id = cur.data(Qt.ItemDataRole.UserRole)
        gd = self.ctx.gd
        extra = ""
        if O.is_container(item_id):
            cap = gd.container_info(item_id)
            if cap:
                extra = f" - holds {cap[0] / 10:.1f} stones"
        warn = "" if gd.can_pick_up(item_id) else "  (the game does not normally let you carry this)"
        self.info.setText(f"{gd.item_name(item_id)} - object {item_id:#05x} - {category_of(item_id)} - "
                          f"{gd.mass(item_id) / 10:.1f} stones{extra}{warn}")
        self._update_destinations(item_id)

    def _update_destinations(self, item_id: int):
        """Grey out slots the chosen item cannot go in (e.g. a sword as a helm)."""
        if self._fits is None or not self._dests:
            return
        model = self.dest.model()
        ok = [bool(self._fits(item_id, d)) for _, d in self._dests]
        for i, good in enumerate(ok):
            it = model.item(i) if hasattr(model, "item") else None
            if it is not None:
                it.setEnabled(good)
        if 0 <= self._preferred < len(ok) and ok[self._preferred]:
            self.dest.setCurrentIndex(self._preferred)
        elif not ok[self.dest.currentIndex()]:
            first = next((i for i, good in enumerate(ok) if good), None)
            if first is not None:
                self.dest.setCurrentIndex(first)

    def selected_id(self) -> Optional[int]:
        cur = self.list.currentItem()
        if cur is None or cur.isHidden():
            return None
        return cur.data(Qt.ItemDataRole.UserRole)

    def destination(self):
        idx = self.dest.currentData()
        return self._dests[idx][1] if idx is not None and 0 <= idx < len(self._dests) else None

    def accept(self):
        if self.selected_id() is None:
            return
        super().accept()


class BackupsDialog(QtWidgets.QDialog):
    def __init__(self, slot, parent=None):
        super().__init__(parent)
        self.slot = slot
        self.chosen = None
        self.setWindowTitle(f"Backups of {slot.folder}")
        self.resize(560, 420)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(label(f"Backups are made automatically every time the editor saves.<br>"
                            f"<span style='opacity:.7'>{slot.backup_root}</span>", wrap=True))
        self.list = QtWidgets.QListWidget()
        lay.addWidget(self.list, 1)
        for path in slot.list_backups():
            name = os.path.basename(path)
            try:
                when = _dt.datetime.strptime(name[:15], "%Y%m%d-%H%M%S").strftime("%d %b %Y  %H:%M:%S")
            except ValueError:
                when = name
            files = ", ".join(sorted(os.listdir(path)))
            it = QtWidgets.QListWidgetItem(f"{when}    ({files})")
            it.setData(Qt.ItemDataRole.UserRole, path)
            self.list.addItem(it)
        if self.list.count() == 0:
            it = QtWidgets.QListWidgetItem("No backups yet.")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(it)
        else:
            self.list.setCurrentRow(0)
        row = QtWidgets.QHBoxLayout()
        open_btn = button("Open folder")
        open_btn.clicked.connect(self._open_folder)
        row.addWidget(open_btn)
        row.addStretch(1)
        restore = button("Restore selected", primary=True)
        restore.clicked.connect(self._restore)
        restore.setEnabled(bool(slot.list_backups()))
        close = button("Close")
        close.clicked.connect(self.reject)
        row.addWidget(restore)
        row.addWidget(close)
        lay.addLayout(row)

    def _open_folder(self):
        os.makedirs(self.slot.backup_root, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.slot.backup_root))

    def _restore(self):
        cur = self.list.currentItem()
        if cur is None or not cur.data(Qt.ItemDataRole.UserRole):
            return
        if QtWidgets.QMessageBox.question(
                self, "Restore backup",
                "Replace the save with this backup?\nThe current files are backed up first.") \
                != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        self.chosen = cur.data(Qt.ItemDataRole.UserRole)
        self.accept()


ABOUT = """
<h2>Ultima Underworld II Save Editor</h2>
<p>Edits the character, skills, runes and inventory in Ultima Underworld II:
Labyrinth of Worlds save games (SAVE1-SAVE4).</p>
<p><b>Safety:</b> every save is written atomically and the previous files are kept in
<i>uw2editor-backups</i> next to the save folders. Edit while the game is closed or at the
main menu, then load the slot in the game.</p>
<p><b>Thanks to</b> the people who worked the format out first: Robin W&ouml;hler (UW2EDIT 1.1,
1993, which cracked the PLAYER.DAT cipher), Dewi Morgan (the 1993 item editor), the Underworld
Adventures project (uw-formats.txt) and the UnderworldGodot engine.</p>
<p>Item names, weights and icons are read from your own copy of the game.</p>
"""
