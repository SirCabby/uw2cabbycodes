"""Character page: identity, attributes, vitals, experience, location."""

from __future__ import annotations

from uw2save import objects as O
from uw2save.playerdat import FIELDS

from .qt import QtCore, QtGui, QtWidgets, Qt, Signal
from .widgets import Combo, SliderSpin, SpinBox, banner, button, card, label, stones


class Page(QtWidgets.QWidget):
    changed = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.slot = None

    @property
    def pd(self):
        return self.slot.player

    def load(self, slot):
        self.slot = slot

    def _scroll(self, inner: QtWidgets.QWidget) -> QtWidgets.QScrollArea:
        sa = QtWidgets.QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        sa.setWidget(inner)
        return sa


class CharacterPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        inner = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)

        self.derived_banner = banner("", warn=True)
        self.derived_fix = button("Recalculate", primary=True)
        self.derived_fix.clicked.connect(self.recalculate_derived)
        self.derived_banner.layout().addWidget(self.derived_fix)
        root.addWidget(self.derived_banner)

        grid = QtWidgets.QGridLayout()
        grid.setSpacing(12)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        root.addLayout(grid)
        root.addStretch(1)

        # identity ---------------------------------------------------------------
        box, g = card("Identity")
        self.name = QtWidgets.QLineEdit()
        self.name.setMaxLength(13)
        self.name.setValidator(QtGui.QRegularExpressionValidator(QtCore.QRegularExpression(r"[ -~]{0,13}")))
        self.name.setToolTip("Up to 13 plain letters. Changing the first letter re-keys the file, "
                             "exactly as the game does.")
        self.char_class = Combo()
        self.gender = Combo([("Male", 0), ("Female", 1)])
        self.hand = Combo([("Left-handed", 0), ("Right-handed", 1)])
        self.body = Combo([(f"Portrait {i + 1}", i) for i in range(5)])
        self.difficulty = Combo([("Normal", 0), ("Easy", 1)])
        for r, (text, w) in enumerate((("Name", self.name), ("Class", self.char_class), ("Gender", self.gender),
                                       ("Handedness", self.hand), ("Body", self.body),
                                       ("Difficulty", self.difficulty))):
            g.addWidget(label(text), r, 0)
            g.addWidget(w, r, 1)
        g.setColumnStretch(1, 1)
        grid.addWidget(box, 0, 0)

        # attributes ---------------------------------------------------------------
        box, g = card("Attributes")
        self.attrs = {}
        for r, key in enumerate(("str", "dex", "int")):
            w = SliderSpin(30, 255)
            w.setToolTip(FIELDS[key].tip)
            self.attrs[key] = w
            g.addWidget(label(FIELDS[key].label), r, 0)
            g.addWidget(w, r, 1)
            w.valueChanged.connect(lambda v, k=key: self._set(k, v))
        g.addWidget(label("Values above 30 are beyond what the game normally allows.", "hint", True), 3, 0, 1, 2)
        g.setColumnStretch(1, 1)
        grid.addWidget(box, 0, 1)

        # vitals ---------------------------------------------------------------------
        box, g = card("Vitals")
        self.spins = {}

        def pair(row, text, cur, mx):
            a, b = SpinBox(0, 255), SpinBox(0, 255)
            a.setToolTip(FIELDS[cur].tip)
            b.setToolTip(FIELDS[mx].tip)
            self.spins[cur], self.spins[mx] = a, b
            h = QtWidgets.QHBoxLayout()
            h.addWidget(a)
            h.addWidget(label("of", "dim"))
            h.addWidget(b)
            h.addStretch(1)
            g.addWidget(label(text), row, 0)
            g.addLayout(h, row, 1)

        pair(0, "Vitality", "hp", "max_hp")
        pair(1, "Mana", "mana", "max_mana")
        for row, (key, mx) in enumerate((("hunger", 255), ("fatigue", 255), ("poison", 15),
                                          ("intoxication", 63)), start=2):
            s = SpinBox(0, mx)
            s.setToolTip(FIELDS[key].tip)
            self.spins[key] = s
            g.addWidget(label(FIELDS[key].label), row, 0)
            g.addWidget(s, row, 1, Qt.AlignmentFlag.AlignLeft)
        heal = button("Restore fully", tip="Full vitality and mana, cure poison, sober, fed and rested.")
        heal.clicked.connect(self.restore_fully)
        g.addWidget(heal, 6, 1, Qt.AlignmentFlag.AlignLeft)
        g.setColumnStretch(1, 1)
        grid.addWidget(box, 1, 0)

        # experience ------------------------------------------------------------------
        box, g = card("Experience")
        self.level = SpinBox(1, O.MAX_LEVEL)
        self.exp = QtWidgets.QDoubleSpinBox()
        self.exp.setDecimals(1)
        self.exp.setRange(0, O.EXP_CAP / 10)
        self.exp.setSingleStep(10)
        self.exp.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.exp.setMinimumWidth(110)
        self.exp_hint = label("", "hint", True)
        self.exp_apply = button("Use that level", flat=True)
        self.exp_apply.clicked.connect(self.level_from_exp)
        self.spins["skill_points"] = SpinBox(0, 255)
        self.spins["skill_points_total"] = SpinBox(0, 255)
        self.spins["skill_points"].setToolTip(FIELDS["skill_points"].tip)
        self.spins["skill_points_total"].setToolTip(FIELDS["skill_points_total"].tip)
        g.addWidget(label("Level"), 0, 0)
        g.addWidget(self.level, 0, 1, Qt.AlignmentFlag.AlignLeft)
        g.addWidget(label("Experience"), 1, 0)
        g.addWidget(self.exp, 1, 1, Qt.AlignmentFlag.AlignLeft)
        hint_row = QtWidgets.QHBoxLayout()
        hint_row.addWidget(self.exp_hint, 1)
        hint_row.addWidget(self.exp_apply)
        g.addLayout(hint_row, 2, 0, 1, 2)
        g.addWidget(label("Unspent skill points"), 3, 0)
        g.addWidget(self.spins["skill_points"], 3, 1, Qt.AlignmentFlag.AlignLeft)
        g.addWidget(label("Skill points earned"), 4, 0)
        g.addWidget(self.spins["skill_points_total"], 4, 1, Qt.AlignmentFlag.AlignLeft)
        g.setColumnStretch(1, 1)
        g.setRowStretch(5, 1)
        grid.addWidget(box, 1, 1)

        # location (read only) ----------------------------------------------------------
        box, g = card("Location and time")
        self.loc = label()
        self.tile = label()
        self.clock = label()
        for r, (text, w) in enumerate((("Where", self.loc), ("Map tile", self.tile), ("Game time", self.clock))):
            g.addWidget(label(text), r, 0)
            g.addWidget(w, r, 1)
        g.addWidget(label("Position is shown for reference only: moving the character by hand "
                          "can leave them inside a wall.", "hint", True), 3, 0, 1, 2)
        g.setColumnStretch(1, 1)
        grid.addWidget(box, 2, 0, 1, 2)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._scroll(inner))

        # wiring ------------------------------------------------------------------------
        self.name.editingFinished.connect(self._name_done)
        self.name.textEdited.connect(self._name_live)
        self.char_class.currentIndexChanged.connect(lambda _: self._set("char_class", self.char_class.currentData()))
        self.gender.currentIndexChanged.connect(lambda _: self._set("female", self.gender.currentData()))
        self.hand.currentIndexChanged.connect(lambda _: self._set("right_handed", self.hand.currentData()))
        self.body.currentIndexChanged.connect(lambda _: self._set("body", self.body.currentData()))
        self.difficulty.currentIndexChanged.connect(lambda _: self._set("difficulty", self.difficulty.currentData()))
        self.level.valueChanged.connect(lambda v: self._set("level", v))
        self.exp.valueChanged.connect(lambda v: self._set("exp", int(round(v * 10))))
        for key, s in self.spins.items():
            s.valueChanged.connect(lambda v, k=key: self._set(k, v))

    # -- data in/out ------------------------------------------------------------------
    def load(self, slot):
        super().load(slot)
        pd = self.pd
        self.char_class.blockSignals(True)
        self.char_class.clear()
        for i in range(8):
            self.char_class.addItem(self.ctx.gd.class_name(i), i)
        self.char_class.blockSignals(False)
        self.name.setText(pd.name)
        self.char_class.set_data_silently(pd.get("char_class"))
        self.gender.set_data_silently(pd.get("female"))
        self.hand.set_data_silently(pd.get("right_handed"))
        self.body.set_data_silently(pd.get("body"))
        self.difficulty.set_data_silently(pd.get("difficulty"))
        for key, w in self.attrs.items():
            w.set_silently(pd.get(key))
        for key, s in self.spins.items():
            s.set_silently(pd.get(key))
        self.level.set_silently(pd.get("level"))
        self.exp.blockSignals(True)
        self.exp.setValue(pd.get("exp") / 10)
        self.exp.blockSignals(False)
        day, hour, minute = pd.game_time()
        self.loc.setText(f"{pd.location()}  (dungeon level {pd.get('dungeon_level')})")
        tx, ty = pd.tile()
        self.tile.setText(f"{tx}, {ty}   height {pd.get('z') >> 3}")
        self.clock.setText(f"Day {day}, {hour:02d}:{minute:02d}")
        self._refresh_hints()

    def _set(self, key, value):
        if self.slot is None or value is None:
            return
        if self.pd.get(key) == value:
            return
        self.pd.set(key, value)
        self._refresh_hints()
        self.changed.emit()

    def _name_live(self, text: str):
        """Apply the name as it is typed (so Ctrl+S right after typing saves it)."""
        text = text.strip()
        if text and text != self.pd.name:
            try:
                self.pd.name = text
            except ValueError:
                return
            self.changed.emit()

    def _name_done(self):
        text = self.name.text().strip()
        if not text:
            self.name.setText(self.pd.name)
            return
        if text != self.pd.name:
            try:
                self.pd.name = text
            except ValueError as e:
                QtWidgets.QMessageBox.warning(self, "Name", str(e))
                self.name.setText(self.pd.name)
                return
            self.changed.emit()

    def _refresh_hints(self):
        pd = self.pd
        lvl = O.level_for_exp(pd.get("exp"))
        if lvl != pd.get("level"):
            self.exp_hint.setText(f"This much experience normally means level {lvl}.")
            self.exp_apply.show()
        else:
            nxt = pd.get("level") + 1
            if nxt <= O.MAX_LEVEL:
                need = O.LEVEL_XP[nxt] / 10
                self.exp_hint.setText(f"Level {nxt} at {need:g} experience.")
            else:
                self.exp_hint.setText("Maximum level.")
            self.exp_apply.hide()
        diffs = []
        for key, val in (("max_hp", pd.formula_max_hp()), ("max_mana", pd.formula_max_mana()),
                         ("max_weight", pd.formula_max_weight())):
            if pd.get(key) != val:
                cur = pd.get(key)
                if key == "max_weight":
                    diffs.append(f"max weight {stones(cur)} (game: {stones(val)})")
                else:
                    diffs.append(f"{FIELDS[key].label.lower()} {cur} (game: {val})")
        if diffs:
            self.derived_banner.label.setText(
                "<b>Derived values differ from the game's formulas:</b> " + ", ".join(diffs) +
                ".<br>The game recalculates them when you gain a level; keep your values or update them now.")
            self.derived_banner.show()
        else:
            self.derived_banner.hide()

    # -- actions --------------------------------------------------------------------------
    def recalculate_derived(self):
        pd = self.pd
        pd.set("max_hp", pd.formula_max_hp())
        pd.set("max_mana", pd.formula_max_mana())
        pd.set("max_weight", pd.formula_max_weight())
        pd.set("hp", min(pd.get("hp"), pd.get("max_hp")))
        pd.set("mana", min(pd.get("mana"), pd.get("max_mana")))
        self.load(self.slot)
        self.changed.emit()

    def restore_fully(self):
        pd = self.pd
        pd.set("hp", pd.get("max_hp"))
        pd.set("mana", pd.get("max_mana"))
        pd.set("poison", 0)
        pd.set("intoxication", 0)
        pd.set("hunger", 255)
        pd.set("fatigue", 0)
        self.load(self.slot)
        self.changed.emit()

    def level_from_exp(self):
        self.level.setValue(O.level_for_exp(self.pd.get("exp")))
