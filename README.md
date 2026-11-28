# 榕湾展馆讲解台

领讲组用本机服务准备《河岸的一天》的纸稿替代件。编稿员从展项讲词表整理主讲、附讲及短例，试走后封存准确稿号。领讲员按实际调用领词、走讲和返回。场务换稿并把固定的实讲册交给下一班。

## 运行

使用 Python 3.11 标准库。从项目根目录运行。

```sh
python3 -B -m handover.http_api serve --db guide.sqlite3 --port 8000
python3 -B check_project.py
python3 -B -m tests.test_http --demo run.json
```

`check_project.py` 由运行平台提供。直接发现完整 unittest 套件可用 `python3 -B -m unittest discover -s tests -t . -v`。演示在临时目录中启动本机 HTTP 服务，运行 `examples/day.json` 的两版讲稿，在同一个数据库上重启并读回固定册。指定 SQLite 文件所在的目录须已存在。重复启动保留已有业务记录。

## 一次走讲

1. 编稿员用 `edit` 保存 M、X、Y 三块讲词以及具名调用位，收到修订号。
2. `preview` 展开两次经过 X 的路线，并显示每次从 Y 和 X 返回的位置。
3. 编稿员分别冻结两版讲词。随后编辑草稿仍可按冻结号核对原话。
4. 领讲员从 A 开场，经 M 的 a 位进入 X，再进入 Y，领取并确认短例实讲。
5. Y 返回后，领讲员在 X 预领 Q，场务用 `state` 核对待讲原话和刚记下的短例。
6. X 仍活动时，场务启用 B。B 在 M 的 a 位之后承接 Q，X 可办理 B 中余下的内容并兑现原单。若新版删去 a，原稿继续有效。
7. X 讲完原 Q 才可返回。M 跳过对应承接位并讲新版 N。随后从 b 位进入另一个 X，按 B 领取本次自己的 Q。
8. 路线走完后固定闭场册。接班人按册号核对实际出声的顺序、调用和稿源。

## HTTP 合同

服务仅监听 `127.0.0.1`。对下列路径 POST UTF-8 JSON 对象。请求体上限为 1 MiB。成功返回 HTTP 200 和 `{"ok":true,"result":{...}}`。失败返回 `{"ok":false,"error":{"code":...,"message":...}}`。标识是非空字符串，返回的受理号是整数。

| 路径 | 请求字段 | 结果 |
| --- | --- | --- |
| `/edit` | `script`, `entry`, `sections` | `script`, `revision` |
| `/preview` | `revision` 或 `edition`，二选一 | `entry`, `revision`, `actions`，按冻结号查询时另有 `edition` |
| `/freeze` | `revision` | `edition`, `revision`, `script` |
| `/open` | `edition`, `request` | `session`, `edition`, 根 `invocation`, `next` |
| `/advance` | `session`, `invocation`, `request`, `action` (`enter` 或 `return`) | 实际 `entered` 或 `returned` 的调用、本次 `accepted` 序号及恢复后的 `invocation`, `next` |
| `/claim` | `session`, `invocation`, `request` | `claim`, `invocation`, `section`, `step`, `cue`, `text`, `edition`, `reserved_at` |
| `/speak` | `session`, `claim` | 原单的调用、提示、步骤、原话、稿源及 `spoken_at` |
| `/switch` | `session`, `edition`, `request` | `previous`, `edition`, `accepted`, `continuations`, `next` |
| `/state` | `session` | `edition`, `current`, `chain`, `next`, `pending`, `spoken`, `closed` |
| `/close` | `session` | 固定册 `album`, `session`, `edition`, `closed_at`, `transcript` |
| `/lookup` | `album` | 固定册原内容 |

`sections` 为有序数组，每块的形状为 `{"id":"M","steps":[...]}`。提示为 `{"id":"intro","kind":"cue","cue":"Q","text":"原话\n"}`，调用为 `{"id":"a","kind":"call","target":"X"}`。块标识及同一块内步骤标识分别唯一。`entry` 引用已提交的主讲块。空 `steps` 数组可走完。提示正文原样保存，空串、null 或缺字段均无效。合法形状的缺引或引用环可保存为草稿，试走和冻结都会报错。试走按本稿顺序展开每一次实际进入，`path` 是调用位序列，`return_to` 由父块与下一步骤标识组成，块尾使用 `step: null`。

`next.action` 为 `claim`、`enter`、`return`、`settle`、`done` 或 `closed`。`settle` 表示当前调用到尾但仍须确认该调用的待讲单。可以先预领再进入其后的短例，待原调用恢复后确认实讲。`chain` 由根到当前调用排列，显示已受理的游标及具名返回边界。若承接位已有首执，`next` 会越过它。调用退出后仍可以凭原领单号取得既有首执。可确认首次实讲的只有当前实际调用的待讲单。

换稿核对同一稿件的两版、完整活动链以及已经跨过的边界。保留步骤标识时，步骤种类及提示代号或调用目标保持一致。已通过的保留步骤决定续走下界。跨越保留的待办步骤或已活动的具名调用位时，候选稿会被拒绝。当前附讲的原领单可继续在原位交待，也可承接到父块中本次返回位紧接的、新增且代号相符的唯一提示位置。承接记录绑定具体领单、冻结版、父调用实例和步骤，只有实际确认实讲才生效。活动栈上各调用及待讲单均须有安全接续依据。裁决拒绝后，原稿、游标和领单保持。

`open` 的成功请求号全库有效。`advance`、`claim` 和 `switch` 的成功请求号按操作和场次隔离。同号同参复领当时结果，同号异参报 `request_conflict`。`close` 以场次为复领键。400 表示输入不合格，404 表示标识未知或不属于该场，409 表示当前业务状态不允许动作，422 表示稿件引用或试走不成立。各拒绝保留原业务状态。

`state` 的待讲、实讲列表为空时返回 `[]`。首执及闭场册按最初实际讲出的受理序号排列。领单时间、系统时钟和文字排序均不参与顺序计算。
