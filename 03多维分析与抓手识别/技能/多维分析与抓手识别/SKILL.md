---
name: 多维分析与抓手识别
description: "03总入口。确认事件后完成六阶段、九方向、抓手分析，按《字段说明.docx》组装事件列表 JSON、按《数据示例全景图.docx》组装全景图 JSON、按《xw业务方向聚合.docx》组装方向聚合 JSON、按《关系图字段.docx》组装关系图 JSON、按《清单.docx》组装实体清单 JSON、按《xw概要页.docx》组装概要页 JSON，分别写入 Elasticsearch xw_event_list、xw_event_graph、xw_event_direction、xw_event_relation、xw_entity_list、xw_summary_info。不写 md、不写入库.json、不做交接04。"
version: 3.3.1
author: xw-hemres
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [xw, 03, 六阶段, 抓手]
    related_skills: [六阶段分析, 九方向分析, 抓手分析, xw-03-output-qa]
---

# 03 · 多维分析与抓手识别

**任务**：围绕一个具体事件，完成六阶段、九方向、抓手识别，按《字段说明.docx》组装一份事件列表 JSON（事件 → 6 个阶段 → 元素），再按《数据示例全景图.docx》组装一份全景图 JSON（实体节点 + 多对多关系），按《xw业务方向聚合.docx》组装一份业务方向聚合 JSON，按《关系图字段.docx》组装一份关系图 JSON（nodes + edges），按《清单.docx》组装一份实体清单 JSON（6 个阶段 → 要素条目），按《xw概要页.docx》组装一份概要页 JSON（总体判断、指标卡、六阶段概要、五列关系图、预警），质检通过后分别写入 Elasticsearch 索引 `xw_event_list`、`xw_event_graph`、`xw_event_direction`、`xw_event_relation`、`xw_entity_list`、`xw_summary_info`（各一个任务一条文档），六者都入库才算完成。

**正式产出只认 ES**。禁止写入：
- `输出\{事件简称}\` 下的任何 `.md`（含步骤0、六阶段、九方向、抓手、专题研判报告、交接04、调查卡、扩搜记录）
- `输出\{事件简称}\入库.json`
- 任何给 04 的交接材料文件

临时 JSON 可放系统临时目录或 Hermes scratch，仅供 `--payload` 传给入库脚本；入库成功后删除。不要把临时文件当成交付物。

本技能是总入口。具体分析交给：
- 六阶段：技能「六阶段分析」
- 九方向：技能「九方向分析」
- 抓手：技能「抓手分析」
- 产出质检：技能「xw-03-output-qa」

启动后先阅读 `references/流程.md`、`references/扩搜规则.md` 和 `references/02交付读取.md`。入库前阅读 `references/入库载荷.md`。不再阅读报告模板、不再写专题研判报告、不再写交接04。

## 铁律

- 全程简体中文。
- 从事件切入，不从人物名单开始。
- 分析时区分事实、线索、推测、预测；写进 `insight`、`content` 时用措辞体现（如「据02素材」「推测」「尚无法确认」），不要另加标注字段。
- 时间重合、人员交集、资金往来，不能直接写成因果、秘密协调或利益输送。
- 行政规则和立法倡议分开写。委员会推进不是全院通过。提案人公开宣布纳入，不等于已经成法。
- 本案直接行动、历史对照案例、未来情景，三类材料分开写。
- 禁止编造链接、页码、票数、金额和人物职务。找不到就写「无法确认」。
- **禁止写输出目录 md / 入库.json / 交接04。** 分析结论直接进入本轮事件列表 JSON。
- 只有步骤 5 质检 PASS 后，才执行步骤 6 入库。质检 FAIL 时先改正 JSON 并重跑质检，不得入库。
- 扩搜按 `references/扩搜规则.md` 执行。默认禁止联网搜索，只根据 02 交付分析；02 没有的内容写「无法确认」。不得调用 `web_search`、`web_extract`、Firecrawl MCP、浏览器或 curl 打开网页。只有用户明确说「开启网上扩搜」时，才按扩搜规则补搜。
- 每步以「步骤X：…」呈现，不可跳步。
- 字段要短：`title`、`insight`、`action` 用短句；`content` 写可核对的事实、数据与判断，不要把长篇报告塞进 ES。
- 02 素材里已经出现的人数、签名数、案号、法案号、条款号、表决比分，必须写入对应 `content`、方向行「动作/内容」和概要段落。素材没有的数字不得编造。
- 组织自己公布的数字和说法，写成「组织称」或「组织自述」。签署记录、司法文书、资金是否用于本次行动，材料没有核实时写「尚未核实」或「未证明」。
- 法案按提出、委员会审议、全院通过、呈交、签署分开写。委员会推进不是全院通过。呈交不是已签署。未见签署记录时写尚未核实签署成法。
- 同期发生、议题不同的境外活动可以收录，正文写明同期表达，不写成联合指挥或统一组织。
- 实体清单一个主体一次动作一行。关联组织、家属、评论员单独成行，不并进另一主体的 `content`。清单 `url` 有主页或原文链接就写该链接，确实没有才写 `#`，不得留空字符串，不得编造。
- 方向行「抓手情况」写已证实什么、未证实什么。`原文.source_id` 优先写本轮 02 交付中的 URL，没有 URL 才写脚注号。`direction_star` 和行星级按该方向证据强弱打 1–5，不要各方向统一给同一个分。
- 关系图把人员、组织、法案、事件、议题分开建节点。历史对照单独成边，不写成本案直接因果。法案修订、全院通过、呈交等状态变化，允许 `source` 与 `target` 同为该法案节点。
- 概要页 `verdict.detail` 和段落 `text` 用【事实】，有推测再写【推测】。`overview.currentNode` 写现状；材料不能证明统一指挥或直接组织关系时，把这一点写进去。

## 执行流程

| 步骤 | 动作 | 产出 |
|------|------|------|
| 0 | 确认事件、素材来源、扩搜开关、task_id | 对话中的步骤0结论（不落盘） |
| 1 | 执行技能「六阶段分析」 | 6 个阶段的 `title`、`actor_name`、`actor_type`、`action`、`time`、`importance`、`tags` 与 elements |
| 2 | 执行技能「九方向分析」 | 给每个元素定单个 `dir`；业务方向聚合 `directions`（`brief` 与 `rows`） |
| 3 | 执行技能「抓手分析」 | 各阶段 `insight`（关键抓手）、事件 `title`、`importance` 与总体研判 `verdict`；全景图 `nodes`、`relations`；关系图 `nodes`、`edges` |
| 4 | 组装事件列表、全景图、业务方向聚合、关系图、实体清单、概要页六份 JSON | 六个临时 `--payload` 文件 |
| 5 | 执行技能「xw-03-output-qa」校验 | 质检必须 PASS |
| 6 | 带 `--payload` 与 `--task-id` 分别入库 | Elasticsearch `xw_event_list`、`xw_event_graph`、`xw_event_direction`、`xw_event_relation`、`xw_entity_list` |

默认扩搜关闭。只有用户明确开启网上扩搜时，步骤 0 到步骤 3 才允许按扩搜规则补搜；扩搜结果记在对话/临时结构里，不写 `扩搜记录.md`。步骤 4、5、6 不再新搜。

素材目录仍为：`D:\AiProject\xw-hemres\03多维分析与抓手识别\素材\{事件简称}\`  
不再依赖输出目录作为正式交付路径。

## 步骤 0

确认：

1. 事件名称、时间、核心主张、涉华对象。
2. 素材来源：读取 `素材\{事件简称}\02交付.json`。按 `references/02交付读取.md` 读取 `bill`、`classification`、`current_hotspot`、`six_stage_dissection`、`aggregated_materials`。先跑：

```text
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\技能\xw\xw-03-output-qa\scripts\load_02.py" "D:\AiProject\xw-hemres\03多维分析与抓手识别\素材\{事件简称}"
```

把打印要点记入步骤0结论。默认扩搜关闭。该目录没有 02 交付且扩搜关闭时，停止分析。不要再读 `事件.json`、`实体.json`、`方向.json`、`素材.json`。
3. 确认本轮 `task_id`（用户或接口给出）。后续所有 ingest 必须带同一 `--task-id`。
4. 在对话中给出步骤0结论（不写 `步骤0.md`）：

```
[步骤0结论]
事件名称:
事件简称:
时间范围:
核心主张:
涉华对象:
素材来源: 02归集|公开检索|两者并用
扩搜开关: 关闭
扩搜额度: 0
task_id:
```

## 步骤 1 至步骤 3

分别加载并执行「六阶段分析」「九方向分析」「抓手分析」。各子技能结论写入本轮事件列表 JSON 对应字段，禁止写 md。必须用 `execute_code` 在临时目录维护一个逐步完善的 dict，并定期 `json.dump`；对话里只写步骤结论摘要，禁止把大段分析或整份 JSON 贴进对话。

Hermes 可能压缩或裁剪旧工具输出。压缩前后都以临时 JSON 文件为准：需要细节时 `json.load` 回读该文件，不要依赖对话历史里的旧正文。

## 步骤 4

阅读 `references/入库载荷.md` 和 `入库脚本\入库载荷说明.md`。用 `execute_code` 组装完整事件列表 dict，`json.dump` 写到临时文件（例如 `%TEMP%\xw03_{事件简称}_payload.json`），再 `json.load` 回读。

- 结构固定：事件对象 → 6 个 `stages` → 各阶段 `elements`。
- **只写《字段说明.docx》列出的字段，外加事件总体研判 `verdict`（`status`、`detail`）**，不写 `event_id`、`task_id`、证据编号、事实/推测标注等额外字段。
- 各级 `elements_count`、`element_types`、`directions` 用代码从 elements 计算后写入。
- `add_date` 是入库日期，由入库脚本自动填当天，可以不写。元素 `type` 写事件动作；阶段和元素 `time` 可写日期、年月、年份、区间或「长期」。元素 `dir` 取 02 方向名单，「外媒」与「媒体」互认。
- 不写 `task_id`、`task_title`、`keyword_list`、`entity_disambiguation`，这 4 个字段由入库脚本按 `--task-id` 从任务头盖章。
- 禁止复用旧 `入库.json`，禁止解析旧 md，禁止编造。

全景图 JSON 写到另一个临时文件（例如 `%TEMP%\xw03_{事件简称}_graph.json`），字段见 `入库脚本\入库载荷说明.md` 的「全景图 JSON」：

- 只写 `title`、`nodes`、`relations`；`fields`、`relationFields` 由入库脚本填写；不写任务头 4 个字段。
- 节点单实体一节点，`id` 唯一；`directions` 只取 02 方向名单；每个节点至少 1 条 `evidence`。
- 关系 `from`/`to` 必须是已有节点 id；`state` 取 6 个阶段名；`tag` 写本条关系的性质用语，如媒体报道、立法程序；不要留孤立节点。
- 节点和关系与事件列表的阶段、元素保持一致，不得新增素材里没有的主体或关系。

业务方向聚合 JSON 写到第三个临时文件（例如 `%TEMP%\xw03_{事件简称}_directions.json`），字段见 `入库脚本\入库载荷说明.md` 的「业务方向聚合 JSON」：

- 顶层只写 `directions`；不写任务头 4 个字段。
- `direction_name` 只取 02 方向名单，`direction_id` 从 1 连续编号，顺序与事件列表 `directions` 一致（用代码按事件列表 `directions` 排序后再编号），事件列表里没有的方向排在最后。事件列表必须先于方向聚合入库，入库脚本会读它核对顺序。
- `brief` 写方向整体研判，可以按体例写，也可以写成事实段落。
- `rows` 的 `要素` 写具体事项名；`时间` 只写一个 `YYYY-MM-DD` 或 `YYYY-MM`；`原文.source_id` 优先写本轮 02 交付中的 URL，没有 URL 才写脚注号，不要写 `mat_` 编号。`抓手情况` 写已证实什么、未证实什么。`direction_star` 和行星级按证据强弱打分，不要各方向统一给同一个分。
- 行里的主体、动作要和事件列表、全景图对得上，不得新增素材里没有的内容。

关系图 JSON 写到第四个临时文件（例如 `%TEMP%\xw03_{事件简称}_relation.json`），字段见 `入库脚本\入库载荷说明.md` 的「关系图 JSON」：

- 顶层只写 `nodes`、`edges`；不写任务头 4 个字段。
- 节点 `id` 用 `N001` 起连续编号，边 `id` 用 `E001` 起连续编号，均不重复。
- 节点 8 个字段都必填：`id`、`type`、`name`、`desc`、`country`、`directions`、`url`、`group`。`type` 只取 9 类节点类型；`directions` 取 02 方向名单，背景节点允许空数组；`group` 始终写数组，取业务分组（含执行、影响、数据提供、反对），只有 1 个分组也写 `["提案"]`，兼多角色时多个值都放进数组，背景节点允许空数组；`url` 主页优先，没有主页写原文/文章链接，确实没有写空字符串，不得编造。
- 边 6 个字段都必填：`id`、`source`、`target`、`type`、`label`、`date`。`source`/`target` 必须是已有节点 id；`type` 只取 15 类关系类型；`label` 一句话写清谁对谁做了什么；`date` 写 `YYYY-MM-DD`，不明确时只写到月 `YYYY-MM`、只写年 `YYYY` 或写「待核」。人员、组织、法案、事件、议题分开建节点。历史对照单独成边。法案修订、全院通过、呈交等状态变化，允许 `source` 与 `target` 同为该法案节点。
- 节点和边与事件列表、全景图保持一致，不得新增素材里没有的主体或关系。

实体清单 JSON 写到第五个临时文件（例如 `%TEMP%\xw03_{事件简称}_entities.json`），字段见 `入库脚本\入库载荷说明.md` 的「实体清单 JSON」：

- 顶层只写 `stages`；不写任务头 4 个字段。
- 阶段固定 6 个，顺序和 key 按《清单.docx》：`source` 源头、`hotspot` 热点、`bill` 法案、`carry` 承接、`overseas` 境外影响、`domestic` 国内影响。注意和事件列表不同：源头在热点之前，承接的 key 是 `carry`。
- 每条要素 9 个字段都必填：`time`、`type`（5 类要素之一）、`name`、`actor_type`、`action`、`content`、`dir`（取 02 方向名单；「外媒」与「媒体」互认）、`star`（1–5）、`url`（有主页或原文链接就写该链接，确实没有才写 `#`，不得留空字符串）。
- 一个主体一次动作一行。关联组织、家属、评论员单独成行，不并进另一主体的 `content`。
- `content` 只写一句话，说清做了什么、涉及什么、到什么程度。素材里已有的人数、签名数、案号、法案号必须写入。不带【事实】【推测】【无法确认】等标签，不写「注：」「据02」「日期取自URL」「时间按…标注」这类过程说明。组织自述写「组织称」。不确定的部分用「尚未确认」「尚未核实」「未证明」「未见」等措辞写进同一句。
- `star` 按这个主体本身的证据强弱逐条打分，不得照抄阶段 `importance`，也不要一个阶段统一给一个分：5＝一手材料证实，且是本事件的核心推动者；4＝有直接材料证实其动作；3＝有材料，但职务、内容等关键信息缺失；2＝只有单一或间接来源；1＝只是关联线索，待核实。
- `time` 写事件本身发生的时间：`YYYY-MM-DD`；只知道月份写 `YYYY-MM`，只知道年份写 `YYYY`。禁止用素材收录月、任务下发月、入库日期顶替。连大致年份都确认不了的条目不写进清单。
- `action` 写 2–6 字的短动作词，如演讲、主办、提案、联署、报道、接收转交、出席作证、引用、提及、案例分析、立法建议、举行听证、议题关联、政策关联、影响待观察、影响待核实、关系待核实、调研、数据提供。不要把动作对象写进 `action`（不写「提出H.R.6875」，写「提案」），对象放进 `content`。
- 要素与事件列表对得上。实体清单 `type` 仍用 5 类，事件列表 `type` 记事件动作，不得新增素材里没有的内容。

概要页 JSON 写到第六个临时文件（例如 `%TEMP%\xw03_{事件简称}_summary.json`），字段和六阶段写作模板见 `入库脚本\入库载荷说明.md` 的「概要页 JSON」：

- 顶层只写 `bill`、`title`、`verdict`、`metrics`、`overview`、`relationGraph`、`alerts`；不写任务头 4 个字段。`verdict` 与事件列表的 `verdict` 保持一致。
- `metrics` 按本事件生成，至少 1 条，`label` 不重复；`risk` 只取 `info`、`mid`、`high`。
- `overview.header` 6 个字段都写；`importance` 只取 高 / 中 / 低；`starCount` 写成「N星」。
- `overview.paragraphs` 固定 6 段，依次为热点、源头、法案、承接、境外影响、国内影响，每段第一个 tag 的 `type`/`label` 依次是 `hotspot`/热点、`source`/源头、`bill`/法案、`carry`/承接、`overseas`/境外影响、`domestic`/国内影响。`text` 按模板写【事实】段（有推测再写【推测】）；素材里已有的人数、签名数、案号、法案号写入【事实】段。模板中的【抓手】条目写进 `grip`，没有抓手可以不写 `grip`。`highlights` 的 `type` 只取 `name`（人名/法案名）或 `risk`（风险点），没有可写空数组。
- `overview.currentNode` 写现状、抓手和下一步观察点。材料不能证明统一指挥或直接组织关系时，把这一点写进去。
- `relationGraph.columns` 固定 5 列：`col1` 节点 `type`=actor、`col2` key、`col3` target、`col4` impact、`col5` impact。表头按本事件写。节点 6 个字段都写；`time` 每段为 `YYYY-MM-DD`、`YYYY-MM`、`YYYY`、至区间或「预测」，多个用 / 分隔。`legend` 对 actor、key、target、impact 各写一条。
- `alerts` 至少 1 条：`level` 为 critical 时 `badge` 写「紧急」或「重点」，warning 写「关注」，info 写「持续」或「预测」。
- 节点、段落、预警与事件列表、全景图对得上，不得新增素材里没有的主体或事实。

## 步骤 5

对六个临时 JSON 一起跑质检：

```text
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\技能\xw\xw-03-output-qa\scripts\verify_output.py" --payload {临时载荷路径} --graph {临时全景图路径} --directions {临时方向聚合路径} --relation {临时关系图路径} --entity {临时实体清单路径} --summary {临时概要页路径} --material "D:\AiProject\xw-hemres\03多维分析与抓手识别\素材\{事件简称}"
```

扩搜开启时再加 `--search-on`。打印 `RESULT: PASS` 才能进入步骤 6。FAIL 时按提示改 JSON 后重跑。

## 步骤 6

只在质检 PASS 后执行，六个索引各入库一次：

```text
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_event_list\xw_event_list.py" ingest {事件简称} --task-id {task_id} --payload {临时载荷路径}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_event_list\xw_event_list.py" get --task-id {task_id}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_event_graph\xw_event_graph.py" ingest {事件简称} --task-id {task_id} --payload {临时全景图路径}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_event_graph\xw_event_graph.py" get --task-id {task_id}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_event_direction\xw_event_direction.py" ingest {事件简称} --task-id {task_id} --payload {临时方向聚合路径}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_event_direction\xw_event_direction.py" get --task-id {task_id}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_event_relation\xw_event_relation.py" ingest {事件简称} --task-id {task_id} --payload {临时关系图路径}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_event_relation\xw_event_relation.py" get --task-id {task_id}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_entity_list\xw_entity_list.py" ingest {事件简称} --task-id {task_id} --payload {临时实体清单路径}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_entity_list\xw_entity_list.py" get --task-id {task_id}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_summary_info\xw_summary_info.py" ingest {事件简称} --task-id {task_id} --payload {临时概要页路径}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_summary_info\xw_summary_info.py" get --task-id {task_id}
```

六个脚本都必须打印「已入库」才算完成。入库失败时按报错改 JSON、重跑质检再入库，不得报已完成。**禁止**执行 `create`、`create --recreate`、删除索引或清空表。mapping 类型冲突时停止入库，把报错留给运维，不得自行重建。**不要再调用** `xw_event_hermes`、`xw_stage_item`、`xw_overview_node`、`xw_alert`、`xw_element_item`、`xw_panorama` 等旧入库脚本。成功后删除临时文件。完成汇报写明：质检结果、六个索引是否已入库、阶段数与元素数、全景图节点数与关系数、方向数与要素行数、关系图节点数与边数、实体清单要素数、概要页关系图节点数与预警数；不要声称写了 md 或交接04。

