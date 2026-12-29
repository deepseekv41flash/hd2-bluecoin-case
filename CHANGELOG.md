# Changelog

本项目遵循语义化版本风格的 `X.Y.Z[-alpha.N]`；新功能先进入 alpha，实机验证后转 rc，稳定后转正式版。

## 0.2.0-rc.1 — 2026-12-30

### Validation / promotion

- 在作者自有测试号上完成实机验证（用户明确授权，2026-12-30）：
  - **冻结 CLI**（与 rc.1 同核心的 `0.2.0-alpha.1` 构建）：关闭运行中的游戏后执行 `capture --launch-game --timeout 180`；armed 后由 Steam URI 自动启动游戏，成功抓到 token；自动清理 `hosts_clean=True`、`cert_removed=True`，hosts/根存储/443/8080/capture state 独立检查干净。随后 `redeem --confirm-send` 一次 pass 3/3 全部 HTTP 200、`SignatureValid`、rewards：`2140130854` → `2254107389 × 10`；`170839374` → `1276729503 × 2`、`2398121714 × 2`；`1967761220` → `3608481516 × 100`。已删 token 文件。
  - **冻结 GUI**（`0.2.0-rc.1`，由环境变量门控的 `LiveTestController` 驱动真实 Tk 事件循环和按钮处理函数）：ready → 开始抓取 → armed（1.9s 内）→ 外部 runner 优雅关闭旧游戏 → GUI “打开游戏”经 Steam 重启 → 抓到 token → 预演（512B keyblock、三活动）→ 自测控制器把确认对话框回答为“是”→ 一次 3/3 全 200/`SignatureValid`/rewards → “完成”清内存会话（`token_cleared=True`）→ 正常退出 0；清理结果 `hosts_clean=True`、`cert_removed=True`，`system_level_after_reset=ready`，warnings 空。
  - 两条链之后独立核验 hosts 无映射、根存储无临时 CA、443/8080 无监听、capture state 无残留；无 token 文件残留。
- 抓包后游戏端出现 transient Error 56（与 0.1.0 live 记录一致），清理状态独立检查为干净。

### Added

- 新增仅构建验证用的 GUI 实机自测钩子（`hd2bluecoin/gui_live_test.py`，`gui.main()` 中由 `HD2_BLUECOIN_GUI_LIVE_TEST_FILE` 启用）：按与按钮相同的处理函数驱动 `开始抓取 → armed（等待外部 gate 文件）→ 打开游戏 → 预演 → 确认发送 → 结果 → 完成`，自动回答确认对话框为“是”，写脱敏状态 JSON；普通用户不要设置该变量。

### Changed

- 版本从 `0.2.0-alpha.1` 升至 `0.2.0-rc.1`（实机验证通过后的候选版）。
- README / SECURITY / evidence / HANDOFF / PORTABLE_README 同步实机结果、限制与自测钩子说明。

### Limits

- 无 Python 干净 VM 手工走查仍未做；GUI 实机由内部自测控制器驱动，未做真实鼠标点击或真实确认对话框点击（CUA 访问授权超时）；未签名、未发布 GitHub Release、无自动更新。CLI 与 GUI 各一次真实 pass，未重试。

## 0.2.0-alpha.1 — 2026-12-29

### Added

- **PyInstaller onedir 便携打包**：`tools/build_portable.py` 一条命令完成版本一致性检查、单元测试、PyInstaller 构建（CLI 控制台 exe + 窗口 GUI 共用 `_internal`）、文档/许可收集、冻结离线冒烟、ZIP、SHA-256 与解压后冒烟。
- **冻结 exe 的提权助手内部模式**：同一个 exe 以私有参数 `--internal-privileged-helper` 重新进入 `_privileged.main`；源码运行仍使用 `python -m`。直接管理员路径与 UAC `runas` 路径均覆盖。
- **新 `runtime.py`**：区分源码仓库根与冻结后的 exe 目录 / `sys._MEIPASS`；`capture --out` 拒绝写入仓库或冻结安装树/资源目录。
- **Tkinter/ttk 单窗口 GUI**：启动状态检查（遗留 state、hosts 冲突映射、遗留临时 CA）、抓取（后台线程、UAC 说明、armed 后指导重启游戏 + Steam 启动按钮、取消后自动恢复）、抓取成功后的系统恢复确认、内存内预演、明确二次确认发送一次、逐项结果表、始终可见的“清理残留”、脱敏诊断导出与关闭窗口保护。
- **抓包核心协作式取消与进度事件**：`capture_session()` 返回 `CaptureResult`，`progress` 接收不含 token 的 `CaptureEvent`，`cancel_event` 在安全节点与等待循环中协作取消。`capture_token()` 保持兼容包装。
- **结构化错误**：`CaptureError` 增加 `code`、`phase`、`hosts_clean`、`cert_removed`、`cleanup_complete` 与 `to_dict()`；CLI 报错仍为单行文本。
- **清理语义细化**：hosts 恢复验证失败时中继继续保留，并在同进程后续 `cleanup_stale_capture()` 成功（hosts 确认干净）后停止；UAC 未启动（`ElevationNotStarted`）且 hosts 经独立确认仍干净时，跳过多余的第二次清理 UAC。
- **模型与流程测试**：新增 runtime/elevation 冻结参数、抓包取消/超时/清理失败与重试/UAC 跳过、GUI 状态/错误翻译/脱敏诊断、以及 mock 后端的 GUI 流程测试（抓取→预演→确认→结果、armed 取消/关窗、清理重试）。共 95 项离线 unittest。
- **便携包内容**：`LICENSE`、`PORTABLE_README.txt`、`README.md`、`CHANGELOG.md`、`BUILD_INFO.txt`、`THIRD_PARTY_NOTICES.txt` 与 `licenses/`（Python、Tcl/Tk、cryptography、cffi、bcrypt、pycparser、PyInstaller 启动器等许可原文）。
- **GitHub Actions 基础 CI**：Windows 上运行 unittest、compileall、hygiene 与 `git diff --check`。

### Changed

- 版本从 `0.1.0` 升至 `0.2.0-alpha.1`（新功能尚未对冻结版/GUI 做实机验证）。
- `client.read_session_token()` 的提示文案不再引用研究仓的旧抓取脚本。
- README / evidence / SECURITY / HANDOFF 同步为便携包 + GUI 状态，并保持“未实机验证”边界。

### Verification / limits

- 95 项离线测试通过；冻结 CLI 的 `--version`、dry-run、无效输入、仓内 `--out` 拒绝、两种 exe 的 helper 参数校验、冻结 GUI 初始化冒烟、ZIP 解压后的 dry-run 冒烟均通过。
- 本轮没有执行 live 抓包或真实发送，没有弹真实 UAC；未做无 Python 的干净 VM 手工全流程，也没有 Authenticode 签名。便携 ZIP 目前只是本地构建产物，未发布 GitHub Release。

## 0.1.0 — 2026-12-29

- 初始 GPLv3 产品：`redeem` 最小奖励客户端（默认 dry-run、最多三条、首败即停）与 `capture` 内置独立 TLS 抓包（临时 CA/CRL/中继/UAC 助手/自动清理）。
- 57 项离线测试；作者自有测试号上完成“内置抓包 → 自动清理 → 三条请求全部 HTTP 200 / SignatureValid / rewards”的实机验证（详见 docs/evidence.md）。
