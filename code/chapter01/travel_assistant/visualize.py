"""Generate a light-themed interactive HTML trace visualizer for Chapter 1 runs.

Usage:
    .venv/bin/python -X utf8 travel_assistant/visualize.py
    .venv/bin/python -X utf8 travel_assistant/visualize.py travel_assistant/runs/<run_id>
"""

import ast
import json
import sys
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def find_target_run(argv: list[str]) -> Path:
    positional = [arg for arg in argv[1:] if not arg.startswith("--")]
    if positional:
        target = Path(positional[0]).resolve()
        if target.is_file() and target.name == "messages.json":
            return target.parent
        if target.is_dir() and (target / "messages.json").is_file():
            return target
        raise FileNotFoundError(f"未找到 messages.json：{target}")

    runs_dir = ROOT / "runs"
    candidates = sorted(
        (p for p in runs_dir.iterdir() if p.is_dir() and (p / "messages.json").is_file()),
        key=lambda p: p.name,
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError("travel_assistant/runs/ 下还没有运行记录，请先运行 main.py。")
    return candidates[0]


def _extract_tools_from_main() -> list[dict]:
    main_path = ROOT / "main.py"
    if not main_path.is_file():
        return []
    tree = ast.parse(main_path.read_text(encoding="utf-8"), filename=str(main_path))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "TOOLS":
                    value = ast.literal_eval(node.value)
                    if isinstance(value, list):
                        return value
    return []


def load_tools_metadata(run_dir: Path) -> tuple[list[dict], str, str]:
    tools_path = run_dir / "tools.json"
    if tools_path.is_file():
        raw = json.loads(tools_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("tools"), list):
            return raw["tools"], str(raw.get("tool_choice") or "auto"), "tools.json（本次运行记录）"
        if isinstance(raw, list):
            return raw, "auto", "tools.json（本次运行记录）"

    fallback = _extract_tools_from_main()
    if fallback:
        return fallback, "auto", "main.py（历史运行回退）"
    return [], "auto", "未记录"


def build_trace_data(run_dir: Path) -> dict:
    messages = json.loads((run_dir / "messages.json").read_text(encoding="utf-8"))
    answer_path = run_dir / "answer.md"
    answer_md = answer_path.read_text(encoding="utf-8") if answer_path.is_file() else ""
    raw_tools, tool_choice, tools_source = load_tools_metadata(run_dir)
    tools_chars = len(json.dumps(raw_tools, ensure_ascii=False)) if raw_tools else 0

    indexed_tools = []
    for idx, t in enumerate(raw_tools):
        fn = t.get("function") or {}
        params = fn.get("parameters") or {}
        indexed_tools.append(
            {
                "index": idx,
                "type": t.get("type", "function"),
                "name": fn.get("name", f"tool_{idx}"),
                "description": fn.get("description", ""),
                "parameters": params,
                "required": params.get("required") or [],
                "chars": len(json.dumps(t, ensure_ascii=False)),
                "raw": t,
            }
        )

    # Group messages into logical Agent Loop steps:
    # Step 0: initial system + user messages
    # Step k (k >= 1): assistant reply + its subsequent tool messages
    indexed_messages = []
    for idx, msg in enumerate(messages):
        serialized_chars = len(json.dumps(msg, ensure_ascii=False))
        role = msg.get("role", "unknown")
        indexed_messages.append(
            {
                "index": idx,
                "role": role,
                "content": msg.get("content") or "",
                "reasoning_content": msg.get("reasoning_content") or "",
                "tool_calls": msg.get("tool_calls") or [],
                "tool_call_id": msg.get("tool_call_id") or "",
                "chars": serialized_chars,
            }
        )

    # Map tool_call_id -> tool name + args for labeling tool responses
    call_meta: dict[str, dict] = {}
    for m in indexed_messages:
        for tc in m["tool_calls"]:
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed_args = json.loads(raw_args)
            except json.JSONDecodeError:
                parsed_args = {}
            call_meta[tc.get("id", "")] = {
                "name": fn.get("name", "unknown"),
                "raw_args": raw_args,
                "parsed_args": parsed_args,
            }

    for m in indexed_messages:
        if m["role"] in ("system", "user"):
            m["category"] = "base"
            m["label"] = (
                "SYSTEM 行为规则与红线" if m["role"] == "system" else "USER 任务目标"
            )
        elif m["role"] == "assistant":
            m["category"] = "assistant"
            if m["tool_calls"]:
                names = [tc["function"]["name"] for tc in m["tool_calls"]]
                m["label"] = f"Assistant 决策（发起 {len(names)} 次工具调用）"
            else:
                m["label"] = "Assistant 最终回复（无 tool_calls，结束循环）"
        else:
            meta = call_meta.get(m["tool_call_id"], {})
            tool_name = meta.get("name", "tool")
            parsed_args = meta.get("parsed_args") or {}
            m["tool_name"] = tool_name
            m["raw_args"] = meta.get("raw_args", "")
            m["parsed_args"] = parsed_args
            try:
                m["parsed_content"] = json.loads(m["content"])
            except json.JSONDecodeError:
                m["parsed_content"] = {"raw": m["content"]}

            if tool_name == "read_document":
                m["category"] = "doc"
                m["label"] = f"tool: read_document({parsed_args.get('name', '')})"
            elif tool_name == "search_web":
                m["category"] = "search"
                q = str(parsed_args.get("query", ""))
                short_q = q if len(q) <= 20 else q[:20] + "…"
                m["label"] = f"tool: search_web({short_q})"
            else:
                m["category"] = "doc"
                m["label"] = f"tool: {tool_name}"

    steps = []
    # Step 0: all leading non-assistant messages
    cursor = 0
    init_indices = []
    while cursor < len(indexed_messages) and indexed_messages[cursor]["role"] != "assistant":
        indexed_messages[cursor]["added_at_step"] = 0
        init_indices.append(cursor)
        cursor += 1

    init_chars = sum(indexed_messages[i]["chars"] for i in init_indices)
    steps.append(
        {
            "id": 0,
            "short_label": "Step 0 · 启动",
            "title": "组装初始最小上下文（渐进式披露起点）",
            "phase": "perceive",
            "phase_label": "组织初始输入",
            "input_chars": init_chars + tools_chars,
            "input_msg_chars": init_chars,
            "input_msg_count": len(init_indices),
            "added_chars": init_chars + tools_chars,
            "assistant_index": None,
            "tool_indices": [],
            "call_number": 0,
        }
    )

    step_id = 1
    call_num = 1
    while cursor < len(indexed_messages):
        if indexed_messages[cursor]["role"] != "assistant":
            indexed_messages[cursor]["added_at_step"] = step_id - 1
            cursor += 1
            continue

        input_msg_chars = sum(m["chars"] for m in indexed_messages[:cursor])
        input_chars = input_msg_chars + tools_chars
        input_msg_count = cursor

        assistant_idx = cursor
        indexed_messages[assistant_idx]["added_at_step"] = step_id
        cursor += 1

        tool_indices = []
        while cursor < len(indexed_messages) and indexed_messages[cursor]["role"] == "tool":
            indexed_messages[cursor]["added_at_step"] = step_id
            tool_indices.append(cursor)
            cursor += 1

        added_chars = indexed_messages[assistant_idx]["chars"] + sum(
            indexed_messages[i]["chars"] for i in tool_indices
        )

        tcs = indexed_messages[assistant_idx]["tool_calls"]
        if tcs:
            tool_names = {tc["function"]["name"] for tc in tcs}
            if tool_names == {"read_document"}:
                short_label = f"Step {step_id} · 读资料"
                title = f"第 {call_num} 次模型调用：读取本地偏好与约束文件"
                phase = "act"
                phase_label = "感知外存 → 工具执行写回"
            elif "search_web" in tool_names:
                short_label = f"Step {step_id} · 联网搜索"
                title = f"第 {call_num} 次模型调用：并行发起 {len(tcs)} 次网页搜索"
                phase = "think"
                phase_label = "基于反馈自主规划检索"
            else:
                short_label = f"Step {step_id} · 调工具"
                title = f"第 {call_num} 次模型调用：执行 {len(tcs)} 次工具请求"
                phase = "act"
                phase_label = "工具执行与结果回流"
        else:
            short_label = f"Step {step_id} · 生成交付"
            title = f"第 {call_num} 次模型调用：整合证据，输出最终两日游方案"
            phase = "finish"
            phase_label = "无 tool_calls → 结束本轮循环"

        steps.append(
            {
                "id": step_id,
                "short_label": short_label,
                "title": title,
                "phase": phase,
                "phase_label": phase_label,
                "input_chars": input_chars,
                "input_msg_chars": input_msg_chars,
                "input_msg_count": input_msg_count,
                "added_chars": added_chars,
                "assistant_index": assistant_idx,
                "tool_indices": tool_indices,
                "call_number": call_num,
            }
        )
        step_id += 1
        call_num += 1

    # Compute per-call input breakdown for stacked bar chart
    call_breakdowns = []
    for st in steps:
        if st["call_number"] == 0:
            continue
        a_idx = st["assistant_index"]
        cats = {"tools": tools_chars, "base": 0, "assistant": 0, "doc": 0, "search": 0}
        for m in indexed_messages[:a_idx]:
            cats[m["category"]] += m["chars"]
        call_breakdowns.append(
            {
                "label": f"第 {st['call_number']} 次调用",
                "total": sum(cats.values()),
                **cats,
            }
        )

    tool_returns = [
        {
            "index": m["index"],
            "tool_name": m.get("tool_name", "tool"),
            "label": m["label"].replace("tool: ", ""),
            "chars": m["chars"],
            "category": m["category"],
        }
        for m in indexed_messages
        if m["role"] == "tool"
    ]

    all_sources = []
    seen_urls = set()
    for m in indexed_messages:
        if m["role"] == "tool" and m.get("tool_name") == "search_web":
            parsed = m.get("parsed_content") or {}
            q = parsed.get("query", "")
            for item in parsed.get("results") or []:
                url = item.get("url", "")
                if url and url not in seen_urls:
                    seen_urls.add(url)
                    all_sources.append(
                        {
                            "query": q,
                            "title": item.get("title", url),
                            "url": url,
                        }
                    )

    return {
        "run_id": run_dir.name,
        "tools": indexed_tools,
        "tools_chars": tools_chars,
        "tool_choice": tool_choice,
        "tools_source": tools_source,
        "messages": indexed_messages,
        "steps": steps,
        "call_breakdowns": call_breakdowns,
        "tool_returns": tool_returns,
        "sources": all_sources,
        "answer_md": answer_md,
        "total_msg_chars": sum(m["chars"] for m in indexed_messages),
        "total_chars": tools_chars + sum(m["chars"] for m in indexed_messages),
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Agent Loop 轨迹回放 · __RUN_ID__</title>
  <style>
    :root {
      --bg-page: #f8f7f4;
      --bg-surface: #ffffff;
      --bg-subtle: #f3f1ec;
      --bg-hover: #eeece6;
      --border: #e5e2da;
      --border-strong: #d3cec2;
      --text-primary: #18181b;
      --text-secondary: #52525b;
      --text-muted: #71717a;

      --accent: #3b5bdb;
      --accent-soft: #eef2ff;
      --accent-border: #c7d2fe;

      --doc: #0f766e;
      --doc-soft: #ecfdf5;
      --doc-border: #a7f3d0;

      --search: #c2410c;
      --search-soft: #fff7ed;
      --search-border: #fed7aa;

      --base: #64748b;
      --base-soft: #f1f5f9;

      --tools: #7c3aed;
      --tools-soft: #f5f3ff;
      --tools-border: #ddd6fe;

      --danger: #dc2626;
      --shadow-sm: 0 1px 2px rgba(24, 24, 27, 0.04);
      --shadow-md: 0 6px 20px rgba(24, 24, 27, 0.06);
      --radius-sm: 8px;
      --radius-md: 12px;
      --radius-lg: 16px;
    }

    body[data-theme="cool"] {
      --bg-page: #f4f7fb;
      --bg-surface: #ffffff;
      --bg-subtle: #eef3f9;
      --bg-hover: #e5edf7;
      --border: #dce5f0;
      --border-strong: #c5d3e5;
    }

    * { box-sizing: border-box; }

    body {
      margin: 0;
      background: var(--bg-page);
      color: var(--text-primary);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB",
        "Microsoft YaHei", "Segoe UI", Roboto, sans-serif;
      line-height: 1.6;
      -webkit-font-smoothing: antialiased;
    }

    .container {
      max-width: 1220px;
      margin: 0 auto;
      padding: 28px 24px 64px;
    }

    /* Header */
    .hero {
      display: flex;
      flex-wrap: wrap;
      align-items: flex-start;
      justify-content: space-between;
      gap: 16px;
      margin-bottom: 22px;
    }

    .hero-badge {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      font-weight: 600;
      color: var(--accent);
      background: var(--accent-soft);
      border: 1px solid var(--accent-border);
      padding: 3px 10px;
      border-radius: 999px;
      margin-bottom: 8px;
    }

    .hero h1 {
      margin: 0 0 6px;
      font-size: 26px;
      font-weight: 700;
      letter-spacing: -0.02em;
      color: var(--text-primary);
    }

    .hero-sub {
      margin: 0;
      font-size: 13.5px;
      color: var(--text-secondary);
    }

    .hero-sub code {
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 12.5px;
      background: var(--bg-subtle);
      border: 1px solid var(--border);
      padding: 1px 6px;
      border-radius: 5px;
      color: var(--text-primary);
    }

    .toolbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }

    .btn {
      appearance: none;
      border: 1px solid var(--border-strong);
      background: var(--bg-surface);
      color: var(--text-primary);
      font-size: 13px;
      font-weight: 500;
      padding: 7px 14px;
      border-radius: 9px;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      transition: all 0.16s ease;
      box-shadow: var(--shadow-sm);
    }

    .btn:hover:not(:disabled) {
      background: var(--bg-subtle);
      border-color: var(--text-muted);
    }

    .btn:disabled {
      opacity: 0.42;
      cursor: not-allowed;
    }

    .btn-primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
    }

    .btn-primary:hover:not(:disabled) {
      background: #2f4cc7;
      border-color: #2f4cc7;
    }

    .btn-ghost {
      background: transparent;
      border-color: transparent;
      box-shadow: none;
      color: var(--text-secondary);
    }

    .btn-ghost:hover:not(:disabled) {
      background: var(--bg-subtle);
      border-color: var(--border);
      color: var(--text-primary);
    }

    /* KPI Strip */
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 14px;
      margin-bottom: 22px;
    }

    .kpi-card {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-md);
      padding: 16px 18px;
      box-shadow: var(--shadow-sm);
    }

    .kpi-label {
      font-size: 12.5px;
      color: var(--text-muted);
      margin-bottom: 6px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }

    .kpi-value {
      font-size: 24px;
      font-weight: 700;
      letter-spacing: -0.02em;
      color: var(--text-primary);
    }

    .kpi-value.accent { color: var(--accent); }
    .kpi-value.doc { color: var(--doc); }
    .kpi-value.search { color: var(--search); }

    .kpi-note {
      margin-top: 4px;
      font-size: 12px;
      color: var(--text-secondary);
    }

    /* Flow Diagram Banner */
    .flow-card {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      padding: 18px 22px 14px;
      box-shadow: var(--shadow-sm);
      margin-bottom: 20px;
    }

    .flow-header {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 12px;
    }

    .step-tabs {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }

    .step-tab {
      border: 1px solid var(--border);
      background: var(--bg-subtle);
      color: var(--text-secondary);
      font-size: 13px;
      font-weight: 500;
      padding: 6px 13px;
      border-radius: 999px;
      cursor: pointer;
      transition: all 0.16s ease;
    }

    .step-tab:hover {
      background: var(--bg-hover);
      color: var(--text-primary);
    }

    .step-tab.active {
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
      font-weight: 600;
    }

    .kbd-hint {
      font-size: 12px;
      color: var(--text-muted);
    }

    kbd {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11px;
      padding: 1px 5px;
      border: 1px solid var(--border-strong);
      border-radius: 4px;
      background: var(--bg-subtle);
      color: var(--text-secondary);
    }

    /* Main Split */
    .workspace {
      display: grid;
      grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr);
      gap: 18px;
      align-items: start;
      margin-bottom: 28px;
    }

    .panel {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      box-shadow: var(--shadow-md);
      overflow: hidden;
    }

    .panel-header {
      padding: 16px 20px;
      border-bottom: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      background: #fcfbf9;
    }

    body[data-theme="cool"] .panel-header {
      background: #f9fbfe;
    }

    .panel-title {
      font-size: 16px;
      font-weight: 650;
      color: var(--text-primary);
      margin: 0;
    }

    .pill {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      font-size: 12px;
      font-weight: 600;
      padding: 3px 10px;
      border-radius: 999px;
      white-space: nowrap;
    }

    .pill-accent { background: var(--accent-soft); color: var(--accent); border: 1px solid var(--accent-border); }
    .pill-doc { background: var(--doc-soft); color: var(--doc); border: 1px solid var(--doc-border); }
    .pill-search { background: var(--search-soft); color: var(--search); border: 1px solid var(--search-border); }
    .pill-base { background: var(--base-soft); color: var(--base); border: 1px solid var(--border); }
    .pill-tools { background: var(--tools-soft); color: var(--tools); border: 1px solid var(--tools-border); }

    .panel-body {
      padding: 20px;
    }

    .step-summary {
      margin: 0 0 16px;
      font-size: 14.5px;
      color: var(--text-secondary);
    }

    /* Reasoning Box */
    .reasoning-box {
      background: #f7f8fc;
      border: 1px solid #dbe2f8;
      border-radius: var(--radius-md);
      padding: 14px 16px;
      margin-bottom: 18px;
    }

    .reasoning-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 8px;
    }

    .reasoning-title {
      font-size: 12.5px;
      font-weight: 650;
      color: var(--accent);
      text-transform: uppercase;
      letter-spacing: 0.03em;
    }

    .reasoning-text {
      margin: 0;
      font-size: 13.5px;
      color: #334155;
      white-space: pre-wrap;
      max-height: 120px;
      overflow: hidden;
      position: relative;
      transition: max-height 0.25s ease;
    }

    .reasoning-text.expanded {
      max-height: 1600px;
    }

    /* Tool Accordion */
    .section-label {
      font-size: 13px;
      font-weight: 650;
      color: var(--text-primary);
      margin: 0 0 10px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }

    .tool-item {
      border: 1px solid var(--border);
      border-radius: var(--radius-md);
      margin-bottom: 10px;
      overflow: hidden;
      background: var(--bg-surface);
      transition: border-color 0.16s ease;
    }

    .tool-item:hover {
      border-color: var(--border-strong);
    }

    .tool-trigger {
      width: 100%;
      border: 0;
      background: transparent;
      padding: 12px 14px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      cursor: pointer;
      text-align: left;
      color: var(--text-primary);
    }

    .tool-trigger:hover {
      background: var(--bg-subtle);
    }

    .tool-trigger-left {
      display: flex;
      align-items: center;
      gap: 9px;
      min-width: 0;
    }

    .dot {
      width: 9px;
      height: 9px;
      border-radius: 50%;
      flex-shrink: 0;
    }

    .dot-base { background: var(--base); }
    .dot-tools { background: var(--tools); }
    .dot-assistant { background: var(--accent); }
    .dot-doc { background: var(--doc); }
    .dot-search { background: var(--search); }

    .tool-arg {
      font-size: 13.5px;
      font-weight: 550;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .tool-meta {
      font-size: 12px;
      color: var(--text-muted);
      flex-shrink: 0;
      display: flex;
      align-items: center;
      gap: 8px;
    }

    .tool-content {
      display: none;
      padding: 0 14px 14px;
      border-top: 1px solid var(--border);
      background: #fcfcfb;
    }

    .tool-item.open .tool-content {
      display: block;
    }

    .tool-raw-args {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px;
      color: var(--text-secondary);
      background: var(--bg-subtle);
      padding: 8px 10px;
      border-radius: 7px;
      margin: 12px 0;
      overflow-x: auto;
    }

    .doc-preview {
      font-size: 13.5px;
      white-space: pre-wrap;
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px 14px;
      color: var(--text-primary);
    }

    .search-result-card {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 11px 13px;
      margin-bottom: 8px;
    }

    .search-result-card:last-child { margin-bottom: 0; }

    .search-result-title {
      font-size: 13.5px;
      font-weight: 600;
      color: var(--accent);
      text-decoration: none;
      display: block;
      margin-bottom: 3px;
    }

    .search-result-title:hover { text-decoration: underline; }

    .search-result-url {
      font-size: 11.5px;
      color: var(--text-muted);
      word-break: break-all;
      margin-bottom: 6px;
    }

    .search-result-snippet {
      font-size: 12.5px;
      color: var(--text-secondary);
      line-height: 1.55;
      white-space: pre-wrap;
    }

    /* Callout */
    .callout {
      margin-top: 16px;
      padding: 13px 15px;
      border-radius: var(--radius-md);
      background: var(--accent-soft);
      border: 1px solid var(--accent-border);
      font-size: 13.5px;
      color: #1e293b;
    }

    .callout strong {
      display: block;
      color: var(--accent);
      margin-bottom: 3px;
      font-size: 13px;
    }

    /* Context RAM Panel */
    .ram-bar-head {
      display: flex;
      justify-content: space-between;
      font-size: 12.5px;
      color: var(--text-secondary);
      margin-bottom: 7px;
      font-weight: 500;
    }

    .ram-bar {
      height: 14px;
      border-radius: 999px;
      background: var(--bg-subtle);
      border: 1px solid var(--border);
      overflow: hidden;
      display: flex;
      margin-bottom: 14px;
    }

    .ram-seg {
      height: 100%;
      transition: width 0.35s cubic-bezier(0.22, 1, 0.36, 1);
    }

    .ram-seg.tools { background: #8b5cf6; }
    .ram-seg.base { background: #94a3b8; }
    .ram-seg.assistant { background: #4f6ef7; }
    .ram-seg.doc { background: #10b981; }
    .ram-seg.search { background: #f97316; }

    .tool-def-card {
      background: var(--bg-surface);
      border: 1px solid var(--tools-border);
      border-radius: 9px;
      padding: 11px 13px;
      margin-top: 10px;
    }

    .tool-def-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 4px;
    }

    .tool-def-name {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 13px;
      font-weight: 700;
      color: var(--tools);
    }

    .tool-def-desc {
      font-size: 13px;
      color: var(--text-secondary);
      margin-bottom: 8px;
    }

    .tool-def-schema {
      margin: 0;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11.8px;
      line-height: 1.5;
      color: var(--text-secondary);
      background: var(--bg-subtle);
      border: 1px solid var(--border);
      border-radius: 7px;
      padding: 8px 10px;
      overflow-x: auto;
      white-space: pre-wrap;
      word-break: break-word;
    }

    .tools-stack {
      display: flex;
      flex-direction: column;
      gap: 6px;
      margin-bottom: 14px;
    }

    .msg-row.is-tools {
      background: var(--tools-soft);
      border-color: var(--tools-border);
    }

    .msg-row.is-tools:hover {
      background: #ede9fe;
      border-color: #c4b5fd;
    }

    .pinned-tag {
      font-size: 10.5px;
      font-weight: 700;
      color: var(--tools);
      background: #ffffff;
      border: 1px solid var(--tools-border);
      padding: 1px 5px;
      border-radius: 4px;
      margin-right: 4px;
    }

    .legend-list {
      display: grid;
      grid-template-columns: 1fr;
      gap: 6px;
      margin-bottom: 16px;
      padding-bottom: 14px;
      border-bottom: 1px solid var(--border);
    }

    .legend-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 12.5px;
      color: var(--text-secondary);
    }

    .legend-left {
      display: flex;
      align-items: center;
      gap: 8px;
    }

    .msg-stack {
      display: flex;
      flex-direction: column;
      gap: 7px;
    }

    .msg-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 8px 10px;
      border-radius: 9px;
      border: 1px solid var(--border);
      background: var(--bg-surface);
      cursor: pointer;
      transition: all 0.16s ease;
    }

    .msg-row:hover {
      border-color: var(--border-strong);
      background: var(--bg-subtle);
    }

    .msg-row.is-new {
      background: #fffbeb;
      border-color: #fcd34d;
      animation: popIn 0.28s ease;
    }

    @keyframes popIn {
      from { opacity: 0; transform: translateY(5px); }
      to { opacity: 1; transform: translateY(0); }
    }

    .msg-row-left {
      display: flex;
      align-items: center;
      gap: 8px;
      min-width: 0;
    }

    .msg-idx {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11px;
      color: var(--text-muted);
      flex-shrink: 0;
    }

    .msg-label {
      font-size: 12.5px;
      color: var(--text-primary);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .msg-chars {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11.5px;
      color: var(--text-secondary);
      flex-shrink: 0;
    }

    .new-tag {
      font-size: 10.5px;
      font-weight: 700;
      color: #b45309;
      background: #fef3c7;
      border: 1px solid #fde68a;
      padding: 1px 5px;
      border-radius: 4px;
      margin-right: 4px;
    }

    /* Final Answer Markdown */
    .answer-box {
      border: 1px solid var(--border);
      border-radius: var(--radius-md);
      padding: 16px 18px;
      background: #ffffff;
      font-size: 13.8px;
      max-height: 520px;
      overflow-y: auto;
    }

    .answer-box h2 {
      font-size: 16px;
      margin: 18px 0 8px;
      padding-bottom: 5px;
      border-bottom: 1px solid var(--border);
    }

    .answer-box h2:first-child { margin-top: 0; }
    .answer-box h3 { font-size: 14.5px; margin: 14px 0 6px; color: var(--accent); }
    .answer-box p { margin: 6px 0; color: var(--text-secondary); }
    .answer-box ul { margin: 6px 0; padding-left: 20px; color: var(--text-secondary); }
    .answer-box li { margin-bottom: 4px; }
    .answer-box a { color: var(--accent); word-break: break-all; }
    .answer-box table {
      width: 100%;
      border-collapse: collapse;
      margin: 10px 0;
      font-size: 12.8px;
    }
    .answer-box th, .answer-box td {
      border: 1px solid var(--border);
      padding: 7px 9px;
      text-align: left;
      vertical-align: top;
    }
    .answer-box th { background: var(--bg-subtle); font-weight: 600; }

    /* Charts Section */
    .section-heading {
      margin: 0 0 6px;
      font-size: 19px;
      font-weight: 700;
      letter-spacing: -0.01em;
    }

    .section-sub {
      margin: 0 0 16px;
      font-size: 13.5px;
      color: var(--text-secondary);
    }

    .charts-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 18px;
      margin-bottom: 28px;
    }

    .chart-card {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      padding: 18px 20px;
      box-shadow: var(--shadow-sm);
    }

    .chart-title {
      margin: 0 0 4px;
      font-size: 15px;
      font-weight: 650;
    }

    .chart-caption {
      margin: 0 0 14px;
      font-size: 12px;
      color: var(--text-muted);
    }

    .hbar-row {
      display: grid;
      grid-template-columns: 170px minmax(0, 1fr) 68px;
      align-items: center;
      gap: 10px;
      margin-bottom: 10px;
      font-size: 12.5px;
    }

    .hbar-label {
      color: var(--text-secondary);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .hbar-track {
      position: relative;
      height: 18px;
      background: var(--bg-subtle);
      border-radius: 6px;
      overflow: visible;
    }

    .hbar-fill {
      height: 100%;
      border-radius: 6px;
      transition: width 0.35s ease;
    }

    .hbar-threshold {
      position: absolute;
      top: -4px;
      bottom: -4px;
      width: 0;
      border-left: 1.5px dashed var(--danger);
    }

    .hbar-val {
      text-align: right;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      color: var(--text-primary);
      font-size: 12px;
    }

    /* Sources Table */
    .table-wrap {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      overflow: hidden;
      box-shadow: var(--shadow-sm);
    }

    table.data-table {
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
    }

    table.data-table th, table.data-table td {
      padding: 10px 14px;
      text-align: left;
      border-bottom: 1px solid var(--border);
      vertical-align: top;
    }

    table.data-table th {
      background: var(--bg-subtle);
      font-weight: 600;
      color: var(--text-secondary);
      font-size: 12.5px;
    }

    table.data-table tr:last-child td { border-bottom: 0; }
    table.data-table tr:hover td { background: #faf9f6; }
    table.data-table a { color: var(--accent); text-decoration: none; word-break: break-all; }
    table.data-table a:hover { text-decoration: underline; }

    /* Modal for raw JSON inspection */
    .modal-backdrop {
      position: fixed;
      inset: 0;
      background: rgba(24, 24, 27, 0.38);
      display: none;
      align-items: center;
      justify-content: center;
      padding: 24px;
      z-index: 100;
    }

    .modal-backdrop.open { display: flex; }

    .modal {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      width: min(860px, 100%);
      max-height: 82vh;
      display: flex;
      flex-direction: column;
      box-shadow: 0 24px 60px rgba(24, 24, 27, 0.18);
      overflow: hidden;
    }

    .modal-head {
      padding: 14px 18px;
      border-bottom: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      background: var(--bg-subtle);
    }

    .modal-pre {
      margin: 0;
      padding: 16px 18px;
      overflow: auto;
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 12.5px;
      line-height: 1.55;
      white-space: pre-wrap;
      word-break: break-word;
      color: var(--text-primary);
    }

    @media (max-width: 960px) {
      .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .workspace { grid-template-columns: 1fr; }
      .charts-grid { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="container">
    <header class="hero">
      <div>
        <div class="hero-badge">How-Agentic · Chapter 01 · Agent Loop Visualizer</div>
        <h1>旅行助手 Agent Loop 真实轨迹回放</h1>
        <p class="hero-sub">
          运行批次 <code id="meta-run-id"></code> · <span id="meta-tool-def-count"></span> 个工具定义 + <span id="meta-msg-count"></span> 条消息 · 累计 <span id="meta-total-chars"></span> 字符 · 点击任意上下文项可查看原始 JSON
        </p>
      </div>
      <div class="toolbar">
        <button class="btn" id="btn-theme" title="切换暖白/柔蓝背景">切换柔蓝护眼</button>
        <button class="btn" id="btn-prev">← 上一步</button>
        <button class="btn btn-primary" id="btn-play">▶ 自动演示</button>
        <button class="btn" id="btn-next">下一步 →</button>
      </div>
    </header>

    <section class="kpi-grid" id="kpi-grid"></section>

    <section class="flow-card">
      <div class="flow-header">
        <div class="step-tabs" id="step-tabs"></div>
        <div class="kbd-hint">快捷键：<kbd>←</kbd> <kbd>→</kbd> 切换轮次 · <kbd>Space</kbd> 自动播放</div>
      </div>
      <svg id="loop-svg" viewBox="0 0 920 112" width="100%" height="112" style="display:block;"></svg>
    </section>

    <section class="workspace">
      <div class="panel">
        <div class="panel-header">
          <h2 class="panel-title" id="step-title"></h2>
          <span class="pill pill-accent" id="step-phase-pill"></span>
        </div>
        <div class="panel-body" id="step-detail-body"></div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <h2 class="panel-title">当前上下文内存（tools + messages RAM）</h2>
          <span class="pill pill-base" id="ram-count-pill"></span>
        </div>
        <div class="panel-body" id="ram-panel-body"></div>
      </div>
    </section>

    <section>
      <h2 class="section-heading">上下文膨胀与工具体量分析</h2>
      <p class="section-sub">从字符规模直观理解为什么第 1.2.3 节和第 3 章要把超长工具返回归档换出，而不能无限 Append-only 追加。</p>
      <div class="charts-grid">
        <div class="chart-card">
          <h3 class="chart-title">各次模型调用前的输入上下文构成（字符数）</h3>
          <p class="chart-caption">数据来源：payload.tools + messages.json 序列化长度 · 按上下文类型堆叠</p>
          <svg id="stacked-chart" viewBox="0 0 520 250" width="100%" height="250" style="display:block;"></svg>
        </div>
        <div class="chart-card">
          <h3 class="chart-title">每次工具返回的字符体量对比</h3>
          <p class="chart-caption">红色虚线为 500 字符示意阈值（常见归档压缩触发线）</p>
          <div id="hbar-chart"></div>
        </div>
      </div>
    </section>

    <section id="sources-section" style="display:none;">
      <h2 class="section-heading">本次实际搜索返回的来源清单（共 <span id="sources-count"></span> 条）</h2>
      <p class="section-sub">所有链接均直接提取自 search_web 工具返回，方便逐条核对 answer.md 的引用溯源。</p>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th style="width: 28%;">检索关键词（query）</th>
              <th style="width: 34%;">网页标题</th>
              <th>来源链接</th>
            </tr>
          </thead>
          <tbody id="sources-tbody"></tbody>
        </table>
      </div>
    </section>
  </div>

  <div class="modal-backdrop" id="json-modal">
    <div class="modal">
      <div class="modal-head">
        <strong id="modal-title">原始消息 JSON</strong>
        <button class="btn btn-ghost" id="btn-close-modal">关闭</button>
      </div>
      <pre class="modal-pre" id="modal-pre"></pre>
    </div>
  </div>

  <script>
    const TRACE = __TRACE_JSON__;

    let activeStep = TRACE.steps.length > 2 ? 2 : 0;
    let playTimer = null;

    const CAT_ORDER = ["tools", "base", "assistant", "doc", "search"];

    const CAT_META = {
      tools: { name: "Tools 工具定义（payload.tools）", short: "Tools定义", color: "#8b5cf6", dot: "dot-tools" },
      base: { name: "System + User 指令", short: "System/User", color: "#94a3b8", dot: "dot-base" },
      assistant: { name: "Assistant 思考与请求", short: "Assistant", color: "#4f6ef7", dot: "dot-assistant" },
      doc: { name: "read_document 本地文档", short: "本地文档", color: "#10b981", dot: "dot-doc" },
      search: { name: "search_web 网页摘要", short: "网页摘要", color: "#f97316", dot: "dot-search" },
    };

    function esc(str) {
      return String(str ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function fmt(n) {
      return Number(n || 0).toLocaleString("zh-CN");
    }

    function renderMiniMarkdown(md) {
      const lines = (md || "").split(/\r?\n/);
      let html = "";
      let inList = false;
      let inTable = false;
      let tableHeaderDone = false;

      function inlineFmt(text) {
        let s = esc(text);
        s = s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
        s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
        s = s.replace(/(https?:\/\/[^\s<）)]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');
        return s;
      }

      for (let i = 0; i < lines.length; i++) {
        const line = lines[i];
        const trimmed = line.trim();

        if (!trimmed) {
          if (inList) { html += "</ul>"; inList = false; }
          if (inTable) { html += "</tbody></table>"; inTable = false; tableHeaderDone = false; }
          continue;
        }

        if (trimmed === "---") {
          if (inList) { html += "</ul>"; inList = false; }
          if (inTable) { html += "</tbody></table>"; inTable = false; tableHeaderDone = false; }
          continue;
        }

        if (trimmed.startsWith("|") && trimmed.endsWith("|")) {
          if (inList) { html += "</ul>"; inList = false; }
          const cells = trimmed.slice(1, -1).split("|").map(c => c.trim());
          if (cells.every(c => /^:?-{2,}:?$/.test(c))) {
            continue;
          }
          if (!inTable) {
            html += "<table><thead><tr>" + cells.map(c => `<th>${inlineFmt(c)}</th>`).join("") + "</tr></thead><tbody>";
            inTable = true;
            tableHeaderDone = true;
          } else {
            html += "<tr>" + cells.map(c => `<td>${inlineFmt(c)}</td>`).join("") + "</tr>";
          }
          continue;
        } else if (inTable) {
          html += "</tbody></table>";
          inTable = false;
          tableHeaderDone = false;
        }

        if (trimmed.startsWith("## ")) {
          if (inList) { html += "</ul>"; inList = false; }
          html += `<h2>${inlineFmt(trimmed.slice(3))}</h2>`;
        } else if (trimmed.startsWith("### ")) {
          if (inList) { html += "</ul>"; inList = false; }
          html += `<h3>${inlineFmt(trimmed.slice(4))}</h3>`;
        } else if (trimmed.startsWith("- ") || /^\d+\.\s/.test(trimmed)) {
          if (!inList) { html += "<ul>"; inList = true; }
          const body = trimmed.startsWith("- ") ? trimmed.slice(2) : trimmed.replace(/^\d+\.\s+/, "");
          html += `<li>${inlineFmt(body)}</li>`;
        } else {
          if (inList) { html += "</ul>"; inList = false; }
          html += `<p>${inlineFmt(trimmed)}</p>`;
        }
      }
      if (inList) html += "</ul>";
      if (inTable) html += "</tbody></table>";
      return html;
    }

    function renderMetaAndKPI() {
      document.getElementById("meta-run-id").textContent = TRACE.run_id;
      document.getElementById("meta-tool-def-count").textContent = TRACE.tools.length;
      document.getElementById("meta-msg-count").textContent = TRACE.messages.length;
      document.getElementById("meta-total-chars").textContent = fmt(TRACE.total_chars);

      const calls = TRACE.call_breakdowns.length;
      const toolCalls = TRACE.tool_returns.length;
      const docCount = TRACE.tool_returns.filter(t => t.tool_name === "read_document").length;
      const searchCount = TRACE.tool_returns.filter(t => t.tool_name === "search_web").length;

      const firstIn = TRACE.call_breakdowns[0]?.total || 1;
      const lastIn = TRACE.call_breakdowns[TRACE.call_breakdowns.length - 1]?.total || firstIn;
      const ratio = (lastIn / firstIn).toFixed(1);
      const lastSearchShare = TRACE.call_breakdowns.length
        ? ((TRACE.call_breakdowns[TRACE.call_breakdowns.length - 1].search / lastIn) * 100).toFixed(1)
        : "0.0";

      const kpis = [
        { label: "模型调用次数", value: `${calls} 次`, cls: "accent", note: "硬上限 6 次 · 自动判断何时终止" },
        { label: "工具执行总计", value: `${toolCalls} 次`, cls: "doc", note: `白名单 ${TRACE.tools.length} 个工具 · ${docCount} 读文档 + ${searchCount} 搜索` },
        { label: "输入上下文膨胀", value: `${ratio}x`, cls: "search", note: `${fmt(firstIn)} → ${fmt(lastIn)} 字符（含 tools）` },
        { label: "末轮搜索摘要占比", value: `${lastSearchShare}%`, cls: "search", note: `共带回 ${TRACE.sources.length} 条真实来源 URL` },
      ];

      document.getElementById("kpi-grid").innerHTML = kpis.map(k => `
        <div class="kpi-card">
          <div class="kpi-label"><span>${k.label}</span></div>
          <div class="kpi-value ${k.cls}">${k.value}</div>
          <div class="kpi-note">${k.note}</div>
        </div>
      `).join("");
    }

    function renderLoopSvg(activePhase) {
      const nodes = [
        { id: "perceive", title: "1. 组织上下文", sub: "System + Tools + 消息", x: 24 },
        { id: "think", title: "2. 调用模型大脑", sub: "LLM 推理与工具决策", x: 252 },
        { id: "act", title: "3. 校验并执行工具", sub: "run_tool 落盘与回流", x: 480 },
        { id: "finish", title: "4. 终止并交付", sub: "无 tool_calls 输出方案", x: 708 },
      ];

      let svg = `
        <defs>
          <marker id="arrow-muted" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
            <path d="M 0 1 L 8 5 L 0 9 z" fill="#94a3b8" />
          </marker>
          <marker id="arrow-accent" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
            <path d="M 0 1 L 8 5 L 0 9 z" fill="#3b5bdb" />
          </marker>
        </defs>
      `;

      // Forward arrows
      [212, 440, 668].forEach(ax => {
        svg += `<line x1="${ax}" y1="44" x2="${ax + 34}" y2="44" stroke="#94a3b8" stroke-width="1.8" marker-end="url(#arrow-muted)" />`;
      });

      // Return feedback loop arc
      const loopActive = activePhase === "act" || activePhase === "think";
      svg += `
        <path d="M 574 74 L 574 96 L 118 96 L 118 80"
          fill="none"
          stroke="${loopActive ? "#3b5bdb" : "#cbd5e1"}"
          stroke-width="${loopActive ? "2" : "1.5"}"
          stroke-dasharray="5 4"
          marker-end="url(#${loopActive ? "arrow-accent" : "arrow-muted"})" />
        <text x="346" y="109" text-anchor="middle" font-size="11.5" fill="${loopActive ? "#3b5bdb" : "#71717a"}">
          工具结果写回 messages，驱动下一轮模型调用（Agent Loop）
        </text>
      `;

      nodes.forEach(n => {
        const active = n.id === activePhase;
        svg += `
          <g>
            ${active ? `<rect x="${n.x - 3}" y="11" width="194" height="66" rx="13" fill="#eef2ff" stroke="#c7d2fe" stroke-width="1.5" />` : ""}
            <rect x="${n.x}" y="14" width="188" height="60" rx="10"
              fill="${active ? "#ffffff" : "#f8f7f4"}"
              stroke="${active ? "#3b5bdb" : "#d3cec2"}"
              stroke-width="${active ? "2" : "1.2"}" />
            <text x="${n.x + 94}" y="39" text-anchor="middle" font-size="13.5" font-weight="${active ? "700" : "600"}"
              fill="${active ? "#3b5bdb" : "#18181b"}">${n.title}</text>
            <text x="${n.x + 94}" y="58" text-anchor="middle" font-size="11.5" fill="#71717a">${n.sub}</text>
          </g>
        `;
      });

      document.getElementById("loop-svg").innerHTML = svg;
    }

    function renderStepDetail(step) {
      document.getElementById("step-title").textContent = step.title;
      document.getElementById("step-phase-pill").textContent = step.phase_label;

      let html = "";

      if (step.id === 0) {
        html += `<p class="step-summary">程序启动后装入 <strong>TOOLS 工具定义（${TRACE.tools.length} 个 · ${fmt(TRACE.tools_chars)} 字符）</strong>、<strong>SYSTEM 规则</strong> 与 <strong>USER 任务目标</strong>（合计 ${fmt(step.input_chars)} 字符），本地文件 <code>A.md</code>、<code>B.md</code> 正文仍留在外存目录 <code>documents/</code> 中等待按需读取。</p>`;

        if (TRACE.tools.length > 0) {
          const toolsCards = TRACE.tools.map(t => `
            <div class="tool-def-card">
              <div class="tool-def-head">
                <span class="tool-def-name">${esc(t.name)}(${(t.required || []).map(esc).join(", ")})</span>
                <span class="pill pill-tools">${fmt(t.chars)} 字</span>
              </div>
              <div class="tool-def-desc">${esc(t.description)}</div>
              <pre class="tool-def-schema">${esc(JSON.stringify(t.parameters, null, 2))}</pre>
            </div>
          `).join("");

          html += `
            <div class="tool-item open">
              <button class="tool-trigger" onclick="this.parentElement.classList.toggle('open')">
                <span class="tool-trigger-left">
                  <span class="dot dot-tools"></span>
                  <span class="tool-arg">TOOLS 工具定义（payload.tools · tool_choice="${esc(TRACE.tool_choice)}"）</span>
                </span>
                <span class="tool-meta">
                  <span class="pill pill-tools">${TRACE.tools.length} 个 · +${fmt(TRACE.tools_chars)} 字</span>
                </span>
              </button>
              <div class="tool-content">
                <div class="tool-raw-args">数据来源：${esc(TRACE.tools_source)} &nbsp;|&nbsp; 与 messages 同级，每轮调用均随请求体发送</div>
                ${toolsCards}
              </div>
            </div>
          `;
        }

        TRACE.messages.filter(m => m.added_at_step === 0).forEach(m => {
          html += `
            <div class="tool-item open">
              <button class="tool-trigger" onclick="this.parentElement.classList.toggle('open')">
                <span class="tool-trigger-left">
                  <span class="dot dot-base"></span>
                  <span class="tool-arg">${esc(m.label)}</span>
                </span>
                <span class="tool-meta">+${fmt(m.chars)} 字符</span>
              </button>
              <div class="tool-content">
                <div class="doc-preview" style="margin-top:12px;">${esc(m.content)}</div>
              </div>
            </div>
          `;
        });
        html += `<div class="callout"><strong>第 1 章核心原理</strong>在 Chat Completions 协议中，<code>tools</code> 是与 <code>messages</code> 同级的顶层字段，虽不在 <code>messages.json</code> 中，但每一轮都会随请求送入模型上下文（RAM）并占用前缀预算；而外存文件正文则留待模型按需调用工具读取，这就是最轻量级的渐进式披露。</div>`;
      } else {
        const aMsg = TRACE.messages[step.assistant_index];
        const toolMsgs = step.tool_indices.map(i => TRACE.messages[i]);

        if (toolMsgs.length > 0) {
          html += `<p class="step-summary">本轮向模型送入 <strong>${TRACE.tools.length} 个工具定义 + ${step.input_msg_count} 条历史消息（共 ${fmt(step.input_chars)} 字符）</strong>。模型推理后提出 <strong>${toolMsgs.length} 条工具请求</strong>，由运行程序在本地校验并执行，将结果写回上下文（本步净增 <strong>+${fmt(step.added_chars)} 字符</strong>）。</p>`;
        } else {
          html += `<p class="step-summary">本轮向模型送入 <strong>${TRACE.tools.length} 个工具定义 + ${step.input_msg_count} 条消息（共 ${fmt(step.input_chars)} 字符）</strong>。模型判断已有资料足够回答，<strong>不再提出 tool_calls</strong>，直接生成最终两日游方案并结束循环。</p>`;
        }

        if (aMsg.reasoning_content) {
          const isLong = aMsg.reasoning_content.length > 180;
          html += `
            <div class="reasoning-box">
              <div class="reasoning-head">
                <span class="reasoning-title">模型内部思考 · reasoning_content（${fmt(aMsg.reasoning_content.length)} 字）</span>
                ${isLong ? `<button class="btn btn-ghost" style="padding:2px 8px;font-size:12px;" onclick="toggleReasoning(this)">展开完整思考</button>` : ""}
              </div>
              <p class="reasoning-text ${isLong ? "" : "expanded"}">${esc(aMsg.reasoning_content)}</p>
            </div>
          `;
        }

        if (toolMsgs.length > 0) {
          html += `<div class="section-label"><span>本轮工具执行与写回明细（点击展开）</span><span style="font-weight:400;color:var(--text-muted);">${toolMsgs.length} 次调用</span></div>`;
          toolMsgs.forEach((tm, idx) => {
            const isDoc = tm.tool_name === "read_document";
            const argTitle = isDoc
              ? `read_document · ${tm.parsed_args?.name || ""}`
              : `search_web · ${tm.parsed_args?.query || ""}`;
            const parsed = tm.parsed_content || {};

            let inner = `<div class="tool-raw-args">call_id: ${esc(tm.tool_call_id)} &nbsp;|&nbsp; arguments: ${esc(tm.raw_args)}</div>`;
            if (isDoc) {
              inner += `<div class="doc-preview">${esc(parsed.text || tm.content)}</div>`;
            } else if (Array.isArray(parsed.results)) {
              inner += parsed.results.map(r => `
                <div class="search-result-card">
                  <a class="search-result-title" href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a>
                  <div class="search-result-url">${esc(r.url)}</div>
                  <div class="search-result-snippet">${esc((r.content || "").slice(0, 320))}${(r.content || "").length > 320 ? "…" : ""}</div>
                </div>
              `).join("");
            } else {
              inner += `<div class="doc-preview">${esc(tm.content)}</div>`;
            }

            html += `
              <div class="tool-item ${idx === 0 ? "open" : ""}">
                <button class="tool-trigger" onclick="this.parentElement.classList.toggle('open')">
                  <span class="tool-trigger-left">
                    <span class="dot ${isDoc ? "dot-doc" : "dot-search"}"></span>
                    <span class="tool-arg">${esc(argTitle)}</span>
                  </span>
                  <span class="tool-meta">
                    <span class="pill ${isDoc ? "pill-doc" : "pill-search"}">+${fmt(tm.chars)} 字</span>
                  </span>
                </button>
                <div class="tool-content">${inner}</div>
              </div>
            `;
          });
        }

        if (!toolMsgs.length && aMsg.content) {
          html += `<div class="section-label"><span>最终交付方案（answer.md · ${fmt(aMsg.content.length)} 字）</span></div>`;
          html += `<div class="answer-box">${renderMiniMarkdown(aMsg.content)}</div>`;
        }

        const takeaway = toolMsgs.length > 0
          ? (toolMsgs[0].tool_name === "read_document"
              ? "对应第 1.1.3 & 1.2.2 节：模型只提出意图，由程序校验路径白名单后执行并写回 messages，下一轮大脑才真正看到 A.md 和 B.md 的内容。"
              : "对应第 1.2.3 节：模型自主决定如何分配 4 次搜索上限；同时 4 条网页摘要瞬间贡献了上万字符，是上下文膨胀的最大来源。")
          : "对应第 1.3.4 节：结束本轮仅代表运行停止，仍需核查口径冲突、未查到的线路以及模型估算的步行距离（第 2 章将接入地图 MCP 与 Skill 做硬校验）。";

        html += `<div class="callout"><strong>这一步对应的第 1 章原理</strong>${takeaway}</div>`;
      }

      document.getElementById("step-detail-body").innerHTML = html;
    }

    function renderRamPanel(step) {
      const visible = TRACE.messages.filter(m => m.added_at_step <= step.id);
      const visMsgTotal = visible.reduce((s, m) => s + m.chars, 0);
      const visTotal = TRACE.tools_chars + visMsgTotal;
      const grandTotal = TRACE.total_chars || 1;

      document.getElementById("ram-count-pill").textContent = `${TRACE.tools.length} 工具 + ${visible.length} 消息 · ${fmt(visTotal)} 字`;

      const totals = { tools: TRACE.tools_chars, base: 0, assistant: 0, doc: 0, search: 0 };
      visible.forEach(m => { totals[m.category] = (totals[m.category] || 0) + m.chars; });

      const pctOfAll = ((visTotal / grandTotal) * 100).toFixed(1);
      let segs = "";
      CAT_ORDER.forEach(cat => {
        const w = (totals[cat] / grandTotal) * 100;
        if (w > 0) segs += `<div class="ram-seg ${cat}" style="width:${w.toFixed(2)}%" title="${CAT_META[cat].name}: ${fmt(totals[cat])} 字符"></div>`;
      });

      const legendRows = CAT_ORDER
        .filter(cat => totals[cat] > 0)
        .map(cat => `
          <div class="legend-row">
            <span class="legend-left"><span class="dot ${CAT_META[cat].dot}"></span>${CAT_META[cat].name}</span>
            <span>${fmt(totals[cat])} 字（${((totals[cat] / visTotal) * 100).toFixed(1)}%）</span>
          </div>
        `).join("");

      const toolsRowsHtml = TRACE.tools.length > 0 ? `
        <div class="section-label">
          <span>payload.tools 工具定义（点击看 Schema）</span>
          <button class="btn btn-ghost" style="padding:1px 7px;font-size:11.5px;" onclick="openToolsModal(-1)">查看全部</button>
        </div>
        <div class="tools-stack">
          ${TRACE.tools.map(t => `
            <div class="msg-row is-tools" onclick="openToolsModal(${t.index})">
              <div class="msg-row-left">
                <span class="dot dot-tools"></span>
                <span class="msg-idx">fn</span>
                <span class="msg-label">${esc(t.name)}(${(t.required || []).map(esc).join(", ")})</span>
              </div>
              <div class="msg-chars">
                <span class="pinned-tag">每轮常驻</span>${fmt(t.chars)}
              </div>
            </div>
          `).join("")}
        </div>
      ` : "";

      const rowsHtml = visible.map(m => {
        const isNew = m.added_at_step === step.id;
        return `
          <div class="msg-row ${isNew ? "is-new" : ""}" onclick="openMessageModal(${m.index})">
            <div class="msg-row-left">
              <span class="dot ${CAT_META[m.category].dot}"></span>
              <span class="msg-idx">[${m.index}]</span>
              <span class="msg-label">${esc(m.label)}</span>
            </div>
            <div class="msg-chars">
              ${isNew ? '<span class="new-tag">NEW</span>' : ""}${isNew ? "+" : ""}${fmt(m.chars)}
            </div>
          </div>
        `;
      }).join("");

      document.getElementById("ram-panel-body").innerHTML = `
        <div class="ram-bar-head">
          <span>相对完整轨迹占用 ${pctOfAll}%</span>
          <span>${fmt(visTotal)} / ${fmt(grandTotal)} 字符</span>
        </div>
        <div class="ram-bar">${segs}</div>
        <div class="legend-list">${legendRows}</div>
        ${toolsRowsHtml}
        <div class="section-label"><span>messages 队列（点击看原始 JSON）</span><span style="font-weight:400;color:var(--text-muted);">浅黄 = 本步新增</span></div>
        <div class="msg-stack">${rowsHtml}</div>
      `;
    }

    function renderCharts() {
      // 1. Stacked Bar Chart SVG
      const data = TRACE.call_breakdowns;
      const maxVal = Math.max(...data.map(d => d.total), 1000);
      const niceMax = Math.ceil(maxVal / 4000) * 4000;
      const padL = 56, padR = 20, padT = 20, padB = 48;
      const plotW = 520 - padL - padR;
      const plotH = 250 - padT - padB;

      let svg = "";
      for (let g = 0; g <= 4; g++) {
        const val = (niceMax / 4) * g;
        const y = padT + plotH - (val / niceMax) * plotH;
        svg += `<line x1="${padL}" y1="${y}" x2="${520 - padR}" y2="${y}" stroke="#eceae4" stroke-width="1" />`;
        svg += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="#71717a">${val === 0 ? "0" : (val / 1000).toFixed(0) + "k"}</text>`;
      }

      const barW = Math.min(72, (plotW / Math.max(data.length, 1)) * 0.48);
      data.forEach((d, idx) => {
        const cx = padL + (plotW / data.length) * (idx + 0.5);
        const x = cx - barW / 2;
        let curY = padT + plotH;

        CAT_ORDER.forEach(cat => {
          const h = ((d[cat] || 0) / niceMax) * plotH;
          if (h > 0.5) {
            curY -= h;
            svg += `<rect x="${x}" y="${curY}" width="${barW}" height="${h}" fill="${CAT_META[cat].color}" rx="2"><title>${d.label} · ${CAT_META[cat].name}: ${fmt(d[cat])} 字符</title></rect>`;
          }
        });

        svg += `<text x="${cx}" y="${curY - 6}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#18181b">${fmt(d.total)}</text>`;
        svg += `<text x="${cx}" y="${padT + plotH + 18}" text-anchor="middle" font-size="12" fill="#52525b">${esc(d.label)}</text>`;
      });

      // Legend along bottom (5 items fit cleanly within 520px)
      let lx = 26;
      CAT_ORDER.forEach(cat => {
        svg += `<rect x="${lx}" y="234" width="10" height="10" rx="2" fill="${CAT_META[cat].color}" />`;
        svg += `<text x="${lx + 14}" y="243" font-size="11" fill="#52525b">${CAT_META[cat].short}</text>`;
        lx += 98;
      });
      document.getElementById("stacked-chart").innerHTML = svg;

      // 2. Horizontal Bar Chart for tool returns
      const tools = TRACE.tool_returns;
      const maxTool = Math.max(...tools.map(t => t.chars), 600);
      const thresholdPct = Math.min(100, (500 / maxTool) * 100);
      document.getElementById("hbar-chart").innerHTML = tools.map(t => {
        const pct = (t.chars / maxTool) * 100;
        const fill = t.tool_name === "read_document" ? "#10b981" : "#f97316";
        return `
          <div class="hbar-row">
            <div class="hbar-label" title="${esc(t.label)}">${esc(t.label)}</div>
            <div class="hbar-track">
              <div class="hbar-fill" style="width:${pct.toFixed(1)}%;background:${fill};"></div>
              <div class="hbar-threshold" style="left:${thresholdPct.toFixed(1)}%;" title="500 字符归档参考阈值"></div>
            </div>
            <div class="hbar-val">${fmt(t.chars)} 字</div>
          </div>
        `;
      }).join("");
    }

    function renderSources() {
      if (!TRACE.sources.length) return;
      document.getElementById("sources-section").style.display = "block";
      document.getElementById("sources-count").textContent = TRACE.sources.length;
      document.getElementById("sources-tbody").innerHTML = TRACE.sources.map(s => `
        <tr>
          <td>${esc(s.query)}</td>
          <td>${esc(s.title)}</td>
          <td><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.url)}</a></td>
        </tr>
      `).join("");
    }

    function renderTabs() {
      document.getElementById("step-tabs").innerHTML = TRACE.steps.map(st => `
        <button class="step-tab ${st.id === activeStep ? "active" : ""}" onclick="setStep(${st.id})">
          ${esc(st.short_label)}
        </button>
      `).join("");
    }

    function setStep(idx) {
      activeStep = Math.max(0, Math.min(TRACE.steps.length - 1, idx));
      const step = TRACE.steps[activeStep];
      renderTabs();
      renderLoopSvg(step.phase);
      renderStepDetail(step);
      renderRamPanel(step);
      document.getElementById("btn-prev").disabled = activeStep === 0;
      document.getElementById("btn-next").disabled = activeStep === TRACE.steps.length - 1;
    }

    window.setStep = setStep;

    window.toggleReasoning = function(btn) {
      const p = btn.closest(".reasoning-box").querySelector(".reasoning-text");
      const open = p.classList.toggle("expanded");
      btn.textContent = open ? "收起思考" : "展开完整思考";
    };

    window.openToolsModal = function(toolIndex) {
      if (toolIndex < 0) {
        document.getElementById("modal-title").textContent = `payload.tools · 共 ${TRACE.tools.length} 个工具定义（${fmt(TRACE.tools_chars)} 字符 · ${TRACE.tools_source}）`;
        document.getElementById("modal-pre").textContent = JSON.stringify(
          { tool_choice: TRACE.tool_choice, tools: TRACE.tools.map(t => t.raw) },
          null,
          2,
        );
      } else {
        const t = TRACE.tools[toolIndex];
        document.getElementById("modal-title").textContent = `payload.tools[${toolIndex}] · ${t.name}（${fmt(t.chars)} 字符）`;
        document.getElementById("modal-pre").textContent = JSON.stringify(t.raw, null, 2);
      }
      document.getElementById("json-modal").classList.add("open");
    };

    window.openMessageModal = function(msgIndex) {
      const msg = TRACE.messages[msgIndex];
      document.getElementById("modal-title").textContent = `messages[${msgIndex}] · ${msg.label}（${fmt(msg.chars)} 字符）`;
      const rawObj = {
        role: msg.role,
        ...(msg.tool_call_id ? { tool_call_id: msg.tool_call_id } : {}),
        ...(msg.reasoning_content ? { reasoning_content: msg.reasoning_content } : {}),
        ...(msg.tool_calls && msg.tool_calls.length ? { tool_calls: msg.tool_calls } : {}),
        content: msg.parsed_content || msg.content,
      };
      document.getElementById("modal-pre").textContent = JSON.stringify(rawObj, null, 2);
      document.getElementById("json-modal").classList.add("open");
    };

    function stopAutoPlay() {
      if (playTimer) {
        clearInterval(playTimer);
        playTimer = null;
        document.getElementById("btn-play").textContent = "▶ 自动演示";
      }
    }

    function toggleAutoPlay() {
      if (playTimer) {
        stopAutoPlay();
        return;
      }
      if (activeStep >= TRACE.steps.length - 1) setStep(0);
      document.getElementById("btn-play").textContent = "⏸ 暂停演示";
      playTimer = setInterval(() => {
        if (activeStep >= TRACE.steps.length - 1) {
          stopAutoPlay();
        } else {
          setStep(activeStep + 1);
        }
      }, 2400);
    }

    document.getElementById("btn-prev").onclick = () => { stopAutoPlay(); setStep(activeStep - 1); };
    document.getElementById("btn-next").onclick = () => { stopAutoPlay(); setStep(activeStep + 1); };
    document.getElementById("btn-play").onclick = toggleAutoPlay;
    document.getElementById("btn-theme").onclick = (e) => {
      const isCool = document.body.getAttribute("data-theme") === "cool";
      document.body.setAttribute("data-theme", isCool ? "warm" : "cool");
      e.target.textContent = isCool ? "切换柔蓝护眼" : "切换暖白纸感";
    };
    document.getElementById("btn-close-modal").onclick = () => {
      document.getElementById("json-modal").classList.remove("open");
    };
    document.getElementById("json-modal").onclick = (e) => {
      if (e.target.id === "json-modal") e.target.classList.remove("open");
    };
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") document.getElementById("json-modal").classList.remove("open");
      if (e.key === "ArrowLeft") { stopAutoPlay(); setStep(activeStep - 1); }
      if (e.key === "ArrowRight") { stopAutoPlay(); setStep(activeStep + 1); }
      if (e.key === " " && e.target.tagName !== "BUTTON") { e.preventDefault(); toggleAutoPlay(); }
    });

    renderMetaAndKPI();
    renderCharts();
    renderSources();
    setStep(activeStep);
  </script>
</body>
</html>
"""


def main() -> None:
    run_dir = find_target_run(sys.argv)
    trace = build_trace_data(run_dir)
    # Escape </script> defensively so embedded JSON never breaks HTML parsing.
    trace_json = json.dumps(trace, ensure_ascii=False).replace("</", "<\\/")
    html = (
        HTML_TEMPLATE.replace("__RUN_ID__", trace["run_id"]).replace(
            "__TRACE_JSON__", trace_json
        )
    )
    out_path = run_dir / "trace.html"
    out_path.write_text(html, encoding="utf-8")
    print("已生成交互式轨迹网页：", out_path)
    if "--no-open" not in sys.argv:
        webbrowser.open(out_path.as_uri())


if __name__ == "__main__":
    main()
