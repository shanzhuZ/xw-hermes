# 03 成果 Elasticsearch 存储设计

> **已停用**：本文描述的是旧的八张业务表方案。03 正式产出已改为按《字段说明.docx》写入 `xw_event_list`，见 `入库脚本\入库载荷说明.md` 和 `入库脚本\xw_event_list\说明.md`。本文仅作历史参考。

本文定存储方案。任务头 `xw_03_task`、事件表 `xw_event_hermes`、弹层表 `xw_stage_item`、概要关系图表 `xw_overview_node`、预警表 `xw_alert`、要素关系清单表 `xw_element_item`、全景视图三表 `xw_panorama_node` / `xw_panorama_edge` / `xw_panorama_group` 已有入库脚本；其他索引后续再入库。HTTP 下发前先写 `xw_03_task`；业务表按 `task_id` 盖章 `title` / `keyword_list` / `entity_disambiguation`。字段按 04 四个 Agent 的读取需要来设计：

- 桑基图生成：阶段、事件节点、有证据支持的承接关系
- 组织人员清单：组织、人员、事件角色、公开行为、所属阶段、证据链接
- 关系图生成：已核验实体关系、关系类型、证据状态
- 总体摘要生成：聚合六阶段、九方向、抓手分析及上述三类成果

总入口在交接 04 且质检 PASS 后，根据本轮模型获取并确认的信息写出 `输出\{事件简称}\入库.json`，再调用入库脚本把事件表和弹层表写入 ES。入库脚本不读取旧展示 JSON，也不解析 Markdown 分析稿。Markdown 全文可以另存，但不能作为入库来源，也不能作为 04 画图的唯一来源。

## 一、存储原则

1. 按 04 的读取方式拆索引，不把一次事件的全部结果塞进一个大文档。
2. 图数据拆成节点和边。桑基图、关系图都按 `event_id + run_id` 过滤后直接取边。
3. 待核实关系、W 类待核查问题仍然入库，但 `graph_visible=false`。04 关系图默认只取已核验且可入图的边。
4. 公司自述、提案人表态、企业财报可以入图，但必须带 `material_nature`，由 04 打「自述」「表态」标签。
5. 同一事件会重跑。每次分析生成一个 `run_id`，只有当前批次 `is_current=true`。
6. 02 素材、03 结论分开存。证据索引保留来源链接、材料性质和摘录；分析结论不回写进 02 素材。
7. 主键稳定：事件用 `事件简称`，实体用来自 02 名称列表后自编的 `P01`/`O01`，关系用 `R01`，素材用 02 的 `mat_001`。未入名录主体另给 `U` 编号，不挤占名录 ID。

## 二、建议索引

| 索引 | 一条文档是什么 | 主要给谁用 |
|---|---|---|
| `xw_run` | 一次 03 分析批次 | 找当前批次、核查日期、是否扩搜 |
| `xw_event_hermes` | 一个事件的主档和总体摘要原料 | 总体摘要、事件检索、事件列表、详情概要 |
| `xw_stage_item` | 六阶段弹层中的一条时间线节点 | 点击阶段卡片后的弹层 |
| `xw_overview_node` | 详情概要关系图中的一张卡片 | 详情概要关系图 |
| `xw_alert` | 一条重点预警或跟踪节点 | 详情概要底部预警 |
| `xw_panorama_node` | 全景视图中的一个节点 | 详情全景视图、群体视图 |
| `xw_panorama_edge` | 全景视图中的一条流向边 | 详情全景视图 |
| `xw_panorama_group` | 群体视图中的一个图例分组 | 详情群体视图 |
| `xw_element_item` | 要素关系清单中的一行 | 详情要素关系清单 |
| `xw_evidence` | 一条素材或一条报告引用 | 清单证据链接、摘要引用 |
| `xw_sankey_node` | 桑基图节点：阶段节点或事件节点 | 桑基图 |
| `xw_sankey_edge` | 桑基图承接边 | 桑基图 |
| `xw_entity` | 一个组织或人员在本事件中的档案 | 组织人员清单、关系图节点 |
| `xw_relation` | 一条实体关系 | 关系图 |
| `xw_direction` | 一个九方向分析结果 | 总体摘要 |
| `xw_handle` | 一张调查卡 | 总体摘要、抓手清单 |
| `xw_pending` | 一条待核查问题 | 摘要中的缺口、后续调查 |

公共字段每个索引都要有：

| 字段 | 类型 | 说明 |
|---|---|---|
| `event_id` | keyword | 事件简称，如 `AI_OVERWATCH` |
| `task_id` | keyword | 上游任务号；业务表从 `xw_03_task` 盖章 |
| `title` | text + keyword | 上游任务标题（与 `display_title` 分开） |
| `keyword_list` | keyword 数组 | 上游关键词 |
| `entity_disambiguation` | object | 上游消歧结构，原样透传 |
| `run_id` | keyword | 分析批次，建议 `事件简称_核查日期_序号` |
| `is_current` | boolean | 是否当前有效批次 |
| `check_date` | date | 核查日期 |
| `ingest_time` | date | 入库时间 |

文档 `_id` 建议：`{event_id}_{run_id}_{业务编号}`。例如 `AI_OVERWATCH_20261210_01_R31`。

## 三、各索引字段

### 1. `xw_run`

| 字段 | 类型 | 说明 |
|---|---|---|
| `event_name` | text + keyword | 事件名称 |
| `material_source` | keyword | `02归集` / `公开检索` / `两者并用` |
| `search_enabled` | boolean | 本轮是否网上扩搜 |
| `material_count` | integer | 素材条数 |
| `report_path` | keyword | 专题研判报告路径 |
| `handoff_path` | keyword | 交接 04 路径 |
| `status` | keyword | `分析完成` / `已入库` / `入库失败` |

### 2. `xw_event_hermes`

事件列表页字段已确认，见 `文档\ES表字段设计.md` 第 1 步。列表展示用 `display_title`、`direction_tags`、`event_level`、`list_date` 和嵌套字段 `stage_cards`。点击阶段卡片后的弹层不写入本索引，见同文档第 2 步 `xw_stage_item`。详情概要头和六阶段长文见同文档第 3 步，字段包括 `overview_headline`、`stage_overviews` 等。

总体摘要不要只存一整段 Markdown。04 要按阶段、方向、抓手聚合，所以摘要原料拆开存。

| 字段 | 类型 | 04 用途 |
|---|---|---|
| `event_name` | text + keyword | 标题 |
| `topic_types` | keyword | 议题类型 |
| `core_claim` | text | 核心主张 |
| `china_related_targets` | keyword | 涉华对象 |
| `time_start` | date | 时间范围起点 |
| `time_end` | date | 当前节点 |
| `stage_summaries` | nested | 六阶段摘要。每项含 `stage`、`what_happened`、`actors_actions`、`handoff`、`handles`、`stage_output` |
| `direction_count` | integer | 方向数 |
| `handle_count` | integer | 调查卡数 |
| `verified_relation_count` | integer | 已核验关系数 |
| `pending_relation_count` | integer | 待核实关系数 |
| `six_results` | nested | 六类成果摘要：人员及组织档案、关联关系、资金及利益链条、数据及证据溯源、法律及政策风险档案、政策演化及影响链 |
| `report_text` | text | 专题研判报告全文，供检索 |
| `summary_text` | text | 04 生成后的总体摘要，可回写 |

`stage_summaries.stage` 取值：热点、源头、法案、承接、境外影响、国内影响。

### 3. `xw_stage_item`

六阶段卡片弹层字段已确认，见 `文档\ES表字段设计.md` 第 2 步。一条文档是弹层中的一条时间线节点，按 `event_id + stage_code + is_current` 查询。

### 4. `xw_overview_node`

详情概要关系图字段已确认，见 `文档\ES表字段设计.md` 第 3 步。一条文档是五列看板中的一张卡片，按 `event_id + is_current` 查询。

### 5. `xw_alert`

详情概要预警字段已确认，见 `文档\ES表字段设计.md` 第 3 步。一条文档是一条重点预警或跟踪节点，按 `event_id + is_current` 查询。

### 6. `xw_panorama_node`

全景视图节点字段已确认，见 `文档\ES表字段设计.md` 第 4 步。一条文档是图上的一个节点，按 `event_id + is_current` 查询。群体视图使用节点上的 `group_code`、`in_group`、`is_backbone`。

### 7. `xw_panorama_edge`

全景视图边字段已确认，见 `文档\ES表字段设计.md` 第 4 步。一条文档是图上的一条流向，按 `event_id + is_current` 查询。

### 8. `xw_panorama_group`

群体视图分组字段已确认，见 `文档\ES表字段设计.md` 第 4 步。一条文档是一个图例分组，按 `event_id + is_current` 查询。

### 9. `xw_element_item`

要素关系清单字段已确认，见 `文档\ES表字段设计.md` 第 5 步。一条文档是清单中的一行，按 `event_id + is_current` 查询，方向筛选使用 `direction_tags`。

### 10. `xw_evidence`

| 字段 | 类型 | 说明 |
|---|---|---|
| `material_id` | keyword | `mat_001` |
| `cite_no` | integer | 报告引用号，`[1]` 对应 1 |
| `title` | text + keyword | 标题 |
| `stage` | keyword | 02 阶段标签 |
| `direction_id` | keyword | 02 交付中的方向名，如 `互联网工作` |
| `publish_date` | date | 发布时间 |
| `source_org` | keyword | 来源机构 |
| `source_url` | keyword | 来源链接 |
| `material_nature` | keyword | 法案提出文本、公司自述、媒体报道等 |
| `excerpt` | text | 摘录 |
| `entity_ids` | keyword | 涉及实体 |
| `reliability` | keyword | 高 / 中 / 低，可空 |

### 11. `xw_sankey_node`

桑基图既要阶段，也要事件节点。当前交接 04 只有 6 个阶段节点，入库时至少先落这 6 个；事件节点可从六阶段「发生了什么」补。

| 字段 | 类型 | 说明 |
|---|---|---|
| `node_id` | keyword | `N1` 或事件节点编号 |
| `node_type` | keyword | `stage` / `event` |
| `name` | text + keyword | 节点名称 |
| `stage` | keyword | 所属阶段 |
| `time_start` | date | 开始时间，阶段节点可填区间起点 |
| `time_end` | date | 结束时间 |
| `time_text` | keyword | 原文时间，保留「2025-12-18 至 2026-12-08」 |
| `fact_summary` | text | 事实要点 |
| `evidence_ids` | keyword | `mat_001` |
| `evidence_urls` | keyword | 证据链接 |

### 12. `xw_sankey_edge`

| 字段 | 类型 | 说明 |
|---|---|---|
| `edge_id` | keyword | `E1` |
| `from_node_id` | keyword | 起点 |
| `to_node_id` | keyword | 终点 |
| `from_stage` | keyword | 起点阶段 |
| `to_stage` | keyword | 终点阶段 |
| `content` | text | 承接内容 |
| `claim_type` | keyword | `事实` / `推测` / `无法确认` |
| `evidence_ids` | keyword | 证据编号 |
| `line_style` | keyword | `solid` / `dashed`，对应交接 04 作图建议 |
| `draw_note` | text | 作图说明，如「不标注起草」 |
| `graph_visible` | boolean | 无法确认的边默认 `false` |

### 13. `xw_entity`

组织人员清单直接读这个索引。

| 字段 | 类型 | 说明 |
|---|---|---|
| `entity_id` | keyword | `P01` / `O01` / 未入名录 `U01` |
| `entity_type` | keyword | `person` / `org` |
| `name` | text + keyword | 标准名 |
| `aliases` | keyword | 别名 |
| `in_roster` | boolean | 是否在 02 实体名录 |
| `public_identity` | text | 公开身份或角色 |
| `title` | text | 正式职务；组织不适用可空 |
| `career` | text | 任职经历 |
| `org_background` | text | 组织背景 |
| `cooperations` | text | 合作关系 |
| `controversies` | text | 历史争议，没有则写无法确认 |
| `event_role` | text | 本事件角色 |
| `stages` | keyword | 所属阶段，可多值 |
| `behaviors` | nested | 可核验行为。每项含 `time`、`action`、`evidence_ids` |
| `evidence_ids` | keyword | 证据编号 |
| `evidence_urls` | keyword | 证据链接 |
| `roster_gap_reason` | text | 未入名录原因 |

### 14. `xw_relation`

关系图直接读这个索引。节点用 `xw_entity`，边用本索引。

| 字段 | 类型 | 说明 |
|---|---|---|
| `relation_id` | keyword | `R01` |
| `from_entity_id` | keyword | 主体 ID，未入名录用 `U` 编号 |
| `from_name` | text + keyword | 主体名称 |
| `relation_type` | keyword | 任职、隶属、发布、引用、提出法案等 |
| `to_entity_id` | keyword | 对象 ID。对象若是法案、报告、听证，可空，改存 `to_name` |
| `to_name` | text + keyword | 对象名称 |
| `direction_text` | keyword | 原文方向，如 `马斯特→H.R.6875` |
| `time_text` | keyword | 原文时间 |
| `time_start` | date | 能解析则填，不能解析则空 |
| `time_unknown` | boolean | 时间无法确认时为 true |
| `evidence_ids` | keyword | 证据编号 |
| `evidence_urls` | keyword | 证据链接 |
| `verify_status` | keyword | `已核验` / `待核实` |
| `verify_class` | keyword | `官方或原始材料` / `自述或表态` / `待核实` |
| `material_nature` | keyword | 材料性质 |
| `claim_mark` | keyword | `已证实关联` 等 |
| `graph_visible` | boolean | 已核验为 true，待核实为 false |
| `graph_label` | keyword | 04 作图标签：`官方` / `自述` / `表态` / `待核实` |
| `note` | text | 核验说明 |

关系图查询口径：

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

### 15. `xw_direction`

| 字段 | 类型 | 说明 |
|---|---|---|
| `direction_id` | keyword | 02 方向名 |
| `direction_name` | keyword | 方向名称 |
| `is_placeholder` | boolean | 是否测试占位 |
| `material_ids` | keyword | 覆盖素材 |
| `orgs` | nested | 组织及角色 |
| `people` | nested | 公开人员及行为；无具名人员时 `people_missing=true` |
| `people_missing` | boolean | 素材未给出具名人员 |
| `actions` | nested | 事件行为 |
| `stage_meaning` | text | 阶段意义 |
| `evidence_status` | text | 证据状态 |
| `stages` | keyword | 对应阶段 |

### 16. `xw_handle`

| 字段 | 类型 | 说明 |
|---|---|---|
| `handle_id` | keyword | `01` |
| `handle_name` | text + keyword | 抓手名称 |
| `stage` | keyword | 所属阶段 |
| `category_l1` | keyword | 一级分类 |
| `category_l2` | keyword | 二级方向，十六专项之一 |
| `core_object` | text | 核心对象 |
| `related_objects` | text | 关联对象 |
| `question` | text | 调查问题 |
| `evidence_ids` | keyword | 证据来源 |
| `reliability` | keyword | 高 / 中 / 低 |
| `confirmed_facts` | text | 已确认事实 |
| `relations` | text | 关联关系 |
| `open_questions` | text | 待核查问题 |
| `conclusion` | text | 研判结论 |
| `next_handles` | text | 后续抓手 |
| `status` | keyword | 未启动 / 调查中 / 部分确认 / 已确认 / 无法核实 |

### 17. `xw_pending`

| 字段 | 类型 | 说明 |
|---|---|---|
| `pending_id` | keyword | `W01` |
| `title` | text | 待核查事项 |
| `detail` | text | 说明 |
| `related_relation_ids` | keyword | 关联关系编号，可空 |
| `related_entity_ids` | keyword | 关联主体 |
| `graph_visible` | boolean | 固定 false |
| `status` | keyword | 待核查 / 无法确认 |

## 四、04 怎么取数

| 04 Agent | 读取索引 | 过滤条件 |
|---|---|---|
| 桑基图生成 | `xw_sankey_node`、`xw_sankey_edge` | 当前批次；边默认 `graph_visible=true`，虚线边看 `line_style` |
| 组织人员清单 | `xw_entity`、`xw_evidence` | 当前批次；清单含未入名录主体，但 `in_roster` 分开 |
| 关系图生成 | `xw_entity`、`xw_relation` | 当前批次且 `graph_visible=true`；自述/表态保留标签 |
| 总体摘要生成 | `xw_event_hermes`、`xw_direction`、`xw_handle`、`xw_pending`，并汇总前三类计数 | 当前批次 |

## 五、入库顺序

1. HTTP 下发前写 `xw_03_task`（`_id=task_id`），再调 Hermes。
2. 写 `xw_run`，`is_current=false`。（尚未落地）
3. 写入证据、实体、关系、桑基节点和边、方向、调查卡、待核查问题。（尚未落地）
4. 写 `xw_event_hermes`。文档 `_id` 用 `{event_id}_{run_id}`。按 `task_id` 盖章。
5. 写 `xw_stage_item`。文档 `_id` 用 `{event_id}_{run_id}_{item_id}`。按 `task_id` 盖章。
6. 写 `xw_overview_node`。文档 `_id` 用 `{event_id}_{run_id}_{node_id}`。按 `task_id` 盖章。
7. 写 `xw_alert`。文档 `_id` 用 `{event_id}_{run_id}_{alert_id}`。按 `task_id` 盖章。
8. 写 `xw_element_item`。文档 `_id` 用 `{event_id}_{run_id}_{element_id}`。按 `task_id` 盖章。
9. 同一 `event_id` 的旧批次改成 `is_current=false`，新批次改成 `true`。
10. 失败则整批不切换当前标记，避免 04 读到一半新一半旧。

## 六、先不要这样存

- 不要只存 `交接04.md`、`专题研判报告.md` 两份全文。04 无法稳定拆节点和边。
- 不要把待核实关系直接丢掉。后续核查还要用，只是默认不入图。
- 不要把公司自述和官方原文存成同一种 `verify_class`。
- 不要用一个人名当实体主键。同名、别名以 02 的实体 ID 为准。
- 不要在 03 分析过程中边写边改 ES。先落文件，质检通过后再入库。
