---
name: wordfreq-overlap-wordcloud
display_name: "词频词云与结构分析"
description: "对1篇或2篇中文文章自动做可复核的词频与结构分析：机械词频通道与LLM独立分词通道分别提词，合并后由LLM做价值审计与过滤；每篇文章都生成单篇椭圆词云图与分篇结构分析（概念簇图、共现矩阵热力图、核心—边缘图、组合结构图）；输入2篇时额外生成两篇文章三区椭圆重叠词云图。同一篇文章在单篇模式与双篇模式下的单篇词云和结构结果完全一致；当用户需要单篇词云、两篇用语分布与重叠比较、找共同词与各自特色词、分析词与词组合关系或概念结构时使用。"
---

# 词频词云与结构分析

同一套流程自动支持 **1 篇或 2 篇**文章：

- **输入 1 篇**：自动完成该篇的「单篇词云 + 组合结构 + 概念结构（4 张图）」；
- **输入 2 篇**：对每一篇分别完成上述全部结果，再额外增加一张「两篇文章重叠词云」；
- **一致性原则**：每篇文章的单篇词云与结构分析始终在该篇自己的目录里、由同一套单篇脚本生成；重叠图单独放在 `overlap/`，只做加法，绝不反过来改变任何单篇结果。因此同一篇文章在单篇、双篇输入下的单篇结果一致。

所有模式都由机械词频通道与 LLM 独立分词通道分别提词并合并候选，再由 LLM 做价值审计与过滤；程序负责清洗、计数、排版和校验，人工复核优先。

## 核心原则

- 计数由程序完成，LLM 不改频次、不编造数字。
- **LLM/Agent 不得编造词语**：独立分词阶段提出的 `term` 必须逐字来自原文；价值审计阶段只能逐字审计双通道并集候选池中已有的词；`canonical` 和 `evidence` 必须是原文出现过的原词/原句片段。程序校验不通过会直接报错，禁止把编造的词当分析结果。
- 不预置领域词表或案例专用变体表；领域词典、停用词均通过配置由用户可选提供。
- 质量优先：默认候选池保留全部机械词，不做速度导向的截断；速度靠缓存与分阶段执行优化。
- 主图只展示审计决定为 `keep` 的词；剔除、待复核和未审计的词在审计表留痕。
- 原始词形口径（surface）与概念归并口径（concept）都保留；主图采用的模式写在配置里，不静默改数。

开始前读取 `references/llm-extraction-protocol.md`（LLM 独立分词规则）、`references/audit-protocol.md`（LLM 价值审计规则与 JSON 格式）和 `references/chart-spec.md`（指标与版式口径）。

## 输入

1. 复制 `assets/config.template.json` 到工作目录，改名为 `config.json`，填写：
   - `articles`：**保留 1 个或 2 个文章对象**。要处理单篇时删掉第二个对象即可；每个对象 `id`、`file`、`title` 必填，`short_name`、作者、`start_marker`/`end_marker` 可选。文件路径写相对于 `config.json` 的路径或绝对路径。
   - `tokenization`：可选领域词典 `user_dict`、停用词 `stopwords`、`min_length`。
   - `selection`：`max_words`（每篇单篇词云入图上限，默认 90）、`count_mode`（`concept` 或 `surface`）；两篇时还可用 `unique_each`、`unique_each_b`、`overlap` 控制重叠图取词数。
   - `single_chart`：每篇单篇词云的标题模板（如 `{short_name}｜核心用语词云`）、文件名、方法说明、脚注。
   - `chart`：两篇重叠图的标题、区域标签、方法说明、脚注（只对 2 篇生效）。
   - `structure`：可选 `min_pair_count`、`min_edge_weight`。
2. 若来源是 PDF 或网页链接，先由 Agent 读取/抓取并保存为 UTF-8 文本；脚本只读文本文件。如果原文含摘要、参考文献等版式内容，用 `start_marker`/`end_marker` 裁出正文。

## 执行流程

把 `$SKILL_DIR` 换成本技能绝对路径，把 `config.json` 换成实际路径。1 篇和 2 篇都走同一套命令。

### 第 1 步：准备工作区（清洗 + 机械词频）

```bash
python3 "$SKILL_DIR/scripts/prepare_unified.py" --config config.json
```

自动创建：

```text
<output_dir>/
├── articles/<id>/config_single.json
├── articles/<id>/cleaned_<id>.txt
├── articles/<id>/mechanical_frequency*.json/csv
├── overlap/config.json + cleaned_<id>.txt + mechanical_*   # 仅 2 篇时有
└── unified_manifest.json
```

### 第 2 步：每篇的 LLM 独立分词通道

对 `unified_manifest.json` 里的每篇文章，按 `references/llm-extraction-protocol.md` 的规则，在**不查看机械候选文件和机械词频次数**的前提下阅读 `articles/<id>/cleaned_<id>.txt`，写入 `articles/<id>/llm_extracted_terms.json`。

单篇字段格式（每篇相同）：

```json
{
  "terms": [
    {"term": "原文原词或短语", "evidence": "逐字原文连续片段", "category": "核心概念", "reason": "提取理由"}
  ],
  "notes": []
}
```

硬性要求：`term` 与 `evidence` 必须逐字来自该篇清洗文本，不得编造、改写或用同义词替换；LLM 不输出词频。

### 第 3 步：合并双通道

```bash
python3 "$SKILL_DIR/scripts/merge_unified_articles.py" --config config.json
```

- 每篇运行单篇合并：`articles/<id>/unified_candidates.json`、`channel_comparison.csv`；
- 若为 2 篇，自动把两篇独立提取结果合并到 `overlap/llm_extracted_terms.json` 并生成 `overlap/unified_candidates.json`。

### 第 4 步：每篇的 LLM 价值审计

对每篇文章读取 `articles/<id>/unified_candidates.json` 与该篇清洗正文，按 `references/audit-protocol.md` 逐词写 `articles/<id>/llm_audit.json`：

```json
{
  "items": [
    {"word": "候选池原词", "decision": "keep", "category": "核心概念", "reason": "判断理由", "evidence": "逐字原文连续片段", "canonical": "", "relation": "none"}
  ],
  "notes": []
}
```

`decision` 只能是 `keep / exclude / review`；`word` 必须来自该篇候选池；不得新增词或改次数。需要人工覆盖时，在该篇目录放 `human_overrides.csv`（列：`word,decision,canonical,note`），人工结论优先。

### 第 5 步：一键完成全部图表与校验

```bash
python3 "$SKILL_DIR/scripts/finalize_unified.py" --config config.json
```

对每篇文章自动执行：

- 生成单篇词云数据与图：`single_wordcloud.png` / `single_wordcloud.html`；
- 生成该篇结构分析：`structure_<id>/`（组合结构 CSV、概念节点/边/簇、`structure_analysis.json`）及 4 张结构图；
- 运行单篇质量校验并写 `validation_report.json`、`render_report.json`。

若为 2 篇，还会在 `overlap/` 中自动：

- 合并两篇审计结论，生成重叠数据与图：`venn_wordcloud.png` / `venn_wordcloud.html`；
- 运行重叠图质量校验；不修改 `articles/<id>/` 下的任何单篇结果。

全部完成后写 `<output_dir>/unified_report.json`。

### 无 LLM 的降级路径

若当前环境没有可用 LLM，跳过第 2—4 步，直接运行：

```bash
python3 "$SKILL_DIR/scripts/finalize_unified.py" --config config.json --no-audit
```

会生成机械词频基线的单篇词云、结构图和（2 篇时）重叠图，并在方法说明和脚注中明确标注“未做语义校验”。

## 输出目录与交付

```text
<output_dir>/
├── unified_manifest.json
├── unified_report.json
├── articles/<id>/
│   ├── single_wordcloud.png / .html
│   ├── mechanical_frequency_all.csv
│   ├── channel_comparison.csv
│   ├── audit_merged.csv
│   ├── structure_manifest.json
│   ├── structure_<id>/
│   │   ├── combination_pairs.csv
│   │   ├── concept_nodes.csv
│   │   ├── concept_edges.csv
│   │   ├── concept_clusters.csv
│   │   ├── structure_analysis.json
│   │   ├── structure_concept_map.png
│   │   ├── structure_cooccurrence_matrix.png
│   │   ├── structure_core_periphery.png
│   │   └── structure_combinations.png
│   ├── render_report.json
│   └── validation_report.json
└── overlap/                         # 仅输入 2 篇时
    ├── venn_wordcloud.png / .html
    ├── mechanical_frequency_all.csv
    ├── channel_comparison.csv
    ├── audit_merged.csv
    ├── render_report.json
    └── validation_report.json
```

交付时把上述图片与表格按文章/重叠分组交付。回复中简要报告：每篇有效词数、双通道候选规模、审计保留/剔除数量、单篇入图词数、是否启用语义校验；2 篇时再补充交集/并集/Jaccard 和重叠图取词数。不要把 LLM 的语义判断写成程序计数结果。

## 结构图读图要点

- `structure_concept_map.png`：概念簇环形图（只展示规模前 4 的多词簇及代表词）；标题会区分“多词簇”和“孤立词”。
- `structure_cooccurrence_matrix.png`：共现矩阵热力图（按簇排序成块、格内数字=同句共现次数）。
- `structure_core_periphery.png`：核心—边缘分层图（按加权度分核心/中间/边缘三层）。
- `structure_combinations.png`：词对搭配图（横轴=同句共现次数，纵轴=NPMI，文字=主要语序）。
- 所有结构图底部带“读图”说明框；组合结构=同句共现/顺序，概念结构=共现网络与簇，不是句法依存分析。每篇单独计算，不跨篇合并。

## 环境、资源与兼容脚本

- 依赖：Python 3.10+、`jieba`；PNG 需要 `playwright` + Chromium；结构图需要可选的 `matplotlib`。缺依赖时说明只能输出 HTML 还是跳过结构图。
- 统一流程脚本：`prepare_unified.py`、`merge_unified_articles.py`、`finalize_unified.py`、`unified_common.py`。
- 单篇底层脚本：`prepare_single_corpus.py`、`count_single_frequencies.py`、`merge_single_channels.py`、`build_single_chart_data.py`、`render_single_cloud.py`、`analyze_single_structure.py`、`validate_single_outputs.py`、`single_common.py`。
- 双篇底层脚本：`prepare_corpus.py`、`count_frequencies.py`、`merge_channels.py`、`find_variant_candidates.py`、`build_chart_data.py`、`render_venn_cloud.py`、`validate_outputs.py`、`analyze_structure.py`、`render_structure_figures.py`、`common.py`。
- 参考：`references/llm-extraction-protocol.md`、`references/audit-protocol.md`、`references/chart-spec.md`。
- 模板：`assets/config.template.json`（统一 1—2 篇）；`assets/config_single.template.json` 保留给单独调试单篇脚本使用。
- 工作目录下只保留该次分析的配置与输出；不要把具体文章的名字、领域词典或作者名写进技能文件。