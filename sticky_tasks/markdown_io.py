"""任务清单与 Markdown 互转:导出全部页 / 从文件整体加载。

导出格式(加载时只认复选框行和页标题,其余标题、说明可以随手改或删):

    # Just Do It 任务清单

    导出日期:2026-12-03 周三

    ## 第 1 页

    ### 待办
    - [ ] 买牛奶
      - [ ] 全脂

    ### 已完成
    - [x] 交水电费

    ## 第 2 页
    ...

层级用缩进表达(两个空格即可);复选框内的 x/X 表示已完成,
! 表示"未完成但需关注";加载时识别并还原对应状态。
星标任务在复选框标记后带 "⭐ " 前缀,加载时识别并去掉。
单条隐私任务同样带 "🔒 " 前缀,加载时识别并还原隐藏状态。
带自定义关键词的链接行写成 "关键词 | 链接"(如 `报告 | C:\a.md`、
`资料 | https://example.com`),加载时只有 " | " 右侧是绝对路径或
http(s) 网址形状才拆成关键词 + 链接。
页标题按“第 N 页 / Page N”识别;没有页标题的旧文件整体落到第 1 页。
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from .i18n import get_language, t
from .task_store import Task

_CHECKBOX = re.compile(r"^([ \t]*)[-*]\s*\[([ xX!])\]\s*(.*)$")
_STAR_PREFIX = "⭐ "
_PRIVATE_PREFIX = "🔒 "
_ABS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/)")
_WEB_URL = re.compile(r"^https?://", re.IGNORECASE)
# "关键词 | 链接":右侧必须以盘符/UNC/POSIX 绝对路径或 http(s) 网址开头才拆
_KEYWORD_LINE = re.compile(
    r"^(?P<kw>.+?)\s*\|\s*"
    r"(?P<link>(?:[A-Za-z]:[\\/]|\\\\|/|https?://).*)$",
    re.IGNORECASE,
)
_PAGE_HEADING = re.compile(
    r"^#{1,6}\s*(?:第\s*(\d+)\s*页|page\s*(\d+))\s*$", re.IGNORECASE,
)
_WEEKDAY_ZH = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def weekday_label(moment: datetime) -> str:
    if get_language() == "en":
        return moment.strftime("%a")
    return _WEEKDAY_ZH[moment.weekday()]


def _checkbox_line(task: Task, indent: bool) -> str:
    if task.completed:
        mark = "x"
    elif task.attention:
        mark = "!"
    else:
        mark = " "
    prefix = "  " if indent else ""
    star = _STAR_PREFIX if task.starred else ""
    private = _PRIVATE_PREFIX if task.private else ""
    body = task.text
    keyword = (task.link_keyword or "").strip()
    if keyword and (
        _ABS_PATH.match(body.strip()) or _WEB_URL.match(body.strip())
    ):
        body = f"{keyword} | {body}"
    return f"{prefix}- [{mark}] {star}{private}{body}".rstrip()


def _top_level(store, task):
    """沿 parent_id 找到这条任务所在分组的顶层(带环保护)。"""
    top = task
    seen = {task.id}
    while top.parent_id and top.parent_id not in seen:
        parent = store.get(top.parent_id)
        if parent is None or parent.deleted:
            break
        seen.add(parent.id)
        top = parent
    return top


def _page_sections(store, page_id):
    """一页内的待办/已完成行:父项在待办里时,已完成的子项跟着留在待办区。"""
    tasks = store.ordered_active(include_completed=True, page_id=page_id)
    displayed_ids = {task.id for task in tasks}
    pending, done = [], []
    for task in tasks:
        indent = bool(task.parent_id) and task.parent_id in displayed_ids
        line = _checkbox_line(task, indent)
        (done if _top_level(store, task).completed else pending).append(line)
    return pending, done


def export_markdown(store, now: datetime | None = None) -> str:
    """把所有页的任务(待办 + 已完成)导出为同一个 Markdown 文本。"""
    now = now or datetime.now()
    stamp = f"{now:%Y-%m-%d} {weekday_label(now)}"

    lines = [f"# {t('md.title')}", "", f"{t('md.exported')}:{stamp}", ""]
    for index, page_id in enumerate(store.pages, start=1):
        lines.append(f"## {t('md.page', n=index)}")
        lines.append("")
        pending, done = _page_sections(store, page_id)
        if pending:
            lines.append(f"### {t('md.pending')}")
            lines.extend(pending)
            lines.append("")
        if done:
            lines.append(f"### {t('md.done')}")
            lines.extend(done)
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def markdown_pages(text: str, now: datetime | None = None):
    """解析 Markdown 为 (页 id 列表, 任务列表)。

    页标题按“第 N 页 / Page N”的顺序建立页(编号与页序一致,支持空页);
    复选框行归属它上方最近的页标题,文件开头没有页标题时归入第 1 页。
    缩进的行挂到前面最近的顶层任务下(只支持两层,更深的缩进会被拉平)。
    """
    stamp = (now or datetime.now()).isoformat()
    pages: list[str] = []
    tasks: list[Task] = []
    current = 0
    last_top: Task | None = None

    def page_at(index):
        while len(pages) <= index:
            pages.append(str(uuid.uuid4()))
        return pages[index]

    for raw in text.splitlines():
        heading = _PAGE_HEADING.match(raw.strip())
        if heading:
            number = heading.group(1) or heading.group(2)
            current = max(0, int(number) - 1)
            page_at(current)
            last_top = None
            continue
        m = _CHECKBOX.match(raw)
        if m is None:
            continue
        indent, mark, label = m.groups()
        label = label.strip()
        starred = label.startswith("⭐")
        if starred:
            label = label[1:].lstrip()
        private = label.startswith(_PRIVATE_PREFIX)
        if private:
            label = label[len(_PRIVATE_PREFIX):].lstrip()
        keyword = ""
        keyword_line = _KEYWORD_LINE.match(label)
        if keyword_line:
            keyword = keyword_line.group("kw").strip()
            label = keyword_line.group("link").strip()
        if not label:
            continue
        task = Task(
            id=str(uuid.uuid4()),
            text=label,
            completed=mark in "xX",
            completed_at=stamp if mark in "xX" else None,
            page_id=page_at(current),
            starred=starred,
            attention=mark == "!",
            link_keyword=keyword,
            private=private,
        )
        if indent and last_top is not None and last_top.page_id == task.page_id:
            task.parent_id = last_top.id
        else:
            last_top = task
        tasks.append(task)

    if not pages:
        pages.append(str(uuid.uuid4()))
    return pages, tasks


def tasks_from_markdown(text: str, now: datetime | None = None) -> list[Task]:
    """只要任务的旧接口(页结构丢弃),保留给不关心页的调用方。"""
    return markdown_pages(text, now)[1]
