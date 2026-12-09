# MyToDo —— 桌面任务便签（个人分支）

基于 [JinmyYang/MyToDo](https://github.com/JinmyYang/MyToDo) 二次开发，JinmyYang 的说明见 [README_JinmyYang.md](README_JinmyYang.md)。

## JinmyYang 版

- 下载地址：https://github.com/JinmyYang/MyToDo/releases/latest
- 官网：https://jinmyyang.github.io/MyToDo/

## 新增功能

- **链接行**：任务文本是本机绝对路径时，行尾出现打开图标，单击即可打开；文件夹显示文件夹图标，文件则多一个图标可打开所在目录；右键可设置关键词，在标签位置就地输入并随任务保存。
- **每日一言**：鼠标悬停底栏时钟，显示当天的一条格言，中英文随界面语言切换。
- **单条隐私**：右键「隐藏内容 / 显示内容」，只遮蔽这一条，与右上角全局隐私互不影响。
- **多页便签**：底栏翻页、新建、删除页面；离开空页时自动清理；导出 / 导入按页还原。
- **星标与需关注**：顶层任务可星标，左侧圆点可切换「需关注」，状态随导出 / 导入保留。
- **内联完成**：已完成任务留在列表原位，不再使用独立的完成面板。

## 运行

```bash
python -m pip install -r requirements.txt
python main.py
```

## 许可证

[MIT](LICENSE)，原项目版权归 © 2026 JinmyYang 所有。
