"""数据层:任务模型与 JSON 持久化。

不依赖任何 Qt UI,可单独单元测试。

层级用"扁平存储 + parent_id"表达:任务仍是一条条排在一维数组里,
父项与子项的先后关系由数组顺序决定(父项后紧跟它的子项)。
这样既能保住既有的简单存储格式,又能支持一层分组。

多页:pages 记录页的顺序,任务用 page_id 归属某页;每页是独立的
一组先后顺序,翻页时只看本页。旧版(纯任务数组)文件加载时整体
归入第 1 页,保存时自动升级为新格式。
"""

from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from .json_io import atomic_write_text

# 最多两层:顶层任务 + 一层子任务。再深在窄便签里排版会挤成一团。
MAX_DEPTH = 2

IMAGE_DIR_NAME = "images"  # 截图目录,与 tasks.json 同级
MAX_IMAGES = 9             # 每个任务最多保存的截图张数


def _unlink_quietly(path):
    """删除附属文件;不存在或没权限都不抛,不能因此影响任务数据。"""
    try:
        Path(path).unlink()
    except OSError:
        pass


def _rmtree_quietly(path):
    """删除任务自己的截图目录;失败不抛,数据文件写入不受影响。"""
    try:
        shutil.rmtree(path, ignore_errors=True)
    except OSError:
        pass


class Task:
    """单个任务。"""

    def __init__(
        self, id, text, completed=False, created_at=None, completed_at=None,
        deleted=False, deleted_at=None, parent_id=None, collapsed=False,
        page_id=None, starred=False, attention=False,
        link_keyword="", private=False, link_private=False,
        images=None, image="", detail_page=False,
    ):
        self.id = id
        self.text = text
        self.completed = completed
        self.created_at = created_at or datetime.now().isoformat()
        self.completed_at = completed_at
        self.deleted = deleted
        self.deleted_at = deleted_at
        self.parent_id = parent_id or None   # 上级任务 id;None 表示顶层
        self.collapsed = bool(collapsed)     # 是否折叠子项(仅对父项有意义)
        self.page_id = page_id or ""         # 所属页 id;空 = 加载时归入第一页
        self.starred = bool(starred)         # 星标(重要标记)
        self.attention = bool(attention)     # 关注标记:未完成但要留意
        self.link_keyword = link_keyword or ""  # 链接行的自定义关键词(仅展示)
        self.private = bool(private)         # 单条隐私:内容以掩码展示,不影响其他任务
        self.link_private = bool(link_private)  # 链接隐私:只收起链接入口,文字照常展示
        self.detail_page = bool(detail_page)   # 显式详情页:列表只显示首行摘要
        self.images = list(images or [])     # 截图相对路径列表,按粘贴顺序
        if not self.images and image:
            self.images = [image]            # 旧版单图字段迁移成一项

    def to_dict(self):
        return {
            "id": self.id,
            "text": self.text,
            "completed": self.completed,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "deleted": self.deleted,
            "deleted_at": self.deleted_at,
            "parent_id": self.parent_id,
            "collapsed": self.collapsed,
            "page_id": self.page_id,
            "starred": self.starred,
            "attention": self.attention,
            "link_keyword": self.link_keyword,
            "private": self.private,
            "link_private": self.link_private,
            "detail_page": self.detail_page,
            "images": list(self.images),
        }

    @classmethod
    def from_dict(cls, d):
        raw_images = d.get("images")
        if not isinstance(raw_images, list):
            raw_images = [d["image"]] if d.get("image") else []
        images = [
            p for p in raw_images if isinstance(p, str) and p.strip()
        ]
        return cls(
            id=d["id"],
            text=d.get("text", ""),
            completed=d.get("completed", False),
            created_at=d.get("created_at"),
            completed_at=d.get("completed_at"),
            deleted=d.get("deleted", False),
            deleted_at=d.get("deleted_at"),
            parent_id=d.get("parent_id"),
            collapsed=d.get("collapsed", False),
            page_id=d.get("page_id") or "",
            starred=d.get("starred", False),
            attention=d.get("attention", False),
            link_keyword=d.get("link_keyword") or "",
            private=d.get("private", False),
            link_private=d.get("link_private", False),
            detail_page=d.get("detail_page", False),
            images=images,
        )

    @property
    def level(self):
        """0 = 顶层,1 = 子项。层级由 parent_id 推导,不单独存储。"""
        return 1 if self.parent_id else 0


class TaskStore:
    """任务存储:增删、完成、恢复、层级调整、JSON 保存/加载。"""

    def __init__(self, path):
        self.path = Path(path)
        self.tasks = []
        self.pages = []          # 页 id 顺序;至少一页
        self.current_page = None # 当前页 id;UI 切页时更新并持久化
        self.load_warning = None
        self.corrupt_backup_path = None
        self.load()

    # ---- 持久化 ----
    def load(self):
        self.tasks = []
        self.pages = []
        self.current_page = None
        self.load_warning = None
        self.corrupt_backup_path = None
        if not self.path.exists():
            self._normalize_pages()
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except OSError as exc:
            self.load_warning = f"任务文件读取失败：{exc}"
            self._normalize_pages()
            return
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._quarantine_corrupt_file(f"任务文件无法解析：{exc}")
            self._normalize_pages()
            return
        if isinstance(data, list):
            # 旧版格式:纯任务数组,整体归入第 1 页
            self._load_tasks(data)
            self._normalize_pages()
            return
        if not isinstance(data, dict):
            self._quarantine_corrupt_file("任务文件格式错误：顶层必须是列表或对象")
            self._normalize_pages()
            return
        raw_tasks = data.get("tasks")
        if not isinstance(raw_tasks, list):
            self._quarantine_corrupt_file("任务文件格式错误：tasks 必须是列表")
            self._normalize_pages()
            return
        raw_pages = data.get("pages")
        if isinstance(raw_pages, list):
            self.pages = [p for p in raw_pages if isinstance(p, str) and p]
        if isinstance(data.get("current_page"), str):
            self.current_page = data["current_page"]
        self._load_tasks(raw_tasks)
        self._normalize_pages()

    def _load_tasks(self, data):
        for d in data:
            try:
                self.tasks.append(Task.from_dict(d))
            except (KeyError, TypeError, AttributeError):
                continue  # 跳过单条坏数据
        self._normalize_tree()

    def save(self):
        atomic_write_text(
            self.path,
            json.dumps(
                {
                    "pages": self.pages,
                    "current_page": self.current_page,
                    "tasks": [t.to_dict() for t in self.tasks],
                },
                ensure_ascii=False,
                indent=2,
            ),
        )

    def _normalize_pages(self):
        """保证:至少一页、页 id 不重复、任务都归属现有页、当前页合法。"""
        unique = []
        for page_id in self.pages:
            if page_id and page_id not in unique:
                unique.append(page_id)
        lost = [t for t in self.tasks if t.page_id not in unique]
        if not unique:
            unique.append(str(uuid.uuid4()))
        for task in lost:
            task.page_id = unique[0]
        self.pages = unique
        if self.current_page not in self.pages:
            self.current_page = self.pages[0]

    def _quarantine_corrupt_file(self, reason):
        """把损坏文件移走，避免后续保存覆盖唯一的可恢复副本。"""
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = self.path.with_name(f"{self.path.name}.corrupt-{stamp}")
        try:
            os.replace(self.path, backup)
        except OSError as exc:
            self.load_warning = f"{reason}；损坏文件备份失败：{exc}"
            return
        self.corrupt_backup_path = backup
        self.load_warning = f"{reason}；原文件已备份到：{backup}"

    # ---- 查询 ----
    def get(self, task_id):
        for t in self.tasks:
            if t.id == task_id:
                return t
        return None

    @staticmethod
    def _is_active(task):
        return not task.completed and not task.deleted

    @staticmethod
    def _is_displayed(task, include_completed=False):
        return not task.deleted and (include_completed or not task.completed)

    def active_tasks(self, include_completed=False, page_id=None):
        """列表展示的任务;include_completed 时已完成任务也留在主列表里。

        page_id 给出时只返回该页的任务(None = 全部页)。
        """
        return [
            t for t in self.tasks
            if self._is_displayed(t, include_completed)
            and (page_id is None or t.page_id == page_id)
        ]

    def completed_tasks(self, page_id=None):
        tasks = [
            t for t in self.tasks
            if t.completed and not t.deleted
            and (page_id is None or t.page_id == page_id)
        ]
        return sorted(
            tasks,
            key=lambda t: t.completed_at or t.created_at or "",
            reverse=True,
        )

    def history_tasks(self):
        """返回已删除的任务,最近删除的排在前面。

        已完成但仍留在主列表里的任务不算历史;只有删除才进历史。
        """
        tasks = [t for t in self.tasks if t.deleted]
        return sorted(
            tasks,
            key=lambda t: t.deleted_at or t.completed_at or t.created_at or "",
            reverse=True,
        )

    # ---- 页 ----
    @property
    def current_page_id(self):
        return self.current_page or (self.pages[0] if self.pages else "")

    def page_index(self, page_id=None):
        page_id = page_id or self.current_page_id
        try:
            return self.pages.index(page_id)
        except ValueError:
            return 0

    def set_current_page(self, page_id):
        if page_id in self.pages and page_id != self.current_page:
            self.current_page = page_id
            self.save()

    def add_page(self):
        """在末尾新建一页并切过去,返回新页 id。"""
        page_id = str(uuid.uuid4())
        self.pages.append(page_id)
        self.current_page = page_id
        self.save()
        return page_id

    def delete_page(self, page_id=None):
        """删除一页:页内任务(含已完成)移入历史记录,切到相邻页。

        只软删除,历史窗口里还能恢复;恢复时若原页已不存在,归入当前页。
        """
        page_id = page_id or self.current_page_id
        if page_id not in self.pages or len(self.pages) <= 1:
            return False
        index = self.pages.index(page_id)
        stamp = datetime.now().isoformat()
        for task in self.tasks:
            if task.page_id != page_id or task.deleted:
                continue
            task.deleted = True
            task.deleted_at = stamp
        del self.pages[index]
        self.current_page = self.pages[min(index, len(self.pages) - 1)]
        self.save()
        return True

    def page_is_empty(self, page_id=None):
        """页内没有未删除的任务(含已完成/关注)就算空;已进历史的已删任务不算内容。"""
        page_id = page_id or self.current_page_id
        return not any(
            task.page_id == page_id and not task.deleted for task in self.tasks
        )

    def remove_page(self, page_id=None):
        """静默移除一页,不产生历史;只给自动清理空页用,始终至少保留一页。"""
        page_id = page_id or self.current_page_id
        if page_id not in self.pages or len(self.pages) <= 1:
            return False
        index = self.pages.index(page_id)
        del self.pages[index]
        if self.current_page == page_id:
            self.current_page = self.pages[min(index, len(self.pages) - 1)]
        self.save()
        return True

    def _ensure_task_page(self, task):
        """原页被删后从历史恢复的任务,落到当前页,否则会变成看不见的孤儿。"""
        if task.page_id not in self.pages:
            task.page_id = self.current_page_id

    # ---- 层级 ----
    def children_of(self, task_id):
        return [t for t in self.tasks if t.parent_id == task_id]

    def active_children(self, task_id):
        return [t for t in self.children_of(task_id) if self._is_active(t)]

    def displayed_children(self, task_id, include_completed=False):
        """主列表里可见的子项;内联完成模式下已完成的子项也算。"""
        return [
            t for t in self.children_of(task_id)
            if self._is_displayed(t, include_completed)
        ]

    def descendants(self, task_id, _seen=None):
        """所有下级任务(含已完成/已删除),带环保护。"""
        seen = _seen if _seen is not None else {task_id}
        found = []
        for child in self.children_of(task_id):
            if child.id in seen:
                continue
            seen.add(child.id)
            found.append(child)
            found.extend(self.descendants(child.id, seen))
        return found

    def _tree_order(self, tasks):
        """把一维数组排成树序:每个父项后面紧跟它的子项。"""
        by_parent = {}
        tops = []
        for task in tasks:
            if task.parent_id:
                by_parent.setdefault(task.parent_id, []).append(task)
            else:
                tops.append(task)
        ordered = []
        for top in tops:
            ordered.append(top)
            ordered.extend(by_parent.get(top.id, ()))
        known = {task.id for task in ordered}
        # 父项不在本次集合里的子项(理论上升级后不会出现):按顶层处理,避免丢行
        ordered.extend(task for task in tasks if task.id not in known)
        return ordered

    def ordered_active(self, include_completed=False, page_id=None):
        """全部展示任务,树序(含折叠父项下的子项)。"""
        return self._tree_order(self.active_tasks(include_completed, page_id))

    def visible_active(self, include_completed=False, page_id=None):
        """列表中真正可见的任务:折叠父项下的子项被跳过。"""
        visible = []
        for task in self.ordered_active(include_completed, page_id):
            parent = self.get(task.parent_id) if task.parent_id else None
            if parent is not None and parent.collapsed:
                continue
            visible.append(task)
        return visible

    def _depth(self, task):
        """任务在自己的分支里所处的层数(顶层 = 1),带环保护。"""
        depth = 1
        seen = {task.id}
        parent = self.get(task.parent_id) if task.parent_id else None
        while parent is not None and parent.id not in seen:
            depth += 1
            seen.add(parent.id)
            parent = self.get(parent.parent_id) if parent.parent_id else None
        return depth

    def _normalize_tree(self):
        """修正非法父子关系:父项不存在、层级超限、活跃子项挂在不可见的父项下。

        子项挂在已完成/已删除的父项下会变成"看不见的孤儿",这种必须提升为顶层;
        但历史项(自己已完成/已删除)本来就平铺展示,保留 parent_id 才能在历史窗口里
        标出它属于哪条任务,所以不拆。
        """
        by_id = {task.id: task for task in self.tasks}
        for task in self.tasks:
            parent = by_id.get(task.parent_id) if task.parent_id else None
            if parent is None or parent is task:
                task.parent_id = None
                continue
            if self._depth(task) > MAX_DEPTH:
                task.parent_id = None
                continue
            if self._is_active(task) and not self._is_active(parent):
                task.parent_id = None

    def _promote_if_orphaned(self, task):
        """父项不存在或不在活跃列表时,把任务提升为顶层。"""
        if not task.parent_id:
            return
        parent = self.get(task.parent_id)
        if parent is None or not self._is_active(parent):
            task.parent_id = None

    def toggle_collapse(self, task_id, include_completed=False):
        task = self.get(task_id)
        if task is None or not self.displayed_children(task_id, include_completed):
            return None
        task.collapsed = not task.collapsed
        self.save()
        return task.collapsed

    def apply_tree_layout(self, rows, include_completed=False, page_id=None):
        """按 [(task_id, level)] 重排任务并重设父子关系。

        层级 1 的任务挂到它前面最近的顶层任务下(因此数组顺序即树序)。
        用于拖拽后的整体落盘,避免逐条改父子关系时出现中间态。
        include_completed 为 True 时,留在主列表里的已完成任务也参与排序;
        page_id 给出时只重排该页,其余页的任务保持原位。
        """
        displayed = self.active_tasks(include_completed, page_id)
        active = {t.id: t for t in displayed}
        ordered_ids = [task_id for task_id, _ in rows]
        if len(ordered_ids) != len(active) or set(ordered_ids) != set(active):
            return False

        has_children = {task.parent_id for task in displayed if task.parent_id}
        resolved = []
        last_top = None
        for task_id, level in rows:
            parent_id = None
            # 自己带着子项的行不能再变成子项,否则就成了第三层
            if level >= 1 and last_top is not None and task_id not in has_children:
                parent_id = last_top
            if parent_id is None:
                last_top = task_id
            resolved.append((active[task_id], parent_id))

        # 只剩顶层行的任务不能再假装有子项,否则新子项一进来就"凭空折叠"
        parents = {parent_id for _, parent_id in resolved if parent_id}
        reordered = iter(task for task, _ in resolved)
        self.tasks = [
            next(reordered) if task.id in active else task
            for task in self.tasks
        ]
        for task, parent_id in resolved:
            task.parent_id = parent_id
            if task.collapsed and task.id not in parents:
                task.collapsed = False
        self.save()
        return True

    # ---- 变更 ----
    def add(self, text="", parent_id=None, page_id=None):
        parent = self.get(parent_id) if parent_id else None
        if parent is None or not self._is_active(parent) or parent.parent_id:
            parent_id = None
        else:
            parent.collapsed = False    # 新子项要能立刻看见
            page_id = parent.page_id
        if page_id is None:
            page_id = self.current_page_id
        task = Task(id=str(uuid.uuid4()), text=text, parent_id=parent_id, page_id=page_id)
        if parent_id is None:
            # 新顶层任务追加到当前页所有条目之后,紧挨列表最下方那条
            index = len(self.tasks)
            for i, other in enumerate(self.tasks):
                if other.page_id == page_id:
                    index = i + 1
            self.tasks.insert(index, task)
        else:
            self.tasks.append(task)
        self.save()
        return task

    def update_text(self, task_id, text):
        t = self.get(task_id)
        if t is not None:
            t.text = text
            self.save()

    def set_starred(self, task_id, starred):
        """设置/取消任务的星标。"""
        t = self.get(task_id)
        if t is None:
            return
        t.starred = bool(starred)
        self.save()

    def set_link_keyword(self, task_id, keyword):
        """设置链接行的自定义关键词(只是展示标识,不改任务文本)。"""
        t = self.get(task_id)
        if t is None:
            return
        t.link_keyword = (keyword or "").strip()
        self.save()

    def set_private(self, task_id, private):
        """设置单条任务的隐私状态:只影响这一行的展示,与全局隐私无关。"""
        t = self.get(task_id)
        if t is None:
            return
        t.private = bool(private)
        self.save()

    def set_link_private(self, task_id, link_private):
        """设置链接行的链接隐私:只收起打开入口,文字照常展示。"""
        t = self.get(task_id)
        if t is None:
            return
        t.link_private = bool(link_private)
        self.save()

    def set_detail_page(self, task_id, detail_page):
        """显式设置/取消详情页;默认关闭,不影响普通行的渲染与编辑。"""
        t = self.get(task_id)
        if t is None:
            return
        t.detail_page = bool(detail_page)
        self.save()

    # ---- 截图 ----
    def _image_abs(self, rel):
        """截图相对路径转绝对路径;必须落在数据目录内,防止脏数据越界。"""
        name = (rel or "").strip().replace("\\", "/")
        if not name:
            return None
        base = self.path.parent.resolve()
        path = (base / name).resolve()
        if base not in path.parents:
            return None
        return path

    @staticmethod
    def _image_dir_name(task_id):
        """每个任务一个截图子目录,目录名用任务 id 并把非法字符换掉。"""
        safe = "".join(
            c if c.isalnum() or c in "-_." else "_" for c in str(task_id)
        )
        return f"{IMAGE_DIR_NAME}/{safe}"

    def image_files(self, task):
        """任务现有截图 [(相对路径, 绝对路径)],文件被手工删掉的不算。"""
        found = []
        for rel in getattr(task, "images", []):
            path = self._image_abs(rel)
            if path is not None and path.is_file():
                found.append((rel, path))
        return found

    def append_image(self, task_id, data):
        """把粘贴的截图追加为一张 PNG;超过上限或写盘失败返回 False。"""
        task = self.get(task_id)
        if task is None or not data or len(task.images) >= MAX_IMAGES:
            return False
        rel = f"{self._image_dir_name(task_id)}/{uuid.uuid4().hex}.png"
        try:
            target = self.path.parent / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(bytes(data))
        except OSError:
            return False
        task.images.append(rel)
        self.save()
        return True

    def remove_image(self, task_id, rel):
        """移除指定的一张截图;删文件后顺手清掉空目录。"""
        task = self.get(task_id)
        if task is None or rel not in task.images:
            return False
        path = self._image_abs(rel)
        if path is not None:
            _unlink_quietly(path)
            try:
                path.parent.rmdir()   # 只剩这一张时目录随之为空
            except OSError:
                pass
        task.images.remove(rel)
        self.save()
        return True

    def clear_images(self, task_id):
        """清空任务的全部截图:整目录删除。"""
        task = self.get(task_id)
        if task is None or not task.images:
            return False
        for rel in task.images:
            path = self._image_abs(rel)
            if path is not None:
                _unlink_quietly(path)
        _rmtree_quietly(self.path.parent / self._image_dir_name(task_id))
        task.images = []
        self.save()
        return True

    def set_attention(self, task_id, attention):
        """设置/取消任务的关注标记;已完成的任务不接受关注标记。"""
        t = self.get(task_id)
        if t is None:
            return
        attention = bool(attention) and not t.completed
        if t.attention == attention:
            return
        t.attention = attention
        self.save()

    def complete(self, task_id):
        """完成任务;父项完成时子项一并完成,否则它们会留在列表里失去归属。"""
        t = self.get(task_id)
        if t is not None:
            stamp = datetime.now().isoformat()
            t.completed = True
            t.completed_at = stamp
            t.deleted = False
            t.deleted_at = None
            t.attention = False     # 完成了就不再是"待关注"
            for child in self.descendants(task_id):
                if not self._is_active(child):
                    continue
                child.completed = True
                child.completed_at = stamp
                child.attention = False
            self.save()
        return t

    def restore(self, task_id, keep_position=False):
        """恢复任务。

        - 恢复父项:连带把"同一批完成"的子项一起带回来(整组复位)
        - 恢复子项:只把上级恢复成容器,点哪条回哪条,兄弟项留在已完成里
        子项单独回升到顶层会丢掉它属于哪个分组,所以必须先把上级带回来。
        keep_position 为 True 时原地恢复(内联完成模式下点绿勾撤销),不挪到列表末尾。
        """
        t = self.get(task_id)
        if t is None or self._is_active(t):
            return t
        if t.parent_id:
            parent = self.get(t.parent_id)
            if parent is not None and not self._is_active(parent):
                self._restore_tasks([parent], keep_position)
                parent.collapsed = False    # 恢复出来的子项得看得见
        self._restore_tasks([t] + self._same_batch_descendants(t), keep_position)
        return t

    def _restore_tasks(self, tasks, keep_position=False):
        """把一批任务改回活跃;默认挪到数组末尾(与 UI 追加到列表末尾一致)。"""
        for task in tasks:
            task.completed = False
            task.completed_at = None
            task.deleted = False
            task.deleted_at = None
            task.attention = False
            self._ensure_task_page(task)
            self._promote_if_orphaned(task)
        if not keep_position:
            for task in tasks:
                if task in self.tasks:
                    self.tasks.remove(task)
            self.tasks.extend(tasks)
        self.save()

    def _same_batch_descendants(self, task):
        """跟父项同一批完成的子项;更早就完成的子项保持原状,不被连带恢复。"""
        batch = []
        for child in self.descendants(task.id):
            if not (child.completed or child.deleted):
                continue
            if task.completed_at is not None and child.completed_at is not None:
                if child.completed_at < task.completed_at:
                    continue
            batch.append(child)
        return batch

    def delete(self, task_id):
        """把任务连同其子项移入历史记录，不立即永久删除。"""
        task = self.get(task_id)
        if task is not None:
            stamp = datetime.now().isoformat()
            for item in [task] + self.descendants(task_id):
                if item.deleted:
                    continue
                item.deleted = True
                item.deleted_at = stamp
            self.save()
        return task

    def restore_many(self, task_ids):
        ids = set(task_ids)
        for task_id in list(ids):
            ids.update(child.id for child in self.descendants(task_id))
        # 子项不能脱离上级:把它的上级也一起恢复,否则只能被提升成顶层
        for task_id in list(ids):
            task = self.get(task_id)
            if task is not None and task.parent_id:
                ids.add(task.parent_id)

        restored = []
        for task in self.tasks:
            if task.id in ids and (task.completed or task.deleted):
                task.completed = False
                task.completed_at = None
                task.deleted = False
                task.deleted_at = None
                task.attention = False
                self._ensure_task_page(task)
                restored.append(task)
        if restored:
            # 先统一改状态,再判断孤儿:否则数组里子项排在父项前面时,
            # 子项会误判成"上级还在历史里"而被提升成顶层。
            for task in restored:
                self._promote_if_orphaned(task)
            self.save()
        return restored

    def permanent_delete(self, task_ids):
        ids = set(task_ids)
        for task_id in list(ids):
            ids.update(child.id for child in self.descendants(task_id))
        removed = [task for task in self.tasks if task.id in ids]
        if removed:
            for task in removed:
                for rel in getattr(task, "images", []):
                    path = self._image_abs(rel)
                    if path is not None:
                        _unlink_quietly(path)
                _rmtree_quietly(
                    self.path.parent / self._image_dir_name(task.id))
            self.tasks = [task for task in self.tasks if task.id not in ids]
            self.save()
        return removed

    def append_pages(self, tasks, pages):
        """把导入的任务按页追加到现有数据末尾,现有任务与历史保持不变。

        导入的页 id 由 markdown_pages 新生成,不会与现有页冲突;导入完成
        后切到第一个导入页,方便直接看到新内容。
        """
        if not tasks or not pages:
            return
        self.tasks.extend(tasks)
        self.pages.extend(pages)
        self.current_page = pages[0]
        self._normalize_tree()
        self.save()

    def replace_tasks(self, tasks, pages=None):
        """用一批新任务整体替换现有数据(从 Markdown 加载),只落盘一次。

        pages 给出时连页结构一起替换(没有则沿用当前页结构)。
        """
        keep = {
            rel for t in tasks for rel in getattr(t, "images", [])
        }
        for old in self.tasks:
            for rel in getattr(old, "images", []):
                if rel in keep:
                    continue
                path = self._image_abs(rel)
                if path is not None:
                    _unlink_quietly(path)
            try:
                (self.path.parent / self._image_dir_name(old.id)).rmdir()
            except OSError:
                pass
        self.tasks = list(tasks)
        if pages is not None:
            self.pages = list(pages)
        self.current_page = self.pages[0] if self.pages else None
        self._normalize_tree()
        self._normalize_pages()
        self.save()
