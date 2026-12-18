---
name: 多维分析与抓手识别
description: "03总入口。确认事件后，依次调用六阶段分析、九方向分析、抓手分析，再写专题研判报告和交接04材料。质检通过后入库事件表和弹层表。"
version: 1.10.0
author: xw-hemres
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [xw, 03, 六阶段, 抓手]
    related_skills: [六阶段分析, 九方向分析, 抓手分析, xw-03-output-qa]
---

# 03 · 多维分析与抓手识别

**任务**：围绕一个具体事件，完成六阶段分析、九方向分析、抓手识别，并写出专题研判报告。步骤 5 完成后先质检；质检通过后，根据本轮模型获取并确认的信息写出 `入库.json`，再写入 Elasticsearch。入库脚本不读取旧展示 JSON，也不解析分析稿。

本技能是总入口。具体分析分别交给下面的技能，不在本文件里把全部细则再写一遍：

- 六阶段：技能「六阶段分析」
- 九方向：技能「九方向分析」
- 抓手：技能「抓手分析」
- 产出质检：技能「xw-03-output-qa」

启动后先阅读 `references/流程.md`、`references/扩搜规则.md` 和 `references/02交付读取.md`。写报告时阅读 `references/报告模板.md`。入库前阅读 `references/入库载荷.md`。

参考成稿：`D:\AiProject\xw-hemres\需求文档\AI_OVERWATCH_分析报告.docx`。

## 铁律

- 全程简体中文。
- 从事件切入，不从人物名单开始。
- 结论必须分开标记：【事实】【已证实关联】【线索】【待核查】【推测】【预测】【无法确认】【法律分析】。
- 时间重合、人员交集、资金往来，不能直接写成因果、秘密协调或利益输送。
- 行政规则和立法倡议分开写。委员会推进不是全院通过。提案人公开宣布纳入，不等于已经成法。
- 本案直接行动、历史对照案例、未来情景，三类材料分开写。
- 禁止编造链接、页码、票数、金额和人物职务。找不到就写「无法确认」。
- 步骤 0 到步骤 5 只写文件，不写数据库。禁止在六阶段、九方向、抓手、报告或交接过程中入库。
- 只有步骤 6 质检结果为 PASS 后，才执行步骤 7 入库。质检 FAIL 时先改文件并重跑质检，不得入库。
- 扩搜按 `references/扩搜规则.md` 执行。默认禁止联网搜索，只根据 02 交付分析；02 没有的内容写「无法确认」。不得调用 `web_search`、`web_extract`、Firecrawl MCP、浏览器或 curl 打开网页。只有用户明确说「开启网上扩搜」时，才按扩搜规则补搜。

- 每步以「步骤X：…」呈现，不可跳步。

## 执行流程

| 步骤 | 动作 | 产出 |
|------|------|------|
| 0 | 确认事件、素材来源和输出目录 | `[步骤0结论]` |
| 1 | 执行技能「六阶段分析」 | `六阶段分析.md`、`六阶段\` |
| 2 | 执行技能「九方向分析」 | `九方向分析.md` |
| 3 | 执行技能「抓手分析」 | `抓手分析.md`、`抓手\`、`抓手\专项匹配.md`、`调查卡\` |
| 4 | 按参考报告体例写成专题研判 | `专题研判报告.md` |
| 5 | 写出给 04 使用的交接材料 | `交接04.md` |
| 6 | 执行技能「xw-03-output-qa」 | 质检结果必须为 PASS |
| 7 | 根据本轮信息写出 `入库.json`，再入库事件表、弹层表、概要关系图、预警表和要素关系清单 | `入库.json`、Elasticsearch `xw_event_hermes`、`xw_stage_item`、`xw_overview_node`、`xw_alert`、`xw_element_item` |

默认扩搜关闭，不写 `扩搜记录.md`。只有用户明确开启网上扩搜时，步骤 0 到步骤 3 才维护 `扩搜记录.md`。步骤 4、步骤 5、步骤 6、步骤 7 不再新搜。

输出目录固定为：

`D:\AiProject\xw-hemres\03多维分析与抓手识别\输出\{事件简称}\`

## 步骤 0

确认：

1. 事件名称、时间、核心主张、涉华对象。
2. 素材来源：优先读取 `素材\{事件简称}\02交付.json`。按 `references/02交付读取.md` 读取 `bill`、`classification`、`current_hotspot`、`six_stage_dissection`、`aggregated_materials`。归集条目只作编号和对账；事实优先用 `bill`、热点描述、阶段摘要和可采信链接。先跑：

```text
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\技能\xw\xw-03-output-qa\scripts\load_02.py" "D:\AiProject\xw-hemres\03多维分析与抓手识别\素材\{事件简称}"
```

把打印结果原样写入步骤0。默认扩搜关闭，不搜索，素材来源写「02归集」，素材没有的内容写「无法确认」。只有用户明确开启网上扩搜时，才按 `references/扩搜规则.md` 的缺口和额度补搜，素材来源写「两者并用」。该目录没有 02 交付文件且扩搜关闭时，停止分析并写明素材不足，不得改用公开检索。不要再读 `事件.json`、`实体.json`、`方向.json`、`素材.json`。
3. 创建输出目录，包括 `六阶段\`、`抓手\`、`调查卡\`。只有扩搜开启时才创建 `扩搜记录.md`。目标目录已有旧稿时，按本批 02 交付重写，并在步骤0注明。扩搜关闭时，删除上一轮留下的 `扩搜记录.md`。不要回读旧稿全文来补事实。
4. 把步骤0结论写入 `步骤0.md`。步骤0还要写：事件五要素、`load_02.py` 打印的素材总数与阶段/方向计数、02 方向名单、列表日期、02 未单列但 03 仍要写的阶段、可采信链接、主题不符被剔除的链接、归集原文状态、主体名称缺口、输出目录状态、扩搜开关。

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
输出目录:
```

## 步骤 1 至步骤 3

分别加载并执行「六阶段分析」「九方向分析」「抓手分析」。必须等上一步的输出文件写完，再进入下一步。

## 步骤 4

按 `references/报告模板.md` 成稿。本步骤不再新搜。摘要里六个阶段都要有【事实】，有抓手的阶段写【抓手】和【应对策略】。正文六章的标题和小节写法对齐参考报告。02 素材引用用 `[n]` 对应 `mat_00n`：`mat_001` 写成 `[1]`。默认扩搜关闭时，不写 `[S001]`，也不写「扩搜引用资料」。只有本轮扩搜开启时，扩搜材料才另标 `[S001]`，文末单列扩搜引用资料。编号与正文上标对应。主题不符的 02 检索链接不得写入引用资料。归集链接不可用时，`[n]` 条目改写 02 可采信链接；扩搜开启且已拿到原文时，也可改写本轮扩搜原文链接。

报告第一行必须是：

`# {事件名称}专题研判报告`

禁止直接从「一、热点」起笔。

## 步骤 5

本步骤不再新搜。`交接04.md` 只整理 04 需要的材料，不画桑基图，不生成最终关系图：

- 六阶段节点，以及有证据支持的阶段承接关系；承接关系区分事实、推测、无法确认
- 组织、人员及其事件角色、所属阶段、证据链接
- 已核验关系：主体、关系类型、方向、时间、证据；其中公司自述、提案人表态要单独标明材料性质
- 待核实关系和其他待核查问题：单独列出，标明不得进入关系图
- 未入名录但素材已出现的主体
- 本报告路径

## 步骤 6

步骤 5 写完后，加载并执行技能「xw-03-output-qa」。从仓库根目录运行源脚本：

```text
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\技能\xw\xw-03-output-qa\scripts\verify_output.py" "D:\AiProject\xw-hemres\03多维分析与抓手识别\输出\{事件简称}" "D:\AiProject\xw-hemres\03多维分析与抓手识别\素材\{事件简称}"
```

脚本打印 `RESULT: PASS` 才能进入步骤 7。出现 `RESULT: FAIL` 时，按报错回到对应文件修改，再重跑本步骤。本步骤不入库。

## 步骤 7

只在步骤 6 质检 PASS 后执行。本步骤不再新搜，也不改分析结论。

先阅读 `references/入库载荷.md` 和 `入库脚本\入库载荷说明.md`。根据本轮模型已经获取并确认的信息，新写：

`D:\AiProject\xw-hemres\03多维分析与抓手识别\输出\{事件简称}\入库.json`

这份文件必须覆盖本轮事件展示字段、六张 `stage_cards`、六条 `stage_overviews`、全部 `stage_items`、`overview_nodes`、`alerts` 和 `element_items`。禁止复用上一轮 `入库.json`，禁止读取旧展示 JSON，禁止让入库脚本去解析 Markdown 分析稿。没有正式值的字段保持空，不编造。

然后执行：

用户或接口会给出本轮 `task_id`。所有业务表入库都必须带同一 `--task-id`，脚本会从 `xw_03_task` 读取 `title` / `keyword_list` / `entity_disambiguation` 盖章；不要把这 4 个字段写进 `入库.json` 兜底，也不要编造 `task_id`。

```text
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_event_hermes\xw_event_hermes.py" ingest {事件简称} --task-id {task_id}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_event_hermes\xw_event_hermes.py" get {事件简称}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_stage_item\xw_stage_item.py" ingest {事件简称} --task-id {task_id}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_stage_item\xw_stage_item.py" list {事件简称}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_stage_item\xw_stage_item.py" get {事件简称} hotspot
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_overview_node\xw_overview_node.py" ingest {事件简称} --task-id {task_id}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_overview_node\xw_overview_node.py" list {事件简称}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_alert\xw_alert.py" ingest {事件简称} --task-id {task_id}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_alert\xw_alert.py" get {事件简称}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_element_item\xw_element_item.py" ingest {事件简称} --task-id {task_id}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_element_item\xw_element_item.py" list {事件简称}
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\入库脚本\xw_element_item\xw_element_item.py" get {事件简称}
```

事件表 `ingest` 会在索引不存在时先建表，并生成本轮新的 `run_id`。写入成功后必须再跑 `get`，确认读到的是当前批次，且 `stage_cards`、`stage_overviews` 都是 6 条。事件表成功后，再入弹层表、概要关系图、预警表和要素关系清单。弹层按本轮 `stage_items` 写入，S.4456 这类法案节点不得写入热点弹层。弹层 `list` 要看到六个阶段都有节点；再 `get` 热点，确认节点按时间排列。关系图五列都要有卡片；预警按 `sort_no` 可读回；清单按 `item_time`、`sort_no` 可读回。入库失败时不得改 `is_current`，也不得把失败写成已完成。

`direction_tags`、`involved_directions` 写入本轮 02 方向名单。`event_level`、`star_score`、`star_chart_count` 没有正式值时保持空。`list_date` 取 02 热点 `post_date` 的日期。弹层的 `keywords`、`game_line`、`tech_target` 没有正式词典时也保持空，不编造。清单行的 `direction_tags`、`star_score` 同样没有正式值时保持空。完成汇报里写明：质检结果、是否已入库、`run_id`、弹层各阶段节点数、关系图卡片数、预警条数、清单条数。
