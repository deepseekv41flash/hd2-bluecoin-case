HD2 BlueCoin Case — Windows x64 便携版
=======================================

本文件夹不需要安装，也不需要 Python 或 Git。解压后直接运行。
要求：Windows 10/11 x64；请先完全退出正在运行的游戏。

文件夹里有什么
----------------
• HD2 BlueCoin Case.exe  图形界面（推荐普通用户）
• hd2-bluecoin.exe       命令行工具（自动化 / 高级用户）
• README.md              完整说明与边界
• PORTABLE_README.txt    本快速说明
• LICENSE                GPL-3.0-only 许可证
• THIRD_PARTY_NOTICES.txt 与 licenses/：第三方组件声明与许可原文
• BUILD_INFO.txt         本构建的版本、提交与构建时间（不含账号数据）

图形界面快速流程
----------------
1. 如果游戏正在运行，请先完全退出它（已有的游戏连接不会切换到本地中继）。
2. 双击 “HD2 BlueCoin Case.exe”。
3. 点击“开始抓取会话”，在 UAC 弹窗选择“是”。抓取会临时修改系统 hosts，
   并把本次生成的一次性本地 CA 加入“受信任的根证书颁发机构”；只弹一次 UAC。
4. 状态显示“已就绪”后，点击“打开游戏（Steam）”（或自行从 Steam 重启游戏），
   登录你自己的测试账号并进入游戏/大厅，等待工具自动取得会话。
5. 抓取成功后会显示 hosts 已还原、临时 CA 已移除、本地中继已停止。
   随后自动进入预演页（不联网）；核对活动顺序与规则。
6. 点击“确认发送一次（最多 3 条）”，并在弹出的确认框中再次确认。
   每条活动只发送一次；遇到首个失败或空奖励立即停止；不重试、不循环。
7. 查看逐项结果后点击“完成”。会话 token 只保存在本程序内存中，不写入磁盘。

“清理残留”始终可用：如果抓取中断、超时或异常，点击它来还原 hosts、
移除临时 CA 并停止本地服务。清理验证完成前不要强制结束程序。
“诊断”区域可查看日志，并可“保存脱敏诊断…”为 JSON 文件。导出默认不含
token、X-Signature、请求字段、账号 ID、原始响应或 keyblock。

边界与风险（请务必阅读 README.md）
----------------------------------
• 仅限你自己的测试账号。可能违反游戏服务条款并带来封号、奖励回收等风险。
• 奖励由服务器决定：不保证数量、重复领取、余额持久化或未来仍可用。
• 需要本机 443 端口与一个本地 CRL 端口空闲；不要与其他改 hosts / 证书存储的
  代理、加速器或抓包工具同时使用。
• 抓包成功并停止中继后，游戏可能短暂显示通用网络错误（如 Error 56）。
  先确认 hosts、CA 与端口已恢复，再 Retry / 稍等 / 重启游戏；该提示本身不是
  清理失败的判据。
• 当前构建面向 build 47662 的签名材料布局；游戏更新后可能报“不兼容”。
• 本构建未做代码签名。Windows SmartScreen 或安全软件可能提示未知发布者；
  请只从项目官方仓库的 Releases 获取，并用 SHA256SUMS.txt 核对校验值。
• 0.2.0-rc.1 的 2026-12-30 实机记录：冻结 CLI（0.2.0-alpha.1 同核心构建）
  用 capture --launch-game 抓到 token，并在一次 redeem 中 3/3 返回 HTTP 200 /
  SignatureValid / rewards；冻结 rc.1 GUI 通过仅构建验证用的自测控制器
  跑通 抓取 → 打开游戏 → 预演 → 确认发送 → 3/3 rewards → 完成清内存会话。
  自测控制器自动回答了确认对话框（不是手工鼠标点击）；仍未做无 Python
  干净 VM 手工走查、签名发布。完整结果与限制见 README.md / docs/evidence.md。
• 普通用户不要设置任何 HD2_BLUECOIN_GUI_* 测试环境变量（仅构建/发布验证用）。

命令行工具
----------
在本文件夹打开终端（PowerShell）：

  .\hd2-bluecoin.exe --version
  .\hd2-bluecoin.exe redeem --token-file <私有 token 文件> --json      # 默认预演，不联网
  .\hd2-bluecoin.exe capture --out <仓外私有 token 文件> --launch-game --timeout 180
  .\hd2-bluecoin.exe redeem --token-file <同上> --confirm-send --out <仓外私有报告.json>
  .\hd2-bluecoin.exe cleanup

高级参数与失败分类见 README.md。CLI 不会自动删除它写出的 token 文件：
实机验证后请自行删除私有 token 与私有报告。

项目与许可是什么
----------------
仓库：https://github.com/deepseekv41flash/hd2-bluecoin-case
许可：GPL-3.0-only（见 LICENSE）。本项目与 Arrowhead Game Studios、
Sony Interactive Entertainment 或 Steam 无关，未获其认可。
随附的第三方组件（Python 运行时、Tcl/Tk、cryptography、cffi、bcrypt、
PyInstaller 启动器等）及其许可原文见 THIRD_PARTY_NOTICES.txt 与 licenses/。
对应源码即上述仓库的同一版本标签；分发二进制时请遵守 GPLv3 的源码提供义务。
