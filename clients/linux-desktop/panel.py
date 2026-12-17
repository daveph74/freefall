# SPDX-License-Identifier: GPL-3.0-only
"""Native Linux popover and draggable mini companion."""

import math
from PyQt5.QtCore import Qt, QRectF, QPointF, QTimer
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QLinearGradient, QRadialGradient, QPen, QPixmap
from PyQt5.QtWidgets import QLabel, QWidget, QPushButton, QHBoxLayout, QVBoxLayout

STYLE = """
QWidget { color:#f2f6fd; font: 14px 'Noto Sans', 'DejaVu Sans'; }
QWidget#shell, QDialog, QMessageBox, QMenu { background:#101824; }
QWidget#shell { border:1px solid #324257; border-radius:19px; }
QLabel#brand {font-size:19px;font-weight:700;letter-spacing:-0.6px;}
QLabel#title {font-size:23px;font-weight:700;letter-spacing:-0.6px;}
QLabel#detail {color:#a5b5cb;font-size:13px;}
QLabel#caption {color:#89a0bb;font-size:11px;font-weight:700;letter-spacing:1px;}
QLabel#tag {color:#70e6cd;font-size:12px;font-weight:600;background:#122f34;border-radius:9px;padding:4px 10px;}
QPushButton,QComboBox,QLineEdit,QPlainTextEdit {background:#192738;border:1px solid #2a3c51;border-radius:10px;padding:9px 12px;selection-background-color:#246aac;}
QComboBox {padding:8px 12px;}
QComboBox QAbstractItemView {background:#182737;selection-background-color:#22547c;}
QPushButton {font-weight:600;}
QPushButton:hover, QComboBox:hover {background:#24364b;border-color:#4d6785;}
QPushButton:pressed {background:#173d58;}
QPushButton:disabled {color:#70839a;}
QPushButton#flat {background:transparent;border:none;color:#b9c9de;padding:5px 8px;}
QPushButton#flat:hover {background:#24364b;}
QPushButton#mic {background:#76e3d3;color:#062a2a;border:none;font-size:15px;padding:12px;}
QPushButton#mic:pressed {background:#47bcae;}
QPushButton#stop {background:#522939;color:#ffccd1;border-color:#894654;}
QPushButton#run {background:#255ed2;color:white;border:none;}
QPushButton#run:hover {background:#3072ea;}
QLineEdit:focus {border-color:#68c5fc;}
QPlainTextEdit {background:#0c141e;color:#c4d6e9;font-size:13px;}
QCheckBox {spacing:10px;}
QMenu::item {padding:8px 25px;}
QMenu::item:selected {background:#244965;}
QToolTip {background:#182635;color:white;}
"""


def label(text, name="detail", center=False):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(name)
    if center:
        w.setAlignment(Qt.AlignCenter)
    return w


def button(text, action=None, style="", tip=None):
    b = QPushButton(text)
    b.setObjectName(style)
    b.setCursor(Qt.PointingHandCursor)
    b.setAutoDefault(False)
    if action:
        b.clicked.connect(lambda checked=False: action())
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    return b


def row(*items):
    layout = QHBoxLayout()
    layout.setSpacing(8)
    for item in items:
        if item is None:
            layout.addStretch()
        else:
            layout.addWidget(item)
    return layout


def column(widget, margin=0):
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(12)
    return layout


def drop(p, x, y, size, a="#82f4df", b="#2683fc"):
    p.save()
    p.translate(x, y)
    p.scale(size / 28, size / 28)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath(QPointF(2, 2))
    path.lineTo(18.43, 7.34)
    path.cubicTo(29, 10, 26.2, 25, 16, 25)
    path.cubicTo(11.7, 25, 8.4, 22.5, 7.34, 18.43)
    path.closeSubpath()
    grad = QLinearGradient(5, 3, 20, 25)
    grad.setColorAt(0, QColor(a))
    grad.setColorAt(1, QColor(b))
    p.fillPath(path, grad)
    p.setPen(QPen(QColor(255, 255, 255, 215), 1.7, Qt.SolidLine, Qt.RoundCap))
    for i, h in enumerate([2.3, 6.7, 3.8]):
        x1 = 12.9 + i * 3.1
        p.drawLine(QPointF(x1, 16 - h / 2), QPointF(x1, 16 + h / 2))
    p.restore()


def logo(size=32):
    img = QPixmap(size, size)
    img.fill(Qt.transparent)
    p = QPainter(img)
    drop(p, 0, 0, size)
    p.end()
    return img


class Pulse(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(128)
        self.level = 0.0
        self.phase = 0
        self.state = "idle"
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(60)

    def tick(self):
        if self.isVisible() and self.state in ("listening", "working"):
            self.phase += 0.26
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2, 64.0)
        live = self.state == "listening"
        busy = self.state == "working"
        col = QColor("#56efcd" if live else "#54baff")
        glow = QRadialGradient(c, 97.0)
        glow.setColorAt(0, QColor(18, 153, 230, 88))
        glow.setColorAt(1, QColor(18, 120, 219, 0))
        p.fillRect(self.rect(), glow)
        for i in range(2):
            r = 38 + i * 12 + (self.level * 8 if live else 0)
            p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 98 - i * 61), 1.2))
            p.drawEllipse(c, r, r)
        if busy:
            p.setPen(QPen(col, 2.5, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(QRectF(c.x() - 50, 14, 100, 100), int(-self.phase * 300), 1280)
        drop(p, c.x() - 29, c.y() - 30, 54)
        for side in (-1, 1):
            for i in range(21):
                x = c.x() + side * (66 + i * 6)
                v = abs(math.sin(i * 0.94 + self.phase) * math.cos(i * 0.37 - self.phase * 0.4))
                h = 1.2 + (1 - i / 23) * v * (8 + (self.level * 26 if live else 0))
                col.setAlpha(int(215 - i * 8))
                p.setPen(QPen(col, 2.5, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(x, 64 - h), QPointF(x, 64 + h))
        p.end()


class Floating(QWidget):
    def __init__(self):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Freefall Desktop")
        self.frame = QWidget()
        self.frame.setObjectName("shell")
        column(self).addWidget(self.frame)
        self.drag = None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            if self.windowHandle() and hasattr(self.windowHandle(), "startSystemMove"):
                if self.windowHandle().startSystemMove():
                    return
            self.drag = e.globalPos() - self.pos()

    def mouseMoveEvent(self, e):
        if self.drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPos() - self.drag)

    def mouseReleaseEvent(self, e):
        self.drag = None
