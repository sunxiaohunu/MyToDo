# CLAUDE.md

本文件是 Claude Code 在本仓库工作时的项目指南。Claude 每次会话都会自动读取它。

## 项目概述

project0711 — **Just Do It**（基于 MyToDo 的个人分支），一个**桌面任务便签软件**(本地运行,Windows 自用)。

- 半透明、无边框、普通窗口层级(非置顶),能看到壁纸
- 点加号创建任务,双击任务文字编辑
- 点任务左侧小圆点轮换状态:圆圈 → 绿色对号(完成) → 灰色小旗(需关注) → 圆圈;完成和关注行的文字都会变淡,点对号可撤销完成
- 支持两层分组:鼠标停在任务行上,行尾出现加号,点它新建子项(已有任务靠拖拽换组),父项可折叠子项
- 行首有拖拽把手,按住即可排序(保留原来的长按任务拖动),换位带滑动过渡
- 顶层任务行尾固定三格:折叠箭头、加号、星标(最右):加号悬停显形,点它新建子项;星标点击切换重要标记(点亮后常显金星),状态持久化并在导出/导入中保留
- 已完成任务留在列表原位,用绿色对号标识,不会移出列表
- 编辑任务时按 Ctrl+V 可粘贴截图(配合 Win+Shift+S 截屏),可连续粘贴多张(上限 9 张),编辑框内立即显示图片图标和数量徽标;行尾图片图标点击查看,多张时弹出列表选择,右键可移除单张或全部
- 删除任务进入历史任务,可批量恢复或永久删除;永久删除时一并清理截图文件
- 外观可自定义(主题/字体/字号/透明度),支持保存预设
- 底部栏时钟:左下角时钟按钮切换,显示「公历日期 + 周几 + 时间」,窄窗口自动缩短显示,标题栏保持固定
- 底部栏中间翻页:‹ 1/3 › 显示当前页;加号新建一页,右击页码删除本页(页内任务含已完成一并移入历史,可恢复;至少保留一页);每页的任务列表互相独立,锁定后仍可翻页;不在编辑任务时按 Q/E 也能翻页
- 右下角可把所有页的任务导出进同一个带导出日期的 Markdown 文件(可自选位置),页标题为「第 N 页」;也能从 Markdown 文件整体加载并还原页结构
- 锁定模式隐藏编辑控件,避免误操作;时钟与完成状态圆点保留显示
- 数据持久化到 JSON,关掉重开任务还在(不过夜刷新)
- 不需要用户管理、不需要每日重置

- **状态**: 开发中
- **维护**: 一人项目

## 技术栈

- 语言: Python 3.13
- GUI 框架: PySide6 (Qt for Python) 6.11
- 数据持久化: JSON 文件(存于 `%APPDATA%\Just Do It\tasks.json`,原子写入;截图存同目录 `images/<task_id>/`;旧便携版 `.sticky_tasks` 和改名前的 `%APPDATA%\MyToDo` 会自动迁入)
- 版本与名称: `sticky_tasks/__init__.py` 中的 `APP_NAME` / `APP_VERSION`(发 Release 时 tag 用 v{版本号})
- 测试: pytest
- 包管理: pip + requirements.txt

## 目录结构

```
project0711/
├── CLAUDE.md            # 本文件
├── README.md            # 功能与使用说明(用户视角)
├── requirements.txt
├── assets/
│   └── icon.ico             # 应用图标
├── main.py              # 入口:启动 QApplication + MainWindow(含崩溃日志钩子)
├── sticky_tasks/        # 应用包
│   ├── __init__.py          # APP_NAME / APP_VERSION
│   ├── app_paths.py         # 数据/日志等路径解析
│   ├── app_settings.py      # 外观设置模型与主题派生
│   ├── task_store.py        # 数据层:Task / TaskStore(增删、完成、恢复、层级、多页、JSON 持久化)
│   ├── json_io.py           # 原子文件写入
│   ├── task_item.py         # UI:单个任务项(圆点 + 可编辑文本 + 缩进/折叠箭头 + 星标)
│   ├── history_window.py    # UI:历史任务批量管理窗口
│   ├── settings_dialog.py   # UI:外观设置窗口
│   └── main_window.py       # UI:主窗口(半透明/无边框/拖动/缩放/列表/加号)
└── tests/
    ├── test_app_paths.py    # 路径解析测试
    ├── test_app_settings.py # 外观设置测试
    ├── test_task_store.py   # 数据层单元测试
    └── test_gui_smoke.py    # GUI 冒烟测试(offscreen 平台)
```

## 常用命令

```bash
# 安装依赖
python -m pip install -r requirements.txt

# 运行(开发模式)
python main.py

# 运行测试(用 -m 确保 sticky_tasks 包可被 import)
python -m pytest tests/ -v

# 只跑数据层单测
python -m pytest tests/test_task_store.py -v

# 无界面冒烟测试(GUI 逻辑,不弹窗)
QT_QPA_PLATFORM=offscreen python -m pytest tests/test_gui_smoke.py -v
```

## 架构要点

- **数据与 UI 分离**:`TaskStore` 只管数据和持久化,不依赖 Qt UI;`MainWindow` 持有 store 并在 UI 交互时调用它。这使数据层可单独单测。
- **任务对象同一引用**:`TaskItem.task` 与 `store.tasks` 中的对象是同一个,UI 改文本时本地与 store 同步。
- **两层树的存法**:任务仍是一维数组,父子关系靠 `Task.parent_id`;数组顺序即树序(父项后紧跟子项),
  父项由"前面最近的顶层任务"推导。层级上限 2(`MAX_DEPTH`),`_normalize_tree()` 在加载时把
  父项已完成/已删除、层级超限、父项不存在的子项统一提升为顶层,避免出现看不见的孤儿。
- **级联规则**:完成/删除父项会连带子项;恢复父项只带回"同一批完成"的子项(按 `completed_at` 判断),
  更早就单独完成的子项保持原状。恢复子项时会先把上级恢复成容器(只带这一个子项),
  兄弟项留在已完成里各自恢复;`restore_many()` 同样会给选中的子项补上上级。
- **截图生命周期**:`Task.images` 存相对 `tasks.json` 的路径列表(每任务最多 `MAX_IMAGES = 9` 张),
  文件在 `images/<task_id>/<uuid>.png`;粘贴即落盘,编辑中通过浮动徽标即时显示,软删除/历史恢复保留文件,
  `permanent_delete` 和 Markdown 覆盖导入时清理;旧的单张 `image` 字段加载时自动迁移为列表;
  Markdown 导出不包含图片。
- **列表渲染**:布局里始终保留全部展示行(折叠的子项只是 `setVisible(False)`),因此布局索引与树序
  一一对应,`_sync_tree()` 负责顺序/缩进/折叠箭头/显隐,拖拽和缩进都不用做索引换算。
  `TaskStore` 的查询带 `include_completed=True`,已完成任务与活跃任务同表排序、同表拖拽。
- **完成项内联模式**:`TaskItem.set_completed()` 只切换圆点视觉(绿底白勾)与加号可用性;
  点绿勾由 `MainWindow.on_complete()` 识别为撤销完成,并以 `restore(keep_position=True)` 原地恢复。
- **换层级的入口只有两个**:行尾加号(新建子项,`store.add(parent_id=...)`)和拖拽(`apply_tree_layout`)。
  刻意不做"缩进/取消缩进"命令,免得留下只能单向操作、又找不到回退方式的坑。
- **完成动作的边界**:空任务被点完成时直接删除,不会留下空任务。
- **圆点不抢焦点**:`TaskItem.dot` 设 `Qt.NoFocus`,点完成时不会触发文本框的 `editingFinished`,避免完成与保存逻辑冲突。
- **半透明 + 圆角**:窗口 `WA_TranslucentBackground` + 容器 `rgba` 背景,文字保持不透明清晰;圆角外区域透明。
- **最小化动画**:无边框窗口在 `showEvent` 里补回原生 `WS_CAPTION`(DWM 只给带标题栏样式的窗口
  播放最小化/还原动画),`nativeEvent` 拦截 `WM_NCCALCSIZE` 把非客户区压成 0,不显示标题栏也不占客户区。
- **拖动/缩放**:无边框窗口重写鼠标事件,点标题栏空白处拖动;锁定后禁止拖拽缩放。

## 开发约定

- **语言**: 与用户交流用中文,代码、命令、标识符用英文。
- **代码风格**: 匹配现有文件风格(4 空格缩进、双引号字符串、模块级 docstring)。
- **改动前先看**: 修改既有代码前先读取相关文件,匹配周围风格。
- **不过度工程**: 优先简单可读的实现;这是自用小工具,不引入非必要依赖。
- **验证再报告**: 说"完成"前实际运行过测试;失败就如实说明,不粉饰。

## 环境备注

- 操作系统: Windows 11,Shell 为 Git Bash(POSIX 语法)。
  - 路径用正斜杠 `/`,空设备用 `/dev/null` 而非 `NUL`。
  - 环境变量用 `$VAR`,不用 `%VAR%` 或 `$env:VAR`。
- GUI 测试在无头环境用 `QT_QPA_PLATFORM=offscreen`,不弹真实窗口。
- 需要用户亲自执行的命令(如交互式登录),建议用 `! <command>` 在会话中运行。

## Claude 工作约定

- 优先使用专用工具(Read/Edit/Glob/Grep)而非等价的 shell 命令。
- 路径引用用 `file_path:line_number` 格式,便于点击跳转。
- 涉及不可逆或对外的操作前先确认,除非已获明确授权。
- 不确定时先给建议再行动,不要罗列不会采用的方案。
