# 开发与维护交接档

> **快照日期**：2026-12-29（Asia/Hong_Kong）
>
> **仓库**：<https://github.com/deepseekv41flash/hd2-bluecoin-case>，默认分支 `main`，PUBLIC，`GPL-3.0-only`
>
> **功能基线提交**：`41735560c00cddcc4f197408b0981b67aa413b83`（`feat: add built-in standalone token capture`）；本交接档在该提交之后单独提交
>
> **版本与形态**：`0.1.0`，Python 3.11+ / Windows CLI。内置抓包与奖励客户端已实机跑通；**尚无 GUI、尚无冻结打包与签名发布**

这份文档给下一会话或下一位维护者直接接手用。聊天记录不是前提；先读本文，再按需查 [README](../README.md)、[SECURITY](../SECURITY.md)、[evidence](evidence.md) 和源码。

## 0. 接手摘要

- **已经完成什么**：一个自包含的 GPLv3 Windows CLI。`capture` 自带临时 CA/证书/CRL、TLS 中继与 UAC 助手，从自己的游戏流量中抓当前会话 token 并自动恢复系统；`redeem` 用该 token 对三个固定 ActivityV2 活动顺序各发一次签名 POST，默认 dry-run，`--confirm-send` 才会发送。没有外部抓包工具、研究仓或 toolkit 的运行依赖。
- **验证到哪一步**：57 项离线测试全部通过；2026-12-29 在作者自有测试号上完成了“内置抓包取得 token → 自动清理 → 用该 token 发 3 条请求全部 HTTP 200 / `SignatureValid` / 返回 rewards”的完整产品链。细节以 [evidence](evidence.md) 为准。
- **用户接下来的目标**：把它做成“一个免费、易用、有人维护的替代品”。“免费/开源”已有；“易用”和“有人维护”还未完成。已和用户讨论的产品化建议是：**先做无 Python 可运行的便携打包，再做很薄的单窗口 GUI，最后补签名发布、版本兼容与维护机制**。这些是下一阶段的任务，不是现有功能。
- **接手后不要先做的事**：不要为了提高收益而增加活动、循环、重试或自动发包；不要重写已实测的签名/抓包核心；不要把真实 token、keyblock、`--out` 报告、实机签名或账号字段提交/贴出。真实运行只针对自己的测试号，并遵守当前授权范围。

## 1. 仓外关系与许可边界

- `hd2-bluecoin-case` 是独立产品仓，不是研究仓的分支或子模块。协议与历史来源主要参考作者的研究仓 [`hd2-signature-lab`](https://github.com/deepseekv41flash/hd2-signature-lab)（保持 MIT，研究边界不变）。产品仓以 `GPL-3.0-only` 发布；两仓许可证不同是有意的。
- `hd2-proxy-toolkit` 只是历史上 CRL/CDP 与 Schannel 经验的来源；本产品不 import、不调用它，也不需要它的文件。除非用户明确要求，不要为本产品去改研究仓或 toolkit。
- 本仓公开分发衍生二进制时须履行 GPLv3 的对应源码等义务；同时保留其中第三方组件（如 Python 运行时、`cryptography`、打包器）的许可声明。不要将游戏 exe、从游戏解出的真实 512 字节块或第三方闭源工具二进制打包进本仓。
- 对外发布边界：[evidence](evidence.md) 只公开聚合状态、活动 ID 和 `mixId × amount`；不公开活凭据、账号 ID、原文抓包、完整签名、keyblock 或私有报告。

## 2. 代码地图

入口：安装后的 `hd2-bluecoin` 或仓根运行 `python -m hd2bluecoin ...`，最终进入 `hd2bluecoin.cli:main`。

| 范围 | 位置 | 职责与关键点 |
|---|---|---|
| CLI | `hd2bluecoin/cli.py` | `capture` / `cleanup` / `redeem` 三个子命令；退出码 0 成功、1 运行失败、2 输入错误。`capture` 成功后只在最外层写 token 文件。 |
| 抓包编排 | `hd2bluecoin/capture.py` | `capture_token()`、`cleanup_stale_capture()`、`write_token_file()`；启动 CRL/中继、调用提权助手、等待 token、清理状态；状态目录默认 `%LOCALAPPDATA%\HD2BlueCoinCase\capture`（可由 `HD2_BLUECOIN_CAPTURE_DIR` 覆盖）。 |
| 证书 | `hd2bluecoin/certs.py` | `generate_capture_certs()` 生成一次性 RSA-2048 CA、leaf 与空 CRL；SAN 只有 API 主机；CA 私钥仅内存、不序列化。leaf 私钥/证书/CRL 写进私有状态目录，默认尝试私有权限；CRL 端口从 8080/18080/28080/38080/48080 中选。 |
| 中继与扫描 | `hd2bluecoin/proxy.py` | `TokenScanner`、`CRLServer`（`127.0.0.1`）、`CaptureProxyServer`（本机非回环 IPv4:443）。客户端侧用临时 leaf 终结 TLS，上游侧用系统默认信任独立验证真实 API；转发字节不改包；只从 UA 含 `Stingray` 的请求头窗口提取 `Authorization: session ...`，不落正文；SNI 仅允许固定 API 主机。 |
| 提权启动 | `hd2bluecoin/elevation.py` | 已在管理员中则直接子进程；否则 `ShellExecuteExW("runas", ...)`。注意：`_run_shell_execute_ex()` 自己把 `sys.executable` 设为 `lpFile`，传入的参数只能是助手模式参数，不能再塞一个 Python 可执行文件。 |
| 提权助手 | `hd2bluecoin/_privileged.py` | `arm` / `disarm`。校验状态路径、字段、主机、标记、摘要和证书路径均在私有抓包目录内；用系统 `certutil` 临时安装/移除 `LocalMachine\Root`，改 hosts 并立即回读验证。**只供提权入口调用。** |
| hosts | `hd2bluecoin/hostsfile.py` | 解码/编码保留原内容与换行，识别活动 API 映射（忽略注释等），只追加/移除带 `# hd2-bluecoin-case` 标记的行，不覆盖用户其他映射。 |
| 路径/常量 | `hd2bluecoin/paths.py`、`hd2bluecoin/constants.py` | API 主机、hosts 标记、每用户私有目录、默认 token 文件 `%LOCALAPPDATA%\HD2BlueCoinCase\session_token.txt`。 |
| 奖励客户端 | `hd2bluecoin/client.py` | `validate_run_inputs()`、`build_activity_request()`、`send_activity()`、`redeem()`。固定 host/path，legacy UA 与 `Key_ID: t8w6`，三个固定活动 ID；每请求新随机字段和当前微秒 `ct`；一次最多三条；不跟随重定向、忽略环境代理、使用默认 TLS 校验。 |
| 签名原语 | `hd2bluecoin/signing.py` | `custom_hash()`、`derive_k8()`、`xor_body()`、`compute_signature()`、`ct_now()`。来自研究仓结论的产品副本，改动前先对照研究仓规范和向量。 |
| 本机取块 | `hd2bluecoin/keyblock.py` | 从本机 `helldivers2.exe` 静态解析 PE32+、RVA→文件偏移并 XOR 解码 512 字节 legacy 块。硬编码布局针对 build 47662；自动从 Steam 注册表/库 VDF 找 exe，也支持 `--exe` / `HD2_EXE` / `--keyblock-file`。仓库不存真实块。 |
| 测试 | `tests/` | 57 项 unittest；当前全部离线，不访问真实网络、不弹真实 UAC、不改真实 hosts/证书存储。用 fake opener、回环 TLS 夹具、合成 PE 和临时目录。 |
| 发布前检查 | `tools/check_hygiene.py` | 扫描 git tracked 文本：凭据形状、UUID 字面量、机器路径、高熵文本、二进制等；可选 `--secrets` 读仓外私有 denylist。只是护栏，不证明无秘密。 |

运行依赖只有 Python `>=3.11` 和 `cryptography>=42`；其余是标准库。测试及当前功能面向 Windows 10/11 x64；`capture` 明确仅 Windows。

## 3. 当前使用方式

```powershell
git clone https://github.com/deepseekv41flash/hd2-bluecoin-case.git
Set-Location hd2-bluecoin-case
python -m pip install .

# 建议先退出正在运行的游戏，再 arm 并让程序请求 Steam 启动
python -m hd2bluecoin capture --launch-game --timeout 180

# 默认 dry-run：读取 token/取块/构造签名计划，但不发网络请求
python -m hd2bluecoin redeem --token-file "$env:LOCALAPPDATA\HD2BlueCoinCase\session_token.txt"

# 一次明确同意的真实发送：顺序最多 3 条 POST，不重试
python -m hd2bluecoin redeem --token-file "$env:LOCALAPPDATA\HD2BlueCoinCase\session_token.txt" --confirm-send --out <仓外私有报告.json>

# 中断或可疑残留时恢复；有 state 时可能再弹一次 UAC
python -m hd2bluecoin cleanup
```

- 默认 `capture` 输出到 `%LOCALAPPDATA%\HD2BlueCoinCase\session_token.txt`；`--out` 拒绝指向仓库/安装包树内。成功时终端只打印路径、长度 36 和 `sha256` 前 8 位，原值写私有文件。**CLI 不会用后自动删 token 文件**，实机或发布验证后要手动删除。
- 旧 keep-alive 连接不会热切到新 hosts。游戏已运行时，`capture` 很可能只看到新 TLS 连接建立而看不到 Stingray Authorization，最后超时并自动清理；实测已发生。正确流程是 armed 后重新启动/登录测试号。`--launch-game` 调用 `steam://rungameid/553850`；**这个参数分支没有单独作为实机验收步骤记录**，两次完整 live 的启动/重启由外部命令触发。GUI 把它做成主流程前必须先补测。
- `redeem` 默认 dry-run。`--confirm-send` 才发送；`--out` 报告虽不含原始 token、keyblock、Authorization 或响应正文，但**包含每次请求的 `X-Signature`、请求字段、`ct` 等带现场性的数据**，必须像私有日志一样保管，不应整份贴到 issue 或提交。公开记录只放汇总字段。
- 详细参数、失败分类、脱敏与实测表见 [README](../README.md) 和 [evidence](evidence.md)。

## 4. 抓包生命周期与不可破坏的不变量

### 4.1 生命周期

1. **清场与防冲突**：仅 Windows；timeout 限制 5..1800 秒。发现旧 `state.json` 先走 stale cleanup；没有 state 但 hosts 已有该 API 的活动映射则拒绝继续，避免覆盖未知工具/用户映射。cleanup 后检查真实公网 DNS、选择本机到真实 API 的非回环 IPv4 与空闲 loopback CRL 端口，再生成 CA/leaf/CRL。
2. **先写 state 再起服务**：state 记录主机、标记、监听 IP、路由到的 origin IP、证书路径、CA 指纹/摘要等。启动 loopback CRL 与 `<本机IP>:443` TLS 中继；启动失败则停已起服务并清理私有文件，此阶段尚未改 hosts。
3. **一次 UAC arm**：`_privileged` 验证 state；把 CA 安装到 `LocalMachine\Root`，备份 hosts 原字节，追加带标记的一行，并验证该 API 正好一条活动映射。若 arm 中途失败，会尝试按逆序回滚 hosts 与证书并返回失败报告。成功后 state 标为 `armed`；可选请求 Steam 启动。
4. **等待**：中继在客户端 TLS 明文中扫描请求头，只取 UA 含 `Stingray` 窗口中的 `Authorization: session <UUID>`，第一次有效值置事件并返回；扫描 tail 上限 8192 字节，不保存正文/请求文件。超时或 Ctrl+C 结束等待；Ctrl+C 时保留已拿到的 token 给清理阶段判断。
5. **先 hosts、再证书、最后停服务**：进入 `finally` 总是调用提权 disarm。助手先移除带标记行，回读确认既无标记也无任何该 API 活动映射；**只有确认 hosts 干净后才删临时根证书并验证不存在**。hosts 不干净时程序故意保留中继与 state，避免游戏访问被映射到无监听端口；此时抛错并不返回 token。hosts 已清但证书删除失败时停中继，但保留 state 并拒绝把已抓 token 交给上层，提示重试 cleanup。
6. **成功收尾**：hosts 干净、证书已移除后，停中继/CRL、删除 `certs/`、state、备份等私有文件；`capture_token()` 才把内存中的 token 返回 CLI。CLI 随后写私有 token 文件并显示脱敏摘要。任何清理未完成的路径都不会写新的 token 文件。

### 4.2 修改抓包前必须保持

- hosts 原始内容、编码和换行不可破坏；只触碰我们带标记那一行，不能清空其他映射。
- 真实 origin IPv4 必须在改 hosts **之前**解析；上游连接必须保留证书校验、SNI 为真实 API，不能为排障关闭校验或改成任意上游。
- CA 私钥只留内存，不写磁盘/日志/状态；不要把 CA 私钥序列化到 PEM 当成“方便调试”。
- 中继只服务固定 API 主机；只提取 session token，不保存请求/响应正文，不把它扩展成通用代理。
- **hosts 未验证干净绝不先停中继**；**清理未完成绝不把 captured token 返回为成功**。这两条是产品安全语义，比“进程一定要退出”更重要。
- 证书/状态/结果文件只能落在批准的私有抓包目录；`_privileged` 会核对路径、CA 摘要与 thumbprint。不要放宽到任意路径或接受调用者传入任意主机/标记。
- 不要与别的改 hosts/证书存储的代理、加速器、抓包工具并发运行。用户中断时优先让其 `cleanup`，不要建议在 armed 期间强杀进程。

## 5. 奖励客户端关键行为

- 固定配置在 `client.py`：API 主机来自 `constants.py`，路径 `/api/Operation/Mission/ActivityV2`；legacy UA、`Key_ID: t8w6` 和三个活动 ID `2140130854`、`170839374`、`1967761220`。`--ua` / `--key-id` / `--keyblock-file` 是高级覆盖，必须保持配套；不要让普通 GUI 暴露这些主路径选项。
- `keyblock.py` 的 `LEGACY_TABLE_RVA` / `LEGACY_XOR_KEY` 是 **build 47662 布局参数**，不是 512 字节内容。游戏更新后最可能先坏在这里；自动取块失败时要报可操作的“不支持/未映射”，不要静默使用旧块或回退到其他进程内存。
- 每个请求重新生成 `uniqueId`、`objectId`、UUIDv4 `missionId` 与当前 Unix 微秒 `ct`，并用该次 body/UA/ct/keyblock 重算 `X-Signature`；不得重放旧签名或缓存请求对象。
- 只有 HTTP 200 **且** 响应头 `HashStatus: SignatureValid` 才 `accepted`；`accepted` 且响应解析出非空 rewards 才 `rewarded`。顺序循环遇首个未 rewarded 立刻停，停止原因 `not_accepted` 或 `no_rewards`；成功之间默认 sleep 0.75 秒。最多三条、单 pass、不重试、不循环、无假 `/Mission/end`、无任意活动遍历、无并发。不要为“提高成功率”自动重试 401/422/超时，那会掩盖协议已变化/凭据失效，也扩大账号风险。
- 默认 HTTPS opener 使用系统信任校验、无环境代理、不跟随重定向。报告/错误字符串要持续脱敏 token；`send_activity` 内部结果含签名与请求字段，只有真正需要时才向外层暴露，公开日志只保留 `mixId`/`amount`。
- 奖励是服务端行为：同日不同次，中间活动返回过 `1+1`、`3+3`，更早还见过 `2+2`；不保证固定数量、重复领取上限、余额持久化或未来仍可用。版本说明与 UI 都不能承诺收益。

## 6. 已验证证据与未验证边界

**离线**：57 项 unittest 全过（本地与匿名公开克隆均验证过）。覆盖：签名合成向量、PE/RVA/XOR 取块与 Steam 路径、请求头/body/新随机字段/每请求新签名、gzip、仅保留奖励对的解析、首败即停、默认 dry-run、CLI 脱敏/退出码；CA/leaf/CRL 扩展与 SAN/CA 私钥不落盘；hosts 原文保留/增删/回滚；提权状态校验与清理顺序（mock certutil/系统路径）；真实回环 TLS 的双向转发逐字节一致与 token 只来自 Stingray 请求；`capture`/`cleanup` CLI 私有写入/拒绝仓内路径。测试不代替真实 Windows Schannel/UAC 验收。

**live（2026-12-29，自有测试号）**：

- 先验证旧连接场景：游戏已运行时 armed，新 TLS 连接建立但已认证轮询仍直连，超时后自动清理，`hosts_clean=True`、`cert_removed=True`、端口释放。这是已知运行边界，不是可忽略的偶发。
- 重新执行抓包并在 armed 后由外部命令结束旧进程、通过 Steam URI 重启游戏；新进程走内置中继，抓到 session token，随后独立核验 hosts 无映射、CA 不在根存储、443/8080 无监听、capture state/目录移除。
- 用内置抓包得到的 token 执行 `redeem --confirm-send`：退出 0、`ok=true`、3 条全 200/`SignatureValid`/有 rewards；奖励为第一项 `×10`、末项 `×100`、中间两项 `×3`（同日其他次为 `×1`）。原始 token 文件已删除，完整证据在 [evidence](evidence.md)。
- 抓包成功后停止中继时，运行中的游戏曾弹 Error 56。独立检查当时系统已恢复、API 可直连，用户随后观察连接自行恢复。Error 56 是通用传输错误：**可能**与中继关闭旧连接有关，也可能是上游/跨境链路偶发，不能凭该截图归因，也不是清理失败判据。产品措辞已改为先确认清理状态，再 Retry/稍等/重启；后续可研究连接排空，但当前未实现。

**尚未验证/不存在**：冻结 exe、任何 GUI、签名安装包/自动更新、干净无 Python 机器的安装体验、`--launch-game` 参数分支单列的 live、跨游戏更新兼容、长期稳定性、奖励持久化/余额/重复上限、完整实机错误矩阵。不要把 0.1.0 的 live 结果写成对未来的保证。

## 7. 产品化路线（下一会话的主要工作）

用户已明确易用性目标是“免费、易用、有人维护的替代品”。上一轮讨论给出的建议是 **做，但不要只给 CLI 套壳**：打包是必需，GUI 应是薄层；易用性来自把用户的决策压缩成“抓取 → 预演 → 确认一次”，并让失败可理解、可恢复。

### 阶段 A：先解决冻结后可用（最高优先）

建议先做 PyInstaller **onedir 便携 ZIP**（启动快、误报通常低于 onefile，不需要先写安装器），确认稳定后再决定是否附加 onefile。GUI 技术栈建议标准库 Tkinter/ttk，避免 Electron/WebView/重写；尽量不加新运行依赖。

冻结适配的硬问题：

1. **提权助手不能再用 `python -m` 逻辑。** 冻结后 `sys.executable` 是应用 exe，`run_privileged_helper()` 当前拼 `-m hd2bluecoin._privileged`，在 exe 上不成立。需要一个内部保留的助手模式（同一 exe 用私有参数/环境进入 `_privileged.main` 且不显示 GUI/控制台，或单独构建 helper）并同时支持“当前已管理员直接运行”和“普通权限 UAC runas”。不要因为 UAC 窗口或 stdout 隐藏就丢结果文件/退出码。
2. **资源与工作目录。** `elevation.py` / `cli.py` 通过 `__file__` 推仓根来决定 cwd 和“输出必须在仓外”。冻结后要明确稳定的安装目录、只读资源位置、可写私有目录；助手写入仍只能进 `capture_home()`，不要用 PyInstaller 临时解包目录存放 state/cert。必要时同时改 `paths.py`、helper 启动 cwd 和 `--out` 检查。
3. **打包内容与许可。** 包含 Python、`cryptography`（及其编译扩展）、Tk/ttk（若做 GUI）、LICENSE 和必要第三方声明；应用名/版本/图标/关于页。不要把测试夹具真实材料、token、denylist、私有日志或游戏块打进包。
4. **先在无 Python 的 Windows 10/11 x64 干净 VM 冒烟**：`--version`、dry-run、UAC 允许/取消、超时、Ctrl+C、cleanup、从不同 cwd 启动、非中文路径。真实抓包/发包只在自己的测试号且经用户授权时做。之后再做 Authenticode 签名与 SHA-256 发布；未签名 exe 修改 hosts/根存储尤其容易被 SmartScreen/安全软件拦截。

阶段验收：在没有 Python/Git 的机器上，从便携包能完成与当前 CLI 等价的受支持流程；UAC、超时、异常恢复都成功；不出现路径错误导致新写 token 文件失败或任其落进安装目录。

### 阶段 B：单窗口薄 GUI

目标流程：启动状态检查 → 主动作（抓取）→ 等待用户启动/重启并登录 → 成功与清理结果 → 预演 → 明确确认“发送一次（最多 3 条）” → 逐项结果。固定显示“清理残留”；高级参数/日志折叠到“诊断”。现有 CLI 保留给自动化、高级用户和测试。

- **状态与引导**：主界面只保留一个主动作，按状态推进；明确显示 UAC 会临时修改 hosts/根证书、哪一步需要重启游戏。armed 后若游戏已在运行，应引导先退出再启动/重新登录，不能让用户卡在旧 keep-alive 直到超时。不要主动强杀游戏进程。
- **推荐变化**：超时、端口、listen IP、exe 路径、token 路径都不放主页面；exe 自动定位失败、旧 build、端口占用给可执行的动作。中文人类可读错误 + 折叠诊断详情；可提供脱敏诊断导出，但默认去掉 token、`X-Signature`、请求字段、账号 ID、原始响应和 keyblock。
- **token 不交给用户管理**：抓取成功后进程内存已有 token；理想流程直接进入预演/确认页。若复用现有 `write_token_file`，文件名和目录由程序自管并在完成/退出时清除；界面只显示长度 36 + sha8。不要自动把 token 复制到剪贴板或放命令行参数。
- **不阻塞 UI、不破坏清理**：`capture_token()` / UAC / HTTP 必须从后台工作线程或工作进程调用并把状态送回 UI 线程，Tk 主循环不能阻塞。当前 `capture_token()` 只在等待循环捕获 Ctrl+C，没有通用取消回调/进度事件 API；**不要用强杀线程或 armed 期间直接杀进程来实现取消**。应先给核心加协作式取消/阶段进度/结构化结果，并保持第 4 节清理不变量；窗口关闭时若处于 armed/清理中，应阻止硬退出并走清理或保留可用清理提示。`cli.py` 现在是参数解析 + 打印，GUI 最好调用核心函数/新 service 层并保留日志回调，不要靠解析 stdout。
- **发送确认不是一次点击的默认动作**：抓取结果页到预演页自动即可，真正 `redeem` 前必须再有明确一次确认。显示“最多 3 条、顺序、首败/空 rewards 即停、不重试、奖励由服务器决定”。成功显示每活动是否 accepted/rewarded 与返回的数量；如果 `mixId` 没有可靠名称映射就只显示 ID/数量，不要编造奖励名。
- **测试**：为状态机/错误翻译/取消与清理编写 mock 测试；Tk 冒烟可手动。不要为了 UI 方便绕过 `_privileged` 校验或把整个应用改成管理员启动；主进程应保持普通权限，只对助手提权。

阶段验收：非技术用户无需编辑命令、无需找 token 路径即可完成一次流程；理解何时需要 UAC 与重启游戏；任何失败都能看到下一步与清理入口；原有 CLI 和 57+ 测试继续通过。

### 阶段 C：发布与持续维护

- **发布**：GitHub Releases 发带版本号的构建 + SHA-256 + 变更说明；建议代码签名。启动时更新检查应是“发现新版本”通知，不静默自更新或自动提权更新。GPLv3 下随二进制提供对应源码即可；免费不等于免维护成本。
- **回归**：每次改动运行 unittest、compileall、`tools/check_hygiene.py`、`git diff --check`；真实发布前在公开克隆/干净 VM 跑离线测试和冻结冒烟；只有需要证明抓包/服务端兼容时才做 live，使用自有测试号、每次最多一个 pass、事后删 token 与私有报告。
- **游戏更新触发点**：先查自动定位与 `extract_legacy_keyblock()`。build 47662 的 RVA 若变化，需要重新确定映射并加测试，不能只改常量不验证；若服务端不再接受 legacy UA/t8w6/该块，应停止发布并明确“不兼容”，不要靠反复发送探测。不要将真实块或提取教程写进公开 issue。
- **服务端变化触发点**：401 先查 token 是否过期/会话结束；422 `SignatureInvalid` 说明签名配置/材料/时钟/版本之一不匹配；404/限流/空 rewards 说明活动或风控变化。这些都应由 `redeem` 停手并保留证据；修复后先 dry-run/离线，再经授权做一次 live。不要加自动重试刷请求。
- **Windows/网络变化触发点**：CA/CRL 信任被 Schannel 拒绝、443 被占用、hosts 权限/编码异常、系统代理/加速器冲突；回环 TLS 测试只覆盖传输逻辑，最终需真实 Windows 实测。
- **安全维护**：`--out` 私有报告、tokens、capture state、日志都不应上传 GitHub；若疑似泄漏按 [SECURITY](../SECURITY.md) 轮换会话、移除文件并评估历史曝光，不要只“删 commit”就认为安全。Windows 上 `chmod` 只是有限尝试，token/leaf key 在用户私有目录是未加密文件，别宣称能防本机管理员或恶意软件。

## 8. 已知粗糙点与陷阱（交接时的诚实清单）

1. **`--launch-game` 分支未单独 live 验证。** 完整成功链用的是外部 Steam URI 重启；GUI 若把它做成主动作，先补测。
2. **arm 授权失败/无结果的保守清理可能留下中继。** 当前 `finally` 总是尝试 disarm；若第一次 UAC 取消后第二次清理提权也被取消/拿不到结果，代码会因无法验证而保留中继（即便 hosts 可能从未真正改过）。这是安全优先的已知粗糙点，不是已复现实机事故（成功 live 与首次超时都清理成功）。改进时要做成“基于可信证据的清理”，不要简单在捕获异常后先停中继。
3. **Error 56 不是清理健康指标。** 当前中继 `stop()` 会关闭活动连接，游戏可能短暂报错；上游也可能偶发。不要退回“一定是中继造成”的说法，也不要忽略用户实际连接状态。
4. **主流程对时间敏感。** 游戏先启动再抓包通常要等连接过期；server rewards 会变；活动可能下线；API/build 会变。产品易用性和维护提示都必须承认这些边界。
5. **`--out` 报告的“脱敏”仅指凭据/正文层面。** 里面的 `X-Signature`、请求字段、`ct` 是实机现场数据，不要误当可公开日志。
6. **原始 token 文件默认保留。** 当前 CLI 成功后不会自动删除；只有 live 验证人工删过。GUI 的产品化需处理生命周期，或在 README 更醒目标注。
7. **文档已有小历史/占位遗留。** `client.read_session_token()` 的错误文案还提到研究仓的 `capture/extract_session_token.py`，现在产品已自带 `capture`；可留待后续 UX/文案整理。README 明说当前“不包含 GUI”。做了冻结/GUI 后要同步更新 README、evidence、版本号、测试计数与这份交接档。

## 9. 接手 runbook

```powershell
git clone https://github.com/deepseekv41flash/hd2-bluecoin-case.git
Set-Location hd2-bluecoin-case
python -m pip install .
python -m unittest discover -s tests -v            # 基线应为 57 项全过
python -m compileall -q hd2bluecoin tests tools
python tools/check_hygiene.py --repo .
git diff --check
```

本次交接提交时 tracked 文件为 32 个；新增代码/测试/文档后这两个计数应随实际更新。`--secrets` 可在本地加一份仓外私有 denylist 做更严格扫描，绝不能提交 denylist 或其匹配到的值。

只读系统清理核查（PowerShell；不要为诊断随意改系统）：

```powershell
Select-String -Path "$env:SystemRoot\System32\drivers\etc\hosts" -Pattern 'hd2-bluecoin-case|api\.live\.prod\.thehelldiversgame\.com'
Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in 443,8080,18080,28080,38080,48080 }
Test-Path "$env:LOCALAPPDATA\HD2BlueCoinCase\capture"
Get-ChildItem Cert:\LocalMachine\Root | Where-Object { $_.Subject -match 'HD2 BlueCoin Case Local Capture CA' }
```

期望在已清理状态：hosts 无相关匹配（Select-String 无输出）；443 与 CRL 候选端口无本产品监听；capture 目录不存在或为空；根存储无该临时 CA。若确实存在活动抓取，不要突然删除文件/终止中继，按 [SECURITY](../SECURITY.md) 引导 `cleanup` 或手动恢复顺序。当前快照在 live 后已确认这些遗留不存在，原始 token 文件已删除。

建议新会话第一句就声明：先读 `docs/HANDOFF.md`，再做阶段 A 的冻结适配；不要直接做 GUI 壳而忽略提权助手、取消/清理和旧连接流程；不要未经授权发 live 请求。

## 10. 下一步清单

- [ ] 创建冻结打包入口，处理 `sys.executable`/helper 模式、资源路径、Tk 与 `cryptography` 打包。
- [ ] 产出 Windows x64 onedir 便携包与构建脚本，在无 Python 的干净 VM 完成非 live 冒烟。
- [ ] 为 `capture_token` 增加协作式取消/进度/结构化错误，保持“先 hosts、再证书、最后停服务”的清理语义。
- [ ] 实现 Tkinter/ttk 单窗口最小流程与清理/诊断入口；同步文档。
- [ ] 在自有测试号且获授权时，补测 `--launch-game`/GUI 主动作与冻结 exe 的完整链，清理并删除原始 token。
- [ ] 发布带版本/哈希的签名构建，建立更新提示、CI、兼容检查和 issue 脱敏流程。

完成这些后，本工具才更接近“免费、易用、有人维护的替代品”；当前它只是**一个已验证、可运行的免费开源 CLI 内核**。
