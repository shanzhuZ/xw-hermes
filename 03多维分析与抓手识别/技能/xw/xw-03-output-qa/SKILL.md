---
name: xw-03-output-qa
description: "03 事件列表、全景图、业务方向聚合、关系图、实体清单、概要页六份 JSON 质检。严格按《字段说明.docx》校验临时 JSON 的字段、类型、汇总一致性与 02 素材对账，不检查 md。"
version: 3.2.1
author: xw-hemres
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [xw, 03, 质检, 自检]
    related_skills: [多维分析与抓手识别, 六阶段分析, 九方向分析, 抓手分析]
---

# 03 事件列表、全景图、业务方向聚合、关系图、实体清单、概要页 JSON 质检

## When to Use

- 已用 `execute_code` 组装好临时事件列表 JSON，准备入库前。
- 用户问「JSON 能不能入」「字段对不对」。

正式产出只认 ES `xw_event_list`。本技能**不检查**输出目录 md、`入库.json`、交接04、调查卡。总入口只在打印 `RESULT: PASS` 后才允许入库。

源路径：`03多维分析与抓手识别\技能\xw\xw-03-output-qa\`。改完后执行 `项目配置\应用配置.ps1` 同步到 `hermes-home`。

## 硬性规则

1. 只允许《字段说明.docx》列出的字段，外加事件 `verdict`（必填，只含 `status`、`detail` 两个非空字符串），多一个字段即 FAIL。
2. 阶段固定 6 个，key/name 顺序固定：hotspot 热点、source 源头、bill 法案、handoff 承接、overseas 境外影响、domestic 国内影响。
3. `importance` 为 1–5 整数。`add_date` 为 `YYYY-MM-DD`。阶段和元素 `time` 可为 `YYYY-MM-DD`、`YYYY-MM`、`YYYY`、用「至」连接的区间，或「长期」。
4. `add_date` 是入库日期，质检和入库都会自动填当天，模型可以不写；`task_id`、`task_title`、`keyword_list`、`entity_disambiguation` 由入库脚本从任务头盖章，模型 JSON 里写了即 FAIL。
5. 元素 `type` 写事件动作，非空即可；`dir` 取 02 方向名单，「外媒」与「媒体」互认。
6. 各级 `elements_count`、`element_types`、`directions` 必须与元素一致。
7. 临时 JSON 路径自定，不要依赖输出目录旧文件。
8. 全景图按《数据示例全景图.docx》：只允许文档字段；节点 `id` 唯一；`chinaDirect` 为 true/false，质检兼容字符串 `"true"` / `"false"`；节点 `directions` 取 02 方向名单，「外媒」与「媒体」互认；每个节点至少 1 条 `evidence`；关系两端为已有节点；`state` 取 6 个阶段名；`tag` 写非空关系性质用语；不得有孤立节点。`fields`、`relationFields` 由脚本填写。必须用 `--graph` 一起质检，缺了即 FAIL。
9. 业务方向聚合按《xw业务方向聚合.docx》：顶层只允许 `directions`；`direction_id` 从 1 连续且不重复；按 `direction_id` 排出的方向顺序与事件列表 `directions` 一致，事件列表里没有的方向只能排在最后，对账时「媒体」按「外媒」归一；`direction_name` 取 02 方向名单且不重复，「外媒」与「媒体」互认；`brief` 为非空短述或事实段落；`direction_star`、行 `星级` 为 1–5；`要素` 写具体事项名；`时间` 只写一个 `YYYY-MM-DD` 或 `YYYY-MM`；`原文` 只含 `text`、`source_id`，`source_id` 为脚注号或本轮 02 交付中的 URL，或由它们组成的数组。必须用 `--directions` 一起质检，缺了即 FAIL。
10. 关系图按《关系图字段.docx》：顶层只允许 `nodes`、`edges`；节点 8 个字段 `id`、`type`、`name`、`desc`、`country`、`directions`、`url`、`group` 全部必填；节点 `id` 不重复；`type` 取 9 类节点类型；`directions` 取 02 方向名单，「外媒」与「媒体」互认，背景节点允许空数组；`group` 始终是字符串数组，取值来自业务分组（含执行、影响、数据提供、反对），只有 1 个分组也必须写成 `["提案"]`，写成字符串即 FAIL，背景节点允许空数组；`url` 允许空字符串。边 6 个字段 `id`、`source`、`target`、`type`、`label`、`date` 全部必填；边 `id` 不重复；`source`/`target` 为已有节点 id；`type` 取 15 类关系类型；`date` 为 `YYYY-MM-DD`、`YYYY-MM`、`YYYY` 或「待核」。必须用 `--relation` 一起质检，缺了即 FAIL。
11. 实体清单按《清单.docx》：顶层只允许 `stages`；阶段固定 6 个，依次为 source 源头、hotspot 热点、bill 法案、carry 承接、overseas 境外影响、domestic 国内影响，阶段只含 `key`、`name`、`elements`；要素 9 个字段 `time`、`type`、`name`、`actor_type`、`action`、`content`、`dir`、`star`、`url` 全部必填；`time` 为 `YYYY-MM-DD`、`YYYY-MM` 或 `YYYY`；`type` 取 5 类要素；`dir` 取 02 方向名单，「外媒」与「媒体」互认；`star` 为 1–5 整数。必须用 `--entity` 一起质检，缺了即 FAIL。
12. 概要页按《xw概要页.docx》：顶层只允许 `bill`、`title`、`verdict`、`metrics`、`overview`、`relationGraph`、`alerts`；`verdict.detail` 含【事实】；`metrics` 至少 1 条且 `label` 不重复，`risk` 取 info/mid/high；`overview.header.importance` 取 高/中/低，`starCount` 为「N星」；`overview.paragraphs` 6 段，首个 tag 依次为 hotspot、source、bill、carry、overseas、domestic 且 label 对应，`text` 含【事实】，`highlights.type` 取 name/risk，`grip` 可选；`relationGraph.columns` 依次为 col1–col5，表头按本事件写非空标题，节点 `type` 与列对应（actor、key、target、impact、impact），节点 `time` 每段为日期/年月/年份/至区间/预测；`legend` 对 4 种节点类型各一条；`alerts` 至少 1 条，`level` 与 `badge` 对应（critical 紧急或重点、warning 关注、info 持续/预测）。必须用 `--summary` 一起质检，缺了即 FAIL。
13. 写法自查，脚本不因此 FAIL：素材已有的人数、签名数、案号、法案号写入正文；组织自述写「组织称」；未核实事项写「尚未核实」或「未证明」；清单一人一次动作一行，有链接就写 `url`；方向行星级按证据打分，`抓手情况` 写已证实和未证实，`source_id` 优先用 02 URL；关系图人员、组织、法案、事件、议题分开建节点，法案状态变化允许自环；概要 `currentNode` 在材料不能证明时写明未证明统一指挥。字段口径仍按上面 1–12 条。

## 自检脚本

```text
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\技能\xw\xw-03-output-qa\scripts\verify_output.py" --payload {临时载荷路径} --graph {临时全景图路径} --directions {临时方向聚合路径} --relation {临时关系图路径} --entity {临时实体清单路径} --summary {临时概要页路径} --material "D:\AiProject\xw-hemres\03多维分析与抓手识别\素材\{事件简称}"
```

扩搜开启时加 `--search-on`。

步骤0 素材计数仍可先跑：

```text
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\技能\xw\xw-03-output-qa\scripts\load_02.py" "D:\AiProject\xw-hemres\03多维分析与抓手识别\素材\{事件简称}"
```

校验规则与入库脚本共用 `入库脚本\公共\event_list_schema.py`、`event_graph_schema.py`、`event_direction_schema.py`、`event_relation_schema.py`、`entity_list_schema.py`、`summary_info_schema.py`。脚本只报错不自动改。

## 入库注意

只调用 `入库脚本\xw_event_list\xw_event_list.py ingest {事件简称} --task-id {task_id} --payload {临时载荷路径}` 与 `入库脚本\xw_event_graph\xw_event_graph.py ingest {事件简称} --task-id {task_id} --payload {临时全景图路径}`，以及 `入库脚本\xw_event_direction\xw_event_direction.py ingest {事件简称} --task-id {task_id} --payload {临时方向聚合路径}`、`入库脚本\xw_event_relation\xw_event_relation.py ingest {事件简称} --task-id {task_id} --payload {临时关系图路径}`、`入库脚本\xw_entity_list\xw_entity_list.py ingest {事件简称} --task-id {task_id} --payload {临时实体清单路径}`、`入库脚本\xw_summary_info\xw_summary_info.py ingest {事件简称} --task-id {task_id} --payload {临时概要页路径}`。入库时会再按同一规则校验一次。本机 `python` 若缺 `yaml`，改用已装 `requests`/`PyYAML` 的 Hermes venv。入库成功后删除临时文件。入库失败时只改 JSON 后重试 ingest。禁止执行 `create`、`create --recreate`、删除索引或清空表。
