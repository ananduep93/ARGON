"""Colours, fonts and the app's mark, in one place."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

INK, SOFT, FAINT = "#1c2321", "#5d6764", "#e3e7e5"
PAPER, WASH = "#ffffff", "#f3f5f4"
LEAF, LEAF_DARK = "#0f6b52", "#0b5441"  # the app's own colour
SIGNAL = "#e8590c"  # only ever means "I am working on your screen right now"

SHEET = f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI", "Nirmala UI", "Inter", "Manjari"; font-size: 14px; color: {INK}; }}
#card {{ background: {PAPER}; border: 1px solid #cfd6d3; border-radius: 14px; }}
#window {{ background: {PAPER}; }}
QLabel {{ background: transparent; }}
QLabel[kind="title"] {{ font-size: 20px; font-weight: 600; }}
QLabel[kind="head"] {{ font-size: 15px; font-weight: 600; }}
QLabel[kind="soft"] {{ color: {SOFT}; font-size: 13px; }}
QLabel[kind="cloud"] {{ color: #1d5fa8; font-size: 13px; }}
QLabel[kind="step"] {{ font-size: 16px; font-weight: 600; }}
QLabel[kind="badge"] {{ border: 1px solid #b9c2be; border-radius: 14px; font-weight: 600; }}
QLabel[kind="badge done"] {{ background: {LEAF}; color: white; border-radius: 14px; font-weight: 600; }}
QLineEdit {{ background: transparent; border: none; font-size: 17px; padding: 4px 0; selection-background-color: {LEAF}; }}
QLineEdit[kind="field"] {{ background: {PAPER}; border: 1px solid #b9c2be; border-radius: 7px; font-size: 14px; padding: 6px 9px; }}
QLineEdit[kind="field"]:focus {{ border: 1px solid {LEAF}; }}
QPushButton {{ background: {PAPER}; border: 1px solid #b9c2be; border-radius: 7px; padding: 7px 15px; }}
QPushButton:hover {{ background: {WASH}; }}
QPushButton:focus {{ border: 1px solid {LEAF}; }}
QPushButton:disabled {{ color: #97a09c; border-color: {FAINT}; }}
QPushButton[kind="main"] {{ background: {LEAF}; border: 1px solid {LEAF}; color: white; font-weight: 600; }}
QPushButton[kind="main"]:hover {{ background: {LEAF_DARK}; }}
QPushButton[kind="main"]:disabled {{ background: #a9bdb6; border-color: #a9bdb6; }}
QPushButton[kind="row"] {{ text-align: left; padding: 9px 14px; font-size: 15px; }}
QPushButton[kind="quiet"] {{ border: none; color: {SOFT}; padding: 5px 9px; }}
QPushButton[kind="quiet"]:hover {{ color: {INK}; background: {WASH}; }}
QCheckBox, QRadioButton {{ spacing: 9px; }}
QProgressBar {{ background: {FAINT}; border: none; border-radius: 3px; max-height: 6px; }}
QProgressBar::chunk {{ background: {LEAF}; border-radius: 3px; }}
#line {{ background: {FAINT}; }}
QScrollArea, #inside {{ background: {PAPER}; border: none; }}
"""


def paint_mark(p: QPainter, box: QRectF, colour: str = LEAF) -> None:
    """A pointer inside a speech ring: say it, and it is done."""
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = box.width()
    p.setPen(QPen(QColor(colour), s * 0.11, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(box.adjusted(s * 0.1, s * 0.1, -s * 0.1, -s * 0.1), 18 * 16, 234 * 16)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(colour))
    o = box.topLeft()
    p.drawPolygon([o + QPointF(s * x, s * y) for x, y in ((0.40, 0.36), (0.94, 0.62), (0.69, 0.69), (0.61, 0.94))])


def mark(size: int = 64, colour: str = LEAF) -> QPixmap:
    picture = QPixmap(size, size)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    paint_mark(painter, QRectF(0, 0, size, size), colour)
    painter.end()
    return picture


def icon(colour: str = LEAF) -> QIcon:
    made = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 128, 256):
        made.addPixmap(mark(size, colour))
    return made
