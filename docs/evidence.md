# 证据、实测与边界

本仓是 [`hd2-signature-lab`](https://github.com/deepseekv41flash/hd2-signature-lab) 的应用案例。下面区分历史第三方工具研究、历史协议实测、本产品仓离线验证、0.2.0-alpha.1 冻结包离线冒烟和 live 验证；它们不是同一批实验。

## 1. 历史背景（作者私密研究，2026-12）

- 2026-12-05 对第三方“蓝币妙妙工具 V2.2”做静态互操作研究，还原了 ActivityV2 请求形状、legacy UA、`Key_ID: t8w6`、`k8` 派生及 512 字节块的作用。研究没有执行第三方程序，也没有把其二进制或块内容提交到本仓。
- 2026-12-13 在作者**自有测试账号**上，用历史上匹配的 UA/块/`t8w6` 签名向 `/api/Operation/Mission/ActivityV2` 发送了三条活动请求。三条均 HTTP 200、`HashStatus: SignatureValid`，服务器回了奖励；当时使用形如 `{"uniqueId":...,"activityId32":...,"missionId":"<uuid>","objectId":...,"gmiStr":"","participants":[]}` 的 body，未实现或发送 `/api/Operation/Mission/end` 假结算。
- 早期第三方实现硬编码旧 build 的 UA；后续研究纠正了“旧 UA 一定导致失败”的误判：服务端按请求自身 UA/ct 重算，保持自洽的旧 UA 也可被接受。本产品默认的 legacy UA、`t8w6` 和本机 exe 中的 legacy 块就是这条历史路径的公开发布版本。

详细协议规范仍以研究仓的 [signature-spec.md](https://github.com/deepseekv41flash/hd2-signature-lab/blob/main/docs/signature-spec.md) 为准；本仓只聚焦 ActivityV2 应用。

## 2. 本产品仓的离线验证

### 2.1 0.1.0 基线（57 项 unittest）

- 标准库测试框架；抓包证书/中继测试用到产品运行依赖 `cryptography>=42`；不访问真实网络、不改真实 hosts/证书存储：
  - 签名模块对合成向量复现研究仓的既有期望值，验证字节序、取模、异或与非法输入；
  - 合成 PE32+ 夹具验证 legacy RVA→文件偏移映射、XOR 解码、`--keyblock-file` 长度校验及本机 Steam/VDF 路径解析工具；
  - 固定合成输入验证 ActivityV2 body 的字段与顺序；
  - fake opener 验证请求 URL/方法/头/随机字段/新 `ct`/签名正确，gzip 响应解析，只保留 `mixId`/`amount`（不保留 `platformAccountId`），最多三条、成功间等待、遇到 401/422/404/空 rewards/缺 HashStatus/网络错即停且不重试；
  - CLI 默认 dry-run 不调用网络函数、确认路径只调用一次 `redeem`、脱敏报告与控制台输出不含 token/块内容、错误码与输入校验；
  - 内置抓包：临时 CA/leaf/CRL 生成、loopback CRL 端口探测、hosts 原文保留/增删/已有映射拒绝、提权助手状态校验/回滚/清理顺序、调用 `certutil` 前的路径限制；
  - 本机回环 TLS 端到端 relay 夹具：临时 CA 签发证书、双向 TLS 验证、转发逐字节一致、只从 Stingray 请求提取 session UUID、日志不回显 token；
  - `capture`/`cleanup` CLI 的私有文件写入、不打印 token、仓内输出拒绝、失败退出码。
- **本机真实材料离线核对（不写入仓库）**：产品代码自动定位本机 Steam 库中的 `helldivers2.exe`，静态解码 512 字节 legacy 块并与研究仓第 8 槽逐字节一致；用历史被接受请求的 body、ct、UA 与该块离线重算 `X-Signature` 逐字节相同。

### 2.2 0.2.0-alpha.1 便携打包与 GUI 适配（95 项 unittest，2026-12-29）

- 在 0.1.0 的 57 项之外新增 38 项，全部通过；仍不访问真实网络、不弹真实 UAC、不改真实 hosts/证书存储：
  - **冻结运行时/助手参数**：源码模式仍为 `python -m hd2bluecoin._privileged`；模拟 frozen 时非管理员 `ShellExecuteExW` 与管理员直连都用同一 exe + `--internal-privileged-helper`；`runtime` 在 frozen 下保护 exe 目录与 `_MEIPASS`，源码下保护仓库；CLI 私有参数派发先于 argparse，且只做状态校验、不修改系统。
  - **抓包核心**：`capture_session()` 成功返回结构化 `CaptureResult` 并在 host/CA/服务清理后才能返回 token；取消/超时/预置取消都走清理并用结构化错误码；等待期间 cancel 仍先 disarm；hosts 清理失败时中继保留，`cleanup_stale_capture()` 验证 hosts 干净后停止同进程保留的服务；证书清理失败时中继已停、state 保留且不返回 token；`ElevationNotStarted` 且 hosts 经独立复核干净时跳过第二次 UAC，hosts 不干净则回退到助手 disarm；progress 回调抛错不影响抓包；事件/结果 `repr` 与日志不含 token。
  - **GUI 模型（无 Tk 显示依赖）**：状态检查（遗留 state、hosts 活动映射、遗留 CA、hosts 不可读、certutil 不可用）、错误码到动作文案、401/422/404/网络错/空奖励提示、报告白名单化与诊断导出清洗（token、UUID、Authorization、`C:\Users\...`、外网 IP 不出现）、本机签名材料加载与 GameNotFound/PE/RVA 错误翻译、Steam URI 调用。
  - **GUI 流程（Tk withdrawn + mock 后端）**：启动检查→抓取进度/armed→抓取成功→预览→二次确认“默认否”→发送一次→逐项结果→完成清除秘密；armed 时取消→回到开始且系统已恢复；armed 时关窗→取消并在清理验证后销毁；清理失败→错误页→重试成功；清理按钮要求确认丢弃内存会话。
  - **CLI 既有 57 项**继续通过；版本变为 `0.2.0-alpha.1`。
- 这些测试使用 fake opener/mocked helper/mock 后端；**不替代**真实 Windows UAC、Schannel、hosts/证书存储或真实游戏流量验证。Tk 流程测试在无显示环境会自动 skip。

## 3. 0.2.0-alpha.1 冻结包离线冒烟（2026-12-29）

构建命令：`python tools/build_portable.py`（Python 3.13.9、cryptography 50.0.2、PyInstaller 6.16.0；Windows 10/11 x64）。产物与构建元数据在仓外工作树的 `dist/`（被 `.gitignore` 忽略，不提交），`BUILD_INFO.txt` 记录 `git_commit`、`source_tree_dirty`、Python/PyInstaller 版本与 `code_signing: unsigned`。

- 一个 PyInstaller onedir 目录，两个 exe 共用 `_internal/`：`hd2-bluecoin.exe`（console CLI）与 `HD2 BlueCoin Case.exe`（windowed GUI，自带 Tk/Tcl 与图标）；ZIP 约 17 MiB（约 980 个条目），解压后约 39 MB。
- **冻结 CLI**：从不同工作目录运行 `--version` 输出 `hd2-bluecoin 0.2.0-alpha.1`；用合成 token + 合成 512 字节块运行 `redeem --json` 退出 0，JSON 为 `dry-run`、3 个内置活动、`max_requests=3`、`keyblock_bytes=512`，输出/错误不含 token 或块十六进制；`--delay 31` 退出 2；`capture --out <bundle>/...` 退出 2 且未创建文件。
- **冻结提权助手派发**：对 CLI 与 GUI 两个 exe 都执行 `--internal-privileged-helper arm --state-file <捕获目录外> --result-file <临时捕获目录内>`，退出 1，结果 JSON `ok=false`，错误为 “state file is outside the approved capture directory”。无 UAC 弹窗、无真实系统修改；证明 windowed GUI exe 也能在窗口/控制台缺失时重新进入 `_privileged` 并写 JSON 结果。
- **冻结 GUI 初始化**：设置测试用 `HD2_BLUECOIN_GUI_SMOKE_FILE`，窗口 withdrawn 下创建 `BlueCoinApp`、执行 `update()` 并写回 `{ok: true, app_version: "0.2.0-alpha.1", phase: "start", system_level: "ready", root_children: 1}`，退出 0。这只验证打包后的 Tkinter/ttk/图标/初始界面可初始化，**不是**交互式 GUI 流程或真实抓包验证。
- **ZIP 干净路径**：解压到新的临时目录后，`--version` 与合成 dry-run 再次通过；ZIP 条目不含 `.pem/.key/.pfx/.p12/.token` 或 `session_token` 名称；包含 `LICENSE`、`PORTABLE_README.txt`、`README.md`、`CHANGELOG.md`、`BUILD_INFO.txt`、`THIRD_PARTY_NOTICES.txt` 与 `licenses/`（Python/TclTk/cryptography/cffi/bcrypt/pycparser/PyInstaller）。
- **未做**：没有执行真实抓包、真实发送、`--launch-game`/GUI Steam 按钮或真实 UAC 允许/取消；没有实机验证冻结 exe 的清理链、没有在无 Python/Git 的干净 Windows VM 上手动全流程冒烟，也没有做代码签名。

## 4. 本产品仓 live 验证（2026-12-29，作者自有测试账号，0.1.0 基线）

下面的 live 记录属于 **0.1.0** 的 CLI 内核；0.2.0-alpha.1 新增了冻结打包/GUI 并调整了抓包编排（取消/进度/结构化错误、保留服务清理、UAC 跳过）。本轮没有重跑 live，因此不能把以下结果当作对当前冻结版/GUI 或对本次核心改动的实机保证。

用户明确确认测试号游戏进程已在运行并授权实机。操作边界：每次最多三条 POST；测试号响应里的 `platformAccountId` 不进入公开记录或仓库。

### 4.1 仅 ActivityV2 客户端的首次 live（使用临时只读取得的 token）

最初验证 `redeem` 时，测试号进程已运行，token 由作者私有只读工具取得、只写仓外临时文件，用后删除。执行 `python -m hd2bluecoin redeem --token-file <私有文件> --confirm-send --out <私有报告> --json`，默认 legacy UA、`t8w6`、自动解出的本机块，实际一次 pass 共 **3 条 POST，退出码 0**：

| activityId32 | HTTP | HashStatus | 服务器返回奖励（`mixId × amount`） |
|---|---|---|---|
| `2140130854` | 200 | SignatureValid | `2254107389 × 10` |
| `170839374` | 200 | SignatureValid | `1276729503 × 1`, `2398121714 × 1` |
| `1967761220` | 200 | SignatureValid | `3608481516 × 100` |

这证明了重写后的签名/奖励客户端可用，但此时还在用私有内存通道取 token，不能算完整独立产品链。

### 4.2 内置 `capture` 独立抓包并串通 `redeem`（完整产品链）

1. **先验证“已有连接不热切换”与超时清理**：在游戏已经运行且保有旧 keep-alive 连接时执行 `capture --timeout 120`。它成功 armed（hosts 映射、CA 信任），观察到两个新 TLS relay 建立，但已认证的轮询仍走旧直连，未出现可提取的 Stingray Authorization；超时后产品自动调用提权 disarm，输出 `hosts_clean=True cert_removed=True`，停掉 443/8080 监听（独立进程检查确认）。这次超时失败属于预期运行边界，不写 token 文件。
2. **再验证冷启动/重启游戏能够被抓到**：重新执行 `capture --timeout 180`，成功 armed 后，作者主动结束旧测试号游戏进程并通过 Steam URI 重新启动（该启动动作由外部命令触发；`--launch-game` 参数走同一 Steam URI，但其代码分支未单独作为 live 步骤记录）。新游戏进程建立指向本产品中继的 TLS 连接，产品完成与真实 API 的校验证书上游连接并捕获到一个 Stingray 请求的 `Authorization: session <UUID>`；原始值只写入仓外临时 token 文件，终端仅显示长度 36 与 sha8 前缀。
3. **自动清理核验**：本次成功抓包后，独立检查确认 hosts 中不再有 `# hd2-bluecoin-case` 或该 API 映射；`LocalMachine\Root` 中查不到临时 CA 名称；本产品中继的 443/8080 端口无监听；capture state/证书目录已删除。产品日志 `hosts_clean=True cert_removed=True`、`cleanup complete`。
4. **用刚抓到的 token 直接跑 redeem**：一次 pass 发 **3 条 POST、退出码 0、`ok=true`**。逐条结果：

| activityId32 | HTTP | HashStatus | 服务器返回奖励（`mixId × amount`） |
|---|---|---|---|
| `2140130854` | 200 | SignatureValid | `2254107389 × 10` |
| `170839374` | 200 | SignatureValid | `1276729503 × 3`, `2398121714 × 3` |
| `1967761220` | 200 | SignatureValid | `3608481516 × 100` |

- 这一步的 token 来自**产品内置抓包**，没有再调用私有进程内存读取工具。实测结束后删除了仓外原始 token 文件；脱敏运行报告留在仓外，不提交。
- 公开记录只保留非凭据结果字段；不包含 token、`platformAccountId`、完整签名或原始响应正文。奖励数量由服务器决定：同一天不同时间的两次 `redeem` 分别返回过中间活动 `1+1` 与 `3+3`，更早历史还见过 `2+2`，故不保证固定。
- live 验收判定为“三条请求均被服务器接受并返回奖励回执”；没有额外查询账号余额、背包或重启后持久化，也没有测试重复领取上限。
- **Error 56 记录**：抓包成功并停止中继后，运行中的测试号客户端一度显示 `Error: 56 / communicate with our server`。独立检查确认当时 hosts 无映射、CA 已移除、443/8080 无监听、API 可直连，随后用户观察连接自行恢复。可能属于上游/跨境网络偶发故障，也可能与中继关闭旧连接有关；Error 56 是通用传输错误，不是 hosts/CA 残留判据。产品文案只将其记为可能的瞬时体验问题。

## 5. 已知边界

- **仅 ActivityV2 最小路径**：没有 `/Mission/end` 隔空结算、没有任意活动表遍历、没有并发/循环重试。0.2.0-alpha.1 已有 Tkinter/ttk GUI 和 PyInstaller 便携包，但两者只剩离线冒烟/mock 验证，**尚未实机验收**，便携包未签名、未发布 Release。
- **抓包的系统影响与边界**：内置 `capture`/GUI 仅 Windows，需要一次 UAC；临时修改 `LocalMachine\Root` 与本机 hosts，使用本机非回环 IPv4:443 与 loopback CRL 端口。正常成功、失败和超时会先还 hosts 再停服务；进程被强制终止/断电时可能遗留 hosts 映射或 CA，需要 `cleanup`/“清理残留”（状态丢失时手动移除 `# hd2-bluecoin-case` 行并删除 `HD2 BlueCoin Case Local Capture CA` 根证书）。它不读取游戏进程内存，但会看到经本机中继的该 API 流量请求头；只提取 Stingray session UUID，不落正文、不代理其他域名。旧 keep-alive 连接可能绕过新 hosts，需在 armed 后重启/登录游戏。
- **冻结/GUI 特定边界**：冻结版 `HD2 BlueCoin Case.exe` 与 `hd2-bluecoin.exe` 共用 onedir `_internal/`；需整个文件夹一起移动，不能只复制 exe。无代码签名可能导致 SmartScreen/安全软件拦截。游戏 exe 自动定位与 Steam 启动按钮尚未单独实机验证；`--launch-game` 分支在 0.1.0 live 中由外部命令替代。
- **不是官方协议**：仅对作者当前自用测试环境有效。游戏更新、服务端轮换签名材料、下线/限流活动或调整奖励后，本工具可能返回 401/422/404/空 rewards/其他错误；不保证未来可用或可持续刷取。
- **账号风险**：利用活动奖励配置发请求属于非正常用法，存在封号、回滚、奖励回收或其他处置风险；只在测试号使用。
- **GPLv3 的范围**：本仓未来分发的衍生软件须遵守 GPLv3；它不禁止收费，也不能强制独立重写、纯私人使用或无视许可证的卖家。研究仓仍是 MIT，且没有因为本仓而修改其研究边界。
