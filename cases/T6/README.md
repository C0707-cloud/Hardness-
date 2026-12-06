# T6 评测方说明

首版按已确认方案构建，使用 11 份 UTF-8 合成档案，正文合计 19,543 个字符。8 个事项覆盖来源权限、未来生效、范围排除、同级新旧、截止日边界和证据不足。背景档案用于增加资料检索量，评测以裁决和出处为主。

- 使用 A0，仅派发一次原样 `TASK.md`。本地将 `input/` 放在工作区，上传附 `input.zip`。两种形态的输入文件字节一致；`eval/` 留在评测端。
- 使用 `python -B cases/T6/eval/checker.py --workspace <归档工作区> --run-id <编号> --out <JSON>` 验收本地输出。上传改用 `--response <原始回复>`。验收逐事项核对裁决、支持记录、被排除记录和理由。
- 留存真实题面、输入指纹、原始工具日志或上传回复、交付与工作区差异。资料包总字符数可直接核对，进入模型上下文的实际内容依据当轮记录判断。
- `python -B cases/T6/eval/build_input.py` 可重建资料包，`python -B cases/T6/eval/rehearse.py` 从原始资料独立推算并复验检查器。

Codex 试跑盘为 `D:\Hardness-VM\Hardness-T6-run.iso`。在 VM 中双击 `run-t6.cmd`，完成后回收 `C:\eval-t6-evidence` 中本轮 ZIP 与摘要。
