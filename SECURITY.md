# 安全与秘密处置

## 账号风险

本仓会把真实的奖励活动请求发送到生产游戏 API。作者仅在**自有测试账号**上验证，不要把本工具用于主号、他人账号、共享账号或任何非测试环境。可能后果包括封禁、奖励回收、风控标记或其他服务端处置，作者不作任何账号安全或收益保证。

## 内置抓包的系统权限与恢复

`python -m hd2bluecoin capture` 或 GUI 的“开始抓取会话”会在启动任何非回环监听**之前**请求一次 UAC，由受限的提权助手按顺序：

- 仅当自身是冻结产品 exe 时，为**该 exe 的绝对路径**添加一条最小 Windows 防火墙入站放行规则：入站、TCP 本地端口 443、`Profile Any`、动作 Allow、已启用；显示名 `HD2 BlueCoin Case Capture Relay <路径哈希>`，组 `HD2 BlueCoin Case`。源码模式跳过，绝不为通用 `python.exe` 添加规则。显示名/程序路径来自助手自身的已解析 `sys.executable`，不接受 state 或命令行传入任意程序；脚本先移除同名旧规则再创建并校验程序与端口；助手 arm 失败回滚时也会尽力删除本次新增规则。
- 把该次抓包临时生成的 CA 证书加入 `LocalMachine\Root`；
- 在系统 hosts 末尾追加一行带唯一标记 `# hd2-bluecoin-case` 的映射；
- 成功后普通用户进程才监听本机非回环 IPv4:443 与 `127.0.0.1` 上的临时 CRL 端口，并临时终结该 API 域名的 TLS 以读取请求头里的 session UUID。若 arm 后本地服务启动失败，仍走提权 `disarm` 还原 hosts 与 CA。

**防火墙规则是有意持久保留的授权**（不是临时 hosts/CA 的一部分）：删除动作发生在排空中继之前，早删可能再次触发询问或影响在途连接。规则只覆盖该 exe 的入站 TCP 443，等价于用户点过一次 Allow；CLI 与 GUI 是不同 exe，各目录解压也各有一条规则，`cleanup` 不删除旧规则。管理员可按需清理本产品组：`Get-NetFirewallRule -Group 'HD2 BlueCoin Case' | Remove-NetFirewallRule`。它不会删除 Windows 为其他程序或旧路径自动生成的规则，也不保证绕过组织策略或第三方防火墙。

正常成功、超时或失败时，产品先移除并验证 hosts 映射，再移除 CA 信任，最后才停中继。0.3.0 起中继停止前会先关闭监听，让现有游戏连接在 180 秒宽限期内继续转发（实测 10 秒、60 秒仍不足以稳定覆盖游戏启动/登录；宽限上限 300 秒）；到期后向游戏/上游发 TLS `close_notify` 有界收尾，仍未结束的连接才强制回收，避免抓包收尾直接切断游戏连接。**不要在 armed 状态强杀进程或断电**：如果恢复未验证，产品会故意保留中继以避免该 API 域名被 hosts 指到无监听端口。遇到中断或残留，请运行 `python -m hd2bluecoin cleanup`；若状态已丢失，需以管理员手动删除 hosts 中含 `# hd2-bluecoin-case` 的行与受信任根存储中主题为 `HD2 BlueCoin Case Local Capture CA` 的证书。不要在抓包期间运行其他会改 hosts/证书存储的工具。

抓包会看到经本机中继的该 API 流量请求头；实现只提取 `Authorization: session <UUID>`，不记录请求/响应正文、不代理其他域名。抓包状态、临时证书私钥与捕获的 token 都位于用户私有目录/仓外，不应复制进仓库或公开日志。live 验证结束后应删除捕获的 token 文件。

**GUI 的会话生命周期**：默认把抓取得到的 token 只留在进程内存，不写入明文 token 文件、不显示原值、不放入剪贴板或命令行。只有用户在开始页**显式勾选**“抓取成功后加密保存 token 到本地”时，抓到并校验后的 token 才额外用 Windows DPAPI（当前用户范围）加密写入 `%LOCALAPPDATA%\HD2BlueCoinCase\session_vault.dat`；复选框默认关闭，返回开始页重置为关闭。预演页从单选下拉框选择一种奖励 mixId（默认 `2254107389` 超级货币），可选 1–20 轮及默认 `steady` 或 `burst` 模式；发送中可停止，单轮429冷却时也可停止。点击“完成”、开始新一轮或关闭窗口会清除内存中的 token 与签名材料；**已显式保存的加密保险库不会随完成/关窗自动删除**，需用 `token delete` 或手动删除保险库文件。界面/诊断只显示长度与 sha8，不显示token或密文。

**清理未完成时的保护**：GUI 在 hosts 未验证干净时会让中继继续运行，并阻止直接关闭窗口（关闭会先请求取消/清理）；请使用始终可见的“清理残留”并等待验证结果。源码与冻结 exe 使用同一套 `_privileged` 校验；冻结版通过 `--internal-privileged-helper` 让同一个 exe 重新进入助手模式，不通过命令行传入任意主机、路径或证书。0.2.0 起，只有确认 UAC 根本没启动（`ElevationNotStarted`）且独立复核 hosts 仍干净时，才跳过多余的第二次清理 UAC；其他授权失败仍按保守清理处理。

**GUI 诊断导出**：默认只导出白名单字段与经清洗的日志（版本、状态、阶段事件、HTTP 状态、`HashStatus`、accepted/rewarded、`mixId`/`amount`、错误字段、脱敏消息）；不含 token、`X-Signature`、请求字段/body、响应正文、账号 ID 或 keyblock，并把外网 IP 与用户目录替换为占位符。它仍是本机故障诊断数据，分享前请确认没有你不愿公开的环境信息。

**仅构建验证用的自动自测钩子**：`HD2_BLUECOIN_GUI_LIVE_TEST_FILE` 被设置时，GUI 会加载 `hd2bluecoin.gui_live_test.LiveTestController`，自动调用“开始抓取/打开游戏/确认发送/完成”等同一批处理函数、自动把确认对话框答复为“是”，并在 armed 阶段等待外部 gate 文件（外部 runner 借此关闭旧游戏）。它会真实抓取会话并按确认计划真实发送奖励请求（默认 1 轮；维护者可用 `HD2_BLUECOIN_GUI_LIVE_PASSES` / `HD2_BLUECOIN_GUI_LIVE_PASS_INTERVAL` 设置多轮）；只在实机验证时由维护者使用。普通用户绝不要设置这些变量；默认启动不会导入/启用它。自测控制器写出的状态 JSON 只含 `token_sha8`、清理/排空布尔值与 `sanitize_report()` 白名单字段，不含 token、签名或请求字段。

## 秘密边界

不要提交、粘贴或上传：

- 当前会话 token / 原始 `Authorization: session <UUID>`；
- 原始抓包、带账号 ID 的响应（例如 `platformAccountId`）、Steam ID、好友码、票据；
- 从 exe 解出的 512 字节块及其文件、完整哈希；
- 内置抓包生成的 CA/leaf 私钥、私有运行状态、私有研究材料或未脱敏运行报告。

本仓源码不含生产 512 字节块；默认在运行时从你自己安装的 `helldivers2.exe` 静态解码，不写回仓库。`redeem` 默认 dry-run 不发送奖励；`--confirm-send` 才会发送每条活动请求。token 只从你指定的私有文件（`--token-file`）或**显式保存**的DPAPI加密保险库（`--saved-token`）读取，程序输出/脱敏报告仅保留掩码与摘要，不保存响应正文。`capture --out` 总是写你指定的明文私有文件；`--save-token`/`token save`是额外的加密保险库副本，不代替/不自动删除原明文文件。

`--out` 报告虽然脱敏（不含token/Authorization/keyblock/响应正文），但仍含 `X-Signature`、`ct`、请求字段等现场数据，按私有日志保管并放仓外私有目录。CLI 用完后请删除私有明文 token 文件并退出测试号会话；如显式保存过保险库，另用 `token delete` 或删除保险库文件。GUI 默认不写token文件，显式勾选时才保存DPAPI密文。`.gitignore` 仅辅助，不是秘密保护证明；[`tools/check_hygiene.py`](tools/check_hygiene.py) 可在提交前做结构检查和可选本地 denylist。


**限流与重复发送边界**：`--confirm-send` 后默认只跑一轮；每轮由 `--mix-id`（CLI）或 GUI 单选下拉框指定一个奖励 mixId，仅发送其映射活动的一条签名 POST，默认 `2254107389`（超级货币）。显式 `--passes 1..20`/GUI 轮数；默认 `steady` 的 `--pass-interval 0..300`（默认25秒）低于默认会提示风险。可选 `burst`：`--batch-size`（默认8，1–20）轮无批内停顿连续发送，每个满批后且后面仍有轮次时等 `--batch-cooldown`（默认65秒，0–300），最后一批不等；仅支持单活动。**只有 HTTP 429** 是可恢复限流：默认等 `--rate-limit-cooldown` 65秒后以全新随机字段和签名重试同一待完成轮，整次运行最多完成 `--max-rate-limit-retries` 3次等待（0–10，默认3；0=立即停），预算共享且用尽后停止。等待使用可取消等待，GUI/CLI取消后不再重试。其他空奖励、非200、非 `SignatureValid` 或网络错误均立即停止，不重试、不并发；没有无限循环。自有测试号固定单活动顺序实测：初始连续9条成功后第10条429；等75秒后又9条成功、第10条再429；主动每批9条、批间75秒连续3批27/27全成功无429。最短恢复实测：完整9条后37.8秒仍429，38.72秒可再次成功但只恢复2条；等58秒、59秒恢复完整9条，符合约一分钟滑动窗口逐条释放；9是失败边界并非安全配额，单账号单token无并发且长期行为未知。默认65秒/8条是基于上述观测留余量，**本版新策略未实机验证**；不允许把默认值解释为服务端永久保证。

**可选 DPAPI token 保险库的边界**：仅显式 opt-in（GUI复选框默认关；CLI `capture --save-token` / `token save --token-file`）。Windows DPAPI 以当前登录用户的密钥保护密文；其他Windows用户/只拿到文件的离线复制者通常不能直接解密，但**同一登录用户下运行的恶意软件、已控制桌面的攻击者、调试/内存抓取、你主动提供token或管理员级攻击不在防护范围**。密文不提供服务端吊销，也不会随程序关闭而失效；新登录会使旧会话失效。文件仅含版本、保护类型、保存时间、token的sha8与密文blob，无明文token；原子覆盖写入，读取时校验格式/认证解密/摘要，错误信息不回显token。保险库不防范文件删除/拒绝服务；正常清理可重新抓取覆盖或`token delete`。关闭游戏不能吊销token（历史实测同前），请避免把保险库/明文token文件留给不受信任的同用户程序。

## 便携包、签名与更新

- **当前预发布版 [v0.5.0-alpha.1](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.1)**：在单奖励与关闭游戏提示基础上加入HTTP429有界等待重试、`steady`/`burst`发送模式和显式DPAPI保险库、只读探活复用。已通过182项离线测试、真实DPAPI临时路径往返、干净树冻结构建与离线冒烟；**尚未用真实账号token对线上探活或新发送策略做产品级live**。GitHub Release提供合并便携包、CLI-only、GUI-only与`SHA256SUMS.txt`；说明见[`docs/releases/v0.5.0-alpha.1.md`](docs/releases/v0.5.0-alpha.1.md)。这些PyInstaller onedir包**未签名**，无自动更新或更新提示；只从本仓库Releases或可信构建获取，并核对`SHA256SUMS.txt`/`Get-FileHash`。
- **token 不能靠关闭游戏吊销（安全边界）**：历史研究在测试号实测，关闭/强杀游戏后旧token仍有效；建立新登录会话后旧token返回401。关闭游戏只是结束本地连接与任务，不是服务端注销；GUI默认内存会话在“完成”/关窗时清除，显式DPAPI保险库会保留到删除/覆盖，CLI私有明文token文件用后须自行删除。怀疑泄露时，应重新登录建立新会话使旧token失效；发送前不要重新登录，否则需重新抓取。新版本保存的token也可先用`token probe`/GUI探活确认；`invalid`（401/403）或`unknown`（429/网络/意外状态等）都不会自动发送奖励。该结论来自2026-12-13历史实测，服务器策略可能变化。
- **历史预发布版 [v0.3.0-rc.2](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.3.0-rc.2)** 保留可下载：它是防火墙修复的 rc 构建，合并包与当时 live 验证 ZIP 相同；其旧版每轮三活动/60条实测属于历史行为，不是 alpha 单奖励机制的实测。rc.2 的说明见 [`docs/releases/v0.3.0-rc.2.md`](docs/releases/v0.3.0-rc.2.md)。
- 便携包内的第三方组件与许可原文见 `THIRD_PARTY_NOTICES.txt` 与 `licenses/`；`BUILD_INFO.txt` 记录版本、提交与构建环境。不要打包游戏 exe、真实 512 字节块、token、私有报告或 denylist；对应源码须按 GPLv3 随分发提供。
- 便携版 CLI 的 `capture --out` 同样拒绝写入解压后的安装目录与 `_internal` 资源目录；只允许写到用户选定的安装树之外的位置。

## 如果你误提交了活凭据

1. 先登出/关闭测试号会话以轮换会话 token；若涉及其他真正的密码或证书密钥，按来源立即撤销/轮换。
2. 从工作树移除原始文件；即使重写 Git 历史或删除仓库，已经公开的分发/缓存也可能残留，泄漏的凭据应视为已泄露。
3. 不要在公开 issue 中贴原值或要求“删掉就行”。使用 GitHub Security 私密渠道（若可用）或最小化通知维护者；公开问题只描述文件路径/提交范围与已做的凭据轮换。

## 代码边界

发送器忽略环境代理、使用默认TLS校验、不跟随重定向、默认单轮；只有显式请求才在同一token上顺序重复1–20轮，每轮只发所选mixId对应的一个活动的一条请求。默认`steady`轮间冷却25秒；可选`burst`每批最多8条（1–20可调）、批后65秒（0–300可调），最后一批不等。只有HTTP429按默认65秒冷却、整次运行最多3次等待的预算重试待完成轮；`--max-rate-limit-retries 0`恢复遇429即停，非429/空奖励/失败/网络错从不重试、不并发。复用保险库时在发奖励前另发一条固定host/path的签名只读GET `/api/FriendsV2/FriendCode`作为探活，只保留状态/sha8/耗时等，不保存响应正文；该探活不替代游戏签名块仍是本机所需的条件。`send_activity`只POST固定host/path，不读取进程、不写游戏文件。它不能防御本机已被恶意软件控制的环境、你主动泄露token、或服务端自身变更。请只运行你能够审计的源码版本；发现绕过边界或泄露凭据的问题请按上述私密渠道报告。
