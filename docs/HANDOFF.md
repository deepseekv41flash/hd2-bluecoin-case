# 开发与维护交接档

> **快照日期**：2026-12-29（Asia/Hong_Kong）
>
> **仓库**：<https://github.com/deepseekv41flash/hd2-bluecoin-case>，默认分支 `main`，PUBLIC，`GPL-3.0-only`
>
> **功能基线提交**：`717da121094cd3ad1e4e47615bcded1fefd92cc0`（`feat: add portable bundle and thin Tk GUI`）；后续 `e0d451f92f3481e68267b9543a9531953ad3b89f` 仅修正 CI 下 Windows 8.3 短路径的单元测试断言，无功能改动；本交接档在功能提交之后单独维护
>
> **版本与形态**：`0.2.0-alpha.1`，Python 3.11+ / Windows CLI + Tkinter/ttk 单窗口 GUI + PyInstaller onedir 便携包（本地构建）。**尚未代码签名、尚未发布 GitHub Release、尚无自动更新**

这份文档给下一会话或下一位维护者直接接手用。聊天记录不是前提；先读本文，再按需查 [README](../README.md)、[SECURITY](../SECURITY.md)、[evidence](evidence.md)、[CHANGELOG](../CHANGELOG.md) 和源码。

## 0. 接手摘要

- **已经完成什么**：
  - 0.1.0 的内置抓包与三活动一次性 `redeem` CLI 内核（0.1.0 实机成功记录在 evidence；该次早于本版编排改动）。
  - 0.2.0-alpha.1 新增：PyInstaller **onedir 便携包**（console CLI `hd2-bluecoin.exe` + windowed GUI `HD2 BlueCoin Case.exe` 共用 `_internal/`）、**Tkinter/ttk 单窗口 GUI**、冻结 exe 的同 exe 提权助手内部模式、`runtime` 路径保护、**抓包协作式取消/进度事件/结构化错误**、同进程清理失败后停止保留中继、UAC 未启动且 hosts 仍干净时跳过多余 UAC。
  - 95 项离线 unittest 全过；`tools/build_portable.py` 一次完成版本检查、测试、PyInstaller 构建、许可声明、冻结离线冒烟、ZIP、SHA-256 与解压后冒烟（本轮已在本地跑通，ZIP 约 17 MiB）。
- **验证到哪一步**：
  - 本轮**没有**执行 live 抓包/真实发送/真实 UAC；冻结包与 GUI 仅有离线冒烟与 mock 流程测试。0.1.0 的“内置抓包 → 自动清理 → 3 条 POST 全部 200/`SignatureValid`/rewards”是上一版 CLI 的实机结果，不能替代对当前冻结版/GUI 的验收。
  - 便携包目前是本地 `dist/` 产物（被 `.gitignore` 忽略），未签字、未发布 Releases；`BUILD_INFO.txt` 标记 `code_signing: unsigned`、`live_validated: no`。
- **用户接下来的目标**：仍是“免费、易用、有人维护的替代品”。第一阶段（便携与薄 GUI）已做成离线可运行形态；剩下的是**自有测试号上的受控实机验收、无 Python 干净 VM 手工冒烟、Authenticode 签名与带哈希的发布、更新提示/兼容检查/CI 维护流程**。
- **接手后不要先做的事**：不要为提高收益增加活动、循环、重试或自动发包；不要重写已实测的签名/抓包核心；不要把真实 token、keyblock、`--out` 报告、实机签名或账号字段提交/贴出；不要在未获用户明确授权时对真实账号运行 live。不要把离线冒烟或 mock 测试写成“冻结版/GUI 实机通过”。

## 1. 仓外关系与许可边界

- `hd2-bluecoin-case` 是独立产品仓，不是研究仓的分支或子模块。协议与历史来源主要参考作者的研究仓 [`hd2-signature-lab`](https://github.com/deepseekv41flash/hd2-signature-lab)（保持 MIT，研究边界不变）。产品仓以 `GPL-3.0-only` 发布；两仓许可证不同是有意的。
- `hd2-proxy-toolkit` 只是历史上 CRL/CDP 与 Schannel 经验的来源；本产品不 import、不调用它，也不需要它的文件。除非用户明确要求，不要为本产品去改研究仓或 toolkit。
- 本仓公开分发衍生二进制时须履行 GPLv3 的对应源码等义务；便携包内的第三方声明由 `tools/build_portable.py` 在构建时生成到 `THIRD_PARTY_NOTICES.txt` 与 `licenses/`（Python/TclTk/cryptography/cffi/bcrypt/pycparser/PyInstaller 等）。不要把游戏 exe、真实 512 字节块、第三方闭源工具二进制或私有材料打包进本仓。
- 对外发布边界：[evidence](evidence.md) 只公开聚合状态、活动 ID 和 `mixId × amount`；不公开活凭据、账号 ID、原文抓包、完整签名、keyblock 或私有报告。

## 2. 代码地图

入口：安装后的 `hd2-bluecoin` / `hd2-bluecoin-gui`，或仓根 `python -m hd2bluecoin ...` / `python -m hd2bluecoin.gui`；冻结包是 `hd2-bluecoin.exe` / `HD2 BlueCoin Case.exe`。最终都进入 `hd2bluecoin.cli:main` 或 `hd2bluecoin.gui:main`。

| 范围 | 位置 | 职责与关键点 |
|---|---|---|
| CLI | `hd2bluecoin/cli.py` | `capture` / `cleanup` / `redeem` 三个子命令；退出码 0 成功、1 运行失败、2 输入错误。`main()` 开头先检查私有提权助手参数，再做 argparse。`capture --out` 用 `runtime.is_protected_path()` 拒绝仓库/冻结安装树。 |
| 冻结运行时 | `hd2bluecoin/runtime.py` | `is_frozen()`、`resource_root()`（frozen `_MEIPASS` / 源码仓根）、`install_dir()`（frozen exe 目录 / 源码仓根）、`protected_roots()`、`is_protected_path()`；`HELPER_FLAG = "--internal-privileged-helper"`。不要再用 `__file__` 推冻结后的可写位置。 |
| 冻结入口 | `packaging/cli_entry.py`、`packaging/gui_entry.py` | PyInstaller 入口。`gui_entry` 先把 windowed 构建下为 `None` 的 stdout/stderr 指向 `os.devnull`，再检查 helper 参数，最后导入 GUI；不会为 helper 显示窗口或 GUI。 |
| 抓包编排 | `hd2bluecoin/capture.py` | `capture_session()`（结构化结果/进度/协作取消）、`capture_token()` 兼容包装、`cleanup_stale_capture()`、`write_token_file()`；`CaptureError` 结构化字段与错误码；`CaptureEvent`/`CaptureResult`。同进程保留服务登记与停止。状态目录默认 `%LOCALAPPDATA%\HD2BlueCoinCase\capture`（可由 `HD2_BLUECOIN_CAPTURE_DIR` 覆盖）。 |
| 证书 | `hd2bluecoin/certs.py` | 一次性 RSA-2048 CA、leaf 与空 CRL；SAN 只有 API 主机；CA 私钥仅内存、不序列化。leaf 私钥/证书/CRL 写进私有状态目录；CRL 端口从 8080/18080/28080/38080/48080 中选。无改动。 |
| 中继与扫描 | `hd2bluecoin/proxy.py` | `TokenScanner`、`CRLServer`（`127.0.0.1`）、`CaptureProxyServer`（本机非回环 IPv4:443）。上游独立校验证书；转发字节不改包；只从 UA 含 `Stingray` 的请求头窗口提取 session UUID，不落正文。无改动。 |
| 提权启动 | `hd2bluecoin/elevation.py` | `build_helper_args()`：源码模式 `-m hd2bluecoin._privileged`，frozen 模式同 exe + `HELPER_FLAG`；管理员直连与 `ShellExecuteExW("runas")` 均用同一组参数。`ElevationNotStarted` 表示进程从未创建（UAC 取消、启动失败、admin 子进程 OSError）。注意 `_run_shell_execute_ex()` 自己把 `sys.executable` 设为 `lpFile`，传入参数只能是助手参数。 |
| 提权助手 | `hd2bluecoin/_privileged.py` | `arm`/`disarm`；`maybe_run_helper()` 仅在私有首参数匹配时转 `main()`；校验状态路径、字段、主机、标记、摘要与证书路径均在私有抓包目录内；用系统 `certutil` 安装/移除 `LocalMachine\Root`，改 hosts 并回读验证。只有提权入口/内部派发会调用。 |
| hosts | `hd2bluecoin/hostsfile.py` | 原字节保留/换行保留；只增删带 `# hd2-bluecoin-case` 的行；忽略注释识别活动映射。无改动。 |
| 路径/常量 | `hd2bluecoin/paths.py`、`hd2bluecoin/constants.py` | API 主机、hosts 标记、每用户私有目录、默认 token 文件。无改动。 |
| 奖励客户端 | `hd2bluecoin/client.py` | `validate_run_inputs()`、`build_activity_request()`、`send_activity()`、`redeem()`；固定 host/path、legacy UA、`Key_ID: t8w6`、三个固定活动；每请求新随机字段与当前微秒 `ct`；最多三条、单 pass、不重试；不跟随重定向、忽略环境代理、默认 TLS 校验。唯一文案更新：token 文件提示不再引用研究仓旧脚本。 |
| 签名原语 | `hd2bluecoin/signing.py` | `custom_hash/derive_k8/xor_body/compute_signature/ct_now`，与 0.1.0 相同。改动前对照研究仓规范和向量。 |
| 本机取块 | `hd2bluecoin/keyblock.py` | 静态解析 PE32+、RVA→文件偏移并 XOR 解码 512 字节 legacy 块；硬编码布局针对 build 47662；自动从 Steam 注册表/库 VDF 找 exe，也支持 `--exe`/`HD2_EXE`/`--keyblock-file`。仓库不存真实块。无改动。 |
| GUI | `hd2bluecoin/gui.py` | `BlueCoinApp`（Tk 主线程）与后台 worker（`queue` 回传）。阶段包括状态检查、抓取/UAC/armed/取消、系统恢复、预览读取、预览、二次确认发送、结果表、capture/plan/cleanup/send 错误页、清理中/清理失败；固定“清理残留”和可展开诊断。窗口关闭时若 busy 先取消/等待，unclean 时先清理，清理失败则保持窗口。token/keyblock/report 只在内存，`_destroy_window()`、`_reset_to_start()`、`_clear_secrets()` 清除。 |
| GUI 模型 | `hd2bluecoin/gui_model.py` | 无 Tk 逻辑：`inspect_system_status()`（只读 state/hosts/certutil Root 扫描）、`detect_capture_ca()`、`load_signing_material()`、`request_steam_launch()`、错误码→动作文案、`activity_failure_hint()`、`describe_stopped_reason()`、`sanitize_report()`、`scrub_text()`、`build_diagnostics()`。 |
| 打包 spec | `packaging/hd2-bluecoin.spec` | 两个 `Analysis/PYZ/EXE`（CLI 排除 tkinter；GUI windowed 并收集 Tk/tkinter；共用 `_internal`）加一个 `COLLECT`，产物 `dist/HD2 BlueCoin Case/`。build 脚本先生成 `build/hd2bluecoin.ico`，spec 存在时作为图标与 GUI 数据。 |
| 构建/冒烟 | `tools/build_portable.py` | 版本一致性（`__init__.py` vs `pyproject.toml`）→ `unittest`（默认跑）→ 生成图标 → PyInstaller → 复制文档/GPL/第三方声明/BUILD_INFO → 冻结离线冒烟 → ZIP → SHA256SUMS → 解压后冒烟。可 `--skip-tests` / `--no-smoke`；不访问真实网络、不运行 capture/redeem/UAC。 |
| 便携说明 | `packaging/PORTABLE_README.txt` | 包内快速开始、风险、GUI/CLI 流程、许可提示。 |
| 测试 | `tests/` | 95 项离线 unittest：原有 57 + 冻结运行时/助手 5 + 抓包核心 11 + GUI 模型 17 + GUI mock 流程 5 = 95。GUI 流程测试用 Tk `withdraw()`，无显示环境自动 skip。 |
| 发布前检查 | `tools/check_hygiene.py`、`.github/workflows/ci.yml` | hygiene 扫描 git tracked 文本（凭据形状、UUID 字面量、机器路径、高熵、二进制等；可选 `--secrets` 读仓外 denylist）；CI 在 windows-latest 跑 install、unittest -v、compileall、hygiene、`git diff --check`。 |

运行依赖只有 Python `>=3.11` 和 `cryptography>=42`；其余是标准库（GUI 用 Tkinter/Ttk，Windows CPython 自带）。构建额外依赖 `[build] = ["pyinstaller>=6.16"]`。所有测试/当前功能面向 Windows 10/11 x64；`capture` 与 GUI 明确仅 Windows。

## 3. 当前使用方式

### 3.1 便携包（推荐普通用户；当前离线构建）

```powershell
python -m pip install ".[build]"
python tools/build_portable.py
# 产物：dist\HD2 BlueCoin Case\、dist\hd2-bluecoin-case-0.2.0-alpha.1-windows-x64-portable.zip、dist\SHA256SUMS.txt
```

- 解压 ZIP → 双击 `HD2 BlueCoin Case.exe`；或运行同目录 `hd2-bluecoin.exe` 做 CLI。必须保留整个文件夹（含 `_internal/`），不能只复制 exe。
- GUI 流程：状态卡检查遗留 state/hosts 冲突/临时 CA → “开始抓取会话”（UAC）→ 等“已就绪”后按提示完全退出游戏、点“打开游戏（Steam）”或自行重启并登录测试号 → 自动恢复 hosts→CA→中继并进入预演 → “确认发送一次（最多 3 条）” → 默认“否”的二次确认 → 逐项结果 → “完成”清内存会话。固定底部“清理残留”和诊断/保存脱敏诊断。
- 便携包当前**未签名、未发布到 Releases**；本轮只在本地 `dist/` 生成（被 `.gitignore` 忽略）。SmartScreen 可能拦未签名 exe；核对 SHA256SUMS。

### 3.2 源码 / CLI

```powershell
python -m pip install .
python -m hd2bluecoin capture --out "$env:LOCALAPPDATA\HD2BlueCoinCase\session_token.txt" --launch-game --timeout 180
python -m hd2bluecoin redeem --token-file "$env:LOCALAPPDATA\HD2BlueCoinCase\session_token.txt"
python -m hd2bluecoin redeem --token-file "$env:LOCALAPPDATA\HD2BlueCoinCase\session_token.txt" --confirm-send --out <仓外私有报告.json>
python -m hd2bluecoin cleanup
# GUI 源码入口：python -m hd2bluecoin.gui（或安装后的 hd2-bluecoin-gui）
```

- 默认 `capture` 输出到 `%LOCALAPPDATA%\HD2BlueCoinCase\session_token.txt`；`--out` 拒绝仓库/冻结安装树（含 `_internal`）。成功时终端只打印路径、长度 36 和 sha8，原值写私有文件。**CLI 不会用后自动删 token 文件**；实机或发布验证后手动删除。GUI 不写 token 文件（只内存）。
- 旧 keep-alive 连接不会热切到新 hosts。游戏已运行时 `capture` 很可能超时并自动清理（已知边界）。正确流程是 armed 后重新启动/登录测试号。`--launch-game` 与 GUI 的“打开游戏（Steam）”同用 `steam://rungameid/553850`；**两者仍未单独实机验收**。
- `redeem` 默认 dry-run；`--confirm-send` 才发送；`--out` 报告含 `X-Signature`、请求字段、`ct` 等现场性数据，按私有日志保管，不贴 issue/提交。
- GUI 可展开“诊断”并保存脱敏 JSON（白名单 + scrub：token/UUID/Authorization/外网 IP/用户目录；不含签名/请求字段/响应正文/账号 ID/keyblock）。`gui.main()` 读取测试环境变量 `HD2_BLUECOIN_GUI_SMOKE_FILE` 时只做 withdrawn 初始化冒烟并写状态 JSON（构建脚本用），不是用户功能。

## 4. 抓包生命周期与不可破坏的不变量

### 4.1 生命周期（与 0.1.0 相同的主顺序）

1. **清场与防冲突**：仅 Windows；timeout 5..1800 秒。有旧 `state.json` 先 `cleanup_stale_capture()`；无 state 但 hosts 已有该 API 的活动映射则拒绝。解析真实公网 DNS、选本机到真实 API 的非回环 IPv4 与空闲 loopback CRL 端口，再生成 CA/leaf/CRL。
2. **先写 state 再起服务**：state 记录主机、标记、监听 IP、origin IP、证书路径、CA 指纹/摘要等。启动 loopback CRL 与 `<本机IP>:443` TLS 中继；启动失败则停已起服务并清理私有文件，此阶段尚未改 hosts。
3. **一次 UAC arm**：`_privileged` 验证 state；把 CA 安装到 `LocalMachine\Root`，备份 hosts 原字节，追加带标记的一行并验证该 API 正好一条活动映射。中途失败尝试逆序回滚 hosts 与证书并返回失败报告。成功后 state 标为 `armed`。
4. **等待**：中继只从 UA 含 `Stingray` 的请求头窗口扫描 `Authorization: session <UUID>`，第一次有效值置事件；扫描 tail 上限 8192 字节，不保存正文。等待循环每 ≤0.25s 检查 `cancel_event`、超时或 `KeyboardInterrupt`。
5. **先 hosts、再证书、最后停服务**：进入 `finally` 总是 disarm。助手先移除带标记行并回读确认既无标记也无任何该 API 活动映射；只有 hosts 确认干净后才删临时根 CA 并验证不存在。hosts 不干净时故意保留中继与 state；此时抛错并不返回 token。hosts 已清但证书删除失败时停中继，但保留 state 并拒绝把 token 交给上层，提示重试 cleanup。
6. **成功收尾**：hosts 干净、证书已移除后，停中继/CRL、删除 `certs/`、state、备份等私有文件；`capture_session()` 才返回 `CaptureResult(token=...)`，CLI 随后写私有 token 文件；GUI 只把 token 保存在内存。

### 4.2 0.2.0-alpha.1 新增的语义与必须保持

- **`capture_session()` 结构化结果**：`CaptureResult(token, hosts_clean, cert_removed, elapsed_seconds, phase="complete")`；只有清理验证通过才返回；token 字段 `repr=False`。`capture_token()` 只是返回 `.token` 的兼容包装。
- **`CaptureEvent` 阶段**：`preparing, stale_cleanup, resolving, certificates, starting, arming, armed, waiting, captured, cleanup, complete, error`；事件消息/数据绝不含 token。progress 回调在主线程之外的工作线程调用，回调抛错被忽略；GUI 通过 `queue.Queue` 转回 Tk 线程。
- **协作取消**：`cancel_event: threading.Event | None` 在入口/准备阶段边界/启动服务前/arm 前/等待循环协作检查；预置或早于 UAC 的取消只需停本地服务/删私有文件（无需 UAC）；已 armed 后的取消仍必须走完整 `disarm → 停中继 → 清理私有文件`。取消或超时且未拿到 token → 结构化错误 `cancelled`/`timeout`（cleanup_complete=True 等）；已拿到的 token 只有在清理成功后才返回。
- **结构化 `CaptureError`**：属性 `code, phase, hosts_clean, cert_removed, cleanup_complete, detail` 与 `to_dict()`；常见码：`not_windows, invalid_timeout, hosts_read_failed, external_api_mapping, origin_resolve_failed, invalid_listen_ip, local_route_failed, certificate_prepare_failed, services_start_failed, arm_not_authorized, arm_failed, hosts_cleanup_failed, certificate_cleanup_failed, timeout, cancelled, capture_failed`。`cleanup_complete=False` / 不安全错误必须让 GUI 显示清理入口而不是假装成功。
- **保留服务与同进程清理**：hosts 清理失败时 `_retain_services(proxy, crl)`，中继保持运行；同进程随后 `cleanup_stale_capture()` 验证 hosts 干净（或确认无活动映射）后，`_stop_retained_services()` 才停它们（即使证书移除还需要重试，hosts 干净也可先停中继）。单独 CLI 进程无法停另一个 GUI 进程的 socket；GUI 的在进程内“清理残留”与关窗清理才具备这个能力。**不得在 hosts 未确认干净前先停中继。**
- **可信证据的 UAC 跳过**：`ElevationNotStarted` 只表示助手进程从未创建（UAC 取消/ShellExecuteExW 失败/admin 子进程 OSError）。仅当 `not armed and arm_not_started` 且独立读取 hosts 无该 API 活动映射、无标记时，才合成成功清理并跳过第二次 UAC；若 hosts 不干净或任何不确定（helper 可能已运行、结果缺失等），回退到原保守 `_disarm_with_helper`（可能再弹 UAC）。不要把「第一次 UAC 取消」无条件等同于未修改。
- **冻结助手**：源码模式的参数必须以 `-m hd2bluecoin._privileged` 开头；frozen 模式必须是 `[HELPER_FLAG, action, --state-file, ..., --result-file, ...]` 且 exe 自己通过 `cli.main` / `gui_entry.main` 的最早派发进入 `_privileged.main`。窗口化 exe 必须在导入 Tk/argparse 之前处理 helper 并确保 stdio 为 None 时不会炸。`elevation.run_privileged_helper()` 继续通过 result JSON 文件 + 退出码传结果，不依赖 stdout。
- **路径/保护边界**：`runtime.install_dir()` 在 frozen 下是 exe 所在文件夹（作为 helper cwd 与保护区），`resource_root()` 是 `_MEIPASS`（onedir 为 `_internal`，只读资源/图标）；源码下都是仓根。**不要用 `__file__` 推冻结后的可写位置，不要把 state/cert/token 写进 `_internal` 或 exe 目录。**
- **不动的主不变量**：hosts 原文/编码/换行不可破坏；真实 origin IPv4 必须在改 hosts 前解析；上游连接保留证书校验、SNI 为真实 API；CA 私钥只留内存不落盘；中继只服务固定 API 主机，只提取 session token，不存正文，不变通用代理；证书/状态/结果只能在批准的私有抓包目录（`_privileged` 校验路径、CA 摘要与 thumbprint）；不要放宽到任意路径/主机/标记；不要与其他改 hosts/证书存储的软件并发。
- **GUI 关闭不变量**：busy 时关窗只设 `close_requested`（capture 时同时 `cancel_event.set()`）并阻止销毁；capture 失败且 `cleanup_complete is not True` 时若关窗请求则自动尝试清理；清理成功后才 `_destroy_window()`；清理失败保留窗口并清除 `close_requested` 显示 cleanup_error。`_destroy_window()` 取消 `after` 轮询、停 progress 后销毁并清空内存秘密。**不要为了退出方便绕过这一步。**

## 5. 奖励客户端关键行为

- 固定配置在 `client.py`：API 主机 `api.live.prod.thehelldiversgame.com`、路径 `/api/Operation/Mission/ActivityV2`、legacy UA、`Key_ID: t8w6`、三个活动 ID `2140130854`、`170839374`、`1967761220`。`--ua`/`--key-id`/`--keyblock-file` 是高级覆盖，必须配套；GUI 不暴露这些主路径选项，只允许自动定位或手动选择 `helldivers2.exe`（以及高级 CLI 的 keyblock 覆盖）。
- `keyblock.py` 的 `LEGACY_TABLE_RVA` / `LEGACY_XOR_KEY` 是 **build 47662 布局参数**，不是 512 字节内容。自动取块失败/新 build 时 GUI 翻译为“当前游戏版本尚未适配/签名布局不一致”，不要静默用旧块或回退进程内存；CLI 报可操作错误。
- 每个请求重新生成 `uniqueId`/`objectId`/UUIDv4 `missionId`/当前 Unix 微秒 `ct` 并重算 `X-Signature`；不得重放旧签名或缓存请求对象。
- 只有 HTTP 200 **且** `HashStatus: SignatureValid` 才 `accepted`；`accepted` 且解析出非空 rewards 才 `rewarded`。顺序循环遇首个未 rewarded 立刻停；`stopped_reason` 为 `not_accepted` 或 `no_rewards`；成功之间默认 sleep 0.75s。最多三条、单 pass、不重试、不循环、无假 `/Mission/end`、无任意活动遍历、无并发。不要为提高成功率自动重试 401/422/超时。
- 默认 HTTPS opener 使用系统信任校验、无环境代理、不跟随重定向。公开/诊断输出只保留 `mixId`/`amount`；token 在异常字符串中会被替换为 `<redacted>`。GUI 只显示 sha8 与长度 36。
- **GUI 确认语义**：抓取成功并读块/`validate_run_inputs` 通过后才到预演；点击“确认发送一次（最多 3 条）”后调用 `messagebox.askyesno(..., icon="warning", default="no")`，取消不发送。发送线程只调用一次 `redeem(token=..., keyblock=...)`（默认参数）；结果页不提供重发/重试按钮；`完成`清空内存秘密。预演本身不联网。
- 奖励是服务端行为：同日不同次中间活动返回过 `1+1`、`3+3`，更早还见 `2+2`；不保证固定数量、重复领取上限、余额持久化或未来仍可用。版本说明与 UI 都不能承诺收益。

## 6. 已验证证据与未验证边界

**离线（0.2.0-alpha.1，当前）**：95 项 unittest 全过（`python -m unittest discover -s tests`；本轮本地 5 次连续运行全过，冻结构建内再跑一次 95 全过）。覆盖：
- 既有 57 项签名/取块/客户端/CLI/证书/中继/hosts/提权校验；
- 新增 5 项冻结运行时与 helper 参数/派发（含模拟 `sys.frozen`/`sys._MEIPASS`、`--out` 保护、CLI helper 先于 argparse）；
- 新增 11 项抓包核心：成功结构化结果、取消/超时/预置取消、清理失败保留中继并同进程重试停止、证书清理失败、UAC 未启动跳过/回退、progress 回调异常、token 不外泄；
- 新增 17 项 GUI 模型：只读状态检查变体、CA 检测、错误翻译、活动失败提示、报告白名单、诊断/日志清洗、签名材料加载、Steam URI；
- 新增 5 项 GUI mock 流程：Tk withdrawn，抓取→预演→确认→结果与诊断、armed 取消/关窗、清理失败重试、清理按钮确认；“默认否”的确认通过 mock askyesno 断言。

**冻结包离线冒烟（2026-12-29，本轮本地）**：见 [evidence §3](evidence.md)。要点：CLI `--version`=`hd2-bluecoin 0.2.0-alpha.1`；不同 cwd 合成 dry-run 退出 0 且脱敏；`--delay 31` 退出 2；`capture --out <bundle>` 退出 2 不创建文件；CLI/GUI 两 exe 的 `--internal-privileged-helper` 校验路径退出 1 并写预期错误 JSON；windowed GUI 初始化冒烟 `{ok:true, app_version, phase:"start", system_level:"ready"}`；ZIP 解压后 version+dry-run 通过；包内含许可/第三方声明/BUILD_INFO。**没有运行真实 capture/redeem/UAC，也没有真实 hosts/证书改动。**
本次最终本地构建基于提交 `e0d451f92f3481e68267b9543a9531953ad3b89f`、工作树干净时完成：ZIP 16.7 MiB / 980 个条目，SHA-256 `fc1d3f6cc5516426899327c5d7600ac405564d265bce1e13ad89d0259fdf10b7`（`SHA256SUMS.txt` 同值；`dist/` 被忽略、不入库；之后只再有文档提交）。GitHub Actions `checks` 在该提交上通过（unit tests / compileall / hygiene / whitespace）。

**未验证**：
- **冻结 exe / GUI 的真实实机链**（UAC 允许与取消、armed 后重启、抓包成功清理、可选发送一条 pass）；0.1.0 的 live 结果早于本版编排改动，本轮未重跑。
- **无 Python/Git 的干净 Windows 10/11 x64 VM 手工全流程**：`--version`、dry-run、UAC 允许/取消、超时、Ctrl+C、cleanup、不同 cwd、非中文路径；以及交互式 GUI 的点击/焦点/高 DPI 走查。
- **`--launch-game` CLI 分支**与 GUI “打开游戏（Steam）”按钮的单独 live；`capture` 超时/失败/清理的完整实机错误矩阵；新 `capture_session` 取消/进度在真实游戏线程中的表现。
- Authenticode 签名、GitHub Release、启动更新提示/自动更新、公开克隆后的 CI 结果；干净 VM 上的便携包真实 UAC/Schannel。
- 游戏更新后的兼容、奖励持久化/余额/重复上限、长期稳定性。

**历史 live（0.1.0，2026-12-29，自有测试号）**：旧 keep-alive 场景超时后自动清理成功；armed 后外部命令结束旧进程并经 Steam URI 重启，新连接经内置中继抓到 token，独立核验 hosts 无映射、CA 不在根存储、443/8080 无监听、capture state/证书目录移除；同 token 执行 `redeem --confirm-send` 退出 0、3 条全 200/`SignatureValid`/rewards（第一项 ×10、末项 ×100、中间两项 ×3）。Error 56 归因不确定（可能是中继关闭旧连接，也可能是上游/跨境网络偶发，不能作为清理失败判据）。完整表格和证据在 [evidence §4](evidence.md)。

## 7. 产品化路线进展与剩余

### 阶段 A：冻结后可用 — **离线部分已完成，实机/干净 VM 未做**

- [x] `runtime.py` + 冻结入口 + helper 内部模式（同 exe 重入、管理员直连与 UAC runas、windowed stdio 防 None）。
- [x] `tools/build_portable.py` + `packaging/hd2-bluecoin.spec` 产出 onedir（CLI + GUI 共用 `_internal`）、图标、文档、LICENSE、BUILD_INFO、THIRD_PARTY_NOTICES/licenses、ZIP、SHA256SUMS；冻结离线冒烟 + ZIP 解压后冒烟已通过。
- [x] `--out` 冻结安装树/资源目录保护；私有 state/cert/token 仍在 `%LOCALAPPDATA%\HD2BlueCoinCase`（或环境覆盖）下。
- [ ] 在无 Python/Git 的干净 Windows 10/11 x64 VM 手工完成与当前 CLI 等价的非 live 冒烟（UAC 允许/取消、超时、Ctrl+C、cleanup、不同 cwd、非中文路径），以及便携版真实 UAC 与真实抓包/清理。
- [ ] Authenticode 代码签名与签名后发布校验；当前未签名便携包只是本地 `dist/` 产物。

### 阶段 B：单窗口薄 GUI — **已实现并经离线/mock 验证；交互实机未做**

- [x] 单窗口 Tkinter/ttk 流程：启动状态检查（只读）→ 抓取/UAC 说明 → armed 指导（退出游戏、Steam 按钮、倒计时、取消）→ 系统已恢复确认 → 预演（不联网）→ 默认否的二次确认 → 逐项结果 → 完成清密。
- [x] 固定“清理残留”；同进程清理可停失败时保留的中继；关闭 busy 先取消/等待，unclean 先清理，清理失败保持窗口；诊断面板和保存脱敏诊断（白名单+scrub）。
- [x] GUI 模型（状态/错误翻译/脱敏）与 Tk mock 流程测试；无显示环境自动 skip；960x790 对 start/armed/preview/result 截图人工检查过，修复了 preview 内容溢出的问题。
- [ ] 在自有测试号且**用户明确授权**时，实机验收 GUI 主流程、取消、关窗清理、UAC 取消路径、Steam 按钮/`--launch-game`；确认后删掉任何私有 token/报告。
- [ ] 可选改进：小屏/125%+ DPI/非中文路径 GUI 走查、可滚动 body、更新提示等；不要为此增加重试或扩大发包能力。

### 阶段 C：发布与持续维护 — **刚开始**

- [x] 基础 Windows CI（`.github/workflows/ci.yml`：install、unittest、compileall、hygiene、`git diff --check`）。
- [x] 版本 `0.2.0-alpha.1`、CHANGELOG、README/evidence/SECURITY/HANDOFF 同步；第三方 notice 生成。
- [ ] GitHub Releases：带版本号构建 + SHA-256 + 变更说明；建议先取得代码签名证书再公开发布。
- [ ] 启动时版本/构建与取块兼容检查、更新提示（只通知，不静默自更新或自动提权更新）。
- [ ] issue 模板/脱敏流程；干净 VM/公开克隆的发布前回归；稳定版节奏（alpha → 用户实机验证后 rc → GA）。
- [ ] 游戏 build 变化触发点：先查自动定位与 `extract_legacy_keyblock()`；RVA 变化要重新确定映射并加测试；服务端 401/422/404/限流/空 rewards 停手留证，不加自动重试。

## 8. 已知粗糙点与陷阱（诚实清单）

1. **冻结/GUI 尚未 live 验收。** 构建离线冒烟只是进程启动、参数、dry-run、校验错误与 ZIP 自包含；不能写成“便携版/GUI 已实机通过”。0.1.0 live 早于本版 `capture_session` 编排改动。
2. **`--launch-game` 与 GUI “打开游戏（Steam）”未单独 live。** 完整成功链仍由外部 Steam URI 重启替代；GUI 按钮调 `os.startfile("steam://rungameid/553850")`，失败会提示手动启动。
3. **UAC 取消的跳过范围有限。** 只有 `ElevationNotStarted` 且 hosts 独立复核干净才跳过第二次 UAC；任何其他 arm 失败/无结果仍保守调用 helper disarm（可能再弹 UAC）。不要放宽成“捕获异常就直接停中继”。
4. **跨进程清理保留中继。** 单独 CLI `cleanup` 进程无法停止另一个 GUI 进程里的保留中继；同进程 GUI “清理残留”会停。若外部清理成功，GUI 里的清理按钮/退出检查可再停（会看到 `cleaned=False` 与无活动映射）；不要在 hosts 未验证干净前直接等终端清理完就认为一切结束。
5. **Error 56 不是清理健康指标。** 中继 `stop()` 关闭活动连接可能让游戏短暂报错；上游也可能偶发。先确认清理状态，再 Retry/等待/重启；文档保持“可能原因之一”的措辞。
6. **时间敏感。** 游戏先启动再抓包通常要等连接过期；server rewards 会变；活动可能下线；API/build 会变。产品易用性与维护提示都不能承诺收益或永久可用。
7. **`--out` 报告“脱敏”仅指凭据/正文层面。** 其中 `X-Signature`、请求字段、`ct` 是现场数据，按私有日志保管，不公开提交/贴出。GUI 不写报告文件（诊断 JSON 是另一套白名单）。
8. **CLI token 文件默认保留；GUI 仅内存。** CLI 成功后不会自动删 token 文件；live 验证后人工删。GUI 的 token/keyblock/report 在 `_reset_to_start`/`_destroy_window` 清空。
9. **便携构建依赖本机环境。** `tools/build_portable.py` 用当前 Python/PyInstaller/cryptography 与已安装许可文本生成 notice；不是可复现锁版本的 hermetic 构建。正式发布前在干净环境固定版本并记录哈希；当前无签名。`build/` 与 `dist/` 均被 `.gitignore` 忽略，构建产物不入库。
10. **GUI 尺寸/DPI。** 默认 960×790、minsize 880×660，body 不是滚动区；已在默认尺寸截过 start/armed/preview/result，预览溢出已修。小屏/高 DPI 中文路径未手工走查；扩大字体或缩窗口可能裁剪内容。
11. **测试窗口。** `tests/test_gui_flow.py` 创建 Tk root 并 mock 后端，无显示环境 skip；本轮修过 after 回调未取消导致的 Tk 清理噪声。不要在测试里用真实 `capture_session`/网络/UAC。
12. **`gui.main()` 测试钩子。** 环境变量 `HD2_BLUECOIN_GUI_SMOKE_FILE` 只用于 `build_portable.py`：withdrawn 初始化并写非敏感状态 JSON，然后销毁，不进入 mainloop、不抓包。普通用户无需设置；不要把其他测试只写文件的行为误当它验证了交互流程。
13. **`client.read_session_token()` 旧文案已修**；README 已去掉“不包含 GUI”。不再有这两处占位遗留。

## 9. 接手 runbook

```powershell
git clone https://github.com/deepseekv41flash/hd2-bluecoin-case.git
Set-Location hd2-bluecoin-case
python -m pip install .
python -m unittest discover -s tests -v            # 当前基线：95 项全过（GUI 测试无显示时自动 skip）
python -m compileall -q hd2bluecoin tests tools
python tools/check_hygiene.py --repo .
git diff --check

# 可选：完整便携构建（含测试/冻结冒烟/ZIP/解压冒烟；约需 30–60s）
python -m pip install ".[build]"
python tools/build_portable.py
```

本轮交接提交时 tracked 文件数为 46。`--secrets` 可在本地加一份仓外私有 denylist 做更严格扫描，绝不能提交 denylist 或其匹配到的值。

只读系统清理核查（PowerShell；不要为诊断随意改系统）：

```powershell
Select-String -Path "$env:SystemRoot\System32\drivers\etc\hosts" -Pattern 'hd2-bluecoin-case|api\.live\.prod\.thehelldiversgame\.com'
Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in 443,8080,18080,28080,38080,48080 }
Test-Path "$env:LOCALAPPDATA\HD2BlueCoinCase\capture"
Get-ChildItem Cert:\LocalMachine\Root | Where-Object { $_.Subject -match 'HD2 BlueCoin Case Local Capture CA' }
```

期望已清理状态：hosts 无相关匹配（Select-String 无输出）；443 与 CRL 候选端口无本产品监听；capture 目录不存在或为空；根存储无该临时 CA。若确实存在活动抓取，不要突然删除文件/终止中继，按 [SECURITY](../SECURITY.md) 引导 `cleanup`/“清理残留”或手动恢复顺序。

建议新会话第一句就声明：先读 `docs/HANDOFF.md`，再做**用户明确授权的自有测试号实机验收**（先冻结 CLI，再 GUI/取消/清理），之后才是签名发布与更新提示；不要为了完成清单而未经授权发 live 请求，也不要把离线测试当实机证据。

## 10. 下一步清单

- [x] 创建冻结打包入口，处理 `sys.executable`/helper 模式、资源路径、Tk 与 `cryptography` 打包。
- [x] 产出 Windows x64 onedir 便携包与构建脚本；完成冻结离线冒烟（`--version`、dry-run、无效输入、仓内 `--out`、双 exe helper 校验、GUI 初始化、ZIP 解压后 dry-run）。
- [x] 为 `capture_token`/`capture_session` 增加协作式取消/进度/结构化错误与结构化结果，保持“先 hosts、再证书、最后停服务”的清理语义；补清理失败同进程重试与 UAC 跳过测试。
- [x] 实现 Tkinter/ttk 单窗口薄流程与清理/诊断入口；同步 README/CHANGELOG/evidence/SECURITY/HANDOFF；基础 Windows CI。
- [ ] 在无 Python/Git 的干净 Windows 10/11 x64 VM 上完成便携包手工冒烟：`--version`、dry-run、UAC 允许/取消、超时、Ctrl+C、cleanup、不同 cwd、非中文路径；以及非 live 的 GUI 交互走查。
- [ ] 在自有测试号且获授权时，补测 `--launch-game` + GUI “打开游戏”按钮 + 冻结 exe 的完整 live 链（抓包→清理→最多一次 pass→删私有 token/报告），并据结果决定是否升 rc。
- [ ] 发布带版本/哈希的**签名**构建，建立更新提示（只通知）、发布前 CI/兼容检查与 issue 脱敏流程；考虑完善 release notes/签名校验说明。

完成这些后，本工具才更接近“免费、易用、有人维护的替代品”；当前是**离线验证通过的 0.2.0-alpha.1 CLI+GUI+便携构建，尚待受控实机验收的 alpha**。
