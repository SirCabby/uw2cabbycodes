"""Skills and runes pages."""

from __future__ import annotations

from uw2save import objects as O
from uw2save.playerdat import SKILL_KEYS

from .page_character import Page
from .qt import QtCore, QtWidgets, Qt
from .widgets import Combo, SliderSpin, SpinBox, button, card, label

SKILL_TIPS = {
    "Attack": "Chance to hit in melee.", "Defense": "Chance to avoid blows.",
    "Unarmed": "Fist fighting.", "Sword": "Swords and daggers.", "Axe": "Axes.", "Mace": "Maces and clubs.",
    "Missile": "Bows, crossbows and slings.", "Mana": "Size of the mana pool.",
    "Lore": "Identifying items and enchantments.", "Casting": "Chance to cast spells successfully.",
    "Traps": "Finding and disarming traps.", "Search": "Finding hidden things.",
    "Track": "Learning about nearby creatures.", "Sneak": "Moving unnoticed.",
    "Repair": "Fixing weapons and armour.", "Charm": "Bartering and persuasion.",
    "Picklock": "Opening locks.", "Acrobat": "Jumping and falling.", "Appraise": "Valuing goods.",
    "Swimming": "Swimming without drowning.",
}


class SkillsPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        inner = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)

        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(label("Set every skill to"))
        self.all_value = SpinBox(0, 255, 30)
        self.all_value.setValue(30)
        bar.addWidget(self.all_value)
        apply_all = button("Apply")
        apply_all.clicked.connect(self.set_all)
        bar.addWidget(apply_all)
        bar.addStretch(1)
        bar.addWidget(label("Skills normally range 0-30.", "hint"))
        root.addLayout(bar)

        cols = QtWidgets.QHBoxLayout()
        cols.setSpacing(12)
        self.editors = {}
        for half, title in ((O.SKILL_NAMES[:10], "Combat and magic"), (O.SKILL_NAMES[10:], "Adventuring")):
            box, g = card(title)
            for r, name in enumerate(half):
                key = SKILL_KEYS[O.SKILL_NAMES.index(name)]
                w = SliderSpin(30, 255)
                w.setToolTip(SKILL_TIPS.get(name, ""))
                lab = label(name)
                lab.setToolTip(SKILL_TIPS.get(name, ""))
                lab.setMinimumWidth(80)
                g.addWidget(lab, r, 0)
                g.addWidget(w, r, 1)
                w.valueChanged.connect(lambda v, k=key: self._set(k, v))
                self.editors[key] = w
            g.setColumnStretch(1, 1)
            cols.addWidget(box, 1)
        root.addLayout(cols)
        root.addStretch(1)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._scroll(inner))

    def load(self, slot):
        super().load(slot)
        for key, w in self.editors.items():
            w.set_silently(self.pd.get(key))

    def _set(self, key, v):
        if self.slot is not None and self.pd.get(key) != v:
            self.pd.set(key, v)
            self.changed.emit()

    def set_all(self):
        v = self.all_value.value()
        for key in SKILL_KEYS:
            self.pd.set(key, v)
        self.load(self.slot)
        self.changed.emit()


class RunesPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        inner = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)

        box, g = card("Rune bag", QtWidgets.QVBoxLayout)
        bar = QtWidgets.QHBoxLayout()
        self.count = label("", "dim")
        bar.addWidget(self.count, 1)
        b_all, b_none = button("All runes"), button("None")
        b_all.clicked.connect(lambda: self.set_all(True))
        b_none.clicked.connect(lambda: self.set_all(False))
        bar.addWidget(b_all)
        bar.addWidget(b_none)
        g.addLayout(bar)
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(8)
        self.buttons = []
        for i, name in enumerate(O.RUNE_NAMES):
            b = QtWidgets.QToolButton()
            b.setProperty("role", "rune")
            b.setCheckable(True)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setText(f"{name}\n{O.RUNE_MEANINGS[i]}")
            b.setIconSize(QtCore.QSize(48, 48))
            b.setMinimumSize(92, 104)
            b.setToolTip(f"{name} - {O.RUNE_MEANINGS[i]}")
            b.toggled.connect(lambda on, i=i: self._toggle(i, on))
            grid.addWidget(b, i // 8, i % 8)
            self.buttons.append(b)
        g.addLayout(grid)
        root.addWidget(box)

        box, g = card("Runes on the casting shelf")
        g.addWidget(label("The runes currently laid out ready to cast (at most three).", "hint", True), 0, 0, 1, 4)
        self.shelf = []
        for k in range(3):
            c = Combo([("(empty)", O.RUNE_NONE)] + [(n, i) for i, n in enumerate(O.RUNE_NAMES)])
            c.currentIndexChanged.connect(self._shelf_changed)
            g.addWidget(c, 1, k)
            self.shelf.append(c)
        g.setColumnStretch(3, 1)
        root.addWidget(box)
        root.addStretch(1)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._scroll(inner))

    def refresh_icons(self):
        for i, b in enumerate(self.buttons):
            b.setIcon(self.ctx.icons.icon(O.RUNE_STONE_FIRST + i, 48))

    def load(self, slot):
        super().load(slot)
        self.refresh_icons()
        for i, b in enumerate(self.buttons):
            b.blockSignals(True)
            b.setChecked(self.pd.has_rune(i))
            b.blockSignals(False)
        shelf = self.pd.rune_shelf()
        for k, c in enumerate(self.shelf):
            c.set_data_silently(shelf[k] if shelf[k] < 24 else O.RUNE_NONE)
        self._update_count()

    def _update_count(self):
        n = sum(self.pd.has_rune(i) for i in range(24))
        self.count.setText(f"{n} of 24 runes in the bag")

    def _toggle(self, i, on):
        if self.pd.has_rune(i) != on:
            self.pd.set_rune(i, on)
            self._update_count()
            self.changed.emit()

    def set_all(self, on):
        for i in range(24):
            self.pd.set_rune(i, on)
        self.load(self.slot)
        self.changed.emit()

    def _shelf_changed(self):
        runes = [c.currentData() for c in self.shelf if c.currentData() != O.RUNE_NONE]
        if runes != [r for r in self.pd.rune_shelf() if r < 24]:
            self.pd.set_rune_shelf(runes)
            self.changed.emit()
        shelf = self.pd.rune_shelf()                 # the game keeps the shelf packed to the left
        for k, c in enumerate(self.shelf):
            c.set_data_silently(shelf[k] if shelf[k] < 24 else O.RUNE_NONE)
