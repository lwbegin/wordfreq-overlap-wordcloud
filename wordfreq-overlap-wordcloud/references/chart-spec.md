# 图表与指标口径

## 四个指标

- **原始次数**：该词在单篇文章中的出现次数。机械分词词使用 jieba 词元计数；仅由 LLM 分词通道提出的短语使用原文精确子串（非重叠）出现次数计数。用于左右两侧独有词展示。
- **有效词数**：机械分词后通过词长、停用词、字符类型过滤的词元总数，是每千词次的分母。LLM 审计不改变分母。
- **每千有效词次（‰）**：`原始次数 ÷ 该篇有效词数 × 1000`。用于重叠词两篇之间的密度比较，避免文章长短差异直接左右排序。
- **词型 Jaccard**：`交集词型数 ÷ 并集词型数`。基于机械词频词表计算，不受 LLM 审计删词影响；审计结果只影响主图取词。

## 双通道候选池

- 机械词频通道：`count_frequencies.py` 输出 `mechanical_candidates.json`。
- LLM 独立分词通道：LLM 在不看机械候选的前提下读原文，输出 `llm_extracted_terms.json`（原词 + 原文证据）。
- `merge_channels.py` 逐字校验后取并集，生成 `unified_candidates.json` 与 `channel_comparison.csv`，标记 `source_mechanical`、`source_llm`、`count_method`。
- 机械已有词用机械计数；LLM 独有短语用原文精确子串出现次数计数（`llm_phrase_substring`）。
- `audit.candidate_pool_size` 默认 `0`：保留全部机械词作为候选，不按频次截断，质量优先。
- `audit.variant_pool_size` 默认 `0`：保留全部字符串包含候选，不按分数截断。
- 正数表示用户显式设置的候选上限，仅在明确需要缩小审阅范围时使用。

## 选词规则

- 左侧独有：`count_a > 0` 且 `count_b == 0`，按原始次数降序取前 `selection.unique_each` 个。
- 右侧独有：`count_b > 0` 且 `count_a == 0`，按原始次数降序取前 `selection.unique_each_b` 个。
- 重叠：两侧计数均大于 0，按两侧每千词次的平均值降序取前 `selection.overlap` 个。
- 只展示审计决定为 `keep` 的词；`exclude`、`review`、未审计的词不入图，但在 `audit_merged.csv` 中留存。
- `--mode surface` 使用审计后的原始词形计数；`--mode concept` 再把审计表中 `canonical` 指向同一词条的记录合并计数。两种结果都可输出，主图使用配置中的 `selection.count_mode`。

## 版式

- 固定画布 1600×1000，两个横向椭圆相交，形成左独有、重叠、右独有三大区域；重叠区位于交集。
- 顶部居中为标题，左上为方法说明，右上为总体统计；区域名称与小字文章名在椭圆上方，分别标注左/中/右区域。
- 词条分高/中/低三阶：字号、字重、颜色深度随频次降低；每个区域内按频次从中心向外排列。
- 三区颜色区分：左侧蓝色、重叠紫色、右侧赭橙色；背景为低饱和浅色。
- 重叠词的计数写作 `A侧每千词次/B侧每千词次`，分两行放在词下；独有词在词后显示原始次数。
- 布局失败时按字号逐级缩小重试（1.0 → 0.9 → 0.8 → 0.7 → 0.6）；仍失败则报错，不静默丢词。

## 依赖与降级

- Python 依赖：`jieba`；PNG 渲染需要 `playwright` 和可用的 Chromium。
- 没有 LLM 可用时：使用 `build_chart_data.py --no-audit` 生成机械词频基线图，并在方法说明和脚注中明确标注“未做语义校验”。
- 有 LLM 时：先按 `references/llm-extraction-protocol.md` 独立提取词语并运行 `merge_channels.py`，再按 `references/audit-protocol.md` 产出 `llm_audit.json`，最后由程序合并计数。

## 组合结构与概念结构（可选模块）

`analyze_structure.py` 只读取已经入图的词（默认 `chart_data_*.json`），不新增词、不改计数、不改审计结果与主图。

- **组合结构**：同一句内出现的已入图词对，记录 A/B 文各自共现次数、先后顺序、各词句频、PMI、NPMI、Dice 与原文例句。嵌套词按最长非重叠匹配，避免“培养”在“人才培养”里重复计数。
- **概念结构**：以词为节点、以同句共现次数为边权，构建加权共现网络；输出节点度/加权度/中心性、边表，并用确定性贪心模块度算法聚类概念簇。
- **参数**：`structure.min_pair_count` 控制组合表最低同句共现次数（默认 2）；`structure.min_edge_weight` 控制概念网络最低边权（默认 2）。若阈值导致没有边，网络会自动回退到最低权重 1。
- **口径边界**：组合结构描述“同句共现/顺序”，概念结构描述“共现网络与簇”，不是句法依存分析，也不替用户判断语义等价；语义归并仍以 `canonical` 审计结果为准。