# AGENTS.md — AI / Agent 协作规则

本文件对任何 AI 编程助手（Qoder、Copilot、Claude 等）生效，优先级高于普通任务描述。

## 规则

1. **master 默认不动**：不需要主动与上游原作者仓库 `github.com/JinmyYang/MyToDo` 同步，也不对 master 执行 commit、push、merge、rebase、reset 等任何操作；仅在明确要求时处理。
2. 所有开发改动只提交到功能分支（`feature/*`）。
3. “推送”或“推上去”指把当前功能分支的改动提交并 push 到远端，不顺带处理其他分支或仓库操作。
4. 不得主动把 master 或上游分支合并进功能分支，只有明确要求时才合并。误合并且尚未提交时，用 `git merge --abort` 复原后说明；已经提交的，先报告，不擅自 reset 或改写历史。
5. 提交的作者名固定为 `sun`。
7. 不主动改写已有提交历史，不删除远端分支。

违反以上任一条之前，必须先获得仓库所有者的明确授权。
