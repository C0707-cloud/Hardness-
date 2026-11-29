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
