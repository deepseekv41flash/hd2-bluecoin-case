# 开发与维护交接档

> **快照日期**：2026-12-31（Asia/Hong_Kong）
>
> **仓库**：<https://github.com/deepseekv41flash/hd2-bluecoin-case>，默认分支 `main`，PUBLIC，`GPL-3.0-only`
>
> **前基线提交**：`fb54720b100205a5702f3a04366d382d1b8b3fd0`（`0.2.0-rc.1`）；rc.2 的代码/构建提交为 `59748bf96fab28d057d405543112ea091442d043`，最终文档提交以 `git log` 为准；下方 rc.1/0.2.0 记录保留为已验证基线
>
> **当前版本与形态**：`0.5.0-alpha.6`（GUI奖励下拉框收敛为超级货币/奖章/申购点三项，不再把奖章的累计计数别名2398121714列为第二选项；CLI --mix-id仅接受三个规范ID，底层兼容映射保留。开始页新增带默认否确认的“删除已保存 token”，仅删本机DPAPI保险库并取消自动保存勾选，不撤销会话/不清内存）。源码测试**195项通过**；继承alpha.5固定操作栏/滚动区与alpha.4的200上限。仅离线测试、源码Tk截图与临时DPAPI保险库实际删除验证，未对真实抓包冻结GUI手工live；未签名无自动更新。

这份文档给下一会话或下一位维护者直接接手用。聊天记录不是前提；先读本文，再按需查 [README](../README.md)、[SECURITY](../SECURITY.md)、[evidence](evidence.md)、[CHANGELOG](../CHANGELOG.md) 和源码。

## 0.5.0-alpha.6 最新交接（2026-12-31，优先阅读）

> 本段优先于历史。用户指出GUI奖励下拉框把共用活动170839374的奖章余额/累计总数列为两项可能误导，并指出GUI没有直接删除已保存token的选项。两项均已修复。

### 奖励选项

- `client.SELECTABLE_REWARD_MIX_IDS=(SUPER_CREDITS_MIX_ID, MEDALS_AVAILABLE_MIX_ID, REQUISITION_MIX_ID)`即三实际奖励。`KNOWN_REWARD_MIX_IDS`/`REWARD_MIX_TO_ACTIVITY`仍保留4个已观测ID；`activity_for_reward_mix`仍接受4映射以便底层兼容/响应解读，错误允许列表用3规范ID。
- `gui.REWARD_OPTIONS`与`REWARD_LABELS`删掉`MEDALS_TOTAL_MIX_ID`，奖章标签“奖章 Medals · mixId 1276729503 · 活动 170839374”。下拉框说明改为“奖章发奖由170839374一次完成，响应同时列127...可用余额与239...累计总数；只发一次奖励；239不是第二选项”。确认框`medal_note`只对规范奖章ID显示“一次发奖的两项记账，不是两次奖励”。
- `cli.py` choices改用`SELECTABLE_REWARD_MIX_IDS`；2398121714现在和未知值一样argparse invalid choice退出2（不读token/不联网）；help只列三个奖励并注明响应另有累计计数。结果解析仍可展示两项奖励。

### GUI删除已保存token

- `_build_start`提前读取一次`vault_metadata`并复用。存在保险库时显示“复用已保存 token（先探活）”和`_body_refs["delete_saved_token_btn"]`“删除已保存 token”；复用仍需can_capture，删除在needs_cleanup/blocked等状态也显示，忙碌时两按钮禁用；无保险库均隐藏。
- `_delete_saved_token`：busy直接返回；无保险库显示提示并重绘不弹窗；有保险库弹`messagebox.askyesno(icon="warning", default="no")`，标题“删除已保存的 token？”，消息含sha8（可读时）或“无法读取/格式不支持”，明确永久删本机DPAPI副本、不撤销服务器会话、不影响当前内存会话与游戏登录。取消只记`[ui] saved-token delete cancelled`。
- 确认后记`[ui] saved-token delete requested`并调用`token_store.delete_token()`（无参使用默认/测试覆盖路径）。成功：`save_token_var=False`、`vault_saved_for_session=False`、info_message设删除/已不存在结果并`_render`；按钮、已保存信息消失；内存token/keyblock/根状态不清。已不存在返回False按无害no-op显示提示。
- `TokenStoreError`：记`[vault] delete failed: TokenStoreError`（不含异常原文），`messagebox.showerror("删除失败",...)`提示权限重试/CLI `token delete`，不改勾选/保险库/内存状态，不重绘。其他页面/发送逻辑不变；版本alpha.6。

### 验证与边界

- 全量`python -X utf8 -m unittest discover -s tests -q` **195 tests in 13.847s OK**（alpha.5的193+2 GUI删除用例）；`py_compile -W error`、hygiene、`git diff --check`通过。
- 新增/修改测试覆盖：GUI三规范选项及旧别名拒绝；奖章规范选项请求127/活动170839374并说明响应成对非两次奖励；CLI仅三个choices，239与12345退出2；client4已知映射+3selectable；删除按钮存在/隐藏/损坏仍可删/忙碌禁用/needs_cleanup仍可删、取消、成功、再点无操作、失败保留状态且无秘密；既有结束会话“不删保险库”断言保持。
- 手动真实Tk探针：临时目录设`HD2_BLUECOIN_VAULT_FILE`，真实DPAPI保存合成UUID；GUI两按钮显示，确认default=no，成功删除后vault_metadata.exists=False、勾选False、按钮消失、info显示已删除；无网络抓取/奖励。960x830源码Tk实际窗口截图核对开始页删除按钮与预演三项奖励文案/固定发送按钮。探针截图仅在仓外私有临时目录。**未对真实抓包的冻结GUI做手工live**。

### 构建与发布记录

- **构建/CI**：干净detached worktree来自`a2bc53c2869ba902344437af2ddd1d2dbd5e95f0`；BUILD_INFO version`0.5.0-alpha.6`、source_tree_dirty=no、UTC`2026-12-31T07:28:13.687864+00:00`、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no；构建内195 tests OK（17.163秒）。CI（`checks` run`52923512414`）success。
- **资产/冻结smoke**：portable `f0486cf0…e336cc7`（17,625,310 bytes）、CLI-only `ad7cd724…c471131`（15,274,104 bytes）、GUI-only `1361e788…7bf7b`（15,474,394 bytes），各980唯一entries；manifest359 bytes digest`d3cf8985…a5077d6`，sha256sum -c全OK。构建smoke与两分包解压smoke通过；EDITION.txt更新为alpha.6奖励规范/GUI删除说明和有效命令。冻结GUI仅初始化；冻结CLI探针证明127奖章退出0/活动170839374、239退出2仅列3规范choice，help注明239是累计计数。
- **已发布并核对（2026-12-31T07:34:42Z）**：GitHub pre-release `v0.5.0-alpha.6`（release id505048836，draft=false/prerelease=true，target/tag ref`b7901ba5de64bb94eff9c1b13dd5906fd4256e87`，https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.6 ）。四资产state=uploaded且服务端digest/大小与本地、README和发布说明一致：portable id976643689、17,625,310 bytes；CLI-only id976649807、15,274,104；GUI-only id976656342、15,474,394；manifest id976643136、359 bytes。源提交a2bc53c run52923512414success；构建记录/发布说明b7901ba的run52923857668及tag push run52924458534均success。归档来自clean tree`a2bc53c`，后续文档提交不改ZIP；包内预发布文案时点见evidence §18.4。两项UI修复在源码Tk/临时DPAPI验证，冻结CLI选择探针通过；冻结GUI仅初始化，未真实抓包冻结GUI手工live。

## 0.5.0-alpha.5 交接（2026-12-31，历史）

> 本段优先于历史。用户截图反馈GUI预演页“开始发送的按钮会显示不出来”。根因是预览页主操作栏位于长设置/规则之后被定高窗口裁掉，不是发送逻辑故障；已改为固定操作栏+独立滚动内容并准备alpha.5修复版。

### 根因与证据

- 截图显示预演页仅见清理/诊断/保存诊断页脚，主发送按钮不见。修复前源码Tk探测：主窗口请求高度约1134px，`960x830`默认或`1919x1025`可视客户区都不足；`body`请求高793但实际仅489（830高）/684（1025高），末尾发送与结束按钮`winfo_ismapped()==0`。用户报告于alpha.4；该版本的范围/说明文案较长，修复前的alpha.4源码在真实Tk中稳定复现。未单独测量alpha.3的请求高度，不把历史版本归因当作已证事实。

### 实现

- **gui.py固定操作栏**：`_build_preview`先创建`action_row=tk.Frame(self.body)`并`pack(side="bottom", fill="x", pady=(8,0))`；主按钮“确认发送（按上方轮数）”/复测“确认再次发送（按上方设置）”与“结束并清除会话”放在该栏，主按钮记入`_body_refs["send_btn"]`。按钮位于全局页脚上方，不随内容滚动。
- **独立滚动区**：预览标题、会话/设置、模式参数、规则、说明置于`tk.Canvas`（highlightthickness0/border0/yscrollincrement24）+ `ttk.Scrollbar` + 内部`tk.Frame`窗口；Canvas网格权重1并填充剩余body。Canvas `<Configure>`把嵌入窗口宽度设为可视宽；内部Frame `<Configure>`同步scrollregion；Canvas与内容全部后代绑定`<MouseWheel>`，返回`break`以防滚轮误改Spinbox，滚轮增减按delta/120，非120用符号。滚动条随时可用。
- **内容路由**：新增`_content_parent`/`_preview_canvas`；`_add`和`_card`用显式parent → `_content_parent` → `self.body`。`_render`清旧状态、销毁body子控件、构建后`finally`清除`_content_parent`；其他阶段仍直接挂在body，行为不变。说明尾注留在滚动区末尾。
- **未改**：发送参数/默认/警告、按钮文案与命令、CLI、抓取与发送协议、429/保险库、结果/发送/错误页布局。版本`__init__.py`/`pyproject.toml`升至`0.5.0-alpha.5`。

### 验证

- `py_compile -W error`通过；全量`python -X utf8 -m unittest discover -s tests -q` **193项通过**（13.359秒），原192项加GUI几何/滚轮回归1项。hygiene与`git diff --check`通过。
- 新回归`test_preview_actions_stay_visible_and_content_scrolls_at_short_heights`在真实Tk根窗口（deiconify）覆盖880x700/960x830/1280x900：发送按钮mapped且底边在窗口内；滚动内容高于Canvas；实际`<MouseWheel>`事件使yview下移且Spinbox值保持8；滚到底后yview[1]≈1.0且按钮屏幕y不变。
- 手动探针：修复后880x700/960x830/1280x900/1919x1025按钮mapped，滚动时固定；源码Tk实际窗口截图960x830、1600x900、880x700已目视确认。探针是合成内存会话的预演页面，无抓包/网络/发送；未对真实抓包冻结GUI进行手工live。

### 构建与发布记录

- **构建/CI**：干净detached worktree来自`421c52c4444627e3bf2ef3b1ffb93c21cd99fa32`；BUILD_INFO version`0.5.0-alpha.5`、source_tree_dirty=no、UTC`2026-12-31T06:07:43.284395+00:00`、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no；构建内193 tests OK（14.982秒）。CI（`checks` run`52913327721`）success。
- **资产/冻结smoke**：portable `9ba04949…c88f38`（17,620,049 bytes）、CLI-only `c47a9784…1f358`（15,270,075 bytes）、GUI-only `14d91657…471a52`（15,469,104 bytes），各980唯一entries；manifest359 bytes digest`89322845…c928923`，sha256sum -c全OK。构建smoke（默认/burst2×3、合成UUID真实DPAPI往返、protected-out、helper、GUI初始化）与CLI-only/GUI-only各自解压smoke通过；EDITION.txt更新alpha.5修复/继承说明和有效命令。冻结GUI仅初始化，未在冻结exe内驱动预演页面；修复由真实Tk源码测试与截图验证。
- **已发布并核对（2026-12-31T06:14:08Z）**：GitHub pre-release `v0.5.0-alpha.5`（release id504982960，draft=false/prerelease=true，target/tag ref`c74b9130af8941507e0411324ae93f4dcb757314`，https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.5 ）。四资产state=uploaded且服务端digest/大小与本地、README和发布说明一致：portable id976318777、17,620,049 bytes；CLI-only id976322550、15,270,075；GUI-only id976328739、15,469,104；manifest id976318432、359 bytes。构建源421c52c（run52913327721success）；构建记录/发布说明c74b913的run52913580468及tag push run52914241955success。归档来自clean tree`421c52c`，后续文档提交不改ZIP；包内预发布文案时点见evidence §17.4。修复在源码Tk/截图中验证；冻结GUI只做初始化，未在真实抓包冻结GUI手工live。

## 0.5.0-alpha.4 交接（2026-12-31，历史）

> 本段优先于历史。用户质疑20轮上限对burst理论可发送量过低；决定将有限总轮数上限提高到**200**，每批条数上限保持**20**，并同步GUI、CLI、测试、文档与构建发布。未改为无限模式。

### 实现

- **client.py**：`MAX_PASSES=200`（原20）；新增`MAX_BATCH_SIZE=20`。`validate_send_policy`在burst用`MAX_BATCH_SIZE`校验`batch_size`，用`MAX_PASSES`校验`batch_count`及`batch_size*batch_count<=MAX_PASSES`；steady只校验passes≤200。默认值、请求签名/排序、完整批次、429有界等待、报告字段均未变。
- **gui_model.py**：`parse_mode_send_plan`的steady轮数1–200；burst每批条数1–20（错误文案同）、批次数1–200、批后冷却0–300、乘积≤200，超限抛错含“不能超过 200 轮”；禁用字段仍忽略。`parse_send_plan`轮数范围/错误动态取`MAX_PASSES`。
- **gui.py**：`steady`轮数标签/Spinbox上限200；`burst`每批标签/Spinbox为`MAX_BATCH_SIZE=20`，批次数标签/Spinbox为`MAX_PASSES=200`；说明动态显示“最多200轮，每批最多20条”；只读派生总轮数超限警告用`MAX_PASSES`（“超过 200 轮上限”）。alpha.3的按模式disabled/normal切换、安全trace、乘法公式、确认框/警告、自动复测/失效门禁均未改。
- **cli.py**：帮助动态取两个常量：`--passes`1..200、`--batch-size`1..20、`--batch-count`1..200、乘积≤200；参数解析/模式不适用flag拒绝沿用原有`validate_send_policy`与`parse_mode_send_plan`路径。版本升至`0.5.0-alpha.4`。

### 验证边界

- 离线：`python -X utf8 -W error -m py_compile hd2bluecoin/*.py tests/*.py`通过；`python -X utf8 -m unittest discover -s tests -q` **192项通过**（约15秒）。测试边界更新：steady 200与burst 10×20=200合法；passes/count201、batch_size21、乘积3×71、9×23、19×11拒绝；原9×3=27现合法且无警告；并直接断言真实Tk Spinbox `to` 范围（passes/batch_count=200、batch_size=20）与`redeem --help`动态文本（含`up to 200 passes`及1..200/1..20/<=200）。所有旧20上限断言仅保留在历史文档/旧版本记录。
- 未改测试数量（仍192），无真实账号、冻结GUI手工或线上测试；200为新允许上限，不代表推荐一次跑满或服务器允许200次连续成功，单批≥9风险警告与默认冷却/重试预算不变。

### 构建与发布记录

- **构建/CI**：干净worktree从`0259c02fffdfb6dd5923ab16229058768ff2ce79`构建成功；BUILD_INFO version`0.5.0-alpha.4`、source_tree_dirty=no、UTC`2026-12-31T05:25:16.375056+00:00`、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no；构建内192 tests OK（14.096秒）。CI（`checks` run`52908276618`）success。
- **资产/离线验证**：portable `f1859c6f…4a128`（17,614,926 bytes）、CLI-only `add85eab…04dbb`（15,266,861 bytes）、GUI-only `8e7659d6…472e1`（15,463,934 bytes），各980唯一entries；manifest359 bytes digest`cd3bcd7f…c13dbf`，sha256sum -c全OK。冻结构建smoke（默认/burst 2×3、真实合成UUID DPAPI往返、protected-out、helper、GUI初始化）与分包smoke通过；另冻结CLI干跑证明steady200与10×20接受、201与3×71退出2。EDITION.txt更新为alpha.4有效示例。
- **已发布并核对（2026-12-31T05:30:27Z）**：GitHub pre-release `v0.5.0-alpha.4`（release id504950520，draft=false/prerelease=true，target/tag ref`76828056ec8f071e40c06fc5c47ff76132e54f58`，https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.4 ）。四资产state=uploaded且服务端digest/大小与本地、README和发布说明一致：portable id976156351、17,614,926 bytes；CLI-only id976157427、15,266,861；GUI-only id976161119、15,463,934；manifest id976156026、359 bytes。构建源/说明提交`7682805`的CI run52908603796及tag push run52908986608均success（源提交`0259c02` run52908276618success）。归档来自clean tree`0259c02`；后续文档提交不回写ZIP。新上限/更大批量仍未实机live；归档内嵌预发布README哈希提示见evidence §16.3时点说明。

## 0.5.0-alpha.3 交接（2026-12-31，历史）

> 本段优先于历史。用户要求：按模式禁用不适用控件；burst基础参数改为每批条数×批次数，总轮数=乘积不是基础输入。

### 实现

- **GUI gui.py**：新增`batch_count_var`（默认`DEFAULT_BATCH_COUNT=1`）与只读`total_rounds_var`；`_selected_send_mode_key/_refresh_round_total/_refresh_mode_controls`由mode/batch_size/batch_count StringVar trace触发。稳态：轮数/轮间normal，批量/批数/冷却disabled；burst反之，只读显示乘法公式及超限提示。`_refresh_mode_controls`检查`passes_spin.winfo_exists()`防止已销毁预览控件trace抛TclError。预演布局拆分burst_row与steady_row，确认框burst写明`每批a条 × b批 = 总轮数a*b`，≥9条/冷却<60s警告；`_start_sending`burst传乘积总passes，pass_interval默认25仅给低层忽略，diag`pass_interval=ignored,batch_size,batch_count,batch_cooldown`；结果仍显示总轮数。重置恢复模式steady、batch_size8、batch_count1、batch_cooldown65、passes1、interval25。
- **gui_model.py**：`parse_mode_send_plan(mode,passes_text,interval_text,batch_size_text,batch_count_text,batch_cooldown_text)`。steady只调用`parse_send_plan`并忽略全部批量字段；burst只解析batch_size 1–20、batch_count 1–20、batch_cooldown0–300，乘积>20抛“每批条数 × 批次数不能超过20轮…”，总passes=乘积、pass_interval=None、batch_size/batch_count/batch_cooldown返回；忽略禁用轮数/轮间值。sanitize_report保留batch_count。
- **client.py**：`DEFAULT_BATCH_COUNT=1`；`validate_send_policy`新增可选batch_count（1–20整数且乘积≤20）；报告新增batch_count（低层部分批次为向上取整兼容，产品路径精确乘积），burst报告pass_interval_seconds=None；`redeem_passes`低层仍接受总passes用于内部/高级调用，GUI/CLI不再把轮数作为burst基础输入。
- **cli.py**：新增`--batch-count`；passes/pass-interval/batch参数parser默认None，由`_resolve_cli_send_policy`按模式解析。burst拒绝显式--passes/--pass-interval，默认8×1=8或显式batch_size×batch_count；steady拒绝显式批量flags，默认passes1/interval25。dry-run JSON/报告含batch_count、burst pass_interval null；确认kwargs passes=乘积、pass_interval默认25低层忽略；批量≥9/冷却<60警告；intro/dry-run显示乘法公式。
- **未改**：抓包、同会话复测循环、401/403失效门禁、429默认、DPAPI保险库/探活。

### 验证边界

- 源码离线：**192项unittest通过**（189+3），compileall/hygiene/diff-check通过；详见evidence §15。FakeBackend/mock，无真实账号/手工冻结GUI交互live。
- 默认burst 8×1=8轮；每批条数≥9有风险警告，9是历史失败边界并非安全配额。总轮数上限20；输入批量例如9×3=27会在派生标签标超限且确认/发送被参数解析拒绝。

### 构建与发布记录

- **构建/CI**：初跑冻结smoke仍用旧burst参数而失败，修复`tools/build_portable.py`并提交`fda3f52`后从新干净worktree重建成功（192 tests OK、BUILD_INFO dirty=no、UTC2026-12-31T05:14:04.347658Z、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no）。CI`52906912604`及前提交`52906779025`success。
- **资产**：portable`96f1cae0…ec77`（17,613,271 bytes）；CLI-only`bc15b4f0…4c97`（15,265,297）；GUI-only`3d272517…95900`（15,462,360），各980 entries；manifest359 bytes digest`03c3ea52…05167`，sha256sum -c通过；分包解压smoke/合成UUID DPAPI/新burst计划通过，GUI仅初始化。
- **已发布并核对（2026-12-31T05:17:01Z）**：GitHub pre-release `v0.5.0-alpha.3`（release id504941028，draft=false/prerelease=true，tag/target`5c19e34e8570d98bf99c187e4a07c767ae57a1bc`，https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.3 ）。四资产uploaded且digest/大小匹配：portable id976110797 digest`96f1cae0…ec77`；CLI id976116146 digest`bc15b4f0…4c97`；GUI id976116692 digest`3d272517…95900`；manifest id976110535 digest`03c3ea52…05167`。发布文档CI run`52907113601`success。归档来自clean tree`fda3f52`，后续文档提交不改资产。新参数GUI/CLI交互仍未实机live；冻结GUI仅初始化smoke。

## 0.5.0-alpha.2 交接（2026-12-31，历史）

> 本段优先于下方所有历史。用户反馈“GUI是四个单向推进页面不合理；一次获取token可跑多轮测试，只要期间不重新登录使原token失效”。已按此将测试阶段重构为可循环工作台；以下为本轮实现与边界，构建/发布实际结果见末。

### 本轮实现

- **设计**：抓取会话是一次性系统准备；预演设置⇄发送/结果可反复。原“完成”清除token导致每次重抓，已移除；结果页“继续用当前会话测试”保留token/keyblock/设置/计数返回预演，改奖励/轮数/模式/批量/冷却后再发，每次仍明确确认；不重抓、不重载签名材料、不额外探活。
- **gui.py**：顶部`STEPS`3段+双向符号（获取会话→预演设置⇄发送/结果）与旁注；`session_runs`计数（启动发送递增、清理归零，诊断新增非秘密`session_test_runs`）；`_return_to_preview()`门禁busy/token/keyblock/未失效，清瞬时错误，保留report与设置，phase=preview；首预演“尚未发送”，返回后“同一会话可继续测试（已发起N次，当前计划尚未发送）”；结果“第N次测试”及继续/保存诊断/结束；首次/再次确认按钮文案区分。发送异常也返回预演保留会话，旧`explain_send_error`重抓文案已改。
- **失效与结束**：`_report_invalidates_session()`仅最后非占位活动status401/403为True；结果状态明确“token已失效（HTTP401/403）”，主按钮“已失效：清除会话并返回开始”，禁止返回/复用；其他429/422/404/200/None/取消/异常不标记失效。`_request_end_session()`有token时确认（默认否），取消保留状态；确认仅清内存并复位，**不删DPAPI保险库**；busy不可结束。关闭窗口/清理完成仍清内存。
- **未改**：捕获、发送协议、429默认65秒/3次、steady/burst默认、CLI、保险库格式、探活语义；只改GUI行为/文案/诊断计数/错误指南及测试。

### 验证与限制

- 离线：**189项unittest通过**（+7：GUI Tk流程6、模型1）；compileall/hygiene/git diff --check通过。完整证据见`docs/evidence.md` §14。
- 关键新增：同一token/keyblock连续两次不同计划（超级货币steady单轮成功→返回改申购点burst3轮批2/冷却60→再成功）；capture/load计数仅1、redeem2、设置与关闭提示保留、诊断计数2无秘密；429耗尽/发送异常返回保留并可再发；401/403禁复用；结束确认拒绝/busy/接受、不删保险库；返回busy或无token不生效。
- **未实机验证新GUI流程**：没有真实账号发送、真实重新登录失效、手工点击/截图或冻结exe手动操作；旧alpha.1的离线探活mock/历史实测仅作默认依据。服务端若以其他状态拒绝token，本版仅识别401/403，其他失败会允许返回但随后发送仍可能失败，必须按实际结果判断。
- GUI保存最近一次报告与次数，并不提供完整历史列表；若需多次对比/导出现在仍需每次保存脱敏诊断。关闭程序/重启后内存会话消失，只有显式DPAPI保险库可由开始页探活复用。

### 构建与发布记录

- **构建/CI完成**：clean-tree commit`b6d73b3`（BUILD_INFO dirty=no、UTC2026-12-31T04:06:09.837524Z、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no），构建内189 tests OK；CI run`52898589549`success。冻结smoke只验证CLI默认/burst+DPAPI合成UUID、非法输入/保护路径/helper、GUI初始化，不验证新复测GUI点击；新流程仅源码Tk测试。
- **暂存资产**：portable`6c2f3c51…be6a5`（17,605,111 bytes）；CLI-only`11088370…18f68`（15,260,184）；GUI-only`52287de0…91a86`（15,455,521），各980 entries。manifest359 bytes digest`00c90568…b72a`，sha256sum -c通过。资产暂存工作区外私有目录；测试先遇旧RelayDrain时序偶发一次，隔离及构建内置全量均过。
- **已发布并核对（2026-12-31T04:12:19Z）**：GitHub pre-release `v0.5.0-alpha.2`（release id`504889985`，draft=false/prerelease=true），tag/target`32b40d984da8e610f6eacfd5df9f42b853f1c64e`，URL https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.2 。四资产uploaded且digest/大小匹配：portable id975844401 digest`6c2f3c51…be6a5`；CLI id975846112 digest`11088370…18f68`；GUI id975860019 digest`52287de0…1a86`；manifest id975843994 digest`00c90568…5b72a`。CI：功能提交`b6d73b3` run52898589549 success，发布文档提交`32b40d9` run52898840187 success。归档由clean tree`b6d73b3`构建，后续文档提交不改资产。新GUI复测流程仍未实机live；冻结GUI仅初始化smoke。

## 0.5.0-alpha.1 交接（2026-12-30，历史）

> 本段优先于下方alpha.2/alpha.1/rc.2记录。用户询问能否去除“429即停”、新增“短间隔连发后长等待”和token本地保存/探活/复用；已授权并实现这三项。以下为功能、验证、限制；构建/发布实际结果随后补记。

### 实现（源码）

- **客户端 `hd2bluecoin/client.py`**：常量 `DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS=65.0`、`DEFAULT_MAX_RATE_LIMIT_RETRIES=3`、`DEFAULT_BATCH_SIZE=8`、`DEFAULT_BATCH_COOLDOWN_SECONDS=65.0`、`TOKEN_PROBE_PATH="/api/FriendsV2/FriendCode"`。新增 `validate_send_policy()`（CLI dry-run/确认共用；burst才校验batch_size 1–20和batch_cooldown 0–300，rate_limit_cooldown 0–300，max_calls 0–10；steady允许GUI传None）。`redeem_passes()`：steady成功轮间等pass_interval；burst单活动每轮一条，批内无停顿、满batch_size且尚有后续轮次时等batch_cooldown、最后一批不等；429时若已完成等待次数<max_rate_limit_retries，等rate_limit_cooldown后重试同一待完成轮，每次重签新随机字段；等待用`cancel_event.wait`可取消，取消时冷却事件`waited=False`、不会发下一请求；预算跨轮共享、耗尽`rate_limited`/`rate_limit_exhausted=True`；max=0立即停；其他非200/空奖励/签名失败/网络错立即停不重试；进度回调支持request/cooldown/resume/pass_done且异常不影响发送。报告`requests_sent`为实际尝试（含429），新增`requests_succeeded, rate_limit_exhausted, rate_limit_events(int), rate_limit_waits(完成等待数), rate_limit_cooldown_seconds, max_rate_limit_retries, send_mode, batch_size, batch_cooldown_seconds, cooldowns`，activities增`attempt`。`probe_token()`：签名GET固定路径，头Authorization/session+ct+X-Signature+Key_ID等，空body，不保留响应；仅200 valid，401/403 invalid，其余（429/5xx/404/204/网络）unknown；返回state/status/hash_status/elapsed/network_error(redacted)/retry_after/path/token_sha8。
- **新 `hd2bluecoin/token_store.py`**：仅Windows当前用户DPAPI（ctypes crypt32 CryptProtectData/CryptUnprotectData，UI_FORBIDDEN，LocalFree）。`default_vault_file()`默认`%LOCALAPPDATA%\HD2BlueCoinCase\session_vault.dat`，`HD2_BLUECOIN_VAULT_FILE`测试覆盖。`save_token`先验证UUID，再DPAPI加密，临时文件+fsync+os.replace原子写；JSON version1/protection/saved_utc/token_sha8/base64密文，无明文。`load_token`校验格式、base64、DPAPI、UUID、sha8完整性；错误统一TokenStoreError不含秘密。`vault_metadata`只读非秘密且类型/长度受限；`delete_token`幂等。
- **CLI `hd2bluecoin/cli.py`**：redeem新flag及互斥token源`--token-file`/`--saved-token`；新策略在任何探活/发送前校验；dry-run显示模式、429策略、无秘密saved_token_probe（有探活时标签注明liveness probe only；无saved-token仍不联网），人读/JSON报告显示实际尝试、成功、重试/冷数据；`--saved-token`顺序load vault→probe→仅valid继续；invalid退出1、unknown退出2且不发送；`capture --save-token`额外加密保存（失败返回1但明文文件已写的事实保留）；`token save|probe|delete|status`；明文`--token-file`不自动删除。
- **GUI `hd2bluecoin/gui.py` / `gui_model.py`**：开始页显式opt-in复选框默认False、显示已存元数据、存在保险库才显示“复用已保存 token（先探活）”；捕获成功后仅在勾选时save_token，成功/失败状态区分并保留内存会话；返回开始重置复选框False，vault不自动删除。复用worker加载/解密/探活，valid才进preview（尚无奖励发送）；invalid/unknown回start提示不发送，异常泛化`[vault] reuse failed: <类型>`。preview新增模式Combo+批量+批后冷却（默认steady/8/65/25）。`parse_mode_send_plan`验证并返回mode/passes/pass_interval/batch_size/batch_cooldown（steady返回None batch字段，客户端接受）。单轮也有停止按钮便于取消429冷却；`_on_send_event`实时显示429/批冷却/恢复/轮完成；`_start_sending`传cancel_event/progress及默认65/3。结果/状态/摘要显示attempt与成功数、429恢复或耗尽；steady默认不再被batch_size=None阻断。诊断保留新聚合/attempt、不导出token/密文。
- **tools/build_portable.py**：冻结离线smoke除旧版单奖励/非法输入/保护路径/helper/GUI初始化外，新增burst dry-run字段断言及合成UUID真实DPAPI保存→status→删除（`HD2_BLUECOIN_VAULT_FILE`指向临时目录），不触网。

### 验证（离线）

- **182项unittest全通过**（135+47）；`compileall`、`git diff --check`、hygiene通过。真实Windows DPAPI临时路径往返通过；探活仅mock opener，未对生产API发请求。完整分布与修复见`docs/evidence.md` §13。
- 初次实现后修复三个真实缺陷：①steady GUI会传batch_size=None而初稿验证拒绝→提取策略校验仅在burst校验批量；②单轮GUI此前没有停止按钮→所有发送均提供；③初稿结果标题/摘要仍写“未重试/立即停止”与恢复矛盾→按实际尝试/成功/等待和恢复/耗尽/取消分支更新。token_store也重写并加sha8完整性检查。

### 使用入口/默认与限定

- CLI稳妥默认仍`steady`25s；`--send-mode burst`或GUI下拉框启用小批：默认8条/批、65s满批后等待、最后一批不等、最多20轮；`--pass-interval`对burst忽略。429默认等65s重试同一待完成轮，整次运行最多3次等待；`--max-rate-limit-retries 0`恢复旧即停；预算上限10可调；非429错误绝不重试。GUI使用默认65s/3次但不能在界面单独改这两个值。
- 默认依据实测9成功边界和58–60s完整恢复留余量，**不是安全配额/服务端承诺**；单账号、单活动、顺序、历史样本，跨账号/跨活动/长期未知。不要并发；上限只为有界恢复。
- Token保存显式opt-in：GUI复选框默认关，CLI `capture --save-token`或`token save --token-file`。探活需本机签名块；`redeem --saved-token`/GUI仅valid进后续，invalid/unknown都不发。`unknown`不是失效。DPAPI保护静态文件不被其他Windows用户直接解密，但不防同用户恶意软件/内存/主动泄露；保险库不随完成/关窗/发送结束删除，需`token delete`或手动删除。关闭游戏不吊销token，新登录使旧token失效。
- 未做新路径live：没有真实账号，也没有冻结程序实机发送/探活/复用；§11/§12的72/45成功等是发布前alpha.2后仓外探针历史证据，仅用于选择保守默认。不要将冻结smoke的合成UUID DPAPI往返称为线上有效token验证。

### 构建与发布记录

- **构建/CI已完成**：从干净detached worktree commit`1f6a6ad60852c372e79fb7ab2d144830b90e1fec`运行`tools/build_portable.py`退出0；BUILD_INFO dirty=no、UTC2026-12-30T15:48:05.626432Z、Python3.13.9/PyInstaller6.16.0、unsigned、live_validated=no。构建内置182 tests OK；冻结smoke通过（默认/`burst`计划、合成UUID真实DPAPI保存→status→删除、非法输入、保护路径、helper、GUI初始化ready、ZIP解压）。功能提交CI run`52784355657` success。
- **暂存资产**：portable `1a2460c3d27d4c387acb03568bbd44ff14c938b62572d17aceae8c20a4473ce4`（17,598,756 bytes，980 entries）；CLI-only `8f84af4b85fdf331172768388f118b8e0d7bf0a6af9db2cc0212153fb1845881`（15,256,618 bytes）；GUI-only `ba3e30fdd46fd25edc10d536ea1cc3a510a90d6b3b8e9155e6360e536f4861ab`（15,449,169 bytes）；各980 entries。资产暂存于仓库工作区外的私有发布目录；两分包分别解压smoke通过，SHA256SUMS 359 bytes digest`da3ca0d98ae8c35f7b52c105eae3ff360af1be07f92b7460cd981acdf493f4df`，三包sha256sum -c OK。暂存脚本首次写清单时的路径错误已修正（两包复制到暂存后哈希确认一致），不是包失败。
- **已发布并核对（2026-12-30T16:00:04Z）**：GitHub pre-release `v0.5.0-alpha.1`（release id`504163046`，draft=false/prerelease=true），tag指向`be1866899404f1d5d75680e76e41219a7be9a24f`，URL https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.5.0-alpha.1 。四资产state=uploaded、服务端digest/大小与本地暂存及发布说明一致：portable id972597693 digest`1a2460c3…73ce4`；CLI id972602385 digest`8f84af4b…45881`；GUI id972609192 digest`ba3e30fd…861ab`；SHA256SUMS id972597184 digest`da3ca0d9…f4df`。CI：功能提交run52784355657 success，release docs提交`be18668` run52784869260 success。发布工具首次内联上传超时草稿丢失，后以持久草稿+上传API逐个完成；仅运维故障，包smoke无失败。资产/包仍为clean tree`1f6a6ad`构建，后续文档提交不改资产。**新功能未做实机live，不得将冻结离线smoke称作线上有效token验证。**

## 0.4.0-alpha.2 最新交接（2026-12-30，优先阅读）

> 本段优先于下方 alpha.1/rc.2 记录。alpha.2 仅新增抓取提示并继承 alpha.1 单奖励发送；**未实现短间隔连发后长等待/重试模式**（只讨论并用仓外探针完成实测，产品代码未改；见下“限流恢复实测”）。

### 新功能：抓到 token 后可关闭游戏提示

- 需求：抓到 token、可以关闭游戏时显示精确提示 `token已获取，现在可以关闭游戏，但是重新登录需要重新获取token`。
- `hd2bluecoin/gui.py`：新增模块常量 `TOKEN_CAPTURED_CLOSE_HINT`（逐字同需求）；`BlueCoinApp` 新状态 `token_close_hint_visible` 与状态卡内独立加粗绿色标签 `token_close_hint`；`_set_token_close_hint(visible)` 显示/隐藏。`_on_capture_event` 在 `event.phase == "captured"` 时立即置可见；`cleanup` 事件仍更新“正在恢复系统…”标题与细节但不会覆盖独立标签。提示在 `previewing/preview/sending/result` 持续显示，直到 `_clear_secrets()`（完成/不发送重置/清理完成/关窗）或 `_handle_capture_error()` 隐藏。未改 capture/proxy/client 的协议、180 秒排空、发送数量/默认/冷却/429逻辑。
- 依据：研究仓早期交付文档 `THIRDPARTY-HD2BLUECOIN-RE-2026-12-05.md` §12.4.3–12.4.8（2026-12-13，自有测试号）：强杀、WM_CLOSE、游戏内菜单 Quit 后 token 仍有效；新登录会话使旧 token401（同机切账号也顶掉，IP/设备未拆分）；TTL上界未测、服务器策略可能变化。GUI 提示只做告知，不把关闭游戏当吊销；正常退出游戏可让排空提前完成，但发送完成前不能重新登录。
- 测试 `tests/test_gui_flow.py`：新增2项——captured即显示精确文本、cleanup恢复阶段仍保留；抓取在 token 事件后失败则隐藏（未向GUI交付token，不误导）。原 happy path 增断言：预演/发送/结果期间可见且文本精确，重置后隐藏。Tk 测试13项通过，总套件135项（+2）。

### 版本、构建、发布

- 版本 `0.4.0-alpha.2`（`__init__.py`/`pyproject.toml`）。功能/构建提交 `a6ebbc511cbd846768d783ac270952c36da73f6a` 的 CI run `52772361870` success。独立全测首次遇既有 `RelayDrainTests` Windows 时序断言偶发失败一次，重跑135项 OK；随后干净树构建内置全测再次135项 OK（旧测试/代理未改，alpha.1亦记录过该旧问题）。
- clean-tree 构建在仓外临时 worktree（commit `a6ebbc5`）执行 `python -X utf8 tools/build_portable.py` 退出0：135 tests OK、`frozen CLI --version: hd2-bluecoin 0.4.0-alpha.2`、`frozen GUI initialization ok (system_level=ready)`、ZIP/extract smoke OK。`BUILD_INFO`: version0.4.0-alpha.2、source_tree_dirty:no、built_utc2026-12-30T14:41:45Z、Python3.13.9/PyInstaller6.16.0/unsigned/live_validated:no。
- 资产（仓外暂存，LF manifest `sha256sum -c`三包OK）：portable `2786360c…13961`（17,553,753 bytes，980 entries）；CLI-only `1ec0bb00…a8066`（15,231,486 bytes，980 entries）；GUI-only `074142c5…571b7`（15,419,716 bytes，980 entries）；`SHA256SUMS.txt` 359 bytes digest `bcb68d99…e32cb`。分包由同一已验证便携目录派生，仅省略另一入口并加 `EDITION.txt`，从ZIP解压通过离线 smoke。
- 已发布 GitHub pre-release [v0.4.0-alpha.2](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.4.0-alpha.2)（target `4906930…890`，`isDraft=false/isPrerelease=true`，publishedAt `2026-12-30T14:48:10Z`）；发布正文为 `docs/releases/v0.4.0-alpha.2.md`，四资产均 uploaded，API 服务端 digest/字节数与本地暂存及发布说明逐一相等，完整表见 `docs/evidence.md` §10.6。alpha.2 新提示只经过离线 Tk 测试 + 冻结 GUI 初始化 smoke；未用冻结 alpha.2 GUI/CLI 对新增提示或真实奖励发送做 live。发布后已用当前源码 client 的仓外探针做过单活动真实发送，见下节。alpha.1/rc.2 历史证据保留，新包必须解压到新的目录并启动新的exe，旧运行窗口不会热更新。

### 限流恢复实测（2026-12-30 23:01–23:07 HKT，发布后追加；不改产品）

- 需求：实测此前未知的两点——到429并等冷却后能连续成功多少条、短间隔小批量后长等待反复多批是否可行。未写新产品模式；仓外私有聚合探针调用当前 `client.send_activity()`，固定单活动 `2140130854`（`2254107389×10`），顺序、无并发、同一自有测试号token、每条正常随机字段/签名。
- 环境：fresh token由源码CLI抓取（sha8 `74f96a71`，仅仓外私有文件，实验后已删除）；抓取排空 `waited=181.778s graceful_closed=2 force_closed=0`；游戏在发送开始前已关闭且未重新登录，全部45成功请求均在无游戏进程时完成。探针输出只含状态/HashStatus/奖励/时间，核对不含 token/Authorization/X-Signature；系统 status ready、hosts/CA干净。
- **容量恢复**：15:01:17–15:01:40Z baseline顺序burst，前9条200/SignatureValid/rewarded，第10条429（空body/无Retry-After/SignatureValid）；从429结束真实等75.000s，15:02:55–15:03:13Z再次**9条成功、第10条429**。
- **反复多批**：从上述429结束等75s，15:04:28–15:04:41Z batch1 9/9成功；从batch1最后成功结束等75.001s，15:05:56–15:06:15Z batch2 9/9；再等75.001s，15:07:30–15:07:47Z batch3 9/9。**三批共27/27 HTTP200/SignatureValid/rewarded、0条429**（每批墙钟13.092/19.125/17.204s，仅网络耗时波动、无主动批内sleep）。
- **总计/边界**：45条 rewarded（450数量仅报告观察到，不宣称余额持久化）、2条429均只为探测边界的第10条。证明75s冷却后容量恢复完整9条且3个主动批×9可反复成功；9仍是失败边界不是有安全余量的配额，仅一个测试号/token/活动/网络、约6.5min、无并发，最小冷却/长期或跨日未测。产品默认冷却/429即停/无自动续发不变。完整表见 `docs/evidence.md` §11，README/SECURITY/CHANGELOG已同步。

#### 追加：429 最短恢复实测（2026-12-30 23:13–23:25 HKT）

- 重新抓取 fresh token（sha8 `53d141ba`，仅私有，实验后已删除）；用 `python -u ... capture` 看到 captured 后正常关游戏，本轮源码CLI实测 `drain: drained=True waited=8.994s graceful_closed=0 force_closed=0`，验证 alpha.2 提示对应的提前结束有效。游戏关闭后同一token完成全部发送，无重新登录。固定活动 `2140130854`，顺序无并发；仓外聚合脚本两阶段，共84请求：**72 rewarded（响应均2254107389×10）、12 HTTP429、0其他失败，全部SignatureValid**。验证私有JSON不含token/X-Signature/Authorization。
- 阶段①自适应（53请求，45成功8条429）：初始9→429；T=59s→9→429；T=29.5s→首条429；T=38.71875s（前一完整9条burst）→**2成功**→429；随后T=37.796875s（前批仅2成功）→**7成功**（2+7=9）→429；T=36.875s→首条429。注意自适应游走中T=44.25/40.56的9成功是因为此前失败了若干轮、旧成功早已过期，不能当作该T独立恢复曲线。
- 阶段②独立确认：用75s重置完整9条burst→429两次。重置后A等**37.800296s**→首条429（0成功）；重置后B等**58.000583s**→**9/9成功**，第10条429。结合阶段①：完整9条后最早再次成功观测夹在(37.8,38.72]秒；但38.72s仅2条，完整9条实测58s已足够、59s亦9。**最早再次成功≠整批恢复**；证据更像约一分钟滑动窗口逐条释放（前批2条仍占额→新批容量7）。产品若做整批冷却须以约58–60s并留余量，9仍非安全配额；未改默认/模式。完整表及边界见 `docs/evidence.md` §12，README/SECURITY/CHANGELOG同步；token已删、system ready。

## 0.4.0-alpha.1 最新交接（2026-12-30，优先阅读）

> 本段优先于下方 rc.2/rc.1/0.2.0 记录。rc.2 的历史验证仍有效（防火墙、180s排空等未改动），但“每轮三个活动/60条”的旧发送机制与旧 live 数据均为历史，不再是当前行为。

### 本次变更：每轮单选一种奖励 mixId

- 根因/需求：用户要求单轮只选择一种 `mixId` 发送，可经 CLI 参数或 GUI 选项选择；旧 `redeem` 默认一轮向3个活动各发一条。
- `hd2bluecoin/client.py`：新增常量 `SUPER_CREDITS_MIX_ID=2254107389`、`MEDALS_AVAILABLE_MIX_ID=1276729503`、`MEDALS_TOTAL_MIX_ID=2398121714`、`REQUISITION_MIX_ID=3608481516`、`REWARD_MIX_TO_ACTIVITY`（2254→2140130854；1276→170839374；2398→170839374；3608→1967761220）、`KNOWN_REWARD_MIX_IDS`、`DEFAULT_REWARD_MIX_ID=2254107389`、`activity_for_reward_mix()`。`redeem_passes(..., reward_mix_id=...)` 每轮只发映射的唯一活动1条；两个奖章 ID 是同一活动的别名，响应总同时含可用余额+累计总数，不能拆开请求。报告新增顶层 `reward_mix_id`；`activity_total=passes`。低层 `activities=` 通用路径保留供测试/高级调用，产品 CLI/GUI 不再使用它。
- `hd2bluecoin/cli.py`：`redeem --mix-id MIX_ID`（别名 `--reward-mix-id`）`type=int, choices=KNOWN_REWARD_MIX_IDS, default=2254107389`；非法值 argparse 退出2不联网。dry-run/确认人工输出显示所选 mixId/唯一活动/每轮1条；报告和 `--json` 含 `reward_mix_id`。`--delay` 保留兼容低层多请求 API，单选路径无轮内延迟。
- `hd2bluecoin/gui.py`：`REWARD_OPTIONS`/`REWARD_LABELS`/`reward_mix_from_label`；预演页新增只读 `ttk.Combobox`（super credits、medals balance、requisition、medals total alias）绑定 `reward_choice_var`。默认超级货币，`_reset_to_start` 复位。确认框明确列出所选奖励label/mixId/活动、每轮1条/最多passes条、冷却；选择奖章任一项时提示两计数同响应。`_start_sending()` 传 `reward_mix_id`，保存 `send_reward_mix_id` 用于发送/结果文案与诊断；结果表不再构造旧三活动占位行。
- `hd2bluecoin/gui_model.py`：`describe_stopped_reason` 成功不再写死“三条请求”，用 `requests_sent`；`sanitize_report` 保留 `reward_mix_id`。`gui_live_test.py` 新增维护者env `HD2_BLUECOIN_GUI_LIVE_MIX_ID`（默认2254），预览状态记录 `reward_mix_id`/`activity_id` 并设置下拉选项。
- 版本 `0.4.0-alpha.1`（`__init__.py`/`pyproject.toml`）；README/SECURITY/CHANGELOG 当前说明已改为单奖励机制。已发布 rc.2 资产与历史 live 不改写。

### 验证与下一步

- 离线 **133 项** unittest通过（新增10）：四 mixId 映射/非法、每轮只请求唯一活动、单轮1条、多轮=轮数条且无轮内延迟、失败不尝试其他奖励、CLI默认/所有选项/别名/非法、GUI四选项/只读下拉/奖章别名确认/发送kwargs/脱敏报告等。`compileall`、hygiene、whitespace 通过；提交 `e062482`（功能）、`3b0fa4b`（说明/冒烟初改）、`8e35be0`（修正 smoke 与真实 dry-run schema）在 GitHub Actions `checks` 全绿。
- **构建注意**：工作区原 `dist/HD2 BlueCoin Case` 下旧 rc.2 GUI PID36888仍运行并锁定旧 exe。未杀/关用户窗口；改为在仓外临时 git worktree `hd2bluecoin-alpha-build-20261230` 的干净 commit `8e35be0` 构建，输出在 worktree 的 `dist/`。构建脚本最初仍断言旧三活动计划，已先在主分支修为 `reward_mix_id=2254107389`、单活动 `[2140130854]`、`max_requests=1`（初次误加 dry-run 不存在的 `activity_total` 导致失败，已由 `8e35be0` 修正）。原有 `RelayDrainTests` 关闭监听 Windows 瞬时竞态在构建期间失败一次，独立/重复重跑通过，随后完整构建 133 全测成功；未改旧测试/代理，release notes/CHANGELOG/evidence §9 如实记录。
- **冻结与发布**：portable `b44ed7d1…93e10`（17,549,186 bytes，clean tree，`BUILD_INFO.txt` 见 evidence §9）＋ CLI-only `23d49ec4…a8c85`（15,227,543 bytes）＋ GUI-only `767d9d65…0c0f06`（15,415,148 bytes），各980 entries；仓外发布暂存目录中的私有派生脚本 `make_split_assets.py` 从同一已验证便携目录派生 CLI/GUI 分包（加 `EDITION.txt`），两包分别重新解压完成离线 smoke；LF `SHA256SUMS.txt` digest `f7b103e5…a2530`。已发布 GitHub pre-release `v0.4.0-alpha.1`（target `aa570cf…ad1`，`isDraft=false/isPrerelease=true`，发布 2026-12-30T14:02:00Z）；四个资产均 uploaded，API 服务端 digest/字节数与本地暂存及发布说明逐一相等，完整表见 evidence §9.6。新单奖励机制尚未做真实发送live；若后续推进，应使用新版解压目录（旧运行中的 rc.2 窗口仍是旧代码，不会热更新）。

## 0.3.0-rc.2 最新交接（2026-12-30，优先阅读）

> 本段优先于下方 `0.3.0-rc.1` 与 `0.2.0` 基线记录；下方旧的监听/UAC 顺序、111 项测试、rc.1 ZIP 指纹均为历史，不是当前状态。目标是消除抓包时反复弹出的 Windows Defender 防火墙询问。

### 根因与参考仓事实

- 本机 Defender 防火墙 Domain/Private/Public 全部启用，活动网络为 Public；抓包中继绑定本机非回环 IPv4:443 且没有匹配规则时，Windows 会询问是否允许。
- **`hd2-proxy-toolkit` 没有防火墙处理代码**（全文本检索无 Firewall/FwPolicy2/advfirewall/netsh firewall/New-NetFirewallRule 等）。它并非不询问：注册表原始 `FirewallRules` 有该工具 5 个 exe 路径的自动规则 `TCP Query User{...}` + `UDP Query User{...}`，`Profile=Public`、`Defer=User`、TCP+UDP 全端口；本产品 6 个旧路径也有同类规则。用户记得不询问，是因为常用路径此前已点 Allow；换解压路径/换 exe 会重新询问。
- 规则与完整证据只在私有调查记录/本机系统；不要声称参考仓有可照抄的方法，也不要把用户原有自动规则写进仓库或删除。

### 实现（已改代码）

- `hd2bluecoin/_privileged.py`：`_arm` 在验证 CA 摘要/读取 hosts 后，**先** `_ensure_firewall_rule()`，再 `_install_root_ca()`、`_write_hosts()`。仅 `runtime.is_frozen()` 为真才创建；程序路径取助手自身 `Path(sys.executable).resolve()`，非来自 state/命令行。规则：显示名 `HD2 BlueCoin Case Capture Relay <sha256(normcase(abspath(exe)))[:10]>`、组 `HD2 BlueCoin Case`、入站/TCP/LocalPort 443/Allow/Profile Any/Enabled。通过固定 system PowerShell 的 `New-NetFirewallRule` 创建，脚本先清同名旧规则、再建、再校验恰好一条及 ApplicationFilter.Program 与 PortFilter.LocalPort；参数用 `HD2BC_FW_RULE_NAME`/`HD2BC_FW_PROGRAM` 环境变量传，避免路径引号问题。创建失败会尝试删除并抛 `PrivilegedError`；arm 内后续 CA/hosts 步骤失败时逆序回滚 hosts、CA、本次新增规则。返回 `firewall_rule_added`（源模式 false）及 `firewall_rule_name`。
- `hd2bluecoin/capture.py`：准备 cert/state 后，**先**在同一外层 try/finally 中请求一次 UAC arm；成功后立即 `armed=True`、更新 state；再启动 CRL/代理，然后才发 `armed` 并等待 token。arm 失败/UAC 未启动不会构造任何监听；arm 后 `CRLServer`/`CaptureProxyServer` 任一启动失败会 `failure=services_start_failed` 并让 finally 调提权 `disarm` 还原 hosts/CA、停止已构造服务、清私有文件（不再谎称“未改 hosts”）。事件顺序变为 preparing → resolving → certificates → arming → starting → armed → …。
- **规则有意持久保留**：`_disarm` 不碰防火墙；正常排空 180 秒期间若早删规则可能重新触发询问或影响在途连接。CLI 与 GUI 是不同 exe，各自规则；新解压路径新增规则，旧路径规则留在系统，`cleanup` 不清。管理员清理本产品组：`Get-NetFirewallRule -Group 'HD2 BlueCoin Case' | Remove-NetFirewallRule`。源码模式不为 `python.exe` 添加规则；不保证绕过组织策略/第三方防火墙。
- 文案：`gui.py` 的 `CAPTURE_STAGE_TEXT`/准备说明、`gui_model.py` 的 `services_start_failed` 指南、`cli.py` capture/cleanup 帮助、模块 docstring 与 `ElevationNotStarted` 文案均已同步。

### 离线验证与测试

- 新增 12 项，共 **123 项**离线 unittest：冻结规则参数/路径哈希/失败清理/前缀保护/PowerShell 合并环境/arm 顺序与回滚；capture 顺序、arm 失败不启监听、arm 后 proxy/CRL 启动失败仍 disarm、日志语义、UAC 跳过改为无服务等。`_dispose_root` 线程等待/gc 保护保留，不可删。
- 未做代码签名；已发布 GitHub 预发布版 v0.3.0-rc.2。以下为 rc.2 完成后的最终冻结验证（完整表见 evidence §8）。

### 最终冻结构建与 live（已完成）

- **ZIP**：`hd2-bluecoin-case-0.3.0-rc.2-windows-x64-portable.zip`，16.7 MiB、980 entries，SHA-256 `ac782b7240db95ccaa782dbdfd5b43d74eb9a7739857ab98806066a122491461`；`BUILD_INFO` commit `59748bf96fab28d057d405543112ea091442d043`、source_tree_dirty `no`、Python 3.13.9 / PyInstaller 6.16.0、unsigned。构建时 123 项 unittest、冻结 CLI/GUI 离线 smoke、ZIP 解压 dry-run 通过。
- **防火墙修复 live 核心证据**：新解压路径在运行前 raw/custom 规则=0，历史自动询问规则=22（参考工具 10 + 本产品旧路径 12）；CLI 运行后 raw=922（+1）、custom=1、新路径规则仅一条 `HD2 BlueCoin Case Capture Relay 895e7386a7`（入站 TCP 443、仅为该 CLI exe、Profile Any），自动询问规则仍 22；GUI armed 后 raw=923、custom=2（新增窗口 exe 规则 `...f87bed62ad`），自动询问规则仍 22。**没有新增 TCP/UDP Query User 自动询问对**。
- **冻结 CLI**：新路径 `hd2-bluecoin.exe capture --launch-game --timeout 180` exit 0、224.988 s；`cleanup helper: hosts_clean=True cert_removed=True`，`drain: drained=False waited=181.525s graceful_closed=2 force_closed=0`，`cleanup complete`；token 长度 36/sha8 `ca300627`，文件核对后删除。CUA 排空期间及返回后约 100 s 的截图均飞船菜单、无 Error，游戏 Responding。
- **冻结 GUI**：env-gated `LiveTestController`（非手工鼠标）从无游戏运行状态启动最终 GUI；armed 3.83 s，`capture_outcome` `hosts_clean/cert_removed/drain_complete=true, elapsed=226.224, drain_seconds=180.422, graceful_closed=1, force_closed=0, token_length=36, token_sha8=0a9d880b`；1 轮 3/3 条 HTTP 200/SignatureValid/accepted/rewarded，`token_cleared=true`、warnings 空、退出0、reset 后状态 ready；结束后约 46 s CUA 截图飞船菜单且 Responding。
- **一次测试 harness 故障（不是产品失败）**：首次 GUI runner 的 `CloseMainWindow` 8s 超时后 `Stop-Process -Force` 只等2s 就判断游戏尚未退出并放弃，finally 强行终止了 armed 的 GUI，留下 hosts/CA/state。用冻结 `cleanup` 退出0自动还原（`hosts_clean=True cert_removed=True`、`stale capture cleaned`）。随后从无游戏进程状态重试，GUI 的打开游戏按钮启动成功，完整 1 轮 live 通过。此故障与恢复记入 evidence §8.5。
- **最终清理**：只删除本次临时解压路径的2条 `HD2 BlueCoin Case` 规则（通过管理员提权的私有清理脚本；非提权 PowerShell 被 Windows 拒绝属预期）。最终 raw 回到 921、该路径0、custom=0、旧自动询问规则仍22；hosts 标记无、state无、products端口无监听、私有 CLI token无、`inspect_system_status()=ready`，游戏保持运行（PID 33980 Responding）。测试规则未残留；文档与私有证据均无真实 token/签名。
- **实际 CI 与测试修正**：首次远端 run `52580598422`（head `74b0020`，产品代码同构建提交 `59748bf`）只在新增的路径哈希测试失败，原因是 GitHub runner 的临时目录有 8.3/别名，测试误把未解析路径与 `.resolve()` 后路径比较；产品实际始终用已解析 exe 计算哈希，非产品缺陷。仅测试修正提交 `f815d12`（已解析路径词法规范化对照）后，run `52580887451` 的 Unit tests / Compile all / Hygiene guard / Whitespace check 全绿。ZIP 仍是 `59748bf` 干净树产物，不需重建。
- **GitHub Release 分发（首个预发布）**：已发布 [v0.3.0-rc.2](https://github.com/deepseekv41flash/hd2-bluecoin-case/releases/tag/v0.3.0-rc.2)，资产为合并便携包（`ac782b72…1461`，17533068 bytes，与 live 验证 ZIP 逐字节一致）、CLI-only（`3d60f981…0239`，15214659 bytes）、GUI-only（`0c452b6d…06b5`，15400393 bytes）及三包 `SHA256SUMS.txt`。分包从同一 `dist/HD2 BlueCoin Case` 派生，仅省略另一个 exe、加入 `EDITION.txt`；同一 `_internal`/对应 exe 字节不变，CLI `--version`/预演/受保护 `--out` 与 GUI 真实 Tk 初始化/版本/helper 外部 state 拒绝离线冒烟通过。Release 正文存于 `docs/releases/v0.3.0-rc.2.md`。 Release API 复核：`isDraft=false`、`isPrerelease=true`、target `237756e`，四资产 `state=uploaded`，GitHub 报告的 bytes/digest 与本地/清单逐一相等；`SHA256SUMS.txt` 已重新下载并核对哈希。ZIP 完整重下载因本环境链路过慢未完成（已删半截私有下载）；发布核对依据 API 服务端 digest/字节数。
- **限制/下一步**：GUI live 是控制器自动跑真实冻结 exe/处理函数，不是人工鼠标；无 Python 干净VM、代码签名、稳定正式版、自动更新仍未做。本轮未再测多轮（rc.1 已验证2轮）；新规则只抑制交互式控制台 Defender 对本机 TCP443 的询问，不外推到 RDP 远程会话/组织策略/第三方防火墙。v0.3.0-rc.2 已作为首个 GitHub 预发布版发布；若后续转正式版，继续走完整离线/冻结/实机/CI 门禁。

### 后续注意（不要回退）

1. 防火墙规则必须在父进程 bind/listen 前创建；不要把 `run_privileged_helper("arm")` 移回启动服务之后。
2. 不要放宽成 `python.exe`、任意 Program、TCP+UDP、全部端口或入站任意服务；路径不得取自 state/外部输入。
3. 不要在 `_disarm` 早删规则；如需清理只按本产品组并由用户/管理员显式执行。助手 arm 内部回滚与正常 disarm 语义不同。
4. `services_start_failed` 的新语义是 arm 成功、启动失败后已还原本轮 hosts/CA，规则保留；旧错误指南“本次没有修改 hosts”已纠正，别再改回去。
5. 构建前 `__init__.py` 与 `pyproject.toml` 版本必须一致（当前 `0.3.0-rc.2`）。构建后记录 clean-tree BUILD_INFO/ZIP 哈希，再更新 README/CHANGELOG/evidence 的 live 结果并 commit/push。

## 0.3.0-rc.1 最新交接（2026-12-30，优先阅读）

> 以下 §0–§10 保留为 0.2.0-rc.1 基线记录；与本段冲突时以本段和 `docs/evidence.md` §7 为准。

### 本版已完成

- **Error 56 缓解（最终默认宽限 180 秒）**：`hd2bluecoin/proxy.py` 的 `CaptureProxyServer.stop(grace=...)` 先关 listener、让已接受隧道在宽限期继续双向转发；到期后让 relay 线程退出，再对 client/upstream 发 TLS `close_notify`（`_graceful_tls_shutdown`，有界等待），最后才硬关残留 sockets。`capture.py` 用 `DEFAULT_DRAIN_SECONDS=180`（校验上限 300 秒），记录 `drain_complete/drain_seconds/drain_force_closed/drain_graceful_closed` 并从日志输出；`CaptureResult`/`complete` 事件已带这些聚合字段。清理顺序仍是 **hosts 验证干净 → 移除 CA → 排空/停止中继**。
- **实机对照（关键，完整表见 evidence §7.2）**：10 秒排空到期硬切 → `waited=10.003s force_closed=2`，启动阶段 Error 7；10 秒 + close_notify → 源码一次成功，但冻结 CLI 过场后仍 Error 7；60 秒 + close_notify → 源码一次成功（到飞船），但最终 60 秒冻结构建（commit `6958766`）过场后仍 Error 7。**180 秒 + close_notify 源码实测**：`elapsed=212.992s, waited=181.105s, graceful_closed=1, force_closed=0`，返回时游戏已在飞船菜单，结束后 20 秒仍稳定。最终默认改为 **180 秒**；如启动更慢可能仍不足。
- **同一抓包重复发包**：`client.redeem_passes()`；`MAX_PASSES=20`、`DEFAULT_PASS_INTERVAL_SECONDS=25`。CLI `redeem --passes N [--pass-interval S]`（默认 1 轮/25s）；GUI 预演页 Spinbox 供 1–20 轮与 0–300s 冷却，确认框显示总请求数/冷却合计/低冷却风险；多轮发送中可“停止后续轮次”，关窗也会请求停止；当前一轮完成即止。每轮 3 活动顺序执行、每条重新随机并签名、同一 token 复用；首个非 200/非 SignatureValid/空 rewards/网络错/HTTP 429 立刻停止全部后续轮次，无自动重试、无并发。
- **报告/GUI 模型**：`redeem_passes` 报告新增 `passes_requested, passes_completed, pass_interval_seconds, rate_limited, cancelled` 与逐项 `pass_index`；`send_activity` 记录截断的 `retry_after`。`gui_model.parse_send_plan()` 校验输入；429 有专门提示与摘要；`sanitize_report`/诊断白名单覆盖新聚合字段但仍丢弃签名/请求字段/token。
- **限流实测（自有测试号，顺序请求）**：两个独立周期均为连续 **9 条成功**后下一条 HTTP 429；429 空 body、无 Retry-After，仍带 `HashStatus: SignatureValid`，但因状态非 200 判 `accepted=false`。空闲约 **69–75 秒**后单请求恢复 200。默认冷却改为 25 秒并加低于默认的风险提示；429 当前运行立即停、不重试。精确窗口/并发行为未测。详见 evidence §7.4。
- **relay 稳定性修复**：改造中加入短 `recv` 超时后发现 `BlockingIOError` 偶发未被捕获导致真实回环测试丢响应；把 `BlockingIOError/SSLWantReadError/SSLWantWriteError` 视为暂时唤醒，30 次真实 TLS 循环 30/30 通过。`RELAY_POLL_SECONDS=0.5`、`TLS_CLOSE_NOTIFY_TIMEOUT=0.75`、`GRACEFUL_STOP_WAIT_SECONDS=2.5`。
- **测试**：111 项离线 unittest 通过（0.2.0 的 95 + 16 项新增：TLS 排空/close_notify、重复轮次/429/取消/校验、GUI 模型与多轮流程等）；`compileall` 通过。`_dispose_root` 的线程等待/gc 保护不可删。
- **文档/版本**：`0.3.0-rc.1`；README / SECURITY / evidence §7 / CHANGELOG / PORTABLE_README 已同步。最终便携构建：commit `ba7f3804db866595f7dec91357bf283a58f2800b`（clean tree），ZIP SHA-256 `52feaaf1ff1473a9670a3e9eae4f9779f7c001a5a3ca092156e5a6b27bef7d92`，未签名。最终冻结 CLI `capture`（默认180s）：`waited=181.143s graceful_closed=2 force_closed=0`，CUA 返回时及20s后均飞船菜单无 Error；最终冻结 GUI env-gated live（2轮/25s）：`drain_seconds=181.44 graceful_closed=1 force_closed=0`，2/2轮 6/6条 rewarded、`token_cleared=true`、退出0、状态 ready。详见 evidence §7.5。

### 维护要点

- 不要退回 `stop` 到期直接 `shutdown(SHUT_RDWR)`；游戏会把硬断 TLS 显示成 Error 56/7。宽限期结束前的 `_stop` 触发只让 relay 循环退出，真正发 `close_notify` 在 `_handle_client`/`_graceful_tls_shutdown`。**宽限期不要改回 10/60 秒**：二者均在实机过场后报 Error 7；180 秒已在源码、最终冻结 CLI 与冻结 GUI live 中通过，如启动变慢需重新评估。
- 不要为修 relay 丢响应把 `BlockingIOError`/`SSLWant*` 从 recv 的暂时唤醒列表删除；同时保留现有 `scan` 只在 `client_to_upstream` 明文侧进行、不落正文。
- 发包默认值由实测决定：默认 1 轮；多轮默认 25 秒冷却。CLI 允许显式 0 冷却（为探测/高级用户）但会打印 429 风险；GUI 低于 25 秒在确认框警告。服务端若调整限流，需重测后再改默认，不能承诺永久。
- 研究仓仍无 429 阈值证据；`THIRDPARTY...md` 第 196 行只提到 `rewards:[]` 是第三方识别限流的方式。本轮数据仅写在本仓 evidence §7。
- 私有 live 目录（仓外，不提交）含截图、日志、原始/聚合报告与 probe 脚本；公开记录只留聚合。token 文件在收尾时删除。

### 下一步

- 用最终冻结 ZIP 再跑 `--version`、多轮 dry-run/确认路径与 GUI 自测（可设 `HD2_BLUECOIN_GUI_LIVE_PASSES` 指定多轮）后记录哈希与结果；之后才考虑 tag/Release/签名。
- 若继续研究限流，应先取得新授权边界并加入更长冷却/并发对照；不要通过重复撞 429 来自动重试。

## 0. 接手摘要（0.2.0-rc.1 历史基线）

- **已经完成什么**：
  - 0.1.0 的内置抓包与三活动一次性 `redeem` CLI 内核（0.1.0 实机记录在 evidence §4）。
  - 0.2.0 的 PyInstaller **onedir 便携包**（console CLI `hd2-bluecoin.exe` + windowed GUI `HD2 BlueCoin Case.exe` 共用 `_internal/`）、**Tkinter/ttk 单窗口 GUI**、冻结 exe 的同 exe 提权助手内部模式、`runtime` 路径保护、**抓包协作式取消/进度事件/结构化错误**、同进程清理失败后停止保留中继、UAC 未启动且 hosts 仍干净时跳过多余 UAC。
  - **2026-12-30 实机验证通过（用户明确授权，自有测试号）**：
    - 冻结 CLI（`0.2.0-alpha.1` PORTABLE ZIP，核心代码与 rc.1 相同）：`capture --launch-game --timeout 180` 在 armed 后由 Steam URI 自动拉起游戏、抓到 token、自动清理（`hosts_clean=True`, `cert_removed=True`）；随后 `redeem --confirm-send` 一次 pass 3/3 HTTP 200 / `SignatureValid` / rewards（×10；×2+×2；×100）。token 文件已删，私有报告只在仓外。
    - 冻结 GUI（`0.2.0-rc.1` 候选构建，环境变量门控的 `LiveTestController` 驱动真实 Tk 主循环与同一批按钮处理函数）：ready → 开始抓取 → armed（1.85s）→ 外部 runner 优雅关闭旧游戏 → GUI “打开游戏”Steam 重启 → token → 预演 → 自动回答确认对话框“是”→ 一次 3/3 200/SignatureValid/rewards → “完成”清内存会话（`token_cleared=True`）→ 退出 0；清理 `hosts_clean/cert_removed=True`，`system_level_after_reset=ready`。
    - 两条链结束后独立检查：hosts 无映射、根存储无临时 CA、443/8080/18080/28080/38080/48080 无监听、capture state 不存在；无 token 文件残留。
  - 95 项离线 unittest 全过；`tools/build_portable.py` 可一键完成版本检查、测试、PyInstaller 构建、许可声明、冻结离线冒烟、ZIP、SHA-256 与解压后冒烟。
- **验证到哪一步 / 还缺什么**：
  - **尚未做**真实鼠标/键盘逐按钮点击与真实显示/点击“确认发送”对话框：CUA 对新应用的访问授权超时（`APP_ACCESS_TIMED_OUT`），GUI 实机改由产品内 env-gated `gui_live_test.LiveTestController` 驱动（自动把 `askyesno` 回答为 True），真实执行了冻结 windowed exe 的 Tk 主循环、helper arm/disarm、抓包/清理、Steam URI 打开游戏处理函数、预览取块、一次真实发送、结果与完成重置。
  - **尚未做**无 Python/Git 的干净 Windows 10/11 x64 VM 手工全流程冒烟；未做真实 UAC 取消/允许人工弹窗路径（本机 `ConsentPromptBehaviorAdmin=0`，UAC 助手由系统自动提权）；未做代码签名、GitHub Release/Tag、自动更新或更新提示。
  - 便携包仍是本地 `dist/` 产物（被 `.gitignore` 忽略）；`BUILD_INFO.txt` 标记 `code_signing: unsigned`。
- **用户接下来的目标**：仍是“免费、易用、有人维护的替代品”。功能与受控实机已完成到 rc.1；剩下的是干净 VM 手工验收、Authenticode 签名与带哈希的发布、更新提示/兼容检查/CI 维护流程。
- **接手后不要先做的事**：不要为提高收益增加活动、循环、重试或自动发包；不要重写已实测的签名/抓包核心；不要把真实 token、keyblock、`--out` 报告、实机签名或账号字段提交/贴出；不要在未获用户明确授权时对真实账号运行 live；不要设置 `HD2_BLUECOIN_GUI_LIVE_TEST_FILE` 做日常启动（它会自动确认发送）。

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
| 奖励客户端 | `hd2bluecoin/client.py` | `validate_run_inputs()`、`build_activity_request()`、`send_activity()`、`redeem()`；固定 host/path、legacy UA、`Key_ID: t8w6`、三个固定活动；每请求新随机字段与当前微秒 `ct`；最多三条、单 pass、不重试；不跟随重定向、忽略环境代理、默认 TLS 校验。 |
| 签名原语 | `hd2bluecoin/signing.py` | `custom_hash/derive_k8/xor_body/compute_signature/ct_now`，与 0.1.0 相同。 |
| 本机取块 | `hd2bluecoin/keyblock.py` | 静态解析 PE32+、RVA→文件偏移并 XOR 解码 512 字节 legacy 块；硬编码布局针对 build 47662；自动从 Steam 注册表/库 VDF 找 exe，也支持 `--exe`/`HD2_EXE`/`--keyblock-file`。仓库不存真实块。 |
| GUI | `hd2bluecoin/gui.py` | `BlueCoinApp`（Tk 主线程）与后台 worker（`queue` 回传）。阶段包括状态检查、抓取/UAC/armed/取消、系统恢复、预览读取、预览、二次确认发送、结果表、capture/plan/cleanup/send 错误页、清理中/清理失败；固定“清理残留”和可展开诊断。关闭 busy 先取消/等待，unclean 先清理，清理失败保持窗口。token/keyblock/report 只在内存，`_destroy_window()`、`_reset_to_start()`、`_clear_secrets()` 清除。`main()` 支持 `HD2_BLUECOIN_GUI_SMOKE_FILE` 初始化冒烟钩子与 `HD2_BLUECOIN_GUI_LIVE_TEST_FILE` 实机自测钩子（见下）。 |
| GUI 实机自测 | `hd2bluecoin/gui_live_test.py` | 仅构建/发布验证用，`gui.main()` 在 env `HD2_BLUECOIN_GUI_LIVE_TEST_FILE` 存在时启用。`LiveTestController` 用 Tk `after` 驱动与按钮相同的处理函数（`_start_capture`、`_on_open_game`、`_confirm_and_send`、`_reset_to_start`），在 armed 写状态并等待 gate 文件（`HD2_BLUECOIN_GUI_LIVE_GATE_FILE`，默认 `<status>.go`）；自动把 `askyesno` 返回 True；写原子替换的脱敏状态 JSON（`stage`, `phase`, `elapsed_seconds`, `token_sha8`, `capture_outcome`, `report` 白名单）。默认启动不加载。**普通用户不要设置这些环境变量。** |
| GUI 模型 | `hd2bluecoin/gui_model.py` | 无 Tk 逻辑：`inspect_system_status()`（只读 state/hosts/certutil Root 扫描）、`detect_capture_ca()`、`load_signing_material()`、`request_steam_launch()`、错误码→动作文案、`activity_failure_hint()`、`describe_stopped_reason()`、`sanitize_report()`、`scrub_text()`、`build_diagnostics()`。 |
| 打包 spec | `packaging/hd2-bluecoin.spec` | 两个 `Analysis/PYZ/EXE`（CLI 排除 tkinter；GUI windowed 并收集 Tk/tkinter；共用 `_internal`）加一个 `COLLECT`，产物 `dist/HD2 Blue Coin Case/`。build 脚本先生成 `build/hd2bluecoin.ico`，spec 存在时作为图标与 GUI 数据。 |
| 构建/冒烟 | `tools/build_portable.py` | 版本一致性（`__init__.py` vs `pyproject.toml`）→ `unittest`（默认跑）→ 生成图标 → PyInstaller → 复制文档/GPL/第三方声明/BUILD_INFO → 冻结离线冒烟 → ZIP → SHA256SUMS → 解压后冒烟。可 `--skip-tests` / `--no-smoke`；不访问真实网络、不运行 capture/redeem/UAC。 |
| 便携说明 | `packaging/PORTABLE_README.txt` | 包内快速开始、风险、GUI/CLI 流程、许可提示、live 结果与限制。 |
| 测试 | `tests/` | 95 项离线 unittest：原有 57 + 冻结运行时/助手 5 + 抓包核心 11 + GUI 模型 17 + GUI mock 流程 5 = 95。GUI 流程测试用 Tk `withdraw()`，无显示环境自动 skip。`gui_live_test.py` 无单元测试，靠 2026-12-30 的冻结 GUI live 自测验证。 |
| 发布前检查 | `tools/check_hygiene.py`、`.github/workflows/ci.yml` | hygiene 扫描 git tracked 文本（凭据形状、UUID 字面量、机器路径、高熵、二进制等；可选 `--secrets` 读仓外 denylist）；CI 在 windows-latest 跑 install、unittest -v、compileall、hygiene、`git diff --check`。 |

运行依赖只有 Python `>=3.11` 和 `cryptography>=42`；其余是标准库（GUI 用 Tkinter/Ttk，Windows CPython 自带）。构建额外依赖 `[build] = ["pyinstaller>=6.16"]`。所有测试/当前功能面向 Windows 10/11 x64；`capture` 与 GUI 明确仅 Windows。

## 3. 当前使用方式

### 3.1 便携包（推荐普通用户；当前离线构建）

```powershell
python -m pip install ".[build]"
python tools/build_portable.py
# 产物：dist\HD2 BlueCoin Case\、dist\hd2-bluecoin-case-0.2.0-rc.1-windows-x64-portable.zip、dist\SHA256SUMS.txt
```

- 解压 ZIP → 双击 `HD2 BlueCoin Case.exe`；或运行同目录 `hd2-bluecoin.exe` 做 CLI。必须保留整个文件夹（含 `_internal/`），不能只复制 exe。
- GUI 流程：状态卡检查遗留 state/hosts 冲突/临时 CA → “开始抓取会话”（UAC）→ 等“已就绪”后按提示完全退出游戏、点“打开游戏（Steam）”或自行重启并登录测试号 → 自动恢复 hosts→CA→中继并进入预演 → “确认发送一次（最多 3 条）” → 默认“否”的二次确认 → 逐项结果 → “完成”清内存会话。固定底部“清理残留”和诊断/保存脱敏诊断。
- 便携包**未签名、未发布到 Releases**；本轮只在本地 `dist/` 生成（被 `.gitignore` 忽略）。SmartScreen 可能拦未签名 exe；核对 SHA256SUMS。
- **测试环境变量（仅维护者）**：`HD2_BLUECOIN_GUI_SMOKE_FILE` 做 withdrawn 初始化并写状态 JSON；`HD2_BLUECOIN_GUI_LIVE_TEST_FILE` 启用实机自测控制器，需要外部 runner 配合 gate 并在 armed 时关旧游戏，会自动把确认对话框回答“是”并发送一次请求。**普通用户不要设置 GUI 测试变量。**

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
- 旧 keep-alive 连接不会热切到新 hosts。游戏已运行时 `capture` 很可能超时并自动清理（已知边界）。正确流程是 armed 后重新启动/登录测试号。`--launch-game` 与 GUI 的“打开游戏（Steam）”同用 `steam://rungameid/553850`；**2026-12-30 的冻结 CLI 与冻结 GUI 实机中两者均成功**。
- `redeem` 默认 dry-run；`--confirm-send` 才发送；`--out` 报告含 `X-Signature`、请求字段、`ct` 等现场性数据，按私有日志保管，不贴 issue/提交。
- GUI 可展开“诊断”并保存脱敏 JSON（白名单 + scrub：token/UUID/Authorization/外网 IP/用户目录；不含签名/请求字段/响应正文/账号 ID/keyblock）。

## 4. 抓包生命周期与不可破坏的不变量

### 4.1 生命周期

1. **清场与防冲突**：仅 Windows；timeout 5..1800 秒。有旧 `state.json` 先 `cleanup_stale_capture()`；无 state 但 hosts 已有该 API 的活动映射则拒绝。解析真实公网 DNS、选本机到真实 API 的非回环 IPv4 与空闲 loopback CRL 端口，再生成 CA/leaf/CRL。
2. **先写 state 再起服务**：state 记录主机、标记、监听 IP、origin IP、证书路径、CA 指纹/摘要等。启动 loopback CRL 与 `<本机IP>:443` TLS 中继；启动失败则停已起服务并清理私有文件，此阶段尚未改 hosts。
3. **一次 UAC arm**：`_privileged` 验证 state；把 CA 安装到 `LocalMachine\Root`，备份 hosts 原字节，追加带标记的一行并验证该 API 正好一条活动映射。中途失败尝试逆序回滚 hosts 与证书并返回失败报告。成功后 state 标为 `armed`。
4. **等待**：中继只从 UA 含 `Stingray` 的请求头窗口扫描 `Authorization: session <UUID>`，第一次有效值置事件；扫描 tail 上限 8192 字节，不保存正文。等待循环每 ≤0.25s 检查 `cancel_event`、超时或 `KeyboardInterrupt`。
5. **先 hosts、再证书、最后停服务**：进入 `finally` 总是 disarm。助手先移除带标记行并回读确认既无标记也无任何该 API 活动映射；只有 hosts 确认干净后才删临时根 CA 并验证不存在。hosts 不干净时故意保留中继与 state；此时抛错并不返回 token。hosts 已清但证书删除失败时停中继，但保留 state 并拒绝把 token 交给上层，提示重试 cleanup。
6. **成功收尾**：hosts 干净、证书已移除后，停中继/CRL、删除 `certs/`、state、备份等私有文件；`capture_session()` 才返回 `CaptureResult(token=...)`，CLI 随后写私有 token 文件；GUI 只把 token 保存在内存。

### 4.2 0.2.0 新增的语义与必须保持

- **`capture_session()` 结构化结果**：`CaptureResult(token, hosts_clean, cert_removed, elapsed_seconds, phase="complete")`；只有清理验证通过才返回；token 字段 `repr=False`。`capture_token()` 只是返回 `.token` 的兼容包装。
- **`CaptureEvent` 阶段**：`preparing, stale_cleanup, resolving, certificates, starting, arming, armed, waiting, captured, cleanup, complete, error`；事件消息/数据绝不含 token。progress 回调在工作线程调用，回调抛错被忽略；GUI 通过 `queue.Queue` 转回 Tk 线程。
- **协作取消**：`cancel_event` 在入口/准备阶段边界/启动服务前/arm 前/等待循环协作检查；预置或早于 UAC 的取消只需停本地服务/删私有文件（无需 UAC）；已 armed 后的取消仍必须走完整 `disarm → 停中继 → 清理私有文件`。取消或超时且未拿到 token → 结构化错误 `cancelled`/`timeout`（cleanup_complete=True 等）；已拿到的 token 只有在清理成功后才返回。
- **结构化 `CaptureError`**：属性 `code, phase, hosts_clean, cert_removed, cleanup_complete, detail` 与 `to_dict()`；常见码：`not_windows, invalid_timeout, hosts_read_failed, external_api_mapping, origin_resolve_failed, invalid_listen_ip, local_route_failed, certificate_prepare_failed, services_start_failed, arm_not_authorized, arm_failed, hosts_cleanup_failed, certificate_cleanup_failed, timeout, cancelled, capture_failed`。`cleanup_complete=False` / 不安全错误必须让 GUI 显示清理入口而不是假装成功。
- **保留服务与同进程清理**：hosts 清理失败时 `_retain_services(proxy, crl)`，中继保持运行；同进程随后 `cleanup_stale_capture()` 验证 hosts 干净（或确认无活动映射）后，`_stop_retained_services()` 才停它们（即使证书移除还需要重试，hosts 干净也可先停中继）。单独 CLI 进程无法停另一个 GUI 进程的 socket；GUI 的在进程内“清理残留”与关窗清理才具备这个能力。**不得在 hosts 未确认干净前先停中继。**
- **可信证据的 UAC 跳过**：`ElevationNotStarted` 只表示助手进程从未创建（UAC 取消/ShellExecuteExW 失败/admin 子进程 OSError）。仅当 `not armed and arm_not_started` 且独立读取 hosts 无该 API 活动映射、无标记时，才合成成功清理并跳过第二次 UAC；若 hosts 不干净或任何不确定，回退到原保守 `_disarm_with_helper`（可能再弹 UAC）。不要把「第一次 UAC 取消」无条件等同于未修改。
- **冻结助手**：源码模式参数必须以 `-m hd2bluecoin._privileged` 开头；frozen 模式必须是 `[HELPER_FLAG, action, --state-file, ..., --result-file, ...]`，exe 自己通过 `cli.main` / `gui_entry.main` 的最早派发进入 `_privileged.main`。窗口化 exe 必须在导入 Tk/argparse 之前处理 helper 并确保 stdio 为 None 时不会炸。`elevation.run_privileged_helper()` 继续通过 result JSON 文件 + 退出码传结果，不依赖 stdout。
- **路径/保护边界**：`runtime.install_dir()` 在 frozen 下是 exe 所在文件夹（helper cwd 与保护区），`resource_root()` 是 `_MEIPASS`（onedir 为 `_internal`，只读资源/图标）；源码下都是仓根。**不要用 `__file__` 推冻结后的可写位置，不要把 state/cert/token 写进 `_internal` 或 exe 目录。**
- **不动的主不变量**：hosts 原文/编码/换行不可破坏；真实 origin IPv4 必须在改 hosts 前解析；上游连接保留证书校验、SNI 为真实 API；CA 私钥只留内存不落盘；中继只服务固定 API 主机，只提取 session token，不存正文，不变通用代理；证书/状态/结果只能在批准的私有抓包目录（`_privileged` 校验路径、CA 摘要与 thumbprint）；不要放宽到任意路径/主机/标记；不要与其他改 hosts/证书存储的软件并发。
- **GUI 关闭不变量**：busy 时关窗只设 `close_requested`（capture 时同时 `cancel_event.set()`）并阻止销毁；capture 失败且 `cleanup_complete is not True` 时若关窗请求则自动尝试清理；清理成功后才 `_destroy_window()`；清理失败保留窗口并清除 `close_requested` 显示 cleanup_error。`_destroy_window()` 取消 `after` 轮询、停 progress 后销毁并清空内存秘密。**不要为了退出方便绕过这一步。**
- **GUI live 自测不变量（仅验证用）**：只在 `HD2_BLUECOIN_GUI_LIVE_TEST_FILE` 设置时加载；默认启动不 import/不启用。armed 时必须等外部 gate（外部 runner 有机会关闭旧游戏）；自动确认只替换 `askyesno` 并立即恢复；结束/失败时都要写最终状态并销毁窗口；状态 JSON 只含 `token_sha8`、清理布尔值与 `sanitize_report()` 白名单，不含 token/签名/请求字段。

## 5. 奖励客户端关键行为

- 固定配置在 `client.py`：API 主机 `api.live.prod.thehelldiversgame.com`、路径 `/api/Operation/Mission/ActivityV2`、legacy UA、`Key_ID: t8w6`、三个活动 ID `2140130854`、`170839374`、`1967761220`。`--ua`/`--key-id`/`--keyblock-file` 是高级覆盖，必须配套；GUI 不暴露这些主路径选项，只允许自动定位或手动选择 `helldivers2.exe`（以及高级 CLI 的 keyblock 覆盖）。
- `keyblock.py` 的 `LEGACY_TABLE_RVA` / `LEGACY_XOR_KEY` 是 **build 47662 布局参数**，不是 512 字节内容。自动取块失败/新 build 时 GUI 翻译为“当前游戏版本尚未适配/签名布局不一致”，不要静默用旧块或回退进程内存；CLI 报可操作错误。
- 每个请求重新生成 `uniqueId`/`objectId`/UUIDv4 `missionId`/当前 Unix 微秒 `ct` 并重算 `X-Signature`；不得重放旧签名或缓存请求对象。
- 只有 HTTP 200 **且** `HashStatus: SignatureValid` 才 `accepted`；`accepted` 且解析出非空 rewards 才 `rewarded`。顺序循环遇首个未 rewarded 立刻停；`stopped_reason` 为 `not_accepted` 或 `no_rewards`；成功之间默认 sleep 0.75s。最多三条、单 pass、不重试、不循环、无假 `/Mission/end`、无任意活动遍历、无并发。不要为提高成功率自动重试 401/422/超时。
- 默认 HTTPS opener 使用系统信任校验、无环境代理、不跟随重定向。公开/诊断输出只保留 `mixId`/`amount`；token 在异常字符串中会被替换为 `<redacted>`。GUI 只显示 sha8 与长度 36。
- **GUI 确认语义**：抓取成功并读块/`validate_run_inputs` 通过后才到预演；点击“确认发送一次（最多 3 条）”后调用 `messagebox.askyesno(..., icon="warning", default="no")`，取消不发送。发送线程只调用一次 `redeem(token=..., keyblock=...)`（默认参数）；结果页不提供重发/重试按钮；`完成`清空内存秘密。预演本身不联网。live 自测钩子仅把 `askyesno` 替换为 True（真实对话框未显示，限制见 §6）。
- 奖励是服务端行为：同日不同次中间活动返回过 `1+1`、`3+3`、`2+2`；2026-12-30 两次实机均为 `2+2`。不保证固定数量、重复领取上限、余额持久化或未来仍可用。版本说明与 UI 都不能承诺收益。

## 6. 已验证证据与未验证边界

**离线（0.2.0-rc.1）**：95 项 unittest 全过；覆盖既有 57 项 + 冻结运行时/助手 5 + 抓包核心 11（取消/超时/结构化结果/清理失败同进程重试/UAC 跳过/回退/回调安全）+ GUI 模型 17（状态、错误翻译、脱敏、取块/Steam）+ GUI mock 流程 5（抓取→预演→确认→结果、armed 取消/关窗、清理失败重试、清理确认）。详见 [evidence §2](evidence.md)。

**冻结离线冒烟（2026-12-29 / rc.1 重建）**：`tools/build_portable.py` 通过 95 tests、版本 `0.2.0-rc.1`、冻结 CLI `--version`、合成 dry-run、无效输入退出 2、仓内 `--out` 拒绝、CLI/GUI helper 参数校验、冻结 GUI 初始化冒烟、ZIP 解压 dry-run。详见 [evidence §3](evidence.md)。

**实机（2026-12-30，自有测试号，用户授权，[evidence §5](evidence.md)）**：
- **冻结 CLI**（0.2.0-alpha.1 便携 ZIP，核心与 rc.1 相同）：游戏运行中先 `CloseMainWindow` 关闭；`capture --out <私有> --launch-game --timeout 180` → armed → `requested Steam launch` → 游戏约 8s 后经 Steam URI 重启 → 中继建连 4 次 → 抓到 token → `hosts_clean=True cert_removed=True` → cleanup complete。独立核验 hosts/CA/端口/state 全干净，游戏仍运行（再次出现瞬时 Error 56，与旧记录一致，非清理判据）。dry-run 通过；`redeem --confirm-send` 退出 0、3/3 HTTP 200 / SignatureValid / rewarded：×10；×2+×2；×100。私有报告仅在仓外且不含 token；token 文件已删除。
- **冻结 GUI**（0.2.0-rc.1 候选构建，env-gated `LiveTestController`，非真实鼠标）：状态 ready → 抓取 → armed（1.85s）→ 外部 runner 用 `CloseMainWindow` 优雅关旧游戏并写 gate → GUI 打开游戏处理函数走 Steam URI（7.92s）→ token 抓取（51.1s 含启动登录）→ 预览 → 自动确认（51.78s）→ 结果（58.84s）→ 完成清密（59.39s）→ 退出 0。`capture_outcome` hosts_clean/cert_removed 均 True；`token_cleared=True`、warnings=[]、system_level_after_reset=ready；3/3 200/SignatureValid/rewarded（×10；×2+×2；×100）。清理后独立核验 hosts/CA/端口/state/token 文件干净，游戏仍运行。

**未验证 / 限制**：
- 真实鼠标/键盘逐按钮点击与真实显示/点击“确认发送”对话框（CUA 对新应用访问授权超时，GUI 实机由自测控制器自动回答并调用同一批处理函数）；无 Python/Git 干净 Windows 10/11 x64 VM 手工全流程；真实 UAC 允许/取消人工弹窗（本机 `ConsentPromptBehaviorAdmin=0` 自动提权成功）。
- 无源码签名的正式发布、GitHub Release/Tag、自动更新/更新提示；公开克隆后的 GitHub Actions 结果（本地已有 CI，待推送验证最新 rc.1 提交）；跨机器/小屏/高 DPI 手工走查；游戏更新后的兼容；奖励持久化/余额/重复上限。

**历史 live（0.1.0，2026-12-29）**：内置 `capture` 独立抓包 + 超时自动清理 + armed 后经 Steam 重启抓到 token + 三活动一次 pass 3/3 全 200/SignatureValid/rewards；Error 56 可能的瞬时提示；详表见 [evidence §4](evidence.md)。0.2.0 的编排改动只通过离线/mock 与 2026-12-30 的 live（上文）验证；0.1.0 记录不代替新版本验证。

## 7. 产品化路线进展与剩余

### 阶段 A：冻结后可用 — **离线 + 冻结 CLI 实机完成；干净 VM 未做**

- [x] `runtime.py` + 冻结入口 + helper 内部模式（同 exe 重入、管理员直连与 UAC runas、windowed stdio 防 None）。
- [x] `tools/build_portable.py` + `packaging/hd2-bluecoin.spec` 产出 onedir（CLI + GUI 共用 `_internal`）、图标、文档、LICENSE、BUILD_INFO、THIRD_PARTY_NOTICES/licenses、ZIP、SHA256SUMS；冻结离线冒烟 + ZIP 解压后冒烟通过。
- [x] `--out` 冻结安装树/资源目录保护；私有 state/cert/token 仍在 `%LOCALAPPDATA%\HD2BlueCoinCase`（或环境覆盖）下。
- [x] 2026-12-30 冻结 CLI 实机：`--launch-game` 自动启动、抓取 token、清理、dry-run、一次 3/3 redeem 通过（0.2.0-alpha.1 便携 ZIP，核心与 rc.1 相同）。
- [ ] 在无 Python/Git 的干净 Windows 10/11 x64 VM 手工完成与当前 CLI 等价的非 live 冒烟（UAC 允许/取消、超时、Ctrl+C、cleanup、不同 cwd、非中文路径），以及 UAC 交互弹窗/取消路径的实机（本机为自动提权）。
- [ ] Authenticode 代码签名与签名后发布校验；当前未签名便携包只是本地 `dist/` 产物，未发布 Releases。

### 阶段 B：单窗口薄 GUI — **实现 + 离线/mock + 冻结 GUI 受控实机完成；手工点击/干净 VM 未做**

- [x] 单窗口 Tkinter/ttk 流程：启动状态检查（只读）→ 抓取/UAC 说明 → armed 指导（退出游戏、Steam 按钮、倒计时、取消）→ 系统已恢复确认 → 预演（不联网）→ 默认否的二次确认 → 逐项结果 → 完成清密。
- [x] 固定“清理残留”；同进程清理可停失败时保留的中继；关闭 busy 先取消/等待，unclean 先清理，清理失败保持窗口；诊断面板和保存脱敏诊断（白名单+scrub）。
- [x] GUI 模型（状态/错误翻译/脱敏）与 Tk mock 流程测试；无显示环境自动 skip；960×790 对 start/armed/preview/result 截图检查过，并修过 preview 内容溢出。
- [x] 2026-12-30 冻结 GUI 实机（`0.2.0-rc.1` 候选构建）：通过 `HD2_BLUECOIN_GUI_LIVE_TEST_FILE` 门控的 `LiveTestController` 在真实 Tk 主循环里调用与按钮相同的处理函数；外部 runner 在 armed 后 `CloseMainWindow` 优雅关闭旧游戏并写 gate；验证 Steam URI 按钮、抓取/清理、预览、自动确认、一次真实 3/3 发送、结果、“完成”清内存会话、退出 0；清理后独立检查干净。
- [ ] 用真实鼠标/键盘（CUA 授权或手工）再做一遍，包含真实“确认发送”对话框点击与诊断导出文件对话框；做无 Python 干净 VM、小屏/高 DPI/非中文路径的交互走查。

### 阶段 C：发布与持续维护 — **刚开始**

- [x] 基础 Windows CI（`.github/workflows/ci.yml`：install、unittest、compileall、hygiene、`git diff --check`）；rc.1 提交后需看远端 Actions 结果。
- [x] 版本 `0.2.0-rc.1`、CHANGELOG、README/SECURITY/evidence/HANDOFF 同步；第三方 notice 生成；live 结果与限制写入文档。
- [ ] GitHub Releases：带版本号构建 + SHA-256 + 变更说明；建议先取得代码签名证书再公开发布。
- [ ] 启动时版本/构建与取块兼容检查、更新提示（只通知，不静默自更新或自动提权更新）。
- [ ] issue 模板/脱敏流程；干净 VM/公开克隆的发布前回归；稳定版节奏（rc → 稳定后正式版）。
- [ ] 游戏 build 变化触发点：先查自动定位与 `extract_legacy_keyblock()`；RVA 变化要重新确定映射并加测试；服务端 401/422/404/限流/空 rewards 停手留证，不加自动重试。

## 8. 已知粗糙点与陷阱（诚实清单）

1. **GUI live 是内部自测驱动，不是手工 UI 验收。** CUA 对新应用的访问授权超时，`LiveTestController` 自动回答 `askyesno` 的“确认发送”对话框（对话框本身未真实显示/点击），并等待外部 runner 在 armed 后关闭旧游戏。它真实运行了冻结 windowed exe、Tk 主循环、helper arm/disarm、抓包/清理、Steam URI 打开游戏处理函数、取块预览、一次真实 redeem、结果落地与完成重置。手工点击/真实对话框/干净 VM 仍需补做，不能把 rc.1 的 live 写成手工 GUI 验收。
2. **测试钩子容易误用。** `HD2_BLUECOIN_GUI_LIVE_TEST_FILE` 启用后会自动抓取并确认发送一次；`HD2_BLUECOIN_GUI_SMOKE_FILE` 只做初始化。普通启动不设置它们不会加载/启用；不要把这两个变量写进快捷方式或用户文档。状态文件只写 `token_sha8` 与脱敏报告，但仍应按私有日志保管。
3. **UAC 取消的跳过范围有限。** 只有 `ElevationNotStarted` 且 hosts 独立复核干净才跳过第二次 UAC；其他 arm 失败/无结果仍保守调用 helper disarm（可能再弹 UAC）。本机 live 是 `ConsentPromptBehaviorAdmin=0` 的自动提权成功，UAC 取消/允许人工弹窗路径未实机覆盖。
4. **跨进程清理保留中继。** 单独 CLI `cleanup` 进程无法停止另一个 GUI 进程里的保留中继；同进程 GUI “清理残留”会停。若外部清理成功，GUI 里的清理按钮/退出检查可再停（会看到 `cleaned=False` 与无活动映射）；不要在 hosts 未验证干净前直接等终端清理完就认为一切结束。
5. **Error 56 仍会出现在清理/中继停止之后。** 0.1.0 与 2026-12-30 都再次观察到；清理状态独立检查干净。先确认 hosts/CA/端口/state，再 Retry/等待/重启；文档保持“可能原因之一”的措辞，不当作清理失败或成功的判据。
6. **时间敏感。** 游戏先启动再抓包通常要等连接过期；server rewards 会变（0.1.0 见过 ×1/×2/×3，2026-12-30 两次均为 ×2）；活动可能下线；API/build 会变。产品易用性与维护提示都不能承诺收益或永久可用。
7. **`--out` 报告“脱敏”仅指凭据/正文层面。** 其中 `X-Signature`、请求字段、`ct` 是现场数据，按私有日志保管，不公开提交/贴出。本次私有报告只在仓外，未入库；token 文件已删。GUI 不写报告文件（诊断 JSON 是另一套白名单）。
8. **CLI token 文件默认保留；GUI 仅内存。** CLI 成功后不会自动删 token 文件；live 验证后人工删。GUI 的 token/keyblock/report 在 `_reset_to_start`/`_destroy_window` 清空（live `token_cleared=True`）。
9. **便携构建依赖本机环境。** `tools/build_portable.py` 用当前 Python/PyInstaller/cryptography 与已安装许可文本生成 notice；不是可复现锁版本的 hermetic 构建。`build/` 与 `dist/` 被 `.gitignore` 忽略，构建产物不入库。最终本地 rc.1 构建基于提交 `fb54720b100205a5702f3a04366d382d1b8b3fd0`、工作树干净时完成：ZIP 16.7 MiB / 980 个条目，SHA-256 `f527d24cdef35ccec3ba0d5e23be9a2cae3606c8f7efa0dec5e33dfa9b0320ca`（`dist/SHA256SUMS.txt` 同值；随后只再提交文档，`dist/` 不入库）。未签名。
10. **GUI 尺寸/DPI。** 默认 960×790、minsize 880×660，body 不是滚动区；默认尺寸四个主要界面已截图检查并修过 preview 溢出。小屏/125%+ DPI/非中文路径未手工走查。
11. **测试窗口。** `tests/test_gui_flow.py` 创建 Tk root 并 mock 后端，无显示环境 skip；本轮修过 after 回调未取消导致的 Tk 清理噪声。不要在测试里用真实 `capture_session`/网络/UAC。`gui_live_test.py` 没有单元测试，仅由 2026-12-30 的冻结 GUI 实机验证覆盖。
12. **版本与发布状态。** 0.2.0-rc.1 只是候选版：live 通过但手工 UI/干净 VM/真实 UAC 交互/代码签名/Release 均未做；未创建 Tag/Release。按用户版本规则，正式稳定版需等 bug/验证收尾后再出。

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

本轮交接提交时 tracked 文件数为 47。`--secrets` 可在本地加一份仓外私有 denylist 做更严格扫描，绝不能提交 denylist 或其匹配到的值。

只读系统清理核查（PowerShell；不要为诊断随意改系统）：

```powershell
Select-String -Path "$env:SystemRoot\System32\drivers\etc\hosts" -Pattern 'hd2-bluecoin-case|api\.live\.prod\.thehelldiversgame\.com'
Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in 443,8080,18080,28080,38080,48080 }
Test-Path "$env:LOCALAPPDATA\HD2BlueCoinCase\capture"
Get-ChildItem Cert:\LocalMachine\Root | Where-Object { $_.Subject -match 'HD2 Blue Coin Case Local Capture CA' }
```

期望已清理状态：hosts 无相关匹配；443 与 CRL 候选端口无本产品监听；capture 目录不存在或为空；根存储无该临时 CA。若确实存在活动抓取，不要突然删除文件/终止中继，按 [SECURITY](../SECURITY.md) 引导 `cleanup`/“清理残留”或手动恢复顺序。

若要在自有测试号上重跑 live 自测：仅在获得用户明确授权后，使用仓外解压的 rc.1 冻结 GUI；设置 `HD2_BLUECOIN_GUI_LIVE_TEST_FILE` 与 gate 文件，外部 runner 在 armed 时 `CloseMainWindow` 关闭旧游戏并写 gate，结束后核验状态、删除任何私有 token/report。不要把 2026-12-30 的结果写成对未来/对他人账号的保证。

## 10. 下一步清单

- [x] 创建冻结打包入口，处理 `sys.executable`/helper 模式、资源路径、Tk 与 `cryptography` 打包。
- [x] 产出 Windows x64 onedir 便携包与构建脚本；完成冻结离线冒烟（`--version`、dry-run、无效输入、仓内 `--out`、双 exe helper 校验、GUI 初始化、ZIP 解压后 dry-run）。
- [x] 为 `capture_token`/`capture_session` 增加协作式取消/进度/结构化错误与结构化结果，保持“先 hosts、再证书、最后停服务”的清理语义；补清理失败同进程重试与 UAC 跳过测试。
- [x] 实现 Tkinter/ttk 单窗口薄流程与清理/诊断入口；同步 README/CHANGELOG/evidence/SECURITY/HANDOFF；基础 Windows CI。
- [x] 2026-12-30 在自有测试号且获授权时，完成冻结 CLI（`--launch-game` + capture + 清理 + 一次 3/3 redeem）与冻结 GUI（内部自测控制器：开始抓取→armed→打开游戏→预览→自动确认→一次 3/3 redeem→完成清密→退出）的受控实机；删 token、私有报告只在仓外。
- [x] 新增仅构建验证用的 `gui_live_test.LiveTestController`、版本升 `0.2.0-rc.1`、文档/证据同步、第三方 notice。
- [ ] 真实鼠标/键盘 GUI 逐按钮点击与真实“确认发送”对话框点击（CUA 授权或手工）；诊断导出对话框；小屏/高 DPI/非中文路径交互走查。
- [ ] 在无 Python/Git 的干净 Windows 10/11 x64 VM 上完成便携包手工冒烟：`--version`、dry-run、UAC 允许/取消、超时、Ctrl+C、cleanup、不同 cwd、非中文路径；补测 UAC 人工弹窗路径。
- [ ] 发布带版本/哈希的**签名**构建，建立更新提示（只通知）、发布前 CI/兼容检查与 issue 脱敏流程；据后续验证结果从 rc.1 转正式版。

完成这些后，本工具才更接近“免费、易用、有人维护的替代品”；当前是**完成离线与受控实机、尚待手工 GUI/干净 VM/签名发布收尾的 0.2.0-rc.1**。
