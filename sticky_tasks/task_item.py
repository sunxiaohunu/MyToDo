"""单个任务项:圆点(点击完成)+ 文字(右键编辑/删除)+ 行尾加号/折叠箭头。"""

import math
import re
import subprocess
import sys
from pathlib import Path

from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QStackedWidget,
    QMenu, QFrame, QPlainTextEdit, QLineEdit, QSizePolicy, QApplication,
    QSpacerItem,
)
from PySide6.QtCore import (
    Signal, Qt, QEvent, QTimer, QPoint, QPointF, QRectF, QUrl,
)
from PySide6.QtGui import (
    QCursor, QTextCursor, QTextLayout, QTextOption, QPainter, QColor, QPen,
    QFont, QPainterPath, QPainterPathStroker, QPolygonF, QDesktopServices,
    QPixmap,
)

from .app_settings import Theme
from .i18n import t

ZWSP = "​"  # 零宽空格 U+200B,提供 QLabel 任意字符处的断行点

TEXT_MASK = "•••"  # 隐藏任务内容时的固定掩码:不泄露字数与行数

_ABS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/)")


def local_path_target(text):
    """整条文本是一条存在的本机绝对路径时返回该路径,否则 None。

    只认 Windows 盘符/UNC 与 POSIX 绝对路径;相对路径、网址都不算。
    """
    candidate = (text or "").strip()
    if not candidate or "\n" in candidate or "\r" in candidate:
        return None
    if not _ABS_PATH.match(candidate):
        return None
    try:
        return candidate if Path(candidate).exists() else None
    except OSError:
        return None


_FOLDER_GLYPHS = {}


def _folder_icon_path():
    """文件夹图标资源:打包态在 _MEIPASS/sticky_tasks/,源码态在包目录旁。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / "sticky_tasks" / "folder.png"
    return Path(__file__).resolve().parent / "folder.png"


def folder_glyph(color, extent, dpr=1.0):
    """把白色参考图染成主题色,返回按 dpr 缩放的 QPixmap;资源缺失返回 None。"""
    key = (color.rgba(), extent, round(dpr, 2))
    if key in _FOLDER_GLYPHS:
        return _FOLDER_GLYPHS[key]
    source = QPixmap(str(_folder_icon_path()))
    if source.isNull():
        return None
    side = max(2, int(round(extent * dpr)))
    scaled = source.scaled(
        side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation,
    )
    glyph = QPixmap(scaled.size())
    glyph.fill(Qt.transparent)
    qp = QPainter(glyph)
    qp.drawPixmap(0, 0, scaled)
    qp.setCompositionMode(QPainter.CompositionMode_SourceIn)
    qp.fillRect(glyph.rect(), color)
    qp.end()
    glyph.setDevicePixelRatio(dpr)
    _FOLDER_GLYPHS[key] = glyph
    return glyph


CHILD_INDENT = 16  # 子项相对父项的缩进宽度(与父项圆点直径同量级)
OPEN_GAP = 6       # 打开符号与路径文字之间的间距
KEYWORD_MAX_W = 120  # 链接关键词标签的最大宽度,超出右侧省略

_MENU_QSS = """
QMenu {
    background: rgba(40, 41, 46, 245);
    border: 1px solid rgba(255,255,255,16);
    border-radius: 9px;
    padding: 5px;
}
QMenu::item {
    padding: 6px 22px;
    color: #e9e9ef;
    font-size: 12px;
    border-radius: 6px;
}
QMenu::item:selected {
    background: rgba(94, 160, 255, 60);
    color: #ffffff;
}
"""


def wrap_for_label(text):
    """在文本的每个字符后插入零宽空格(U+200B),作为 QLabel 的断行点。

    QLabel.wordWrap 只在词边界换行;连续数字/英文等无空格长串没有
    断行点,会被当成一个词不换行、横向溢出。零宽空格提供"任意字符处
    可断行"的断点,但它零宽,渲染完全不可见,复制文本也不受影响。
    仅用于展示用的 label;store 里始终存原始文本。
    """
    # 逐字符拼接,跳过空白字符:空格/制表符本身就是断行点,不再在其后插 ZWSP。
    return "".join(
        ch if ch.isspace() else ch + ZWSP
        for ch in text
    )


class DotButton(QWidget):
    """自绘圆形状态按钮:未完成空心圈 → 完成绿勾 → 关注小旗,点击轮换。"""
    clicked = Signal()

    _DONE_COLOR = QColor("#3fb950")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(18, 18)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setFocusPolicy(Qt.NoFocus)
        self._hovered = False
        self._row_hovered = False   # 整行悬停;完成行靠它恢复亮度
        self._completed = False
        self._attention = False
        self._openable = False
        self._normal_color = QColor("#55555f")
        self._accent_color = QColor("#5ea0ff")
        self._pressed = False
        self.setMouseTracking(True)
        self._sync_tooltip()

    def set_theme(self, theme: Theme):
        self._normal_color = theme.icon_color
        self._accent_color = theme.accent_color
        self.update()

    def _sync_tooltip(self):
        if self._openable:
            self.setToolTip("")   # 链接行的圆点只作提示,不响应点击
        elif self._completed:
            self.setToolTip(t("task.restore"))
        elif self._attention:
            self.setToolTip(t("task.clear_attention"))
        else:
            self.setToolTip(t("task.mark_done"))

    def set_completed(self, completed):
        completed = bool(completed)
        if completed:
            self._attention = False   # 完成了就不再是关注态
        if completed == self._completed:
            self.update()
            return
        self._completed = completed
        self._sync_tooltip()
        self.update()

    def set_attention(self, attention):
        attention = bool(attention) and not self._completed
        if attention == self._attention:
            return
        self._attention = attention
        self._sync_tooltip()
        self.update()

    def set_openable(self, openable):
        """可打开的行:圆点默认画小旗子(颜色仍用普通圆圈的颜色)。

        旗子只是"这行有东西可打开"的提示,不能手动改状态,所以指针和
        提示都按不可点击处理。
        """
        openable = bool(openable)
        if openable == self._openable:
            return
        self._openable = openable
        self._sync_tooltip()
        self.setCursor(QCursor(
            Qt.ArrowCursor if openable else Qt.PointingHandCursor))
        self.update()

    def set_row_hovered(self, hovered):
        hovered = bool(hovered)
        if hovered == self._row_hovered:
            return
        self._row_hovered = hovered
        self.update()

    def _completed_check_color(self):
        """完成态的勾色:平时半透明绿,悬停整行/圆点时恢复鲜亮。"""
        if self._hovered or self._row_hovered:
            return QColor(self._DONE_COLOR).lighter(125)
        color = QColor(self._DONE_COLOR)
        color.setAlpha(150)
        return color

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(2, 2, -2, -2)
        if self._completed:
            # 完成行只是列表里的次要信息:只画一个绿勾,不填圆底;
            # 平时半透明,悬停整行/圆点时恢复鲜亮,把视觉重量让给未完成项。
            pen = QPen(self._completed_check_color(), 2.0)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            cx, cy = self.width() / 2, self.height() / 2
            p.drawLine(QPointF(cx - 4.0, cy + 0.2), QPointF(cx - 1.0, cy + 3.2))
            p.drawLine(QPointF(cx - 1.0, cy + 3.2), QPointF(cx + 4.2, cy - 3.0))
            p.end()
            return
        if self._attention or self._openable:
            # 关注态与可打开的行都只画一面小旗,不套圆圈:两者都是轻提示,
            # 颜色沿用普通圆圈的图标色,靠文字样式区分(关注=变淡,
            # 可打开=强调色+下划线),不额外抢未完成项的视觉重量。
            cx, cy = self.width() / 2, self.height() / 2
            pole_x = cx - 3.2
            top = cy - 4.6
            pen = QPen(self._normal_color, 1.5)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(pole_x, top), QPointF(pole_x, cy + 4.2))
            p.setPen(Qt.NoPen)
            p.setBrush(self._normal_color)
            p.drawPolygon(QPolygonF([
                QPointF(pole_x, top),
                QPointF(cx + 4.6, top + 2.6),
                QPointF(pole_x, top + 4.2),
            ]))
            p.end()
            return
        if self._hovered:
            p.setPen(QPen(self._accent_color, 1.8))
            acc = self._accent_color
            p.setBrush(QColor(acc.red(), acc.green(), acc.blue(), 42))
        else:
            p.setPen(QPen(self._normal_color, 1.5))
            p.setBrush(Qt.NoBrush)
        p.drawEllipse(r)
        if self._hovered:
            pen = QPen(self._accent_color, 1.6)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            cx, cy = self.width() / 2, self.height() / 2
            p.drawLine(QPointF(cx - 3.2, cy + 0.2), QPointF(cx - 0.8, cy + 2.6))
            p.drawLine(QPointF(cx - 0.8, cy + 2.6), QPointF(cx + 3.4, cy - 2.2))
        p.end()

    def enterEvent(self, event):
        self._hovered = True
        self.update()

    def leaveEvent(self, event):
        self._hovered = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._pressed = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._pressed:
            self._pressed = False
            if self.rect().contains(event.position().toPoint()):
                self.clicked.emit()
            event.accept()
            return
        self._pressed = False
        super().mouseReleaseEvent(event)

class ChevronButton(QWidget):
    """折叠/展开子项的小箭头:展开朝下,折叠朝右。

    顶层行常驻 16px 占位(即使没有子项),这样星标/加号的横向位置
    不会因为箭头显隐而漂移;只有真正的父项才绘制和响应点击。
    """
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(16, 16)
        self.setFocusPolicy(Qt.NoFocus)
        self._available = True      # 有子项且未锁定时才可点
        self._expanded = True
        self._hovered = False
        self._color = QColor("#8e9099")
        self._accent_color = QColor("#5ea0ff")
        self.setMouseTracking(True)
        self._sync_tooltip()
        self._sync_cursor()

    def set_theme(self, theme: Theme):
        self._color = theme.icon_color
        self._accent_color = theme.accent_color
        self.update()

    def set_available(self, available):
        available = bool(available)
        if available == self._available:
            return
        self._available = available
        if not available:
            self._hovered = False
        self._sync_cursor()
        self.update()

    def set_expanded(self, expanded):
        if self._expanded != bool(expanded):
            self._expanded = bool(expanded)
            self._sync_tooltip()
            self.update()

    def _sync_tooltip(self):
        key = "task.collapse" if self._expanded else "task.expand"
        self.setToolTip(t(key))

    def _sync_cursor(self):
        shape = Qt.PointingHandCursor if self._available else Qt.ArrowCursor
        self.setCursor(QCursor(shape))

    def paintEvent(self, event):
        if not self._available:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = self._accent_color if self._hovered else self._color
        pen = QPen(color, 1.5)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        cx, cy = self.width() / 2, self.height() / 2
        if self._expanded:
            p.drawLine(QPointF(cx - 3.1, cy - 1.5), QPointF(cx, cy + 1.6))
            p.drawLine(QPointF(cx, cy + 1.6), QPointF(cx + 3.1, cy - 1.5))
        else:
            p.drawLine(QPointF(cx - 1.5, cy - 3.1), QPointF(cx + 1.6, cy))
            p.drawLine(QPointF(cx + 1.6, cy), QPointF(cx - 1.5, cy + 3.1))
        p.end()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._available:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)


class PlusButton(QWidget):
    """行尾的小加号:给这条任务新建一个子项。

    鼠标停在整行上时才显形(平时只占位、不绘制,避免每行尾巴都挂一个符号),
    所以是否画出来由 TaskItem 的悬停状态驱动,而不是它自己的 hover。
    占位由 TaskItem 按层级控制,和“能不能加”分开:已完成/锁定行仍占位,
    保证整列星标对齐。
    """
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(16, 16)
        self.setFocusPolicy(Qt.NoFocus)
        self._available = True      # 这一行能不能加子项(子项行/已完成/锁定不能)
        self._active = False        # 行被悬停时显形
        self._color = QColor("#8e9099")
        self.setToolTip(t("task.add_subtask"))
        self._sync_cursor()

    def set_theme(self, theme: Theme):
        self._color = theme.icon_color
        self.update()

    def set_available(self, available):
        available = bool(available)
        if available == self._available:
            return
        self._available = available
        if not available:
            self._active = False
        self._sync_cursor()
        self.update()

    def set_active(self, active):
        active = bool(active) and self._available
        if active == self._active:
            return
        self._active = active
        self._sync_cursor()
        self.update()

    def _sync_cursor(self):
        shape = Qt.PointingHandCursor if self._active else Qt.ArrowCursor
        self.setCursor(QCursor(shape))

    def paintEvent(self, event):
        if not self._active:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(self._color, 1.5)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        cx, cy = self.width() / 2, self.height() / 2
        r = 3.6
        p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        p.drawLine(QPointF(cx, cy - r), QPointF(cx, cy + r))
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._available:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)


class StarButton(QWidget):
    """文字行内的星标:点击切换重要标记。

    占位常驻(不引起布局跳动),但平时不画;悬停整行时画出空心星,
    已标星则常驻金色实心。已完成/锁定的行同规则(锁定只读)。
    """

    clicked = Signal()

    _STAR_COLOR = QColor("#f2c94c")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(16, 16)
        self.setFocusPolicy(Qt.NoFocus)
        self._available = True      # 顶层行才有星标
        self._clickable = True      # 锁定态可看不可点
        self._active = False        # 行被悬停时显形
        self._starred = False
        self._color = QColor("#8e9099")
        self._accent_color = QColor("#5ea0ff")
        self._sync_tooltip()
        self._sync_cursor()

    def set_theme(self, theme: Theme):
        self._color = theme.icon_color
        self._accent_color = theme.accent_color
        self.update()

    def starred(self):
        return self._starred

    def set_available(self, available):
        available = bool(available)
        if available == self._available:
            return
        self._available = available
        self.setVisible(available)      # 不可用时彻底不占位,把宽度还给文字
        if not available:
            self._active = False
        self._sync_cursor()
        self.update()

    def set_active(self, active):
        active = bool(active) and self._available
        if active == self._active:
            return
        self._active = active
        self._sync_cursor()
        self.update()

    def set_clickable(self, clickable):
        clickable = bool(clickable)
        if clickable == self._clickable:
            return
        self._clickable = clickable
        self._sync_cursor()
        self.update()

    def set_starred(self, starred):
        starred = bool(starred)
        if starred == self._starred:
            return
        self._starred = starred
        self._sync_tooltip()
        self._sync_cursor()
        self.update()

    def _visible(self):
        return self._available and (self._active or self._starred)

    def _sync_tooltip(self):
        self.setToolTip(t("task.unstar") if self._starred else t("task.star"))

    def _sync_cursor(self):
        pointing = self._visible() and self._clickable
        shape = Qt.PointingHandCursor if pointing else Qt.ArrowCursor
        self.setCursor(QCursor(shape))

    def _star_path(self):
        cx, cy = self.width() / 2, self.height() / 2
        outer, inner = 6.2, 2.8
        path = QPainterPath()
        for index in range(10):
            radius = outer if index % 2 == 0 else inner
            angle = math.radians(-90 + index * 36)
            point = QPointF(
                cx + radius * math.cos(angle),
                cy + radius * math.sin(angle),
            )
            if index == 0:
                path.moveTo(point)
            else:
                path.lineTo(point)
        path.closeSubpath()
        return path

    def paintEvent(self, event):
        if not self._visible():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self._starred:
            color = QColor(self._STAR_COLOR)
            if self._active:
                color = color.lighter(115)
            p.setPen(QPen(color, 1.2))
            p.setBrush(color)
        else:
            color = self._accent_color if self._active else self._color
            p.setPen(QPen(color, 1.3))
            p.setBrush(Qt.NoBrush)
        p.drawPath(self._star_path())
        p.end()

    def mousePressEvent(self, event):
        if (
            event.button() == Qt.LeftButton
            and self._available
            and self._clickable
        ):
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)


class OpenButton(QWidget):
    """行内的打开符号:路径行出现,点击用系统默认方式打开。

    路径指向文件时画锁链,指向文件夹时画文件夹图标;文件行另有一个
    同款按钮负责"打开所在文件夹"。
    """

    clicked = Signal()

    def __init__(self, parent=None, kind="link"):
        super().__init__(parent)
        self.setFixedSize(16, 16)
        self.setFocusPolicy(Qt.NoFocus)
        self._available = False
        self._hovered = False
        self._kind = kind
        self._color = QColor("#8e9099")
        self._accent_color = QColor("#5ea0ff")
        self.setToolTip(t("task.open"))
        self.setVisible(False)
        self.setMouseTracking(True)

    def set_kind(self, kind):
        if kind == self._kind:
            return
        self._kind = kind
        self.update()

    def set_theme(self, theme: Theme):
        self._color = theme.icon_color
        self._accent_color = theme.accent_color
        self.update()

    def set_available(self, available):
        available = bool(available)
        if available == self._available:
            return
        self._available = available
        if not available:
            self._hovered = False
        self.setVisible(available)
        self.setCursor(
            QCursor(Qt.PointingHandCursor if available else Qt.ArrowCursor))
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        if not self._available:
            return
        color = self._accent_color if self._hovered else self._color
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(color, 1.7)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.translate(self.width() / 2, self.height() / 2)
        if self._kind == "folder":
            self._paint_folder(p, color)
        else:
            self._paint_chain(p)
        p.end()

    @staticmethod
    def _paint_chain(p):
        """锁链:两节链环互扣。前环整段连续;后环在前环描边穿过的地方
        断开,看起来像从环里穿过去,而不是两个并排相切的圈。"""
        p.save()
        p.rotate(-45)
        back = QPainterPath()
        back.addRoundedRect(QRectF(-6.4, -2.2, 7.6, 4.4), 2.2, 2.2)
        front = QPainterPath()
        front.addRoundedRect(QRectF(-1.2, -2.2, 7.6, 4.4), 2.2, 2.2)
        stroker = QPainterPathStroker()
        stroker.setWidth(2.4)
        band = stroker.createStroke(front)
        outside = QPainterPath()
        outside.addRect(QRectF(-10, -10, 20, 20))
        p.save()
        p.setClipPath(outside.subtracted(band), Qt.IntersectClip)
        p.drawPath(back)
        p.restore()
        p.drawPath(front)
        p.restore()

    def _paint_folder(self, p, color):
        """文件夹:使用包内参考图,按主题色染色,视觉尺寸与锁链相近。"""
        dpr = self.devicePixelRatioF()
        glyph = folder_glyph(color, self.width(), dpr)
        if glyph is not None:
            p.drawPixmap(
                QPointF(
                    -glyph.width() / (2 * dpr),
                    -glyph.height() / (2 * dpr),
                ),
                glyph,
            )
            return
        # 资源缺失时退回手绘轮廓,行内位置不变
        body = QPainterPath()
        body.addRoundedRect(QRectF(-6.0, -1.8, 12.0, 6.4), 1.6, 1.6)
        tab = QPainterPath()
        tab.moveTo(-6.0, -1.8)
        tab.lineTo(-6.0, -4.0)
        tab.lineTo(-2.6, -4.0)
        tab.lineTo(-1.2, -1.8)
        p.drawPath(tab)
        p.drawPath(body)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._available:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)


class DragHandle(QWidget):
    """行首拖拽把手:按住即可拖动排序,不用等长按。

    放在圆点左边,六点花纹提示可抓。拖动时把全局坐标交给 TaskItem,
    复用现有的长按拖拽管线(主窗口负责重排与落盘)。
    """

    drag_started = Signal(QPoint)
    drag_moved = Signal(QPoint)
    drag_finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(12, 18)
        self.setCursor(QCursor(Qt.OpenHandCursor))
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip(t("task.drag_handle"))
        self._hovered = False
        self._dragging = False
        self._color = QColor("#8e9099")
        self._accent_color = QColor("#5ea0ff")
        self.setMouseTracking(True)

    def set_theme(self, theme: Theme):
        self._color = theme.icon_color
        self._accent_color = theme.accent_color
        self.update()

    def set_dragging(self, dragging):
        dragging = bool(dragging)
        if dragging == self._dragging:
            return
        self._dragging = dragging
        self.setCursor(QCursor(Qt.ClosedHandCursor if dragging else Qt.OpenHandCursor))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = QColor(self._accent_color if (self._hovered or self._dragging) else self._color)
        color.setAlpha(210 if (self._hovered or self._dragging) else 130)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        cx, cy = self.width() / 2, self.height() / 2
        for row in (-1, 0, 1):
            for col in (-1, 1):
                p.drawEllipse(
                    QPointF(cx + col * 2.2, cy + row * 4.2),
                    1.2, 1.2,
                )
        p.end()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.set_dragging(True)
            self.drag_started.emit(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self.drag_moved.emit(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._dragging:
            self.set_dragging(False)
            self.drag_finished.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class TaskItem(QWidget):
    """一行任务。

    - 拖行首把手(或长按文字)→ 拖动排序
    - 点圆点 → completed(task_id);主窗口按 圆圈→对号→关注→圆圈 轮换
    - 点右侧箭头 → collapse_toggled(task_id)
    - 鼠标停在行上时行尾出现小加号,点它 → subtask_requested(task_id)
    - 顶层任务行尾有星标,点它切换重要标记 → star_toggled(task_id, starred)
    - 右键 → 编辑/折叠/删除 菜单;编辑提交且变化 → text_changed(task_id, text)
    - 链接行右键设置关键词 → 就地输入,提交且变化 → keyword_changed(task_id, keyword)
    - 右键隐藏/显示内容 → private_changed(task_id, hidden)
    - 编辑后文本被清空 → delete_requested(task_id)
    """

    completed = Signal(str)
    text_changed = Signal(str, str)
    delete_requested = Signal(str)
    collapse_toggled = Signal(str)
    subtask_requested = Signal(str)
    star_toggled = Signal(str, bool)
    keyword_changed = Signal(str, str)
    private_changed = Signal(str, bool)
    drag_started = Signal(str, QPoint)
    drag_moved = Signal(str, QPoint)
    drag_finished = Signal(str)

    _LABEL_PAGE, _EDIT_PAGE = 0, 1
    LONG_PRESS_MS = 450

    def __init__(self, task):
        super().__init__()
        self.task = task
        self._locked = False
        self._completed = bool(task.completed)
        self._attention = bool(task.attention) and not self._completed
        self._text_hidden = False  # 隐私模式:展示层用掩码替换任务文本
        self._open_path = None     # 整条文本是本机存在的路径时,为可打开的行
        self._open_is_dir = False  # 目标是否文件夹:决定主图标画文件夹还是锁链
        self._link_row = False     # 原文是否链接行(不受隐私遮蔽影响,星标按它判断)
        self._hovered = False
        self._level = task.level          # 0 = 顶层,1 = 子项
        self._has_children = False
        self._collapsed = False
        self._fit_pending = False
        self._reset_edit_scroll_pending = False
        self._press_global_pos = None
        self._dragging = False
        self._link_hover_count = 0  # 悬停在链接文字/关键词上的计数,>0 时监听 Ctrl
        self._sep_color = QColor(255, 255, 255, 8)
        self._hover_color = QColor(255, 255, 255, 6)
        self._guide_color = QColor(255, 255, 255, 26)
        self._drag_color = QColor(94, 160, 255, 110)
        self._text_color = QColor("#e9e9ef")
        self._accent_color = QColor("#5ea0ff")
        self._font_family = "Segoe UI Variable"
        self._font_size = 13
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self._long_press_timer = QTimer(self)
        self._long_press_timer.setSingleShot(True)
        self._long_press_timer.setInterval(self.LONG_PRESS_MS)
        self._long_press_timer.timeout.connect(self._activate_drag)

        lay = QHBoxLayout(self)
        self._layout = lay
        lay.setContentsMargins(12 + self._level * CHILD_INDENT, 7, 12, 7)
        lay.setSpacing(10)

        # 拖拽把手:放在圆点左边,按下即进入拖拽排序
        self.handle = DragHandle()
        self.handle.drag_started.connect(self._on_handle_drag_started)
        self.handle.drag_moved.connect(self._on_handle_drag_moved)
        self.handle.drag_finished.connect(self._on_handle_drag_finished)
        lay.addWidget(self.handle)

        # 圆点:QPainter 手绘正圆
        self.dot = DotButton()
        self.dot.set_completed(self._completed)
        self.dot.set_attention(self._attention)
        self.dot.clicked.connect(self._on_dot_clicked)
        lay.addWidget(self.dot)

        # 文字:展示用 QLabel;编辑用 QPlainTextEdit 懒创建(首次进入编辑才实例化,
        # 避免每行都背一个重量级文本编辑器)。样式统一由容器级 QSS 提供。
        self.stack = QStackedWidget()
        self.stack.setObjectName("taskStack")
        self.stack.setFrameShape(QFrame.NoFrame)
        self.stack.setMinimumWidth(0)
        self.stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)

        self.label = QLabel(self._display_text())
        self.label.setObjectName("taskText")
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.PlainText)
        self.label.setTextInteractionFlags(Qt.NoTextInteraction)
        # Ignored 使 label 的 minimumSizeHint(长串时为整行宽度)不参与布局。
        # 连续数字/英文等无空格长串之所以能换行,靠 wrap_for_label 注入的
        # 零宽空格(U+200B)提供断行点——QLabel.wordWrap 只在词边界换行,
        # 没有断行点的纯数字串会被当成一个整体词,撑到内容宽度。
        self.label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.label.setMinimumWidth(0)
        self.label.setMaximumWidth(16777215)
        self.label.setCursor(QCursor(Qt.IBeamCursor))
        self.label.installEventFilter(self)
        # 悬停时跟踪 Ctrl 键,把光标换成可点击的手形提示
        self.label.setMouseTracking(True)

        self.edit = None  # 懒创建,见 _ensure_edit()
        self.keyword_edit = None  # 关键词就地输入框,懒创建
        self._keyword_editing = False

        # 打开符号:整条文本是本机存在的路径时,紧跟文字末尾出现
        self.open_btn = OpenButton()
        self.open_btn.clicked.connect(self._on_open_clicked)

        # 文件行的第二个入口:打开文件所在文件夹;目录行只有主图标,不重复出现
        self.folder_btn = OpenButton(kind="folder")
        self.folder_btn.setToolTip(t("task.reveal_folder"))
        self.folder_btn.clicked.connect(self._on_reveal_folder)

        # 展示页:文字 + 星标 + 打开符号 + 行尾余量。文字行内有图标时,
        # 文字按内容宽度靠左排(放不下时照常换行),余量由拉伸项吃掉,
        # 图标才能贴着文字末尾而不是飘到行尾。
        text_page = QWidget()
        text_row = QHBoxLayout(text_page)
        text_row.setContentsMargins(0, 0, 0, 0)
        text_row.setSpacing(OPEN_GAP)
        # 标签拿拉伸因子:QLabel 自动换行时自报的 sizeHint 宽度偏窄(排版取
        # 平衡宽度),没有拉伸因子布局会按那个窄宽度排,行高就按错误宽度算。
        text_row.addWidget(self.label, 1)
        text_row.addWidget(self.open_btn)
        text_row.addWidget(self.folder_btn)
        self._row_spacer = QSpacerItem(
            0, 0, QSizePolicy.Fixed, QSizePolicy.Minimum)
        text_row.addItem(self._row_spacer)
        self._text_row = text_row

        self.stack.addWidget(text_page)
        self.stack.setCurrentIndex(self._LABEL_PAGE)
        lay.addWidget(self.stack, 1)

        # 折叠箭头:只有父项才显示,行尾三格的第一格;顶层行常驻占位保持对齐
        self.chev = ChevronButton()
        self.chev.clicked.connect(lambda: self.collapse_toggled.emit(self.task.id))
        lay.addWidget(self.chev)

        # 新建子项的加号:行尾三格的第二格,常驻占位,鼠标停在行上才画出来
        self.plus = PlusButton()
        self.plus.clicked.connect(lambda: self.subtask_requested.emit(self.task.id))
        lay.addWidget(self.plus)

        # 星标:紧跟在文字(和打开符号)后面,和文字一起按内容宽度靠左排;
        # 子项行不占位。已完成/锁定行照常显示,锁定时只读。
        self.star = StarButton()
        self.star.set_starred(bool(task.starred))
        self.star.clicked.connect(self._on_star_clicked)
        self._text_row.insertWidget(1, self.star)

        # 链接行的自定义关键词:路径前的小标签,用来一眼识别内容;
        # 只有链接行且设有关键词时才显示,没有时不占位。
        self.keyword = QLabel()
        self.keyword.setObjectName("taskKeyword")
        self.keyword.setTextFormat(Qt.PlainText)
        self.keyword.setCursor(QCursor(Qt.ArrowCursor))
        self.keyword.setVisible(False)
        self.keyword.setMouseTracking(True)
        self.keyword.installEventFilter(self)
        self._text_row.insertWidget(0, self.keyword)

        self._apply_text_style()
        self._sync_plus()   # 子项建出来就没有下一层,先按初始层级定好占位
        self._sync_star()
        self._sync_chev()
        self._sync_open()

    # ---- 隐藏文本(全局隐私 / 单条隐私) ----
    @property
    def _content_hidden(self):
        """全局隐私或单条隐私任一开启时,这一行都按隐藏态展示。"""
        return self._text_hidden or bool(self.task.private)

    def _display_text(self):
        """展示层文本:隐藏态用固定掩码,否则原文+断行零宽空格。"""
        if self._content_hidden:
            return TEXT_MASK
        return wrap_for_label(self.task.text or "")

    def set_text_hidden(self, hidden):
        self._text_hidden = hidden
        self.label.setText(self._display_text())
        self._sync_open()

    # ---- 层级(父项 / 子项)----
    @property
    def level(self):
        return self._level

    def set_tree_state(self, level, has_children, collapsed):
        """更新缩进、折叠箭头与父项字重。

        缩进只改左边距,子项因此共享父项的行高逻辑;父项加粗让"标题行"
        在一屏任务里能被一眼区分出来。
        """
        level = 1 if level else 0
        has_children = bool(has_children)
        collapsed = bool(collapsed)
        if (
            level == self._level
            and has_children == self._has_children
            and collapsed == self._collapsed
        ):
            return
        self._level = level
        self._has_children = has_children
        self._collapsed = collapsed
        m = self._layout.contentsMargins()
        left = 12 + level * CHILD_INDENT
        if m.left() != left:
            self._layout.setContentsMargins(left, m.top(), m.right(), m.bottom())
        self._apply_label_weight()
        self.chev.set_expanded(not self._collapsed)
        self._sync_plus()
        self._sync_star()
        self._sync_chev()
        self._sync_open()
        # 缩进、箭头、加号都会改变文字可用宽度,必须重新按宽度算一次行高:
        # 否则"刚变成父项"那一下箭头挤掉 26px,长文本会被裁掉最后一行。
        self._schedule_fit_height()
        self.update()

    def set_level(self, level):
        """拖拽时实时预览缩进层级,其余树状态保持不变。"""
        self.set_tree_state(level, self._has_children, self._collapsed)

    def set_completed(self, completed):
        """切换完成态:圆点变成绿色对号;完成后不再提供新建子项。

        内联完成模式下任务留在列表里,文字整体变淡以和未完成行区分;
        点绿勾再撤销时由主窗口处理。
        """
        completed = bool(completed)
        if completed:
            self._attention = False   # 完成了就不再是关注态
        if completed == self._completed:
            return
        self._completed = completed
        self.dot.set_completed(completed)
        self.dot.set_attention(self._attention)
        self._apply_text_style()   # 完成行文字透明度跟着完成态走
        self._sync_plus()
        self._sync_star()
        self._schedule_fit_height()  # 加号显隐改变文字可用宽度
        self.update()

    def set_attention(self, attention):
        """关注态:圆点换成灰色小旗;文字变淡,和完成行一样退居次要。"""
        attention = bool(attention) and not self._completed
        if attention == self._attention:
            return
        self._attention = attention
        self.dot.set_attention(attention)
        self._apply_text_style()

    def _on_dot_clicked(self):
        """锁定态和链接行只展示状态,点击不改变任务。"""
        if self._locked or self._open_path:
            return
        self.completed.emit(self.task.id)

    def _sync_plus(self):
        """行尾加号:顶层行常驻占位(保证星标列对齐),可加时才显形和响应。"""
        available = self._level == 0 and not self._locked and not self._completed
        self.plus.setVisible(self._level == 0)
        self.plus.set_available(available)
        self.plus.set_active(available and self._hovered)

    def _sync_chev(self):
        """折叠箭头:顶层行常驻占位;有子项且未锁定时才绘制和响应。"""
        occupied = self._level == 0
        self.chev.setVisible(occupied)
        self.chev.set_available(
            occupied and self._has_children and not self._locked
        )

    def _sync_star(self):
        """星标只给普通文本的顶层行:链接行整行就是打开入口,不叠加星标;
        已完成/锁定的行照常展示,锁定时只读。隐私态按原文判断,链接行仍不显示。"""
        available = self._level == 0 and not self._link_row
        self.star.set_available(available)
        self.star.set_clickable(available and not self._locked)
        self.star.set_active(available and self._hovered)

    def _on_star_clicked(self):
        """切换星标并通知主窗口落盘;锁定时 StarButton 自己不会发 clicked。"""
        self.task.starred = not bool(self.task.starred)
        self.star.set_starred(self.task.starred)
        self.star_toggled.emit(self.task.id, self.task.starred)

    def _sync_open(self):
        """任务整条文本是一条存在的本机路径时,行尾给出打开符号。

        隐私模式只展示掩码,不暴露路径,也不给入口;锁定态只读编辑,
        但打开不改变任务,仍可点击。
        """
        target = local_path_target(self.task.text)
        # 隐私只挡住打开入口(文字/符号/关键词);圆点的小旗子表示"这行能
        # 打开",不随隐私开关变化
        self._link_row = bool(target)
        self._open_path = None if self._content_hidden else target
        self._open_is_dir = (
            bool(self._open_path) and Path(self._open_path).is_dir()
        )
        openable = bool(target)
        self.open_btn.set_kind("folder" if self._open_is_dir else "link")
        self.open_btn.setToolTip(
            t("task.open_folder") if self._open_is_dir else t("task.open"))
        self.open_btn.set_available(bool(self._open_path))
        self.folder_btn.set_available(
            bool(self._open_path) and not self._open_is_dir)
        self.dot.set_openable(openable)
        self._sync_star()   # 链接行不叠加星标,可用性跟着可打开状态走
        self._apply_link_label()
        # 文字行里有行内图标(顶层行的星标 / 可打开的符号)时,文字按内容
        # 宽度靠左排,余量留给行尾;普通行文字重新用满整行。
        inline = openable or self._level == 0
        self._row_spacer.changeSize(
            0, 0,
            QSizePolicy.Expanding if inline else QSizePolicy.Fixed,
            QSizePolicy.Minimum,
        )
        if not inline:
            self.label.setMinimumWidth(0)
            self.label.setMaximumWidth(16777215)
        self._text_row.invalidate()
        self._apply_text_style()
        self._apply_label_weight()
        self._schedule_fit_height()

    def _toggle_private(self):
        """切换单条隐私:只影响本行展示,与全局隐私互不覆盖。"""
        self.task.private = not bool(self.task.private)
        self._sync_open()
        self.private_changed.emit(self.task.id, self.task.private)

    def _on_open_clicked(self):
        if not self._open_path:
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(self._open_path))

    def _on_reveal_folder(self):
        """打开文件所在目录,并在资源管理器里选中该文件;仅文件行出现这个入口。"""
        if not self._open_path:
            return
        if sys.platform == "win32":
            try:
                # 不能用列表参数:subprocess 会把 /select, 和路径整体加引号,
                # explorer 认不出来;拼成一条 /select,"路径" 才带选中效果
                subprocess.Popen(f'explorer /select,"{self._open_path}"')
                return
            except OSError:
                pass
        parent = Path(self._open_path).parent
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(parent)))

    def _apply_link_label(self):
        """链接行单行展示,超宽时由 _fit_label_height 做中部省略;
        链接行不弹悬停提示,其它行照旧任意字符换行。"""
        self.label.setToolTip("")
        if self._open_path:
            self.label.setWordWrap(False)
            self.label.setText(self.task.text)   # 稍后按可用宽度省略
        else:
            self.label.setWordWrap(True)
            self.label.setText(self._display_text())
            if self._link_hover_count:   # 不再是链接行,撤掉悬停监听
                self._reset_link_hover()
            if self._keyword_editing:    # 不再是链接行,关键词输入框收起
                self._cancel_keyword_edit()
        self._sync_keyword_chip()

    def _sync_keyword_chip(self):
        """关键词小标签:只在链接行且有关键词时显示,超宽右侧省略。"""
        if self._keyword_editing:   # 就地输入期间编辑框顶替标签
            return
        keyword = (self.task.link_keyword or "").strip()
        if not self._open_path or not keyword:
            self.keyword.setCursor(QCursor(Qt.ArrowCursor))
            self.keyword.setVisible(False)
            self.keyword.setText("")
            return
        # 单击即可打开,标签常显手形提示
        self.keyword.setCursor(QCursor(Qt.PointingHandCursor))
        shown = self.keyword.fontMetrics().elidedText(
            keyword, Qt.ElideRight, KEYWORD_MAX_W,
        )
        if self.keyword.text() != shown:
            self.keyword.setText(shown)
        self.keyword.setVisible(True)

    def refresh_link_keyword(self):
        """关键词修改后重排标签、文字省略与行高。"""
        self._sync_open()

    # ---- 关键词就地输入 ----
    def _ensure_keyword_edit(self):
        """懒创建关键词输入框:平时只有少数链接行会设关键词。"""
        if self.keyword_edit is not None:
            return self.keyword_edit
        edit = QLineEdit(self)
        edit.setObjectName("taskKeywordEdit")
        edit.setPlaceholderText(t("task.keyword_prompt"))
        edit.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        edit.installEventFilter(self)
        edit.returnPressed.connect(self._commit_keyword_edit)
        edit.textChanged.connect(self._resize_keyword_edit)
        edit.hide()
        self._text_row.insertWidget(0, edit)
        self.keyword_edit = edit
        return edit

    def start_keyword_edit(self):
        """链接行右键设置关键词:在关键词标签的位置就地输入。"""
        if self._locked or not self._open_path:
            return
        if self.stack.currentIndex() == self._EDIT_PAGE:
            return
        edit = self._ensure_keyword_edit()
        if self._keyword_editing:
            edit.setFocus()
            edit.selectAll()
            return
        self._keyword_editing = True
        self.keyword.setVisible(False)
        edit.ensurePolished()   # QSS 字号要先生效,量出的宽度才准
        edit.setFixedHeight(self.label.fontMetrics().height() + 4)
        edit.setText((self.task.link_keyword or "").strip())
        edit.show()
        edit.setFocus()
        edit.selectAll()
        self._resize_keyword_edit()
        self._schedule_fit_height()

    def _resize_keyword_edit(self):
        if self.keyword_edit is None:
            return
        fm = self.keyword_edit.fontMetrics()
        width = fm.horizontalAdvance(self.keyword_edit.text()) + 28
        self.keyword_edit.setFixedWidth(max(64, min(KEYWORD_MAX_W, width)))

    def _commit_keyword_edit(self):
        if not self._keyword_editing:
            return
        self._keyword_editing = False
        edit = self.keyword_edit
        text = edit.text().strip()
        edit.hide()
        if text != (self.task.link_keyword or "").strip():
            self.task.link_keyword = text
            self._sync_open()
            self.keyword_changed.emit(self.task.id, text)
        else:
            self._sync_keyword_chip()
        self._schedule_fit_height()

    def _cancel_keyword_edit(self):
        if not self._keyword_editing:
            return
        self._keyword_editing = False
        self.keyword_edit.hide()
        self._sync_keyword_chip()
        self._schedule_fit_height()

    def _apply_text_style(self):
        """完成/关注行统一降透明度,和普通未完成行拉开辨识度。

        降透明度基于主题文字色计算;可打开的行用强调色,示意"能点开"。
        """
        if self._completed or self._attention:
            base = QColor(self._text_color)
            self.label.setStyleSheet(
                f"color: rgba({base.red()},{base.green()},{base.blue()},120);"
            )
        elif self._open_path:
            accent = QColor(self._accent_color)
            self.label.setStyleSheet(
                f"color: rgba({accent.red()},{accent.green()},{accent.blue()},235);"
            )
            self.keyword.setStyleSheet(
                "QLabel#taskKeyword {"
                f" color: rgba({accent.red()},{accent.green()},{accent.blue()},235);"
                f" background: rgba({accent.red()},{accent.green()},{accent.blue()},38);"
                " border-radius: 6px; padding: 0px 6px; }"
            )
        else:
            self.label.setStyleSheet("")
            self.keyword.setStyleSheet("")

    def _apply_label_weight(self):
        font = QFont(self._font_family)
        font.setPixelSize(self._font_size)
        if self._has_children:
            font.setWeight(QFont.DemiBold)
        font.setUnderline(bool(self._open_path))
        self.label.setFont(font)
        keyword_font = QFont(font)
        keyword_font.setUnderline(False)   # 关键词标签不加链接下划线
        self.keyword.setFont(keyword_font)
        if self.edit is not None:
            edit_font = QFont(font)
            edit_font.setUnderline(False)  # 编辑框里不要链接观感
            self.edit.setFont(edit_font)

    # ---- 分隔线 + 悬停 ----
    def _highlight_rect(self):
        """悬停/拖拽底框:子项跟着内容一起缩进,否则左边会多出一截对不齐。"""
        left = 4 + self._level * CHILD_INDENT
        return self.rect().adjusted(left, 0, -4, 0)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self._level > 0:
            # 子项左侧的竖线:窗口滚动到看不见父项时,仍能看出这段是同一个分组
            x = self._layout.contentsMargins().left() - CHILD_INDENT / 2
            p.setPen(self._guide_color)
            p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        if self._dragging:
            fill = QColor(
                self._drag_color.red(), self._drag_color.green(),
                self._drag_color.blue(), 34,
            )
            p.setPen(QPen(self._drag_color, 1))
            p.setBrush(fill)
            p.drawRoundedRect(self._highlight_rect(), 9, 9)
        elif self._hovered and self.stack.currentIndex() == self._LABEL_PAGE:
            p.setPen(Qt.NoPen)
            p.setBrush(self._hover_color)
            # 从 y=0 开始绘制:分隔线画在上一项的底部,若高亮顶部内缩
            # 会与上方分隔线之间露出缝隙。
            p.drawRoundedRect(self._highlight_rect(), 9, 9)
        p.setPen(self._sep_color)
        p.drawLine(
            self._separator_left(), self.height() - 1,
            self.width() - 12, self.height() - 1,
        )
        p.end()

    def _separator_left(self):
        """分隔线跟随文本区域，圆点隐藏后自动向左延伸。"""
        return self.stack.geometry().left()

    def enterEvent(self, event):
        self._hovered = True
        self.dot.set_row_hovered(True)
        self._sync_plus()
        self._sync_star()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        # 只按 Qt 的 Enter/Leave 判悬停:光标移到圆点/箭头/加号这些子控件上时,
        # Qt 不会给整行发 Leave,所以这里可以放心无条件清掉。
        # (曾经在这里用 QCursor.pos() 做二次判断——鼠标贴着行边界缓慢移动时,
        #  取到的位置往往还在旧行里,Leave 被吞掉,结果一路划过去每行都亮着。)
        self._hovered = False
        self.dot.set_row_hovered(False)
        self._sync_plus()
        self._sync_star()
        self.update()
        super().leaveEvent(event)

    # ---- 主题 ----
    def set_theme(self, theme: Theme):
        self._sep_color = theme.sep_color
        self._hover_color = theme.highlight_color
        self._guide_color = QColor(
            theme.icon_color.red(), theme.icon_color.green(),
            theme.icon_color.blue(), 26,
        )
        self._drag_color = QColor(
            theme.accent_color.red(), theme.accent_color.green(),
            theme.accent_color.blue(), 110,
        )
        self._text_color = theme.text_color
        self._accent_color = theme.accent_color
        self._font_family = theme.font_family
        self._font_size = theme.font_size
        self.handle.set_theme(theme)
        self.dot.set_theme(theme)
        self.chev.set_theme(theme)
        self.plus.set_theme(theme)
        self.star.set_theme(theme)
        self.open_btn.set_theme(theme)
        self.folder_btn.set_theme(theme)
        self._apply_text_style()   # 完成行的淡色按新主题文字色重算
        self._apply_label_weight()
        self._schedule_fit_height()
        self.update()

    # ---- 编辑 ----
    def _ensure_edit(self):
        """懒创建编辑框:首次进入编辑才实例化。

        大量任务行通常只有少数会被编辑,平时不背重量级的
        QPlainTextEdit(含独立文档模型),显著降低内存占用。
        """
        if self.edit is not None:
            return self.edit
        edit = QPlainTextEdit(self.task.text)
        edit.setObjectName("taskEdit")
        edit.setPlaceholderText(t("task.edit_placeholder"))
        edit.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        edit.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        edit.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        edit.setMinimumWidth(0)
        edit.setFixedHeight(edit.fontMetrics().lineSpacing() + 14)
        edit.installEventFilter(self)
        edit.textChanged.connect(self._fit_edit_height)
        self.stack.addWidget(edit)
        self.edit = edit
        self._apply_label_weight()  # 父项编辑时保持同样的加粗观感
        return edit

    def start_edit(self):
        """进入编辑态(右键菜单/新建任务/测试均调用)。"""
        if self._locked:
            return
        if self._dragging:
            self._finish_drag_gesture()
        else:
            self._cancel_drag_gesture()
        self._ensure_edit()
        self._reset_edit_scroll_pending = True
        self.stack.setCurrentIndex(self._EDIT_PAGE)
        self.edit.setPlainText(self.task.text)
        self.edit.setFocus()
        self.edit.moveCursor(QTextCursor.End)
        self._fit_edit_height()
        self._schedule_fit_height()

    def focus_edit(self):
        """兼容旧调用。"""
        self.start_edit()

    def _on_editing_finished(self):
        if self.stack.currentIndex() != self._EDIT_PAGE:
            return
        text = self.edit.toPlainText().strip()
        if text == "":
            self._exit_edit()
            self.delete_requested.emit(self.task.id)
        elif text != self.task.text:
            self.task.text = text
            self.label.setText(self._display_text())
            self._sync_open()
            self._exit_edit()
            self.text_changed.emit(self.task.id, text)
        else:
            self._exit_edit()

    def _exit_edit(self):
        self._reset_edit_scroll_pending = False
        self.stack.setCurrentIndex(self._LABEL_PAGE)
        self.stack.setMinimumHeight(0)
        self.stack.setMaximumHeight(16777215)
        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        self._fit_label_height()
        self._schedule_fit_height()

    def _side_space(self):
        """行首把手/圆点、行尾加号/箭头与文字行内图标的横向占用。

        用状态位而非 isVisible() 判断:窗口还没显示时子控件的 isVisible()
        一律为 False,会让行高算少、文本被裁。顶层行尾只剩加号和箭头;
        星标与打开符号在文字行内,紧跟文字。
        """
        if self._locked:
            # 锁定时把手隐藏,但圆点与行尾槽位保留,仍占位
            space = self.dot.width() + self._layout.spacing()
        else:
            space = self.handle.width() + self._layout.spacing()
            space += self.dot.width() + self._layout.spacing()
        if self._level == 0:
            spacing = self._layout.spacing()
            space += sum(
                w.width() + spacing for w in (self.plus, self.chev)
            )
            if not self._link_row:
                # 行内星标两侧各有一段布局间距。占位常驻、只是平时不绘制,
                # 悬停时星标出现不会把文字挤动。
                space += self.star.width() + 2 * OPEN_GAP
        if self._open_path:
            if self._keyword_editing and self.keyword_edit is not None:
                space += self.keyword_edit.width() + OPEN_GAP
            elif (self.task.link_keyword or "").strip():
                space += self.keyword.sizeHint().width() + OPEN_GAP
            space += self.open_btn.width() + 2 * OPEN_GAP
            if not self._open_is_dir:
                # 文件行多一个"打开所在文件夹"按钮,夹在主图标和行尾余量之间
                space += self.folder_btn.width() + OPEN_GAP
        return space

    def _fit_label_height(self):
        """展示态按当前宽度换行，避免缩窄窗口时裁掉任务文本。

        文字行内跟着星标/打开符号的行把文字宽度钉在内容宽度上,多余空白
        留在行尾;文字变窄后行高也要按新宽度重算。
        """
        # 字体可能刚被主题改写,先按当前字体重新省略关键词再算可用宽度
        self._sync_keyword_chip()
        m = self._layout.contentsMargins()
        w = self.width() - m.left() - m.right() - self._side_space()
        text_width = max(w, 40)
        if self._open_path:
            # 链接行是单行:超出可用宽度时保留盘符开头和文件名结尾,
            # 中间用省略号,而不是把路径劈成两截换行。
            fm = self.label.fontMetrics()
            shown = fm.elidedText(
                self.task.text, Qt.ElideMiddle, max(text_width, 40),
            )
            if self.label.text() != shown:
                self.label.setText(shown)
            natural = fm.horizontalAdvance(shown) + 4
            self.label.setMinimumWidth(0)
            self.label.setMaximumWidth(max(40, min(natural, text_width)))
            self.label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        elif self._level == 0:
            natural = (
                self.label.fontMetrics().horizontalAdvance(self.task.text) + 4
            )
            # 用上限而不是 setFixedWidth:固定宽度会给整行一个硬下限,
            # 窗口收窄时长文本不能再重新换行。上限 + Preferred 让布局
            # 先按内容宽度摆放,放不下时照常缩到可用宽度换行。
            self.label.setMinimumWidth(0)
            self.label.setMaximumWidth(max(40, min(natural, text_width)))
            self.label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        else:
            self.label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            self.label.setMinimumWidth(0)
            self.label.setMaximumWidth(16777215)
        # 重置高度约束(setFixedHeight 会污染 heightForWidth 的返回值!)
        self.label.setMinimumHeight(0)
        self.label.setMaximumHeight(16777215)
        label_h = max(
            self.label.heightForWidth(text_width),
            self.label.fontMetrics().lineSpacing() + 4,
        )
        row_h = max(label_h, self.dot.height()) + m.top() + m.bottom()
        self.label.setFixedHeight(label_h)
        self.stack.setFixedHeight(label_h)
        self.setFixedHeight(row_h)
        # 文字宽度是按内容改的,父布局要立刻重排,否则图标还停在旧位置
        self._text_row.invalidate()
        self._text_row.activate()
        self.updateGeometry()

    def _fit_edit_height(self):
        """编辑框按当前宽度自动换行，并完整容纳全部文本。"""
        line_h = self.edit.fontMetrics().lineSpacing()
        m = self._layout.contentsMargins()
        w = self.width() - m.left() - m.right() - self._side_space()
        viewport_w = self.edit.viewport().width()
        if viewport_w < 40:
            viewport_w = max(self.stack.width() - 16, w - 16, 40)
        document_margin = self.edit.document().documentMargin()
        text_width = max(viewport_w - int(document_margin * 2), 40)
        self.edit.setMinimumHeight(0)
        self.edit.setMaximumHeight(16777215)
        text_h = self._wrapped_text_height(text_width)
        chrome_h = max(12, self.edit.height() - self.edit.viewport().height())
        new_h = max(
            text_h + int(document_margin * 2) + chrome_h,
            line_h + int(document_margin * 2) + chrome_h,
        ) + 1
        row_h = max(new_h, self.dot.height()) + m.top() + m.bottom()
        self.edit.setMinimumHeight(new_h)
        self.edit.setMaximumHeight(new_h)
        self.stack.setMinimumHeight(new_h)
        self.stack.setMaximumHeight(new_h)
        self.setMinimumHeight(row_h)
        self.setMaximumHeight(row_h)
        self.updateGeometry()

    def _wrapped_text_height(self, text_width):
        """按编辑器实际字体和换行规则计算所有可视文本行高度。"""
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        line_h = self.edit.fontMetrics().lineSpacing()
        total = 0
        for block_text in self.edit.toPlainText().split("\n"):
            layout = QTextLayout(block_text or " ", self.edit.font())
            layout.setTextOption(option)
            layout.beginLayout()
            while True:
                line = layout.createLine()
                if not line.isValid():
                    break
                line.setLineWidth(text_width)
                total += max(line_h, int(line.height() + 0.999))
            layout.endLayout()
        return max(total, line_h)

    def _schedule_fit_height(self):
        if self._fit_pending:
            return
        self._fit_pending = True
        QTimer.singleShot(0, self._run_scheduled_fit)

    def _run_scheduled_fit(self):
        self._fit_pending = False
        if self.stack.currentIndex() == self._EDIT_PAGE:
            self._fit_edit_height()
            if self._reset_edit_scroll_pending:
                self.edit.verticalScrollBar().setValue(0)
                self._reset_edit_scroll_pending = False
        else:
            self._fit_label_height()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._schedule_fit_height()

    def eventFilter(self, obj, event):
        if obj is self.label:
            et = event.type()
            if (
                et == QEvent.MouseButtonPress
                and event.button() == Qt.LeftButton
                and self._open_path
                and event.modifiers() & Qt.ControlModifier
            ):
                # 链接行:按住 Ctrl 点文字直接打开,不再进入拖拽/长按流程
                self._cancel_drag_gesture()
                self._on_open_clicked()
                return True
            if et == QEvent.MouseButtonDblClick and event.button() == Qt.LeftButton:
                self._cancel_drag_gesture()
                self.start_edit()
                return True
            if (
                et == QEvent.MouseButtonPress
                and event.button() == Qt.LeftButton
                and not self._locked
                and self.stack.currentIndex() == self._LABEL_PAGE
            ):
                self._press_global_pos = event.globalPosition().toPoint()
                self._long_press_timer.start()
                return True
            if et == QEvent.MouseMove and self._press_global_pos is not None:
                global_pos = event.globalPosition().toPoint()
                if self._dragging and event.buttons() & Qt.LeftButton:
                    self.drag_moved.emit(self.task.id, global_pos)
                    return True
                distance = (global_pos - self._press_global_pos).manhattanLength()
                if distance > QApplication.startDragDistance():
                    self._cancel_drag_gesture()
                return True
            if (
                et == QEvent.MouseMove
                and self._open_path
                and self._press_global_pos is None
            ):
                self._sync_link_cursor(
                    bool(event.modifiers() & Qt.ControlModifier)
                )
                return False
            if et == QEvent.Enter and self._open_path:
                self._link_hover_enter()
                return False
            if et == QEvent.Leave and self._open_path:
                self._link_hover_leave()
                return False
            if et == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                if self._press_global_pos is not None or self._dragging:
                    self._finish_drag_gesture()
                    return True
        if obj is getattr(self, "keyword", None):
            et = event.type()
            if (
                et == QEvent.MouseButtonPress
                and event.button() == Qt.LeftButton
                and self._open_path
            ):
                # 关键词标签是打开入口:单击直接打开,不需要 Ctrl
                self._on_open_clicked()
                return True
            if et == QEvent.MouseMove and self._open_path:
                self._sync_link_cursor(
                    bool(event.modifiers() & Qt.ControlModifier)
                )
                return False
            if et == QEvent.Enter and self._open_path:
                self._link_hover_enter()
                return False
            if et == QEvent.Leave and self._open_path:
                self._link_hover_leave()
                return False
        if obj is getattr(self, "keyword_edit", None):
            if event.type() == QEvent.FocusOut:
                self._commit_keyword_edit()
                return False
            if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
                self._cancel_keyword_edit()
                return True
        if obj is getattr(self, "edit", None):
            if event.type() == QEvent.FocusOut:
                self._on_editing_finished()
                return False
            if event.type() == QEvent.KeyPress:
                if event.key() in (Qt.Key_Enter, Qt.Key_Return):
                    if event.modifiers() & Qt.ShiftModifier:
                        return False
                    self._on_editing_finished()
                    return True
                if event.key() == Qt.Key_Escape:
                    self._exit_edit()
                    return True
        if (
            self._link_hover_count > 0
            and event.type() in (QEvent.KeyPress, QEvent.KeyRelease)
            and event.key() == Qt.Key_Control
        ):
            # 悬停在链接上时监听 Ctrl 按下/松开,不必等鼠标移动就切换光标
            self._sync_link_cursor(event.type() == QEvent.KeyPress)
        return super().eventFilter(obj, event)

    def _sync_link_cursor(self, ctrl=None):
        """光标:链接文字按 Ctrl 为手形;关键词标签单击即可打开,常显手形。"""
        if ctrl is None:
            ctrl = bool(QApplication.keyboardModifiers() & Qt.ControlModifier)
        hint = bool(self._open_path) and ctrl
        label_shape = (
            Qt.PointingHandCursor if hint
            else (Qt.ArrowCursor if self._locked else Qt.IBeamCursor)
        )
        if self.label.cursor().shape() != label_shape:
            self.label.setCursor(QCursor(label_shape))
        keyword_shape = Qt.PointingHandCursor if self._open_path else Qt.ArrowCursor
        if self.keyword.cursor().shape() != keyword_shape:
            self.keyword.setCursor(QCursor(keyword_shape))

    def _link_hover_enter(self):
        """进入链接文字/关键词:挂上应用级事件过滤,及时响应 Ctrl 键。"""
        self._link_hover_count += 1
        if self._link_hover_count == 1:
            app = QApplication.instance()
            if app is not None:
                app.installEventFilter(self)
        self._sync_link_cursor()

    def _link_hover_leave(self):
        self._link_hover_count = max(0, self._link_hover_count - 1)
        if self._link_hover_count == 0:
            self._reset_link_hover()
        else:
            self._sync_link_cursor(False)

    def _reset_link_hover(self):
        """撤掉悬停监听并恢复默认光标(离开链接或行不再是链接时)。"""
        self._link_hover_count = 0
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        self._sync_link_cursor(False)

    def _on_handle_drag_started(self, global_pos):
        if self._locked:
            return
        self._cancel_drag_gesture()
        self._press_global_pos = global_pos
        self._dragging = True
        self.handle.set_dragging(True)
        self.drag_started.emit(self.task.id, global_pos)
        self.update()

    def _on_handle_drag_moved(self, global_pos):
        if self._dragging:
            self.drag_moved.emit(self.task.id, global_pos)

    def _on_handle_drag_finished(self):
        self._finish_drag_gesture()

    def _activate_drag(self):
        if self._press_global_pos is None or self._locked:
            return
        self._dragging = True
        self.label.setCursor(QCursor(Qt.ClosedHandCursor))
        self.drag_started.emit(self.task.id, self._press_global_pos)
        self.update()

    def _cancel_drag_gesture(self):
        self._long_press_timer.stop()
        self._press_global_pos = None

    def _finish_drag_gesture(self):
        was_dragging = self._dragging
        self._dragging = False
        self._cancel_drag_gesture()
        self.handle.set_dragging(False)
        self.label.setCursor(QCursor(Qt.ArrowCursor if self._locked else Qt.IBeamCursor))
        self.update()
        if was_dragging:
            self.drag_finished.emit(self.task.id)

    # ---- 右键菜单(仅展示态;编辑态让 QPlainTextEdit 自带菜单处理)----
    def contextMenuEvent(self, event):
        if self._locked:
            event.ignore()
            return
        if self.stack.currentIndex() == self._EDIT_PAGE:
            event.ignore()
            return
        menu = QMenu(self)
        menu.setStyleSheet(_MENU_QSS)
        act_edit = menu.addAction(t("task.edit"))
        act_private = menu.addAction(
            t("task.show_content") if self.task.private else t("task.hide_content")
        )
        act_keyword = None
        if self._open_path:
            act_keyword = menu.addAction(t("task.keyword_menu"))
        act_collapse = None
        if self._has_children:
            act_collapse = menu.addAction(
                t("task.expand") if self._collapsed else t("task.collapse")
            )
        menu.addSeparator()
        act_del = menu.addAction(t("task.delete"))
        chosen = menu.exec(event.globalPos())
        if chosen is act_edit:
            self.start_edit()
        elif chosen is act_private:
            self._toggle_private()
        elif act_keyword is not None and chosen is act_keyword:
            self.start_keyword_edit()
        elif act_collapse is not None and chosen is act_collapse:
            self.collapse_toggled.emit(self.task.id)
        elif chosen is act_del:
            self.delete_requested.emit(self.task.id)
        event.accept()

    # ---- 锁定 ----
    def set_locked(self, locked):
        if locked and self._dragging:
            self._finish_drag_gesture()
        else:
            self._cancel_drag_gesture()
        self._locked = locked
        self.handle.setVisible(not locked)
        # 圆点(完成状态)锁定后仍保留,只做展示;点击在 _on_dot_clicked 里拦截
        self._sync_plus()
        self._sync_star()
        self._sync_chev()
        self.label.setCursor(QCursor(Qt.ArrowCursor if locked else Qt.IBeamCursor))
        if locked and self.stack.currentIndex() == self._EDIT_PAGE:
            self._on_editing_finished()  # 提交而非丢弃已输入的文本
        if locked and self._keyword_editing:
            self._commit_keyword_edit()  # 关键词输入同样提交而非丢弃
        self._schedule_fit_height()  # 圆点显隐后重算文本宽度与行高
        self.update()
