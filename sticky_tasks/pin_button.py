"""图钉按钮:置顶/取消置顶,主窗口与详情窗口共用。"""

from PySide6.QtCore import Qt, QPointF, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .app_settings import Theme
from .i18n import t


class PinButton(QWidget):
    """图钉按钮:置顶/取消置顶。置顶态竖立并高亮,未置顶倾斜置灰。"""
    toggled = Signal(bool)

    def __init__(self, pinned=False, parent=None, hover_feedback=False):
        super().__init__(parent)
        self._pinned = pinned
        self._hover_feedback = bool(hover_feedback)
        self._hovered = False
        self._color = QColor("#8e9099")
        self._hover_color = QColor("#c4c6cc")
        self._accent = QColor("#5ea0ff")
        self._highlight = QColor(255, 255, 255, 7)
        self._sync_tooltip()

    def set_theme(self, theme: Theme):
        self._color = theme.icon_color
        self._hover_color = theme.icon_hover_color
        self._accent = theme.accent_color
        self._highlight = theme.highlight_color
        self.update()

    def set_pinned(self, pinned):
        self._pinned = pinned
        self._sync_tooltip()
        self.update()

    def enterEvent(self, event):
        super().enterEvent(event)
        if self._hover_feedback:
            self._hovered = True
            self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        if self._hover_feedback:
            self._hovered = False
            self.update()

    def _sync_tooltip(self):
        self.setToolTip(
            t("main.pin_tooltip_on") if self._pinned else t("main.pin_tooltip_off"),
        )

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self._hovered and self._hover_feedback:
            p.setPen(Qt.NoPen)
            p.setBrush(self._highlight)
            p.drawRoundedRect(self.rect(), 4.0, 4.0)
            p.setBrush(Qt.NoBrush)
        if self._pinned:
            color = self._accent
        elif self._hovered and self._hover_feedback:
            color = self._hover_color
        else:
            color = self._color
        pen = QPen(color, 1.7)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.save()
        p.translate(14.0, 14.0)
        if not self._pinned:
            p.rotate(45.0)  # 未置顶时图钉倾斜,表示"未钉住"
        # 图钉头:上方小倒三角 + 下方大正三角,两角在交接处大幅重叠。
        # 沿融合后的外轮廓一笔画出,重叠区不显示内部轮廓:
        # (±1.47,-2.1) 是两个三角形侧边的交点,小三角尖角深伸至大三角近底部。
        head = QPainterPath()
        head.moveTo(-3.2, -7.5)
        head.lineTo(3.2, -7.5)
        head.lineTo(1.47, -2.1)    # 小三角右缘下行至重叠交点
        head.lineTo(5.2, 4.0)      # 接大三角右缘下行至底角
        head.lineTo(-5.2, 4.0)
        head.lineTo(-1.47, -2.1)   # 大三角左缘上行至重叠交点
        head.closeSubpath()        # 闭合回起点(小三角左缘)
        p.drawPath(head)
        p.drawLine(QPointF(0.0, 4.0), QPointF(0.0, 8.5))
        p.restore()
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.toggled.emit(not self._pinned)
