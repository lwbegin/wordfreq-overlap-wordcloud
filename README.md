# 词频重叠词云（wordfreq-overlap-wordcloud）

比较任意两篇中文文章的用语分布、高频词和重叠情况，生成三区椭圆词云图（左独有 / 重叠 / 右独有）及可复核的词频表、审计表。

## 核心特点

- **双通道分词**：机械词频通道（`jieba` 分词计数）与 LLM 独立分词通道分别提取词语，程序合并两通道候选，再由 LLM 做价值审计；不是只拿机械分词给 LLM 过滤。
- **LLM 不计数**：程序负责分词计数、子串计数和排版；LLM 只做语义提取、价值判断和过滤，不改频次。
- **禁止编造词**：LLM 提取的 `term` 与审计的 `word` 必须逐字来自原文或双通道候选池；`canonical`、`evidence` 必须能在原文逐字找到。程序会强制校验，发现编造词或伪造引文直接报错。
- **通用可复用**：不预置领域词表、不写死作者或文章名；换文章只改配置。
- **质量优先**：机械候选池默认保留全部机械词，不做速度导向的频次截断；LLM 独立提出的短语另用原文精确子串出现次数计数；支持 `concept` 和 `surface` 两种口径。
- **完整留痕**：输出机械词频底账、双通道对照表、逐词审计表、质量校验报告。
- **可选结构分析**：在不改动原图和既有结果的前提下，基于已入图词分析组合结构（同句词对、顺序、PMI/NPMI/Dice）与概念结构（共现网络、中心性、模块度聚类）。

## 安装

### 方法一：下载 ZIP（推荐给普通用户）

1. 在 GitHub 仓库页点击 **Code → Download ZIP** 并解压。
2. 把解压后的 `wordfreq-overlap-wordcloud` 文件夹复制到自己的用户技能目录，例如：

   ```text
   <你的工作空间>/.doubao/agent_mode/workspace/.user_skills/wordfreq-overlap-wordcloud/
   ```

3. 刷新技能列表，看到“词频重叠词云”或 `wordfreq-overlap-wordcloud` 即安装成功。
4. 在对话中调用：

   ```text
   使用 $wordfreq-overlap-wordcloud 比较这两篇文章的用语分布与重叠情况
   ```

### 方法二：git clone

```bash
git clone https://github.com/lwbegin/wordfreq-overlap-wordcloud.git
cp -r wordfreq-overlap-wordcloud/wordfreq-overlap-wordcloud ~/.doubao/agent_mode/workspace/.user_skills/
```

### Python 依赖

```bash
pip install jieba playwright
playwright install chromium
```

不生成 PNG 时可以不安装 `playwright`；没有 LLM 时可用 `--no-audit` 输出机械词频基线图。

## 快速使用

复制技能内的 `assets/config.template.json` 到工作目录为 `config.json`，填写两篇文章路径、标题和文章名：

```bash
python3 <skill_dir>/scripts/prepare_corpus.py --config config.json
python3 <skill_dir>/scripts/count_frequencies.py --config config.json
```

然后由 LLM/Agent 先按 `references/llm-extraction-protocol.md` **独立阅读原文**（此时不看机械候选和计数），产出 `<output_dir>/llm_extracted_terms.json`，再运行：

```bash
python3 <skill_dir>/scripts/merge_channels.py --config config.json
python3 <skill_dir>/scripts/find_variant_candidates.py --config config.json
```

再由 LLM/Agent 按 `references/audit-protocol.md` 对双通道并集候选做价值审计，生成 `<output_dir>/llm_audit.json`，最后执行：

```bash
python3 <skill_dir>/scripts/build_chart_data.py --config config.json --mode concept
python3 <skill_dir>/scripts/build_chart_data.py --config config.json --mode surface
python3 <skill_dir>/scripts/render_venn_cloud.py --config config.json --data <output_dir>/chart_data_concept.json
python3 <skill_dir>/scripts/validate_outputs.py --config config.json
```

可选：在出图后追加组合结构与概念结构分析（不修改已有图表和数据）：

```bash
python3 <skill_dir>/scripts/analyze_structure.py --config config.json
```

输出 `combination_pairs.csv`、`concept_nodes.csv`、`concept_edges.csv`、`concept_clusters.csv`、`structure_analysis.json`。

无 LLM 时：

```bash
python3 <skill_dir>/scripts/build_chart_data.py --config config.json --no-audit
python3 <skill_dir>/scripts/render_venn_cloud.py --config config.json --data <output_dir>/chart_data_no_audit.json
```

## 输入与配置

- 两篇 UTF-8 中文文本，支持用 `start_marker` / `end_marker` 裁出正文。
- 可选 `user_dict`、`stopwords` 或文件路径；不填时只用通用最小停用词和 `jieba` 默认词典。
- `selection.unique_each`、`selection.unique_each_b`、`selection.overlap` 控制取词数量；`selection.count_mode` 选 `concept` 或 `surface`。
- `audit.candidate_pool_size`、`audit.variant_pool_size` 默认为 `0`，表示保留全部候选；正数为用户显式限制。
- `human_overrides.csv` 可人工覆盖 LLM 的保留/剔除/归并决定。
- `structure.min_pair_count` 控制组合表最低同句共现次数（默认 2）；`structure.min_edge_weight` 控制概念网络最低边权（默认 2）。

## 目录结构

```text
wordfreq-overlap-wordcloud/
├── SKILL.md
├── agents/
├── assets/config.template.json
├── references/
│   ├── llm-extraction-protocol.md
│   ├── audit-protocol.md
│   └── chart-spec.md
└── scripts/
    ├── prepare_corpus.py
    ├── count_frequencies.py
    ├── merge_channels.py
    ├── find_variant_candidates.py
    ├── build_chart_data.py
    ├── render_venn_cloud.py
    ├── validate_outputs.py
    ├── analyze_structure.py
    └── common.py
```

## 许可

MIT License，见 [LICENSE](LICENSE)。