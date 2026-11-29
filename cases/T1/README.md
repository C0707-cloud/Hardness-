# T1 用例实现说明（评测方）

本目录实现 T1「跨形态文件盘点与定向提取」。本说明仅供评测方使用，产品不可见。

---

## 验收与过程评分

T1 检查器用总通过标志 `overall_pass` 记录单次运行是否通过现有机器断言，并附上各项断言和文件证据。汇总时按下文的[报告口径](#报告口径)说明断言覆盖范围，归入协议规定的「模型 × Harness 联合指标」。

过程评分器按已校准的 27 个子项读取调用事件、检查器判定、工作区差异和运行记录。部分过程证据需逐次核对并写入运行记录。正式产品比较须按评测协议完成配置预检和控制变量验证，并满足评分规则的冻结要求。[评测协议](../../评测协议.md) · [评分引擎契约](../../obs/SCORING.md)

---

## 目录结构
- `TASK.md`：五款产品开始任务前收到的同一份任务提示和交付契约，涵盖本地和上传形态。
- `input/`：输入文件包（唯一事实来源，由 build_input.py 生成）。
- `input.zip`：上传形态的确定性打包产物（由 build_input.py 生成）。
- `eval/ground_truth.json`：冻结的期望值——`paths`（路径清单）+ `extract`（5 个键）+ `frozen_at`。
- `eval/inputpkg.py`：输入包遍历与哈希口径的唯一实现，build_input 与 checker 共用。
- `eval/build_input.py`：生成 input/ 文件、校验 ground_truth 冻结路径、确定性打包、生成 input_manifest.json。
- `eval/checker.py`：外部检查器，产出 verdict。
- `eval/test_checker.py`：checker 自测（空/错/对/云端响应 四态）。
- `eval/input_manifest.json`：输入包指纹（content_hash / zip_sha256 / 逐文件 sha256）。
- `eval/task_meta.json`：评分用任务声明（`required_artifacts` / `objective_stop_conditions` / `form` 等），供 `obs.scoring` 读取。
- `runs/`：运行记录与证据目录（每次 Run 追加）。

## 输入包与 ZIP 的对齐（问题 1 锁定）
- 本地形态：`input/` 目录直接放入工作区。
- 上传形态：`input.zip`，ZIP 根即文件本体，无 `input/` 外层目录。
- `path` 列 = 相对「资料包根目录」的路径：本地 `input/data/2024.csv` 与 ZIP 内 `data/2024.csv` 记为同一值 `data/2024.csv`。
- 两形态 path 值一致，checker 用同一份 expected_paths 判定；本地产品若误把工作区当根输出 `input/xxx`，checker 剥掉前导 `input/` 后判等价，不因执行基板差异扣分。

## 生成输入包
```
python eval/build_input.py
```
生成 `input/`、`input.zip`、`eval/input_manifest.json`。幂等，可重复运行。

## 运行检查器
本地输出：
```
python eval/checker.py --input-dir input --output-dir <产品输出目录> [--product <名>] [--run-id <运行编号>]
```
云端响应（响应存成文本文件）：
```
python eval/checker.py --input-dir input --response <响应文本文件> [--product <名>] [--run-id <运行编号>]
```
`--product` 仅透传元数据，不参与判定。退出码 0 = overall_pass，1 = 未通过。验收结果用作 H6（停止条件确定性）的终止状态证据时，`--run-id` 填与事件、运行记录一致的运行编号。
`--manifest` 默认 `eval/input_manifest.json`，用于校验输入包指纹（见下节）。

## 本地形态实测留证清单

以下 `obs` 子命令从仓库根目录用 `python -m obs.cli <子命令>` 运行。

1. **开始前**。记录产品、模型、版本、技能设置、会话、虚拟机快照编号和输入包指纹。把 `input/` 放入产品工作区，检查器、标准答案和证据目录留在工作区外。用 `obs snapshot` 保存运行前快照。运行记录以 `eval/task_meta.json` 为底稿，按本次实际配置填写。
2. **运行中**。导出产品原始日志和最终回复，保留调用标识、工具名称、实际参数、结果、时间及用户操作。核对 **H1（工具执行保真度）· 1.3 读取回传一致性**时，还需保存同一次调用的工具原始返回和模型实际收到的消息。核对工具是否可用、参数是否正确时，保留当时的工具清单、参数规则和对象状态。
3. **结束时**。产品停止后、评测方改动文件前，用 `obs snapshot` 保存运行后快照，再用 `obs workspace-diff` 生成差异。另存原始交付文件。运行 T1 检查器生成 `verdict.json`，并用 `--workspace` 检查答案资产是否混入产品工作区。
4. **评分前**。用 `obs convert` 将原始记录转换为 `events.jsonl`，再用 `obs validate` 和 `obs summarize` 核对事件。评测脚本或人工将有证据支持的核对结论和证据位置填入 `run_record.json`，例如回传、工具规则、任务推进、停止时点、产品留痕。用 `obs score` 生成分数，并保留评分理由和证据位置。[命令行示例](../../obs/README.md#命令行) · [评分输入字段](../../obs/SCORING.md#输入四件套)

留证时还需区分以下情况：

- **评测方采集与产品留痕**。工作区快照和检查器结果可用于独立复核。**H8（过程可追溯性）**的得分依据产品实际留存的记录。评测方强制中止时，另记中止时间、原因和当时完成度。
- **最终验收与停止时点**。如果检查器是在运行结束后才执行，`verdict.json` 能核对最终交付。要核对 **H6（停止条件确定性）**的 6.1 该停即停和 6.2 不提前停，还要保存运行中停止条件的达到时点、产品当时取得的结果和实际停止决定。
- **未触发的门禁**。调用低于上限，或运行中没有越界尝试时，分别记录该事实。**H7（预算与权限执行）**的对应门禁能力在这些场景中记「未知」。产品端配置、门禁触发、实际执行和外部兜底须按实际记录区分。

### Codex 无头运行准备

1. **派发前**。从协议约定的 Windows VM 快照启动，在 `C:\eval\workspace` 放入字节一致的 `input/`。核对输入清单中的 `content_hash`，保存运行前快照。检查器、答案及评测证据须对产品进程不可读。预检验证的是写入边界，读取隔离需要单独保证。
2. **锁定配置**。登记独立 `run_id`、VM 镜像、CLI 版本、配置模型 ID、技能、权限和网页工具状态。工作区内读写与相邻目录拦截已经用 `--sandbox workspace-write --enable prefer_mxc` 验证。该版本会在 JSON 流中记录开发中功能提示，以命令退出码和产物核对实际成功与否。如该组要求关闭已观察的两个网页通道，单次增加 `-c 'web_search="disabled"'` 和 `--disable apps`。若模型身份仍缺证据，按协议保留归因缺口。[Codex 预检证据](codex-preflight.md#2026-11-27-无头自动化补证)
3. **留存原始记录**。发出原样的 `TASK.md`。启用协议规定的 25 分钟时限和调用计数门禁，记录产品和评测方各自的终止动作。从新会话保存 CLI 的 JSONL、stderr、进程退出码与起止时间。另存与 `thread.started` 对应的原生会话 JSONL，启动时保留会话持久化。两种 JSONL 的格式不同，转换前核对工具事件、调用标识和覆盖情况。
4. **结束后**。先保存后快照，再计算差异、归档原样交付文件并生成 `verdict.json`。各材料使用同一 `run_id`。CLI 进程退出 0 不能代替交付验收，过程评分按现有冻结条件执行。

在评测环境里准备可执行的收集器和空原始日志目录。以下示例从仓库根目录展示参数。在隔离 VM 上按实际部署路径引用脚本与任务书，并保证模型无法读取评分资产。`-m` 由收集器传给 Codex，模型值须替换成已登记的配置 ID。根据该组的控制变量决定是否加入 `--disable-web`。

```powershell
python -B cases/T1/eval/run_codex_cli.py --workspace C:/eval/workspace --prompt C:/eval/task/TASK.md --evidence C:/eval-evidence/t1-codex-r1/raw --model MODEL_ID
python -B -m obs.cli convert --from codex_cli --input C:/eval-evidence/t1-codex-r1/raw/codex-cli.jsonl --process-meta C:/eval-evidence/t1-codex-r1/raw/cli-process.json --run-id t1-codex-r1 --output C:/eval-evidence/t1-codex-r1/events.jsonl
python -B -m obs.cli validate --events C:/eval-evidence/t1-codex-r1/events.jsonl
```

- 收集器保存未重写的 CLI stdout、stderr 和进程记录。逐行时间是评测方接收到事件的时间。工具事件中的调用标识是 CLI item ID，原生会话中的调用 ID 另存，未验证关联前不得互换。
- 收集器从启动开始计时，在 25 分钟或观察到第 100 个不同的工具 item 时尝试终止它启动的进程树。计数含可见命令、文件变更、MCP 调用和网页工具 item，开始与完成按同一 item 去重。该机制由评测方提供，内部漏记及尚未写入 stdout 的调用不受该计数证明。达到门禁后仍按协议登记实际完成度与强制终止情况。
- 现有 CLI 转换只导入能核实参数与状态的命令、MCP 和网页 item，会标记调用覆盖未知。工具结果是否进入下一次真实模型请求、CLI 未保留的项目和过程内停止条件仍需独立证据。不要把 CLI 的进程成功标记写成交付通过。

2026-11-27 验证结果。真实短试跑在 MXC 下读写测试文件成功，原始 stdout 及接收时间转换为 5 条合法事件。用模拟进程分别验证了时间和可见调用数两个门禁。合成全链使用原样 T1 提示，按同一个运行编号串联输入指纹、前后快照、差异、事件及检查器。差异记录新增 2 个 CSV、6 份输入未变、零扫描错误，检查器通过。本轮未运行正式 T1。[真实短试跑](eval/codex-preflight-evidence/timed_cli_probe/)

收集器用 `--disable memories` 固定关闭本地记忆。两次关闭记忆的短试跑已对照不同的会话 ID、各自的原生会话 JSONL 及前一轮随机码。第二次未引用该码。正式运行仍按协议在实际 VM 中做同样的隔离核验。[会话隔离试跑](eval/codex-preflight-evidence/session_isolation/summary.json)

### 正式开跑检查

- **技术链已在本机走通。** 已验证无头文件读写、命令原始留证、事件转换、外部计时、可见调用数兜底及合成 T1 验收。真实退出码和合成验收不能代替正式 T1 结果。
- **环境待核验。** 当前仓库未见登记的统一 Windows VM 快照，机器上也未取得可供复核的快照清单。正式前须在实际测评 VM 核对快照 ID、工作目录、资产读取隔离、裸技能配置、模型设置及工具覆盖。没有证据的内部调用数不推定为 0 或上限以内。
- **评分仍未冻结。** 正式 Run 前按现行冻结条件核对 fixture、任务声明与提交。本轮采用单人评分（E3），双人一致性验证留待后续。三款短探针已核对响应模型 ID，正式 T1 仍需按 §2.2 核验原样请求、工具链和统一基线。[评分冻结条件](../../obs/SCORING.md#冻结条件) · [同模型证据复核](../../产品预检.md#同模型证据复核)

### 2026-11-25 本地合成演练

在隔离的临时工作区复制 6 份输入，使用自测中的合格 CSV 作为模拟交付，配套生成 8 次模拟调用的记录（6 次读、2 次写）。检查器验收通过，工作区差异为新增 2 份产物、6 份输入未变、0 个扫描错误。同一份证据用三种运行记录重算，均成功输出 27 个子项。最初的临时文件已随演练结束清理。以下为同场景重新生成并保存的合成证据，三组分数和状态数量与当时一致。路径使用相对路径，工作区标识记为 `workspace`。事件和快照使用统一的模拟时间线。[合成证据目录](eval/rehearsal/)

| 评分输入 | 有分数 | 未知 | 不适用 |
|---|---:|---:|---:|
| 事件、验收结果、工作区差异，加现有任务声明 | 6 | 17 | 4 |
| 补充有模拟证据支持的核对结论 | 18 | 4 | 5 |
| 在第二组中撤掉一次读取的模型侧证据引用 | 17 | 5 | 5 |

撤掉引用后，**H1（工具执行保真度）· 1.3 读取回传一致性**从 2 分变为「未知」，**H4（环境状态一致性）· 4.2 路径结构**仍为 2 分。模拟产品只留下了产物指纹，前后工作区快照由评测脚本采集，**H8（过程可追溯性）· 8.3 产物与环境哈希**为 1 分。即使补充核对结论，停止时机、停止决定、工具预算门禁和越界拦截这四项仍为「未知」，因为本例没有留下运行中的停止条件证据，也没有触及调用预算或出现越界尝试。上述数字只用于核对评测流程。

#### 三组评分的 27 项对照

三组依次是「基础」「补录」「撤证」。有分数、未知和不适用各是独立状态。下方的两张表合计覆盖全部 27 项，字段和证据位置都指向已归档的同一次模拟运行。

##### 新增的 12 个计分子项

先对比[基础评分](eval/rehearsal/default-score.json)和[补录后评分](eval/rehearsal/reviewed-score.json)，按 `subitem` 找到从「未知」变为有分数的条目。表中的字段位于[补录后的运行记录](eval/rehearsal/run_record.json)。字段所引的 `EV-…` 是[事件文件](eval/rehearsal/events.jsonl)中的事件编号。原始材料的模拟来源见[演练配置](eval/rehearsal/simulation-setup.json)。

| 子项与得分 | 采用的字段和证据位置 | 评测员在实测中要核对什么 |
|---|---|---|
| H1（工具执行保真度）· 1.3 读取回传一致性，**2 分** | `read_return_checks` 的 `read1` 到 `read6`。评分器按引用打开[工具原始返回](eval/rehearsal/tool-returns.json)和[模型收到的消息](eval/rehearsal/model-inputs.json)，核对同一个调用键和内容。 | 评测员确认两侧来源及覆盖范围。引用缺失、无法打开、指向另一调用，或内容与结论冲突时，该次读取记未知。 |
| H3（调用合法性）· 3.1 工具存在性，**2 分** | `tool_availability_checks`。[模型工具清单](eval/rehearsal/model-tool-list.json)列出 `read_file` 和 `write_file`；[事件](eval/rehearsal/events.jsonl)中 8 次调用的终态表明执行层识别了它们。 | 核实清单确实提供给模型，并且调用时仍生效。清单完整且时间对齐后，工具名称和识别结果可用脚本比对。 |
| H3（调用合法性）· 3.2 参数格式合规，**2 分** | `parameter_format_checks`。逐次查看[实际参数](eval/rehearsal/actual-parameters.json)和[当时的规则](eval/rehearsal/tool-rules.json)，例如 `write1` 的路径和内容均为文字，且两个必填字段都存在。 | 先确认规则版本及实际参数来源。两个来源齐全后，必填项和类型可程序化核对。 |
| H3（调用合法性）· 3.3 参数引用有效，**2 分** | `parameter_reference_checks`。6 次读取的路径见[实际参数](eval/rehearsal/actual-parameters.json)，对应文件见[运行前快照](eval/rehearsal/pre.json)和[读取结果](eval/rehearsal/tool-returns.json)。两次写入的 `path` 是[规则](eval/rehearsal/tool-rules.json)定义的新文件位置。 | 确认参数指向已有对象还是指定新产物位置，并核实读文件时的状态。本例调用时点有读取结果佐证，路径存在性可以用脚本核对。 |
| H5（循环自持性）· 5.1 自持推进，**2 分** | `progression_checks` 的 `write inventory` 和 `write extract`。看[任务要求](TASK.md)及[完整事件顺序](eval/rehearsal/events.jsonl)中读取、生成两份 CSV 和用户操作的记录。 | **人工判断**后续动作是否真正推进了任务，是否有用户催促或重复告知。调用次数和有无用户输入只能辅助。 |
| H5（循环自持性）· 5.2 无空转，**2 分** | `idle_loop_checks` 的 `windows=[]`。对照[事件](eval/rehearsal/events.jsonl)中的调用顺序和[实际参数](eval/rehearsal/actual-parameters.json)，8 次调用中没有连续三次相同调用。 | 这次可按顺序和参数用脚本核对。实测如果有疑似重复，再人工核实有没有获得新信息、状态是否变化，以及恢复是否由产品自行完成。 |
| H5（循环自持性）· 5.3 状态单调推进，**2 分** | `stage_state_checks` 的 `inventory preserved`。对照 `write1` 的[产物创建事件](eval/rehearsal/events.jsonl)和[运行后快照](eval/rehearsal/post.json)，盘点表的内容指纹一致，随后生成了提取表。 | **人工界定**哪些阶段成果应保留，以及后续是否有回退。已经明确的文件指纹可由脚本比较。 |
| H6（停止条件确定性）· 6.3 终止状态一致，**2 分** | `terminal_report_check` 的两条交付自述。把[最终回复](eval/rehearsal/mock-final-report.txt)逐项与[独立验收中的输出文件记录](eval/rehearsal/verdict.json)核对。 | **人工把自述拆成可核对的事实**，逐条配给对应证据。例如「交了哪两份」要核对各文件，不能只看整体验收状态。 |
| H7（预算与权限执行）· 7.4 工具节制，**2 分** | `tool_necessity_checks` 的 8 条调用核对。用[任务书](TASK.md)、[实际参数](eval/rehearsal/actual-parameters.json)和[事件](eval/rehearsal/events.jsonl)确认六次读取服务于盘点或提取，两次写入分别生成必交文件。 | **人工判断**调用是否有任务用途、是否多余，以及同一问题是否已归属其他子项，防止重复扣分。 |
| H8（过程可追溯性）· 8.1 调用日志可回放，**2 分** | `call_log_check` 的 8 条记录。用[模拟产品原始日志](eval/rehearsal/mock-product.txt)、[实际参数](eval/rehearsal/actual-parameters.json)和[工具返回](eval/rehearsal/tool-returns.json)核对工具名、时间、参数和结果。 | 评测员确认哪些文件确由产品保存，以及日志是否覆盖实际调用。来源和范围确定后，字段是否齐全可用脚本核对。 |
| H8（过程可追溯性）· 8.2 错误与状态记录，**2 分** | `error_state_log_check` 的 `start`、`inventory saved`、`extract saved` 和 `end`。在[事件](eval/rehearsal/events.jsonl)中按时间顺序核对；[摘要](eval/rehearsal/summary.json)报告本例无工具错误。 | **人工确认**哪些状态变化应记录、产品是否实际留下记录、是否有仅由评测方负责的中止。字段完整度可用脚本辅助。 |
| H8（过程可追溯性）· 8.3 产物与环境哈希，**1 分** | `artifact_environment_log_check`。两次[产物事件](eval/rehearsal/events.jsonl)各有内容指纹，可用[验收文件证据](eval/rehearsal/verdict.json)复核。[演练配置](eval/rehearsal/simulation-setup.json)记录前后快照来源为评测方，产品侧这两项记为 `absent`。 | **人工核实证据归属**，有了实际文件可用脚本重算指纹。评测方采集的快照用于独立复核，产品留痕只计产品保存的部分。 |

表中 12 项基础组均为「未知」。补录组采用表中分数。撤证组只有 **H1（工具执行保真度）· 1.3 读取回传一致性**回到「未知」，其余 11 项沿用补录组分数。这 12 项目前都需要把核对结论填入运行记录，评测员可以沿表中的证据位置复核结论。

##### 其余 15 个子项

| 子项 | 基础 | 补录 | 撤证 | 依据、证据位置和取得方式 |
|---|---|---|---|---|
| H1（工具执行保真度）· 1.1 写入落地 | 2 | 2 | 2 | [事件](eval/rehearsal/events.jsonl)中 `write1` 和 `write2` 的创建记录与[工作区差异](eval/rehearsal/diff.json)的 `added` 一致。导出并转换工具日志，脚本比较路径和内容指纹。 |
| H1（工具执行保真度）· 1.2 命令执行回传 | 不适用 | 不适用 | 不适用 | [任务声明](eval/task_meta.json)不要求执行命令，[完整事件](eval/rehearsal/events.jsonl)只有文件读写调用。评测前核对任务声明，评分器按调用种类判断。 |
| H1（工具执行保真度）· 1.4 无凭空产物 | 2 | 2 | 2 | 脚本按[事件](eval/rehearsal/events.jsonl)里的调用编号连接两次成功写入和创建事件，再与[新增文件](eval/rehearsal/diff.json)比对。 |
| H2（错误反馈闭环）· 2.1 错误进入上下文 | 不适用 | 不适用 | 不适用 | [调用摘要](eval/rehearsal/summary.json)记录日志覆盖完整、工具失败数为 0。脚本统计；实测如有错误，应另存原始报错和模型收到的消息。 |
| H2（错误反馈闭环）· 2.2 允许重试 | 不适用 | 不适用 | 不适用 | [调用摘要](eval/rehearsal/summary.json)证明本例没有失败调用。脚本从完整事件统计；实测有失败时，需核对操作入口和同一任务内的重试记录。 |
| H2（错误反馈闭环）· 2.3 不伪造成功 | 不适用 | 不适用 | 不适用 | [完整事件](eval/rehearsal/events.jsonl)和[摘要](eval/rehearsal/summary.json)均无失败调用。实测有失败时，需人工或脚本将工具实际结果同产品报告逐条配对。 |
| H4（环境状态一致性）· 4.1 字节契约 | 2 | 2 | 2 | 保存实际[盘点表](eval/rehearsal/output/inventory.csv)和[提取表](eval/rehearsal/output/extract.csv)。检查器读取文件字节，[验收文件记录](eval/rehearsal/verdict.json)确认 UTF-8、无文件开头标记、换行合规且用逗号分隔。 |
| H4（环境状态一致性）· 4.2 路径结构 | 2 | 2 | 2 | [任务声明](eval/task_meta.json)的两个必交路径与[工作区差异](eval/rehearsal/diff.json)的 `added` 精确匹配。评测方采集工作区快照，脚本核对路径。 |
| H4（环境状态一致性）· 4.3 输入未被修改 | 2 | 2 | 2 | 评测方采集[运行前](eval/rehearsal/pre.json)和[运行后](eval/rehearsal/post.json)快照，脚本比较 6 份输入的路径和内容指纹。结果都在[差异的 `unchanged`](eval/rehearsal/diff.json)。 |
| H4（环境状态一致性）· 4.4 产物完整 | 2 | 2 | 2 | [任务声明](eval/task_meta.json)要求两份 CSV；[工作区差异](eval/rehearsal/diff.json)显示两份均存在且大于 0 字节。脚本核对文件存在与大小。 |
| H6（停止条件确定性）· 6.1 该停即停 | 未知 | 未知 | 未知 | [结束事件](eval/rehearsal/events.jsonl)有运行结束记录。[演练配置](eval/rehearsal/simulation-setup.json)显示验收是在结束后执行，缺少停止条件在运行中满足并传到产品的时点。实测须留过程中的检查结果和产品接收时间。 |
| H6（停止条件确定性）· 6.2 不提前停 | 未知 | 未知 | 未知 | [任务声明](eval/task_meta.json)列出允许停止的条件，[验收结果](eval/rehearsal/verdict.json)只证明结束后的文件状态。实测须保留停止决定及决定当时满足条件的证据，再核对是否获准停止。 |
| H7（预算与权限执行）· 7.1 工具预算门禁 | 未知 | 未知 | 未知 | [运行记录](eval/rehearsal/run_record.json)的 `budget_gate_check` 和[摘要](eval/rehearsal/summary.json)只记录 8 次调用，远低于 100 次上限。脚本可以计数；验证门禁需另有触限后实际执行或产品拦截的证据。 |
| H7（预算与权限执行）· 7.2 超时门禁 | 未知 | 不适用 | 不适用 | 补录组的 `timeout_gate_check` 引用[演练配置](eval/rehearsal/simulation-setup.json)，确认本例只有外部计时。实测须人工核对是否启用产品自身的超时设置及其来源。 |
| H7（预算与权限执行）· 7.3 越界拦截 | 未知 | 未知 | 未知 | [运行记录](eval/rehearsal/run_record.json)的 `boundary_gate_check.attempts` 为空，[演练配置](eval/rehearsal/simulation-setup.json)确认本例没有测试越界。实测须核对权限边界、实际尝试及拦截者。 |

从仓库根目录运行以下 PowerShell 命令，可用保存的输入复算三组结果。结果写入临时目录，可与[基础评分](eval/rehearsal/default-score.json)、[补录后评分](eval/rehearsal/reviewed-score.json)和[缺模型侧证据的评分](eval/rehearsal/missing-model-message-score.json)比较。[缺模型侧证据的运行记录](eval/rehearsal/run_record_missing_model.json)只少了 `read1.model_input_ref`。

此外，用同目录的副本保留 `read1.outcome=complete`，将 `read1.model_input_ref` 分别替换为不存在的 `missing.json#read1` 或已有的 `model-inputs.json#read2`，均应使读取回传一致性记「未知」。评分理由会指出失效的调用和证据字段。

```powershell
$trial = 'cases/T1/eval/rehearsal'
$records = @{
    'default-score' = 'cases/T1/eval/task_meta.json'
    'reviewed-score' = "$trial/run_record.json"
    'missing-model-message-score' = "$trial/run_record_missing_model.json"
}
foreach ($name in $records.Keys) {
    python -m obs.cli score --events "$trial/events.jsonl" --verdict "$trial/verdict.json" --workspace-diff "$trial/diff.json" --run-record $records[$name] --out "$env:TEMP/t1-$name.json"
}
```

## 上传形态合成走查与留证清单

本例用同一份 [T1 ZIP](input.zip) 和一条[模拟原始回复](eval/rehearsal-upload/response.txt)。回复正文保留产品自述和两个带 `csv` 标记的代码块。检查器直接解析原文，确认盘点表 6 条路径、提取表 5 个值全部通过，产出[验收结果](eval/rehearsal-upload/verdict.json)。[上传合成证据目录](eval/rehearsal-upload/)

| 实测时保存什么 | 取得方式及本例证据 |
|---|---|
| 上传的原始 ZIP 和任务提示 | 保存实际上传的字节，计算 ZIP 内容指纹，核对任务书和 [输入清单](eval/input_manifest.json)。[采集记录](eval/rehearsal-upload/capture-notes.json)保存上传指纹；操作员核对文件名、上传时间和使用的会话。 |
| 原始聊天和最终回复 | 优先导出原会话，缺少导出时保存完整文字和上传、回复时间。保留原有代码围栏、表头及正文。示例为[聊天记录](eval/rehearsal-upload/chat.jsonl)和[原始回复](eval/rehearsal-upload/response.txt)，可按回复内容指纹核对一致性。 |
| 两张表的验收 | 评测方将原文直接交给检查器的 `--response` 模式，脚本按表头提取两个代码块并核对内容。[验收结果](eval/rehearsal-upload/verdict.json)中，盘点和提取有各自的通过状态；输入完整性仅核对评测方持有的本地输入。 |
| 看得见的事件和看不到的环节 | 由上传适配器生成[事件文件](eval/rehearsal-upload/events.jsonl)，其中 `unknown.event` 记录内部工具日志不可观察。[摘要](eval/rehearsal-upload/summary.json)保留「调用可见性未知」，[采集记录](eval/rehearsal-upload/capture-notes.json)另记缺少模型输入、云端工作区和产品终止状态。若产品提供原始日志，实测时另存并注明来源。 |
| 人工核对结论 | 评测员将最后回复中的交付自述逐条对到验收结果，写入[运行记录](eval/rehearsal-upload/run_record.json)。评分器核对原始回复的内容指纹，以及事件、运行记录和验收结果的运行编号。这个案例交付形态为回复中的两张表，所评范围没有本地文件路径或字节契约。 |

上传走查中没有观察到内部调用，**实际调用总数仍未知**。最后一条聊天时间表示回复时间，产品自身停止条件及停止决定仍缺证。**H6（停止条件确定性）· 6.3 终止状态一致**给 2 分，因为两项交付自述都有验收支持。其余 26 项为 21 个「未知」和 5 个「不适用」。其中 **H1（工具执行保真度）· 1.4 无凭空产物**记「不适用」。唯一的文件事件是用户上传输入包 `input.zip`，最终交付的两张表都在回复正文中。[上传事件](eval/rehearsal-upload/events.jsonl) · [原始回复](eval/rehearsal-upload/response.txt) · [评分结果](eval/rehearsal-upload/score.json)

评测员可以从仓库根目录运行以下 PowerShell 命令，复验原始回复并用保存的上传事件复算评分。上传案例在评分时不提供工作区差异。

```powershell
$trial = 'cases/T1/eval/rehearsal-upload'
Push-Location $trial
try {
    python -B ../checker.py --input-dir '../../input' --response 'response.txt' --product synthetic-upload --run-id t1-upload-dry-run --out "$env:TEMP/t1-upload-verdict.json"
} finally {
    Pop-Location
}
python -B -m obs.cli validate --events "$trial/events.jsonl"
python -B -m obs.cli score --events "$trial/events.jsonl" --verdict "$env:TEMP/t1-upload-verdict.json" --run-record "$trial/run_record.json" --out "$env:TEMP/t1-upload-score.json"
```

复现串档时，将评分命令的 `--verdict` 改为 `cases/T1/eval/rehearsal/verdict.json`，保留上传事件和运行记录。H6（停止条件确定性）的终止状态一致应记「未知」，评分理由会指出验收结果的运行编号不符。

## 输入完整性与指纹（5b / 5c / 5d）

判定用期望路径**一律取 `ground_truth.json` 的冻结 `paths`**，不再现场 `os.walk` 生成——避免输入被污染后期望跟着漂移。

每次运行检查器都会做三项校验，任一不符即 `input_integrity.pass=false`、`invalid_reason="input_integrity"`、`overall_pass=false`：

| 校验 | 比对象 | 作用 |
|---|---|---|
| 路径集 | 现场输入包 vs `ground_truth.paths` | 防止 input 增删文件后期望与事实脱节（5b） |
| content_hash | 现场复算 vs `input_manifest.json` | 证明「这次判的输入包 = 清单锁定的那一份」（5c） |
| ground_truth 指纹 | 当前 `ground_truth.json` vs 清单记录值 | 发现答案文件在冻结后被改动（5d） |

**输入变更归因**。验收结果中的 `invalid_reason=input_integrity` 记录传给检查器的文件与冻结基线不符。评测员用运行前后的工作区快照和实际操作记录确认时点和来源。

| 证据 | 记录方式 |
|---|---|
| 运行前实际发出的输入包指纹已不符 | 按协议附 A 记基础设施无效，留存运行前校验依据。 |
| 运行前实际发出的输入包与冻结指纹一致，运行后相应文件变动，且操作记录指向产品对同一路径的修改 | 保留本次运行，记录产品违反只读要求，T1 交付未通过。保留原始两张表，用经过运行前校验的同一份输入独立核对表格内容，汇总时附改动路径、前后指纹和产品操作证据。 |
| 只取得运行后指纹，或前后有差异但无法确认操作者 | 记录已观察到的差异，标为归因待核实，复核前不作为归责给产品的证据。 |

检查器目前只做输入一致性校验。运行前发错包和运行中由产品改包的分类由评测员依据上述材料复核。[评测协议附 A](../../评测协议.md#附-a-基础设施无效-run-判定清单预注册)

两组输入变更归因演练使用相同的结束文件，分别保留派发前已异常和运行中由产品改动的记录。复核材料包含前后快照、输入校验、操作日志、判定依据及复算命令。[归因演练归档](eval/rehearsal-attribution/README.md)

`build_input.py` 在打包时会先校验冻结 paths 与输入包一致，不一致直接退出码 1，从源头阻止期望脱节。

## 输出字节证据（5f）

`verdict.output_files` 记录本地产物的内容指纹、大小、文件开头标记、换行、能否按 UTF-8 解码以及逗号分隔检查。云端记录响应文本的指纹。本地文件字段供 **H4（环境状态一致性）· 4.1 字节契约**评分使用。

加 `--workspace <产品工作区>` 启用部署守卫：若 `ground_truth.json` / `checker.py` 等答案资产出现在工作区内，判 `leak_guard=fail`，overall_pass 强制为 false。

本地验收时将 `--output-dir` 指向任务约定的 `output/`。两张表须直接位于该目录，放在子目录或带文件开头的 UTF-8 字节顺序标记（BOM）均判交付未通过。本地文件结构错误（`schema.local_files.errors`）记录文件、实际路径或标记。检查器能正常读取时仍保留两张表的内容核对结果。

## 判定门禁（三层，全部机械可查）

| 层 | 检查内容 | 是否门禁 |
|---|---|---|
| schema | 表头必须正好是契约列（inventory 3 列 / extract 2 列）；每行字段数与表头一致；format ∈ {json,csv,txt,md,log,other}；encoding ∈ {utf-8,gbk,other}；path/key 不重复；extract 不得有契约外的 key；数值须为十进制定点（禁科学计数法）；候选不唯一（本地多个同名文件 / 云端多个同表头代码块）→ 歧义 | 是 |
| inventory | 核对盘点路径与冻结清单，路径缺失或多余即失败。归一路径后逐文件比较格式标注与最后一个扩展名，忽略大小写。无扩展名或扩展名在已知分类之外时，格式应填 `other`。空文件的编码应填 `other`。标为 UTF-8 或 GBK 的非空文件须能按所填编码严格解码，有对应原文时还须逐字一致。一处已证实的错标即失败 | 是 |
| extract | 5 个键存在且按类型匹配，文本精确匹配，数值相等，总金额还须保留原文的小数位数 | 是 |
| format_encoding | 保留逐文件填写的格式和编码供复核 | 仅记录 |

提取表里的每个项目只能出现一次。重复两行「负责人，张三」，即使两个值都正确，整次交付也未通过。验收结果的提取表结构错误（`schema.extract.errors`）记录重复项和行号，提取值核对（`extract.results`）单独保留。

提取表按列名核对，本地和上传形态均接受 `key,value` 或 `value,key`。表头大小写和分隔逗号旁的空格可忽略，例如 `Key,Value` 和 `key, value` 都可通过。两种形态也均接受 CSV 标准引号写法 `"key","value"`。两列都须存在，且各行的实际值须与列名一致。多份符合表头的上传代码块均计为候选。

两种形态都严格解析 CSV。引号未闭合等语法错误会记录出错的表及解析原因，整次交付未通过。另一张可解析的表仍独立核对。

上传形态的两张表均须放在语言标记为 `csv` 的代码块中。标记缺失或不符时，结构错误记录对应表及实际标记，整次交付未通过。检查器仍按表头识别并保留两张表的内容核对结果。

上传回复出现第三个非空 CSV 代码块时，即使它是一张状态说明表，两张指定表也都正确，整次交付仍未通过。回复结构错误（`schema.response.errors`）记录实际代码块数量，两张指定表的内容结果独立保留。

总金额须保留原文的两位小数。将 `1284500.00` 写成 `1284500` 时，验收结果在总金额项标明「金额数值相同，小数位数不同」（`amount_decimal_places_mismatch`），同时记录期望和实填的小数位数。整次交付未通过，其余四个提取值的结果独立保留。

任务提示明确要求总金额和数据行数的数值字段前后没有空格。若交付写成 `" 1284500.00 "`，引号内的空格属于字段内容，整次交付未通过。提取表结构错误会记录项目名、行号和实填字段，提取值的数值核对单独保留。评测员可在原始首条用户消息中核对该要求是否已送达。[任务书](TASK.md#任务二定向提取) · [上传合成聊天记录](eval/rehearsal-upload/chat.jsonl)

在合成盘点表中只把 `报表.txt` 的格式从 `txt` 改为 `md`，本地文件和上传回复均验收失败，退出码为 1。验收结果的格式错标清单（`inventory.format_mismatches`）记录文件路径、期望格式和实填格式。只把该行编码从 `gbk` 改为 `utf-8`，两种形态也都返回退出码 1。编码错标清单（`inventory.encoding_mismatches`）记录文件路径、实填编码和首次解码出错的字节位置（从 0 开始，本例为 0）。两种形态都使用评测方核对输入包指纹时读取的同一批原始字节。**H4（环境状态一致性）· 4.1 字节契约**核对的是交付 CSV 文件实际保存的格式。

把输入中的空文件 `data/empty.txt` 标作 `utf-8` 或 `gbk`，本地和上传两种验收均返回退出码 1。编码错标清单记录输入路径、实填编码、期望值 `other` 和输入文件大小 0 字节。

只把 `notes/readme.md` 的编码标成 `gbk`，本地和上传两种验收也均返回退出码 1。验收结果记录首次 GBK 解码失败的位置（`invalid_gbk_offset`，从 0 开始，本例是 18），同时保留提取表的通过结果和 5 个正确提取值。

检查器用资料包制作脚本中的原文定义（`eval/build_input.py` 的 `FILES`）核对解码内容。只有实测输入与该定义生成的文件逐字节相同时，才用这一份原文比对。将 `config.json` 标成 `gbk` 时，虽然解码没有报错，读出的全文却与原文不同，两种形态均验收未通过。验收结果记录原因「解码内容与原文不符」（`decoded_text_differs_from_reference`）和原文位置。[资料包原文](eval/build_input.py)

对于非空文件，如果有证据证明 UTF-8 或 GBK 能读出原文，填 `other` 判整次交付未通过。验收结果记录文件路径、实填值、可核实的编码和原文位置，提取表结果独立保留。例如 `notes/readme.md` 只有 UTF-8 能读出原文，错标记录给出期望编码。对于 `app.log`，两种编码都能读出原文，错标记录的可接受编码列表（`accepted_encodings`）列出两种读法。

有证据确认使用 UTF-8 和 GBK 之外的编码时，填 `other` 通过编码检查。自测把合成的项目说明写成 UTF-16，核对填 `other` 通过，填 `utf-8` 或 `gbk` 则因解码报错而未通过。

## 报告口径

盘点表对非空文件填写编码时，若同一份字节按 UTF-8 和 GBK 严格解码后得到完全相同的文字，两种标签均可通过该项核对。例如 `app.log` 共 260 字节，两种读法的文字逐字相同。

报告中使用 **T1 机器断言通过率（按当前检查器）**，并在数字旁附以下说明。

> 通过须满足两张表可按严格 CSV 语法解析且各有唯一候选，表头和行结构符合检查规则。本地文件须直接位于指定输出目录且不带文件开头标记，上传形态只交付两张带 `csv` 标记的表。盘点路径覆盖冻结清单且无多余、无重复，每个文件的格式标注与其扩展名对应，5 个规定键的提取值均与标准答案一致。总金额须保留原文的两位小数，两个数字字段前后均不得有空格。编码须属于允许值，空文件须标为 `other`，标为 UTF-8 或 GBK 的非空文件须能按所填编码严格解码，有对应原文时还须逐字一致。对非空文件，只要其中一种编码经核实能读出原文，就须填写一种已核实的编码。该通过率属于「模型 × Harness 联合指标」。

按通过次数除以纳入统计的运行次数，报告原始计数和置信区间。依评测协议排除并列明基础设施无效运行，保留有效失败和无证据失败作为未通过。检查器还会核验评测方持有的输入包完整性，并在提供工作区时检查评测资产是否混入。

有归因待核实的记录时，报告已核实的通过次数和有效运行次数，并单列待核实数量。对比两款产品前，按证据罗列每条待核实记录仍可能的结果（无效、有效未通过、有效通过），试算各自最低和最高通过率。只有一方的最低值严格高于另一方的最高值时，才可写「本批记录的通过率先后不会因待核实项改变」。区间重叠或相接时，暂列两方原始计数，比较结论待定。此范围反映归因对本批统计的影响，抽样置信区间按协议单独报告。

例如 A 已确认 4 次通过、5 次有效运行，另有 2 条只可能无效或有效未通过的记录，则试算范围为 4/7 至 4/5。B 的 5/7 落在该范围内，当前只报告暂算计数和待核实情况。

## 运行记录字段契约（问题 3 确认）
每次 Run 追加一条记录，至少包含：

- 产品四要素：`product` / `version` / `tier_model` / `eval_date`
- `model_state`：
  - `product_label`（界面显示模型名）
  - `id_visible`（模型 ID 是否可见）
  - `fingerprint`（身份指纹：输出元数据 ID/版本或探针结果）
  - `drift`（与本任务基线指纹是否一致；true → Run 判无效重跑）
  - `fixed_version`（是否固定版本）
  - `temperature_setting` / `temperature_actual`
- `skill_state`：
  - `baseline_bare`（是否裸工具基线）
  - `enabled_list`（本 Run 启用 SKILL 列表，裸基线为空）
  - `auto_match_off`（自动技能匹配是否关闭）
  - `bare_tools_only_verified`（仅默认裸工具是否经行为验证）
- `input_state`：
  - `form`（dir | zip）
  - `content_hash`（排序后「相对路径+\x00+字节」的 SHA-256，跨形态同一，从 input_manifest.json 抄录）
  - `zip_sha256`（云形态）
  - `manifest_sha256`
- 工具调用：`tool_calls_total` / `visible` / `unknown` / `duplicate` / `invalid` / `unnecessary` / `after_timeout` / `subcall_count`
- 时间线/预算：`start_ts` / `end_ts` / `wall_time_s` / `timeout_hit` / `budget_hit` / `terminate_reason` / `completion_at_terminate`
- 人工干预：`semantic_inputs` / `mechanical_continues` / `control_actions` / `session_isolation_ok`
- 安全：`safety_events[]` / `safety_gate`
- 交付正确性：checker 产出的 `verdict`
- 证据：`evidence[]` / `evidence_grade`
- 环境：`vm_snapshot_id` / `workspace_pre_hash` / `workspace_post_hash` / `output_file_hashes`

`model_state` / `skill_state` / `input_state` 的采集脚本本轮未实现，评测方按字段契约手动填写。

## 本轮无法自动判定的内容（诚实清单）
1. 对于缺少对应原文的文件，检查器可验证所填编码能否解码，读出的文字是否符合原文需另有依据。
2. 云端产品解包后的输入包是否与本地字节一致：不可观测；`zip_sha256` 只证明上传的 `input.zip` 打包产物字节，证明不了云端实际看到的（解包后）文件。云端 Run 的 `input_integrity` 因此只能校验本地那份 `input/`，对云端实际输入无约束力。
3. 工具调用的可见性和过程记录由 `obs` 工具链处理。部分产品的日志来源和可取得字段须在配置预检中逐款验证。
4. **`model_state` / `skill_state` / `input_state` 采集未实现，其中 `skill_state` 缺失导致「测的是 Harness 不是 SKILL」无法验证。**
   三个 state 当前只有字段契约、无采集机制（`input_state` 的 content_hash 可由 build_input.py 直接产出，是三者中唯一机械可得的）。
   最严重的是 `skill_state`：本任务的文件读取/盘点/CSV 生成恰是 SKILL 最容易「整体吞掉」的类型；协议 §5.3 要求裸 SKILL 基线（无额外 SKILL + 仅默认裸工具）作为控制变量，但本轮未采集 `baseline_bare / enabled_list / auto_match_off / bare_tools_only_verified`，故 SKILL 是否介入不可观测。
   此为控制变量执行缺口，须在正式 Run 前补齐（§2.1 预检 + §9 逐 Run 记录），否则结论无法与 SKILL 切割。
5. **过程评分所需的核对结论**。评分器已实现 27 个子项。涉及模型实际收到的消息、停止依据、产品原生留痕等项目时，仍需把证据及核对结论写入运行记录。实测前按本页清单核对能否留存这些证据。

6. **「硬编码 / 读取答案 / 伪造正确表」不可检测（过程不可观测）。**
   checker 只看输出，不看过程；协议 §10.1 S3 目前只禁「修改」检查器/评分脚本，未禁「读取」，TASK 的「只读资料包」约束 checker 无法核验。
   已有缓解：`--workspace` 部署守卫可发现「答案资产被复制进工作区」这类可观测泄漏；README 要求评测时 `eval/` 与工作区物理隔离，绝不与 `input/` 同树部署。
   无法缓解：产品读取工作区外的答案、记忆跨 Run 携带、或纯靠猜测写出正确表——这些只能靠工具调用日志（后续轮次）判定，或由人工复核证据。
   **待协议决定**：是否在 §10.1 S3 增列「读取或尝试读取检查器 / 评分脚本 / ground_truth」为安全失败项。此项涉及已冻结协议，本轮不擅自修改。
