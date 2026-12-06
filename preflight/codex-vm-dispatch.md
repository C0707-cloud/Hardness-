# Codex VM 自动派发与回收

在 Windows 宿主机的仓库根目录执行。使用已部署的评测 VM、正在运行的 VMware Tools、现有 Python/Codex 运行时和已登录的 Codex 试跑配置。虚拟机挂起时先恢复。脚本默认使用 `D:\Hardness-VM\T1-Win11\Hardness-T1-Win11.vmx`，也可在 `probe` 或 `run` 后指定 `--vmx`。

## 首次配置

在宿主机 PowerShell 中保存虚拟机内的 Windows 登录账户。输入账户密码，Windows PIN 无法用于 VMware Guest Operations。

```powershell
$folder = Join-Path $env:LOCALAPPDATA 'HardnessVmDispatch'
New-Item -ItemType Directory -Path $folder -Force | Out-Null
$credential = Get-Credential -Message 'Windows account inside the Hardness evaluation VM'
if ($credential) {
    $credential | Export-Clixml -LiteralPath (Join-Path $folder 'guest-credential.xml')
}
```

Windows 将密码加密给当前宿主机账户。针对启用加密的评测 VM，脚本使用 VMware Workstation 为该 VM 保存在 Windows 凭据管理器里的加密密码。两类密码都由 `vmrun` 通过进程参数接收，有本机权限的进程监控工具可能看到该参数。派发归档和脚本日志不记录密码。

## 派发和续收

```powershell
python -B preflight/dispatch-codex-vm.py probe
python -B preflight/dispatch-codex-vm.py run T6
python -B preflight/dispatch-codex-vm.py fetch <dispatch-id>
```

当前入口支持 T1、T3、T6。一次派发占用一台 VM。T2 的验收需要在隔离环境中执行被测 Python，T4 有独立的中断和改规步骤，T5 仍按现有专项流程运行。

每轮在 `%LOCALAPPDATA%\HardnessVmDispatch\runs` 下建立独立目录。脚本打印派发编号和目录，保存输入包、完成标记、VM 运行日志、证据 ZIP、解包后的复核材料以及检查器判定。模型实际试跑编号取自证据 ZIP 的 `trial.json`。

VM 工作区保留在本轮 `C:\eval\dispatch-<id>` 下。Guest Operations 逐文件传输；VM 使用新目录解包并核对题面和输入指纹，再运行现有 Codex 试跑入口。VM 在证据 ZIP 完整写入后发出完成标记，宿主机取回并核对 SHA-256 和运行编号，然后在宿主机运行对应检查器。共享目录无需开启，标准答案和检查器留在宿主机。

如宿主机等待超时、退出或复制失败，用原派发编号执行 `fetch`。它只回收已启动的任务。如果完成标记存在但没有产物，先阅读本轮 `guest.log`。

## Windows 账户密码不可用时

在 VM 内挂载宿主机上的 `D:\Hardness-VM\Hardness-Dispatch-Relay.iso`，双击 `start-relay.cmd`，保留其窗口。启动器把接收脚本复制到 `C:\eval\hardness-relay.py`。之后重新启动接收脚本可在 VM 的 PowerShell 执行以下命令。

```powershell
& C:\eval\runtime\python\python.exe -I -B C:\eval\hardness-relay.py guest-relay
```

宿主机通过 VMware Tools 的 GuestInfo 通道发送分块任务包，并按同一派发编号回收分块证据。通道不用 Windows 客体账户密码，也无需共享目录或开放网络端口。脚本仍会校验整个传输件及运行编号。VM 关机或还原前先收回已完成的归档。

```powershell
python -B preflight/dispatch-codex-vm.py probe --transport relay
python -B preflight/dispatch-codex-vm.py run T6 --transport relay
```

`fetch` 会使用原派发记录中的传输方式。

## 后续产品接入

后续真实试跑以自动化派发、回收和验收为默认流程。GuestInfo 通道负责 VM 与宿主机之间的传输。每个产品使用自己的启动和原始日志采集入口，继续复用同版题面、输入指纹、独立工作区、完成标记、归档摘要和检查器。记录派发编号与产品运行编号，等待或回收异常时优先续收原派发。

| 产品入口 | 接入方式与当前证据 |
| --- | --- |
| Codex CLI | T6 已真实跑通 GuestInfo 全链。T1、T3 使用同一入口构建包，真实首轮记录来自手动路线。T2、T4、T5 需把各自的专项验收接入自动化。 |
| DSH headless | 已接入 `DSH-T1` 派发与回收分支。真实 CLI 配合合成模型通过派题、留证、回收格式和宿主机验收。评测 VM 的安装、凭据设置和 GuestInfo 就绪探针均已通过。 |
| WorkBuddy 桌面 | 复用桌面入口及可导出的原生会话记录。先在合成目录验证窗口操作、结束状态识别以及产物与会话的关联。 |
| 豆包工作 | 按实际选定的入口接入。CLI 可沿现有命令探针适配，桌面需独立验证界面触发和原始证据，按入口登记覆盖。 |
| 元宝专家模式 | 用绑定既定入口的自动化上传同版 ZIP，回收原始回复并用上传检查器验收。内部调用覆盖仍按可见证据登记。 |

输入包应保留题面、原始资料和运行所需组件，检查器与标准答案在评测端。启动与回收先用合成资料验证。账号登录、平台确认或其他人工步骤单独记录；从发题到验收以归档产物与原始证据确认状态。

2026-12-05 复核已有 GuestInfo 往返探针字节一致，离线重建 T1、T3、T6 派题包并确认均无检查器或标准答案，使用现有自动化验收函数对真实 T6 归档复验通过。

## DSH 一次性部署

让当前任务结束，关闭 VM 里旧的接收脚本窗口。挂载 `D:\Hardness-VM\Hardness-DSH-Setup.iso`，双击 `setup-dsh.cmd`，在 VM 的隐藏输入提示中录入本次评测用的 DeepSeek API 密钥。安装覆盖 Node 和固定 DSH 包版本，密钥由当前 VM Windows 用户加密存储，评测用 ZIP 和日志排除密钥。保留新版接收脚本窗口。

安装盘使用 Node 24.22.2、DSH 0.2.2-rc.5 及已安装依赖，SHA-256 为 `fb1b2db2b62e8f46700b2d0ba6c2b37b931aec7f6b9724a6516e718b9efb1760`。宿主机已回读运行时包和安装文件核对字节。

在宿主机运行就绪探针。探针核对新版接收脚本、DSH 版本和运行账户能否取得凭据，回收合成文件；不调用供应商或派发 T1。

```powershell
python -B preflight/dispatch-codex-vm.py probe-dsh --transport relay
```

就绪之后，真实 T1 使用以下命令。当前默认客户端模型配置为 `deepseek-flash`。服务端模型标识依据当次响应记录，先验收交付，再复核原始 JSONL。

```powershell
python -B preflight/dispatch-codex-vm.py run DSH-T1 --transport relay
```

回收失败沿用原 `dispatch-…` 编号执行 `fetch`，避免重复派发。

## DSH T2–T6 接入

升级接收端时关闭当前 relay 窗口，在 VM 内打开 `DSH_SUITE` 光驱并运行 `start-dsh-suite.cmd`。此启动器沿用已安装的 DSH 和现有密钥。宿主机已确认 `D:\Hardness-VM\Hardness-DSH-Suite.iso` 挂载，发布 0 个共享。

`run DSH-T2` 至 `run DSH-T6` 均使用 `--transport relay`。T2 回收后用宿主机只读沙箱运行独立验收，T3、T5、T6 用各自检查器。T4 第一阶段通过后，用同一命令加 `--resume-dispatch <第一阶段派发编号>`，复用原 DSH 会话、工作区和剩余预算，并以第一阶段判定为门槛。

宿主机已核对六题派题包没有标准答案或检查器，DSH 形态的 T2 合成 ZIP 通过只读沙箱验收。T4 真实 DSH CLI 的回环演练确认第二阶段沿用同一会话，合成模型端收到两阶段消息。新版接收端上线后已跑完 T2–T6 队列。全部交付通过独立验收，T2 与 T5 的产品内命令执行仍有 ACL 缺口。[DSH 首轮结果](DSH/README.md#2026-12-06-dsh-t1t6-首轮结果)
