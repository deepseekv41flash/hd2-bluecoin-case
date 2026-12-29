# 证据、实测与边界

本仓是 [`hd2-signature-lab`](https://github.com/deepseekv41flash/hd2-signature-lab) 的应用案例。下面区分历史第三方工具研究、历史协议实测、本产品仓离线验证和本产品仓 live 验证；它们不是同一批实验。

## 1. 历史背景（作者私密研究，2026-12）

- 2026-12-05 对第三方“蓝币妙妙工具 V2.2”做静态互操作研究，还原了 ActivityV2 请求形状、legacy UA、`Key_ID: t8w6`、`k8` 派生及 512 字节块的作用。研究没有执行第三方程序，也没有把其二进制或块内容提交到本仓。
- 2026-12-13 在作者**自有测试账号**上，用历史上匹配的 UA/块/`t8w6` 签名向 `/api/Operation/Mission/ActivityV2` 发送了三条活动请求。三条均 HTTP 200、`HashStatus: SignatureValid`，服务器回了奖励；当时使用形如
  `{"uniqueId":...,"activityId32":...,"missionId":"<uuid>","objectId":...,"gmiStr":"","participants":[]}`
  的 body，未实现或发送 `/api/Operation/Mission/end` 假结算。
- 早期第三方实现硬编码旧 build 的 UA；后续研究纠正了“旧 UA 一定导致失败”的误判：服务端按请求自身 UA/ct 重算，保持自洽的旧 UA 也可被接受。本产品默认的 legacy UA、`t8w6` 和本机 exe 中的 legacy 块就是这条历史路径的公开发布版本。

详细协议规范仍以研究仓的 [signature-spec.md](https://github.com/deepseekv41flash/hd2-signature-lab/blob/main/docs/signature-spec.md) 为准；本仓只聚焦 ActivityV2 应用。

## 2. 本产品仓的离线验证（发布前）

- **57 项 unittest 全部通过**（标准库测试框架；抓包证书/中继测试用到产品运行依赖 `cryptography>=42`），不访问真实网络、不改真实 hosts/证书存储：
  - 签名模块对合成向量复现研究仓的既有期望值，验证字节序、取模、异或与非法输入；
  - 合成 PE32+ 夹具验证 legacy RVA→文件偏移映射、XOR 解码、`--keyblock-file` 长度校验及本机 Steam/VDF 路径解析工具；
  - 固定合成输入验证 ActivityV2 body 的字段与顺序；
  - fake opener 验证请求 URL/方法/头/随机字段/新 `ct`/签名正确，gzip 响应解析，只保留 `mixId`/`amount`（不保留 `platformAccountId`），最多三条、成功间等待、遇到 401/422/404/空 rewards/缺 HashStatus/网络错即停且不重试；
  - CLI 默认 dry-run 不调用网络函数、确认路径只调用一次 `redeem`、脱敏报告与控制台输出不含 token/块内容、错误码与输入校验。
  - 内置抓包：临时 CA/leaf/CRL 生成（SAN、EKU、CA/leaf 约束、CDP URL、CA 私钥不落盘）、loopback CRL 端口探测、hosts 原文保留/CRL 行增删/已有映射拒绝、提权助手状态校验/回滚/清理顺序、调用 `certutil` 前的路径限制；
  - **本机回环 TLS 端到端 relays 夹具**：临时 CA 签发证书，测试客户端与测试上游均校验证书；经本产品真实 `CaptureProxyServer` 转发 HTTP 请求，验证上游收到的字节与客户端发送的请求逐字节一致、响应原样返回、只从 Stingray 请求提取 session UUID、日志不回显 token；
  - `capture`/`cleanup` CLI 的私有文件写入、不打印 token、仓内输出拒绝、失败退出码。
- **本机真实材料离线核对（不写入仓库）**：
  - 产品代码自动定位本机 Steam 库中的 `helldivers2.exe`，并静态解码出 512 字节 legacy 块；与该机研究仓先前解出的第 8 槽逐字节一致。
  - 取历史测试号一条曾获 HTTP 200 的 ActivityV2 请求的原始 body、`ct`、捕获 UA 与该块，用本仓 `signing.compute_signature` 离线重算，结果与当时服务器接受的 `X-Signature` 逐字节相同。这一步同时验证了发布副本的签名算法、块提取、key_id/UA 使用方式与历史实测一致。
- 公开仓库不提交原始抓包、真实 token、签名块、真实签名或账号 ID。测试中的 UUID 在运行时生成，签名块为公式生成的合成字节。

## 3. 本产品仓 live 验证（2026-12-29，作者自有测试账号）

用户明确确认测试号游戏进程已在运行并授权实机。操作边界如下：

- 测试环境：Windows；运行中的 `helldivers2.exe` 属于作者自有测试账号；未使用主号。
- 每次运行最多三条 POST；测试号响应里的 `platformAccountId` 不进入公开记录或仓库。

### 3.1 仅 ActivityV2 客户端的首次 live（使用临时只读取得的 token）

最初验证 `redeem` 时，测试号进程已运行，token 由作者私有只读工具取得、只写仓外临时文件，用后删除。执行 `python -m hd2bluecoin redeem --token-file <私有文件> --confirm-send --out <私有报告> --json`，默认 legacy UA、`t8w6`、自动解出的本机块，实际一次 pass 共 **3 条 POST，退出码 0**：

| activityId32 | HTTP | HashStatus | 服务器返回奖励（`mixId × amount`） |
|---|---|---|---|
| `2140130854` | 200 | SignatureValid | `2254107389 × 10` |
| `170839374` | 200 | SignatureValid | `1276729503 × 1`, `2398121714 × 1` |
| `1967761220` | 200 | SignatureValid | `3608481516 × 100` |

这证明了重写后的签名/奖励客户端可用，但此时还在用私有内存通道取 token，不能算完整独立产品链。

### 3.2 内置 `capture` 独立抓包并串通 `redeem`（完整产品链）

加入自带 CA/CRL/TLS 中继/UAC 助手后，在同一个测试号上验证产品独立工作：

1. **先验证“已有连接不热切换”与超时清理**：在游戏已经运行且保有旧 keep-alive 连接时执行 `capture --timeout 120`。它成功 armed（hosts 映射、CA 信任），观察到两个新 TLS relay 建立，但已认证的轮询仍走旧直连，未出现可提取的 Stingray Authorization；超时后产品自动调用提权 disarm，输出 `hosts_clean=True cert_removed=True`，停掉 443/8080 监听（由独立进程检查确认）。这次超时失败属于预期运行边界，不写 token 文件。
2. **再验证冷启动/重启游戏能够被抓到**：重新执行 `capture --timeout 180`，成功 armed 后，作者主动结束旧测试号游戏进程并通过 Steam URI 重新启动（该启动动作由外部命令触发；`--launch-game` 参数走同一 Steam URI，但其代码分支未单独作为 live 步骤记录）。新游戏进程建立指向本产品中继的 TLS 连接，产品完成与真实 API 的校验证书上游连接并捕获到一个 Stingray 请求的 `Authorization: session <UUID>`；原始值只写入仓外临时 token 文件，终端仅显示长度 36 与 sha8 前缀。
3. **自动清理核验**：本次成功抓包后，独立检查确认：`hosts` 中不再有 `# hd2-bluecoin-case` 或该 API 映射；`LocalMachine\Root` 中查不到临时 CA 名称；本产品中继的 443/8080 端口无监听；capture state/证书目录已删除。产品日志 `hosts_clean=True cert_removed=True`、`cleanup complete`。
4. **用刚抓到的 token 直接跑 redeem**：执行 `python -m hd2bluecoin redeem --token-file <capture 输出文件> --confirm-send --out <私有脱敏报告> --json`，一次 pass 发 **3 条 POST、退出码 0、`ok=true`**。逐条结果：

| activityId32 | HTTP | HashStatus | 服务器返回奖励（`mixId × amount`） |
|---|---|---|---|
| `2140130854` | 200 | SignatureValid | `2254107389 × 10` |
| `170839374` | 200 | SignatureValid | `1276729503 × 3`, `2398121714 × 3` |
| `1967761220` | 200 | SignatureValid | `3608481516 × 100` |

这一步的 token 来自**产品内置抓包**，没有再调用私有进程内存读取工具；从抓包到奖励请求均在同一独立产品仓内完成。实测结束后删除了仓外原始 token 文件；脱敏运行报告留在仓外，不提交。

- 公开记录只保留非凭据结果字段，不包含 token、`platformAccountId`、完整签名或原始响应正文。奖励数量由服务器决定：同一天不同时间的两次 `redeem` 分别返回过中间活动 `1+1` 与 `3+3`，更早历史还见过 `2+2`，故不保证固定。
- live 验收判定为“三条请求均被服务器接受并返回奖励回执”；没有额外查询账号余额、背包或重启后持久化，也没有测试重复领取上限。任何超出“本次三连返回 200 SignatureValid 与 rewards”的收益承诺都不在本记录范围内。
- 实机观察到一项瞬时现象：抓包成功并停止中继后，仍在运行的测试号客户端一度显示 `Error: 56 / communicate with our server`。独立检查确认当时 hosts 无映射、CA 已移除、443/8080 无监听，API 可直连；随后用户观察连接自行恢复，可能属于上游/跨境网络偶发故障，不能单凭该提示断定是产品清理或中继断开连接造成。`Error 56` 是通用传输错误，不是 hosts/CA 残留判据。产品与文档只将其记为可能的瞬时体验问题：出现时先确认清理状态，再 Retry/等待或重启；不影响 token 和服务器对奖励请求的接受结果。后续可考虑连接排空/优雅关闭以进一步降低影响，但当前最小实现未实现。

## 4. 已知边界

- **仅 ActivityV2 最小路径**：没有 `/Mission/end` 隔空结算、没有任意活动表遍历、没有并发/循环重试、没有 GUI。
- **抓包的系统影响与边界**：内置 `capture` 仅 Windows，需要一次 UAC；临时修改 `LocalMachine\Root` 与本机 hosts，使用本机非回环 IPv4:443 与 loopback CRL 端口。正常成功、失败和超时会先还 hosts 再停服务；进程被强制终止/断电时可能遗留 hosts 映射或 CA，需要 `python -m hd2bluecoin cleanup`（状态丢失时手动移除 `# hd2-bluecoin-case` 行并删除 `HD2 BlueCoin Case Local Capture CA`）。它不读取游戏进程内存，但会看到经本机中继的该 API 流量请求头；只提取 Stingray session UUID，不落正文、不代理其他域名。旧 keep-alive 连接可能绕过新 hosts，需在 armed 后重启/登录游戏。
- **不是官方协议**：仅对作者当前自用测试环境有效。游戏更新、服务端轮换签名材料、下线/限流活动或调整奖励后，本工具可能返回 401/422/404/空 rewards/其他错误；不保证未来可用或可持续刷取。
- **账号风险**：利用活动奖励配置发请求属于非正常用法，存在封号、回滚、奖励回收或其他处置风险；只在测试号使用。
- **GPLv3 的范围**：本仓未来分发的衍生软件须遵守 GPLv3；它不禁止收费，也不能强制独立重写、纯私人使用或无视许可证的卖家。研究仓仍是 MIT，且没有因为本仓而修改其研究边界。
