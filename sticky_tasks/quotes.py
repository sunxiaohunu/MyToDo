"""每日格言:从内置 Markdown 词库(quotes_zh.md / quotes_en.md)读取。

每行一条,格式 `正文 —— 出处`(英文文件用 `正文 — 出处`,出处可省略);
空行与以 # 开头的标题行、以 > 开头的说明行忽略。按日期确定性选取:
同一天内多次悬停得到同一句,日期变化后自动切换。
修改词库后重启应用生效;打包时 md 文件经 mytodo.spec 的 datas 进入产物。
"""

import sys
from pathlib import Path

LANG_ZH = "zh"
LANG_EN = "en"

_FILES = {LANG_ZH: "quotes_zh.md", LANG_EN: "quotes_en.md"}
_cache = {}


def _quotes_path(lang):
    name = _FILES[lang]
    # PyInstaller onedir:数据文件被拷到 sys._MEIPASS 下的 sticky_tasks/
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / "sticky_tasks" / name
    return Path(__file__).resolve().parent / name


def _parse(text):
    items = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", ">")):
            continue
        if line.startswith("- "):
            line = line[2:].strip()
        body, sep, author = line.rpartition(" —— ")
        if not sep:
            body, sep, author = line.rpartition(" — ")
        if not sep:
            body, author = line, ""
        body = body.strip()
        if body:
            items.append((body, author.strip()))
    return items


def load_quotes(lang):
    """返回语种对应的 (正文, 出处) 列表;未知语种回退中文,文件缺失返回空列表。"""
    lang = lang if lang in _FILES else LANG_ZH
    if lang not in _cache:
        try:
            text = _quotes_path(lang).read_text(encoding="utf-8")
        except OSError:
            text = ""
        _cache[lang] = _parse(text)
    return _cache[lang]


def pick_quote(day, lang):
    """返回 day 当天在 lang 语种下的格言 (正文, 出处);词库为空时返回 None。"""
    items = load_quotes(lang)
    if not items:
        return None
    return items[day.toordinal() % len(items)]
