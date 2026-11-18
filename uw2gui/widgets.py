"""Small reusable widgets and the item-icon cache."""

from __future__ import annotations

from typing import Optional

from . import theme
from .qt import QtCore, QtGui, QtWidgets, Qt, Signal


class IconCache:
    """QPixmaps of the game's 16x16 item icons, scaled up with crisp pixels."""

    def __init__(self, gamedata):
        self.gd = gamedata
        self._cache: dict[tuple, QtGui.QPixmap] = {}

    def pixmap(self, item_id: int, size: int = 32) -> QtGui.QPixmap:
        key = (item_id, size, theme.CURRENT.get("slot"))
        pm = self._cache.get(key)
        if pm is not None:
            return pm
        icon = self.gd.icon(item_id) if self.gd else None
        if icon is not None:
            img = QtGui.QImage(icon.rgba, icon.width, icon.height, icon.width * 4,
                               QtGui.QImage.Format.Format_RGBA8888).copy()
            factor = max(1, size // max(icon.width, icon.height))
            img = img.scaled(icon.width * factor, icon.height * factor,
                             Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)
            pm = QtGui.QPixmap(size, size)
            pm.fill(Qt.GlobalColor.transparent)
            p = QtGui.QPainter(pm)
            p.drawImage((size - img.width()) // 2, (size - img.height()) // 2, img)
            p.end()
        else:
            pm = self._placeholder(item_id, size)
        self._cache[key] = pm
        return pm

    def icon(self, item_id: int, size: int = 32) -> QtGui.QIcon:
        return QtGui.QIcon(self.pixmap(item_id, size))

    def _placeholder(self, item_id: int, size: int) -> QtGui.QPixmap:
        pm = QtGui.QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setBrush(QtGui.QColor(theme.CURRENT["panel2"]))
        p.setPen(QtGui.QColor(theme.CURRENT["border"]))
        p.drawRoundedRect(QtCore.QRectF(1, 1, size - 2, size - 2), 5, 5)
        name = self.gd.item_name(item_id) if self.gd else "?"
        p.setPen(QtGui.QColor(theme.CURRENT["dim"]))
        f = p.font()
        f.setPixelSize(max(8, size // 2))
        f.setBold(True)
        p.setFont(f)
        p.drawText(QtCore.QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, name[:1].upper())
        p.end()
        return pm


def card(title: str, layout_cls=QtWidgets.QGridLayout) -> tuple[QtWidgets.QGroupBox, QtWidgets.QLayout]:
    box = QtWidgets.QGroupBox(title)
    lay = layout_cls(box)
    lay.setContentsMargins(12, 16, 12, 12)
    if isinstance(lay, QtWidgets.QGridLayout):
        lay.setHorizontalSpacing(12)
        lay.setVerticalSpacing(8)
    return box, lay


def label(text: str = "", role: Optional[str] = None, wrap: bool = False) -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(text)
    if role:
        lab.setProperty("role", role)
    lab.setWordWrap(wrap)
    return lab


def banner(text: str, warn: bool = False) -> QtWidgets.QFrame:
    fr = QtWidgets.QFrame()
    fr.setProperty("role", "banner-warn" if warn else "banner")
    lay = QtWidgets.QHBoxLayout(fr)
    lay.setContentsMargins(12, 8, 12, 8)
    lab = QtWidgets.QLabel(text)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.TextFormat.RichText)
    lay.addWidget(lab, 1)
    fr.label = lab
    return fr


def button(text: str, primary: bool = False, flat: bool = False, tip: str = "") -> QtWidgets.QPushButton:
    b = QtWidgets.QPushButton(text)
    if primary:
        b.setProperty("primary", True)
    if flat:
        b.setProperty("flat", True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    return b


def repolish(w: QtWidgets.QWidget):
    w.style().unpolish(w)
    w.style().polish(w)


class SpinBox(QtWidgets.QSpinBox):
    """Spin box that ignores the mouse wheel unless focused and flags 'unusual' values."""

    def __init__(self, minimum=0, maximum=255, soft_max: Optional[int] = None, parent=None):
        super().__init__(parent)
        self.setRange(minimum, maximum)
        self.soft_max = soft_max
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setMinimumWidth(72)
        self.valueChanged.connect(self._update_warn)

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()

    def _update_warn(self, v):
        warn = self.soft_max is not None and v > self.soft_max
        if bool(self.property("warn")) != warn:
            self.setProperty("warn", warn)
            repolish(self)

    def set_silently(self, v: int):
        self.blockSignals(True)
        self.setValue(v)
        self.blockSignals(False)
        self._update_warn(v)


class SliderSpin(QtWidgets.QWidget):
    """A slider for the normal range plus a spin box for the full range."""

    valueChanged = Signal(int)

    def __init__(self, soft_max=30, maximum=255, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.slider = QtWidgets.QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, soft_max)
        self.slider.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.slider.wheelEvent = lambda e: e.ignore()
        self.spin = SpinBox(0, maximum, soft_max)
        self.spin.setMinimumWidth(64)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.spin)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)

    def _from_slider(self, v):
        if self.spin.value() != v and not (v == self.slider.maximum() and self.spin.value() > v):
            self.spin.setValue(v)

    def _from_spin(self, v):
        self.slider.blockSignals(True)
        self.slider.setValue(min(v, self.slider.maximum()))
        self.slider.blockSignals(False)
        self.valueChanged.emit(v)

    def value(self) -> int:
        return self.spin.value()

    def setValue(self, v: int):
        self.spin.setValue(v)

    def set_silently(self, v: int):
        self.spin.set_silently(v)
        self.slider.blockSignals(True)
        self.slider.setValue(min(v, self.slider.maximum()))
        self.slider.blockSignals(False)


class Combo(QtWidgets.QComboBox):
    def __init__(self, items=(), parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for text, data in items:
            self.addItem(text, data)

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()

    def set_data_silently(self, data):
        self.blockSignals(True)
        idx = self.findData(data)
        self.setCurrentIndex(idx if idx >= 0 else 0)
        self.blockSignals(False)


def stones(tenths: int) -> str:
    return f"{tenths / 10:.1f}"
