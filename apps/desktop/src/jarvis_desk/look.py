"""Colours and buttons shared by both windows."""
from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QToolButton

CARD, BG, TEXT, MUTED, CYAN = "#0c1b24", "#071219", "#e6f1f5", "#8fa6b2", "#00d2ff"
SHAPES = {
    "expand": [[(15, 3), (21, 3), (21, 9)], [(21, 3), (14, 10)], [(9, 21), (3, 21), (3, 15)], [(3, 21), (10, 14)]],
    "shrink": [[(20, 10), (14, 10), (14, 4)], [(14, 10), (21, 3)], [(4, 14), (10, 14), (10, 20)], [(10, 14), (3, 21)]],
    "close": [[(18, 6), (6, 18)], [(6, 6), (18, 18)]],
    "gear": [[(10, 5), (3, 5)], [(12, 19), (3, 19)], [(14, 3), (14, 7)], [(16, 17), (16, 21)], [(21, 12), (12, 12)], [(21, 19), (16, 19)], [(21, 5), (14, 5)], [(8, 10), (8, 14)], [(8, 12), (3, 12)]],
    "home": [[(3, 11), (12, 3), (21, 11)], [(5, 9), (5, 21), (19, 21), (19, 9)], [(10, 21), (10, 14), (14, 14), (14, 21)]],
    "back": [[(19, 12), (5, 12)], [(12, 19), (5, 12), (12, 5)]],
    "again": [[(20, 11), (18, 6.5), (14, 4.3), (9.5, 4.3), (5.5, 7), (3.8, 11.5), (5, 16), (8.5, 19.2), (13, 19.8), (17.5, 17.6)], [(20.5, 5), (20, 11), (14.5, 10.4)]],
    "screen": [[(3, 4), (21, 4), (21, 16), (3, 16), (3, 4)], [(8, 20), (16, 20)], [(12, 16), (12, 20)]],
}


def drawn(name, colour=MUTED):
    p = QPixmap(72, 72)
    p.fill(Qt.transparent)
    g = QPainter(p)
    g.setRenderHint(QPainter.Antialiasing)
    g.scale(3, 3)
    g.setPen(QPen(QColor(colour), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    for line in SHAPES[name]:
        path = QPainterPath(QPointF(*line[0]))
        for q in line[1:]:
            path.lineTo(QPointF(*q))
        g.drawPath(path)
    g.end()
    return QIcon(p)


def button(shape, label, does, parent):
    b = QToolButton(parent)
    b.setIcon(drawn(shape))
    b.setIconSize(QSize(18, 18))
    b.setFixedSize(34, 34)
    b.setToolTip(label)
    b.setAccessibleName(label)
    b.setCursor(Qt.PointingHandCursor)
    b.setStyleSheet("QToolButton{border:0;border-radius:17px;background:transparent} QToolButton:hover{background:#1b3340} QToolButton:focus{border:2px solid #00d2ff}")
    b.clicked.connect(lambda: does())
    return b
