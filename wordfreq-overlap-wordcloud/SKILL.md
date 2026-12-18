---
name: wordfreq-overlap-wordcloud
display_name: "词频重叠词云"
description: "比较任意两篇中文文章的用语分布、高频词与重叠情况：机械词频通道与LLM独立分词通道分别提词，合并后由LLM做价值审计与过滤，生成三区椭圆词云图（左独有、重叠、右独有）、词频表、双通道对照表与审计表；可选分析已入图词语的组合结构（同句词对、共现方向、PMI/NPMI/Dice）与概念结构（共现网络、中心性、模块度聚类）。当用户需要比较两篇文章的用语/术语分布、找共同词与各自特色词、分析词频重叠、分析词与词组合关系或概念网络，或要求做韦恩式/三区椭圆词云可视化时使用。"
---

# 词频重叠词云

对任意两篇中文文章做可复核的词频重叠分析。机械词频通道与 LLM 独立分词通道分别提词并合并候选，再由 LLM 做价值审计与过滤；程序负责清洗、计数和排版，人工复核优先。

## 核心原则

- 计数由程序完成，LLM 不改频次、不编造数字。
- **LLM/Agent 不得编造词语**：独立分词阶段提出的 `term` 必须逐字来自原文；价值审计阶段只能逐字审计双通道并集候选池中已有的词；`canonical` 和 `evidence` 必须是原文出现过的原词/原句片段。程序校验不通过会直接报错，禁止把编造的词当分析结果。
- 不预置领域词表或案例专用变体表；领域词典、停用词均通过配置由用户可选提供。
- 质量优先：默认候选池保留全部机械词，不做速度导向的截断；速度靠缓存与分阶段执行优化。
- 默认不使用术语最长匹配作为主口径。嵌套词或同义变体由通用机制处理：脚本列出字符串包含候选 → LLM 判断是否为同概念并给出原文证据 → 人工可覆盖 → 程序按审计结果选择性合并计数。
- 主图只展示审计决定为 `keep` 的词；剔除、待复核和未审计的词在审计表留痕。
- 原始词形口径（surface）与概念归并口径（concept）都保留；主图采用的模式写在配置里，不静默改数。

开始前读取 `references/llm-extraction-protocol.md`（LLM 独立分词规则）、`references/audit-protocol.md`（LLM 价值审计规则与 JSON 格式）和 `references/chart-spec.md`（指标与版式口径）。

## 输入

1. 复制 `assets/config.template.json` 到工作目录，改名为 `config.json`，填写：
   - `articles`：恰好两篇文章；`id`、`file`、`title` 必填，`short_name`、作者、`start_marker`/`end_marker` 可选。把文件路径写成相对于 `config.json` 的路径或绝对路径。
   - `tokenization`：可选领域词典 `user_dict`、停用词 `stopwords`；不填时只用通用最小停用词和 `jieba` 默认词典。
   - `selection`：左右独有取词数、重叠取词数、`count_mode`（`concept` 或 `surface`）。
   - `chart`：标题、区域标签、方法说明、脚注。
2. 确保两篇原始文本可直接读取为 UTF-8 文本；如果原文含摘要、参考文献等版式内容，用 `start_marker`/`end_marker` 裁出正文。

## 执行流程

在工作目录运行以下步骤（把 `$SKILL_DIR` 换成本技能绝对路径，把 `config.json` 换成实际路径）：

1. **清洗并裁剪正文**

   ```bash
   python3 "$SKILL_DIR/scripts/prepare_corpus.py" --config config.json
   ```

   产物：`<output_dir>/cleaned_a.txt`、`cleaned_b.txt`、`corpus_stats.json`。标记找不到会直接报错，不会静默截错。

2. **机械词频统计**

   ```bash
   python3 "$SKILL_DIR/scripts/count_frequencies.py" --config config.json
   ```

   产物：`mechanical_frequency.json`、`mechanical_frequency_all.csv`、`mechanical_candidates.json`、`corpus_stats.json`。记录有效词数、每千词次、词型交集/并集与 Jaccard。

3. **LLM 独立分词通道**

   读取 `references/llm-extraction-protocol.md`，在**不查看 `mechanical_candidates.json` 和机械词频次数**的前提下，直接阅读 `cleaned_a.txt`、`cleaned_b.txt`，独立提取主题相关词语/短语，写入 `<output_dir>/llm_extracted_terms.json`。

   硬性要求：每个 `term` 与 `evidence_a` / `evidence_b` 必须逐字来自清洗后的原文，不得编造、改写或用同义词替换；LLM 不输出词频。若怀疑漏词，只能记录在 `notes` 中。

4. **合并机械通道与 LLM 分词通道**

   ```bash
   python3 "$SKILL_DIR/scripts/merge_channels.py" --config config.json
   ```

   程序逐字校验 LLM 词语与证据，取两通道并集并标记来源（`source_mechanical` / `source_llm` / `count_method`）。产物：`unified_candidates.json`、`channel_comparison.csv`。机械已有词用机械词频；LLM 独有短语用原文精确子串出现次数计数。

5. **列出嵌套词候选**

   ```bash
   python3 "$SKILL_DIR/scripts/find_variant_candidates.py" --config config.json
   ```

   基于双通道并集列出字符串包含候选。产物：`variant_candidates.csv`、`variant_candidates.json`。只列候选，不自动合并。

6. **LLM 价值审计与校验**

   读取 `references/audit-protocol.md`，基于 `unified_candidates.json`、`channel_comparison.csv`、`variant_candidates.csv` 和清洗后的两篇正文，为每个候选词写 `keep / exclude / review`、类别、理由和原文证据，保存为 `<output_dir>/llm_audit.json`。LLM 不修改任何计数，也不得新增候选词：`word` 必须逐字来自 `unified_candidates.json`，证据必须逐字来自原文；程序会在第 8 步强制校验并拒绝编造词或编造引文。

   如果当前环境没有可用的 LLM 或用户要求先看机械基线，跳过第 3、4、6 步，直接使用第 8 步的 `--no-audit` 降级路径，并在结果中说明未做语义校验。

7. **人工复核（可选）**

   如需覆盖 LLM 判断，创建 `<output_dir>/human_overrides.csv`，列为 `word,decision,canonical,note`。人工结论优先于 LLM；`word` 与 `canonical` 也必须是原文出现过的表达。

8. **合并审计并生成图表数据**

   ```bash
   python3 "$SKILL_DIR/scripts/build_chart_data.py" --config config.json --mode concept
   python3 "$SKILL_DIR/scripts/build_chart_data.py" --config config.json --mode surface
   ```

   无 LLM 的降级路径：

   ```bash
   python3 "$SKILL_DIR/scripts/build_chart_data.py" --config config.json --no-audit
   ```

   产物：`chart_data_concept.json` 或 `chart_data_surface.json`（降级为 `chart_data_no_audit.json`）、`audit_merged.csv`。`audit_merged.csv` 会保留每个词的来源通道、计数方法、审计决定与入图区域。

9. **渲染图表**

   ```bash
   python3 "$SKILL_DIR/scripts/render_venn_cloud.py" --config config.json --data <output_dir>/chart_data_concept.json
   ```

   根据配置中的 `selection.count_mode` 自动选数据文件时，可直接省略 `--data`。产物：`venn_wordcloud.html`、`venn_wordcloud.png`、`render_report.json`。没有 Chromium 或 Playwright 时只交付 HTML，并说明 PNG 未生成的原因。

10. **质量校验**

    ```bash
    python3 "$SKILL_DIR/scripts/validate_outputs.py" --config config.json
    ```

    校验失败会返回非零退出码并写入 `validation_report.json`；先修复问题再交付，不能把失败检查说成通过。

11. **组合结构与概念结构分析（可选，不改动前面任何结果）**

    ```bash
    python3 "$SKILL_DIR/scripts/analyze_structure.py" --config config.json
    ```

    该模块只读取已生成的图表数据（默认按 `selection.count_mode` 选取 `chart_data_*.json`），只分析已经入图的词，不新增词语、不修改频次、审计决定或图表文件。产物：
    - `combination_pairs.csv`：同句词对、A/B 文各自共现次数、先后顺序、PMI、NPMI、Dice、原文例句；
    - `concept_nodes.csv`：词节点、所属概念簇、度、加权度、中心性；
    - `concept_edges.csv`：概念共现边；
    - `concept_clusters.csv`：按加权共现网络做贪心模块度聚类得到的概念簇；
    - `structure_analysis.json`：上述结构化结果的汇总。

    可选配置：`structure.min_pair_count`（进入组合表的同句共现最低次数，默认 2）、`structure.min_edge_weight`（进入概念网络的边最低权重，默认 2；若没有边会自动回退到 1）。共现按同句、最长非重叠词匹配计算，避免嵌套词重复计数。

## 交付与复核

把以下文件交付给用户：

- `venn_wordcloud.png` 和/或 `venn_wordcloud.html`（图）
- `mechanical_frequency_all.csv`（机械词频底账）
- `channel_comparison.csv`（机械通道与 LLM 分词通道对照）
- `audit_merged.csv`（逐词审计与入图标记）
- 如果运行了结构分析：`combination_pairs.csv`、`concept_nodes.csv`、`concept_edges.csv`、`concept_clusters.csv`、`structure_analysis.json`
- `validation_report.json` 与 `render_report.json`（质量检查结果）

在回复中简要报告：两篇有效词数、词型交集/并集/Jaccard、双通道并集规模、审计保留/剔除/待复核数量、主图取词数和是否启用语义校验。不要把 LLM 的语义判断写成程序计数结果。

## 环境与资源

- 依赖：Python 3.10+、`jieba`；生成 PNG 还需 `playwright` 和 Chromium。缺依赖时报告并说明是只能输出 HTML 还是无法运行。
- 脚本：`scripts/prepare_corpus.py`、`count_frequencies.py`、`merge_channels.py`、`find_variant_candidates.py`、`build_chart_data.py`、`render_venn_cloud.py`、`validate_outputs.py`、`analyze_structure.py`、`common.py`。
- 参考：`references/llm-extraction-protocol.md`、`references/audit-protocol.md`、`references/chart-spec.md`。
- 模板：`assets/config.template.json`。
- 工作目录下只保留该次分析的配置与输出；不要把当前两篇文章的名字、领域词典或作者名写进技能文件。