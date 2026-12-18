# 词频词云与结构分析（wordfreq-overlap-wordcloud）

对 **1 篇或 2 篇**中文文章自动完成可复核的词频分析与结构分析：

- **1 篇**：自动生成单篇椭圆词云，以及该篇的 4 张结构图（概念簇图、共现矩阵热力图、核心—边缘图、组合结构图）。
- **2 篇**：对每一篇分别生成上述全部结果，再额外生成一张两篇三区椭圆重叠词云（左独有 / 重叠 / 右独有）。
- **一致性**：每篇文章的单篇词云与结构始终在该篇自己的目录 `articles/<id>/` 内生成；`overlap/` 只额外读取产物绘制重叠图，不改变任何单篇结果。同一篇文章在单篇输入与双篇输入下的单篇结果一致。

## 核心特点

- **双通道分词**：机械词频通道（`jieba` 分词计数）与 LLM 独立分词通道分别提取词语，程序合并两通道候选，再由 LLM 做价值审计；不是只拿机械分词给 LLM 过滤。
- **LLM 不计数**：程序负责分词计数、子串计数、排版与校验；LLM 只做语义提取、价值判断和过滤，不改频次。
- **禁止编造词**：LLM 提取的 `term` 与审计的 `word` 必须逐字来自原文或双通道候选池；`canonical`、`evidence` 必须能在原文逐字找到。程序发现编造词或伪造引文会直接报错。
- **通用可复用**：不预置领域词表或案例专用变体表；换文章只改配置。
- **质量优先**：机械候选池默认保留全部机械词，不做速度导向的截断；LLM 独立提出的短语用原文精确子串出现次数计数；支持 `concept`（概念归并）和 `surface`（原始词形）两种口径。
- **完整留痕**：输出机械词频底账、双通道对照表、逐词审计表、质量校验报告与统一运行报告。

## 安装

### 方法一：下载 ZIP（推荐给普通用户）

1. 在 GitHub 仓库页点击 **Code → Download ZIP** 并解压。
2. 把仓库内层的 `wordfreq-overlap-wordcloud` 文件夹复制到自己的用户技能目录，例如：

   ```text
   <你的工作空间>/.doubao/agent_mode/workspace/.user_skills/wordfreq-overlap-wordcloud/
   ```

3. 刷新技能列表，看到「词频词云与结构分析」或 `wordfreq-overlap-wordcloud` 即安装成功。
4. 在对话中调用：

   ```text
   使用 $wordfreq-overlap-wordcloud 分析这篇文章（或这两篇文章）
   ```

### 方法二：git clone

```bash
git clone https://github.com/lwbegin/wordfreq-overlap-wordcloud.git
cp -r wordfreq-overlap-wordcloud/wordfreq-overlap-wordcloud ~/.doubao/agent_mode/workspace/.user_skills/
```

### Python 依赖

```bash
pip install jieba matplotlib playwright
playwright install chromium
```

不生成 PNG 时可以不安装 `playwright`；不生成结构图时可以不安装 `matplotlib`；没有 LLM 时可用 `--no-audit` 输出机械词频基线图。

## 快速使用

复制技能内的 `assets/config.template.json` 到工作目录并改名为 `config.json`，填写 `articles`（保留 1 个或 2 个文章对象；处理单篇时删掉第二个即可）。统一流程如下：

1. 准备每篇文章的清洗正文和机械词频（2 篇时同时准备 `overlap/`）：

   ```bash
   python3 <skill_dir>/scripts/prepare_unified.py --config config.json
   ```

2. 每篇文章分别做 LLM 独立分词：按 `references/llm-extraction-protocol.md`，在不查看机械候选与计数的前提下阅读 `articles/<id>/cleaned_<id>.txt`，在该篇目录写出 `llm_extracted_terms.json`。

3. 合并每篇的双通道；2 篇时同时合并两篇的 LLM 提取词用于重叠图：

   ```bash
   python3 <skill_dir>/scripts/merge_unified_articles.py --config config.json
   ```

4. 每篇文章分别做 LLM 价值审计：按 `references/audit-protocol.md` 阅读该篇 `unified_candidates.json`，在该篇目录写出 `llm_audit.json`（`keep / exclude / review`，不新增词、不改次数）。

5. 生成全部图表与分析结果：

   ```bash
   python3 <skill_dir>/scripts/finalize_unified.py --config config.json
   ```

输出结构：

```text
<output_dir>/
├── articles/<id>/                  # 每篇的单篇结果
│   ├── single_wordcloud.png/html
│   ├── chart_data_single_concept.json
│   └── structure_<id>/             # 概念簇、共现矩阵、核心—边缘、组合结构 4 张图
├── overlap/                        # 仅 2 篇时生成
│   └── venn_wordcloud.png/html
├── unified_manifest.json
└── unified_report.json
```

无 LLM 降级：在 `finalize_unified.py` 后加 `--no-audit`，输出未做语义审计的机械基线结果并在报告中说明。

## 输入与配置

- 1 或 2 篇 UTF-8 中文文本，支持用 `start_marker` / `end_marker` 裁出正文；PDF 或网页链接需先由 Agent 读取并保存为 UTF-8 文本。
- 可选 `tokenization.user_dict`、`tokenization.stopwords` 或文件路径；不填时只用通用最小停用词和 `jieba` 默认词典。
- `selection.max_words` 控制每篇单篇词云入图上限（默认 90）；2 篇时 `selection.unique_each`、`unique_each_b`、`overlap` 控制重叠图三区取词数；`selection.count_mode` 选 `concept` 或 `surface`。
- `single_chart` 控制每篇单篇词云的标题模板、文件名、方法说明与脚注；`chart` 控制两篇重叠图。
- `structure.min_pair_count` 控制组合表最低同句共现次数（默认 2）；`structure.min_edge_weight` 控制概念网络最低边权（默认 2）。
- 人工复核可创建 `<output_dir>/articles/<id>/human_overrides.csv`，列为 `word,decision,canonical,note`，人工结论优先于 LLM。

## 关键脚本

- 统一入口：`scripts/prepare_unified.py`、`merge_unified_articles.py`、`finalize_unified.py`、`unified_common.py`
- 单篇流程：`prepare_single_corpus.py`、`count_single_frequencies.py`、`merge_single_channels.py`、`build_single_chart_data.py`、`render_single_cloud.py`、`validate_single_outputs.py`、`analyze_single_structure.py`
- 双篇重叠与兼容脚本：`prepare_corpus.py`、`count_frequencies.py`、`merge_channels.py`、`find_variant_candidates.py`、`build_chart_data.py`、`render_venn_cloud.py`、`validate_outputs.py`
- 结构分析与渲染：`analyze_structure.py`、`render_structure_figures.py`

## 许可

MIT License，见 [LICENSE](LICENSE)。
