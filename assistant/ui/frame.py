"""An orange line around the whole screen while the assistant is using it."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .look import SIGNAL


class Frame(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

    def appear(self) -> None:
        self.setGeometry(QGuiApplication.primaryScreen().geometry())
        self.show()

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setPen(QPen(QColor(SIGNAL), 6))
        p.drawRect(QRectF(self.rect()).adjusted(3, 3, -3, -3))
