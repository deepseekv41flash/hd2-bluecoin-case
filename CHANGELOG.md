# Changelog

本项目遵循语义化版本风格的 `X.Y.Z[-alpha.N]`；新功能先进入 alpha，实机验证后转 rc，稳定后转正式版。

## 0.5.0-alpha.6 — 2026-12-31

### Changed

- **奖励选项收敛为三个实际奖励**：新增`client.SELECTABLE_REWARD_MIX_IDS=(2254107389,1276729503,3608481516)`（超级货币、奖章、申购点）。`REWARD_MIX_TO_ACTIVITY`与`KNOWN_REWARD_MIX_IDS`保留4个已观测ID供底层兼容/解读响应，但2398121714不再作为产品可选项。`activity_for_reward_mix`仍认识4个已知映射，其错误提示列3个规范ID。GUI `REWARD_OPTIONS`/`REWARD_LABELS`去掉2398121714选项，“奖章余额”改为“奖章 Medals · mixId 1276729503 · 活动 170839374”；说明文案改为“一次发奖的两项记账，不是两次奖励”，确认框不再说“选其中任意一项”。CLI `--mix-id`/`--reward-mix-id`的choices改用`SELECTABLE_REWARD_MIX_IDS`，传入2398121714与未知值均按argparse非法选择退出2、不联网。

### Added

- **GUI直接删除已保存token**：开始页检测到保险库存在时，在“复用已保存 token（先探活）”旁显示“删除已保存 token”；即使保险库损坏/不可读或系统状态要求先清理也提供删除（复用仍要求可抓取状态），忙碌时禁用。
- **确认与作用域**：`_delete_saved_token`先显示默认“否”的warning确认，消息包含sha8（仅可读元数据）并明确是永久删除本机副本、不撤销服务器会话、不清当前内存会话或游戏登录状态。确认后调用`token_store.delete_token()`，仅删本机保险库，成功则取消`save_token_var`自动保存勾选、复位`vault_saved_for_session`并重绘（按钮与已保存元数据消失，状态卡显示结果）。文件已不存在时视为无害no-op，不再弹确认。
- **失败处理**：`TokenStoreError`仅记录类型名并弹“删除失败”，保留保险库、勾选状态与内存会话；提示可重试或用CLI `token delete`。诊断新增取消/请求/结果或失败类型，不含token或异常原文。其他页面、发送参数/协议、200上限、429与保险库格式未改。版本升至`0.5.0-alpha.6`。

### Validation

- 离线**195项unittest通过**（`python -X utf8 -m unittest discover -s tests -q`，13.847秒；alpha.5的193+2项GUI删除测试）；`py_compile -W error`、hygiene、`git diff --check`通过。
- 奖励测试：GUI仅3项且239不在`REWARD_OPTIONS`/`REWARD_LABELS`、旧别名标签被`reward_mix_from_label`拒绝；选择奖章只产生1个`reward_mix_id=1276729503`计划，确认/响应说明同时含127与239但明确一次发奖；CLI仅3个规范choice，239与12345均invalid choice退出2；client保留4个已知映射且新selectable常量为3。
- 删除测试：按钮仅保险库存在时显示，损坏/不可读仍可删，忙碌禁用，needs_cleanup状态仍显示删除但隐藏复用；取消不调用delete/不改变勾选与内存token；确认成功只删保险库、取消自动勾选、保留内存token/keyblock、更新状态并移除按钮；再次调用无对话框；异常保留保险库、不发网络、诊断无异常原文或token。
- 手动源码真实Tk探针：用临时路径和合成UUID真实DPAPI保存保险库，GUI检测到两按钮；确认默认“no”，删除后`vault_metadata.exists=False`、勾选False、两按钮消失，状态提示已删除。另抓取960x830开始页/预演截图核对删除按钮与三项奖励文案，发送按钮仍固定可见。探针只读本机或使用临时文件，无真实抓包/网络奖励请求；无真实抓包的冻结GUI手工live。

### Build/release status

- **clean-tree构建**：commit`a2bc53c2869ba902344437af2ddd1d2dbd5e95f0`（`fix(gui): consolidate reward choices and allow deleting saved token`）；BUILD_INFO version`0.5.0-alpha.6`、source_tree_dirty=no、UTC`2026-12-31T07:28:13.687864+00:00`、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no。构建内**195 tests OK（17.163秒）**；冻结离线smoke通过（版本、默认/burst2×3、合成UUID真实DPAPI往返、非法输入、protected-out、helper、GUI初始化及解压后冒烟）。冻结GUI仅初始化，未驱动预演/删除按钮，两项UI修复由源码真实Tk/临时DPAPI/截图验证。
- **冻结CLI选择探针**：合成token/keyblock仅dry-run；`--mix-id 1276729503`退出0，`reward_mix_id=1276729503`、`activities=[170839374]`、`max_requests=1`；`--mix-id 2398121714`退出2，stderr invalid choice只列2254107389/1276729503/3608481516；`redeem --help`列三规范奖励并注明239是累计计数；不含token。
- **资产**：portable `f0486cf03d2433add40e062890c1a1b751aff68ab6c18725f2ddec802e336cc7`（17,625,310 bytes，980唯一entries）；CLI-only `ad7cd72468d77f77086012d99108bfac25306108b6631673271fff2ccc471131`（15,274,104 bytes，980唯一entries）；GUI-only `1361e788ca29d0dfce8fd08b24984bb018adc4af7a6487514e456f124e87bf7b`（15,474,394 bytes，980唯一entries）。CLI-only/GUI-only从同一已验证便携目录派生、未重编译，各自解压smoke通过；EDITION.txt为alpha.6规范奖励/GUI删除说明，两包只含本版exe。manifest359 bytes SHA-256`d3cf898590ebd28ee268f3028f42d0c96a4e1ffe2b91f85794cd02da9a5077d6`，本地sha256sum -c全OK。
- **CI/发布**：源提交`a2bc53c` checks run`52923512414`success；构建记录/发布说明提交`b7901ba` checks run`52923857668`success，同提交tag push run`52924458534`success。**已发布GitHub pre-release [v0.5.0-alpha.6](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.6)**（release id505048836，publishedAt2026-12-31T07:34:42Z，target/tag ref`b7901ba5de64bb94eff9c1b13dd5906fd4256e87`，draft=false/prerelease=true）；四资产服务端digest/大小与本地、README及发布说明一致：portable id976643689、17,625,310 bytes；CLI-only id976649807、15,274,104；GUI-only id976656342、15,474,394；manifest id976643136、359 bytes。归档来自clean tree`a2bc53c`，后续文档提交不改资产；冻结GUI仅初始化，两项UI修复未在冻结exe内手工live，源码Tk/临时DPAPI与冻结CLI选择探针见[docs/evidence.md](docs/evidence.md)§18.3–18.4。

## 0.5.0-alpha.5 — 2026-12-31

### Fixed

- **GUI预演页主操作按钮消失**：用户截图反馈预演页看不到“开始发送”的主按钮（实际文案“确认发送（按上方轮数）”）。根因是预览页把按钮放在很高的设置/规则说明之后，Tk将body限制在窗口剩余高度时裁掉超出子控件；本机修复前主窗口请求高度约1134px，默认830px、最小700px及用户约1025px高窗口均不足，按钮未映射。非发送逻辑、网络或抓取失败。
- **固定主操作栏**：`_build_preview`现在先在`body`底部固定操作栏，保留“确认发送（按上方轮数）”/复测“确认再次发送（按上方设置）”与“结束并清除会话”，并记录`_body_refs["send_btn"]`。预览标题、会话卡、奖励/模式设置卡、规则与说明放入独立`tk.Canvas` + `ttk.Scrollbar` + 内部Frame滚动区；右侧滚动条和鼠标滚轮均可滚动，滚动时底部主按钮不移动。
- **滚动布局实现**：`_add`/`_card`在预览构建期路由到`_content_parent`；`_render`先清理`_content_parent`/`_preview_canvas`，并在`finally`复位内容父级，避免影响其他页面。内部Frame宽度跟随Canvas；内容`<Configure>`同步scrollregion；滚轮绑定到滚动区全部后代并返回`break`，避免误改Spinbox数值；Canvas yscrollincrement=24。说明尾注保留在滚动内容末尾。其他页面、CLI、发送参数/协议、429/保险库均未改。版本升至`0.5.0-alpha.5`。

### Validation

- 离线**193项unittest通过**（`python -X utf8 -m unittest discover -s tests -q`，13.359秒；比alpha.4新增1项GUI几何/滚动回归）；`py_compile -W error`、hygiene、`git diff --check`通过。
- 新测试`test_preview_actions_stay_visible_and_content_scrolls_at_short_heights`真实显示Tk根窗口，覆盖`880x700`、`960x830`、`1280x900`：断言发送按钮mapped且底边在可见客户区内；滚动区内容高度大于Canvas高度；滚轮使yview下移且Spinbox值仍为8；`yview_moveto(1.0)`到达底部而按钮屏幕位置不变。
- 手动源码Tk实际窗口探测/截图：880x700、960x830、1600x900及1919x1025下主按钮mapped且在窗口内；滚动前后按钮固定。修复前同探测显示请求高度约1134、按钮未映射。截图来自合成内存会话的预演状态，不联网、不发送；不是冻结GUI手工live。

### Build/release status

- **clean-tree构建**：commit`421c52c4444627e3bf2ef3b1ffb93c21cd99fa32`（`fix(gui): keep preview send actions visible with scrollable content`）；BUILD_INFO version`0.5.0-alpha.5`、source_tree_dirty=no、UTC`2026-12-31T06:07:43.284395+00:00`、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no。构建内**193 tests OK（14.982秒）**；冻结离线smoke通过：版本、默认/burst 2×3干跑、合成UUID真实DPAPI保存→状态→删除、非法输入、protected-out、helper与GUI初始化；解压后再冒烟通过。冻结GUI仅初始化，未在冻结exe内驱动预演布局；该修复由源码真实Tk测试与截图验证。
- **资产**：portable `9ba0494957f335d44eb723bc5c2a8fad4de2eb101690965062deb2cfe6c88f38`（17,620,049 bytes，980唯一entries）；CLI-only `c47a9784374fe7def60807caa15ff466be20cc776cf48ba430019af7a031f358`（15,270,075 bytes，980唯一entries）；GUI-only `14d916574015c54fe09a1318b9ff936be15c1332a3e1b27f072e664864471a52`（15,469,104 bytes，980唯一entries）。CLI-only/GUI-only从同一已验证便携目录派生、未重编译，各自解压smoke通过（版本0.5.0-alpha.5、默认/burst、DPAPI、protected-out、GUI初始化/helper外部state拒绝）。EDITION.txt更新为alpha.5修复/继承说明，分包均只含本版exe。manifest359 bytes SHA-256`8932284521d6e2045783f58467ac9f9054276a8535109ee6111826f05c928923`，本地sha256sum -c全OK。
- **CI/发布**：源提交`421c52c` checks run`52913327721`success；构建记录/发布说明提交`c74b913` checks run`52913580468`success，同提交tag push run`52914241955`success。**已发布GitHub pre-release [v0.5.0-alpha.5](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.5)**（release id504982960，publishedAt2026-12-31T06:14:08Z，target/tag ref`c74b9130af8941507e0411324ae93f4dcb757314`，draft=false/prerelease=true）；四资产服务端digest/大小与本地、README及发布说明一致：portable id976318777、17,620,049 bytes；CLI-only id976322550、15,270,075；GUI-only id976328739、15,469,104；manifest id976318432、359 bytes。归档仍来自构建源`421c52c`，后续文档提交不改资产。冻结GUI仅初始化，布局修复未在冻结exe内手工live；真实Tk源码测试/截图见[docs/evidence.md](docs/evidence.md)§17.3–17.4。

## 0.5.0-alpha.4 — 2026-12-31

### Changed

- **有限总轮数上限20→200**：`MAX_PASSES=200`，新增独立`MAX_BATCH_SIZE=20`。`validate_send_policy`对burst用`MAX_BATCH_SIZE`校验每批条数，用`MAX_PASSES`校验批次数与乘积≤200；steady轮数上限同为200。默认值全部不变（steady 1轮/25秒；burst每批8条×1批=8轮、批后65秒；429默认65秒/最多3次等待），仍只发送完整批次、无尾批。200是有限可选上限，不是建议一次跑满或安全配额；未增加无限模式或并发。
- **GUI**：`steady`轮数标签/Spinbox为1–200；`burst`每批条数Spinbox为1–20（标签动态），批次数Spinbox为1–200，只读总轮数显示乘积、超限提示“超过200轮上限”。说明文案动态使用上限值；alpha.3的按模式启用/禁用控件、派生公式、确认框/警告、同会话复测与仅401/403失效门禁不变。
- **CLI/模型**：`parse_mode_send_plan`中steady只解析轮数1–200；burst只解析每批条数1–20、批次数1–200、批后冷却0–300，乘积>200报错且完整批次；`parse_send_plan`的轮数上限动态取`MAX_PASSES`。argparse帮助同步`--passes`1..200、`--batch-size`1..20、`--batch-count`1..200、乘积≤200；越界/乘积超限在联网前退出2。版本升至`0.5.0-alpha.4`。

### Validation

- 离线**192项unittest通过**（`python -X utf8 -m unittest discover -s tests -q`，用时约15秒）；`python -X utf8 -W error -m py_compile hd2bluecoin/*.py tests/*.py`通过。边界用例更新：steady`--passes 200`与burst`10×20=200`接受；`--passes 201`、`batch_count=201`、`batch_size=21`拒绝；乘积`3×71=213`、`9×23=207`、`19×11=209`拒绝；原`9×3=27`现为合法且不再警告。覆盖client策略、gui_model解析与错误文案、CLI退出/警告及动态帮助文本、真实Tk Spinbox点击范围（passes/batch_count=200、batch_size=20）与流程。
- **边界**：仅离线mock/Tk测试；未对新上限或更大批量做真实账号/冻结GUI live，未验证200轮连续发送、429耗尽或服务端长期行为；每批≥9条历史失败边界警告仍保留，默认冷却与重试未放宽。

### Build/release status

- **clean-tree构建**：commit`0259c02fffdfb6dd5923ab16229058768ff2ce79`（`feat: raise finite round cap to 200 for alpha.4`）；BUILD_INFO version`0.5.0-alpha.4`、source_tree_dirty=no、UTC`2026-12-31T05:25:16.375056+00:00`、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no。构建内192 tests OK（14.096秒）；冻结离线smoke通过：版本、默认/burst 2×3干跑、合成UUID真实DPAPI保存→状态→删除、非法输入、protected-out、helper与GUI初始化；解压后再冒烟通过。
- **冻结边界探测**：对冻结便携目录的合成token/keyblock做dry-run（无奖励网络请求）：steady `--passes 200`与burst `10×20`均rc0、`passes_requested=200`、`max_requests=200`、`max_http_attempts_without_429=203`；steady201与3×71均rc2且错误含上限200，stdout/stderr不含token。
- **资产**：portable `f1859c6fd930114f247152fa0e7c0b5408ddf24d627f6eda42bea74145c4a128`（17,614,926 bytes，980唯一entries）；CLI-only `add85eab810e57474f858fd046a1893a224d6c48082e6eb0343eb9eb4a804dbb`（15,266,861 bytes，980唯一entries）；GUI-only `8e7659d6b1462a70981736cf615cf1946652777d8b17ee3f95c9672a024472e1`（15,463,934 bytes，980唯一entries）。CLI-only/GUI-only从同一已验证便携目录派生、未重编译，各自解压smoke通过（版本、默认+burst干跑、DPAPI往返、protected-out、GUI初始化/helper外部state拒绝）；EDITION.txt更新为alpha.4并采用有效burst `--batch-size 2 --batch-count 3`示例。manifest359 bytes SHA-256`cd3bcd7f5582dfea0a1b39fff071ab5f9c34655fd193f456615924d315c13dbf`，本地sha256sum -c全OK。
- **CI/发布**：源提交`0259c02` checks run`52908276618`success；发布说明/构建记录提交`7682805` checks run`52908603796`success，同提交tag push run`52908986608`success。**已发布GitHub pre-release [v0.5.0-alpha.4](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.4)**（release id504950520，publishedAt2026-12-31T05:30:27Z，target/tag ref`76828056ec8f071e40c06fc5c47ff76132e54f58`，draft=false/prerelease=true）；四资产服务端digest/大小均与本地和发布说明一致：portable id976156351；CLI id976157427；GUI id976161119；manifest id976156026。归档仍来自构建源`0259c02`，后续文档提交不改资产；新上限仍未实机live。详见[docs/evidence.md](docs/evidence.md)§16.3。

## 0.5.0-alpha.3 — 2026-12-31

### Changed

- **GUI按模式禁用不适用控件**：`steady`仅启用轮数与轮间冷却；`burst`仅启用每批条数、批次数、批后冷却。Tk `Spinbox.state`按模式切换；值变更trace同步只读派生标签；`_refresh_mode_controls`守卫已销毁控件。
- **burst参数改为每批条数×批次数**：新增`DEFAULT_BATCH_COUNT=1`与`batch_count_var`。`parse_mode_send_plan(mode,passes,interval,batch_size,batch_count,batch_cooldown)`只解析当前模式字段；burst忽略/不校验轮数、轮间冷却，要求每批条数与批次数为1–20整数且乘积≤20；总轮数由乘积得到，不再编辑。`passes`在burst返回乘积、`pass_interval`返回None；steady忽略全部批量/批数字段。每个批次完整，无剩余尾批。
- **确认/警告**：burst确认框显示`每批a条×b批=总轮数a×b`；每批≥9条新增失败边界警告（原冷却<60s警告保留）。运行日志burst写`pass_interval=ignored`、`batch_size/batch_count/batch_cooldown`；结果仍用总轮数。
- **CLI同步**：burst只用`--batch-size`、`--batch-count`（默认8、1，总8轮）与`--batch-cooldown`；`--passes`、`--pass-interval`仅steady，显式不适用flag退出2；steady显式批量flag亦退出2。dry-run JSON新增`batch_count`，burst的`pass_interval_seconds=null`；确认kwargs传推导后的总passes、默认25秒供低层忽略、batch_size/cooldown。批量≥9或冷却<60s打印警告。
- **报告**：`redeem_passes`新增`batch_count`（burst按总轮数/批大小上取整，产品路径总为精确乘积）；burst的`pass_interval_seconds=null`；`sanitize_report`保留batch_count。低层通用`redeem_passes(passes=...)`仍保留用于内部/测试；GUI与CLI不再把轮数作为burst基础输入。版本升至`0.5.0-alpha.3`。

### Validation

- 离线**192项unittest通过**（alpha.2的189+3：GUI Tk控件状态/派生算式1、CLI模式参数/乘积/冲突拒绝1、client策略校验1；另更新既有burst测试为完整批次）。覆盖：steady/burst控件disabled/normal交换、派生`3×2=6`/`8×2=16`/`9×3=27超限`/非法占位、切回steady清空派生并保留值、burst忽略非法旧steady字段；CLI `--batch-count`范围/乘积/不适用flag拒绝、默认8×1=8、4×5=20、9条边界警告；client报告batch_count及`pass_interval_seconds=null`。`compileall`、hygiene、`git diff --check`通过。
- **边界**：仅离线Tk FakeBackend/mock对话框与CLI mock；未对新参数、GUI控件交互或警告做真实账号/冻结手工live。

### Build/release status

- - **clean-tree构建**：`b6d73b3`之后的构建脚本首跑因冻结smoke仍使用旧`--passes`+burst组合而退出1（正是新CLI拒绝不适用参数）；修复提交`fda3f52d0b6285b23e0b83afcff6dbf9e72e6ec5`更新smoke为`--batch-size2 --batch-count3`并断言产品字段后重建成功。BUILD_INFO version0.5.0-alpha.3、source_tree_dirty=no、built_utc2026-12-31T05:14:04.347658+00:00、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no；构建内192 tests OK。
- **资产**：portable `96f1cae0954561bf21bc889acafd2b393cece653922f47a9002ce731b629ec77`（17,613,271 bytes，980 entries）；CLI-only `bc15b4f08ab8002be2c11d2cdc20957ba4696197554fd58f6f96a95c74994c97`（15,265,297 bytes）；GUI-only `3d27251736fdff8336383b08d3b67eb505471e7b35fa1ce01bbf52175bc95900`（15,462,360 bytes），各980 entries。冻结smoke：默认/burst dry-run（batch2×count3=6、pass_interval null、max attempts9）、非法输入、protected-out、helper、GUI初始化、合成UUID真实DPAPI保存/状态/删除；分包各自解压smoke通过。manifest359 bytes digest`03c3ea527c71df0e1eebb5a9f90c3497b55315776c72f037fea1eb5213f05167`，sha256sum -c通过。
- **CI/发布**：`fda3f52` checks run`52906912604`success，`3d22e7c` run`52906779025`success。**已发布GitHub pre-release [v0.5.0-alpha.3](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.3)**（release id504941028，publishedAt2026-12-31T05:17:01Z，target`5c19e34`，draft=false/prerelease=true）；四资产服务端digest/大小与本地/发布说明一致（portable id976110797；CLI id976116146；GUI id976116692；manifest id976110535）。发布文档CI run`52907113601`success；新参数交互仍未实机live。

## 0.5.0-alpha.2 — 2026-12-31

### Added

- **GUI同一会话反复测试工作台（用户反馈：四个单向推进页面不合理）**：确认抓取/加载签名材料是一次性系统准备，而测试阶段可在同一有效token上重复。结果页主操作改为“继续用当前会话测试”：保留内存token、keyblock、上次表单设置与已发起测试计数，返回`preview`可改奖励、轮数、`steady`/`burst`、批量、批后冷却、轮间冷却后再次确认发送；返回路径不重新抓取、不重新加载游戏exe/签名块、不额外探活、不清除关闭提示。测试结果显示“第N次测试”。
- **异常/失败后恢复**：发送过程抛出异常进入`send_error`时，如果内存会话仍存在，主操作为“返回预演（保留当前会话）”，可调整后再次发送；取消、空奖励、普通非200/422/404、429重试耗尽和发送异常都不清除token。仅当最后一条非占位活动结果status为**401或403**时判定当前token失效：结果状态明确提示，主操作改为“已失效：清除会话并返回开始”，隐藏/阻止“继续用当前会话测试”；不把429/网络/其他错误当失效。
- **显式结束确认**：`_request_end_session()`用默认“否”的警告框确认“结束并清除会话”；取消则保留全部内存状态，忙碌时不可结束。确认后只清内存token/keyblock并复位表单/提示，**不调用token_store.delete_token，不删除已保存的DPAPI加密保险库**。预览、计划错误、结果（有效会话）、发送异常和结束按钮共用该保护；401/403已失效的清除路径无需再确认。
- 诊断快照增加非秘密`session_test_runs`（本会话已发起测试次数）；运行日志记录retest复用sha8/runs_started且无请求，`[ui] user confirmed ...`增加`session_run=N`。无token/密文/签名进入新增内容。

### Changed

- 顶部步骤从四个单向前进标签改为`1 获取会话 → 2 预演设置 ⇄ 3 发送 / 结果`，并显示“同一会话可返回预演反复测试”。`_step_index`将sending/result/send_error归入第3阶段。
- 开始页流程说明、预演标题/会话行/状态/主按钮、结果说明与发送异常指南均改为可复用语义：首次预演仍显示“预演已就绪（尚未发送任何请求）”；已发起过测试再返回时显示“同一会话可继续测试（已发起N次，当前计划尚未发送）”且不再误称未发送过。预演主按钮首次为“确认发送（按上方轮数）”，复测时为“确认再次发送（按上方设置）”；结果原“完成”按钮被“继续用当前会话测试 / 结束并清除会话”等替代。
- 预览页结束按钮由直接清除改为需确认的`_request_end_session`；`gui_model.explain_send_error`由“重新开始抓取”改为优先保留当前会话返回预演核对，仍提醒不要立即重复发送。版本升至`0.5.0-alpha.2`；未改抓包、发送协议、429/连发默认、保险库格式或CLI行为。

### Validation

- 离线unittest **189项通过**（alpha.1的182 + 新增7：GUI Tk流程6、GUI模型1）；`compileall`、hygiene、`git diff --check`通过。新增覆盖：一次抓取后同一token/keyblock连续两次不同奖励/模式/冷却计划，确认第一次成功结果后返回预演，设置保留可修改，第二次真实走FakeBackend并确认仅1次capture/1次preview/2次redeem；预演状态从“尚未发送”切换为已发起N次；结束确认拒绝/接受、忙碌保护、绝不删除保险库；发送异常返回预演保留会话后可再次成功；401/403阻止复用并返回开始，429/422/404/200/None/占位不标失效；返回仅空闲且含内存token时生效；诊断仍脱敏并记录次数；发送错误指南更新。
- **仅离线验证**：Tk测试用FakeBackend/patch对话框，没有真实账号、新live发送、真实重新登录失效或冻结包手工点击验证。历史0.5.0-alpha.1的冻结smoke与真实探活缺失边界照旧，不将本轮mock称作线上验证。

### Build/release status

- **冻结构建（clean tree）**：`tools/build_portable.py`从干净detached worktree commit `b6d73b3c993681dd2ce7d9fa38c2d2e9848191d6`构建退出0，构建内置189项unittest OK。`BUILD_INFO.txt`：version0.5.0-alpha.2、source_tree_dirty=no、built_utc `2026-12-31T04:06:09.837524+00:00`、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no。合并portable `6c2f3c51bc3e81c9ba10a515d779cf59937588172df9ef6df0248f90df3be6a5`（17,605,111 bytes，980 entries）；CLI-only `1108837005fdf8362f8351c16c2c6625fdde07458fe612aea365cbd566418f68`（15,260,184 bytes，980 entries）；GUI-only `52287de002b3b624480ec1441719c0aed3e73e8713054af7db051dd8a7291a86`（15,455,521 bytes，980 entries）。
- **冻结smoke**：母包/解压ZIP的版本0.5.0-alpha.2、默认单奖励与burst计划、非法输入、受保护`--out`、helper外部state拒绝、GUI初始化和合成UUID真实DPAPI保存→status→删除均通过；分包各自解压smoke通过（CLI默认/burst/DPAPI；GUI Tk初始化ready）。冻结GUI只验证初始化，不验证本轮新增的反复测试点击流程；该流程由源码Tk FakeBackend测试覆盖。测试先遇旧`RelayDrainTests`已知Windows时序偶发一次，隔离通过、全量重跑189项OK，干净树构建内置全测再次OK；未改旧代理/测试。
- **CI与发布**：提交`b6d73b3`的checks run `52898589549` success。`SHA256SUMS.txt` 359 bytes，SHA-256 `00c90568d0463329667be1453a8213a193dea9231c958363e30a063fa4c5b72a`；三包暂存`sha256sum -c`通过。**已发布GitHub pre-release [v0.5.0-alpha.2](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.2)**（release id504889985，publishedAt2026-12-31T04:12:19Z，target`32b40d9`，isDraft=false/isPrerelease=true）；四资产服务端digest/字节数与本地/发布说明逐一一致（portable id975844401；CLI id975846112；GUI id975860019；manifest id975843994）。发布文档提交run`52898840187` success。新GUI复测流程仍未实机live；冻结GUI仅初始化smoke。

## 0.5.0-alpha.1 — 2026-12-30

### Added

- **HTTP 429 可恢复且有界等待重试**：`redeem_passes()` 默认 `rate_limit_cooldown=65.0` 秒、`max_rate_limit_retries=3` 次等待/整次运行。收到 HTTP429 且预算未用尽时等待后重试**同一待完成轮**，每次重试重新生成随机字段、当前微秒ct并签名；预算用尽才停止（`stopped_reason="rate_limited"`、`rate_limit_exhausted=true`）。`max_rate_limit_retries=0` 恢复旧版“429即停”。其他非200、空奖励、非`SignatureValid`、网络错误仍不重试。等待支持取消事件，取消后不再重试。
- **`burst` 短间隔连发后长等待模式**：`send_mode="burst"` 每轮仍只发所选单活动的一条POST；最多 `batch_size`（默认8，1–20）轮无批内停顿连续发送，每个满批后若仍有轮次则等 `batch_cooldown`（默认65秒，0–300），最后一批后不等。`steady` 保持轮间 `pass_interval`（默认25秒）。仅 burst 支持批参数；steady忽略。
- **CLI 新参数**：`redeem --send-mode {steady,burst}`、`--batch-size`、`--batch-cooldown`、`--rate-limit-cooldown`、`--max-rate-limit-retries`；新参数在dry-run/确认/探活前校验。dry-run显示模式与429策略，确认时实时打印429等待/恢复和满批长冷却进度。
- **显式选择的本机加密 token 保险库**：新模块 `hd2bluecoin/token_store.py`，Windows DPAPI当前用户范围。`save_token/load_token/vault_metadata/delete_token/default_vault_file`；默认路径 `%LOCALAPPDATA%\HD2BlueCoinCase\session_vault.dat`，测试环境变量 `HD2_BLUECOIN_VAULT_FILE` 覆盖。JSON仅version/protection/saved_utc/token_sha8/token_encrypted(base64 DPAPI blob)，无明文token；临时文件+fsync+`os.replace`原子保存，读取校验格式、DPAPI解密、UUID与sha8；错误泛化不回显秘密。GUI开始页默认关闭的复选框 opt-in；CLI `capture --save-token`、`token save --token-file`、`token status|delete`。CLI原有明文`--token-file`路径与文件不被删除。
- **签名只读探活与复用**：`probe_token()` 以同一签名材料、 Authorization/session、ct、X-Signature、Key_ID发GET `/api/FriendsV2/FriendCode`，不保留响应正文；返回state/status/hash_status/elapsed/token_sha8等。仅HTTP200→`valid`；401/403→`invalid`；429/5xx/404/204/网络错误等→`unknown`，不当作失效。CLI `redeem --saved-token` 在打印计划或发送前自动探活，valid继续，invalid退出1、unknown退出2，两者均不发奖励；`--json`计划含无秘密的`saved_token_probe`。`token probe`退出码0/1/2。GUI仅当保险库存在时显示“复用已保存 token（先探活）”，工作线程加载解密+探活，valid才进预览；invalid/unknown回开始页提示；不调用任何奖励发送。
- **报告/诊断字段**：`requests_sent`明确为实际HTTP尝试数（含429）；新增 `requests_succeeded`、`rate_limit_exhausted`、`rate_limit_events`、`rate_limit_waits`（完成的等待次数）、`rate_limit_cooldown_seconds`、`max_rate_limit_retries`、`send_mode`、`batch_size`、`batch_cooldown_seconds`、`cooldowns`（等待事件及waited），逐项新增`attempt`。仍保留`rate_limited`表示本次见过429。GUI诊断白名单保留新聚合字段与attempt，不导出token/密文/签名/请求正文。

### Changed

- 版本升至 `0.5.0-alpha.1`（`__init__.py`/`pyproject.toml`）。每轮只请求所选奖励的一条POST、抓取后关闭游戏提示、180秒排空、防火墙规则均保留。
- GUI预演页新增发送模式下拉框、批量与批后冷却输入；确认框展示模式、每批大小、冷却、重试上限和风险警告；结果标题/摘要区分HTTP尝试、成功数与429恢复/耗尽；发送页/结果文案移除旧的“429立即停止”“未重试”矛盾。**单轮发送时也提供“停止后续轮次”**，可在429冷却等待中立即取消（修复初实现仅多轮有停止按钮的交互缺口）。
- GUI默认steady传入`batch_size=None`时客户端忽略而非拒绝（修复初实现会导致真实GUI steady发送被策略校验阻断的问题）；CLI dry-run与真实发送共用`validate_send_policy()`，非法新参数退出2且不探测/不发送。
- GUI显式加密保存成功时状态区分DPAPI副本与内存；保存失败仍保留本次内存会话并显示提示/诊断；返回开始页把opt-in复选框恢复默认关闭。已保存的保险库不随完成/关窗自动删除，需`token delete`或手动删除。

### Security

- 默认仍不把GUI token写入磁盘；只显式opt-in才写DPAPI密文。DPAPI保护当前Windows用户下的静态文件，**不防同用户恶意软件/内存抓取/主动泄露**，也不提供服务端吊销；关闭游戏不吊销token，新登录使旧token失效。保险库持续保留至删除/覆盖；明文CLI token文件仍需用户自行删除。
- 探活只将401/403判失效；429/网络/其他意外状态一律`unknown`且阻止自动复用，避免凭一次瞬态错误误判并安全失败关闭。GUI/CLI日志与诊断不输出token或密文。

### Validation

- 离线unittest：**182项通过**（较alpha.2的135新增47项），`python -X utf8 -m compileall -q hd2bluecoin tests`与`git diff --check`通过。新增覆盖：429等待65秒后恢复同轮且payload/signature全新、整次运行预算、耗尽终止、0重试即停、跨轮预算共享、burst每满批等待且最后一批不等、少于批大小不等、steady仍按轮间、取消等待/单轮停止、非429错误即使有预算也不重试、进度事件、参数校验；探活GET路径/签名/方法/空body、200/401/403/429/404/500/204/网络分类、无token/正文泄露与输入校验；DPAPI真实往返与密文无明文、覆盖、删除、环境变量路径、损坏/截断/篡改/不支持格式失败关闭、错误不回显；CLI dry-run/确认新kwargs/实时进度/退出码、`--saved-token` valid/invalid/unknown及无发送、`token save|status|probe|delete`、capture opt-in/失败、真实临时vault CLI往返；GUI模式确认/kwargs/无效设置阻断、单轮停止按钮与实时事件、保存成功/失败、复用按钮仅存在时显示、valid→preview→显式确认、invalid/unknown不发送、加载失败泛化、脱敏诊断。
- 真实Windows DPAPI（当前环境）使用临时目录和合成UUID完成保存→状态→读取→删除；文件不含明文token/base64原文/hex原文。**探活仅离线mock opener，未访问真实线上接口；没有用真实token或真实账号测试本版新发送策略、GUI路径或冻结程序。**

### Limits / build status

- 默认65秒/8条/最多3次等待基于此前单账号、单活动、顺序请求的实测留余量（9是失败边界，完整恢复约58–60秒），不是服务端承诺或安全配额；跨账号、跨活动、并发、长期行为未验证。不存在无限重试；用户可显式降低冷却/提高重试上限（最高10），风险自负。
- GUI固定使用默认65秒冷却与3次等待上限，可在界面配置轮数、模式、批量与批后冷却；更细的429冷却/重试上限目前仅CLI参数。
- **冻结构建（clean tree）**：`tools/build_portable.py` 从干净detached worktree commit `1f6a6ad60852c372e79fb7ab2d144830b90e1fec` 构建；构建时内置unittest 182项通过。`BUILD_INFO.txt`: version0.5.0-alpha.1、source_tree_dirty=no、built_utc 2026-12-30T15:48:05.626432+00:00、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no。合并portable `1a2460c3d27d4c387acb03568bbd44ff14c938b62572d17aceae8c20a4473ce4`（17,598,756 bytes，980 entries）；CLI-only `8f84af4b85fdf331172768388f118b8e0d7bf0a6af9db2cc0212153fb1845881`（15,256,618 bytes，980 entries）；GUI-only `ba3e30fdd46fd25edc10d536ea1cc3a510a90d6b3b8e9155e6360e536f4861ab`（15,449,169 bytes，980 entries）。
- **冻结smoke**：母包/最终ZIP解压后版本0.5.0-alpha.1、默认单奖励dry-run、burst dry-run字段（passes5/batch2/batch_cooldown60/rate_limit_cooldown65/maxretries3/max_http_attempts_without_4298）、非法输入退出2、受保护`--out`、CLI/GUI helper外部state拒绝、GUI初始化ready均通过；便携/CLI-only包通过合成UUID的真实DPAPI保存→status→删除；全部离线、未用真实token、未联网。分包从同一已验证目录仅省另一exe并加EDITION.txt，各自解压smoke通过（CLI新功能；GUI Tk初始化ready）。
- **CI与发布**：功能/构建提交`1f6a6ad`的GitHub Actions checks run `52784355657` success；发布说明提交`be18668`的run `52784869260` success。`SHA256SUMS.txt` 359 bytes，SHA-256 `da3ca0d98ae8c35f7b52c105eae3ff360af1be07f92b7460cd981acdf493f4df`；三包本地暂存`sha256sum -c`通过，归档无秘密/保险库文件或PENDING占位。**已发布GitHub pre-release [v0.5.0-alpha.1](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.1)**（release id504163046，publishedAt2026-12-30T16:00:04Z，target`be18668`，isDraft=false/isPrerelease=true）；四资产服务端digest/字节数与本地暂存、发布说明逐一一致（portable id972597693；CLI id972602385；GUI id972609192；manifest id972597184）。新发送策略/线上探活/保险库复用仍未实机live，alpha.2历史资产不改。

## 0.4.0-alpha.2 — 2026-12-30

### Added

- **GUI 抓到 token 后显示可关闭游戏提示（行为新增）**：收到抓取进度事件 `captured` 时，立即在状态卡显示并持续保留精确提示 **“token已获取，现在可以关闭游戏，但是重新登录需要重新获取token”**。提示以独立、醒目的加粗标签呈现，因此在紧接其后的 `cleanup` 事件覆写“正在恢复系统…”状态、以及后续预演/发送/结果页期间都不会消失；点“完成”/“不发送，结束并清除会话”/重置、清理完成或抓取失败时隐藏。此提示只改进告知，不改变 token 生命周期、发送机制或网络恢复流程。
- 提示依据：早期研究 `THIRDPARTY-HD2BLUECOIN-RE-2026-12-05.md` §12.4.3–12.4.8 在自有测试号实测，强杀、`WM_CLOSE` 与游戏内菜单 Quit 后 token 仍可用于只读请求；建立新的登录会话（同机即便更换账号）后旧 token 返回 401。实测范围有限且服务器策略可能变化，因此提示同时强调“重新登录需要重新获取 token”。若用户在恢复等待期间正常退出游戏，既有连接随之关闭，排空通常可提前完成；发送仍需用户明确确认，产品未新增自动发送或后台模式。

### Changed

- 版本升至 `0.4.0-alpha.2`。单轮单选奖励 mixId 的发送机制沿用 alpha.1（默认超级货币，每轮只发所选活动 1 条 POST，`--passes 1..20` 默认冷却 25 秒，429/失败即停）；未增加短间隔连发后长等待模式，未改变 180 秒排空默认值。

### Validation

- 离线：**135 项** unittest 通过（较 alpha.1 的 133 新增 2 项）：验证 `captured` 事件即显示且文本与要求逐字一致，`cleanup` 恢复阶段仍保留，完整 GUI 流程（预演→发送→结果）持续可见，重置后隐藏；抓取在 token 事件之后若失败则隐藏，避免在未交付 token 的错误页误导。`compileall`、hygiene、whitespace 通过。独立全测首次运行遇到一次既有 `RelayDrainTests` Windows 关闭监听瞬时断言失败（alpha.1 已记录的旧测试，未修改），重跑135项 OK；随后干净树构建内置的全测再次135项 OK。
- **冻结构建**：合并便携包由干净树 commit `a6ebbc511cbd846768d783ac270952c36da73f6a` 构建（`BUILD_INFO.txt`: `version: 0.4.0-alpha.2`, `source_tree_dirty: no`, 2026-12-30T14:41:45Z, Python 3.13.9 / PyInstaller 6.16.0, 未签名）。980 entries、17,553,753 bytes，SHA-256 `2786360cac3033aba72effc3e15ab40493b2e87868b115395660ae2a0bb13961`。冻结 smoke：版本 `hd2-bluecoin 0.4.0-alpha.2`、默认单选 dry-run、非法输入退出2、受保护 `--out`、CLI/GUI helper 外部 state 拒绝、真实 Tk GUI 初始化（`system_level=ready`）、最终 ZIP 解压后版本/dry-run均通过。
- **发布分包**：CLI-only `1ec0bb0018107c41a48f64eb8444e01f1b35d2cf6782478d77edc64d86ea8066`（15,231,486 bytes）与 GUI-only `074142c5b8eafb6c6321bdf81a66ced0f3a121c3385a941e5bb18180ab5571b7`（15,419,716 bytes），各980 entries；从同一已验证便携目录仅省去另一入口并加 `EDITION.txt`，各自解压通过离线 smoke（CLI 版本/单奖励 dry-run/受保护输出；GUI 初始化/helper）。LF `SHA256SUMS.txt` 359 bytes、SHA-256 `bcb68d999ef6f3c4daaa68e11a60fdb54af3773a9c7ab4b794fae1a52a5e32cb`；暂存 `sha256sum -c` 三包 OK。
- **CI 与发布**：功能/构建提交 `a6ebbc5` 的 GitHub Actions `checks` run `52772361870` success；发布说明/校验值提交 `4906930` 的 run `52772776057` success。已发布 GitHub pre-release [v0.4.0-alpha.2](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.4.0-alpha.2)（target `4906930`，`isDraft=false/isPrerelease=true`，四资产服务端 digest/字节数与本地一致；完整表见 `docs/evidence.md` §10.6）。alpha.2 的新提示仅由离线 Tk 事件/流程测试与冻结 GUI 初始化冒烟覆盖，未用真实抓包对提示做实机确认；alpha.1/alpha.2 的冻结程序未做真实奖励请求 live，不改变该边界。
- **发布后追加 live（2026-12-30 23:01–23:07 HKT，自有测试号）**：在游戏已关闭后复用同一条新抓取的 token，固定活动 `2140130854`、顺序无并发：初始baseline **9成功→第10条429**；从429结束等待 **75.0s** 后 **9成功→第10条再次429**；随后主动每批9条、从上一批最后成功结束起等 **75s** 连做3批，**27/27 HTTP200/SignatureValid/rewarded、0条429**（共45条成功×10，2条边界性429）。证明75s后容量恢复为完整9条且短周期反复多批可行；未修改产品行为/alpha.2资产，详细时间线、边界见 `docs/evidence.md` §11。
- **追加：429最短恢复边界（自有测试号，源码client私有探针，固定单活动顺序）**：重新抓取 fresh token，游戏关闭后同一token有效。自适应+独立确认共84请求：**72 rewarded、12 HTTP429**，全部SignatureValid，奖励均×10。完整9条→429后，等37.8s首条仍429；另一完整9条后等38.71875s可成功但仅2条；等58.0006s独立确认9/9成功→第10条429，59s亦9/9。只有2条成功后再等37.796875s可再成功7条（2+7=9）。说明**最早再次成功约38–39s（仅部分额度），完整恢复实测约58–59s**，更像约一分钟滑动窗口逐条释放；约38s不能用于整批冷却。新增/边界详见 `docs/evidence.md` §12；未改产品模式。

## 0.4.0-alpha.1 — 2026-12-30

### Changed

- **发送机制改为每轮单选一种奖励 mixId（行为变更）**：`redeem` 每轮只发送所选奖励对应的一个活动、**1 条签名 POST**；不再默认在一轮内依次请求三个活动。默认奖励为 `2254107389`（超级货币，活动 `2140130854`）。
- **CLI**：新增 `--mix-id`（别名 `--reward-mix-id`），允许值 `2254107389` 超级货币→`2140130854`、`1276729503` 奖章可用余额→`170839374`、`2398121714` 奖章累计总数→`170839374`（同一活动别名；服务器仍同时返回两个奖章计数）、`3608481516` 申购点→`1967761220`。非法值由 argparse 拒绝（退出 2，不联网）。dry-run/计划/人工与 JSON 报告显示 `reward_mix_id`、唯一活动与总请求上限 `passes`（≤20，而非 60）。`--delay` 仍接受用于低层多请求 API 兼容，但单选路径每轮一条请求，无轮内延迟。
- **GUI**：预演页新增只读下拉框“奖励类型（单选）”，显示中文奖励名、原始 mixId 与对应活动；默认超级货币。可在奖章余额、申购点、奖章累计总数别名之间选择；确认框明确显示所选 mixId/活动、每轮 1 条、总请求数与冷却合计；发送页、结果表和完成摘要均按单奖励调整。奖章选项附说明：两个奖章 mixId 来自同一活动，只发一次并同时返回两项。
- **报告与诊断**：`redeem_passes` 新增参数 `reward_mix_id` 并在报告顶层返回；`activity_total` 等于所选活动数×轮数（产品路径即轮数）；GUI 脱敏报告保留 `reward_mix_id`。低层 `redeem()` 与 `redeem_passes(activities=...)` 仍保留通用多活动能力供测试/高级调用；产品 CLI/GUI 始终传 `reward_mix_id`。
- 环境变量门控的 GUI live 控制器新增 `HD2_BLUECOIN_GUI_LIVE_MIX_ID`（维护者验证用，默认 `2254107389`）并在预览状态记录所选 mixId/活动。版本升至 `0.4.0-alpha.1`。

### Validation

- 离线：**133 项** unittest 通过（较 rc.2 的 123 新增 10 项），覆盖四 mixId 映射与别名、每轮仅请求映射的唯一活动、单轮=1请求、无轮内延迟、多轮=轮数条请求、失败不尝试其他奖励、非法/冲突选择不调用 opener、CLI `--mix-id`/别名/非法值、GUI 下拉选项/确认提示/可访问别名/非法选项阻断/发送 kwargs/结果与脱敏报告。
- **冻结构建**：合并便携包由干净树 commit `8e35be0750f11be52666d50a32d79a70b0ad31bf` 构建（`BUILD_INFO.txt`: `version: 0.4.0-alpha.1`, `source_tree_dirty: no`, 2026-12-30T13:59:10Z, Python 3.13.9 / PyInstaller 6.16.0, 未签名）。980 entries、17,549,186 bytes，SHA-256 `b44ed7d1b80a9a885fe5ff5879a1bb4c48b6ce16935316bef424eb7f48893e10`。构建时 133 项 unittest 通过；冻结 smoke 校验 `--version`、默认单选 dry-run（`reward_mix_id=2254107389`, `activities=[2140130854]`, `max_requests=1`）、非法输入退出2、受保护 `--out` 拒绝、CLI/GUI helper 外部 state 拒绝、GUI Tk 初始化（`system_level=ready`），以及从最终 ZIP 解压后的版本/dry-run。
- **发布分包**：从同一已验证便携目录派生 CLI-only（`23d49ec49c151c396aaae71976ab61722c3859ab4f806c31c8876d2d00da8c85`, 15,227,543 bytes）与 GUI-only（`767d9d65e1b0e23371cfd30ed49adcb066cc1c8f12a1ebad45d6cfb7398c0f06`, 15,415,148 bytes），各 980 entries；仅省去另一个 exe 并加 `EDITION.txt`，不重新编译。分别从 ZIP 解压通过离线冒烟：CLI 版本/单奖励 dry-run/受保护输出；GUI 初始化 `app_version=0.4.0-alpha.1, phase=start, root_children=1, system_level=ready` 与 helper 目录外 state 拒绝。三个 ZIP 与 LF 换行的 `SHA256SUMS.txt`（359 bytes, SHA-256 `f7b103e53997168043dbcab8d3591199e0770c920712b000ffdeba2a7cba2530`）随 alpha prerelease 发布。
- **构建观察（既有测试时序）**：构建期间 `RelayDrainTests.test_stop_grace_keeps_accepted_tunnel_until_peer_closes` 在 Windows 上偶发 `connect_ex` 在 accept 线程退出后的极短窗口仍返回 0；独立重跑该测试/类通过，随后完整构建的 133 项全测通过。本版未改该既有测试或代理实现，只如实记录该离线断言的非确定性；alpha 发布依据为实际成功的完整构建和离线冒烟。
- **CI**：提交 `e062482`（功能实现，run `52764221102`）、`3b0fa4b`（便携说明/冒烟初始修改，run `52764374447`）、`8e35be0`（构建 dry-run schema 修正，run `52764550317`）、`aa570cf`（发布说明与校验值，run `52765406301`）的 `checks` 均 success；发布与 API 核对见 `docs/evidence.md` §9.6。
- **alpha 边界与发布**：`0.4.0-alpha.1` 为功能候选 alpha，**尚未对新的单奖励发送机制做真实发送 live**；已发布为 GitHub pre-release（tag `v0.4.0-alpha.1`，target `aa570cf`，`isDraft=false/isPrerelease=true`；四资产 API 报告 digest/字节数与本地一致），保留历史 `v0.3.0-rc.2` 预发布及其实测记录不变。

## 0.3.0-rc.2 — 2026-12-30

### Fixed

- **消除抓包时反复弹出的 Windows Defender 防火墙询问**：冻结 exe 现在在监听非回环 IPv4:443 **之前**，通过既有的同一次 UAC 提权助手添加一条最小入站放行规则：当前 exe 的绝对路径、TCP 本地端口 443、动作 Allow、`Profile Any`、已启用，显示名 `HD2 BlueCoin Case Capture Relay <路径哈希>`，组 `HD2 BlueCoin Case`。Windows 见到匹配规则后不再为本次监听另弹“是否允许访问网络”；比用户点 Allow 后系统自动生成的 TCP+UDP 全端口规则更窄。
- **修复触发时序**：`capture.py` 原先先启动 CRL/TLS 中继请求 UAC；现在先生成证书/state，再调用提权助手（防火墙规则 → CA → hosts），成功后父进程才构造并绑定中继。若 arm 后 CRL/中继启动失败，仍走提权 `disarm` 还原 hosts 与 CA 并停止已构造的服务，返回 `services_start_failed`；不会留下半启动状态。arm 失败或 UAC 未启动则不创建任何监听。

### Changed

- **规则范围与生命周期**：只在 `runtime.is_frozen()` 的便携 exe 上创建，源码模式不给 `python.exe` 放行；程序路径只取助手自身已解析的 `sys.executable`，不从 state/命令行读取任意目标。助手创建前后校验规则数量、程序与端口，arm 内后续步骤失败时尽力删除本次新增规则。正常 `disarm`/`cleanup` **有意保留**该规则（删除发生在中继仍可能排空 180 秒之前）；同一目录 CLI/GUI 各自一条，旧解压路径规则不自动删除。管理员可用 `Get-NetFirewallRule -Group 'HD2 BlueCoin Case' | Remove-NetFirewallRule` 清理本产品组。
- **调研结论（不照抄不存在的参考实现）**：`hd2-proxy-toolkit` 全仓没有防火墙规则/提示处理代码。它曾在本机 5 个 exe 路径触发 Windows 自动放行（注册表原始规则为 `TCP Query User…` / `UDP Query User…`，`Defer=User`，Profile=Public）；常用路径此前已允许，所以后来不再问。本产品的多个旧路径也有同类自动规则；换版本/解压路径会更频繁触发。
- GUI 抓取阶段/准备说明与 `services_start_failed` 错误说明、CLI capture/cleanup 帮助同步；版本号升至 `0.3.0-rc.2`。README、SECURITY、PORTABLE_README 增加规则范围、保留原因、查看/移除命令及源码跳过边界。
- 离线测试由 111 项增至 **123 项**：新增非冻结跳过、冻结仅针对已解析 exe 的窄脚本/环境/失败清理、规则名稳定性与前缀校验、PowerShell 参数、arm 顺序与失败回滚；抓包新增“helper arm 先于 CRL/代理启动”、arm 失败不启服务、arm 后代理/CRL 启动失败仍 disarm 且不保留服务、防火墙日志语义等用例。

### Validation

- 离线：123 项 unittest、`compileall`、仓库 hygiene 与 `git diff --check` 通过；不访问真实网络、不弹 UAC。
- **最终冻结包 `0.3.0-rc.2`**：`hd2-bluecoin-case-0.3.0-rc.2-windows-x64-portable.zip`（16.7 MiB、980 entries，**SHA-256 `ac782b7240db95ccaa782dbdfd5b43d74eb9a7739857ab98806066a122491461`**）；`BUILD_INFO.txt` 为 commit `59748bf96fab28d057d405543112ea091442d043`、`source_tree_dirty: no`、Python 3.13.9 / PyInstaller 6.16.0、未签名。构建时 123 项测试、冻结 CLI/GUI 离线冒烟及 ZIP 解压后 dry-run 通过。
- **冻结 CLI live（全新解压路径，提取前该路径规则 0）**：`capture --out <私有文件> --launch-game --timeout 180` 退出 0、224.988 s；日志先报 `minimal Windows Firewall allow rule ready ... inbound TCP 443 only`，随后 armed、CRL/中继监听、抓到 token（值不显示）、`cleanup helper: hosts_clean=True cert_removed=True`、`relay drain: drained=False waited=181.525s graceful_closed=2 force_closed=0`、`cleanup complete`；私有 token 核对长度 36 后删除。CUA 在排空期间及返回后约 100 s 截图均为飞船菜单、无 Error，游戏 Responding。
- **防火墙原始规则（两产品历史/前后对照）**：修复前全机 raw rule value 921 条，其中 22 条 `Defer=User` 自动询问规则（`TCP Query User…` + `UDP Query User…`：参考工具 5 个路径 10 条、本产品 6 个旧路径 12 条；另 1 条是无关的 crs-handler 出站 Block）。rc.2 冻结 CLI 运行期间及结束后 raw=922（+1），新路径仅一条 `HD2 BlueCoin Case Capture Relay 895e7386a7`：入站/TCP/LocalPort 443/Allow/Any Enabled/仅该 CLI exe；自动询问规则仍 22。
- **冻结 GUI live（env-gated `LiveTestController`，非真实鼠标）**：重试从无游戏进程的干净状态启动 `HD2 Blue Coin Case.exe`，app_version `0.3.0-rc.2`，armed 3.83 s、打开游戏请求 4.61 s；`capture_outcome`：`hosts_clean=true, cert_removed=true, elapsed_seconds=226.224, drain_complete=true, drain_seconds=180.422, drain_force_closed=0, drain_graceful_closed=1, token_sha8=0a9d880b, token_length=36`。预演后自动回答确认框为是，1 轮 3/3 条 HTTP 200 / `SignatureValid` / accepted / rewarded（×10；2+2；×100，服务器决定），`token_cleared=true`、warnings 空、退出码 0、`system_level_after_reset=ready`；结束时 CUA 截图在飞船菜单、Responding、无 Error。该 GUI 路径的规则为第二条 `HD2 BlueCoin Case Capture Relay f87bed62ad`，同为入站 TCP 443 + 该窗口 exe；两种 exe 各自规则同时存在时 raw=923、custom=2、自动询问规则始终 22——没有新增 TCP/UDP 自动询问对。
- **测试工具故障与恢复（不是产品失败）**：首次 GUI runner 在 armed 时试图关闭此前 CLI 启动的游戏，`CloseMainWindow` 8 s 超时后 `Stop-Process -Force` 只等 2 s 就判定仍存活并中止，随后自行终止了 GUI；因强制杀进程留下 armed state/hosts/CA。私有 runner 不是产品；用冻结 CLI `cleanup` 退出 0：`hosts_clean=True cert_removed=True`、`stale capture cleaned`，状态 ready。随后改从无游戏运行状态重试（由 GUI 的打开游戏按钮启动），上述完整 GUI live 通过。
- **最终清理**：两套 live 结束后删除临时解压路径的两条 `HD2 BlueCoin Case` 测试规则（用管理员提权脚本；非提权 PowerShell 正确被 Windows 拒绝），核对 raw 回到 921、该路径规则 0、custom=0、22 条旧自动询问规则未动；hosts 标记不存在、capture state 不存在、443/CRL 端口无监听、私有 CLI token 不存在、`inspect_system_status()=ready`，游戏进程保持运行。实现、日志与完整对照见 [docs/evidence.md](docs/evidence.md) §8。
- **CI**：产品/构建提交 `59748bf` 的首次远端测试暴露一个仅测试侧的临时目录别名假设（GitHub runner 临时路径未解析 vs `.resolve()` 哈希不同），测试修正 `f815d12` 未改产品源码；最新 run `52580887451` 在 `f815d12` 上 Unit tests / Compile all / Hygiene guard / Whitespace check 全绿。已验证 ZIP 仍由 `59748bf` 干净树构建，无需重建。
- **GitHub Release 已发布**：首个预发布版 [v0.3.0-rc.2](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.3.0-rc.2) 提供 `hd2-bluecoin-case-0.3.0-rc.2-windows-x64-portable.zip`（合并包，SHA-256 `ac782b72…1461`，与实机验证版逐字节一致）、`...-cli.zip`（CLI-only，`3d60f981…0239`，15,214,659 bytes）与 `...-gui.zip`（GUI-only，`0c452b6d…06b5`，15,400,393 bytes），以及三包的 `SHA256SUMS.txt`。两个分包由同一已验证 clean-tree 便携目录派生：保留对应 exe 与共享 `_internal`，仅省去另一个 exe 并附 `EDITION.txt`；分别通过离线冒烟（CLI 版本/预演/受保护 `--out`，GUI Tk 初始化/版本/helper 外部 state 拒绝）。合并包未重打包。

## 0.3.0-rc.1 — 2026-12-30

### Added

- **同一次抓包、受控重复发包**：`client.redeem_passes()` 在同一个 session token 上顺序执行明确请求的 1–20 轮；每轮仍最多 3 条活动 POST，每条重新生成随机字段并重新签名。CLI 新增 `--passes N`（1–20，默认 1）与 `--pass-interval SECONDS`（默认 25 秒）；GUI 预演页可选择轮数与轮间冷却，确认框会明确显示总请求数、冷却合计与限流风险。
- **失败即停与取消**：任何非 rewarded（含 HTTP 429、空 rewards、网络错误）立即停止全部后续轮次，不自动重试、不并发。GUI 多轮发送时提供“停止后续轮次”（当前一轮完成后停止）；关窗也会请求停止后续轮次。报告增加 `passes_requested`、`passes_completed`、`pass_interval_seconds`、`rate_limited`、`cancelled` 与逐项 `pass_index`；429 响应可记录截断的 `Retry-After`。
- **抓包收尾可观测性**：`CaptureResult` 与 `complete` 事件增加 `drain_complete`、`drain_seconds`、`drain_force_closed`、`drain_graceful_closed`；GUI 诊断白名单与报告 JSON 包含这些聚合字段与重复发包聚合字段。
- **GUI 环境变量门控 live 自测**新增可选 `HD2_BLUECOIN_GUI_LIVE_PASSES` / `HD2_BLUECOIN_GUI_LIVE_PASS_INTERVAL`，默认仍为 1 轮、25 秒冷却，供维护者验证多轮路径（普通用户不要设置）。

### Fixed

- **抓包后的 Error 56 连接中断（缓解，默认宽限最终为 180 秒）**：`CaptureProxyServer.stop(grace=180)` 先关闭监听、停止接收新连接，让已接受的游戏 TLS 隧道在宽限期内继续双向转发；到期后不再直接硬切，而是让 relay 线程退出循环，向游戏与上游发送 TLS `close_notify` 并在限定时间内等待关闭；只有仍未结束的连接才硬关闭。收尾顺序仍是 hosts 验证干净 → 移除临时 CA → 停中继。实测表明 10 秒与 60 秒宽限都不足以稳定覆盖游戏启动/登录阶段；180 秒让游戏进入飞船并保持稳定。
  - 2026-12-30 源码实机 A（仅排空、到期硬切）：`drained=False waited=10.003s force_closed=2`；CUA 截图显示启动阶段 `Error: 7 / communicate with our server`。说明只等待、不优雅关 TLS 不够。
  - 源码实机 B（10 秒宽限 + `close_notify`）：`drained=False waited=11.379s graceful_closed=2 force_closed=0`，独立检查干净；CUA 截图显示游戏进入飞船主界面、无 Error 弹窗（该次为成功样本）。
  - 冻结 CLI 实机 C（同 10 秒宽限、同 close_notify，`0.3.0-rc.1` 中间构建）：`waited=11.713s graceful_closed=2 force_closed=0`，清理也干净；但游戏在过场结束后仍显示 `Error: 7 / communicate with our server`。**因此 10 秒 + close_notify 不能保证消除断连。**
  - 源码实机 D（`drain_seconds=60`）：`waited=61.077s graceful_closed=2 force_closed=0`，该次抓包返回时游戏已在飞船 UI，结束后再等待 20 秒仍稳定；一度据此把默认改为 60 秒。
  - 冻结 CLI 实机 E（`6958766` 的 60 秒默认构建，ZIP SHA-256 `58d255e7…5d98e63`）：`waited=61.413s graceful_closed=2 force_closed=0`，清理干净；但过场仍在播放，过场结束后再次出现 `Error: 7`。**所以 60 秒也不可靠。**
  - 源码实机 F（内部 `drain_seconds=180`）：`elapsed_seconds=212.992, waited=181.105s, drained=False, graceful_closed=1, force_closed=0`；抓包返回时游戏已在飞船菜单，20 秒后仍稳定、无 Error。最终默认 `DEFAULT_DRAIN_SECONDS=180`，并放宽校验上限至 300 秒；最终冻结包复验见证据 §7.5。
  - relay 的短超时 `recv` 现在把 `BlockingIOError` / `SSLWantReadError` / `SSLWantWriteError` 当作暂时唤醒；用真实 TLS 回环夹具连续压测 30 次转发通过，修复了改造中一度出现的零星丢响应。

### Changed

- 默认轮间冷却设为 **25 秒**（低于该值的显式配置会在 CLI/GUI 提示限流风险）；默认仍为单轮，向后兼容旧版观察到的单次 3 条路径。版本号升至 `0.3.0-rc.1`。
- 离线测试增至 **111 项**：新增真实 TLS 排空/到期 close_notify 测试、重复轮次签名复用/冷却/429/取消/空奖励/边界测试、CLI 多轮计划与报告测试、GUI 模型解析与多轮结果/取消/无效设置测试。

### Validation

- **源码 live（作者自有测试号，用户明确授权）**：同一 token 文件跨多个独立 CLI 进程复用；2 轮（轮间 5 秒）6/6 条均 HTTP 200 / `SignatureValid` / rewarded；改用最终默认策略的 2 轮（默认 25 秒）6/6 条同样全部 rewarded（中间活动数量由服务器返回，见 evidence §7）。
- **频率上限探测（顺序请求）**：两个独立周期都在 **9 条成功请求后，下一条收到 HTTP 429**；429 无 body/无 `Retry-After`，`HashStatus: SignatureValid` 但状态码非 200，因此 `accepted=false, rewarded=false`，程序立即停止且未重试。停止并空闲约 **69–75 秒**后，下一条单请求恢复 200。详见 [docs/evidence.md](docs/evidence.md) §7。
- 以上为自有测试号、当前时间窗口内的观测；服务端精确算法/其他账号/长期行为未知。
- **最终冻结构建 `0.3.0-rc.1`（commit `ba7f380`，ZIP SHA-256 `52feaaf1ff1473a9670a3e9eae4f9779f7c001a5a3ca092156e5a6b27bef7d92`，未签名）**：构建时 111 项 unittest、冻结 CLI/GUI 离线冒烟与解压后 dry-run 通过。冻结 CLI `capture --launch-game` 默认 180 秒宽限：`waited=181.143s graceful_closed=2 force_closed=0`，CUA 截图在返回时及 20 秒后均为飞船菜单无 Error；冻结 GUI env-gated live 以 2 轮/25 秒冷却完成：`drain_seconds=181.44, graceful_closed=1, force_closed=0`，`capture_outcome` hosts_clean/cert_removed/drain_complete 全 true，报告 2/2 轮、6/6 条 HTTP 200/SignatureValid/rewarded，`token_cleared=true`、warnings 空、退出码 0，清理后状态 ready。冻结 CLI（中间构建 `df20423` 同 client）也以 `--passes 2` 得到 6/6 rewarded。

### Limits

- 仅自动测试了顺序请求与并发为 0 的路径；未实现并发、无限重试或自动重试 429。精确的限流窗口非公开协议，不能视为永久上限；服务端可能调整。
- GUI 多轮路径的离线/mock、源码 live 与最终冻结 GUI 的 2 轮 live（6/6 rewarded）均通过；最终便携包校验值与冻结 live 聚合见 evidence §7.5。仍未做真实鼠标点击、手工确认对话框点击、无 Python 干净 VM 或代码签名/Release。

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
