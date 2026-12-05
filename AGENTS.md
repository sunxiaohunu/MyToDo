# AGENTS.md — AI / Agent 协作硬性规则

本文件对任何 AI 编程助手（Qoder、Copilot、Claude 等）生效，优先级高于普通任务描述。

## 规则

1. **禁止改动 master 分支**：不得对 master 执行 commit、push、merge、rebase、reset、force-push 或任何历史改写。
2. master 必须与上游原作者仓库 `github.com/JinmyYang/MyToDo` 保持一致；需要上游更新时通过同步/PR 处理，不在本地改 master。
3. 所有开发改动只提交到功能分支（`feature/*`）。
4. 提交的作者名固定为 `sun`，不得使用本名拼音。
5. 不主动改写已有提交历史，不删除远端分支。

违反以上任一条之前，必须先获得仓库所有者的明确授权。
