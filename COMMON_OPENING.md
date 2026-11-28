# 双路线共讲开场

沿用 README 的 JSON HTTP 请求与响应外层格式。甲乙分别用字符串 `A`、`B` 表示。下文中的稿版、调用、领单和册号均使用服务实际返回的编号。

## 编稿员配对发行

`POST /pair` 受理 `editions` 和 `pairs`。`editions` 是 `{"A":"甲冻结号","B":"乙冻结号"}`，两份冻结版分属同一讲稿的不同修订。`pairs` 是从首句开始的非空有序数组，每项形如 `{"A":{"path":[],"step":"a1"},"B":{"path":["b"],"step":"b1"}}`。`path` 沿用原试走中的调用位序列，`[]` 指根调用。两边分别按试走中的领词顺序逐项核对，不漏过任何领词位置。两边每项原话逐字相同才可配对。次序错、漏首句或异文的配对返回 409，不发行配对号。

成功结果含 `pair`、`editions` 和 `pairs`。结果中的每项 `pairs` 按 `A`、`B` 返回来源对象，每个来源对象含 `edition`、`path`、`section`、`step`、`cue`。发行件按这两份冻结版和配对表固定，后续草稿编辑不改变它。

## 现场领讲和选线

- `POST /open` 的配对场请求为 `{"pair":"配对号","request":"开场请求号"}`。`pair` 与普通场的 `edition` 二选一。配对场返回 `session`、`pair`、`edition`、`invocation`、`next`，最初 `edition` 和 `invocation` 为 `null`。开场请求沿用原全库复领规则。
- 共讲领单用 `POST /claim`，传 `session`、`request` 并省略 `invocation`。同场同请求首次成功后可原参取回当时的单，选线后也能复领。以普通调用参数改投这个成功请求号返回 409。共讲单含 `claim`、`session`、`text`、`reserved_at` 和 `origins`。`origins` 按 `A`、`B` 保存与发行结果相同的来源对象。选线前按配对表依次领讲，有单待讲或配对已领尽时，新领单返回 409。
- `POST /speak` 仍传 `session` 和 `claim`。共讲首执含 `claim`、`session`、`text`、`spoken_at` 和同一 `origins`。已经确认的原单可原样复领首执，选线、走完或闭场均不改变它。
- `POST /choose` 传 `session`、`request`、`side`，成功结果含 `session`、`pair`、`side`、`edition`。原成功请求同参复领。同号异参或改选另一线返回 409。没有领过共讲单时从该线起点开始。已经领过时，选中线即接续到最后一张共讲单在本线的实际领词调用及具名归返点。已讲过的对应位置不再发单，已领未讲的仍凭原单实讲，首执确认之前该线的后续领词、进入、归返和闭场均不得提前办理。未领出的配对位置从此与该线普通领词一样办理。
- 选线前不办理普通走讲动作。配对场通过这一次选线确定其实际路线，普通 `/switch` 对配对场返回 409。选线后普通领词、进、返使用 README 的既有接口。业务拒绝保持原场次和单据状态。

## 场务查场及交册

配对场 `/state` 在既有结果上给出 `pair` 和 `side`，未选时 `side`、`edition`、`current` 为 `null`，`chain` 为 `[]`。未选时 `next.action` 在可以领共讲单、已有待讲单、已领讲完配对表时分别为 `claim`、`settle`、`choose`。选线后返回所选稿版和当前调用链，链项沿用原格式。有在途共讲单时显示在 `pending`，`next.action` 为 `settle`。`pending` 和 `spoken` 分别列出原单与首执。

配对场先选线并走完该线，交清所有待讲单，才可用 `/close` 取得固定册。册里的共讲行保留首执字段，并用 `selected_origin` 给出所选一侧的来源对象。正文按首次实讲的受理顺序排列。按 `/lookup` 的原册号读取，重开后仍可取得同一册。

## 现场演练

甲从 M 的 a1 领词，再由调用 x 入 X，依次领 a2、a3。乙从 M 的调用 b 入 Y 领 b1，再由调用 y 入 Z 领 b2、b3，返回 Y 的 r。前六个位置的正文及提示代号都一样，只配 a1/b1 与 a2/b2。两张共讲单都办完但还未选线时，第三句不能领取。另开一场，第一张已讲、第二张在途，选乙后重开服务。此时应查到 M → Y → Z、从 Z 返回 Y/r 的归返点和第二张待讲原单。按原号确认第二句后才可领 b3，走完 r 后从册里读回四笔实讲，首两行有双出处和乙侧位置。若选线前从未领取，则选甲后第一步仍是 a1。

`python3 -B -m examples.common_opening baseline` 用真实 HTTP 查看同一输入在普通单线换稿中的两种结果。`python3 -B -m examples.common_opening feature` 是接通本功能后可重跑的 HTTP 样例，断言失败会以非零状态退出，成功会展示实际配对、路径和闭场册。交付时在现有 `.pointwise-runtime.json` 中让 `verify` 运行完整原回归和共讲样例，让 `demo` 展示共讲样例的实际请求结果。沿用原清单的版本和运行形式。
