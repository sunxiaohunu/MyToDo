"""GUI 冒烟测试:在 offscreen 平台验证核心交互流程,不弹真实窗口。"""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
import tempfile
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QEvent, QPointF, QPoint
from PySide6.QtGui import QMouseEvent, QFont, QEnterEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from sticky_tasks.main_window import MainWindow, build_qss
from sticky_tasks.app_settings import AppSettings
from sticky_tasks.completed_panel import build_panel_qss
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
    main_qss = build_qss(theme)
    completed_qss = build_panel_qss(theme)

    for qss in (main_qss, completed_qss):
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

        # 完成第一个
        first = list(w._active_items.keys())[0]
        w.on_complete(first)
        app.processEvents()
        assert len(w._active_items) == 2
        assert len(store.completed_tasks()) == 1
        assert w.footer_btn.text().startswith("已完成  1")

        # 展开已完成面板并恢复
        w.toggle_completed()
        assert w.completed_panel.isVisible()
        w.on_restore(first)
        app.processEvents()
        assert len(w._active_items) == 3
        assert len(store.completed_tasks()) == 0
        assert w.footer_btn.text().startswith("已完成  0")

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
        assert len(w._active_items) == 1
        assert w.footer_btn.text().startswith("已完成  1")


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
        assert w.scroll.verticalScrollBarPolicy() == Qt.ScrollBarAsNeeded

        w.set_locked(True)
        app.processEvents()
        assert item.dot.isVisible()      # 锁定后仍显示完成状态
        assert not item.handle.isVisible()
        assert item._separator_left() == item.stack.geometry().left()
        assert item._separator_left() < unlocked_separator_left
        assert not w._inline_add_btn.isVisible()
        assert w.header.lock_btn.isVisible()
        assert w.header.lock_btn._locked == True
        assert not w.footer_btn.isVisible()
        assert not bar.isVisible()
        assert w.scroll.verticalScrollBarPolicy() == Qt.ScrollBarAlwaysOff

        w.unlock()
        app.processEvents()
        assert item.dot.isVisible()
        assert w.header.lock_btn.isVisible()
        assert w.header.lock_btn._locked == False
        assert bar.isVisible()
        assert w.scroll.verticalScrollBarPolicy() == Qt.ScrollBarAsNeeded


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
        assert not w.footer_btn.isVisible()

        # 锁定态圆点只做展示,点击不改变完成状态
        QTest.mouseClick(item.dot, Qt.LeftButton)
        app.processEvents()
        assert not store.completed_tasks()

        QTest.mouseClick(w.header.lock_btn, Qt.LeftButton, pos=QPoint(14, 14))
        app.processEvents()
        assert not w._locked
        assert item.dot.isVisible()
        assert w._inline_add_btn.isVisible()
        assert w.footer_btn.isVisible()


def test_macos_style_header_structure(app):
    """标题栏保留标语与锁头图标、底部保留行内加号。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store)

        assert w.header.title_label.text() == "JUST DO IT."
        assert w.header.height() == 40
        assert w.header.lock_btn.width() == 28
        assert w._inline_add_btn.height() == 36
        assert "font-size: 20px" in w.container.styleSheet()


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


def test_edit_height_follows_task_text(app):
    """编辑框只占文本所需高度，多行内容再相应增长。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        task = store.add("短任务")
        w = MainWindow(store)
        w.show()
        app.processEvents()

        item = w._active_items[task.id]
        item.start_edit()
        app.processEvents()
        single_line_height = item.edit.height()
        assert not item.edit.textCursor().hasSelection()
        assert item.edit.minimumHeight() == item.edit.maximumHeight()
        assert single_line_height >= item.edit.fontMetrics().lineSpacing() + 14

        item.edit.setPlainText("第一行\n第二行\n第三行")
        app.processEvents()
        assert item.edit.height() > single_line_height
        assert item.edit.height() == item.stack.height()
        assert item.edit.verticalScrollBar().maximum() == 0
        assert item.edit.verticalScrollBar().value() == 0

        item._on_editing_finished()
        app.processEvents()
        assert item.stack.height() == item.label.height()
        assert item.height() >= item.dot.height() + 8

        item.start_edit()
        app.processEvents()
        assert item.edit.toPlainText() == "第一行\n第二行\n第三行"
        assert item.edit.height() > single_line_height
        assert not item.edit.textCursor().hasSelection()
        assert item.edit.verticalScrollBar().maximum() == 0
        assert item.edit.verticalScrollBar().value() == 0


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
        press_global = item.label.mapToGlobal(item.label.rect().center())
        target_global = target.mapToGlobal(QPoint(target.width() // 2, target.height() + 8))
        press = QMouseEvent(
            QEvent.MouseButtonPress,
            QPointF(item.label.rect().center()),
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


def test_collapsed_footer_bottom_edge_can_resize(app):
    """已完成栏折叠时,footer 底边仍能拖拽缩放窗口。"""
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
        assert w.eventFilter(w.footer_btn, press) is True

        move = QMouseEvent(
            QEvent.MouseMove, QPointF(x, y + 30), QPointF(x, y + 30),
            Qt.NoButton, Qt.LeftButton, Qt.NoModifier,
        )
        assert w.eventFilter(w.footer_btn, move) is True

        release = QMouseEvent(
            QEvent.MouseButtonRelease, QPointF(x, y + 30), QPointF(x, y + 30),
            Qt.LeftButton, Qt.NoButton, Qt.NoModifier,
        )
        assert w.eventFilter(w.footer_btn, release) is True
        assert w.height() > old_h
        w._apply_edge_cursor(None)


def test_completed_right_click_delete(app):
    """已完成任务通过右键删除信号删除后,store 与面板同步。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        t = store.add("做完的")
        store.complete(t.id)
        w = MainWindow(store)
        w.show()
        app.processEvents()
        assert len(store.completed_tasks()) == 1

        # 模拟已完成行右键 → 删除
        w.completed_panel.deleted.emit(t.id)
        app.processEvents()
        assert len(store.completed_tasks()) == 0
        assert store.get(t.id) is t
        assert t.deleted is True
        assert store.history_tasks() == [t]
        assert w.footer_btn.text().startswith("已完成  0")


def test_completed_text_is_always_plain_text(app):
    """HTML 形态的任务完成后仍按字面显示，不改变内容样式。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        task = store.add("<b>字面标签</b>")
        store.complete(task.id)
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        w.toggle_completed()  # 折叠时不建行,展开后才补建
        app.processEvents()
        row = w.completed_panel._row_for[task.id]
        label = row.findChild(QLabel)

        assert label.textFormat() == Qt.PlainText
        # label 存的是注入零宽空格的展示文本,去掉 ZWSP 后应还原原始文本
        assert label.text().replace("​", "") == "<b>字面标签</b>"
        # store 里始终是原始文本,不含零宽空格
        assert "​" not in store.get(task.id).text


def test_completed_panel_wraps_long_unbreakable_text(app):
    """已完成面板的连续数字/无空格长串也能换行显示。

    与主列表同源 bug:QLabel.wordWrap 只在词边界换行。已完成行同样
    注入零宽空格提供断行点,label 水平方向 Ignored 防撑宽。
    """
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        task = store.add("2" * 200)
        store.complete(task.id)
        store.add("正常任务")
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        w.resize(320, 460)
        w.show()
        for _ in range(5):
            app.processEvents()

        # 展开已完成面板(否则面板隐藏态宽度是残留值,断言无意义)
        w.toggle_completed()
        for _ in range(5):
            app.processEvents()

        row = w.completed_panel._row_for[task.id]
        label = row.findChild(QLabel)
        line_h = label.fontMetrics().lineSpacing()
        # 数字长串确实换行了
        assert label.height() > line_h + 1
        # 行没有被撑到内容宽度
        assert row.width() <= w.width()
        # content_height 能反映完整换行后的内容高度
        assert w.completed_panel.content_height() > line_h * 2
        # store 不被零宽空格污染
        assert "​" not in store.get(task.id).text


def test_collapsing_completed_panel_keeps_manual_height_change(app):
    """展开状态下手动调整的高度，在折叠后继续保留。"""
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        w.show()
        app.processEvents()

        collapsed_h = w.height()
        w.toggle_completed()
        w.resize(w.width(), w.height() + 80)
        w.toggle_completed()

        assert w.height() == collapsed_h + 80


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


def test_double_click_task_text_starts_edit_unless_locked(app):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("点我编辑")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()
        item = w._active_items[task.id]

        QTest.mouseClick(item.label, Qt.LeftButton)
        app.processEvents()
        assert item.stack.currentIndex() == item._LABEL_PAGE

        QTest.mouseDClick(item.label, Qt.LeftButton)
        app.processEvents()
        assert item.stack.currentIndex() == item._EDIT_PAGE

        item._exit_edit()
        w.set_locked(True)
        QTest.mouseDClick(item.label, Qt.LeftButton)
        app.processEvents()
        assert item.stack.currentIndex() == item._LABEL_PAGE


def test_keyboard_shortcuts_create_and_toggle_lock(app):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        w.activateWindow()
        app.processEvents()

        QTest.keyClick(w, Qt.Key_Tab)
        app.processEvents()
        assert len(store.active_tasks()) == 1
        new_item = list(w._active_items.values())[-1]
        new_item.edit.setPlainText("快捷键任务")
        new_item._on_editing_finished()

        QTest.keyClick(w, Qt.Key_L, Qt.ControlModifier)
        app.processEvents()
        assert w._locked
        QTest.keyClick(w, Qt.Key_Tab)
        app.processEvents()
        assert len(store.active_tasks()) == 1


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


def test_completed_panel_uses_content_height_and_stays_on_screen(app):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("已完成")
        store.complete(task.id)
        w = MainWindow(store, settings_path=root / "settings.json")
        screen = QApplication.primaryScreen().availableGeometry()
        w.resize(320, 300)
        w.move(screen.left() + 20, screen.bottom() - w.height() + 1)
        w.show()
        app.processEvents()

        w.toggle_completed()
        app.processEvents()
        assert 42 <= w._expanded_panel_h < 160
        assert w.frameGeometry().bottom() <= screen.bottom()


def test_completed_panel_keeps_height_after_complete_restore_and_delete(app):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        active = store.add("待完成")
        completed = []
        for index in range(5):
            task = store.add(f"完成任务 {index}")
            store.complete(task.id)
            completed.append(task)
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        w.toggle_completed()
        app.processEvents()
        initial_height = w.completed_panel.height()
        assert initial_height > 80

        w.on_complete(active.id)
        app.processEvents()
        assert w.completed_panel.height() > 80

        w.on_restore(completed[0].id)
        app.processEvents()
        assert w.completed_panel.height() > 80

        w.on_delete(completed[1].id)
        app.processEvents()
        assert w.completed_panel.height() > 80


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

        # 完成唯一任务(非空,进已完成栏)后列表又空了
        only_id = list(w._active_items.keys())[0]
        w.on_complete(only_id)
        app.processEvents()
        assert w._empty_hint.isVisible()


def test_expand_collapse_restores_exact_geometry(app):
    """展开/折叠已完成面板后,窗口几何精确回到原位。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("做完的")
        store.complete(task.id)
        w = MainWindow(store, settings_path=root / "settings.json")
        w.move(120, 80)
        w.resize(300, 400)
        w.show()
        app.processEvents()
        geo = (w.x(), w.y(), w.width(), w.height())

        w.toggle_completed()
        app.processEvents()
        assert w.height() == geo[3] + w._expanded_panel_h

        w.toggle_completed()
        app.processEvents()
        assert (w.x(), w.y(), w.width(), w.height()) == geo
        assert w._panel_lift == 0


def test_expand_near_screen_bottom_lifts_and_collapse_restores(app):
    """贴屏幕底边展开时窗口上移避让,折叠后精确回到原位。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("做完的")
        store.complete(task.id)
        w = MainWindow(store, settings_path=root / "settings.json")
        screen = QApplication.primaryScreen().availableGeometry()
        w.resize(320, 320)
        w.move(screen.left() + 40, screen.bottom() - 320 + 1)
        w.show()
        app.processEvents()
        y0, h0 = w.y(), w.height()

        w.toggle_completed()
        app.processEvents()
        assert w.frameGeometry().bottom() <= screen.bottom()
        assert w.y() < y0
        assert w._panel_lift > 0

        w.toggle_completed()
        app.processEvents()
        assert w.height() == h0
        assert w.y() == y0
        assert w._panel_lift == 0


def test_expanded_panel_shrink_then_collapse_restores(app):
    """展开期间面板内容变少(高度收缩),折叠后仍精确回到原位。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("做完的")
        store.complete(task.id)
        w = MainWindow(store, settings_path=root / "settings.json")
        screen = QApplication.primaryScreen().availableGeometry()
        w.resize(320, 320)
        w.move(screen.left() + 40, screen.bottom() - 320 + 1)
        w.show()
        app.processEvents()
        y0, h0 = w.y(), w.height()

        w.toggle_completed()
        app.processEvents()
        expanded_h = w.height()

        # 删掉唯一的已完成任务 → 面板高度收缩
        w.on_delete(task.id)
        app.processEvents()
        assert w.height() < expanded_h

        w.toggle_completed()
        app.processEvents()
        assert w.height() == h0
        assert w.y() == y0
        assert w._panel_lift == 0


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
    """隐藏态下主列表、已完成面板、历史窗口统一显示掩码,新建任务同样掩码。"""
    from sticky_tasks.task_item import TEXT_MASK

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        store.add("保留的任务")
        done = store.add("机密任务")
        store.complete(done.id)
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        item = list(w._active_items.values())[0]
        assert "保留的任务" in item.label.text().replace("\u200b", "")

        w.set_text_hidden(True)
        assert item.label.text() == TEXT_MASK
        w.toggle_completed()
        app.processEvents()
        row = w.completed_panel._row_for[done.id]
        assert row.findChild(QLabel).text() == TEXT_MASK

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
        assert "机密任务" in row.findChild(QLabel).text().replace("\u200b", "")


def test_header_menu_contains_quit_and_minimize(app, monkeypatch):
    """顶部栏右键菜单含退出与最小化(替换模块内 QMenu 避免真弹菜单)。"""
    from sticky_tasks import main_window as mw

    captured = {}

    class FakeMenu:
        def __init__(self, parent=None):
            self._texts = []

        def addAction(self, text, slot=None):
            self._texts.append(text)

        def exec(self, *args):
            captured["actions"] = list(self._texts)
            return None

    monkeypatch.setattr(mw, "QMenu", FakeMenu)
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store, settings_path=Path(d) / "settings.json")
        w.show_header_menu(QPoint(0, 0))
    assert captured["actions"][-2:] == ["退出", "最小化"]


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


def test_trailing_icon_slots_keep_star_column_aligned(app):
    """未完成/已完成/父项/锁定行的星标 x 一致:行尾槽位不随显隐漂移。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        parent = store.add("父")
        store.add("子", parent_id=parent.id)
        plain = store.add("普通")
        done = store.add("完成")
        AppSettings(completed_in_panel=False).save(root / "settings.json")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()
        w.on_complete(done.id)
        app.processEvents()

        def star_x(task):
            item = w._active_items[task.id]
            return item.star.mapTo(w, QPoint(0, 0)).x()

        xs = {star_x(parent), star_x(plain), star_x(done)}
        assert len(xs) == 1
        x = star_x(done)

        w.set_locked(True)
        app.processEvents()
        assert star_x(done) == x
        w.close()


def test_star_button_toggles_and_persists(app):
    """星标在行尾最后一格(箭头右边);点击切换并落盘,重启保留。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("重要任务")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        item = w._active_items[task.id]
        assert item._layout.indexOf(item.chev) + 1 == item._layout.indexOf(item.plus)
        assert item._layout.indexOf(item.plus) + 1 == item._layout.indexOf(item.star)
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
        AppSettings(completed_in_panel=False).save(root / "settings.json")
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
        assert set(w._active_items) == {other.id}

        # 恢复父项时子项一起回来
        w.on_restore(parent.id)
        app.processEvents()
        assert [row.task.id for row in w._ordered_task_items()] == [
            other.id, parent.id, child.id,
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
        press_global = dragged.label.mapToGlobal(dragged.label.rect().center())
        press = QMouseEvent(
            QEvent.MouseButtonPress,
            QPointF(dragged.label.rect().center()),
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
        assert w._active_items == {}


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
        w.on_complete(parent.id)      # 父项完成会连带子项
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


def test_completed_panel_lists_each_task_and_marks_parent(app):
    """已完成面板逐条列出;子项标出上级,恢复子项时父项一起回来。"""
    with tempfile.TemporaryDirectory() as d:
        store, w, parent, child, other = _tree_window(Path(d))
        w.on_complete(parent.id)
        app.processEvents()
        w.toggle_completed()
        app.processEvents()

        # 父项和子项各占一行,子项标出它属于哪一组
        assert set(w.completed_panel._row_for) == {parent.id, child.id}
        parent_row = w.completed_panel._row_for[parent.id]
        child_row = w.completed_panel._row_for[child.id]
        assert parent_row.hint is None
        assert child_row.hint.text() == "↳ 本周"
        assert child_row.with_parent is True

        # 点子项恢复:父项作为容器一起回来,而不是把子项提升成顶层
        w.on_restore(child.id)
        app.processEvents()

        assert store.get(child.id).parent_id == parent.id
        assert [t.id for t in store.ordered_active()] == [other.id, parent.id, child.id]
        assert w.completed_panel._row_for == {}
        assert [r.task.id for r in w._ordered_task_items()] == [
            other.id, parent.id, child.id,
        ]


def test_completed_panel_restores_parent_group_from_parent_row(app):
    """点父项那一行恢复的是整组。"""
    with tempfile.TemporaryDirectory() as d:
        store, w, parent, child, other = _tree_window(Path(d))
        w.on_complete(parent.id)
        app.processEvents()

        w.on_restore(parent.id)
        app.processEvents()

        assert [t.id for t in store.ordered_active()] == [other.id, parent.id, child.id]
        assert w.completed_panel._row_for == {}


def test_completed_panel_marks_child_completed_alone(app):
    """单独完成的子项自己占一行,标出上级;恢复后回到原分组。"""
    from sticky_tasks.task_item import TEXT_MASK

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        parent = store.add("本周")
        child = store.add("写周报", parent_id=parent.id)
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        w.on_complete(child.id)          # 只完成子项,父项还在列表里
        app.processEvents()
        w.toggle_completed()
        app.processEvents()

        row = w.completed_panel._row_for[child.id]
        assert row.hint.text() == "↳ 本周"
        assert row.with_parent is False   # 上级还在列表里,无需连带恢复

        # 隐私模式:上级名称(含 tooltip)也要打码
        assert row.hint.toolTip() == "本周"
        w.set_text_hidden(True)
        assert row.hint.text() == f"↳ {TEXT_MASK}"
        assert row.hint.toolTip() == TEXT_MASK
        w.set_text_hidden(False)
        assert row.hint.text() == "↳ 本周"
        assert row.hint.toolTip() == "本周"

        w.on_restore(child.id)
        app.processEvents()
        assert [t.id for t in store.ordered_active()] == [parent.id, child.id]
        assert store.get(child.id).parent_id == parent.id


def test_completed_panel_defers_rows_until_expanded(app):
    """折叠时不建行(大列表下完成/恢复不卡),展开才补建并差量复用。"""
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
        assert w.completed_panel._row_for == {}
        assert len(w.completed_panel._pending_entries) == 1

        w.toggle_completed()
        app.processEvents()
        assert set(w.completed_panel._row_for) == {first.id}
        first_row = w.completed_panel._row_for[first.id]

        # 展开状态下再完成一条:未变的行原样复用,只为新任务建行
        w.on_complete(second.id)
        app.processEvents()
        assert w.completed_panel._row_for[first.id] is first_row
        assert set(w.completed_panel._row_for) == {first.id, second.id}
        w.close()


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
        press_global = dragged.label.mapToGlobal(dragged.label.rect().center())
        press = QMouseEvent(
            QEvent.MouseButtonPress,
            QPointF(dragged.label.rect().center()),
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
    """关闭"放入已完成栏"后,完成任务留在原位,点绿勾原地撤销。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        first = store.add("第一")
        second = store.add("第二")
        settings_path = root / "settings.json"
        AppSettings(completed_in_panel=False).save(settings_path)
        w = MainWindow(store, settings_path=settings_path)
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
        assert not w.footer_btn.isVisible()
        assert [
            t.id for t in store.ordered_active(include_completed=True)
        ] == [first.id, second.id]

        # 再点绿勾 = 原地撤销完成
        w.on_complete(first.id)
        app.processEvents()
        assert store.get(first.id).completed is False
        assert item.label.styleSheet() == ""
        assert [t.id for t in store.ordered_active()] == [first.id, second.id]


def test_completed_dot_muted_until_row_hover(app):
    """内联完成行:绿色对勾平时半透明,悬停整行时恢复实心。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("任务")
        settings_path = root / "settings.json"
        AppSettings(completed_in_panel=False).save(settings_path)
        w = MainWindow(store, settings_path=settings_path)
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
    """内联完成行按主题文字色降透明度;撤销后恢复主题原色。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        task = store.add("任务")
        settings_path = root / "settings.json"
        AppSettings(completed_in_panel=False).save(settings_path)
        w = MainWindow(store, settings_path=settings_path)
        w.show()
        app.processEvents()

        item = w._active_items[task.id]
        assert item.label.styleSheet() == ""

        w.on_complete(task.id)
        app.processEvents()
        base = w.theme.text_color
        css = item.label.styleSheet()
        assert f"rgba({base.red()},{base.green()},{base.blue()},120)" in css

        w.on_complete(task.id)
        app.processEvents()
        assert item.label.styleSheet() == ""
        w.close()


def test_completed_mode_toggle_resyncs_list(app):
    """设置开关切换后,完成项在"面板"和"主列表"之间迁移。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        first = store.add("第一")
        second = store.add("第二")
        settings_path = root / "settings.json"
        AppSettings(completed_in_panel=True).save(settings_path)
        w = MainWindow(store, settings_path=settings_path)
        w.show()
        app.processEvents()

        w.on_complete(first.id)
        app.processEvents()
        assert len(w._active_items) == 1
        assert w.footer_btn.isVisible()

        w.settings.completed_in_panel = False
        w._on_settings_changed()
        app.processEvents()
        assert set(w._active_items) == {first.id, second.id}
        assert not w.footer_btn.isVisible()
        assert w.completed_panel._row_for == {}

        w.settings.completed_in_panel = True
        w._on_settings_changed()
        app.processEvents()
        assert set(w._active_items) == {second.id}
        assert w.footer_btn.isVisible()
        # 面板折叠时只攒内容不建行;展开后才补建
        assert w.completed_panel._row_for == {}
        w.toggle_completed()
        app.processEvents()
        assert first.id in w.completed_panel._row_for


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
        AppSettings(completed_in_panel=False).save(settings_path)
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
    """设置齿轮固定贴窗口右下角:面板折叠/展开/内联完成模式下都不移动。"""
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
        w.toggle_completed()
        app.processEvents()
        assert w.completed_panel.isVisible()
        right, bottom = gear_margins()
        assert right <= 20 and bottom <= 20

        w.toggle_completed()
        w.settings.completed_in_panel = False
        w._sync_completed_mode()
        app.processEvents()
        assert not w.footer_btn.isVisible()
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


def test_friday_face_hidden_when_locked(app, monkeypatch):
    """锁定隐藏笑脸,解锁后回来;时钟图标不受影响。"""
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
        assert not w.friday_face.isVisible()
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
    monkeypatch.setattr(
        mw.QMessageBox, "question", lambda *a, **k: mw.QMessageBox.Yes,
    )
    QTest.mouseClick(w.import_btn, Qt.LeftButton)
    app.processEvents()

    tasks = store.ordered_active(include_completed=True)
    assert [t.text for t in tasks] == ["乙", "丙", "丁"]
    assert store.get(tasks[1].id).parent_id == tasks[0].id
    assert tasks[2].completed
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


def test_tab_key_adds_task_when_not_editing(app):
    """窗口有焦点且不在编辑时按 Tab 新建任务;编辑中 Tab 不新建。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        store = TaskStore(root / "tasks.json")
        store.add("已有")
        w = MainWindow(store, settings_path=root / "settings.json")
        w.show()
        app.processEvents()

        QTest.keyClick(app.focusWidget() or w, Qt.Key_Tab)
        app.processEvents()
        active = store.active_tasks()
        assert len(active) == 2
        new_item = w._active_items[active[-1].id]
        assert new_item.stack.currentIndex() == new_item._EDIT_PAGE

        # 编辑中按 Tab 只是普通输入(制表符),不会又新建一条
        new_item.start_edit()
        app.processEvents()
        QTest.keyClick(new_item.edit, Qt.Key_Tab)
        app.processEvents()
        assert len(store.active_tasks()) == 2

        # 锁定态 Tab 不生效
        new_item.edit.setPlainText("新任务")
        new_item._on_editing_finished()
        app.processEvents()
        w.set_locked(True)
        QTest.keyClick(w, Qt.Key_Tab)
        app.processEvents()
        assert len(store.active_tasks()) == 2
        w.close()


def test_add_page_switches_and_completed_panel_follows_page(app):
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
        assert w.footer_btn.text().startswith("已完成  1")
        # 面板折叠时不建行,展开后补建当前页的完成项
        assert w.completed_panel._row_for == {}
        w.toggle_completed()
        app.processEvents()
        assert set(w.completed_panel._row_for) == {second.id}

        # 回到第一页:列表与已完成统计各自独立
        QTest.mouseClick(w.prev_page_btn, Qt.LeftButton)
        app.processEvents()
        assert w.page_label.text() == "1/2"
        assert [i.task.text for i in w._active_items.values()] == ["第一页任务"]
        assert w.footer_btn.text().startswith("已完成  0")
        assert w.completed_panel._row_for == {}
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
        assert w.footer_btn.text().startswith("已完成  0")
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
        store.add_page()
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


def test_lock_hides_add_page_but_keeps_pager_usable(app):
    with tempfile.TemporaryDirectory() as d:
        store = TaskStore(Path(d) / "tasks.json")
        w = MainWindow(store)
        w.show()
        app.processEvents()
        QTest.mouseClick(w.add_page_btn, Qt.LeftButton)
        app.processEvents()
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
