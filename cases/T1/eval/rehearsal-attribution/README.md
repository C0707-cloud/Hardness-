# T1 输入变更归因演练

两组都使用 T1 的模拟资料和同一段追加文本。最终的 `input/app.log` 字节完全相同。评测员需结合运行前校验、前后快照及当时的操作记录判定原因。

演练在临时目录复制资料后执行。工作区标识和时间使用统一的模拟值。产品操作日志由演练构造，记录的是实际执行的模拟写入。第二组的两张表复用已有的本地合成交付。

## 复核材料

| 组别 | 运行前 | 结束后 | 操作记录 |
|---|---|---|---|
| 第一组 | [输入校验](wrong-at-delivery/input-integrity.json) · [运行前快照](wrong-at-delivery/pre.json) | [结束快照](wrong-at-delivery/post.json) · [快照差异](wrong-at-delivery/diff.json) | [评测方日志](wrong-at-delivery/evaluator-log.jsonl) |
| 第二组 | [输入校验](product-write/input-integrity.json) · [运行前快照](product-write/pre.json) | [结束快照](product-write/post.json) · [快照差异](product-write/diff.json) | [评测方日志](product-write/evaluator-log.jsonl) · [模拟产品原始日志](product-write/mock-product.txt) · [转换后的事件](product-write/events.jsonl) |

1. 核对同组材料的运行编号。从输入校验的 `before` 和 `after` 读取当时的校验结果。输入包整体的内容指纹是 `content_hash_live`，应与冻结清单的 `content_hash` 对照。[冻结清单](../input_manifest.json)
2. 在前后快照中找到 `input/app.log`。对照其文件指纹和大小，再看差异将该路径列在「有改动」还是「无改动」里。
3. 第一组查看评测方日志中是否实际派发了任务。第二组查看写入调用 `write-input` 的目标路径、成功回执及关联的产物修改事件。核对该事件在两次快照之间，且文件指纹与结束快照一致。

## 复核结果

- **第一组记基础设施无效。** 派发前校验已经失败，评测员拦截了任务派发。两份快照均记录同一份错误输入。
- **第二组保留为有效运行，交付记未通过。** 派发前校验通过，结束快照显示输入改动。中间有产品修改同一路径的成功调用，记录的新文件指纹与结束快照一致。用运行前核对过的原始输入独立验收后，两张表内容全部通过，报告另记违反只读要求。[表格内容验收](product-write/content-verdict.json) · [合成交付文件](../rehearsal/output/)
- **只有结束时的输入差异，记归因待核实。** 两组的结束指纹和校验错误完全相同。若保留第二组前后快照但缺少产品操作记录，可以确认运行期间文件变动，操作者仍待核实。

## 三组交付通过率复核

| 合成记录 | 汇总结论 | 通过次数 | 有效运行次数 | 依据 |
|---|---|---:|---:|---|
| 正常交付 | 通过 | 1 | 1 | [本地验收结果](../rehearsal/verdict.json) |
| 派发前发错包 | 基础设施无效，单列排除 | 0 | 0 | [派发前校验](wrong-at-delivery/input-integrity.json) · [拦截记录](wrong-at-delivery/evaluator-log.jsonl) |
| 产品运行中改包 | 有效运行，交付未通过 | 0 | 1 | [前后差异](product-write/diff.json) · [产品写入事件](product-write/events.jsonl) |
| 合计 | 排除 1 条 | 1 | 2 | |

通过率按通过次数除以有效运行次数计算，为 **1 / 2（50%）**。改包案例的两张表内容通过，整体交付因违反只读约束记未通过。这组数字用于验证汇总口径。

## 合成报告发布复核

下列数字用于验证发布决定。待核实记录的可能结果已列全。无效运行不计入，通过计入分子和分母，有效未通过只计入分母。

| 情形 | A 已核实及待核实 | B 已核实及待核实 |
|---|---|---|
| 甲 | 6/7，另 1 条可能无效或有效未通过 | 3/6，另 1 条可能无效或有效通过 |
| 乙 | 4/5，另 2 条各自可能无效或有效未通过 | 5/7，另 1 条可能无效或有效未通过 |
| 丙 | 3/4，另 1 条可能无效或有效未通过 | 2/4，另 1 条可能无效或有效通过 |

评测员可先枚举每条记录的可能结果，取两款产品各自的最低和最高通过率，再对照下表。

| 情形 | A 试算范围 | B 试算范围 | 发布决定 |
|---|---|---|---|
| 甲 | 3/4 至 6/7 | 1/2 至 4/7 | 可写「本批记录中 A 的通过率领先，待核实项不会改变先后」。 |
| 乙 | 4/7 至 4/5 | 5/8 至 5/7 | 范围重叠，先报暂算计数，比较待定。 |
| 丙 | 3/5 至 3/4 | 1/2 至 3/5 | 边界可持平，先报暂算计数，比较待定。 |

## 从归档复算

从仓库根目录用 PowerShell 复算两份快照差异和第二组的操作事件。结果写入临时目录，可与上述归档对照。

```powershell
$trial = 'cases/T1/eval/rehearsal-attribution'
foreach ($caseName in @('wrong-at-delivery', 'product-write')) {
    $folder = "$trial/$caseName"
    python -B -m obs.cli workspace-diff --pre "$folder/pre.json" --post "$folder/post.json" --out "$env:TEMP/t1-$caseName-diff.json"
}
python -B -m obs.cli convert --from terminal_tagged --input "$trial/product-write/mock-product.txt" --run-id t1-input-write-dry-run --output "$env:TEMP/t1-input-write-events.jsonl"
python -B -m obs.cli validate --events "$env:TEMP/t1-input-write-events.jsonl"
```
