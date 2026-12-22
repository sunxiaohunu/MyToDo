"""主窗口:半透明、无边框、普通层级的桌面便签。"""

import math
import sys
from datetime import datetime
from pathlib import Path

if sys.platform == "win32":
    import ctypes
    import ctypes.wintypes
    _user32 = ctypes.WinDLL("user32")
    # 必须声明 argtypes:HWND_TOPMOST(-1)/HWND_NOTOPMOST(-2) 是 64 位
    # 指针宽度的哨兵值,不声明时 ctypes 按 32 位 int 传递,高字节
    # 为垃圾值,调用会静默失败(置顶不生效/取消不掉)。
    _user32.SetWindowPos.restype = ctypes.c_int
    _user32.SetWindowPos.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_uint,
    ]
    # 读写窗口样式同样要声明指针宽度的 HWND,否则句柄被截成 32 位
    _user32.GetWindowLongW.restype = ctypes.c_long
    _user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    _user32.SetWindowLongW.restype = ctypes.c_long
    _user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
else:
    _user32 = None

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QScrollArea, QFrame,
    QApplication, QMenu, QGraphicsOpacityEffect, QAbstractButton,
    QFileDialog, QMessageBox, QSizePolicy, QScrollBar,
)
from PySide6.QtCore import (
    Qt, QEvent, QSize, QPoint, QPointF, QRectF, Signal, QUrl,
    QPropertyAnimation, QParallelAnimationGroup, QEasingCurve,
    QAbstractAnimation, QTimer, QStandardPaths, QCoreApplication,
)
from PySide6.QtGui import (
    QCursor, QPixmap, QPainter, QPainterPath, QColor, QIcon, QFont, QPen,
    QShortcut, QKeySequence, QTextDocument, QDesktopServices,
)

from . import APP_NAME, dialogs
from .i18n import t, get_language
from .task_store import TaskStore, MAX_IMAGES
from .task_item import TaskItem, style_menu
from .app_paths import SETTINGS_FILE
from .app_settings import AppSettings, Theme
from .settings_dialog import SettingsWindow
from .history_window import HistoryWindow
from .detail_window import DetailWindow
from .markdown_io import (
    export_markdown as build_markdown,
    markdown_pages,
    weekday_label,
)
from .quotes import pick_quote


def build_qss(t: Theme) -> str:
    """根据主题动态生成 QSS。"""
    bg = t.bg_color
    # 背景用纯色:垂直渐变的色差只有约 22 个灰阶却要铺满整个窗口高度,
    # 8bit 量化下会出现一条条水平色带,中等透明度时尤其明显。
    op = t.bg_opacity
    sep = t.sep_color
    sb = t.scrollbar_color
    sbh = t.scrollbar_hover_color
    txt = t.text_color
    ico = t.icon_color
    ico_h = t.icon_hover_color
    hl = t.highlight_color
    acc = t.accent_color
    ft = t.fixed_title_color

    return f"""
QFrame#container {{
    background: rgba({bg.red()}, {bg.green()}, {bg.blue()}, {op});
    border: none;
    border-radius: 8px;
}}
QFrame#sectionSep {{
    background: rgba({sep.red()}, {sep.green()}, {sep.blue()}, {sep.alpha()});
    border: none;
    max-height: 1px;
}}
QLabel {{ color: {txt.name()}; font-size: {t.font_size}px; font-family: "{t.font_family}"; }}
QStackedWidget#taskStack {{ background: transparent; }}
QLabel#taskText {{
    background: transparent;
    border: none;
    color: {txt.name()};
    font-size: {t.font_size}px;
    font-family: "{t.font_family}";
    padding: 0px;
}}
QPlainTextEdit#taskEdit {{
    background: transparent;
    border: none;
    border-radius: 0px;
    color: {txt.name()};
    font-size: {t.font_size}px;
    font-family: "{t.font_family}";
    padding: 0px;
}}
QLineEdit#taskKeywordEdit {{
    background: rgba({acc.red()},{acc.green()},{acc.blue()},55);
    border: none;
    border-radius: 6px;
    color: rgba({acc.red()},{acc.green()},{acc.blue()},235);
    selection-background-color: rgba({acc.red()},{acc.green()},{acc.blue()},120);
    font-size: {t.font_size}px;
    font-family: "{t.font_family}";
    padding: 0px 6px;
}}
QLabel#taskImageCount {{
    background: transparent;
    border: none;
    color: rgba({ico.red()},{ico.green()},{ico.blue()},215);
    font-size: {max(9, t.font_size - 3)}px;
    font-family: "{t.font_family}";
    padding: 0px;
}}
QLabel#titleLabel {{
    color: {t.fixed_title_color.name()};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 2.5px;
    font-family: "Segoe UI Variable";
}}
QLabel#clockLabel {{
    color: rgba({ft.red()}, {ft.green()}, {ft.blue()}, 225);
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
    font-family: "Segoe UI Variable";
}}
QLabel#quoteBubble {{
    background: transparent;
    border: none;
    color: rgba({ft.red()}, {ft.green()}, {ft.blue()}, 225);
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
    font-family: "Segoe UI Variable";
    padding: 0px;
}}
QPushButton {{ color: {txt.name()}; background: transparent; border: none; }}
QPushButton#inlineAddBtn {{
    color: rgba({ico.red()}, {ico.green()}, {ico.blue()}, 215);
    background: transparent;
    border: none;
    border-radius: 9px;
    font-size: 20px;
    font-weight: 600;
    text-align: center;
    padding: 0px;
}}
QPushButton#inlineAddBtn:hover {{
    color: {acc.name()};
}}
QPushButton#settingsBtn {{
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 4px;
}}
QPushButton#settingsBtn:hover {{
    background: rgba({hl.red()}, {hl.green()}, {hl.blue()}, {hl.alpha() + 4});
}}
QFrame#cornerBar {{ background: transparent; border: none; }}
QScrollArea#listScroll {{ border: none; background: transparent; }}
QScrollArea#listScroll viewport {{ background: transparent; }}
QWidget#listWidget {{ background: transparent; }}
QLabel#emptyHint {{
    color: rgba({ico.red()}, {ico.green()}, {ico.blue()}, 110);
    font-size: 11px;
    padding: 6px 16px 0 16px;
}}
QScrollBar:vertical {{ background: transparent; width: 9px; margin: 6px 0; }}
QScrollBar::handle:vertical {{
    background: rgba({sb.red()},{sb.green()},{sb.blue()},{sb.alpha()});
    border-radius: 2px;
    min-height: 24px;
    margin: 0 3px;
}}
QScrollBar::handle:vertical:hover {{
    background: rgba({sbh.red()},{sbh.green()},{sbh.blue()},{sbh.alpha()});
    border-radius: 3px;
    margin: 0 1px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
"""

EDGE = 10           # 边 resize 检测宽度(匹配 8px 外边距)
CORNER = 14         # 角 resize 检测范围(缩小避免与右下角设置按钮重叠)
# 底部栏固定有 时钟 + 翻页组 + 导入/导出/设置 共 8 个图标位,
# 窄于此宽度时布局会互相叠压,所以最小宽度跟着这排按钮走。
MIN_W, MIN_H = 300, 200
# 无边框窗口也要声明最小化能力:缺 WS_MINIMIZEBOX 时,Windows 会把窗口
# 当成不可最小化,点任务栏图标不切换,系统的最小化/还原动画也不播放。
BASE_WINDOW_FLAGS = (
    Qt.FramelessWindowHint
    | Qt.WindowMinimizeButtonHint
    | Qt.WindowSystemMenuHint
)

# DWM 只给带标题栏样式的窗口播放最小化/还原缩放动画。无边框窗口在显示后
# 补回 WS_CAPTION,再用 WM_NCCALCSIZE 把非客户区压成 0,界面仍是整块客户区。
WS_CAPTION = 0x00C00000
WM_NCCALCSIZE = 0x0083
GWL_STYLE = -16


def _on_segment(a: QPointF, b: QPointF, dist: float) -> QPointF:
    """从 a 沿 a→b 方向取距离 dist 的点(螺母图标削角/凹曲线用)。"""
    dx, dy = b.x() - a.x(), b.y() - a.y()
    length = math.hypot(dx, dy)
    if length == 0:
        return QPointF(a)
    return QPointF(a.x() + dx / length * dist, a.y() + dy / length * dist)




class LockButton(QWidget):
    toggled = Signal(bool)

    def __init__(self, locked=False, parent=None):
        super().__init__(parent)
        self._locked = locked
        self._color = QColor("#8e9099")
        self._sync_tooltip()

    def set_theme(self, theme: Theme):
        self._color = theme.icon_color
        self.update()

    def set_locked(self, locked):
        self._locked = locked
        self._sync_tooltip()
        self.update()

    def _sync_tooltip(self):
        action = t("main.lock_action_on") if self._locked else t("main.lock_action_off")
        self.setToolTip(t("main.lock_tooltip", action=action))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        locked = self._locked
        color = self._color
        pen = QPen(color, 1.7)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)

        # 锁体:两态位置、尺寸完全一致
        body = QRectF(6.5, 14.0, 15.0, 10.5)
        p.drawRoundedRect(body, 2.5, 2.5)

        # 锁孔:圆点 + 短竖槽
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(14.0, 18.3), 1.4, 1.4)
        p.setBrush(Qt.NoBrush)
        p.setPen(pen)
        p.drawLine(QPointF(14.0, 20.1), QPointF(14.0, 21.8))

        # 锁梁:锁上=居中扣在锁体上;开锁=整体向右平移错开锁体。
        # (真实挂锁是锁梁绕腿轴前后甩开的三维动作,二维图标画不出深度旋转,
        #  用左右平移来表现这个"甩出"——锁梁错开锁体即表示已开。)
        # 开锁态末端还要抬高:平移后左腿仍落在锁体上方,不缩腿看起来像没打开。
        shift = 0.0 if locked else 5.0
        leg_bottom = 14.0 if locked else 11.2
        shackle = QPainterPath()
        shackle.moveTo(10.0 + shift, leg_bottom)
        shackle.lineTo(10.0 + shift, 10.2)
        shackle.arcTo(QRectF(10.0 + shift, 6.2, 8.0, 8.0), 180.0, -180.0)
        shackle.lineTo(18.0 + shift, leg_bottom)
        p.drawPath(shackle)
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.toggled.emit(not self._locked)

class MinimizeButton(QWidget):
    """最小化按钮:一条短横线,单击把窗口收回任务栏。"""
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._color = QColor("#8e9099")
        self.setToolTip(t("main.menu_minimize"))

    def set_theme(self, theme: Theme):
        self._color = theme.icon_color
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(self._color, 1.7)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        # 与眼睛/锁头图标的绘制宽度一致,四个图标视觉间距才均匀
        p.drawLine(QPointF(6.5, 14.0), QPointF(21.5, 14.0))
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()


class PinButton(QWidget):
    """图钉按钮:置顶/取消置顶。置顶态竖立并高亮,未置顶倾斜置灰。"""
    toggled = Signal(bool)

    def __init__(self, pinned=False, parent=None):
        super().__init__(parent)
        self._pinned = pinned
        self._color = QColor("#8e9099")
        self._accent = QColor("#5ea0ff")
        self._sync_tooltip()

    def set_theme(self, theme: Theme):
        self._color = theme.icon_color
        self._accent = theme.accent_color
        self.update()

    def set_pinned(self, pinned):
        self._pinned = pinned
        self._sync_tooltip()
        self.update()

    def _sync_tooltip(self):
        self.setToolTip(
            t("main.pin_tooltip_on") if self._pinned else t("main.pin_tooltip_off"),
        )

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = self._accent if self._pinned else self._color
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


class EyeButton(QWidget):
    """眼睛按钮:一键隐藏/显示任务文本。隐藏态加斜线并高亮。"""
    toggled = Signal(bool)

    def __init__(self, hidden=False, parent=None):
        super().__init__(parent)
        self._hidden = hidden
        self._color = QColor("#8e9099")
        self._accent = QColor("#5ea0ff")
        self._sync_tooltip()

    def set_theme(self, theme: Theme):
        self._color = theme.icon_color
        self._accent = theme.accent_color
        self.update()

    def set_hidden(self, hidden):
        self._hidden = hidden
        self._sync_tooltip()
        self.update()

    def _sync_tooltip(self):
        self.setToolTip(
            t("main.eye_tooltip_on") if self._hidden else t("main.eye_tooltip_off"),
        )

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = self._accent if self._hidden else self._color
        pen = QPen(color, 1.7)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        # 眼眶:上下两段弧线围成眼形
        eye = QPainterPath()
        eye.moveTo(6.2, 14.0)
        eye.quadTo(14.0, 6.8, 21.8, 14.0)
        eye.quadTo(14.0, 21.2, 6.2, 14.0)
        p.drawPath(eye)
        # 眼珠
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(14.0, 14.0), 2.3, 2.3)
        p.setBrush(Qt.NoBrush)
        p.setPen(pen)
        if self._hidden:
            # 斜线划过眼睛表示"已隐藏"
            p.drawLine(QPointF(7.0, 20.5), QPointF(21.0, 7.5))
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.toggled.emit(not self._hidden)


class ClockButton(QWidget):
    """时钟按钮:切换底部栏的日期时间显示。图标始终保持灰色,开关不改配色。"""
    toggled = Signal(bool)

    def __init__(self, active=False, parent=None):
        super().__init__(parent)
        self._active = active
        self._color = QColor("#8e9099")
        self._sync_tooltip()

    def set_theme(self, theme: Theme):
        self._color = theme.icon_color
        self.update()

    def set_active(self, active):
        self._active = active
        self._sync_tooltip()
        self.update()

    def _sync_tooltip(self):
        self.setToolTip(
            t("main.clock_tooltip_on") if self._active else t("main.clock_tooltip_off"),
        )

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(self._color, 1.5)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        # 表盘 + 时针/分针(指向 5 点方向,示意"时间")
        p.drawEllipse(QPointF(14.0, 14.0), 7.2, 7.2)
        p.drawLine(QPointF(14.0, 14.0), QPointF(14.0, 9.6))
        p.drawLine(QPointF(14.0, 14.0), QPointF(17.4, 16.0))
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.toggled.emit(not self._active)


class ClockLabel(QLabel):
    """日期时间标签:在给定的候选文本里挑能放下的最长一条(窄窗口自动缩短)。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("clockLabel")
        self._variants = []
        # 宽度按候选文本的最宽一条取 sizeHint;窗口变窄时允许压缩到 0,
        # 再按可用宽度挑更短的候选。
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.setMinimumWidth(0)

    def sizeHint(self):
        hint = super().sizeHint()
        if not self._variants:
            return hint
        fm = self.fontMetrics()
        widest = max(self._variants, key=fm.horizontalAdvance)
        # QSS 的 letter-spacing 已计入 fontMetrics,只留 2px 抗锯齿余量,
        # 否则标签右侧会多出一截空白,把跟在后面的状态表情推远。
        return QSize(fm.horizontalAdvance(widest) + 2, hint.height())

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def set_variants(self, variants):
        self._variants = list(variants)
        self.updateGeometry()

    def _fit_avail(self, avail):
        """按可用宽度挑文本,并把最大宽度收紧到实际文字宽度。

        布局给标签的宽度往往比文字宽,多出的空白会挤开跟在后面的状态表情;
        收紧后多余空间交给 clock_area 内部的 stretch。
        """
        if not self._variants:
            return
        fm = self.fontMetrics()
        avail = max(0, avail)
        text = self._variants[-1]
        for variant in self._variants:
            if fm.horizontalAdvance(variant) <= avail:
                text = variant
                break
        if text != self.text():
            self.setText(text)
        need = fm.horizontalAdvance(text) + 2
        if self.maximumWidth() != need:
            self.setMaximumWidth(need)


FRIDAY_EMOJI = "😃"


class QuoteBubble(QLabel):
    """每日格言气泡:悬停时钟时浮在时钟上方,纯展示,不接收鼠标。"""

    MAX_TEXT_W = 240  # 无可用宽度传入时的兜底上限

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("quoteBubble")
        self.setWordWrap(True)
        # 气泡被夹到鼠标下方时也不抢时钟的悬停状态
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.hide()

    def set_quote(self, text, max_text_w=None):
        # QSS 字号必须在测量前生效,否则按默认字体量出的宽高偏小、文字被截
        self.ensurePolished()
        self.setText(text)
        # 只在窗口放不下时换行;出处行由调用方事先断成单独一行
        limit = self.MAX_TEXT_W
        if max_text_w:
            limit = max(80, int(max_text_w))
        doc = QTextDocument()
        doc.setDefaultFont(self.font())
        doc.setPlainText(text)
        doc.setTextWidth(limit)
        width = max(1, min(limit, int(math.ceil(doc.idealWidth()))))
        doc.setTextWidth(width)
        height = int(math.ceil(doc.size().height()))
        # QSS 无内边距无边框:尺寸就是文档量出的宽高,宽多留 2px 防末字换行
        self.setFixedSize(width + 2, height)


class FridayFace(QWidget):
    """周五彩蛋:底栏显示一个笑脸,纯展示,不可点击。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(28, 28)
        self.setFocusPolicy(Qt.NoFocus)

    def paintEvent(self, event):
        p = QPainter(self)
        font = QFont("Segoe UI Emoji")
        font.setPixelSize(16)
        p.setFont(font)
        p.drawText(self.rect(), Qt.AlignCenter, FRIDAY_EMOJI)
        p.end()


class PageLabel(QLabel):
    """页码标签(如 1/3):右键弹出删除本页菜单。"""

    menu_requested = Signal(QPoint)

    def contextMenuEvent(self, event):
        self.menu_requested.emit(event.globalPos())
        event.accept()


class QuietScrollBar(QScrollBar):
    """内容不满一屏时保持透明,但始终占位。

    滚动条随内容显隐会让视口宽度来回变化 9px,靠近折行边界的任务行
    在拖动上下沿改变高度时会莫名多折一行;固定占位即可保持行宽恒定。
    """

    def paintEvent(self, event):
        if self.maximum() == 0:
            return
        super().paintEvent(event)


class HeaderBar(QFrame):
    """上方栏:标题、锁头、空白拖动区域及右键菜单。"""

    def __init__(self, window):
        super().__init__()
        self._window = window

        hl = QHBoxLayout(self)
        hl.setContentsMargins(16, 4, 12, 4)
        hl.setSpacing(1)
        # 固定高度:锁头隐藏(锁定+鼠标移出)时顶部栏不塌缩
        self.setFixedHeight(4 + 28 + 4)

        self.title_label = QLabel("JUST DO IT.")
        self.title_label.setObjectName("titleLabel")
        hl.addWidget(self.title_label)
        hl.addStretch()

        # 图钉:置顶/取消置顶;眼睛:隐藏/显示任务文本;都在锁头左侧
        self.pin_btn = PinButton(parent=self)
        self.pin_btn.setFixedSize(28, 28)
        self.pin_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.pin_btn.toggled.connect(lambda p: window.set_always_on_top(p))
        hl.addWidget(self.pin_btn)

        self.eye_btn = EyeButton(parent=self)
        self.eye_btn.setFixedSize(28, 28)
        self.eye_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.eye_btn.toggled.connect(lambda h: window.set_text_hidden(h))
        hl.addWidget(self.eye_btn)

        # 最小化在锁头左侧,锁头固定在最右
        self.min_btn = MinimizeButton(parent=self)
        self.min_btn.setFixedSize(28, 28)
        self.min_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.min_btn.clicked.connect(window.showMinimized)
        hl.addWidget(self.min_btn)

        # 锁头:锁定/解锁窗口(提示文案随状态切换)
        self.lock_btn = LockButton(parent=self)
        self.lock_btn.setFixedSize(28, 28)
        self.lock_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.lock_btn.toggled.connect(lambda l: window.set_locked(l))
        hl.addWidget(self.lock_btn)

    def contextMenuEvent(self, event):
        # 锁定态下右键菜单不响应(解锁走锁头点击)
        if self._window._locked:
            return
        self._window.show_header_menu(event.globalPos())


class MainWindow(QWidget):
    def __init__(self, store: TaskStore, settings_path: Path = None):
        super().__init__()
        self.store = store
        self._settings_path = settings_path or SETTINGS_FILE
        self.settings = AppSettings.load(self._settings_path)
        self.theme = self.settings.to_theme()
        self._drag_pos = None
        self._active_items = {}  # task_id -> TaskItem
        self._detail_wins = {}   # task_id -> DetailWindow(显式详情页)
        self._locked = False
        self._always_on_top = self.settings.always_on_top  # 置顶态,showEvent 里原生应用
        self._text_hidden = False  # 隐私模式(不持久化,启动默认显示)
        self._resize_dir = None
        self._resize_start_geo = None
        self._resize_origin = None
        self._edge_watch_ready = False
        self._first_frame_settled = False
        self._cursor_overriding = False  # 是否已压入应用级 resize 光标
        self._settings_dirty = False
        self._settings_save_timer = QTimer(self)
        self._settings_save_timer.setSingleShot(True)
        self._settings_save_timer.setInterval(180)
        self._settings_save_timer.timeout.connect(self._flush_settings_save)
        QApplication.instance().aboutToQuit.connect(self._save_settings_on_quit)
        self._dragged_task_id = None
        self._task_drag_global_pos = None
        self._task_drag_order_changed = False
        self._reorder_anims = {}  # task_id -> QPropertyAnimation(换位滑动)
        self._page_fade_group = None    # 翻页淡入动画组
        self._page_fade_targets = []    # 挂着临时透明特效的控件
        self._fade_pixmap = None   # 边缘羽化缓存,避免每次重绘都画 14 层矢量图形
        self._fade_key = None
        self._task_drag_scroll_timer = QTimer(self)
        self._task_drag_scroll_timer.setInterval(40)
        self._task_drag_scroll_timer.timeout.connect(self._auto_scroll_task_drag)

        self.setWindowTitle(APP_NAME)
        self.setFont(QFont(self.theme.font_family, 10))
        # 仅无边框;置顶不用 Qt 标志而用原生 API(showEvent),
        # 避免 Qt 标志残留与原生层级不一致导致置顶无法取消
        self.setWindowFlags(BASE_WINDOW_FLAGS)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMinimumSize(MIN_W, MIN_H)
        self.setMouseTracking(True)
        self.resize(320, 460)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)

        self.container = QFrame()
        self.container.setObjectName("container")
        self.container.setStyleSheet(build_qss(self.theme))
        # 容器内固定箭头光标,避免被窗口边缘的 resize 光标继承
        self.container.setCursor(QCursor(Qt.ArrowCursor))
        outer.addWidget(self.container)

        v = QVBoxLayout(self.container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # ---- 标题栏(加号 + 锁头横向排列;空白处可拖动窗口,右键退出/解锁)----
        self.header = HeaderBar(self)
        # 图钉按钮初始状态跟随持久化设置
        self.header.pin_btn.set_pinned(self.settings.always_on_top)
        v.addWidget(self.header)

        # ---- 时钟:每秒刷新一次(显示位置在底部栏,见 corner_bar)----
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._update_clock)
        self._clock_timer.start()

        def add_section_sep():
            """左右缩进的 1px 分隔线,避免横线把卡片切成上下两段。"""
            row = QHBoxLayout()
            row.setContentsMargins(12, 0, 12, 0)
            row.setSpacing(0)
            line = QFrame()
            line.setObjectName("sectionSep")
            line.setFrameShape(QFrame.NoFrame)
            line.setFixedHeight(1)
            row.addWidget(line)
            v.addLayout(row)
            return line

        # ---- 顶部分隔线(左右留白)----
        self.top_sep = add_section_sep()

        # ---- 任务列表(可滚动)----
        self.scroll = QScrollArea()
        self.scroll.setObjectName("listScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # 竖向滚动条始终占位:视口宽度不随内容多少变化,缩放高度不会引起换行
        self.scroll.setVerticalScrollBar(QuietScrollBar(Qt.Vertical, self.scroll))
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.list_widget = QWidget()
        self.list_widget.setObjectName("listWidget")
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(0)
        self.list_layout.setAlignment(Qt.AlignTop)

        # ---- 行内加号:放进列表里,始终紧跟最后一个任务 ----
        self._inline_add_btn = QPushButton("+")
        self._inline_add_btn.setObjectName("inlineAddBtn")
        self._inline_add_btn.setFixedSize(36, 36)  # 只包住符号,右侧空白无悬停/点击态
        self._inline_add_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self._inline_add_btn.setFocusPolicy(Qt.NoFocus)
        self._inline_add_btn.clicked.connect(self.add_task)
        self.list_layout.addWidget(self._inline_add_btn, 0, Qt.AlignLeft)

        # ---- 空列表引导提示(紧跟加号之后;不占用任务的索引空间)----
        self._empty_hint = QLabel(t("main.empty_hint"))
        self._empty_hint.setObjectName("emptyHint")
        self._empty_hint.setVisible(False)
        self.list_layout.addWidget(self._empty_hint)

        self.list_layout.addStretch()  # 末尾占位,任务顶对齐
        self.scroll.setWidget(self.list_widget)
        v.addWidget(self.scroll, 1)

        # ---- 底部栏:左侧时钟,右侧 加载/导出/设置,始终贴着窗口下缘 ----
        self.corner_bar = QFrame()
        self.corner_bar.setObjectName("cornerBar")
        corner_layout = QHBoxLayout(self.corner_bar)
        corner_layout.setContentsMargins(12, 0, 6, 3)
        corner_layout.setSpacing(2)

        self.clock_btn = ClockButton(parent=self.corner_bar)
        self.clock_btn.setFixedSize(28, 28)
        self.clock_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.clock_btn.toggled.connect(self.set_clock_visible)
        corner_layout.addWidget(self.clock_btn)

        # 时钟文字和周五笑脸挤在一起:时钟没打开时笑脸紧贴时钟图标右侧,
        # 打开后跟在时间文字后面,多余空间由内部 stretch 吞掉。
        self.clock_area = QWidget(self.corner_bar)
        clock_area_layout = QHBoxLayout(self.clock_area)
        clock_area_layout.setContentsMargins(0, 0, 0, 0)
        clock_area_layout.setSpacing(2)

        self.clock_label = ClockLabel(self.clock_area)
        self.clock_label.setVisible(False)
        clock_area_layout.addWidget(self.clock_label)

        self.friday_face = FridayFace(self.clock_area)
        self.friday_face.setVisible(False)
        clock_area_layout.addWidget(self.friday_face)

        clock_area_layout.addStretch(1)
        corner_layout.addWidget(self.clock_area, 10)

        # ---- 翻页组:夹在时钟和右侧操作按钮之间,和导入导出留一点间隔 ----
        corner_layout.addSpacing(6)
        self.prev_page_btn = QPushButton()
        self.prev_page_btn.setObjectName("settingsBtn")
        self.prev_page_btn.setFixedSize(24, 24)
        self.prev_page_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.prev_page_btn.setFocusPolicy(Qt.NoFocus)
        self.prev_page_btn.setToolTip(t("page.prev"))
        self.prev_page_btn.setIcon(QIcon(self._chevron_pixmap("left")))
        self.prev_page_btn.setIconSize(QSize(14, 14))
        self.prev_page_btn.clicked.connect(lambda: self.switch_page(-1))
        corner_layout.addWidget(self.prev_page_btn)

        self.page_label = PageLabel(self.corner_bar)
        self.page_label.setAlignment(Qt.AlignCenter)
        self.page_label.setFixedWidth(30)
        self.page_label.menu_requested.connect(self._show_page_menu)
        corner_layout.addWidget(self.page_label)

        self.next_page_btn = QPushButton()
        self.next_page_btn.setObjectName("settingsBtn")
        self.next_page_btn.setFixedSize(24, 24)
        self.next_page_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.next_page_btn.setFocusPolicy(Qt.NoFocus)
        self.next_page_btn.setToolTip(t("page.next"))
        self.next_page_btn.setIcon(QIcon(self._chevron_pixmap("right")))
        self.next_page_btn.setIconSize(QSize(14, 14))
        self.next_page_btn.clicked.connect(lambda: self.switch_page(1))
        corner_layout.addWidget(self.next_page_btn)

        self.add_page_btn = QPushButton()
        self.add_page_btn.setObjectName("settingsBtn")
        self.add_page_btn.setFixedSize(24, 24)
        self.add_page_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.add_page_btn.setFocusPolicy(Qt.NoFocus)
        self.add_page_btn.setToolTip(t("page.add"))
        self.add_page_btn.setIcon(QIcon(self._plus_pixmap()))
        self.add_page_btn.setIconSize(QSize(14, 14))
        self.add_page_btn.clicked.connect(self.add_page)
        corner_layout.addWidget(self.add_page_btn)
        corner_layout.addSpacing(6)

        self.import_btn = QPushButton()
        self.import_btn.setObjectName("settingsBtn")
        self.import_btn.setFixedSize(28, 28)
        self.import_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.import_btn.setFocusPolicy(Qt.NoFocus)
        self.import_btn.setToolTip(t("main.import_tooltip"))
        self.import_btn.setIcon(QIcon(self._arrow_tray_pixmap(up=False)))
        self.import_btn.setIconSize(QSize(16, 16))
        self.import_btn.clicked.connect(self.import_markdown)
        corner_layout.addWidget(self.import_btn)

        self.export_btn = QPushButton()
        self.export_btn.setObjectName("settingsBtn")
        self.export_btn.setFixedSize(28, 28)
        self.export_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.export_btn.setFocusPolicy(Qt.NoFocus)
        self.export_btn.setToolTip(t("main.export_tooltip"))
        self.export_btn.setIcon(QIcon(self._arrow_tray_pixmap(up=True)))
        self.export_btn.setIconSize(QSize(16, 16))
        self.export_btn.clicked.connect(self.export_markdown)
        corner_layout.addWidget(self.export_btn)

        self.settings_btn = QPushButton()
        self.settings_btn.setObjectName("settingsBtn")
        self.settings_btn.setFixedSize(28, 28)
        self.settings_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.settings_btn.setFocusPolicy(Qt.NoFocus)
        self.settings_btn.setToolTip(t("main.settings_tooltip"))
        self.settings_btn.setIcon(QIcon(self._gear_pixmap()))
        self.settings_btn.setIconSize(QSize(16, 16))
        self.settings_btn.clicked.connect(self.open_settings)
        corner_layout.addWidget(self.settings_btn)

        # ---- 底部栏上沿分隔线(与顶部同款)----
        self.bottom_sep = add_section_sep()

        v.addWidget(self.corner_bar)

        # 悬停时钟时弹出的每日格言气泡(浮在容器最上层,手动定位)
        self.quote_bubble = QuoteBubble(self.container)

        # 首次按持久化状态决定是否显示日期时间
        self.clock_btn.set_active(self.settings.show_clock)
        self._apply_clock_visible(self.settings.show_clock)

        self.load_tasks()
        self._restore_window_geometry()

        self._lock_shortcut = QShortcut(QKeySequence("Ctrl+L"), self)
        self._lock_shortcut.activated.connect(self.toggle_locked)

        # 让边缘缩放对"可见深色块边缘"生效:给容器及所有子控件开鼠标追踪 + 事件过滤
        self._install_edge_watch(self.container)
        self._edge_watch_ready = True

    # ---- 边缘缩放:让 container 及子控件把鼠标事件转给窗口做边缘检测 ----
    def _watch_widget(self, w):
        w.setMouseTracking(True)
        w.installEventFilter(self)
        for c in w.findChildren(QWidget):
            c.setMouseTracking(True)
            c.installEventFilter(self)

    def _install_edge_watch(self, root):
        self._watch_widget(root)

    def eventFilter(self, obj, event):
        et = event.type()
        # 悬停时钟/离开时显示或收起每日格言气泡
        if obj is getattr(self, "clock_label", None):
            if et == QEvent.Enter:
                self._show_quote_bubble()
            elif et == QEvent.Leave:
                self._hide_quote_bubble()
        # 时钟格子变宽变窄时重新挑时间文案,并让表情包始终紧跟文字
        if obj is getattr(self, "clock_area", None) and et == QEvent.Resize:
            self.clock_label._fit_avail(self._clock_avail_width())
            return False
        if et == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            pos = self.mapFromGlobal(event.globalPosition().toPoint())
            direction = self._edge(pos)
            if direction is not None:
                # 角落区域与底部操作按钮重叠时,优先让按钮处理点击;
                # 边(非角)仍照常启动缩放。
                corners = ("topleft", "topright", "bottomleft", "bottomright")
                if isinstance(obj, QAbstractButton) and direction in corners:
                    return False
                self._resize_dir = direction
                self._resize_start_geo = self.frameGeometry()
                self._resize_origin = event.globalPosition().toPoint()
                return True  # 消费,防止子控件把它当普通点击
        elif et == QEvent.MouseMove:
            if self._resize_dir is not None and (event.buttons() & Qt.LeftButton):
                self._do_resize(event.globalPosition().toPoint())
                return True
            if not event.buttons():
                pos = self.mapFromGlobal(event.globalPosition().toPoint())
                direction = self._edge(pos)
                self._apply_edge_cursor(direction)
        elif et == QEvent.MouseButtonRelease:
            if self._resize_dir is not None:
                self._resize_dir = None
                self._resize_start_geo = None
                self._resize_origin = None
                self._apply_edge_cursor(None)
                return True
        return super().eventFilter(obj, event)

    # ---- 边缘虚化(缓存成位图,避免每次重绘都画 14 层矢量图形)----
    def paintEvent(self, event):
        super().paintEvent(event)
        if self.width() <= 0 or self.height() <= 0:
            return
        p = QPainter(self)
        p.drawPixmap(0, 0, self._edge_fade_pixmap())
        p.end()

    def _screen_dpr(self):
        """窗口所在屏幕的设备像素比(副屏高DPI下图标不糊)。"""
        try:
            screen = (
                QApplication.screenAt(self.frameGeometry().center())
                or QApplication.primaryScreen()
            )
            return (screen.devicePixelRatio() if screen else None) or 1.0
        except Exception:
            return 1.0

    def _edge_fade_pixmap(self):
        """返回当前尺寸+主题下的羽化位图,命中缓存时直接复用。"""
        key = (self.width(), self.height(), id(self.theme))
        if self._fade_pixmap is not None and self._fade_key == key:
            return self._fade_pixmap
        dpr = self._screen_dpr()
        pm = QPixmap(int(self.width() * dpr), int(self.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        self._paint_edge_fade(p)
        p.end()
        self._fade_pixmap = pm
        self._fade_key = key
        return pm

    def _paint_edge_fade(self, p):
        """容器边缘向外逐渐虚化(羽化),替代硬阴影。

        从容器边缘向外画多层同心圆角矩形的"环带"(外扩矩形减去容器矩形),
        越往外 alpha 越低,形成背景色→透明的柔和过渡。
        环带画法保证容器内部不被叠加任何颜色,透明度与滑杆值一致。
        """
        cr = QRectF(self.container.geometry())
        radius = 8.0
        fade = 7.0       # 虚化区域宽度(略小于 8px 外边距)
        layers = 14
        base = self.theme.edge_fade_color
        # 羽化强度随背景透明度等比缩放:低透明度时不再残留一圈可见薄雾
        fade_strength = self.theme.bg_opacity / 255.0
        p.setPen(Qt.NoPen)
        inner = QPainterPath()
        inner.addRoundedRect(cr, radius, radius)
        for i in range(layers, 0, -1):
            expand = fade * i / layers
            # 越贴近容器边缘越不透明,最外层趋近全透明
            alpha = int(56 * fade_strength * (1.0 - (i - 1) / layers))
            rect = cr.adjusted(-expand, -expand, expand, expand)
            r = radius + expand
            ring = QPainterPath()
            ring.addRoundedRect(rect, r, r)
            p.setBrush(QColor(base.red(), base.green(), base.blue(), alpha))
            p.drawPath(ring.subtracted(inner))  # 只画容器外的那圈环

    # ---- 加载 ----
    def _update_empty_hint(self):
        """无活跃任务时显示引导提示。"""
        self._empty_hint.setVisible(not self._active_items)

    def load_tasks(self):
        # 清理上次退出时残留的空任务(新建后未输入即退出所致);
        # 带子项的空任务可能是没写名字的分组,不能连带子项一起清掉
        empty_ids = [
            t.id for t in self.store.active_tasks()
            if not t.text.strip() and not self.store.active_children(t.id)
        ]
        if empty_ids:
            self.store.permanent_delete(empty_ids)
        for t in self.store.ordered_active(
            True, self.store.current_page_id,
        ):
            self._add_item_widget(t, focus=False, animate=False)
        self._sync_tree()
        self._update_empty_hint()
        self._refresh_pager()

    def _add_item_widget(self, task, focus=True, animate=True, position=None):
        item = TaskItem(task)
        item.set_theme(self.theme)
        item.set_text_hidden(self._text_hidden)
        item.completed.connect(self.on_complete)
        item.text_changed.connect(self.on_text_changed)
        item.delete_requested.connect(self.on_delete)
        item.collapse_toggled.connect(self.on_toggle_collapse)
        item.subtask_requested.connect(self.on_add_subtask)
        item.star_toggled.connect(self.on_star_changed)
        item.keyword_changed.connect(self.on_link_keyword_changed)
        item.private_changed.connect(self.on_private_changed)
        item.link_private_changed.connect(self.on_link_private_changed)
        item.detail_requested.connect(self.open_task_detail)
        item.detail_changed.connect(self.on_detail_changed)
        item.image_pasted.connect(self.on_task_image_pasted)
        item.image_open.connect(self.on_task_image_open)
        item.image_remove.connect(self.on_task_image_removed)
        item.drag_started.connect(self._on_task_drag_started)
        item.drag_moved.connect(self._on_task_drag_moved)
        item.drag_finished.connect(self._on_task_drag_finished)
        # 插到加号按钮之前(加号始终紧跟最后一个任务)
        if position is None:
            position = self.list_layout.indexOf(self._inline_add_btn)
        self.list_layout.insertWidget(position, item)
        self._active_items[task.id] = item
        if self._edge_watch_ready:
            self._watch_widget(item)  # 新任务行也纳入边缘检测
        if animate:
            self._fade_in(item)
        if focus:
            item.start_edit()
        self._update_empty_hint()
        return item

    def _sync_tree(self):
        """按数据层顺序刷新行顺序、缩进、折叠箭头与可见性。

        列表布局里始终保留全部展示行(折叠的子项只是隐藏,不是移除),
        这样布局索引与树序一一对应,拖拽和缩进都不用做索引换算。
        """
        inline = True
        tasks = self.store.ordered_active(inline, self.store.current_page_id)
        ids = {task.id for task in tasks}
        layout_dirty = False
        for task in tasks:
            if task.id not in self._active_items:
                self._add_item_widget(task, focus=False, animate=True)
                layout_dirty = True
        for tid in list(self._active_items):
            if tid not in ids:
                anim = self._reorder_anims.pop(tid, None)
                if anim is not None:
                    anim.stop()
                item = self._active_items.pop(tid)
                self.list_layout.removeWidget(item)
                item.deleteLater()
                layout_dirty = True
        for tid in list(self._detail_wins):
            if tid not in ids:
                self._close_detail_window(tid)

        for index, task in enumerate(tasks):
            item = self._active_items[task.id]
            current = self.list_layout.itemAt(index)
            if current is not None and current.widget() is item:
                continue
            self.list_layout.removeWidget(item)
            self.list_layout.insertWidget(index, item)
            layout_dirty = True

        for task in tasks:
            item = self._active_items[task.id]
            children = self.store.displayed_children(task.id, inline)
            parent = self.store.get(task.parent_id) if task.parent_id else None
            item.set_tree_state(
                1 if task.parent_id else 0,
                bool(children),
                task.collapsed,
            )
            visible = not (parent is not None and parent.collapsed)
            # 窗口可见时隐藏/显示会改变布局;窗口未显示时 isVisible() 恒为 False,
            # 不能拿它判断,交给创建时的 activate 处理。
            if self.isVisible() and item.isVisible() != visible:
                layout_dirty = True
            item.setVisible(visible)
            item.set_completed(task.completed)
            item.set_attention(task.attention)
        if layout_dirty:
            self.list_layout.activate()
        self._update_empty_hint()

    def _fade_in(self, item):
        """新任务行淡入,完成后移除特效减少渲染开销。"""
        effect = QGraphicsOpacityEffect(item)
        effect.setOpacity(0)
        item.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity")
        anim.setDuration(220)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.finished.connect(lambda: item.setGraphicsEffect(None))
        item._fade_anim = anim  # 持有引用,防止动画被提前回收
        anim.start()

    # ---- 操作 ----
    def add_task(self):
        if self._locked:
            return
        task = self.store.add("")
        self._add_item_widget(task, focus=True)
        self._sync_tree()

    def on_complete(self, task_id):
        """圆点点击轮换:圆圈 → 对号 → 关注(小旗) → 圆圈。"""
        task = self.store.get(task_id)
        if task is None:
            return
        if task.completed:
            # 已完成 → 关注:从完成里拿回列表,但不算完成
            self.store.restore(task_id, keep_position=True)
            self.store.set_attention(task_id, True)
            self._sync_tree()
            return
        if task.attention:
            self.store.set_attention(task_id, False)
            self._sync_tree()
            return
        children = self.store.active_children(task_id)
        if task.text.strip() == "" and not children:
            # 空任务:直接删除,不进已完成栏
            self.on_delete(task_id, permanent=True)
            return
        self.store.complete(task_id)
        self._sync_tree()

    def on_restore(self, task_id):
        self.store.restore(task_id, keep_position=True)
        self._sync_tree()

    def on_text_changed(self, task_id, text):
        self.store.update_text(task_id, text)

    def on_star_changed(self, task_id, starred):
        self.store.set_starred(task_id, starred)

    def on_private_changed(self, task_id, private):
        """单条隐私切换后落盘;行内已自行切到遮罩态。行切到隐藏时关掉详情窗。"""
        self.store.set_private(task_id, private)
        if private:
            self._close_detail_window(task_id)

    def on_link_private_changed(self, task_id, link_private):
        """链接隐私切换后落盘;行内已自行收起或恢复打开入口。"""
        self.store.set_link_private(task_id, link_private)

    def on_detail_changed(self, task_id, detail_page):
        """右键设为/取消详情页后持久化;取消时一并关掉打开的详情窗口。"""
        self.store.set_detail_page(task_id, detail_page)
        if not detail_page:
            self._close_detail_window(task_id)

    def on_detail_text_saved(self, task_id, text):
        """详情窗口自动保存:同步数据层与列表行的首行摘要。"""
        task = self.store.get(task_id)
        if task is None or task.text == text:
            return
        self.store.update_text(task_id, text)
        item = self._active_items.get(task_id)
        if item is not None:
            item.set_task_text(text)

    def open_task_detail(self, task_id):
        """打开任务的独立详情编辑窗口;已有窗口则前置激活。"""
        task = self.store.get(task_id)
        if task is None or not task.detail_page:
            return
        if self._text_hidden or task.private:
            return
        win = self._detail_wins.get(task_id)
        if win is not None:
            win.show()
            win.raise_()
            win.activateWindow()
            return
        win = DetailWindow(
            task_id, task.text, self.theme,
            read_only=self._locked, parent=self,
        )
        win.text_saved.connect(self.on_detail_text_saved)
        win.closed.connect(self._on_detail_closed)
        self._detail_wins[task_id] = win
        win.show()
        win.raise_()
        win.activateWindow()

    def _on_detail_closed(self, task_id):
        self._detail_wins.pop(task_id, None)

    def _close_detail_window(self, task_id):
        win = self._detail_wins.pop(task_id, None)
        if win is not None:
            win.close()

    def _close_all_detail_windows(self):
        for task_id in list(self._detail_wins):
            self._close_detail_window(task_id)

    def on_link_keyword_changed(self, task_id, keyword):
        """关键词就地编辑提交后持久化;输入框由行内自己收起。"""
        self.store.set_link_keyword(task_id, keyword)

    def on_task_image_pasted(self, task_id, data):
        """编辑框里粘贴的截图:追加到数据目录并立即显示图片角标。"""
        task = self.store.get(task_id)
        if task is None:
            return
        if len(task.images) >= MAX_IMAGES:
            dialogs.warning(
                self, APP_NAME, t("task.image_limit", limit=MAX_IMAGES))
            return
        if not self.store.append_image(task_id, data):
            dialogs.warning(self, APP_NAME, t("task.image_save_failed"))
            return
        item = self._active_items.get(task_id)
        if item is not None:
            item.refresh_image()

    def on_task_image_open(self, task_id):
        """点击图片入口:一张直接打开;多张先选第几张再打开。"""
        task = self.store.get(task_id)
        files = self.store.image_files(task) if task is not None else []
        if not files:
            if task is not None and task.images:
                self.store.clear_images(task_id)
                item = self._active_items.get(task_id)
                if item is not None:
                    item.refresh_image()
            return
        if len(files) == 1:
            self._open_image_file(files[0][1])
            return
        menu = QMenu(self)
        style_menu(menu, self.theme)
        choices = []
        for index, (_, path) in enumerate(files, start=1):
            choices.append((
                menu.addAction(t("task.image_item", n=index)), path,
            ))
        chosen = menu.exec(QCursor.pos())
        for action, path in choices:
            if chosen is action:
                self._open_image_file(path)
                return

    @staticmethod
    def _open_image_file(path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def on_task_image_removed(self, task_id, rel=""):
        """移除截图:rel 为空清空全部,否则只删指定那一张。"""
        if rel:
            self.store.remove_image(task_id, rel)
        else:
            self.store.clear_images(task_id)
        item = self._active_items.get(task_id)
        if item is not None:
            item.refresh_image()

    def keyPressEvent(self, event):
        """窗口级快捷键:Q/E 翻页。

        窗口获得键盘焦点且没在编辑任务文本时生效。编辑框会自己消费
        字母和 Tab(保持输入法/制表符的默认行为),不会走到这里。
        """
        if event.modifiers() == Qt.NoModifier:
            if event.key() == Qt.Key_Q:
                self.switch_page(-1)
                return
            if event.key() == Qt.Key_E:
                self.switch_page(1)
                return
        super().keyPressEvent(event)

    # ---- 层级操作 ----
    def on_toggle_collapse(self, task_id):
        if self._locked:
            return
        if self.store.toggle_collapse(task_id, True) is None:
            return
        self._sync_tree()

    def on_add_subtask(self, task_id):
        """行尾加号:给这条任务新建子项,并直接进入编辑。"""
        if self._locked:
            return
        parent = self.store.get(task_id)
        if parent is None or parent.parent_id:
            return      # 只支持两层
        task = self.store.add("", parent_id=task_id)
        self._sync_tree()
        item = self._active_items.get(task.id)
        if item is None:
            return
        item.start_edit()
        self._reveal_item(item)

    def _reveal_item(self, item):
        """把刚建的行滚进可视区:子项可能落在窗口下方看不见。"""
        def reveal():
            try:
                self.scroll.ensureWidgetVisible(item, 0, 12)
            except RuntimeError:
                pass    # 行已被删掉(新建后没输入内容)

        QTimer.singleShot(0, reveal)

    def _ordered_task_items(self):
        return [
            self.list_layout.itemAt(index).widget()
            for index in range(self.list_layout.count())
            if isinstance(self.list_layout.itemAt(index).widget(), TaskItem)
        ]

    def _on_task_drag_started(self, task_id, global_pos):
        if self._locked or task_id not in self._active_items:
            return
        self._dragged_task_id = task_id
        self._task_drag_global_pos = global_pos
        self._task_drag_order_changed = False
        self._task_drag_scroll_timer.start()

    def _on_task_drag_moved(self, task_id, global_pos):
        if task_id != self._dragged_task_id:
            return
        self._task_drag_global_pos = global_pos
        self._reorder_dragged_task(global_pos)

    def _dragged_block(self):
        """被拖拽的行连同它的子行:折叠时子行也得跟着走,否则结构会散。"""
        dragged_id = self._dragged_task_id
        if dragged_id is None:
            return []
        block = []
        for task in [self.store.get(dragged_id)] + self.store.children_of(dragged_id):
            if task is None:
                continue
            item = self._active_items.get(task.id)
            if item is not None:
                block.append(item)
        return block

    def _drag_signature(self):
        return [(item.task.id, item.level) for item in self._ordered_task_items()]

    def _drop_slot(self, items, block, pointer_y):
        """算出插入位置:(插到哪一行之前, 新层级);None 表示插到末尾。

        层级跟随插入点下面那一行——落在子项区就变成那一组的子项,
        落在顶层行之间就是顶层,末尾跟随最后一行的层级。
        """
        visible = [item for item in items if item not in block and item.isVisible()]
        boundary = len(visible)
        for index, item in enumerate(visible):
            if pointer_y < item.geometry().center().y():
                boundary = index
                break
        if boundary < len(visible):
            anchor = visible[boundary]
            level = 1 if anchor.task.parent_id else 0
        elif visible:
            anchor = None
            level = 1 if visible[-1].task.parent_id else 0
        else:
            anchor, level = None, 0
        # 带子项的块只能在顶层移动:落到子项区就改插到该组之前(或列表末尾)
        if level > 0 and len(block) > 1:
            level = 0
            if anchor is not None:
                group_id = anchor.task.parent_id
                anchor = next(
                    (item for item in visible if item.task.id == group_id), None
                )
        return anchor, level

    def _block_already_there(self, block, dragged, anchor, level):
        """插入结果与现状一致时无需搬移整块。"""
        if dragged.level != level:
            return False
        first = self.list_layout.indexOf(block[0])
        if first < 0:
            return False
        if any(
            self.list_layout.indexOf(widget) != first + offset
            for offset, widget in enumerate(block)
        ):
            return False
        following_index = first + len(block)
        following = (
            self.list_layout.itemAt(following_index).widget()
            if following_index < self.list_layout.count()
            else None
        )
        return following is (anchor if anchor is not None else self._inline_add_btn)

    def _reorder_dragged_task(self, global_pos):
        block = self._dragged_block()
        if not block:
            return
        dragged = block[0]
        items = self._ordered_task_items()
        if dragged not in items:
            return

        pointer_y = self.list_widget.mapFromGlobal(global_pos).y()
        anchor, level = self._drop_slot(items, block, pointer_y)
        # 鼠标每动一下都会进来:落点没变就提前返回,别做移除/插回与动画
        if self._block_already_there(block, dragged, anchor, level):
            return

        before = self._drag_signature()
        before_geom = {item.task.id: item.geometry() for item in items}

        for widget in block:
            self.list_layout.removeWidget(widget)
        if anchor is not None:
            insert_at = self.list_layout.indexOf(anchor)
        else:
            insert_at = self.list_layout.indexOf(self._inline_add_btn)
        if insert_at < 0:
            insert_at = max(0, self.list_layout.count() - 1)
        for offset, widget in enumerate(block):
            self.list_layout.insertWidget(insert_at + offset, widget)
        dragged.set_level(level)
        self.list_layout.activate()
        self._animate_reorder_moves(before_geom)
        # 标志必须"一旦变过就保持":真实拖动是一小步一小步移动的,最后几步
        # 往往不改变顺序,若每次都覆盖成 False,松手时就会丢掉整次拖动。
        if self._drag_signature() != before:
            self._task_drag_order_changed = True

    def _animate_reorder_moves(self, before_geom):
        """拖拽换位时让行平滑滑到新位置(挤走),而不是瞬间跳动。

        布局本身不能动画:先把布局排好拿到目标几何,再把行挪回拖动前的
        位置,用 QPropertyAnimation 补间回去。动画期间若再次换位,会先停掉
        旧动画并从当前实际位置重新补间。
        """
        for item in self._ordered_task_items():
            old = before_geom.get(item.task.id)
            if old is None:
                continue
            target = item.geometry()
            if old.topLeft() == target.topLeft():
                continue
            prev = self._reorder_anims.pop(item.task.id, None)
            if prev is not None:
                prev.stop()
            item.move(old.topLeft())
            anim = QPropertyAnimation(item, b"pos", self)
            anim.setDuration(150)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            anim.setStartValue(old.topLeft())
            anim.setEndValue(target.topLeft())
            anim.finished.connect(
                lambda tid=item.task.id, a=anim: self._forget_reorder_anim(tid, a)
            )
            self._reorder_anims[item.task.id] = anim
            anim.start(QAbstractAnimation.DeleteWhenStopped)

    def _forget_reorder_anim(self, task_id, anim):
        if self._reorder_anims.get(task_id) is anim:
            self._reorder_anims.pop(task_id, None)

    def _auto_scroll_task_drag(self):
        if self._dragged_task_id is None or self._task_drag_global_pos is None:
            self._task_drag_scroll_timer.stop()
            return
        viewport = self.scroll.viewport()
        pos = viewport.mapFromGlobal(self._task_drag_global_pos)
        margin = 28
        delta = 0
        if pos.y() < margin:
            delta = -12
        elif pos.y() > viewport.height() - margin:
            delta = 12
        if delta == 0:
            return
        bar = self.scroll.verticalScrollBar()
        old_value = bar.value()
        bar.setValue(old_value + delta)
        if bar.value() != old_value:
            self._reorder_dragged_task(self._task_drag_global_pos)

    def _on_task_drag_finished(self, task_id):
        if task_id != self._dragged_task_id:
            return
        self._task_drag_scroll_timer.stop()
        if self._task_drag_order_changed:
            rows = [(item.task.id, item.level) for item in self._ordered_task_items()]
            self.store.apply_tree_layout(
                rows, True,
                page_id=self.store.current_page_id,
            )
        self._dragged_task_id = None
        self._task_drag_global_pos = None
        self._task_drag_order_changed = False
        self._sync_tree()

    def on_delete(self, task_id, permanent=False):
        task = self.store.get(task_id)
        # 从未有过内容的任务(如点 + 后未输入直接取消)不留历史记录;
        # 但它要是已经带了子项,就不能顺手把整组永久删掉
        if (
            task is not None
            and not task.completed
            and task.text.strip() == ""
            and not self.store.active_children(task_id)
        ):
            permanent = True
        if permanent:
            deleted = self.store.permanent_delete([task_id])
        else:
            deleted = [self.store.delete(task_id)]
        if not deleted or deleted[0] is None:
            return
        self._sync_tree()

    def _restore_window_geometry(self):
        width = self.settings.window_width or 320
        height = self.settings.window_height or 460
        x = self.settings.window_x
        y = self.settings.window_y
        if x is None or y is None:
            self.resize(width, height)
            return
        primary = QApplication.primaryScreen()
        target = next(
            (screen for screen in QApplication.screens()
             if screen.availableGeometry().contains(x, y)),
            primary,
        )
        if target is None:
            self.setGeometry(x, y, width, height)
            return
        available = target.availableGeometry()
        width = min(max(MIN_W, width), available.width())
        height = min(max(MIN_H, height), available.height())
        x = min(max(x, available.left()), available.right() - width + 1)
        y = min(max(y, available.top()), available.bottom() - height + 1)
        self.setGeometry(x, y, width, height)

    # ---- 翻页 ----
    def _page_total(self):
        return max(1, len(self.store.pages))

    def _page_number(self):
        return self.store.page_index() + 1

    def _muted_icon_color(self):
        color = QColor(self.theme.icon_color)
        color.setAlpha(70)
        return color

    def _refresh_pager(self):
        index = self._page_number()
        total = self._page_total()
        self.page_label.setText(f"{index}/{total}")
        self.page_label.setToolTip(t("page.tooltip", index=index, total=total))
        self.page_label.setStyleSheet(
            f"color: {self.theme.fixed_footer_color.name()}; font-size: 11px;"
        )
        has_prev = index > 1
        has_next = index < total
        self.prev_page_btn.setEnabled(has_prev)
        self.next_page_btn.setEnabled(has_next)
        # 禁用时换成普通箭头光标,免得按钮看着"可点"
        self.prev_page_btn.setCursor(
            QCursor(Qt.PointingHandCursor if has_prev else Qt.ArrowCursor))
        self.next_page_btn.setCursor(
            QCursor(Qt.PointingHandCursor if has_next else Qt.ArrowCursor))
        self.prev_page_btn.setIcon(QIcon(self._chevron_pixmap(
            "left", color=None if has_prev else self._muted_icon_color())))
        self.next_page_btn.setIcon(QIcon(self._chevron_pixmap(
            "right", color=None if has_next else self._muted_icon_color())))

    def _clear_page_fade(self):
        if self._page_fade_group is not None:
            self._page_fade_group.stop()
            self._page_fade_group.deleteLater()
            self._page_fade_group = None
        for target in self._page_fade_targets:
            target.setGraphicsEffect(None)
        self._page_fade_targets = []

    def _reload_page_fading(self):
        """换页后让新内容淡入,避免整块列表瞬间跳变成另一页。

        先把列表压到全透明再重建,重建完从当前不透明度补间到 1;
        连续点箭头时停掉上一段动画、复用新特效重来,不会叠出多段淡入。
        """
        self._clear_page_fade()
        targets = [self.list_widget]
        group = QParallelAnimationGroup(self)
        for target in targets:
            effect = QGraphicsOpacityEffect(target)
            effect.setOpacity(0.0)
            target.setGraphicsEffect(effect)
            anim = QPropertyAnimation(effect, b"opacity", group)
            anim.setDuration(180)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            group.addAnimation(anim)
        self._page_fade_targets = targets
        self._page_fade_group = group
        self._reload_task_views()
        group.finished.connect(self._clear_page_fade)
        group.start()

    def switch_page(self, delta):
        index = self.store.page_index() + delta
        index = max(0, min(index, len(self.store.pages) - 1))
        page_id = self.store.pages[index]
        if page_id == self.store.current_page_id:
            return
        self._drop_left_page_if_empty()
        self.store.set_current_page(page_id)
        self._reload_page_fading()

    def _drop_left_page_if_empty(self):
        """翻页离开空页时顺手删掉,免得空页越积越多。

        目标页按 id 记录,删掉当前页后索引会前移,不能再用旧下标落位。
        锁定态不自动改数据;始终至少保留一页。
        """
        if self._locked:
            return
        page_id = self.store.current_page_id
        if len(self.store.pages) > 1 and self.store.page_is_empty(page_id):
            self.store.remove_page(page_id)

    def add_page(self):
        if self._locked:
            return
        self.store.add_page()
        self._reload_page_fading()

    def _show_page_menu(self, global_pos):
        if self._locked:
            return
        menu = QMenu(self)
        style_menu(menu, self.theme)
        act_delete = menu.addAction(t("page.delete_menu"))
        if len(self.store.pages) <= 1:
            act_delete.setEnabled(False)
        if menu.exec(global_pos) is act_delete:
            self.delete_current_page()

    def delete_current_page(self):
        if self._locked or len(self.store.pages) <= 1:
            return
        index = self._page_number()
        answer = QMessageBox.question(
            self, t("page.delete_menu"),
            t("page.delete_confirm", index=index),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        if self.store.delete_page():
            self._reload_page_fading()

    # ---- 标题栏时钟 ----
    def _clock_variants(self):
        """由长到短的候选文本,标签按可用宽度挑第一条放得下的。"""
        now = datetime.now()
        wd = weekday_label(now)
        date = now.strftime("%Y-%m-%d")
        short = now.strftime("%m-%d")
        hm = now.strftime("%H:%M")
        if get_language() == "en":
            return [
                f"{date} {wd} {hm}", f"{short} {wd} {hm}",
                f"{short} {hm}", f"{wd} {hm}", hm,
            ]
        return [
            f"{date} {wd} {hm}", f"{short} {wd} {hm}",
            f"{short} {hm}", f"{wd} {hm}", hm,
        ]

    def _update_clock(self):
        # 周五笑脸不依赖时钟开关,跟着每秒的时钟节拍刷新
        self._sync_friday_face()
        # 窗口未显示时 isVisible() 恒为 False,用设置状态判断是否在刷新
        if not self.settings.show_clock:
            return
        variants = self._clock_variants()
        self.clock_label.set_variants(variants)
        # 容器宽度不随文本变化,拿它的可用宽度重新挑一次,避免标签停留在最短档
        self.clock_label._fit_avail(self._clock_avail_width())

    def _show_quote_bubble(self):
        """悬停时间时显示当日格言;时钟未显示或词库为空时不弹。"""
        if not self.clock_label.isVisible():
            return
        quote = pick_quote(datetime.now().date(), get_language())
        if quote is None:
            return
        text, author = quote
        body = f"{text}\n—— {author}" if author else text
        # 时钟图标画在按钮内部(圆心 14px、半径 7.2px),文字左缘要对齐
        # 图标的视觉左缘,而不是按钮外框
        icon_pos = self.clock_btn.mapTo(self.container, QPoint(0, 0))
        left = max(4, icon_pos.x() + 6)
        avail = max(120, self.container.width() - left - 6)
        self.quote_bubble.set_quote(body, avail)
        x = max(4, min(
            left,
            self.container.width() - self.quote_bubble.width() - 4,
        ))
        clock_pos = self.clock_label.mapTo(self.container, QPoint(0, 0))
        y = clock_pos.y() - self.quote_bubble.height() - 6
        if y < 4:  # 上方放不下时改到时钟下方
            y = clock_pos.y() + self.clock_label.height() + 6
        y = max(4, min(y, self.container.height() - self.quote_bubble.height() - 4))
        self.quote_bubble.move(x, y)
        self.quote_bubble.raise_()
        self.quote_bubble.show()

    def _hide_quote_bubble(self):
        self.quote_bubble.hide()

    def _clock_avail_width(self):
        layout = self.clock_area.layout()
        return max(
            0,
            self.clock_area.width() - self.friday_face.width() - layout.spacing(),
        )

    def _sync_friday_face(self):
        # 锁定只隐藏操作按钮,周五笑脸是纯展示彩蛋,两种状态都保留
        self.friday_face.setVisible(self._is_friday())

    def _is_friday(self):
        return datetime.now().weekday() == 4

    def _apply_clock_visible(self, show):
        # 时钟在底部栏显示,与标题栏互不影响:标题、顶部图标始终不变
        self.clock_btn.set_active(show)
        self.clock_label.setVisible(show)
        if show:
            self._update_clock()
        else:
            self._hide_quote_bubble()
        self._sync_friday_face()

    def set_clock_visible(self, show):
        self.settings.show_clock = show
        self._apply_clock_visible(show)
        self._settings_dirty = True
        self._settings_save_timer.start()

    def _chevron_pixmap(self, direction, size=14, color=None):
        """用 QPainter 画矢量 chevron:浮点坐标严格对称 + 按所在屏幕 DPR 高清渲染,不糊。"""
        if color is None:
            color = self.theme.icon_color
        dpr = self._screen_dpr()
        pm = QPixmap(int(size * dpr), int(size * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        pen = p.pen()
        pen.setColor(color)
        pen.setWidthF(max(1.5, size * 0.16))
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)

        cx = cy = size / 2.0
        off = size * 0.20    # 顶点相对中心的横向偏移
        off2 = size * 0.32   # 两臂展开的纵向偏移
        if direction == "down":
            p.drawLine(QPointF(cx - off2, cy - off), QPointF(cx, cy + off))
            p.drawLine(QPointF(cx, cy + off), QPointF(cx + off2, cy - off))
        elif direction == "left":
            p.drawLine(QPointF(cx + off, cy - off2), QPointF(cx - off, cy))
            p.drawLine(QPointF(cx - off, cy), QPointF(cx + off, cy + off2))
        else:  # right
            p.drawLine(QPointF(cx - off, cy - off2), QPointF(cx + off, cy))
            p.drawLine(QPointF(cx + off, cy), QPointF(cx - off, cy + off2))
        p.end()
        return pm

    def _plus_pixmap(self, size=16, color=None):
        """新建页图标:与图标组同一笔触的细加号。"""
        if color is None:
            color = self.theme.icon_color
        dpr = self._screen_dpr()
        pm = QPixmap(int(size * dpr), int(size * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(color, max(1.4, size * 0.14))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        cx = cy = size / 2.0
        arm = size * 0.30
        p.drawLine(QPointF(cx - arm, cy), QPointF(cx + arm, cy))
        p.drawLine(QPointF(cx, cy - arm), QPointF(cx, cy + arm))
        p.end()
        return pm

    def _gear_pixmap(self, size=16, color=None):
        """画设置图标:凹边削角螺母造型 + 中心小圆孔(定稿 nut3_B)。

        尖头六边形(上下为角),每条边用二次贝塞尔曲线向中心内凹,
        六个角各削去一小段平面,细线条 + 小圆孔。
        """
        if color is None:
            color = self.theme.icon_color
        dpr = self._screen_dpr()
        pm = QPixmap(int(size * dpr), int(size * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        cx = cy = size / 2.0
        center = QPointF(cx, cy)
        hex_r = size * 0.44          # 顶点半径
        stroke_w = max(1.0, size * 0.085)  # 细线条
        chamfer = size * 0.10        # 削角长度
        depth = size * 0.12          # 边中点向中心内凹的深度
        # 尖头六边形顶点(上下为角)
        verts = [
            QPointF(
                cx + math.cos(math.radians(90 + i * 60)) * hex_r,
                cy + math.sin(math.radians(90 + i * 60)) * hex_r,
            )
            for i in range(6)
        ]
        path = QPainterPath()
        path.moveTo(_on_segment(verts[0], verts[1], chamfer))
        for i in range(6):
            a = verts[i]
            b = verts[(i + 1) % 6]
            nxt = verts[(i + 2) % 6]
            # 边 a→b 的内凹曲线:控制点 = 边中点向中心拉 depth
            mid = QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2)
            path.quadTo(_on_segment(mid, center, depth), _on_segment(b, a, chamfer))
            # 顶点 b 的削角小平面(微圆角由 RoundJoin 提供)
            path.lineTo(_on_segment(b, nxt, chamfer))
        path.closeSubpath()
        pen = QPen(color, stroke_w)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        # 中心小圆孔
        p.drawEllipse(center, size * 0.11, size * 0.11)
        p.end()
        return pm

    def _arrow_tray_pixmap(self, up, size=16, color=None):
        """导出/加载图标:托盘 + 向上(导出)/向下(加载)箭头。"""
        if color is None:
            color = self.theme.icon_color
        dpr = self._screen_dpr()
        pm = QPixmap(int(size * dpr), int(size * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(color, max(1.3, size * 0.09))
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        s = size / 16.0
        # 托盘:底部 U 形
        p.drawLine(QPointF(3.2 * s, 9.2 * s), QPointF(3.2 * s, 12.6 * s))
        p.drawLine(QPointF(3.2 * s, 12.6 * s), QPointF(12.8 * s, 12.6 * s))
        p.drawLine(QPointF(12.8 * s, 12.6 * s), QPointF(12.8 * s, 9.2 * s))
        cx = 8.0 * s
        if up:
            tip, tail = 4.2 * s, 10.9 * s
            head = 6.4 * s
        else:
            tip, tail = 10.9 * s, 4.2 * s
            head = 8.7 * s
        p.drawLine(QPointF(cx, tail), QPointF(cx, tip))
        p.drawLine(QPointF(cx - 2.3 * s, head), QPointF(cx, tip))
        p.drawLine(QPointF(cx + 2.3 * s, head), QPointF(cx, tip))
        p.end()
        return pm

    # ---- Markdown 导出/加载 ----
    def _default_dir(self):
        docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        return docs or str(Path.home())

    def export_markdown(self):
        """把当前全部任务存为带日期的 Markdown 文件(可选保存位置)。"""
        if self._locked:
            return
        name = f"{APP_NAME}-{datetime.now():%Y-%m-%d}.md"
        path, _ = QFileDialog.getSaveFileName(
            self, t("main.export_dialog_title"),
            str(Path(self._default_dir()) / name),
            "Markdown (*.md);;All files (*)",
        )
        if not path:
            return
        try:
            Path(path).write_text(build_markdown(self.store), encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(
                self, t("main.export_dialog_title"),
                t("main.export_failed", err=exc),
            )

    def import_markdown(self):
        """选择 Markdown 文件,追加到新页面或整体覆盖当前数据。"""
        if self._locked:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, t("main.import_dialog_title"), self._default_dir(),
            "Markdown (*.md *.markdown);;All files (*)",
        )
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            QMessageBox.warning(
                self, t("main.import_dialog_title"),
                t("main.import_failed", err=exc),
            )
            return
        pages, tasks = markdown_pages(text)
        if not tasks:
            QMessageBox.information(
                self, t("main.import_dialog_title"), t("main.import_empty"),
            )
            return
        mode = self._choose_import_mode()
        if mode is None:
            return
        if mode == "new":
            self.store.append_pages(tasks, pages)
        else:
            self.store.replace_tasks(tasks, pages)
        self._reload_task_views()

    def _choose_import_mode(self):
        """导入方式:返回 "new"(追加新页面)、"overwrite"(覆盖全部)或 None。"""
        box = dialogs.message_box(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle(t("main.import_dialog_title"))
        box.setText(t("main.import_choose"))
        new_btn = box.addButton(
            t("main.import_to_new_page"), QMessageBox.AcceptRole)
        over_btn = box.addButton(
            t("main.import_overwrite"), QMessageBox.DestructiveRole)
        box.addButton(t("common.cancel"), QMessageBox.RejectRole)
        box.setDefaultButton(new_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked is new_btn:
            return "new"
        if clicked is over_btn:
            return "overwrite"
        return None

    # ---- 设置 ----
    def open_settings(self):
        win = getattr(self, "_settings_win", None)
        if win is not None:
            # 窗口已存在(可能只是被关闭隐藏),直接显示
            win.show()
            win.raise_()
            win.activateWindow()
            return
        win = SettingsWindow(self.settings, parent=self)
        win.changed.connect(self._on_settings_changed)
        win.history_requested.connect(self.open_history)
        self._settings_win = win
        win.show()

    def open_history(self):
        win = getattr(self, "_history_win", None)
        if win is None:
            win = HistoryWindow(self.store, parent=self)
            win.changed.connect(self._reload_task_views)
            self._history_win = win
        win.refresh()
        win.set_text_hidden(self._text_hidden)
        win.show()
        win.raise_()
        win.activateWindow()

    def _reload_task_views(self):
        self._close_all_detail_windows()
        for item in self._active_items.values():
            self.list_layout.removeWidget(item)
            item.deleteLater()
        self._active_items.clear()
        for task in self.store.ordered_active(
            True, self.store.current_page_id,
        ):
            self._add_item_widget(task, focus=False, animate=False)
        self._sync_tree()
        self._refresh_pager()

    def _on_settings_changed(self):
        """设置变动立即预览，短时间内的连续磁盘写入合并保存。"""
        self.apply_theme()
        self._settings_dirty = True
        self._settings_save_timer.start()

    def _snapshot_geometry(self):
        """把当前窗口位置/大小写入 settings。"""
        self.settings.window_x = self.x()
        self.settings.window_y = self.y()
        self.settings.window_width = self.width()
        self.settings.window_height = self.height()

    def _flush_settings_save(self):
        if not self._settings_dirty:
            return
        self._settings_save_timer.stop()
        self.settings.save(self._settings_path)
        self._settings_dirty = False

    def _save_settings_on_quit(self):
        """退出前强制保存一次。

        菜单"退出"走 QApplication.quit(),不触发 closeEvent,
        若只依赖 closeEvent,窗口位置/大小会丢失。
        """
        self._snapshot_geometry()
        self._settings_dirty = True
        self._flush_settings_save()

    def apply_theme(self):
        """重新从 settings 生成主题并刷新所有 UI。"""
        self.theme = self.settings.to_theme()
        t = self.theme
        # 容器 QSS
        self.container.setStyleSheet(build_qss(t))
        # 全局字体
        self.setFont(QFont(t.font_family, 10))
        # 锁头
        self.header.lock_btn.set_theme(t)
        # 图钉与眼睛
        self.header.pin_btn.set_theme(t)
        self.header.eye_btn.set_theme(t)
        self.header.min_btn.set_theme(t)
        # 时钟开关
        self.clock_btn.set_theme(t)
        # 齿轮与导出/加载图标
        self.settings_btn.setIcon(QIcon(self._gear_pixmap()))
        self.export_btn.setIcon(QIcon(self._arrow_tray_pixmap(up=True)))
        self.import_btn.setIcon(QIcon(self._arrow_tray_pixmap(up=False)))
        self.add_page_btn.setIcon(QIcon(self._plus_pixmap()))
        # 翻页按钮与页码(含禁用态颜色)
        self._refresh_pager()
        # 任务项
        for item in self._active_items.values():
            item.set_theme(t)
        # 详情窗口
        for win in list(self._detail_wins.values()):
            win.set_theme(t)
        # 主题变了,羽化缓存失效
        self._fade_pixmap = None
        self._fade_key = None
        # 边缘虚化重画
        self.update()

    # ---- 锁定/解锁 ----
    def set_locked(self, locked):
        self._locked = locked
        # 锁头位置固定在右上角;锁上时先显示,鼠标移出窗口再隐藏(见 leaveEvent)
        self.header.lock_btn.set_locked(locked)
        for btn in self._header_icon_btns():
            btn.setVisible(True)
        self._inline_add_btn.setVisible(not locked)
        # 锁定只隐藏文件/设置操作按钮;时钟和翻页保留,锁定时也能看时间/翻页
        self.import_btn.setVisible(not locked)
        self.export_btn.setVisible(not locked)
        self.settings_btn.setVisible(not locked)
        self.add_page_btn.setVisible(not locked)
        self._sync_friday_face()
        self.scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff if locked else Qt.ScrollBarAlwaysOn,
        )
        for item in list(self._active_items.values()):
            item.set_locked(locked)
        for win in list(self._detail_wins.values()):
            win.set_read_only(locked)

    def unlock(self):
        self.set_locked(False)

    def toggle_locked(self):
        self.set_locked(not self._locked)

    def _header_icon_btns(self):
        """顶部栏右侧图标按钮组(锁定态下随鼠标进出统一显隐)。"""
        return (self.header.pin_btn, self.header.eye_btn,
                self.header.lock_btn, self.header.min_btn)

    # ---- 图钉置顶 ----
    def _apply_topmost_native(self, pinned):
        """Windows 原生改 z-order(不重建窗口、不闪烁)。不可用时返回 False。"""
        if _user32 is None or not self.isVisible():
            return False
        HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
        SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10
        return bool(_user32.SetWindowPos(
            int(self.winId()),
            HWND_TOPMOST if pinned else HWND_NOTOPMOST,
            0, 0, 0, 0,
            SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE,
        ))

    def _restore_native_caption_style(self):
        """补回 WS_CAPTION,让 DWM 播放最小化/还原缩放动画。

        非客户区由 nativeEvent 里的 WM_NCCALCSIZE 压成 0,所以补样式
        不会画出标题栏,也不占客户区。
        """
        if _user32 is None:
            return
        hwnd = int(self.winId())
        style = _user32.GetWindowLongW(hwnd, GWL_STYLE) & 0xFFFFFFFF
        if style & WS_CAPTION == WS_CAPTION:
            return
        _user32.SetWindowLongW(hwnd, GWL_STYLE, style | WS_CAPTION)
        SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER = 0x1, 0x2, 0x4
        SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x10, 0x20
        _user32.SetWindowPos(
            hwnd, 0, 0, 0, 0, 0,
            SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER
            | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )

    def nativeEvent(self, event_type, message):
        # 补回的 WS_CAPTION 会带来非客户区,这里整体让给客户区
        if _user32 is not None and event_type == b"windows_generic_MSG":
            msg = ctypes.wintypes.MSG.from_address(int(message))
            if msg.message == WM_NCCALCSIZE:
                return True, 0
        return super().nativeEvent(event_type, message)

    def showEvent(self, event):
        """每次窗口(重)显示后按当前置顶设置校正层级。

        覆盖最小化还原、隐藏重显等场景,避免状态丢失或残留。
        """
        super().showEvent(event)
        self._restore_native_caption_style()
        self._apply_topmost_native(self._always_on_top)
        if not self._first_frame_settled:
            self._first_frame_settled = True
            self._settle_first_frame()

    def _settle_first_frame(self):
        """首帧前按最终宽度把行高算好。

        窗口刚显示时滚动条还没参与布局,行高会按偏宽的视口算出一版,
        首帧之后宽度收窄、行高增长,列表看上去像逐层展开。这里先冲洗
        挂起的布局事件让视口宽度定稿,再同步重算所有可见行。
        """
        QCoreApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        for item in self._active_items.values():
            item.sync_display_layout()
        self.list_layout.activate()

    def set_always_on_top(self, pinned):
        """切换窗口置顶;状态写入 settings 跨重启保持。

        Windows 上直接走原生 SetWindowPos 改 z-order,避免
        setWindowFlags 重建窗口导致的整界面闪烁;非 Windows 退回重建方式。
        """
        self.settings.always_on_top = pinned
        self._always_on_top = pinned
        self.header.pin_btn.set_pinned(pinned)
        if not self._apply_topmost_native(pinned):
            # 非 Windows(或窗口尚未显示):重建窗口标志兼容
            flags = BASE_WINDOW_FLAGS
            if pinned:
                flags |= Qt.WindowStaysOnTopHint
            was_visible = self.isVisible()
            geo = self.geometry()
            self.setWindowFlags(flags)
            self.setGeometry(geo)
            if was_visible:
                self.show()
        self._settings_dirty = True
        self._settings_save_timer.start()

    # ---- 隐藏任务文本(隐私模式) ----
    def set_text_hidden(self, hidden):
        """全视图同步掩码:主列表、历史窗口与详情窗口。"""
        self._text_hidden = hidden
        self.header.eye_btn.set_hidden(hidden)
        for item in self._active_items.values():
            item.set_text_hidden(hidden)
        win = getattr(self, "_history_win", None)
        if win is not None:
            win.set_text_hidden(hidden)
        if hidden:
            self._close_all_detail_windows()

    def toggle_text_hidden(self):
        self.set_text_hidden(not self._text_hidden)

    def show_header_menu(self, global_pos):
        """上方栏右键菜单:退出/最小化(锁定态不弹,见 HeaderBar)。"""
        menu = QMenu(self)
        style_menu(menu, self.theme)
        menu.addAction(t("main.menu_quit"), QApplication.quit)
        menu.addAction(t("main.menu_minimize"), self.showMinimized)
        menu.exec(global_pos)

    # ---- 边缘 8 方向 resize ----
    def _edge(self, pos):
        if self._locked:          # 锁定后不允许调整窗口大小
            return None
        x, y = pos.x(), pos.y()
        w, h = self.width(), self.height()
        # 角:用更大的 CORNER 范围优先判定,便于命中对角缩放
        left_c = x < CORNER
        right_c = x > w - CORNER
        top_c = y < CORNER
        bottom_c = y > h - CORNER
        if top_c and left_c:
            return "topleft"
        if top_c and right_c:
            return "topright"
        if bottom_c and left_c:
            return "bottomleft"
        if bottom_c and right_c:
            return "bottomright"
        # 边:用较窄的 EDGE 范围
        if x < EDGE:
            return "left"
        if x > w - EDGE:
            return "right"
        if y < EDGE:
            return "top"
        if y > h - EDGE:
            return "bottom"
        return None

    def _apply_edge_cursor(self, direction):
        """用应用级 override 光标,确保能盖过 footer 等子控件自带的光标。"""
        if direction is not None:
            cur = QCursor(self._cursor_for(direction))
            if self._cursor_overriding:
                QApplication.changeOverrideCursor(cur)
            else:
                QApplication.setOverrideCursor(cur)
                self._cursor_overriding = True
        elif self._cursor_overriding:
            QApplication.restoreOverrideCursor()
            self._cursor_overriding = False

    def _cursor_for(self, direction):
        if direction in ("left", "right"):
            return Qt.SizeHorCursor
        if direction in ("top", "bottom"):
            return Qt.SizeVerCursor
        if direction in ("topleft", "bottomright"):
            return Qt.SizeFDiagCursor
        if direction in ("topright", "bottomleft"):
            return Qt.SizeBDiagCursor
        return Qt.ArrowCursor

    def _do_resize(self, global_pos):
        g = self._resize_start_geo
        dx = global_pos.x() - self._resize_origin.x()
        dy = global_pos.y() - self._resize_origin.y()
        d = self._resize_dir
        x, y, w, h = g.x(), g.y(), g.width(), g.height()
        if "left" in d:
            new_w = max(MIN_W, w - dx)
            x = g.x() + (w - new_w)
            w = new_w
        if "right" in d:
            w = max(MIN_W, w + dx)
        if "top" in d:
            new_h = max(MIN_H, h - dy)
            y = g.y() + (h - new_h)
            h = new_h
        if "bottom" in d:
            h = max(MIN_H, h + dy)
        self.setGeometry(x, y, w, h)

    def closeEvent(self, event):
        """主窗口关闭时同步关闭独立设置窗口并清理全局光标。"""
        win = getattr(self, "_settings_win", None)
        if win is not None:
            win.close()
        history_win = getattr(self, "_history_win", None)
        if history_win is not None:
            history_win.close()
        self._close_all_detail_windows()
        self._snapshot_geometry()
        self._settings_dirty = True
        self._flush_settings_save()
        self._apply_edge_cursor(None)
        super().closeEvent(event)

    # ---- 拖动窗口(点空白区域拖动) + 边缘 resize----
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            direction = self._edge(event.position())
            if direction is not None:
                self._resize_dir = direction
                self._resize_start_geo = self.frameGeometry()
                self._resize_origin = event.globalPosition().toPoint()
                event.accept()
                return
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._resize_dir is not None and (event.buttons() & Qt.LeftButton):
            self._do_resize(event.globalPosition().toPoint())
            event.accept()
            return
        if self._drag_pos is not None and (event.buttons() & Qt.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
            return
        # 无按键:按是否在边缘更新光标
        if not event.buttons():
            direction = self._edge(event.position())
            self._apply_edge_cursor(direction)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        self._resize_dir = None
        self._resize_start_geo = None
        self._resize_origin = None
        self._apply_edge_cursor(None)

    # ---- 锁定态:鼠标移出窗口隐藏锁头,移入再显示 ----
    def enterEvent(self, event):
        super().enterEvent(event)
        if self._locked:
            for btn in self._header_icon_btns():
                btn.setVisible(True)


    def leaveEvent(self, event):
        super().leaveEvent(event)
        # 锁定时鼠标移出窗口即隐藏图标按钮(移入时 enterEvent 再显示)
        if self._locked:
            for btn in self._header_icon_btns():
                btn.setVisible(False)
        # 鼠标真正离开窗口且不在缩放中时,复位 resize 光标
        if self._resize_dir is None:
            self._apply_edge_cursor(None)

