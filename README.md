# Just Do It —— 桌面任务便签（基于 MyToDo 的个人分支）

基于 [JinmyYang/MyToDo](https://github.com/JinmyYang/MyToDo) 二次开发，JinmyYang 的说明见 [README_JinmyYang.md](README_JinmyYang.md)。

## 下载

本分支的绿色便携版（解压即用）发布在 [Releases](https://github.com/sunxiaohunu/MyToDo/releases/latest)。

## JinmyYang 版

- 下载地址：https://github.com/JinmyYang/MyToDo/releases/latest
- 官网：https://jinmyyang.github.io/MyToDo/

## 新增功能

- **链接行**：任务文本是本机绝对路径或 http/https 网址时，行尾出现打开图标，单击即可打开（网址用浏览器打开）；文件夹显示文件夹图标，文件则多一个图标可打开所在目录；右键可设置关键词，在标签位置就地输入并随任务保存。
- **复制与刷新**：任务行右键「复制」把原文写入剪贴板（隐藏内容或空内容时不显示）；路径/网址行右键「刷新」重新检查链接有效性，失效后自动退回普通文本行并保留已设关键词。
- **每日寄语**：鼠标悬停底栏时钟，显示当天的一条寄语，中英文随界面语言切换。
- **单条隐私**：右键「隐藏内容 / 显示内容」，只遮蔽这一条，与右上角全局隐私互不影响。
- **多页便签**：底栏翻页、新建、删除页面；离开空页时自动清理；导出 / 导入按页还原，导入时可选择追加到新页面或覆盖当前全部任务。
- **历史记录**：只有删除的任务进入历史（已完成但仍留在列表里的不算），历史窗口可批量恢复或永久删除。
- **星标与需关注**：顶层任务可星标，左侧圆点可切换「需关注」，状态随导出 / 导入保留。
- **内联完成**：已完成任务留在列表原位，不再使用独立的完成面板。
- **任务截图**：编辑任务时按 Ctrl+V 可直接粘贴截图（配合 Win+Shift+S 截屏），复制后编辑框内立即出现图片图标和数量徽标；每个任务最多 9 张，行尾图标单击查看（多张时弹出列表选择），右键可移除单张或全部。图片存在数据目录的 `images/<任务ID>/` 下，永久删除任务时一并清理。

## 运行

```bash
python -m pip install -r requirements.txt
python main.py
```

## 许可证

[MIT](LICENSE)，原项目版权归 © 2026 JinmyYang 所有。
