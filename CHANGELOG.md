# Changelog

本项目遵循语义化版本风格的 `X.Y.Z[-alpha.N]`；新功能先进入 alpha，实机验证后转 rc，稳定后转正式版。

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
