---
name: xw-03-output-qa
description: "03 入库载荷质检。校验临时 payload 字段与 02 素材对账，不检查 md。"
version: 2.0.0
author: xw-hemres
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [xw, 03, 质检, 自检]
    related_skills: [多维分析与抓手识别, 六阶段分析, 九方向分析, 抓手分析]
---

# 03 入库载荷质检

## When to Use

- 已用 `execute_code` 组装好临时入库载荷，准备入库前。
- 用户问「载荷能不能入」「有没有编数据」。

正式产出只认 ES。本技能**不检查**输出目录 md、`入库.json`、交接04、调查卡。总入口只在打印 `RESULT: PASS` 后才允许业务表 ingest。

源路径：`03多维分析与抓手识别\技能\xw\xw-03-output-qa\`。改完后执行 `项目配置\应用配置.ps1` 同步到 `hermes-home`。

## 硬性规则

1. 参考成稿只取体例，不取事实。找不到就写「无法确认」。
2. 方向名称以 02 实际出现的方向名为准。
3. `evidence_ids` 只用 `mat_001` 这类编号；扩搜关闭不得写 `S001`。
4. 热点弹层不得写入 S.4456 提出类法案节点。
5. 载荷不要依赖输出目录旧文件；临时 JSON 路径自定。
6. `task_id` / `title` / `keyword_list` / `entity_disambiguation` 不靠载荷兜底，由 `--task-id` 盖章。

## 自检脚本

```text
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\技能\xw\xw-03-output-qa\scripts\verify_output.py" --payload {临时载荷路径} --material "D:\AiProject\xw-hemres\03多维分析与抓手识别\素材\{事件简称}"
```

扩搜开启时加 `--search-on`。

步骤0 素材计数仍可先跑：

```text
python "D:\AiProject\xw-hemres\03多维分析与抓手识别\技能\xw\xw-03-output-qa\scripts\load_02.py" "D:\AiProject\xw-hemres\03多维分析与抓手识别\素材\{事件简称}"
```

检查项：`list_date`、方向标签、`stage_cards`/`stage_overviews` 六条、`stage_summaries`/`six_results` 字段、`stage_items` 六阶段与 claim、热点节点、`overview_nodes` 五列、`alerts`、`element_items`、全景视图 `panorama_groups` / `panorama_nodes` / `panorama_edges`（取值、编号唯一、分组引用、边端点）、素材编号合法性。脚本只报错不自动改。

## 入库注意

ingest 必须带 `--payload`（或 `--payload-stdin`）与 `--task-id`。本机 `python` 若缺 `yaml`，改用已装 `requests`/`PyYAML` 的 Hermes venv。入库成功后删除临时载荷。
