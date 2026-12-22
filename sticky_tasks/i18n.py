"""多语言支持:中文 / English。

极简方案:查表翻译,不走 Qt Linguist。界面文案在启动时按
当前语言构建,改语言后提示重启生效。
"""

LANG_ZH = "zh"
LANG_EN = "en"
SUPPORTED = (LANG_ZH, LANG_EN)

_current = LANG_ZH


def set_language(lang: str):
    """设置当前语言;不支持的值回退到中文。"""
    global _current
    _current = lang if lang in SUPPORTED else LANG_ZH


def get_language() -> str:
    return _current


def t(key: str, **fmt) -> str:
    """按 key 取当前语言文案,可用关键字参数填充占位符。

    缺 key 时直接返回 key 本身,保证永不崩。
    """
    table = _TRANSLATIONS.get(_current) or _TRANSLATIONS[LANG_ZH]
    text = table.get(key)
    if text is None:
        text = (_TRANSLATIONS[LANG_ZH].get(key) or key)
    if fmt:
        try:
            text = text.format(**fmt)
        except (KeyError, IndexError):
            pass
    return text


# 注:"已完成  {n}" 的双空格是排版设计,两种语言均保留。
_TRANSLATIONS = {
    LANG_ZH: {
        # ---- 通用 ----
        "common.confirm": "确认",
        "common.cancel": "取消",
        "common.restart_now": "立即重启",
        "common.later": "稍后",
        # ---- 主窗口 ----
        "app.running": "{name} 已在运行,请勿重复打开。",
        "app.crash": "程序遇到了意外错误。\n错误详情已记录到 %APPDATA%\\Just Do It\\crash.log，反馈问题时请附带该文件。",
        "app.data_warning": "本地数据提示",
        "main.empty_hint": "暂无任务 —— 点击上方 + 新建",
        "main.settings_tooltip": "设置",
        "main.lock_tooltip": "{action} (Ctrl+L)",
        "main.lock_action_on": "锁定窗口",
        "main.lock_action_off": "解锁窗口",
        "main.menu_quit": "退出",
        "main.menu_minimize": "最小化",
        "main.pin_tooltip_on": "取消置顶",
        "main.pin_tooltip_off": "置于最上层",
        "main.eye_tooltip_on": "显示任务内容",
        "main.eye_tooltip_off": "隐藏任务内容",
        "main.clock_tooltip_on": "隐藏日期时间",
        "main.clock_tooltip_off": "显示日期时间",
        "main.export_tooltip": "导出为 Markdown",
        "main.import_tooltip": "从 Markdown 加载",
        "main.export_dialog_title": "保存任务为 Markdown",
        "main.import_dialog_title": "加载 Markdown 任务文件",
        "main.import_choose": "导入到新的页面，还是覆盖当前全部任务？\n覆盖会清空现有任务与历史记录。",
        "main.import_to_new_page": "导入到新页面",
        "main.import_overwrite": "覆盖当前全部",
        "main.import_empty": "文件里没有找到任务条目(- [ ] …)。",
        "main.export_failed": "保存失败:\n{err}",
        "main.import_failed": "加载失败:\n{err}",
        # ---- Markdown ----
        "md.title": "Just Do It 任务清单",
        "md.exported": "导出日期",
        "md.page": "第 {n} 页",
        "md.pending": "待办",
        "md.done": "已完成",
        # ---- 翻页 ----
        "page.prev": "上一页",
        "page.next": "下一页",
        "page.add": "新建一页",
        "page.tooltip": "第 {index} 页 / 共 {total} 页，右键可删除本页",
        "page.delete_menu": "删除当前页",
        "page.delete_confirm": "第 {index} 页的任务（含已完成）将移入历史记录，确定删除这一页吗？",
        # ---- 任务项 ----
        "task.mark_done": "标记为完成",
        "task.restore": "撤销完成",
        "task.open": "打开",
        "task.open_folder": "打开文件夹",
        "task.reveal_folder": "打开文件所在文件夹",
        "task.attention": "标记为需关注",
        "task.clear_attention": "取消关注",
        "task.drag_handle": "拖动排序",
        "task.edit": "编辑",
        "task.copy": "复制",
        "task.refresh_link": "刷新",
        "task.detail_set": "设为详情页",
        "task.detail_unset": "取消详情页",
        "task.delete": "删除",
        "task.add_subtask": "新建子项",
        "task.star": "标为星标",
        "task.unstar": "取消星标",
        "task.keyword_menu": "设置关键词…",
        "task.keyword_prompt": "给这条链接设置一个关键词,便于识别内容:",
        "task.privacy_link": "隐藏链接",
        "task.privacy_all": "隐藏全部",
        "task.hide_content": "隐藏内容",
        "task.show_content": "显示内容",
        "task.collapse": "折叠子项",
        "task.expand": "展开子项",
        "task.edit_placeholder": "输入任务…",
        "task.image_view": "查看截图",
        "task.image_view_many": "查看截图（共 {n} 张）",
        "task.image_item": "第 {n} 张",
        "task.remove_image": "移除截图",
        "task.remove_image_n": "移除第 {n} 张",
        "task.remove_image_all": "移除全部截图",
        "task.image_save_failed": "截图保存失败，请重试。",
        "task.image_limit": "每个任务最多保存 {limit} 张截图。",
        # ---- 详情页 ----
        "detail.title": "任务详情",
        "detail.hint": "修改自动保存",
        "detail.hint_view": "双击正文开始编辑",
        # ---- 设置窗口 ----
        "settings.title": "设置",
        "settings.presets": "预设",
        "settings.bg_color": "背景颜色",
        "settings.text_color": "字体颜色",
        "settings.font": "字体",
        "settings.font_search": "搜索字体",
        "settings.font_size": "字号",
        "settings.bg_opacity": "背景透明度",
        "settings.launch_at_startup": "开机自启",
        "settings.startup_unsupported": "仅 Windows 支持",
        "settings.startup_failed": "设置开机自启失败，请重试。",
        "settings.language": "界面语言",
        "settings.history_btn": "查看历史任务",
        "settings.save_preset_btn": "保存为自定义预设",
        "settings.custom_preset_tip": "自定义预设",
        "settings.no_custom_preset": "尚未保存自定义预设",
        "settings.pick_bg": "选择背景颜色",
        "settings.pick_text": "选择字体颜色",
        "settings.lang_confirm": "界面语言将切换为{lang}，确定吗？",
        "settings.lang_restart": "语言已切换，将在重启后生效。",
    },
    LANG_EN: {
        # ---- Common ----
        "common.confirm": "Confirm",
        "common.cancel": "Cancel",
        "common.restart_now": "Restart now",
        "common.later": "Later",
        # ---- Main window ----
        "app.running": "{name} is already running.",
        "app.crash": "An unexpected error occurred.\nDetails were saved to %APPDATA%\\Just Do It\\crash.log — please attach it when reporting.",
        "app.data_warning": "Local Data Notice",
        "main.empty_hint": "No tasks — click + above",
        "main.settings_tooltip": "Settings",
        "main.lock_tooltip": "{action} (Ctrl+L)",
        "main.lock_action_on": "Lock window",
        "main.lock_action_off": "Unlock window",
        "main.menu_quit": "Quit",
        "main.menu_minimize": "Minimize",
        "main.pin_tooltip_on": "Unpin",
        "main.pin_tooltip_off": "Keep on top",
        "main.eye_tooltip_on": "Show task text",
        "main.eye_tooltip_off": "Hide task text",
        "main.clock_tooltip_on": "Hide date & time",
        "main.clock_tooltip_off": "Show date & time",
        "main.export_tooltip": "Export to Markdown",
        "main.import_tooltip": "Load from Markdown",
        "main.export_dialog_title": "Save tasks as Markdown",
        "main.import_dialog_title": "Load tasks from Markdown",
        "main.import_choose": "Import into new pages or overwrite all current tasks?\nOverwriting clears existing tasks and history.",
        "main.import_to_new_page": "Import into new pages",
        "main.import_overwrite": "Overwrite all",
        "main.import_empty": "No task entries (- [ ] …) found in this file.",
        "main.export_failed": "Save failed:\n{err}",
        "main.import_failed": "Load failed:\n{err}",
        # ---- Markdown ----
        "md.title": "Just Do It Tasks",
        "md.exported": "Exported",
        "md.page": "Page {n}",
        "md.pending": "To do",
        "md.done": "Completed",
        # ---- Paging ----
        "page.prev": "Previous page",
        "page.next": "Next page",
        "page.add": "New page",
        "page.tooltip": "Page {index} of {total} — right-click to delete this page",
        "page.delete_menu": "Delete this page",
        "page.delete_confirm": "Tasks on page {index} (including completed) will move to history. Delete this page?",
        # ---- Task item ----
        "task.mark_done": "Mark as done",
        "task.restore": "Mark as not done",
        "task.open": "Open",
        "task.open_folder": "Open folder",
        "task.reveal_folder": "Show containing folder",
        "task.attention": "Flag for attention",
        "task.clear_attention": "Clear attention flag",
        "task.drag_handle": "Drag to reorder",
        "task.edit": "Edit",
        "task.copy": "Copy",
        "task.refresh_link": "Refresh",
        "task.detail_set": "Set as detail page",
        "task.detail_unset": "Remove detail page",
        "task.delete": "Delete",
        "task.add_subtask": "Add subtask",
        "task.star": "Star task",
        "task.unstar": "Remove star",
        "task.keyword_menu": "Set keyword…",
        "task.keyword_prompt": "Keyword for this link:",
        "task.privacy_link": "Hide link",
        "task.privacy_all": "Hide all",
        "task.hide_content": "Hide content",
        "task.show_content": "Show content",
        "task.collapse": "Collapse subtasks",
        "task.expand": "Expand subtasks",
        "task.edit_placeholder": "Type a task…",
        "task.image_view": "View screenshot",
        "task.image_view_many": "View screenshots ({n})",
        "task.image_item": "Screenshot {n}",
        "task.remove_image": "Remove screenshot",
        "task.remove_image_n": "Remove screenshot {n}",
        "task.remove_image_all": "Remove all screenshots",
        "task.image_save_failed": "Couldn't save the screenshot. Please try again.",
        "task.image_limit": "Up to {limit} screenshots per task.",
        # ---- Detail page ----
        "detail.title": "Task details",
        "detail.hint": "Changes save automatically",
        "detail.hint_view": "Double-click the text to edit",
        # ---- Settings window ----
        "settings.title": "Settings",
        "settings.presets": "Presets",
        "settings.bg_color": "Background color",
        "settings.text_color": "Text color",
        "settings.font": "Font",
        "settings.font_search": "Search fonts",
        "settings.font_size": "Font size",
        "settings.bg_opacity": "Background opacity",
        "settings.launch_at_startup": "Launch at startup",
        "settings.startup_unsupported": "Windows only",
        "settings.startup_failed": "Couldn't update the startup setting. Please try again.",
        "settings.language": "Interface language",
        "settings.history_btn": "View history",
        "settings.save_preset_btn": "Save as preset",
        "settings.custom_preset_tip": "Custom preset",
        "settings.no_custom_preset": "No custom preset saved",
        "settings.pick_bg": "Pick background color",
        "settings.pick_text": "Pick text color",
        "settings.lang_confirm": "Switch interface language to {lang}?",
        "settings.lang_restart": "Language switched. It will take effect after a restart.",
    },
}
