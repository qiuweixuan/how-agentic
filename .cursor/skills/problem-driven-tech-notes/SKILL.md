---
name: problem-driven-tech-notes
description: >-
  Use when writing, restructuring, or revising technical study notes, chapter
  guides, concept explainers, or experiment walkthroughs under notes/. Skip for
  terse READMEs, API references, changelogs, or code comments.
---

# Problem-Driven Technical Notes

Write technical notes that help readers **reason about unfamiliar cases** instead of memorizing flat checklists of implementation details.

## When to Apply (Optional by Design)

- **Apply** when writing or rewriting chapter study notes, conceptual comparisons, architecture walkthroughs, or experiment summaries (e.g., `notes/chapters/*.md`, `notes/topics/*.md`).
- **Skip** when writing terse READMEs, CLI usage docs, API tables, changelogs, or raw reference specs where brevity beats narrative.

## Section Blueprint

Structure each conceptual subsection using this progression:

```markdown
### X.Y.Z <知识主题>：<核心问题？>

<1–2 句具体场景或反例痛点：不这样设计会怎样翻车？>

<可选：决策图或泳道时序图>

**1. <维度一>：<具体问题？>**

<先抛反例/风险，再引出机制或代码设计，保留精确代码行号链接>

> <一句可迁移的金句收束>

**2. <维度二>：<具体问题？>**

<用同一条主线案例继续推进，必要时用“坏例子 vs 好例子”的 JSON/代码对比>

> <一句可迁移的金句收束>

**核心总结：<一句话点题，配 3 条可复用结论。>**

- **<关键词 1>**：<一句话>；
- **<关键词 2>**：<一句话>；
- **<关键词 3>**：<一句话>。

#### 工程注意事项

- **<边界或陷阱 1>**：<并发边界、事务要求、协议完整性、适用范围等不打断主线的细节>
```

## Core Writing Rules

1. **Heading alignment contract (write question first, derive left phrase from it)**:
   Format sibling `###` headings as `<知识主题>：<核心问题？>` using this 3-step recipe—never copy a multi-topic book title onto the left and tack a random question onto the right:
   - **Step 1 (Body → Question)**: Summarize what **80% of the section body** actually resolves into one crisp question (`<核心问题？>`). Minor examples stay out of the heading.
   - **Step 2 (Question → Left phrase)**: Compress that **exact same question** into a 4–8 character noun phrase (`<知识主题>`) with identical scope (never `A 与 B：只问 B？`).
   - **Step 3 (Sibling chain & post-edit check)**: Read all `###` questions under the same `##` consecutively—they must form a tight progression with no overlap or skipped step. Re-check the heading after every substantive body edit.
   - **Contrast**:
     - ❌ `通信结构与服务封装：本地函数怎么变成独立服务？`（left pairs two topics; right asks only about a minor server example while the body explains how Harness talks to MCP）
     - ✅ `MCP 的通信架构：Harness 怎么和 MCP 服务对话？`（left and right share exact scope, match the body, and bridge "when to adopt" → "how to wire into the loop"）
2. **Mental models over exhaustive lists**: When explaining classification or trade-offs (e.g., 硬停止 vs 软反馈、静态约束 vs 动态前置条件), lead with a short **decision rule / mnemonic / two-question test** plus 1 contrasting example, rather than enumerating 8+ disconnected scenarios.
3. **Weight depth by real engineering usage**: Allocate prose, tables, and diagrams proportionally to actual engineering adoption. For rarely used or marginal features, state the concept in a sentence (or omit it entirely) rather than giving it equal visual weight or a dedicated diagram alongside core mechanisms.
4. **One truth per section (zero duplicate tables/mnemonics)**: Keep a single decision diagram/table and one takeaway mnemonic per trade-off within a section. Add `#### 辨析` only when introducing a genuinely distinct angle—if a revision folds that angle into the main section, delete the redundant `#### 辨析`.
5. **Separate narrative from caveats**: Keep the main flow focused on *why* a mechanism exists. Move edge cases, locking scope, transaction invariants, and protocol checks into `#### 工程注意事项` at the end of the section.
6. **Stay faithful to code and experiments**:
   - Preserve exact code links (`[symbol](../../code/...#Lx-Ly)`), runnable commands, and measured experiment trajectories (`result.json`, `experience.html`).
   - Frame experiment sections around the question they verify, and keep business-level acceptance distinct from technical validation.
7. **Keep terminology consistent across chapters**:
   - Align with existing chapter vocabulary (e.g., `思考（Thought）/ 行动（Action）/ 观察（Observation）`, `硬停止 / 软反馈`, `静态约束校验 / 动态前置条件校验`, `Harness` before introducing protocol-specific synonyms like `宿主（Host）`).
   - Avoid misleading terms (e.g., prefer `硬停止` over `硬熔断` unless an actual Circuit Breaker is implemented; prefer `静态约束校验` over `静态类型检查` for runtime JSON Schema validation).
8. **Respect approved drafts verbatim**: If the user reviews and approves a draft in chat, write that exact wording and structure into the file without unsolicited rewrites.

## Diagram Guidelines

Choose the lightest format that renders cleanly in strict Markdown previews (where `themeCSS` is blocked):

| Diagram Need | Preferred Format | Key Rules |
| --- | --- | --- |
| Decision tree / branching checks / linear flow | Mermaid `flowchart TD` | **Default to vertical `flowchart TD`** (avoid `flowchart LR`, which clips horizontally in narrow preview panes). Use native `classDef` / `style` colors; stop at the system boundary (e.g., stop soft feedback at「返回错误信息给模型」rather than enumerating model actions). |
| Multi-actor, multi-stage swimlane with colored stage borders | SVG in `notes/assets/` | White outer card (`#ffffff`) for dark/light preview legibility; **hollow colored stage borders (`fill="none"`) with zero background fill**; explicit `<polygon>` arrowheads (avoid relying solely on `<marker>`); explicit `font-family`/`font-size`/`font-weight`; balanced vertical proportion (~`760px` wide, ~`40px` row spacing). |
| Simple swimlane without per-stage border colors | Mermaid `sequenceDiagram` | Use native `opt` frames or `Note over` banners; never use `rect` with `themeCSS` hacks. |

When creating or editing an SVG, validate XML (`xmllint --noout <file>`) and visually inspect a rendered PNG (`sips -s format png <svg> --out /tmp/preview.png`) before finishing.

## Pre-Finish Checklist

- [ ] Every `###` heading passes all three alignment checks: left phrase = right question scope, heading matches 80% of the body, and sibling questions read as a smooth chain
- [ ] Each concept opens with a concrete scenario or failure mode before introducing the mechanism
- [ ] Decision rules or mnemonics replace flat, hard-to-apply scenario lists, with no duplicate table/mnemonic between main body and `#### 辨析`
- [ ] Depth and diagram budget match real-world engineering weight (rarely used features are not over-illustrated)
- [ ] Edge cases and engineering boundaries are cleanly grouped under `#### 工程注意事项`
- [ ] All code links, image paths, and experiment figures remain accurate and intact
- [ ] All Mermaid flowcharts use vertical `flowchart TD` (no clipped `flowchart LR`), and any new SVGs are XML-validated and visually inspected
