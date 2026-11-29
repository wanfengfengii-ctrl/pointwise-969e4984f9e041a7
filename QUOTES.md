# 公益讲堂原声引句接口

编务按引句单号发出一段经过原席确认的原声。每单对应一席和一份已交接原片。拍窗用定稿时间轴上的整数拍界，满足 `origin.start <= start < end <= origin.end`，包含 `start`，排除 `end`。`origin` 沿用留声端 `/origin` 返回的原片出处，其中的起止拍仍是整片的拍界。

两端继续使用各自的库和本机 JSON HTTP。POST 参数放在 JSON 对象中，GET 参数放在查询字符串中。业务结果沿用 HTTP 200 加 `status` 的格式。`quote_id`、`token` 和 `preview_id` 是非空字符串。

| 调用方 | 方法和路径 | 参数 | 成功结果 |
| --- | --- | --- | --- |
| 回听端 | POST `/quote-preview` | `quote_id`, `token`, `start`, `end` | `previewed`，含 `quote_id`、`preview_id`、`origin`、`start`、`end`、`samples` |
| 回听端 | POST `/quote-approve` | `quote_id`, `token`, `preview_id` | `approved`，含 `quote_id` |
| 回听端 | POST `/quote-veto` | `quote_id`, `token` | `vetoed`，含 `quote_id` |
| 留声端 | POST `/quote-publish` | `quote_id` | `issued`，含 `quote_id`、`preview_id`、`origin`、`start`、`end`、`samples` |
| 留声端 | GET `/quote` | `quote_id` | 已签时返回同一 `issued` 正文。已核实撤准时返回 `vetoed` 和 `quote_id` |

首次试听使用有效领听凭据和回听端已交接的原片，留声端停机时也能办。`samples` 为原片在该窗内的原始整数样值，按实际拍序返回。原席以该单的试听号批准，试听号须能区分不同引句单。试听同号同参返回原试听结果，同号改凭据或拍窗返回 `request_conflict`。普通回听、其他录次或其他拍窗的试听均不能代本单获准。

撤准由本单原席对已批准的引句办理。无在途签发时，留声端停机也须能给出撤准终局。撤准成功后该单不可签出，签发裁决成功后该单不可撤准。交接失答且结局未知时返回 `pending`。恢复后可按原号续办，已成撤准可凭原凭据复领，已成签件可重投或查询复领。留声端首次签件须对应原片的固定出处和原席确认的试听，已可领取的签件在回听端停机或留声端重开后仍须原样可查。留声端的引句请求在未签出时返回的待核或拒绝结果不带签件样值。旧回听、退听、换槽、结课和查询按原接口办理。

## 请求示例

运行 `python3 -B -m examples.quote_inputs` 可查看 V1 录制、领听、交接后两次普通回听的真实结果。输入 F 的原片窗是 `[0,2)`，样值是 `[11,-7]`。G 的原片窗是 `[2,5)`，样值是 `[11,0,-4]`。G 已占实体槽，F 的原片出处仍可读，回听端仍持有两份原片。

用 F 的 `token` 提交 `POST /quote-preview`，请求体为 `{"quote_id":"opening-quote","token":"claim:quote-demo-claim-F","start":0,"end":1}`。回执的样值是 `[11]`。用 G 的凭据和 `[2,3)` 办另一张试听，也得到 `[11]`。将后一张的试听号填进 `opening-quote` 的批准请求，或改用 F 的 `[1,2)` 的另一张试听号，均不能签出 `opening-quote`。填回正确试听号，由原席批准后重试，签件只收 F 的 `[0,1)`、`[11]` 和该次试听号。

若原席趁留声端停机且本单无在途签发时先办妥撤准，恢复后重试签发应查回撤准。另用一张单先办成签发，再尝试撤准，应能独立领回签件且撤准未成。交接响应丢失时，以恢复后的原号结果核对哪一项办成。

## 运行核验

原服务的启动和运行清单见 README。交付引句功能后，运行清单的 `verify` 继续执行原回归，并通过两端 HTTP 检查引句结果。`demo` 展示实际请求及其结果。业务断言失败时，核验以非零状态退出。
