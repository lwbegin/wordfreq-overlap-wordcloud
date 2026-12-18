# LLM 独立分词通道协议

本步骤与机械词频通道**相互独立**：先在不查看 `mechanical_candidates.json`、不查看机械词频次数的前提下，由 LLM 直接阅读清洗后的两篇正文，提取承载文章主题、观点、方法、机制、政策或关键关系的词语与短语。

## 硬性约束

- **只能提取原文原词**：`term` 必须在 `cleaned_a.txt` 或 `cleaned_b.txt` 中逐字出现，不得改写、缩写、扩写、纠错、翻译或凭知识补词。
- **证据必须逐字来自原文**：`evidence_a` / `evidence_b` 填该词所在的连续原文片段，不得改写或补全；该侧没有出现就留空。
- **不输出词频、不排序造数**：本步骤只负责提出候选词与证据，频次一律由后续程序统计。
- **可以提取机械分词容易切碎的多字词或短语**，但前提是它们本身是原文连续存在的表达。
- **不得输出候选池外的新词**：本文件产出的词就是 LLM 通道候选；后续合并与审计阶段会用程序逐字验证原文。
- 如果某个词只是泛泛而谈、离开上下文没有稳定含义，可以不提；审计阶段还会再判断价值高低。

## 输出文件

写入 `<output_dir>/llm_extracted_terms.json`：

```json
{
  "terms": [
    {
      "term": "原文中的原词或短语",
      "evidence_a": "文章A中逐字出现的原文片段",
      "evidence_b": "文章B中逐字出现的原文片段",
      "category": "核心概念",
      "reason": "为什么认为是主题相关词语"
    }
  ],
  "notes": []
}
```

字段说明：

- `term`：必填，必须逐字来自原文。
- `evidence_a` / `evidence_b`：该词在对应文章出现时必须给出逐字原文片段；未出现留空。
- `category`：可选，如 `核心概念`、`政策制度组织`、`方法工具`、`机制关系`、`语境特征` 等。
- `reason`：可选，简短说明提取理由。
- 重复的 `term` 只保留一条。

## 与机械通道的关系

后续 `merge_channels.py` 会：

1. 逐字验证每个 LLM `term` 与 `evidence` 是否真实存在于清洗文本；
2. 把机械候选与 LLM 候选取并集，标记 `source_mechanical` / `source_llm`；
3. 对机械已有词使用机械计数；对只有 LLM 提出的短语，用原文精确子串出现次数计数（`count_method=llm_phrase_substring`）；
4. 产物 `unified_candidates.json` 和 `channel_comparison.csv` 交给下一阶段 LLM 价值审计。

若 LLM 词或证据校验不通过，`merge_channels.py` 会报错中止，不会进入图表。

## 单篇模式字段差异

单篇文章模式同样遵循上述全部规则，只是只读一个清洗文本（`cleaned_<id>.txt`），并把 `evidence_a` / `evidence_b` 合并为一个 `evidence` 字段：

```json
{
  "terms": [
    {
      "term": "原文中的原词或短语",
      "evidence": "该词所在的一整段连续原文片段",
      "category": "核心概念",
      "reason": "为什么认为是主题相关词语"
    }
  ],
  "notes": []
}
```

单篇模式的合并程序是 `merge_single_channels.py`；它同样逐字校验 `term` 与 `evidence`，不通过则中止。