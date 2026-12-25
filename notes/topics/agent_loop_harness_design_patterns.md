# Agent Loop 与 Harness：解耦边界与设计模式

> 关联主线：[第 1 章学习笔记](../chapters/chapter01.md)（1.5.1 延伸专题） · [旅行助手源码 `main.py`](../../code/chapter01/travel_assistant/main.py)

把搜索服务换掉，为什么可以不改 `agent_loop`？如果要让同一轮的 4 次搜索并发执行，为什么只换搜索客户端却不够？

关键在于：**Loop 是 Harness 的一部分。它把「一次调用怎么做」交给了回调，但仍然决定「什么时候调用、按什么顺序调用、拿到结果后怎么办」。**

## 一、沿着一次工具调用看分工

假设模型在一条回复里提出 4 个 `search_web` 请求。从提出请求到看到搜索结果，代码分三处做决定：

1. **装配依赖**：[`main()`](../../code/chapter01/travel_assistant/main.py#L250-L283) 选择搜索客户端，初始化本次运行的计数器，再把 `model` 和 `tools` 传给 `agent_loop`。其中 `tools` 对应循环的形参 `run_tool`。
2. **安排执行顺序**：[`agent_loop`](../../code/chapter01/travel_assistant/main.py#L223-L236) 用 `reply.get("tool_calls") or []` 取出请求，按列表顺序调用 `run_tool(call)`。每次拿到结果后，先把它和对应的 `tool_call_id` 写进 `messages`，再处理下一个请求。
3. **执行单个请求**：[`run_tool`](../../code/chapter01/travel_assistant/main.py#L189-L220) 解析工具名与参数，检查配额，再把搜索请求分发给 `search_web`。后者通过 `client.search(...)` 访问搜索服务。

因此，**模型一轮提出多个请求，不等于程序并发执行多个请求**。搜索客户端每次只收到一个查询，看不到整批请求。若要并发执行，需要调整循环的调度逻辑，或把整批请求交给执行器，并明确配额如何分配、结果如何配对。

## 二、最明确的机制：依赖注入

把装配处和调用处放在一起看：

```python
# main() 选择并传入具体实现
answer = agent_loop(messages, model, tools)

# agent_loop() 决定何时调用它们（节选）
reply = model(messages)
# ...
result = run_tool(call)
```

> **读图约定**：蓝色表示调用接口，绿色表示具体实现，黄色标出装配、转换和需要满足的约束，红色表示循环自身的控制逻辑。虚线表示配置或替换关系，实线表示调用或处理步骤。

**图 1｜依赖注入：谁负责选择实现？**

```mermaid
flowchart TB
    subgraph Direct["假设：循环直接调用具体函数"]
        A["agent_loop<br/>自己传配置和计数器"]
        A --> B["call_model<br/>需要 config"]
        A --> C["run_tool<br/>需要客户端和计数器"]
    end
    subgraph Injected["本章：外部装配，循环调用"]
        D["main() 绑定依赖"]
        D -.->|传入两个闭包| E["agent_loop<br/>决定调用时机与顺序"]
        E --> F["model(messages)"]
        E --> G["run_tool(call)"]
        F --> H["call_model"]
        G --> I["run_tool"]
    end
    classDef control fill:#FEE2E2,stroke:#DC2626,color:#7F1D1D
    classDef contract fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
    classDef impl fill:#DCFCE7,stroke:#16A34A,color:#14532D
    classDef glue fill:#FEF3C7,stroke:#D97706,color:#78350F
    class A,E control
    class F,G contract
    class B,C,H,I impl
    class D glue
```

在「外部装配」这一侧，两个 `run_tool` 同名但角色不同：蓝色是循环接收的形参，实际传入的是 `tools` 闭包；绿色是闭包最终调用的多参数函数。

这段代码可以从三个角度理解：

- **依赖注入（DI）：依赖从哪里来？** 循环通过参数接收两个可调用对象，不在内部创建 HTTP 客户端或搜索客户端。`main()` 是装配入口（Composition Root）。
- **依赖倒置原则（DIP）：高层逻辑依赖什么？** 循环依赖两个回调约定，不直接依赖 `urllib` 或 Tavily SDK。不过，消息格式仍带有具体协议的特征，依赖倒置只做到了部分层面。
- **控制反转（IoC）：谁决定何时调用？** 外部提供模型调用和工具执行的实现，由循环在预定步骤回调它们。这里说的是调用时机；至于下一步要查哪个景点，仍由模型根据反馈决定。

检验解耦是否有效，可以尝试把网络请求换成测试桩：让 `model` 先返回一条工具请求，再返回最终答案；让 `run_tool` 返回固定结果。这样不访问网络，也能验证第二轮模型输入里是否有与请求 ID 匹配的工具结果。

## 三、哪些设计模式适合解释这段代码？

### 1. 模板方法与策略：固定骨架和可替换行为

`agent_loop` 固定了「调模型、检查请求、执行工具、回写结果」的算法骨架。这与**模板方法（Template Method）**的意图相似。经典 GoF 写法由父类定义骨架、子类重写步骤；这里用接收函数参数的**高阶函数**完成组合，没有继承关系。

**图 2｜固定同一段循环，改变其中一步：靠继承还是靠组合？**

```mermaid
flowchart TB
    subgraph Template["经典模板方法 · 继承示意"]
        A["父类 run()<br/>定义循环顺序"] --> B["可重写步骤<br/>execute(call)"]
        B -.->|子类重写| C["执行子类<br/>调用真实工具"]
        B -.->|子类重写| D["回放子类<br/>读取历史结果"]
    end
    subgraph Strategy["本章的函数组合 · 策略式替换"]
        E["agent_loop<br/>定义循环顺序"] --> F["回调参数<br/>run_tool(call)"]
        F -.->|传入实现| G["tools 闭包<br/>本章实际执行"]
        F -.->|也可传入| H["回放函数<br/>假设的测试实现"]
    end
    classDef control fill:#FEE2E2,stroke:#DC2626,color:#7F1D1D
    classDef contract fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
    classDef impl fill:#DCFCE7,stroke:#16A34A,color:#14532D
    class A,E control
    class B,F contract
    class C,D,G,H impl
```

**策略（Strategy）**关注的是同一职责下可互换的行为。沿着图中同一个蓝色节点看，下面的两个绿色实现是二选一，不是依次执行。`model` 和 `run_tool` 则是两个不同的职责，不能彼此替换。仅凭参数是回调，还不能断定采用了策略模式。

### 2. 闭包与适配器：绑定参数和转换接口

[`main()` 中的闭包](../../code/chapter01/travel_assistant/main.py#L266-L275) 把运行时依赖保留下来。例如：

```python
def model(current_messages):
    return call_model(current_messages, config)
```

`config` 已经绑定，循环每次只需提供消息。这是用**闭包实现部分应用（Partial Application）**。同理，`tools` 捕获的是同一个 `counts` 字典，所以多轮工具调用共享本次运行的配额。

这两个闭包有适配函数签名的作用。更能说明**适配器（Adapter）**意图的是 [`AIHubTavilyClient`](../../code/chapter01/travel_assistant/main.py#L16-L50)：它对外提供 `search_web` 所用的 `search(...)` 接口，对内把调用转换成 AIHub 的 HTTP 请求。切换客户端时，`search_web` 无需了解两种接入方式的差异。

**图 3｜闭包与适配器：补齐参数，还是转换调用方式？**

```mermaid
flowchart TB
    subgraph Closure["闭包 · 预先绑定参数"]
        A["循环调用<br/>model(messages)"] --> B["model 闭包<br/>补上已捕获的 config"]
        B --> C["call_model(messages, config)"]
    end
    subgraph Adapter["适配器 · 转换调用方式"]
        D["搜索工具调用<br/>client.search(...)"] --> E["AIHubTavilyClient<br/>构造请求头与 JSON 请求体"]
        E -->|HTTP POST| F["AIHub 搜索服务"]
    end
    classDef contract fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
    classDef impl fill:#DCFCE7,stroke:#16A34A,color:#14532D
    classDef glue fill:#FEF3C7,stroke:#D97706,color:#78350F
    class A,D contract
    class B,E glue
    class C,F impl
```

看黄色节点做了什么：闭包让调用方少传一个参数，适配器让调用方不必理解另一套协议。两者也可以同时使用，例如用闭包编写一个协议适配器。

### 3. 工具分发器与保护代理：关键看能否透明替换

保护代理（Protection Proxy）通常与被代理对象提供相同的接口，调用方可以在不改调用方式的情况下，用代理替换原对象。

本例中，`run_tool` 接收结构化调用请求，返回 JSON 字符串；`read_document(name)` 和 `search_web(client, query)` 接收各自的业务参数，返回字典。三者不能透明替换。`run_tool` 还需要根据工具名选择执行目标，因此更准确的名称是**带校验和配额控制的工具分发器（Dispatcher）**。

如果把分发逻辑提取为 `execute(call)`，再由同样提供 `execute(call)` 的包装器检查权限，通过后委托给原执行器，这个包装器才是典型的保护代理。

**图 4｜分发器与保护代理：调用方能否原样换回真实执行器？**

```mermaid
flowchart TB
    subgraph Dispatcher["本章 · 按工具名分发"]
        A["agent_loop"] --> B["run_tool 分发器<br/>校验、解析与路由"]
        B -->|读取文件| C["read_document(name)"]
        B -->|搜索网页| D["search_web(client, query)"]
    end
    subgraph Proxy["保护代理 · 假设的重构"]
        E["agent_loop"] --> F["代理接口<br/>execute(call)"]
        F --> G{"权限检查"}
        G -->|通过，原样委托| H["真实执行器接口<br/>execute(call)"]
        G -->|拒绝| I["不执行工具"]
    end
    classDef control fill:#FEE2E2,stroke:#DC2626,color:#7F1D1D
    classDef contract fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
    classDef impl fill:#DCFCE7,stroke:#16A34A,color:#14532D
    classDef glue fill:#FEF3C7,stroke:#D97706,color:#78350F
    class A,E control
    class F,H contract
    class C,D impl
    class B,G,I glue
```

分发器把一个结构化请求拆成不同工具的参数；代理在放行前后保留相同的 `execute(call)` 接口。**有权限检查并不足以判定是代理。**

## 四、两个函数签名没有写出的契约

即便新实现仍满足 `model(messages) → reply` 和 `run_tool(call) → str`，也不一定能直接替换。还要核对以下约定：

- **消息协议**：循环读取 `tool_calls`、`content` 和 `call["id"]`，并构造 `role: "tool"`、带 `tool_call_id` 的消息。若接入第 1 章 1.1.3 举例的 Responses API，需要在外围转换 `function_call` / `function_call_output` 等消息，或修改循环。
- **失败处理**：搜索额度用尽时，`run_tool` 返回 `ok: false` 的 JSON，模型还有机会调整；工具总额度用尽时，它抛出 `RuntimeError`，直接中止循环。两种行为不能随意互换。
- **终止规则**：没有 `tool_calls` 就返回答案。若要求结束前先验收行程、失败后继续补查，就要改变这个分支的行为。详见[Agent Loop 终止机制与后台常驻保活](agent_loop_termination_and_liveness.md)。

## 五、对照第 2 章：哪些变化真的没有改动循环？

第 2 章的 [`agent_loop`](../../code/chapter02/travel_assistant/loop.py) 沿用了第 1 章的执行顺序。变化发生在工具侧：[`ToolRegistry`](../../code/chapter02/travel_assistant/registry.py) 把工具说明、参数 Schema 和处理函数登记在一起，[插件](../../code/chapter02/travel_assistant/plugins/) 通过注册工具扩展能力。循环仍然每次提交一个 `call`，收到一个字符串结果。

这里已经有了注册表和插件，但配额检查、参数校验和异常处理仍集中在 `ToolRegistry.execute()` 中。只有把这些处理步骤拆成可独立组合、按顺序委托的环节，才适合称为中间件链（Middleware）。

**图 5｜解耦全景：新需求会改到哪一层？**

```mermaid
flowchart TB
    A["agent_loop<br/>逐个执行、配对写回、判断停止"]
    A --> B["模型回调<br/>model(messages)"]
    A --> C["工具回调<br/>run_tool(call)"]
    B --> D["消息约定<br/>tool_calls、content、调用 ID"]
    C --> E["结果约定<br/>返回字符串或抛出异常"]
    D --> F["模型调用实现<br/>兼容的模型客户端"]
    E --> G["工具执行实现<br/>第 1 章分发器或第 2 章注册表"]
    classDef control fill:#FEE2E2,stroke:#DC2626,color:#7F1D1D
    classDef contract fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
    classDef impl fill:#DCFCE7,stroke:#16A34A,color:#14532D
    classDef glue fill:#FEF3C7,stroke:#D97706,color:#78350F
    class A control
    class B,C contract
    class D,E glue
    class F,G impl
```

从下往上读：**绿色实现**可以替换，前提是它满足**蓝色接口**和**黄色约定**。如果需求触及**红色控制逻辑**，例如把逐个执行改成并发调度，就要重新考虑循环和执行器的分工。

回到开头的两个问题：**换搜索服务，改变的是单次调用的实现；改成并发搜索，改变的是一批调用的调度方式。** 判断一项扩展要不要改 Loop，先看它改变了哪条约定，再选择合适的设计模式。
