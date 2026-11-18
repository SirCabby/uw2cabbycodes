"""Advanced page: worlds, quest flags, plot variables and a raw view."""

from __future__ import annotations

import html

from uw2save import objects as O
from uw2save import playerdat as P

from . import theme
from .page_character import Page
from .qt import QtGui, QtWidgets, Qt
from .widgets import SpinBox, banner, card, label

KNOWN_QUESTS = {
    109: "Lord British gave his opening speech",
    110: "Mors Gotha is invading the castle",
    112: "The Avatar is persona non grata",
    130: "Worlds reachable through the blackrock gem (bit field)",
    141: "Worlds visited (bit field)",
}
Q_UNLOCKED, Q_VISITED = 130, 141


class AdvancedPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        inner = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)
        root.addWidget(banner("<b>Plot state.</b> These values track quest progress. Changing them can "
                              "skip or break parts of the story, so keep a backup of anything you care about "
                              "(the editor makes one on every save).", warn=True))

        box, g = card("Worlds")
        self.world_boxes = {Q_UNLOCKED: [], Q_VISITED: []}
        for col, w in enumerate(O.WORLD_NAMES[:8]):
            g.addWidget(label(w, "hint"), 0, col + 1, Qt.AlignmentFlag.AlignHCenter)
        for row, (q, text) in enumerate(((Q_UNLOCKED, "Reachable via blackrock gem"), (Q_VISITED, "Visited")), 1):
            g.addWidget(label(text), row, 0)
            for bit in range(8):
                cb = QtWidgets.QCheckBox()
                cb.toggled.connect(lambda on, q=q, b=bit: self._world_bit(q, b, on))
                g.addWidget(cb, row, bit + 1, Qt.AlignmentFlag.AlignHCenter)
                self.world_boxes[q].append(cb)
        root.addWidget(box)

        box, g = card("Quest flags 0-127")
        g.setHorizontalSpacing(4)
        self.flag_boxes = []
        for q in range(128):
            cb = QtWidgets.QCheckBox(str(q))
            if q in KNOWN_QUESTS:
                cb.setToolTip(KNOWN_QUESTS[q])
                f = cb.font()
                f.setBold(True)
                cb.setFont(f)
            cb.toggled.connect(lambda on, q=q: self._quest(q, int(on)))
            g.addWidget(cb, q // 16, q % 16)
            self.flag_boxes.append(cb)
        root.addWidget(box)

        box, g = card("Quest values 128-146")
        self.quest_spins = {}
        for k, q in enumerate(range(128, 128 + P.NUM_QUEST_BYTES)):
            s = SpinBox(0, 255)
            s.setMinimumWidth(64)
            s.setToolTip(KNOWN_QUESTS.get(q, ""))
            s.valueChanged.connect(lambda v, q=q: self._quest(q, v))
            lab = label(str(q), "section" if q in KNOWN_QUESTS else "dim")
            lab.setToolTip(KNOWN_QUESTS.get(q, ""))
            g.addWidget(lab, k // 5, (k % 5) * 2, Qt.AlignmentFlag.AlignRight)
            g.addWidget(s, k // 5, (k % 5) * 2 + 1)
            self.quest_spins[q] = s
        root.addWidget(box)

        box, g = card("Plot timers (XClocks)")
        self.xclock_spins = []
        for i in range(P.NUM_XCLOCKS):
            s = SpinBox(0, 255)
            s.setMinimumWidth(64)
            s.valueChanged.connect(lambda v, i=i: self._xclock(i, v))
            g.addWidget(label(str(i), "dim"), i // 8, (i % 8) * 2, Qt.AlignmentFlag.AlignRight)
            g.addWidget(s, i // 8, (i % 8) * 2 + 1)
            self.xclock_spins.append(s)
        root.addWidget(box)

        box, g = card("Game variables 0-127")
        self.var_spins = []
        for i in range(P.NUM_GAME_VARS):
            s = SpinBox(0, 255)
            s.setMinimumWidth(64)
            s.valueChanged.connect(lambda v, i=i: self._var(i, v))
            g.addWidget(label(str(i), "dim"), i // 8, (i % 8) * 2, Qt.AlignmentFlag.AlignRight)
            g.addWidget(s, i // 8, (i % 8) * 2 + 1)
            self.var_spins.append(s)
        root.addWidget(box)

        box, g = card("Raw character data (decrypted)", QtWidgets.QVBoxLayout)
        g.addWidget(label("Read-only. Bytes changed since the save was loaded are highlighted.", "hint"))
        self.raw = QtWidgets.QTextEdit()
        self.raw.setReadOnly(True)
        self.raw.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont))
        self.raw.setMinimumHeight(360)
        self.raw.setLineWrapMode(QtWidgets.QTextEdit.LineWrapMode.NoWrap)
        g.addWidget(self.raw)
        root.addWidget(box)
        root.addStretch(1)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._scroll(inner))

    def load(self, slot):
        super().load(slot)
        pd = self.pd
        for q, boxes in self.world_boxes.items():
            v = pd.quest(q)
            for bit, cb in enumerate(boxes):
                cb.blockSignals(True)
                cb.setChecked(bool((v >> bit) & 1))
                cb.blockSignals(False)
        for q, cb in enumerate(self.flag_boxes):
            cb.blockSignals(True)
            cb.setChecked(bool(pd.quest(q)))
            cb.blockSignals(False)
        for q, s in self.quest_spins.items():
            s.set_silently(pd.quest(q))
        for i, s in enumerate(self.xclock_spins):
            s.set_silently(pd.xclock(i))
        for i, s in enumerate(self.var_spins):
            s.set_silently(pd.game_var(i))
        self.refresh_raw()

    def refresh_raw(self):
        if self.slot is None:
            return
        pd = self.pd
        cur, orig = pd.data, pd.orig_header
        accent = theme.CURRENT["accent"]
        dim = theme.CURRENT["dim"]
        lines = []
        for row in range(0, len(cur), 16):
            cells, text = [], []
            for i in range(row, min(row + 16, len(cur))):
                b = cur[i]
                h = f"{b:02x}"
                ch = html.escape(chr(b)) if 32 <= b < 127 else "."
                if b != orig[i]:
                    h = f"<span style='color:{accent};font-weight:700'>{h}</span>"
                    ch = f"<span style='color:{accent};font-weight:700'>{ch}</span>"
                cells.append(h)
                text.append(ch)
            lines.append(f"<span style='color:{dim}'>{row:04x}</span>  {' '.join(cells)}  {''.join(text)}")
        self.raw.setHtml("<pre style='margin:0'>" + "<br>".join(lines) + "</pre>")

    def _changed(self):
        self.changed.emit()

    def _quest(self, q, v):
        if self.pd.quest(q) != v:
            self.pd.set_quest(q, v)
            if q in self.world_boxes:
                for bit, cb in enumerate(self.world_boxes[q]):
                    cb.blockSignals(True)
                    cb.setChecked(bool((v >> bit) & 1))
                    cb.blockSignals(False)
            self._changed()

    def _world_bit(self, q, bit, on):
        v = self.pd.quest(q)
        v = (v | (1 << bit)) if on else (v & ~(1 << bit))
        self.pd.set_quest(q, v)
        self.quest_spins[q].set_silently(v)
        self._changed()

    def _xclock(self, i, v):
        if self.pd.xclock(i) != v:
            self.pd.set_xclock(i, v)
            self._changed()

    def _var(self, i, v):
        if self.pd.game_var(i) != v:
            self.pd.set_game_var(i, v)
            self._changed()
