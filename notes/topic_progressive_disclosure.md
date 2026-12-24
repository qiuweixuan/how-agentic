# 专题深挖：渐进式披露（Progressive Disclosure）的核心算法与工程实现

> 关联主线：`[chapter01.md`（1.2.2 延伸专题）](chapter01.md)  
> 关联源码：第 2 章 [`discovery.py`](../code/chapter02/travel_assistant/plugins/discovery.py) · 第 3 章 [`docs/zh/part01/chapter03.md`](../docs/zh/part01/chapter03.md)（`3.3`–`3.4`）· 第 4 章 [`fusion.py`](../code/chapter04/travel_assistant/fusion.py)

---

## 一、整体视角：渐进式披露是一套「四阶段算法管线」

工程上的渐进式披露并不是某一个单一函数，而是围绕**“有限上下文窗口（RAM）vs 海量外部状态（Disk）”**矛盾构建的一套四阶段算法管线：

```mermaid
flowchart TB
    P1["1. 轻量索引投影<br/>（延迟可见集合 / 元数据摘要）"]
    P1 --> P2["2. 路由与多路召回精排<br/>（BM25 + 向量 + RRF + 重排 / 树搜索）"]
    P2 --> P3["3. 预算优先级装箱<br/>（硬约束保护 + 倒序贪心装填）"]
    P3 --> P4["4. 换出压缩与内容寻址回读<br/>（SHA-256 归档句柄 + 按需取回原文）"]
```

下面按**从轻量到复杂**的顺序，拆解 5 套最核心、最常用的底层算法实现。

---

## 二、算法 1：延迟可见集合与两阶段模式展开（Lazy Tool / Skill Visibility）

> **适用场景**：工具（Tools / MCP）或 Agent Skills 数量增多时，避免一次性将全部 JSON Schema 或操作手册塞进上下文。  
> **仓库对应实现**：[`code/chapter02/travel_assistant/plugins/discovery.py`](../code/chapter02/travel_assistant/plugins/discovery.py)

### 核心数据结构

在全量工具登记表 `Registry` 之上，叠加一层极轻量的**动态可见集合** `visible: set[str]`：

- **初始状态**：`visible = {"discover_tools"}`（只向模型暴露 1 个元工具入口）；
- **两层投影**：
  - **目录投影（L1）**：只返回 `(name, 1-line description)`，单次空间从 `O(N × S_schema)` 降到 `O(N × S_brief)`；
  - **完整展开（L2）**：仅当模型显式申请某几个工具名后，才把它们的完整 JSON Schema 放入下次调用的 `tools` 列表。

### 核心伪代码

```python
class ToolRegistry:
    def __init__(self):
        self.tools = {}                      # name -> (brief_desc, json_schema, fn)
        self.visible = {"discover_tools"}    # 初始仅开放发现入口

    def discover_tools(self, names=None):
        if not names:
            # L1: 返回轻量目录（仅名称 + 简短用途）
            return [{"name": k, "desc": v[0]} for k, v in self.tools.items() if k != "discover_tools"]
        if any(n not in self.tools for n in names):
            return {"ok": False, "error": "unknown_tool"}
        # L2: 按需激活可见性，并返回完整参数定义
        self.visible.update(names)
        return [self.tools[n][1] for n in names]

    def definitions_for_model(self):
        # 每次组装模型输入时，只序列化已激活的工具 Schema
        return [self.tools[n][1] for n in self.visible]

    def execute(self, name, args):
        # 安全硬边界：未经过发现激活的工具不允许直接执行
        if name not in self.visible:
            return {"ok": False, "error": "tool_not_loaded"}
        return self.tools[name][2](**args)
```

### 规模升级（当工具数 `N > 100` 时）

当工具池大到连 L1 轻量目录都占满数千 Token 时，把 `discover_tools()` 的无参全量目录升级为 **带查询词的检索（Tool RAG）**：`search_tools(query, top_k=5)`，底层直接复用下面的**算法 2（混合召回）**，只把最相关的 Top-K 工具摘要先暴露给模型。

---

## 三、算法 2：粗排召回 → RRF 融合 → 精排重打分（Hybrid Retrieval & Rerank）

> **适用场景**：从大规模文档库、代码库或长期记忆中，精准定位值得加载到 L2 的少量片段（Chunk）。  
> **仓库对应实现**：[`code/chapter04/travel_assistant/fusion.py`](../code/chapter04/travel_assistant/fusion.py) 与 `retrieval.py`

这套经典的 **三段漏斗** 本身就是计算开销上的渐进式披露——先用低成本算法从百万级候选筛到百级，再用高精度模型从十级挑出 Top-K 送入上下文：

1. **第一路粗排：稀疏词法检索（BM25 / 倒排索引）**
   - 按词频（TF）、逆文档频率（IDF）和文档长度归一化打分
   - **优势**：对精确符号（函数名 `login_timeout`、错误码 `400`、专有名词、日期）命中极准，耗时毫秒级。
   - **算法原理示意图**：
     ```mermaid
     flowchart TB
         Q["查询 Query 分词"] --> INV["倒排索引快速召回<br/>（只扫命中查询词的候选文档）"]
         INV --> F1["稀缺度加权 IDF<br/>（越少见的词权重越高）"]
         INV --> F2["词频饱和（k1）<br/>（防刷词，高频收益封顶）"]
         INV --> F3["长度归一化（b）<br/>（惩罚超长文档，保护精准短文）"]
         F1 --> SUM["各词项加权求和 → 排序输出 Top-K"]
         F2 --> SUM
         F3 --> SUM
     ```
   - **选择原因**：相比传统 TF-IDF 解决了“堆词刷分”和“长文档占便宜”问题，且纯 CPU 毫秒级精确命中字面符号，刚好补齐向量检索的语义模糊盲区。
   - **深入原理**：倒排索引的存储结构与压缩技巧、BM25 三项修正的完整推导与数值实验，见独立专题：[《BM25 与倒排索引的原理与精妙之处》](topic_bm25_inverted_index.md)。
2. **第二路粗排：稠密向量检索（Embedding + ANN，如 HNSW 图索引）**
   - 把 Query 和文档块映射为向量，通过近似最近邻（HNSW，查询复杂度 `O(log N)`）计算余弦相似度；
   - **优势**：能召回字面不重合但语义相近的内容（例如搜“步行太累”召回“3 公里上限”）。
3. **无量纲融合：RRF（Reciprocal Rank Fusion，倒数排名融合）**
   - **为什么必须请两位不同的裁判来融合？**
     - 两位裁判的**评判维度天然互补，单靠谁都会漏掉关键信息**：
       - **裁判 A（BM25 · 词法硬匹配）**：只认**字面精确凭证**（函数名 `login_timeout`、错误码 `400`、订单号），绝不张冠李戴；但盲区是**换个说法就不认识**（搜“走路别太累”匹配不到“步行上限 3 公里”）。
       - **裁判 B（向量 · 语义理解）**：只看**意思像不像**，极擅长同义改写与模糊提问；但盲区是对精确符号、版本号、罕见变量名容易**“大概像却认错人”**。
     - 因此需要让两位裁判**各自按自己的专长独立初选出一份榜单**，再把两份结果合二为一，兼顾“字面准”与“语义全”。
   - **合榜难题与 RRF 的解法（两位打分标准不同的裁判怎么合榜？）**：
     - 两位裁判不仅评判视角不同，连**量纲（取值范围）也完全不兼容**：BM25 打的是无上限的绝对分（如 `18.5`、`12.0`），向量检索打的是 `0~1` 的相似度（如 `0.82`、`0.79`），**直接相加会被 BM25 碾压，手动调权重又极难泛化**。
     - RRF 的绝招是**抛弃原始分数，只看各路名次**，按 `1 / (k + 名次)` 换算成统一积分再累加（经验常数 `k = 60`，且天然支持继续接入第 3、第 4 位裁判，如时间新鲜度榜、代码依赖榜）：
       ```text
       RRF(d) = ∑ 1 / (k + rank_r(d))    （通常 k = 60）
       ```
     - **直观例子**：文档 A 在 BM25 排第 1、向量排第 100，得分 `1/61 + 1/160 = 0.0226`；文档 B 在 BM25 排第 3、向量排第 2，得分 `1/63 + 1/62 = 0.0320` → **两位裁判都认可的“共识文档 B”轻松反超单科偏科的 A**。
     - **为什么要加 `k = 60`？** 平滑头部名次差距（防止不加 `k` 时第 1 名 `1/1=1.0` 直接碾压第 2 名 `1/2=0.5` 造成单一裁判霸榜）。
4. **精排披露（可选）：Cross-Encoder 重排（Reranking）**
   - **通俗理解（海选看简历标签 vs 终面逐字细聊）**：
     - 前面的向量粗排用的是 **双塔模型（Bi-Encoder）**——文档和问题各自独立压缩成向量、只比夹角，**快到毫秒级扫百万文档，但问题和文档从未“真正见面细读”**，容易把主题相近但逻辑相反的片段召回来（如问“怎么关闭超时”，召回“怎么开启超时”）。
     - **Cross-Encoder（交叉编码器）** 则是把 `[问题 + 候选片段]` **拼在同一段输入里送进模型**，让注意力机制在问题的每个词与文档的每个词之间逐字交叉比对，精准判断到底能不能回答问题。
     - **为什么只在最后一步用？** 因为太贵太慢——全库百万文档两两拼接根本算不动；只让它细审 RRF 筛出来的 **Top-20 候选**，精准挑出 **Top-3~5** 送进昂贵的 LLM 上下文。
   - **为什么标记为「可选」（什么时候才需要加？）**：
     - 上线初期仅靠 `BM25 + 向量 + RRF` 通常就能拿到 80%+ 效果，且强 LLM 本身自带一定抗噪能力（多喂几条也能自己滤掉废话）。
     - 只有在以下 3 种情况才值得引入重排：
       1. **“答案已经捞进前 20 条，却老排不进前 3 条”**
          - **表现**：前 20 条召回率（`Recall@20`）很高，但前 3 条命中率（`Precision@3`）上不去——正确答案老卡在第 7~15 名，只取前 3 条喂给模型时刚好被截掉。
          - **注意**：如果连前 20 条里都没答案，加再贵的重排也无用，应先回去修切片或粗排。
       2. **文档存在大量字面极像、但逻辑相反的条款**
          - **例如**：用户问“拆封后的食品能 7 天无理由退货吗？”，粗排只看词重合与大意，容易把“普通商品支持 7 天退货”排在“拆封食品不支持退货”前面；Cross-Encoder 逐词比对能精准抓出否定与例外条件。
       3. **下游使用小模型或 Token 预算极紧**
          - **原因**：小模型抗噪弱，多塞几条无关段落就容易答歪。
          - **权衡**：先用廉价重排滤出最干净的 2~3 条，比直接换更贵的生成模型划算。

### 面试视角汇总：为什么要用「BM25 + 向量 + RRF + Cross-Encoder（可选）」多级漏斗？

> **一句话总纲**：本质是在 **召回率（不漏）、准确率（不错）、延迟与成本（够快）** 的三角矛盾中做分层权衡——用最便宜的算法大范围撒网，必要时用更贵的模型小范围精选，每一层都在精准补上一层的短板：

1. **为什么不单用向量，而要加 BM25？**
   - **短板互补**：向量懂语义同义词，但对精确符号（函数名、报错码、版本号、编号）容易模糊；BM25 恰恰相反，只认字面凭证、纯 CPU 毫秒级精确命中。
   - **核心收益**：双路并联，先把**“不漏掉（召回率）”**拉满。
2. **为什么用 RRF 而不是直接加权求和？**
   - **痛点**：两路分数取值范围完全不兼容（BM25 无上限、向量在 `0~1`），直接相加会失衡，人工配权重又极难跨场景泛化。
   - **解法**：RRF 抛弃原始分、只按各路名次换算积分相加。
   - **核心收益**：**零调参、抗异常高分干扰**，天然抬升两位裁判都认可的共识文档。
3. **Cross-Encoder 重排为什么设为可选、何时开启？**
   - **默认策略**：上线初期 `BM25 + 向量 + RRF` 已够用，强 LLM 也能容忍少量噪音，不必过度设计。
   - **开启信号**：评测发现正确答案已进前 20 却总被挤出前 3、业务条款存在微妙否定/例外逻辑，或为了省 Token / 照顾小模型必须只喂最精准的 2~3 条。
   - **核心收益**：只对 Top-20 做逐词交叉精排，花几十毫秒可控开销把最终送入 LLM 的**准确率**拉满。

---

## 四、算法 3：带硬保护的 Token 预算贪心装箱（Priority-Bounded Budget Packing）

> **适用场景**：上下文窗口容量有限，决定每轮哪些信息留在当前上下文、哪些优先淘汰或降级压缩。  
> **仓库对应实现**：第 3 章 `ContextBuilder.build`（见 [`docs/zh/part01/chapter03.md`](../docs/zh/part01/chapter03.md) `3.3.4`）

### 算法建模

设模型输入窗口上限为 `C_max`，为本轮输出与下一次工具返回预留缓冲 `R_reserve`，则有效输入预算为：

```text
B = C_max - R_reserve
```

将所有待装配信息划分为**两个优先级层级**：

- **必选层（Pinned / 不可换出）**：`system` 规则 + `tools` 定义 + 显式任务状态 `TaskState`（目标/硬约束） + `current_turn`（当前问题与本轮新工具结果）；
- **可选层（Evictable / 可压缩可换出）**：历史旧轮次 `older_turns`。

### 算法流程（分层 + 倒序贪心 + 正序还原）

```python
def build_context(history, tools, state, max_input_tokens, reserve):
    system, turns = split_turns(history)
    older, current = turns[:-1], turns[-1]
    budget = max_input_tokens - reserve

    # 1. 强校验必选层：绝不为了凑预算而静默丢弃硬约束或本轮最新依据
    required = system + [state.message()] + current
    if estimate_tokens(required, tools) > budget:
        raise InputTooLong("Required context exceeds budget")

    # 2. 按时间从近到远（Recency-first）对旧轮次先压缩再贪心装箱
    selected = []
    for turn in reversed(older):
        candidate = compact(turn)   # 超长旧工具结果降维成预览+归档句柄
        trial = system + candidate + selected + [state.message()] + current
        if estimate_tokens(trial, tools) > budget:
            break                   # 装不下即停，避免破坏连续历史局部性
        selected = candidate + selected  # 头插还原原始时间正序

    return system + selected + [state.message()] + current
```

### 工程进阶：兼顾 KV Cache 的「高水位批量折叠」

如果每一轮都微调删除最早的一条旧消息，会导致整个 Prompt **前缀每一轮都在变**，Prefix KV Cache 命中率直接归零！

- **优化策略（High-Watermark Compaction）**：平时保持前段严格不变（Append-only，吃满 KV Cache）；只有当总 Token 触达高水位线（如 80% 预算）时，才一次性将较早的若干轮批量折叠压缩，回落到低水位线（如 50%），之后继续稳定追加。

---

## 五、算法 4：内容寻址归档与句柄回读（Content-Addressed Compaction & Readback）

> **适用场景**：将旧轮次中超长的工具输出（网页正文、大段 API JSON、日志）换出到外存，同时保证模型在后续需要核对细节时能**无损、可信地取回原文**。  
> **仓库对应实现**：第 3 章 `compact` 与 `Archive`（见 [`docs/zh/part01/chapter03.md`](../docs/zh/part01/chapter03.md) `3.4.1`–`3.4.2`）

### 核心算法（类 Git Blob 的内容寻址存储 CAS）

1. **换出（Compaction）**：
   - 遍历旧轮次消息，仅当 `role == "tool"` 且 `len(content) > threshold` 时触发；
   - 计算内容哈希作为唯一不可变句柄：`key = sha256(content)`，写入外部归档 `archive/{key}`；
   - **原地替换为短预览 + 句柄**，但**严格保留原有的 `role` 和 `tool_call_id`**（避免破坏 OpenAI 等协议的请求/响应配对结构）。
2. **回读（Readback）**：
   - 注册 `read_archive(archive_key)` 为标准工具；
   - 模型看到预览缺失关键数字/条件时发起调用 → 程序校验 `archive_key` 格式（防路径穿越）→ 读出文件 → **重算哈希校验 `sha256(text) == archive_key`** → 作为新工具结果写回上下文。

```python
def compact(turn, archive, threshold=500):
    result = copy(turn)
    for msg in result:
        if msg["role"] == "tool" and len(msg["content"]) > threshold:
            key = archive.save(msg["content"])      # key = sha256(content)
            msg["content"] = (
                f"[已归档，共 {len(msg['content'])} 字符；前 200 字预览]\n"
                f"{msg['content'][:200]}...\n"
                f"如需核对完整原文，请调用 read_archive(archive_key='{key}')"
            )
    return result
```

### 为什么必须用「内容哈希」而不是「原文件路径 / URL」？

- **天然去重**：重复查到的同一份长文本只存一份；
- **不可变快照（Immutable Snapshot）**：外部网页或磁盘文件随时可能被修改，内容哈希保证回读的一定是**当时做判断所依据的那份精确历史原文**，且能校验防篡改。

---

## 六、算法 5：分层树索引与启发式树导航（Hierarchical Tree Traversal）

> **适用场景**：超长结构化文档（百页技术规范、财报、大型代码库）——传统固定长度切块（Fixed-size Chunking）容易把上下文截断、丢掉所属章节关系。

### 算法思路（如 RAPTOR / 目录树索引 / PageIndex）

1. **离线建树（Bottom-Up 摘要聚合）**：
   - 叶子节点 = 原始段落 / 函数代码；
   - 内部节点 = 子节点集合的结构化标题 + 紧凑摘要；
   - 根节点 = 顶层目录大纲（L1 索引）。
2. **在线披露（Top-Down 启发式剪枝搜索）**：
   - 将 LLM 本身作为**启发式分支选择器（Heuristic Pruning Function）**：
     - Step 1：把根节点的一级目录交给模型 → 模型选出最相关的 1~2 个子树；
     - Step 2：只展开选中子树的二级摘要（L2）→ 模型进一步定位具体叶子节点；
     - Step 3：只加载最终命中的少数叶子原文（L3）。
   - **复杂度**：对于深度为 `D`、平均分支数为 `B` 的文档树，模型仅需读取约 `O(D × B)` 个轻量节点，而无需扫描全部 `O(B^D)` 篇原文，同时完整保留了从根目录到叶子的层级语义路径。

---

## 七、五类核心算法选型速查表

| 算法机制 | 核心数据结构 / 数学工具 | 解决的披露层级 | 主要代价 / 权衡 | 典型落地场景 |
| --- | --- | --- | --- | --- |
| **1. 延迟可见集合** | `Registry` + `visible: set` | L1 目录 → L2 完整 Schema | 多 1 轮发现调用；若漏选工具会导致任务失败 | Agent Skills、MCP / 多工具接入 |
| **2. 混合召回 + RRF + 重排** | 倒排索引(BM25) + HNSW 向量 + RRF + Cross-Encoder | 海量外存 → Top-K 局部片段 | 需维护离线索引；切块粒度影响召回质量 | 知识库 RAG、大代码库搜索、长期记忆 |
| **3. 预算优先级装箱** | 分层队列 + Tokenizer 估算 + 高水位折叠 | 控制 RAM（当前上下文）不溢出 | 估算值与服务端真实计费略有偏差；频繁裁剪伤 KV Cache | 长对话上下文构建（`ContextBuilder`） |
| **4. 内容寻址归档回读** | CAS 哈希存储（SHA-256）+ 句柄工具 | RAM 换出到外存 + 按需 L3 无损回查 | 回读额外耗 1 轮调用且原文可能再次触及预算上限 | 超长工具返回压缩、摘要原文核查 |
| **5. 分层树导航** | 多叉摘要树 + LLM Top-Down 剪枝 | 章节大纲 → 小节摘要 → 叶子原文 | 串行多跳延迟较高（深度 `D` 决定轮数） | 超长 PDF / 法律条文 / 规范手册深度阅读 |

---

## 八、实战补充：检索模块的三档工程选型策略

真实工程中不应一上来就盲目堆满 `BM25 + HNSW + RRF + Cross-Encoder` 全套组件，而是按**数据形态、规模与变动频率**分级演进：

### 第一档：代码库 / 本地高频变动文档（几百 ~ 几千文件）
- **首选方案**：**Agentic Search（目录探索 + `ripgrep` 精确搜索 + 按需读取片段）**，不上离线向量库。
- **核心原因**：
  1. 高频改动的本地文件维护向量索引同步成本极高，稍有滞后就会搜出过时内容；
  2. `ripgrep` 毫秒级全扫、零运维负担、精准定位行号；
  3. 强 LLM 具备多轮改写查询词的能力（搜不到 `timeout` 会自主换搜 `ttl` / `expire` / `deadline`），把“语义扩展”交由运行时动态完成（Cursor、Claude Code 等 Coding Agent 主力路线）。

### 第二档：中大规模知识库 / 客服文档 / 跨会话记忆（数万 ~ 百万级，变动慢、口语提问多）
- **首选方案**：按 **V0 → V1 → V2 → V3** 渐进上线，优先使用单引擎减少运维复杂度：
  - **V0（先立底子，收益最高）**：做好**元数据硬过滤**（按时间、模块、版本先筛掉 95% 无关文档）与**高质量切片**（小块带章节路径前缀索引 + 命中后返回完整父段落，避免把前提与例外切碎）；
  - **V1（快速拿 80% 效果）**：基于成熟单引擎（如 PostgreSQL `pgvector` + 全文检索，或 Elasticsearch）直接跑通 **BM25 + 向量 + RRF**；
  - **V2（按评测数据补精排）**：若线下评测显示正确答案已进 Top-20 却排在 Top-5 之外，再引入 **Cross-Encoder 重排**；
  - **V3（补查询理解）**：针对多轮对话中的模糊指代，在检索入口增加轻量 **Query Rewrite**。

### 第三档：强结构化超长文档（百页规范、财报、法律条文）
- **首选方案**：先走**目录树剪枝（算法 5）**定位 1~2 个目标章节，再在该子树范围内做局部检索。
- **核心原因**：这类文档高度依赖章节层级与上下文逻辑，机械按固定长度切块极易断章取义，先按目录缩小作用域准确度远高于全库切块硬搜。

> **一句话选型原则**：能用「Agentic Search + 元数据过滤」零索引解决就不强上向量库；规模大、口语语义多再上「BM25 + 向量 + RRF」；Top-20 有答案但 Top-5 排不上时再补「Cross-Encoder 重排」——并且永远先把**切片与章节上下文补全**做好。
