"""任务详情窗口:显式标记为详情页的多行文本,独立非模态编辑。"""

import sys

if sys.platform == "win32":
    import ctypes
    _user32 = ctypes.WinDLL("user32")
    _user32.SetWindowPos.restype = ctypes.c_int
    _user32.SetWindowPos.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_uint,
    ]
else:
    _user32 = None

from PySide6.QtCore import Qt, Signal, QTimer, QEvent
from PySide6.QtGui import QFont, QCursor, QTextCursor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPlainTextEdit, QFrame,
    QPushButton, QAbstractButton, QApplication, QScrollBar,
)

from .i18n import t
from .pin_button import PinButton

EDGE = 12
CORNER = 24
MIN_W, MIN_H = 300, 220
BASE_DETAIL_FLAGS = (
    Qt.Window | Qt.FramelessWindowHint
    | Qt.WindowMinimizeButtonHint | Qt.WindowSystemMenuHint
)


def build_detail_qss(theme):
    """详情窗口跟随即时主题:背景透明度与圆角和主窗口保持一致。"""
    bg = theme.bg_color
    op = theme.bg_opacity
    txt = theme.text_color
    sb = theme.scrollbar_color
    sbh = theme.scrollbar_hover_color
    acc = theme.accent_color
    ico = theme.icon_color
    ico_h = theme.icon_hover_color
    hl = theme.highlight_color
    sep = theme.sep_color
    edge = (
        "rgba(255, 255, 255, 36)" if theme.is_dark
        else "rgba(0, 0, 0, 32)"
    )
    return f"""
DetailWindow {{
    background: transparent;
}}
QFrame#detailCard {{
    background: rgba({bg.red()}, {bg.green()}, {bg.blue()}, {op});
    border: 1px solid {edge};
    border-radius: 8px;
}}
QFrame#detailSep {{
    background: rgba({sep.red()}, {sep.green()}, {sep.blue()}, {sep.alpha()});
    border: none;
}}
QLabel#detailHint {{
    color: {theme.fixed_footer_color.name()};
    font-size: 11px;
    font-family: "{theme.font_family}";
}}
QPushButton#detailClose {{
    background: transparent;
    border: none;
    color: rgba({ico.red()},{ico.green()},{ico.blue()},{ico.alpha()});
    font-size: 16px;
    font-family: "Segoe UI Variable";
    padding: 0px;
}}
QPushButton#detailClose:hover {{
    background: rgba({hl.red()},{hl.green()},{hl.blue()},{hl.alpha()});
    color: rgba({ico_h.red()},{ico_h.green()},{ico_h.blue()},{ico_h.alpha()});
    border-radius: 4px;
}}
QPlainTextEdit#detailEdit {{
    background: transparent;
    border: none;
    color: {txt.name()};
    font-size: {theme.font_size}px;
    font-family: "{theme.font_family}";
    padding: 2px 60px 2px 0px;
    selection-background-color: rgba({acc.red()},{acc.green()},{acc.blue()},110);
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 0px;
}}
QScrollBar::handle:vertical {{
    background: rgba({sb.red()},{sb.green()},{sb.blue()},{sb.alpha()});
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: rgba({sbh.red()},{sbh.green()},{sbh.blue()},{sbh.alpha()});
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
"""


class DetailWindow(QWidget):
    """独立非模态详情编辑窗口:多行正文自动保存回任务。"""

    text_saved = Signal(str, str)
    closed = Signal(str)
    SAVE_DELAY_MS = 450

    def __init__(self, task_id, text, theme, read_only=False, parent=None):
        super().__init__(parent)
        self.task_id = task_id
        self._theme = theme
        self._last_saved = text or ""
        self._dirty = False
        self._loading = True
        self._read_only = bool(read_only)
        self._editing = False
        self._resize_dir = None
        self._resize_start_geo = None
        self._resize_origin = None
        self._header_press_global = None
        self._header_drag_offset = None
        self._header_dragging = False
        self._cursor_overriding = False
        self._always_on_top = False
        self._main_active = False
        self.setWindowTitle(t("detail.title"))
        self.setWindowFlags(BASE_DETAIL_FLAGS)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.resize(480, 380)
        self.setMinimumSize(MIN_W, MIN_H)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(0)

        self.card = QFrame()
        self.card.setObjectName("detailCard")
        outer.addWidget(self.card)

        root = QVBoxLayout(self.card)
        root.setContentsMargins(14, 4, 14, 10)
        root.setSpacing(2)

        self.drag_bar = QWidget()
        self.drag_bar.setObjectName("detailDragBar")
        self.drag_bar.setFixedHeight(28)
        root.addWidget(self.drag_bar)

        self.sep = QFrame()
        self.sep.setObjectName("detailSep")
        self.sep.setFixedHeight(1)
        root.addWidget(self.sep)

        self.edit = QPlainTextEdit()
        self.edit.setObjectName("detailEdit")
        self.edit.setPlaceholderText(t("task.edit_placeholder"))
        self.edit.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.edit.setFrameShape(QFrame.NoFrame)
        self.edit.setPlainText(self._last_saved)
        cursor = self.edit.textCursor()
        cursor.movePosition(QTextCursor.End)
        self.edit.setTextCursor(cursor)
        self.edit.setReadOnly(True)
        self.edit.setCursorWidth(0)
        self.edit.setFocusPolicy(Qt.ClickFocus)
        self.edit.viewport().setCursor(Qt.ArrowCursor)
        self.edit.textChanged.connect(self._on_text_changed)
        root.addWidget(self.edit, 1)

        hint_row = QHBoxLayout()
        hint_row.setContentsMargins(0, 0, 0, 0)
        hint_row.setSpacing(0)
        hint_row.addStretch(1)
        self.hint = QLabel(t("detail.hint_view"))
        self.hint.setObjectName("detailHint")
        self.hint.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        hint_row.addWidget(self.hint)
        root.addLayout(hint_row)

        self.close_btn = QPushButton("×", self.drag_bar)
        self.close_btn.setObjectName("detailClose")
        self.close_btn.setFixedSize(28, 28)
        self.close_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.close_btn.setFocusPolicy(Qt.NoFocus)
        self.close_btn.clicked.connect(self.close)
        self.pin_btn = PinButton(
            parent=self.drag_bar, hover_feedback=True,
        )
        self.pin_btn.setObjectName("detailPin")
        self.pin_btn.setFixedSize(28, 28)
        self.pin_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.pin_btn.toggled.connect(self.set_always_on_top)
        self._watch_widget(self.card)
        self._place_overlay_btns()

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(self.SAVE_DELAY_MS)
        self._save_timer.timeout.connect(self.save_now)

        self.set_theme(theme)
        self._loading = False

    def _on_text_changed(self):
        if self._loading:
            return
        self._dirty = True
        self._save_timer.start()

    def save_now(self):
        """把未落盘的修改发给主窗口;重复保存不会重复发信号。"""
        self._save_timer.stop()
        if not self._dirty:
            return
        self._dirty = False
        text = self.edit.toPlainText()
        if text == self._last_saved:
            return
        self._last_saved = text
        self.text_saved.emit(self.task_id, text)

    def set_editing(self, editing, cursor=None):
        """切换阅读态/编辑态;退出编辑时立即保存并恢复无光标只读。"""
        editing = bool(editing) and not self._read_only
        if editing == self._editing:
            if editing and cursor is not None:
                self.edit.setTextCursor(cursor)
            return
        self._finish_window_drag()
        self._editing = editing
        if editing:
            self.edit.setReadOnly(False)
            self.edit.setCursorWidth(1)
            if cursor is None:
                cursor = self.edit.textCursor()
                cursor.movePosition(QTextCursor.End)
            self.edit.setTextCursor(cursor)
            self.edit.setFocus(Qt.OtherFocusReason)
        else:
            self.save_now()
            self.edit.setReadOnly(True)
            self.edit.setCursorWidth(0)
            self.edit.clearFocus()
        self._sync_edit_cursor()
        self.hint.setText(t("detail.hint") if editing else t("detail.hint_view"))

    def _sync_edit_cursor(self):
        shape = Qt.IBeamCursor if self._editing else Qt.ArrowCursor
        self.edit.viewport().setCursor(shape)

    def set_read_only(self, read_only):
        """锁定/隐私模式下禁止编辑并强制留在阅读态。"""
        self._read_only = bool(read_only)
        if self._read_only:
            if self._editing:
                self.set_editing(False)
            else:
                self.edit.setReadOnly(True)
                self.edit.setCursorWidth(0)
                self.edit.clearFocus()
                self._sync_edit_cursor()

    def set_theme(self, theme):
        self._theme = theme
        self.setStyleSheet(build_detail_qss(theme))
        self.setFont(QFont(theme.font_family, 10))
        self.pin_btn.set_theme(theme)

    def _apply_topmost_native(self, pinned):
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

    def set_always_on_top(self, pinned):
        """切换详情窗置顶;Windows 走原生 SetWindowPos,其余平台重建标志。"""
        self._always_on_top = bool(pinned)
        self.pin_btn.set_pinned(self._always_on_top)
        self._sync_topmost()

    def _sync_topmost(self):
        pinned = self._always_on_top and not self._main_active
        if not self._apply_topmost_native(pinned):
            flags = BASE_DETAIL_FLAGS
            if pinned:
                flags |= Qt.WindowStaysOnTopHint
            if self.windowFlags() == flags:
                return
            was_visible = self.isVisible()
            geo = self.geometry()
            self.setWindowFlags(flags)
            self.setGeometry(geo)
            if was_visible:
                self.show()

    def set_main_active(self, active):
        """主窗激活期间让位:置顶详情窗临时降级,主窗失焦后再恢复。"""
        active = bool(active)
        if self._main_active == active:
            return
        self._main_active = active
        if self._always_on_top:
            self._sync_topmost()

    def event(self, event):
        if event.type() == QEvent.WindowDeactivate and self._editing:
            self.set_editing(False)
        return super().event(event)

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_topmost_native(
            self._always_on_top and not self._main_active)
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        geo = self.frameGeometry()
        x = min(
            max(geo.left(), available.left()),
            available.right() - geo.width() + 1,
        )
        y = min(
            max(geo.top(), available.top()),
            available.bottom() - geo.height() + 1,
        )
        if x != geo.left() or y != geo.top():
            self.move(x, y)

    def _start_window_drag(self, global_pos):
        self._header_press_global = global_pos
        self._header_drag_offset = (
            global_pos - self.frameGeometry().topLeft()
        )
        self._header_dragging = False

    def _update_window_drag(self, global_pos):
        if self._header_press_global is None:
            return
        if not self._header_dragging:
            moved = (
                global_pos - self._header_press_global
            ).manhattanLength()
            if moved >= QApplication.startDragDistance():
                self._header_dragging = True
        if self._header_dragging:
            self.move(global_pos - self._header_drag_offset)

    def _finish_window_drag(self):
        was_dragging = self._header_dragging
        self._header_press_global = None
        self._header_drag_offset = None
        self._header_dragging = False
        return was_dragging

    def _is_header_target(self, obj):
        return obj is self.drag_bar or (
            isinstance(obj, QWidget) and self.drag_bar.isAncestorOf(obj)
        )

    def _can_drag_from(self, obj):
        if obj is self.drag_bar:
            return True
        if self._editing:
            return False
        if isinstance(obj, QAbstractButton) or obj is self.pin_btn:
            return False
        if isinstance(obj, QScrollBar):
            return False
        return True

    def _edge(self, pos):
        x, y = pos.x(), pos.y()
        w, h = self.width(), self.height()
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

    def _watch_widget(self, w):
        w.setMouseTracking(True)
        w.installEventFilter(self)
        for c in w.findChildren(QWidget):
            c.setMouseTracking(True)
            c.installEventFilter(self)

    def _place_overlay_btns(self):
        close_x = self.drag_bar.width() - 2 - self.close_btn.width()
        self.close_btn.move(close_x, 0)
        self.pin_btn.move(
            close_x - 2 - self.pin_btn.width(),
            0,
        )
        self.close_btn.raise_()
        self.pin_btn.raise_()

    def eventFilter(self, obj, event):
        et = event.type()
        if obj is self.drag_bar and et == QEvent.Resize:
            self._place_overlay_btns()
            return False
        if (
            et == QEvent.KeyPress
            and event.key() == Qt.Key_Escape
            and self._editing
        ):
            self.set_editing(False)
            return True
        if (
            et == QEvent.MouseButtonDblClick
            and event.button() == Qt.LeftButton
            and not self._editing
            and not self._read_only
            and obj is self.edit.viewport()
        ):
            cursor = self.edit.cursorForPosition(event.position().toPoint())
            self.set_editing(True, cursor=cursor)
            return True
        if et == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            pos = self.mapFromGlobal(event.globalPosition().toPoint())
            direction = self._edge(pos)
            if direction is not None:
                corners = (
                    "topleft", "topright", "bottomleft", "bottomright",
                )
                if isinstance(obj, QAbstractButton) and direction in corners:
                    return False
                self._resize_dir = direction
                self._resize_start_geo = self.frameGeometry()
                self._resize_origin = event.globalPosition().toPoint()
                self._finish_window_drag()
                return True
            if self._editing and self._is_header_target(obj):
                self.set_editing(False)
            if self._can_drag_from(obj):
                self._start_window_drag(event.globalPosition().toPoint())
        elif et == QEvent.MouseMove:
            if self._resize_dir is not None and event.buttons() & Qt.LeftButton:
                self._do_resize(event.globalPosition().toPoint())
                return True
            if (
                self._header_press_global is not None
                and event.buttons() & Qt.LeftButton
            ):
                self._update_window_drag(event.globalPosition().toPoint())
                return True
            if not event.buttons():
                pos = self.mapFromGlobal(event.globalPosition().toPoint())
                self._apply_edge_cursor(self._edge(pos))
        elif et == QEvent.MouseButtonRelease:
            if self._resize_dir is not None:
                self._resize_dir = None
                self._resize_start_geo = None
                self._resize_origin = None
                self._apply_edge_cursor(None)
                return True
            if self._header_press_global is not None:
                self._finish_window_drag()
        return super().eventFilter(obj, event)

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

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            direction = self._edge(event.position())
            if direction is not None:
                self._resize_dir = direction
                self._resize_start_geo = self.frameGeometry()
                self._resize_origin = event.globalPosition().toPoint()
                self._finish_window_drag()
                event.accept()
                return
            if not self._editing:
                self._start_window_drag(event.globalPosition().toPoint())
                event.accept()

    def mouseMoveEvent(self, event):
        if self._resize_dir is not None and event.buttons() & Qt.LeftButton:
            self._do_resize(event.globalPosition().toPoint())
            event.accept()
            return
        if (
            self._header_press_global is not None
            and event.buttons() & Qt.LeftButton
        ):
            self._update_window_drag(event.globalPosition().toPoint())
            event.accept()
            return
        if not event.buttons():
            self._apply_edge_cursor(self._edge(event.position()))

    def mouseReleaseEvent(self, event):
        self._finish_window_drag()
        self._resize_dir = None
        self._resize_start_geo = None
        self._resize_origin = None
        self._apply_edge_cursor(None)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        if self._resize_dir is None:
            self._apply_edge_cursor(None)

    def closeEvent(self, event):
        self.save_now()
        self.closed.emit(self.task_id)
        self._apply_edge_cursor(None)
        super().closeEvent(event)
