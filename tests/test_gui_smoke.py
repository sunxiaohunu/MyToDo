"""GUI 冒烟测试:在 offscreen 平台验证核心交互流程,不弹真实窗口。"""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
import tempfile
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QEvent, QPointF, QPoint, QObject, QMimeData
from PySide6.QtGui import QMouseEvent, QFont, QEnterEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from sticky_tasks.main_window import MainWindow, build_qss
from sticky_tasks.app_settings import AppSettings
from sticky_tasks.task_store import TaskStore


@pytest.fixture
def app():
    return QApplication.instance() or QApplication(sys.argv)


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path, monkeypatch):
    """GUI 测试不读写用户真实设置(否则本机开关状态会让用例时好时坏)。"""
    import sticky_tasks.main_window as mw_module
    monkeypatch.setattr(mw_module, "SETTINGS_FILE", tmp_path / "settings.json")


def test_task_scrollbars_share_wider_hover_handle():
    theme = AppSettings().to_theme()
    qss = build_qss(theme)

    assert "width: 9px" in qss
    assert "margin: 0 3px" in qss
    assert "QScrollBar::handle:vertical:hover" in qss
    assert "margin: 0 1px" in qss


def test_core_flow(app):
    """创建 → 完成 → 恢复 → 编辑 → 空任务删除 → 持久化。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("买牛奶")
        store.add("写报告")
        store.add("回邮件")
        w = MainWindow(store)
        w.show()
        app.processEvents()

        # 3 个活跃任务显示在列表
        assert len(w._active_items) == 3

        # 完成第一个:任务留在列表原位,打上绿勾
        first = list(w._active_items.keys())[0]
        w.on_complete(first)
        app.processEvents()
        assert len(w._active_items) == 3
        assert len(store.completed_tasks()) == 1
        assert w._active_items[first].task.completed is True

        # 撤销完成,回到列表中的普通状态
        w.on_restore(first)
        app.processEvents()
        assert len(w._active_items) == 3
        assert len(store.completed_tasks()) == 0
        assert w._active_items[first].task.completed is False

        # 新建任务并填文本(默认展示 label,需先进入编辑态)
        w.add_task()
        app.processEvents()
        new_item = list(w._active_items.values())[-1]
        new_item.start_edit()
        new_item.edit.setPlainText("新任务")
        new_item._on_editing_finished()
        app.processEvents()
        assert len(w._active_items) == 4
        new_id = list(w._active_items.keys())[-1]
        assert store.get(new_id).text == "新任务"

        # 空任务失焦应被删除
        w.add_task()
        app.processEvents()
        empty_item = list(w._active_items.values())[-1]
        empty_item.start_edit()
        empty_item.edit.setPlainText("")
        empty_item._on_editing_finished()
        app.processEvents()
        assert len(w._active_items) == 4  # 空的被删,回到 4

        # 持久化:重开后活跃任务数一致
        store2 = TaskStore(Path(d) / "tasks.json")
        assert len(store2.active_tasks()) == len(store.active_tasks())


def test_empty_task_completed_is_deleted(app):
    """空任务被点完成时直接删除,不进已完成栏。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store)
        w.show()
        w.add_task()
        app.processEvents()
        empty_id = list(w._active_items.keys())[-1]
        w.on_complete(empty_id)
        app.processEvents()
        assert len(w._active_items) == 0
        assert len(store.completed_tasks()) == 0
        assert store.get(empty_id) is None


def test_empty_new_task_leaves_no_history_record(app):
    """点 + 后未输入任何内容就失焦,不应在历史记录留下空任务。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        w.add_task()
        app.processEvents()
        empty_item = list(w._active_items.values())[-1]
        empty_item.start_edit()
        empty_item._on_editing_finished()  # 模拟未输入直接点空白处失焦
        app.processEvents()

        assert len(w._active_items) == 0
        assert store.history_tasks() == []
        assert store.tasks == []


def test_persistence_reload_restores_ui(app):
    """重开后 UI 正确恢复活跃/已完成任务。"""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "tasks.json"
        s1 = TaskStore(p)
        s1.add("活跃任务")
        done = s1.add("已完成任务")
        s1.complete(done.id)

        s2 = TaskStore(p)
        w = MainWindow(s2)
        w.show()
        app.processEvents()
        assert len(w._active_items) == 2
        assert [i.task.completed for i in w._active_items.values()].count(True) == 1


def test_lock_hides_controls_and_unlock_restores(app):
    """锁定后隐藏控件和滚动条，分隔线随文本左移，解锁恢复。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        for index in range(20):
            store.add(f"任务 {index}")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        item = list(w._active_items.values())[0]
        bar = w.scroll.verticalScrollBar()
        unlocked_separator_left = item._separator_left()
        assert item.dot.isVisible()
        assert bar.isVisible()
        assert w.scroll.verticalScrollBarPolicy() == Qt.ScrollBarAlwaysOn

        w.set_locked(True)
        app.processEvents()
        assert item.dot.isVisible()      # 锁定后仍显示完成状态
        assert not item.handle.isVisible()
        assert item._separator_left() == item.stack.geometry().left()
        assert item._separator_left() < unlocked_separator_left
        assert not w._inline_add_btn.isVisible()
        assert w.header.lock_btn.isVisible()
        assert w.header.lock_btn._locked == True
        assert not bar.isVisible()
        assert w.scroll.verticalScrollBarPolicy() == Qt.ScrollBarAlwaysOff

        w.unlock()
        app.processEvents()
        assert item.dot.isVisible()
        assert w.header.lock_btn.isVisible()
        assert w.header.lock_btn._locked == False
        assert bar.isVisible()
        assert w.scroll.verticalScrollBarPolicy() == Qt.ScrollBarAlwaysOn


def test_height_resize_keeps_task_width_stable(app):
    """拖动下沿让滚动条从无到有时,任务行宽度不变,不会多折一行。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("换行边界任务 " * 40)
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        w.resize(320, 600)
        w.show()
        app.processEvents()

        item = next(iter(w._active_items.values()))
        assert w.scroll.verticalScrollBar().maximum() == 0
        wide = item.label.width()
        assert wide > 0

        w.resize(320, 240)
        app.processEvents()
        assert w.scroll.verticalScrollBar().maximum() > 0
        assert item.label.width() == wide  # 滚动条占位固定,文本宽度不受高度影响
        w.close()


def test_lock_keeps_clock_visible(app):
    """锁定窗口时不隐藏时钟;文件/设置按钮仍随锁定隐藏。"""
    with tempfile.TemporaryDirectory() as d:
        w = MainWindow(TaskStore(Path(d) / "tasks.json"))
        w.set_clock_visible(True)
        w.show()
        app.processEvents()

        w.set_locked(True)
        app.processEvents()
        assert w.clock_btn.isVisible()
        assert w.clock_label.isVisible()
        assert not w.import_btn.isVisible()
        assert not w.export_btn.isVisible()
        assert not w.settings_btn.isVisible()

        w.set_locked(False)
        app.processEvents()
        assert w.import_btn.isVisible()
        assert w.export_btn.isVisible()
        assert w.settings_btn.isVisible()
        w.close()


def test_click_lock_icon_toggles_lock_and_unlock(app):
    """回归:点击右上锁头图标可锁定,再点一次立即解锁并恢复全部控件。

    用 QTest.mouseClick 真实走一遍事件管线(含窗口 eventFilter),
    防止锁头点击被边缘缩放逻辑吞掉、或解锁后控件可见性不刷新。
    """
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("任务一")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        item = list(w._active_items.values())[0]

        QTest.mouseClick(w.header.lock_btn, Qt.LeftButton, pos=QPoint(14, 14))
        app.processEvents()
        assert w._locked
        assert item.dot.isVisible()          # 完成状态保留可见
        assert not item.handle.isVisible()
        assert not w._inline_add_btn.isVisible()

        # 锁定态圆点只做展示,点击不改变完成状态
        QTest.mouseClick(item.dot, Qt.LeftButton)
        app.processEvents()
        assert not store.completed_tasks()

        QTest.mouseClick(w.header.lock_btn, Qt.LeftButton, pos=QPoint(14, 14))
        app.processEvents()
        assert not w._locked
        assert item.dot.isVisible()
        assert w._inline_add_btn.isVisible()


def test_only_plus_glyph_area_creates_task(app):
    """只有点中 + 号本身才新建;按钮右侧的空白不触发。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        btn = w._inline_add_btn
        before = len(store.active_tasks())

        # 加号按钮右侧的列表空白:没有可点的按钮区域
        right_blank = btn.mapTo(w.list_widget, QPoint(80, btn.height() // 2))
        QTest.mouseClick(w.list_widget, Qt.LeftButton, pos=right_blank)
        app.processEvents()
        assert len(store.active_tasks()) == before

        QTest.mouseClick(btn, Qt.LeftButton, pos=btn.rect().center())
        app.processEvents()
        assert len(store.active_tasks()) == before + 1
        w.close()


def test_macos_style_header_structure(app):
    """标题栏保留标语与锁头图标、底部保留行内加号。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store)

        assert w.header.title_label.text() == "JUST DO IT."
        assert w.header.height() == 36
        assert w.header.lock_btn.width() == 28
        assert w._inline_add_btn.height() == 36
        assert w._inline_add_btn.width() == 36  # 悬停/点击只覆盖符号本身
        assert "font-size: 20px" in w.container.styleSheet()

        # 底栏上沿保留 1px 分隔线,正好压在设置栏上方
        w.show()
        app.processEvents()
        assert w.bottom_sep.height() == 1
        assert w.bottom_sep.geometry().bottom() < w.corner_bar.geometry().top()
        # 分隔线左右各缩进 12px,不顶到卡片边缘
        assert w.bottom_sep.x() == 12
        assert w.bottom_sep.width() == w.corner_bar.width() - 24
        w.close()


def test_header_minimize_button_minimizes_window(app):
    """顶部栏减号按钮在锁头左侧,单击后窗口最小化。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        w.show()
        app.processEvents()

        assert w.header.min_btn.isVisible()
        # 标题栏高度和图标间距保持收紧后的固定值
        assert w.header.height() == 36
        xs = [
            btn.mapTo(w.header, QPoint(0, 0)).x()
            for btn in (
                w.header.pin_btn, w.header.eye_btn,
                w.header.min_btn, w.header.lock_btn,
            )
        ]
        gaps = [b - a - 28 for a, b in zip(xs, xs[1:])]
        assert gaps == [1, 1, 1]
        assert (
            w.header.min_btn.mapTo(w.header, QPoint(0, 0)).x()
            < w.header.lock_btn.mapTo(w.header, QPoint(0, 0)).x()
        )
        # 有最小化能力,任务栏点击才会切换最小化并播放系统动画
        assert w.windowFlags() & Qt.WindowMinimizeButtonHint
        QTest.mouseClick(w.header.min_btn, Qt.LeftButton)
        app.processEvents()
        assert w.isMinimized()
        w.close()


def test_native_caption_style_for_minimize_animation(app):
    """无边框窗口补回 WS_CAPTION 供 DWM 播放动画,且非客户区压成 0。"""
    if sys.platform != "win32" or app.platformName() != "windows":
        pytest.skip("原生样式位只在 Windows 平台可验证")
    import ctypes

    with tempfile.TemporaryDirectory() as d:
        w = MainWindow(
            TaskStore(Path(d) / "tasks.json"),
            settings_path=Path(d) / "settings.json",
        )
        w.setAttribute(Qt.WA_DontShowOnScreen, True)
        w.show()
        app.processEvents()

        hwnd = int(w.winId())
        style = ctypes.windll.user32.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF
        assert style & 0x00C00000 == 0x00C00000  # WS_CAPTION

        class RECT(ctypes.Structure):
            _fields_ = [
                ("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long),
            ]

        window_rect, client_rect = RECT(), RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(window_rect))
        ctypes.windll.user32.GetClientRect(hwnd, ctypes.byref(client_rect))
        assert (client_rect.right - client_rect.left,
                client_rect.bottom - client_rect.top) == (
            window_rect.right - window_rect.left,
            window_rect.bottom - window_rect.top,
        )
        w.close()


def test_task_rows_stay_compact_when_window_grows(app):
    """窗口变高时，任务行保持紧凑，额外空间留在列表底部。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("任务一")
        store.add("任务二")
        w = MainWindow(store)
        w.show()
        app.processEvents()

        heights_before = [item.height() for item in w._active_items.values()]
        assert max(heights_before) <= 48
        w.resize(w.width(), w.height() + 240)
        app.processEvents()
        heights_after = [item.height() for item in w._active_items.values()]

        assert heights_after == heights_before


def test_edit_height_stays_locked_while_editing(app):
    """编辑期间行高锁定为展示行高,输入更多行也不拉高窗体。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        task = store.add("短任务")
        w = MainWindow(store)
        w.show()
        app.processEvents()

        item = w._active_items[task.id]
        display_height = item.height()
        item.start_edit()
        app.processEvents()
        edit_height = item.edit.height()
        assert not item.edit.textCursor().hasSelection()
        assert item.edit.minimumHeight() == item.edit.maximumHeight()
        assert edit_height >= item.edit.fontMetrics().lineSpacing() + 2
        assert item.height() == display_height      # 进入编辑窗体不动
        # 单行编辑文字与展示态同一垂直位置,进入编辑不跳变
        label_top = (item.label.height() - item.label.fontMetrics().height()) // 2
        edit_top = item.edit.viewport().y() + item.edit.cursorRect().top()
        assert edit_top == label_top

        item.edit.setPlainText("第一行\n第二行\n第三行")
        app.processEvents()
        assert item.edit.height() == edit_height    # 输入多行仍不动
        assert item.height() == display_height
        assert item.edit.verticalScrollBar().maximum() > 0  # 多出的内容框内滚动

        item._on_editing_finished()
        app.processEvents()
        assert item.stack.height() == item.label.height()
        assert item.height() >= item.dot.height() + 8

        item.start_edit()
        app.processEvents()
        assert item.edit.toPlainText() == "第一行\n第二行\n第三行"
        assert item.edit.height() > edit_height     # 三行展示行更高,编辑同高
        assert not item.edit.textCursor().hasSelection()
        item._on_editing_finished()
        w.close()


def test_new_task_opens_as_one_line_editor(app):
    """新增条目按单行高度进入编辑,不沿用控件布局前的默认高度。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("已有任务")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        existing_h = next(iter(w._active_items.values())).height()
        win_h = w.height()

        w.add_task()
        app.processEvents()
        app.processEvents()
        item = w._active_items[store.active_tasks()[-1].id]
        fm = item.edit.fontMetrics()

        assert item.stack.currentIndex() == item._EDIT_PAGE
        assert item._edit_height_lock == item.label.height()
        assert item.height() <= existing_h + 8
        assert item.edit.height() <= fm.lineSpacing() + 8
        assert w.height() == win_h
        w.close()


def test_long_text_stays_visible_after_reopening_and_resizing(app):
    """长文本重新编辑和缩窄窗口后，编辑框仍完整容纳文本。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        text = "这是一段用于验证自动换行和重新编辑的较长任务文本。" * 4
        task = store.add(text)
        w = MainWindow(store)
        w.show()
        app.processEvents()

        item = w._active_items[task.id]
        item.start_edit()
        app.processEvents()
        first_height = item.edit.height()
        assert item.edit.textCursor().position() == len(text)
        assert not item.edit.textCursor().hasSelection()

        item._on_editing_finished()
        w.resize(220, w.height())
        app.processEvents()
        assert item.label.height() >= item.label.heightForWidth(item.label.width())

        item.start_edit()
        app.processEvents()
        assert item.edit.toPlainText() == text
        assert item.edit.textCursor().position() == len(text)
        assert item.edit.height() >= first_height
        assert item.edit.verticalScrollBar().maximum() == 0
        assert item.edit.verticalScrollBar().value() == 0


def test_typing_during_edit_skips_wrapped_height_measure(app, monkeypatch):
    """编辑期间行高锁定,输入文字不应再全量测量换行高度。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        task = store.add("原任务")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        item = w._active_items[task.id]
        item.start_edit()
        app.processEvents()
        lock_h = item.edit.minimumHeight()
        calls = []
        monkeypatch.setattr(
            item, "_wrapped_text_height",
            lambda width: calls.append(width) or 20)

        QTest.keyClicks(item.edit, "abc")
        app.processEvents()

        assert calls == []
        assert item.edit.toPlainText().endswith("abc")
        assert item.edit.minimumHeight() == lock_h
        assert item._edit_height_lock == lock_h
        item._on_editing_finished()
        w.close()


def test_unbreakable_long_string_wraps_and_does_not_stretch_window(app):
    """连续无空格长串(如纯数字)应换行显示,且不把任务行撑到内容宽度。

    历史 bug 1:QLabel.wordWrap 只在词边界换行,纯数字/无空格长串没有
    断行点,minimumSizeHint 返回整行宽度,把任务行和窗口撑爆。
    修复:展示文本经 _wrap_for_label 在每个字符后注入零宽空格(U+200B)
    提供断行点;label 水平方向用 QSizePolicy.Ignored,宽度不参与布局。
    store 里的文本始终是原始内容,不含零宽空格。
    """
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        task = store.add("1" * 364)
        store.add("正常任务")
        w = MainWindow(store)
        w.resize(320, 460)
        w.show()
        for _ in range(5):
            app.processEvents()

        item = w._active_items[task.id]
        # 数字长串确实换行了:高度超过单行行高
        assert item.label.height() > item.label.fontMetrics().lineSpacing() + 1
        # 任务行宽度受窗口约束,不被长串撑开
        assert item.width() <= w.width()
        assert item.stack.width() <= w.width()
        # 行高足够容纳全部换行后的文本
        assert item.label.height() >= item.label.heightForWidth(item.label.width())

        # 缩窄窗口后约束依然成立,且换行更多(高度增加)
        h_before = item.label.height()
        w.resize(220, w.height())
        for _ in range(5):
            app.processEvents()
        assert item.stack.width() <= w.width()
        assert item.label.height() > h_before

        # store 不被零宽空格污染
        assert "​" not in store.get(task.id).text

        # 重开后同样成立
        store2 = TaskStore(Path(d) / "tasks.json")
        w2 = MainWindow(store2)
        w2.resize(320, 460)
        w2.show()
        for _ in range(5):
            app.processEvents()
        item2 = w2._active_items[task.id]
        assert item2.stack.width() <= w2.width()
        assert item2.label.height() > item2.label.fontMetrics().lineSpacing() + 1


def test_long_press_drag_reorders_tasks_and_persists(app):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        path = root / "tasks.json"
        store = TaskStore(path)
        first = store.add("第一")
        second = store.add("第二")
        third = store.add("第三")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        item = w._active_items[first.id]
        target = w._active_items[third.id]
        press_pos = QPoint(4, item.label.height() // 2)  # 文字上,不是行末空白
        press_global = item.label.mapToGlobal(press_pos)
        target_global = target.mapToGlobal(QPoint(target.width() // 2, target.height() + 8))
        press = QMouseEvent(
            QEvent.MouseButtonPress,
            QPointF(press_pos),
            QPointF(press_global),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        assert item.eventFilter(item.label, press) is True
        assert item._dragging is False
        QTest.qWait(item.LONG_PRESS_MS + 30)
        assert item._dragging is True

        move = QMouseEvent(
            QEvent.MouseMove,
            QPointF(item.label.mapFromGlobal(target_global)),
            QPointF(target_global),
            Qt.NoButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        assert item.eventFilter(item.label, move) is True
        app.processEvents()
        assert [row.task.id for row in w._ordered_task_items()] == [second.id, third.id, first.id]

        release = QMouseEvent(
            QEvent.MouseButtonRelease,
            QPointF(item.label.mapFromGlobal(target_global)),
            QPointF(target_global),
            Qt.LeftButton,
            Qt.NoButton,
            Qt.NoModifier,
        )
        assert item.eventFilter(item.label, release) is True
        app.processEvents()
        assert item._dragging is False
        assert [task.id for task in TaskStore(path).active_tasks()] == [second.id, third.id, first.id]


def test_edge_hover_sets_resize_cursor(app):
    """鼠标悬停到窗口边缘/角落时,容器光标变为对应的缩放光标。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("任务一")
        w = MainWindow(store)
        w.move(0, 0)
        w.resize(300, 440)
        w.show()
        app.processEvents()

        def hover(gx, gy):
            ev = QMouseEvent(
                QEvent.MouseMove, QPointF(1, 1), QPointF(gx, gy),
                Qt.NoButton, Qt.NoButton, Qt.NoModifier,
            )
            w.eventFilter(w.container, ev)
            oc = QApplication.overrideCursor()
            return oc.shape() if oc is not None else Qt.ArrowCursor

        wd, ht = w.width(), w.height()
        assert hover(wd - 1, ht // 2) == Qt.SizeHorCursor      # 右边 → ↔
        assert hover(wd // 2, ht - 1) == Qt.SizeVerCursor      # 下边 → ↕
        assert hover(wd - 1, ht - 1) == Qt.SizeFDiagCursor     # 右下角 → ↖↘
        assert hover(1, ht - 1) == Qt.SizeBDiagCursor          # 左下角 → ↗↙
        assert hover(wd - 1, 1) == Qt.SizeBDiagCursor          # 右上角 → ↗↙
        assert hover(wd // 2, ht // 2) == Qt.ArrowCursor       # 中间 → 箭头
        w._apply_edge_cursor(None)  # 复位,避免污染后续测试


def test_list_bottom_edge_can_resize(app):
    """列表区域子控件贴近底边时,仍能拖拽窗口底边缩放。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("任务一")
        w = MainWindow(store)
        w.move(0, 0)
        w.resize(300, 440)
        w.show()
        app.processEvents()

        old_h = w.height()
        x = w.width() // 2
        y = old_h - 1
        press = QMouseEvent(
            QEvent.MouseButtonPress, QPointF(x, y), QPointF(x, y),
            Qt.LeftButton, Qt.LeftButton, Qt.NoModifier,
        )
        assert w.eventFilter(w.container, press) is True

        move = QMouseEvent(
            QEvent.MouseMove, QPointF(x, y + 30), QPointF(x, y + 30),
            Qt.NoButton, Qt.LeftButton, Qt.NoModifier,
        )
        assert w.eventFilter(w.container, move) is True

        release = QMouseEvent(
            QEvent.MouseButtonRelease, QPointF(x, y + 30), QPointF(x, y + 30),
            Qt.LeftButton, Qt.NoButton, Qt.NoModifier,
        )
        assert w.eventFilter(w.container, release) is True
        assert w.height() > old_h
        w._apply_edge_cursor(None)


def test_completed_task_delete_moves_to_history(app):
    """已完成任务从列表删除后进历史记录。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        t = store.add("做完的")
        store.complete(t.id)
        w = MainWindow(store)
        w.show()
        app.processEvents()
        assert len(store.completed_tasks()) == 1
        assert t.id in w._active_items

        w.on_delete(t.id)
        app.processEvents()
        assert len(store.completed_tasks()) == 0
        assert store.get(t.id) is t
        assert t.deleted is True
        assert store.history_tasks() == [t]
        assert t.id not in w._active_items


def test_completed_text_is_always_plain_text(app):
    """HTML 形态的任务完成后仍按字面显示，不改变内容样式。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        task = store.add("<b>字面标签</b>")
        store.complete(task.id)
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        app.processEvents()
        row = w._active_items[task.id]
        label = row.label

        assert label.textFormat() == Qt.PlainText
        # label 存的是注入零宽空格的展示文本,去掉 ZWSP 后应还原原始文本
        assert label.text().replace("​", "") == "<b>字面标签</b>"
        # store 里始终是原始文本,不含零宽空格
        assert "​" not in store.get(task.id).text


def test_settings_window_closes_with_main_window(app):
    """独立设置窗口不能在主窗口关闭后继续让应用驻留。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        w.show()
        w.open_settings()
        app.processEvents()
        settings_win = w._settings_win
        assert settings_win.isVisible()

        w.close()
        app.processEvents()
        assert not settings_win.isVisible()


def test_settings_window_bottom_aligns_with_main_window(app):
    """设置窗下沿与便签下沿平齐。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        w.move(120, 80)
        w.show()
        w.open_settings()
        app.processEvents()
        settings_win = w._settings_win
        visible_bottom = w.container.mapToGlobal(
            w.container.rect().bottomLeft()
        ).y()
        assert settings_win.frameGeometry().bottom() == visible_bottom
        w.close()


def test_first_frame_rows_use_final_wrapped_height(app):
    """首帧就按含滚动条的最终宽度排好行高,不能显示后再逐层展开。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        for i in range(14):
            store.add(
                f"任务 {i:02d}：这是一段足够长的文本，"
                "用来观察首次显示时行高是否发生变化"
            )
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        items = list(w._active_items.values())
        first_geo = {}

        class _PaintSpy(QObject):
            def eventFilter(self, obj, ev):
                if ev.type() == QEvent.Paint and id(obj) not in first_geo:
                    first_geo[id(obj)] = obj.geometry()
                return False

        spy = _PaintSpy()
        for item in items:
            item.installEventFilter(spy)
        w.show()
        app.processEvents()
        app.processEvents()

        assert first_geo
        for item in items:
            if id(item) in first_geo:
                assert first_geo[id(item)] == item.geometry()
        w.close()


def test_dot_only_completes_when_released_inside(app):
    """在圆点按下后拖出再释放，不应误完成任务。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        task = store.add("任务")
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        w.show()
        app.processEvents()
        dot = w._active_items[task.id].dot

        QTest.mousePress(dot, Qt.LeftButton, pos=QPoint(9, 9))
        QTest.mouseRelease(dot, Qt.LeftButton, pos=QPoint(-2, -2))
        app.processEvents()
        assert store.get(task.id).completed is False

        QTest.mouseClick(dot, Qt.LeftButton, pos=QPoint(9, 9))
        app.processEvents()
        assert store.get(task.id).completed is True


def test_font_settings_apply_and_flush_on_immediate_close(app):
    """字体名称/字号立即生效，防抖期内退出也必须保存。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        settings_path = root / "settings.json"
        store = TaskStore(root / "tasks.json")
        task = store.add("带样式任务")
        w = MainWindow(store, settings_path=settings_path)
        w.show()
        w.settings.font_family = "Arial"
        w.settings.font_size = 16
        w._on_settings_changed()

        font = w._active_items[task.id].label.font()
        assert font.family() == "Arial"
        assert font.pixelSize() == 16

        w.close()
        loaded = AppSettings.load(settings_path)
        assert loaded.font_family == "Arial"
        assert loaded.font_size == 16


def test_edit_only_via_context_menu(app, monkeypatch):
    """正文编辑只保留右键"编辑"入口;单击、双击、行末空白都不进入编辑。"""
    from PySide6.QtGui import QContextMenuEvent

    from sticky_tasks import task_item as ti
    from sticky_tasks.i18n import t

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("点我编辑")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()
        item = w._active_items[task.id]
        page = item.stack.widget(item._LABEL_PAGE)
        text_pos = QPoint(2, item.label.height() // 2)
        tail_pos = QPoint(page.width() - 8, page.height() // 2)

        QTest.mouseClick(item.label, Qt.LeftButton, pos=text_pos)
        QTest.mouseClick(page, Qt.LeftButton, pos=tail_pos)
        QTest.mouseDClick(item.label, Qt.LeftButton, pos=text_pos)
        QTest.mouseDClick(page, Qt.LeftButton, pos=tail_pos)
        app.processEvents()
        assert item.stack.currentIndex() == item._LABEL_PAGE

        class FakeMenu(ti.QMenu):
            def exec(self, *args, **kwargs):
                for action in self.actions():
                    if action.text() == t("task.edit"):
                        return action
                return None

        monkeypatch.setattr(ti, "QMenu", FakeMenu)
        item.contextMenuEvent(QContextMenuEvent(
            QContextMenuEvent.Mouse, QPoint(10, 10), QPoint(10, 10)))
        app.processEvents()
        assert item.stack.currentIndex() == item._EDIT_PAGE
        item._exit_edit()
        w.close()


def test_keyboard_shortcuts_do_not_create_task_on_tab(app):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        w.activateWindow()
        app.processEvents()

        # Tab 新增已彻底移除
        QTest.keyClick(w, Qt.Key_Tab)
        app.processEvents()
        assert len(store.active_tasks()) == 0

        QTest.keyClick(w, Qt.Key_L, Qt.ControlModifier)
        app.processEvents()
        assert w._locked
        QTest.keyClick(w, Qt.Key_Tab)
        app.processEvents()
        assert len(store.active_tasks()) == 0


def test_deleted_task_can_be_restored_from_history_window(app):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("不要删我")
        second = store.add("第二个任务")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        w.on_delete(task.id)
        app.processEvents()
        assert task.deleted is True
        assert task.id not in w._active_items

        w.open_history()
        history = w._history_win
        item = history.tree.topLevelItem(0)
        assert item.data(0, Qt.UserRole) == task.id
        item.setCheckState(0, Qt.Checked)
        history.restore_selected()
        app.processEvents()
        assert store.get(task.id) is task
        assert task.deleted is False
        assert task.id in w._active_items
        visible_ids = [
            w.list_layout.itemAt(index).widget().task.id
            for index in range(2)
        ]
        assert visible_ids == [task.id, second.id]


def test_history_window_lists_only_deleted_tasks(app):
    """主列表里仍在展示的完成项不进历史,历史只列已删除任务。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        completed = store.add("完成项")
        deleted = store.add("删除项")
        store.complete(completed.id)
        store.delete(deleted.id)
        w = MainWindow(store, settings_path=root / "settings.json")
        w.open_history()
        history = w._history_win

        assert history.tree.topLevelItemCount() == 1
        assert history.tree.topLevelItem(0).data(0, Qt.UserRole) == deleted.id
        assert completed.id in w._active_items


def test_history_window_batch_permanently_deletes_selected(app):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        completed = store.add("完成项")
        deleted = store.add("删除项")
        store.complete(completed.id)
        store.delete(deleted.id)
        w = MainWindow(store, settings_path=root / "settings.json")
        w.open_history()
        history = w._history_win

        history._toggle_all()
        history.delete_selected(confirm=False)
        app.processEvents()

        assert store.history_tasks() == []
        assert history.tree.topLevelItemCount() == 0
        # 已完成项不算历史,不会被这次批量永久删除带走
        assert store.get(completed.id).deleted is False
        assert store.get(deleted.id) is None


def test_loaded_rows_do_not_animate_but_new_rows_do(app):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        existing = store.add("已有任务")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        assert w._active_items[existing.id].graphicsEffect() is None
        w.add_task()
        new_item = list(w._active_items.values())[-1]
        assert new_item.graphicsEffect() is not None


def test_window_geometry_is_restored_and_clamped_to_screen(app):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        settings_path = root / "settings.json"
        settings = AppSettings(
            window_x=100000,
            window_y=100000,
            window_width=360,
            window_height=500,
        )
        settings.save(settings_path)
        w = MainWindow(TaskStore(root / "tasks.json"), settings_path=settings_path)
        screen = QApplication.primaryScreen().availableGeometry()

        assert screen.contains(w.frameGeometry().topLeft())
        assert w.width() == 360
        assert w.height() == 500


def test_empty_hint_visibility_follows_task_count(app):
    """无活跃任务时显示引导提示,有任务时隐藏。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()
        assert w._empty_hint.isVisible()

        w.add_task()
        app.processEvents()
        new_item = list(w._active_items.values())[-1]
        new_item.edit.setPlainText("第一个任务")
        new_item._on_editing_finished()
        app.processEvents()
        assert not w._empty_hint.isVisible()

        # 完成唯一任务后它仍留在列表里(绿勾+淡文字),列表不算空
        only_id = list(w._active_items.keys())[0]
        w.on_complete(only_id)
        app.processEvents()
        assert not w._empty_hint.isVisible()


def test_edge_fade_pixmap_is_cached_until_resize_or_theme_change(app):
    """羽化位图只在尺寸/主题变化时重建。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.resize(300, 400)
        w.show()
        app.processEvents()

        pm1 = w._edge_fade_pixmap()
        pm2 = w._edge_fade_pixmap()
        assert pm1 is pm2

        w.resize(310, 400)
        app.processEvents()
        pm3 = w._edge_fade_pixmap()
        assert pm3 is not pm1


def test_single_instance_lock_blocks_second_acquire(tmp_path):
    """同一数据目录的第二个实例拿不到锁。"""
    from sticky_tasks.single_instance import SingleInstance

    first = SingleInstance(tmp_path)
    assert first.try_acquire() is True
    second = SingleInstance(tmp_path)
    assert second.try_acquire() is False


# ---- 图钉置顶 / 眼睛隐藏文本 / 最小化菜单 ----
def test_pin_toggles_stays_on_top_and_persists(app):
    """图钉切换置顶,状态写入 settings 跨重启保持。

    运行时置顶走原生 SetWindowPos(不重建窗口、不闪烁),
    故这里只验证按钮状态与持久化;启动恢复另测 windowFlags。
    """
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        w.set_always_on_top(True)
        app.processEvents()
        assert w.header.pin_btn._pinned
        w._flush_settings_save()
        assert AppSettings.load(root / "settings.json").always_on_top is True

        w.set_always_on_top(False)
        app.processEvents()
        assert not w.header.pin_btn._pinned
        w._flush_settings_save()
        assert AppSettings.load(root / "settings.json").always_on_top is False


def test_pin_state_restored_on_startup(app):
    """重启后按 settings 恢复置顶态(状态模型 + 按钮同步)。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        AppSettings(always_on_top=True).save(root / "settings.json")
        w = MainWindow(store, settings_path=root / "settings.json")
        assert w._always_on_top is True
        assert w.header.pin_btn._pinned


def test_eye_masks_text_across_views(app):
    """隐藏态下主列表(含已完成行)、历史窗口统一显示掩码,新建任务同样掩码。"""
    from sticky_tasks.task_item import TEXT_MASK

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        store.add("保留的任务")
        done = store.add("机密任务")
        store.complete(done.id)
        gone = store.add("已删机密")
        store.delete(gone.id)
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        item = w._active_items[list(w._active_items)[0]]
        done_item = w._active_items[done.id]
        assert "保留的任务" in item.label.text().replace("\u200b", "")

        w.set_text_hidden(True)
        assert item.label.text() == TEXT_MASK
        assert done_item.label.text() == TEXT_MASK

        # 隐藏态下新建并编辑任务,提交后仍为掩码(编辑框内是真实文本)
        w.add_task()
        app.processEvents()
        new_item = list(w._active_items.values())[-1]
        new_item.start_edit()
        new_item.edit.setPlainText("新增机密")
        new_item._on_editing_finished()
        app.processEvents()
        assert new_item.label.text() == TEXT_MASK

        # 历史窗口同步掩码
        w.open_history()
        hw = w._history_win
        texts = [
            hw.tree.topLevelItem(i).text(0)
            for i in range(hw.tree.topLevelItemCount())
        ]
        assert texts == [TEXT_MASK]

        # 恢复显示
        w.set_text_hidden(False)
        assert "保留的任务" in item.label.text().replace("\u200b", "")
        assert new_item.label.text().replace("\u200b", "") == "新增机密"
        assert "机密任务" in done_item.label.text().replace("\u200b", "")


def test_header_menu_contains_quit_and_minimize(app, monkeypatch):
    """顶部/页面菜单内容正确,并统一使用当前主题的菜单样式。"""
    from sticky_tasks import main_window as mw
    from sticky_tasks.i18n import t
    from sticky_tasks.task_item import MENU_BG_ALPHA, menu_qss

    captured = []

    class FakeMenu(mw.QMenu):
        def exec(self, *args):
            captured.append((
                self.styleSheet(),
                [a.text() for a in self.actions()],
                self.testAttribute(Qt.WA_TranslucentBackground),
                bool(self.windowFlags() & Qt.FramelessWindowHint),
                bool(self.windowFlags() & Qt.NoDropShadowWindowHint),
            ))
            return None

    monkeypatch.setattr(mw, "QMenu", FakeMenu)
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        w.show_header_menu(QPoint(0, 0))
        w._show_page_menu(QPoint(0, 0))

    assert captured[0][0] == menu_qss(w.theme)
    assert f", {MENU_BG_ALPHA});" in captured[0][0]
    assert captured[0][1][-2:] == ["退出", "最小化"]
    assert captured[0][2:] == (True, True, True)
    assert captured[1][0] == menu_qss(w.theme)
    assert captured[1][1] == [t("page.delete_menu")]


def test_locked_header_right_click_is_ignored(app, monkeypatch):
    """锁定态下右键顶部栏不弹菜单。"""
    from sticky_tasks import main_window as mw
    from PySide6.QtGui import QContextMenuEvent

    captured = {}

    class FakeMenu:
        def __init__(self, parent=None):
            pass

        def addAction(self, text, slot=None):
            pass

        def exec(self, *args):
            captured["shown"] = True
            return None

    monkeypatch.setattr(mw, "QMenu", FakeMenu)
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        w.set_locked(True)
        ev = QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, QPoint(5, 5), QPoint(5, 5),
        )
        w.header.contextMenuEvent(ev)
    assert "shown" not in captured


# ---- 两层树:子项 / 折叠 / 级联完成 / 拖拽换组 ----

def _tree_window(root):
    store = TaskStore(root / "tasks.json")
    parent = store.add("本周")
    child = store.add("写周报", parent_id=parent.id)
    other = store.add("别的")
    w = MainWindow(store, settings_path=root / "settings.json")
    w.show()
    QApplication.processEvents()
    return store, w, parent, child, other


def test_child_row_is_indented_and_parent_gets_chevron(app):
    with tempfile.TemporaryDirectory() as d:
        store, w, parent, child, other = _tree_window(Path(d))

        item = w._active_items[child.id]
        assert item.level == 1
        assert item._layout.contentsMargins().left() > w._active_items[parent.id]._layout.contentsMargins().left()
        # 父项出现折叠箭头且加粗
        assert w._active_items[parent.id].chev.isVisible()
        assert not item.chev.isVisible()
        assert w._active_items[parent.id].label.font().weight() == QFont.DemiBold
        # 行顺序:父项紧跟子项
        assert [row.task.id for row in w._ordered_task_items()] == [
            parent.id, child.id, other.id,
        ]


def test_plus_button_adds_child_and_starts_edit(app):
    with tempfile.TemporaryDirectory() as d:
        store, w, parent, child, other = _tree_window(Path(d))

        plus = w._active_items[other.id].plus
        assert plus.isVisible()
        QTest.mouseClick(plus, Qt.LeftButton)
        app.processEvents()

        added = store.active_children(other.id)
        assert len(added) == 1
        item = w._active_items[added[0].id]
        assert item.level == 1
        assert item.stack.currentIndex() == item._EDIT_PAGE   # 直接进入编辑
        assert [row.task.id for row in w._ordered_task_items()] == [
            parent.id, child.id, other.id, added[0].id,
        ]


def test_plus_button_expands_collapsed_parent(app):
    with tempfile.TemporaryDirectory() as d:
        store, w, parent, child, other = _tree_window(Path(d))
        w.on_toggle_collapse(parent.id)
        app.processEvents()
        assert store.get(parent.id).collapsed is True

        QTest.mouseClick(w._active_items[parent.id].plus, Qt.LeftButton)
        app.processEvents()

        assert store.get(parent.id).collapsed is False
        added = [t for t in store.active_children(parent.id) if t.id != child.id]
        assert len(added) == 1
        assert w._active_items[added[0].id].isVisible() is True


def test_plus_button_hidden_for_children_and_when_locked(app):
    with tempfile.TemporaryDirectory() as d:
        store, w, parent, child, other = _tree_window(Path(d))

        # 子项不能再往下建一层,整个行尾槽位都不占
        assert w._active_items[child.id].plus.isVisible() is False
        assert w._active_items[other.id].plus.isVisible() is True

        # 锁定后槽位保留(星标列对齐),但加号/箭头只读
        w.set_locked(True)
        app.processEvents()
        item = w._active_items[other.id]
        assert item.plus.isVisible() is True
        assert w._active_items[parent.id].chev.isVisible() is True
        QTest.mouseClick(item.plus, Qt.LeftButton)
        QTest.mouseClick(w._active_items[parent.id].chev, Qt.LeftButton)
        app.processEvents()
        assert store.active_children(other.id) == []
        assert store.get(parent.id).collapsed is False

        w.set_locked(False)
        app.processEvents()
        assert w._active_items[other.id].plus.isVisible() is True
        assert w._active_items[parent.id].chev.isVisible() is True


def test_path_row_dot_is_read_only(app, monkeypatch, tmp_path):
    """链接行的圆点只作提示,点击不切换完成/关注,也不给可点击提示。"""
    from sticky_tasks import task_item as ti

    monkeypatch.setattr(
        ti, "local_path_target",
        lambda text: text if text and text.startswith("D:") else None,
    )
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("D:\\资料")
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()

    item = w._active_items[task.id]
    QTest.mouseClick(item.dot, Qt.LeftButton)
    app.processEvents()
    current = store.get(task.id)
    assert current.completed is False
    assert current.attention is False
    assert item.dot._openable is True
    assert item.dot.toolTip() == ""
    assert item.dot.cursor().shape() == Qt.ArrowCursor
    w.close()


def test_new_task_appends_at_list_end(app):
    """新增条目落在列表最下方条目之后,已完成的也在它上面。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        first = store.add("第一")
        done = store.add("已完成")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()
        w.on_complete(done.id)
        app.processEvents()

        w.add_task()
        app.processEvents()
        new_item = list(w._active_items.values())[-1]
        new_item.start_edit()
        new_item.edit.setPlainText("新任务")
        new_item._on_editing_finished()
        app.processEvents()

        expected = [first.id, done.id, new_item.task.id]
        assert [t.id for t in store.ordered_active(True)] == expected
        assert [row.task.id for row in w._ordered_task_items()] == expected
        w.close()


def test_star_hugs_text_on_every_state(app):
    """星标紧跟文字(间距同普通行内元素);完成/锁定后位置不变,子项没有。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        parent = store.add("父")
        child = store.add("子", parent_id=parent.id)
        plain = store.add("普通")
        done = store.add("完成")
        AppSettings().save(root / "settings.json")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()
        w.on_complete(done.id)
        app.processEvents()

        from sticky_tasks.task_item import OPEN_GAP

        def star_gap(task):
            item = w._active_items[task.id]
            return item.star.x() - (item.label.x() + item.label.width())

        for task in (parent, plain, done):
            item = w._active_items[task.id]
            assert item.star.isVisible()
            assert star_gap(task) == OPEN_GAP
            # 星标排在文字行内、打开符号之前,不是行尾槽位
            assert (
                item._text_row.indexOf(item.label) + 1
                == item._text_row.indexOf(item.star)
            )
            assert item.star.x() < item._text_row.geometry().width() // 2

        assert w._active_items[child.id].star.isVisible() is False

        gap = star_gap(plain)
        w.set_locked(True)
        app.processEvents()
        assert star_gap(done) == gap
        w.close()


def test_star_button_toggles_and_persists(app):
    """星标紧跟文字;点击切换并落盘,重启保留。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("重要任务")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        item = w._active_items[task.id]
        assert (
            item._text_row.indexOf(item.label) + 1
            == item._text_row.indexOf(item.star)
        )
        assert (
            item._text_row.indexOf(item.star) + 1
            == item._text_row.indexOf(item.open_btn)
        )
        assert item.star.starred() is False
        assert item.star.isVisible()
        assert item.star.toolTip() == "标为星标"

        QTest.mouseClick(item.star, Qt.LeftButton)
        app.processEvents()
        assert item.star.starred() is True
        assert item.star.toolTip() == "取消星标"
        assert store.get(task.id).starred is True
        w.close()

        w2 = MainWindow(TaskStore(root / "tasks.json"), settings_path=root / "settings.json")
        w2.show()
        app.processEvents()
        assert w2._active_items[task.id].star.starred() is True

        QTest.mouseClick(w2._active_items[task.id].star, Qt.LeftButton)
        app.processEvents()
        assert TaskStore(root / "tasks.json").get(task.id).starred is False
        w2.close()


def test_star_hidden_for_children_visible_when_locked_or_completed(app):
    """星标只属于顶层行:子项不显示;锁定/已完成时可见但锁定态不可点。"""
    with tempfile.TemporaryDirectory() as d:
        store, w, parent, child, other = _tree_window(Path(d))
        assert w._active_items[child.id].star.isVisible() is False
        assert w._active_items[other.id].star.isVisible() is True

        w.set_locked(True)
        app.processEvents()
        locked_item = w._active_items[other.id]
        assert locked_item.star.isVisible() is True
        QTest.mouseClick(locked_item.star, Qt.LeftButton)
        app.processEvents()
        assert locked_item.star.starred() is False
        assert store.get(other.id).starred is False
        w.set_locked(False)
        app.processEvents()
        assert w._active_items[other.id].star.isVisible() is True
        w.close()

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("任务")
        AppSettings().save(root / "settings.json")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()
        w.on_complete(task.id)
        app.processEvents()
        item = w._active_items[task.id]
        assert item.star.isVisible() is True

        QTest.mouseClick(item.star, Qt.LeftButton)
        app.processEvents()
        assert item.star.starred() is True
        assert TaskStore(root / "tasks.json").get(task.id).starred is True
        w.close()


def test_collapse_hides_child_rows_and_persists(app):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store, w, parent, child, other = _tree_window(root)

        w.on_toggle_collapse(parent.id)
        app.processEvents()

        assert store.get(parent.id).collapsed is True
        assert w._active_items[child.id].isVisible() is False
        assert w._active_items[parent.id].isVisible() is True
        assert w._active_items[parent.id].chev.isVisible()

        # 重新打开窗口仍保持折叠
        w.close()
        w2 = MainWindow(TaskStore(root / "tasks.json"), settings_path=root / "settings.json")
        w2.show()
        app.processEvents()
        assert w2._active_items[child.id].isVisible() is False

        w2.on_toggle_collapse(parent.id)
        app.processEvents()
        assert w2._active_items[child.id].isVisible() is True


def test_completing_parent_cascades_to_children(app):
    with tempfile.TemporaryDirectory() as d:
        store, w, parent, child, other = _tree_window(Path(d))

        w.on_complete(parent.id)
        app.processEvents()

        assert [t.id for t in store.active_tasks()] == [other.id]
        assert {t.id for t in store.completed_tasks()} == {parent.id, child.id}
        # 完成行留在列表原位,父项与子项都带绿勾
        assert set(w._active_items) == {parent.id, child.id, other.id}
        assert w._active_items[parent.id].task.completed is True
        assert w._active_items[child.id].task.completed is True
        assert w._active_items[other.id].task.completed is False

        # 恢复父项时子项一起回来,顺序保持在原位
        w.on_restore(parent.id)
        app.processEvents()
        assert [row.task.id for row in w._ordered_task_items()] == [
            parent.id, child.id, other.id,
        ]


def test_tab_keeps_inserting_text_while_editing(app):
    """Tab 不再兼职调层级,编辑框里保持 Qt 默认行为。"""
    with tempfile.TemporaryDirectory() as d:
        store, w, parent, child, other = _tree_window(Path(d))
        item = w._active_items[other.id]
        item.start_edit()
        app.processEvents()

        QTest.keyClick(item.edit, Qt.Key_Backtab)
        app.processEvents()
        assert store.get(other.id).parent_id is None
        assert item.level == 0


def test_drag_into_group_changes_parent(app):
    with tempfile.TemporaryDirectory() as d:
        store, w, parent, child, other = _tree_window(Path(d))

        dragged = w._active_items[other.id]
        target = w._active_items[child.id]
        press_pos = QPoint(4, dragged.label.height() // 2)
        press_global = dragged.label.mapToGlobal(press_pos)
        press = QMouseEvent(
            QEvent.MouseButtonPress,
            QPointF(press_pos),
            QPointF(press_global),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        assert dragged.eventFilter(dragged.label, press) is True
        QTest.qWait(dragged.LONG_PRESS_MS + 30)
        assert dragged._dragging is True

        # 拖到子项行的上半部分 → 成为同一组的子项
        drop_global = target.mapToGlobal(QPoint(target.width() // 2, target.height() // 4))
        move = QMouseEvent(
            QEvent.MouseMove,
            QPointF(dragged.label.mapFromGlobal(drop_global)),
            QPointF(drop_global),
            Qt.NoButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        assert dragged.eventFilter(dragged.label, move) is True
        app.processEvents()
        assert dragged.level == 1

        release = QMouseEvent(
            QEvent.MouseButtonRelease,
            QPointF(dragged.label.mapFromGlobal(drop_global)),
            QPointF(drop_global),
            Qt.LeftButton,
            Qt.NoButton,
            Qt.NoModifier,
        )
        assert dragged.eventFilter(dragged.label, release) is True
        app.processEvents()

        assert store.get(other.id).parent_id == parent.id
        assert [t.id for t in store.ordered_active()] == [parent.id, other.id, child.id]


def test_empty_parent_is_completed_instead_of_deleted(app):
    """名字被清空的分组点完成时,不能把子项一起永久删掉。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        parent = store.add("分组")
        child = store.add("子任务", parent_id=parent.id)
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        w.show()
        app.processEvents()
        store.update_text(parent.id, "")   # 用户把分组名字清空了

        w.on_complete(parent.id)
        app.processEvents()

        assert store.get(parent.id) is not None
        assert store.get(child.id) is not None
        assert store.get(child.id).completed is True
        # 已完成的分组和子项仍留在列表里
        assert set(w._active_items) == {parent.id, child.id}
        assert w._active_items[parent.id].task.completed is True


def _enter_event(widget):
    """构造一个合法的 QEnterEvent:enterEvent 只认这个类型。"""
    pos = QPointF(widget.rect().center())
    return QEnterEvent(pos, pos, QPointF(widget.mapToGlobal(widget.rect().center())))


def test_chevron_sits_left_of_plus_and_plus_uses_icon_color(app):
    """父项右侧的顺序是「箭头、加号」,加号用主题图标色而不是强调蓝。"""
    with tempfile.TemporaryDirectory() as d:
        store, w, parent, child, other = _tree_window(Path(d))
        item = w._active_items[parent.id]
        lay = item._layout

        assert lay.indexOf(item.chev) < lay.indexOf(item.plus)
        assert item.chev.isVisible() is True
        assert item.plus._color == w.theme.icon_color
        assert item.plus._color != w.theme.accent_color


def test_leaving_row_clears_hover_so_rows_do_not_stay_lit(app):
    """鼠标划过之后只能剩一行高亮:Leave 必须无条件清掉悬停态。"""
    with tempfile.TemporaryDirectory() as d:
        store, w, parent, child, other = _tree_window(Path(d))
        first = w._active_items[parent.id]
        second = w._active_items[other.id]

        first.enterEvent(_enter_event(first))
        assert first._hovered is True
        assert first.plus._active is True

        # 从下往上划过:下一行 Enter,旧一行 Leave
        second.enterEvent(_enter_event(second))
        first.leaveEvent(QEvent(QEvent.Leave))
        app.processEvents()

        assert first._hovered is False
        assert first.plus._active is False
        assert second._hovered is True
        assert [k for k, v in w._active_items.items() if v._hovered] == [other.id]


def test_finishing_edit_clears_hover_highlight(app):
    """回车结束编辑后不应残留悬停底色。

    编辑期间整行不画悬停底色;切回展示页时只有文字区域重绘,若不清悬停态,
    画出来的底色会被裁成文字后面一块方矩形。退出编辑要清掉悬停并整行重绘。
    """
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("改这一行")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        item = list(w._active_items.values())[0]

        item.enterEvent(_enter_event(item))
        assert item._hovered is True

        item.start_edit()
        app.processEvents()
        item.edit.setPlainText("改这一行")
        item._on_editing_finished()
        app.processEvents()

        assert item.stack.currentIndex() == 0
        assert item._hovered is False
        assert item.dot._row_hovered is False
        assert item.plus._active is False

        # 整行渲染里不应再出现悬停底色(分隔线用的不是这个颜色)
        hover = item._hover_color
        want = (hover.red(), hover.green(), hover.blue(), hover.alpha())
        img = item.grab().toImage()
        hits = 0
        for y in range(img.height()):
            for x in range(img.width()):
                c = img.pixelColor(x, y)
                if (c.red(), c.green(), c.blue(), c.alpha()) == want:
                    hits += 1
        assert hits == 0


def test_history_window_shows_parent_task_name(app):
    """历史列表按时间排,父子不折叠,所以要能看出子项属于哪条任务。"""
    from sticky_tasks.task_item import TEXT_MASK

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        parent = store.add("本周")
        child = store.add("写周报", parent_id=parent.id)
        alone = store.add("独立任务")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.on_delete(parent.id)      # 删除父项会连带子项
        app.processEvents()

        w.open_history()
        history = w._history_win
        rows = {
            history.tree.topLevelItem(i).data(0, Qt.UserRole): history.tree.topLevelItem(i)
            for i in range(history.tree.topLevelItemCount())
        }
        assert rows[parent.id].text(1) == "—"
        assert rows[child.id].text(1) == "本周"
        assert rows[child.id].text(0) == "写周报"
        assert alone.id not in rows

        # 隐私模式下上级名称同样要打码
        history.set_text_hidden(True)
        rows = {
            history.tree.topLevelItem(i).data(0, Qt.UserRole): history.tree.topLevelItem(i)
            for i in range(history.tree.topLevelItemCount())
        }
        assert rows[child.id].text(0) == TEXT_MASK
        assert rows[child.id].text(1) == TEXT_MASK
        assert rows[parent.id].text(1) == "—"


def test_drag_persists_when_last_moves_do_not_change_order(app):
    """真实拖动是一小步一小步走的:最后几步往往不再改变顺序,松手仍要落盘。

    曾经的 bug:每次移动都覆盖"顺序变过"标志,最后一步若是空操作就被置回 False,
    松手时整次拖动作废、行又弹回原位。
    """
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        row_a = store.add("A")
        row_b = store.add("B")
        row_c = store.add("C")
        row_d = store.add("D")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        dragged = w._active_items[row_c.id]
        target = w._active_items[row_b.id]
        press_pos = QPoint(4, dragged.label.height() // 2)
        press_global = dragged.label.mapToGlobal(press_pos)
        press = QMouseEvent(
            QEvent.MouseButtonPress,
            QPointF(press_pos),
            QPointF(press_global),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        assert dragged.eventFilter(dragged.label, press) is True
        QTest.qWait(dragged.LONG_PRESS_MS + 30)
        assert dragged._dragging is True

        drop_global = target.mapToGlobal(QPoint(target.width() // 2, target.height() // 4))
        steps = 6
        for index in range(1, steps + 1):
            pos = QPoint(
                press_global.x() + (drop_global.x() - press_global.x()) * index // steps,
                press_global.y() + (drop_global.y() - press_global.y()) * index // steps,
            )
            move = QMouseEvent(
                QEvent.MouseMove,
                QPointF(dragged.label.mapFromGlobal(pos)),
                QPointF(pos),
                Qt.NoButton,
                Qt.LeftButton,
                Qt.NoModifier,
            )
            assert dragged.eventFilter(dragged.label, move) is True
            app.processEvents()

        # 到了目标位置后再晃两下(顺序不再变化),模拟松手前的停顿
        for _ in range(2):
            move = QMouseEvent(
                QEvent.MouseMove,
                QPointF(dragged.label.mapFromGlobal(drop_global)),
                QPointF(drop_global),
                Qt.NoButton,
                Qt.LeftButton,
                Qt.NoModifier,
            )
            dragged.eventFilter(dragged.label, move)
            app.processEvents()

        release = QMouseEvent(
            QEvent.MouseButtonRelease,
            QPointF(dragged.label.mapFromGlobal(drop_global)),
            QPointF(drop_global),
            Qt.LeftButton,
            Qt.NoButton,
            Qt.NoModifier,
        )
        assert dragged.eventFilter(dragged.label, release) is True
        app.processEvents()

        assert [it.task.text for it in w._ordered_task_items()] == ["A", "C", "B", "D"]
        assert [t.text for t in TaskStore(root / "tasks.json").active_tasks()] == [
            "A", "C", "B", "D",
        ]


def test_child_highlight_follows_indent(app):
    """子项的悬停/拖拽底框跟着缩进一块,左边不会多出一截。"""
    from sticky_tasks.task_item import CHILD_INDENT

    with tempfile.TemporaryDirectory() as d:
        store, w, parent, child, other = _tree_window(Path(d))
        parent_rect = w._active_items[parent.id]._highlight_rect()
        child_rect = w._active_items[child.id]._highlight_rect()

        assert parent_rect.left() == 4
        assert child_rect.left() == 4 + CHILD_INDENT
        assert child_rect.right() == parent_rect.right()

def test_row_height_refits_when_chevron_appears(app):
    """任务刚变成父项时,折叠箭头会占掉约 26px 宽度,行高必须重算。

    否则长文本在窄窗口里会少显示一行(最后一行被裁掉)。
    """
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        # 22 个字在 240px 宽度下刚好折成两行,箭头一挤就变三行
        task = store.add(("一二三四五六七八九十" * 3)[:22])
        store.add("别的任务")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.resize(240, 400)
        w.show()
        app.processEvents()

        item = w._active_items[task.id]
        w.on_add_subtask(task.id)      # 变成父项:箭头出现,文字可用宽度变小
        app.processEvents()

        needed = item.label.heightForWidth(item.label.width())
        assert item.label.height() >= needed


def test_completed_stays_inline_with_green_check(app):
    """完成任务留在原位,点绿勾原地撤销。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        first = store.add("第一")
        second = store.add("第二")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        w.on_complete(first.id)
        app.processEvents()

        assert set(w._active_items) == {first.id, second.id}
        item = w._active_items[first.id]
        assert item.task.completed is True
        assert item.dot._completed is True
        # 完成行文字降透明度,和未完成行拉开辨识度
        assert "rgba(" in item.label.styleSheet()
        assert [
            t.id for t in store.ordered_active(include_completed=True)
        ] == [first.id, second.id]

        # 撤销完成 = 回到普通圆圈,文字恢复原色
        w.on_restore(first.id)
        app.processEvents()
        assert store.get(first.id).completed is False
        assert item.label.styleSheet() == ""
        assert [t.id for t in store.ordered_active()] == [first.id, second.id]


def test_completed_dot_muted_until_row_hover(app):
    """完成行:绿色对勾平时半透明,悬停整行时恢复实心。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("任务")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        w.on_complete(task.id)
        app.processEvents()
        item = w._active_items[task.id]
        dot = item.dot

        assert dot._completed_check_color().alpha() == 150   # 平时半透明绿勾

        dot.set_row_hovered(True)
        assert dot._completed_check_color().alpha() == 255   # 悬停恢复鲜亮
        w.close()


def test_completed_inline_dims_theme_text_color(app):
    """完成行按主题文字色降透明度;撤销后恢复主题原色。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("任务")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        item = w._active_items[task.id]
        assert item.label.styleSheet() == ""

        w.on_complete(task.id)
        app.processEvents()
        base = w.theme.text_color
        css = item.label.styleSheet()
        assert f"rgba({base.red()},{base.green()},{base.blue()},120)" in css

        w.on_restore(task.id)
        app.processEvents()
        assert item.label.styleSheet() == ""
        w.close()


def test_attention_dims_text_like_completed(app):
    """关注态文字同样变淡,并像完成行一样在取消后恢复。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("任务")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        item = w._active_items[task.id]
        assert item.label.styleSheet() == ""

        store.set_attention(task.id, True)
        w._sync_tree()
        app.processEvents()
        base = w.theme.text_color
        assert (
            f"rgba({base.red()},{base.green()},{base.blue()},120)"
            in item.label.styleSheet()
        )

        store.set_attention(task.id, False)
        w._sync_tree()
        app.processEvents()
        assert item.label.styleSheet() == ""
        w.close()


def test_drag_handle_reorders_and_persists(app):
    """行首把手按下即可拖动排序,换位有滑动动画,松手落盘。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        path = root / "tasks.json"
        store = TaskStore(path)
        first = store.add("第一")
        second = store.add("第二")
        third = store.add("第三")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        item = w._active_items[first.id]
        handle = item.handle
        target = w._active_items[third.id]
        press_global = handle.mapToGlobal(handle.rect().center())
        target_global = target.mapToGlobal(
            QPoint(target.width() // 2, target.height() + 8)
        )

        handle.mousePressEvent(QMouseEvent(
            QEvent.MouseButtonPress,
            QPointF(handle.rect().center()),
            QPointF(press_global),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        ))
        assert item._dragging is True

        handle.mouseMoveEvent(QMouseEvent(
            QEvent.MouseMove,
            QPointF(handle.mapFromGlobal(target_global)),
            QPointF(target_global),
            Qt.NoButton,
            Qt.LeftButton,
            Qt.NoModifier,
        ))
        app.processEvents()
        assert [row.task.id for row in w._ordered_task_items()] == [
            second.id, third.id, first.id,
        ]
        assert w._reorder_anims  # 换位动画已启动

        handle.mouseReleaseEvent(QMouseEvent(
            QEvent.MouseButtonRelease,
            QPointF(handle.mapFromGlobal(target_global)),
            QPointF(target_global),
            Qt.LeftButton,
            Qt.NoButton,
            Qt.NoModifier,
        ))
        app.processEvents()
        assert item._dragging is False
        assert [t.id for t in TaskStore(path).ordered_active()] == [
            second.id, third.id, first.id,
        ]

        QTest.qWait(220)
        app.processEvents()
        assert w._reorder_anims == {}


def test_drag_without_changing_slot_leaves_layout_untouched(app):
    """鼠标动了但落点仍在原位:不搬移布局、不起动画、也不算改过顺序。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        path = root / "tasks.json"
        store = TaskStore(path)
        first = store.add("第一")
        second = store.add("第二")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        item = w._active_items[first.id]
        handle = item.handle
        pos_before = item.pos()
        spot = handle.mapToGlobal(handle.rect().center())
        handle.mousePressEvent(QMouseEvent(
            QEvent.MouseButtonPress,
            QPointF(handle.rect().center()),
            QPointF(spot),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        ))
        handle.mouseMoveEvent(QMouseEvent(
            QEvent.MouseMove,
            QPointF(handle.mapFromGlobal(spot)),
            QPointF(spot),
            Qt.NoButton,
            Qt.LeftButton,
            Qt.NoModifier,
        ))
        app.processEvents()

        assert [row.task.id for row in w._ordered_task_items()] == [first.id, second.id]
        assert w._reorder_anims == {}
        assert w._task_drag_order_changed is False
        assert item.pos() == pos_before

        handle.mouseReleaseEvent(QMouseEvent(
            QEvent.MouseButtonRelease,
            QPointF(handle.mapFromGlobal(spot)),
            QPointF(spot),
            Qt.LeftButton,
            Qt.NoButton,
            Qt.NoModifier,
        ))
        app.processEvents()
        assert [t.id for t in TaskStore(path).ordered_active()] == [first.id, second.id]
        w.close()


def test_drag_handle_reorders_completed_items_inline(app):
    """内联完成模式下,已完成项也能通过把手排序并持久化。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        path = root / "tasks.json"
        store = TaskStore(path)
        first = store.add("第一")
        second = store.add("第二")
        settings_path = root / "settings.json"
        AppSettings().save(settings_path)
        w = MainWindow(store, settings_path=settings_path)
        w.show()
        app.processEvents()

        w.on_complete(second.id)
        app.processEvents()

        item = w._active_items[first.id]
        handle = item.handle
        target = w._active_items[second.id]
        target_global = target.mapToGlobal(
            QPoint(target.width() // 2, target.height() + 8)
        )
        handle.mousePressEvent(QMouseEvent(
            QEvent.MouseButtonPress,
            QPointF(handle.rect().center()),
            QPointF(handle.mapToGlobal(handle.rect().center())),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        ))
        handle.mouseMoveEvent(QMouseEvent(
            QEvent.MouseMove,
            QPointF(handle.mapFromGlobal(target_global)),
            QPointF(target_global),
            Qt.NoButton,
            Qt.LeftButton,
            Qt.NoModifier,
        ))
        handle.mouseReleaseEvent(QMouseEvent(
            QEvent.MouseButtonRelease,
            QPointF(handle.mapFromGlobal(target_global)),
            QPointF(target_global),
            Qt.LeftButton,
            Qt.NoButton,
            Qt.NoModifier,
        ))
        app.processEvents()

        assert [
            t.id for t in TaskStore(path).ordered_active(include_completed=True)
        ] == [second.id, first.id]


def test_settings_gear_stays_bottom_right(app):
    """设置齿轮固定贴窗口右下角:完成任务后也不移动。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("买牛奶")
        w = MainWindow(store)
        w.show()
        app.processEvents()

        def gear_margins():
            br = w.settings_btn.mapTo(
                w, QPoint(w.settings_btn.width(), w.settings_btn.height())
            )
            return w.width() - br.x(), w.height() - br.y()

        assert w.settings_btn.isVisible()
        right, bottom = gear_margins()
        assert right <= 20 and bottom <= 20

        w.on_complete(list(w._active_items.keys())[0])
        app.processEvents()
        assert w.settings_btn.isVisible()
        right, bottom = gear_margins()
        assert right <= 20 and bottom <= 20
        w.close()


def test_clock_toggle_shows_datetime(app):
    """底部栏时钟开关:点击后显示日期时间,标题栏不受影响;再点恢复。"""
    from datetime import datetime

    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store)
        w.show()
        app.processEvents()

        assert w.header.title_label.isVisible()
        assert not w.clock_label.isVisible()

        QTest.mouseClick(w.clock_btn, Qt.LeftButton)
        app.processEvents()
        assert w.settings.show_clock
        assert w.clock_label.isVisible()
        # 标题栏和时钟互不影响:标题始终保持可见
        assert w.header.title_label.isVisible()
        assert datetime.now().strftime("%H:%M") in w.clock_label.text()

        QTest.mouseClick(w.clock_btn, Qt.LeftButton)
        app.processEvents()
        assert not w.settings.show_clock
        assert w.header.title_label.isVisible()
        assert not w.clock_label.isVisible()
        w.close()


def _pin_date(monkeypatch, day):
    """把 main_window 里的 datetime.now() 钉在指定日期 10:30,免用例随当天星期漂移。"""
    import sticky_tasks.main_window as mw_module
    from datetime import datetime as real_datetime

    class _FrozenDatetime:
        @classmethod
        def now(cls):
            return real_datetime(day.year, day.month, day.day, 10, 30)

    monkeypatch.setattr(mw_module, "datetime", _FrozenDatetime)


def test_clock_date_fills_immediately_at_startup(app, tmp_path):
    """启动首帧就按窗口宽度显示日期,不等第一次秒表刷新。"""
    from sticky_tasks import main_window as mw_module

    settings_path = tmp_path / "settings.json"
    s = AppSettings(show_clock=True)
    s.window_width, s.window_height = 420, 460
    s.save(settings_path)
    assert mw_module.SETTINGS_FILE == settings_path

    w = MainWindow(TaskStore(tmp_path / "tasks.json"))
    w.show()
    app.processEvents()

    assert w.clock_label.isVisible()
    assert w.clock_label.text() != w._clock_variants()[-1]  # 不是只剩 HH:MM
    fm = w.clock_label.fontMetrics()
    assert w.clock_label.width() <= fm.horizontalAdvance(w.clock_label.text()) + 4
    w.close()


def test_friday_face_sits_after_clock_icon_and_follows_time(app, monkeypatch):
    """周五笑脸:时钟没开时紧贴时钟图标,打开后跟到时间文字后面。"""
    from datetime import date

    _pin_date(monkeypatch, date(2026, 12, 4))  # 周五
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        w = MainWindow(TaskStore(root / "tasks.json"),
                       settings_path=root / "settings.json")
        w.show()
        app.processEvents()
        w._update_clock()
        app.processEvents()

        assert w.friday_face.isVisible()
        btn_right = w.clock_btn.mapTo(w, QPoint(w.clock_btn.width(), 0)).x()
        face_left = w.friday_face.mapTo(w, QPoint(0, 0)).x()
        assert 0 <= face_left - btn_right <= 6

        QTest.mouseClick(w.clock_btn, Qt.LeftButton)
        app.processEvents()
        assert w.clock_label.isVisible()
        label_right = w.clock_label.mapTo(w, QPoint(w.clock_label.width(), 0)).x()
        face_left = w.friday_face.mapTo(w, QPoint(0, 0)).x()
        assert face_left >= label_right
        assert face_left - label_right <= 4
        # 标签宽度贴着文字,不把笑脸推开
        fm = w.clock_label.fontMetrics()
        assert w.clock_label.width() <= fm.horizontalAdvance(w.clock_label.text()) + 4
        w.close()


def test_hover_clock_shows_daily_quote_bubble(app, monkeypatch, tmp_path):
    """悬停时间显示当日格言气泡,离开收起;时钟不再弹系统 tooltip。"""
    from datetime import date
    from sticky_tasks.i18n import get_language
    from sticky_tasks.quotes import pick_quote

    _pin_date(monkeypatch, date(2026, 12, 9))
    settings_path = tmp_path / "settings.json"
    AppSettings(show_clock=True).save(settings_path)
    w = MainWindow(TaskStore(tmp_path / "tasks.json"), settings_path=settings_path)
    w.show()
    app.processEvents()

    assert w.clock_label.toolTip() == ""
    assert not w.quote_bubble.isVisible()

    QApplication.sendEvent(w.clock_label, QEvent(QEvent.Enter))
    app.processEvents()
    text, author = pick_quote(date(2026, 12, 9), get_language())
    assert w.quote_bubble.isVisible()
    assert text in w.quote_bubble.text()
    assert author in w.quote_bubble.text()
    # 尺寸按内容量出,不能被压成一小块(空文档量测回归)
    assert w.quote_bubble.width() > 100
    assert w.quote_bubble.height() > 20
    # 样式与时间一致:同字号,左侧与时钟图标视觉左缘对齐
    assert w.quote_bubble.font().pixelSize() == w.clock_label.font().pixelSize()
    icon_left = w.clock_btn.mapTo(w.container, QPoint(0, 0)).x()
    assert w.quote_bubble.x() == max(4, icon_left + 6)
    # 气泡浮在时钟上方,且横向不出容器
    clock_top = w.clock_label.mapTo(w.container, QPoint(0, 0)).y()
    assert w.quote_bubble.geometry().bottom() < clock_top
    assert w.quote_bubble.x() >= 0
    assert w.quote_bubble.geometry().right() <= w.container.width()

    QApplication.sendEvent(w.clock_label, QEvent(QEvent.Leave))
    app.processEvents()
    assert not w.quote_bubble.isVisible()

    # 窄窗口:气泡按容器宽度收敛,不越界被裁
    w.resize(230, 420)
    app.processEvents()
    QApplication.sendEvent(w.clock_label, QEvent(QEvent.Enter))
    app.processEvents()
    assert w.quote_bubble.isVisible()
    assert w.quote_bubble.x() >= 0
    assert w.quote_bubble.geometry().right() <= w.container.width()
    assert w.quote_bubble.geometry().bottom() <= w.container.height()
    QApplication.sendEvent(w.clock_label, QEvent(QEvent.Leave))
    w.close()


def test_quote_bubble_wraps_at_window_width(app):
    """长格言按可用宽度换行,不再固定卡在 240px;出处行保持单独成行。"""
    from sticky_tasks.main_window import QuoteBubble

    bubble = QuoteBubble()
    body = "这是一条很长的格言内容" * 12 + "\n—— 某人"
    bubble.set_quote(body, 600)
    assert bubble.width() >= 500
    assert bubble.width() <= 602
    assert bubble.height() > 20


def test_quote_bubble_hidden_while_clock_off(app, monkeypatch, tmp_path):
    """时钟关着时不弹格言;打开后悬停出现,再关掉立即收起。"""
    from datetime import date

    _pin_date(monkeypatch, date(2026, 12, 9))
    settings_path = tmp_path / "settings.json"
    AppSettings(show_clock=False).save(settings_path)
    w = MainWindow(TaskStore(tmp_path / "tasks.json"), settings_path=settings_path)
    w.show()
    app.processEvents()

    QApplication.sendEvent(w.clock_label, QEvent(QEvent.Enter))
    app.processEvents()
    assert not w.quote_bubble.isVisible()

    QTest.mouseClick(w.clock_btn, Qt.LeftButton)
    app.processEvents()
    QApplication.sendEvent(w.clock_label, QEvent(QEvent.Enter))
    app.processEvents()
    assert w.quote_bubble.isVisible()

    QTest.mouseClick(w.clock_btn, Qt.LeftButton)
    app.processEvents()
    assert not w.quote_bubble.isVisible()
    w.close()


def test_friday_face_only_on_friday(app, monkeypatch):
    """非周五不显示;日期翻到周五后,下一次时钟刷新自动出现。"""
    from datetime import date

    _pin_date(monkeypatch, date(2026, 12, 5))  # 周六
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        w = MainWindow(TaskStore(root / "tasks.json"),
                       settings_path=root / "settings.json")
        w.show()
        app.processEvents()
        w._update_clock()
        app.processEvents()
        assert not w.friday_face.isVisible()

        _pin_date(monkeypatch, date(2026, 12, 11))  # 下周五
        w._update_clock()
        app.processEvents()
        assert w.friday_face.isVisible()
        w.close()


def test_friday_face_stays_when_locked(app, monkeypatch):
    """锁定只隐藏操作按钮,周五笑脸彩蛋和时钟都保留。"""
    from datetime import date

    _pin_date(monkeypatch, date(2026, 12, 4))  # 周五
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        w = MainWindow(TaskStore(root / "tasks.json"),
                       settings_path=root / "settings.json")
        w.show()
        app.processEvents()
        w._update_clock()
        app.processEvents()

        assert w.friday_face.isVisible()
        w.set_locked(True)
        app.processEvents()
        assert w.friday_face.isVisible()
        assert w.clock_btn.isVisible()

        w.set_locked(False)
        app.processEvents()
        assert w.friday_face.isVisible()
        w.close()


def test_markdown_buttons_sit_left_of_settings(app):
    """右下角依次是 加载、导出、设置;齿轮仍在最右并贴住右下角。"""
    with tempfile.TemporaryDirectory() as d:
        w = MainWindow(TaskStore(Path(d) / "tasks.json"))
        w.show()
        app.processEvents()

        assert w.export_btn.isVisible() and w.import_btn.isVisible()
        xs = [
            btn.mapTo(w, QPoint(btn.width(), btn.height())).x()
            for btn in (w.import_btn, w.export_btn, w.settings_btn)
        ]
        assert xs == sorted(xs)
        right = w.width() - xs[-1]
        assert right <= 20
        w.close()


def test_markdown_export_then_import_replaces_tasks(app, tmp_path, monkeypatch):
    """导出按钮写出带日期的 md;加载按钮选文件后整体替换任务并重建界面。"""
    from datetime import datetime

    from sticky_tasks import main_window as mw

    store = TaskStore(tmp_path / "tasks.json")
    store.add("甲")
    w = MainWindow(store)
    w.show()
    app.processEvents()

    target = tmp_path / "out.md"
    monkeypatch.setattr(
        mw.QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""),
    )
    QTest.mouseClick(w.export_btn, Qt.LeftButton)
    text = target.read_text(encoding="utf-8")
    assert "- [ ] 甲" in text
    assert datetime.now().strftime("%Y-%m-%d") in text

    target.write_text("- [ ] 乙\n  - [ ] 丙\n- [x] 丁\n", encoding="utf-8")
    monkeypatch.setattr(
        mw.QFileDialog, "getOpenFileName", lambda *a, **k: (str(target), ""),
    )
    monkeypatch.setattr(w, "_choose_import_mode", lambda: "overwrite")
    QTest.mouseClick(w.import_btn, Qt.LeftButton)
    app.processEvents()

    tasks = store.ordered_active(include_completed=True)
    assert [t.text for t in tasks] == ["乙", "丙", "丁"]
    assert store.get(tasks[1].id).parent_id == tasks[0].id
    assert tasks[2].completed
    w.close()


def test_markdown_import_can_append_to_new_pages(
    app, tmp_path, monkeypatch,
):
    """选"导入到新页面"时保留现有任务与历史,按文件页结构追加。"""
    from sticky_tasks import main_window as mw

    store = TaskStore(tmp_path / "tasks.json")
    keep = store.add("原有")
    gone = store.add("历史")
    store.delete(gone.id)
    old_page = store.current_page_id
    w = MainWindow(store)
    w.show()
    app.processEvents()

    target = tmp_path / "in.md"
    target.write_text(
        "## 第 1 页\n- [ ] 新甲\n\n## 第 2 页\n- [ ] 新乙\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        mw.QFileDialog, "getOpenFileName", lambda *a, **k: (str(target), ""),
    )
    monkeypatch.setattr(w, "_choose_import_mode", lambda: "new")
    QTest.mouseClick(w.import_btn, Qt.LeftButton)
    app.processEvents()

    assert store.get(keep.id) is not None
    assert store.get(gone.id).deleted is True
    assert len(store.pages) == 3
    assert store.pages[0] == old_page
    assert store.current_page_id == store.pages[1]
    assert store.current_page_id != old_page
    assert [
        t.text for t in store.ordered_active(
            include_completed=True, page_id=store.current_page_id)
    ] == ["新甲"]
    w.close()


# ---- 多页翻页 ----
def test_pager_sits_between_clock_and_import(app):
    """翻页组(‹ 1/1 › ＋)排在时钟和导入导出之间;单页时箭头禁用。"""
    with tempfile.TemporaryDirectory() as d:
        w = MainWindow(TaskStore(Path(d) / "tasks.json"))
        w.show()
        app.processEvents()

        xs = [
            widget.mapTo(w, QPoint(widget.width(), widget.height())).x()
            for widget in (
                w.clock_btn, w.prev_page_btn, w.page_label, w.next_page_btn,
                w.add_page_btn, w.import_btn, w.export_btn, w.settings_btn,
            )
        ]
        assert xs == sorted(xs)
        assert w.page_label.text() == "1/1"
        assert not w.prev_page_btn.isEnabled()
        assert not w.next_page_btn.isEnabled()
        assert w.add_page_btn.isVisible()
        w.close()


def test_pager_footprint_budget_and_clock_fit(app, monkeypatch, tmp_path):
    """翻页组占用宽度有预算;窗口给足时时钟完整显示,底部栏不叠压。"""
    from sticky_tasks import main_window as mw_module
    from sticky_tasks.app_settings import AppSettings

    settings_path = tmp_path / "settings.json"
    AppSettings(show_clock=True).save(settings_path)
    monkeypatch.setattr(mw_module, "SETTINGS_FILE", settings_path)

    w = MainWindow(TaskStore(tmp_path / "tasks.json"))
    w.resize(420, 460)
    w.show()
    app.processEvents()

    # 预算含 28px 状态表情(时钟文字随之让出空间)
    assert w.corner_bar.minimumSizeHint().width() <= 292
    assert w.clock_label.width() >= w.clock_label.fontMetrics().horizontalAdvance("00:00")
    xs = [
        widget.mapTo(w.corner_bar, QPoint(0, 0)).x()
        for widget in (
            w.clock_btn, w.clock_area, w.prev_page_btn, w.page_label,
            w.next_page_btn, w.add_page_btn, w.import_btn, w.export_btn,
            w.settings_btn,
        )
    ]
    assert xs == sorted(xs)
    w.close()


def test_qe_keys_page_when_not_editing(app):
    """窗口有键盘焦点且不在编辑任务时,Q/E 翻上一页/下一页。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("第一页任务")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        store.add_page()
        store.add("第二页任务")
        w._reload_task_views()
        app.processEvents()
        assert w.page_label.text() == "2/2"

        QTest.keyClick(w, Qt.Key_Q)
        app.processEvents()
        assert w.page_label.text() == "1/2"
        QTest.keyClick(w, Qt.Key_Q)   # 已在第一页,不越界
        app.processEvents()
        assert w.page_label.text() == "1/2"

        QTest.keyClick(w, Qt.Key_E)
        app.processEvents()
        assert w.page_label.text() == "2/2"

        # 编辑任务文本时 Q/E 只是普通输入,不翻页
        QTest.keyClick(w, Qt.Key_Q)
        app.processEvents()
        item = list(w._active_items.values())[0]
        item.start_edit()
        app.processEvents()
        QTest.keyClicks(item.edit, "qe")
        app.processEvents()
        assert w.page_label.text() == "1/2"
        assert "qe" in item.edit.toPlainText()
        w.close()


def test_add_page_switches_and_completed_rows_follow_page(app):
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("第一页任务")
        w = MainWindow(store)
        w.show()
        app.processEvents()

        QTest.mouseClick(w.add_page_btn, Qt.LeftButton)
        app.processEvents()
        assert len(store.pages) == 2
        assert w.page_label.text() == "2/2"
        assert w._active_items == {}
        assert w.prev_page_btn.isEnabled() and not w.next_page_btn.isEnabled()

        second = store.add("第二页任务")
        w._reload_task_views()
        app.processEvents()
        assert [i.task.text for i in w._active_items.values()] == ["第二页任务"]

        w.on_complete(second.id)
        app.processEvents()
        # 完成项留在本页列表里,带绿勾
        assert w._active_items[second.id].task.completed is True

        # 回到第一页:每页只显示自己的任务
        QTest.mouseClick(w.prev_page_btn, Qt.LeftButton)
        app.processEvents()
        assert w.page_label.text() == "1/2"
        assert [i.task.text for i in w._active_items.values()] == ["第一页任务"]
        w.close()


def test_delete_page_asks_and_moves_tasks_to_history(app, monkeypatch):
    from sticky_tasks import main_window as mw

    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("第一页任务")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        QTest.mouseClick(w.add_page_btn, Qt.LeftButton)
        app.processEvents()
        task = store.add("第二页任务")
        w._reload_task_views()
        app.processEvents()

        monkeypatch.setattr(
            mw.QMessageBox, "question", lambda *a, **k: mw.QMessageBox.No,
        )
        w.delete_current_page()
        assert len(store.pages) == 2

        monkeypatch.setattr(
            mw.QMessageBox, "question", lambda *a, **k: mw.QMessageBox.Yes,
        )
        w.delete_current_page()
        app.processEvents()
        assert len(store.pages) == 1
        assert w.page_label.text() == "1/1"
        assert store.get(task.id).deleted
        assert [i.task.text for i in w._active_items.values()] == ["第一页任务"]
        w.close()


def test_page_switch_fades_in_new_content(app):
    """翻页不是瞬间硬切:新内容从透明淡入,动画结束后特效卸掉。"""
    from PySide6.QtWidgets import QGraphicsOpacityEffect

    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("第一页任务")
        store.add_page()
        store.add("第二页任务")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        w.switch_page(-1)                      # 回到第 1 页
        QTest.qWait(400)
        assert w.list_widget.graphicsEffect() is None

        QTest.mouseClick(w.next_page_btn, Qt.LeftButton)
        effect = w.list_widget.graphicsEffect()
        assert isinstance(effect, QGraphicsOpacityEffect)
        assert effect.opacity() < 1.0
        assert w.page_label.text() == "2/2"
        assert [i.task.text for i in w._active_items.values()] == ["第二页任务"]

        QTest.qWait(400)
        assert w.list_widget.graphicsEffect() is None
        assert w._page_fade_group is None
        w.close()


def test_rapid_page_clicks_keep_single_fade_and_final_page(app):
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("第一页任务")
        store.add_page()
        store.add("第二页任务")
        store.add_page()
        store.set_current_page(store.pages[0])
        w = MainWindow(store)
        w.show()
        app.processEvents()
        assert w.page_label.text() == "1/3"

        QTest.mouseClick(w.next_page_btn, Qt.LeftButton)
        QTest.mouseClick(w.next_page_btn, Qt.LeftButton)
        app.processEvents()
        assert w.page_label.text() == "3/3"
        QTest.qWait(400)
        assert w.list_widget.graphicsEffect() is None
        assert w._page_fade_group is None
        w.close()


def test_switch_page_drops_empty_page_with_title(app):
    """翻页离开空页时自动删掉;页标题一并丢弃,至少保留一页。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("第一页任务")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        QTest.mouseClick(w.add_page_btn, Qt.LeftButton)
        app.processEvents()
        assert w.page_label.text() == "2/2"

        QTest.mouseClick(w.prev_page_btn, Qt.LeftButton)
        app.processEvents()
        assert len(store.pages) == 1
        assert w.page_label.text() == "1/1"
        assert [i.task.text for i in w._active_items.values()] == ["第一页任务"]
        w.close()


def test_switch_page_keeps_page_with_completed_task(app):
    """页里只剩已完成任务也算有内容,翻页不删页。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("第一页任务")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        QTest.mouseClick(w.add_page_btn, Qt.LeftButton)
        app.processEvents()
        task = store.add("第二页任务")
        w._reload_task_views()
        w.on_complete(task.id)
        app.processEvents()

        w.switch_page(-1)
        app.processEvents()
        assert len(store.pages) == 2
        assert w.page_label.text() == "1/2"
        w.close()


def test_locked_page_switch_keeps_empty_page(app):
    """锁定态翻页只切页,不自动删空页。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        store.add("第一页任务")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        QTest.mouseClick(w.add_page_btn, Qt.LeftButton)
        app.processEvents()
        w.set_locked(True)
        app.processEvents()

        QTest.mouseClick(w.prev_page_btn, Qt.LeftButton)
        app.processEvents()
        assert len(store.pages) == 2
        assert w.page_label.text() == "1/2"
        w.close()


def test_lock_hides_add_page_but_keeps_pager_usable(app):
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        QTest.mouseClick(w.add_page_btn, Qt.LeftButton)
        app.processEvents()
        store.add("第二页任务")      # 留住这一页,翻走时不被自动清理
        w.switch_page(-1)

        w.set_locked(True)
        app.processEvents()
        assert not w.add_page_btn.isVisible()
        assert w.prev_page_btn.isVisible()
        assert w.next_page_btn.isVisible()
        assert w.page_label.isVisible()

        QTest.mouseClick(w.next_page_btn, Qt.LeftButton)
        app.processEvents()
        assert w.page_label.text() == "2/2"
        w.close()


# ---- 圆点三态轮换 ----
def test_dot_cycles_circle_check_attention(app, tmp_path):
    """圆圈 → 对号 → 关注(小旗) → 圆圈;关注态留在列表,不算完成。"""
    settings = AppSettings()
    settings.save(tmp_path / "settings.json")
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("甲")
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    dot = w._active_items[task.id].dot

    QTest.mouseClick(dot, Qt.LeftButton)
    app.processEvents()
    assert store.get(task.id).completed is True
    assert dot._completed is True

    QTest.mouseClick(dot, Qt.LeftButton)
    app.processEvents()
    current = store.get(task.id)
    assert current.completed is False
    assert current.attention is True
    assert task.id in w._active_items      # 关注态留在主列表
    assert dot._attention is True

    QTest.mouseClick(dot, Qt.LeftButton)
    app.processEvents()
    current = store.get(task.id)
    assert current.attention is False
    assert current.completed is False
    assert dot._attention is False
    w.close()


def test_attention_dot_is_ringless_flag_like_link_dot(app):
    """关注态与链接行共用"只有小旗、不套圆圈"的画法。"""
    from PySide6.QtGui import QImage
    from sticky_tasks.task_item import DotButton

    def render(dot):
        img = QImage(dot.size(), QImage.Format_ARGB32)
        img.fill(0)
        dot.render(img, QPoint(0, 0))
        return img

    attention = DotButton()
    attention.set_attention(True)
    openable = DotButton()
    openable.set_openable(True)

    assert render(attention) == render(openable)


# ---- 本机路径的打开符号 ----

def _path_window(root, text, monkeypatch):
    from sticky_tasks import task_item as ti

    opened = []

    class FakeDesktop:
        @staticmethod
        def openUrl(url):
            opened.append(url)

    monkeypatch.setattr(ti, "QDesktopServices", FakeDesktop)
    store = TaskStore(root / "tasks.json")
    task = store.add(text)
    w = MainWindow(store, settings_path=root / "settings.json")
    w.show()
    QApplication.processEvents()
    return store, w, task, opened


def test_local_path_target_accepts_only_existing_absolute_paths(tmp_path):
    from sticky_tasks.task_item import local_path_target

    target = tmp_path / "note.txt"
    target.write_text("hi", encoding="utf-8")
    assert local_path_target(str(target)) == str(target)
    assert local_path_target(f"  {tmp_path}  ") == str(tmp_path)
    assert local_path_target(str(tmp_path / "missing.txt")) is None
    assert local_path_target("note.txt") is None
    assert local_path_target("https://example.com/a") is None
    assert local_path_target("C:\\不存在\\的文件.txt") is None
    assert local_path_target(f"{target}\n{target}") is None
    assert local_path_target("") is None


def test_short_path_text_starts_at_row_left_and_icon_hugs(app, monkeypatch, tmp_path):
    """短路径行:文字从行首开始,链接紧跟文字,余量全部留在行尾。

    回归点:曾用 maxWidth 收窄文字,横向布局把省下的空白分摊给标签/图标,
    短路径的文字被整体右推、链接飘到行尾。
    """
    from sticky_tasks import task_item as ti
    from sticky_tasks.task_item import OPEN_GAP

    monkeypatch.setattr(ti, "local_path_target", lambda text: text or None)
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("C:\\x")
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.resize(380, 460)
    w.show()
    for _ in range(3):
        app.processEvents()

    item = w._active_items[task.id]
    assert item.open_btn.isVisible()
    assert item.label.geometry().x() == 0
    assert item.open_btn.geometry().left() == item.label.width() + OPEN_GAP
    natural = item.label.fontMetrics().horizontalAdvance(item.task.text) + 4
    assert item.label.width() <= natural
    w.close()


def test_path_task_gets_open_button_and_click_opens(app, monkeypatch, tmp_path):
    target = tmp_path / "report.md"
    target.write_text("# hi", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    item = w._active_items[task.id]
    assert item._open_path == str(target)
    assert item.open_btn.isVisible()
    # 可打开的行圆点默认换成小旗子
    assert item.dot._openable is True
    # 图标贴着路径:和文字右缘只隔布局间距
    gap = item.open_btn.geometry().left() - (
        item.label.geometry().left() + item.label.geometry().width())
    assert 0 <= gap <= 10
    # 可打开的行有链接观感:下划线 + 强调色
    assert item.label.font().underline()
    assert "rgba(" in item.label.styleSheet()

    QTest.mouseClick(item.open_btn, Qt.LeftButton)
    assert [Path(u.toLocalFile()) for u in opened] == [target]
    w.close()


def test_open_target_accepts_paths_and_web_urls(tmp_path):
    """本机路径与 http(s) 网址都算可打开;其它写法仍不认。"""
    from sticky_tasks.task_item import open_target, web_url_target

    target = tmp_path / "note.txt"
    target.write_text("hi", encoding="utf-8")
    assert open_target(str(target)) == (str(target), False)
    assert open_target("http://example.com") == ("http://example.com", True)
    assert open_target("HTTPS://Example.com/a") == (
        "HTTPS://Example.com/a", True)

    assert web_url_target("www.example.com") is None
    assert web_url_target("example.com") is None
    assert web_url_target("ftp://example.com") is None
    assert web_url_target("https://") is None
    assert web_url_target("https://a\nhttps://b") is None
    assert web_url_target("") is None
    assert open_target("买牛奶") is None


def test_web_url_task_gets_open_button_and_opens_in_browser(
    app, monkeypatch, tmp_path,
):
    """网址行和文件行一样可打开,但没有"打开所在文件夹"。"""
    url = "https://example.com/docs?q=1"
    store, w, task, opened = _path_window(tmp_path, url, monkeypatch)
    item = w._active_items[task.id]
    assert item._open_path == url
    assert item._open_is_url is True
    assert item.open_btn.isVisible()
    assert not item.folder_btn.isVisible()
    assert item.dot._openable is True
    assert item.star.isVisible() is False
    assert item.label.font().underline()

    QTest.mouseClick(item.open_btn, Qt.LeftButton)
    assert [u.toString() for u in opened] == [url]
    assert opened[0].isLocalFile() is False
    w.close()


def test_plain_text_task_has_no_open_button(app, monkeypatch, tmp_path):
    store, w, task, opened = _path_window(tmp_path, "买牛奶", monkeypatch)
    item = w._active_items[task.id]
    assert item._open_path is None
    assert not item.open_btn.isVisible()
    assert item.dot._openable is False
    assert not item.label.font().underline()
    # 普通行保持任意字符换行,也不带链接悬停提示
    assert item.label.wordWrap() is True
    assert item.label.toolTip() == ""
    w.close()


def test_long_path_stays_single_line_with_middle_ellipsis(app, monkeypatch, tmp_path):
    """链接行不换行:超宽时中间省略,保留文件名,完整路径进悬停提示。"""
    target = tmp_path / ("a-very-long-folder-name-" * 3) / "最终报告.md"
    target.parent.mkdir(parents=True)
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    w.resize(300, 460)
    for _ in range(3):
        app.processEvents()

    item = w._active_items[task.id]
    label = item.label
    assert label.wordWrap() is False
    shown = label.text()
    assert "\n" not in shown
    assert "…" in shown                      # 中部省略号
    assert shown.startswith("C:")            # 开头保留盘符
    assert shown.endswith(".md")             # 尾巴保留文件名(离屏字体宽,可能只留住后缀)
    assert item.task.text == str(target)     # store 里始终是完整原文
    assert label.fontMetrics().horizontalAdvance(shown) <= item.width()
    # 单行高度:长路径不会让行变成两行
    assert label.height() <= label.fontMetrics().lineSpacing() + 8
    assert label.toolTip() == ""             # 链接行不弹悬停提示
    w.close()


def test_ctrl_click_on_path_text_opens_directly(app, monkeypatch, tmp_path):
    """链接行:按住 Ctrl 点文字直接打开;普通单击不触发打开。"""
    target = tmp_path / "ctrl.md"
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    item = w._active_items[task.id]

    QTest.mouseClick(item.label, Qt.LeftButton, Qt.ControlModifier)
    assert [Path(u.toLocalFile()) for u in opened] == [target]

    QTest.mouseClick(item.label, Qt.LeftButton)
    app.processEvents()
    assert len(opened) == 1
    w.close()


def test_link_keyword_chip_precedes_path_and_hides_in_privacy(
    app, monkeypatch, tmp_path,
):
    """关键词标签排在路径前,链接图标仍贴文字;隐私模式一并隐藏。"""
    target = tmp_path / "report.md"
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    store.set_link_keyword(task.id, "季度报告")
    item = w._active_items[task.id]
    item.refresh_link_keyword()
    QTest.qWait(20)

    assert item.keyword.isVisible()
    assert item.keyword.text() == "季度报告"
    assert item.keyword.geometry().x() < item.label.geometry().x()
    gap = item.open_btn.geometry().left() - (
        item.label.geometry().left() + item.label.geometry().width())
    assert 0 <= gap <= 10

    w.set_text_hidden(True)
    QTest.qWait(20)
    assert not item.keyword.isVisible()

    w.set_text_hidden(False)
    QTest.qWait(20)
    assert item.keyword.isVisible()
    w.close()


def test_keyword_inline_edit_updates_link_row(app, monkeypatch, tmp_path):
    """设置关键词改成就地输入:回车提交写入 store,Esc 取消不改数据。"""
    target = tmp_path / "k.md"
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    item = w._active_items[task.id]

    item.start_keyword_edit()
    QTest.qWait(20)
    edit = item.keyword_edit
    assert edit is not None and edit.isVisible()
    assert not item.keyword.isVisible()
    edit.setText("资料")
    QTest.keyClick(edit, Qt.Key_Return)
    QTest.qWait(20)
    assert store.get(task.id).link_keyword == "资料"
    assert not edit.isVisible()
    assert item.keyword.isVisible()
    assert item.keyword.text() == "资料"

    item.start_keyword_edit()
    edit.setText("别的")
    QTest.keyClick(edit, Qt.Key_Escape)
    QTest.qWait(20)
    assert store.get(task.id).link_keyword == "资料"
    assert not edit.isVisible()
    assert item.keyword.text() == "资料"
    w.close()


def test_ctrl_hover_switches_path_text_cursor(app, monkeypatch, tmp_path):
    """链接行文字:按住 Ctrl 悬停切手形指针,松开或移出恢复 I 形。"""
    target = tmp_path / "hover.md"
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    label = w._active_items[task.id].label
    assert label.cursor().shape() == Qt.IBeamCursor

    def hover(mods):
        event = QMouseEvent(
            QEvent.MouseMove, QPointF(5, 5), QPointF(5, 5),
            Qt.NoButton, Qt.NoButton, mods,
        )
        QApplication.sendEvent(label, event)

    hover(Qt.ControlModifier)
    assert label.cursor().shape() == Qt.PointingHandCursor
    hover(Qt.NoModifier)
    assert label.cursor().shape() == Qt.IBeamCursor

    hover(Qt.ControlModifier)
    QApplication.sendEvent(label, QEvent(QEvent.Leave))
    assert label.cursor().shape() == Qt.IBeamCursor
    w.close()


def test_ctrl_press_while_hovering_switches_cursor_without_move(
    app, monkeypatch, tmp_path,
):
    """鼠标不动时按下/松开 Ctrl,光标也应立即切换(应用级按键监听)。"""
    from PySide6.QtGui import QKeyEvent

    target = tmp_path / "key.md"
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    label = w._active_items[task.id].label
    QApplication.sendEvent(
        label, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)),
    )
    assert label.cursor().shape() == Qt.IBeamCursor

    QApplication.sendEvent(
        label, QKeyEvent(QEvent.KeyPress, Qt.Key_Control, Qt.ControlModifier),
    )
    assert label.cursor().shape() == Qt.PointingHandCursor

    QApplication.sendEvent(
        label, QKeyEvent(QEvent.KeyRelease, Qt.Key_Control, Qt.NoModifier),
    )
    assert label.cursor().shape() == Qt.IBeamCursor

    QApplication.sendEvent(label, QEvent(QEvent.Leave))
    w.close()


def test_click_on_keyword_chip_opens_link(app, monkeypatch, tmp_path):
    """关键词标签是打开入口:普通单击直接打开,光标常显手形。"""
    target = tmp_path / "chip.md"
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    store.set_link_keyword(task.id, "资料")
    item = w._active_items[task.id]
    item.refresh_link_keyword()
    QTest.qWait(20)
    assert item.keyword.isVisible()
    assert item.keyword.cursor().shape() == Qt.PointingHandCursor

    QTest.mouseClick(item.keyword, Qt.LeftButton)
    assert [Path(u.toLocalFile()) for u in opened] == [target]
    w.close()


def test_privacy_mode_hides_open_button(app, monkeypatch, tmp_path):
    target = tmp_path / "secret.txt"
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    item = w._active_items[task.id]
    assert item.open_btn.isVisible()

    w.set_text_hidden(True)
    app.processEvents()
    assert item._open_path is None
    assert item.dot._openable is True   # 全局隐私不改圆点画法,仍是小旗
    assert not item.open_btn.isVisible()
    assert item.star.isVisible() is False   # 链接行隐私态也不显示星标
    assert not item.label.font().underline()

    w.set_text_hidden(False)
    app.processEvents()
    assert item.open_btn.isVisible()
    w.close()


def test_per_task_private_hides_row_and_persists(app, monkeypatch, tmp_path):
    """单条隐私:遮罩展示、圆点仍是小旗、持久化到 JSON,与全局隐私互不影响。"""
    from sticky_tasks.task_store import TaskStore

    target = tmp_path / "own.md"
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    item = w._active_items[task.id]
    assert item.label.text() != "•••"

    item._toggle_private()
    QTest.qWait(20)
    assert store.get(task.id).private is True
    assert item.label.text() == "•••"
    assert item._open_path is None
    assert item.dot._openable is True
    assert not item.open_btn.isVisible()
    assert item.star.isVisible() is False

    # 全局隐私开关不影响单条状态
    w.set_text_hidden(True)
    app.processEvents()
    w.set_text_hidden(False)
    app.processEvents()
    assert store.get(task.id).private is True
    assert item.label.text() == "•••"

    # 重启后仍隐藏(JSON 持久化)
    assert TaskStore(tmp_path / "tasks.json").get(task.id).private is True

    item._toggle_private()
    app.processEvents()
    assert store.get(task.id).private is False
    assert item._open_path == str(target)
    assert item.open_btn.isVisible()
    w.close()


def test_link_privacy_masks_content_but_keeps_link(app, monkeypatch, tmp_path):
    """链接隐私:只遮住输入的链接内容;关键词、链接观感、入口照常。"""
    from sticky_tasks.task_store import TaskStore

    target = tmp_path / "build.log"
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    store.set_link_keyword(task.id, "日志")
    item = w._active_items[task.id]
    item.refresh_link_keyword()
    QTest.qWait(20)
    assert item.open_btn.isVisible()
    assert item.keyword.isVisible()
    assert item.label.font().underline()
    assert item.label.text() != "•••"
    gap_before = item.open_btn.x() - (item.label.x() + item.label.width())

    item._toggle_link_private()
    QTest.qWait(20)
    assert store.get(task.id).link_private is True
    assert store.get(task.id).private is False
    assert item.label.text() == "•••"          # 链接内容被遮住
    gap_after = item.open_btn.x() - (item.label.x() + item.label.width())
    assert gap_after == gap_before              # 图标按原间距紧跟三个点
    assert item.label.font().underline()       # 链接观感不变
    assert "rgba(" in item.label.styleSheet()  # 仍是链接强调色
    assert item._open_path == str(target)
    assert item.dot._openable is True
    assert item.keyword.isVisible()            # 关键词标签保留
    assert item.keyword.cursor().shape() == Qt.PointingHandCursor
    assert item.open_btn.isVisible()           # 入口图标不受影响
    # 关键词仍在,可继续编辑;正文只读
    item.start_keyword_edit()
    assert item._keyword_editing
    item._cancel_keyword_edit()
    item.start_edit()
    assert item.stack.currentIndex() == item._LABEL_PAGE
    # 关键词仍是打开入口
    QTest.mouseClick(item.keyword, Qt.LeftButton)
    assert [Path(u.toLocalFile()) for u in opened] == [target]

    # 与内容隐私互斥:切到隐私全部后链接隐私自动取消,关键词一并收起
    item._toggle_private()
    QTest.qWait(20)
    assert store.get(task.id).private is True
    assert store.get(task.id).link_private is False
    assert item.label.text() == "•••"
    assert item.label.font().underline()       # 三点与隐私链接同观感
    assert "rgba(" in item.label.styleSheet()
    assert not item.keyword.isVisible()
    # 关键词标签不可见时不能设置关键词;正文仍只读
    item.start_keyword_edit()
    assert not item._keyword_editing
    item.start_edit()
    assert item.stack.currentIndex() == item._LABEL_PAGE
    assert not item.open_btn.isVisible()
    reloaded = TaskStore(tmp_path / "tasks.json").get(task.id)
    assert reloaded.private is True
    assert reloaded.link_private is False

    item._toggle_private()
    QTest.qWait(20)
    assert item._open_path == str(target)
    assert item.open_btn.isVisible()
    # 恢复普通状态后正文可编辑
    item.start_edit()
    assert item.stack.currentIndex() == item._EDIT_PAGE
    item._on_editing_finished()
    w.close()


def test_privacy_blocks_editing_on_plain_rows(app, tmp_path):
    """普通条目:单条隐私/全局隐私下正文不可编辑,恢复后可编辑。"""
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("买牛奶")
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    item = w._active_items[task.id]
    item.start_edit()
    assert item.stack.currentIndex() == item._EDIT_PAGE
    item._on_editing_finished()

    item._toggle_private()
    QTest.qWait(20)
    item.start_edit()
    assert item.stack.currentIndex() == item._LABEL_PAGE

    item._toggle_private()
    QTest.qWait(20)
    w.set_text_hidden(True)
    app.processEvents()
    item.start_edit()
    assert item.stack.currentIndex() == item._LABEL_PAGE

    # 编辑中途打开全局隐私:自动退出编辑
    w.set_text_hidden(False)
    app.processEvents()
    item.start_edit()
    assert item.stack.currentIndex() == item._EDIT_PAGE
    w.set_text_hidden(True)
    app.processEvents()
    assert item.stack.currentIndex() == item._LABEL_PAGE

    w.set_text_hidden(False)
    app.processEvents()
    item.start_edit()
    assert item.stack.currentIndex() == item._EDIT_PAGE
    item._on_editing_finished()
    w.close()


def test_edit_action_hidden_while_privacy_on(app, monkeypatch, tmp_path):
    """隐私态正文只读时,右键菜单直接不出现"编辑"。"""
    from PySide6.QtGui import QContextMenuEvent

    from sticky_tasks import task_item as ti
    from sticky_tasks.i18n import t

    target = tmp_path / "secret.md"
    target.write_text("x", encoding="utf-8")
    store, w, task, _opened = _path_window(tmp_path, str(target), monkeypatch)
    item = w._active_items[task.id]
    captured = []

    class FakeMenu(ti.QMenu):
        def exec(self, *args, **kwargs):
            captured.append((
                self.styleSheet(),
                [a.text() for a in self.actions() if not a.isSeparator()]))
            return None

    monkeypatch.setattr(ti, "QMenu", FakeMenu)

    def open_menu():
        item.contextMenuEvent(QContextMenuEvent(
            QContextMenuEvent.Mouse, QPoint(10, 10), QPoint(10, 10)))

    open_menu()
    assert captured[-1][0] == ti.menu_qss(item._theme)
    assert t("task.edit") in captured[-1][1]
    item._toggle_private()
    QTest.qWait(20)
    open_menu()
    assert t("task.edit") not in captured[-1][1]
    w.close()


def test_link_privacy_toggle_keeps_sibling_elision(app, monkeypatch, tmp_path):
    """解除一条链接的隐私全部,同页其他行的省略宽度保持不变。"""
    from sticky_tasks import task_item as ti

    class FakeDesktop:
        @staticmethod
        def openUrl(url):
            pass

    monkeypatch.setattr(ti, "QDesktopServices", FakeDesktop)
    store = TaskStore(tmp_path / "tasks.json")
    ids = []
    for i in range(6):
        target = tmp_path / (
            f"long_project_report_alpha_beta_gamma_delta_{i}_final.md")
        target.write_text("x", encoding="utf-8")
        task = store.add(str(target))
        store.set_link_keyword(task.id, f"报告{i}")
        ids.append(task.id)
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.resize(420, 300)
    w.show()
    QTest.qWait(150)
    items = [w._active_items[i] for i in ids]
    snapshot = [(it.label.width(), it.label.text()) for it in items]
    siblings = snapshot[1:]

    items[0]._toggle_private()
    QTest.qWait(60)
    assert [(it.label.width(), it.label.text()) for it in items[1:]] == siblings
    items[0]._toggle_private()
    QTest.qWait(60)
    assert [(it.label.width(), it.label.text()) for it in items[1:]] == siblings
    assert (items[0].label.width(), items[0].label.text()) == snapshot[0]
    w.close()


def test_locked_path_task_keeps_open_button_clickable(app, monkeypatch, tmp_path):
    target = tmp_path / "locked.txt"
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    item = w._active_items[task.id]
    w.set_locked(True)
    app.processEvents()
    assert item.open_btn.isVisible()

    QTest.mouseClick(item.open_btn, Qt.LeftButton)
    assert [Path(u.toLocalFile()) for u in opened] == [target]
    w.close()


def test_editing_text_into_path_shows_open_button(app, monkeypatch, tmp_path):
    target = tmp_path / "edited.txt"
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, "买牛奶", monkeypatch)
    item = w._active_items[task.id]
    assert not item.open_btn.isVisible()

    item.start_edit()
    item.edit.setPlainText(str(target))
    item._on_editing_finished()
    app.processEvents()
    assert item.open_btn.isVisible()
    assert item.label.wordWrap() is False

    item.start_edit()
    item.edit.setPlainText("买牛奶")
    item._on_editing_finished()
    app.processEvents()
    assert not item.open_btn.isVisible()
    assert item.label.wordWrap() is True
    assert item.label.toolTip() == ""
    w.close()


def test_path_row_has_no_star(app, monkeypatch, tmp_path):
    """链接行整行是打开入口,不显示星标;文字改成路径后星标也让位。"""
    from sticky_tasks import task_item as ti

    monkeypatch.setattr(
        ti, "local_path_target",
        lambda text: text if text and text.startswith("D:") else None,
    )
    store = TaskStore(tmp_path / "tasks.json")
    path_task = store.add("D:\\资料")
    plain = store.add("普通任务")
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()

    path_item = w._active_items[path_task.id]
    assert path_item.open_btn.isVisible()
    assert path_item.star.isVisible() is False
    assert w._active_items[plain.id].star.isVisible() is True

    plain_item = w._active_items[plain.id]
    plain_item.start_edit()
    plain_item.edit.setPlainText("D:\\资料2")
    plain_item._on_editing_finished()
    app.processEvents()
    assert plain_item.star.isVisible() is False
    assert plain_item.open_btn.isVisible()
    w.close()

# ---- 截图 ----
def _paste_image(item, width=24, height=16, color=Qt.red):
    image = QImage(width, height, QImage.Format_RGB32)
    image.fill(color)
    mime = QMimeData()
    mime.setImageData(image)
    item.edit.insertFromMimeData(mime)


def _window_with_task(app, tmp_path, text="带图任务"):
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add(text)
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    return store, task, w


def test_paste_screenshot_shows_badge_immediately(app, tmp_path):
    """方案 B:粘贴后不退出编辑,编辑框右侧角标立即出现。"""
    store, task, w = _window_with_task(app, tmp_path)
    item = w._active_items[task.id]
    item.start_edit()

    _paste_image(item)
    app.processEvents()

    assert len(store.get(task.id).images) == 1
    assert store.image_files(store.get(task.id))
    assert item.edit.toPlainText() == "带图任务"   # 图片不进正文
    assert item.edit_image_box.isVisible()
    assert not item.image_btn.isVisible()          # 展示页还没切回来
    # 角标对齐展示态图标所在位置,编辑前后不跳位
    badge_pos = item.edit_image_btn.mapTo(item.stack, QPoint(0, 0))
    assert badge_pos == item.image_btn.mapTo(item.stack, QPoint(0, 0))

    item._on_editing_finished()
    app.processEvents()

    assert not item.edit_image_box.isVisible()
    assert item.image_btn.isVisible()
    assert item.image_btn.mapTo(item.stack, QPoint(0, 0)) == badge_pos
    w.close()


def test_paste_multiple_screenshots_shows_count(app, tmp_path):
    store, task, w = _window_with_task(app, tmp_path)
    item = w._active_items[task.id]
    item.start_edit()

    _paste_image(item, 24, 16, Qt.red)
    _paste_image(item, 32, 20, Qt.blue)
    app.processEvents()

    assert len(store.get(task.id).images) == 2
    assert len(store.image_files(store.get(task.id))) == 2
    assert item.edit_image_count.text() == "2"
    assert item.edit_image_count.isVisible()

    item._on_editing_finished()
    app.processEvents()

    assert item.image_count.text() == "2"
    assert item.image_count.isVisible()
    assert item.image_btn.isVisible()
    w.close()


def test_image_picker_menu_uses_app_menu_style(app, tmp_path, monkeypatch):
    """多图选择菜单复用任务右键菜单的主题化样式。"""
    from sticky_tasks import main_window as mw
    from sticky_tasks.i18n import t
    from sticky_tasks.task_item import menu_qss

    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("任务")
    store.append_image(task.id, b"one")
    store.append_image(task.id, b"two")
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    captured = []

    class FakeMenu(mw.QMenu):
        def exec(self, *args, **kwargs):
            captured.append(
                (self.styleSheet(), [a.text() for a in self.actions()]))
            return None

    monkeypatch.setattr(mw, "QMenu", FakeMenu)
    w.on_task_image_open(task.id)

    assert captured == [(
        menu_qss(w.theme),
        [t("task.image_item", n=1), t("task.image_item", n=2)],
    )]
    w.close()


def test_paste_plain_text_still_goes_into_edit(app, tmp_path):
    store, task, w = _window_with_task(app, tmp_path, "任务")
    item = w._active_items[task.id]
    item.start_edit()
    mime = QMimeData()
    mime.setText("追加")
    item.edit.insertFromMimeData(mime)
    app.processEvents()

    assert "追加" in item.edit.toPlainText()
    assert store.get(task.id).images == []
    w.close()


def test_paste_with_text_and_image_prefers_text(app, tmp_path):
    """表格/网页复制同时带位图和文本,应按文本粘贴,不当成截图。"""
    store, task, w = _window_with_task(app, tmp_path, "任务")
    item = w._active_items[task.id]
    item.start_edit()
    image = QImage(24, 16, QImage.Format_RGB32)
    image.fill(Qt.red)
    mime = QMimeData()
    mime.setImageData(image)
    mime.setText("粘贴文本")
    item.edit.insertFromMimeData(mime)
    app.processEvents()

    assert "粘贴文本" in item.edit.toPlainText()
    assert store.get(task.id).images == []
    w.close()


def test_screenshot_icons_hidden_by_privacy(app, tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("秘密截图")
    store.append_image(task.id, b"one")
    store.append_image(task.id, b"two")
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()

    item = w._active_items[task.id]
    assert item.image_btn.isVisible()
    assert item.image_count.isVisible()

    w.set_text_hidden(True)
    app.processEvents()
    assert not item.image_btn.isVisible()
    assert not item.image_count.isVisible()

    w.set_text_hidden(False)
    item._toggle_private()
    app.processEvents()
    assert not item.image_btn.isVisible()

    item._toggle_private()
    app.processEvents()
    assert item.image_btn.isVisible()
    w.close()


def test_remove_single_screenshot_keeps_the_others(app, tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("任务")
    store.append_image(task.id, b"one")
    store.append_image(task.id, b"two")
    first_rel, first_path = store.image_files(store.get(task.id))[0]
    _, second_path = store.image_files(store.get(task.id))[1]

    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    item = w._active_items[task.id]

    w.on_task_image_removed(task.id, first_rel)
    app.processEvents()

    assert not Path(first_path).exists()
    assert Path(second_path).is_file()
    assert len(store.get(task.id).images) == 1
    assert item.image_btn.isVisible()
    assert not item.image_count.isVisible()   # 只剩一张,数量角标收起

    w.on_task_image_removed(task.id)
    app.processEvents()

    assert store.get(task.id).images == []
    assert not item.image_btn.isVisible()
    w.close()


def test_open_missing_screenshot_clears_entries(app, tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("任务")
    store.append_image(task.id, b"png")
    for _, path in store.image_files(store.get(task.id)):
        Path(path).unlink()

    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    item = w._active_items[task.id]

    w.on_task_image_open(task.id)
    app.processEvents()

    assert store.get(task.id).images == []
    assert not item.image_btn.isVisible()
    w.close()


def test_paste_beyond_image_limit_warns(app, tmp_path, monkeypatch):
    import sticky_tasks.main_window as mw_module
    from sticky_tasks.task_store import MAX_IMAGES

    store, task, w = _window_with_task(app, tmp_path)
    for index in range(MAX_IMAGES):
        assert store.append_image(task.id, b"png-%d" % index) is True

    warned = []
    monkeypatch.setattr(
        mw_module.dialogs, "warning",
        lambda *args, **kwargs: warned.append(args),
    )
    w.on_task_image_pasted(task.id, b"extra")
    app.processEvents()

    assert warned
    assert len(store.get(task.id).images) == MAX_IMAGES
    w.close()


def _context_menu_labels_and_choose(app, monkeypatch, item, wanted=None):
    """触发任务行右键菜单,返回全部动作文案;给了 wanted 就选中该项。"""
    from PySide6.QtGui import QContextMenuEvent
    from sticky_tasks import task_item as ti

    created = []

    class FakeMenu(ti.QMenu):
        def exec(self, *args, **kwargs):
            created.append(self)
            if wanted is None:
                return None
            for action in self.actions():
                if action.text() == wanted:
                    return action
            return None

    monkeypatch.setattr(ti, "QMenu", FakeMenu)
    item.contextMenuEvent(QContextMenuEvent(
        QContextMenuEvent.Mouse, QPoint(10, 10), QPoint(10, 10)))
    app.processEvents()
    if not created:
        return []
    return [a.text() for a in created[-1].actions() if not a.isSeparator()]


def test_context_menu_copy_copies_original_text(app, monkeypatch, tmp_path):
    """右键复制写入条目原文,前后空白也原样保留。"""
    from sticky_tasks.i18n import t

    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("  原始文本  ")
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    item = w._active_items[task.id]
    QApplication.clipboard().setText("旧内容")

    labels = _context_menu_labels_and_choose(app, monkeypatch, item)
    assert t("task.copy") in labels
    _context_menu_labels_and_choose(app, monkeypatch, item, t("task.copy"))
    assert QApplication.clipboard().text() == "  原始文本  "
    w.close()


def test_context_menu_copy_on_link_row_copies_path_only(
    app, monkeypatch, tmp_path,
):
    """链接行复制的是路径原文,不拼关键词;隐藏链接时不显示复制。"""
    from sticky_tasks.i18n import t

    target = tmp_path / "copy.md"
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    store.set_link_keyword(task.id, "资料")
    item = w._active_items[task.id]
    item.refresh_link_keyword()
    QApplication.clipboard().setText("旧内容")

    labels = _context_menu_labels_and_choose(app, monkeypatch, item)
    assert t("task.copy") in labels
    _context_menu_labels_and_choose(app, monkeypatch, item, t("task.copy"))
    assert QApplication.clipboard().text() == str(target)

    task.link_private = True
    item._sync_open()
    labels = _context_menu_labels_and_choose(app, monkeypatch, item)
    assert t("task.copy") not in labels
    w.close()


def test_context_menu_copy_hidden_or_empty(app, monkeypatch, tmp_path):
    """空条目、单条隐私或全局隐私隐藏时都不显示复制。"""
    from sticky_tasks.i18n import t

    from sticky_tasks.task_item import TaskItem

    store = TaskStore(tmp_path / "tasks.json")
    empty = store.add("   ")
    empty_item = TaskItem(empty)
    labels = _context_menu_labels_and_choose(app, monkeypatch, empty_item)
    assert t("task.copy") not in labels
    empty_item.deleteLater()

    normal = store.add("有内容")
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    normal_item = w._active_items[normal.id]

    normal_item.task.private = True
    labels = _context_menu_labels_and_choose(app, monkeypatch, normal_item)
    assert t("task.copy") not in labels
    normal_item.task.private = False

    w.set_text_hidden(True)
    app.processEvents()
    labels = _context_menu_labels_and_choose(app, monkeypatch, normal_item)
    assert t("task.copy") not in labels
    w.set_text_hidden(False)
    w.close()


def test_context_menu_refresh_rechecks_link_validity(
    app, monkeypatch, tmp_path,
):
    """刷新链接重新检查路径存在性:失效退回普通行,恢复后重新成为链接行。"""
    from sticky_tasks.i18n import t

    target = tmp_path / "refresh.md"
    target.write_text("x", encoding="utf-8")
    store, w, task, opened = _path_window(tmp_path, str(target), monkeypatch)
    store.set_link_keyword(task.id, "资料")
    item = w._active_items[task.id]
    item.refresh_link_keyword()
    QTest.qWait(20)
    assert item._link_row
    assert item.keyword.isVisible()

    target.unlink()
    labels = _context_menu_labels_and_choose(
        app, monkeypatch, item, t("task.refresh_link"))
    assert t("task.refresh_link") in labels
    assert not item._link_row
    assert item._open_path is None
    assert not item.keyword.isVisible()
    assert store.get(task.id).link_keyword == "资料"   # 关键词数据保留

    target.write_text("y", encoding="utf-8")
    labels = _context_menu_labels_and_choose(
        app, monkeypatch, item, t("task.refresh_link"))
    assert t("task.refresh_link") in labels
    QTest.qWait(20)
    assert item._link_row
    assert item._open_path == str(target)
    assert item.keyword.isVisible()
    w.close()


def test_context_menu_refresh_only_for_link_like_text(
    app, monkeypatch, tmp_path,
):
    """刷新入口只给路径/网址形状的行;网址刷新保持链接行,普通文本无此项。"""
    from sticky_tasks.i18n import t

    store = TaskStore(tmp_path / "tasks.json")
    url_task = store.add("https://example.com/path")
    plain = store.add("普通文本")
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    url_item = w._active_items[url_task.id]
    plain_item = w._active_items[plain.id]

    assert url_item._link_row and url_item._open_is_url
    labels = _context_menu_labels_and_choose(
        app, monkeypatch, url_item, t("task.refresh_link"))
    assert t("task.refresh_link") in labels
    assert url_item._link_row and url_item._open_is_url

    labels = _context_menu_labels_and_choose(app, monkeypatch, plain_item)
    assert t("task.refresh_link") not in labels
    w.close()


def _detail_shown_text(item):
    return item.label.text().replace("\u200b", "")


def test_detail_page_menu_toggles_summary_without_affecting_normal_rows(
    app, monkeypatch, tmp_path,
):
    """默认不标记;显式设为详情页后列表只显示首行摘要,取消后恢复多行。"""
    from sticky_tasks.i18n import t

    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("第一行\n第二行")
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    item = w._active_items[task.id]

    assert _detail_shown_text(item) == "第一行\n第二行"
    QTest.mouseClick(
        item.label, Qt.LeftButton,
        pos=QPoint(2, item.label.height() // 2))
    app.processEvents()
    assert task.id not in w._detail_wins
    assert item.stack.currentIndex() == item._LABEL_PAGE

    labels = _context_menu_labels_and_choose(app, monkeypatch, item)
    assert t("task.detail_set") in labels
    assert t("task.detail_unset") not in labels
    _context_menu_labels_and_choose(
        app, monkeypatch, item, t("task.detail_set"))
    QTest.qWait(20)
    assert store.get(task.id).detail_page is True
    assert _detail_shown_text(item) == "第一行 …"
    assert TaskStore(tmp_path / "tasks.json").get(task.id).detail_page is True

    labels = _context_menu_labels_and_choose(app, monkeypatch, item)
    assert t("task.detail_unset") in labels
    _context_menu_labels_and_choose(
        app, monkeypatch, item, t("task.detail_unset"))
    QTest.qWait(20)
    assert store.get(task.id).detail_page is False
    assert _detail_shown_text(item) == "第一行\n第二行"
    w.close()


def test_detail_page_single_line_text_is_elided_in_single_line(
    app, tmp_path,
):
    """无换行的长文本设为详情页后,主界面只占一行并尾部省略,不展开全文。"""
    store = TaskStore(tmp_path / "tasks.json")
    full = "单行详情正文" * 40
    task = store.add(full)
    store.set_detail_page(task.id, True)
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.resize(300, 460)
    w.show()
    app.processEvents()
    item = w._active_items[task.id]
    label = item.label

    assert label.wordWrap() is False
    shown = _detail_shown_text(item)
    assert "\n" not in shown
    assert shown != full
    assert "…" in shown
    assert full.startswith(shown.rstrip("…"))
    assert item.task.text == full
    assert label.fontMetrics().horizontalAdvance(shown) <= item.width()
    assert label.height() <= label.fontMetrics().lineSpacing() + 8
    w.close()


def test_link_rows_cannot_be_set_as_detail_page(
    app, monkeypatch, tmp_path,
):
    """文件、文件夹和网址链接行不提供设为详情页,直接切换也不生效。"""
    from sticky_tasks.i18n import t

    target = tmp_path / "blocked.md"
    target.write_text("x", encoding="utf-8")
    folder = tmp_path / "blocked-folder"
    folder.mkdir()
    cases = (
        str(target),
        str(folder),
        "https://example.com/detail-blocked",
    )
    for index, text in enumerate(cases):
        root = tmp_path / f"link_case_{index}"
        root.mkdir()
        store, w, task, _opened = _path_window(root, text, monkeypatch)
        item = w._active_items[task.id]
        assert item._link_row is True
        labels = _context_menu_labels_and_choose(app, monkeypatch, item)
        assert t("task.refresh_link") in labels
        assert t("task.detail_set") not in labels
        assert t("task.detail_unset") not in labels

        item._toggle_detail_page()
        assert item.task.detail_page is False
        assert store.get(task.id).detail_page is False
        w.close()


def test_detail_page_click_and_edit_open_window_autosaves(
    app, monkeypatch, tmp_path,
):
    """详情行点击/右键编辑打开独立窗口,修改自动保存并刷新首行摘要。"""
    from sticky_tasks.detail_window import DetailWindow
    from sticky_tasks.i18n import t

    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("标题\n正文一\n正文二")
    store.set_detail_page(task.id, True)
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    item = w._active_items[task.id]
    assert _detail_shown_text(item) == "标题 …"

    _context_menu_labels_and_choose(app, monkeypatch, item, t("task.edit"))
    app.processEvents()
    assert task.id in w._detail_wins
    assert item.stack.currentIndex() == item._LABEL_PAGE
    win = w._detail_wins[task.id]
    assert isinstance(win, DetailWindow)
    assert win.edit.toPlainText() == "标题\n正文一\n正文二"
    assert win.edit.isReadOnly()
    assert win.edit.cursorWidth() == 0
    viewport = win.edit.viewport()
    local = QPoint(4, 4)
    QApplication.sendEvent(
        viewport,
        QMouseEvent(
            QEvent.MouseButtonDblClick,
            QPointF(local), QPointF(viewport.mapToGlobal(local)),
            Qt.LeftButton, Qt.LeftButton, Qt.NoModifier,
        ),
    )
    app.processEvents()
    assert win._editing is True
    assert not win.edit.isReadOnly()

    win.edit.setPlainText("新标题\n新正文")
    win.save_now()
    app.processEvents()
    assert store.get(task.id).text == "新标题\n新正文"
    assert item.task.text == "新标题\n新正文"
    assert _detail_shown_text(item) == "新标题 …"
    assert (
        TaskStore(tmp_path / "tasks.json").get(task.id).text
        == "新标题\n新正文"
    )

    QTest.mouseClick(
        item.label, Qt.LeftButton,
        pos=QPoint(2, item.label.height() // 2))
    app.processEvents()
    assert w._detail_wins[task.id] is win

    win.close()
    app.processEvents()
    assert task.id not in w._detail_wins

    w.open_task_detail(task.id)
    app.processEvents()
    assert task.id in w._detail_wins
    _context_menu_labels_and_choose(
        app, monkeypatch, item, t("task.detail_unset"))
    app.processEvents()
    assert task.id not in w._detail_wins
    assert store.get(task.id).detail_page is False
    assert _detail_shown_text(item) == "新标题\n新正文"
    w.close()


def test_detail_page_privacy_and_lock_guards(app, tmp_path):
    """隐私态不显示/不打开详情,切换隐私自动关窗;锁定时详情只读。"""
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("秘密\n第二行")
    store.set_detail_page(task.id, True)
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    item = w._active_items[task.id]
    assert _detail_shown_text(item) == "秘密 …"

    item._toggle_private()
    app.processEvents()
    assert item.label.text() == "•••"
    QTest.mouseClick(
        item.label, Qt.LeftButton,
        pos=QPoint(2, item.label.height() // 2))
    app.processEvents()
    assert task.id not in w._detail_wins

    item._toggle_private()
    app.processEvents()
    assert _detail_shown_text(item) == "秘密 …"
    w.open_task_detail(task.id)
    app.processEvents()
    assert task.id in w._detail_wins
    item._toggle_private()
    app.processEvents()
    assert task.id not in w._detail_wins

    item._toggle_private()
    app.processEvents()
    w.open_task_detail(task.id)
    app.processEvents()
    assert task.id in w._detail_wins
    w.set_text_hidden(True)
    app.processEvents()
    assert task.id not in w._detail_wins
    assert item.label.text() == "•••"
    w.set_text_hidden(False)
    app.processEvents()

    w.open_task_detail(task.id)
    app.processEvents()
    win = w._detail_wins[task.id]
    assert win.edit.isReadOnly()
    assert win._editing is False
    win.set_editing(True)
    app.processEvents()
    assert not win.edit.isReadOnly()
    w.set_locked(True)
    app.processEvents()
    assert win.edit.isReadOnly()
    assert win._editing is False
    assert win.edit.cursorWidth() == 0
    win.close()
    app.processEvents()
    QTest.mouseClick(
        item.label, Qt.LeftButton,
        pos=QPoint(2, item.label.height() // 2))
    app.processEvents()
    assert task.id not in w._detail_wins
    w.set_locked(False)
    app.processEvents()
    w.close()


def test_detail_page_takes_priority_over_link_row(
    app, monkeypatch, tmp_path,
):
    """设为详情页的链接文本先按详情展示,不显示链接入口/刷新;取消后恢复。"""
    from sticky_tasks.i18n import t

    target = tmp_path / "detail.md"
    target.write_text("x", encoding="utf-8")
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add(str(target))
    store.set_detail_page(task.id, True)
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    item = w._active_items[task.id]

    assert item._link_row is False
    assert item._open_path is None
    assert not item.open_btn.isVisible()
    labels = _context_menu_labels_and_choose(app, monkeypatch, item)
    assert t("task.refresh_link") not in labels
    assert t("task.detail_unset") in labels

    QTest.mouseClick(
        item.label, Qt.LeftButton,
        pos=QPoint(2, item.label.height() // 2))
    app.processEvents()
    assert task.id in w._detail_wins

    _context_menu_labels_and_choose(
        app, monkeypatch, item, t("task.detail_unset"))
    app.processEvents()
    assert task.id not in w._detail_wins
    assert item._link_row is True
    assert item._open_path == str(target)
    assert item.open_btn.isVisible()
    w.close()


def test_detail_window_translucent_card_without_heading(app, tmp_path):
    """详情窗与主界面同透明度圆角卡片,无“任务详情”抬头。"""
    from PySide6.QtWidgets import QLabel

    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("标题\n正文")
    store.set_detail_page(task.id, True)
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()

    w.open_task_detail(task.id)
    app.processEvents()
    win = w._detail_wins[task.id]
    assert win.testAttribute(Qt.WA_TranslucentBackground)
    assert win.windowFlags() & Qt.FramelessWindowHint
    assert win.findChild(QLabel, "detailTitle") is None
    bg = w.theme.bg_color
    card_color = (
        f"rgba({bg.red()}, {bg.green()}, {bg.blue()}, {w.theme.bg_opacity})"
    )
    assert card_color in win.styleSheet()
    assert "QFrame#detailCard" in win.styleSheet()
    assert "QFrame#detailSep" in win.styleSheet()
    assert "QWidget#detailDragBar" not in win.styleSheet()
    assert "border: 1px solid rgba(" in win.styleSheet()
    sep = w.theme.sep_color
    sep_color = (
        f"rgba({sep.red()}, {sep.green()}, {sep.blue()}, {sep.alpha()})"
    )
    assert sep_color in win.styleSheet()
    assert win.sep.objectName() == "detailSep"
    assert win.sep.height() == 1
    assert win.sep.isVisible()
    assert win.edit.isReadOnly()
    assert win.edit.cursorWidth() == 0
    assert win.edit.textCursor().position() == len("标题\n正文")
    assert not win.edit.textCursor().hasSelection()
    w.close()


def test_detail_window_header_drag_bar_and_floating_buttons(
    app, tmp_path,
):
    """详情顶部留无文字拖拽栏,图钉与关闭按钮并排悬浮且不压住文本区。"""
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("标题\n正文")
    store.set_detail_page(task.id, True)
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    w.open_task_detail(task.id)
    app.processEvents()
    win = w._detail_wins[task.id]
    card = win.card
    btn = win.close_btn
    pin = win.pin_btn
    viewport = win.edit.viewport()
    btn_top = btn.mapTo(card, QPoint(0, 0))
    pin_top = pin.mapTo(card, QPoint(0, 0))

    assert btn.parent() is win.drag_bar
    assert pin.parent() is win.drag_bar
    assert pin.size() == btn.size()
    assert pin._hover_feedback is True
    QApplication.sendEvent(pin, QEvent(QEvent.Enter))
    assert pin._hovered is True
    QApplication.sendEvent(pin, QEvent(QEvent.Leave))
    assert pin._hovered is False
    edit_y = win.edit.mapTo(card, QPoint(0, 0)).y()
    assert edit_y > win.drag_bar.mapTo(
        card, QPoint(0, win.drag_bar.height())).y()
    assert edit_y <= 40
    viewport_right = viewport.mapTo(card, QPoint(viewport.width(), 0)).x()
    assert viewport_right <= pin_top.x()
    assert viewport_right <= btn_top.x()
    assert btn.x() == win.drag_bar.width() - 2 - btn.width()
    assert btn.y() == 0
    assert pin.x() + pin.width() < btn.x()
    assert pin.y() == 0
    assert (
        pin.y() + pin.height() // 2
        == btn.y() + btn.height() // 2
    )

    win.resize(340, 260)
    app.processEvents()
    assert btn.x() == win.drag_bar.width() - 2 - btn.width()
    assert btn.y() == 0
    assert pin.x() == btn.x() - 2 - pin.width()
    assert pin.y() == 0
    win.close()
    w.close()


def test_detail_window_reading_and_editing_states(app, tmp_path):
    """详情窗默认阅读态无闪烁光标;双击进入编辑,Esc/点抬头/脱焦退出保存,锁定强制阅读。"""
    from sticky_tasks.i18n import t

    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("标题\n正文")
    store.set_detail_page(task.id, True)
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    w.open_task_detail(task.id)
    app.processEvents()
    win = w._detail_wins[task.id]

    assert win._editing is False
    assert win.edit.isReadOnly()
    assert win.edit.cursorWidth() == 0
    assert win.edit.viewport().cursor().shape() == Qt.ArrowCursor
    assert win.hint.text() == t("detail.hint_view")

    viewport = win.edit.viewport()
    target_local = QPoint(4, 4)

    def dblclick_at(local):
        QApplication.sendEvent(
            viewport,
            QMouseEvent(
                QEvent.MouseButtonDblClick,
                QPointF(local), QPointF(viewport.mapToGlobal(local)),
                Qt.LeftButton, Qt.LeftButton, Qt.NoModifier,
            ),
        )
        app.processEvents()

    expected_position = win.edit.cursorForPosition(target_local).position()
    dblclick_at(target_local)
    assert win._editing is True
    assert not win.edit.isReadOnly()
    assert win.edit.cursorWidth() == 1
    assert win.edit.viewport().cursor().shape() == Qt.IBeamCursor
    assert win.hint.text() == t("detail.hint")
    assert win.edit.textCursor().position() == expected_position

    win.edit.setPlainText("改过\n内容")
    QTest.keyClick(win.edit, Qt.Key_Escape)
    app.processEvents()
    assert win._editing is False
    assert win.edit.isReadOnly()
    assert win.edit.cursorWidth() == 0
    assert win.edit.viewport().cursor().shape() == Qt.ArrowCursor
    assert win.hint.text() == t("detail.hint_view")
    assert store.get(task.id).text == "改过\n内容"

    dblclick_at(target_local)
    assert win._editing is True
    win.edit.setPlainText("二次修改\n结束")
    QTest.keyClick(win.edit, Qt.Key_Escape)
    app.processEvents()
    assert win._editing is False
    assert win.edit.isReadOnly()
    assert store.get(task.id).text == "二次修改\n结束"

    dblclick_at(target_local)
    assert win._editing is True
    win.edit.setPlainText("点击抬头退出")
    QTest.mouseClick(
        win.drag_bar, Qt.LeftButton, pos=QPoint(20, 14))
    app.processEvents()
    assert win._editing is False
    assert win.edit.isReadOnly()
    assert win.edit.cursorWidth() == 0
    assert win.hint.text() == t("detail.hint_view")
    assert store.get(task.id).text == "点击抬头退出"

    dblclick_at(target_local)
    assert win._editing is True
    win.edit.setPlainText("脱焦退出")
    QApplication.sendEvent(win, QEvent(QEvent.WindowDeactivate))
    app.processEvents()
    assert win._editing is False
    assert win.edit.isReadOnly()
    assert win.edit.cursorWidth() == 0
    assert win.hint.text() == t("detail.hint_view")
    assert store.get(task.id).text == "脱焦退出"

    dblclick_at(target_local)
    assert win._editing is True
    win.edit.setPlainText("锁定前修改")
    w.set_locked(True)
    app.processEvents()
    assert win._editing is False
    assert win.edit.isReadOnly()
    assert win.edit.cursorWidth() == 0
    assert win.edit.viewport().cursor().shape() == Qt.ArrowCursor
    assert store.get(task.id).text == "锁定前修改"

    dblclick_at(target_local)
    win.set_editing(True)
    app.processEvents()
    assert win._editing is False
    assert win.edit.isReadOnly()

    w.set_locked(False)
    app.processEvents()
    assert win._editing is False
    assert win.edit.isReadOnly()
    assert win.edit.cursorWidth() == 0
    assert win.hint.text() == t("detail.hint_view")
    win.close()
    w.close()


def test_detail_window_is_independent_and_can_pin_topmost(
    app, monkeypatch, tmp_path,
):
    """详情窗不隶属主窗口,主窗最小化仍独立显示,并可切换置顶。"""
    from sticky_tasks import detail_window as dw_module

    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("标题\n正文")
    store.set_detail_page(task.id, True)
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    w.open_task_detail(task.id)
    app.processEvents()
    win = w._detail_wins[task.id]

    assert win.parent() is None
    assert win.isWindow()
    w.showMinimized()
    app.processEvents()
    assert win.isVisible()
    w.showNormal()
    app.processEvents()

    monkeypatch.setattr(dw_module, "_user32", None)
    geo = win.geometry()
    QTest.mouseClick(win.pin_btn, Qt.LeftButton)
    app.processEvents()
    assert win._always_on_top is True
    assert win.pin_btn._pinned is True
    assert win.windowFlags() & Qt.WindowStaysOnTopHint
    assert win.geometry() == geo

    QTest.mouseClick(win.pin_btn, Qt.LeftButton)
    app.processEvents()
    assert win._always_on_top is False
    assert win.pin_btn._pinned is False
    assert not (win.windowFlags() & Qt.WindowStaysOnTopHint)
    win.close()
    w.close()


def test_detail_window_drag_anywhere_in_reading_only_header_in_editing(
    app, tmp_path,
):
    """阅读态拖拽窗口任意位置可移动;编辑态仅顶部拖拽栏可移动。"""
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("标题\n正文")
    store.set_detail_page(task.id, True)
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    w.open_task_detail(task.id)
    app.processEvents()
    win = w._detail_wins[task.id]
    win.move(120, 120)
    app.processEvents()

    viewport = win.edit.viewport()
    last_block = win.edit.document().lastBlock()
    last_geo = win.edit.blockBoundingGeometry(last_block).translated(
        win.edit.contentOffset())
    blank_local = QPoint(60, int(last_geo.bottom()) + 40)
    assert blank_local.y() < viewport.height()

    first_block = win.edit.document().firstBlock()
    first_geo = win.edit.blockBoundingGeometry(first_block).translated(
        win.edit.contentOffset())
    text_rect = first_block.layout().lineAt(0).naturalTextRect().translated(
        first_geo.topLeft())
    text_local = text_rect.center().toPoint()

    def drag_on(target, start_local, delta):
        start_global = target.mapToGlobal(start_local)
        end_global = start_global + delta
        events = (
            (
                QEvent.MouseButtonPress, start_local, start_global,
                Qt.LeftButton, Qt.LeftButton,
            ),
            (
                QEvent.MouseMove, target.mapFromGlobal(end_global),
                end_global, Qt.NoButton, Qt.LeftButton,
            ),
            (
                QEvent.MouseButtonRelease, target.mapFromGlobal(end_global),
                end_global, Qt.LeftButton, Qt.NoButton,
            ),
        )
        for kind, local, global_pos, button, buttons in events:
            QApplication.sendEvent(
                target,
                QMouseEvent(
                    kind, QPointF(local), QPointF(global_pos),
                    button, buttons, Qt.NoModifier,
                ),
            )
        app.processEvents()

    start_pos = win.frameGeometry().topLeft()
    drag_on(viewport, blank_local, QPoint(40, 30))
    assert win.frameGeometry().topLeft() == start_pos + QPoint(40, 30)

    win.move(start_pos)
    app.processEvents()
    drag_on(viewport, text_local, QPoint(-30, 20))
    assert win.frameGeometry().topLeft() == start_pos + QPoint(-30, 20)

    win.move(start_pos)
    app.processEvents()
    drag_on(win.sep, QPoint(win.sep.width() // 2, 0), QPoint(25, 15))
    assert win.frameGeometry().topLeft() == start_pos + QPoint(25, 15)

    win.move(start_pos)
    win.set_editing(True)
    app.processEvents()
    assert win._editing is True
    drag_on(viewport, text_local, QPoint(40, 30))
    assert win.frameGeometry().topLeft() == start_pos
    drag_on(viewport, blank_local, QPoint(40, 30))
    assert win.frameGeometry().topLeft() == start_pos
    drag_on(win.sep, QPoint(win.sep.width() // 2, 0), QPoint(40, 30))
    assert win.frameGeometry().topLeft() == start_pos

    header = win.drag_bar
    drag_on(header, QPoint(20, header.height() // 2), QPoint(40, 30))
    assert win.frameGeometry().topLeft() == start_pos + QPoint(40, 30)
    assert win.edit.toPlainText() == "标题\n正文"
    win.close()
    w.close()


def test_detail_window_resize_by_dragging_edges_and_corners(app, tmp_path):
    """详情窗直接拖拽可见边/角即可缩放,悬停时切换缩放光标。"""
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("标题\n正文")
    store.set_detail_page(task.id, True)
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    w.open_task_detail(task.id)
    app.processEvents()
    win = w._detail_wins[task.id]
    win.move(0, 0)
    win.resize(420, 320)
    app.processEvents()

    def mouse_event(kind, window_pos, button, buttons):
        pos = QPointF(window_pos)
        global_pos = QPointF(win.mapToGlobal(window_pos))
        return QMouseEvent(
            kind, pos, global_pos, button, buttons, Qt.NoModifier,
        )

    def drag(start, delta):
        end = start + delta
        press = mouse_event(
            QEvent.MouseButtonPress, start, Qt.LeftButton, Qt.LeftButton,
        )
        assert win.eventFilter(win.card, press) is True
        move = mouse_event(
            QEvent.MouseMove, end, Qt.NoButton, Qt.LeftButton,
        )
        assert win.eventFilter(win.card, move) is True
        release = mouse_event(
            QEvent.MouseButtonRelease, end, Qt.LeftButton, Qt.NoButton,
        )
        assert win.eventFilter(win.card, release) is True
        app.processEvents()

    hover = mouse_event(
        QEvent.MouseMove, QPoint(win.width() - 10, win.height() // 2),
        Qt.NoButton, Qt.NoButton,
    )
    win.eventFilter(win.card, hover)
    cursor = QApplication.overrideCursor()
    assert cursor is not None and cursor.shape() == Qt.SizeHorCursor
    win._apply_edge_cursor(None)

    old = win.geometry()
    drag(QPoint(win.width() - 10, win.height() // 2), QPoint(40, 0))
    assert win.width() == old.width() + 40
    assert win.height() == old.height()

    old = win.geometry()
    drag(
        QPoint(win.width() - 10, win.height() - 10),
        QPoint(30, 25),
    )
    assert win.width() == old.width() + 30
    assert win.height() == old.height() + 25

    old = win.geometry()
    drag(QPoint(10, 10), QPoint(-30, -25))
    assert win.x() == old.x() - 30
    assert win.y() == old.y() - 25
    assert win.width() == old.width() + 30
    assert win.height() == old.height() + 25
    win.close()
    w.close()


def test_main_window_activation_puts_main_above_detail(
    app, monkeypatch, tmp_path,
):
    """主窗激活/点击时压住详情窗;置顶详情窗在主窗失焦后恢复置顶。"""
    from sticky_tasks import detail_window as dw_module

    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("标题\n正文")
    store.set_detail_page(task.id, True)
    w = MainWindow(store, settings_path=tmp_path / "settings.json")
    w.show()
    app.processEvents()
    w.open_task_detail(task.id)
    app.processEvents()
    win = w._detail_wins[task.id]

    monkeypatch.setattr(dw_module, "_user32", None)
    QApplication.sendEvent(w, QEvent(QEvent.WindowDeactivate))
    app.processEvents()
    win.set_always_on_top(True)
    app.processEvents()
    assert win._always_on_top is True
    assert win.windowFlags() & Qt.WindowStaysOnTopHint

    QApplication.sendEvent(w, QEvent(QEvent.WindowActivate))
    app.processEvents()
    assert win._main_active is True
    assert win._always_on_top is True
    assert not (win.windowFlags() & Qt.WindowStaysOnTopHint)

    QApplication.sendEvent(w, QEvent(QEvent.WindowDeactivate))
    app.processEvents()
    assert win._main_active is False
    assert win.windowFlags() & Qt.WindowStaysOnTopHint
    win.close()
    w.close()
