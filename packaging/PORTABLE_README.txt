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
3. 点击“开始抓取会话”，在 UAC 弹窗选择“是”。这同一次授权会为当前便携版 exe
   添加一条最小 Windows 防火墙入站放行规则（仅当前程序、TCP 443，结束后保留），
   并临时修改系统 hosts、把本次生成的一次性本地 CA 加入“受信任的根证书颁发机构”。
   正常情况下不会再另外弹出 Windows Defender 防火墙询问。
4. 状态显示“已就绪”后，点击“打开游戏（Steam）”（或自行从 Steam 重启游戏），
   登录你自己的测试账号并进入游戏/大厅，等待工具自动取得会话。
5. 抓到 token 的瞬间会显示：token已获取，现在可以关闭游戏，但是重新登录需要重新获取token。
   此时可以正常退出游戏，现有连接关闭后恢复通常更快；发送完成前不要重新登录，重新登录后需重新抓取。
   若继续留在游戏里，恢复阶段最多需等 180 秒让旧连接结束。恢复后显示 hosts 已还原、临时 CA 已移除、本地中继已排空并停止，随后自动进入预演页（不联网）。
   开始页的“抓取成功后加密保存 token 到本地”复选框默认不勾选：默认 token 只留在进程内存；只有主动勾选时，抓到后才另存到当前 Windows 用户的 DPAPI 加密保险库（用于之后探活复用）。已有保险库时开始页还会显示“删除已保存 token”，点击后默认“否”确认，确认只删本机保险库副本。
6. 预演页“奖励类型（单选）”下拉框每轮只选一种奖励：默认超级货币
   （mixId 2254107389 → 活动 2140130854），也可选奖章（1276729503 → 活动 170839374）
   或申购点（3608481516 → 活动 1967761220）。下拉框只有这三种实际可发奖励，
   不再列出“奖章累计总数”。奖章活动只发一次，响应会同时列出1276729503可用余额与2398121714累计总数；后者是记账项，不是第二选项。每轮只发所选奖励的一条签名 POST，
   不会同时发送其他奖励。稳妥模式设置轮数1–200和轮间冷却；burst模式设置每批1–20条、批次数1–200（乘积≤200）与批后冷却；切换模式后只启用当前模式控件，另一组显示为禁用（不参与发送）。
   或“短间隔连发后长等待”（每批默认 8 条、范围 1–20；批次数默认 1、范围 1–200；总轮数=每批条数×批次数且≤200；批后冷却默认 65 秒、可调 0–300 秒；最后一批不等，每批必须完整）。
   预演标题、会话/设置卡与规则位于中间独立滚动区，可拖动右侧滚动条或使用鼠标滚轮查看全部内容；“确认发送”或复测时的“确认再次发送”、“结束并清除会话”固定在滚动区下方、全局页脚上方，窗口较矮时仍可见，滚动不会移动它们。
   点“确认发送”或复测时的“确认再次发送”后还需确认；确认框会显示所选mixId/活动、模式、burst乘法公式/总轮数、批后冷却、重试上限。
   默认 HTTP 429 会冷却 65 秒后重试同一待完成轮，整次运行最多等 3 次；重试预算用尽才停。其他失败、空奖励仍立即停，不重试。
7. 顶部流程是“1 获取会话 → 2 预演设置 ⇄ 3 发送 / 结果”：抓取与签名材料加载只做一次，测试阶段可反复循环。
   结果页标明“第N次测试”，逐项显示轮次、实际HTTP尝试（含429）、成功数、HTTP/HashStatus/奖励与最终原因；429恢复会注明等待重试次数。
   结果页主按钮是“继续用当前会话测试”：保留同一token/keyblock和上次设置返回预演，可修改奖励/轮数/模式/冷却后再次发送（每次仍确认）。
   取消、空奖励、普通失败、429耗尽或发送异常不会消耗token；仅服务器明确返回HTTP401/403时提示token已失效并禁止复用，需清除后重新抓取。
   “结束并清除会话”需确认，只清内存token与签名材料，不删除已保存的DPAPI保险库；关闭窗口也会清除内存会话。
   默认不把 token 写入磁盘；只有抓取开始页显式勾选“抓取成功后加密保存 token 到本地”时，才额外写入 %LOCALAPPDATA%\HD2BlueCoinCase\session_vault.dat。保险库不随结束/完成/关窗删除，可用命令行 token delete、GUI开始页“删除已保存 token”或手动删除文件。GUI删除需再确认（默认“否”），确认后只删本机保险库并取消自动保存勾选，不撤销服务器会话、不清当前内存会话；失败保留文件并提示，不输出密文。保险库受当前Windows用户DPAPI保护，但不能防御同用户恶意软件，也不是服务端吊销。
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
• 防火墙规则仅针对当前 exe 的入站 TCP 443，在抓包清理后仍保留（清理 hosts/CA 时
  中继可能还要排空最多 180 秒，早删规则可能再次触发询问）。换解压目录、换 CLI/GUI
  会各自创建规则（CLI 与 GUI 是不同 exe）。管理员 PowerShell 可查看：
    Get-NetFirewallRule -Group 'HD2 BlueCoin Case' | Format-Table DisplayName, Enabled, Direction, Action
  不再需要本产品的全部规则时：
    Get-NetFirewallRule -Group 'HD2 BlueCoin Case' | Remove-NetFirewallRule
  这只删除本产品创建的规则。源码模式不为 python.exe 添加规则；组织策略、第三方防火墙
  或杀软的限制不由本工具绕过。
• 0.3.0 起抓包收尾会先排空既有连接最多 180 秒，再用 TLS close_notify 优雅关闭；
  10 秒、60 秒都在过场后出现过 Error 7；180 秒源码实测进入飞船并稳定；若仍遇到通用传输错误
  已恢复，再 Retry / 稍等 / 重启游戏；该提示本身不是清理失败的判据。
• 当前构建面向 build 47662 的签名材料布局；游戏更新后可能报“不兼容”。
• 本构建未做代码签名。Windows SmartScreen 或安全软件可能提示未知发布者；
  请只从项目官方仓库的 Releases 获取，并用 SHA256SUMS.txt 核对校验值。
• 0.5.0-alpha.6：奖励下拉框收敛为超级货币、奖章、申购点三项实际奖励，不再显示同一活动的奖章累计计数别名；CLI --mix-id同步只接受三个规范ID（底层兼容映射保留供解读）。开始页在保险库存在时（含损坏/不可读，即使状态要求先清理）提供“删除已保存 token”，默认“否”确认后仅删除本机DPAPI保险库、取消自动勾选并刷新，不撤销服务器会话/不清内存会话；失败保留文件并提示。继承固定操作栏/滚动区、200轮上限与全部发送策略。离线195项测试通过，真实Tk窗口及临时DPAPI保险库实际删除核对；未对真实抓包冻结GUI手工live。
• 0.5.0-alpha.5（历史）：修复预演页发送按钮在窗口高度不足时被长内容挤出可视区域的问题。设置/规则改为独立垂直滚动区，主操作栏“确认发送/确认再次发送”“结束并清除会话”固定可见；仅GUI布局改动，继承alpha.4的200轮上限、每批≤20与全部默认策略/警告。离线193项测试通过，源码Tk在多种窗口尺寸及滚动全程核对，并做实际源码窗口截图检查；未对真实抓包的冻结GUI做手工live。
• 0.5.0-alpha.4（历史）：将有限总轮数上限从20提高到200；每批条数上限仍为20。稳妥模式轮数1–200；burst每批1–20条×批次数1–200，总轮数=乘积且≤200（默认仍8×1=8轮），超限阻止确认/发送，完整批次无尾批。每批≥9条与批后冷却<60秒警告、429有界重试、同会话复测与DPAPI保险库规则不变；200是有限上限，不是建议一次跑满或安全配额。已通过192项离线测试与冻结离线冒烟，未对更大批量/新上限实机live。
• 0.5.0-alpha.3（历史）：GUI按发送模式启用/禁用输入。稳妥间隔只用“轮数/轮间冷却”；burst只用“每批条数/批次数/批后冷却”，总轮数只读显示=每批条数×批次数（当时上限20，无不足一批的尾批）。CLI burst用--batch-size×--batch-count，--passes/--pass-interval在burst报错退出2；反向也不接受批量flag。192项离线测试通过，未实机live。
• 0.5.0-alpha.2（历史）：GUI测试阶段由四个单向页面改为可循环工作台：一次获取token后，结果页“继续用当前会话测试”可保留同一内存会话反复修改计划并发送；仅明确结束、关闭、401/403或重新登录失效才需重新获取。新增7项Tk/模型测试共189项通过、冻结离线smoke通过；仅GUI/文档改动，未对新流程做真实账号live。
• 0.5.0-alpha.1（历史）：新增 HTTP429 有界等待重试（默认等65秒、整次运行最多3次；0次恢复即停）、稳妥间隔 / burst 短间隔连发后长等待（默认每批8条、批后65秒），以及显式选择的 Windows DPAPI token 保险库、签名只读探活与复用（CLI/GUI）。已通过182项离线测试、真实DPAPI本机临时路径往返与冻结离线冒烟；尚未对新发送策略/线上探活/保险库复用做真实账号产品级live。
• 0.4.0-alpha.2：GUI 抓到 token 后显示可关闭游戏提示；发送默认仍当时为429即停（历史）。
• 0.4.0-alpha.1：每轮单选奖励mixId（历史）。
• 0.3.0-rc.2 冻结实机历史记录（旧版每轮三条；自有测试号，用户授权；ZIP 未签名）：解压到此前无规则的全新路径，
  CLI 与 GUI 分别仅在监听前获得自己的最小规则（各自 exe、入站 TCP 443、组 HD2 BlueCoin Case）；
  全机原 22 条旧路径自动询问规则没有新增。冻结 CLI capture exit 0：waited=181.525s、
  graceful_closed=2、force_closed=0，token 核对长度后删除。冻结 GUI（env-gated 自测控制器，
  非手工鼠标）1 轮 3/3 条 HTTP 200/SignatureValid/rewarded，drain_seconds=180.422、
  graceful_closed=1、force_closed=0，token_cleared=true、退出0、reset 后状态 ready；
  CUA 截图游戏在飞船菜单、无 Error。结束后仅移除本次临时路径的2条规则，旧规则未动，
  hosts/CA/state/端口/私有 token 均干净。过程与限制详见仓库 docs/evidence.md §8。
• 0.3.0-rc.1 实机历史记录（自有测试号）：源码 capture 180 秒排空并 close_notify 后
  waited=181.105s / graceful_closed=1 / force_closed=0，CUA 截图确认游戏进入飞船且稳定；
  同一 token 跨进程复用，2 轮默认 25 秒冷却 6/6 条 HTTP 200/SignatureValid/
  rewards。顺序探测显示连续 9 条成功后第 10 条 HTTP 429，空闲约 69–75 秒后恢复；
  默认冷却 25 秒、遇 429 立即停止不重试。详细聚合数据见 docs/evidence.md §7。
  仍未做手工 GUI 点击/真实对话框、无 Python 干净 VM、代码签名或 Release。
• 普通用户不要设置任何 HD2_BLUECOIN_GUI_* 测试环境变量（仅构建/发布验证用）。

命令行工具
----------
在本文件夹打开终端（PowerShell）：

  .\hd2-bluecoin.exe --version
  .\hd2-bluecoin.exe redeem --token-file <私有 token 文件> --json      # 默认预演，不发送奖励
  .\hd2-bluecoin.exe capture --out <仓外私有 token 文件> --launch-game --timeout 180
  .\hd2-bluecoin.exe redeem --token-file <同上> --confirm-send --out <仓外私有报告.json>   # 默认单选超级货币1条，steady；429默认等65s最多重试3次
  .\hd2-bluecoin.exe redeem --token-file <同上> --mix-id 3608481516 --passes 3 --confirm-send   # 稳妥模式每轮1条，轮间25s
  .\hd2-bluecoin.exe redeem --token-file <同上> --send-mode burst --batch-size 2 --batch-count 3 --batch-cooldown 65 --confirm-send   # 每批2条×3批=6轮，满批后等65s
  .\hd2-bluecoin.exe redeem --token-file <同上> --passes 5 --max-rate-limit-retries 0 --confirm-send   # 显式恢复429立即停止
  .\hd2-bluecoin.exe capture --out <同上> --launch-game --save-token   # 额外写入显式选择的DPAPI保险库
  .\hd2-bluecoin.exe token status
  .\hd2-bluecoin.exe redeem --saved-token --confirm-send   # 先只读探活；valid才继续，invalid/unknown不发奖励
  .\hd2-bluecoin.exe token delete
  .\hd2-bluecoin.exe cleanup

高级参数与失败分类见 README.md。CLI 不会自动删除它写出的明文 token 文件；如显式保存过保险库，用 token delete 删除。
token status 只显示非秘密元数据；token probe 是签名只读 GET 探活（valid=0 / invalid=1 / unknown=2，不显示token）。未知网络/HTTP状态不当作失效，也不会自动发送奖励。

项目与许可是什么
----------------
仓库：https://github.com/deepseekv41flash/hd2-bluecoin-case
许可：GPL-3.0-only（见 LICENSE）。本项目与 Arrowhead Game Studios、
Sony Interactive Entertainment 或 Steam 无关，未获其认可。
随附的第三方组件（Python 运行时、Tcl/Tk、cryptography、cffi、bcrypt、
PyInstaller 启动器等）及其许可原文见 THIRD_PARTY_NOTICES.txt 与 licenses/。
对应源码即上述仓库的同一版本标签；分发二进制时请遵守 GPLv3 的源码提供义务。
