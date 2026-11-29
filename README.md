# 河湾公益讲堂回听服务

河湾街道社区学习中心用这套服务办理讲稿定稿、公益讲座现场留声、甲乙两席回听和讲后核账。编务先固定章界，留声员每次写入一个章窗口，回听值班员保管已交接的音频，结课值班员按原件号复查实际录制和各席结局。

## 本机运行

需要 Python 3.11，使用标准库。完整回归入口由运行环境提供。

```sh
python3 -B check_project.py
python3 -B -m examples.demo
```

演示在临时目录内建立两个 SQLite 库，用环回 HTTP 办理样例。也可用 `python3 -B -m examples.demo --state-dir ./demo-state` 保留样例库，再次使用同一路径会按原号复领。以下两个命令可分别启动长期使用的环回服务。重新启动时可使用原数据库和端口，初始化会保留既有办理结果。

```sh
python3 -B -m record.service --db source.sqlite3 --port 8121 --peer-port 8122
python3 -B -m listen.service --db listener.sqlite3 --port 8122 --peer-port 8121
```

两端面向同一台可信工作站，编务、留声和回听由本机操作人员调用。请求和响应使用 JSON，GET 参数在查询字符串中，POST 参数在 JSON 对象中。业务响应为 HTTP 200 和含 `status` 的对象。表中 A、B 分别代表甲、乙。

## 留声端

| 方法与路径 | 参数 | 结果 |
| --- | --- | --- |
| POST `/draft` | `lecture`, `request_id`, `chapters` | 登记有序稿，返回 `draft_id`。每章是 `{"name":"开场","beats":2}` 形式的对象。 |
| GET `/draft` | `draft_id` | 读回登记时的有序输入。 |
| POST `/proof` | `draft_id` | 校样，返回章名、开始拍和结束拍。 |
| GET `/proof` | `draft_id` | 查询该稿已保存的校样。 |
| POST `/publish` | `draft_id` | 签发通过校样的该稿，返回固定 `edition_id`。 |
| POST `/prepare` | `lecture`, `request_id`, `chapters` | 依次登记、校样和签发，便于一次提交。校样错误时可用返回的稿号查回登记。 |
| GET `/edition` | `edition_id` | 查指定定稿。 |
| GET `/current-edition` | `lecture` | 查讲次当前定稿。 |
| POST `/record` | `edition_id`, `chapter`, `request_id`, `samples` | 录制指定章窗口，成功后返回 `origin`，其中含本次 `piece_id`。 |
| GET `/record-request` | `request_id` | 查录制原结果，未办成时为 `pending`。 |
| GET `/slot` | 无 | 查看实存原片、样值与 `releasable`。空槽返回 `empty`。 |
| GET `/origin`、`/sample` | `piece_id` | 查不可变出处，或读本次原片的实存样值。原片已换走时 `/sample` 返回 `source_gone`。 |
| GET `/recordings` | `lecture` | 按成功录制次序查出处清单。 |
| POST `/confirm` | `piece_id`，可选 `request_id` | 向回听端查实放行事实。带交接原号时查指定结局。返回 `released`、`pending` 或 `stale`。 |
| POST `/seal` | `lecture`, `request_id` | 核账封存，返回 `archive` 或具体待结清的原凭据。 |
| GET `/seal-request`、`/archive` | 分别为 `request_id`、`archive_id` | 查询原封存结果或固定原件。 |
| POST `/quote-publish` | `quote_id` | 签发引句单，返回固定 `issued` 签件；未签出时返回 `pending` 或已核实的 `vetoed`，均不带签件样值。 |
| GET `/quote` | `quote_id` | 已签时返回同一 `issued` 正文，已核实撤准时返回 `vetoed`，未查实返回 `pending`。 |

## 回听端

| 方法与路径 | 参数 | 结果 |
| --- | --- | --- |
| POST `/claim` | `piece_id`, `seat`, `request_id` | 领听，返回绑定原片和席位的 `token`。同席同片复用原凭据。 |
| GET `/claim-request` | `request_id` | 查询领听原结果。 |
| GET `/claim-status` | `token` | 查询本席现有资格。 |
| POST `/withdraw` | `token`, `seat`, `request_id` | 办理本席退听，返回原片、席位及退听原号。 |
| GET `/withdraw-request` | `request_id` | 查询退听原结果。 |
| POST `/receive` | `piece_id`, `request_id` | 从留声端取实存原片，持久保存副本及接收回执。 |
| GET `/receive-request` | `request_id` | 查该原号已持久提交的回执，待查返回 `pending`。 |
| POST `/play` | `token` | 成功时返回 `samples`、确切的 `sample_json` 及 `origin`，并持久记录成功取用。 |
| POST `/quote-preview` | `quote_id`, `token`, `start`, `end` | 凭有效领听凭据试听已交接原片的绝对拍窗 `[start,end)`，返回 `previewed` 及本单 `preview_id`。同号同参复领，改参返回 `request_conflict`。 |
| POST `/quote-approve` | `quote_id`, `token`, `preview_id` | 原席以本单试听号确认，返回 `approved`。 |
| POST `/quote-veto` | `quote_id`, `token` | 原席对已批准引句撤准；无在途签发时返回 `vetoed`，已签发返回 `already_issued`。 |

服务间还使用回听端 `POST /release-facts` 查询给定 `piece_id` 的保管或资格收口事实，入参可带交接 `request_id`。`POST /close-snapshot` 以 `piece_ids` 取得讲后各片的一致席位视图，供留声端封存。值班流程通过 `/confirm`、`/record` 和 `/seal` 办理这些交接。引句签发另使用回听端 `POST /quote-facts` 查实单局、`POST /quote-issue` 裁决签发，由留声端 `/quote-publish` 和 `/quote` 办理；引句接口的完整约定见 QUOTES.md。

## 正常业务规则

- 拍界从 0 累加，左闭右开。样例开场 2 拍、示范 3 拍，分别是 `[0,2)`、`[2,5)`。章名非空且唯一，拍数须为正整数。旧定稿原号固定，重发已发布稿的签发请求仍返回原稿。
- 收音端按章传整数数组，窗口长度严格等于结束拍减开始拍。布尔值、空值、空样值和非整数拒绝。`[11,-7]` 的原字节是 UTF-8 `[11,-7]`，`[20,0,-4]` 保留零和原顺序。实录序位按成功写入计算，与讲稿章序分别保存。
- 每个带原号的操作按操作名独立记号。同号同参复领已提交的原结果，正在办理的原号可重试。与已登记原号绑定的入参不同会返回 `request_conflict`。录制流水在换片后仍可按原号读到出处。
- 留声端只保留一个槽的原始字节。有未退听凭据时，槽要等查实回听端已独立保管同一原片才可替换。没有有效凭据时，回听端可在同一事务中收口该片的首次领听并给出放行依据。槽仍占用时返回 `slot_busy`。查不清交接时，当前片保留。迟到的旧片确认不能放行当前占用。`released` 表示当前片允许替换，音频直到下一笔成功录制才被覆盖。
- 退听只作用于原凭据所属席位。有效但还没有独立副本的凭据显示 `awaiting_delivery`，已退听显示 `withdrawn`。成功接收后，回听服务重开也可以独立返回原片和出处。取用可以重复，核账保留取用事实以及后来实际发生的退听。
- 首笔有效封存请求表示该讲次进入讲后核账，固定本讲实录清单。待结清的席可继续取用或退出，并用原封存号续办。成功取用或正式退听才结清已发凭据。首次签成后按原件号返回固定快照，显示未领取席和实际发生的各席结局。未录制的讲次没有可封存的实录。
