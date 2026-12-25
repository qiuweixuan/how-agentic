# How-Agentic 学习计划

> 项目：《从零开始设计智能体》（`datawhalechina/how-agentic`）  
> 目标：系统掌握现代 Agent 系统的核心机制（Agent Loop、Harness、上下文与缓存、RAG 与记忆），并结合代码实验深入记忆系统、多智能体协作、自进化、Agentic RL、具身智能体与 Agent Infra 六大方向。

---

## 一、学习前准备

建议先完成基础环境与阅读工具准备，不必一次性安装全书所有章节依赖，按当前章节按需配置即可。

- [ ] **配置阅读方式**（任选其一）
  - 本地阅读：在仓库根目录运行 `python tools/serve.py`（推荐 Python 3.13），通过浏览器打开提示地址
  - 在线阅读：[How-Agentic 在线手册](https://datawhalechina.github.io/how-agentic/zh/)
  - 辅助可视化：[How-Agentic-Companion 在线交互演示](https://liu567may.github.io/How-Agentic-Companion/)（可免配环境逐步对照执行轨迹与源码）
- [ ] **准备模型 API**：准备好兼容 OpenAI 接口的文本模型 API Key（以及第 2 章搜索/地图 API、第 6 章图文视频 API，按章按需配置，**切勿将 `.env` 提交到 Git**）
- [ ] **下载共用资源包**（做到第 2 章及后续实验前完成）：按 [`resources/下载与放置.md`](../../resources/下载与放置.md) 下载资源包，在项目根目录解压后执行 `python code/materials.py` 校验输出“材料准备完成”
- [ ] **规划算力环境**
  - **本地 CPU + API**：覆盖第 1–4、6、7 章，以及第 5 章（除 5-5）、第 8 章（8-2 环境）
  - **本地 Docker + API**：覆盖第 10 章 Agent 工作台
  - **云端 GPU**（推荐 [AutoDL 镜像](../../deployment/autodl/README.md) 或 [AMD Radeon Cloud](../../deployment/amd/README.md)）：覆盖第 5 章（5-5 微调）、第 8 章（8-1 / 8-3 RL 训练）、第 9 章（9-2 VLA 训练）

---

## 二、总体进度总览

全书分为 **上篇（第 1–4 章，必须按顺序打牢基础）** 与 **下篇（第 5–10 章，六大独立专题，可按兴趣切入）**。按每周投入 6–10 小时估算，完整走完约需 **8 周**。

| 阶段 | 建议周期 | 章节 | 主题项目 / 实践 | 运行条件 | 进度 |
| --- | --- | --- | --- | --- | :---: |
| 导读 | Day 1 | [前言](../../docs/zh/preface.md) & [代码说明](../../code/README.md) | 了解全书结构与实验组织方式 | 无 | [ ] |
| 上篇 | 第 1 周 | [第 1 章 认识智能体](../../docs/zh/part01/chapter01.md) | [旅行助手起步](../../code/chapter01/README.md) | CPU + 模型/搜索 API | [x] |
| 上篇 | 第 1 周 | [第 2 章 工具与执行](../../docs/zh/part01/chapter02.md) | [工具与插件](../../code/chapter02/README.md)（实验 2-1 ~ 2-5） | CPU + 模型/地图 API | [ ] |
| 上篇 | 第 2 周 | [第 3 章 理解上下文](../../docs/zh/part01/chapter03.md) | [上下文管理](../../code/chapter03/README.md)（实验 3-1 ~ 3-4） | CPU + 模型 API | [ ] |
| 上篇 | 第 2 周 | [第 4 章 知识与记忆](../../docs/zh/part01/chapter04.md) | [检索与记忆](../../code/chapter04/README.md)（实验 4-1 ~ 4-3） | CPU + 本地检索模型 + API | [ ] |
| 导读 | 第 3 周初 | [下篇导读](../../docs/zh/part02/introduction.md) | 明确研究问题意识与“四问法” | 无 | [ ] |
| 下篇 | 第 3 周 | [第 5 章 智能体记忆](../../docs/zh/part02/chapter05.md) | [Feya 个人助手](../../code/chapter05/README.md)（实验 5-1 ~ 5-6） | CPU + API（5-5 需 GPU） | [ ] |
| 下篇 | 第 4 周 | [第 6 章 多智能体协作](../../docs/zh/part02/chapter06.md) | [咕铛的厨房](../../code/chapter06/README.md)（实验 6-1 ~ 6-6） | CPU + 文本/多模态 API | [ ] |
| 下篇 | 第 5 周 | [第 7 章 自进化智能体](../../docs/zh/part02/chapter07.md) | [灯火小镇](../../code/chapter07/README.md)（实验 7-1 ~ 7-3 + 扩展） | CPU + 模型 API | [ ] |
| 下篇 | 第 6 周 | [第 10 章 Agent Infra](../../docs/zh/part02/chapter10.md) | [Agent 工作台](../../code/chapter10/README.md)（实验 10-1 ~ 10-4） | Docker 沙盒 + 模型 API | [ ] |
| 下篇 | 第 7 周 | [第 8 章 Agentic RL](../../docs/zh/part02/chapter08.md) | [电商售后助手](../../code/chapter08/README.md)（实验 8-1 ~ 8-4） | Linux GPU（8-2 仅 CPU） | [ ] |
| 下篇 | 第 8 周 | [第 9 章 具身智能体](../../docs/zh/part02/chapter09.md) | [机器人小食铺](../../code/chapter09/README.md)（实验 9-1 ~ 9-3） | GPU 训练 + 本地仿真 | [ ] |

> 说明：上面将**第 10 章 Agent Infra** 排在第 6 周（位于 GPU 专题之前），便于先在本地连续完成所有工程向专题，再集中开启云端 GPU 完成第 8、9 章（以及可选的 5-5）训练实验，降低算力切换成本。

---

## 三、分阶段详细任务

### 第一阶段：上篇 · 智能体基础（第 1–2 周，按顺序推进）

上篇围绕同一个持续演进的**旅行助手**展开，建议边读正文边跑代码，并对照输出轨迹理解每次模型输入与状态变化。

#### 第 1 周：行动循环与工具执行（Ch01–Ch02）

- **第 1 章：认识智能体**（[`docs/zh/part01/chapter01.md`](../../docs/zh/part01/chapter01.md) / [`code/chapter01/`](../../code/chapter01/README.md)）
  - [x] 精读 1.1–1.5，厘清工作流（Workflow）与智能体（Agent Loop）的边界
  - [x] 运行 `travel_assistant/main.py`，查看输入 `A.md`、`B.md` 与输出轨迹 `messages.json`、`answer.md`
  - [x] 源码精读：`TOOLS`、`run_tool` 与 `agent_loop`，画出一次完整循环的数据流
  - [x] 完成章末思考题

- **第 2 章：工具与执行**（[`docs/zh/part01/chapter02.md`](../../docs/zh/part01/chapter02.md) / [`code/chapter02/`](../../code/chapter02/README.md)）
  - [ ] 精读 2.1–2.6，理解 Agent Harness、容错恢复、MCP 接入、Skills 组织与按需发现
  - [ ] 跑通基础版旅行助手，阅读 `registry.py`（`ToolRegistry.execute`）、`plan_tools.py`（`save_plan`）与 `harness.py`（`assemble`）
  - [ ] 依次完成 5 项随文实验：
    - [x] 实验 2-1：参数检查与版本冲突（`2-1_validation_update`）
    - [x] 实验 2-2：未知结果与状态回读恢复（`2-2_result_recovery`）
    - [ ] 实验 2-3：通过 MCP 查询真实路线（`2-3_mcp_connection`）
    - [ ] 实验 2-4：用 Skill 检查步行行程（`2-4_skill_adoption`）
    - [ ] 实验 2-5：工具目录全量提供 vs 按需加载对比（`2-5_tool_visibility`）

#### 第 2 周：上下文、缓存与知识记忆（Ch03–Ch04）

- **第 3 章：理解上下文**（[`docs/zh/part01/chapter03.md`](../../docs/zh/part01/chapter03.md) / [`code/chapter03/`](../../code/chapter03/README.md)）
  - [ ] 精读 3.1–3.6，重点理解 `TaskState`、输入预算筛选、压缩归档回读与 KV/前缀缓存复用
  - [ ] 精读 `travel_assistant/context.py` 核心类（`TaskState`、`ContextBuilder.build`、`compact`、`Archive`）
  - [ ] 完成 4 项随文实验并打开各自生成的 `experience.html` 对照分析：
    - [ ] 实验 3-1：文本长度与 token 长度（`3-1_tokenization`）
    - [ ] 实验 3-2：多轮行程中的压缩与恢复（`3-2_context_recovery`）
    - [ ] 实验 3-3：KV 复用是否保持计算结果（`3-3_kv_reuse`）
    - [ ] 实验 3-4：共同前缀与实际缓存命中（`3-4_prefix_cache`）

- **第 4 章：知识与记忆**（[`docs/zh/part01/chapter04.md`](../../docs/zh/part01/chapter04.md) / [`code/chapter04/`](../../code/chapter04/README.md)）
  - [ ] 精读 4.1–4.5，理解外部知识（RAG）与跨会话持久记忆（Memory）的分工与协同
  - [ ] 源码精读：`knowledge.py`、`retrieval.py`、`memory_review.py` 与 `memory.py`
  - [ ] 完成 3 项随文实验并对照 `experience.html`：
    - [ ] 实验 4-1：词项检索、向量检索、融合与重排对比（`4-1_semantic_retrieval`）
    - [ ] 实验 4-2：基于本地指南的有据回答与信息缺口识别（`4-2_grounded_answers`）
    - [ ] 实验 4-3：跨会话偏好确认、修订与撤回（`4-3_conversation_memory`）

- **阶段验收**：能用自己的语言讲清“一个最小可用的工程级 Agent 如何串联 Loop、Harness、Context、Cache、RAG 与 Memory”。

---

### 第二阶段：下篇 · 核心工程专题（第 3–6 周）

进入下篇前先阅读 [`docs/zh/part02/introduction.md`](../../docs/zh/part02/introduction.md)。每章建议采用“先体验完整主题项目 → 再拆解专题实验 → 最后做一次综合设计扩展”的节奏。

#### 第 3 周：第 5 章 智能体记忆（Feya 个人助手）

- 正文：[`docs/zh/part02/chapter05.md`](../../docs/zh/part02/chapter05.md) ｜ 代码：[`code/chapter05/README.md`](../../code/chapter05/README.md)
- [ ] 启动 `feya/`，完整走通“说出偏好 → 确认保存 → 换会话提问 → 修改要求”流程
- [ ] 专题实验：
  - [ ] 实验 5-1：历史重放与选择性读取（`5-1_history_reading`）
  - [ ] 实验 5-2：时间与版本记忆（`5-2_temporal_memory`）
  - [ ] 实验 5-3：关联读取（`5-3_relation_memory`）
  - [ ] 实验 5-4：摘要与原文回查（`5-4_summary_readback`）
  - [ ] （选做，GPU）实验 5-5：记忆整理小模型微调（`5-5_memory_writer`）
  - [ ] （选做）关联笔记补充实验（`extensions/amem/`）
- [ ] 综合设计（`5-6_profile_memory`）：在 `feya/` 副本或独立分支上，为 Feya 增加一项自己的记忆能力并实测验证

#### 第 4 周：第 6 章 多智能体协作（咕铛的厨房）

- 正文：[`docs/zh/part02/chapter06.md`](../../docs/zh/part02/chapter06.md) ｜ 代码：[`code/chapter06/README.md`](../../code/chapter06/README.md)
- [ ] 观看示例短片 `film_studio/examples/gudang/gudang-story-v4.mp4`，体验 `film_studio/` 短片工作台
- [ ] 厘清三类协作模式：**委派式（6.2）**、**交接式（6.3）**、**团队式（6.4）** 及编排与评价机制（6.5–6.6）
- [ ] 专题实验：
  - [ ] 实验 6-1：委派——两份分镜接成一个故事（`6-1_storyboard_collaboration`）
  - [ ] 实验 6-2：交接——剪辑成员接续修改与追问（`6-2_specialist_handoff`）
  - [ ] 实验 6-3：团队——协调动作、时长与声音（`6-3_team_negotiation`）
  - [ ] 实验 6-4：评价——信息分散下的共同判断（`6-4_information_distribution`）
  - [ ] （进阶选做）实验 6-5：局部通过到整体交付的多模块修复（`6-5_reconciliation`）
- [ ] 综合设计（`6-6_film_extension`）：为短片工作台增加一项协作能力

#### 第 5 周：第 7 章 自进化智能体（灯火小镇）

- 正文：[`docs/zh/part02/chapter07.md`](../../docs/zh/part02/chapter07.md) ｜ 代码：[`code/chapter07/README.md`](../../code/chapter07/README.md)
- [ ] 启动 `town/` 体验灯火小镇四幕故事，翻看小灯手册中沉淀的记录
- [ ] 理解自进化的四个层次：经验更新 → 指令与技能优化 → 运行程序改进 → 适用范围与版本维护
- [ ] 专题实验：
  - [ ] 实验 7-1：从筹备经历到技能复用（`7-1_skill_evolution`）
  - [ ] 实验 7-2：把核对方法写成程序并接入交付（`7-2_program_evolution`）
  - [ ] 实验 7-3：用途确认、版本比较与回退（`7-3_candidate_archive`）
- [ ] 综合设计（`town/OPEN_DESIGN.md`）：为小镇增加一项更新能力（如“雨天换场地”）

#### 第 6 周：第 10 章 Agent Infra（Agent 工作台）

- 正文：[`docs/zh/part02/chapter10.md`](../../docs/zh/part02/chapter10.md) ｜ 代码：[`code/chapter10/README.md`](../../code/chapter10/README.md)
- [ ] 按 [`code/chapter10/workbench/README.md`](../../code/chapter10/workbench/README.md) 准备 Docker 与 Python 3.11+ 环境，启动 Agent 工作台体验暂停与恢复
- [ ] 专题实验（运行后重点查看 `report.html` 并对照核心源码）：
  - [ ] 实验 10-1：独立工作空间与隔离边界（`10-1_execution_environment`，读 `runtime.py`、`tasks.py`）
  - [ ] 实验 10-2：持久运行与中断恢复（`10-2_durable_execution`，读 `store.py`、`agent.py`）
  - [ ] 实验 10-3：多任务并发调度与耗时分析（`10-3_task_scheduling`，读 `controller.py`、`store.py`）
  - [ ] 实验 10-4：运行预算控制与停止交付说明设计（`10-4_runtime_budget`，读 `budget.py`、`store.py`、`agent.py`）

---

### 第三阶段：下篇 · 训练与具身专题（第 7–8 周，云端 GPU 按需）

> 建议：在云端环境先以无卡模式下载权重与准备材料，校验无误后再开启 GPU 跑训练与评测，减少算力浪费。

#### 第 7 周：第 8 章 Agentic RL（电商售后助手）

- 正文：[`docs/zh/part02/chapter08.md`](../../docs/zh/part02/chapter08.md) ｜ 代码：[`code/chapter08/README.md`](../../code/chapter08/README.md)
- [ ] 先在本地 CPU 完成 **实验 8-2：退货环境的构建与检查**（`8-2_returns_environment`），动手交互体验订单规则与工具反馈
- [ ] 精读 8.1–8.5，理解奖励设计、GRPO 工具调用闭环、多步策略学习 GiGPO 与训练诊断方法
- [ ] 在 Linux GPU 环境（如 AutoDL）完成训练与评测：
  - [ ] 实验 8-1：计算器工具使用与 GRPO 完整闭环（`8-1_calculator_grpo`）
  - [ ] 实验 8-3：用 GiGPO 训练多步退货智能体（`8-3_returns_gigpo`）
  - [ ] 对照 [`code/chapter08/RESULTS.md`](../../code/chapter08/RESULTS.md) 分析训练曲线、失败分支与调用代价
- [ ] 综合设计：完成 **实验 8-4：处理退货提交前的客户改意**（`8-4_customer_revision`）

#### 第 8 周：第 9 章 具身智能体（机器人小食铺）

- 正文：[`docs/zh/part02/chapter09.md`](../../docs/zh/part02/chapter09.md) ｜ 代码：[`code/chapter09/README.md`](../../code/chapter09/README.md)
- [ ] 观看示例装盘视频 `code/chapter09/assets/food-shop.mp4`，理解 VLA（SmolVLA）动作分块预测与闭环控制
- [ ] 专题实验（按“接通接口 → 学习动作 → 闭环执行”推进）：
  - [ ] 实验 9-1：三路相机观察、动作接口检查与示范回放（`9-1_robot_interface`，无需加载模型）
  - [ ] 实验 9-2：从示范中微调装盘动作模型（`9-2_policy_learning`，可用云端 GPU 训练后导出检查点）
  - [ ] 实验 9-3：加载检查点在仿真场景中闭环执行与失败定位（`9-3_closed_loop`）
- [ ] 对照 [`code/chapter09/RESULTS.md`](../../code/chapter09/RESULTS.md) 理解“训练损失下降 ≠ 任务完成率上升”的原因
- [ ] 综合设计：为小食铺设计并验证“抓空后先暂停/提醒”的检测与处理策略

---

## 四、按目标裁剪的快速路线（可选）

如果时间有限，可以在完成 **上篇（Ch01–Ch04）** 后按个人方向优先选修：

- **Agent 工程与产品架构路线**：Ch01–Ch04 → **Ch10（Agent Infra）** → **Ch05（记忆）** → **Ch06（多智能体）**
- **Agent 能力演进与自动化路线**：Ch01–Ch04 → **Ch07（自进化）** → **Ch05（记忆）** → **Ch06（多智能体）**
- **算法与前沿研究路线**：Ch01–Ch04 → **Ch08（Agentic RL）** → **Ch07（自进化）** → **Ch09（具身智能体）**

---

## 五、每章通用学习方法与复盘模板

遵循本书下篇导读的建议，每学完一章或一个机制实验，围绕以下 **四个核心问题** 写一份简短复盘（可直接建在 `notes/chapters/` 目录，不提交仓库）：

1. **它改变了什么？**（改动了 Agent 系统的哪一环：提示/工具/上下文/记忆/编排/运行时/模型参数？）
2. **为什么可能有效？**（背后的系统假设与权衡取舍是什么？）
3. **需要什么前提条件？**（依赖什么模型能力、数据结构、环境隔离或算力/成本边界？）
4. **实验检验了哪一环？**（修改单个变量后的真实轨迹、对照数据与失败案例有哪些？）

### 学习记录模板

```markdown
### 第 X 章：《章节名》学习复盘（YYYY-MM-DD）
- **核心机制总结**：
- **跑通的实验与关键改动**：
- **观察到的反直觉现象 / 失败案例**：
- **可迁移到自己项目的启发**：
```
