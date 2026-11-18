"""Inventory page: paperdoll, item tree, item editor, weight."""

from __future__ import annotations

from typing import Optional

from uw2save import objects as O
from uw2save.inventory import InvItem, InventoryError

from . import theme
from .dialogs import ItemPicker, category_of
from .page_character import Page
from .qt import QtCore, QtGui, QtWidgets, Qt, Signal
from .widgets import Combo, SpinBox, banner, button, card, label, repolish, stones

PAPERDOLL = [  # (slot, row, column)
    (O.SLOT_HELM, 0, 1),
    (O.SLOT_RSHOULDER, 1, 0), (O.SLOT_CHEST, 1, 1), (O.SLOT_LSHOULDER, 1, 2),
    (O.SLOT_RHAND, 2, 0), (O.SLOT_GLOVES, 2, 1), (O.SLOT_LHAND, 2, 2),
    (O.SLOT_RRING, 3, 0), (O.SLOT_LEGS, 3, 1), (O.SLOT_LRING, 3, 2),
    (O.SLOT_BOOTS, 4, 1),
]
SHORT_SLOT = ["Helm", "Chest", "Gloves", "Legs", "Boots", "R. shoulder", "L. shoulder",
              "R. hand", "L. hand", "R. ring", "L. ring"] + [f"Pack {i}" for i in range(1, 9)]


def enchant_flag2_for(item_id: int) -> bool:
    """Encoding the game uses for new enchantments on this kind of item."""
    return item_id >= 0x40


def enchantable(item: InvItem) -> bool:
    i = item.item_id
    return i < 0x40 or item.enchanted or O.is_spell_object(i) or 0xE1 <= i <= 0xE7


def can_stack(item_id: int) -> bool:
    """Weapons, armour, rings and containers are never stacks in the game."""
    return not (item_id < 0x40 or O.is_container(item_id) or O.is_wand(item_id))


class SlotButton(QtWidgets.QWidget):
    clicked = Signal(int)

    def __init__(self, slot: int, parent=None):
        super().__init__(parent)
        self.slot = slot
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.btn = QtWidgets.QToolButton()
        self.btn.setProperty("role", "slot")
        self.btn.setCheckable(True)
        self.btn.setFixedSize(50, 50)
        self.btn.setIconSize(QtCore.QSize(40, 40))
        self.btn.clicked.connect(lambda: self.clicked.emit(self.slot))
        self.caption = label(SHORT_SLOT[slot], "hint")
        self.caption.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        f = self.caption.font()
        f.setPixelSize(10)
        self.caption.setFont(f)
        lay.addWidget(self.btn, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.caption)


class Paperdoll(QtWidgets.QWidget):
    slotClicked = Signal(int)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        box, g = card("Worn and held")
        g.setHorizontalSpacing(2)
        g.setVerticalSpacing(4)
        self.slots: dict[int, SlotButton] = {}
        for slot, r, c in PAPERDOLL:
            sb = SlotButton(slot)
            sb.clicked.connect(self.slotClicked)
            g.addWidget(sb, r, c, Qt.AlignmentFlag.AlignHCenter)
            self.slots[slot] = sb
        lay.addWidget(box)
        box, g = card("Backpack")
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(4)
        for k in range(8):
            slot = O.FIRST_PACK_SLOT + k
            sb = SlotButton(slot)
            sb.clicked.connect(self.slotClicked)
            g.addWidget(sb, k // 4, k % 4, Qt.AlignmentFlag.AlignHCenter)
            self.slots[slot] = sb
        lay.addWidget(box)

    def refresh(self, inv, selected_slot: Optional[int]):
        gd = self.ctx.gd
        for slot, sb in self.slots.items():
            item = inv.slots[slot]
            if item is None:
                sb.btn.setIcon(QtGui.QIcon())
                sb.btn.setToolTip(f"{O.SLOT_NAMES[slot]} (empty)")
            else:
                sb.btn.setIcon(self.ctx.icons.icon(item.item_id, 40))
                sb.btn.setToolTip(f"{O.SLOT_NAMES[slot]}: {describe(gd, item)}")
            sb.btn.setChecked(slot == selected_slot)


def describe(gd, item: InvItem) -> str:
    qty = item.quantity if item.has_quantity else 1
    name = gd.item_name(item.item_id, qty)
    if item.has_quantity and qty != 1:
        name = f"{qty} {name}"
    ench = gd.enchantment_name(item)
    if ench:
        name += " (cursed)" if ench == "cursed" else f" of {ench}"
    return name


def total_mass(gd, item: InvItem) -> int:
    return sum(gd.mass(it.item_id) * it.quantity for it, _ in item.walk())


class TreeItem(QtWidgets.QTreeWidgetItem):
    def __init__(self, inv_item: InvItem, slot: Optional[int]):
        super().__init__()
        self.inv = inv_item
        self.slot = slot


class ItemEditor(QtWidgets.QWidget):
    """Edits the fields of the selected inventory item."""

    edited = Signal(object, bool)          # item, structural change?
    changeTypeRequested = Signal(object)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.item: Optional[InvItem] = None
        self.inv = None
        self._loading = False
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        head = QtWidgets.QHBoxLayout()
        self.icon = QtWidgets.QLabel()
        self.icon.setFixedSize(64, 64)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        titles = QtWidgets.QVBoxLayout()
        self.title = label("", "section", True)
        f = self.title.font()
        f.setPointSizeF(f.pointSizeF() * 1.25)
        self.title.setFont(f)
        self.subtitle = label("", "dim", True)
        titles.addWidget(self.title)
        titles.addWidget(self.subtitle)
        titles.addStretch(1)
        head.addWidget(self.icon)
        head.addLayout(titles, 1)
        lay.addLayout(head)

        box, g = card("Item")
        self.form = g
        r = 0
        self.type_btn = button("Change type...")
        self.type_btn.clicked.connect(lambda: self.changeTypeRequested.emit(self.item))
        self.type_label = label()
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.type_label, 1)
        row.addWidget(self.type_btn)
        g.addWidget(label("Type"), r, 0)
        g.addLayout(row, r, 1)
        r += 1
        self.quality = QtWidgets.QSlider(Qt.Orientation.Horizontal)
        self.quality.setRange(0, 63)
        self.quality.wheelEvent = lambda e: e.ignore()
        self.quality_spin = SpinBox(0, 63)
        self.condition = label("", "dim")
        self.condition.setMinimumWidth(70)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.quality, 1)
        row.addWidget(self.quality_spin)
        row.addWidget(self.condition)
        g.addWidget(label("Quality"), r, 0)
        g.addLayout(row, r, 1)
        r += 1
        self.quantity = SpinBox(0, 511)
        self.quantity_note = label("", "hint", True)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.quantity)
        row.addWidget(self.quantity_note, 1)
        self.quantity_label = label("Quantity")
        g.addWidget(self.quantity_label, r, 0)
        g.addLayout(row, r, 1)
        r += 1
        self.enchant = Combo()
        self.enchant.setMaxVisibleItems(20)
        self.enchant_label = label("Enchantment")
        g.addWidget(self.enchant_label, r, 0)
        g.addWidget(self.enchant, r, 1)
        r += 1
        self.charges = SpinBox(0, 63)
        self.charges_label = label("Charges")
        g.addWidget(self.charges_label, r, 0)
        g.addWidget(self.charges, r, 1, Qt.AlignmentFlag.AlignLeft)
        r += 1
        self.special = SpinBox(0, 511)
        self.special_label = label("Special value")
        self.special.setToolTip("Meaning depends on the object: text number for books and scrolls, "
                                "map number for maps, and so on.")
        g.addWidget(self.special_label, r, 0)
        g.addWidget(self.special, r, 1, Qt.AlignmentFlag.AlignLeft)
        r += 1
        self.owner = SpinBox(0, 63)
        self.owner_label = label("Owner")
        g.addWidget(self.owner_label, r, 0)
        g.addWidget(self.owner, r, 1, Qt.AlignmentFlag.AlignLeft)
        r += 1
        self.identified = QtWidgets.QCheckBox("Identified")
        g.addWidget(self.identified, r, 1)
        r += 1
        g.setColumnStretch(1, 1)
        lay.addWidget(box)

        self.adv_toggle = button("Show advanced fields", flat=True)
        self.adv_toggle.clicked.connect(self._toggle_advanced)
        lay.addWidget(self.adv_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.adv, g = card("Advanced")
        self.flag_boxes = {}
        flags = [(9, "Flag bit 9"), (10, "Flag bit 10"), (11, "Spell-type enchantment"),
                 (12, "Enchanted"), (13, "Flag bit 13"), (14, "Invisible")]
        for k, (bit, text) in enumerate(flags):
            cb = QtWidgets.QCheckBox(text)
            cb.toggled.connect(lambda on, b=bit: self._set_flag(b, on))
            g.addWidget(cb, k // 2, k % 2)
            self.flag_boxes[bit] = cb
        self.raw = label("", "hint")
        self.raw.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        mono = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        self.raw.setFont(mono)
        g.addWidget(self.raw, 3, 0, 1, 2)
        lay.addWidget(self.adv)
        self.adv.hide()
        lay.addStretch(1)

        self.quality.valueChanged.connect(self.quality_spin.setValue)
        self.quality_spin.valueChanged.connect(self._quality_changed)
        self.quantity.valueChanged.connect(self._quantity_changed)
        self.enchant.currentIndexChanged.connect(self._enchant_changed)
        self.charges.valueChanged.connect(self._charges_changed)
        self.special.valueChanged.connect(self._special_changed)
        self.owner.valueChanged.connect(self._owner_changed)
        self.identified.toggled.connect(self._identified_changed)
        self.set_item(None, None)

    # -- helpers -------------------------------------------------------------------------
    def _toggle_advanced(self):
        vis = not self.adv.isVisible()
        self.adv.setVisible(vis)
        self.adv_toggle.setText("Hide advanced fields" if vis else "Show advanced fields")

    def _spell_child(self) -> Optional[InvItem]:
        if self.item is None:
            return None
        return next((c for c in self.item.children if O.is_spell_object(c.item_id)), None)

    def set_item(self, item: Optional[InvItem], inv):
        self.item, self.inv = item, inv
        self._loading = True
        try:
            self._populate()
        finally:
            self._loading = False

    def _populate(self):
        item, gd = self.item, self.ctx.gd
        widgets = [self.type_btn, self.quality, self.quality_spin, self.quantity, self.enchant,
                   self.charges, self.special, self.owner, self.identified] + list(self.flag_boxes.values())
        if item is None:
            self.title.setText("No item selected")
            self.subtitle.setText("Pick an item in the list or on the paperdoll.")
            self.icon.clear()
            for w in widgets:
                w.setEnabled(False)
            self.raw.setText("")
            self.type_label.setText("")
            self.condition.setText("")
            return
        for w in widgets:
            w.setEnabled(True)
        iid = item.item_id
        self.icon.setPixmap(self.ctx.icons.pixmap(iid, 64))
        self.title.setText(describe(gd, item))
        unit = gd.mass(iid)
        weight = total_mass(gd, item)
        self.subtitle.setText(f"{category_of(iid)} - object {iid:#05x} - weighs {stones(weight)} stones"
                              + (" with contents" if item.children else ""))
        self.type_label.setText(gd.item_name(iid))
        self.quality.setValue(item.quality)
        self.quality_spin.set_silently(item.quality)
        self.condition.setText(gd.condition(iid, item.quality))

        # quantity / special
        holds = bool(item.children) or O.is_container(iid)
        if item.has_quantity:
            self.quantity.setEnabled(True)
            self.quantity.set_silently(item.quantity)
            self.quantity_note.setText(f"{stones(unit)} stones each")
        else:
            self.quantity.set_silently(1)
            self.quantity.setEnabled(not holds and not item.enchanted and can_stack(iid)
                                     and item.special is None)
            if holds:
                self.quantity_note.setText("Holds other items, so it cannot be a stack.")
            elif not can_stack(iid):
                self.quantity_note.setText("Weapons and armour never stack.")
            elif item.special is not None:
                self.quantity_note.setText("Uses its special value instead of a quantity.")
            else:
                self.quantity_note.setText("Single item.")

        # enchantment
        spell = self._spell_child() if O.is_wand(iid) else None
        show_ench = enchantable(item) or O.is_wand(iid)
        self.enchant_label.setVisible(show_ench)
        self.enchant.setVisible(show_ench)
        self.enchant.blockSignals(True)
        self.enchant.clear()
        if show_ench:
            target = spell if O.is_wand(iid) else item
            flag2 = target.flag2 if (target is not None and target.enchanted) else enchant_flag2_for(
                0x120 if O.is_wand(iid) else iid)
            self.enchant.addItem("(none)", None)
            opts = gd.enchantment_options(0x120 if O.is_wand(iid) else iid, flag2)
            for text, value in opts:
                self.enchant.addItem(text, value)
            current = target.special if (target is not None and target.enchanted) else None
            if current is not None:
                idx = self.enchant.findData(current)
                if idx < 0:
                    name = gd.enchantment_name(item) or "unknown"
                    self.enchant.addItem(f"{name} (value {current})", current)
                    idx = self.enchant.count() - 1
                self.enchant.setCurrentIndex(idx)
            if item.has_quantity and item.quantity > 1:
                self.enchant.setEnabled(False)
                self.enchant.setToolTip("Split the stack first: a stack cannot also carry an enchantment.")
            else:
                self.enchant.setToolTip("")
        self.enchant.blockSignals(False)

        self.charges_label.setVisible(O.is_wand(iid))
        self.charges.setVisible(O.is_wand(iid))
        self.charges.setEnabled(spell is not None)
        self.charges.set_silently(spell.quality if spell is not None else 0)

        show_special = item.special is not None and not show_ench
        self.special_label.setVisible(show_special)
        self.special.setVisible(show_special)
        if show_special:
            self.special.set_silently(item.special)

        self.owner_label.setText("Key number" if O.is_key(iid) else "Owner")
        self.owner.setToolTip("Which lock this key opens." if O.is_key(iid)
                              else "Who the item belongs to (0 = nobody); taking owned items angers them.")
        self.owner.set_silently(item.owner)
        self.identified.blockSignals(True)
        self.identified.setChecked(item.identified)
        self.identified.blockSignals(False)
        for bit, cb in self.flag_boxes.items():
            cb.blockSignals(True)
            cb.setChecked(bool((item.w0 >> bit) & 1))
            cb.blockSignals(False)
        self.raw.setText(f"words {item.w0:04x} {item.w1:04x} {item.w2:04x} {item.w3:04x}   "
                         f"link {item.link}   quantity-flag {int(item.is_quant)}")

    def _emit(self, structural=False):
        if not self._loading and self.item is not None:
            self.edited.emit(self.item, structural)
            self._loading = True
            try:
                self._populate()
            finally:
                self._loading = False

    # -- edits -------------------------------------------------------------------------------
    def _quality_changed(self, v):
        if self._loading or self.item is None:
            return
        self.quality.blockSignals(True)
        self.quality.setValue(v)
        self.quality.blockSignals(False)
        if self.item.quality != v:
            self.item.quality = v
            self._emit()

    def _quantity_changed(self, v):
        if self._loading or self.item is None:
            return
        try:
            if v != self.item.quantity or not self.item.has_quantity:
                self.item.set_quantity(v)
                self._emit()
        except InventoryError as e:
            QtWidgets.QMessageBox.warning(self, "Quantity", str(e))

    def _enchant_changed(self, _idx):
        if self._loading or self.item is None:
            return
        value = self.enchant.currentData()
        item = self.item
        if O.is_wand(item.item_id):
            spell = self._spell_child()
            if value is None:
                if spell is not None:
                    try:
                        self.inv.delete(spell)
                    except InventoryError as e:
                        QtWidgets.QMessageBox.warning(self, "Wand", str(e))
                        self._emit()
                        return
                    self._emit(structural=True)
                return
            if spell is None:
                spell = InvItem.new(0x120, quality=10)
                spell.flag2 = True
                spell.enchanted = True
                spell.set_special(value)
                try:
                    self.inv.put_into(spell, item)
                except InventoryError as e:
                    QtWidgets.QMessageBox.warning(self, "Wand", str(e))
                    return
                self._emit(structural=True)
                return
            spell.set_special(value)
            spell.enchanted = True
            self._emit()
            return
        if value is None:
            item.enchanted = False
            item.flag2 = False
            if item.item_id < 0x40:
                item.is_quant = False
                item.link = 0
            else:
                item.set_quantity(1)
        else:
            if item.children:
                QtWidgets.QMessageBox.warning(self, "Enchantment",
                                              "Items that hold other items cannot be enchanted this way.")
                self._emit()
                return
            if not item.enchanted:
                item.flag2 = enchant_flag2_for(item.item_id)
            item.enchanted = True
            item.set_special(value)
        self._emit()

    def _charges_changed(self, v):
        spell = self._spell_child()
        if self._loading or spell is None:
            return
        spell.quality = v
        self._emit()

    def _special_changed(self, v):
        if self._loading or self.item is None or self.item.special is None:
            return
        self.item.set_special(v)
        self._emit()

    def _owner_changed(self, v):
        if self._loading or self.item is None:
            return
        self.item.owner = v
        self._emit()

    def _identified_changed(self, on):
        if self._loading or self.item is None:
            return
        self.item.identified = on
        self._emit()

    def _set_flag(self, bit, on):
        if self._loading or self.item is None:
            return
        self.item.w0 = (self.item.w0 | (1 << bit)) if on else (self.item.w0 & ~(1 << bit))
        self._emit()


class InventoryPage(Page):
    weightChanged = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self._computed = 0
        self._selected: Optional[InvItem] = None

        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)

        # left: paperdoll (scrolls on small screens)
        left = QtWidgets.QWidget()
        ll = QtWidgets.QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 4, 0)
        self.paperdoll = Paperdoll(ctx)
        self.paperdoll.slotClicked.connect(self._slot_clicked)
        ll.addWidget(self.paperdoll)
        ll.addStretch(1)
        lsa = QtWidgets.QScrollArea()
        lsa.setWidgetResizable(True)
        lsa.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        lsa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lsa.setWidget(left)
        lsa.setFixedWidth(240)
        root.addWidget(lsa)

        # weight row (under the item list)
        self.weight_bar = QtWidgets.QProgressBar()
        self.weight_bar.setTextVisible(True)
        self.weight_bar.setMinimumWidth(150)
        self.weight_text = label("", "hint", True)
        self.weight_fix = button("Match inventory", tip="Set the stored carried weight to the real total "
                                                        "of everything in the inventory.")
        self.weight_fix.clicked.connect(self.fix_weight)

        # middle: tree
        mid = QtWidgets.QVBoxLayout()
        self.problem_banner = banner("", warn=True)
        mid.addWidget(self.problem_banner)
        bar = QtWidgets.QHBoxLayout()
        self.b_add = button("Add item...", primary=True)
        self.b_dup = button("Duplicate")
        self.b_del = button("Delete")
        self.b_more = button("More")
        more = QtWidgets.QMenu(self)
        more.addAction("Identify everything", self.identify_all)
        more.addAction("Repair all weapons and armour", self.repair_all)
        more.addSeparator()
        more.addAction("Expand all", lambda: self.tree.expandAll())
        more.addAction("Collapse all", lambda: self.tree.collapseAll())
        self.b_more.setMenu(more)
        self.filter = QtWidgets.QLineEdit()
        self.filter.setPlaceholderText("Filter items...")
        self.filter.setClearButtonEnabled(True)
        for b in (self.b_add, self.b_dup, self.b_del, self.b_more):
            bar.addWidget(b)
        bar.addStretch(1)
        mid.addLayout(bar)
        mid.addWidget(self.filter)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Item", "Where", "Quality", "Weight"])
        self.tree.setIconSize(QtCore.QSize(32, 32))
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setIndentation(18)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        hdr = self.tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        for c in range(1, 4):
            hdr.setSectionResizeMode(c, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        mid.addWidget(self.tree, 1)
        wrow = QtWidgets.QHBoxLayout()
        wrow.addWidget(label("Carried"))
        wrow.addWidget(self.weight_bar, 1)
        wrow.addWidget(self.weight_fix)
        mid.addLayout(wrow)
        mid.addWidget(self.weight_text)
        mw = QtWidgets.QWidget()
        mw.setLayout(mid)

        # right: editor
        self.editor = ItemEditor(ctx)
        self.editor.edited.connect(self._item_edited)
        self.editor.changeTypeRequested.connect(self.change_type)
        ew = QtWidgets.QScrollArea()
        ew.setWidgetResizable(True)
        ew.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        ew.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        ew.setWidget(self.editor)
        ew.setMinimumWidth(300)

        split = QtWidgets.QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(mw)
        split.addWidget(ew)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setChildrenCollapsible(False)
        root.addWidget(split, 1)
        self.tree.viewport().installEventFilter(self)

        self.tree.currentItemChanged.connect(self._tree_selection)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.filter.textChanged.connect(self._apply_filter)
        self.b_add.clicked.connect(lambda: self.add_item())
        self.b_dup.clicked.connect(self.duplicate)
        self.b_del.clicked.connect(self.delete)

    def eventFilter(self, obj, event):
        if obj is self.tree.viewport() and event.type() == QtCore.QEvent.Type.Resize:
            narrow = obj.width() < 470            # the paperdoll already shows slots
            if self.tree.isColumnHidden(1) != narrow:
                self.tree.setColumnHidden(1, narrow)
        return super().eventFilter(obj, event)

    # -- loading / refresh ------------------------------------------------------------------------
    @property
    def inv(self):
        return self.pd.inventory

    def load(self, slot):
        super().load(slot)
        self._selected = None
        self._computed = self.computed_weight()
        problems = self.inv.problems
        if problems:
            self.problem_banner.label.setText(
                "<b>This inventory has an unusual structure</b> (" + "; ".join(problems[:3]) +
                "). Items can still be edited, but adding, moving and deleting are switched off "
                "to keep the save safe.")
            self.problem_banner.show()
        else:
            self.problem_banner.hide()
        self.rebuild()

    def computed_weight(self) -> int:
        gd = self.ctx.gd
        return sum(gd.mass(it.item_id) * it.quantity for it in self.inv.all_items())

    def rebuild(self):
        """Repopulate the tree from the model, keeping selection and expansion."""
        gd = self.ctx.gd
        expanded = set()

        def remember(node):
            for i in range(node.childCount()):
                ch = node.child(i)
                if ch.isExpanded():
                    expanded.add(id(ch.inv))
                remember(ch)

        remember(self.tree.invisibleRootItem())
        first_load = self.tree.topLevelItemCount() == 0
        self.tree.blockSignals(True)
        self.tree.clear()
        inv = self.inv
        order = [(k, inv.slots[k]) for k in range(O.NUM_SLOTS) if inv.slots[k] is not None]
        listed = {id(it) for _, it in order}
        order += [(None, it) for it in inv.top if id(it) not in listed]
        select_node = None

        def add(parent, item, slot):
            nonlocal select_node
            node = TreeItem(item, slot)
            self._fill_row(node)
            if parent is None:
                self.tree.addTopLevelItem(node)
            else:
                parent.addChild(node)
            if item is self._selected:
                select_node = node
            for ch in item.children:
                add(node, ch, None)
            if id(item) in expanded or (first_load and item.children and O.is_container(item.item_id)):
                node.setExpanded(True)
            return node

        for slot, item in order:
            add(None, item, slot)
        self.tree.blockSignals(False)
        if select_node is not None:
            self.tree.setCurrentItem(select_node)
        else:
            self._selected = None
            self.editor.set_item(None, inv)
        self._apply_filter()
        self._refresh_side()

    def _fill_row(self, node: TreeItem):
        gd, item = self.ctx.gd, node.inv
        node.setIcon(0, self.ctx.icons.icon(item.item_id, 32))
        node.setText(0, describe(gd, item))
        node.setText(1, O.SLOT_NAMES[node.slot] if node.slot is not None else "")
        cond = gd.condition(item.item_id, item.quality)
        node.setText(2, f"{item.quality}  {cond}".strip())
        node.setText(3, stones(total_mass(gd, item)))
        node.setTextAlignment(3, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        tip = f"{describe(gd, item)}\nobject {item.item_id:#05x}"
        if item.children:
            tip += f"\ncontains {len(item.children)} item(s)"
        node.setToolTip(0, tip)

    def _refresh_side(self):
        sel_slot = self.inv.slot_of(self._selected) if self._selected is not None else None
        self.paperdoll.refresh(self.inv, sel_slot)
        stored, maxw = self.pd.get("weight"), self.pd.get("max_weight")
        computed = self._computed
        self.weight_bar.setRange(0, max(maxw, stored, 1))
        self.weight_bar.setValue(stored)
        self.weight_bar.setFormat(f"{stones(stored)} / {stones(maxw)} stones")
        over = stored > maxw
        if bool(self.weight_bar.property("over")) != over:
            self.weight_bar.setProperty("over", over)
            repolish(self.weight_bar)
        if stored == computed:
            self.weight_text.setText("matches the items carried")
            self.weight_text.setToolTip("")
            self.weight_fix.hide()
        else:
            diff = stored - computed
            self.weight_text.setText(f"the items weigh {stones(computed)} "
                                     f"({stones(abs(diff))} {'less' if diff > 0 else 'more'})")
            self.weight_text.setToolTip(
                "The game keeps a running total of the weight you carry instead of adding it up, and over "
                "a long game the total can drift. 'Match inventory' resets it to the real weight.")
            self.weight_fix.show()
        structural_ok = self.inv.consistent
        has_sel = self._selected is not None
        self.b_add.setEnabled(structural_ok)
        self.b_dup.setEnabled(structural_ok and has_sel)
        self.b_del.setEnabled(structural_ok and has_sel)

    def _apply_filter(self):
        text = self.filter.text().strip().lower()

        def visit(node) -> bool:
            any_child = False
            for i in range(node.childCount()):
                any_child |= visit(node.child(i))
            if node is self.tree.invisibleRootItem():
                return any_child
            match = not text or text in node.text(0).lower() or text in node.text(1).lower()
            node.setHidden(not (match or any_child))
            if text and any_child:
                node.setExpanded(True)
            return match or any_child

        visit(self.tree.invisibleRootItem())

    # -- weight bookkeeping -------------------------------------------------------------------------
    def _after_change(self, structural: bool):
        new = self.computed_weight()
        delta = new - self._computed
        if delta:
            stored = max(0, min(0x7FFF, self.pd.get("weight") + delta))
            self.pd.set("weight", stored)
            self.weightChanged.emit()
        self._computed = new
        if structural:
            self.rebuild()
        else:
            node = self.tree.currentItem()
            while node is not None:
                self._fill_row(node)
                node = node.parent()
            self._refresh_side()
        self.changed.emit()

    def fix_weight(self):
        self.pd.set("weight", self._computed)
        self._refresh_side()
        self.weightChanged.emit()
        self.changed.emit()

    # -- selection ----------------------------------------------------------------------------------
    def _tree_selection(self, cur, _prev):
        self._selected = cur.inv if cur is not None else None
        self.editor.set_item(self._selected, self.inv)
        self._refresh_side()

    def _slot_clicked(self, slot):
        item = self.inv.slots[slot]
        if item is None:
            self.paperdoll.refresh(self.inv, self.inv.slot_of(self._selected) if self._selected else None)
            if self.inv.consistent and QtWidgets.QMessageBox.question(
                    self, "Empty slot", f"{O.SLOT_NAMES[slot]} is empty. Add an item there?") \
                    == QtWidgets.QMessageBox.StandardButton.Yes:
                self.add_item(target=("slot", slot))
            return
        self.select(item)

    def select(self, item: InvItem):
        it = QtWidgets.QTreeWidgetItemIterator(self.tree)
        while it.value():
            if it.value().inv is item:
                self.tree.setCurrentItem(it.value())
                self.tree.scrollToItem(it.value())
                return
            it += 1

    def _item_edited(self, item, structural):
        self._after_change(structural)

    # -- actions -------------------------------------------------------------------------------------
    def _destinations(self, exclude: Optional[InvItem] = None, for_item: Optional[int] = None):
        gd = self.ctx.gd
        dests = []
        for k in range(O.NUM_SLOTS):
            if self.inv.slots[k] is None and (for_item is None or gd.fits_slot(for_item, k)):
                dests.append((f"{O.SLOT_NAMES[k]} (empty)", ("slot", k)))
        for it, depth in self.inv.walk():
            if O.is_container(it.item_id) and not it.is_quant:
                if exclude is not None and any(x is it for x, _ in exclude.walk()):
                    continue
                where = self.inv.slot_of(it)
                place = O.SLOT_NAMES[where] if where is not None else "inside another bag"
                dests.append((f"Into the {gd.item_name(it.item_id)} ({place})", ("into", it)))
        return dests

    def _place(self, item: InvItem, target) -> bool:
        kind, where = target
        try:
            if kind == "slot":
                if not self.ctx.gd.fits_slot(item.item_id, where):
                    raise InventoryError(f"a {self.ctx.gd.item_name(item.item_id)} cannot go in the "
                                         f"{O.SLOT_NAMES[where].lower()} slot")
                self.inv.place_in_slot(item, where)
            else:
                self.inv.put_into(item, where)
        except InventoryError as e:
            QtWidgets.QMessageBox.warning(self, "Inventory", str(e)[:1].upper() + str(e)[1:] + ".")
            return False
        return True

    def add_item(self, target=None):
        if not self.inv.consistent:
            return
        dests = self._destinations()
        if not dests:
            QtWidgets.QMessageBox.information(self, "Add item", "There is no free slot or container to put it in.")
            return
        default = None
        if target is not None:
            default = next((d for _, d in dests if d == target), None)
        elif self._selected is not None and O.is_container(self._selected.item_id) and not self._selected.is_quant:
            default = next((d for _, d in dests if d[0] == "into" and d[1] is self._selected), None)
        if default is None:
            default = next((d for _, d in dests if d[0] == "slot" and d[1] >= O.FIRST_PACK_SLOT), dests[0][1])
        gd = self.ctx.gd
        dlg = ItemPicker(self.ctx, self, title="Add an item", destinations=dests, default_dest=default,
                         fits=lambda iid, d: d[0] != "slot" or gd.fits_slot(iid, d[1]))
        if not dlg.exec():
            return
        item_id = dlg.selected_id()
        holder = not can_stack(item_id)
        qty = dlg.quantity.value()
        new = InvItem.new(item_id, quality=dlg.quality.value(), quantity=None if holder else qty)
        copies = qty if holder else 1
        placed = None
        dest = dlg.destination()
        if dest is None:
            return
        for n in range(copies):
            item = new if n == 0 else new.clone()
            if not self._place(item, dest):
                break
            placed = placed or item
            if dest[0] == "slot":
                free = self.inv.free_pack_slot()
                if n + 1 < copies and free is None:
                    break
                dest = ("slot", free) if free is not None else dest
        if placed is not None:
            self._selected = placed
            self._after_change(True)

    def duplicate(self):
        item = self._selected
        if item is None or not self.inv.consistent:
            return
        copy = item.clone()
        parent = self.inv.parent_of(item)
        if parent is not None:
            idx = parent.children.index(item) + 1
            try:
                self.inv.put_into(copy, parent, idx)
            except InventoryError as e:
                QtWidgets.QMessageBox.warning(self, "Duplicate", str(e))
                return
        else:
            free = self.inv.free_pack_slot()
            if free is None:
                QtWidgets.QMessageBox.information(self, "Duplicate", "All eight backpack slots are full.")
                return
            if not self._place(copy, ("slot", free)):
                return
        self._selected = copy
        self._after_change(True)

    def delete(self):
        item = self._selected
        if item is None or not self.inv.consistent:
            return
        gd = self.ctx.gd
        if item.children:
            if QtWidgets.QMessageBox.question(
                    self, "Delete", f"Delete the {gd.item_name(item.item_id)} and the "
                                    f"{len(item.children)} item(s) inside it?") \
                    != QtWidgets.QMessageBox.StandardButton.Yes:
                return
        self.inv.delete(item)
        self._selected = None
        self._after_change(True)

    def move(self, item: InvItem, target):
        if self._place(item, target):
            self._selected = item
            self._after_change(True)

    def change_type(self, item: Optional[InvItem]):
        if item is None:
            return
        dlg = ItemPicker(self.ctx, self, title="Change item type", current=item.item_id)
        if not dlg.exec():
            return
        new_id = dlg.selected_id()
        if new_id == item.item_id:
            return
        gd = self.ctx.gd
        slot = self.inv.slot_of(item)
        if slot is not None and not gd.fits_slot(new_id, slot):
            QtWidgets.QMessageBox.warning(
                self, "Change type", f"A {gd.item_name(new_id)} cannot be worn in the "
                                     f"{O.SLOT_NAMES[slot].lower()} slot. Move the item to a backpack slot first.")
            return
        if item.children and not (O.is_container(new_id) or O.is_wand(new_id)):
            QtWidgets.QMessageBox.warning(self, "Change type",
                                          "This item holds other items. Empty it first.")
            return
        item.item_id = new_id
        if O.is_container(new_id) and item.is_quant:
            item.is_quant = False
            item.enchanted = False
            item.link = 0
        self._after_change(False)
        self.editor.set_item(item, self.inv)

    def identify_all(self):
        for it in self.inv.all_items():
            if O.major_class(it.item_id) not in (5, 6):
                it.identified = True
        self._after_change(True)

    def repair_all(self):
        for it in self.inv.all_items():
            if it.item_id < 0x40:
                it.quality = 63
        self._after_change(True)

    def _context_menu(self, pos):
        node = self.tree.itemAt(pos)
        if node is None:
            menu = QtWidgets.QMenu(self)
            menu.addAction("Add item...", lambda: self.add_item())
            menu.exec(self.tree.viewport().mapToGlobal(pos))
            return
        self.tree.setCurrentItem(node)
        item = node.inv
        gd = self.ctx.gd
        menu = QtWidgets.QMenu(self)
        ok = self.inv.consistent
        if O.is_container(item.item_id) and not item.is_quant:
            a = menu.addAction(f"Add item into the {gd.item_name(item.item_id)}...",
                               lambda: self.add_item(target=("into", item)))
            a.setEnabled(ok)
        a = menu.addAction("Duplicate", self.duplicate)
        a.setEnabled(ok)
        move = menu.addMenu("Move to")
        move.setEnabled(ok)
        for text, dest in self._destinations(exclude=item, for_item=item.item_id):
            if dest[0] == "into" and dest[1] is self.inv.parent_of(item):
                continue
            move.addAction(text, lambda *_, d=dest: self.move(item, d))
        menu.addSeparator()
        menu.addAction("Change type...", lambda: self.change_type(item))
        if item.item_id < 0x40:
            menu.addAction("Repair (quality 63)", lambda: (setattr(item, "quality", 63), self._after_change(False)))
        menu.addSeparator()
        a = menu.addAction("Delete", self.delete)
        a.setEnabled(ok)
        menu.exec(self.tree.viewport().mapToGlobal(pos))
