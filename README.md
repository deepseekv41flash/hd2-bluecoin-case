# hd2-bluecoin-case

《HELLDIVERS 2》**自带抓包与 ActivityV2 奖励客户端的最小 GPLv3 产品实现**，也是研究仓 [`deepseekv41flash/hd2-signature-lab`](https://github.com/deepseekv41flash/hd2-signature-lab) 的应用案例。

它是**独立产品**：不依赖研究仓源码、不依赖外部 `hd2-proxy-toolkit`、不需要单独准备证书或抓包软件。克隆本仓并安装后，一条产品命令即可完成“本地 TLS 抓包取得当前会话 token”，再由同一产品完成“ActivityV2 三活动签名请求并读取奖励回执”：

1. `capture`：自带临时本地 CA/服务器证书、空 CRL 服务、本地 TLS 中继与 UAC 特权助手；经 UAC 临时写入 hosts 映射与本机根证书信任，抓到自己游戏流量里的 `Authorization: session <UUID>` 后，**先还原并验证 hosts，再移除 CA 信任，然后停中继**，把 token 写入仓外私有文件。
2. `redeem`：读取 token，用历史验证过的 legacy UA、`Key_ID: t8w6` 和本机 exe 解出的 512 字节签名块，对三个已知会返回奖励的 ActivityV2 活动各发一条签名 POST；默认 dry-run，`--confirm-send` 才发，最多三条、首败即停。

> **高风险、仅测试账号。** 本工具会临时更改系统 hosts 与本机根证书信任（正常退出/超时会自动恢复），也会让服务器向当前账号发放奖励；可能违反游戏服务条款并导致封号、奖励回收或其他账号处置。作者只在**自有测试账号**上实测。不要在主账号、别人的账号或生产环境运行。本项目与 Arrowhead Game Studios、Sony Interactive Entertainment 或 Steam 无关，未获其认可。

## 它做什么、不做什么

**包含：**

- **独立抓包链**：
  - 内存生成一次性 RSA CA 与服务器证书（SAN 仅 `api.live.prod.thehelldiversgame.com`，CA 私钥不落盘）；证书带 CRL 分发点，并在 `127.0.0.1` 的 8080/18080/28080/38080/48080 中选一个空闲端口提供空 CRL，兼容 Windows Schannel 的吊销检查；
  - 在本机非回环路由地址的 443 端口起 TLS 1.2 中继；客户端侧用临时证书终结 TLS，上游侧用系统信任独立校验证书并连真实 API；只转发、不改包；
  - 仅从 `User-Agent` 含 `Stingray` 的请求头 `Authorization: session <UUID>` 提取 token，不落请求/响应正文，不打印原值；
  - 通过 UAC 提权助手完成两项临时系统修改：`LocalMachine\Root` 临时信任本产品 CA；hosts 追加带唯一标记 `# hd2-bluecoin-case` 的一行。退出时先移除并验证 hosts，再删 CA 信任；
  - 异常退出后可 `python -m hd2bluecoin cleanup` 恢复；下一次 `capture` 也会先自动清理遗留 state。
- **产品奖励链**：自动从本机 Steam 注册表/库配置定位 `helldivers2.exe`，在内存中静态解码 legacy 签名块；生成新 `uniqueId` / `objectId` / UUIDv4 `missionId` 与当前微秒 `ct`；一次顺序 pass，最多 3 条 POST，间隔 0.75 秒；遇到首个非 200 / 非 `SignatureValid` / 空 rewards 即停，不重试。
- **脱敏输出**：`capture` 只显示 token 的 SHA-256 前 8 位并把原值写入仓外私有文件；`redeem` 只解析/显示 `mixId` 与 `amount`，忽略 `platformAccountId`，结果报告不含 token、Authorization、keyblock 或响应正文。

**不包含 / 刻意不做：**

- 不包含游戏内存读写、进程注入、修改游戏文件、反作弊绕过或驱动；抓包是网络层 TLS 中继，token 不是从进程内存取的。
- 不发送 `/api/Operation/Mission/end` 假结算，不构造任意奖励字段；奖励由服务器按活动配置决定。
- 没有无限循环、重试、并发、批量参数、任意活动 ID 参数、GUI 或持久化 token。每次 `redeem` 最多 3 条；重复执行须由用户再次显式调用。
- `capture` 是 Windows 专用（UAC、Schannel、Windows 证书存储、hosts）；`redeem` 与离线测试也是 Windows 目标环境，其他系统未验证。

> **继续开发与维护**：当前交付是已验证的 `0.1.0` CLI 内核。模块地图、抓包清理不变量、实测边界、打包/GUI 路线与维护 runbook 见 [docs/HANDOFF.md](docs/HANDOFF.md)。

## 快速开始

要求：Windows 10/11 x64、Python 3.11+、`cryptography>=42`（安装本包时自动拉取）、自有测试账号。抓包可能占本机路由地址的 443 端口与一个本地 CRL 端口；确保它们空闲，且没有其他代理/加速器同时劫持 hosts。抓包由普通用户运行，会在需要系统修改时弹出一次 UAC 确认。

```powershell
git clone https://github.com/deepseekv41flash/hd2-bluecoin-case.git
Set-Location hd2-bluecoin-case
python -m pip install .
python -m unittest discover -s tests -v
```

也可以不安装、从仓根直接 `python -m hd2bluecoin ...`，只需本环境已有 `cryptography>=42`。

### 1. 内置抓包取得当前会话 token

推荐用 `--launch-game` 让产品在 armed 后请求 Steam 启动游戏；若游戏已在运行，**在 armed 后关闭并重新启动/登录测试号**，因为游戏已建立的 keep-alive 连接不会走新的 hosts 映射，会继续直连旧地址。

```powershell
$lab = Join-Path $env:LOCALAPPDATA 'HD2BlueCoinCase'
$token = Join-Path $lab 'session_token.txt'

python -m hd2bluecoin capture --out $token --launch-game --timeout 180
```

行为顺序：

1. 若上次有遗留 capture state，先调用 UAC 助手恢复 hosts 与 CA。检查当前 hosts 没有该 API 域名的活动映射，否则拒绝。
2. 在**改 hosts 之前**解析 API 真实 IPv4；选择本机到该地址的非回环 IPv4 路由地址，选择空闲 CRL 端口，生成临时 CA/leaf/CRL（CA 私钥仅内存）。
3. 启动 `127.0.0.1:<crl端口>` CRL HTTP 与 `<本机IP>:443` TLS 中继；不占公网。
4. 弹出一次 UAC，由提权助手安装临时 CA 到 `LocalMachine\Root` 并追加 hosts 行；任意一步失败会回滚并报告。
5. 显示 `armed` 后（带 `--launch-game` 时会请求 `steam://rungameid/553850`）启动/重启测试号并正常登录；游戏发起新的 API TLS 连接后，中继提取第一个 Stingray `Authorization: session <UUID>`。
6. 先执行提权 `disarm`：移除 `# hd2-bluecoin-case` hosts 行并验证没有活动映射，再删除临时 CA 信任；只有 hosts 验证干净后才停中继并删私有证书/状态。**如果 hosts 无法恢复，中继会故意保持运行，避免游戏 API 变成无监听的连接黑洞**；按提示重试 `cleanup`。
7. 成功后显示 token 长度与 sha8，并把 36 字符 UUID 写入 `--out`（默认 `%LOCALAPPDATA%\HD2BlueCoinCase\session_token.txt`）。`--out` 不允许位于仓库/安装包目录内。

> **抓包后游戏可能弹一次网络错误**：抓包成功时游戏仍持有经过中继的连接；中继停止会关闭这些连接，因此可能弹出类似 `ERROR ... Error: 56 ... communicate with our server. Try again` 的瞬时提示。另需注意：Error 56 是通用的接收/连接中断类错误，也可能来自上游或跨境链路偶发故障（实测中游戏随后自行恢复连接）。这只是可能的瞬时副作用，不能据此认定系统未清理。此时可先点 **Retry** 或稍等；同时确认 hosts、CA 与 443 端口已经恢复（`cleanup`/状态检查）。它不影响已保存的 token。产品会在 `capture` 成功输出中提示这一点。

可选参数：`--listen-ip <非回环IPv4>` 显式指定本机监听地址；`--crl-port <N>` 指定 CRL 端口；`--timeout <5..1800>` 等待时间；`--launch-game` 启动 Steam URI。若抓包被中断（如 Ctrl+C 或进程被杀），运行：

```powershell
python -m hd2bluecoin cleanup
```

确认输出 hosts 已清理、CA removed；它可重复执行，幂等。

**关于旧连接**：2026-12-29 实测时，游戏早先已经建立的已认证连接仍直连真实 IP，继续复用了几十秒但没走新代理；armed 后重启游戏立即建立新连接并成功抓到 token。因此把 `capture` 当作“先 arm，再启动/重启游戏”的动作，不要期待热切换已有连接。

### 2. 先预演，再发送奖励请求（可选、需明确确认）

```powershell
# 默认 DRY-RUN：不联网。只打印打码 token、默认 legacy UA/t8w6、keyblock 字节数与三个活动 ID。
python -m hd2bluecoin redeem --token-file $token

# 明确同意在自己的测试号上发送一次（最多三条 POST）
python -m hd2bluecoin redeem --token-file $token --confirm-send `
  --out (Join-Path $lab 'bluecoin-run.json')
```

`redeem` 行为：

1. 顺序遍历三个内置活动 ID `2140130854`、`170839374`、`1967761220`；每个生成新的随机 32 位 `uniqueId` / `objectId`、UUIDv4 `missionId`，body 为
   `{"uniqueId":...,"activityId32":<id>,"missionId":"...","objectId":...,"gmiStr":"","participants":[]}`；
2. 每条用当前本机 Unix 微秒 `ct` 重新计算 `X-Signature`（legacy UA、`Key_ID: t8w6`、本机 exe 解出的 512 字节块），不重放旧签名；
3. 逐条 POST 到 `https://api.live.prod.thehelldiversgame.com/api/Operation/Mission/ActivityV2`，默认 TLS 校验、直连（忽略环境代理）、不跟随重定向；
4. 只有 `status=200` **且** `HashStatus: SignatureValid` **且** 响应有奖励项才继续下一条；成功间默认等 0.75 秒；否则立即停止（不重试、不补发剩余活动）；
5. 只保留 `mixId`/`amount`；`--out` 可选脱敏 JSON 报告请放仓外。

成功退出码 0 且 `result: ok=True`；HTTP/业务/网络不满足退出 1 并给出停止原因；输入错误退出 2 且未联网。`--json` 只输出机器可读 JSON。

**实测（2026-12-29，作者自有测试号）**：

- 用内置 `capture` 独立抓到当前会话 token（仅打印并落盘私有文件，不在仓库/报告）；
- 随后用该 token 执行 `redeem --confirm-send`：**一次通过 3 条请求全部 HTTP 200、`HashStatus: SignatureValid`，全部返回奖励**：

| activityId32 | HTTP | HashStatus | 该次返回奖励（mixId × amount） |
|---|---|---|---|
| `2140130854` | 200 | SignatureValid | `2254107389 × 10` |
| `170839374` | 200 | SignatureValid | `1276729503 × 3`、`2398121714 × 3` |
| `1967761220` | 200 | SignatureValid | `3608481516 × 100` |

同一天更早一次独立调用中，中间活动返回过各 `1`（更早历史还见过各 `2`）。**奖励数量/是否继续可领由服务端决定**；本工具不保证固定收益、重复领取上限、当前或未来 build 仍可用，也没有独立核对游戏内余额/持久化。完整记录见 [docs/evidence.md](docs/evidence.md)。

## 命令与参数

| 命令/参数 | 说明 |
|---|---|
| `capture [--out PATH] [--timeout S] [--launch-game] [--listen-ip IP] [--crl-port N]` | 内置独立抓包；默认写 `%LOCALAPPDATA%\HD2BlueCoinCase\session_token.txt`；默认等 180s；成功退出 0，失败/超时退出 1，`--out` 在仓内退出 2。 |
| `cleanup` | 恢复中断抓包留下的 hosts 与 CA；幂等；恢复失败退出 1 并保留 state。 |
| `redeem --token-file PATH` | 读取 token 并预演（默认不联网）。 |
| `redeem ... --confirm-send` | 真正发送一次通过，最多三条。 |
| `redeem ... --out PATH` | 仅在 confirm 后写脱敏 JSON 报告。 |
| `--exe PATH` / `--keyblock-file PATH` | 覆盖本地 legacy 块来源；自动 Steam 定位失败时使用。 |
| `--ua TEXT` / `--key-id ID` | 高级覆盖；默认是历史验证过的 legacy UA 与 `t8w6`；非默认组合需匹配同一套 keyblock，本仓不保证可用。 |
| `--timeout SEC` / `--delay SEC`（redeem） | redeem 单 HTTP 超时默认 20s（≤120）；成功请求间隔默认 0.75s（0–30）。 |

**自动取块边界**：默认针对本机安装的 build 47662 布局（`.rdata` 中与历史 `t8w6` 配对的槽），只在本机内存解码，不写块文件、不读进程。游戏更新导致 RVA 布局变化时会报不映射；不要假定旧布局在新 build 上有效，也不要把别人的块放进本仓。

## 失败分类

| 观察 | 含义 | 处理 |
|---|---|---|
| `capture` 成功并恢复干净 | 抓到 36 字符 Stingray session UUID；hosts/CA/中继已清理 | 可继续预演/确认 `redeem`；token 是会话凭据，只留仓外。 |
| `capture` 结束后游戏弹 `Error 56` / `communicate with our server` | 可能是中继停止关闭了游戏仍持有的抓包连接，也可能是上游/跨境链路偶发故障；Error 56 本身不是 hosts/CA 残留的判据 | 先确认 hosts/CA/端口已恢复（正常会自动清理）；点 **Retry** 或稍等，持续则重启游戏。抓到的 token 不受影响。 |
| `capture` 超过 timeout 未见 token | 游戏没走中继（旧 keep-alive 连接仍在直连、未登录、未产生新连接等） | 按设计已自动恢复 hosts/CA/中继。重新 `capture` 后在 armed 状态重启/登录游戏；若自动恢复失败看下条。 |
| `capture` 提示 hosts cleanup failed / relay left running | 提权恢复未验证；保留中继避免黑洞 | 不要强杀进程；重跑 `python -m hd2bluecoin cleanup`，必要时管理员手动删除 hosts 中含 `# hd2-bluecoin-case` 的行并停进程。 |
| UAC 取消/提权失败 | 未完成 arm；正常无 hosts/cert 变更（或已回滚） | 重跑并允许 UAC；检查 `cleanup`。 |
| `capture` 报端口占用/exe 未启动 | 443/CRL 端口被占或游戏未连新连接 | 释放 443 与其他代理，确认中继已 armed 后重启/登录游戏；重新 capture。 |
| 三条均 200 + `SignatureValid` 且有 rewards，退出 0 | 本次三连奖励请求已被接受并返回奖励回执 | 可保留脱敏报告；勿公开 token/原始抓包；清理私有 token。 |
| 401 | token 过期/属于已结束登录会话 | 不要用旧 token 重试；重新 `capture`。 |
| 422 + `SignatureInvalid` | 签名材料不匹配（默认 legacy 组合失效、覆盖不一致、exe/时钟异常等） | 停止并离线核对；不要刷请求。 |
| 404 / 其他非 200，或 200 但空 rewards/缺 `SignatureValid` | 业务拒绝/限流/协议变化；不计为 rewarded | 已自动停止，不补发、不重试。 |
| TLS/DNS/连接错误 | 未获应用层回执；网络/代理/hosts 未还原等 | 检查网络与状态；本工具忽略环境代理、默认校验证书、不提供关闭 TLS 检查。 |

## 安全、秘密与许可

- **系统修改是临时但真实的**：抓包会写入 `LocalMachine\Root` 与本机 hosts；正常成功/超时会自动恢复并验证。不要在 armed 期间强制断电/杀进程；异常后立即 `cleanup`，确认卡巴/安全软件未拦截 hosts 写入或证书删除。不要把 CA 私钥/leaf 私钥、抓包状态或 token 文件提交到仓库。
- **仅测试号**：三活动奖励请求可能被风控/封禁/回收；作者不承担账号或数据后果。
- **不提交真实材料**：真实 token、生产 keyblock、原始抓包/账号 ID、私有日志都不在本仓。提交前可运行 [`tools/check_hygiene.py`](tools/check_hygiene.py)，它支持 `--secrets` 读取仓外 denylist，但只是启发式护栏。误提交处置见 [SECURITY.md](SECURITY.md)。

本仓是 **GPL-3.0-only**（见 [LICENSE](LICENSE)）。它把作者 MIT 研究仓 [`hd2-signature-lab`](https://github.com/deepseekv41flash/hd2-signature-lab) 中的签名/取块思路改写为独立产品实现，并在本仓以 GPLv3 发布；上游研究仓保持 MIT 和其研究边界不变。GPL 允许收费，也要求分发衍生软件时履行源码提供等义务，不是反商业限制或技术防护。历史研究依据、离线测试与两次实机结果见 [docs/evidence.md](docs/evidence.md)。
