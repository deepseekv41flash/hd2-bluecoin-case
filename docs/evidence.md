# 证据、实测与边界

本仓是 [`hd2-signature-lab`](https://github.com/deepseekv41flash/hd2-signature-lab) 的应用案例。下面区分历史第三方工具研究、历史协议实测、本产品仓离线验证、0.2.0 冻结包离线冒烟、0.2.0-rc.1 实机验证与 0.3.0-rc.1 修复/重复发包/限流探测；它们不是同一批实验。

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

### 2.2 0.2.0-alpha.1/rc.1 便携打包与 GUI 适配（95 项 unittest，2026-12-29）

- 在 0.1.0 的 57 项之外新增 38 项，全部通过；仍不访问真实网络、不弹真实 UAC、不改真实 hosts/证书存储：
  - **冻结运行时/助手参数**：源码模式仍为 `python -m hd2bluecoin._privileged`；模拟 frozen 时非管理员 `ShellExecuteExW` 与管理员直连都用同一 exe + `--internal-privileged-helper`；`runtime` 在 frozen 下保护 exe 目录与 `_MEIPASS`，源码下保护仓库；CLI 私有参数派发先于 argparse，且只做状态校验、不修改系统。
  - **抓包核心**：`capture_session()` 成功返回结构化 `CaptureResult` 并在 host/CA/服务清理后才能返回 token；取消/超时/预置取消都走清理并用结构化错误码；等待期间 cancel 仍先 disarm；hosts 清理失败时中继保留，`cleanup_stale_capture()` 验证 hosts 干净后停止同进程保留的服务；证书清理失败时中继已停、state 保留且不返回 token；`ElevationNotStarted` 且 hosts 经独立复核干净时跳过第二次 UAC，hosts 不干净则回退到助手 disarm；progress 回调抛错不影响抓包；事件/结果 `repr` 与日志不含 token。
  - **GUI 模型（无 Tk 显示依赖）**：状态检查（遗留 state、hosts 活动映射、遗留 CA、hosts 不可读、certutil 不可用）、错误码到动作文案、401/422/404/网络错/空奖励提示、报告白名单化与诊断导出清洗（token、UUID、Authorization、`C:\Users\...`、外网 IP 不出现）、本机签名材料加载与 GameNotFound/PE/RVA 错误翻译、Steam URI 调用。
  - **GUI 流程（Tk withdrawn + mock 后端）**：启动检查→抓取进度/armed→抓取成功→预览→二次确认“默认否”→发送一次→逐项结果→完成清除秘密；armed 时取消→回到开始且系统已恢复；armed 时关窗→取消并在清理验证后销毁；清理失败→错误页→重试成功；清理按钮要求确认丢弃内存会话。
  - **CLI 既有 57 项**继续通过；版本变为 `0.2.0-alpha.1`，实机通过后升为 `0.2.0-rc.1`（见 §5）。
- 这些测试使用 fake opener/mocked helper/mock 后端；**不替代**真实 Windows UAC、Schannel、hosts/证书存储或真实游戏流量验证。Tk 流程测试在无显示环境会自动 skip。

## 3. 0.2.0 冻结包离线冒烟（alpha.1 / rc.1，2026-12-29）

构建命令：`python tools/build_portable.py`（Python 3.13.9、cryptography 50.0.2、PyInstaller 6.16.0；Windows 10/11 x64）。产物与构建元数据在仓外工作树的 `dist/`（被 `.gitignore` 忽略，不提交），`BUILD_INFO.txt` 记录 `git_commit`、`source_tree_dirty`、Python/PyInstaller 版本与 `code_signing: unsigned`。

- 一个 PyInstaller onedir 目录，两个 exe 共用 `_internal/`：`hd2-bluecoin.exe`（console CLI）与 `HD2 BlueCoin Case.exe`（windowed GUI，自带 Tk/Tcl 与图标）；ZIP 约 17 MiB（约 980 个条目），解压后约 39 MB。
- **冻结 CLI**：从不同工作目录运行 `--version` 输出 `hd2-bluecoin 0.2.0-alpha.1`；用合成 token + 合成 512 字节块运行 `redeem --json` 退出 0，JSON 为 `dry-run`、3 个内置活动、`max_requests=3`、`keyblock_bytes=512`，输出/错误不含 token 或块十六进制；`--delay 31` 退出 2；`capture --out <bundle>/...` 退出 2 且未创建文件。
- **冻结提权助手派发**：对 CLI 与 GUI 两个 exe 都执行 `--internal-privileged-helper arm --state-file <捕获目录外> --result-file <临时捕获目录内>`，退出 1，结果 JSON `ok=false`，错误为 “state file is outside the approved capture directory”。无 UAC 弹窗、无真实系统修改；证明 windowed GUI exe 也能在窗口/控制台缺失时重新进入 `_privileged` 并写 JSON 结果。
- **冻结 GUI 初始化**：设置测试用 `HD2_BLUECOIN_GUI_SMOKE_FILE`，窗口 withdrawn 下创建 `BlueCoinApp`、执行 `update()` 并写回 `{ok: true, app_version: "0.2.0-alpha.1", phase: "start", system_level: "ready", root_children: 1}`，退出 0。这只验证打包后的 Tkinter/ttk/图标/初始界面可初始化，**不是**交互式 GUI 流程或真实抓包验证。
- **ZIP 干净路径**：解压到新的临时目录后，`--version` 与合成 dry-run 再次通过；ZIP 条目不含 `.pem/.key/.pfx/.p12/.token` 或 `session_token` 名称；包含 `LICENSE`、`PORTABLE_README.txt`、`README.md`、`CHANGELOG.md`、`BUILD_INFO.txt`、`THIRD_PARTY_NOTICES.txt` 与 `licenses/`（Python/TclTk/cryptography/cffi/bcrypt/pycparser/PyInstaller）。
- **该离线冒烟阶段未做**（当时）：真实抓包、真实发送、`--launch-game`/GUI Steam 按钮或真实 UAC 允许/取消；没有在无 Python/Git 的干净 Windows VM 上手动全流程冒烟，也没有做代码签名。2026-12-30 的 live 实机见 §5；rc.1 候选构建重新通过了同一套 build_portable 离线冒烟（95 项测试、版本 `0.2.0-rc.1`、ZIP 解压 dry-run）。

## 4. 本产品仓 live 验证（2026-12-29，作者自有测试账号，0.1.0 基线）

下面的 live 记录属于 **0.1.0** 的 CLI 内核，作为历史基线保留；0.2.0-alpha.1 新增了冻结打包/GUI 并调整了抓包编排（取消/进度/结构化错误、保留服务清理、UAC 跳过）。0.2.0 的冻结版实机验证见下一节 §5。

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

## 5. 0.2.0-rc.1 实机验证（2026-12-30，自有测试号，用户授权）

用户明确表示“现在测试号进程正在跑，做实机验证”，授权对冻结版做 live 验收。边界：每次执行最多一个顺序 pass（最多 3 条 POST），不重试；不公开 token、完整签名、账号 ID 或原始响应；私有 token 用后删除。本机 UAC 策略为 `ConsentPromptBehaviorAdmin=0`（启用 UAC，管理员提权自动放行），所以 UAC 助手由系统自动提权，没有人工确认弹窗；这不是“跳过 UAC”。

### 5.1 冻结 CLI 全链（`0.2.0-alpha.1` 便携 ZIP，核心代码与 rc.1 相同）

- 构建：`dist/hd2-bluecoin-case-0.2.0-alpha.1-windows-x64-portable.zip`，SHA-256 `fc1d3f6cc5516426899327c5d7600ac405564d265bce1e13ad89d0259fdf10b7`；解压到仓外私有目录后测试。rc.1 相对它只新增 GUI 自测钩子、改版本号与文档；CLI 抓包/客户端代码未改。
- 前置状态：测试号人物在飞船（游戏进程 PID 40880）；关闭游戏（`CloseMainWindow`）后，hosts 无相关映射、根存储无本工具 CA、443/8080 无监听、capture state 不存在，`gui_model.inspect_system_status()` 为 `ready`；`find_game_exe()` 定位到本机 `helldivers2.exe`，`extract_legacy_keyblock()` 返回 512 字节。
- `hd2-bluecoin.exe capture --out <仓外私有 token 文件> --launch-game --timeout 180`：armed 日志后打印 `requested Steam launch of Helldivers 2`，游戏进程在 capture 启动约 8 秒后由 Steam URI 拉起（PID 3100）；中继记录 4 次 `TLS relay established to verified upstream`，随后 `captured Stingray session token`、`cleanup helper: hosts_clean=True cert_removed=True`、`cleanup complete`。退出码 0；token 只写入私有文件（长度 36，sha8 只在私有日志），`--version` 输出 `hd2-bluecoin 0.2.0-alpha.1`。
- 抓包后独立只读检查：hosts `Select-String` 无输出；443/8080/18080/28080/38080/48080 监听数 0；capture `state.json` 不存在；`inspect_system_status()` 为 `ready`；游戏进程仍运行。期间游戏端再次出现 `Error: 56` 瞬时提示（与 0.1.0 记录一致）；清理检查干净，随后重启/重新登录后继续可用。
- `redeem --token-file <上述私有文件>`（默认 dry-run）：退出 0，3 个内置活动、512 字节块、`DRY-RUN: nothing was sent`，输出不含原始 token/块内容。
- `redeem --token-file <上述私有文件> --confirm-send --out <仓外私有报告>`：退出 0，`ok=True`，`3/3` 条请求均为 HTTP 200 / `HashStatus: SignatureValid` / accepted / rewarded：

| activityId32 | HTTP | HashStatus | 该次 rewards（mixId × amount） |
|---|---|---|---|
| 2140130854 | 200 | SignatureValid | 2254107389 × 10 |
| 170839374 | 200 | SignatureValid | 1276729503 × 2、2398121714 × 2 |
| 1967761220 | 200 | SignatureValid | 3608481516 × 100 |

- 私有报告只留仓外：程序化确认其中不含原始 token（仍含 `X-Signature`/请求字段/ct 等现场数据，按私有日志保管）。CLI 结束后已删除该次 token 文件并确认默认/自定义 token 文件均不存在。

### 5.2 冻结 GUI 全链（`0.2.0-rc.1` 候选构建）

- 构建：`hd2-bluecoin-case-0.2.0-rc.1-windows-x64-portable.zip`（候选构建，含 `hd2bluecoin/gui_live_test.py`；实机通过后重新文档构建的最终 ZIP 会更新校验值）。解压到仓外私有目录。
- **驱动方式（限制必须明确）**：CUA 对新应用的访问授权超时（`APP_ACCESS_TIMED_OUT`，没有用户授权），因此没有用真实鼠标逐按钮点击。改为维护者私有的外部 runner + 产品内环境变量门控的 `LiveTestController`：真实启动冻结 `HD2 BlueCoin Case.exe` 窗口 EXE，进入正常 `tk.Tk()` 主循环和 `BlueCoinApp`；控制器按真实阶段调用与按钮同一批处理函数（`_start_capture` / `_on_open_game` / `_confirm_and_send` / `_reset_to_start`），仅把 `messagebox.askyesno` 临时替换为返回 `True`（确认对话框本身没有真实显示与点击）。外部 runner 读取脱敏状态 JSON，在 armed 时用 `CloseMainWindow` 优雅关闭正在运行的旧游戏（未强杀），写 gate 文件后由 GUI 的“打开游戏”处理函数调用同一 Steam URI。
- 关键时序（selftest 状态 JSON）：`initializing` 0.0s → `starting_capture` 0.15s → `armed_waiting_for_game_closed` 1.85s → （外部关闭旧游戏 PID 3100）→ gate → `open_game_requested` 7.92s → （游戏经 Steam URI 重启、登录并发出新连接）→ token → 预演 → `confirm_auto_answered_yes` 51.78s → `result_ready` 58.84s → `done` 59.39s。
- 结果：`capture_outcome` = `{hosts_clean: true, cert_removed: true, elapsed_seconds: 51.101, token_sha8: <8位>, token_length: 36}`；keyblock 512 字节、三活动预演；一次真实 `redeem` pass `3/3` 全 200 / `SignatureValid` / rewarded，奖励与 §5.1 表格完全相同（同样是 ×10、×2+×2、×100）。`token_cleared=True`（完成后 token、keyblock、report 均为 None）、warnings 为空、`system_level_after_reset="ready"`；GUI 退出码 0，游戏由 GUI 按钮重新拉起并在结束后仍在运行。
- 清理后独立检查：hosts 无相关映射；根存储无 `HD2 BlueCoin Case Local Capture CA`；443/8080/18080/28080/38080/48080 监听数 0；capture state 不存在；`gui_model.inspect_system_status()` 为 `ready`；无 `HD2BlueCoinCase\session_token.txt`、无本次私有 token 文件；CLI/GUI 进程均已退出。selftest 状态 JSON 只含 `token_sha8`、清理布尔值、`sanitize_report()` 白名单字段，未发现 `x_signature`、请求字段或响应正文（`ct`/`token`/`keyblock` 子串只来自 `elapsed_seconds`/`token_sha8`/`token_cleared`/`keyblock_bytes` 等字段名）。
- **未在本次 GUI live 覆盖**：真实鼠标/键盘点击、真实显示并人工确认“确认发送”对话框、无 Python 干净 VM 手工走查、小屏/高 DPI 实机。真实 Tk 主循环、冻结 windowed exe、内部 helper arm/disarm、真实抓包与清理、Steam URI 按钮处理函数、预览取块、一次真实发送、结果与完成清密路径均实际执行。
- rc.1 候选构建在文档同步后再次由 `tools/build_portable.py` 重建并跑过 95 项单元测试、标准离线冻结冒烟与 ZIP 解压 dry-run 冒烟；最终 ZIP 的 SHA-256 以本地 `dist/SHA256SUMS.txt` 与交接档记录为准（`dist/` 不入库）。

## 6. 已知边界

- **仅 ActivityV2 最小路径**：没有 `/Mission/end` 隔空结算、没有任意活动表遍历、没有并发/循环重试。0.2.0-rc.1 已有 Tkinter/ttk GUI 和 PyInstaller 便携包，并完成冻结 CLI 与冻结 GUI 的受控实机（§5）；GUI 实机由内部自测控制器驱动，没有真实鼠标点击或真实确认对话框点击；仍未做无 Python 干净 VM 手工走查、未签名、未发布 Release。
- **抓包的系统影响与边界**：内置 `capture`/GUI 仅 Windows，需要一次 UAC；临时修改 `LocalMachine\Root` 与本机 hosts，使用本机非回环 IPv4:443 与 loopback CRL 端口。正常成功、失败和超时会先还 hosts 再停服务；进程被强制终止/断电时可能遗留 hosts 映射或 CA，需要 `cleanup`/“清理残留”（状态丢失时手动移除 `# hd2-bluecoin-case` 行并删除 `HD2 BlueCoin Case Local Capture CA` 根证书）。它不读取游戏进程内存，但会看到经本机中继的该 API 流量请求头；只提取 Stingray session UUID，不落正文、不代理其他域名。旧 keep-alive 连接可能绕过新 hosts，需在 armed 后重启/登录游戏。
- **冻结/GUI 特定边界**：冻结版 `HD2 BlueCoin Case.exe` 与 `hd2-bluecoin.exe` 共用 onedir `_internal/`；需整个文件夹一起移动，不能只复制 exe。无代码签名可能导致 SmartScreen/安全软件拦截。`find_game_exe()` 自动定位、`--launch-game` 与 GUI “打开游戏” Steam URI 已分别在冻结 CLI/GUI 的 2026-12-30 实机中成功；仍未做真实手工鼠标点击、干净 VM 手工走查或跨机器验证。
- **不是官方协议**：仅对作者当前自用测试环境有效。游戏更新、服务端轮换签名材料、下线/限流活动或调整奖励后，本工具可能返回 401/422/404/空 rewards/其他错误；不保证未来可用或可持续刷取。
- **账号风险**：利用活动奖励配置发请求属于非正常用法，存在封号、回滚、奖励回收或其他处置风险；只在测试号使用。
- **GPLv3 的范围**：本仓未来分发的衍生软件须遵守 GPLv3；它不禁止收费，也不能强制独立重写、纯私人使用或无视许可证的卖家。研究仓仍是 MIT，且没有因为本仓而修改其研究边界。

## 7. 0.3.0-rc.1 修复与重复发包验证（2026-12-30，自有测试号，用户授权）

本节是 0.2.0-rc.1 之后的新一批实验。用户明确授权：尝试修复抓包后的 Error 56、把同一会话的受控重复发包做成功能、并对自有测试号开展发包频率上限探测。所有 live 凭据、私有报告与截图仅留仓外；以下只记录聚合状态、活动 ID、`mixId × amount` 与响应状态。

### 7.1 离线验证（111 项 unittest）

- 在 0.2.0-rc.1 的 95 项基础上新增 16 项，全部通过：
  - 真实 loopback TLS 夹具验证 `stop(grace)`：监听器立即关闭、已接受隧道在宽限期内继续双向转发并可完整收到 keep-alive 响应，对端主动关闭后 `drained=True`；到期未关闭时发送 TLS `close_notify`（`drained=False, graceful_closed>=1, connections_force_closed=0`），对端得到干净 EOF。
  - relay 回归：改造中曾用 30 次真实 TLS 循环发现 `recv` 超时偶发 `BlockingIOError` 导致丢响应；将其与 `SSLWantReadError` / `SSLWantWriteError` 一同视为暂时唤醒后，30/30 通过。
  - `redeem_passes`：同 token 两轮 6 次请求、每条重新生成 `missionId` 并重新签名、轮内/轮间 sleep 序列正确；HTTP 429 首败立即停并按 `Retry-After` 截断保存；空 rewards 立即停；取消冷却不开始下一轮；轮数 1–20 与轮间 0–300 秒边界在调用 opener 前校验。
  - CLI：多轮 dry-run 只显示计划不联网；多轮确认调用 `redeem_passes` 且透传 `passes`/`pass_interval`；429 时人类输出包含 `rate_limit`、聚合完成轮数、退出码 1。
  - GUI 模型：轮数/冷却文本解析与边界；多轮 429 与取消摘要；诊断白名单保留轮次/限流/`Retry-After` 等聚合字段而仍丢弃签名、请求字段与 token。
  - GUI 流程（Tk withdrawn + mock 后端）：同一次抓取后设置 2 轮/1.5 秒，确认框显示 2 轮，后端仅收到一次 `redeem_passes` 调用且使用同一 `token`；429 后结果表显示 6 行（含 2 条未发送占位），状态标题含 429；完成后重置为默认 1 轮/25 秒；无效轮数在联网前被拦截；停止按钮设置取消事件。
- 编译与完整 unittest 通过；`tests/test_gui_flow.py` 的 `_dispose_root` 线程等待/`gc.collect()` 保护保持不变。

### 7.2 Error 56：优雅排空 + 180 秒宽限 + TLS close_notify（源码/冻结实机 + CUA 截图）

同一测试日的抓包实验按时间顺序：

| 版本/行为 | 日志聚合 | CUA 观察 |
|---|---|---|
| A. 仅 listener 先关 + 排空在途隧道，到期仍硬切（10s） | `drained=False waited=10.003s force_closed=2`；hosts/CA 清理已验证 | 启动阶段 `ERROR ... Error: 7 ... Status: -1 / communicate with our server`，底部 Retrying In 10 |
| B. 加入 TLS `close_notify` 收尾，仍为 10s 宽限（源码） | `drained=False waited=11.379s graceful_closed=2 force_closed=0`；`cleanup complete`，退出码 0 | 游戏启动进入飞船主界面，截图无 Error 弹窗（此次为成功样本） |
| C. 同 10s + `close_notify` 的冻结 CLI（`0.3.0-rc.1` 中间构建 `df20423`，ZIP SHA-256 `1375c563…8977c`） | `drained=False waited=11.713s graceful_closed=2 force_closed=0`；hosts/CA/端口/capture state 干净 | 过场期间未见错，但过场结束、进入账号/服务器初始化时仍出现 `Error: 7 / communicate with our server`（与早先 Error 56 同类） |
| D. `drain_seconds=60`（源码；曾暂定为默认） | `elapsed_seconds=90.018, waited=61.077s, drained=False, graceful_closed=2, force_closed=0`；hosts_clean/cert_removed true、drain_complete true | 该次抓包返回时游戏已在飞船主界面；再等 20 秒仍稳定、无 Error 弹窗（成功样本） |
| E. 60 秒为默认的冻结构建（`0.3.0-rc.1`，commit `6958766`，ZIP SHA-256 `58d255e7…5d98e63`） | `waited=61.413s graceful_closed=2 force_closed=0`；`cleanup complete`，hosts/CA/端口/capture state 干净 | 抓包结束时仍在过场（截图“Become a HERO.”）；继续等待后过场结束仍出现 `Error: 7 / communicate with our server`。**60 秒也不可靠。** |
| F. `drain_seconds=180`（源码；最终默认） | `elapsed_seconds=212.992, waited=181.105s, drained=False, graceful_closed=1, force_closed=0`；hosts_clean/cert_removed true、drain_complete true | 抓包返回时游戏已在飞船菜单（暂停菜单画面），再等 20 秒截图仍稳定在飞船、无 Error 弹窗 |

- 六次实验均为 `capture --launch-game --timeout 180` 自动拉起游戏、抓到 token 并恢复 hosts/CA；独立只读检查 `inspect_system_status()` 为 `ready`、443/8080/18080/28080/38080/48080 无监听、capture state 不存在。
- **结论（经过多次否定，最终定为 180 秒）**：只排空到期硬切会复现 Error 7；10 秒 + `close_notify` 也不能保证消除——源码一次成功但冻结 CLI 过场后失败；60 秒同样出现源码一次成功、冻结 CLI 过场后失败。**只有 180 秒在源码 live 中让整个启动/登录在旧隧道仍打开时完成**：抓包返回时已进入飞船菜单，并稳定保持 20 秒以上。因此最终默认宽限为 **180 秒**（校验上限 300 秒）。如启动/登录更慢，180 秒可能仍不足；通用传输错误也不能全部归因于本工具，不能承诺永不返回 Error 56。最终冻结包以 180 秒复验的结果见 §7.5。
- 已发送的 `close_notify` 从单元夹具看是干净的 TLS EOF，但游戏在启动流程中仍依赖这些连接；足够长的宽限（本次 180 秒）是实测有效、但非协议级根治的缓解。后续如再改宽限/连接生命周期，必须重新做冻结版 live + CUA，不要只凭 `graceful_closed=0 force_closed` 指标宣称无错。中途曾两次过早宣称 10 秒或 60 秒已修复，均被后续 live 否定，公开记录保留该修正轨迹。
- 实现不变量保持：仍先由助手验证并恢复 hosts、移除临时 CA；然后停 relay 监听，排空既有隧道，`close_notify`，最后才强制回收仍存活的连接。未放宽主机/SNI/证书校验或 TLS 转发内容。
- CUA 截图、原始抓包日志仅保存在仓外私有目录；仓外原件不作为可复现协议的替代。

### 7.3 单次抓包、同一 token 重复发包（源码 CLI live）

同一份私有 token 文件（sha8 仅私有日志可见）跨多个独立 `python -m hd2bluecoin redeem` 进程复用；游戏保持运行在同一登录会话中（未重新登录，因此未被新会话推翻）。

| 实验 | 结果 | 服务器返回的 rewards（每次活动均 HTTP 200 / SignatureValid） |
|---|---|---|
| 单轮基线（3 条） | 1/1 轮、3/3 条 rewarded | `2140130854` ×10；`170839374` 1+1；`1967761220` ×100 |
| `--passes 2 --pass-interval 5` | 2/2 轮、6/6 条 rewarded | 两轮均：×10；2+2 / 3+3；×100 |
| 最终默认 `--passes 2`（默认 25s 冷却） | 2/2 轮、6/6 条 rewarded | 两轮均 rewarded：×10；3+3 / 1+1；×100 |

- 三条 `redeem` 都由不同进程执行并各自显式 `--confirm-send`；同一进程内的多轮由 `redeem_passes` 复用同一 token。两者合计说明：token 不是一次性，跨进程/同进程都可继续用，直到新登录会话；这与研究仓 §12.4 的结论一致。
- **冻结 CLI 多轮**：`0.3.0-rc.1` 中间构建 `df20423` 的 `hd2-bluecoin.exe redeem --passes 2 --confirm-send`（默认 25 秒冷却，client 代码与最终相同）在 180 秒长排空源码抓到的同一 token 上返回 `2/2` 轮、`6/6` 条 HTTP 200 / `SignatureValid` / rewarded（两轮均 ×10、3+3 / 1+1、×100）。证明打包后的 CLI 也能在同一次运行中复用 token 完成多轮。
- 每轮仍重新生成 `missionId` 等随机字段并重新签名；报告中的 `token_masked` 只含 sha8；所有私密报告仅仓外。奖励数量由服务器决定（同日不同轮中间活动见过 1+1、2+2、3+3），不保证重复领取上限或持久化余额。

### 7.4 发包频率上限探测（顺序请求）

工具：公开 CLI 功能之外使用仓外私有聚合探针，直接以一个已捕获 token 顺序发单活动请求；探针只把状态/时间/奖励数写入仓外私有 JSON，不打印 token、签名或正文。所有实验都在**自有测试号**、无并发的情况下进行。

| 时点（本地约） | 操作 | 观测 |
|---|---|---|
| 00:48:17–00:48:47 | 基线 1 轮 + `--passes 2 --pass-interval 5` | 9 条连续成功（3+6），全部 200/rewarded |
| 00:49:04 | 立即 `--passes 8 --pass-interval 0 --delay 0` | **第 1 条就 HTTP 429**；本轮停，`requests_sent=1/24`, `rate_limited=true` |
| 00:50:29 | 空闲约 100 秒后单请求探针 | HTTP 200 / rewarded |
| 00:50:35–00:50:48 | 顺序 burst：1 次成功探针后又发 8 条（共 15 允许） | **8 × 200 + 第 9 次尝试 429**；总成功数达到 9 后下一条被限流；最后成功与 429 相隔约 0.9s |
| 00:52:02 | 空闲约 75 秒后单请求探针 | HTTP 200 / rewarded |
| 00:52:11–00:52:24 | fill 8 条顺序请求 | 8 × 200，成功；与 00:52:02 的单条合计 9 |
| 00:53:34 | 空闲约 69 秒后单请求探针 | HTTP 200 / rewarded |

- **观测到的限流阈值**：在这两个独立周期中，服务端允许 **9 条成功请求**；紧接着的下一条（第 10 条）返回 HTTP 429，与请求分布在三个活动还是只打一个活动无关。
- **429 形态**：HTTP 429，响应体长度 0、无 `Retry-After` 或 JSON error 字段；仍带 `HashStatus: SignatureValid` 头。客户端判据是 `status==200 && HashStatus==SignatureValid`，故 429 计为 `accepted=false/rewarded=false`，且源码在首个 429 后没有发送任何后续请求。
- **恢复时间**：两次在耗尽配额后分别空闲约 75 秒、69 秒，下一条单请求均恢复 200/rewarded。精确的服务器窗口/算法（滑动窗口、令牌桶或其它）未知，观测上是一次短时 burst 上限 9 条且约 1 分钟后恢复。
- **默认值决策**：默认单轮不变；多轮默认轮间冷却设为 **25 秒**（低于此值会提示 429 风险）。每轮 3 条约数秒，25 秒冷却使第 4 轮首条距离第 1 轮首条明显超过 75 秒，从而不会在默认多轮路径中持续越过观测到的 9 条上限。**默认策略下 2 轮 live 已通过；未在 live 中跑 4 轮默认路径，亦未测试并发**；服务端未来可能调整。
- 研究仓 `THIRDPARTY-HD2BLUECOIN-RE-2026-12-05.md` 只记录了第三方把 `rewards:[]` 当作限流信号；本次是本仓首次实测 HTTP 429 的具体数量和恢复窗口，不把旧文档当阈值证据。

### 7.5 最终 0.3.0-rc.1 冻结构建与 live 复验

- **最终 ZIP**：`hd2-bluecoin-case-0.3.0-rc.1-windows-x64-portable.zip`，16.7 MiB、980 条目，**SHA-256 `52feaaf1ff1473a9670a3e9eae4f9779f7c001a5a3ca092156e5a6b27bef7d92`**；`BUILD_INFO.txt`：commit `ba7f3804db866595f7dec91357bf283a58f2800b`、`source_tree_dirty: no`、Python 3.13.9、PyInstaller 6.16.0、`code_signing: unsigned`、`live_validated: no (offline smoke only for this frozen build)`。该字段表示构建脚本只做离线冒烟；后续实机结果记录在本节，不改写 ZIP。构建脚本从干净树跑过 111 项 unittest、冻结 CLI `--version`、dry-run/非法输入/仓内 `--out`/双 exe helper 校验/GUI 初始化，以及 ZIP 解压后的版本+dry-run 冒烟。
- **冻结 CLI 抓包（默认 180 秒宽限）**：解压 ZIP 到干净临时目录；关闭正在运行的游戏后执行 `hd2-bluecoin.exe capture --out <私有文件> --launch-game --timeout 180`。日志：`capture` → `cleanup helper: hosts_clean=True cert_removed=True` → `relay drain: drained=False waited=181.143s graceful_closed=2 force_closed=0` → `cleanup complete`，退出码 0；token 只写入仓外私有文件，随后删除。抓包返回瞬间 CUA 截图显示游戏已在飞船菜单，**等待 20 秒再截图仍在同一飞船菜单、无 Error 弹窗**。
- **冻结 CLI 重复发包**：`0.3.0-rc.1` 中间构建 `df20423`（client 代码与最终相同）用 `--passes 2 --confirm-send`（默认 25 秒冷却）在 180 秒长排空源码抓到的同一 token 上得到 2/2 轮、6/6 条 HTTP 200/`SignatureValid`/rewarded；最终 ZIP 的同一能力由下面冻结 GUI 的 2 轮 live 再次覆盖。
- **冻结 GUI 全链（最终 ZIP，env-gated `LiveTestController`，非真实鼠标）**：私有外部 runner 以 `HD2_BLUECOIN_GUI_LIVE_PASSES=2`、`HD2_BLUECOIN_GUI_LIVE_PASS_INTERVAL=25` 启动解压后的 `HD2 Blue Coin Case.exe`，由真实 Tk 主循环和同一批处理函数驱动：初始 `app_version=0.3.0-rc.1`、phase start → 开始抓取 → armed(1.79s) → runner 优雅关闭旧游戏并写 gate → GUI 的 Steam 打开游戏处理函数(7.68s) → 自动抓包/排空 → 预演 → 自动确认(232.2s) → 结果(269.4s) → 重置(269.84s) → done(270.0s)，退出码 0。
  - `capture_outcome`: `hosts_clean=true, cert_removed=true, elapsed_seconds=231.358, drain_complete=true, drain_seconds=181.44, drain_graceful_closed=1, drain_force_closed=0, token_length=36, token_sha8=589213ab`。
  - `report`: `ok=true, passes_requested=2, passes_completed=2, pass_interval_seconds=25.0, requests_sent=6, activity_total=6, stopped_reason=null, rate_limited=false, cancelled=false`；6 条均 200/`SignatureValid`/accepted/rewarded：第一轮 ×10、2+2、×100；第二轮 ×10、1+1、×100（rewards 由服务器决定）。
  - `token_cleared=true`、`warnings=[]`、`system_level_after_reset=ready`；状态 JSON 仅含 `token_sha8`、聚合/白名单报告，不含 token、签名或请求正文。结束后 CUA 截图仍在飞船菜单、无 Error；独立只读检查 `inspect_system_status()` 为 ready，443/8080/18080/28080/38080/48080 无监听，capture state 不存在，私有 session token 文件为空；游戏进程仍在运行。
  - GUI 实机仍由环境变量门控控制器自动回答确认框，不是真鼠标点击；中途一次 GUI 启动失败是外部私有 runner 的 `logs` 目录不存在（截图错误为 `gui-live_test.py _write` 写状态路径失败），创建目录后同一最终 EXE 正常完成；不是产品崩溃。

### 7.6 未验证 / 限制

- 限流精确窗口、跨账号/跨日/长期稳定性未知；没有并发或无限重试路径，遇到 429 不自动重试；默认25s多轮未做4轮 live（仅2轮 live 通过），服务端可能变更。
- 180 秒宽限在本次源码与最终冻结 CLI/GUI live 中均让游戏稳定进入飞船；但它只是覆盖本次启动/登录耗时的窗口，若机器或服务更慢仍可能不足。Error 56/7 的通用传输错误也可能来自上游/跨境链路，不能承诺永不出现。
- 真实鼠标/键盘逐按钮点击与真实确认对话框点击未做；无 Python 干净 VM 手工走查未做；代码签名、GitHub Release、自动更新未做。

## 8. 0.3.0-rc.2 防火墙提示修复验证（2026-12-30，自有测试号，用户授权）

本节只记录本轮新增的防火墙修复；§7 的 rc.1 功能、180 秒排空、重复发包和限流结果保持为历史基线。所有 live 均在作者自有测试账号上完成；私有 token、原始报告与截图留在仓外私有目录，本文不包含 token 原值、签名或账号标识。

### 8.1 根因与参考仓对比

- **参考仓没有防火墙方法可照抄**：对 `hd2-proxy-toolkit`（master `18e694e`，干净工作树）的 py/md/ps1/spec 等全部文本检索，未发现 `Firewall`、`FwPolicy2`、`advfirewall`、`netsh firewall`、`HNetCfg`、`New-NetFirewallRule` 等规则/提示处理（只有无关的端口排除范围说明）。其 exe 的本地 Authenticode 签名也不能替代防火墙规则。
- **参考工具同样弹过、也留下了自动规则**：读取 `HKLM:\SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules` 的原始值，本机在 rc.2 运行前共有 **921** 条，其中 **22** 条 `Defer=User` 的 Windows 自动询问放行规则，按程序路径成对出现：`TCP Query User{GUID}...`（Protocol=6）与 `UDP Query User{GUID}...`（Protocol=17），`Action=Allow|Active=TRUE|Dir=In|Profile=Public|Defer=User`，没有 LocalPort 限制。
  - 参考工具 `hd2proxy.exe` 有 5 个路径 × 2 = **10** 条；本产品旧构建有 6 个路径 × 2 = **12** 条。另一个 `hd2-crs-block-out` 是无关的 crs-handler 出站 Block，不是询问规则。旧路径后来不再问，是因为之前点过 Allow 并被系统记住；换解压路径/换 exe 就是新程序。
- **本机网络**：`Get-NetConnectionProfile` 活动网络为 `以太网:Public`；Domain/Private/Public 三个防火墙配置都 Enabled（入站默认 NotConfigured）。中继绑定本机非回环 IPv4 `100.67.166.116:443`，不是可以被系统忽略的回环监听。
- **修复前全新路径证据**：解压 rc.2 到新私有目录后、第一次运行前，原始规则中匹配该私有目录标记的为 **0**，`Get-NetFirewallRule -Group 'HD2 BlueCoin Case'` 也为 **0**；历史自动询问规则 22 条全部来自旧路径。

### 8.2 修复实现摘要

- 冻结 exe 在同一轮既有 UAC 中，由提权助手 `_arm` **先**执行 `_ensure_firewall_rule()`，再装 CA、写 hosts。规则只针对助手自身解析后的 `sys.executable` 绝对路径：入站、TCP、LocalPort 443、Allow、`Profile Any`、Enabled；组 `HD2 BlueCoin Case`，显示名 `HD2 BlueCoin Case Capture Relay <路径哈希>`。脚本创建后校验恰一条、ApplicationFilter.Program 与 PortFilter.LocalPort；程序路径/规则名经环境变量传，不取 state 或外部输入。
- 仅 `runtime.is_frozen()` 时创建；源码模式直接跳过，不给 `python.exe` 加规则。CLI 与 GUI 是同一目录下不同 exe，各有规则；arm 内后续步骤失败会回滚本次创建；正常 `disarm`/`cleanup` 不删规则（hosts/CA 先恢复，而中继仍可排空最多 180 秒）。
- `capture.py` 把 arm 移到 CRL/代理构造与绑定之前；arm 成功后 `armed=True` 并进入外层 try/finally，因此随后启动失败也会提权 `disarm`。arm 失败/UAC 未启动时不会创建任何监听。GUI 阶段/准备文案、错误指南和 CLI 帮助已同步。
- 离线：**123 项** unittest（新增 12 项）通过，覆盖规则脚本/参数/路径哈希/失败清理/前缀保护、arm 顺序与回滚、helper 先于 CRL/代理、arm 失败无服务、arm 后代理或 CRL 启动失败仍回滚 hosts/CA、旧 UAC 跳过路径不构造服务等。

### 8.3 最终冻结包

- ZIP：`hd2-bluecoin-case-0.3.0-rc.2-windows-x64-portable.zip`，16.7 MiB、980 entries，**SHA-256 `ac782b7240db95ccaa782dbdfd5b43d74eb9a7739857ab98806066a122491461`**，`dist/SHA256SUMS.txt` 一致。
- 解压后 `BUILD_INFO.txt`：version `0.3.0-rc.2`、git_commit `59748bf96fab28d057d405543112ea091442d043`、`source_tree_dirty: no`、Python 3.13.9、PyInstaller 6.16.0、onedir、`code_signing: unsigned`、`live_validated: no (offline smoke only for this frozen build)`（该字段只描述构建时离线冒烟；live 结果由本节补记，不改写 ZIP）。
- 构建脚本从干净树运行 123 项 unittest、生成 CLI `hd2-bluecoin 0.3.0-rc.2` 与 GUI，完成冻结 CLI/GUI 离线 smoke（版本、dry-run、非法输入、受保护 `--out`、两 exe helper 校验、GUI 初始化）及 ZIP 解压后的版本+dry-run 冒烟。
- **CI**：首次 push（`74b0020`，产品代码与构建提交 `59748bf` 相同）的 GitHub Actions `windows` 仅在新测试 `test_firewall_rule_name_is_stable_and_path_specific` 失败：GitHub runner 的临时目录含 8.3/别名，未解析路径与 `.resolve()` 后路径哈希不同；这是测试对临时路径的假设，不是产品缺陷（产品 `_ensure_firewall_rule` 本来就以已解析的 `sys.executable` 计算规则名）。提交仅测试修正 `f815d12`：用已解析路径做词法 `.` 规范化对照与另一路径差异校验，不假定临时目录无别名；随后 Actions run [52580887451](https://github.com/deepseekv41flash/hd2-bluecoin-case/actions/runs/52580887451) 在 `f815d12` 上 `success`（Unit tests、Compile all、Hygiene guard、Whitespace check 全通过）。测试修正未改产品源码，故已验证的 ZIP/构建指纹不需重建、仍为 `ac782b…1461`。

### 8.4 冻结 CLI live：全新路径、无旧规则、无额外询问

- 从 ZIP 解压到全新私有目录，以该目录 `hd2-bluecoin.exe capture --out <私有文件> --launch-game --timeout 180` 运行；开始前该路径 raw/custom 规则 0，游戏未运行。
- **抓包结果**：退出码 **0**，总耗时 **224.988 s**。日志顺序：`requesting one UAC elevation for a minimal Windows Firewall allow rule...` → `minimal Windows Firewall allow rule ready for this executable: inbound TCP 443 only (kept after capture; ...)` → `armed. hosts now maps ...` → `local CRL: http://127.0.0.1:8080/ca.crl` → `local TLS relay listening: 100.67.166.116:443 -> ...:443` → `requested Steam launch` → `captured Stingray session token ... value withheld` → `cleanup helper: hosts_clean=True cert_removed=True` → `relay drain: drained=False waited=181.525s graceful_closed=2 force_closed=0 (hosts and CA already restored)` → `cleanup complete` → token saved（只显示 sha8=`ca300627`, length=36）。
- 私有 token 文件读取长度核对为 36 后立即删除；未打印或提交原值。
- **防火墙实测**：运行期间原始规则值 921→**922（+1）**，新路径匹配 **1**，`HD2 BlueCoin Case` 组 **1**：
  - `DisplayName=HD2 BlueCoin Case Capture Relay 895e7386a7`，`Group=HD2 BlueCoin Case`，`Enabled=True`，`Direction=Inbound`，`Action=Allow`，`Profile=Any`，`Protocol=TCP`，`LocalPort=443`，`RemoteAddress=Any`，`Program=<新路径>\hd2-bluecoin.exe`。原始值：`v2.33|Action=Allow|Active=TRUE|Dir=In|Protocol=6|LPort=443|App=<新路径>\hd2-bluecoin.exe|Name=HD2 BlueCoin Case Capture Relay 895e7386a7|Desc=Allow the local capture relay (TCP 443) for this executable only.|EmbedCtxt=HD2 BlueCoin Case|`。
  - 自动询问规则在运行期间和结束后均保持 **22**，新路径没有出现 `TCP Query User…` / `UDP Query User…` 对。若 Defender 曾另弹且被允许，系统应给新 exe 新增这类自动规则（预期 +2）；未出现即为本次未触发/未被记录为询问放行。结束后 raw=922、custom=1、该路径规则=1，说明规则保留而 hosts/CA 已清理。
- **游戏观察**：CUA 在排空期间（约 01:46:48）截图已是飞船菜单（`SES Agent of Steel`、GAME/SOCIAL/OPTIONS）；抓包于 01:49:04 返回、`cleanup complete`，返回后约 100 s（01:50:44）再次截图仍为飞船菜单、无 Error，`helldivers2` PID 32028 `Responding=True`。截图只保存在私有证据目录，不提交。
- 结束后 `inspect_system_status()`：`system_level=ready`、`就绪 · hosts 正常 · 未发现临时 CA`；hosts 标记不存在、443/8080 等无该产品监听、capture state 不存在、私有 token 不存在。

### 8.5 冻结 GUI live：第二条独立 exe 规则与完整确认发送

- **第一次 GUI arm（测试 harness 失败前）**：全机 custom=1（只有 CLI 规则）时运行同一解压目录的 `HD2 Blue Coin Case.exe`；armed 后 custom=**2**、raw=**923（+1）**，新增规则 `HD2 BlueCoin Case Capture Relay f87bed62ad`：Program 为 `<新路径>\HD2 Blue Coin Case.exe`，其余同为入站/TCP/LocalPort 443/Allow/Any/Enabled；自动询问规则仍 **22**。这证明窗口 exe 的首次监听也由窄规则覆盖、未留下新的自动询问规则对。
- **测试 harness 故障与产品恢复**：私有 runner 在 armed 时试图先关闭一个游戏实例；`CloseMainWindow` 等 8 s 超时后 `Stop-Process -Force` 只等 2 s 就判断仍存活并失败退出。runner 的 finally 随后强制终止 GUI，因为发生在 armed 阶段，留下 state/hosts/CA；这是外部测试工具故障，不是产品抓包结果。期间无 token 返回、无奖励发送。运行冻结 CLI `hd2-bluecoin.exe cleanup`：退出 **0**，`cleanup helper: hosts_clean=True cert_removed=True` → `stale capture cleaned: hosts restored, local CA trust removed.`，随后状态 ready、端口/state/hosts 干净。两产品规则仍保留（符合生命周期设计）。
- **重试完整 GUI live**：从无游戏进程的干净状态启动同一最终 ZIP 的 GUI（私有 env-gated `LiveTestController`，非真实鼠标点击；自动回答发送确认框为“是”）。runner 退出 **0**、总耗时 **234.775 s**，GUI `app_version=0.3.0-rc.2`：
  - 阶段：initializing → starting_capture（0.16 s）→ armed（3.83 s）→ gate 后调用“打开游戏（Steam）”处理函数（open_game_requested 4.61 s）→ 自动抓包/排空/预演 → 确认自动回答 yes（226.82 s）→ result_ready（232.33 s）→ reset_requested（232.84 s）→ done（233.0 s），退出码 0。
  - `capture_outcome`：`hosts_clean=true, cert_removed=true, elapsed_seconds=226.224, drain_complete=true, drain_seconds=180.422, drain_graceful_closed=1, drain_force_closed=0, token_length=36, token_sha8=0a9d880b`。
  - `report`：`ok=true, passes_requested=1, passes_completed=1, pass_interval_seconds=25.0, requests_sent=3, activity_total=3, stopped_reason=null, rate_limited=false, cancelled=false`；3/3 条 HTTP 200 / `SignatureValid` / accepted / rewarded：`2140130854 → 2254107389 × 10`；`170839374 → 1276729503 × 2`、`2398121714 × 2`；`1967761220 → 3608481516 × 100`（数量由服务器决定）。本轮只重新验证 1 轮路径；2 轮默认冷却在 rc.1 已实测。
  - `token_cleared=true`、`warnings=[]`、`system_level_after_reset=ready`；状态/报告只留聚合与白名单，不含 token/签名/请求正文。结束后约 46 s（01:56:34）CUA 截图为飞船菜单、无 Error，`helldivers2` PID 33980 `Responding=True`。
  - GUI 运行期间及结束后的原始规则：raw=923、新路径规则=2（CLI + GUI 各自的窄规则）、`HD2 BlueCoin Case` 组=2、自动询问规则始终 **22**；不存在新的 TCP/UDP 自动询问对。

### 8.6 收尾清理与边界

- **临时测试规则移除**：两套 live 结束后，仅对 `HD2 BlueCoin Case` 组内两条以 `HD2 BlueCoin Case Capture Relay ` 开头的 rc.2 规则执行删除。当前会话非管理员，直接 `Remove-NetFirewallRule` 被 Windows 以“拒绝访问”正确阻止；随后通过管理员 PowerShell 脚本按规则对象删除成功：`removed_count=2`、`removing=...895e7386a7`、`removing=...f87bed62ad`、`remaining_custom_group=0`。未删除/修改任何历史自动规则或其他程序规则。
- **最终只读核对（01:57:29）**：raw rule value **921**（回到修复前）、该临时解压路径规则 **0**、本产品组规则 **0**、历史自动询问规则仍 **22**；hosts 无 `# hd2-bluecoin-case` 标记、capture state 不存在、CLI 私有 token 不存在、443/8080/18080/28080/38080/48080 无监听、`inspect_system_status()=ready`；游戏 PID 33980 仍运行并 Responding。
- **证据留存边界**：原始规则快照（before/during/after/after-gui/final-clean）、冻结 CLI/GUI 日志、运行器最终状态、恢复日志与 CUA 截图都在仓外私有目录；公开仓库只保留本节的聚合/计数、路径哈希后的规则显示名、构建指纹和 token sha8。
- **限制**：本机是真实 Windows Defender 防火墙（三配置启用、活动 Public），不是无防火墙或第三方防火墙环境；RDP/远程桌面会话中公网/私有配置文件可能被 Windows 特殊处理，本次为交互式控制台登录，不把它外推为所有远程会话的保证。若组织策略/杀毒软件覆盖规则，或用户手动删除/禁用规则，仍可能提示。规则按 exe 路径保留，因此迁移/重新解压会留下旧路径规则，可用文档中的管理员清理命令；源码模式刻意不为 `python.exe` 放行。GUI live 是控制器自动操作，不是人工鼠标点击；无 Python 干净 VM、代码签名与稳定正式版仍未做。v0.3.0-rc.2 已作为首个 GitHub 预发布版发布，资产见 §8.7。

### 8.7 GitHub Release v0.3.0-rc.2（首个预发布）

- 发布页：<https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.3.0-rc.2>（tag `v0.3.0-rc.2`，标记 `pre-release`，不是稳定正式版）。发布说明持久保存在仓库 `docs/releases/v0.3.0-rc.2.md`，含下载选择、命令与风险边界。
- Release assets（四件）：

| 资产 | 字节数 | SHA-256 | 说明 |
|---|---:|---|---|
| `hd2-bluecoin-case-0.3.0-rc.2-windows-x64-portable.zip` | 17,533,068 | `ac782b7240db95ccaa782dbdfd5b43d74eb9a7739857ab98806066a122491461` | 合并便携包；与 §8.3–8.5 live 验证的 ZIP 同一文件/同一哈希，未重打包 |
| `hd2-bluecoin-case-0.3.0-rc.2-windows-x64-cli.zip` | 15,214,659 | `3d60f981bf1e7bd677d49f282f4fc5a1cc56554fe970f384e0f745444db90239` | CLI-only；980 entries |
| `hd2-bluecoin-case-0.3.0-rc.2-windows-x64-gui.zip` | 15,400,393 | `0c452b6d6399c51307d7a8d490021d595b9a15708f8cf99fbb795f2e217d06b5` | GUI-only；980 entries |
| `SHA256SUMS.txt` | 三行 SHA-256 清单 | — | 覆盖以上三个 ZIP |

- **分包制作方式（发布打包，不改产品代码）**：从已验证的 `dist/HD2 BlueCoin Case`（`BUILD_INFO` commit `59748bf`、clean tree）读取 980 个文件；CLI-only 省略顶层 `HD2 BlueCoin Case.exe`，GUI-only 省略顶层 `hd2-bluecoin.exe`；各自保留对应 exe、同一 `_internal/`、许可/文档，并增加顶层 `EDITION.txt` 说明该版本只含哪个入口。两个 ZIP 均 980 entries、无 `.pem/.key/.pfx/.p12/.token` 或 session token 文件名；对应 exe 与 `_internal` 文件字节直接取自原构建，无重新编译/替换。合并 ZIP 保留原 SHA-256 `ac782b…1461`。
- **分包离线冒烟（从最终 ZIP 重新解压到临时目录）**：
  - CLI-only：`hd2-bluecoin.exe --version` 返回 `hd2-bluecoin 0.3.0-rc.2`；用合成 token/keyblock 执行 `redeem --json` 得到 `mode=dry-run`、3 个活动、`max_requests=3`，输出不含 synthetic token；`capture --out` 指向安装目录内被拒绝（exit 2、未写文件）。
  - GUI-only：真实启动窗口 exe 的 smoke 模式，退出 0、`ok=true`、`app_version=0.3.0-rc.2`、`phase=start`、`root_children=1`、`system_level=ready`；`--internal-privileged-helper arm --state-file <目录外>` 返回 1 且结果 `ok=false`、错误为 “outside the approved capture directory”。这些是离线检查，没有 UAC/真实网络；完整 live 由合并包的相同 exe 字节覆盖。
- **发布后 API 核对（2026-12-30 02:08 +08:00）**：`gh release view v0.3.0-rc.2 --json ...` 返回 `isDraft=false, isPrerelease=true, targetCommitish=237756e93ec1975d142f09817a6f53b86ba4cddc, publishedAt=2026-12-29T18:08:12Z`。四个资产均 `state=uploaded`，GitHub 报告的字节数与 `sha256:` digest 逐个与 §8.7 表及本地 `SHA256SUMS.txt` 一致（CLI `sha256:3d60f981…0239` / 15,214,659；GUI `sha256:0c452b6d…06b5` / 15,400,393；portable `sha256:ac782b72…1461` / 17,533,068；`SHA256SUMS.txt` 353 bytes / `sha256:ca47d5f5cd2b85cd4e26eb82b5485677264d36e579e9b55514833a07712455b7`）。
- **下载核对范围**：`SHA256SUMS.txt` 经 `gh release download v0.3.0-rc.2` 重新下载成功，本地 `sha256sum` 与 GitHub API digest 相同，内容就是上表三个 ZIP 的哈希。二进制 ZIP 的完整重新下载在本环境速度很慢（两次 `gh release download` 数分钟只取得数 MB）；为避免留下半截文件/后台进程，已停止自己启动的两次下载进程并删除私有 `download-check` 临时目录。因此三个 ZIP 的发布核对依据是 GitHub API 的已上传状态、字节数、服务端报告的 `sha256:` digest 与本地/清单三方相等，**没有完成**从 GitHub 重新下载完整二进制后的独立哈希复算。构建提交、tag（`237756e`）与最终文档 HEAD 的关系以 `git log`/GitHub Release 为准。

## 9. 0.4.0-alpha.1 单轮单选奖励 mixId（2026-12-30，纯离线；未真实发送 live）

### 9.1 需求、实现与提交范围

- 用户要求：发送机制改为单轮只选择一种 mixId 发送，可通过 CLI 参数或 GUI 选项选择。设计：每个所选奖励 mixId 固定映射一个活动，每轮只发该活动 **1 条**签名 POST；默认超级货币 `2254107389→2140130854`。显式 `--passes 1..20` / GUI 轮数 N 最多 N 条（不是3N）；默认1轮=1请求，轮间默认冷却25秒与失败即停保持。
- 映射：`2254107389→2140130854`（超级货币）、`1276729503→170839374`（奖章可用余额）、`2398121714→170839374`（奖章累计总数，同一活动别名；服务器总同时返回两项奖章计数）、`3608481516→1967761220`（申购点）。映射来自此前已观测的奖励目录/响应；本版没有真实网络请求验证映射。
- 实现提交 `e0624823195d880cc26942bc2898789115889d7f`（`feat!: send one selected reward mixId per pass`）：`client.py` 固定映射与严格校验、`redeem_passes(reward_mix_id=...)` 单活动解析/报告字段；CLI `--mix-id`（别名 `--reward-mix-id`）；GUI 只读单选项下拉框、默认/确认/发送/结果/诊断/重置；`gui_live_test.py` env-gated 维护者 `HD2_BLUECOIN_GUI_LIVE_MIX_ID`。低层 `redeem()`/`redeem_passes(activities=...)` 通用多活动能力保留供测试或高级调用，产品入口不传 `activities`。版本两处 `0.4.0-alpha.1`。
- 测试与文档/构建修正提交：`3b0fa4b47523e832659d13878f4fabf37b9c77c2`（便携说明、alpha 下载说明、smoke 初改）、`8e35be0750f11be52666d50a32d79a70b0ad31bf`（修正 build smoke 为真实 dry-run schema）。已发布 rc.2 的 tag/资产/历史 live 记录未改动。

### 9.2 离线测试与检查

- 全量 unittest：**Ran 133 tests ... OK**（原123，新增10）。新增 `RewardMixSelectionTests` 覆盖映射/非法、各 mixId 每轮仅映射唯一活动、单轮恰好1请求、多轮=轮数条且只等待轮间冷却、失败不试其他奖励、非法/冲突不调用 opener；CLI 覆盖默认单选、每个可选项、别名、非法 argparse exit2、计划与 kwargs；GUI Tk 流程覆盖四项默认/选择、奖章别名同一活动与同时返回两计数提示、非法选择不联网、确认 kwargs/脱敏报告、单请求摘要。旧通用多活动低层测试保持通过。
- `python -X utf8 -m compileall -q hd2bluecoin tests tools` 通过；`python -X utf8 tools/check_hygiene.py --repo .` 提交代码后为 `OK: 48 tracked files passed structural checks`（新增 release notes 后重新运行以最终提交为准）；`git diff --check` 通过。
- GitHub Actions（`checks`，headSha 与 conclusion）：`e062482…` → run `52764221102` success；`3b0fa4b…` → run `52764374447` success；`8e35be0…` → run `52764550317` success。最终文档提交补记在 §9.6。

### 9.3 干净树冻结构建

- 原工作区 `dist\HD2 BlueCoin Case\HD2 BlueCoin Case.exe` 的旧 rc.2 GUI PID 36888 仍运行并锁定旧 exe；没有终止或关闭用户窗口。先在主仓提交并推送，再用 `git worktree add --detach <仓外临时工作区>/hd2bluecoin-alpha-build-20261230 8e35be0` 从已提交的干净树构建；构建输出在该临时 worktree 的 `dist/`，不覆盖旧 dist。
- 构建命令 `python -X utf8 tools/build_portable.py`，最终退出 0：
  - `version: 0.4.0-alpha.1`；内置 unittest `Ran 133 tests in 8.066s / OK`；
  - PyInstaller onedir（CLI + windowed GUI）→ 复制 docs/LICENSE/第三方声明/BUILD_INFO → 冻结离线 smoke → ZIP → 解压后 smoke；
  - `frozen CLI --version: hd2-bluecoin 0.4.0-alpha.1`；`frozen GUI initialization ok (system_level=ready)`；`BUILD OK`；
  - `BUILD_INFO.txt`：`git_commit: 8e35be0750f11be52666d50a32d79a70b0ad31bf`、`source_tree_dirty: no`、`built_utc: 2026-12-30T13:59:10.678238+00:00`、Python 3.13.9 / PyInstaller 6.16.0 / win32 nt AMD64、`code_signing: unsigned`、`live_validated: no (offline smoke only for this frozen build)`。
- **构建脚本更新**：`tools/build_portable.py::_smoke_cli_redeem` 原先仍断言旧 `[2140130854,170839374,1967761220]`、`max_requests=3`；已改为断言 `mode=dry-run`、`reward_mix_id=2254107389`、`activities=[2140130854]`（唯一）、`max_requests=1`、`keyblock_bytes=512`，仍校验不泄漏 synthetic token/keyblock。第一次构建因旧断言失败；初改误加不存在于 dry-run 的 `activity_total`，实际冻结 dry-run JSON 只有 `mode/host/path/method/token_masked/key_id/ua/keyblock_bytes/reward_mix_id/activities/passes_requested/pass_interval_seconds/max_requests`，故 `8e35be0` 去掉该断言，随后完整构建通过。
- **既有离线测试时序观察**：最终成功构建前，有一次 unittest 运行在 `RelayDrainTests.test_stop_grace_keeps_accepted_tunnel_until_peer_closes` 的 `probe.connect_ex(('127.0.0.1', proxy_port)) != 0` 断言失败（返回0）。该测试是 rc.2 已有的排空测试，本功能提交未改 `proxy.py`/该测试。单独重跑该测试及整个 `RelayDrainTests` 通过；额外10次独立单测进程中2次失败、8次通过。仓外探针显示 accept 线程退出且 Python `listener` fd 已为 -1 后，Windows loopback 上仍可能在极短时间/初始若干次连接中返回成功，随后变为拒绝；这是现有测试对关闭监听瞬时行为的严格时序断言。随后整个构建的133项全测通过；发布 notes/CHANGELOG 同样记录此非本功能失败，不掩盖。后续若要消除 CI 偶发，应另行审查/加固该 Windows 测试，不与本功能混改。

### 9.4 Alpha 发布资产与离线核对

| 资产 | 字节数 | entries | SHA-256 |
|---|---:|---:|---|
| `hd2-bluecoin-case-0.4.0-alpha.1-windows-x64-portable.zip` | 17,549,186 | 980 | `b44ed7d1b80a9a885fe5ff5879a1bb4c48b6ce16935316bef424eb7f48893e10` |
| `hd2-bluecoin-case-0.4.0-alpha.1-windows-x64-cli.zip` | 15,227,543 | 980 | `23d49ec49c151c396aaae71976ab61722c3859ab4f806c31c8876d2d00da8c85` |
| `hd2-bluecoin-case-0.4.0-alpha.1-windows-x64-gui.zip` | 15,415,148 | 980 | `767d9d65e1b0e23371cfd30ed49adcb066cc1c8f12a1ebad45d6cfb7398c0f06` |
| `SHA256SUMS.txt` | 359 | — | `f7b103e53997168043dbcab8d3591199e0770c920712b000ffdeba2a7cba2530` |

- 暂存于仓外发布暂存目录（三个ZIP + LF 的 SHA256SUMS.txt + asset-info.json + 私有派生脚本）；`sha256sum -c SHA256SUMS.txt` 三包均 OK。合并包与 CLI/GUI 分包在暂存目录中的哈希与上表一致。
- **合并包冻结离线 smoke**（构建脚本）：合成 token/keyblock 的 CLI dry-run、非法输入 exit2、受保护 `--out` exit2 且无文件、CLI与GUI frozen helper 对目录外 state 均 `ok=false` 并报告 outside approved capture directory、GUI 初始化 smoke `ok=true/app_version=0.4.0-alpha.1/phase=start/root_children>=1/system_level=ready`、从最终 ZIP 解压后版本与 dry-run 通过。没有真实抓包/token/UAC/奖励网络请求。
- **分包生成**：私有脚本从合并包同源已验证便携目录取980个文件，CLI-only 仅省去顶层 `HD2 BlueCoin Case.exe`，GUI-only 仅省去顶层 `hd2-bluecoin.exe`，保持对应exe、同一 `_internal/`、许可/文档，加入顶层 `EDITION.txt`。ZIP 内无重复名、全在版本根目录下、无 `.pem/.key/.pfx/.p12/.token`/session_token 文件名。未重新编译/替换二进制。
- **CLI-only 解压冒烟**：`hd2-bluecoin.exe --version` → 0.4.0-alpha.1；合成 dry-run JSON `mode=dry-run`、`reward_mix_id=2254107389`、`activities=[2140130854]`、`max_requests=1`、无 synthetic token 泄漏；`capture --out <bundle>/forbidden.txt` exit2 且无文件。
- **GUI-only 解压冒烟**：真实启动 smoke：`ok=true, app_version=0.4.0-alpha.1, phase=start, root_children=1, system_level=ready`；helper arm 对目录外 state 返回1且 `ok=false`/outside approved capture directory。
- **alpha 限制**：未对新单奖励发送机制做真实 live（无真实网络、真实奖励、真实 GUI 手工点击或冻结 live）。历史 rc.2 的三活动 live 结果见 §8，仅是旧构建/旧机制；本版继承的抓包/防火墙逻辑未重新 live 验证。

### 9.5 发布说明与文档

- 新增 `docs/releases/v0.4.0-alpha.1.md`：下载选择、三包 SHA-256、四 mixId 映射/默认/别名、CLI/GUI 用法、构建与离线验证、未 live 的边界。README 首屏/快速开始/命令与限制改为当前 alpha，并保留 rc.2 历史标签；SECURITY 同样区分当前 alpha 与历史 rc.2；CHANGELOG 新增顶部 alpha 条目；PORTABLE_README 更新当前 GUI/CLI 用法并在构建 commit 前提交（因此合并包与分包内已包含更新后的单奖励快速说明）。
- 注意：构建提交 `8e35be0` 内打包的 README/CHANGELOG 是构建当时的版本，尚不含构建后补记的实际 SHA-256/发布核对；最终 main 文档（本文件、release notes、README 哈希）为准，二进制本身来自 `8e35be0` 干净树。
- 发布与 API 核对结果见 §9.6；最终 main 文档（本文件、release notes、README 哈希）为权威，合并包/分包内构建时 README 与 CHANGELOG 是 `8e35be0` 当时版本，不含发布后补记的 SHA-256。

### 9.6 GitHub Release v0.4.0-alpha.1（功能候选 pre-release）

- **发布命令与结果**：`gh release create v0.4.0-alpha.1` 上传暂存目录的三个 ZIP 与 LF `SHA256SUMS.txt`，`--prerelease --notes-file docs/releases/v0.4.0-alpha.1.md --target aa570cf5dc70a2de61ee52e44acb62b3afb19ad1` 退出0并返回 <https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.4.0-alpha.1>。
- **GitHub API 核对**（发布后 `gh release view v0.4.0-alpha.1 --json tagName,name,isDraft,isPrerelease,publishedAt,url,targetCommitish,assets`）：`tagName=v0.4.0-alpha.1`、`name=v0.4.0-alpha.1 — 单轮单选奖励 mixId（功能候选）`、`isDraft=false`、`isPrerelease=true`、`publishedAt=2026-12-30T14:02:00Z`、`targetCommitish=aa570cf5dc70a2de61ee52e44acb62b3afb19ad1`、页面 URL 同上。`git ls-remote origin` 中 `refs/tags/v0.4.0-alpha.1` 指向 `aa570cf…ad1`，main 同为该提交；旧 `refs/tags/v0.3.0-rc.2` 仍指向 `237756e…`，未被移动/覆盖。
- **Release assets（四件，均 `state=uploaded`）**：

| 资产 | API size (bytes) | API digest (`sha256:`) | 与上表§9.4/本地清单/暂存文件 |
|---|---:|---|---|
| `hd2-bluecoin-case-0.4.0-alpha.1-windows-x64-cli.zip` | 15,227,543 | `23d49ec49c151c396aaae71976ab61722c3859ab4f806c31c8876d2d00da8c85` | 一致 |
| `hd2-bluecoin-case-0.4.0-alpha.1-windows-x64-gui.zip` | 15,415,148 | `767d9d65e1b0e23371cfd30ed49adcb066cc1c8f12a1ebad45d6cfb7398c0f06` | 一致 |
| `hd2-bluecoin-case-0.4.0-alpha.1-windows-x64-portable.zip` | 17,549,186 | `b44ed7d1b80a9a885fe5ff5879a1bb4c48b6ce16935316bef424eb7f48893e10` | 一致 |
| `SHA256SUMS.txt` | 359 | `f7b103e53997168043dbcab8d3591199e0770c920712b000ffdeba2a7cba2530` | 一致；LF 换行、包含三包哈希 |

- **核对范围**：核对依据是 GitHub API 返回的服务端 digest、字节数、上传状态，与本地暂存 `sha256sum -c`/asset-info 及发布说明一致；本机没有重新下载三个大 ZIP 再复算（API 已确认上传完整）。发布正文由仓库版本化说明文件上传，完整校验值/alpha 未 live 边界随发布可见。
- **CI 与最终状态**：发布目标文档提交 `aa570cf…ad1` 的 GitHub Actions `checks` run `52765406301` 为 success（其后可能还有仅追加本节 API 核对记录的提交，以 main 最新 Actions 为准）。Alpha 仍是“已发布预发布版的离线验证候选”，不是已 live 验证的单奖励正式版；旧 `v0.3.0-rc.2` 及其历史实测保留不变。

## 10. 0.4.0-alpha.2 抓到 token 后可关闭游戏提示（2026-12-30，离线实现与打包）

### 10.1 需求与实现

- 用户要求：在抓到 token、可以关闭游戏时显示提示“token已获取，现在可以关闭游戏，但是重新登录需要重新获取token”。需求出现在 GUI 恢复阶段过长的讨论之后；用户同时明确要求暂不实现“短间隔连发后长等待”，只回答是否合理，因此本节不含该模式的代码。
- `hd2bluecoin/gui.py`：新增模块常量 `TOKEN_CAPTURED_CLOSE_HINT`，文本与需求逐字一致；`BlueCoinApp` 初始化 `token_close_hint_visible=False`；状态卡 `status_detail` 下新增独立加粗绿色 `tk.Label` `token_close_hint`（默认未 pack，`wraplength=840`）。`_set_token_close_hint(visible)` 只在显示时 pack、隐藏时清空文本并 pack_forget；不更改 `status_title/status_detail` 布局与其它状态。
- 触发：`_on_capture_event` 收到 `event.phase == "captured"` 时立即 `_set_token_close_hint(True)`，此时 token 已由抓取线程从请求头读入，尚未完成排空/交回 GUI。紧接着 `event.phase == "cleanup"` 只调用 `_set_status("正在恢复系统…", ...)`，独立标签继续保持显示。预演中/发送中/结果页的 `_render_status` 不隐藏它；`_clear_secrets()`（“完成”、不发送并重置、清理成功、关窗销毁等）与 `_handle_capture_error()` 隐藏。
- 用户流程：提示说明 token 已取得且可关闭游戏；关闭游戏不吊销 token，但新建登录会话会使旧 token 失效，重新登录后须重新抓取。若继续留在游戏里，180秒排空默认和 UI 流程不变。未修改 capture/proxy/client 的生命周期、发送/冷却/429策略或诊断字段；提示文本没有 token 实际值。
- 依据与范围：研究仓早期交付文档 `THIRDPARTY-HD2BLUECOIN-RE-2026-12-05.md` §12.4.3–12.4.8（2026-12-13 自有测试号）：强杀/WM_CLOSE/游戏内菜单 Quit 后旧 token 仍可只读使用；新会话建立后旧 token401；同机换账号也顶掉旧 token（IP/设备因素未拆分）；TTL上界未测，服务器策略可能变化。因此提示是告知，不表示关闭游戏会吊销 token。

### 10.2 测试与 CI

- `tests/test_gui_flow.py`：新增 `test_token_close_hint_appears_at_capture_and_survives_recovery_phase`（初始隐藏；captured即pack且文本精确；cleanup后仍可见且状态标题为正在恢复系统）、`test_token_close_hint_hidden_if_capture_fails_after_token_event`（出现后抓取失败且未交付token则隐藏）。扩展现有 happy-path（捕获→预演可见、发送→结果仍可见、重置隐藏）。`tests.test_gui_flow` 13项通过；完整套件 **Ran 135 tests ... OK**（alpha.1为133，新增2）。
- `python -X utf8 -m compileall -q hd2bluecoin tests tools` 通过；`check_hygiene.py --repo .` 最终 tracked 计数随docs提交核对；`git diff --check` 通过。
- **既有偶发测试**：修改后首次本地全测在 `RelayDrainTests.test_stop_grace_keeps_accepted_tunnel_until_peer_closes` 的 Windows `connect_ex != 0` 断言失败一次（135测试中1失败）；未改该测试/代理，重跑完整135项 OK。这与§9.3已记录的旧现象一致，并非新增提示逻辑引入；clean-tree 构建内置的全测再次135项 OK。
- GitHub Actions：功能/构建提交 `a6ebbc511cbd846768d783ac270952c36da73f6a` 的 `checks` run `52772361870` conclusion success。最终文档提交见§10.6。

### 10.3 干净树 alpha.2 构建

- 在主仓提交并推送后，以 `git worktree add --detach <仓外临时工作区>/hd2bluecoin-alpha2-build-20261230 a6ebbc5...` 创建干净 worktree；执行 `python -X utf8 tools/build_portable.py` 退出0。主工作区旧 dist 不由本轮覆盖。
- 构建输出：version0.4.0-alpha.2；内置unittest `Ran 135 tests in 7.843s / OK`；PyInstaller onedir CLI+GUI；冻结CLI `--version: hd2-bluecoin 0.4.0-alpha.2`；`frozen GUI initialization ok (system_level=ready)`；`BUILD OK`；980 entries。
- `BUILD_INFO.txt`: `git_commit: a6ebbc511cbd846768d783ac270952c36da73f6a`, `source_tree_dirty: no`, `built_utc: 2026-12-30T14:41:45.604000+00:00`, Python3.13.9 / PyInstaller6.16.0 / win32 nt AMD64, `code_signing: unsigned`, `live_validated: no (offline smoke only for this frozen build)`。

### 10.4 发布资产与离线冒烟

| 资产 | 字节数 | entries | SHA-256 |
|---|---:|---:|---|
| `hd2-bluecoin-case-0.4.0-alpha.2-windows-x64-portable.zip` | 17,553,753 | 980 | `2786360cac3033aba72effc3e15ab40493b2e87868b115395660ae2a0bb13961` |
| `hd2-bluecoin-case-0.4.0-alpha.2-windows-x64-cli.zip` | 15,231,486 | 980 | `1ec0bb0018107c41a48f64eb8444e01f1b35d2cf6782478d77edc64d86ea8066` |
| `hd2-bluecoin-case-0.4.0-alpha.2-windows-x64-gui.zip` | 15,419,716 | 980 | `074142c5b8eafb6c6321bdf81a66ced0f3a121c3385a941e5bb18180ab5571b7` |
| `SHA256SUMS.txt` | 359 | — | `bcb68d999ef6f3c4daaa68e11a60fdb54af3773a9c7ab4b794fae1a52a5e32cb` |

- 仓外暂存目录由上一版私有派生脚本适配版本/目录/哈希后生成CLI-only与GUI-only：从同一已验证便携目录取980文件，仅省去另一顶层exe、保留对应exe及共享 `_internal/`/许可/文档、增加 `EDITION.txt`；没有重新编译/替换二进制。合并ZIP保持原哈希。ZIP无重复名、均在版本根目录下、无 `.pem/.key/.pfx/.p12/.token`/session_token 文件名。
- 暂存目录 `sha256sum -c SHA256SUMS.txt` 三包 OK；manifest为LF，SHA-256及字节数见上表。
- **合并包冻结离线 smoke**（构建脚本）：合成 token/keyblock 的 CLI dry-run（`reward_mix_id=2254107389`, `activities=[2140130854]`, `max_requests=1`, `keyblock_bytes=512`，无 sensitive泄漏）、非法输入 exit2、受保护 `--out` exit2且无文件、CLI/GUI frozen helper对目录外state均拒绝、GUI Tk初始化smoke `app_version=0.4.0-alpha.2/phase=start/root_children>=1/system_level=ready`、最终ZIP解压后版本及dry-run通过。
- **CLI-only** 从最终ZIP解压：`--version` 0.4.0-alpha.2；合成 dry-run `mode=dry-run/reward_mix_id=2254107389/activities=[2140130854]/max_requests=1` 无 synthetic token 泄漏；bundle内 `--out` exit2拒绝。
- **GUI-only** 从最终ZIP解压：真实Tk初始化 `ok=true, app_version=0.4.0-alpha.2, phase=start, root_children=1, system_level=ready`；helper arm目录外state返回1且ok=false/outside approved capture directory。
- **范围限制**：冻结GUI初始化冒烟仅启动到start，不执行真实抓取、不说提示出现；新增提示仅由离线Tk事件/流程测试覆盖，尚未在冻结alpha.2上用真实抓包或人工鼠标确认。alpha单奖励发送也未做真实奖励live；全部为离线检查。

### 10.5 文档

- 新增 `docs/releases/v0.4.0-alpha.2.md`（特性、依据、用法、下载选择、校验值、验证范围、无429新模式的边界）。README首屏/当前版本/下载/哈希/GUI流程/限制/发布说明入口更新为alpha.2；SECURITY当前预发布段更新并新增“token不能靠关闭游戏吊销”安全边界；CHANGELOG顶部新增alpha.2；PORTABLE_README更新GUI抓到后提示/可退出与历史版本说明；HANDOFF顶部加入alpha.2交接。alpha.1/rc.2历史文档及其资产保持不变。
- 构建提交 `a6ebbc5` 内 README/CHANGELOG/PORTABLE_README 已说明alpha.2提示；构建时README校验值尚写明以Release摘要为准，最终文档提交补入实际SHA-256与发布核对。以最终main文档为准，二进制来自a6ebbc5干净树。

### 10.6 GitHub Release v0.4.0-alpha.2

- **发布**：`gh release create v0.4.0-alpha.2` 上传三个 ZIP 与 LF `SHA256SUMS.txt`，`--prerelease --notes-file docs/releases/v0.4.0-alpha.2.md --target 49069306e39aefbd9c5879d42108d7071c0e6890` 退出0并返回 <https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.4.0-alpha.2>。
- **GitHub API 核对**（发布后 `gh release view v0.4.0-alpha.2 --json ...`）：`tagName=v0.4.0-alpha.2`、`name=v0.4.0-alpha.2 — 抓到 token 后可关闭游戏提示（功能候选）`、`isDraft=false`、`isPrerelease=true`、`publishedAt=2026-12-30T14:48:10Z`、`targetCommitish=49069306e39aefbd9c5879d42108d7071c0e6890`、URL同上。`git ls-remote origin`：`refs/tags/v0.4.0-alpha.2` 与 main 均为 `4906930…890`；旧 `v0.4.0-alpha.1` 仍为 `aa570cf…ad1`，`v0.3.0-rc.2` 仍为 `237756e…`，未被移动/覆盖。
- **Release assets（四件，均 `state=uploaded`）**：

| 资产 | API size (bytes) | API digest (`sha256:`) | 与§10.4/本地清单/暂存 |
|---|---:|---|---|
| `hd2-bluecoin-case-0.4.0-alpha.2-windows-x64-cli.zip` | 15,231,486 | `1ec0bb0018107c41a48f64eb8444e01f1b35d2cf6782478d77edc64d86ea8066` | 一致 |
| `hd2-bluecoin-case-0.4.0-alpha.2-windows-x64-gui.zip` | 15,419,716 | `074142c5b8eafb6c6321bdf81a66ced0f3a121c3385a941e5bb18180ab5571b7` | 一致 |
| `hd2-bluecoin-case-0.4.0-alpha.2-windows-x64-portable.zip` | 17,553,753 | `2786360cac3033aba72effc3e15ab40493b2e87868b115395660ae2a0bb13961` | 一致 |
| `SHA256SUMS.txt` | 359 | `bcb68d999ef6f3c4daaa68e11a60fdb54af3773a9c7ab4b794fae1a52a5e32cb` | 一致；LF、三包哈希 |

- **核对范围**：依据 GitHub API 服务端 digest/字节数/uploaded状态，与本地暂存 `sha256sum -c`/asset-info及发布说明三方一致；本机未重新下载三个大ZIP复算。
- **CI 与最终状态**：功能/构建提交 `a6ebbc5` 的 CI run `52772361870` success；发布说明/哈希/证据提交 `4906930…890`（tag target）CI run `52772776057` success。其后仅追加本节 API 核对记录的文档提交以 main 最新 Actions 为准。Alpha.2 仍是离线验证候选：新提示未做真实抓包实机确认，alpha 单奖励发送未做真实奖励 live。

## 11. 0.4.0-alpha.2 后追加：429 冷却后容量与反复批次实测（2026-12-30，自有测试号）

### 11.1 问题与方法

- 要回答的两个此前未测问题：① 到达 HTTP 429 并等待冷却后，同一条 token 能连续成功多少条？② 短间隔发一小批、长等待、再来多批是否可行？不涉及代码改动，未新增自动重试/连发模式；使用仓外私有聚合探针直接调用当前 `client.send_activity()`，每条重新生成随机字段并签名。
- 测试账号：作者自有测试号；新抓取一条 session token（sha8 `74f96a71`、长度36，仅保存在仓外私有文件，实验后已删除）。用源码 CLI `capture --launch-game --timeout 180` 通过 UAC 抓取，日志 `relay drain: drained=False waited=181.778s graceful_closed=2 force_closed=0`，清理 hosts/CA 成功。抓取后正常关闭游戏进程；**下面全部成功请求均在游戏已关闭后进行，未重新登录**，同一 token 持续使用到最后。
- 固定单活动 `2140130854`（超级货币，响应均为 `mixId 2254107389 × 10`）；全部**顺序、无并发、每条独立正常签名**。同一 burst 内不设置 sleep（请求本身耗时有波动）；跨 burst 的冷却按实际结束/开始时间另行记录。探针只保存状态、HashStatus、accepted/rewarded、mixId/amount、耗时、时间戳，不保存 token/Authorization/X-Signature/请求正文；核对两份私有 JSON 均不含 token、`x_signature`、`Authorization`。
- 时间均为 2026-12-30 UTC（本地 HKT=UTC+8）；工具与私有原始 JSON 在仓外私有目录，仓内只记录聚合。

### 11.2 初始耗尽 → 等75秒 → 再耗尽（恢复容量）

| 阶段（UTC） | 顺序请求结果 | 墙钟耗时 | 奖励/响应 |
|---|---|---:|---|
| 基线 burst：15:01:17.218 → 15:01:40.056 | 前 **9条全部 HTTP 200 / SignatureValid / rewarded**；第10条第1次 **HTTP 429** | 22.838 s（逐条响应 0.846–6.370 s） | 9条各 `2254107389 ×10`；429 `response_bytes=0`、无 `Retry-After`、仍 `SignatureValid`、`accepted=false/rewarded=false` |
| 从基线429结束起真实等待 **75.000 s**（15:01:40.056 → 15:02:55.057） | — | 75.000 s | — |
| 恢复 burst：15:02:55.057 → 15:03:13.402 | 前 **9条再次全部 HTTP 200 / SignatureValid / rewarded**；第10条再次 **HTTP 429** | 18.345 s | 9条各 `2254107389 ×10`；429同样空body、无Retry-After、SignatureValid |

- **结论1**：在75秒冷却后，连续成功容量恢复到与初始相同的 **9条**；第10条仍429。不是“只恢复一条”：上一轮只测了恢复后单条200，这次证明整批9条可再次成功。
- 两个429后未自动重试；第二段是单独探针进程按预定等待后主动发起的新一轮。

### 11.3 反复多批：每次只发9条，批间等75秒，连做3批

为了不靠撞429探测，主动模式只发观察到的上限9条就停。锚点为上一阶段恢复 burst 的429结束时刻 15:03:13.402 UTC；先等75秒后开始第1批，之后每批结束到下一批开始等待75秒。

| 批次 | 开始 → 最后一条结束（UTC） | 自上一批结束/锚点的真实间隔 | 墙钟耗时 | 结果 |
|---|---|---:|---:|---|
| 1 | 15:04:28.402 → 15:04:41.494 | 75.000 s（距恢复burst的429结束） | 13.092 s | **9/9 HTTP 200 / SignatureValid / rewarded**，无429 |
| 2 | 15:05:56.494 → 15:06:15.619 | 75.001 s（距第1批最后成功结束） | 19.125 s | **9/9 HTTP 200 / SignatureValid / rewarded**，无429 |
| 3 | 15:07:30.619 → 15:07:47.823 | 75.001 s（距第2批最后成功结束） | 17.204 s | **9/9 HTTP 200 / SignatureValid / rewarded**，无429 |

- 三批合计 **27条请求，27条成功、27条 rewarded，0条429**，每条奖励均为 `2254107389 ×10`。
- **结论2**：在本次测试条件下，**反复多批可行**：连续3个主动批次每批9条全部成功；并且此前故意触发两次429后，等75秒仍恢复到完整9条。若把恢复后的边界burst也计入，本次共 **4轮×9=36条跨冷却成功**；连同初始基线，总共45条 rewarded、仅2条429，且两个429均只出现在专门探测边界的第10条。

### 11.4 总计、边界与解读

- 总计：45条 rewarded ×10 = 450 个超级货币数量（仅服务器响应中返回的数额，不宣称实际余额持久化/最终入账）；活动固定2140130854。初始9 + 恢复9 + 主动3批27。Token 全程同一会话；实验从15:01:17至15:07:47（约6分30秒）内有效，且游戏在开始前已关闭，与早期“关闭游戏不吊销 token”结论一致（本轮是真实发送，不只是只读GET）。
- 这段观测更支持“每轮恢复约9条成功额度”的**计数型短时限流**：各burst耗时13–23秒不等仍均在第10条失败；但单次样本不能确定窗口/算法。未测更短冷却能否恢复9、多于75秒是否能超过9（初始新鲜token也是9就429）、不同活动/账号/IP/并发/长期重复或跨日行为。
- **产品含义**：现在有直接实测支持“短间隔最多9条成功 → 冷却75秒 → 再9条”在小规模多批可行。但9是看到失败的边界，不是有安全余量的配额；主动模式若将来实现，建议低于9（例如8条/批）或更长冷却/安全余量，并把等待做成可取消、显式选择的状态机，仍保留429保护而非无限自动续发。此次仅为实验，没有修改产品默认的“429即停”、没有新增自动等待/续发模式，也没有改动已发布的 alpha.2 资产。
- **清理**：私有 session token 文件实验后已 unlink；`inspect_system_status()` 为 ready（hosts 正常、无临时 CA），游戏/私有探针进程均已退出。仓外仅保留不含秘密的聚合 JSON 与探针脚本。

## 12. 0.4.0-alpha.2 后追加：429 最短恢复时间与滑动恢复特征实测（2026-12-30，自有测试号）

### 12.1 问题、环境与方法

- 在§11已知“等75秒恢复完整9条容量”的基础上，进一步找更短恢复边界：社区有59秒不再429的说法，此前旧证据仅在69–75秒测过单请求。此次同时区分两个指标：**最早可以再次成功**与**恢复完整9条连续成功容量**。
- 自有测试号重新抓取新 token（sha8 `53d141ba`、长度36，仅仓外私有文件，实验后已删除）。源码CLI抓取日志显示已捕获token；随后正常关闭游戏，`relay drain: drained=True waited=8.994s graceful_closed=0 force_closed=0`，表明“抓到后关游戏让排空提前结束”实际有效。抓取与全部发送期间未重新登录；系统清理完成状态 ready。
- 仓外私有聚合探针直接调用当前 `client.send_activity()`；固定单活动 `2140130854`（响应均 `2254107389 ×10`），顺序、无并发、每条新随机字段/签名。等待时间用 `time.time()` 取429响应结束到下一请求开始；脚本只保存安全聚合字段/时间，核对两份私有JSON均不含token、`X-Signature`、`Authorization`。
- 两阶段：① 自适应边界搜索：每次从上一429结束计时，等候选T后立即顺序发送，直到429/cap；T=59起步，随后根据首次请求成功/失败二分。② 独立确认：从上一次429等75秒，重置出完整9条成功→429，再分别等待37.8与58.0秒测恢复。第①阶段是状态连续的自适应游走，前一个burst大小/时间会进入限流窗口，**不能把每个T的计数都当作独立固定的恢复曲线**；第②阶段专门去除这个混淆。

### 12.2 阶段①：自适应搜索原始观测

起点2026-12-30 15:13:56.364Z。初始重置连续9条200/rewarded，第10条429，429结束15:14:18.762Z。以下均UTC，429的 `HashStatus` 都是 `SignatureValid`、空body、无Retry-After，状态429不计accepted/rewarded。

| 从上一429结束的请求等待T(s) | 实际间隔(s) | 恢复burst结果（顺序） | 备注 |
|---:|---:|---|---|
| 59.000 | 59.000427 | **9条200/rewarded，第10条429** | 初始完整9条burst之后；与社区59秒说法一致，甚至恢复完整容量 |
| 29.500 | 29.500439 | **第1条即429，0成功** | 距上批成功仍很近，额度未释放 |
| 44.250 | 44.250410 | 9条200/rewarded，第10条429 | ⚠ 前一Trial(29.5)全429无新成功；距更早成功已>100s。此9条不能单独归于T=44.25 |
| 36.875 | 36.875335 | **第1条即429，0成功** | 前一成功burst9条结束于约37.8–51.3s前（按完成计），仍无额度 |
| 40.5625 | 40.562901 | 9条200/rewarded，第10条429 | ⚠ 前一Trial(36.875)无新成功，距上一实际成功burst已>80s；不能单独归于T=40.56 |
| **38.71875** | **38.719392** | **2条200/rewarded，第3条429** | 前一Trial为完整9条成功burst；只释放了最早2个名额 |
| **37.796875** | **37.797326** | **7条200/rewarded，第8条429** | 前一批只有2条成功；这2条仍在窗口内，所以只能再成功7条（2+7=9） |

阶段①合计：53条请求，45条200/rewarded，8条429，全部53条均 `SignatureValid`。其中44.25/40.56两行是连续游走受之前失败等待影响的示例，不能用来宣称对应T能恢复9条。

### 12.3 阶段②：完整9条burst后的独立确认（15:21:40.928Z–15:25:29.848Z）

| 独立试验 | 重置标准burst | 从重置429结束等待 | 恢复burst结果 |
|---|---|---|---|
| A | 距上次429实等 **75.000156 s**，新burst **9条200/rewarded→第10条429**（15:21:50.822–15:22:07.304，墙钟16.482s） | **37.800296 s**（下一条开始15:22:45.127） | **第1条即429，0成功** |
| B | 从试验A的429结束实等 **75.000463 s**，再次 **9条200/rewarded→第10条429**（15:24:00.989–15:24:19.381，墙钟18.391s） | **58.000583 s**（下一条开始15:25:17.406） | **9条全部200/rewarded，第10条429**（墙钟12.441s） |

- 控制试验合计31条请求：27条200/rewarded、4条429。每阶段重置都在75秒后恢复完整9条，确认每次试验起点相同；全部响应仍`SignatureValid`。
- **最短首次再成功**：完整9条burst之后，37.8秒仍首条429；在自适应阶段另一个完整9条burst之后，38.71875秒首条成功（且共2条成功）。因此本轮观测把首次成功边界夹在 **(37.8s, 38.72s]**，约 **38–39秒**；比“59秒”早很多，但此时只恢复了部分额度（该次只有2条），不能直接当整批恢复冷却。
- **完整9条容量**：独立确认 **58.0秒已足够恢复9/9**，第10条仍429；阶段①59.0秒也9/9。说明社区“等59秒就不再429”在“恢复完整一批9条”的含义上与我们的观测一致，且本次58秒已成功；最短完整恢复阈值本轮没有在38.72–58s之间逐秒细分，不能宣称精确最小值。
- **累计**：阶段①45成功+阶段②27成功=**72条 rewarded（每响应×10），12条429**，共84请求，全部`SignatureValid`；所有失败仅429，无网络/签名/空奖励失败。本轮仍是实验，不宣称货币余额最终持久化。

### 12.4 解读、实用建议与边界

- 数据最符合**约一分钟的滑动窗口、窗口内最多9条成功**（或等价的逐步释放限流），而不是“等待某个固定秒数后整块额度同时重置”：完整9条后等38.72秒只释放最早2个名额；只有2条成功的burst后等37.80秒仍可再成功7条（2+7=9）；等58秒则完整9条。服务端内部精确算法/计时点不可见，不能宣称已证明具体实现。
- **为何首次成功时间不是固定值**：它取决于此前成功请求的时间分布。若上批最早成功在429前较久，约38秒即可能有首批额度过期；若burst很快结束，最早成功较新，则要更久才有首个名额。完整容量需大多数/最新成功过期，因此更接近58–60秒。社区59秒与我们的完整恢复结果相符，但不是最早可再次成功的下界。
- **若将来做“连发后长等待”模式**：追求整批安全恢复应以约58–60秒为实测参考并留余量，不能使用38秒这个“仅部分额度”边界。基于此前观察，9是失败边界仍非安全配额；推荐保守批量≤8、冷却≥60秒并允许取消。若只是一次单请求，较早可能成功，但随后仍可能429，不适合做全批恢复承诺。
- **边界**：一个测试号/新token/单活动2140130854/单机单网络/无并发；请求耗时有0.8–8.5s波动，时间是客户端观察，边界会受上批请求时间分布影响；每个候选尤其58秒只有一次独立确认，精确到秒级/约1秒区间都不能当作跨日/跨活动/长期保证。未改产品代码、默认冷却、429即停或已发布资产。
- **清理**：私有token文件已删除、游戏/探针进程退出、`inspect_system_status()=ready`，仓外仅留脱敏聚合JSON与私有脚本。

## 13. 0.5.0-alpha.1：429有界重试、burst模式与DPAPI token保险库（2026-12-30，离线实现与验证）

### 13.1 范围与安全声明

- 本版实现三项用户明确要求的产品能力：HTTP429有界等待重试、短间隔连发后长等待模式、本地加密保存token并探活复用。设计依据为§11/§12的单账号实测；**本版没有新增真实账号请求**。§11/§12的live数据来自alpha.2之后的仓外探针，不能算作0.5.0-alpha.1产品路径的live验证。
- 未读取、迁移或复用任何真实账号token。DPAPI测试全部使用临时目录、合成UUID和合成keyblock，并在测试结束删除；未调用线上探活接口。探活测试为mock opener，校验请求但不发网络包。
- 本轮未改抓包、180秒排空、防火墙、签名算法或实际奖励映射；未创建/运行游戏进程或私有探针，系统清理状态不变。

### 13.2 离线自动化验证（本机源码树）

- 环境：Windows x64当前用户，Python源码环境；工作目录为仓库根。执行 `python -X utf8 -m unittest discover -s tests -q`：**Ran 182 tests，OK**（alpha.2为135，新增47）。执行 `python -X utf8 -m compileall -q hd2bluecoin tests` 与 `git diff --check` 通过。
- 新增 `tests/test_token_store.py`（7项，Windows DPAPI真实往返）：`save_token→load_token` 同一合成UUID成功；磁盘文件不含明文、base64原文或hex原文，仅版本/保护类型/时间/sha8/密文blob；覆盖与删除；环境变量 `HD2_BLUECOIN_VAULT_FILE` 决定默认路径；非法UUID不写文件；非JSON、截断、错误版本/保护字段、非base64、篡改密文失败关闭；篡改摘要被完整性校验拒绝且错误不含token；元数据类型异常不导致界面崩溃。
- `tests/test_client.py`（39项）：429后等待65秒并重试同一待完成轮；重试body随机字段变化、签名不同且逐条可验证；预算2次时3次429后停止不再等；预算0立即停止；预算跨轮共享；429耗尽`stopped_reason=rate_limited/rate_limit_exhausted=True`；burst 5轮/批2仅在完成第2、4轮后各等65秒、最后一批不等；burst少于批大小零冷却；取消等待时发出`waited=False`冷却事件且不继续；间隔取消；预先取消不发请求；422/空奖励/网络错从不重试；进度事件完整顺序与回调异常不影响发送；稳态传`batch_size=None`合法。探活新增：签名GET固定host/path、空body、Authorization/ct/X-Signature/Key_ID正确、响应正文丢弃；200→valid，401/403→invalid，429/404/500/204/URLError→unknown；429头Retry-After记录；输入非法不调用opener；结果不含token。
- `tests/test_cli.py`（27项）：新增模式/批量/冷却/重试参数范围在dry-run与确认前校验，失败退出2无opener；dry-run JSON/human新字段与上限；确认kwargs、429和满批进度打印；`--saved-token`顺序为load→probe→redeem，invalid退出1/unknown退出2均不调用redeem、不输出原token；dry-run只探活不发奖励并标注；读取/策略错误不探活；`token save/status/probe/delete`与退出码、JSON、错误；临时路径真实DPAPI CLI保存→状态→加载→mock探活→删除；capture默认不保存、`--save-token`额外保存且失败时报告退出1（明文文件已写的状态如实保留）。
- `tests/test_gui_model.py`（24项）：模式解析/范围/稳态忽略burst字段；成功中429恢复说明、耗尽说明、后续其他失败时仍统计此前等待、取消说明；不再声称未重试；诊断保留新字段与attempt并去除签名/请求字段。
- `tests/test_gui_flow.py`（23项，真实Tk）：模式下拉/批量/冷却确认与发送kwargs；非法burst设置阻断；单轮发送有停止按钮、可取消冷却；429/批后/恢复/pass_done实时状态；默认不勾选，显式勾选捕获后调用DPAPI保存并更新状态/诊断（mock保存避免真实落盘），失败仍保留内存会话并提示；保险库元数据仅存在时显示复用按钮；valid在worker内探活→有结果才进入预览→未发送→显式确认后才发送，探活发生在前；invalid/unknown回开始页且不发送、不持token；解密失败泛化提示；不泄露token/密文。

### 13.3 实现审查中修正的关键问题（测试与代码证据）

- `redeem_passes()`初稿在steady由GUI传`batch_size=None`时仍强制整数校验，会在真实GUI路径以`ClientError`阻断；现提取`validate_send_policy()`，burst才校验批量/批冷却，steady忽略；CLI在加载签名材料/探活前调用同一校验。
- 初稿单轮发送不创建停止按钮，429冷却期间无法从GUI取消；现发送页无论轮数都有停止按钮，并新增单轮停止测试。
- 初稿结果页仍写“未重试/立即停止”，与已恢复429矛盾；现区分实际HTTP尝试、成功数、完成等待数，恢复/耗尽/取消分支分别描述。CLI请求行不再把实际尝试数与成功目标混成“5/4 sent”。
- `token_store.py`在初稿已通过编译后，用本机真实DPAPI验证；重写为可读实现、唯一临时文件+fsync+os.replace、显式LocalFree、DPAPI失败错误码、读取后UUID与sha8完整性校验。探活分类与CLI门禁在全部测试后逐项复核。
- 未知/瞬态HTTP或网络错误不被当作token失效，且都不触发自动奖励发送；显式0次等待才会让429立即停止。

### 13.4 冻结构建与发布

#### 13.4.1 干净树构建与冻结离线smoke

- 通过 `git worktree add --detach <仓外私有临时目录> 1f6a6ad` 从功能/构建提交创建干净detached工作树，运行 `python -X utf8 tools/build_portable.py`，退出0（约3分钟），构建日志：版本0.5.0-alpha.1 → 内置unittest **Ran 182 tests / OK** → PyInstaller onedir → 冻结smoke → ZIP → 解压后smoke → BUILD OK。
- `BUILD_INFO.txt`：version 0.5.0-alpha.1；git_commit `1f6a6ad60852c372e79fb7ab2d144830b90e1fec`；source_tree_dirty **no**；built_utc `2026-12-30T15:48:05.626432+00:00`；Python3.13.9 / PyInstaller6.16.0 / unsigned；`live_validated: no (offline smoke only for this frozen build)`。
- **合并便携包**：`hd2-bluecoin-case-0.5.0-alpha.1-windows-x64-portable.zip`，980 entries、17,598,756 bytes，SHA-256 `1a2460c3d27d4c387acb03568bbd44ff14c938b62572d17aceae8c20a4473ce4`。冻结/解压smoke通过：`--version`=hd2-bluecoin 0.5.0-alpha.1；默认单奖励dry-run；新增burst dry-run字段全部符合（passes5/batch_size2/batch_cooldown60.0/pass_interval25.0/rate_limit_cooldown65.0/max_rate_limit_retries3/max_requests5/max_http_attempts_without_4298/activities[2140130854]/reward_mix_id2254107389）；合成token/keyblock未泄漏；非法输入退出2；受保护`--out`拒绝；CLI/GUI helper拒绝外部state；真实Tk GUI初始化 `system_level=ready`。
- **新冻结DPAPI smoke**：合并/CLI-only冻结CLI对合成UUID执行`token save --token-file`→`token status --json`→`token delete`，使用临时`HD2_BLUECOIN_VAULT_FILE`；加密文件存在且不含明文token、含token_encrypted；status exists/readable=true且sha8与脚本计算的合成UUID摘要一致；删除后不存在；输出无明文token。脚本实际断言通过，未联网。GUI初始化把`HD2_BLUECOIN_VAULT_FILE`隔离到临时路径，未读写用户真实保险库。

#### 13.4.2 发布分包与清单（仓外私有暂存）

- 从同一已验证便携目录派生：CLI-only只省去GUI exe并加`EDITION.txt`；GUI-only只省去CLI exe并加`EDITION.txt`；没有重新编译。两ZIP分别重新解压执行smoke并打印`CLI smoke OK`/`GUI smoke OK`。私有脚本首次在写清单时因路径取错（未把两个分包复制到暂存目录）报FileNotFoundError；已从构建输出复制并用SHA-256确认逐字节一致，随后写清单并`sha256sum -c`全部OK；该错误属于仓外暂存脚本，不是产品/包smoke失败。
- **GUI-only** `hd2-bluecoin-case-0.5.0-alpha.1-windows-x64-gui.zip`：980 entries、15,449,169 bytes、SHA-256 `ba3e30fdd46fd25edc10d536ea1cc3a510a90d6b3b8e9155e6360e536f4861ab`。真实Tk初始化 `app_version=0.5.0-alpha.1, phase=start, root_children=1, system_level=ready`；helper外部state拒绝。
- **CLI-only** `hd2-bluecoin-case-0.5.0-alpha.1-windows-x64-cli.zip`：980 entries、15,256,618 bytes、SHA-256 `8f84af4b85fdf331172768388f118b8e0d7bf0a6af9db2cc0212153fb1845881`。解压smoke通过：version0.5.0-alpha.1；默认及burst dry-run；合成UUID真实DPAPI vault save/status/delete；protected-out拒绝。
- **清单** `SHA256SUMS.txt` 359 bytes、SHA-256 `da3ca0d98ae8c35f7b52c105eae3ff360af1be07f92b7460cd981acdf493f4df`；三包本地暂存`sha256sum -c`全部OK。ZIP检查每包980个唯一entry、正确顶层目录，不含token/key/保险库文件或PENDING占位文本。

#### 13.4.3 CI与发布（已核对）

- 功能/构建提交`1f6a6ad`推送到main后，GitHub Actions `checks` run `52784355657`为success：windows job完成Unit tests、Compile all、Hygiene guard、Whitespace check（run URL https://github.com/deepseekv41flash/hd2-bluecoin-case/actions/runs/52784355657）。发布说明/哈希/证据提交`be1866899404f1d5d75680e76e41219a7be9a24f`的checks run `52784869260`为success（https://github.com/deepseekv41flash/hd2-bluecoin-case/actions/runs/52784869260）。
- **已发布GitHub pre-release**：`v0.5.0-alpha.1`，Release id `504163046`，`isDraft=false`、`isPrerelease=true`、`publishedAt=2026-12-30T16:00:04Z`，URL https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.1 。远端tag（ls-remote）指向`be1866899404f1d5d75680e76e41219a7be9a24f`；该commit的源码产品与干净构建commit `1f6a6ad`逐字节相同，差异仅文档中的构建哈希/验证记录。
- **Release API服务端资产核对（四资产均state=uploaded，digest/size与仓外本地文件及发布说明逐一一致）**：
  - `hd2-bluecoin-case-0.5.0-alpha.1-windows-x64-portable.zip`：id972597693，17,598,756 bytes，digest `sha256:1a2460c3d27d4c387acb03568bbd44ff14c938b62572d17aceae8c20a4473ce4`。
  - `hd2-bluecoin-case-0.5.0-alpha.1-windows-x64-cli.zip`：id972602385，15,256,618 bytes，digest `sha256:8f84af4b85fdf331172768388f118b8e0d7bf0a6af9db2cc0212153fb1845881`。
  - `hd2-bluecoin-case-0.5.0-alpha.1-windows-x64-gui.zip`：id972609192，15,449,169 bytes，digest `sha256:ba3e30fdd46fd25edc10d536ea1cc3a510a90d6b3b8e9155e6360e536f4861ab`。
  - `SHA256SUMS.txt`：id972597184，359 bytes，digest `sha256:da3ca0d98ae8c35f7b52c105eae3ff360af1be07f92b7460cd981acdf493f4df`。
- **发布工具故障（仅运维侧）**：首次`gh release create`带四资产在一次工具调用内超时，所得草稿随后不可用；改为单独创建持久草稿（release id504163046）并用GitHub上传API逐个上传，服务端校验四资产后发布。上传`portable`约53s、`cli`约85s、`gui`约70s，最终均uploaded且digest匹配。未改动/重建任何已校验归档；产品/打包smoke均未失败。
- **验证边界**：所有冻结smoke只验证离线路径与合成UUID，未执行真实抓取或线上探活/新发送策略的live；`live_validated: no`保留。历史alpha.2及其更早资产未修改。

## 14. 0.5.0-alpha.2：GUI同一会话反复测试工作台（2026-12-31，离线Tk流程与冻结smoke）

### 14.1 用户反馈与设计结论

- 用户指出：“现在gui是四个单向推进的页面，是否不合理？一次获取token实际上可以跑多轮测试，只要在此期间不重新登录使原token失效。”结论：**系统准备与测试执行应分开**。抓取token涉及UAC/hosts/CA/游戏重登，是一次性重操作；奖励发送每轮只是消耗自己的限流预算，不会消耗/吊销token，故预演→发送→结果应可回到预演形成工作台循环。原alpha.1结果页只有“完成”并清token，强迫每次新测试重抓，确属产品交互设计不合理。本版仅改GUI流程/文案/诊断计数，未改后端协议、重试/连发策略、CLI、保险库格式或网络行为。
- 新界面：顶部三段`1 获取会话 → 2 预演设置 ⇄ 3 发送 / 结果`，旁注“同一会话可返回预演反复测试”。生命周期：抓取/复用保险库成功一次后，token与keyblock驻留进程；结果页主操作“继续用当前会话测试”保留设置返回预演，可修改并再次确认发送；每次新发送重新生成随机字段/签名，无需重新抓取、重新登录或额外探活。仅明确确认“结束并清除会话”、关窗、清理完成或用户重新登录使token失效/服务端401/403时才需重新获取。旧下结论“保存后token可复用，但结果页强迫重抓”已修正。

### 14.2 实现细节与安全边界

- `gui.py`：`STEPS=("1  获取会话","2  预演设置","3  发送 / 结果")`，`STEP_SEPARATORS=("  →  ","  ⇄  ")`并追加复用说明；`_step_index`把sending/result/send_error归第3阶段。新增`session_runs`（每次用户确认启动发送加1，仅内存计数器），清理/结束后归零；诊断快照增加无秘密`session_test_runs`，diag写session_run/retest复用sha8及runs_started、无request。`_return_to_preview()`只允许非busy、token+keyblock均在且最后结果未被判失效时调用；不修改token/keyblock/表单/save_token_var/保险库，不清空report，不调用capture/load_signing_material/probe_token/redeem；设置`phase="preview"`并清瞬时错误/实时状态。返回预演时标题/状态为“同一会话可继续测试（已发起N次，当前计划尚未发送）”；首次抓取仍是“预演已就绪（尚未发送任何请求）”。会话卡显示已发起次数，按钮首次“确认发送（按上方轮数）”、复测“确认再次发送（按上方设置）”。结果页标注“第N次测试”，提供“继续用当前会话测试 / 保存脱敏诊断… / 结束并清除会话”。
- 失败/取消/异常：只有最后非占位活动status∈{401,403}才由`_report_invalidates_session()`返回True；此时状态标题明确“已停止：当前会话 token 已失效（HTTP 401/403）”、主按钮“已失效：清除会话并返回开始”，不提供继续用同会话，`_return_to_preview()`也拒绝。token仍不会自动从内存擦除，需点击清除或关窗；429/422/404/500/网络None/200/取消/空奖励不判失效，可返回预演同会话再测。发送异常`send_error`若内存会话存在，主操作“返回预演（保留当前会话）”，并保留原因诊断；仍不自动重发。`gui_model.explain_send_error()`由“重新开始抓取”改为保留会话核对设置、怀疑失效再重抓，同时提醒已发过请求不要立即再次发送。
- 结束保护：`_request_end_session()`在busy时直接返回；有token时用`messagebox.askyesno(default="no", icon="warning")`确认。取消不改状态；确认后`_reset_to_start()`清token/keyblock/表单/关闭提示和计数。该路径**不调用`token_store.delete_token`**，已显式保存的DPAPI加密保险库保持原样，仍由`token delete`或手动删除。关闭窗口照旧走`_destroy_window()→_clear_secrets()`；清理完成也清内存。DPAPI保护/探活unknown语义/旧token被重新登录取代的边界未变。

### 14.3 离线验证

- `python -X utf8 -m unittest discover -s tests -q`：**Ran 189 tests，OK**（alpha.1为182，新增7：tests/test_gui_flow.py 6、tests/test_gui_model.py 1）；compileall、hygiene、git diff --check通过。未使用真实账号、真实token或线上接口，Tk用FakeBackend/mock对话框。
- 新增GUI核心测试：一次真实Tk捕获经FakeBackend后第一次单奖励steady成功；结果文本第1次、显示继续/保存/结束且没有旧“完成”；调用返回预演后断言token/keyblock/sha8/表单/关闭提示保留、capture_calls仍1、preview_calls仍1、redeem_calls仍1（无任何重抓/重载/额外网络）、report保留、session_runs1、状态为同一会话可继续、按钮“确认再次发送”；随后将奖励改成申购点、模式burst、3轮/批2/60秒/轮间11秒，确认框写明新计划，第二次发送仍用同一token/keyblock，capture/preview计数不变、redeem2、结果第2次、诊断session_test_runs2且无token/签名秘密。
- 其余新增/更新：429重试耗尽结果仍提供继续并返回预演保留会话；发送异常经真实worker出错后保留会话返回预演，再发第二次可成功且无重抓；结束确认拒绝保留状态、busy拒绝、接受清内存，patch delete_token断言从未调用且vault_saved_for_session复位；401结果标题/按钮禁止复用、返回被拒绝、手动清除回start；401/403为失效，429/422/404/200/None/占位不失效；返回方法busy/无token时无效；explain_send_error引导更新；所有189项通过。
- 源码审查修正：发送错误旧提示“重新开始抓取”已改；预览状态区分首次未发送与已发起N次后返回，避免假称未发送；保留report供诊断但在下次发送清空，仅保持最近一次报告与次数，不宣称完整历史持久化。

### 14.4 冻结构建与发布

- 干净detached worktree来自功能/文档提交`b6d73b3c993681dd2ce7d9fa38c2d2e9848191d6`；`python -X utf8 tools/build_portable.py`退出0。Build内置unittest **189项OK**；`BUILD_INFO` version0.5.0-alpha.2、source_tree_dirty=no、built_utc2026-12-31T04:06:09.837524+00:00、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no。功能提交GitHub Actions checks run`52898589549`success。
- **合并portable**：980 entries、17,605,111 bytes、SHA-256 `6c2f3c51bc3e81c9ba10a515d779cf59937588172df9ef6df0248f90df3be6a5`；冻结/解压smoke通过版本、默认/burst dry-run字段、非法输入退出2、protected-out、helper拒绝外部state、GUI Tk初始化ready、合成UUID真实DPAPI保存→status→删除。**GUI初始化smoke不点击新复测按钮**；复测工作流仅由源码Tk测试验证。
- **发布分包（同已验证便携目录派生，未重编译，各自解压smoke通过）**：GUI-only 980 entries、15,455,521 bytes、SHA-256 `52287de002b3b624480ec1441719c0aed3e73e8713054af7db051dd8a7291a86`；CLI-only 980 entries、15,260,184 bytes、SHA-256 `1108837005fdf8362f8351c16c2c6625fdde07458fe612aea365cbd566418f68`。私有暂存脚本从同一目录派生并写清单，三包sha256sum -c OK；`SHA256SUMS.txt`359 bytes、SHA-256 `00c90568d0463329667be1453a8213a193dea9231c958363e30a063fa4c5b72a`。
- 测试过程：源码全量首次运行遇旧`RelayDrainTests.test_stop_grace_keeps_accepted_tunnel_until_peer_closes` Windows时序断言偶发失败，隔离/改动组通过，随后全量189项OK；clean-tree构建内置全量再次OK。该旧问题未改代理或测试。
- **发布/API核对**：文档提交`32b40d9`的CI run `52898840187` success；已发布GitHub pre-release `v0.5.0-alpha.2`（release id `504889985`，`isDraft=false`、`isPrerelease=true`、publishedAt `2026-12-31T04:12:19Z`，target/tag ref `32b40d984da8e610f6eacfd5df9f42b853f1c64e`，URL https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.2 ）。四资产均state=uploaded，服务端digest/size与本地、发布说明逐一一致：portable id975844401、17,605,111 bytes；CLI-only id975846112、15,260,184 bytes；GUI-only id975860019、15,455,521 bytes；SHA256SUMS id975843994、359 bytes。发布经持久草稿+GitHub上传API逐个完成，未重建或修改已验证归档；新GUI流程仍未实机live。

## 15. 0.5.0-alpha.3：按模式禁用控件与burst每批条数×批次数（2026-12-31，离线）

### 15.1 反馈与变更

- 用户指出：应“按模式禁用不适用的控件”；新模式基础参数应是“每批条数”和“批次数”，总轮数=每批条数×批次数，不应当是基础输入。alpha.2虽在文案写明burst忽略轮间冷却，却仍让两组输入可编辑，且依旧用总轮数作为burst基础参数，属界面与参数模型缺陷。
- GUI：`steady`启用轮数/轮间冷却，禁用每批条数/批次数/批后冷却；`burst`反之。只读派生标签实时显示`总轮数 = 每批a条 × b批 = a*b轮`，超20标上限；不显示轮数输入依赖。burst每批1–20、批次数1–20、乘积≤20（默认8×1=8轮）；每批完整，无尾批。确认框显示乘法公式/总轮数；每批≥9条与批后冷却<60s均有警告。`parse_mode_send_plan`只校验当前模式字段，忽略禁用字段的陈旧/非法值；返回burst passes=乘积、pass_interval=None、batch_count。
- CLI：burst只用`--batch-size`×`--batch-count`（默认8×1=8）派生总passes；`--passes`/`--pass-interval`显式用于burst退出2；steady显式`--batch-size/--batch-count/--batch-cooldown`退出2。dry-run JSON与报告含batch_count；burst pass_interval_seconds=null，低层仍接收默认25供兼容但忽略。每批≥9或冷却<60s提示警告。报告`batch_count`新增并纳入脱敏白名单；低层通用`redeem_passes(passes=…)`仍保留给内部/高级调用。
- 未改：抓包、token保险库/探活、同会话反复测试、仅401/403失效门禁、429默认65s/3次；未新增/执行真实账号请求。

### 15.2 验证与边界

- 全量`python -X utf8 -m unittest discover -s tests -q`：**192项通过**（189+3）。新增：Tk控件模式切换disabled/normal/派生值/非法占位/切回保留；CLI batch-count范围、乘积上限、模式冲突退出2、默认/最大乘积、9条警告；client策略batch_count/乘积与报告字段。既有burst测试更新为完整批次（6轮=2×3、8轮=1×8等）。compileall/hygiene/diff-check通过。
- 观察：测试期间`git diff --check`无输出；未做新GUI/CLI参数的真实账号或冻结手工交互live验证。

### 15.3 冻结构建与发布

- - **构建插曲**：首次clean-tree构建的内置192 tests与PyInstaller成功，但冻结CLI burst dry-run退出2，因为旧smoke仍传`--passes5 --send-mode burst ...`，被新模式规则正确拒绝。修复`tools/build_portable.py` smoke为`--send-mode burst --batch-size2 --batch-count3 --batch-cooldown60`并校验`batch_count3/passes_requested6/pass_interval_seconds=None/max_http_attempts_without_4299`，提交`fda3f52`后从新的干净worktree重建成功，资产只来自`fda3f52`，未修改测试以放宽规则。
- **构建/CI**：commit`fda3f52d0b6285b23e0b83afcff6dbf9e72e6ec5`；BUILD_INFO version0.5.0-alpha.3、source_tree_dirty=no、UTC2026-12-31T05:14:04.347658+00:00、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no。构建内192 tests OK；CI run`52906912604`success（实现提交3d22e7c run52906779025亦success）。
- **资产**：portable 980 entries、17,613,271 bytes、SHA-256`96f1cae0954561bf21bc889acafd2b393cece653922f47a9002ce731b629ec77`；CLI-only 980 entries、15,265,297 bytes、SHA-256`bc15b4f08ab8002be2c11d2cdc20957ba4696197554fd58f6f96a95c74994c97`；GUI-only 980 entries、15,462,360 bytes、SHA-256`3d27251736fdff8336383b08d3b67eb505471e7b35fa1ce01bbf52175bc95900`。同一已验证便携目录派生，分包未重编译，各自解压smoke通过；冻结CLI新burst计划与合成UUID DPAPI保存→状态→删除通过，GUI仅初始化smoke。manifest359 bytes SHA-256`03c3ea527c71df0e1eebb5a9f90c3497b55315776c72f037fea1eb5213f05167`，本地sha256sum -c OK。
- **发布/API**：已发布GitHub pre-release `v0.5.0-alpha.3`（release id `504941028`，draft=false/prerelease=true，publishedAt `2026-12-31T05:17:01Z`，target/tag ref `5c19e34e8570d98bf99c187e4a07c767ae57a1bc`，https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.3 ）。四资产均uploaded且服务端digest/大小匹配：portable id976110797、17,613,271 bytes；CLI id976116146、15,265,297；GUI id976116692、15,462,360；manifest id976110535、359。发布说明提交CI run`52907113601`success。新参数/控件交互未实机live。

## 16. 0.5.0-alpha.4：有限总轮数上限20→200、每批上限保持20（2026-12-31，离线）

### 16.1 反馈与变更

- 用户质疑20轮总上限对burst模式过低：burst可按每批条数×批次数发送。决定将**有限总轮数上限提高到200**，同时保持**每批条数上限20**；200是可选有限上限，不是默认值、推荐一次跑满或安全配额，仍无无限模式/并发。
- 策略：`client.MAX_PASSES=200`（原20），新增独立`MAX_BATCH_SIZE=20`。`validate_send_policy`对burst用`MAX_BATCH_SIZE`校验`batch_size`、用`MAX_PASSES`校验`batch_count`与乘积≤200；steady轮数≤200。默认值、完整批次无尾批、请求构造/签名、429有界等待与报告字段均不变。
- GUI：`steady`轮数标签/Spinbox上限200；`burst`每批条数标签/Spinbox上限20，批次数Spinbox上限200；说明动态写“最多200轮，每批最多20条”，只读总轮数超限警告“超过 200 轮上限”。按模式禁用/启用控件、派生公式、确认框、警告、同会话复测与失效门禁沿用alpha.3。
- CLI/模型：`parse_mode_send_plan`中steady轮数1–200；burst每批1–20、批次数1–200、批后冷却0–300、乘积≤200，超限报错含200；禁用字段仍忽略。`parse_send_plan`动态使用`MAX_PASSES`；argparse帮助动态列出`--passes`1..200、`--batch-size`1..20、`--batch-count`1..200、乘积≤200；越界/超限在联网前退出2。版本升至`0.5.0-alpha.4`。
- 未改：抓包、同会话复测、仅HTTP401/403失效、429默认65秒/最多3次等待（CLI 0–10可调）、DPAPI保险库/探活、默认steady 1轮/25秒与burst 8×1=8轮/批后65秒；每批≥9条历史失败边界警告与批后冷却<60秒警告保留。

### 16.2 离线验证与边界

- `python -X utf8 -W error -m py_compile hd2bluecoin/*.py tests/*.py`通过；`python -X utf8 -m unittest discover -s tests -q`：**192 tests in 13.032s, OK**（含新增真实Spinbox范围与动态帮助断言后的最终预提交全量运行；此前同数测试运行14.927s亦通过）。`python -X utf8 tools/check_hygiene.py --repo .`通过（提交前55个已跟踪文件，加入本版发布说明后复跑仍通过）；`git diff --check`无输出。
- 测试数仍192（修改旧上限边界断言，无新增测试计数）：接受steady 200与burst 10×20=200、1×200；拒绝passes201、batch_count201、batch_size21/非整数与布尔；拒绝乘积3×71、9×23、19×11并核对错误文案含200；原9×3=27现合法且GUI派生无警告。覆盖client策略、gui_model、CLI退出/警告及动态redeem帮助文本（含`up to 200 passes`/`1..200`/`1..20`/`<= 200`），并直接断言真实Tk Spinbox点击上限（passes/batch_count=200、batch_size=20）与GUI流程。
- **边界**：仅离线mock/Tk验证；未用真实账号或冻结GUI验证新上限/更大批量，未发送200轮，也未测试服务端限流阈值、200轮连续运行、429耗尽或长期恢复。新上限不改变已观察到的单批第10条约429边界；警告不是安全保证。

### 16.3 冻结构建与发布

- **clean-tree构建**：干净detached worktree `0259c02fffdfb6dd5923ab16229058768ff2ce79`，`python -X utf8 tools/build_portable.py`退出0。构建内192 tests OK（14.096秒）；BUILD_INFO：version`0.5.0-alpha.4`、built_utc`2026-12-31T05:25:16.375056+00:00`、git_commit`0259c02fffdfb6dd5923ab16229058768ff2ce79`、source_tree_dirty=no、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no。
- **构建内冻结smoke**：版本输出`hd2-bluecoin 0.5.0-alpha.4`；默认/burst 2×3干跑计划、合成UUID真实DPAPI保存→状态→删除、非法输入、protected-out、helper派发（CLI+GUI）与GUI初始化（system_level=ready）通过；ZIP 980 entries，干净解压再冒烟（版本+默认dry-run）通过。
- **冻结CLI上限探测**：另用冻结便携目录的合成token/keyblock（仅离线dry-run）执行4例：steady `--passes 200 --pass-interval 0`与burst `--batch-size 10 --batch-count 20 --batch-cooldown 65`均rc0、`passes_requested=200`、`max_requests=200`、`max_http_attempts_without_429=203`、`max_rate_limit_retries=3`；steady201与burst3×71均rc2，stderr分别含`between 1 and 200`和`must not exceed 200 passes per run`；各例stdout/stderr均不含token原值。探测未发送奖励请求。
- **资产**：portable 980唯一entries、17,614,926 bytes、SHA-256 `f1859c6fd930114f247152fa0e7c0b5408ddf24d627f6eda42bea74145c4a128`；CLI-only 980唯一entries、15,266,861 bytes、SHA-256 `add85eab810e57474f858fd046a1893a224d6c48082e6eb0343eb9eb4a804dbb`；GUI-only 980唯一entries、15,463,934 bytes、SHA-256 `8e7659d6b1462a70981736cf615cf1946652777d8b17ee3f95c9672a024472e1`。分包由同一已验证便携目录派生、未重编译，各自临时解压smoke通过：CLI版本`0.5.0-alpha.4`、默认及burst 2×3干跑、合成UUID真实DPAPI往返、protected-out拒绝；GUI-only版本/初始化、根子项、helper外部state拒绝。EDITION.txt改为alpha.4上限说明与有效burst `--batch-size 2 --batch-count 3`示例，两分包均无另一exe。
- **清单/本地校验**：`SHA256SUMS.txt`359 bytes、SHA-256 `cd3bcd7f5582dfea0a1b39fff071ab5f9c34655fd193f456615924d315c13dbf`；三包`sha256sum -c` OK。
- **CI（构建源）**：源提交`0259c02` checks run`52908276618` success（2026-12-31T05:24:29Z创建，05:25:14Z更新）。
- **归档文档时点说明**：三包来自构建准备提交`0259c02`；最终哈希、构建/发布记录是在构建完成后回填到仓库文档。因此包内README的SHA-256区块与CHANGELOG的构建段保留预发布文案；最终校验值以Release资产`SHA256SUMS.txt`、本仓发布说明与本节为准。
- **发布/API核对**：已发布GitHub pre-release `v0.5.0-alpha.4`（release id`504950520`，draft=false/prerelease=true，publishedAt`2026-12-31T05:30:27Z`，target/tag ref`76828056ec8f071e40c06fc5c47ff76132e54f58`，https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.4 ）；`git ls-remote --tags origin refs/tags/v0.5.0-alpha.4`指向同一提交。四资产均state=uploaded，服务端digest/size与本地、README、发布说明及清单一致：portable id`976156351`、17,614,926 bytes、digest`sha256:f1859c6fd930114f247152fa0e7c0b5408ddf24d627f6eda42bea74145c4a128`；CLI-only id`976157427`、15,266,861 bytes、digest`sha256:add85eab810e57474f858fd046a1893a224d6c48082e6eb0343eb9eb4a804dbb`；GUI-only id`976161119`、15,463,934 bytes、digest`sha256:8e7659d6b1462a70981736cf615cf1946652777d8b17ee3f95c9672a024472e1`；manifest id`976156026`、359 bytes、digest`sha256:cd3bcd7f5582dfea0a1b39fff071ab5f9c34655fd193f456615924d315c13dbf`。资产经持久空草稿+上传API完成，未重建已验证归档；草稿先经API逐项核对digest/大小，随后PATCH draft=false/prerelease=true。
- **CI**：源提交`0259c02` run`52908276618`success；构建记录/发布说明提交`7682805` run`52908603796`success，同一提交的tag push run`52908986608`success。归档来自`0259c02`而非后续文档提交，资产不改。

## 17. 0.5.0-alpha.5：修复GUI预演页主操作按钮不可见（2026-12-31，离线Tk与截屏）

### 17.1 用户反馈与根因

- 用户给出v0.5.0-alpha.4预演页截图：窗口已显示预演状态、会话、奖励/模式设置及规则，但底部仅有“清理残留/显示诊断/保存脱敏诊断…”，看不到主发送按钮。截图未显示异常对话框或崩溃。
- 在修复前源码上用合成内存会话复现（`960x830`实际Tk窗口）：主窗口请求高度约1134px大于实际客户区830px；`body`请求高793px、实际只分得489px。末尾按钮因pack无处分配而保持1px高且`winfo_ismapped()==0`，被body裁掉；增大窗口到`1919x1025`仍只分得684px（请求793），仍不够。默认/最小窗口（960x830、960x700、1280x900）同样复现。根因是预演页把主操作栏放在长内容之后且body不可滚动；不是抓取、签名、发送逻辑或网络故障。

### 17.2 修复内容

- `gui.py`：新增`_content_parent`/`_preview_canvas`。`_add`、`_card`优先使用显式parent，其次预览滚动内容Frame，最后原`self.body`；`_render`清旧引用、销毁body子控件并在`finally`复位内容父级，避免影响其他页面。
- `_build_preview`先在body底部pack固定`action_row`，置入“确认发送（按上方轮数）”/复测“确认再次发送（按上方设置）”和“结束并清除会话”；主按钮保存到`_body_refs["send_btn"]`。标题、会话卡、奖励/模式设置、规则和说明放入`Canvas`+`ttk.Scrollbar`+内部Frame；Canvas/Frame尺寸与scrollregion动态同步；滚轮绑定内容全部后代并返回`break`，防止误改Spinbox；滚动只影响中间区域，固定操作栏与全局页脚不动。
- 文案、按钮命令、模式禁用逻辑、上限200/每批20、发送参数/协议、429、保险库、结果/错误视图均未改；版本升至`0.5.0-alpha.5`。

### 17.3 离线验证与边界

- 全量`python -X utf8 -m unittest discover -s tests -q`：**193 tests in 13.359s, OK**（alpha.4的192+1）；`py_compile -W error`、hygiene与`git diff --check`通过。
- 新增`test_preview_actions_stay_visible_and_content_scrolls_at_short_heights`：真实Tk根窗口deiconify，覆盖`880x700`、`960x830`、`1280x900`；主按钮`winfo_ismapped`且底边≤窗口客户区；滚动内容高度>Canvas高度；对Spinbox发实际`<MouseWheel>`事件后Canvas yview下移而Spinbox值仍8；`yview_moveto(1.0)`后yview末端≈1.0、按钮屏幕y坐标不变。
- 修复后手动Tk探测（合成内存会话，无网络）：`880x700`根请求597x657、Canvas817x308、内容高750，按钮屏幕y588..631且映射；`960x830` Canvas897x438、按钮718..761；`1280x900` Canvas1217x508、按钮788..831；`1919x1025` Canvas1856x633、按钮913..956。各尺寸滚到底按钮y不变，yview分别从顶部到末端`(0.608,1.0)`/`(0.416,1.0)`/`(0.352,1.0)`/`(0.16,1.0)`，内容可达。
- 用Pillow `ImageGrab`抓取实际源码Tk窗口（960x830、1600x900、880x700），目视确认主按钮固定显示、中间区域有滚动条且内容正常；截图仅用于本轮验证，位于仓外私有临时目录，不是冻结GUI手工live。
- **边界**：未在冻结GUI里走真实抓包/发送，未验证用户本机DPI或极端窗口尺寸；修复改变的是布局呈现，业务发送逻辑未改。

### 17.4 冻结构建与发布

- **clean-tree构建**：detached worktree源提交`421c52c4444627e3bf2ef3b1ffb93c21cd99fa32`；`python -X utf8 tools/build_portable.py`退出0。构建内**193 tests OK（14.982秒）**；BUILD_INFO：version`0.5.0-alpha.5`、built_utc`2026-12-31T06:07:43.284395+00:00`、source_tree_dirty=no、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no。
- **构建内冻结smoke**：冻结CLI版本输出`hd2-bluecoin 0.5.0-alpha.5`；默认/burst 2×3干跑计划、合成UUID真实DPAPI保存→状态→删除、非法输入、protected-out、helper派发（CLI+GUI）与GUI启动初始化（system_level=ready）通过；ZIP 980 entries，干净解压再smoke（版本+默认dry-run）通过。**冻结GUI仅验证启动初始化/版本**，未在冻结exe中通过真实预演状态驱动布局；布局修复由源码真实Tk几何测试、滚轮测试与截图验证。
- **资产**：portable 980唯一entries、17,620,049 bytes、SHA-256 `9ba0494957f335d44eb723bc5c2a8fad4de2eb101690965062deb2cfe6c88f38`；CLI-only 980唯一entries、15,270,075 bytes、SHA-256 `c47a9784374fe7def60807caa15ff466be20cc776cf48ba430019af7a031f358`；GUI-only 980唯一entries、15,469,104 bytes、SHA-256 `14d916574015c54fe09a1318b9ff936be15c1332a3e1b27f072e664864471a52`。同一已验证便携目录派生、未重编译，各自临时解压smoke通过：CLI版本0.5.0-alpha.5、默认/burst 2×3、合成UUID真实DPAPI往返、protected-out；GUI-only版本/启动、根子项、helper外部state拒绝。两分包分别只含CLI或GUI exe；EDITION.txt由私有分包脚本更新为alpha.5 GUI修复与继承alpha.4说明，CLI-only示例含有效`--send-mode burst --batch-size 2 --batch-count 3`。
- **清单/本地校验**：`SHA256SUMS.txt`359 bytes、SHA-256 `8932284521d6e2045783f58467ac9f9054276a8535109ee6111826f05c928923`；三包`sha256sum -c` OK。
- **CI（构建源）**：源提交`421c52c` checks run`52913327721` success。
- **归档文档时点说明**：三包来自构建准备提交`421c52c`；最终哈希/构建/发布记录在构建后回填仓库。包内README的SHA-256区块、CHANGELOG构建段仍为预发布文案；最终校验值以Release资产`SHA256SUMS.txt`、本仓发布说明与本节为准。
- **发布/API核对**：已发布GitHub pre-release `v0.5.0-alpha.5`（release id`504982960`，draft=false/prerelease=true，publishedAt`2026-12-31T06:14:08Z`，target/tag ref`c74b9130af8941507e0411324ae93f4dcb757314`，https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.5 ）；`git ls-remote --tags origin refs/tags/v0.5.0-alpha.5`指向同一提交。四资产均state=uploaded，服务端digest/size与本地、README、发布说明及清单一致：portable id`976318777`、17,620,049 bytes、digest`sha256:9ba0494957f335d44eb723bc5c2a8fad4de2eb101690965062deb2cfe6c88f38`；CLI-only id`976322550`、15,270,075 bytes、digest`sha256:c47a9784374fe7def60807caa15ff466be20cc776cf48ba430019af7a031f358`；GUI-only id`976328739`、15,469,104 bytes、digest`sha256:14d916574015c54fe09a1318b9ff936be15c1332a3e1b27f072e664864471a52`；manifest id`976318432`、359 bytes、digest`sha256:8932284521d6e2045783f58467ac9f9054276a8535109ee6111826f05c928923`。资产经持久空草稿+上传API完成，未重建已验证归档；草稿先经API逐项核对digest/大小，随后PATCH draft=false/prerelease=true。
- **CI**：源提交`421c52c` run`52913327721`success；构建记录/发布说明提交`c74b913` run`52913580468`success，同一提交tag push run`52914241955`success。归档来自`421c52c`而非后续文档提交，资产不改。

## 18. 0.5.0-alpha.6：奖励选项收敛与GUI删除已保存token（2026-12-31，离线Tk与临时DPAPI保险库）

### 18.1 用户反馈与设计判断

- 用户截图指出奖励下拉框同时有“奖章余额 Medals · mixId 1276729503”与“奖章累计总数 · mixId 2398121714 · 同一活动170839374（别名）”，询问是否误导；并指出GUI没有直接删除已保存token的选项。
- 两者确为同一发奖活动返回的两项记账，不是两种奖励；旧GUI把它们并列成可选项会暗示可分别领取，CLI help也列出4个choices。另，原GUI只在开始页提供“复用已保存 token（先探活）”，删除只能走CLI `token delete`或手动删文件。

### 18.2 实现

- **规范奖励集合**：`client.SELECTABLE_REWARD_MIX_IDS`新增为3项（2254107389、1276729503、3608481516）；`REWARD_MIX_TO_ACTIVITY`/`KNOWN_REWARD_MIX_IDS`仍4项供底层兼容与响应解读。`activity_for_reward_mix`仍接受4个已知映射，错误Allowed仅列3规范ID。
- **GUI**：`REWARD_OPTIONS`/`REWARD_LABELS`移除239选项，奖章标签改“奖章 Medals · mixId 1276729503 · 活动 170839374”；下拉框下说明明确活动170839374一次完成，响应同时列127可用余额与239累计计数，只发一次奖励，239不是第二选项。确认框`medal_note`只对规范奖章ID显示“一次发奖的两项记账，不是两次奖励”。
- **CLI**：`--mix-id`/`--reward-mix-id` choices改用`SELECTABLE_REWARD_MIX_IDS`，help列三项并注明奖章响应另含累计计数。2398121714与未知值均argparse invalid choice退出2、不读token/不联网；既有报告解析仍完整展示两项响应奖励。
- **删除入口**：开始页对`vault_metadata().exists`的保险库（含损坏/不可读）显示`_body_refs["delete_saved_token_btn"]`“删除已保存 token”；needs_cleanup等不可复用状态仍可删除但隐藏复用，busy时禁用。`_delete_saved_token`先弹`askyesno(icon=warning, default=no, title=删除已保存的 token？)`，消息含sha8（可读时）或不可读说明，明确永久删除本机DPAPI副本、不撤销服务器会话、不影响当前内存会话/游戏登录。
- **执行与失败**：确认后调用无参`token_store.delete_token()`；成功时`save_token_var=False`、`vault_saved_for_session=False`、info_message显示已删除/已不存在并`_render`，按钮与已保存信息消失；已不存在时无害no-op不弹框；内存token/keyblock等保持不变。`TokenStoreError`只记类型名、弹“删除失败”并提示权限重试或CLI `token delete`，保留保险库/勾选/内存状态，不回显异常原文或token。诊断记录取消/请求/结果或失败类型。
- **未改**：其他页面、发送/签名协议、200轮上限、同会话复测、429、DPAPI格式与已有“结束并清除会话不删保险库”不变量；版本升alpha.6。

### 18.3 离线验证与边界

- `python -X utf8 -W error -m py_compile hd2bluecoin/*.py tests/*.py`通过；`python -X utf8 -m unittest discover -s tests -q`：**195 tests in 13.847s, OK**（193+2项GUI删除测试）；hygiene与`git diff --check`通过。
- 奖励测试：GUI `REWARD_OPTIONS`与`REWARD_LABELS`恰3项且不含239，旧别名标签被`reward_mix_from_label`拒绝；选择奖章计划`reward_mix_id=1276729503`、单活动170839374，确认与提示包含成对响应说明；CLI 3 choices，239与12345均退出2；client仍保留4个已知映射并新增3个selectable。
- 删除测试：按钮仅保险库存在时显示；不可读/损坏仍可删；busy禁用；needs_cleanup仍显示删除、隐藏复用；取消不调用delete且不改状态；确认后一次删除、取消自动勾选/vault_saved_for_session、保留内存token/keyblock、info/status更新、按钮消失；再点无对话框；异常保留保险库/勾选并弹错误，诊断无`secret`原文或token。原`test_end_session_requests_confirmation_and_never_deletes_saved_vault`继续通过。
- 真实Tk/DPAPI探针：在私有临时目录设置`HD2_BLUECOIN_VAULT_FILE`，用合成UUID真实`save_token`创建DPAPI保险库；源码GUI开始页检测到“复用…/删除已保存 token”两按钮。调用`_delete_saved_token`，确认框title“删除已保存的token？”default=no；确认后`vault_metadata.exists=False`、save_token_var=False、两按钮消失、info为已删除。随后用合成内存会话显示预演：下拉值仅3项（超级货币/奖章/申购点），发送按钮仍mapped。960x830实际源码Tk窗口截图核对开始页删除按钮与预演三项奖励文案；截图仅在仓外私有临时目录。
- **边界**：未做真实抓包、真实账号或冻结GUI手工live；DPAPI实际删除只作用于合成UUID/临时路径，不触碰用户真实保险库。GUI删除只删除本机保存副本，不调用服务端注销接口；服务器会话吊销仍需重新登录/令牌轮换。

### 18.4 冻结构建与发布

- **clean-tree构建**：detached worktree源提交`a2bc53c2869ba902344437af2ddd1d2dbd5e95f0`；`python -X utf8 tools/build_portable.py`退出0。构建内**195 tests OK（17.163秒）**；BUILD_INFO：version`0.5.0-alpha.6`、built_utc`2026-12-31T07:28:13.687864+00:00`、source_tree_dirty=no、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no。
- **构建内冻结smoke**：冻结CLI版本`hd2-bluecoin 0.5.0-alpha.6`；默认/burst2×3干跑、合成UUID真实DPAPI保存→状态→删除、非法输入、protected-out、helper派发、GUI启动初始化通过；ZIP 980 entries，干净解压再smoke通过。冻结GUI仍只做初始化，未在冻结exe中驱动预演下拉或删除按钮；UI行为由源码Tk/临时DPAPI探针验证。
- **冻结CLI选择探针**：合成token/keyblock仅离线dry-run；`--mix-id 1276729503`退出0，计划`reward_mix_id=1276729503`、`activities=[170839374]`、`passes_requested=1`、`max_requests=1`；`--mix-id 2398121714`退出2，stderr `invalid choice: '2398121714' (choose from 2254107389, 1276729503, 3608481516)`；`redeem --help`含三奖励与累计计数说明。stderr不含token；无奖励网络请求。
- **资产**：portable 980唯一entries、17,625,310 bytes、SHA-256 `f0486cf03d2433add40e062890c1a1b751aff68ab6c18725f2ddec802e336cc7`；CLI-only 980唯一entries、15,274,104 bytes、SHA-256 `ad7cd72468d77f77086012d99108bfac25306108b6631673271fff2ccc471131`；GUI-only 980唯一entries、15,474,394 bytes、SHA-256 `1361e788ca29d0dfce8fd08b24984bb018adc4af7a6487514e456f124e87bf7b`。同一已验证便携目录派生、未重编译，各自临时解压smoke通过：CLI版本/默认+burst/DPAPI/protected-out；GUI-only版本/启动/helper外部state拒绝。EDITION.txt更新为alpha.6规范奖励/GUI删除说明，两包各只含本版exe。
- **清单/本地校验**：`SHA256SUMS.txt`359 bytes、SHA-256 `d3cf898590ebd28ee268f3028f42d0c96a4e1ffe2b91f85794cd02da9a5077d6`；三包`sha256sum -c` OK。
- **CI（构建源）**：源提交`a2bc53c` checks run`52923512414` success。
- **归档文档时点说明**：三包来自构建准备提交`a2bc53c`；最终哈希/构建/发布记录在构建后回填仓库。包内README的SHA-256区块、CHANGELOG构建段仍为预发布文案；最终校验值以Release资产`SHA256SUMS.txt`、本仓发布说明与本节为准。
- **发布/API核对**：已发布GitHub pre-release `v0.5.0-alpha.6`（release id`505048836`，draft=false/prerelease=true，publishedAt`2026-12-31T07:34:42Z`，target/tag ref`b7901ba5de64bb94eff9c1b13dd5906fd4256e87`，https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.6 ）；`git ls-remote --tags origin refs/tags/v0.5.0-alpha.6`指向同一提交。四资产均state=uploaded，服务端digest/size与本地、README、发布说明及清单一致：portable id`976643689`、17,625,310 bytes、digest`sha256:f0486cf03d2433add40e062890c1a1b751aff68ab6c18725f2ddec802e336cc7`；CLI-only id`976649807`、15,274,104 bytes、digest`sha256:ad7cd72468d77f77086012d99108bfac25306108b6631673271fff2ccc471131`；GUI-only id`976656342`、15,474,394 bytes、digest`sha256:1361e788ca29d0dfce8fd08b24984bb018adc4af7a6487514e456f124e87bf7b`；manifest id`976643136`、359 bytes、digest`sha256:d3cf898590ebd28ee268f3028f42d0c96a4e1ffe2b91f85794cd02da9a5077d6`。资产经持久空草稿+上传API完成，未重建已验证归档；草稿先经API逐项核对digest/大小，随后PATCH draft=false/prerelease=true。
- **CI**：源提交`a2bc53c` run`52923512414`success；构建记录/发布说明提交`b7901ba` run`52923857668`success，同一提交tag push run`52924458534`success。归档来自`a2bc53c`而非后续文档提交，资产不改。
