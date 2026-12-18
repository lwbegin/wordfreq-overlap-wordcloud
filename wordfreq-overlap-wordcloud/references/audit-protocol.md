# LLM 语义审计协议

## 绝对约束：禁止编造

- **候选池是唯一词表。** `word` 必须逐字复制自 `unified_candidates.json`（机械词频候选与独立 LLM 分词候选的并集）；不得添加、改写、缩写、扩写或替换任何词条。
- **证据必须是原文原句片段。** `evidence_a` / `evidence_b` 必须是 `cleaned_a.txt` / `cleaned_b.txt` 中连续出现的原文片段，不得改写、拼接、补全或使用省略号。
- **`canonical` 必须是原文出现过的表达。** 不能为了归并而造一个原文没有的新词条。
- **本环节只输出语义判断，不输出新词频。** 不修改 `count_a` / `count_b` / `per1000_*`。
- 程序会在 `build_chart_data.py` 中做强制校验：任何候选池外的 `word`、原文找不到的 `canonical` 或无法逐字匹配的证据都会直接报错，构建中止，不会静默入库。
- 如果怀疑分词漏掉了重要术语，只把怀疑写入顶层 `notes`，由人工决定是否补词典后重跑；**不得自行新增候选词**。

## 角色边界

LLM 只做语义判断，不改数字：

- 不新增或删除词频，不修改 `count_a` / `count_b` / `per1000_*`。
- 只审计 `unified_candidates.json` 里的候选词；候选来自两条独立通道：机械词频通道（`source_mechanical`）和 LLM 独立分词通道（`source_llm`）。
- 需要判断词义或找证据时，回到 `cleaned_a.txt`、`cleaned_b.txt` 查原文。
- 所有判断写入 `<output_dir>/llm_audit.json`，不直接改图表数据。
- 不预置任何领域词表或案例专用变体表。

## 双通道价值校验

- `unified_candidates.json` 中 `source_mechanical=true && source_llm=true` 表示机械分词与 LLM 独立提取都识别到的词；这类词优先核对价值与证据。
- `source_mechanical=true && source_llm=false` 是机械通道独有候选；按是否承载主题概念/方法/机制判断保留或剔除。
- `source_mechanical=false && source_llm=true` 是 LLM 通道独有短语，通常由机械分词切碎；必须逐字核对原文出现与证据后再判断其价值。
- `count_method=mechanical_token` 的计数来自机械分词；`count_method=llm_phrase_substring` 的计数来自原文精确子串出现次数。
- 不因来源通道本身给高分：两个通道都识别到但语境空泛的词仍可 `exclude`；只有单通道识别、但证据充分且承载核心概念/方法/机制的词可以 `keep`。

## 判定规则

对每个候选词给出一个 `decision`：

- `keep`：承载文章主题的概念、术语、方法、工具、政策/制度/组织名称、机制关系表达；离开这篇文章仍有稳定含义，能帮助比较两篇文章的用语侧重。
- `exclude`：泛化功能词、连接词、代词、普通的“推进/实现/构建/完善”等空泛动作词、切分碎片、纯数字、只在一次局部举例中出现且不构成稳定概念的语境短语。
- `review`：语义或证据不足，暂时不能确定；不进入主图，留给人工复核。

判定要写 `category`、`reason` 和原文证据：

- `category` 可使用：`核心概念`、`政策制度组织`、`方法工具`、`机制关系`、`语境特征`、`泛化功能`、`碎片噪声`、`其他`，也可用更贴切的简短类别。
- `evidence_a` / `evidence_b` 填候选词在对应清洗文本中最短、能支撑判断的原文片段；该侧没有出现就留空字符串。不要编造引文。
- 只在词确实出现于文本时填写证据；不要把候选词强行解释成文本没有的含义。

## 嵌套词与同义变体

`variant_candidates.csv` 只按字符串包含关系列出候选，不代表自动归并。

对每一对“短词是长词子串”的候选，必要时在短词或长词的审计记录里写：

- `relation`：`none` | `synonym` | `abbreviation` | `containment` | `uncertain`
- `canonical`：若确认两者应合并计数，填最终承载合计频次的词条；否则留空。

判断原则：

- 只是字面包含、但语义不同的两个概念（例如中心词加了限定修饰后成为另一概念），`relation=none`，不要合并。
- 若长表达只是把同一核心概念放进行动名、政策名或组织名中，且分析目的是统计核心概念的覆盖，可用 `relation=containment` 并把 `canonical` 指向核心概念；但这必须由原文证据支持，并会在审计表留痕。
- 同义、缩写变体可以把 `canonical` 指向其中更规范、更通用的词条。

## 输出文件格式

写入 `<output_dir>/llm_audit.json`：

```json
{
  "items": [
    {
      "word": "候选词原文",
      "decision": "keep",
      "category": "核心概念",
      "reason": "简短说明为什么保留或剔除",
      "evidence_a": "文章A中的原文证据片段",
      "evidence_b": "",
      "canonical": "",
      "relation": "none"
    }
  ],
  "notes": []
}
```

要求：

- 每个候选词至少有一条记录；`word` 必须与 `unified_candidates.json` 中完全一致，禁止新增候选池外的词。
- `decision` 只能是 `keep` / `exclude` / `review`。
- `evidence_a` / `evidence_b` 必须逐字复制原文连续片段，程序会校验；匹配失败会导致构建报错。
- `canonical` 为空或必须是原文出现过的原词，且需要原文证据支撑。
- 若怀疑分词漏掉了重要术语，不要自行造词改数；把怀疑写入顶层 `notes`，由人工决定是否补词典后重跑。

## 人工复核

人工可新建 `<output_dir>/human_overrides.csv` 覆盖 LLM 结论：

```csv
word,decision,canonical,note
某词,keep,,人工确认保留
另一词,exclude,,人工确认剔除
```

同一 `word` 的人工决定优先于 `llm_audit.json`，并写入 `audit_merged.csv` 留痕。

## 单篇模式字段差异

单篇文章模式只审计一个文章的候选池，`evidence_a` / `evidence_b` 合并为单个 `evidence` 字段，其余判定原则不变：

```json
{
  "items": [
    {
      "word": "候选词原文",
      "decision": "keep",
      "category": "核心概念",
      "reason": "简短说明为什么保留或剔除",
      "evidence": "该词所在的一整段连续原文片段",
      "canonical": "",
      "relation": "none"
    }
  ],
  "notes": []
}
```

单篇模式的构建程序是 `build_single_chart_data.py`；它同样校验候选池、逐字证据与 `canonical`，并拒绝任何编造词。