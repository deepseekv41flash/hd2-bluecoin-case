# hd2-bluecoin-case

《HELLDIVERS 2》**ActivityV2 奖励客户端的最小 GPLv3 产品实现**，也是研究仓 [`deepseekv41flash/hd2-signature-lab`](https://github.com/deepseekv41flash/hd2-signature-lab) 的第一个应用案例。

它把研究仓验证过的“请求签名 + 从自有 exe 静态取块”变成一条可以直接运行的最小产品链：读取你抓到的当前会话 token，用历史验证过的 legacy UA、`Key_ID: t8w6` 和本机 exe 解出的 512 字节签名块，对三个已知会返回奖励的 ActivityV2 活动各发一条签名 POST，并只显示服务器回执里的 `mixId` / `amount`。**默认 dry-run；`--confirm-send` 才发送。**

> **高风险、仅测试账号。** 本工具会让服务器向当前账号发放奖励，可能违反游戏服务条款并导致封号、奖励回收或其他账号处置。作者只在**自有测试账号**上做过实测，主号未用于该产品验证。不要在你的主账号、别人的账号或生产环境上运行。使用即自担风险。本项目与 Arrowhead Game Studios、Sony Interactive Entertainment 或 Steam 无关，未获其认可。

## 它是什么、不是什么

**是：**

- 研究仓的**应用案例/产品仓**：研究仓负责抓会话 token、离线恢复签名材料与算法验证；本仓负责把签名能力用到具体业务 `POST /api/Operation/Mission/ActivityV2`。
- 一个约数百行、无第三方运行时依赖的 Python 3.11+ CLI。
- **独立 GPLv3 仓库**：本仓代码采用 `GPL-3.0-only`，不是研究仓的 MIT 版本。两仓分离，研究仓“不做一键发包/批量工具”的约束不被破坏。

**不是 / 当前最小实现刻意没有做的：**

- 不包含 MITM 抓包/证书安装/token 自动提取；获取 session token 请按研究仓的[捕获步骤](https://github.com/deepseekv41flash/hd2-signature-lab/blob/main/docs/capture-session-token.md)操作。本仓只读取研究仓产出的私有 token 文件。
- 不包含游戏内存读写、进程注入、修改游戏文件、反作弊绕过或驱动。
- 不发送 `/api/Operation/Mission/end` 假结算，不构造任意奖励字段；只发送三个内置活动 ID 的 ActivityV2 请求，由服务器按配置自行决定并返回奖励。
- 没有无限循环、重试、并发、批量参数。每次执行最多 **3 条**请求：每个内置活动一条，串行，遇到第一个非 200/非 `SignatureValid`/无奖励结果立即停止。要再跑一次必须由你再次显式执行。
- 不包含 GUI、托盘、自动更新、持久化 token。token 只从你指定的私有文件读取，不打印、不写入结果报告。

## 快速开始

### 1. 准备当前会话 token（由研究仓完成）

本仓不自带抓包。请按 [`hd2-signature-lab` 的抓包文档](https://github.com/deepseekv41flash/hd2-signature-lab/blob/main/docs/capture-session-token.md) 用 toolkit 的一次性 scratch 副本和原始头补丁，在**自己的测试账号**登录后抓到当前 `Authorization: session <UUID>`，并运行其 `capture/extract_session_token.py` 写入仓外私有文件，例如：

```text
%LOCALAPPDATA%\HD2SignatureLab\session_token.txt
```

确认：`hosts` 已还原、捕获代理已停；测试账号仍停留在捕获时的登录会话。重新登录会使旧 token 失效（401）。

> 本仓的 live 验证使用的是作者私有工具从运行中的测试号进程只读取得的当前 token；公开产品路径推荐用研究仓抓包得到 token。两者只影响“如何拿到当前有效会话”，不影响本仓的签名/发送实现。

### 2. 获取并离线测试本仓

```powershell
git clone https://github.com/deepseekv41flash/hd2-bluecoin-case.git
Set-Location hd2-bluecoin-case
python -m unittest discover -s tests -v
```

要求 Python 3.11+；核心运行与测试只用标准库，不需要 `pip install`。也可以可选安装为命令：

```powershell
python -m pip install .
hd2-bluecoin --version
```

### 3. 预演（默认不联网）

```powershell
$lab = Join-Path $env:LOCALAPPDATA 'HD2SignatureLab'
$token = Join-Path $lab 'session_token.txt'

python -m hd2bluecoin redeem --token-file $token
```

默认会自动从本机 Steam 注册表/库配置定位 `helldivers2.exe`（也支持环境变量 `HD2_EXE`），静态解码其中与 legacy `t8w6` 历史配对的 512 字节块；不读进程、不落盘块内容。预演只打印：

- `DRY-RUN (no network connection)`；
- 打码 token（只显示长度与 SHA-256 前 8 位，不显示原值）；
- 默认 `Key_ID: t8w6`、legacy UA（72 字节协议常量）与 keyblock 字节数；
- 三个活动 ID：`2140130854`、`170839374`、`1967761220`；
- 本次一次通过最多发 3 条请求，失败即停。

若自动定位失败，显式传 `--exe "<SteamLibrary>\steamapps\common\Helldivers 2\bin\helldivers2.exe"`，或传已验证的 512 字节块 `--keyblock-file <local-block.bin>`。

### 4. 真正发送一次（需明确确认）

确认这是你自己的测试账号、当前 token 有效、愿意承担奖励/风控后果后：

```powershell
python -m hd2bluecoin redeem --token-file $token --confirm-send `
  --out (Join-Path $lab 'bluecoin-run.json')
```

行为：

1. 顺序遍历三个内置活动 ID；每个活动生成新的随机 32 位 `uniqueId` / `objectId`、UUIDv4 `missionId`，body 为
   `{"uniqueId":...,"activityId32":<id>,"missionId":"...","objectId":...,"gmiStr":"","participants":[]}`；
2. 每条都用当前本机 Unix 微秒 `ct` 重新计算 `X-Signature`（使用 legacy UA、`Key_ID: t8w6`、本机 exe 解出的 512 字节块），不重放旧签名；
3. 逐条 POST 到 `https://api.live.prod.thehelldiversgame.com/api/Operation/Mission/ActivityV2`，使用默认 TLS 校验、直连（忽略环境代理）、不跟随重定向；
4. 只有 `status=200` **且** `HashStatus: SignatureValid` **且** 响应里解析到奖励项，才继续下一条；每个成功之间默认等 0.75 秒；否则立即停止（不重试、不补发剩余活动）；
5. 只保留/显示 `mixId` 与 `amount`，忽略并丢弃响应里的 `platformAccountId`；不落盘 token、Authorization、keyblock、响应正文。`--out` 是可选的脱敏 JSON 运行报告，请放仓外。

成功退出码 0 且打印 `result: ok=True`；HTTP/业务/网络不满足成功条件退出 1 并给出停止原因；输入错误退出 2 且未联网。`--json` 只输出机器可读 JSON。

**预期实测（2026-12-29，作者自有测试号）**：默认参数下一次通过发出 3 条请求，全部 HTTP 200、`HashStatus: SignatureValid`，服务器逐条返回奖励：

| activityId32 | HTTP | HashStatus | 服务器返回奖励（mixId × amount） |
|---|---|---|---|
| `2140130854` | 200 | SignatureValid | `2254107389 × 10` |
| `170839374` | 200 | SignatureValid | `1276729503 × 1`、`2398121714 × 1` |
| `1967761220` | 200 | SignatureValid | `3608481516 × 100` |

不同时间/账号/服务端配置下数量与可领取性可能变化；以前同一组活动曾返回过 `2+2` 而不是 `1+1`。本工具不保证奖励固定、重复领取、当前或未来 build 仍可用，也不计算游戏内货币余额变化。完整实测记录见 [docs/evidence.md](docs/evidence.md)。

## 可选参数

| 参数 | 说明 |
|---|---|
| `--token-file PATH` | 必填。仅含当前 36 字符 session UUID 的私有文件（可带 `session ` 前缀）。 |
| `--confirm-send` | 缺省为 dry-run；只有带上才真正发送。 |
| `--out PATH` | 仅 confirm 后写脱敏 JSON 报告（status、HashStatus、activity、mixId/amount、ct、签名、摘要等）；不放 token/块/正文。 |
| `--exe PATH` | 显式指定自己的 `helldivers2.exe`。仅用于从本地静态取 legacy 块；不启动/修改游戏。 |
| `--keyblock-file PATH` | 显式 512 字节块文件，替代自动提取；与 `--exe` 互斥。 |
| `--ua TEXT` / `--key-id ID` | 高级覆盖。默认是历史验证过的 legacy UA 与 `t8w6`；若改动必须与 `--keyblock-file` 属于同一套匹配材料，否则只会得到 422/失败，本仓不保证非默认组合可用。 |
| `--timeout SEC` | 单请求超时，默认 20，最大 120。 |
| `--delay SEC` | 成功请求之间的停顿，默认 0.75，范围 0–30，仅用于降低突发；不是重试。 |

**自动取块的适用边界**：自动路径针对本机安装的 build 47662 布局（`.rdata` 中与历史 `t8w6` 配对的槽），只在本机内存里解码，不写块文件、不联网、不读进程。若游戏更新导致布局变化，自动提取会报 RVA 不映射；此时用研究仓的 keyring/verify 或你自己的抓包寻找当前匹配块并传 `--keyblock-file`，不要把旧布局的自动提取结果当成新 build 已验证。若服务端将来轮换签名材料或取消这些活动奖励，本工具会失败，本仓不提供绕过方法。

## 失败分类

| 观察 | 含义 | 处理 |
|---|---|---|
| 三条均 200 + `SignatureValid` 且有 rewards，退出 0 | 本次三连奖励请求已被接受并返回奖励回执 | 可保留脱敏报告；不要公开 token/原始抓包；结束测试号会话时清理私有 token。 |
| 401 | token 过期/属于已结束登录会话 | 不要重复重试旧 token；用研究仓重新抓当前会话 token 后再预演/确认。 |
| 422 + `HashStatus: SignatureInvalid` | 签名材料与请求不匹配（默认 legacy 组合失效、显式覆盖不一致、exe 不匹配/被修改、系统时钟异常等） | 退出并离线核对；不要把 422 当成功，也不要换旧 token 刷请求。 |
| 404 / 其他非 200 | 路由/活动配置/服务状态等业务拒绝；响应若仍有 `SignatureValid` 只说明签名过 | 记录错误字段并停止；不要连续重跑。 |
| 200 但 `rewards` 为空或缺少 `SignatureValid` | 不计为 rewarded；可能限流或协议变化 | 已按设计立即停止，不补发、不重试。 |
| TLS/DNS/连接错误 | 未获应用层回执；代理/网络/hosts 未还原等 | 检查网络与 hosts；本工具忽略环境代理、默认校验证书、不提供关闭 TLS 检查。 |
| 自动找不到 exe / RVA 不映射 | 本地块来源不可用 | 用 `--exe`、`--keyblock-file` 或更新后的研究仓流程。 |

## 许可与来源

本仓是 **GPL-3.0-only**（完整条款见 [LICENSE](LICENSE)）。它把作者 MIT 研究仓 [`hd2-signature-lab`](https://github.com/deepseekv41flash/hd2-signature-lab) 中适用的签名与静态取块思路改写进产品仓，并由版权持有人在本仓以 GPLv3 发布。`hd2-signature-lab` 本身保持原 MIT 许可和“不做一键发包/批量”的研究边界，不因本仓而改变。GPL 允许收费，也要求分发衍生软件时遵守源码提供等义务；它不是反商业限制，更不是防止恶意卖家忽略许可证的技术措施。

历史协议材料来自作者对第三方“蓝币妙妙工具 V2.2”的静态互操作研究与后续测试号实测；本仓不含该第三方程序、原始抓包、真实 token、生产 keyblock、账号 ID 或私有研究路径。敏感材料的处理与误提交处置见 [SECURITY.md](SECURITY.md)，验证与限制见 [docs/evidence.md](docs/evidence.md)。
