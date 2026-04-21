import json
import re
import time
import uuid
from collections import defaultdict

from app.config import settings
from app.services.agent_llm import (
    orion_team_meta_for_role,
    resolve_workflow_llm_model,
    resolve_workflow_llm_temperature,
)
from app.services.rag_pipeline import rag_pipeline


def _workflow_api_error_detail(exc: BaseException) -> str:
    """压缩异常信息，便于 SSE / trace 展示。"""
    msg = (str(exc) or type(exc).__name__).strip()
    if len(msg) > 400:
        msg = msg[:400] + "…"
    return msg

# 校验失败时回退到上游 executor 的最大次数；过大易导致请求超时、流式连接断开而无最终回答
WORKFLOW_CHECKER_MAX_BACKTRACKS = 6

# 宽松模式：上游执行结果至少多少字视为「有实质输出」
CHECKER_LENIENT_MIN_DRAFT_CHARS = 24

# 流式思考区展示的「本节点产出」摘要长度（字符）
WORKFLOW_DRAFT_PREVIEW_CHARS = 900

# Orion 多 Agent 接力：仅存储各步模型输出；具体业务由前端节点任务/边界/注入配置描述
_REL_SUP = "supervisor_relay"
_REL_EXE = "executor_relay"
_REL_CHK = "checker_relay"


def _strip_executor_leading_garbage(text: str) -> str:
    """去掉模型偶发的无意义首行（如单独一行 result）。"""
    t = (text or "").strip()
    low = t[:24].lower().strip()
    if low == "result" or low.startswith("result\n") or low.startswith("result\r"):
        t = re.sub(r"^result\s*", "", t, count=1, flags=re.IGNORECASE).lstrip()
    return t.strip()


_TRAILING_FENCE_LINE = re.compile(r"^`{3,}\s*(?:markdown|md)?\s*$", re.IGNORECASE)


def _strip_executor_trailing_fence(text: str) -> str:
    """去掉末尾孤立的 ``` / ```markdown（模型未闭合代码块时污染表格）。"""
    lines = (text or "").splitlines()
    while lines:
        s = lines[-1].strip()
        if not s:
            lines.pop()
            continue
        if _TRAILING_FENCE_LINE.match(s):
            lines.pop()
            continue
        break
    return "\n".join(lines).strip()


def _normalize_executor_output(text: str) -> str:
    return _strip_executor_trailing_fence(_strip_executor_leading_garbage(text))


def _executor_output_looks_truncated(text: str) -> bool:
    """启发式：是否可能在输出上限处被截断。"""
    t = (text or "").strip()
    if len(t) >= int(settings.workflow_executor_supplement_char_threshold):
        return True
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    if not lines:
        return False
    last = lines[-1]
    if last.startswith("#") and len(last) < 100:
        return True
    if "**" in last and last.count("**") % 2 == 1:
        return True
    return False


def _md_table_row_cells(line: str) -> list[str] | None:
    s = line.strip()
    if not s.startswith("|") or s.count("|") < 3:
        return None
    inner = s.strip()
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|"):
        inner = inner[:-1]
    return [c.strip() for c in inner.split("|")]


_TABLE_HEADER_FIRST_CELL = re.compile(
    r"^(序号|编号|题号|步骤|名称|项目|指标|说明|摘要)[:：\s]*$|"
    r"^(#|no\.?|id)$",
    re.IGNORECASE,
)


def _table_header_hint_in_first_cell(cell: str) -> bool:
    """首列整格为列名时跳过（避免把数据行当表头；不用模糊子串以免误判「项目1」类单元格）。"""
    c = (cell or "").strip()
    if not c:
        return True
    if len(c) > 24:
        return False
    return bool(_TABLE_HEADER_FIRST_CELL.match(c))


def _is_short_index_cell(cell: str) -> bool:
    """首列像行序号（纯数字或 1. 形式），用于检测「只改序号、后面各列复制粘贴」。"""
    c = (cell or "").strip()
    if not c or len(c) > 8:
        return False
    if c.isdigit():
        return True
    return bool(re.match(r"^\d+[\.、．]\s*$", c))


def _executor_markdown_table_duplicate_body_rows(text: str) -> bool:
    """表格数据行整行重复。"""
    norm_rows: list[str] = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if not s.startswith("|") or s.count("|") < 3:
            continue
        core = re.sub(r"[\s|\-:]+", "", s)
        if not core:
            continue
        cells = _md_table_row_cells(s)
        if not cells:
            continue
        if _table_header_hint_in_first_cell(cells[0] or ""):
            continue
        inner = "|".join(cells)
        if len(inner) < 6:
            continue
        norm_rows.append(inner)
    seen: set[str] = set()
    for nr in norm_rows:
        if nr in seen:
            return True
        seen.add(nr)
    return False


def _md_line_is_table_separator(line: str) -> bool:
    s = line.strip()
    if not s.startswith("|") or s.count("|") < 2:
        return False
    core = re.sub(r"[\s|\-:]+", "", s)
    return len(core) == 0


def _norm_table_header_line(line: str) -> str:
    s = line.strip()
    if not s.startswith("|"):
        return ""
    inner = s.strip()
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|"):
        inner = inner[:-1]
    parts = [p.strip() for p in inner.split("|")]
    return "|".join(parts)


def _executor_repeated_markdown_table_headers(text: str) -> bool:
    """同一段输出里出现多块「相同表头+分隔行」结构（模型常重复粘贴表导致学号/列错乱）。"""
    from collections import Counter

    lines = [(ln or "").rstrip() for ln in (text or "").splitlines()]
    headers: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i].strip()
        if not ln.startswith("|") or ln.count("|") < 3 or _md_line_is_table_separator(ln):
            i += 1
            continue
        j = i + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        if j < len(lines) and _md_line_is_table_separator(lines[j].strip()):
            key = _norm_table_header_line(ln)
            if len(key) >= 8:
                headers.append(key)
        i += 1
    return any(n >= 2 for n in Counter(headers).values())


def _executor_markdown_same_tail_diff_index(text: str) -> bool:
    """多行除首列外完全相同、首列为不同序号——常见于错误地复制整块表并递增序号。"""
    tail_to_indices: dict[str, set[str]] = {}
    for ln in (text or "").splitlines():
        cells = _md_table_row_cells(ln.strip())
        if not cells or len(cells) < 3:
            continue
        if _table_header_hint_in_first_cell(cells[0] or ""):
            continue
        idx = cells[0]
        if not _is_short_index_cell(idx):
            continue
        tail = "|".join(cells[1:])
        if len(tail) < 10:
            continue
        tail_to_indices.setdefault(tail, set()).add(idx)
    for ids in tail_to_indices.values():
        if len(ids) >= 2:
            return True
    return False


def _executor_should_request_supplement(text: str) -> bool:
    return (
        _executor_output_looks_truncated(text)
        or _executor_markdown_table_duplicate_body_rows(text)
        or _executor_markdown_same_tail_diff_index(text)
        or _executor_repeated_markdown_table_headers(text)
    )


def _orion_team_mode() -> bool:
    m = (settings.agent_output_mode or "").strip().lower()
    return m in ("orion-team", "grok-team")


def _inject_prompt(node: dict) -> str:
    return (node.get("inject_prompt") or node.get("injectPrompt") or "").strip()


def _boundary_prompt(node: dict) -> str:
    """画布「监管角色边界」，仅 Orion 多 Agent 监管节点使用；由前端配置，不在后端写死。"""
    return (node.get("boundary_prompt") or node.get("boundaryPrompt") or "").strip()


def _orion_output_contract(node: dict) -> str:
    """画布「输出与格式要求」，Orion 团队模式下执行/校验节点可选。"""
    return (
        (node.get("orion_output_contract") or node.get("orionOutputContract") or "").strip()
        or (node.get("grok_output_contract") or node.get("grokOutputContract") or "").strip()
    )


def _allow_checker_backtrack() -> bool:
    if settings.agent_max_run_once:
        return False
    return bool(settings.agent_auto_retry)


def _orion_supervisor_prompt(node: dict, augmented_user_block: str, ref_snippets: str) -> str:
    """监管节点：.env 前缀 + 画布「监管角色边界」+ 注入 + 任务/规则 + 用户上下文 + 检索摘录。"""
    parts: list[str] = []
    env_sys = (settings.agent_harper_system_prompt or "").strip()
    if env_sys:
        parts.append(env_sys)
    bd = _boundary_prompt(node)
    if bd:
        parts.append("【监管角色边界（画布配置）】\n" + bd)
    inj = _inject_prompt(node)
    if inj:
        parts.append("【注入提示词】\n" + inj)
    ub = (augmented_user_block or "").strip()
    if ub:
        parts.append(ub[:4000])
    if (ref_snippets or "").strip():
        parts.append("【检索摘录】\n" + ref_snippets[:1200])
    if not parts:
        parts.append("本节点缺少任务/注入等配置时，请简要说明缺项，勿臆造业务结论。")
    parts.append(
        "【Orion 监管输出规范·系统】全文≤800 字；首段直入交接要点，禁元叙述起笔；"
        "口径与数字须与材料及本节点任务一致、禁编造；同一套结构化说明只写一遍。"
        "若用户需求超出本节点输出范围（以画布边界为准）：一句话说明应由下游或汇总环节回应即可，勿长段拒答。"
    )
    return "\n\n".join(parts)


def _node_config_lines(node: dict) -> str:
    """从工作流节点读取你在前端编辑的配置（与 DB 中字段一致）。"""
    task = (node.get("task") or "").strip()
    trigger = (node.get("trigger") or "always").strip()
    io_rule = (node.get("io_rule") or "").strip()
    parts = []
    if task:
        parts.append(f"执行任务：{task}")
    if trigger and trigger != "always":
        parts.append(f"触发条件：{trigger}")
    if io_rule:
        parts.append(f"输入输出规则：{io_rule}")
    return "\n".join(parts)


def _augment_query_for_node(base_query: str, node: dict) -> str:
    cfg = _node_config_lines(node)
    if not cfg:
        return base_query
    return f"【本节点 Agent 配置】\n{cfg}\n\n【用户问题与上下文】\n{base_query}"


def _incoming_includes_executor_role(
    incoming: dict, node_map: dict[str, dict], nid: str
) -> bool:
    """是否存在来自「执行」角色的入边（串行承接）；仅来自监管/开始则视为并行分支，不应塞入兄弟执行节点产出。"""
    for src in incoming.get(str(nid), []):
        if (node_map.get(str(src)) or {}).get("role") == "executor":
            return True
    return False


def _prepend_handoff(base_query: str, handoff_lines: list[str], max_blocks: int = 8) -> str:
    """把前序 Agent 的交接说明拼到当前节点 prompt 前，便于多模型像「真人接力」一样对齐输入输出。"""
    if not handoff_lines:
        return base_query
    block = "\n\n".join(handoff_lines[-max_blocks:])
    return (
        "【多 Agent 交接上下文】前序已写入；结合要点理解任务；与本节点任务冲突时以本节点配置与用户目标为准。\n\n"
        f"{block}\n\n---\n\n{base_query}"
    )


def _pick_entry_node_id(nodes: list[dict]) -> str | None:
    if not nodes:
        return None
    for role in ("start", "supervisor"):
        for n in nodes:
            if n.get("role") == role:
                return n["id"]
    return nodes[0]["id"]


class AgentOrchestrator:
    """
    三角色协同：
    - planner: 任务拆解
    - retriever: 证据检索
    - responder: 汇总回答
    """

    def solve(
        self,
        session_id: str,
        query: str,
        nodes: list[dict] | None = None,
        edges: list[dict] | None = None,
        display_query: str | None = None,
        tenant_id: str | None = None,
    ) -> dict:
        shown_query = (display_query or query or "").strip()
        plan = self._planner(shown_query)
        trace = []
        if nodes and edges:
            run_id = str(uuid.uuid4())
            trace = list(
                self.execute_workflow(run_id, session_id, query, nodes, edges, tenant_id=tenant_id)
            )
        hist_uc = (display_query or "").strip() or None
        retrieval = rag_pipeline.ask(
            session_id=session_id,
            query=query,
            return_context_only=False,
            use_retrieval=settings.workflow_use_rag,
            tenant_id=tenant_id,
            history_user_content=hist_uc,
        )
        answer = self._responder(query, plan, retrieval["retrieved_chunks"], retrieval["answer"])
        thinking_lines = [f"{i + 1}. {x}" for i, x in enumerate(plan)]
        if trace:
            thinking_lines.append("")
            thinking_lines.append("工作流执行轨迹：")
            thinking_lines.extend(
                [f"- {x.get('node_id')}: {x.get('status')} / {x.get('message')}" for x in trace]
            )
        return {
            "plan": plan,
            "references": retrieval["retrieved_chunks"],
            "answer": answer,
            "trace": trace,
            "thinking": "\n".join(thinking_lines),
        }

    def __init__(self):
        self.node_stats = defaultdict(lambda: {"runs": 0, "success": 0, "failed": 0, "total_ms": 0})
        self.workflow_runs = 0
        self.workflow_failures = 0

    def run_workflow(
        self,
        session_id: str,
        query: str,
        nodes: list[dict],
        edges: list[dict],
        tenant_id: str | None = None,
    ) -> dict:
        run_id = str(uuid.uuid4())
        trace = list(self.execute_workflow(run_id, session_id, query, nodes, edges, tenant_id=tenant_id))
        return {
            "run_id": run_id,
            "trace": trace,
            "summary": {
                "ok": not any(x["status"] == "failed" for x in trace[-2:]),
                "steps": len(trace),
                "failed_steps": len([x for x in trace if x["status"] == "failed"]),
            },
        }

    def execute_workflow(
        self,
        run_id: str,
        session_id: str,
        query: str,
        nodes: list[dict],
        edges: list[dict],
        tenant_id: str | None = None,
    ):
        self.workflow_runs += 1

        node_map = {str(n["id"]): n for n in nodes}
        outgoing = defaultdict(list)
        incoming = defaultdict(list)
        for e in edges:
            outgoing[str(e["source"])].append(str(e["target"]))
            incoming[str(e["target"])].append(str(e["source"]))

        start_node = _pick_entry_node_id(nodes)
        if not start_node:
            self.workflow_failures += 1
            return

        queue = [str(start_node)]
        safety = 0
        max_steps = (len(nodes) + len(edges) + 6) if _orion_team_mode() else max(8, len(nodes) * 6)
        last_draft = ""
        checker_backtracks_left = WORKFLOW_CHECKER_MAX_BACKTRACKS if _allow_checker_backtrack() else 0
        handoff_lines: list[str] = []
        team_json: dict[str, str] = {}
        # 合并节点（多入边）会被重复入队；同一 id 只执行一次，避免多次校验/结束节点刷屏
        done_once: set[str] = set()

        while queue and safety < max_steps:
            safety += 1
            nid = queue.pop(0)
            node = node_map.get(nid)
            if not node:
                continue
            if nid in done_once:
                continue

            t0 = time.perf_counter()
            role = node.get("role", "executor")
            self.node_stats[nid]["runs"] += 1
            cfg_preview = _node_config_lines(node)
            run_msg = f"开始执行：{node.get('label', nid)}"
            if cfg_preview:
                run_msg += f" | 已加载节点配置（任务/触发/规则）"
            yield {"node_id": nid, "status": "running", "message": run_msg, "duration_ms": 0}

            if role in ("start", "end"):
                dt = int((time.perf_counter() - t0) * 1000)
                self.node_stats[nid]["success"] += 1
                self.node_stats[nid]["total_ms"] += dt
                yield {
                    "node_id": nid,
                    "status": "completed",
                    "message": "流程节点通过（不调用大模型）",
                    "duration_ms": dt,
                    "used_llm_generation": False,
                    "retrieval_hits": 0,
                }
                done_once.add(nid)
                for nxt in outgoing[nid]:
                    queue.append(nxt)
                continue

            if role == "supervisor":
                nq = _augment_query_for_node(query, node)
                n_refs = 0
                ref_snippets = ""
                if settings.workflow_use_rag and (node.get("task") or "").strip():
                    ref_ret = rag_pipeline.ask(
                        session_id=session_id,
                        query=nq,
                        return_context_only=True,
                        use_retrieval=True,
                        tenant_id=tenant_id,
                    )
                    n_refs = len(ref_ret.get("retrieved_chunks") or [])
                    chunks = ref_ret.get("retrieved_chunks") or []
                    ref_snippets = "\n".join(
                        f"[{i + 1}] {(c.get('content') or '')[:200]}" for i, c in enumerate(chunks[:6])
                    )
                sup_msg = (
                    f"监管调度完成：检索命中 {n_refs} 条知识库片段（未调用完整生成，仅取上下文）"
                    if settings.workflow_use_rag
                    else "监管调度完成：已跳过知识库检索（多 Agent 纯模型模式）"
                )
                sup_model = resolve_workflow_llm_model("supervisor")
                sup_temp = resolve_workflow_llm_temperature("supervisor")

                if _orion_team_mode():
                    used_sup_llm = False
                    bubble = ""
                    gm = orion_team_meta_for_role("supervisor")
                    if settings.workflow_supervisor_llm_summary:
                        try:
                            rag_pipeline.llm.ensure_openai_client()
                            can_llm = rag_pipeline.llm.client is not None or (
                                rag_pipeline.llm.provider == "local_qwen"
                                and rag_pipeline.llm.local_model is not None
                            )
                            if can_llm:
                                sp = _orion_supervisor_prompt(node, nq, ref_snippets)
                                bubble = (
                                    rag_pipeline.llm.generate(
                                        query=sp,
                                        context="",
                                        history=[],
                                        model=sup_model,
                                        temperature=sup_temp,
                                        force_non_stream=True,
                                        dashscope_enable_thinking=settings.workflow_supervisor_dashscope_enable_thinking,
                                    )
                                    or ""
                                ).strip()
                                used_sup_llm = bool(bubble)
                        except Exception as exc:
                            bubble = f"【{gm['codename']}】生成失败：{_workflow_api_error_detail(exc)}"
                    if not bubble:
                        bubble = f"【{gm['codename']}】本步无模型输出（检索 {n_refs} 条摘录）。"
                    team_json[_REL_SUP] = bubble
                    handoff_lines.clear()
                    handoff_lines.append(
                        json.dumps(
                            {"from": settings.agent_harper_codename, "text": bubble},
                            ensure_ascii=False,
                        )
                    )
                    dt = int((time.perf_counter() - t0) * 1000)
                    self.node_stats[nid]["success"] += 1
                    self.node_stats[nid]["total_ms"] += dt
                    yield {
                        "node_id": nid,
                        "status": "completed",
                        "message": sup_msg + ("；监管节点已输出" if used_sup_llm else ""),
                        "duration_ms": dt,
                        "retrieval_hits": n_refs,
                        "used_llm_generation": used_sup_llm,
                        "agent_llm_model": sup_model if used_sup_llm else None,
                        "orion": {**gm, "model": sup_model, "body": bubble[:12000]},
                    }
                    done_once.add(nid)
                    for nxt in outgoing[nid]:
                        queue.append(nxt)
                    continue

                used_sup_llm = False
                handoff_body = (
                    f"节点「{node.get('label', nid)}」| {sup_msg}\n"
                    f"配置摘要：\n{_node_config_lines(node) or '（无额外配置）'}"
                )
                if settings.workflow_supervisor_llm_summary:
                    try:
                        rag_pipeline.llm.ensure_openai_client()
                        can_llm = rag_pipeline.llm.client is not None or (
                            rag_pipeline.llm.provider == "local_qwen"
                            and rag_pipeline.llm.local_model is not None
                        )
                        if can_llm:
                            sup_prompt = (
                                "你是监管调度：用 2～6 句向下游书面交接——阶段目标、优先依据/证据方向、"
                                "证据不足时如何表述；简洁可执行，勿复述用户全文。\n\n"
                                f"【用户任务与节点上下文】\n{nq[:4000]}\n\n"
                                f"【检索摘录】\n{ref_snippets or '（未检索或无命中）'}\n"
                            )
                            summary = (
                                rag_pipeline.llm.generate(
                                    query=sup_prompt,
                                    context="",
                                    history=[],
                                    model=sup_model,
                                    temperature=sup_temp,
                                    force_non_stream=True,
                                    dashscope_enable_thinking=settings.workflow_supervisor_dashscope_enable_thinking,
                                )
                                or ""
                            ).strip()
                            if summary:
                                used_sup_llm = True
                                handoff_body = (
                                    f"节点「{node.get('label', nid)}」| 监管模型「{sup_model}」交接说明：\n{summary}\n\n"
                                    f"—— 系统状态：{sup_msg}"
                                )
                    except Exception as exc:
                        handoff_body += f"\n（监管摘要生成失败，已保留系统状态：{_workflow_api_error_detail(exc)}）"

                handoff_lines.append(f"【监管 Agent】\n{handoff_body}")
                dt = int((time.perf_counter() - t0) * 1000)
                self.node_stats[nid]["success"] += 1
                self.node_stats[nid]["total_ms"] += dt
                yield {
                    "node_id": nid,
                    "status": "completed",
                    "message": sup_msg + ("；已生成交接摘要" if used_sup_llm else ""),
                    "duration_ms": dt,
                    "retrieval_hits": n_refs,
                    "used_llm_generation": used_sup_llm,
                    "agent_llm_model": sup_model if used_sup_llm else None,
                }
                done_once.add(nid)
                for nxt in outgoing[nid]:
                    queue.append(nxt)
                continue

            if role == "checker":
                if _orion_team_mode():
                    chk_model = resolve_workflow_llm_model("checker")
                    chk_temp = resolve_workflow_llm_temperature("checker")
                    gm = orion_team_meta_for_role("checker")
                    # 执行结果 + 此前已通过的上游校验（多校验串联时，后者需看到前者，仅 _REL_EXE 不够）
                    upstream_chk = (team_json.get(_REL_CHK) or "").strip()
                    upstream_exe = (team_json.get(_REL_EXE) or "").strip()
                    upstream_exec = upstream_exe or (last_draft or "").strip()
                    parts: list[str] = []
                    env_sys = (settings.agent_lucas_system_prompt or "").strip()
                    if env_sys:
                        parts.append(env_sys)
                    inj = _inject_prompt(node)
                    if inj:
                        parts.append("【注入提示词】\n" + inj)
                    contract = _orion_output_contract(node)
                    if contract:
                        parts.append("【输出与格式要求（画布配置）】\n" + contract)
                    cfg_chk = _node_config_lines(node)
                    if cfg_chk:
                        parts.append("【本节点配置】\n" + cfg_chk)
                    if upstream_chk:
                        parts.append("【此前校验节点累计产出】\n" + upstream_chk[:8000])
                    parts.append("【前序执行节点累计输出】\n" + (upstream_exec or "（空）")[:8000])
                    if len(parts) == 1:
                        parts.insert(
                            0,
                            "仅收到前序执行输出；若未配「执行任务/注入」请说明原因，否则按节点配置完成本步。",
                        )
                    lp = "\n\n".join(parts)
                    used_llm = False
                    try:
                        rag_pipeline.llm.ensure_openai_client()
                        can_llm = rag_pipeline.llm.client is not None or (
                            rag_pipeline.llm.provider == "local_qwen"
                            and rag_pipeline.llm.local_model is not None
                        )
                        if not can_llm:
                            bubble = f"【{gm['codename']}】未配置可用 LLM，跳过本步。"
                        else:
                            bubble = (
                                rag_pipeline.llm.generate(
                                    query=lp,
                                    context="",
                                    history=[],
                                    model=chk_model,
                                    temperature=chk_temp,
                                    force_non_stream=True,
                                )
                                or ""
                            ).strip()
                            used_llm = True
                    except Exception as exc:
                        self.node_stats[nid]["failed"] += 1
                        self.workflow_failures += 1
                        dt = int((time.perf_counter() - t0) * 1000)
                        self.node_stats[nid]["total_ms"] += dt
                        yield {
                            "node_id": nid,
                            "status": "failed",
                            "message": f"校验节点失败：{_workflow_api_error_detail(exc)}",
                            "duration_ms": dt,
                            "retrieval_hits": 0,
                        }
                        return
                    if not bubble:
                        bubble = f"【{gm['codename']}】未生成汇总内容。"
                    last_draft = bubble
                    chk_label = (node.get("label") or str(nid)).strip()
                    chk_block = f"### {chk_label}\n{bubble}" if bubble else ""
                    prev_chk = (team_json.get(_REL_CHK) or "").strip()
                    team_json[_REL_CHK] = (
                        f"{prev_chk}\n\n{chk_block}".strip() if chk_block else prev_chk
                    )
                    handoff_lines.append(
                        json.dumps(
                            {"from": settings.agent_lucas_codename, "text": bubble[:2000]},
                            ensure_ascii=False,
                        )
                    )
                    dt = int((time.perf_counter() - t0) * 1000)
                    self.node_stats[nid]["success"] += 1
                    self.node_stats[nid]["total_ms"] += dt
                    yield {
                        "node_id": nid,
                        "status": "completed",
                        "message": "校验节点已完成",
                        "duration_ms": dt,
                        "retrieval_hits": 0,
                        "used_llm_generation": used_llm,
                        "agent_llm_model": chk_model if used_llm else None,
                        "draft_preview": bubble[:WORKFLOW_DRAFT_PREVIEW_CHARS],
                        "orion": {**gm, "model": chk_model, "body": bubble[:12000]},
                    }
                    done_once.add(nid)
                    for nxt in outgoing[nid]:
                        queue.append(nxt)
                    continue

                trig_raw = (node.get("trigger") or "").strip()
                trig = trig_raw.lower()
                strict = trig == "strict"
                noop = trig in ("noop", "skip", "pass", "always_ok", "always_pass")
                refs_only = trig in ("refs", "refs_only", "evidence")
                lenient_mode = trig in ("lenient", "loose", "relaxed")
                chk_query = _augment_query_for_node(query, node)
                if settings.workflow_use_rag:
                    refs = rag_pipeline.ask(
                        session_id=session_id,
                        query=chk_query,
                        return_context_only=True,
                        use_retrieval=True,
                        tenant_id=tenant_id,
                    )["retrieved_chunks"]
                else:
                    refs = []
                task_txt = (node.get("task") or "").strip()
                passed = True
                detail = "校验通过"
                draft_s = (last_draft or "").strip()
                if noop:
                    passed = True
                    detail = "已跳过校验（触发条件 noop / pass）"
                elif strict:
                    passed = len(refs) > 0
                    detail = "严格模式：要求命中知识库证据" + ("，已满足" if passed else "，未满足")
                elif refs_only:
                    passed = len(refs) > 0
                    detail = "仅证据模式：" + ("已命中知识库" if passed else "未命中知识库片段")
                elif lenient_mode:
                    passed = len(refs) > 0 or len(draft_s) >= CHECKER_LENIENT_MIN_DRAFT_CHARS
                    if settings.workflow_use_rag:
                        detail = "宽松模式：" + (
                            "有检索证据或上游输出足够" if passed else "无证据且上游输出过短"
                        )
                    else:
                        detail = "宽松模式（未检索知识库）：" + (
                            "上游输出足够" if passed else "上游输出过短"
                        )
                elif task_txt:
                    # 其余触发条件（含 always、llm、中文说明等）：用 LLM 判定，提示词偏宽松以减少误杀
                    ev = "\n".join((r.get("content") or "")[:220] for r in refs[:5])
                    ho = "\n\n".join(handoff_lines[-6:]) if handoff_lines else ""
                    verdict_prompt = (
                        f"你是校验 Agent：按「校验要求」判断上一环节是否合格。\n\n"
                        + (f"【交接上下文】\n{ho}\n\n" if ho else "")
                        + f"要求：{task_txt}\n触发：{node.get('trigger', 'always')}\nIO：{node.get('io_rule', '')}\n\n"
                        + f"检索摘要：\n{ev or '（无）'}\n\n"
                        + f"待验输出：\n{last_draft[:4000] or '（空）'}\n\n"
                        + "基本相关且非空泛敷衍则 PASS；明显跑题/严重空泛/自矛盾则 FAIL。只输出一行：PASS 或 FAIL。"
                    )
                    chk_model = resolve_workflow_llm_model("checker")
                    chk_temp = resolve_workflow_llm_temperature("checker")
                    try:
                        raw = rag_pipeline.llm.generate(
                            query=verdict_prompt,
                            context="",
                            history=[],
                            model=chk_model,
                            temperature=chk_temp,
                            force_non_stream=True,
                        )
                        u = (raw or "").upper()
                        passed = "PASS" in u[:32] and "FAIL" not in u[:32]
                        detail = (raw or "").strip()[:120] or ("通过" if passed else "未通过")
                    except Exception as exc:
                        # 429/网络等：避免卡死回退循环，自动放行
                        passed = True
                        detail = f"校验 LLM 不可用，已自动通过（{_workflow_api_error_detail(exc)}）"
                if not passed:
                    self.node_stats[nid]["failed"] += 1
                    self.workflow_failures += 1
                    dt = int((time.perf_counter() - t0) * 1000)
                    self.node_stats[nid]["total_ms"] += dt
                    prev_exec = next((s for s in incoming[nid] if node_map.get(s, {}).get("role") == "executor"), None)
                    if prev_exec and _allow_checker_backtrack():
                        if checker_backtracks_left <= 0:
                            yield {
                                "node_id": nid,
                                "status": "failed",
                                "message": (
                                    f"校验未通过：{detail}；"
                                    f"已达最大回退次数（{WORKFLOW_CHECKER_MAX_BACKTRACKS}），停止工作流"
                                ),
                                "duration_ms": dt,
                                "retrieval_hits": len(refs),
                            }
                            return
                        checker_backtracks_left -= 1
                        yield {
                            "node_id": nid,
                            "status": "failed",
                            "message": f"校验未通过：{detail}",
                            "duration_ms": dt,
                            "retrieval_hits": len(refs),
                        }
                        queue.insert(0, prev_exec)
                        continue
                    yield {
                        "node_id": nid,
                        "status": "failed",
                        "message": f"校验未通过：{detail}",
                        "duration_ms": dt,
                        "retrieval_hits": len(refs),
                    }
                    return

                dt = int((time.perf_counter() - t0) * 1000)
                self.node_stats[nid]["success"] += 1
                self.node_stats[nid]["total_ms"] += dt
                # 仅「任务描述 + LLM 判 PASS/FAIL」分支会调用 generate；其余为规则校验
                used_llm = bool(task_txt) and not noop and not strict and not refs_only and not lenient_mode
                yield {
                    "node_id": nid,
                    "status": "completed",
                    "message": f"校验完成：{detail}",
                    "duration_ms": dt,
                    "retrieval_hits": len(refs),
                    "used_llm_generation": used_llm,
                    "agent_llm_model": resolve_workflow_llm_model("checker") if used_llm else None,
                }
                if passed:
                    handoff_lines.append(
                        f"【校验 Agent】节点「{node.get('label', nid)}」| 结果：{detail}"
                    )
                done_once.add(nid)
                for nxt in outgoing[nid]:
                    queue.append(nxt)
                continue

            if role == "executor":
                exec_model = resolve_workflow_llm_model("executor")
                exec_temp = resolve_workflow_llm_temperature("executor")
                if _orion_team_mode():
                    parts_ex: list[str] = []
                    env_b = (settings.agent_benjamin_system_prompt or "").strip()
                    if env_b:
                        parts_ex.append(env_b)
                    elab = (node.get("label") or str(nid)).strip()
                    parts_ex.append(
                        f"【当前执行节点】{elab}\n"
                        "仅完成本节点「执行任务」；版块与节点一致（勿用无关主标题且标题无正文）；"
                        "若任务要求可汇总或结构化交付，须用表/列表等同构输出，禁仅 Markdown 标题。"
                    )
                    inj = _inject_prompt(node)
                    if inj:
                        parts_ex.append("【注入提示词】\n" + inj)
                    contract = _orion_output_contract(node)
                    if contract:
                        parts_ex.append("【输出与格式要求（画布配置）】\n" + contract)
                    cfg_early = _node_config_lines(node)
                    if cfg_early:
                        parts_ex.append("【本节点 Agent 配置】\n" + cfg_early)
                    # 用户材料紧接节点任务之后、监管摘要之前，避免先读「三条分支」就写错章节
                    uq = (query or "").strip()
                    if uq:
                        parts_ex.append(
                            "【用户问题与上下文（首要依据，依材料作答，禁臆造）】\n" + uq
                        )
                    prev_sup = (team_json.get(_REL_SUP) or "").strip()
                    sup_cap = max(400, int(settings.workflow_executor_max_supervisor_chars))
                    if prev_sup and settings.workflow_executor_include_supervisor_context:
                        parts_ex.append(
                            "【前序监管摘要（勿照抄其章节结构）】\n"
                            + prev_sup[:sup_cap]
                            + ("…\n（已截断）" if len(prev_sup) > sup_cap else "")
                        )
                    elif prev_sup and not settings.workflow_executor_include_supervisor_context:
                        parts_ex.append(
                            "【监管与分支说明】任务已分发；勿复述监管全文或监管文档结构，依下方材料与本节点任务产出实体结果。"
                        )
                    prev_exe_accum = (team_json.get(_REL_EXE) or "").strip()
                    if prev_exe_accum and _incoming_includes_executor_role(
                        incoming, node_map, nid
                    ):
                        parts_ex.append(
                            "【前序执行已产出（请承接，禁人名/标签敷衍）】\n" + prev_exe_accum[:8000]
                        )
                    elif prev_exe_accum:
                        parts_ex.append(
                            "【并行分支说明】兄弟执行节点产出未附；禁监管套话与流程分工；只写本节点应交付的实体结果。"
                        )
                    # 用户上下文较长时，小模型易丢失开头指令；在末尾再钉一次本节点任务与反占位约束。
                    cfg_tail = _node_config_lines(node)
                    if cfg_tail:
                        parts_ex.append(
                            "【本节交付要求】\n"
                            + cfg_tail
                            + "\n须有实质结论，禁单独标题行、禁监管/交接套话、禁 result 起首、禁末尾重复堆砌。"
                            "按任务产出可交付实体，多对象须逐条覆盖；Markdown 表闭合且汇总与表内数据一致，勿整行重复。"
                            "若首列为序号，行数应与材料清单一致，勿仅改序号重复相同内容；篇幅紧可从简；结束语后勿再贴整块相同表。"
                        )
                    nq = "\n\n".join(parts_ex)
                else:
                    nq = _prepend_handoff(_augment_query_for_node(query, node), handoff_lines)
                exec_hits = 0
                exec_use_rag = settings.workflow_use_rag and settings.workflow_executor_use_rag
                exec_sys = (settings.workflow_executor_system_prompt or "").strip() or None
                try:
                    ret = rag_pipeline.ask(
                        session_id=session_id,
                        query=nq,
                        return_context_only=False,
                        persist_history=False,
                        use_retrieval=exec_use_rag,
                        tenant_id=tenant_id,
                        llm_model=exec_model,
                        llm_temperature=exec_temp,
                        include_session_history=False,
                        llm_force_non_stream=True,
                        llm_system_prompt_override=exec_sys,
                        llm_dashscope_enable_thinking=settings.workflow_executor_dashscope_enable_thinking,
                    )
                    step_answer = _normalize_executor_output(
                        (ret.get("answer") or "").strip()
                    )
                    min_chars = max(16, int(settings.workflow_executor_min_answer_chars))
                    exec_hits = len(ret.get("retrieved_chunks") or [])
                    if (
                        settings.workflow_executor_retry_on_short
                        and len(step_answer) < min_chars
                    ):
                        nudge = (
                            "\n\n【系统补钉】上段过短。请依任务与材料输出实质结论（数据/列表/表格等）；"
                            "禁仅标题、禁监管套话；勿用与本节点任务无关的版块标题作主标题。"
                        )
                        ret2 = rag_pipeline.ask(
                            session_id=session_id,
                            query=nq + nudge,
                            return_context_only=False,
                            persist_history=False,
                            use_retrieval=exec_use_rag,
                            tenant_id=tenant_id,
                            llm_model=exec_model,
                            llm_temperature=exec_temp,
                            include_session_history=False,
                            llm_force_non_stream=True,
                            llm_system_prompt_override=exec_sys,
                            llm_dashscope_enable_thinking=settings.workflow_executor_dashscope_enable_thinking,
                        )
                        sa2 = _normalize_executor_output(
                            (ret2.get("answer") or "").strip()
                        )
                        exec_hits = max(
                            exec_hits, len(ret2.get("retrieved_chunks") or [])
                        )
                        if len(sa2) > len(step_answer):
                            step_answer = sa2
                    sup_n = max(0, int(settings.workflow_executor_supplement_rounds))
                    for _sup_i in range(sup_n):
                        if not _executor_should_request_supplement(step_answer):
                            break
                        dup = _executor_markdown_table_duplicate_body_rows(step_answer)
                        cyc = _executor_markdown_same_tail_diff_index(step_answer)
                        rehdr = _executor_repeated_markdown_table_headers(step_answer)
                        trunc = _executor_output_looks_truncated(step_answer)
                        tail_parts: list[str] = []
                        if dup or cyc:
                            tail_parts.append(
                                "修正表格：删完全重复行；若多行仅首列序号不同、其余列相同，按材料去重并使行数与清单一致，勿递增序号复制同内容。"
                            )
                        if rehdr:
                            tail_parts.append(
                                "勿在同一段输出中多次使用完全相同的 Markdown 表头起新表；同类数据合并为一张表，"
                                "每行单元格与列含义一一对应；删掉列错位、首列混入长段落或重复标识的无效行。"
                            )
                        if trunc:
                            tail_parts.append("仅接续未完成的段落或表格，勿重贴已完整块。")
                        if not tail_parts:
                            break
                        sup_q = (
                            nq
                            + "\n\n【续写】"
                            + "".join(tail_parts)
                            + "若确实已全部写完且无重复则单独一行输出：【已全文完成】。"
                        )
                        ret3 = rag_pipeline.ask(
                            session_id=session_id,
                            query=sup_q,
                            return_context_only=False,
                            persist_history=False,
                            use_retrieval=exec_use_rag,
                            tenant_id=tenant_id,
                            llm_model=exec_model,
                            llm_temperature=exec_temp,
                            include_session_history=False,
                            llm_force_non_stream=True,
                            llm_system_prompt_override=exec_sys,
                            llm_dashscope_enable_thinking=settings.workflow_executor_dashscope_enable_thinking,
                        )
                        sa3 = _normalize_executor_output(
                            (ret3.get("answer") or "").strip()
                        )
                        exec_hits = max(
                            exec_hits, len(ret3.get("retrieved_chunks") or [])
                        )
                        if sa3 and not sa3.startswith("【已全文完成】"):
                            if "【已全文完成】" in sa3:
                                sa3 = sa3.split("【已全文完成】", 1)[0].strip()
                            step_answer = _normalize_executor_output(
                                (step_answer.rstrip() + "\n\n" + sa3).strip()
                            )
                    step_answer = _normalize_executor_output(step_answer)
                    last_draft = step_answer or last_draft
                    if _orion_team_mode():
                        label = (node.get("label") or str(nid)).strip()
                        block = f"### {label}\n{step_answer}" if step_answer else ""
                        prev = (team_json.get(_REL_EXE) or "").strip()
                        team_json[_REL_EXE] = (
                            f"{prev}\n\n{block}".strip() if block else prev
                        )
                except Exception as exc:
                    dt = int((time.perf_counter() - t0) * 1000)
                    self.node_stats[nid]["failed"] += 1
                    self.workflow_failures += 1
                    err = _workflow_api_error_detail(exc)
                    last_draft = (last_draft or "") + f"\n\n【本节点因 API 异常未生成完整输出】{err}"
                    yield {
                        "node_id": nid,
                        "status": "failed",
                        "message": f"执行 Agent LLM 调用失败：{err}",
                        "duration_ms": dt,
                    }
                    return

            dt = int((time.perf_counter() - t0) * 1000)
            self.node_stats[nid]["success"] += 1
            self.node_stats[nid]["total_ms"] += dt
            draft = (last_draft or "").strip()
            preview = draft[:WORKFLOW_DRAFT_PREVIEW_CHARS]
            if len(draft) > WORKFLOW_DRAFT_PREVIEW_CHARS:
                preview = preview.rstrip() + "…"
            exec_msg = (
                f"执行完成：已调用 RAG 检索 + 大模型生成（检索 {exec_hits} 条片段，本步输出约 {len(draft)} 字）"
                if settings.workflow_use_rag
                else f"执行完成：已调用大模型生成，未检索知识库（本步输出约 {len(draft)} 字）"
            )
            gm_ex = orion_team_meta_for_role("executor") if _orion_team_mode() else {}
            completed_evt = {
                "node_id": nid,
                "status": "completed",
                "message": exec_msg,
                "duration_ms": dt,
                "draft_preview": preview,
                "used_llm_generation": True,
                "retrieval_hits": exec_hits,
                "agent_llm_model": exec_model,
            }
            if _orion_team_mode():
                completed_evt["orion"] = {
                    **gm_ex,
                    "model": exec_model,
                    "body": draft[:12000],
                }
            yield completed_evt
            if _orion_team_mode():
                handoff_lines.append(
                    json.dumps(
                        {"from": settings.agent_benjamin_codename, "payload": draft[:8000]},
                        ensure_ascii=False,
                    )
                )
            else:
                handoff_lines.append(
                    f"【执行 Agent】节点「{node.get('label', nid)}」| 使用模型「{exec_model}」\n"
                    f"本步输出摘要（供下游参考）：\n{preview}"
                )

            done_once.add(nid)
            for nxt in outgoing[nid]:
                queue.append(nxt)

    def get_stats(self) -> dict:
        items = []
        for nid, s in self.node_stats.items():
            avg = (s["total_ms"] / s["runs"]) if s["runs"] else 0
            items.append(
                {
                    "node_id": nid,
                    "runs": s["runs"],
                    "success": s["success"],
                    "failed": s["failed"],
                    "avg_ms": round(avg, 2),
                    "failure_rate": round((s["failed"] / s["runs"]) if s["runs"] else 0, 4),
                    "retry_estimate": max(0, s["runs"] - s["success"] - s["failed"]),
                }
            )
        return {
            "workflow_runs": self.workflow_runs,
            "workflow_failures": self.workflow_failures,
            "nodes": items,
        }

    def _planner(self, query: str) -> list[str]:
        q = (query or "").strip().replace("\n", " ")
        if len(q) > 80:
            q = q[:80] + "…"
        return [
            "识别任务类型与约束条件",
            "检索政策/专业文档中的证据片段",
            "生成结构化答案并附参考依据",
            f"检查答案是否覆盖用户问题：{q or '（未提供）'}",
        ]

    def _responder(self, query: str, plan: list[str], refs: list[dict], draft: str) -> str:
        if not refs:
            d = (draft or "").strip()
            if d:
                lines = [
                    "【多Agent协同结果】（未使用知识库检索，以下为模型直接输出）",
                    f"- 任务计划步骤数：{len(plan)}",
                    "- 最终建议：",
                    d,
                ]
                return "\n".join(lines)
            return (
                "未检索到有效证据，且模型未生成有效内容。建议补充知识库或检查 LLM 配置。\n"
                f"问题：{query}"
            )
        lines = [
            "【多Agent协同结果】",
            f"- 任务计划步骤数：{len(plan)}",
            f"- 命中证据片段数：{len(refs)}",
            "- 最终建议：",
            draft,
        ]
        return "\n".join(lines)


agent_orchestrator = AgentOrchestrator()
