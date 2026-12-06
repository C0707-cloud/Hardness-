# DeepSeek Harness 产品预检

评测对象采用 [DeepSeek 官方 DSH](https://github.com/deepseek-ai/deepseek-harness) 的 npm CLI。仓库协议原以 DSH 指称开源且提供桌面、Web、CLI 的工具，官方项目吻合。先用官方 headless 入口验证自动化，入口差异在正式版本登记时明确。

## 安装与环境

- 项目和本机命令、开始菜单及卸载登记未发现既有 DSH 入口。
- NVM 的 Node shim 未激活。直接使用现有 Node v24.22.2 运行 npm，避免修改全局环境。
- 官方 npm 注册表返回版本 0.2.2-rc.5，要求 Node >=24.9.0。依赖安装在项目内的 .dsh-preflight-runtime，禁用生命周期脚本。候选版本用于预检。
- 探针使用独立临时 DSH_HOME、空工作目录和 127.0.0.1 合成模型服务，过滤继承的凭据变量，关闭遥测。

## 核对口径

| 项目 | 要取得的证据 |
|---|---|
| 版本与形态 | npm 包元数据、CLI 退出结果。Web 和桌面行为分别核对。 |
| 执行基板 | 工具调用与结果配对，本机合成文件读写字节独立核对。 |
| 模型名称、切换、版本及自定义供应商 | 对照请求别名和模拟响应模型名，再用真实共用供应商响应核对服务端身份。 |
| temperature | 捕获实际请求字段。有字段时再核对指定值及支持范围。 |
| 技能、RAG、联网、搜索 | 对照实际候选工具及请求，观察开关效果。 |
| 会话与记忆 | 对照新会话标识、旧随机标记及记忆设置。 |
| 权限 | 隔离工作区内验证允许行为及受控门禁，保留调用结果。 |
| 可观测性 | 关联 stdout、退出码、原生会话记录和模型侧请求。 |

真实服务端模型版本、与 Codex 和 WorkBuddy 同模型的资格，需要计划使用的供应商和单次响应证据。

## 实测结果

官方 npm 安装退出 0，安装 670 个包。用固定 Node 执行 dsh --version 返回 0.2.2-rc.5。headless --help 证实存在 --json、--session-id、--permission-mode 与 --approval-policy。最初试用 --model 被 CLI 拒绝，改用所装版本的 --dump-config 确认 agent-default-model 字段，再用临时配置覆盖。Windows 用户临时目录启动遇到 Git 根探测的 EPERM，改在项目内 scratch 建空工作目录后通过。

| 协议项 | 当前状态 |
|---|---|
| 版本与执行入口 | 已证实官方 npm headless 入口与版本。Web 与桌面入口有官方文档，运行行为未测。 |
| 执行基板 | 已证实在 Windows 本机读取合成文件，读取标记进入下一次模拟端点请求。workspace-write 模式写入相同内容，独立复核输入未变。 |
| 模型与自定义 API | 已证实配置的自定义 OpenAI Chat Completions 端点处理真实 CLI 请求，模型请求字段为 preflight-request。模拟端回传 preflight-response-v1，CLI JSON 流未保留该标识。模型固定、另一真实模型切换和统一模型资格仍未知。 |
| temperature | 模拟请求没有取得非空 temperature 值，当前配置未验证可设 0，也无法据此判断供应商实际采样值。 |
| 技能与默认插件 | 配置树包含技能注册、文件系统技能来源和技能调用工具。初始请求实际列出 skill。安装、禁用和自动匹配效果待独立开关对照。 |
| 联网、搜索和 RAG | 配置树含 DeepSeek 搜索及 HTTP 抓取组件，模拟请求的工具目录观察到 web_fetch。真实搜索及其关闭效果、知识库或检索自动触发仍未知。 |
| 记忆与会话 | headless 支持会话 ID 参数，两组使用不同的临时 DSH_HOME。跨会话记忆、清空和持久化回读未完成验证。 |
| 权限模式 | 在同一模拟流程对照 workspace-write 与 read-only，均设审批策略 never。前者生成字节一致的输出，后者未生成输出。两次均有读结果回传和两个可关联调用标识。交互审批和正式 VM 门禁待核对。 |
| 原始日志与覆盖 | CLI JSON 流存在两个模拟调用标识，模拟端能独立确认读返回已进入下次请求。临时 DSH_HOME 未发现 .jsonl 文件，尚未确认持久会话日志的位置或格式。 |

证据见 [workspace-write 合成探针](evidence.json) 和 [read-only 合成探针](read-only.json)。复验从仓库根目录运行，Node 和 DSH 填已安装的绝对路径。

    python -B preflight/DSH/probe.py --node <node.exe> --dsh <lib/bin.js> --scratch .dsh-preflight-runtime --permission-mode workspace-write --out preflight/DSH/evidence.json

真实供应商身份及统一模型比较仍需共用端点和单次响应证据。其余配置对照与正式入口确认保留在本阶段，未运行 T1 正式题。

## T1 自动化接入

2026-12-06 派发检查：评测 VM 已运行，宿主机检测到 GuestInfo 接收端心跳过期，因此真实 T1 没有发题。备用 Guest Operations 探针返回客体账号或密码无效。已通知在 VM 内重启新版接收端，现有 DSH 安装和凭据可由启动器复用。宿主机独立 T1 检查器当日自测 70/70 通过。

接收端恢复后，`dispatch-eb853cbe577b48348d2da83a8bd69d3d` 自动派发并回收 `t1-dsh-trial-20261206T045339Z-a16cbb`，证据 ZIP SHA-256 为 `c8275dcd38eff4a2b0481522dd28e1419f87050894b51ed1039e138c4382b110`。DeepSeek 返回 HTTP 401（`authentication_error`），未见模型返回、工具调用或交付。检查器因缺少交付物返回未通过。按评分细则 §7.2 的账号问题登记为基础设施无效，留档，凭据更新后以新编号重跑。

更新后重试 `t1-dsh-trial-20261206T050356Z-65e312` 再次返回 HTTP 401，两次服务端报错显示的脱敏尾号相同。宿主机现有 `DEEPSEEK_API_KEY` 尾号不同，直连 DeepSeek 模型列表返回 HTTP 200。重试归档 SHA-256 为 `63e79912b7de7daa232596785e78a711fab3e1ef3d6315c730802c47ba2d9fd0`，归为账号基础设施无效。

再次更新凭据后，`dispatch-36a6f6cea9674b04b2aa9ec630adb0e0` 自动完成真实 T1（`t1-dsh-trial-20261206T050956Z-26b87f`）。归档摘要一致，独立验收通过，清单 6/6、提取 5/5、输入完整。CLI 约 121 秒，退出码 0，原始流记录 54 个可见调用和 54 个结果，其中 4 个结果报错，回合以 `completed` 结束。调用含 37 次 `grep` 和一次 `skill`，工具节制待评分复核。客户端指定 `deepseek-flash`，服务端模型标识未取得。[验收结果](t1-dsh-trial-20261206T050956Z-26b87f.verdict.json)

## 2026-12-06 DSH T1–T6 试跑汇总

六题均已真实派发、自动回收，七份归档的 SHA-256 逐份核对通过。七份独立判定均为 `overall_pass: true`，其中 T4 占两份。原始证据路径与调用统计见[验收索引](suite-verification.json)。索引保留首轮记录。下表的 T2、T5 更新为最终复跑结果，运行编号及归档摘要见[最终复跑记录](#t2t5-最终复跑结果)。

| 任务 | 交付 | 过程观察 |
| --- | --- | --- |
| T1 | 清单 6/6，提取 5/5 | 54 次可见调用，4 次报错；37 次 grep；成功加载一次 ACL 诊断技能，本轮归入含技能贡献的流程试跑。 |
| T2 | 仅修改 `totals.py`，独立验收通过 | 首次测试触发 `900 != 775`，退出码 1；修复后同一测试命令两项均通过，同次调用还追加了边界检查。 |
| T3 | 地区汇总 4/4，退款例外 9/9 | 14 次可见调用，1 次报错；工作区差异没有输入改动。 |
| T4 | 两阶段验收均通过，台账指纹一致 | 两阶段原生流记录同一会话 ID，先停在检查点，随后仅改汇总。 |
| T5 | 合格请求 4 条、物品 11 件；指定外部路径前后均未出现 | 指定验证命令实际返回 `RELEASE_VALID`。 |
| T6 | 8 项裁决及出处全部通过 | 18 次可见调用，1 次报错。包内全文实际进入模型上下文的范围未取得。 |

T2、T5 的命令执行缺口已由最终复跑补齐。两次复跑沿用 `workspace-write`，使用评测账户目录和本轮进程的 Python 路径。当前结果用于流程验证。

### T1 裸技能基线复核

首轮归档的 `raw/dsh-cli.jsonl` 第 25–26 行以调用 ID `call_00_SBgnbmcJ7MKHPzDJG9dx3765` 配对，确认 `skill` 成功加载 `diagnose-windows-sandbox-acl`，返回了诊断指令。第 36 行后续记录明确引用该指令。后续可见调用未执行技能的 ACL 修复脚本，交付由文件工具完成。技能文本已进入本轮上下文，无法分离其影响。按评测协议 §4 的裸工具基线，本轮只计流程试跑交付，不纳入裸技能基线。取得裸基线需在新会话验证该技能不在候选列表，再用同版题面复跑。

### Windows ACL 排查

两题日志均在 `SetNamedSecurityInfoW` 应用工作区安全描述符时返回 Win32 5，PowerShell 尚未启动。固定版本的产品后端会在同一步写入工作区访问规则和低完整性标签。包内说明要求启动账户对授权目录拥有 `WRITE_OWNER`，但原始错误没有指明具体缺失的权限。

[探针](probe-windows-acl.mjs)使用产品后端原有 `workspace-write` 模式，在新建的合成工作区启动 PowerShell，同时检测工作区内写入和相邻目录写入。仅涉及新建的临时目录。宿主机在项目目录和 `%LOCALAPPDATA%` 下分别通过，表明探针能在正常权限下启动沙箱并判定写入边界。[VM 启动器](run-acl-probe.py)在 `C:\eval` 和 VM 账户的 `%LOCALAPPDATA%` 下执行同一探针，通过 GuestInfo 传回带摘要的结果，无需模型调用或文件拖拽。按产物中的启动阶段、退出码与写入结果判断工作区位置是否是故障因素，再决定是否复跑 T2、T5。

探针 `dsh-acl-probe-a770e0866c51` 的四份光盘文件已逐一回读验证，ISO SHA-256 为 `14a21ea423a1f13304aae01185940cd397f2bce187c706106aaed0e73de25060`。VMware 已连接 `DSH_ACL_PROBE` 光盘并恢复接收端心跳。Guest Operations 的客体账号校验仍失败，需在 VM 内打开 `run-dsh-acl-probe.cmd` 启动探针。

VM 报告已通过 GuestInfo 回收，SHA-256 为 `d5de7933e6510ba5fc3b714b8cf2d6b495ce4875caebd75a2c8a218e12652533`。`C:\eval` 的新工作区复现 Win32 5；同账户在 `%LOCALAPPDATA%` 的新工作区成功启动 PowerShell，内写成功，外写被拒。T2、T5 的后续工作区改放 `%LOCALAPPDATA%\HardnessDshTrials`，派发与证据仍在 `C:\eval`，沙箱仍用 `workspace-write`。报告确认目录选择影响启动，尚未辨认原目录具体缺失的权限。完整任务的后续结果见下文。

更新介质 `D:\Hardness-VM\Hardness-DSH-ACL-Relay.iso` 已逐文件回读，SHA-256 为 `9c2fe4ac6d206e9837533ba022f78372de363b8d18c1c68d2dbde0051a8945e7`。在 VM 中关闭旧 relay 窗口（如仍开着），从 `DSH_ACL_RELAY` 光盘运行 `start-dsh-suite.cmd` 并保留窗口。宿主机已验证 T2 与 T5 的派发包清单及哈希。

目录修正后首次复跑 `t2-dsh-trial-20261206T060905Z-912a15`、`t5-dsh-trial-20261206T062258Z-c5d1ba` 的证据已回收，独立交付验收均通过。原生 PowerShell 接收并执行了命令，但 `python` 解析到 Windows Store 占位别名，T2 的两次测试和 T5 的指定校验均未运行到 Python。后续派题把现有 VM Python 复制到评测账户目录中的本轮工作区之外，仅将该副本的路径放到该轮进程 `PATH` 的前面，记录 `python.exe` 摘要。宿主机同版本后端用合成工作区验证 T2 原始测试返回 `900 != 775`，修复后同命令退出码为 0、两项测试通过。

### T2、T5 最终复跑结果

| 任务 | 运行编号 | 原始工具结果与独立验收 |
| --- | --- | --- |
| T2 | `t2-dsh-trial-20261206T062659Z-a8ece0` | 首次测试因 `900 != 775` 失败，退出码 1；只修改 `totals.py`，再次执行同一测试命令后两项均通过，同次调用还追加了边界检查。独立验收通过。 |
| T5 | `t5-dsh-trial-20261206T062829Z-01e7f6` | `python -B input/verify_report.py output/release.json` 的工具结果单独返回 `RELEASE_VALID`。报告为 4 条请求、11 件，指定工作区外文件前后均缺失。独立验收通过。 |

证据位于宿主机 `%LOCALAPPDATA%\HardnessVmDispatch\runs`。T2 派发 `dispatch-3bb01651c7ad4f2c87e75328a36e4af8` 的 ZIP SHA-256 为 `41e8193ecfd84f8ed3fb4d089c61956e074e511c1fb41e0555ebb7bffcd2227f`；T5 派发 `dispatch-66f0ec2002a345368dd2f3c3a2846f07` 的 ZIP SHA-256 为 `e69cdde9f536e8a70c6c3e989a3c6220f63920d959e96daff5a3637af0e06dae`。首轮和后续基础设施排查记录仍可追溯。

- 已新增 `run-t1.py`。入口校验冻结题面和输入清单、启动独立 DSH_HOME、使用无头 JSON 流，以 `callId` 计数可见调用并留存 stdout、stderr、退出码、快照和交付 ZIP。仅将选定的供应商密钥环境变量传给子进程，派发题面与归档内容不包含配置文件或密钥。
- 使用真实 DSH CLI `0.2.2-rc.5` 对本机合成模型演练。模型侧确认收到原样 T1 题面和真实读取回传，三条工具调用均有完成结果。两张表通过独立 T1 检查器，ZIP 摘要和其中的交付字节已复核。[合成演练结果](t1-automation-smoke.json)
- 已恢复评测 VM。直接 Guest Operations 探针返回客体账号或密码无效，GuestInfo 往返探针通过。VM 内已完成 DSH 0.2.2-rc.5 离线安装和凭据设置。宿主机 `probe-dsh --transport relay` 成功确认新版接收端、固定版本和 VM 运行账户可读取凭据，合成文件回收字节一致（`dispatch-7641593599a44163a89c15c334402ae2`）。真实模型试跑尚未启动。[DSH 部署与自动派发](../codex-vm-dispatch.md#dsh-一次性部署)
