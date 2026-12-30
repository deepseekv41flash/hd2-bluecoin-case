# hd2-bluecoin-case

《HELLDIVERS 2》**自带抓包与 ActivityV2 奖励客户端的最小 GPLv3 产品实现**，也是研究仓 [`deepseekv41flash/hd2-signature-lab`](https://github.com/deepseekv41flash/hd2-signature-lab) 的应用案例。

0.2.0 起，产品有两种形态：

- **Windows x64 便携包（onedir ZIP，无需安装 Python/Git）**：图形界面 `HD2 BlueCoin Case.exe` + 命令行 `hd2-bluecoin.exe` 共用 `_internal/`。当前预发布版为 **[v0.4.0-alpha.2](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.4.0-alpha.2)**（单奖励发送 + 抓到 token 后关闭游戏提示；功能候选 alpha，尚未真实发送 live）；附带合并便携包，以及可单独下载的 CLI-only / GUI-only 压缩包与 `SHA256SUMS.txt`。此前的 **[v0.4.0-alpha.1](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.4.0-alpha.1)** 与 **[v0.3.0-rc.2](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.3.0-rc.2)** 保留可下载。由 [`tools/build_portable.py`](tools/build_portable.py) 构建；**未做 Authenticode 签名**。
- **源码 / pip 安装**：`python -m hd2bluecoin ...` 保留给自动化、高级用户与测试；也可 `python -m hd2bluecoin.gui` 或安装后的 `hd2-bluecoin-gui`。

> **当前版本状态（0.4.0-alpha.2，2026-12-30）**：继承 alpha.1 的**每轮只请求一种所选奖励 mixId** 发送机制，并新增抓取提示：GUI 收到 `captured` 事件（抓到 token）后，立即在状态卡显示并保持提示 **“token已获取，现在可以关闭游戏，但是重新登录需要重新获取token”**，贯穿恢复阶段、预演、发送与结果，直到会话清除或抓取失败。研究实测关闭游戏不吊销 token，新的登录会话才会使旧 token 失效；所以可以在抓到后正常退出游戏，但发送完成前不要重新登录，重新登录后需重新抓取。发送机制无其他变化：每轮只发所选 mixId 对应的一个活动、每轮仅 **1 条**签名 POST，不再自动把三个活动各发一次。CLI 用 `--mix-id <MIX_ID>`（别名 `--reward-mix-id`）选择，GUI 预演页用单选下拉框选择；默认均为 **2254107389（超级货币）**。可选：`2254107389` 超级货币 → 活动 `2140130854`；`1276729503` 奖章可用余额 → `170839374`；`2398121714` 奖章累计总数 → 同一活动 `170839374`（别名，响应仍同时含两项奖章）；`3608481516` 申购点 → `1967761220`。多轮 `--passes 1..20` 仍是每轮一条所选活动、成功后等待默认 25 秒冷却，任何失败/空奖励/HTTP 429 立即停止。报告新增顶层 `reward_mix_id`。2026-12-30 追加限流实测（[证据 §11](docs/evidence.md)、[§12](docs/evidence.md)）：初始9条成功后第10条429；等75秒后又能连续成功9条、第10条再次429；随后每批发9条、批间等75秒连做3批，27/27全部成功无429。最短恢复实测：完整9条后等37.8秒仍429，38.72秒可再次成功但只恢复2条；等58秒恢复完整9条，59秒亦9条。结果更像约一分钟滑动窗口逐条释放——最早再次成功约38–39秒不等于整批恢复，整批宜按≥58–60秒并留余量。9是失败边界、并非安全配额；本版未因此新增自动等待/续发模式，默认仍是429即停。
>
> **历史版本状态（0.3.0-rc.2，2026-12-30）**：在 `0.3.0-rc.1` 基础上修复抓包时反复出现的 Windows Defender 防火墙询问。冻结 exe 的提权助手现在会在中继绑定非回环地址**之前**，为当前 exe 添加一条窄入站规则（仅此程序、TCP 443），随后才临时修改 hosts 与 CA 信任；因此不再由 Windows 另弹防火墙询问，也不依赖或破坏参考抓包工具的规则。该规则在正常收尾后保留（原因与移除命令见下文“Windows 防火墙规则”）；源码模式不添加规则。`0.3.0-rc.1` 已完成的 180 秒排空、重复发包和限流观测保持不变。rc.2 的冻结构建与实机记录见 [docs/evidence.md](docs/evidence.md) §8；已发布预发布版 [v0.3.0-rc.2](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.3.0-rc.2)。
>
> **0.3.0-rc.1 功能与验证背景**：在 0.2.0-rc.1 的结构化抓包/薄 GUI/便携包基础上，本版加入受控多轮重复发包与抓包后连接收尾。源码 live：① 同一 token 跨独立 CLI 进程复用，多轮 6/6 条 HTTP 200 / `SignatureValid` / rewarded；② 自有测试号顺序请求实测：连续 9 条成功后第 10 条 HTTP 429，空闲约 69–75 秒后恢复，因此多轮默认轮间冷却定为 25 秒、遇 429 立即停止且不重试；③ 抓包收尾用排空 + TLS `close_notify`：10 秒和 60 秒宽限均曾在冻结/源码实机过场后出现 `Error: 7`，说明不够覆盖启动/登录；最终 **180 秒默认宽限**在源码实机 `waited=181.105s graceful_closed=1 force_closed=0`，CUA 截图显示游戏已在飞船菜单且 20 秒后仍稳定。**当时仍未做**：无 Python 干净 VM 手工全流程、真实鼠标逐按钮点击（CUA 对 GUI 访问授权超时；GUI live 由自测控制器自动回答确认框）、代码签名、正式发布或自动更新；首个 GitHub 预发布版后来由 v0.3.0-rc.2 提供。详见 [docs/evidence.md](docs/evidence.md) §7；历史 0.2.0 记录见 §5。
>
> **0.3.0-rc.2 冻结包（commit `59748bf`，ZIP SHA-256 `ac782b7240db95ccaa782dbdfd5b43d74eb9a7739857ab98806066a122491461`，未签名）**：从干净树构建，123 项 unittest 与冻结离线 smoke 通过。解压到此前没有任何规则的**全新路径**（提取前该路径 raw/custom 规则 0；全机原有 hd2proxy/本产品旧路径的自动询问规则 22 条）：
> - **冻结 CLI live**：`capture --launch-game --timeout 180` 退出 0，224.988 s；日志确认最小规则先于本地 CRL/中继启动；`cleanup helper: hosts_clean=True cert_removed=True`，`drain: drained=False waited=181.525s graceful_closed=2 force_closed=0`，`cleanup complete`。CUA 截图在排空期间及抓包返回后约 100 s 均为飞船菜单、无 Error，游戏 Responding。
> - **冻结 GUI live（env-gated `LiveTestController`，自动回答确认框；不是手工点击）**：同一解压目录的 `HD2 Blue Coin Case.exe` 在 3.83 s armed，`elapsed_seconds=226.224`、`drain_seconds=180.422`、`drain_complete=true`、`drain_graceful_closed=1`、`drain_force_closed=0`、`hosts_clean/cert_removed=true`；预览后用同一套发送处理函数确认 1 轮，3/3 条 HTTP 200 / `SignatureValid` / accepted / rewarded，`token_cleared=true`、warnings 空、GUI 退出 0、重置后系统 ready；CUA 在完成后约 46 s 截图为飞船菜单且 Responding。
> - **防火墙实测**：两条 live 运行期间及结束后，新路径都只有本产品的一条（CLI）或两条（CLI+GUI，各自路径哈希）`HD2 BlueCoin Case Capture Relay …` 规则：入站/TCP/本地端口 443/该 exe/`Profile Any`/Allow/Enabled；全机自动 `TCP/UDP Query User…` 始终为原有的 22 条，**没有新增**（若防火墙曾另弹并被允许，预期会出现新的 TCP+UDP 对）。验证后删除了这两条临时路径规则并核对回到 921 条原始规则值、22 条旧自动规则；私有 token 文件先核对长度 36 后删除，hosts/CA/state/443/CRL 端口干净，`inspect_system_status()=ready`，游戏保持运行。
>
> **0.3.0-rc.1 最终冻结包（commit `ba7f380`，ZIP SHA-256 `52feaaf1ff1473a9670a3e9eae4f9779f7c001a5a3ca092156e5a6b27bef7d92`，未签名）**：构建时 111 项测试与冻结离线 smoke 通过。冻结 CLI `capture --launch-game`（默认 180 秒）：`waited=181.143s graceful_closed=2 force_closed=0`，CUA 返回时与 20 秒后均为飞船菜单、无 Error；冻结 GUI 的 env-gated live 以 2 轮/25 秒冷却完成：`drain_seconds=181.44, graceful_closed=1, force_closed=0`，`hosts_clean/cert_removed/drain_complete=true`，2/2 轮 6/6 条 HTTP 200/`SignatureValid`/rewarded，`token_cleared=true`、warnings 空、退出码 0、清理后状态 ready。
>
> **高风险、仅测试账号。** 本工具会临时更改系统 hosts 与本机根证书信任（正常退出/超时会自动恢复），也会让服务器向当前账号发放奖励；可能违反游戏服务条款并导致封号、奖励回收或其他账号处置。作者只在**自有测试账号**上实测。不要在主账号、别人的账号或生产环境运行。本项目与 Arrowhead Game Studios、Sony Interactive Entertainment 或 Steam 无关，未获其认可。

## 它做什么、不做什么

**包含：**

- **独立抓包链**（CLI 与 GUI 共用）：
  - 内存生成一次性 RSA CA 与服务器证书（SAN 仅 `api.live.prod.thehelldiversgame.com`，CA 私钥不落盘）；证书带 CRL 分发点，并在 `127.0.0.1` 的 8080/18080/28080/38080/48080 中选一个空闲端口提供空 CRL，兼容 Windows Schannel 的吊销检查；
  - 在本机非回环路由地址的 443 端口起 TLS 1.2 中继；客户端侧用临时证书终结 TLS，上游侧用系统信任独立校验证书并连真实 API；只转发、不改包；
  - 仅从 `User-Agent` 含 `Stingray` 的请求头 `Authorization: session <UUID>` 提取 token，不落请求/响应正文，不打印原值；
  - 在启动中继监听**之前**请求一次 UAC，由提权助手完成：冻结 exe 先为自身添加一条最小 Windows 防火墙放行规则（仅当前 exe、入站 TCP 443；仅冻结包、结束保留）；`LocalMachine\Root` 临时信任本产品 CA；hosts 追加带唯一标记 `# hd2-bluecoin-case` 的一行。退出时**先移除并验证 hosts，再删 CA 信任，最后停中继**（防火墙规则不删除）；
  - 异常退出后可 `python -m hd2bluecoin cleanup` 或在 GUI 点“清理残留”恢复；下一次抓取也会先自动清理遗留 state。
- **产品奖励链**：自动从本机 Steam 注册表/库配置定位 `helldivers2.exe`，在内存中静态解码 legacy 签名块；每种奖励类型映射到一个已知活动：超级货币（`2254107389`→`2140130854`）、奖章（`1276729503`/累计总数别名 `2398121714`→`170839374`）、申购点（`3608481516`→`1967761220`）。生成新 `uniqueId` / `objectId` / UUIDv4 `missionId` 与当前微秒 `ct`；**每轮只发送所选 mixId 的一种奖励、仅 1 条 POST**，默认 1 轮（默认奖励为超级货币）；可显式 `--passes 1..20` 或 GUI 选择多轮，复用同一 session token 顺序重复，轮间默认冷却 **25 秒**（可调；低于默认会提示 429 风险）；任何非 200 / 非 `SignatureValid` / 空 rewards / HTTP 429 即停，不自动重试、不并发。
- **薄 GUI（Tkinter/ttk）**：启动只读状态检查；主动作“开始抓取会话”；armed 后引导退出并重启游戏、可请求 Steam 启动；抓取成功并确认系统恢复后自动进入不联网预演；预演页通过单选下拉框选择一种奖励 mixId，可选 **1–20 轮**与轮间冷却（默认 1 轮 / 25 秒），再次明确确认才发送计划（确认框会写明所选 mixId、活动和每轮 1 条）；多轮发送时可“停止后续轮次”（当前一轮完成后停止），关窗也会请求停止后续轮次；逐项显示轮次、HTTP / `HashStatus` / accepted / rewarded / `mixId × amount`，首个失败、空奖励或 HTTP 429 即停。固定“清理残留”与“诊断”；可保存脱敏诊断 JSON。**GUI 的会话 token 只保存在进程内存中，不写文件、不复制到剪贴板、不进命令行。**
- **脱敏输出**：`capture` 只显示 token 的 SHA-256 前 8 位；`redeem` 只解析/显示 `mixId` 与 `amount`，忽略 `platformAccountId`，结果报告不含 token、Authorization、keyblock 或响应正文。

**不包含 / 刻意不做：**

- 不包含游戏内存读写、进程注入、修改游戏文件、反作弊绕过或驱动；抓包是网络层 TLS 中继，token 不是从进程内存取的。
- 不发送 `/api/Operation/Mission/end` 假结算，不构造任意奖励字段；奖励由服务器按活动配置决定。
- 没有无限循环、自动重试、并发或任意活动 ID 参数。重复发送必须显式配置（CLI `--passes` / `--pass-interval` 或 GUI 设置，可停止后续轮次），最多 20 轮（每轮 1 条，计划内最多 20 条）；默认 1 轮、25 秒轮间冷却；不会持久化 token。
- 0.4.0-alpha.2 没有自动更新、版本检查或代码签名；`capture` 是 Windows 专用（UAC、Schannel、Windows 证书存储、hosts），冻结包目标为 Windows 10/11 x64。

> **继续开发与维护**：模块地图、抓包清理不变量、实测边界、便携构建、验证结果与剩余路线见 [docs/HANDOFF.md](docs/HANDOFF.md)。

## 快速开始

### 方式一：Windows 便携包（无需 Python/Git）

当前预发布版是 **[v0.4.0-alpha.2](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.4.0-alpha.2)**：在**单轮单选奖励 mixId** 基础上新增抓到 token 后的关闭游戏提示；功能候选 alpha，已完成离线验证与冻结离线冒烟，**尚未做真实发送 live**。在 Release 的 Assets 中按需要下载：

- `hd2-bluecoin-case-0.4.0-alpha.2-windows-x64-portable.zip`：**合并便携包（推荐）**，同时有 CLI 与 GUI；由干净源码树构建。
- `hd2-bluecoin-case-0.4.0-alpha.2-windows-x64-cli.zip`：**CLI-only 版**，解压后只有 `hd2-bluecoin.exe`（以及共享 `_internal/`、许可/文档和 `EDITION.txt`），适合命令行/自动化。
- `hd2-bluecoin-case-0.4.0-alpha.2-windows-x64-gui.zip`：**GUI-only 版**，解压后只有 `HD2 BlueCoin Case.exe`（以及共享 `_internal/`、许可/文档和 `EDITION.txt`），适合只用图形界面的用户。
- `SHA256SUMS.txt`：三个 ZIP 的 SHA-256 清单；下载后请逐包核对。

CLI-only 与 GUI-only 是由同一份 clean-tree 便携构建目录派生的分包：仅省去另一个 exe，并分别通过离线冒烟（CLI 版本/单选预演/受保护输出；GUI 的 Tk 初始化、版本和 helper 外部 state 拒绝）。这是 alpha 预发布；需要旧版三活动发送或已有 rc.2 验证记录时可在 Releases 中继续下载 [v0.3.0-rc.2](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.3.0-rc.2)（其 SHA-256 与历史实测见 [rc.2 发布说明](docs/releases/v0.3.0-rc.2.md)）。

SHA-256：

```text
074142c5b8eafb6c6321bdf81a66ced0f3a121c3385a941e5bb18180ab5571b7  hd2-bluecoin-case-0.4.0-alpha.2-windows-x64-gui.zip
1ec0bb0018107c41a48f64eb8444e01f1b35d2cf6782478d77edc64d86ea8066  hd2-bluecoin-case-0.4.0-alpha.2-windows-x64-cli.zip
2786360cac3033aba72effc3e15ab40493b2e87868b115395660ae2a0bb13961  hd2-bluecoin-case-0.4.0-alpha.2-windows-x64-portable.zip
```

下载后先核对：`Get-FileHash .\<下载的ZIP名> -Algorithm SHA256`。**构建未签名**，SmartScreen 或安全软件可能提示未知发布者；请只从本仓库 GitHub Releases 或你信任的本地构建获取，并核对 SHA-256。解压后目录内 `PORTABLE_README.txt` 有快速说明，`THIRD_PARTY_NOTICES.txt` 与 `licenses/` 是第三方组件声明。alpha 发布说明见 [docs/releases/v0.4.0-alpha.2.md](docs/releases/v0.4.0-alpha.2.md)，其中列出三个 ZIP 的完整校验值与验证范围。

#### 自行本地构建（开发者）

`tools/build_portable.py` 默认只生成合并便携包；Release 的 CLI/GUI 分包来自同一已验证便携目录，不要求重新运行 PyInstaller。本地重新构建需 Python 3.11+、`cryptography>=42`、PyInstaller：

```powershell
python -m pip install ".[build]"
python tools/build_portable.py
```

构建脚本依次做：版本一致性检查 → 135 项 unittest → 生成图标 → PyInstaller onedir（CLI + 窗口 GUI）→ 复制 LICENSE/说明/第三方声明 → 冻结离线冒烟 → ZIP → SHA-256 → 解压后再冒烟。产物：

- `dist\HD2 BlueCoin Case\`：便携目录；
- `dist\hd2-bluecoin-case-0.4.0-alpha.2-windows-x64-portable.zip`；
- `dist\SHA256SUMS.txt`。


#### 图形界面流程（推荐普通用户）

1. **先完全退出游戏**（如果正在运行）；已有连接不会切换到本地中继。
2. 双击 `HD2 BlueCoin Case.exe`。启动状态卡会只读检查：是否留有上次抓取 state、hosts 是否有冲突映射、根存储是否有本工具临时 CA。有遗留会先引导点“清理残留”。
3. 点击**开始抓取会话**，UAC 弹窗选择“是”。这同一次授权会为便携版当前 exe 添加最小防火墙放行规则（仅入站 TCP 443，结束后保留），并临时修改 hosts 与受信任根存储；界面持续显示阶段，并有“取消抓取并恢复网络”。正常情况下不会再弹出 Windows 防火墙询问。
4. 界面显示**已就绪**后，按提示：若游戏在运行先完全退出 → 点“打开游戏（Steam）”（或自己从 Steam 重启）→ 登录你自己的测试账号并进入大厅/游戏等待。`打开游戏（Steam）` 与 CLI 的 `--launch-game` 使用同一 Steam URI；该分支已在 2026-12-30 的冻结 CLI/GUI 实机验证中通过（GUI 部分由自测控制器调用同一按钮处理函数，不是手工鼠标点击）。
5. 抓到 token 的瞬间，状态卡立即显示并在本次会话期间保持提示：**“token已获取，现在可以关闭游戏，但是重新登录需要重新获取token”**。此时若不再继续游玩，可以正常退出游戏：退出会关闭游戏连接，排空通常随之提前完成；重新登录会生成新会话并使旧 token 失效，发送完成前不要重新登录。若继续留在游戏中，则恢复阶段仍会等待现有连接关闭或 **180 秒**宽限到期（到期由 TLS `close_notify` 收尾，最多约 3 分钟）。恢复完成后状态显示 hosts 已还原、临时 CA 已移除、本地中继已排空/停止，随后自动读取本机游戏 exe 生成预演。读取失败时可手动选择 `bin\helldivers2.exe`；版本布局不匹配时会明确提示尚未适配，不会发送请求。
6. 预演页显示打码会话（长度 36 + sha8）、发送规则，以及“奖励类型（单选）”下拉框：默认“超级货币 Super Credits · mixId 2254107389 · 活动 2140130854”，也可选奖章可用余额（`1276729503`）、申购点（`3608481516`）或奖章累计总数别名（`2398121714`，与奖章余额是同一活动）。每轮只发所选奖励的一条 POST，不会同时发另外两种。再设置轮数 1–20、轮间冷却 0–300 秒（默认 1 轮 / 25 秒）。点击**确认发送（按上方轮数）**后还会弹出一个**默认“否”**的确认框；确认框写明所选 mixId/活动、每轮 1 条、总请求数与冷却合计；确认前不联网。
7. 结果页逐项显示轮次、HTTP、HashStatus、accepted、rewarded、`mixId × amount` 与首败/空奖励/HTTP 429 即停的原因；多轮发送中可点“停止后续轮次”，不会自动重试或补发。停止后当前一轮完成即止。“完成”会清除内存里的会话与签名材料。
8. **“清理残留”始终在底部**：清理会验证并还原 hosts、移除临时 CA、停止本地服务；清理未完成前窗口会阻止直接退出（关窗会先尝试取消并清理）。

底部“诊断”可展开日志，并可“保存脱敏诊断…”为 JSON；默认不含 token、`X-Signature`、请求字段、账号 ID、原始响应或 keyblock（同时把外网 IP 与用户目录替换为占位符）。

> 发布验证专用：设置 `HD2_BLUECOIN_GUI_LIVE_TEST_FILE` 时，`gui.main()` 会启用仅用于构建验证的自测控制器（`hd2bluecoin/gui_live_test.py`）；它按“开始抓取 → armed 后等待外部关游戏 → 打开游戏 → 预演 → 确认发送（自动回答对话框为是）→ 结果 → 完成”的顺序调用与按钮相同的处理函数，并写出脱敏状态 JSON。维护者可另设 `HD2_BLUECOIN_GUI_LIVE_PASSES` / `HD2_BLUECOIN_GUI_LIVE_PASS_INTERVAL` 验证多轮（默认 1 轮 / 25 秒）。普通用户请勿设置这些变量；默认启动不会加载它。

便携包里的命令行：

```powershell
.\hd2-bluecoin.exe --version
.\hd2-bluecoin.exe capture --out "$env:LOCALAPPDATA\HD2BlueCoinCase\session_token.txt" --launch-game --timeout 180
.\hd2-bluecoin.exe redeem --token-file "$env:LOCALAPPDATA\HD2BlueCoinCase\session_token.txt"
.\hd2-bluecoin.exe redeem --token-file "$env:LOCALAPPDATA\HD2BlueCoinCase\session_token.txt" --mix-id 2254107389 --confirm-send --out "$env:LOCALAPPDATA\HD2BlueCoinCase\bluecoin-run.json"  # 仅 1 条：超级货币
.\hd2-bluecoin.exe redeem --token-file "$env:LOCALAPPDATA\HD2BlueCoinCase\session_token.txt" --mix-id 1276729503 --confirm-send   # 仅 1 条：奖章活动
.\hd2-bluecoin.exe redeem --token-file "$env:LOCALAPPDATA\HD2BlueCoinCase\session_token.txt" --mix-id 3608481516 --passes 3 --confirm-send   # 每轮1条申购点活动，轮间25s
.\hd2-bluecoin.exe cleanup
```

### 方式二：源码 / pip 安装（自动化与开发）

要求：Windows 10/11 x64（`capture` 与 GUI）、Python 3.11+、`cryptography>=42`（安装本包时自动拉取）、自有测试账号。抓包可能占本机路由地址的 443 端口与一个本地 CRL 端口；确保它们空闲，且没有其他代理/加速器同时劫持 hosts。

```powershell
git clone https://github.com/deepseekv41flash/hd2-bluecoin-case.git
Set-Location hd2-bluecoin-case
python -m pip install .
python -m unittest discover -s tests -v
python -m hd2bluecoin --version
python -m hd2bluecoin.gui
```

也可以不安装、从仓根直接 `python -m hd2bluecoin ...`。

### 1. 内置抓包取得当前会话 token

推荐用 `--launch-game` 让产品在 armed 后请求 Steam 启动游戏；若游戏已在运行，**在 armed 后关闭并重新启动/登录测试号**，因为游戏已建立的 keep-alive 连接不会走新的 hosts 映射，会继续直连旧地址。

```powershell
$lab = Join-Path $env:LOCALAPPDATA 'HD2BlueCoinCase'
$token = Join-Path $lab 'session_token.txt'

python -m hd2bluecoin capture --out $token --launch-game --timeout 180
```

行为顺序：

1. 若上次有遗留 capture state，先调用 UAC 助手恢复 hosts 与 CA。检查当前 hosts 没有该 API 域名的活动映射，否则拒绝。
2. 在**改 hosts 之前**解析 API 真实 IPv4；选择本机到该地址的非回环 IPv4 路由地址，选择空闲 CRL 端口，生成临时 CA/leaf/CRL（CA 私钥仅内存）。
3. 弹出一次 UAC，由提权助手**在绑定任何非回环监听之前**准备：冻结 exe 先添加最小 Windows 防火墙规则（该 exe 本身、入站 TCP 443、`Profile Any`；源码模式跳过），然后安装临时 CA 到 `LocalMachine\Root` 并追加 hosts 行。助手内任意一步失败会逆序回滚 hosts、CA 和本次新增的防火墙规则并报告。
4. arm 成功后才启动 `127.0.0.1:<crl端口>` CRL HTTP 与 `<本机IP>:443` TLS 中继；不占公网。若此时启动失败（如 443 被占用），仍在同一清理路径中用提权助手还原本轮 hosts 与 CA，窄防火墙规则按设计保留。
5. 显示 `armed` 后（带 `--launch-game` 时会请求 `steam://rungameid/553850`）启动/重启测试号并正常登录；游戏发起新的 API TLS 连接后，中继提取第一个 Stingray `Authorization: session <UUID>`。
6. 先执行提权 `disarm`：移除 `# hd2-bluecoin-case` hosts 行并验证没有活动映射，再删除临时 CA 信任；只有 hosts 验证干净后才停中继并删私有证书/状态。**如果 hosts 无法恢复，中继会故意保持运行，避免游戏 API 变成无监听的连接黑洞**；按提示重试 `cleanup`。如果 UAC 根本未启动（`ElevationNotStarted`）且 hosts 经独立复核仍干净，会跳过多余的第二次清理 UAC；其余情况仍保守重试清理。清理助手不删除防火墙规则。
7. 成功后显示 token 长度与 sha8，并把 36 字符 UUID 写入 `--out`（默认 `%LOCALAPPDATA%\HD2BlueCoinCase\session_token.txt`）。`--out` 不允许位于源码仓库、冻结安装目录或其 `_internal` 资源目录内。

> **Windows 防火墙规则（0.3.0-rc.2 起）**

> - **原因**：Windows Defender 防火墙会在一个尚未有匹配规则的 exe 首次监听非回环地址时询问“是否允许访问网络”。它按**完整 exe 路径**识别程序；每换一个解压目录或换 CLI/GUI 可执行文件，系统看到的就是新程序。旧路径不再询问，只是因为之前点过 Allow 并被 Windows 记住。参考仓 `hd2-proxy-toolkit` 没有专门的防火墙处理代码，其历史路径同样留有 Windows 自动生成的 TCP+UDP 放行规则；本产品不能依赖那些旧授权。
> - **本产品的做法**：在一次既有的管理员授权（UAC）中，由冻结 exe 的提权助手先调用 Windows 防火墙 API，为**当前 exe 的绝对路径**添加 `HD2 BlueCoin Case Capture Relay <路径哈希>`（组 `HD2 BlueCoin Case`）。范围仅为入站、TCP、本地端口 443、该程序，`Profile Any`，已启用。助手随后才安装 CA、改 hosts，父进程最后才监听 443。它比 Windows 自动生成的“该程序全部 TCP+UDP 端口”规则更窄；不会为 `python.exe` 或其他程序放行。
> - **为什么保留**：`disarm` 发生在中继仍可能继续排空最多 180 秒之前；若此时删除规则，可能再次触发询问或影响既有连接。因此规则有意持久保留（等价于用户对这一个 exe 点过一次 Allow）。同一解压目录的 CLI 与 GUI 是两个 exe，各有自己的规则；换目录后旧规则仍在，属于路径级授权，不会在 `cleanup` 时自动移除。
> - **查看与移除**：管理员 PowerShell 执行 `Get-NetFirewallRule -Group 'HD2 BlueCoin Case' | Format-Table DisplayName, Enabled, Direction, Action`；不再需要时执行 `Get-NetFirewallRule -Group 'HD2 BlueCoin Case' | Remove-NetFirewallRule`。只删除本产品组，不会动 Windows 为旧路径或其他程序生成的规则。移除后，下次从该 exe 抓取会在既有的 UAC 授权中重建规则。
> - **边界**：仅在 Windows 上以冻结 exe 运行且提权助手成功时创建；源码模式的 `python.exe` 跳过。仅抑制 Windows Defender 防火墙针对 TCP 443 监听的该询问；不替代组织策略、第三方防火墙、杀毒软件或 Windows 自身的 UAC 授权。若在抓包中把规则删除或禁用，仍可能再次询问。


> **抓包后游戏断连的缓解与边界**：0.2.0-rc.1 及更早版本在停止中继时会切断游戏仍持有的 TLS 连接，曾出现 `Error 56`。本次只加“排空后硬切”复现同类 `Error 7`；10 秒与 60 秒宽限 + TLS `close_notify` 都出现过“源码一次成功、冻结或另一次运行仍在过场后 Error 7”，说明这两种宽限都不够。最终 0.3.0-rc.1 默认宽限改为 **180 秒**：先关闭监听并让在途隧道继续转发，到期用 TLS `close_notify` 有界收尾；180 秒源码实测 `waited=181.105s graceful_closed=1 force_closed=0`，游戏进入飞船菜单并稳定 20 秒以上。通用传输错误仍可能来自上游/跨境链路；若仍遇到，请先确认 hosts/CA/443 已恢复，再 Retry/稍等；抓到的 token 不受影响。

可选参数：`--listen-ip <非回环IPv4>` 显式指定本机监听地址；`--crl-port <N>` 指定 CRL 端口；`--timeout <5..1800>` 等待时间；`--launch-game` 启动 Steam URI。`capture`/`redeem` 现在也支持编程式进度与协作取消（见 `capture_session()`），CLI 行为不变。

若抓包被中断（如 Ctrl+C 或进程被杀），运行 `python -m hd2bluecoin cleanup` 或在 GUI 点“清理残留”。

### 2. 先预演，再发送奖励请求（可选、需明确确认）

```powershell
# 默认 DRY-RUN：不联网。只打印打码 token、默认 legacy UA/t8w6、keyblock 字节数、所选奖励 mixId 与对应的唯一活动 ID。
python -m hd2bluecoin redeem --token-file $token

# 默认选择 2254107389（超级货币）→ 活动 2140130854；明确确认后只发送 1 轮、1 条 POST
python -m hd2bluecoin redeem --token-file $token --confirm-send `
  --out (Join-Path $lab 'bluecoin-run.json')
# 选择 1276729503（奖章可用余额）→ 活动 170839374；同理 2398121714 是同活动别名
python -m hd2bluecoin redeem --token-file $token --mix-id 1276729503 --confirm-send `
  --out (Join-Path $lab 'bluecoin-medals.json')
# 选择 3608481516（申购点）→ 活动 1967761220；连续 3 轮，每轮 1 条，默认轮间冷却 25 秒
python -m hd2bluecoin redeem --token-file $token --mix-id 3608481516 --passes 3 --confirm-send `
  --out (Join-Path $lab 'bluecoin-3p.json')
```

`redeem` 行为：

1. `--mix-id` 选择一个奖励 mixId（默认 `2254107389`；别名 `--reward-mix-id` 等价）。映射固定且只映射到一个活动：`2254107389`→`2140130854`（超级货币）；`1276729503`→`170839374`（奖章可用余额）；`2398121714`→`170839374`（奖章累计总数，同一活动的别名）；`3608481516`→`1967761220`（申购点）。其他值由 argparse 作为非法选择拒绝（退出 2，不读 token/不联网）；不会猜活动或回退到旧的三活动连发。
2. **每轮只发送所选的那一个活动的一条 POST**，不再遍历三个活动。每个请求生成新的随机 32 位 `uniqueId` / `objectId`、UUIDv4 `missionId`，body 为 `{"uniqueId":...,"activityId32":<所选活动>,"missionId":"...","objectId":...,"gmiStr":"","participants":[]}`；奖章选择任一个奖章 mixId 都请求 `170839374`，服务器会同时返回 `1276729503`（可用奖章）与 `2398121714`（累计总数）两项，不能强制只返回其中一项。
3. 请求用当前本机 Unix 微秒 `ct` 重新计算 `X-Signature`（legacy UA、`Key_ID: t8w6`、本机 exe 解出的 512 字节块），不重放旧签名；逐条 POST 到 `https://api.live.prod.thehelldiversgame.com/api/Operation/Mission/ActivityV2`，默认 TLS 校验、直连（忽略环境代理）、不跟随重定向。
4. 只有 `status=200` **且** `HashStatus: SignatureValid` **且** 响应有奖励项，该轮才算成功；否则立即停止全部后续轮次（不重试、不补发）。一轮只有一条请求，因此单轮内没有下一次请求、也没有轮内延迟；`--delay 0..30` 仍被接受用于向后兼容/通用低层 API，但单选奖励路径不使用它。
5. 可选 `--passes 1..20`（默认 1）与 `--pass-interval 0..300`（默认 25 秒）：在**同一 session token** 上顺序重复；每轮只发同一个所选活动的一条 POST，成功后等待冷却再进入下一轮；低于默认冷却会提示 429 风险；任意 HTTP 429、空奖励、非 200、非 `SignatureValid` 或网络错都会立即结束全部后续轮次。总请求上限为 `passes` 条（最多 20 条，而不是 60 条）。
6. 只保留 `mixId`/`amount`；实际报告的顶层新增 `reward_mix_id`（原始 `--mix-id` 输入），`activity_total` 等于 `passes`；`--out` 报告含 `X-Signature`/请求字段等现场数据（无原始 token），请放仓外私有目录保管。


成功退出码 0 且 `result: ok=True`；HTTP/业务/网络不满足退出 1 并给出停止原因；输入错误退出 2 且未联网。`--json` 只输出机器可读 JSON。

**0.1.0 实测（2026-12-29，作者自有测试号，CLI 内核）**：用内置 `capture` 独立抓到当前会话 token，随后 `redeem --confirm-send` 一次通过 3 条请求全部 HTTP 200、`HashStatus: SignatureValid`，全部返回奖励（`2140130854` → `2254107389 × 10`；`170839374` → `1276729503 × 3`、`2398121714 × 3`；`1967761220` → `3608481516 × 100`）。同一天更早一次独立调用中，中间活动返回过各 `1`。**奖励数量/是否继续可领由服务端决定**；本工具不保证固定收益、重复领取上限、当前或未来 build 仍可用，也没有独立核对游戏内余额/持久化。完整记录见 [docs/evidence.md](docs/evidence.md)。

**0.3.0-rc.1 实机（2026-12-30，作者自有测试号）**：

- **Error 56 / Error 7 连接收尾验证**：只排空到期硬切（10s）→ 启动阶段 Error 7；10s + TLS `close_notify` 源码一次成功但冻结 CLI 过场后仍 Error 7；60s 宽限源码一次成功但 60s 默认冻结构建过场后仍 Error 7；`drain_seconds=180` 源码实机 `waited=181.105s graceful_closed=1 force_closed=0` 并稳定在飞船菜单。最终默认改为 180 秒（校验上限 300 秒）。
- **同一抓包重复发包**：同一私有 token 跨多个独立 CLI 进程复用；`--passes 2 --pass-interval 5` 与最终默认 `--passes 2`（25 秒冷却）均为 2/2 轮、6/6 条 HTTP 200 / `SignatureValid` / rewarded；每轮仍重新签名。
- **限流实测（2026-12-30，自有测试号顺序、固定单活动 `2140130854`）**：初始 burst 前 **9 条**均 HTTP200/`SignatureValid`/rewarded，第10条 HTTP429（空body、无`Retry-After`、仍`SignatureValid`，accepted/rewarded均为false）；从该429结束起等待 **75秒**，下一条进程再次9条全部成功、第10条再次429。随后**主动每批发9条、批间从最后成功结束起等75秒，连续3批27/27全成功、0条429**。故冷却后容量恢复到完整9条，且小规模反复多批可行。后续最短恢复实测（自有测试号、固定单活动、顺序）：完整9条后等37.8秒首条仍429，等38.72秒可成功但只恢复2条；等58秒、59秒均完整恢复9条。即**最早再次成功约38–39秒但仅部分额度，完整整批恢复实测需约58秒以上**，与约一分钟滑动窗口逐条释放一致；9是观察到失败的边界，测试仅单账号/单token/单活动/无并发，不能当跨活动/长期保证。默认轮间冷却仍25秒、遇429即停；未新增自动等待/续发模式。完整数据见 [docs/evidence.md](docs/evidence.md) §7、§11、§12。

**历史 0.2.0-rc.1 实测（2026-12-30，作者自有测试号）**：

- 冻结 CLI（与 rc.1 同核心的 `0.2.0-alpha.1` 构建）：关闭运行中的游戏后执行 `capture --launch-game --timeout 180`，armed 后由 Steam URI 自动重新启动游戏并抓到 token；自动清理后 hosts/CA/端口/state 均干净。随后 `redeem --confirm-send` 一次 pass 3/3 全部 HTTP 200、`SignatureValid`、有 rewards：`2140130854` → `2254107389 × 10`；`170839374` → `1276729503 × 2`、`2398121714 × 2`；`1967761220` → `3608481516 × 100`。原始 token 文件已删除，私有报告仅留仓外。
- 冻结 GUI（`0.2.0-rc.1`，环境变量门控自测控制器）：状态 ready → 开始抓取 → armed（1.9s 内）→ 外部 runner 优雅关闭旧游戏 → GUI “打开游戏”按钮经 Steam 重新启动 → 抓到 token（清理结果 `hosts_clean=True`、`cert_removed=True`）→ 预演（512B keyblock、三活动）→ 自测控制器自动回答确认对话框“是”→ 一次 3/3 全 200 / `SignatureValid` / rewards（同上）→ “完成”清除内存会话（`token_cleared=True`）→ 正常退出 0；清理后状态 ready。
- 限制：GUI 实机链不是手工鼠标点击，也没有真实显示“确认发送”弹窗（由自测控制器自动回答）；尚未在无 Python 干净 VM 手工走查，也未签名发布。完整聚合结果与限制见 [docs/evidence.md](docs/evidence.md)。

## 命令与参数

| 命令/参数 | 说明 |
|---|---|
| `HD2 BlueCoin Case.exe`（便携包） | 单窗口 GUI；流程与边界见上。 |
| `python -m hd2bluecoin.gui` / `hd2-bluecoin-gui` | 源码安装后的 GUI 入口。 |
| `capture [--out PATH] [--timeout S] [--launch-game] [--listen-ip IP] [--crl-port N]` | 内置独立抓包；默认写 `%LOCALAPPDATA%\HD2BlueCoinCase\session_token.txt`；默认等 180s；成功退出 0，失败/超时退出 1，`--out` 在仓库/冻结安装树内退出 2。 |
| `cleanup` | 恢复中断抓包留下的 hosts 与 CA；幂等；恢复失败退出 1 并保留 state。 |
| `redeem --token-file PATH` | 读取 token 并预演（默认不联网）。 |
| `redeem ... --confirm-send` | 按计划发送；默认 1 轮、**每轮只发所选 mixId 对应的 1 条 POST**；`--passes N` 可到 20 轮（最多 20 条）。 |
| `--mix-id MIX_ID` / `--reward-mix-id MIX_ID`（redeem） | 每轮发送的奖励类型，单选，默认 `2254107389`。允许 `2254107389`、`1276729503`、`2398121714`、`3608481516`；其他值退出 2 且不联网。 |
| `redeem ... --out PATH` | 仅在 confirm 后写脱敏 JSON 报告（含 `X-Signature` 等现场数据，按私有日志保管）。 |
| `--exe PATH` / `--keyblock-file PATH` | 覆盖本地 legacy 块来源；自动 Steam 定位失败时使用。 |
| `--ua TEXT` / `--key-id ID` | 高级覆盖；默认是历史验证过的 legacy UA 与 `t8w6`；非默认组合需匹配同一套 keyblock，本仓不保证可用。 |
| `--timeout SEC` / `--delay SEC`（redeem） | 单 HTTP 超时默认 20s（≤120）。`--delay` 0–30s 仅用于低层多请求 `redeem`/`activities` API 的轮内间隔；单选奖励每轮只有 1 条请求，不受它影响。 |
| `--passes N`（redeem） | 顺序轮数 1–20，默认 1；复用同一 token，每轮只发同一个所选奖励活动的一条请求，重新生成随机字段并重新签名。 |
| `--pass-interval SEC`（redeem） | 成功一轮后的轮间冷却 0–300 秒，默认 25 秒；低于默认会提示 HTTP 429 风险；遇 429 立即停止且不重试。 |

**自动取块边界**：默认针对本机安装的 build 47662 布局（`.rdata` 中与历史 `t8w6` 配对的槽），只在本机内存解码，不写块文件、不读进程。游戏更新导致 RVA 布局变化时会报不映射；GUI 会把它翻译为“当前游戏版本尚未适配”，不要假定旧布局在新 build 上有效，也不要把别人的块放进本仓。

## 失败分类（GUI 会翻成对应动作并指向“清理残留”）

| 观察 | 含义 | 处理 |
|---|---|---|
| `capture` 成功并恢复干净 | hosts/CA/中继已清理；token 只在内存（GUI）或私有文件（CLI）。 | 可继续预演/确认 `redeem`。 |
| `capture` 结束后游戏弹 `Error 56` / `communicate with our server` | 0.3.0 最终默认 180 秒排空 + TLS `close_notify`（10 秒、60 秒均实测出现过失败；更短的宽限需自行承担风险）；若仍出现，也可能是上游/跨境链路偶发或登录阶段连接异常，Error 56/7 本身不是 hosts/CA 残留判据 | 先确认 hosts/CA/端口已恢复；点 **Retry** 或稍等，持续则重启游戏。抓到的 token 不受影响。 |
| `capture` 超过 timeout 未见 token | 游戏没走中继（旧 keep-alive 连接仍在直连、未登录、未产生新连接等） | 按设计已自动恢复 hosts/CA/中继。重新抓取后在 armed 状态重启/登录游戏。GUI 的提示同此。 |
| `hosts cleanup failed` / `hosts_cleanup_failed` | 提权恢复未验证；中继故意保留避免黑洞 | 不要强杀进程；点“清理残留”/重试清理，或在终端用 `cleanup`。GUI 在同一进程清理验证成功后会停止保留的中继。 |
| `certificate_cleanup_failed` / 根证书移除未验证 | hosts 已恢复、中继已停，但 CA 可能仍在根存储 | 点“重试清理”；检查安全软件是否拦截证书存储。 |
| UAC 取消/提权失败（`arm_not_authorized`） | 未完成 arm；若助手未启动且 hosts 仍干净，已跳过第二次清理 UAC；否则已保守清理 | 重跑并允许 UAC；检查状态/“清理残留”。 |
| 443/CRL 端口占用、listen IP 不可用（`services_start_failed` / `local_route_failed`） | `local_route_failed` 发生在 arm 前、无修改；`services_start_failed` 发生在 arm 后，会提权还原本轮 hosts 与 CA，窄防火墙规则保留 | 关闭其他代理/加速器/抓包工具，检查网络后重试；可点“清理残留”确认恢复。 |
| 所选活动的请求均 200 + `SignatureValid` 且有 rewards，退出 0 | 本次所选 mixId 的每个已发请求均被接受并返回奖励回执（每轮 1 条） | 可保留脱敏报告；勿公开 token/原始抓包；清理私有 token。 |
| 401 | token 过期/属于已结束登录会话 | 不要用旧 token 重试；重新 `capture`（GUI 回到开始重新抓取）。 |
| 422 + `SignatureInvalid` | 签名材料不匹配（默认 legacy 组合失效、覆盖不一致、exe/时钟异常等） | 停止并离线核对；不要刷请求；等待兼容更新。 |
| 404 / 其他非 200，或 200 但空 rewards/缺 `SignatureValid` | 业务拒绝/协议变化；不计为 rewarded | 已自动停止，不补发、不重试。 |
| HTTP 429 | 触达服务端短时限流：自有测试号顺序单活动实测，连续 **9 条成功后第10条429**；等75秒后再次9条成功、第10条429；主动每批9条、批间75秒连续3批27/27成功（[§11](docs/evidence.md)）。最短恢复：完整9条后37.8秒仍429、38.72秒可成功但仅2条；58秒、59秒恢复完整9条（[§12](docs/evidence.md)）。更像约1分钟滑动窗口逐条释放；9是失败边界，具体算法/长期未知 | 当前运行立即停止全部后续轮次，不重试。最早再次成功≠整批恢复：单请求约38秒可能成功但很快又429；要整批恢复应按实测58–60秒并留余量。GUI/CLI本轮会停并记录。多轮默认冷却25秒，降低冷却会提示风险。 |
| TLS/DNS/连接错误 | 未获应用层回执；网络/代理/hosts 未还原等 | 检查网络与状态；本工具忽略环境代理、默认校验证书、不提供关闭 TLS 检查。 |

## 安全、秘密与许可

- **系统修改是临时但真实的**：抓包会写入 `LocalMachine\Root` 与本机 hosts；正常成功/超时会自动恢复并验证。不要在 armed 期间强制断电/杀进程；异常后立即清理。GUI 在清理未完成时会阻止关闭窗口，优先走“清理残留”。不要把 CA/leaf 私钥、抓包状态或 token 文件提交到仓库。
- **只有测试号**：无论选择哪种奖励（单个活动或显式多轮），奖励请求都可能被风控/封禁/回收；作者不承担账号或数据后果。
- **不提交真实材料**：真实 token、生产 keyblock、原始抓包/账号 ID、私有日志都不在本仓。提交前可运行 [`tools/check_hygiene.py`](tools/check_hygiene.py)，它支持 `--secrets` 读取仓外 denylist，但只是启发式护栏。误提交处置见 [SECURITY.md](SECURITY.md)。
- **便携包与第三方组件**：便携包包含 Python 运行时、Tcl/Tk、cryptography/cffi/bcrypt 等编译组件与 PyInstaller 启动器；对应许可原文在包内 `THIRD_PARTY_NOTICES.txt` 与 `licenses/`。GPLv3 下对外分发衍生二进制时须同时履行对应源码提供等义务；不要打包游戏 exe、真实 keyblock 或他人闭源工具。
- **未签名/预发布**：当前 GitHub 预发布版为 v0.4.0-alpha.2（单奖励发送 + 抓到 token 后可关闭游戏提示；功能候选，尚未真实发送 live）；v0.4.0-alpha.1 与 v0.3.0-rc.2 保留可下载。均未做代码签名、也没有更新提示或自动更新；只从本仓库 GitHub Releases 或可信本地构建获取并用 SHA-256 核对，是当前唯一的分发校验手段。

本仓是 **GPL-3.0-only**（见 [LICENSE](LICENSE)）。它把作者 MIT 研究仓 [`hd2-signature-lab`](https://github.com/deepseekv41flash/hd2-signature-lab) 中的签名/取块思路改写为独立产品实现，并在本仓以 GPLv3 发布；上游研究仓保持 MIT 和其研究边界不变。GPL 允许收费，也要求分发衍生软件时履行源码提供等义务，不是反商业限制或技术防护。离线测试、冻结冒烟与历史实机结果见 [docs/evidence.md](docs/evidence.md)。
