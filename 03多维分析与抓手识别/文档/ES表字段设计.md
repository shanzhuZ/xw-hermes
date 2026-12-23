# ES 表字段设计

> **已停用**：本文描述的是旧的八张业务表方案。03 正式产出已改为按《字段说明.docx》写入 `xw_event_list`，见 `入库脚本\入库载荷说明.md` 和 `入库脚本\xw_event_list\说明.md`。本文仅作历史参考。

本文按页面逐步确认 Elasticsearch 表和字段。已确认的内容写入对应章节；未确认的页面先不写死。

当前已确认：

- 第 1 步：事件列表
- 第 2 步：点击六阶段卡片后的弹层时间线
- 第 3 步：事件详情概要、关系图、重点预警与跟踪节点
- 第 4 步：事件详情全景视图、群体视图
- 第 5 步：要素关系清单

## 第 1 步：事件列表

事件列表展示一个事件，以及该事件下六大阶段的标题、简介、标签等。

列表页读取 `xw_event_hermes`，过滤 `is_current=true`。一条文档对应一个事件。六张阶段卡片作为 `stage_cards` 嵌在该文档中，列表页一次查出即可展示，不必再联查其他索引。

### 1. 读取口径

| 项 | 约定 |
|---|---|
| 索引 | `xw_event_hermes` |
| 一条文档 | 一个事件的当前有效批次 |
| 过滤 | `is_current=true` |
| 排序 | `list_date` 倒序 |
| 当前样例事件 | `AI_OVERWATCH` |

查询示例：

```json
{
  "query": {
    "bool": {
      "filter": [
        { "term": { "is_current": true } }
      ]
    }
  },
  "sort": [{ "list_date": "desc" }]
}
```

### 2. 事件头字段

对应列表页最上方：事件标题、方向标签、事件等级、日期。

| 字段 | 类型 | 页面位置 | 当前 `AI_OVERWATCH` 取值 | 来源 |
|---|---|---|---|---|
| `event_id` | keyword | 内部主键，页面可不展示 | `AI_OVERWATCH` | 02 `事件简称` |
| `display_title` | text + keyword | 大标题 | `AI OVERWATCH法案推进与对华算力封锁风险` | 本轮模型根据已获取信息写入 `入库.json` |
| `event_name` | text + keyword | 详情页可用 | `AI OVERWATCH Act《人工智能监督法案》` | 02 `事件名称` |
| `direction_tags` | keyword 数组 | 「方向」后的标签 | 写入本轮 02 方向名单 | 02 `aggregated_materials.direction` 及方向命中中的方向名 |
| `event_level` | integer | 「事件等级」 | 列表页展示为 `5`，当前 02/03 数据无此字段 | 先留空，等上游给出 |
| `list_date` | date | 右上角日期 | `2026-12-08` | 02 `current_hotspot.post_date` 的日期部分 |
| `time_start` | date | 列表可不展示 | `2025-10-27` | 02 `时间范围.起点` |
| `check_date` | date | 列表可不展示 | `2026-12-10` | 核查日期 |
| `run_id` | keyword | 不展示 | 当前分析批次 | 03 入库批次 |
| `is_current` | boolean | 不展示 | `true` | 只展示当前批次 |
| `ingest_time` | date | 不展示 | 入库时间 | 入库脚本写入 |

说明：

1. `display_title` 是列表展示名，`event_name` 是 02 正式事件名，两者分开存。
2. `direction_tags` 写入 02 方向名单。`event_level` 先建字段，当前没有正式值，不编造。
3. 公共字段仍保留 `event_id`、`run_id`、`is_current`、`check_date`、`ingest_time`。

### 3. 六阶段卡片字段

对应事件标题下方的六张卡片。固定 6 条，顺序为：热点、源头、法案、承接、境外、国内。

`stage_cards` 每条字段如下：

| 字段 | 类型 | 页面位置 | 说明 |
|---|---|---|---|
| `stage_code` | keyword | 内部 | `hotspot` / `source` / `bill` / `handoff` / `overseas` / `domestic` |
| `stage_name` | keyword | 卡片左上角色块 | `热点`、`源头`、`法案`、`承接`、`境外`、`国内` |
| `card_title` | text + keyword | 卡片标题 | 该阶段在列表页的一句话标题 |
| `actor_tags` | keyword 数组 | 标题下第一排标签 | 关键人物、机构、身份 |
| `card_summary` | text | 中间简介 | 两行左右的阶段简介 |
| `category_tags` | keyword 数组 | 简介下标签 | 卡片底部标签 |
| `card_date` | date | 卡片底部日期 | 该阶段代表节点日期 |
| `evidence_ids` | keyword 数组 | 列表可不展示 | 支撑这张卡片的素材编号，如 `M003` |

列表卡片是展示摘要，不替代六阶段详稿，也不替代桑基图节点。点击阶段卡片后的弹层时间线见第 2 步，另表存储。

### 4. 当前样例：六张阶段卡片

六张卡片由本轮模型根据已获取信息写入 `入库.json`，再入库。下面是当前样例口径，供对照字段，不是入库脚本的固定数据源。`card_summary` 保持两句左右，不把整段六阶段分析写入列表。

| `stage_name` | `card_title` | `actor_tags` | `card_date` | `evidence_ids` |
|---|---|---|---|---|
| 热点 | 班克斯宣布 Overwatch 条款进入 2027 财年 NDAA | 班克斯、参议院 | 2026-12-08 | M003 |
| 源头 | American Compass 发布报告，主张限制对华先进 AI 芯片 | American Compass、智库 | 2025-10-27 | M004 |
| 法案 | 众议院外交委员会推进修正后的 H.R.6875 | 众议院外交委员会、委员会 | 2026-01-21 | M009、M014 |
| 承接 | Exiger 获 CBP 合同并公开支持 AI OVERWATCH | Exiger、企业 | 2026-01-08 | M017、M018 |
| 境外 | ITI 致函要求从 NDAA 移除相关提案，Anthropic 退出 ITI | ITI、行业协会 | 2026-09-08 | M021 |
| 国内 | 国内研究者观点及 DeepSeek V3 报告被引用 | 林俊旸、唐杰、姚顺雨、研究者 | 2026-01-14 | M012、M026、M027 |

各卡片简介口径：

| `stage_name` | `card_summary` |
|---|---|
| 热点 | 2026-12-08，班克斯办公室宣布 Overwatch 条款进入 2027 财年 NDAA。该宣布属于提案人公开表态，不是已经成法。 |
| 源头 | 2025-10-27，American Compass 发布《Stop Selling the Rope》，主张停止对华出售先进 AI 芯片及制造设备。该报告是现有素材中最早的议题论述来源。 |
| 法案 | 2026-01-21，众议院外交委员会推进修正后的 H.R.6875。替代修正案拟新增第 1758A 节，委员会程序不等于全院通过。 |
| 承接 | Exiger 公告获 CBP 合同，并公开支持 AI OVERWATCH。合同与支持声明目前均为公司自述，不是官方采购记录。 |
| 境外 | 报道称 ITI 致函要求从 NDAA 移除相关提案，Anthropic 退出 ITI。该条目前为单一媒体报道，详情中保留待核实。 |
| 国内 | 博明证词引用林俊旸、唐杰、姚顺雨的公开观点。DeepSeek V3 报告及对华特别委员会调查材料进入国内影响分析。 |

`category_tags` 按卡片内容填写，例如阶段属性、主体类型。当前 02/03 没有与列表页底部标签完全对应的正式名单，入库时按已确认标签写入；没有的先空着，不编造。

### 5. 文档结构示例

```json
{
  "event_id": "AI_OVERWATCH",
  "run_id": "AI_OVERWATCH_20261210_01",
  "is_current": true,
  "check_date": "2026-12-10",
  "display_title": "AI OVERWATCH法案推进与对华算力封锁风险",
  "event_name": "AI OVERWATCH Act《人工智能监督法案》",
  "direction_tags": [],
  "event_level": null,
  "list_date": "2026-12-08",
  "time_start": "2025-10-27",
  "stage_cards": [
    {
      "stage_code": "hotspot",
      "stage_name": "热点",
      "card_title": "班克斯宣布 Overwatch 条款进入 2027 财年 NDAA",
      "actor_tags": ["班克斯", "参议院"],
      "card_summary": "2026-12-08，班克斯办公室宣布 Overwatch 条款进入 2027 财年 NDAA。该宣布属于提案人公开表态，不是已经成法。",
      "category_tags": [],
      "card_date": "2026-12-08",
      "evidence_ids": ["M003"]
    }
  ]
}
```

示例只列出热点一张卡片，实际文档固定包含六张。

### 6. 本步不定的内容

- 点进事件后的详情页、九方向、抓手、桑基图、关系图。
- `xw_sankey_node` 继续给桑基图使用。
- 事件等级、方向标签的正式取值来源。
- 事件表入库脚本和 mapping 已放在 `入库脚本\xw_event_hermes`。

## 第 2 步：六阶段卡片弹层

鼠标点击事件列表中的六阶段卡片后，左侧弹出该阶段时间线。弹层顶部沿用第 1 步的阶段卡片摘要；弹层正文是多条节点，不写入 `xw_event_hermes`。

### 1. 为什么另表

1. 列表卡片是摘要，弹层是明细。一个阶段会有多条节点，六阶段合计更多。
2. 如果把弹层节点 nested 进 `xw_event_hermes`，事件文档会变大，列表页每次也要把弹层明细一起查出。
3. 弹层按 `event_id + stage_code + is_current` 单独查询。

分工：

| 表 | 管什么 |
|---|---|
| `xw_event_hermes` | 事件列表、六张阶段卡片摘要、弹层顶部标题和简介 |
| `xw_stage_item` | 点击阶段卡片后弹出的时间线节点 |
| `xw_sankey_node` | 后续桑基图使用。可引用同一批节点编号，不替代弹层表 |

### 2. 读取口径

| 项 | 约定 |
|---|---|
| 索引 | `xw_stage_item` |
| 一条文档 | 弹层中的一条时间线节点 |
| 过滤 | `event_id`、`stage_code`、`is_current=true` |
| 排序 | `item_time` 升序，再按 `sort_no` 升序 |
| 弹层顶部 | 继续读 `xw_event_hermes.stage_cards` 中对应阶段卡片 |

查询示例：

```json
{
  "query": {
    "bool": {
      "filter": [
        { "term": { "event_id": "AI_OVERWATCH" } },
        { "term": { "stage_code": "hotspot" } },
        { "term": { "is_current": true } }
      ]
    }
  },
  "sort": [{ "item_time": "asc" }, { "sort_no": "asc" }]
}
```

### 3. `xw_stage_item` 字段

弹层前几条常见标签是「时间 / 美国主体 / 议题 / 内容」，后面也可能出现「中美博弈关键词 / 博弈线 / 技术靶点」。表内使用稳定字段承接；页面按有值字段显示，空字段不展示。

| 字段 | 类型 | 对应弹层 | 说明 |
|---|---|---|---|
| `item_id` | keyword | 内部主键 | 如 `AI_OVERWATCH_hotspot_01` |
| `event_id` | keyword | 所属事件 | `AI_OVERWATCH` |
| `stage_code` | keyword | 所属阶段 | `hotspot` / `source` / `bill` / `handoff` / `overseas` / `domestic` |
| `stage_name` | keyword | 所属阶段名 | 热点、源头、法案、承接、境外、国内 |
| `sort_no` | integer | 展示顺序 | 同一阶段内从 1 开始 |
| `item_time` | date | 时间 | 如 `2025-12-18` |
| `subject_name` | keyword | 美国主体 | 如马斯特、班克斯 |
| `subject_role` | keyword | 参议员等身份 | 没有则空 |
| `topic` | text + keyword | 议题 | 如提出法案、提出配套法案 |
| `content` | text | 内容 | 节点正文 |
| `keywords` | keyword 数组 | 中美博弈关键词 | 如 `AI OVERWATCH条款` |
| `game_line` | keyword | 博弈线 | 如 `技术靶点` |
| `tech_target` | text | 技术靶点说明 | 如许可申请、芯片数量 |
| `item_tags` | keyword 数组 | 节点标签 | 底部标签 |
| `evidence_ids` | keyword 数组 | 不直接展示 | 如 `mat_001` |
| `claim_type` | keyword | 不直接展示 | `事实` / `推测` / `无法确认` |
| `run_id` | keyword | 不展示 | 当前批次 |
| `is_current` | boolean | 不展示 | 当前有效 |
| `check_date` | date | 不展示 | 核查日期 |
| `ingest_time` | date | 不展示 | 入库时间 |

文档 `_id` 建议：`{event_id}_{run_id}_{item_id}`。

### 4. 归阶段口径

弹层节点按素材自身的 `阶段` 归入对应卡片，不把其他阶段节点塞进当前弹层。

热点弹层写入议题形成和当前进度节点，包括众议院主法案提出、委员会推进、提案人宣布纳入。提出 `S.4456` 按 03 六阶段口径属于法案阶段，应写入 `stage_code=bill`，不写入热点弹层。下面表格是页面字段样例，入库以本轮 `入库.json` 为准。

### 5. 当前样例：热点弹层节点

按当前 02/03 数据，点击「热点」后先落这 3 条：

| `sort_no` | `item_time` | `subject_name` | `subject_role` | `topic` | `content` | `evidence_ids` |
|---|---|---|---|---|---|---|
| 1 | 2025-12-18 | 马斯特 | 众议员 | 提出法案 | 提出 H.R.6875，监管特定先进集成电路的出口、再出口和境内转移。 | M001 |
| 2 | 2026-01-15 | BIS | 监管机构 | 行政规则生效 | 符合条件的 H200 及同类芯片向中国、澳门出口改为逐案审查。 | M002 |
| 3 | 2026-12-08 | 班克斯 | 参议员 | 宣布条款进入 NDAA | 班克斯办公室宣布 Overwatch 条款进入 2027 财年 NDAA。该宣布属于提案人公开表态，不是已经成法。 | M003 |

### 6. 文档结构示例

```json
{
  "item_id": "AI_OVERWATCH_hotspot_01",
  "event_id": "AI_OVERWATCH",
  "run_id": "AI_OVERWATCH_20261210_01",
  "is_current": true,
  "check_date": "2026-12-10",
  "stage_code": "hotspot",
  "stage_name": "热点",
  "sort_no": 1,
  "item_time": "2025-12-18",
  "subject_name": "马斯特",
  "subject_role": "众议员",
  "topic": "提出法案",
  "content": "提出 H.R.6875，监管特定先进集成电路的出口、再出口和境内转移。",
  "keywords": [],
  "game_line": "",
  "tech_target": "",
  "item_tags": [],
  "evidence_ids": ["M001"],
  "claim_type": "事实"
}
```

### 7. 本步不定的内容

- 九方向、抓手、桑基图。
- 博弈线、技术靶点的正式词典。当前没有的先空着，不编造。
- 弹层入库脚本和 mapping 已放在 `入库脚本\xw_stage_item`。

## 第 3 步：事件详情概要

点击事件进入详情后，默认打开「概要」。本步只定概要页。全景视图见第 4 步，要素关系清单见第 5 步。列表视图、业务方向聚合仍未定。

概要页分三块：

1. 顶部概要：标题、状态标签、时间、星级、六阶段长文
2. 关系图：五列卡片看板
3. 重点预警与跟踪节点

列表页六张短卡片继续用 `xw_event_hermes.stage_cards`。概要里的六阶段是更长的事实段落，另存在 `stage_overviews`，不拿列表简介顶替。

### 1. 取数分工

| 页面块 | 读哪张表 |
|---|---|
| 标题、标签、时间、星级、六阶段长文 | `xw_event_hermes` |
| 关系图五列卡片 | `xw_overview_node` |
| 重点预警与跟踪节点 | `xw_alert` |
| 列表六张短卡片 | `xw_event_hermes.stage_cards` |
| 点击阶段后的时间线弹层 | `xw_stage_item` |

详情概要先按 `event_id + is_current=true` 读取 `xw_event_hermes`，再分别读取关系图卡片和预警节点。

### 2. `xw_event_hermes` 概要头字段

在第 1 步事件头字段之上，概要页再补：

| 字段 | 类型 | 页面对应 | 当前 `AI_OVERWATCH` 口径 |
|---|---|---|---|
| `overview_headline` | text + keyword | 概要主标题 | 条款进入NDAA，尚未正式成法 |
| `overview_subhead` | text | 副标题 | 2027财年国防授权法案 Overwatch 条款 |
| `stage_status` | keyword | 阶段状态标签 | 条款进入NDAA、尚未正式成法 |
| `risk_level` | keyword | 风险等级 | 高 |
| `china_impact_scope` | keyword | 涉华打击面 | 高端算力与AI芯片 |
| `time_range_text` | keyword | 时间 | 2025-12-18 H.R.6875 / 2026-12-08 进入NDAA |
| `star_score` | integer | 星级 | 详情页有展示，当前 03 无正式值，先留空 |
| `star_chart_count` | integer | 星图数 | 详情页有展示，当前 03 无正式值，先留空 |
| `importance_level` | keyword | 重要等级 | 高 |
| `involved_directions` | keyword 数组 | 涉及方向 | 与列表 `direction_tags` 同源，写入 02 方向名单 |

`star_score`、`star_chart_count` 先建字段，不编造正式值。`involved_directions` 写入 02 方向名单。

### 3. `stage_overviews` 六阶段长文

`xw_event_hermes.stage_overviews` 为 nested，固定 6 条。

| 字段 | 类型 | 说明 |
|---|---|---|
| `stage_code` | keyword | `hotspot` / `source` / `bill` / `handoff` / `overseas` / `domestic` |
| `stage_name` | keyword | 热点、源头、法案、承接、境外、国内 |
| `overview_text` | text | 概要页该阶段长文 |
| `claim_type` | keyword | 事实 / 推测 / 无法确认 |
| `evidence_ids` | keyword 数组 | 支撑素材 |

当前样例口径（下列 `evidence_ids` 来自模拟 02 时期的展示样例；现在入库改用 02 的 `mat_` 编号，并以本轮 `入库.json` 为准）：

| `stage_name` | `overview_text` 口径 | `evidence_ids` |
|---|---|---|
| 热点 | 马斯特提出 H.R.6875，委员会推进修正案，班克斯提出 S.4456，随后宣布条款进入 NDAA；该宣布尚未成法。 | M001、M009、M015、M003 |
| 源头 | American Compass 报告构成更早论述来源；证人涉华任职与历史投资披露进入源头核查。 | M004、M005、M006、M007、M008、M013 |
| 法案 | 两场听证、替代修正案、许可条件与国会审查窗口构成法案阶段主线。 | M011、M014、M015、M029 |
| 承接 | 支持组织名单、Exiger 合同与公开支持、凯雷投资进入承接核查。 | M009、M017、M018、M019、M020 |
| 境外 | ITI、Anthropic 与三协会联名异议构成境外行业行动。ITI 相关报道目前待核实。 | M021、M022 |
| 国内 | 证词引用国内研究者观点，DeepSeek V3 报告和委员会调查材料进入国内影响分析。 | M012、M026、M027、M028 |

详情页后面如果还有「抓手」「推测」段落，不并进六阶段正文，分别进入关系图卡片和预警节点。

### 4. 关系图：`xw_overview_node`

概要页关系图是五列看板，不是 04 的实体关系网络。卡片里既有人、委员会，也有关键词、抓手、境外组织、国内报告，不能只靠 `xw_entity` + `xw_relation` 直接画出来。

一条文档就是关系图中的一张卡片。

| 字段 | 类型 | 说明 |
|---|---|---|
| `node_id` | keyword | 如 `AI_OVERWATCH_board_01` |
| `event_id` | keyword | 所属事件 |
| `column_code` | keyword | `us_actor` / `keyword` / `handle` / `overseas` / `domestic` |
| `column_name` | keyword | 美国主体、中美博弈关键词、涉华事项/抓手、境外影响、国内影响 |
| `sort_no` | integer | 列内顺序 |
| `card_title` | text + keyword | 卡片标题 |
| `card_subtitle` | text | 副标题 |
| `card_summary` | text | 卡片正文 |
| `card_date` | date | 卡片日期 |
| `card_tags` | keyword 数组 | 底部标签 |
| `entity_id` | keyword | 能对应名录时填 `P001` / `O001`，否则空 |
| `evidence_ids` | keyword 数组 | 证据编号 |
| `graph_label` | keyword | 官方 / 自述 / 表态 / 待核实 |
| `run_id` | keyword | 当前批次 |
| `is_current` | boolean | 当前有效 |
| `check_date` | date | 核查日期 |
| `ingest_time` | date | 入库时间 |

查询：

```json
{
  "query": {
    "bool": {
      "filter": [
        { "term": { "event_id": "AI_OVERWATCH" } },
        { "term": { "is_current": true } }
      ]
    }
  },
  "sort": [{ "column_code": "asc" }, { "sort_no": "asc" }]
}
```

页面按 `column_code` 分成五列。列与列之间先按看板展示，本步不存点线边。后续全景视图、要素关系清单再用 `xw_entity`、`xw_relation`。

待核实内容可以上板，但必须带 `graph_label=待核实`。ITI 致函、Anthropic 退出 ITI 目前仍是单一媒体报道。

文档 `_id` 建议：`{event_id}_{run_id}_{node_id}`。

### 5. 重点预警与跟踪节点：`xw_alert`

一条文档就是一条预警。

| 字段 | 类型 | 说明 |
|---|---|---|
| `alert_id` | keyword | 如 `AI_OVERWATCH_alert_01` |
| `event_id` | keyword | 所属事件 |
| `sort_no` | integer | 展示顺序 |
| `alert_level` | keyword | `紧急` / `关注` / `持续` / `预测` |
| `alert_title` | text | 可空；有抓手前缀时写入 |
| `alert_content` | text | 预警正文 |
| `track_action` | text | 跟踪动作 |
| `evidence_ids` | keyword 数组 | 证据编号 |
| `claim_type` | keyword | 事实 / 推测 / 预测 |
| `run_id` | keyword | 当前批次 |
| `is_current` | boolean | 当前有效 |
| `check_date` | date | 核查日期 |
| `ingest_time` | date | 入库时间 |

查询按 `event_id + is_current=true`，再按 `sort_no` 升序。

当前预警口径写成可核对事项，不写成已经发生的损失：

| `alert_level` | `alert_content` 口径 |
|---|---|
| 紧急 | Overwatch 条款已宣布进入 NDAA，最终文本未见，需跟踪是否保留。 |
| 紧急 | 替代修正案中的许可条件、审查窗口需与最终文本核对。 |
| 关注 | 国内研究者观点被证词引用，需保存原文、日期和引文位置。 |
| 关注 | 费纳、博明、凯雷、Exiger 相关利益与合同线索需按材料性质分别跟踪。 |
| 持续 | 行业组织反对与协会分化，继续跟踪公开行动。 |
| 预测 | 若最终保留母公司识别和许可审查安排，第三国渠道与境内算力取得可能承压。 |

文档 `_id` 建议：`{event_id}_{run_id}_{alert_id}`。

### 6. 本步不定的内容

- 列表视图、业务方向聚合。
- 九方向、抓手详表、桑基图。
- 星级、星图数、涉及方向的正式取值来源。
- 关系图入库脚本和 mapping 已放在 `入库脚本\xw_overview_node`。
- 预警入库脚本和 mapping 已放在 `入库脚本\xw_alert`。

## 第 4 步：全景视图

详情页「全景视图」是一张从左到右的流向图。节点包括人、机构、法案、委员会、听证、报告、联名信；边表示流向。悬停显示类型和上下游，点击后右侧展示摘要、节点简介、上下游链路、来源依据。

本页不复用概要页五列卡片，也不直接使用 04 的阶段桑基图。

### 1. 为什么另建两张表

| 现有表 | 不够的原因 |
|---|---|
| `xw_event_hermes` | 全景图节点和边太多，不能塞进事件文档 |
| `xw_overview_node` | 那是概要页五列看板，没有流向边 |
| `xw_sankey_node` / `xw_sankey_edge` | 那是阶段承接桑基图，节点是热点、源头、法案这类阶段 |
| `xw_entity` / `xw_relation` | 能提供已核验关系，但全景图还有法案、听证、报告这些非名录节点 |

分工：

| 表 | 管什么 |
|---|---|
| `xw_entity` / `xw_relation` | 已核验事实底账 |
| `xw_panorama_node` | 全景图节点，含悬停、详情和分组字段 |
| `xw_panorama_edge` | 全景图流向边 |
| `xw_panorama_group` | 群体视图图例分组 |
| `xw_sankey_node` / `xw_sankey_edge` | 后续阶段承接桑基图，不替代全景视图 |

能对应名录的节点回填 `entity_id`。待核实关系默认不进全景图；如需展示，必须带 `graph_label=待核实`。

### 2. 读取口径

| 项 | 约定 |
|---|---|
| 节点索引 | `xw_panorama_node` |
| 边索引 | `xw_panorama_edge` |
| 分组索引 | `xw_panorama_group` |
| 过滤 | `event_id`、`is_current=true`、默认再加 `graph_visible=true` |
| 群体视图 | 先读分组表画图例，再按节点 `group_code` 圈选和过滤 |
| 全部内容展示 | 前端切换展示密度；待核实边是否放出，由 `graph_label` 控制 |

节点查询示例：

```json
{
  "query": {
    "bool": {
      "filter": [
        { "term": { "event_id": "AI_OVERWATCH" } },
        { "term": { "is_current": true } },
        { "term": { "graph_visible": true } }
      ]
    }
  }
}
```

边查询使用同样过滤条件。

### 3. `xw_panorama_node` 字段

一条文档就是图上的一个节点。

| 字段 | 类型 | 页面对应 | 说明 |
|---|---|---|---|
| `node_id` | keyword | 内部主键 | 如 `AI_OVERWATCH_pn_hr6875` |
| `event_id` | keyword | 所属事件 | `AI_OVERWATCH` |
| `node_name` | text + keyword | 图上名称、详情标题 | 马斯特、H.R.6875、蚂蚁金服 |
| `node_type` | keyword | 悬停「类型」 | `person` / `org` / `bill` / `committee` / `hearing` / `report` / `letter` / `event` |
| `node_role` | keyword | 图上角色标签 | 提案主体、智库主体、承接方、法案主体、审议主体 |
| `layer` | keyword | 布局层级 | `left` / `middle` / `right` |
| `group_code` | keyword | 群体视图分组编码 | 未入组则空 |
| `group_name` | keyword | 群体视图分组名称 | 与图例一致 |
| `in_group` | boolean | 是否进入群体圈选 | 骨干节点为 `false` |
| `is_backbone` | boolean | 是否骨干节点 | 法案、听证、委员会等为 `true` |
| `sort_no` | integer | 同层顺序 |  |
| `summary` | text | 详情「摘要」 | 一两句 |
| `intro` | text | 详情「节点简介」 | 稍长说明 |
| `tags` | keyword 数组 | 详情顶部标签 | 如中国企业、涉华交易对象 |
| `node_date` | date | 详情日期 | 能确定则填 |
| `entity_id` | keyword | 回填名录 | `P001` / `O013`，非名录节点为空 |
| `upstream_ids` | keyword 数组 | 详情上游 | 入库时按边回填 |
| `downstream_ids` | keyword 数组 | 详情下游 | 入库时按边回填 |
| `upstream_names` | keyword 数组 | 悬停上游 | 避免前端再拼名字 |
| `downstream_names` | keyword 数组 | 悬停下游 |  |
| `source_basis` | text | 详情「来源依据」 | 证据说明 |
| `evidence_ids` | keyword 数组 | 来源依据编号 | 如 `M015` |
| `graph_visible` | boolean | 默认是否上图 | 默认 `true` |
| `graph_label` | keyword | 证据状态 | 官方 / 自述 / 表态 / 待核实 |
| `run_id` | keyword | 不展示 | 当前批次 |
| `is_current` | boolean | 不展示 | 当前有效 |
| `check_date` | date | 不展示 | 核查日期 |
| `ingest_time` | date | 不展示 | 入库时间 |

文档 `_id` 建议：`{event_id}_{run_id}_{node_id}`。

### 4. `xw_panorama_edge` 字段

一条文档就是图上的一条流向。

| 字段 | 类型 | 说明 |
|---|---|---|
| `edge_id` | keyword | 如 `AI_OVERWATCH_pe_01` |
| `event_id` | keyword | 所属事件 |
| `from_node_id` | keyword | 起点 |
| `to_node_id` | keyword | 终点 |
| `from_name` | keyword | 起点名称 |
| `to_name` | keyword | 终点名称 |
| `relation_type` | keyword | 提出法案、审议、支持、投资、任职、引用 |
| `edge_label` | keyword | 图上短标签，可空 |
| `flow_value` | integer | 流向粗细，默认 `1` |
| `edge_group` | keyword | 颜色分组，如立法链、资金链、引用链 |
| `claim_type` | keyword | 事实 / 推测 / 无法确认 |
| `evidence_ids` | keyword 数组 | 证据编号 |
| `graph_visible` | boolean | 已核验默认可上图，待核实默认不上图 |
| `graph_label` | keyword | 官方 / 自述 / 表态 / 待核实 |
| `relation_id` | keyword | 能对应时回填 `R01` |
| `run_id` | keyword | 当前批次 |
| `is_current` | boolean | 当前有效 |
| `check_date` | date | 核查日期 |
| `ingest_time` | date | 入库时间 |

文档 `_id` 建议：`{event_id}_{run_id}_{edge_id}`。

### 5. 页面怎么用

| 交互 | 取数 |
|---|---|
| 打开全景视图 | 查节点表和边表，按 `layer`、`from_node_id`、`to_node_id` 画图 |
| 悬停节点 | 用 `node_type`、`upstream_names`、`downstream_names` |
| 点击节点 | 用 `summary`、`intro`、上下游、`source_basis`、`evidence_ids` |
| 群体视图 | 读 `xw_panorama_group` 画图例，按节点 `group_code` 圈选；点图例后只高亮该组 |
| 全部内容展示 | 前端切换展示密度 |

悬停和详情里的上下游，入库时按边回填到节点上。

### 6. 当前样例口径

| 节点 | `node_type` | `node_role` | 上下游口径 |
|---|---|---|---|
| 马斯特 | `person` | 提案主体 | 下游：H.R.6875 |
| H.R.6875 | `bill` | 法案主体 | 上游：马斯特、众议院外交委员会；下游：AI OVERWATCH |
| S.4456 | `bill` | 法案主体 | 上游：班克斯；下游：参议院银行委员会 |
| 蚂蚁金服 | `org` | 涉华交易对象 | 上游：华平、凯雷 2018 年参投 |
| 参议院银行委员会 | `committee` | 审议主体 | 上游：S.4456、班克斯；2026-12-03 听证可另作节点接入 |

蚂蚁金服节点如写融资金额，必须保留口径：140 亿美元是 2018 年 C 轮整轮总额，不是华平或凯雷单家出资金额。

### 7. 群体视图

群体视图是全景视图上的分组圈选和过滤，不另画一张图。节点表、边表继续复用，只补分组字段，并增加分组表。

「全部」不是一组数据，只是前端不过滤。

#### 7.1 分组编码

当前先按截图固定 5 组：

| `group_code` | `group_name` |
|---|---|
| `china_entities` | 涉华博弈与实体 |
| `thinktank_witness` | 智库与作证 |
| `supply_chain` | 供应链承接方 |
| `industry_legal` | 行业与法律反制 |
| `capital_china` | 资本与涉华利益 |

`H.R.6875`、`S.4456`、听证会、BIS 这类节点 `in_group=false`，`is_backbone=true`。群体视图打开时它们仍可留在图上，但不画进某个虚线圈。

#### 7.2 `xw_panorama_group` 字段

一条文档就是一个图例分组。颜色、顺序、是否默认展示放在这里，不写死在前端。

| 字段 | 类型 | 说明 |
|---|---|---|
| `group_id` | keyword | 如 `AI_OVERWATCH_china_entities` |
| `event_id` | keyword | 所属事件 |
| `group_code` | keyword | 分组编码 |
| `group_name` | keyword | 图例名称 |
| `group_color` | keyword | 图例和虚线圈颜色 |
| `sort_no` | integer | 图例顺序 |
| `legend_visible` | boolean | 是否出现在顶部图例 |
| `run_id` | keyword | 当前批次 |
| `is_current` | boolean | 当前有效 |
| `check_date` | date | 核查日期 |
| `ingest_time` | date | 入库时间 |

文档 `_id` 建议：`{event_id}_{run_id}_{group_id}`。

#### 7.3 群体视图怎么查

1. 查 `xw_panorama_group`，画出顶部图例。
2. 查 `xw_panorama_node`、`xw_panorama_edge`，画出全图。
3. 按节点 `group_code` 把同组且 `in_group=true` 的节点圈起来。

点击「涉华博弈与实体」时：

```json
{
  "query": {
    "bool": {
      "filter": [
        { "term": { "event_id": "AI_OVERWATCH" } },
        { "term": { "is_current": true } },
        { "term": { "group_code": "china_entities" } }
      ]
    }
  }
}
```

边仍按两端节点是否高亮来决定实显或变淡，不必给边再存一份分组。

#### 7.4 当前样例归组

| 分组 | 节点 |
|---|---|
| 智库与作证 | American Compass、博明、Garnaut Global、费纳、华平投资 |
| 供应链承接方 | Exiger、ARI、凯雷 |
| 行业与法律反制 | ITI、Anthropic、NVIDIA |
| 涉华博弈与实体 | 林俊旸、蚂蚁金服、DeepSeek |
| 资本与涉华利益 | 截图有图例，当前帧未完整展开，先留组，成员按后续画面补 |

ARI 分发材料目前仍是待核实。若进入群体视图，节点要带 `graph_label=待核实`。

### 8. 本步不定的内容

- 流向粗细 `flow_value` 的计算公式。
- 「资本与涉华利益」组的完整成员名单。
- 列表视图、业务方向聚合。

入库脚本和 mapping 已放在 `入库脚本\xw_panorama`，一个脚本同时写入节点、边、分组三张表。

## 第 5 步：要素关系清单

详情页「要素关系清单」是一张可筛选的平铺表。顶部按方向过滤，表格列为：时间、主体、阶段、要素类型、动作、内容及抓手、方向、星级。一行就是一条要素。

本页单独建表 `xw_element_item`。关系表、阶段弹层、调查卡、人员档案继续当底账，不直接拿来画这张清单。

### 1. 为什么另建表

| 现有表 | 不够的原因 |
|---|---|
| `xw_relation` | 只有主体、关系、对象、证据，没有阶段、要素类型、动作、方向、星级 |
| `xw_stage_item` | 那是阶段弹层时间线，没有要素类型和星级 |
| `xw_overview_node` | 那是概要页五列卡片 |
| `xw_handle` | 那是调查卡，不是清单行 |
| `xw_entity` | 那是人员组织档案 |

清单行可回填 `relation_id`、`handle_id`、`evidence_ids`，页面只读 `xw_element_item`。

### 2. 读取口径

| 项 | 约定 |
|---|---|
| 索引 | `xw_element_item` |
| 一条文档 | 清单中的一行 |
| 过滤 | `event_id`、`is_current=true`；点方向时再加 `direction_tags` |
| 排序 | `item_time` 升序，再按 `sort_no` 升序 |
| 顶部计数 | 对 `direction_tags` 做聚合，不另存计数 |

默认查询：

```json
{
  "query": {
    "bool": {
      "filter": [
        { "term": { "event_id": "AI_OVERWATCH" } },
        { "term": { "is_current": true } }
      ]
    }
  },
  "sort": [{ "item_time": "asc" }, { "sort_no": "asc" }]
}
```

点某个方向时追加：

```json
{ "term": { "direction_tags": "NGO" } }
```

### 3. `xw_element_item` 字段

| 字段 | 类型 | 页面对应 | 说明 |
|---|---|---|---|
| `element_id` | keyword | 内部主键 | 如 `AI_OVERWATCH_el_01` |
| `event_id` | keyword | 所属事件 | `AI_OVERWATCH` |
| `sort_no` | integer | 默认顺序 | 可按时间升序 |
| `item_time` | date | 时间 | 如 `2025-10-27` |
| `item_time_text` | keyword | 时间展示 | 原文只有年月时保留 `2020-09` |
| `subject_name` | text + keyword | 主体主标题 | 费纳与华平投资、American Compass |
| `subject_subtitle` | text | 主体副标题 | 历史任职/机构交易、智库、技术报告 |
| `stage_code` | keyword | 阶段编码 | `hotspot` / `source` / `bill` / `handoff` / `overseas` / `domestic` |
| `stage_name` | keyword | 阶段 | 热点、源头、法案、承接、境外影响、国内影响 |
| `element_type` | keyword | 要素类型 | 政治力量、美国主体、涉华事项 |
| `action` | text + keyword | 动作 | 历史任职与机构交易、发布报告 |
| `content` | text | 内容及抓手 | 清单正文 |
| `direction_tags` | keyword 数组 | 方向、顶部筛选 | 与筛选标签对应 |
| `star_score` | integer | 星级 | 截图有星级，当前 03 无正式值，先留空 |
| `entity_ids` | keyword 数组 | 回填名录 | `P005`、`O006` |
| `relation_id` | keyword | 回填关系 | 能对应时填 `R21` |
| `handle_id` | keyword | 回填调查卡 | 能对应时填 `04` |
| `evidence_ids` | keyword 数组 | 证据编号 | `M006`、`M007` |
| `claim_type` | keyword | 不直接展示 | 事实 / 推测 / 无法确认 |
| `graph_label` | keyword | 不直接展示 | 官方 / 自述 / 表态 / 待核实 |
| `run_id` | keyword | 不展示 | 当前批次 |
| `is_current` | boolean | 不展示 | 当前有效 |
| `check_date` | date | 不展示 | 核查日期 |
| `ingest_time` | date | 不展示 | 入库时间 |

文档 `_id` 建议：`{event_id}_{run_id}_{element_id}`。

`direction_tags`、`star_score` 先建字段。方向没有正式值时先空着，不拿当前九方向占位名去填。

### 4. 当前样例口径

| 时间 | 主体 | 阶段 | 要素类型 | 动作 | 证据 |
|---|---|---|---|---|---|
| 2020-09 | 费纳与华平投资 | 源头 | 政治力量 | 历史任职与机构交易 | M006、M007 |
| 2021-02 | 博明与Garnaut Global | 源头 | 政治力量 | 涉华研究咨询 | M005 |
| 2023-12-19 | 凯雷、Insight与蚂蚁金服参投 | 承接 | 政治力量 | 控股投资与参投 | M008、M019、M020 |
| 2024-12-27 | DeepSeek V3技术报告 | 国内影响 | 涉华事项 | 技术数据被引用 | M027 |
| 2025-05-28 | NVIDIA H20许可成本 | 境外影响 | 涉华事项 | 披露许可对应成本 | M023 |
| 2025-10-27 | American Compass | 源头 | 美国主体 | 发布报告 | M004 |
| 2025-10-28 | Exiger | 承接 | 政治力量 | 获CBP合同并背书法案 | M017、M018 |

内容口径：

1. 费纳与华平行写历史任职和 carried interest，不写成已证实利益输送。
2. 凯雷、Insight 行里，蚂蚁金服 140 亿美元是 2018 年 C 轮整轮总额；Exiger 控股投资目前是公司自述。
3. Exiger 获 CBP 合同也是公司自述，不是官方采购记录。
4. NVIDIA 行是本案提出前的背景对照。

截图清单共 23 条。上表只列当前画面可见样例，其余条目按同一字段口径补齐。

### 5. 文档结构示例

```json
{
  "element_id": "AI_OVERWATCH_el_01",
  "event_id": "AI_OVERWATCH",
  "run_id": "AI_OVERWATCH_20261210_01",
  "is_current": true,
  "check_date": "2026-12-10",
  "sort_no": 1,
  "item_time": "2020-09-01",
  "item_time_text": "2020-09",
  "subject_name": "费纳与华平投资",
  "subject_subtitle": "历史任职/机构交易",
  "stage_code": "source",
  "stage_name": "源头",
  "element_type": "政治力量",
  "action": "历史任职与机构交易",
  "content": "费纳曾任华平投资全球地缘政治与政策事务负责人；2020-09-01辞职；华平2018年参投蚂蚁金服140亿美元轮。",
  "direction_tags": [],
  "star_score": null,
  "entity_ids": ["P005", "O006"],
  "relation_id": "R21",
  "handle_id": "04",
  "evidence_ids": ["M006", "M007"],
  "claim_type": "事实",
  "graph_label": "官方"
}
```

### 6. 本步不定的内容

- 列表视图、业务方向聚合。
- 方向标签和星级的正式取值来源。
- 清单完整逐条定稿仍按每轮 `入库.json` 的 `element_items` 写；当前 AI_OVERWATCH 批次先落可核对的 18 行。

入库脚本和 mapping 已放在 `入库脚本\xw_element_item`。
