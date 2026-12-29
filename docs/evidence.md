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

- **33 项标准库 unittest 全部通过**，不联网、不读游戏进程：
  - 签名模块对合成向量复现研究仓的既有期望值，验证字节序、取模、异或与非法输入；
  - 合成 PE32+ 夹具验证 legacy RVA→文件偏移映射、XOR 解码、`--keyblock-file` 长度校验及本机 Steam/VDF 路径解析工具；
  - 固定合成输入验证 ActivityV2 body 的字段与顺序；
  - fake opener 验证请求 URL/方法/头/随机字段/新 `ct`/签名正确，gzip 响应解析，只保留 `mixId`/`amount`（不保留 `platformAccountId`），最多三条、成功间等待、遇到 401/422/404/空 rewards/缺 HashStatus/网络错即停且不重试；
  - CLI 默认 dry-run 不调用网络函数、确认路径只调用一次 `redeem`、脱敏报告与控制台输出不含 token/块内容、错误码与输入校验。
- **本机真实材料离线核对（不写入仓库）**：
  - 产品代码自动定位本机 Steam 库中的 `helldivers2.exe`，并静态解码出 512 字节 legacy 块；与该机研究仓先前解出的第 8 槽逐字节一致。
  - 取历史测试号一条曾获 HTTP 200 的 ActivityV2 请求的原始 body、`ct`、捕获 UA 与该块，用本仓 `signing.compute_signature` 离线重算，结果与当时服务器接受的 `X-Signature` 逐字节相同。这一步同时验证了发布副本的签名算法、块提取、key_id/UA 使用方式与历史实测一致。
- 公开仓库不提交原始抓包、真实 token、签名块、真实签名或账号 ID。测试中的 UUID 在运行时生成，签名块为公式生成的合成字节。

## 3. 本产品仓 live 验证（2026-12-29，作者自有测试账号）

用户明确确认测试号游戏进程已在运行并授权实机。操作边界如下：

- 测试环境：Windows；运行中的 `helldivers2.exe` 属于作者自有测试账号；未使用主号。
- 取得当前会话 token：用作者私有只读凭据工具从该测试号进程取得，仅写入仓外临时私有文件；没有向仓库或公开日志写入原值。**这一步不是公开版抓包链，产品 live 验收针对的是“公开重写版签名 + ActivityV2 客户端”**；token 的公开获取路径仍是研究仓的捕获文档。
- 执行命令等价于（路径省略）：

```text
python -m hd2bluecoin redeem --token-file <仓外私有token文件> --confirm-send --out <仓外脱敏报告.json> --json
```

- 产品自动定位本机 Steam 安装的原始 exe，并在内存中静态解码 legacy 块；默认使用 legacy UA、`Key_ID: t8w6`、默认 `timeout=20s` / `delay=0.75s`，没有传自定义 `--exe` / `--keyblock-file` / `--ua` / `--key-id`。
- 实际行为：一次顺序 pass，共 **3 条 POST**，没有重试或第四请求。退出码 **0**，`ok: true`，`requests_sent: 3`，`stopped_reason: null`。逐条结果：

| activityId32 | HTTP | HashStatus | 服务器返回奖励（`mixId × amount`） | 结果 |
|---|---|---|---|---|
| `2140130854` | 200 | SignatureValid | `2254107389 × 10` | accepted, rewarded |
| `170839374` | 200 | SignatureValid | `1276729503 × 1`, `2398121714 × 1` | accepted, rewarded |
| `1967761220` | 200 | SignatureValid | `3608481516 × 100` | accepted, rewarded |

- 报告保存在仓外临时目录；未提交到本仓。公开记录只保留上表的非凭据结果字段，不包含 token、`platformAccountId`、完整签名或原始响应正文。历史同组活动曾返回 `2+2`，故奖励数量由服务器决定，不保证固定。
- 本次 live 验收判定为“三条请求均被服务器接受并返回奖励回执”；没有额外查询账号余额、背包或重启后持久化，也没有再次执行来测试重复领取上限。任何超出“本次三连返回 200 SignatureValid 与 rewards”的收益承诺都不在本记录范围内。

## 4. 已知边界

- **仅 ActivityV2 最小路径**：没有 `/Mission/end` 隔空结算、没有任意活动表遍历、没有并发/循环重试、没有 GUI、没有自动抓 token。
- **不是官方协议**：仅对作者当前自用测试环境有效。游戏更新、服务端轮换签名材料、下线/限流活动或调整奖励后，本工具可能返回 401/422/404/空 rewards/其他错误；不保证未来可用或可持续刷取。
- **账号风险**：利用活动奖励配置发请求属于非正常用法，存在封号、回滚、奖励回收或其他处置风险；只在测试号使用。
- **GPLv3 的范围**：本仓未来分发的衍生软件须遵守 GPLv3；它不禁止收费，也不能强制独立重写、纯私人使用或无视许可证的卖家。研究仓仍是 MIT，且没有因为本仓而修改其研究边界。
