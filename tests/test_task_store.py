"""TaskStore 数据层单元测试。"""

import json
from pathlib import Path

from sticky_tasks.task_store import TaskStore


def _group(store):
    """建一个"父项 + 两个子项"的结构,返回 (父, 子1, 子2)。"""
    parent = store.add("本周")
    first = store.add("写周报", parent_id=parent.id)
    second = store.add("回邮件", parent_id=parent.id)
    return parent, first, second


def test_add_and_get(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    t = store.add("买牛奶")
    assert t.text == "买牛奶"
    assert t.completed is False
    assert store.get(t.id) is t
    assert len(store.active_tasks()) == 1


def test_complete_moves_to_completed(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    t = store.add("任务")
    store.complete(t.id)
    assert t.completed is True
    assert store.active_tasks() == []
    assert len(store.completed_tasks()) == 1


def test_restore_moves_back_to_active(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    t = store.add("任务")
    store.complete(t.id)
    store.restore(t.id)
    assert t.completed is False
    assert len(store.active_tasks()) == 1
    assert store.completed_tasks() == []
    assert t.completed_at is None


def test_completed_tasks_are_newest_first_and_timestamp_persists(tmp_path):
    p = tmp_path / "tasks.json"
    store = TaskStore(p)
    older = store.add("先完成")
    newer = store.add("后完成")
    store.complete(older.id)
    older.completed_at = "2026-01-01T10:00:00"
    store.complete(newer.id)
    newer.completed_at = "2026-01-02T10:00:00"
    store.save()

    reloaded = TaskStore(p)
    assert [task.text for task in reloaded.completed_tasks()] == ["后完成", "先完成"]
    assert reloaded.get(newer.id).completed_at == "2026-01-02T10:00:00"


def test_old_json_without_completed_at_remains_compatible(tmp_path):
    p = tmp_path / "tasks.json"
    p.write_text(json.dumps([
        {"id": "old", "text": "旧任务", "completed": True,
         "created_at": "2025-01-01T00:00:00"},
    ]), encoding="utf-8")

    store = TaskStore(p)
    assert store.completed_tasks()[0].completed_at is None


def test_update_text(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    t = store.add("旧文本")
    store.update_text(t.id, "新文本")
    assert store.get(t.id).text == "新文本"


def test_apply_tree_layout_persists_and_preserves_history_slots(tmp_path):
    path = tmp_path / "tasks.json"
    store = TaskStore(path)
    first = store.add("第一")
    second = store.add("第二")
    third = store.add("第三")
    store.complete(second.id)

    assert store.apply_tree_layout([
        (third.id, 0), (first.id, 0),
    ]) is True
    # 已完成任务在原物理位置占位,活跃任务按新顺序填进剩下的槽位
    assert [task.id for task in store.tasks] == [third.id, second.id, first.id]

    loaded = TaskStore(path)
    assert [task.id for task in loaded.active_tasks()] == [third.id, first.id]


def test_delete(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    t = store.add("任务")
    store.delete(t.id)
    assert store.get(t.id) is t
    assert t.deleted is True
    assert store.active_tasks() == []
    assert store.history_tasks() == [t]


def test_deleted_task_can_be_restored_from_history(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    first = store.add("第一")
    second = store.add("第二")

    store.delete(first.id)
    restored = store.restore_many([first.id])

    assert restored == [first]
    assert [item.id for item in store.tasks] == [first.id, second.id]
    assert [item.id for item in store.active_tasks()] == [first.id, second.id]


def test_completed_tasks_do_not_enter_history(tmp_path):
    """已完成但仍显示在主列表的任务不算历史,删除后才进历史。"""
    store = TaskStore(tmp_path / "tasks.json")
    completed = store.add("已完成")
    deleted = store.add("已删除")

    store.complete(completed.id)
    store.delete(deleted.id)

    assert store.history_tasks() == [deleted]


def test_deleted_completed_task_enters_history(tmp_path):
    """完成后又被删除的任务仍进历史,恢复后回到未完成状态。"""
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("做完再删")
    store.complete(task.id)
    store.delete(task.id)

    assert store.history_tasks() == [task]
    store.restore_many([task.id])
    assert task.completed is False
    assert task.deleted is False


def test_history_can_be_permanently_deleted_in_batch(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    completed = store.add("已完成")
    deleted = store.add("已删除")
    active = store.add("保留")
    store.complete(completed.id)
    store.delete(deleted.id)

    removed = store.permanent_delete([deleted.id])

    assert [task.id for task in removed] == [deleted.id]
    assert store.tasks == [completed, active]


def test_deleted_state_persists_roundtrip(tmp_path):
    path = tmp_path / "tasks.json"
    store = TaskStore(path)
    task = store.add("历史任务")
    store.delete(task.id)

    reloaded = TaskStore(path)
    loaded = reloaded.get(task.id)
    assert loaded.deleted is True
    assert loaded.deleted_at is not None
    assert reloaded.history_tasks() == [loaded]


def test_persistence_roundtrip(tmp_path):
    p = tmp_path / "tasks.json"
    s1 = TaskStore(p)
    a = s1.add("任务A")
    s1.add("任务B")
    s1.complete(a.id)

    s2 = TaskStore(p)  # 重新加载
    assert len(s2.tasks) == 2
    assert {t.text for t in s2.tasks} == {"任务A", "任务B"}
    assert len(s2.active_tasks()) == 1
    assert len(s2.completed_tasks()) == 1


def test_empty_text_allowed(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    t = store.add("")
    assert t.text == ""
    assert store.get(t.id) is not None  # 空文本任务可以存在(UI 层负责删除)


def test_add_appends_top_task_at_page_end(tmp_path):
    """新增顶层任务落在当前页最末一条之后,已完成条目也在它上面。"""
    store = TaskStore(tmp_path / "tasks.json")
    first = store.add("第一")
    done = store.add("已完成")
    store.complete(done.id)

    latest = store.add("最新")

    assert [t.id for t in store.tasks] == [first.id, done.id, latest.id]
    assert [t.id for t in store.active_tasks(include_completed=True)] == [
        first.id, done.id, latest.id,
    ]


def test_add_appends_when_page_has_no_pending_task(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    done = store.add("已完成")
    store.complete(done.id)

    latest = store.add("最新")

    assert [t.id for t in store.tasks] == [done.id, latest.id]


def test_add_appends_after_last_page_task_group(tmp_path):
    """新任务追加在页内最后一条(含子项整组)之后,不再插到已完成前面。"""
    store = TaskStore(tmp_path / "tasks.json")
    parent = store.add("父")
    child = store.add("子", parent_id=parent.id)
    done = store.add("已完成")
    store.complete(done.id)

    latest = store.add("最新")

    assert [t.id for t in store.tasks] == [
        parent.id, child.id, done.id, latest.id,
    ]
    assert [t.id for t in store.ordered_active(True)] == [
        parent.id, child.id, done.id, latest.id,
    ]


def test_load_missing_file_is_empty(tmp_path):
    store = TaskStore(tmp_path / "does_not_exist.json")
    assert store.tasks == []


def test_load_corrupt_file_is_empty(tmp_path):
    p = tmp_path / "tasks.json"
    p.write_text("not valid json {{{", encoding="utf-8")
    store = TaskStore(p)
    assert store.tasks == []  # 损坏文件不崩溃
    assert store.load_warning is not None
    assert store.corrupt_backup_path is not None
    assert store.corrupt_backup_path.read_text(encoding="utf-8") == "not valid json {{{"
    assert not p.exists()

    # 后续保存使用新文件，不能覆盖唯一的损坏文件备份。
    store.add("恢复后的任务")
    assert p.exists()
    assert store.corrupt_backup_path.exists()


def test_load_skips_bad_records(tmp_path):
    p = tmp_path / "tasks.json"
    p.write_text(
        '[{"id": "1", "text": "好任务"}, {"no_id": "坏数据"}, {"id": "2", "text": "另一好"}]',
        encoding="utf-8",
    )
    store = TaskStore(p)
    assert len(store.tasks) == 2  # 跳过坏记录,保留好的


# ---- 层级(父项 / 子项)----

def test_task_defaults_to_top_level(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("顶层任务")
    assert task.parent_id is None
    assert task.level == 0
    assert task.collapsed is False


def test_add_child_attaches_to_parent(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)

    assert first.parent_id == parent.id
    assert second.parent_id == parent.id
    assert first.level == 1 and second.level == 1
    assert [t.id for t in store.ordered_active()] == [parent.id, first.id, second.id]
    assert [t.id for t in store.active_children(parent.id)] == [first.id, second.id]


def test_add_child_stops_at_two_levels(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)

    third = store.add("第三层", parent_id=first.id)   # first 自己已经是子项
    assert third.parent_id is None
    assert third.level == 0
    # 父项也不能被塞到别人下面
    other = store.add("新顶层")
    assert store.add("第四层", parent_id=parent.id).parent_id == parent.id
    assert other.parent_id is None


def test_add_child_expands_collapsed_parent(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)
    store.toggle_collapse(parent.id)
    assert parent.collapsed is True

    later = store.add("后加的", parent_id=parent.id)

    assert parent.collapsed is False   # 新建的子项要能立刻看见
    assert store.active_children(parent.id)[-1].id == later.id
    assert [t.id for t in store.ordered_active()] == [
        parent.id, first.id, second.id, later.id,
    ]


def test_tree_structure_survives_reload(tmp_path):
    path = tmp_path / "tasks.json"
    store = TaskStore(path)
    parent, first, second = _group(store)
    store.toggle_collapse(parent.id)

    loaded = TaskStore(path)
    assert loaded.get(first.id).parent_id == parent.id
    assert loaded.get(parent.id).collapsed is True
    assert [t.id for t in loaded.active_children(parent.id)] == [first.id, second.id]


def test_collapsed_parent_hides_children_from_visible_list(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)
    other = store.add("别的")

    assert [t.id for t in store.visible_active()] == [
        parent.id, first.id, second.id, other.id,
    ]
    store.toggle_collapse(parent.id)
    assert [t.id for t in store.visible_active()] == [parent.id, other.id]
    # 折叠只是显示层的事,数据顺序不变
    assert [t.id for t in store.ordered_active()] == [
        parent.id, first.id, second.id, other.id,
    ]


def test_completing_parent_completes_children(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)

    store.complete(parent.id)

    assert store.active_tasks() == []
    assert {t.id for t in store.completed_tasks()} == {
        parent.id, first.id, second.id,
    }
    assert len({t.completed_at for t in store.completed_tasks()}) == 1


def test_restoring_parent_restores_cascaded_children(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)
    store.complete(parent.id)

    store.restore(parent.id)

    assert [t.id for t in store.ordered_active()] == [
        parent.id, first.id, second.id,
    ]


def test_restore_keeps_child_completed_before_the_group(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)

    store.complete(first.id)          # 子项早就单独完成
    first.completed_at = "2026-01-01T09:00:00"
    store.save()
    store.complete(parent.id)         # 之后整组完成

    store.restore(parent.id)

    assert [t.id for t in store.active_tasks()] == [parent.id, second.id]
    assert store.get(first.id).completed is True


def test_deleting_parent_moves_children_to_history(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)
    other = store.add("保留")

    store.delete(parent.id)

    assert [t.id for t in store.active_tasks()] == [other.id]
    assert {t.id for t in store.history_tasks()} == {
        parent.id, first.id, second.id,
    }


def test_permanent_delete_removes_children_too(tmp_path):
    path = tmp_path / "tasks.json"
    store = TaskStore(path)
    parent, first, second = _group(store)
    other = store.add("保留")

    store.permanent_delete([parent.id])

    assert [t.id for t in store.tasks] == [other.id]
    assert TaskStore(path).get(first.id) is None


def test_restoring_child_brings_its_parent_along(tmp_path):
    """父项还在已完成里时,恢复子项要把父项一起带回来,而不是把子项提升成顶层。"""
    store = TaskStore(path := tmp_path / "tasks.json")
    parent, first, second = _group(store)
    store.complete(parent.id)

    store.restore(first.id)

    assert store.get(first.id).parent_id == parent.id
    assert [t.id for t in store.active_tasks()] == [parent.id, first.id]
    assert [t.id for t in store.completed_tasks()] == [second.id]
    # 落盘后父子关系不变
    assert TaskStore(path).get(first.id).parent_id == parent.id


def test_load_promotes_child_of_completed_parent(tmp_path):
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps([
        {"id": "p", "text": "父", "completed": True},
        {"id": "c", "text": "子", "parent_id": "p"},
        {"id": "x", "text": "孤儿", "parent_id": "missing"},
    ]), encoding="utf-8")

    store = TaskStore(path)

    assert store.get("c").parent_id is None
    assert store.get("x").parent_id is None


def test_load_drops_third_level(tmp_path):
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps([
        {"id": "a", "text": "一"},
        {"id": "b", "text": "二", "parent_id": "a"},
        {"id": "c", "text": "三", "parent_id": "b"},
    ]), encoding="utf-8")

    store = TaskStore(path)

    assert store.get("c").parent_id is None


def test_apply_tree_layout_derives_parents_from_levels(tmp_path):
    path = tmp_path / "tasks.json"
    store = TaskStore(path)
    first = store.add("第一")
    second = store.add("第二")
    third = store.add("第三")

    assert store.apply_tree_layout([
        (second.id, 0),
        (first.id, 1),
        (third.id, 1),
    ]) is True

    assert second.parent_id is None
    assert first.parent_id == second.id
    assert third.parent_id == second.id
    assert [t.id for t in store.ordered_active()] == [
        second.id, first.id, third.id,
    ]
    assert [t.id for t in TaskStore(path).ordered_active()] == [
        second.id, first.id, third.id,
    ]


def test_apply_tree_layout_rejects_unknown_ids(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    first = store.add("第一")
    assert store.apply_tree_layout([(first.id, 0), ("ghost", 0)]) is False


def test_apply_tree_layout_clears_stale_collapse(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)
    store.toggle_collapse(parent.id)
    assert parent.collapsed is True

    # 子项全部移走,父项不再是父项,折叠标记应失效
    store.apply_tree_layout([
        (parent.id, 0), (first.id, 0), (second.id, 0),
    ])

    assert parent.collapsed is False


def test_old_json_without_parent_id_still_loads(tmp_path):
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps([
        {"id": "old", "text": "旧任务", "created_at": "2025-01-01T00:00:00"},
    ]), encoding="utf-8")

    store = TaskStore(path)
    assert store.tasks[0].parent_id is None
    assert store.tasks[0].collapsed is False


def test_apply_tree_layout_keeps_parents_at_top_level(tmp_path):
    """带着子项的行不会被排成子项,否则会冒出第三层。"""
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)
    other = store.add("另一个")

    store.apply_tree_layout([
        (other.id, 0), (parent.id, 1), (first.id, 1), (second.id, 1),
    ])

    assert parent.parent_id is None
    assert first.parent_id == parent.id
    assert store.get(first.id).level == 1


def test_history_child_keeps_parent_link_after_reload(tmp_path):
    """历史项要能一直标出上级,重启后不能把这条线索洗掉。"""
    path = tmp_path / "tasks.json"
    store = TaskStore(path)
    parent, first, second = _group(store)

    store.complete(first.id)     # 子项先单独完成
    store.complete(parent.id)    # 之后整组完成

    loaded = TaskStore(path)
    assert loaded.get(first.id).parent_id == parent.id
    assert loaded.get(second.id).parent_id == parent.id

    # 但活跃子项挂在不可见的父项下仍要被提升,否则列表里根本看不到它
    orphan = TaskStore(tmp_path / "other.json")
    p = orphan.add("父项")
    c = orphan.add("子项", parent_id=p.id)
    orphan.complete(p.id)
    c.completed = False          # 人为造出"父项已完成、子项还活跃"
    c.completed_at = None
    orphan.save()

    reloaded = TaskStore(tmp_path / "other.json")
    assert reloaded.get(c.id).parent_id is None


def test_restoring_child_brings_parent_back(tmp_path):
    """点子项恢复:父项作为容器一起回来,兄弟项留在已完成里。"""
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)
    store.complete(parent.id)

    store.restore(first.id)

    assert [t.id for t in store.ordered_active()] == [parent.id, first.id]
    assert store.get(first.id).parent_id == parent.id
    assert [t.id for t in store.completed_tasks()] == [second.id]


def test_restoring_child_of_deleted_parent_brings_parent_back(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)
    store.delete(parent.id)

    store.restore(first.id)

    assert store.get(parent.id).deleted is False
    assert store.get(first.id).parent_id == parent.id
    assert [t.id for t in store.ordered_active()] == [parent.id, first.id]


def test_restoring_child_expands_collapsed_parent(tmp_path):
    """父项若处在折叠态,恢复子项后要展开,否则新回来的行根本看不见。"""
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)
    store.toggle_collapse(parent.id)
    store.complete(parent.id)

    store.restore(first.id)

    assert parent.collapsed is False
    assert first.id in [t.id for t in store.visible_active()]

def test_restore_many_brings_parent_and_keeps_link(tmp_path):
    """批量恢复子项时把上级一并带回;数组里子项排在父项前面也不会被提升成顶层。"""
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)
    store.complete(parent.id)

    # 人为把子项排到父项前面,模拟恢复/拖拽之后数组顺序被打乱
    store.tasks = [first, second, parent]
    store.save()

    restored = store.restore_many([first.id])

    assert {t.id for t in restored} == {parent.id, first.id}
    assert store.get(first.id).parent_id == parent.id
    assert [t.id for t in store.ordered_active()] == [parent.id, first.id]
    # 兄弟项没被选中,继续留在已完成里
    assert [t.id for t in store.completed_tasks()] == [second.id]


def test_ordered_active_can_include_completed(tmp_path):
    """内联完成模式:已完成任务仍按数组顺序出现在主列表数据里,默认查询不变。"""
    store = TaskStore(tmp_path / "tasks.json")
    first = store.add("第一")
    second = store.add("第二")
    third = store.add("第三")
    store.complete(second.id)

    assert [t.id for t in store.ordered_active()] == [first.id, third.id]
    assert [t.id for t in store.ordered_active(include_completed=True)] == [
        first.id, second.id, third.id,
    ]


def test_apply_tree_layout_can_move_completed_tasks(tmp_path):
    """include_completed=True 时完成项参与拖拽排序并落盘。"""
    path = tmp_path / "tasks.json"
    store = TaskStore(path)
    first = store.add("第一")
    second = store.add("第二")
    store.complete(first.id)

    assert store.apply_tree_layout([
        (second.id, 0),
        (first.id, 0),
    ], include_completed=True) is True

    assert [t.id for t in TaskStore(path).ordered_active(include_completed=True)] == [
        second.id, first.id,
    ]
    # 结算面板模式仍然只看活跃项
    assert [t.id for t in store.ordered_active()] == [second.id]


def test_apply_tree_layout_includes_completed_children(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    parent = store.add("父")
    child = store.add("子", parent_id=parent.id)
    store.complete(parent.id)

    rows = [(parent.id, 0), (child.id, 1)]
    assert store.apply_tree_layout(rows, include_completed=True) is True
    assert store.get(child.id).parent_id == parent.id


def test_toggle_collapse_includes_completed(tmp_path):
    """内联模式下已完成的父项仍可折叠它的子项。"""
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, _ = _group(store)
    store.complete(parent.id)

    assert store.toggle_collapse(parent.id) is None
    assert store.toggle_collapse(parent.id, include_completed=True) is True


def test_restore_keep_position(tmp_path):
    """内联模式撤销完成时原地恢复,不把任务挪到列表末尾。"""
    store = TaskStore(tmp_path / "tasks.json")
    first = store.add("第一")
    second = store.add("第二")
    third = store.add("第三")
    store.complete(second.id)

    store.restore(second.id, keep_position=True)

    assert [t.id for t in store.ordered_active()] == [
        first.id, second.id, third.id,
    ]


def test_task_star_persists_and_toggles(tmp_path):
    path = tmp_path / "tasks.json"
    store = TaskStore(path)
    task = store.add("重要任务")
    assert task.starred is False

    store.set_starred(task.id, True)
    assert TaskStore(path).get(task.id).starred is True

    store.set_starred(task.id, False)
    assert TaskStore(path).get(task.id).starred is False


def test_markdown_roundtrip_keeps_star(tmp_path):
    """导出时星标任务带 "⭐ " 前缀,重新加载后标记与文本都还原。"""
    from sticky_tasks.markdown_io import export_markdown, tasks_from_markdown

    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("重要任务")
    store.set_starred(task.id, True)

    text = export_markdown(store)
    assert "- [ ] ⭐ 重要任务" in text

    loaded = tasks_from_markdown(text)
    assert loaded[0].starred is True
    assert loaded[0].text == "重要任务"


def test_link_keyword_persists_without_touching_text(tmp_path):
    """关键词单独存储:默认空,设置后落盘,任务文本保持不变。"""
    path = tmp_path / "tasks.json"
    store = TaskStore(path)
    task = store.add(r"D:\资料\报告.md")
    assert task.link_keyword == ""

    store.set_link_keyword(task.id, "  报告 ")
    reloaded = TaskStore(path).get(task.id)
    assert reloaded.link_keyword == "报告"
    assert reloaded.text == r"D:\资料\报告.md"


def test_markdown_roundtrip_keeps_link_keyword(tmp_path):
    """带关键词的链接行导出为 "关键词 | 路径",导入后关键词与文本还原。"""
    from sticky_tasks.markdown_io import export_markdown, tasks_from_markdown

    store = TaskStore(tmp_path / "tasks.json")
    task = store.add(r"D:\资料\报告.md")
    store.set_link_keyword(task.id, "报告")

    text = export_markdown(store)
    assert "- [ ] 报告 | D:\\资料\\报告.md" in text

    loaded = tasks_from_markdown(text)
    assert loaded[0].text == r"D:\资料\报告.md"
    assert loaded[0].link_keyword == "报告"


def test_markdown_roundtrip_keeps_private_flag(tmp_path):
    """单条隐私导出带 🔒 前缀,导入后恢复隐藏状态;可与星标共存。"""
    from sticky_tasks.markdown_io import export_markdown, tasks_from_markdown

    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("私密事项")
    store.set_private(task.id, True)
    store.set_starred(task.id, True)

    text = export_markdown(store)
    assert "- [ ] ⭐ 🔒 私密事项" in text

    loaded = tasks_from_markdown(text)
    assert loaded[0].text == "私密事项"
    assert loaded[0].private is True
    assert loaded[0].starred is True


def test_link_private_roundtrip_in_json(tmp_path):
    """链接隐私单独持久化,与内容隐私互不影响。"""
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add(r"D:\资料\报告.md")
    store.set_link_private(task.id, True)

    loaded = TaskStore(tmp_path / "tasks.json").get(task.id)
    assert loaded.link_private is True
    assert loaded.private is False
    assert loaded.to_dict()["link_private"] is True


def test_markdown_keyword_only_splits_before_absolute_paths(tmp_path):
    """普通文本里出现的 "|" 不会被拆成关键词。"""
    from sticky_tasks.markdown_io import export_markdown, markdown_pages

    _, tasks = markdown_pages("- [ ] 计划 | 明天再说\n")
    assert tasks[0].text == "计划 | 明天再说"
    assert tasks[0].link_keyword == ""

    # 关键词只在链接行导出;普通文本即使存了关键词也不拼进正文
    store = TaskStore(tmp_path / "tasks.json")
    plain = store.add("买牛奶")
    store.set_link_keyword(plain.id, "废话")
    assert "- [ ] 买牛奶" in export_markdown(store)


def test_detail_page_flag_defaults_off_and_persists(tmp_path):
    """详情页标记默认关闭,显式开启/关闭都会落盘,旧数据加载后仍为关闭。"""
    path = tmp_path / "tasks.json"
    store = TaskStore(path)
    task = store.add("第一行\n第二行")
    assert task.detail_page is False

    store.set_detail_page(task.id, True)
    reloaded = TaskStore(path).get(task.id)
    assert reloaded.detail_page is True
    assert reloaded.to_dict()["detail_page"] is True
    assert reloaded.text == "第一行\n第二行"

    store.set_detail_page(task.id, False)
    assert TaskStore(path).get(task.id).detail_page is False

    path.write_text(
        json.dumps({"pages": ["p1"], "current_page": "p1", "tasks": [
            {"id": "old", "text": "旧任务", "page_id": "p1"},
        ]}, ensure_ascii=False),
        encoding="utf-8",
    )
    assert TaskStore(path).get("old").detail_page is False


def test_markdown_roundtrip_keeps_keyword_before_web_url(tmp_path):
    """网址链接行带关键词时同样导出 "关键词 | 网址",导入后还原。"""
    from sticky_tasks.markdown_io import export_markdown, tasks_from_markdown

    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("https://example.com/docs")
    store.set_link_keyword(task.id, "文档")

    text = export_markdown(store)
    assert "- [ ] 文档 | https://example.com/docs" in text

    loaded = tasks_from_markdown(text)
    assert loaded[0].text == "https://example.com/docs"
    assert loaded[0].link_keyword == "文档"


def test_markdown_export_import_roundtrip(tmp_path):
    """导出带日期和复选框;再导入后文字、层级、完成状态保持。"""
    from datetime import datetime

    from sticky_tasks.markdown_io import export_markdown, tasks_from_markdown

    store = TaskStore(tmp_path / "tasks.json")
    parent = store.add("买牛奶")
    store.add("全脂", parent_id=parent.id)
    done_parent = store.add("交水电费")
    store.complete(done_parent.id)
    store.add("写周报")

    text = export_markdown(store, now=datetime(2026, 12, 3, 9, 5))
    assert "2026-12-03" in text
    assert "- [ ] 买牛奶" in text
    assert "  - [ ] 全脂" in text
    assert "- [x] 交水电费" in text

    store.replace_tasks(tasks_from_markdown(text))
    reloaded = store.ordered_active(include_completed=True)
    assert [t.text for t in reloaded] == ["买牛奶", "全脂", "写周报", "交水电费"]
    assert store.get(reloaded[1].id).parent_id == reloaded[0].id
    assert reloaded[3].completed and not reloaded[3].deleted


def test_markdown_import_tolerates_noise_and_flattens_extra_depth(tmp_path):
    text = (
        "# 随手写的标题\n"
        "一些说明文字\n"
        "- [ ] 完成事项\n"
        "  - [ ] 二级\n"
        "    - [ ] 三级\n"
        "* [X] 星号也行\n"
        "- [ ]   \n"
    )
    from sticky_tasks.markdown_io import tasks_from_markdown

    tasks = tasks_from_markdown(text)
    assert [t.text for t in tasks] == ["完成事项", "二级", "三级", "星号也行"]
    assert tasks[3].completed is True

    store = TaskStore(tmp_path / "tasks.json")
    store.replace_tasks(tasks)
    # 只支持两层:更深的缩进会被收成同一层的子项,不会出现第三层
    assert store.get(tasks[2].id).parent_id == tasks[0].id
    assert store.get(tasks[1].id).parent_id == tasks[0].id


# ---- 多页 ----
def test_new_store_has_one_page_and_tasks_join_it(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    assert len(store.pages) == 1
    assert store.current_page == store.pages[0]

    task = store.add("任务")
    assert task.page_id == store.pages[0]


def test_legacy_task_list_migrates_to_first_page(tmp_path):
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps([
        {"id": "t1", "text": "旧任务"},
        {"id": "t2", "text": "旧完成", "completed": True},
    ]), encoding="utf-8")

    store = TaskStore(path)
    assert len(store.pages) == 1
    assert store.current_page == store.pages[0]
    assert all(t.page_id == store.pages[0] for t in store.tasks)

    store.save()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["pages"] == store.pages
    assert data["current_page"] == store.current_page


def test_pages_and_current_page_persist_roundtrip(tmp_path):
    path = tmp_path / "tasks.json"
    store = TaskStore(path)
    page_two = store.add_page()
    task = store.add("第二页任务")

    reloaded = TaskStore(path)
    assert reloaded.pages == store.pages
    assert reloaded.current_page == page_two
    assert reloaded.get(task.id).page_id == page_two


def test_page_queries_are_independent(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    page_one = store.current_page_id
    store.add("甲")
    done = store.add("乙")
    store.complete(done.id)

    page_two = store.add_page()
    store.add("丙")

    assert [t.text for t in store.ordered_active(page_id=page_one)] == ["甲"]
    assert [t.text for t in store.ordered_active(page_id=page_two)] == ["丙"]
    assert len(store.ordered_active()) == 2          # None = 所有页
    assert [t.text for t in store.completed_tasks(page_id=page_one)] == ["乙"]
    assert store.completed_tasks(page_id=page_two) == []


def test_child_added_while_on_other_page_follows_parent_page(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    page_one = store.current_page_id
    parent = store.add("父项")
    store.add_page()

    child = store.add("子项", parent_id=parent.id)
    assert child.page_id == page_one


def test_delete_page_moves_tasks_to_history_and_switches(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    page_one = store.current_page_id
    store.add("甲")
    page_two = store.add_page()
    pending = store.add("乙")
    done = store.add("乙完成")
    store.complete(done.id)

    assert store.delete_page() is True
    assert page_two not in store.pages
    assert store.current_page_id == page_one
    assert store.get(pending.id).deleted
    assert store.get(done.id).deleted
    assert [t.text for t in store.ordered_active()] == ["甲"]
    assert store.delete_page() is False              # 最后一页不能删


def test_page_is_empty_counts_completed_but_not_deleted(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    page_one = store.current_page_id
    store.add("甲")
    store.add_page()
    assert store.page_is_empty()                  # 新页还没有任务
    done = store.add("乙")
    store.complete(done.id)
    assert not store.page_is_empty()              # 已完成仍算内容
    store.delete(done.id)                         # 软删除进历史
    assert store.page_is_empty()

    assert store.remove_page() is True
    assert store.pages == [page_one]
    assert store.current_page_id == page_one
    assert store.remove_page() is False           # 最后一页不能删


def test_restore_after_page_deleted_lands_on_current_page(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    page_one = store.current_page_id
    store.add("甲")
    page_two = store.add_page()
    task = store.add("乙")
    store.delete_page(page_two)

    store.restore(task.id)
    assert task.page_id == page_one
    assert [t.text for t in store.ordered_active()] == ["甲", "乙"]


# ---- Markdown 多页 ----
def test_markdown_multipage_roundtrip_keeps_pages_and_empty_page(tmp_path):
    from datetime import datetime

    from sticky_tasks.markdown_io import export_markdown, markdown_pages

    store = TaskStore(tmp_path / "tasks.json")
    store.add("第一页任务")
    store.add_page()
    store.add("第二页任务")
    store.add_page()                                 # 空页也要留住

    text = export_markdown(store, now=datetime(2026, 12, 3, 9, 5))
    assert "## 第 1 页" in text
    assert "## 第 2 页" in text
    assert "## 第 3 页" in text

    pages, tasks = markdown_pages(text)
    imported = TaskStore(tmp_path / "imported.json")
    imported.replace_tasks(tasks, pages)

    assert len(imported.pages) == 3
    texts = lambda page: [t.text for t in imported.ordered_active(page_id=page)]
    assert texts(imported.pages[0]) == ["第一页任务"]
    assert texts(imported.pages[1]) == ["第二页任务"]
    assert imported.ordered_active(page_id=imported.pages[2]) == []


def test_append_pages_keeps_existing_tasks_and_history(tmp_path):
    """导入到新页面只追加页和任务,现有任务与历史保持不变。"""
    from sticky_tasks.markdown_io import markdown_pages

    store = TaskStore(tmp_path / "tasks.json")
    keep = store.add("保留")
    gone = store.add("历史")
    store.delete(gone.id)
    old_page = store.current_page_id

    pages, tasks = markdown_pages(
        "## 第 1 页\n- [ ] 导入甲\n\n## 第 2 页\n- [ ] 导入乙\n")
    store.append_pages(tasks, pages)

    assert store.get(keep.id) is not None
    assert store.get(gone.id).deleted is True
    assert store.pages == [old_page, *pages]
    assert store.current_page_id == pages[0]
    assert [
        t.text for t in store.ordered_active(page_id=pages[0])
    ] == ["导入甲"]
    assert [
        t.text for t in store.ordered_active(page_id=pages[1])
    ] == ["导入乙"]


def test_markdown_heading_numbers_define_page_order():
    from sticky_tasks.markdown_io import markdown_pages

    text = (
        "- [ ] 无标题任务\n"
        "## 第 3 页\n"
        "- [ ] 第三页任务\n"
        "## Page 2\n"
        "- [ ] 第二页任务\n"
    )
    pages, tasks = markdown_pages(text)
    assert len(pages) == 3
    assert tasks[0].page_id == pages[0]
    assert tasks[1].page_id == pages[2]
    assert tasks[2].page_id == pages[1]


def test_markdown_legacy_file_imports_into_single_page():
    from sticky_tasks.markdown_io import markdown_pages

    pages, tasks = markdown_pages("- [ ] 甲\n  - [ ] 乙\n")
    assert len(pages) == 1
    assert all(task.page_id == pages[0] for task in tasks)


def test_markdown_indent_does_not_cross_page_boundary():
    from sticky_tasks.markdown_io import markdown_pages

    pages, tasks = markdown_pages("- [ ] 甲\n## 第 2 页\n  - [ ] 乙\n")
    assert tasks[1].page_id == pages[1]
    assert tasks[1].parent_id is None


# ---- 关注态 ----
def test_attention_persists_and_clears_on_complete(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("等别人确认")
    store.set_attention(task.id, True)
    assert store.get(task.id).attention is True

    reloaded = TaskStore(tmp_path / "tasks.json")
    assert reloaded.get(task.id).attention is True

    reloaded.complete(task.id)
    done = reloaded.get(task.id)
    assert done.completed is True
    assert done.attention is False


def test_attention_rejected_on_completed_and_cleared_on_restore(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("甲")
    store.complete(task.id)
    store.set_attention(task.id, True)
    assert store.get(task.id).attention is False   # 完成后不接受关注标记

    store.restore(task.id)
    assert store.get(task.id).attention is False


def test_markdown_attention_marker_roundtrip(tmp_path):
    from datetime import datetime

    from sticky_tasks.markdown_io import export_markdown, markdown_pages

    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("需要他人处理")
    store.set_attention(task.id, True)
    store.add("普通任务")

    text = export_markdown(store, now=datetime(2026, 12, 3, 9, 5))
    assert "- [!] 需要他人处理" in text
    assert "- [ ] 普通任务" in text

    pages, tasks = markdown_pages(text)
    by_text = {task.text: task for task in tasks}
    assert by_text["需要他人处理"].attention is True
    assert by_text["需要他人处理"].completed is False
    assert by_text["普通任务"].attention is False

# ---- 截图 ----
def _store_with_images(tmp_path, count=1):
    store = TaskStore(tmp_path / "tasks.json")
    task = store.add("带图任务")
    for index in range(count):
        assert store.append_image(task.id, b"png-%d" % index) is True
    return store, task


def test_append_image_writes_files_and_persists(tmp_path):
    path = tmp_path / "tasks.json"
    store, task = _store_with_images(tmp_path, 2)

    files = store.image_files(store.get(task.id))
    assert len(files) == 2
    assert all(p.is_file() for _, p in files)
    assert [rel for rel, _ in files] == store.get(task.id).images
    assert all(
        rel.startswith(f"images/{task.id}/") for rel, _ in files
    )

    reloaded = TaskStore(path).get(task.id)
    assert reloaded.images == store.get(task.id).images


def test_append_image_rejects_unknown_task_and_empty_data(tmp_path):
    store, task = _store_with_images(tmp_path)
    before = list(task.images)

    assert store.append_image("missing", b"data") is False
    assert store.append_image(task.id, b"") is False
    assert task.images == before


def test_append_image_stops_at_limit(tmp_path):
    from sticky_tasks.task_store import MAX_IMAGES

    store, task = _store_with_images(tmp_path, MAX_IMAGES)
    assert len(task.images) == MAX_IMAGES
    assert store.append_image(task.id, b"extra") is False
    assert len(task.images) == MAX_IMAGES


def test_images_survive_soft_delete_and_restore(tmp_path):
    store, task = _store_with_images(tmp_path, 2)
    files = [path for _, path in store.image_files(task)]

    store.delete(task.id)
    assert all(path.is_file() for path in files)   # 历史里还要能恢复

    store.restore(task.id)
    assert [path for _, path in store.image_files(task)] == files


def test_permanent_delete_removes_image_dirs(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    parent, first, second = _group(store)
    assert store.append_image(parent.id, b"parent") is True
    assert store.append_image(first.id, b"child") is True
    dirs = {
        path.parent
        for task in (parent, first)
        for _, path in store.image_files(task)
    }

    store.permanent_delete([parent.id])

    assert all(not path.exists() for path in dirs)


def test_remove_image_removes_one_and_keeps_dir_for_others(tmp_path):
    store, task = _store_with_images(tmp_path, 2)
    first_rel, first_path = store.image_files(task)[0]
    _, second_path = store.image_files(task)[1]
    expected = [rel for rel in task.images if rel != first_rel]

    assert store.remove_image(task.id, first_rel) is True

    assert not first_path.exists()
    assert second_path.is_file()
    assert task.images == expected
    assert store.remove_image(task.id, first_rel) is False


def test_clear_images_removes_files_and_dir(tmp_path):
    store, task = _store_with_images(tmp_path, 3)
    files = [path for _, path in store.image_files(task)]
    image_dir = files[0].parent

    assert store.clear_images(task.id) is True

    assert task.images == []
    assert not image_dir.exists()
    assert TaskStore(tmp_path / "tasks.json").get(task.id).images == []


def test_image_files_skip_missing_files(tmp_path):
    store, task = _store_with_images(tmp_path, 2)
    rel, path = store.image_files(task)[0]
    Path(path).unlink()

    remaining = store.image_files(task)
    assert [item[0] for item in remaining] == [
        item for item in task.images if item != rel
    ]


def test_legacy_single_image_field_migrates_to_list(tmp_path):
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps([
        {"id": "t1", "text": "旧图", "image": "images/t1.png"},
    ]), encoding="utf-8")

    store = TaskStore(path)
    assert store.get("t1").images == ["images/t1.png"]

    store.save()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["tasks"][0]["images"] == ["images/t1.png"]


def test_replace_tasks_cleans_images_not_kept(tmp_path):
    store, gone = _store_with_images(tmp_path)
    gone_dir = Path(store.image_files(gone)[0][1]).parent

    kept = store.add("沿用")
    assert store.append_image(kept.id, b"png") is True
    kept_file = Path(store.image_files(kept)[0][1])

    store.replace_tasks([kept])

    assert not gone_dir.exists()
    assert kept_file.is_file()


def test_image_path_outside_data_dir_is_rejected(tmp_path):
    store, task = _store_with_images(tmp_path)
    assert store._image_abs("../escape.png") is None
    assert store._image_abs(task.images[0]) is not None
