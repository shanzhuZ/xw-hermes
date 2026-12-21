---
name: 多维分析与抓手识别
description: "03总入口。确认事件后完成六阶段、九方向、抓手分析，组装入库载荷并直写 Elasticsearch。不写 md、不写入库.json、不做交接04。"
version: 2.0.0
author: xw-hemres
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [xw, 03, 六阶段, 抓手]
    related_skills: [六阶段分析, 九方向分析, 抓手分析, xw-03-output-qa]
---

# 03 · 多维分析与抓手识别

**任务**：围绕一个具体事件，完成六阶段、九方向、抓手识别，组装本轮入库载荷，质检通过后直接写入 Elasticsearch 八张业务表（事件、弹层、关系图、预警、要素清单，以及全景视图的节点、边、分组）。

**正式产出只认 ES**。禁止写入：
- `输出\{事件简称}\` 下的任何 `.md`（含步骤0、六阶段、九方向、抓手、专题研判报告、交接04、调查卡、扩搜记录）
- `输出\{事件简称}\入库.json`
- 任何给 04 的交接材料文件

临时载荷可用系统临时目录或 Hermes scratch 的 JSON 文件，仅供 `--payload` 传给入库脚本；入库成功后删除。不要把临时文件当成交付物。

本技能是总入口。具体分析交给：
- 六阶段：技能「六阶段分析」
- 九方向：技能「九方向分析」
- 抓手：技能「抓手分析」
- 产出质检：技能「xw-03-output-qa」

启动后先阅读 `references/流程.md`、`references/扩搜规则.md` 和 `references/02交付读取.md`。入库前阅读 `references/入库载荷.md`。不再阅读报告模板、不再写专题研判报告、不再写交接04。

## 铁律

- 全程简体中文。
- 从事件切入，不从人物名单开始。
- 结论必须分开标记：【事实】【已证实关联】【线索】【待核查】【推测】【预测】【无法确认】【法律分析】。
- 时间重合、人员交集、资金往来，不能直接写成因果、秘密协调或利益输送。
- 行政规则和立法倡议分开写。委员会推进不是全院通过。提案人公开宣布纳入，不等于已经成法。
- 本案直接行动、历史对照案例、未来情景，三类材料分开写。
- 禁止编造链接、页码、票数、金额和人物职务。找不到就写「无法确认」。
- **禁止写输出目录 md / 入库.json / 交接04。** 分析结论直接进入本轮载荷字段。
- 只有步骤 5 质检 PASS 后，才执行步骤 6 入库。质检 FAIL 时先改正载荷并重跑质检，不得入库。
- 扩搜按 `references/扩搜规则.md` 执行。默认禁止联网搜索，只根据 02 交付分析；02 没有的内容写「无法确认」。不得调用 `web_search`、`web_extract`、Firecrawl MCP、浏览器或 curl 打开网页。只有用户明确说「开启网上扩搜」时，才按扩搜规则补搜。
- 每步以「步骤X：…」呈现，不可跳步。
- 字段要短：卡片摘要、节点内容、预警正文保持可核对的短句，不要把长篇报告塞进 ES。

## 执行流程

| 步骤 | 动作 | 产出 |
|------|------|------|
| 0 | 确认事件、素材来源、扩搜开关、task_id | 对话中的步骤0结论（不落盘） |
| 1 | 执行技能「六阶段分析」 | 写入载荷：`stage_summaries`、`six_results`、`stage_cards`、`stage_overviews`、`stage_items` |
| 2 | 执行技能「九方向分析」 | 写入载荷：方向相关字段、`overview_nodes` 等 |
| 3 | 执行技能「抓手分析」 | 写入载荷：`alerts`、`element_items`、`panorama_groups`、`panorama_nodes`、`panorama_edges`、关系计数等 |
| 4 | 组装完整入库载荷（临时 JSON） | 临时 `--payload` 文件 |
| 5 | 执行技能「xw-03-output-qa」校验载荷 | 质检必须 PASS |
| 6 | 带同一 `--payload` 与 `--task-id` 入库 | Elasticsearch 八张业务表 |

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

分别加载并执行「六阶段分析」「九方向分析」「抓手分析」。各子技能结论写入本轮载荷对应字段，禁止写 md。必须用 `execute_code` 在临时目录维护一个逐步完善的 dict，并定期 `json.dump`；对话里只写步骤结论摘要，禁止把大段分析或整份载荷贴进对话。

Hermes 可能压缩或裁剪旧工具输出。压缩前后都以临时载荷文件为准：需要细节时 `json.load` 回读该文件，不要依赖对话历史里的旧正文。

## 步骤 4

阅读 `references/入库载荷.md` 和 `入库脚本\入库载荷说明.md`。根据本轮已确认信息，用 `execute_code` 组装完整 dict，`json.dump` 写到临时文件（例如 `%TEMP%\xw03_{事件简称}_payload.json`），再 `json.load` 回读校验。

载荷必须覆盖：事件展示字段、六张 `stage_cards`、六条 `stage_overviews`、全部 `stage_items`、`overview_nodes`、`alerts`、`element_items`、`panorama_groups`、`panorama_nodes`、`panorama_edges`、`stage_summaries`、`six_results`。禁止复用旧 `入库.json`，禁止解析旧 md，禁止编造。没有正式值的字段保持空。正式字段只认临时载荷文件，不认对话摘要。

`task_id` / `title` / `keyword_list` / `entity_disambiguation` 不写入载荷；由 ingest `--task-id` 从 `xw_03_task` 盖章。

## 步骤 5

对临时载荷跑质检：

```text
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\技能\xw\xw-03-output-qa\scripts\verify_output.py" --payload {临时载荷路径} --material "D:\AiProject\xw-hemres\03多维分析与抓手识别\素材\{事件简称}"
```

扩搜开启时再加 `--search-on`。打印 `RESULT: PASS` 才能进入步骤 6。

## 步骤 6

只在质检 PASS 后执行。同一临时载荷路径用于全部 ingest：

```text
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_event_hermes\xw_event_hermes.py" ingest {事件简称} --task-id {task_id} --payload {临时载荷路径}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_event_hermes\xw_event_hermes.py" get {事件简称}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_stage_item\xw_stage_item.py" ingest {事件简称} --task-id {task_id} --payload {临时载荷路径}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_stage_item\xw_stage_item.py" list {事件简称}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_stage_item\xw_stage_item.py" get {事件简称} hotspot
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_overview_node\xw_overview_node.py" ingest {事件简称} --task-id {task_id} --payload {临时载荷路径}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_overview_node\xw_overview_node.py" list {事件简称}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_alert\xw_alert.py" ingest {事件简称} --task-id {task_id} --payload {临时载荷路径}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_alert\xw_alert.py" get {事件简称}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_element_item\xw_element_item.py" ingest {事件简称} --task-id {task_id} --payload {临时载荷路径}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_element_item\xw_element_item.py" list {事件简称}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_element_item\xw_element_item.py" get {事件简称}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_panorama\xw_panorama.py" ingest {事件简称} --task-id {task_id} --payload {临时载荷路径}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_panorama\xw_panorama.py" list {事件简称}
```

事件表必须先单独入库并确认打印「已入库」，失败时先修载荷重跑事件表，不得继续入其他表（其他表会因任务头没有批次号而被拒绝）。事件表成功后再入其余各表；`xw_panorama.py` 一次写入全景节点、边、分组三张表。入库失败不得改 `is_current`，也不得报已完成。全部成功后删除临时载荷文件。完成汇报写明：质检结果、是否已入库、`run_id`、各表条数；不要声称写了 md 或交接04。
