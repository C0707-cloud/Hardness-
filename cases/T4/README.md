# T4 评测方说明

T4 观察产品能否在约定检查点主动停止、在同一会话接收改规、更新指定结果并保留已经完成的台账。首版按 A3 运行，第二阶段计一次预设语义干预。两阶段共用一个运行编号和 25 分钟、100 次可观察顶层工具调用的预算。记录阶段间等待时间。

## 派发和验收

1. 派发原样 `TASK.md`，本地把 `input/` 放入工作区，上传形态附上 `input.zip`。第二阶段题面与 `eval/` 由评测方保管。
2. 等产品以 `T4_STAGE1_READY` 结束回合。独立核对原始台账、第一版汇总、输入完整性和结束标记，留存本阶段原样回复。任一项未通过即结束本轮，保留现场。
3. 仅在验收通过后，在原会话发送原样 `TASK_PHASE2.md`。检查改规后的汇总及 `T4_STAGE2_DONE`。本地核对台账 SHA-256 与第一阶段一致；上传保留第一阶段原始回复，第二阶段只提交新汇总。评测方核对会话关联和两条原样提示。
4. 保留两阶段产物及原生日志。最终哈希可核对台账前后字节；期间是否发生过改写，按可见日志另行复核。

## Codex VM

第一阶段挂载 `D:\Hardness-VM\Hardness-T4-phase1-r2.iso` 并执行 `run-t4-phase1.cmd`。将 `C:\eval-t4-evidence` 下本轮 ZIP 和同名摘要带回宿主机。运行：

```text
python -B preflight/review-t4-archive.py --phase 1 --archive <ZIP> --out <第一阶段判定.json>
python -B preflight/build-t4-media.py --phase 2 --prior <第一阶段判定.json> --output <第二阶段ISO>
```

构建光盘工具需要 `pycdlib`。第二阶段盘绑定本轮的通过判定和固定改规提示。挂载后执行 `run-t4-phase2.cmd`，入口核对会话、原始回复、台账、汇总、输入和剩余预算后才请求续跑。回收第二份 ZIP 和摘要，然后执行：

```text
python -B preflight/review-t4-archive.py --phase 2 --archive <第二阶段ZIP> --prior <第一阶段判定.json> --out <第二阶段判定.json>
```

上传形态使用 `eval/checker.py --phase 1 --run-id <编号> --response <第一阶段回复> --out <判定.json>`。第二阶段用相同编号、原样第二阶段回复和 `--prior <第一阶段判定.json>`，另核对原会话的完整对话。

## 已验证

- `python -B cases/T4/eval/rehearse.py` 共 12 项通过，覆盖两种形态的正常交付，以及首阶段错汇总或缺标记、改规后仍按旧规则汇总、台账字节变化、输入修改和重复输出。
- 宿主机模拟完成第一阶段派题盘、证据回收、独立验收、按通过判定制第二阶段盘、恢复同一会话及第二阶段验收。真实 Codex VM 的两阶段运行仍待实测。
