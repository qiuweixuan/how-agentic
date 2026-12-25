# 第 2 章：工具与执行 — 学习笔记

> 正文：[`docs/zh/part01/chapter02.md`](../../docs/zh/part01/chapter02.md) ｜ 代码：[`code/chapter02/README.md`](../../code/chapter02/README.md)

**本章主线**：当 Agent 从第 1 章的「只读资料 + 聊天回答」演进到「**真正改写外部状态** + **接入外部生态** + **组织任务方法**」时，核心行动循环 [`agent_loop`](../../code/chapter02/travel_assistant/loop.py#L3-L15) 几乎**一字未改**，所有能力演进都落在**工具侧**与 **Harness 组装层**。

---

## 2.1 Harness 与运行循环

### 2.1.1 循环与组件的分工

- **核心判断原则**：每次给 Agent 扩展新能力时，先区分它改动的是哪一层：
  - **改变循环的控制逻辑**（怎么调、何时停、串行还是并发）→ 需要修改 `agent_loop`；
  - **改变外围组件的具体实现**（换模型、换数据源、加工具、接外部服务）→ 只改外围组件，循环原样复用。
- **两个解耦边界**：[`agent_loop`](../../code/chapter02/travel_assistant/loop.py#L3-L15) 只通过两个回调与外界交互：
  - `model(messages)`：传入当前消息，返回一条 `assistant` 回复（文本或 `tool_calls`）；
  - `run_tool(call)`：传入一条工具调用请求，执行并返回字符串结果。
- **不改循环即可演进的典型能力**（前提是在接入层完成参数与返回格式的转换）：
  - 更换底层模型服务；
  - 将本地文件读取替换为远程或 MCP 资料查询；
  - 新增行程读写等本地工具；
  - 挂载 Skill 操作指导或工具按需发现入口。

### 2.1.2 工具执行器与登记表（`ToolRegistry`）

第 1 章把工具定义（`TOOLS`）与工具分发（`run_tool` 的 `if/elif` 分支）分开维护，工具增多后容易漏同步、产生声明与实现漂移。第 2 章将其收口到 [`ToolRegistry`](../../code/chapter02/travel_assistant/registry.py#L7-L53) 单一真相源：

![Harness 中的运行循环与工具登记表协作关系](../assets/ch02-harness-tool-registry.svg)

- **三个核心方法**：
  - [`add(name, description, parameters, handler)`](../../code/chapter02/travel_assistant/registry.py#L15-L19)：
    - 拒绝重复注册同名工具；
    - 立即执行 `Draft202012Validator.check_schema(parameters)`，在**启动期（Fail-fast）**验证 Schema 本身合法，避免错误拖到运行时。
  - [`definitions()`](../../code/chapter02/travel_assistant/registry.py#L21-L28)：
    - 按当前可见集合 `visible` 动态导出模型接口所需的工具说明；
    - 可执行函数留在宿主内存，永不发送给模型。
  - [`execute(call)`](../../code/chapter02/travel_assistant/registry.py#L30-L53)：
    - 直接作为 `agent_loop` 的 `run_tool` 回调；
    - 统一收口预算检查、加载状态核对、JSON 解析、Schema 校验与异常脱敏。

#### 辨析：`ToolRegistry` 是策略模式吗？

不是标准的策略模式，更准确地说是 **注册表（Registry）+ 表驱动命令分发器（Dispatcher / Router）**：

- **为什么看着像**：都用 `dict` 查表消除了 `if/elif`，满足开闭原则（新增工具只需 `add`，不改 `execute`）。
- **核心差异**：
  - **策略模式**：同一职责下的 N 种**可互换算法**，具备**统一函数签名**（二选一）；
  - **工具注册表**：N 种**完全不同的能力**（`read_document` / `search_web` / `save_plan`），**参数签名各不相同**、不能互换，同时还要对外提供自描述 Schema 目录（类似 Web 框架的 Router）。
- **本章真正出现策略替换的位置**：
  - 同名工具 `read_document` 在「本地读取」与「MCP 远程读取」之间二选一（见 [`harness.py`](../../code/chapter02/travel_assistant/harness.py#L48-L53)）；
  - `agent_loop` 的 `run_tool` 槽位在不同执行器（第 1 章分发器 / 第 2 章注册表 / 测试回放桩）之间替换。

### 2.1.3 能力接入与输入组织

第 2 章的工程模块拆分与各自职责：

| 文件 | 核心职责 | 关键入口 |
| --- | --- | --- |
| [`loop.py`](../../code/chapter02/travel_assistant/loop.py) | 行动主循环（与第 1 章保持一致） | `agent_loop` |
| [`model_client.py`](../../code/chapter02/travel_assistant/model_client.py) | 模型请求客户端，接收动态工具定义 | `complete(..., tools)` |
| [`registry.py`](../../code/chapter02/travel_assistant/registry.py) | 工具登记表与统一执行器 | `ToolRegistry.add` / `definitions` / `execute` |
| [`plan_tools.py`](../../code/chapter02/travel_assistant/plan_tools.py) | 带内容版本校验的行程读写工具 | `read_plan` / `save_plan` |
| [`harness.py`](../../code/chapter02/travel_assistant/harness.py) | 组装登记表、系统提示、外部连接生命周期与运行循环 | `create_registry` / `assemble` / `run_agent` |
| `plugins/` | 彼此解耦的可插拔扩展（独立启停、互不导入） | `mcp_bridge.py` / `maps.py` / `skill.py` / `discovery.py` |

> **一句话总结 2.1**：Loop 管节拍，Registry 管收口，Harness 管装配；插件只向 Registry 注册工具（并按需补充系统提示），绝不各自另起循环。

---

## 2.2 工具接口与调用

### 2.2.1 工具的输入与输出设计：接口怎么设计？

给 Agent 定义一个工具（尤其是**有副作用的写操作**），必须**先锚定职责定位，再由此派生入口边界与出口回执**：

![工具接口设计：职责定位、入口四维度与出口回执](../assets/ch02-tool-entry-four-dimensions.svg)

0. **先锚定「职责定位」（设计前提）**：
   - 明确声明工具**负责什么、不负责什么**，以及是**只读查询**还是**有副作用的状态修改**；
   - 举例说明：`read_plan` 定位为“只读本次行程与版本”，`save_plan` 定位为“安全落盘本次行程（不查路线、不改原始资料）”。
1. **再界定「入口边界」（四个维度）**：
   - **调用时机（何时用）**：在什么任务节点下应当触发该工具（如写入前先调 `read_plan` 取版本，方案确定后再调 `save_plan`）；
   - **作用范围（能碰谁）**：工具操作范围，如限定只操作本次运行目录下的 `itinerary.md`；
   - **输入格式（怎么传）**：工具调用应当传入什么字段与类型；
   - **前置条件（何种状态下放行）**：目标虽在作用范围内，但执行修改前必须满足的状态前提（如 `save_plan` 要求携带的 `expected_version` 与磁盘当前版本一致，否则拒绝覆盖）。
2. **最后设计「出口回执」（服务于下一步决策）**：
   - `read_plan`：返回 `{ok, exists, version, text}`（文件尚不存在时返回 `version: "missing"`，供首次新建使用）；
   - `save_plan`：
     - 写入成功 → 返回 `{ok: True, name, version}`，便于继续回读核对；
     - 版本冲突 → 返回 `{ok: False, error: "version_conflict", message: "..."}`，引导模型重新读取再合并。

#### 代码对照：把 ⓪–④ 与出口回执落到 [`plan_tools.py`](../../code/chapter02/travel_assistant/plan_tools.py#L16-L59)

```python
# 一、工具登记（给模型看的说明书：⓪ 职责定位 + ① 调用时机 + ② 输入格式）
name_schema = {"type": "string", "enum": ["itinerary.md"]}
registry.add(
    "save_plan",
    # ⓪ 职责定位 + ① 调用时机：明确干什么、何时调（先读版本，新建传 missing）
    "保存本次行程。先读取版本，再传 expected_version；新建传 missing。",
    # ② 输入格式（JSON Schema）：限定必填字段、非空字符串与枚举值，禁多传字段
    object_schema(name=name_schema, text=TEXT, expected_version=TEXT),
    save_plan,
)

# 二、工具实现（程序硬把关：③ 作用范围 + ④ 前置条件 + 出口回执）
def save_plan(name, text, expected_version):
    # ③ 作用范围（工作区文件合法校验）：只允许本次运行目录的 itinerary.md，拒绝符号链接
    path = path_for(name)
    with lock:
        current = snapshot(path)
        # ④ 前置条件（动态状态核验）：当前磁盘版本必须与预期一致
        if current["version"] != expected_version:
            # 出口回执（拒绝分支）：结构化错误码 + 面向下一步的恢复提示
            return {
                "ok": False,
                "error": "version_conflict",
                "message": "行程已变化，请重新读取后修改。",
            }
        # 全部放行后落盘（临时文件 + os.replace 原子替换，详见 2.3.1）
        ...
        # 出口回执（成功分支）：返回新版本号，供模型下一步调用 read_plan 核对
        return {"ok": True, "name": name, "version": snapshot(path)["version"]}
```

### 2.2.2 工具调用的两层校验：请求能不能执行？

模型生成的工具调用请求不能直接执行，需要经过两层校验：

**1. 静态约束校验（JSON Schema）——参数传得对不对？**

仅依赖输入参数与预定义规则即可完成判断，无需查询外部状态。

由 `ToolRegistry.execute` 统一负责：

- 字段是否齐全（`required`）；
- 参数类型是否正确（`type`）；
- 取值是否符合限制（`enum`、`minLength`）；
- 是否存在未声明的字段（`additionalProperties`）。

**2. 动态前置条件校验（Runtime Check）——当前状态下能不能执行？**

即使参数完全符合 Schema，也需要结合运行时的实际状态判断是否允许执行。

由具体工具函数负责：

- 目标文件是否为符号链接；
- 解析后的路径是否位于允许访问的目录内；
- 文件当前版本是否与预期版本一致。

**以** `save_plan` **的** `expected_version` **参数为例：**

- 静态校验：它是否是一个非空字符串？
- 动态校验：它是否与磁盘上文件的当前版本一致？

同一个参数值，在文件被修改前可以通过校验，修改后却会触发 `version_conflict`。

> **核心区别：静态约束关注参数本身，动态前置条件关注参数与当前环境状态之间的关系。两者都在运行时执行，区别在于是否依赖外部状态。**

### 2.2.3 工具调用的异常处理：出错了怎么办？

当工具调用出现异常时，Harness 需要判断：是直接终止当前行动循环，还是将错误信息反馈给模型，让模型重新决策？

> **口诀：一看系统能不能继续，二看模型还有没有办法。两者皆可则反馈，任一不可则停止。**

```mermaid
flowchart TD
    A("工具调用出现异常") --> B{"继续执行是否<br/>安全、可控且符合全局约束？"}
    B -->|否| C("硬停止 Hard Stop")
    B -->|是| D{"模型是否仍有<br/>合理的决策空间？"}
    D -->|否| C
    D -->|是| E("软反馈 Soft Feedback")
    C --> F("终止当前行动循环")
    E --> G("返回错误信息给模型")

    classDef trigger fill:#e0e7ff,stroke:#6366f1,color:#312e81
    classDef decision fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef hard fill:#fee2e2,stroke:#dc2626,color:#991b1b
    classDef soft fill:#dcfce7,stroke:#16a34a,color:#166534
    class A trigger
    class B,D decision
    class C,F hard
    class E,G soft
```

**第一问：系统还能不能继续？（安全性与可控性）**

假设我把这个错误返回给模型，让它继续决策，会不会违反系统约束，或者导致执行过程失控？

- 不能继续 → **硬停止**。
- 可以继续 → 进入第二问。

**第二问：模型还有没有办法？（决策价值）**

假设模型知道了这个错误，它还有没有合理的下一步行动可以选择？

- 没有 → **硬停止**。
- 有 → **软反馈**。

这里的「有办法」不只是指修复错误，也包括调整方案、放弃某项操作、请求用户补充信息，甚至如实告知用户任务无法完成。

**以调用预算耗尽为例：**

- 搜索工具的预算耗尽（`max_searches`）→ **软反馈**。虽然不能继续搜索，但模型仍可以基于已有资料完成回答。
- 全局工具调用预算耗尽（`max_tools`）→ **硬停止**。在本章实现中，继续调用工具将违反系统设定的全局执行约束。

同样是预算耗尽，由于约束的作用范围不同，采取的异常处理策略也不同。

**这些规则是怎么来的？**

全局预算、权限边界等约束要事先明确；具体的异常处理规则，可以通过复盘测试或线上遇到的失败案例（Bad Case）不断完善。

以 2.3.4 的实验为例：

- **失败案例**：`save_plan` 已写入行程，但响应超时。用原参数重试，反而触发版本冲突
- **复盘**：没收到响应，只能说明调用方不知道结果，不能说明写入失败。
- **提炼规则**：写入结果未知时，不盲目重试。本例中，`read_plan` 可以安全地核实结果，所以采用**软反馈**，提示模型先回读确认。

> **不要问这个错误能不能修复，而要问这个错误发生后，Agent 还能不能安全且有意义地继续行动。**

### 2.2.4 工具调用的结果反馈：如何让模型知道发生了什么？

假设用户要求 Agent 根据个人旅行偏好与行程约束，制定一份杭州两日游计划，并保存到本地。

![工具调用结果反馈时序：结果归属、执行状态与有效反馈](../assets/ch02-tool-result-feedback.svg)

Agent 在执行过程中，需要解决三个问题：

**1. 结果归属：这是谁的执行结果？**

模型在同一轮中发起了两次工具调用：

- `read_document("A.md")`：读取旅行偏好，`id` 为 `a`。
- `read_document("B.md")`：读取行程约束，`id` 为 `b`。

假设未来采用并行执行，这次有一份文件读取失败，两条结果按以下顺序返回：

- 结果一：文件读取失败。
- 结果二：每天步行不超过 8 公里，喜欢历史文化和博物馆。

此时，仅凭工具名称 `read_document` 或结果返回顺序，程序能可靠地判断是哪一次调用失败了吗？

因此，需要为每次工具调用分配独立的标识，并在返回结果时携带该标识。

- **请求中的** `id`：标识本次工具调用。
- **结果中的** `tool_call_id`：关联原始工具调用。

如果失败结果的 `tool_call_id` 是 `b`，模型就知道缺的是 `B.md` 中的行程约束，即使这条结果最先返回。

> 工具名称标识的是一种能力，调用 ID 标识的是一次具体行动。

**2. 执行状态：模型说做了，就真的做了吗？**

在获取完整资料并制定行程后，模型准备保存旅行计划。此时需要区分三个阶段：

- **思考（Thought）**：模型输出「我接下来会保存行程」，仍停留在意图表达阶段，并未真正发起操作。
- **行动（Action）**：模型发出 `save_plan` 工具调用请求，交由 Harness 执行。
- **观察（Observation）**：工具返回执行结果，为判断真实状态提供依据。

模型在思考中表达了保存意图，不代表已经发起行动；发起了行动，也不代表文件一定已经写入成功。

> 模型负责思考并提出行动，工具负责执行，观察结果才是判断执行事实的依据。

**3. 有效反馈：知道失败了，然后呢？**

假设在 Agent 制定行程期间，用户手动修改了行程文件，新增了「16:00 前返程」的约束，导致 Agent 保存时发生版本冲突。

如果工具仅返回：

```json
{
  "ok": false,
  "message": "保存失败"
}
```

模型虽然知道失败了，却不知道为什么失败，也不知道应该如何调整下一步行动。

如果改为：

```json
{
  "ok": false,
  "error": "version_conflict",
  "message": "行程已变化，请重新读取后修改。"
}
```

模型便获得了重新决策所需的信息：

- **执行状态（**`ok`**）**：本次操作是否成功？
- **失败原因（**`error`**）**：为什么没有成功？
- **恢复提示（**`message`**）**：接下来可以怎么做？

此时，模型可以重新读取行程、合并用户新增的返程约束，再次尝试保存。

**背后的工程模式：Agent 场景下的乐观锁 + 语义合并**

这套「先读版本 → 写入时比对 → 冲突则回读合并」的流程，本质上是后端经典的**乐观锁（CAS / `ETag`，详见 2.3.1）**在 Agent 中的落地：

- **为什么选乐观锁而非悲观锁**：模型规划行程往往耗时数十秒，期间不可能加长锁阻止用户编辑文件，只能在落盘瞬间核对版本。
- **Agent 场景多出的一步**：传统接口遇到 `version_conflict` 通常只能机械重试或抛错让用户刷新；而 Agent 把冲突作为**软反馈**交还给模型，让模型重读最新正文、理解用户新增的约束，完成**语义级合并**后再带新版本提交。

> **好的工具反馈，不仅要告诉模型发生了什么，还要为模型的下一步决策提供依据。**

**核心总结：一个有效的工具反馈需要回答三个问题。**

- **归属明确**：这是哪一次调用的结果？
- **事实可信**：这次调用实际发生了什么？
- **决策有效**：这些信息能否帮助模型决定下一步做什么？

#### 工程注意事项

- **收齐请求再执行**：[`harness.py`](../../code/chapter02/travel_assistant/harness.py#L83-L92) 只接受 `finish_reason` 为 `stop` 或 `tool_calls` 的回复，检查同一轮调用的 `id` 非空且无重复，并在声明 `tool_calls` 时确认调用列表非空。流式输出也要等工具名和参数全部收齐后再执行。
- **结果配对不等于可以并行**：[`agent_loop`](../../code/chapter02/travel_assistant/loop.py#L10-L14) 当前按顺序执行。读取两份独立资料可以考虑并行，但要核对刚保存的行程，就必须先保存、再回读（并发编排见第 6 章）。
- **说明结果覆盖范围**：搜索工具只返回标题、链接与有限长度的摘要（`[:1500]`）。摘要没提到，不代表原网页没有。若自行截断工具结果，应先保存完整内容，并提供模型能实际调用的回读工具，仅返回文件路径并不足够。

---

## 2.3 工具执行与恢复

### 2.3.1 保存与回读行程：怎么安全地把文件写到磁盘？

模型制定好杭州两日游方案后，终于要执行有副作用的 `save_plan`。如果工具函数只是简单写一句 `open(path, "w").write(text)`，在真实运行中很快会在三个地方翻车：

- **写错位置**：路径穿越（如 `../.env`）或符号链接指向外部，误改不该碰的文件；
- **静默覆盖**：模型规划期间用户手动改了行程，直接写盘会把用户的最新修改冲掉；
- **留下残片**：写入中途进程崩溃或中断，原文件已被清空，磁盘上只剩半截损坏内容。

![save_plan 版本检查与原子替换写入流程](../assets/ch02-version-check-write.svg)

[`plan_tools.py`](../../code/chapter02/travel_assistant/plan_tools.py) 围绕这三个风险设计了对应的保护机制：

**1. 作用范围：怎么防止模型把文件写到不该写的地方？**

假设把本机绝对路径交给模型填写，一次路径穿越（`../.env`）或符号链接指向外部文件，就可能误改宿主机上的重要内容。

因此，[`path_for`](../../code/chapter02/travel_assistant/plan_tools.py#L16-L22) 在写入前先做**工作区文件合法校验**：

- 运行目录 `output` 在注册工具时预先绑定，模型无需也不允许传绝对路径；
- 强校验文件名仅限 `itinerary.md`，并显式拒绝符号链接（`is_symlink()`）。

> 写权限的边界必须收在程序的工作区文件合法校验里，而不是寄希望于模型自觉。

**2. 并发冲突：怎么防止覆盖用户刚刚改过的行程？**

模型规划路线和核对预算往往需要十几秒；如果这期间用户手动在行程里加了「16:00 前返程」，模型按旧内容直接覆盖写盘，用户的修改就会静默丢失。

为此，[`snapshot`](../../code/chapter02/travel_assistant/plan_tools.py#L24-L30) 与 [`save_plan`](../../code/chapter02/travel_assistant/plan_tools.py#L36-L53) 组合实现了乐观锁（CAS / Compare-And-Swap）：

- **内容哈希版本**：对文件正文字节计算 SHA-256 摘要作为 `version`（文件尚不存在时返回 `"missing"`，供首次新建使用）；
- **锁内比对再写**：在 `threading.Lock` 内读取当前版本并与 `expected_version` 比对，一旦不一致直接返回 `version_conflict`，绝不触碰原文件。

> 内容哈希锁住的是「修改依据是否发生变化」，而不是「文件被改过几次」。

**3. 落盘完整：写到一半中断了，原文件会损坏吗？**

普通覆盖写会先截断目标文件再写入新字节；一旦写到一半进程崩溃或磁盘异常，原文件已经没了，磁盘上只剩半截残缺内容。

[`save_plan`](../../code/chapter02/travel_assistant/plan_tools.py#L43-L52) 采用**临时文件 + 原子替换**：

- 先把完整内容写入同目录临时文件（`NamedTemporaryFile`）；
- 再用操作系统级 `os.replace` 一次性切换目标文件，并在 `finally` 中清理残余临时文件。

> 原子替换保证的不是「一定写成功」，而是「要么完整生效，要么原文件纹丝不动」。

**核心总结：一次安全的本地写入要过三关。**

- **能写哪**：用工作区文件合法校验圈定作用范围；
- **该不该覆盖**：用内容哈希 + 乐观锁拦住基于旧版本的写入；
- **写一半断了怎么办**：用临时文件 + 原子替换避免留下半截损坏文件。

#### 工程注意事项

- **进程内锁的边界**：`threading.Lock` 只保护**同一进程内的多线程并发**，拦不住外部进程或人工编辑器在间隙改文件；
- **原子替换的边界**：`os.replace` 解决的是单次写盘中断留残片的问题，**跨进程并发与断电级事务保证**仍需文件锁或数据库条件更新/事务。

---

### 2.3.2 实验 2-1：校验防线如何逐层拦截？（本地实测）

> 代码：[`code/chapter02/2-1_validation_update/run_experiment.py`](../../code/chapter02/2-1_validation_update/run_experiment.py) ｜ 结果页：[`experience.html`](../../code/chapter02/2-1_validation_update/experience.html) ｜ 原始轨迹：[`result.json`](../../code/chapter02/2-1_validation_update/result.json)

运行命令：`uv run --locked --project ../travel_assistant python run_experiment.py`（无需模型 API）。

实验直接调用助手真实的 `ToolRegistry` 与 `save_plan`，依次制造「参数类型错」「旧版本覆盖」「重新读取后合并」三种情形，观察各层防线如何生效：

#### 实测 7 步轨迹：磁盘版本推进 vs 两层防线拦截

```mermaid
flowchart TD
    V0("磁盘：missing<br/>（文件尚不存在）")
    V1("v1 · 423b1a07<br/>上午参观，下午散步。")
    V2("v2 · 9902fee4<br/>上午参观，16:00 前返程。")
    V3("v3 · 64adb3eb<br/>上午参观，下午改为室内活动，16:00 前返程。")
    B1("② 被第 1 层静态约束拦截<br/>text=42 未进 save_plan，磁盘仍为 v1")
    B2("④ 被第 2 层动态版本核对拦截<br/>携旧版 v1 触发 version_conflict，磁盘仍为 v2")
    R5("⑤ read_plan 回读最新 v2<br/>获取用户新增的返程约束")
    OK("⑦ read_plan 回读核对<br/>确认 16:00 前返程已保留")

    V0 -->|"① save_plan（missing）"| V1
    V1 -.->|"参数类型错"| B1
    V1 -->|"③ 模拟用户修改（携 v1）"| V2
    V2 -.->|"旧版本写入"| B2
    B2 -->|"依据软反馈恢复"| R5
    V2 -->|"最新磁盘基线"| V3
    R5 -->|"⑥ 合并后 save_plan（携 v2）"| V3
    V3 --> OK

    classDef init fill:#e0e7ff,stroke:#6366f1,color:#312e81
    classDef ver fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef block fill:#fee2e2,stroke:#dc2626,color:#991b1b
    classDef recover fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef ok fill:#dcfce7,stroke:#16a34a,color:#166534

    class V0 init
    class V1,V2,V3 ver
    class B1,B2 block
    class R5 recover
    class OK ok
```

#### 业务内容核验：保存成功，行程就符合用户要求了吗？

假设第 6 步使用最新 `version`，却只提交 `"下午改为室内活动。"`。静态约束和动态前置条件都能通过，文件也能保存成功，但用户要求的「16:00 前返程」却丢了。

所以第 7 步回读时，还要**对照用户要求核验正文**。前两层校验回答的是「这次能不能写」，业务内容核验回答的是「写进去的内容是否满足用户目标」。

---

### 2.3.3 未知结果与幂等性：怎么设计安全的重试机制？

在真实运行环境里，网络抖动、限流（503）和连接超时都是常态。可靠的 Agent 系统不是「一超时就放弃」，而是**先补齐幂等护栏，再为大多数可恢复操作配套重试机制**。但如果跳过幂等保障直接盲目重发，一次普通的超时就可能把单次操作变成重复扣款或重复写入。

![同样的 Timeout 报错对应两种截然不同的真实状态](../assets/ch02-unknown-outcome-recovery.svg)

要设计一套安全的重试机制，需要依次回答三个问题：

**1. 故障辨别：哪些报错值得重试，哪些重试也没用？**

并非所有报错都能靠重发原请求解决，动手重试前先切一刀：

- **原样重试没用（必须改请求或改方案）**：
  - **参数 / 名称报错（Schema 失败）**：改对参数再发；
  - **并发状态冲突（**`version_conflict`**）**：先 `read_plan` 获取最新版本与正文，合并后再保存；
  - **写入成功但漏掉约束（业务内容缺陷）**：修订方案后重新保存。
- **可进入重试链路（瞬时故障或结果未知）**：
  - **服务端暂时不可用（503 / 限流）**：属于瞬时故障，稍后重发可能恢复；
  - **超时 / 连接断开 / 无响应（结果未知）**：如图中所示，请求半路丢失（计数仍为 0）与写入完成后响应丢失（计数已变为 5），在调用方眼里**报错完全相同**。

> 看到超时，调用方只知道「没收到回执」，并不知道「操作有没有发生」。

**2. 幂等护栏：怎么让写操作具备安全重试的能力？**

**幂等性不是用来「禁止重试」的，而是让重试变得安全的前置条件。** 先分清两类操作：

- **幂等操作**：重复执行与执行一次的预期效果相同（如 `read_plan`、`set(x, 5)`）；
- **非幂等操作**：每次重复执行都会叠加副作用（如 `add(x, 5)`、扣款、发邮件、发货）。

工程上，要让大部分工具调用能放心配套重试，通常会落实以下**三种防重护栏**之一：

- **天然幂等**：只读查询或覆盖为固定目标值，本身不怕重发；
- **乐观锁版本约束**：写入时携带 `expected_version`（如 `save_plan`），即使上次其实已落盘，重试也只会撞上 `version_conflict`，不会静默覆盖；
- **业务幂等键（**`idempotency_key`**）**：面向支付、下单等非幂等远程接口，由调用方生成并随每次重试透传，服务端据此识别“同一逻辑操作”，直接返回此前结果而非重复执行。

> 决定能不能重试的，不是报错长什么样，而是操作有没有防重护栏。

**3. 重试落地：有护栏怎么重发，没护栏怎么兜底？**

把前两步合在一起，就是完整的重试决策流程：

```mermaid
flowchart TD
    E("工具调用出现异常或超时") --> Q1{"原样重发<br/>有可能成功吗？"}
    Q1 -->|"否（参数错 / 版本冲突 / 漏约束）"| A1("不要原样重试<br/>改参数 · 重读合并 · 修订方案")
    Q1 -->|"是（503 / 限流 / 超时断连）"| Q2{"操作是否具备<br/>幂等护栏？"}
    Q2 -->|"有（天然幂等 / 乐观锁 / 幂等键）"| A2("安全重试<br/>指数退避 + 随机抖动 + 上限控制")
    Q2 -->|"无（非幂等且无防重机制）"| A3("严禁盲目重发<br/>先查询/回读真实状态，再决定补发或转人工")

    classDef trigger fill:#e0e7ff,stroke:#6366f1,color:#312e81
    classDef decision fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef stop fill:#fee2e2,stroke:#dc2626,color:#991b1b
    classDef retry fill:#dcfce7,stroke:#16a34a,color:#166534
    classDef check fill:#dbeafe,stroke:#2563eb,color:#1e3a8a

    class E trigger
    class Q1,Q2 decision
    class A1 stop
    class A2 retry
    class A3 check
```

- **值得重试 + 具备幂等护栏**：采用**指数退避 + 随机抖动（Exponential Backoff & Jitter）**，错开并发重试峰值，并强制设置**最大重试次数与总耗时上限**，避免无限死等或把下游打垮；
- **结果未知 + 缺乏幂等护栏**：严禁直接重发，必须**先查询或回读真实状态**，确认操作确实未生效后再决定是否补发（无法核实时应转人工确认）。

> **安全重试 = 故障值得重试 + 操作具备幂等护栏 + 退避与上限控制。**

**核心总结：设计工具重试机制，按三步把关。**

- **故障定性**：先排除参数错、权限错、内容漏约束等「重试无意义」的故障；
- **幂等护栏**：优先通过天然幂等、乐观锁版本或业务幂等键，让操作具备可安全重试的前提；
- **策略与兜底**：有护栏时配退避、抖动与上限；缺护栏且结果未知时，必须先查状态再行动。

#### 辨析：幂等、乐观锁版本与幂等键，各自管什么？

1. `**set(x, 5)` 满足幂等定义，但「幂等」≠「防过期覆盖」**
   - 在无穿插写入前提下，连续执行两次 `set(x, 5)` 结果仍是 `5`（`f(f(x)) = f(x)`），不会像 `add(x, 5)` 那样翻倍累加；
   - 但在多写者并发场景里：若 `t1` 发送 `set(x, 5)` 成功却响应超时 → `t2` 用户把 `x` 改成 `8` → `t3` 触发超时重试 `set(x, 5)`，就会把用户刚写的 `8` 静默冲回 `5`；
   - 因此，只要存在并发修改，即便操作本身是整篇覆盖写（如 `save_plan`），依然需要**乐观锁版本号**拦住过期覆盖。
2. **三个常见 ID 的本质区分（不只是「谁生成」）**
   - `**tool_call_id`（协议层，单次调用生成）**：只负责关联一次请求与对应的 `role="tool"` 回复，重试时会生成新 ID；
   - `**expected_version`（数据层，服务端给出）**：标识**资源的当前状态快照**，用来防并发覆盖。若上次其实已落盘、本次超时重试，服务端分不清是谁改了版本，会一律返回 `version_conflict`，逼调用方回读确认（见 2.3.4 实验 2-2）；
   - `**idempotency_key`（业务层，客户端生成）**：标识**本次逻辑操作的请求身份**，跨多次重试保持不变，用来防创建/累加类操作重复生效（如首次下单、扣款往往压根没有旧版本号可先读）。重试时服务端认出同一笔请求已完成，直接返回**上次的成功回执**。

> `tool_call_id` 管对话配对，`expected_version` 锁数据状态，`idempotency_key` 锁请求身份；复杂写接口里，后两者经常同时使用、各管各的。

#### 工程注意事项

服务端落实幂等键不是加一个字段那么简单，必须满足三条硬要求：

- **真实记录与核对**：服务端必须持久化保存并校验幂等键，否则它只是一个不起作用的字符串；
- **同一事务提交**：必须在**同一数据库事务**中提交「业务修改 + 去重记录」：
  - 先写业务再写去重 → 中途崩溃会导致重试时**重复执行**；
  - 先写去重再写业务 → 中途崩溃会导致留下**“已处理”假标记但未生效**。
- **明确键的契约**：必须明确约定幂等键的**作用范围**、**保存期限（TTL）以及同键异参**的处理规则。

> **延伸专题**：关于「`set(x, 5)` 幂等为何仍需版本号」「三个 ID 区分」以及「生产环境去重记录该放 Redis 还是同库事务」，详见独立专题：[《工具幂等、并发版本与去重存储落地》](../topics/tool_idempotency_and_dedup_storage.md)。

---

### 2.3.4 实验 2-2：保存没收到回复，文件到底写进去了吗？（本地实测）

> 代码：[`code/chapter02/2-2_result_recovery/run_experiment.py`](../../code/chapter02/2-2_result_recovery/run_experiment.py) ｜ 结果页：[`experience.html`](../../code/chapter02/2-2_result_recovery/experience.html) ｜ 原始轨迹：[`result.json`](../../code/chapter02/2-2_result_recovery/result.json)

运行命令：`uv run --locked --project ../travel_assistant python run_experiment.py`（无需模型 API）。

实验通过包装 `save_plan` 构造 `lose_first_reply`：**先真正调用** `save(...)` **落盘，再故意抛出** `TimeoutError`，模拟「服务端已写完、回执在半路丢了」，对比“原参数盲目重试”与“先回读核实”的效果：

#### 实测 3 步轨迹：磁盘已落盘 vs 反馈丢失（摘自本次 `result.json`）

```mermaid
flowchart TD
    V0("磁盘初始状态：missing<br/>（文件尚不存在）")
    S1("① 调用 save_plan（携 missing）<br/>正文：第二天 16:00 前返程。")
    DISK("磁盘真实状态：其实已落盘！<br/>版本推进为 d1667262")
    OBS("调用方收到的反馈（结果未知）<br/>TimeoutError → ok: false<br/>「执行失败，请检查连接或回读当前结果。」")
    R2("② 原参数盲目重试 save_plan（仍携 missing）<br/>返回 version_conflict（靠乐观锁拦住；<br/>若无版本锁且非幂等，此处即发生重复副作用）")
    R3("③ 调用 read_plan 回读核实<br/>读回 exists: true、版本 d1667262 与完整正文<br/>确认 desired_state_reached: true")

    V0 --> S1
    S1 -->|"save() 实际执行成功"| DISK
    S1 -.->|"回执丢失（实验注入 TimeoutError）"| OBS
    OBS -->|"当失败盲目重发"| R2
    OBS -->|"先回读核实状态"| R3
    DISK -.->|"版本已变，拦截覆盖"| R2
    DISK -.->|"返回真实正文与版本"| R3

    classDef init fill:#e0e7ff,stroke:#6366f1,color:#312e81
    classDef ver fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef block fill:#fee2e2,stroke:#dc2626,color:#991b1b
    classDef ok fill:#dcfce7,stroke:#16a34a,color:#166534

    class V0,S1 init
    class DISK ver
    class OBS warn
    class R2 block
    class R3 ok
```

#### 工程边界

- **把故障提前到写入之前**：第 1 步收到的反馈依然是完全相同的 `"执行失败，请检查连接或回读当前结果。"`，但第 3 步回读会得到 `exists: false, version: "missing"`——同样报错、相反事实，再次验证不能硬套「失败即重试」；
- **单次工具回读的适用边界**：本地文件回读能确认当前文件内容，但**不能替代**支付、订票、发货等远程服务对幂等键与状态查询的原生支持；若整个宿主进程中途崩溃，还需结合第 10 章的持久化任务状态（Durable Execution）完成断点恢复。

---

## 2.4 MCP 与能力接入

前面实现的工具函数都和旅行助手跑在同一个进程里，登记后直接本地调用。当助手需要查询地图、日历、数据库等外部能力时，如果每个 Agent 应用都要为每个外部服务各写一套认证、协议拼装与结果解析代码，接入成本会按 \(M \times N\) 迅速失控。**MCP（Model Context Protocol）** 正是为解决「外部能力如何统一接入」而设计的开放协议。

### 2.4.1 MCP 与统一接入：为什么需要它，它和 Function Calling 什么关系？

刚接触 MCP 时最容易踩的两个误区：

- **误以为 MCP 可以取代 Function Calling**：把「模型表达调用意图」和「应用转发外部执行」混为一谈；
- **把所有工具都包成 MCP 服务**：哪怕只是几行本进程私有的 Python 函数，也硬套一层独立服务与通信协议。

要避开这两个坑，先厘清整条调用链的分段职责：

```mermaid
flowchart TD
    LLM("模型（LLM）<br/>只认识统一的工具 Schema，不感知 MCP")
    HOST("Harness（ToolRegistry）<br/>统一校验参数 · 检查预算 · 决定如何执行")
    LOCAL("本地工具（同进程直接调用）<br/>如 save_plan / read_plan")
    MCP("外部服务（经 MCP 协议调用）<br/>如独立资料进程 / 高德地图 MCP")

    LLM <-->|"Function Calling<br/>（无论本地还是外部，模型侧交互完全一致）"| HOST
    HOST -->|"本进程私有函数<br/>直接调 Python handler"| LOCAL
    HOST -->|"跨进程 / 第三方生态<br/>走标准 MCP 协议转发"| MCP

    classDef llm fill:#e0e7ff,stroke:#6366f1,color:#312e81
    classDef host fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef local fill:#f1f5f9,stroke:#64748b,color:#1e293b
    classDef mcp fill:#dcfce7,stroke:#16a34a,color:#166534

    class LLM llm
    class HOST host
    class LOCAL local
    class MCP mcp
```

**1. 调用链的分层：对模型透明，差异全在 Harness 之下**

- **对 LLM 而言，它根本不感知 MCP 的存在**：无论是本地的 `save_plan` 还是远端高德的 `maps_direction_walking`，在模型眼里都是 `tools` 列表里的一份 JSON Schema；模型与 Harness 之间永远通过 **Function Calling** 表达「调哪个工具、传什么参数」；
- **差异只发生在 Harness（**`ToolRegistry`**）往下分发执行的那一层**：本进程工具直接调用 Python 函数，外部能力才经 **MCP** 转发给另一个进程或远端服务执行并取回结果。

因此，模型提出「查路线」之后，**是否放行、走本地还是走 MCP、连哪个服务、超时怎么办、如何脱敏回传**，决策权始终掌握在 Harness 手里。

> **Function Calling 管「模型 ↔ Harness」如何表达意图，MCP 管「Harness ↔ 外部服务」如何转发执行——前者对模型统一，后者对模型透明，两者是上下接力，不是二选一。**

**2. 引入判断线：什么时候用本地函数，什么时候引入 MCP？**

判断是否引入 MCP，不能简单按「本地还是远程」一刀切，更核心的切分轴是 **客户端（Harness）与工具能力的演进/更新频率是否一致**：

```mermaid
flowchart TD
    S("准备为 Agent 接入一项工具能力") --> Q1{"工具与客户端（Harness）<br/>是否独立迭代、异频发版？"}
    Q1 -->|"是（工具频繁改动 / 外部维护，<br/>不想客户端跟着发版）"| MCP("引入 MCP<br/>服务端独立演进 · 客户端动态发现")
    Q1 -->|"否（同仓库同频改、一起发版）"| Q2{"是否需要跨多端复用，<br/>或跨语言 / 进程隔离？"}
    Q2 -->|"是"| MCP
    Q2 -->|"否"| LOCAL("本地函数直挂 ToolRegistry<br/>零协议开销 · 粒度与返回可控")

    classDef start fill:#e0e7ff,stroke:#6366f1,color:#312e81
    classDef decision fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef mcp fill:#dcfce7,stroke:#16a34a,color:#166534
    classDef local fill:#f1f5f9,stroke:#64748b,color:#1e293b

    class S start
    class Q1,Q2 decision
    class MCP mcp
    class LOCAL local
```

| 演进节奏与边界特征 | 推荐方式 | 背后原因（含本章对照） |
| --- | --- | --- |
| **工具侧独立/高频迭代，客户端发版慢或分布广泛**（如 IDE / 桌面端 / 稳定的 Agent 平台对接第三方服务） | **优先 MCP** | 服务端负责维护面向 AI 的适配层并独立发版，客户端通过 `tools/list` 动态感知，**无需改代码重发**（如高德官方 [`maps.py`](../../code/chapter02/travel_assistant/plugins/maps.py)） |
| **工具与当前 Harness 同频改同频发，或需要极致定制粒度与裁剪返回** | **优先本地函数直挂** | 同仓库一起改测发布，省去协议与运维开销；即便调用外部 HTTP API，也能按需聚合接口、深度裁剪返回省 Token（如 [`save_plan`](../../code/chapter02/travel_assistant/plan_tools.py) 与直调外部搜索接口的 [`search_web`](../../code/chapter02/travel_assistant/harness.py#L24-L34)） |
| **多个客户端各自演进，或需要跨语言 / 进程与凭据隔离** | **优先 MCP** | 避免「工具改一行，\(M\) 个客户端跟着发版」，同时天然隔离运行时依赖（如 Python Harness 调用 Node/Go 服务）与敏感凭据 |

> **一句话判断线：同频演进、只服务当前 Agent 且要强控粒度与返回 → 用本地函数（含直调外部 API）；异频独立演进、跨应用复用或异构隔离 → 用 MCP。**

**核心总结：看懂 MCP 定位，记住三条边界。**

- **链路分工**：Function Calling 管模型意图表达，MCP 管 Harness 与外部服务的标准通信；
- **演进解耦**：是否引入 MCP 优先看客户端与工具是否异频演进，其次看多端复用、进程隔离与上下文裁剪控制权；
- **控制权归属**：模型不感知 MCP，放行、超时与结果脱敏始终由 Harness 掌控。

#### 工程注意事项

- **协议统一不等于消除业务差异**：接上 MCP 后，路线查询依然要传起终点、日历查询依然要传时间范围、商业服务依然要管理 API Key 与调用配额；MCP 省掉的是「连接、发现、消息编解码」的重复代码，替代不了业务契约与权限治理。

---

### 2.4.2 MCP 的通信架构：Harness 怎么和 MCP 服务对话？

决定引入 MCP 后，核心问题是：Harness 同时连接资料、地图等多个外部服务时，靠什么角色和通道与它们通信？外部服务会不会拿到完整的对话历史？MCP 用一套清晰的三角色结构与双传输机制回答了这个问题：

```mermaid
flowchart TD
    subgraph HOST["宿主 Host（旅行助手 Harness · harness.py）"]
        LOOP("agent_loop + ToolRegistry + 对话历史<br/>（完整上下文只留在 Host 内）")
        C1("MCP Client 1<br/>mcp_bridge.py")
        C2("MCP Client 2<br/>maps.py")
        LOOP --> C1
        LOOP --> C2
    end

    S1("MCP Server 1（本机子进程）<br/>documents_server.py")
    S2("MCP Server 2（远端托管）<br/>高德地图官方 MCP")

    C1 <-->|"stdio · 仅传单次工具参数/结果"| S1
    C2 <-->|"Streamable HTTP · 仅传单次工具参数/结果"| S2

    classDef core fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef client fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef local fill:#dcfce7,stroke:#16a34a,color:#166534
    classDef remote fill:#e0e7ff,stroke:#6366f1,color:#312e81

    class LOOP core
    class C1,C2 client
    class S1 local
    class S2 remote
```

**1. 角色分工：Host（Harness）、Client、Server 谁管什么？**

- **宿主（Host）**：即 Harness 本体（[`harness.py`](../../code/chapter02/travel_assistant/harness.py)），掌管模型调用、`agent_loop`、工具可见范围与完整对话历史；
- **客户端（Client）**：嵌在 Host 内的通信组件（[`mcp_bridge.py`](../../code/chapter02/travel_assistant/plugins/mcp_bridge.py) / [`maps.py`](../../code/chapter02/travel_assistant/plugins/maps.py) 的 `ClientSession`），**每个外部服务独享一条 Client 会话**，彼此解耦；
- **服务端（Server）**：独立提供能力的程序（本机子进程或远端服务），**只收单次工具参数、绝不接触对话历史**。服务端本身很薄——如 [`documents_server.py`](../../code/chapter02/travel_assistant/plugins/documents_server.py#L11-L20) 仅用 `FastMCP` 的 `@server.tool()` 就把原 `read_document` 发布为独立服务，自动派生 Schema 并保留原有路径校验。

> **「服务端」描述的是进程与职责边界，而不是「必须买一台远程服务器」。**

**2. 传输通道：**`stdio` **还是** `Streamable HTTP`**？**

- **远端共享 / 企业与第三方托管服务 → 选** `Streamable HTTP`**（当前生态绝对主力）**：服务端独立部署（如高德官方 MCP、企业内网文档/工单平台），Client 配 URL 与凭据即可零安装复用，服务端也能独立热升级；
- **必须触达本机环境的工具 → 选** `stdio`：Harness 直接拉起本机子进程，通过标准输入/输出交换协议帧，免端口占用与鉴权，专攻远端够不到的本机文件、本机浏览器（如 Playwright / DevTools）或本地索引场景。

无论底层走 `stdio` 还是 `Streamable HTTP`，上层的 `initialize`、`tools/list`、`tools/call` 协议流程完全一致（早期的 `HTTP+SSE` 传输已被官方规范废弃，当前官方标准仅保留这两者；2026 年生态中约七成以上 MCP 服务已转向远端 `Streamable HTTP`）。

**核心总结：看清 Harness 与 MCP 服务的通信架构，记住两条主线。**

- **一对多会话隔离**：Host（Harness）管循环与上下文，每个 Server 配一个独立 Client 会话，Server 只收工具参数、不碰对话历史；
- **传输与协议解耦**：本机子进程走 `stdio`，远端服务走 `Streamable HTTP`，上层工具发现与调用协议完全统一。

---

### 2.4.3 连接发现与运行调用：MCP 工具如何接回 `agent_loop`？

把一个 MCP 服务接进 Agent 循环，核心划分为**两个截然不同的阶段**：

- **阶段一（连接与发现期）**：拉取工具定义并登记到 `ToolRegistry`——只为**让模型知道有哪些工具可用**，此时并不触发业务执行；
- **阶段二（运行时调用期）**：等模型真正发起 `tool_calls`，才经由同一套执行入口触发远端 `tools/call` 并回传结果。

完整交互步骤见下方泳道图（对应源码 [`harness.py`](../../code/chapter02/travel_assistant/harness.py#L40-L105) 与 [`mcp_bridge.py`](../../code/chapter02/travel_assistant/plugins/mcp_bridge.py#L10-L45)）：

![MCP 接入与调用时序：两阶段协作与全循环会话保活](../assets/ch02-mcp-lifecycle-swimlane.svg)

---

## 2.5 Agent Skills ：能力组织

接上本地工具与高德地图 MCP 后，旅行助手的能力拼图还缺最后一块：

- **现状**：工具与 MCP 已经提供了「**单步执行工具**」——助手能查地点、算步行路线，也能安全写盘；
- **缺口**：它们并不负责告诉模型「**怎么组织这些能力解决问题**」——面对一类复杂任务时，该先做什么、怎么核对、何时重查，依然缺少章法；
- **解法**：**Agent Skill** 提供了一种开放的能力组织格式，把可复用的任务方法论抽离成独立技能包，按需为 Agent 外挂思维脚手架，不再硬编码进 `SYSTEM` 提示词。

### 2.5.1 引入 Skill 的动机：有了工具和系统提示，为什么还需要 Skill？

即使工具和 `SYSTEM` 提示词都已就位，一遇到**步骤多、要求细的任务类型**，系统依然容易在两个极端上失衡：

- **只给工具，不给方法 → 执行不稳定**：
  - 原子工具只保证单步动作正确，无法约束任务级的先后顺序与核对标准；
  - 模型只能靠临时推理发挥，容易漏步骤或口径不一致；
- **方法全塞进** `SYSTEM` **提示词 → 膨胀且难维护**：随着任务类型增多，所有细分领域的流程规范都会堆进同一段全局提示词，带来三重工程代价：
  1. **上下文成本高、注意力被稀释**：每轮调用都会携带大量与当前任务无关的规则，既浪费 Token，也容易干扰模型聚焦；
  2. **强耦合、难复用**：业务规范硬编码在主程序中，改规则要动核心代码，无法按领域独立演进，也难以跨 Agent 共享；
  3. **载体能力不足**：复杂方法往往还伴随模板、参考表、脚本等配套资源，纯字符串形式的系统提示词难以组织这类资产。

引入 **Agent Skill** 正是为了同时补上「**能力组织**」与「**方法复用**」两块短板：

- **外挂思维链（稳定解决问题的路径）**：把专家沉淀的判断逻辑思维链，外化为可读指导，按需挂载进上下文（属于可随语境弹性调整的软脚手架，而非写死的硬编码 Workflow）；
- **技能可复用（沉淀复利）**：一次经验总结或 Bad Case 复盘写成 Skill 后，可独立迭代、跨任务与跨 Agent 复用（第 7 章会进一步把「经历 → 技能」做成自进化闭环）。

**核心总结：引入 Skill 解决的是「能力增多后的方法组织、推理稳定性与上下文成本」矛盾。**

- **外挂思维链**：把容易波动的临场 CoT 升级为按需挂载的稳定方法脚手架；
- **控制上下文成本**：把细分领域的详细规范移出全局 `SYSTEM`，避免无关任务每轮白付 Token 与注意力代价；
- **资产解耦与复用**：规范独立成包、按领域演进，可跨任务、跨 Agent 复用并挂载配套资料。

#### 工程注意事项

- **提到工具名 ≠ 工具已接入**：`SKILL.md` 里写了「用 `read_plan` 读取已有行程」「逐段查询步行路线」，并不会自动帮系统注册地图或文件工具；Harness 仍须实际提供对应能力（例如未开 `--maps` 时，指南第 5 条要求模型诚实说明无地图依据，而非编造距离）；
- **Skill 绝不赋予新权限**：任何安全边界（目录限制、乐观锁版本、预算上限）都必须继续落在工具代码层，不能因为写进了 `SKILL.md` 就放松校验。

---

### 2.5.2 五类机制的落位边界：Tool、Hook、System Prompt、Rule 与 Skill 怎么分工？

在生产级 Agent Harness（如 Cursor、Claude Code、Codex）中，除`System Prompt`、`Tool/MCP` 与 `Skill`，通常还会配套 `**Rule**` 与 `**Hook**` 两类机制。如果边界不清，很容易把必须硬拦截的安全门禁写成软提示（模型一走神就被绕过），或把项目守则和任务方法混成一团。

工程落地时，给 Agent 新加一条能力或规范，按**从硬到软、从全局到按需**的顺序排查四步即可落位：

- **硬执行层（绝不能靠模型自觉）**：
  - ① **模型按需主动调用**：确定性动作、外部访问与状态校验 → **Tool / MCP**；
  - ② **绑定生命周期事件、Harness 强制触发**：安全拦截与自动动作，如 `PreToolUse` 拦危险命令、`PostToolUse` 自动 lint/审计 → **Hook**。
- **软约束层（进入上下文指导模型）**：
  - ③ **全场景始终生效**的基础身份与安全红线 → **System Prompt**；
  - ④ **按仓库、模块或文件路径，自动挂载**的持久守则（如 `AGENTS.md`、`.cursor/rules/`）→ **Rule**；
  - 其余**按任务意图主动加载**的多步方法包（SOP + 外挂思维链 + 配套附材）→ **Agent Skill**。

```mermaid
flowchart TD
    R("准备给 Agent 新增一条能力或规范") --> S1{"① 是模型主动调用的<br/>确定性动作 / 外部访问？"}
    S1 -->|"是"| TOOL("Tool / MCP<br/>执行动作 · 代码与协议硬校验")
    S1 -->|"否"| S2{"② 是绑定生命周期事件的<br/>强制拦截 / 自动动作？"}
    S2 -->|"是"| HOOK("Hook（生命周期钩子）<br/>事件强制触发 · 拦截 / 格式化 / 审计")
    S2 -->|"否（进入软约束层）"| S3{"③ 是全场景必守的<br/>全局身份或底线？"}
    S3 -->|"是"| SYS("System Prompt<br/>始终常驻 · 保持精简")
    S3 -->|"否"| S4{"④ 是按仓库 / 文件路径<br/>自动挂载的持久守则？"}
    S4 -->|"是"| RULE("Rule（持久规则）<br/>按目录 / glob 自动注入")
    S4 -->|"否（按任务意图按需加载）"| SKILL("Agent Skill<br/>任务 SOP · 外挂思维链 · 配套附材")

    classDef start fill:#e0e7ff,stroke:#6366f1,color:#312e81
    classDef decision fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef tool fill:#dcfce7,stroke:#16a34a,color:#166534
    classDef hook fill:#fee2e2,stroke:#dc2626,color:#991b1b
    classDef sys fill:#f1f5f9,stroke:#64748b,color:#1e293b
    classDef rule fill:#f3e8ff,stroke:#9333ea,color:#581c87
    classDef skill fill:#dbeafe,stroke:#2563eb,color:#1e3a8a

    class R start
    class S1,S2,S3,S4 decision
    class TOOL tool
    class HOOK hook
    class SYS sys
    class RULE rule
    class SKILL skill
```

> **快速判断线**：
>
> - 模型主动干的硬活 → **Tool / MCP**；
> - Harness 强制兜底的事件门禁 → **Hook**；
> - 全场景必守的全局底线 → **System Prompt**；
> - 按路径自动生效的持久守则 → **Rule**；
> - 按任务意图加载的多步方法包 → **Skill**。

**用一个互联网研发团队，看懂五类机制各自解决什么问题**

把 Agent 当作一名入职研发团队的工程师，Harness 就是整套研发基础设施，五类机制各解一个具体问题：

- **System Prompt**（岗位说明书与公司红线）
  - 解决问题：你是谁、绝对不能碰什么？
  - 具体体现：无论接什么需求都始终生效的职业定位与底线，如不泄露隐私、不伪造结果。
- **Rule**（仓库研发规范）
  - 解决问题：进了这个项目或目录，必须守什么规矩？
  - 具体体现：进入特定仓库或改动某类文件时自动生效的长期约定，如代码规范、`AGENTS.md`、`.cursor/rules/`。
- **Agent Skill**（团队 Wiki 里的专项 SOP / 排查手册）
  - 解决问题：遇到这类复杂任务，该按什么套路一步步做？
  - 具体体现：平时不用硬背，接到对应任务时按需翻开，复用前辈验证过的思维路径、模板与校验脚本。
- **Tool / MCP**（研发工具链与内部平台）
  - 解决问题：靠什么动手查数据、改系统？
  - 具体体现：工程师按需主动调用的执行能力，让决策真正触达外部环境，如 Git、数据库、第三方 API。
- **Hook**（Git `pre-commit` 与 CI/CD 门禁）
  - 解决问题：人总会走神或忘步骤，关键节点怎么强制兜底？
  - 具体体现：绑在提交、改文件、调工具等事件上的自动卡点，不靠自觉，自动拦截高危操作、做格式检查或留审计日志。

#### 工程注意事项

- `Rule` 与 `Skill` 最容易混用：区分关键在「被动守则 vs 主动方法」——`Rule` 由 Harness 按仓库/文件路径自动挂载（回答「在这里干活必须守什么规矩」），`Skill` 由模型或用户按任务意图按需加载（回答「遇到这类任务怎么一步步组织」）；

---

### 2.5.3 Skill 的结构与拆分：一个 Skill 该怎么组织目录、何时拆分附材？

写 Skill 的结构原则只有一句：**先用单个** `SKILL.md` **跑通最小闭环，正文膨胀或遇到确定性任务时，再按需下沉到 L3 附材。**

```text
skill-name/
├── SKILL.md        # [L1 索引 + L2 正文] 最小闭环只需这一个文件（如本章 travel-plan）
├── references/     # [L3 可选] 长手册、API 规范、业务口径表
├── assets/         # [L3 可选] 固定输出模板、好坏对照样例
└── scripts/        # [L3 可选] 格式校验、转换、渲染等确定性脚本
```

| 载体层                        | 放什么                                                                                                                     | 核心作用                                          |
| -------------------------- | ----------------------------------------------------------------------------------------------------------------------- | --------------------------------------------- |
| `SKILL.md` Frontmatter（L1） | `name` + 一句话 `description`（[`#L1-L4`](../../code/chapter02/travel_assistant/plugins/skills/travel-plan/SKILL.md#L1-L4)） | **触发路由**：让模型判断「什么任务该用这个 Skill」（启动期进 `system`） |
| `SKILL.md` 正文（L2）          | 核心步骤、核对点与例外边界（[`#L6-L13`](../../code/chapter02/travel_assistant/plugins/skills/travel-plan/SKILL.md#L6-L13)）            | **稳定主流程**：提供外挂思维链，防漏步、防跑偏（尽量控在一两百行内）          |
| `references/`（L3）          | 长参考手册、内部 API 与专有口径                                                                                                      | **按需查资料、少幻觉**：背景资料太长时下沉于此，避免塞爆主文件             |
| `assets/`（L3）              | 固定输出模板、结构化对照样例                                                                                                          | **齐格式、稳风格**：给具体样例比堆几十条抽象规则更稳                  |
| `scripts/`（L3）             | 校验、清洗、生成、渲染等确定性脚本                                                                                                       | **硬执行、降出错**：确定性子任务直接交脚本，别靠提示词硬扛               |

#### 工程注意事项

- **L3 要在** `SKILL.md` **显式指路**：拆出附材或脚本后，必须在正文对应步骤写明路径与使用时机，否则模型不知道去调；
- **接入零侵入且计入工具预算**：Harness 只是把读取 `SKILL.md` 封装成普通工具 `load_skill`，复用现有 `ToolRegistry` 与 `agent_loop`；
- **长上下文裁剪风险（衔接第 3 章）**：Skill 正文是作为普通 `role="tool"` 消息存入 `messages` 的，长对话触发历史压缩/裁剪时可能被冲掉，必要时需保护或重新 `load_skill`。

---

## 2.6 工具选择与组合

工具和技能接入之后，剩下的不是「再加什么机制」，而是站在整个工具集视角做好两道**设计权衡**——本质上是软件工程里的**「高内聚」**与**「低耦合」**在 Agent 里的映射：

- **粒度权衡（高内聚）**：怎么划清模型与工具的边界，把确定性细节收进工具内部？（2.6.1）
- **暴露权衡（低耦合 / 接口隔离）**：怎么控制每轮暴露给模型的接口面，守住注意力预算？（2.6.2）

### 2.6.1 粒度权衡：一个工具该拆细还是合并？

判断工具该拆还是该合，标准不是**工具数量越多越好或越少越好**，而是**在相邻两步之间，需不需要模型结合语境介入判断**：

```mermaid
flowchart TD
    S("一组连续操作") --> Q1{"步骤间是否需要模型<br/>结合语境介入判断？"}
    Q1 -->|"否（规则确定）"| MERGE("合并进单个工具<br/>换确定性 · 省轮次")
    Q1 -->|"是（需语义决策）"| Q2{"中间数据庞大、组合多变，<br/>且具备安全沙箱？"}
    Q2 -->|"否"| SPLIT("拆成独立工具<br/>把决策口留给模型")
    Q2 -->|"是"| CODE("Code Execution 动态组合<br/>换低轮次 · 压缩上下文")

    classDef start fill:#e0e7ff,stroke:#6366f1,color:#312e81
    classDef decision fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef merge fill:#dcfce7,stroke:#16a34a,color:#166534
    classDef split fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef code fill:#f3e8ff,stroke:#9333ea,color:#581c87

    class S start
    class Q1,Q2 decision
    class MERGE merge
    class SPLIT split
    class CODE code
```

- **合并进单个工具**（规则确定的连续步骤）
  - **适用场景**：步骤间规则明确，无需模型结合语境介入判断（如算术汇总、固定串联动作）；
  - **核心做法**：把多步逻辑封装在单个工具内部自动衔接，对外只暴露一个入口；
  - **收益与代价**：省去多余轮次、提高执行确定性，但牺牲了中间步骤的调整空间。
- **拆成独立工具留给模型**（需要语义取舍或中途纠偏）
  - **适用场景**：步骤间需要模型结合上下文筛选、判断或纠偏（如先读版本再写盘、按约束筛选候选方案）；
  - **核心做法**：把关键决策点切开暴露为独立工具，交由模型逐轮编排；
  - **收益与代价**：灵活性与单步可观测性高，但会增加调用轮次与中间上下文开销。
- **交给代码执行（Code Execution）**（组合高度动态且中间数据庞大）
  - **适用场景**：多步串联逻辑多变，且逐次调用会把海量中间结果灌爆上下文；
  - **核心做法**：把组合权交给模型，由其现场写脚本在受控沙箱里一次跑完，只回传精炼摘要；
  - **收益与代价**：大幅压缩上下文与轮次，但需要安全沙箱兜底，且单步可观测性下降。

> **一句话原则：确定性流水线沉进工具，语境决策点留给模型。**

---

### 2.6.2 暴露权衡：工具定义该全量提供还是按需发现？

工具定义本身也是上下文开销，更会直接影响模型的选择质量。全量提供与按需发现没有绝对优劣，本质是在做成本交换：

```mermaid
flowchart TD
    S("如何把工具集暴露给模型？") --> Q{"工具多、定义重，<br/>或存在相近工具干扰？"}
    Q -->|"否（少量且边界清）"| ALL("全量提供<br/>零发现轮次 · 无漏找风险")
    Q -->|"是"| DISC("按需发现（先目录 · 后详情）<br/>保注意力 · 控首轮上下文")
    DISC -.->|"算整次任务总账"| COST("权衡代价：额外发现轮次<br/>+ 漏加载关键工具风险")

    classDef start fill:#e0e7ff,stroke:#6366f1,color:#312e81
    classDef decision fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef all fill:#dcfce7,stroke:#16a34a,color:#166534
    classDef disc fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef warn fill:#fee2e2,stroke:#dc2626,color:#991b1b

    class S start
    class Q decision
    class ALL all
    class DISC disc
    class COST warn
```

- **全量提供**（工具少、职责清晰）
  - **适用场景**：工具总数少、名称与边界清晰、不存在相近工具混淆；
  - **核心做法**：每轮请求直接把所有工具的完整 Schema 一次性提供给模型；
  - **收益与代价**：零发现轮次、没有漏找工具风险，但工具增多后每轮都会重复消耗大量上下文并干扰模型选择。
- **按需发现**（工具多、定义重、易混淆）
  - **适用场景**：工具数量多、参数 Schema 冗长，或存在相近工具干扰模型判断；
  - **核心做法**：采用「渐进披露」，先暴露轻量目录，模型选中后再按需加载完整定义（与 2.5 Skill 的「索引 → 正文」同源）；
  - **收益与代价**：压缩首轮上下文、减少无关工具对注意力的干扰；但会多出「查目录 / 加载」的额外轮次（历史上下文需重复发送），并引入漏加载关键工具导致任务失败的风险——**首轮定义变短不等于整次任务更省、更稳**。

> **一句话原则：按需发现本质是用「渐进披露」换注意力，是否划算要算整次任务的完成度与总成本；而当所有信息都在争抢有限的上下文窗口时，下一步的核心问题就自然转向了第 3 章的上下文管理。**

---

#### 视角收束：为什么不能照搬传统软件工程的「高内聚、低耦合」？

- **相同的是方向**：
  - 2.6.1 追求**工具高内聚**：隐藏确定性胶水逻辑，避免把无关职责硬揉成“上帝工具”；
  - 2.6.2 追求**上下文低耦合**：做动态接口隔离，不强迫模型每轮依赖用不到的工具。
- **不同的是成本尺子**：
  - 传统代码里，调用方是确定性程序，多拆一层、多调一次几乎免费；
  - Agent 里，调用方是上下文有限的概率模型，每多切一刀（多拆一个工具、多一轮发现），都要付出**额外的推理轮次与概率漏选风险**。

> **划定边界的底层逻辑没变，变的是优化的稀缺资源：从「人的代码维护成本」，换成了「模型的注意力与推理轮次成本」。**

---

> 后续小节（**2.7 本章小结与思考题**）将随对应梳理补充。
