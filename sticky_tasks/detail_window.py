"""任务详情窗口:显式标记为详情页的多行文本,独立非模态编辑。"""

from PySide6.QtCore import Qt, Signal, QTimer, QEvent
from PySide6.QtGui import QFont, QCursor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPlainTextEdit, QFrame,
    QPushButton, QApplication,
)

from .i18n import t

EDGE = 6
CORNER = 14
MIN_W, MIN_H = 300, 220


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
    padding: 2px 28px 2px 0px;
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
        self._drag_pos = None
        self._resize_dir = None
        self._resize_start_geo = None
        self._resize_origin = None
        self._blank_press_global = None
        self._blank_drag_offset = None
        self._blank_dragging = False
        self._cursor_overriding = False
        self.setWindowTitle(t("detail.title"))
        self.setWindowFlags(
            Qt.Window | Qt.FramelessWindowHint
            | Qt.WindowMinimizeButtonHint | Qt.WindowSystemMenuHint
        )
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
        root.setContentsMargins(14, 8, 14, 10)
        root.setSpacing(4)

        self.edit = QPlainTextEdit()
        self.edit.setObjectName("detailEdit")
        self.edit.setPlaceholderText(t("task.edit_placeholder"))
        self.edit.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.edit.setFrameShape(QFrame.NoFrame)
        self.edit.setPlainText(self._last_saved)
        self.edit.setReadOnly(bool(read_only))
        self.edit.textChanged.connect(self._on_text_changed)
        self.edit.viewport().installEventFilter(self)
        root.addWidget(self.edit, 1)

        hint_row = QHBoxLayout()
        hint_row.setContentsMargins(0, 0, 0, 0)
        hint_row.setSpacing(0)
        hint_row.addStretch(1)
        self.hint = QLabel(t("detail.hint"))
        self.hint.setObjectName("detailHint")
        self.hint.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        hint_row.addWidget(self.hint)
        root.addLayout(hint_row)

        self.close_btn = QPushButton("×", self.card)
        self.close_btn.setObjectName("detailClose")
        self.close_btn.setFixedSize(24, 24)
        self.close_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self.close_btn.setFocusPolicy(Qt.NoFocus)
        self.close_btn.clicked.connect(self.close)
        self.card.installEventFilter(self)
        self._place_close_btn()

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

    def set_read_only(self, read_only):
        self.edit.setReadOnly(bool(read_only))

    def set_theme(self, theme):
        self._theme = theme
        self.setStyleSheet(build_detail_qss(theme))
        self.setFont(QFont(theme.font_family, 10))

    def showEvent(self, event):
        super().showEvent(event)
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

    def _place_close_btn(self):
        self.close_btn.move(
            self.card.width() - 14 - 2 - self.close_btn.width(),
            6,
        )
        self.close_btn.raise_()

    def _below_editor_text(self, pos):
        offset = self.edit.contentOffset()
        bottom = None
        block = self.edit.document().lastBlock()
        while block.isValid():
            layout = block.layout()
            if layout is not None:
                top_left = self.edit.blockBoundingGeometry(block).translated(
                    offset
                ).topLeft()
                for index in range(layout.lineCount() - 1, -1, -1):
                    line_rect = layout.lineAt(index).naturalTextRect()
                    if line_rect.width() > 0:
                        bottom = top_left.y() + line_rect.bottom()
                        break
            if bottom is not None:
                break
            block = block.previous()
        if bottom is None:
            bottom = offset.y()
        return pos.y() >= bottom

    def eventFilter(self, obj, event):
        if obj is self.card and event.type() == QEvent.Resize:
            self._place_close_btn()
            return False
        if obj is self.edit.viewport():
            et = event.type()
            if (
                et == QEvent.MouseButtonPress
                and event.button() == Qt.LeftButton
            ):
                if self._below_editor_text(event.position().toPoint()):
                    global_pos = event.globalPosition().toPoint()
                    self._blank_press_global = global_pos
                    self._blank_drag_offset = (
                        global_pos - self.frameGeometry().topLeft()
                    )
                    self._blank_dragging = False
            elif (
                et == QEvent.MouseMove
                and self._blank_press_global is not None
            ):
                if event.buttons() & Qt.LeftButton:
                    global_pos = event.globalPosition().toPoint()
                    if not self._blank_dragging:
                        moved = (
                            global_pos - self._blank_press_global
                        ).manhattanLength()
                        if moved >= QApplication.startDragDistance():
                            self._blank_dragging = True
                    if self._blank_dragging:
                        self.move(global_pos - self._blank_drag_offset)
                    return True
            elif (
                et == QEvent.MouseButtonRelease
                and self._blank_press_global is not None
            ):
                was_dragging = self._blank_dragging
                self._blank_press_global = None
                self._blank_drag_offset = None
                self._blank_dragging = False
                if was_dragging:
                    return True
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
                event.accept()
                return
            self._drag_pos = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )
            event.accept()

    def mouseMoveEvent(self, event):
        if self._resize_dir is not None and event.buttons() & Qt.LeftButton:
            self._do_resize(event.globalPosition().toPoint())
            event.accept()
            return
        if self._drag_pos is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
            return
        if not event.buttons():
            self._apply_edge_cursor(self._edge(event.position()))

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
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
