# Agent Loop 终止机制与后台常驻保活

> 关联主线：[第 1 章学习笔记](../chapters/chapter01.md)（1.3.3 延伸专题） · [旅行助手源码 `main.py](../../code/chapter01/travel_assistant/main.py)`

在学习第 1 章 14 行 `agent_loop` 时，很容易连续冒出三个进阶问题：

1. 既然经典 ReAct 靠模型显式输出 `Finish` 终止，为什么现代 Function Calling 默认改成“回复里没有 `tool_calls` 就停”？
2. 如果模型还想继续思考，或者只输出了一句中间过渡语（忘了带 `tool_calls`），不会误停吗？
3. 后台 7×24 长期驻守的 Agent（比如 OpenClaw），是不是靠“一直不调 `finish`”来保活的？

这篇专题把**单次循环怎么停（Termination）**和**后台常驻怎么活（Liveness）**两层机制彻底拆开讲清。

---

## 一、先划清边界：单次任务「不误停」≠ 后台常驻「保活」

这是最容易混淆的一对概念，它们分属完全不同的两个层次：

- **单次循环终止（Loop Termination）**：解决的是**一次任务运行（Run / Episode）内部**“什么时候算做完、要不要再调一次模型或工具”。单次 Run 终究有终点，上下文窗口与调用预算都是有限的。
- **后台长期驻守保活（Daemon Liveness）**：解决的是**跨任务、跨小时/跨天的长期在线与主动响应**。生产系统**绝不会**靠“故意不结束 LLM 循环、让一个 `while True` 永远挂着”来保活——那样很快会撑爆上下文、烧光 token 账单，且进程重启即丢失状态。

```mermaid
flowchart TB
    subgraph L1["外层：进程级长期驻守与唤醒（保活层）"]
        G["常驻守护进程（Gateway / systemd / launchd）"]
        E1["外部消息 / Webhook"] --> G
        E2["定时调度（Heartbeat / Cron）"] --> G
        E3["后台任务 / 子代理回调"] --> G
    end

    G -- "事件触发：唤醒一次独立 Run" --> L2

    subgraph L2["内层：单次 Agent Loop（终止层）"]
        M["调用 LLM"] --> D{"是否继续？"}
        D -- "有 tool_calls / 队列新消息 / 未过门禁" --> T["执行工具并写回上下文"] --> M
        D -- "满足终止条件" --> S["落盘状态 · 结束本次 Run"]
    end

    S -- "释放模型调用，回到休眠待命" --> G
```

---

## 二、单次 Loop 的三种终止设计（演进对比）

把“还要不要继续行动”的判断权交给模型，是 ReAct 与现代 Agent Loop 区别于固定工作流的核心。随着模型协议演进，终止机制经历了 **纯文本约定 → 协议隐式退出 → 工具级强门禁** 三个阶段：

### 1. 经典 ReAct：纯文本显式 `Finish`（历史起点）

```text
Thought: 已查到开放时间与交通，信息足够。
Action: Finish[杭州两日游方案……]
```

- **为什么这样设计**：2022 年纯文本补全模型没有结构化 `tool_calls`，每轮必须填满 `Action:` 槽位，只能造一个伪动作 `Finish[...]` 告诉程序停止循环。
- **核心短板**：依赖脆弱的正则解析，长文本答案极易破坏格式或被截断，已被原生工具协议取代。

### 2. 原生 Function Calling：无 `tool_calls` 隐式终止（现代默认）

```python
if not reply.get("tool_calls"):
    return reply["content"]   # 无新工具请求 → 直接返回自然语言答案
```

- **解决了什么**：① 思考可在**单轮推理内**完成（如 `reasoning_content`），不必为了“再想想”空转 API；② 最终回复直接以自然语言**流式输出**，无需把几千字塞进 JSON 参数做转义。
- **潜在隐患**：模型若中途只输出一句过渡语（如“好的，下面我去查交通”）且漏发 `tool_calls`，循环会把它误判为最终答案提前结束。
- **适用场景**：交互式对话助手、轻量任务（如第 1 章旅行助手）。

### 3. `tool_choice="required"` + 显式 `finish` 工具（长程强控）

```python
# 接口设 tool_choice="required"，强迫模型每轮必须调工具
if call.name == "finish":
    if pass_acceptance_check(call.args):   # 在结束入口挂载验收门禁
        return call.args["summary"]
    return {"ok": False, "error": "测试未通过，请继续修复"}
```

- **解决了什么**：① 彻底堵住“中途插话就误停”的漏洞；② 把验收逻辑直接卡在 `finish` 入口，不达标就打回循环继续干活（需要显式留痕推理时，还可配一个无副作用的 `think(thought)` 工具）。
- **代价**：协议交互更重，不适合直接流式闲聊。
- **适用场景**：一次性长程封闭任务（如 SWE-Agent、代码修复、自动评测）。

> **工程共性**：在最小 Demo 里，“无 `tool_calls`”等于立刻停止；但在工程级系统里，无论隐式还是显式，模型发出的都只是**“提议结束”**，外围程序（Harness）始终握有两道最终控制权——**继续检查 / 验收门禁**（见 [1.1.3](../chapters/chapter01.md#113-大语言模型与运行循环)）与 **硬上限兜底**（最大步数、超时、死循环检测）。

---

## 三、真实案例拆解：OpenClaw 的双层实现

以常驻个人 Agent 框架 **OpenClaw** 为例，可以看到它如何把“外层保活”与“内层终止”清晰拆开：

### 1. 外层保活：Gateway 守护进程 + 事件唤醒 + 静默契约

- 树形文字流程图：

```text
常驻 Gateway 进程（launchd / systemd 托管，空闲时不调模型、不耗 token）
│
├─ [事件 1] 外部用户消息到达
│    └──▶ 唤醒一次独立 Turn ──▶ 正常推送回复给用户
│
├─ [事件 2] Heartbeat / Cron 定时巡检（默认 30m）
│    └──▶ 唤醒一次独立 Turn ──▶ 检查结果
│          ├─ 返回 NO_REPLY 或 heartbeat_respond(notify=false)
│          │    └──▶ 静默吞掉对外推送（按需留存内部观察，不打扰用户）
│          └─ 发现异常 / 待办提醒
│               └──▶ 主动推送告警给用户
│
└─ [事件 3] 后台 exec / 子代理完成回调
     └──▶ 唤醒一次独立 Turn ──▶ 汇总结果并收尾
```

- **常驻载体**：单个 **Gateway** 守护进程维持所有聊天渠道长连接与会话状态（见 [Gateway Architecture](https://docs.openclaw.ai/concepts/architecture)）。
- **三类唤醒**：外部用户消息、定时巡检（Heartbeat / Cron，默认 30 分钟，见 [Heartbeat 文档](https://github.com/openclaw/openclaw/blob/v2026.10.2/docs/gateway/heartbeat.md)）、以及后台 `exec` / 子代理完成后的异步事件回调。
- **什么是「一次独立 Turn」**：由单次事件触发、在长期 `Session` 上跑完一整遍 Agent Loop（含多次模型调用与工具执行）直至交差休眠的完整回合。
- Openclaw层级关系： `Session（跨天会话） > Turn / Run（单次唤醒回合） > 单次 LLM 调用`。耗时任务不会把当前 Turn 长期挂死，而是拆成后台异步 Task，跑完后再回调唤醒新 Turn 收尾。
- **静默契约**：心跳无异常时模型返回 `NO_REPLY`（旧版 `HEARTBEAT_OK`）或调用 `heartbeat_respond(notify: false)`，Gateway 吞掉对外推送，同时可按需留存有价值的内部观察给下次对话。

### 2. 内层终止：无 `tool_calls` + 双层循环队列检查

对照源码 [`packages/agent-core/src/agent-loop.ts`](https://github.com/openclaw/openclaw/blob/6b3f7272/packages/agent-core/src/agent-loop.ts) 与 [Agent Loop 文档](https://docs.openclaw.ai/concepts/agent-loop)，OpenClaw 单次 Run **不靠强制 `finish` 工具**，而是用双层循环控制退出：

```text
开始本轮 Run
│
└─ 【外层循环：防止漏接排队中的后续消息】
     │
     ├─ 【内层循环：工具执行闭环 + 中途插话】
     │    └─ 1. 流式调用模型（streamAssistantResponse）
     │         ├─ 有 toolCalls（stopReason == "toolUse"）
     │         │    └─ 2. 执行工具批次，并收集期间用户插话（steeringMessages）
     │         │         ├─ 触发终结性交付（batch.terminate）──▶ 提前跳出内层，进入外层复检
     │         │         └─ 普通工具结果写回上下文 ──────────▶ 回到步骤 1（内层下一轮）
     │         │
     │         └─ 无 toolCalls（模型提议结束）
     │              ├─ 仍有未处理的 steeringMessages ───────▶ 注入上下文，回到步骤 1
     │              └─ 已清空 ───────────────────────────────▶ 离开内层，进入外层复检
     │
     └─ 【外层复检：getFollowUpMessages】
          ├─ 队列里有新到达的 follow-up 消息 ──▶ 注入上下文，回到【外层循环】再跑一轮
          └─ 队列彻底为空 ─────────────────────▶ 发出 agent_end，落盘状态并结束 Run
```

- **内层退出**：模型不再发起 `toolUse` 时准备停止；若期间用户发来新插话（steering），注入 `pendingMessages` 继续下一轮。
- **外层兜底**：准备退出前再拉取一次 `follow-up` 队列（或检查 Responses API 的 `end_turn: false`），确认无待处理消息才真正结束本次 Run。
- **特例与硬止损**：确认已送达最终回复或 `final: true` 的 reaction 可直接设 `terminate` 收束；外围内置死循环检测（`toolLoopRecoveryState`）、超时与中止信号强行兜底。

---

## 四、三类 Agent 选型指南

### 1. 交互式对话助手（旅行助手、客服、日常问答）

- **单次怎么停**：**无 `tool_calls` 隐式终止** + 最大步数上限。
- **长期怎么活**：按用户消息即时触发，只需持久化会话历史，无需后台常驻循环。

### 2. 一次性长程封闭任务（自动修 Bug、深度研报、离线评测）

- **单次怎么停**：`**tool_choice="required"` + 显式 `finish` 工具**，在 `finish` 入口挂验收门禁（可选配 `think` 工具留痕）。
- **长期怎么活**：由任务队列或工作流编排驱动，靠状态检查点（Checkpoint）实现断点续跑。

### 3. 7×24 后台常驻助手（OpenClaw 类个人/运维值守助手）

- **单次怎么停**：**无 `tool_calls` + 外围双层队列/门禁检查**（支持中途插话与异步收尾）。
- **长期怎么活**：**OS 守护进程（Gateway）+ Heartbeat / Cron + 异步事件回调**——每次唤醒跑一次有限 Run，跑完落盘即休眠。
