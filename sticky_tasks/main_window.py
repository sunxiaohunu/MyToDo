"""主窗口:半透明、无边框、普通层级的桌面便签。"""

import math
import sys
from datetime import datetime
from pathlib import Path

if sys.platform == "win32":
    import ctypes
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
else:
    _user32 = None

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QScrollArea, QFrame,
    QApplication, QMenu, QGraphicsOpacityEffect, QAbstractButton,
    QFileDialog, QMessageBox, QSizePolicy,
)
from PySide6.QtCore import (
    Qt, QEvent, QSize, QPoint, QPointF, Signal, QRectF, QPropertyAnimation,
    QParallelAnimationGroup, QEasingCurve, QAbstractAnimation, QTimer,
    QStandardPaths,
)
from PySide6.QtGui import (
    QCursor, QPixmap, QPainter, QPainterPath, QColor, QIcon, QFont, QPen,
    QShortcut, QKeySequence,
)

from . import APP_NAME
from .i18n import t, get_language
from .task_store import TaskStore
from .task_item import TaskItem
from .completed_panel import CompletedPanel
from .app_paths import SETTINGS_FILE
from .app_settings import AppSettings, Theme
from .settings_dialog import SettingsWindow
from .history_window import HistoryWindow
from .markdown_io import (
    export_markdown as build_markdown,
    markdown_pages,
    weekday_label,
)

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
    background: rgba({hl.red()},{hl.green()},{hl.blue()},12);
    border: 1px solid rgba({acc.red()}, {acc.green()}, {acc.blue()}, 140);
    border-radius: 8px;
    color: {txt.name()};
    font-size: {t.font_size}px;
    font-family: "{t.font_family}";
    padding: 5px 7px;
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
QPushButton {{ color: {txt.name()}; background: transparent; border: none; }}
QPushButton#inlineAddBtn {{
    color: rgba({ico.red()}, {ico.green()}, {ico.blue()}, 215);
    background: transparent;
    border: none;
    border-radius: 9px;
    font-size: 20px;
    font-weight: 600;
    text-align: left;
    padding: 5px 0 5px 16px;
}}
QPushButton#inlineAddBtn:hover {{
    color: {acc.name()};
    background: rgba({hl.red()}, {hl.green()}, {hl.blue()}, {hl.alpha()});
}}
QPushButton#footerBtn {{
    color: {t.fixed_footer_color.name()};
    font-family: "Microsoft YaHei UI";
    text-align: left;
    border: none;
    padding: 9px 0 10px 14px;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 1px;
}}
QPushButton#footerBtn:hover {{ color: #d0d0d8; }}
QPushButton#settingsBtn {{
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 4px;
}}
QPushButton#settingsBtn:hover {{
    background: rgba({hl.red()}, {hl.green()}, {hl.blue()}, {hl.alpha() + 4});
}}
QFrame#footerBar {{
    border-top: 1px solid rgba({sep.red()}, {sep.green()}, {sep.blue()}, {sep.alpha()});
    background: transparent;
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
PANEL_H = 160       # 已完成面板展开时向下扩展的高度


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
        shift = 0.0 if locked else 5.0
        shackle = QPainterPath()
        shackle.moveTo(10.0 + shift, 14.0)
        shackle.lineTo(10.0 + shift, 10.2)
        shackle.arcTo(QRectF(10.0 + shift, 6.2, 8.0, 8.0), 180.0, -180.0)
        shackle.lineTo(18.0 + shift, 14.0)
        p.drawPath(shackle)
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.toggled.emit(not self._locked)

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


class HeaderBar(QFrame):
    """上方栏:标题、锁头、空白拖动区域及右键菜单。"""

    def __init__(self, window):
        super().__init__()
        self._window = window

        hl = QHBoxLayout(self)
        hl.setContentsMargins(16, 6, 12, 6)
        hl.setSpacing(7)
        # 固定高度:锁头隐藏(锁定+鼠标移出)时顶部栏不塌缩
        self.setFixedHeight(6 + 28 + 6)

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
        self._locked = False
        self._always_on_top = self.settings.always_on_top  # 置顶态,showEvent 里原生应用
        self._text_hidden = False  # 隐私模式(不持久化,启动默认显示)
        self._completed_expanded = False
        self._collapsed_h = None  # 已完成面板折叠时窗口高度
        self._expanded_panel_h = 0
        self._panel_lift = 0
        self._resize_dir = None
        self._resize_start_geo = None
        self._resize_origin = None
        self._edge_watch_ready = False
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
        self._last_inline_completed = not self.settings.completed_in_panel
        self._fade_pixmap = None   # 边缘羽化缓存,避免每次重绘都画 14 层矢量图形
        self._fade_key = None
        self._task_drag_scroll_timer = QTimer(self)
        self._task_drag_scroll_timer.setInterval(40)
        self._task_drag_scroll_timer.timeout.connect(self._auto_scroll_task_drag)

        self.setWindowTitle(APP_NAME)
        self.setFont(QFont(self.theme.font_family, 10))
        # 仅无边框;置顶不用 Qt 标志而用原生 API(showEvent),
        # 避免 Qt 标志残留与原生层级不一致导致置顶无法取消
        self.setWindowFlags(Qt.FramelessWindowHint)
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

        # ---- 顶部分隔线 ----
        self.top_sep = QFrame()
        self.top_sep.setObjectName("sectionSep")
        self.top_sep.setFrameShape(QFrame.NoFrame)
        self.top_sep.setFixedHeight(1)
        v.addWidget(self.top_sep)

        # ---- 任务列表(可滚动)----
        self.scroll = QScrollArea()
        self.scroll.setObjectName("listScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list_widget = QWidget()
        self.list_widget.setObjectName("listWidget")
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(0)
        self.list_layout.setAlignment(Qt.AlignTop)

        # ---- 行内加号:放进列表里,始终紧跟最后一个任务 ----
        self._inline_add_btn = QPushButton("+")
        self._inline_add_btn.setObjectName("inlineAddBtn")
        self._inline_add_btn.setFixedHeight(36)
        self._inline_add_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self._inline_add_btn.setFocusPolicy(Qt.NoFocus)
        self._inline_add_btn.setToolTip(t("main.new_tooltip"))
        self._inline_add_btn.clicked.connect(self.add_task)
        self.list_layout.addWidget(self._inline_add_btn)

        # ---- 空列表引导提示(紧跟加号之后;不占用任务的索引空间)----
        self._empty_hint = QLabel(t("main.empty_hint"))
        self._empty_hint.setObjectName("emptyHint")
        self._empty_hint.setVisible(False)
        self.list_layout.addWidget(self._empty_hint)

        self.list_layout.addStretch()  # 末尾占位,任务顶对齐
        self.scroll.setWidget(self.list_widget)
        v.addWidget(self.scroll, 1)

        # ---- 底部:已完成按钮(独占一行,面板展开时跟随在面板上方)----
        self.footer_bar = QFrame()
        self.footer_bar.setObjectName("footerBar")
        footer_layout = QHBoxLayout(self.footer_bar)
        footer_layout.setContentsMargins(0, 0, 6, 0)
        footer_layout.setSpacing(0)

        self.footer_btn = QPushButton(t("main.completed_count", n=0))
        self.footer_btn.setObjectName("footerBtn")
        self.footer_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.footer_btn.setFocusPolicy(Qt.NoFocus)
        self.footer_btn.setIconSize(QSize(14, 14))
        self.footer_btn.setIcon(QIcon(self._chevron_pixmap("right")))
        self.footer_btn.clicked.connect(self.toggle_completed)
        footer_layout.addWidget(self.footer_btn, 1)

        v.addWidget(self.footer_bar)

        # ---- 已完成面板(在 footer 下方,默认隐藏)----
        self.completed_panel = CompletedPanel()
        self.completed_panel.set_theme(self.theme)
        self.completed_panel.restored.connect(self.on_restore)
        self.completed_panel.deleted.connect(self.on_delete)
        self.completed_panel.setVisible(False)
        v.addWidget(self.completed_panel)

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

        v.addWidget(self.corner_bar)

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
        # 时钟格子变宽变窄时重新挑时间文案,并让表情包始终紧跟文字
        if obj is getattr(self, "clock_area", None) and et == QEvent.Resize:
            self.clock_label._fit_avail(self._clock_avail_width())
            return False
        # footer 图标颜色随主题:hover 提亮
        if obj is self.footer_btn and not self._locked:
            if et == QEvent.Enter:
                self.footer_btn.setIcon(
                    QIcon(self._chevron_pixmap(self._chevron_dir(), color=self.theme.icon_hover_color)))
                return False
            elif et == QEvent.Leave:
                self.footer_btn.setIcon(
                    QIcon(self._chevron_pixmap(self._chevron_dir(), color=self.theme.icon_color)))
                return False
        if et == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            pos = self.mapFromGlobal(event.globalPosition().toPoint())
            direction = self._edge(pos)
            if direction is not None:
                # 角落区域与 footer 按钮重叠时,优先让按钮处理点击;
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

    def _completed_inline(self):
        """已完成任务是否留在主列表(用绿勾标识),而不是移入底部面板。"""
        return not self.settings.completed_in_panel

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
            self._completed_inline(), self.store.current_page_id,
        ):
            self._add_item_widget(t, focus=False, animate=False)
        self._sync_tree()
        self._refresh_completed_panel()
        self._update_footer()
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
        inline = self._completed_inline()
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
        task = self.store.get(task_id)
        if task is None:
            return
        if task.completed:
            # 内联完成模式下再点绿勾 = 撤销完成(而不是重复完成)
            self.on_restore(task_id)
            return
        children = self.store.active_children(task_id)
        if task.text.strip() == "" and not children:
            # 空任务:直接删除,不进已完成栏
            self.on_delete(task_id, permanent=True)
            return
        self.store.complete(task_id)
        self._sync_tree()
        self._refresh_completed_panel()
        self._sync_expanded_panel_height()
        self._update_footer()

    def on_restore(self, task_id):
        self.store.restore(task_id, keep_position=self._completed_inline())
        self._refresh_completed_panel()
        self._sync_expanded_panel_height()
        self._sync_tree()
        self._update_footer()

    def on_text_changed(self, task_id, text):
        self.store.update_text(task_id, text)

    def on_star_changed(self, task_id, starred):
        self.store.set_starred(task_id, starred)

    def keyPressEvent(self, event):
        """窗口级快捷键:Tab 新建任务,Q/E 翻页。

        窗口获得键盘焦点且没在编辑任务文本时生效。编辑框会自己消费
        字母和 Tab(保持输入法/制表符的默认行为),不会走到这里。
        """
        if event.modifiers() == Qt.NoModifier:
            if event.key() == Qt.Key_Tab:
                self.add_task()
                return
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
        if self.store.toggle_collapse(task_id, self._completed_inline()) is None:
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
                rows, self._completed_inline(),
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
        # 已完成任务删除后也要刷新面板
        self._refresh_completed_panel()
        self._sync_expanded_panel_height()
        self._update_footer()

    # ---- 已完成面板展开/折叠(向下扩展窗口高度,不挤压任务列表)----
    def toggle_completed(self):
        # 内联模式没有面板可展开;但设置切到内联时仍需允许收起已展开的面板
        if self._completed_inline() and not self._completed_expanded:
            return
        if not self._completed_expanded:
            self._collapsed_h = self.height()
            self._completed_expanded = True
            self.completed_panel.setVisible(True)
            self.completed_panel.materialize()
            self._expanded_panel_h = min(PANEL_H, self.completed_panel.content_height())
            self.completed_panel.setFixedHeight(self._expanded_panel_h)
            self.resize(self.width(), self._collapsed_h + self._expanded_panel_h)
            self._keep_expanded_panel_on_screen()
        else:
            self._completed_expanded = False
            self.completed_panel.setVisible(False)
            # 用户可能在展开状态下调整过高度，应保留这次调整。
            self._collapsed_h = max(MIN_H, self.height() - self._expanded_panel_h)
            self.resize(self.width(), self._collapsed_h)
            if self._panel_lift:
                self.move(self.x(), self.y() + self._panel_lift)
            self._panel_lift = 0
            self.completed_panel.setMinimumHeight(0)
            self.completed_panel.setMaximumHeight(PANEL_H)
        self._update_footer()

    def _sync_expanded_panel_height(self):
        if not self._completed_expanded:
            return
        old_height = self._expanded_panel_h
        self._expanded_panel_h = min(PANEL_H, self.completed_panel.content_height())
        self.completed_panel.setFixedHeight(self._expanded_panel_h)
        self.resize(
            self.width(),
            max(MIN_H, self.height() + self._expanded_panel_h - old_height),
        )
        if self._expanded_panel_h < old_height and self._panel_lift:
            drop = min(self._panel_lift, old_height - self._expanded_panel_h)
            self.move(self.x(), self.y() + drop)
            self._panel_lift -= drop
        self._keep_expanded_panel_on_screen()

    def _keep_expanded_panel_on_screen(self):
        screen = (
            QApplication.screenAt(self.frameGeometry().center())
            or QApplication.primaryScreen()
        )
        if screen is None:
            return
        available = screen.availableGeometry()
        overflow = max(0, self.frameGeometry().bottom() - available.bottom())
        if overflow:
            lift = min(overflow, max(0, self.y() - available.top()))
            self.move(self.x(), self.y() - lift)
            self._panel_lift += lift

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

    def _page_completed_entries(self):
        return self.store.completed_entries(self.store.current_page_id)

    def _refresh_completed_panel(self):
        """折叠时不建面板行控件(展开再补建),省掉完成/恢复操作的整面板重建。"""
        if self._completed_inline():
            self.completed_panel.set_tasks([])
        elif self._completed_expanded:
            self.completed_panel.set_tasks(self._page_completed_entries())
        else:
            self.completed_panel.set_pending(self._page_completed_entries())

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

        先把列表(和展开中的已完成面板)压到全透明再重建,重建完
        从当前不透明度补间到 1;连续点箭头时停掉上一段动画、复用
        新特效重来,不会叠出多段淡入。
        """
        self._clear_page_fade()
        targets = [self.list_widget]
        if self.completed_panel.isVisible():
            targets.append(self.completed_panel)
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
        self.store.set_current_page(page_id)
        self._reload_page_fading()

    def add_page(self):
        if self._locked:
            return
        self.store.add_page()
        self._reload_page_fading()

    def _show_page_menu(self, global_pos):
        if self._locked:
            return
        menu = QMenu(self)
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

    def _footer_text(self):
        n = len(self.store.completed_tasks(self.store.current_page_id))
        return t("main.completed_count", n=n)

    def _update_footer(self):
        self.footer_btn.setText(self._footer_text())
        # chevron 图标:折叠朝右 >,展开朝下 v;颜色与 footer 字体一致
        self.footer_btn.setIcon(QIcon(self._chevron_pixmap(self._chevron_dir())))
        # 完成项留在主列表时,底部没有可展开的"已完成"面板
        self.footer_btn.setVisible(not self._completed_inline())

    def _chevron_dir(self):
        return "down" if self._completed_expanded else "right"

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
        self.clock_label.setToolTip(variants[0])

    def _clock_avail_width(self):
        layout = self.clock_area.layout()
        return max(
            0,
            self.clock_area.width() - self.friday_face.width() - layout.spacing(),
        )

    def _sync_friday_face(self):
        self.friday_face.setVisible(not self._locked and self._is_friday())

    def _is_friday(self):
        return datetime.now().weekday() == 4

    def _apply_clock_visible(self, show):
        # 时钟在底部栏显示,与标题栏互不影响:标题、顶部图标始终不变
        self.clock_btn.set_active(show)
        self.clock_label.setVisible(show)
        if show:
            self._update_clock()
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
        name = f"MyToDo-{datetime.now():%Y-%m-%d}.md"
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
        """选择 Markdown 文件,用其中的任务整体替换当前数据。"""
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
        answer = QMessageBox.question(
            self, t("main.import_dialog_title"), t("main.import_confirm"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self.store.replace_tasks(tasks, pages)
        self._reload_task_views()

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
        for item in self._active_items.values():
            self.list_layout.removeWidget(item)
            item.deleteLater()
        self._active_items.clear()
        for task in self.store.ordered_active(
            self._completed_inline(), self.store.current_page_id,
        ):
            self._add_item_widget(task, focus=False, animate=False)
        self._sync_tree()
        self._refresh_completed_panel()
        self._sync_expanded_panel_height()
        self._update_footer()
        self._refresh_pager()

    def _on_settings_changed(self):
        """设置变动立即预览，短时间内的连续磁盘写入合并保存。"""
        self.apply_theme()
        self._sync_completed_mode()
        self._settings_dirty = True
        self._settings_save_timer.start()

    def _sync_completed_mode(self):
        """完成项"移入面板 / 留在列表"模式切换后重建列表与底部按钮。"""
        inline = self._completed_inline()
        if inline == self._last_inline_completed:
            return
        self._last_inline_completed = inline
        if inline and self._completed_expanded:
            self.toggle_completed()
        self._refresh_completed_panel()
        self._sync_tree()
        self._update_footer()

    def _snapshot_geometry(self):
        """把当前窗口位置/大小写入 settings(展开态折算回折叠态)。"""
        saved_height = self.height()
        saved_y = self.y()
        if self._completed_expanded:
            saved_height = max(MIN_H, saved_height - self._expanded_panel_h)
            saved_y += self._panel_lift
        self.settings.window_x = self.x()
        self.settings.window_y = saved_y
        self.settings.window_width = self.width()
        self.settings.window_height = saved_height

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
        # 时钟开关
        self.clock_btn.set_theme(t)
        # 齿轮与导出/加载图标
        self.settings_btn.setIcon(QIcon(self._gear_pixmap()))
        self.export_btn.setIcon(QIcon(self._arrow_tray_pixmap(up=True)))
        self.import_btn.setIcon(QIcon(self._arrow_tray_pixmap(up=False)))
        self.add_page_btn.setIcon(QIcon(self._plus_pixmap()))
        # 翻页按钮与页码(含禁用态颜色)
        self._refresh_pager()
        # chevron
        self._update_footer()
        # 任务项
        for item in self._active_items.values():
            item.set_theme(t)
        # 已完成面板
        self.completed_panel.set_theme(t)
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
        self.footer_bar.setVisible(not locked)
        # 锁定只隐藏文件/设置操作按钮;时钟和翻页保留,锁定时也能看时间/翻页
        self.import_btn.setVisible(not locked)
        self.export_btn.setVisible(not locked)
        self.settings_btn.setVisible(not locked)
        self.add_page_btn.setVisible(not locked)
        self._sync_friday_face()
        self.scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff if locked else Qt.ScrollBarAsNeeded,
        )
        if locked and self._completed_expanded:
            self.toggle_completed()  # 锁定时收起已完成面板
        for item in list(self._active_items.values()):
            item.set_locked(locked)

    def unlock(self):
        self.set_locked(False)

    def toggle_locked(self):
        self.set_locked(not self._locked)

    def _header_icon_btns(self):
        """顶部栏右侧图标按钮组(锁定态下随鼠标进出统一显隐)。"""
        return (self.header.pin_btn, self.header.eye_btn, self.header.lock_btn)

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

    def showEvent(self, event):
        """每次窗口(重)显示后按当前置顶设置校正层级。

        覆盖最小化还原、隐藏重显等场景,避免状态丢失或残留。
        """
        super().showEvent(event)
        self._apply_topmost_native(self._always_on_top)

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
            flags = Qt.FramelessWindowHint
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
        """全视图同步掩码:主列表、已完成面板、历史窗口。"""
        self._text_hidden = hidden
        self.header.eye_btn.set_hidden(hidden)
        for item in self._active_items.values():
            item.set_text_hidden(hidden)
        self.completed_panel.set_text_hidden(hidden)
        win = getattr(self, "_history_win", None)
        if win is not None:
            win.set_text_hidden(hidden)

    def toggle_text_hidden(self):
        self.set_text_hidden(not self._text_hidden)

    def show_header_menu(self, global_pos):
        """上方栏右键菜单:退出/最小化(锁定态不弹,见 HeaderBar)。"""
        menu = QMenu(self)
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

