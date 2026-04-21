import { Suspense, lazy, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  Badge,
  Breadcrumb,
  Button,
  Card,
  Checkbox,
  Col,
  Collapse,
  ConfigProvider,
  Descriptions,
  Empty,
  Input,
  Layout,
  List,
  Menu,
  Modal,
  Row,
  Select,
  Skeleton,
  Space,
  Spin,
  Statistic,
  Steps,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
  Upload,
  message,
  theme as antdTheme,
} from "antd";
import {
  BulbOutlined,
  CheckCircleFilled,
  CloudUploadOutlined,
  DeleteOutlined,
  DownOutlined,
  EyeOutlined,
  InboxOutlined,
  MessageOutlined,
  RobotOutlined,
  RightOutlined,
  ShareAltOutlined,
  UploadOutlined,
} from "@ant-design/icons";
import { motion } from "framer-motion";
import ThemeSwitcher from "./components/ThemeSwitcher";

const WorkflowStudio = lazy(() => import("./WorkflowStudio"));
import { applyThemeConfig, getStoredThemeConfig, getThemePreset } from "./theme/themes";

const API_BASE = "http://127.0.0.1:8090";

function buildTenantHeaders(tenantId) {
  const t = (tenantId || "").trim();
  if (!t) return {};
  return { "X-Tenant-Id": t };
}
const DAG_LIBRARY_KEY = "inline_dag_workflow_library_v1";
const DAG_SINGLE_KEY = "inline_dag_workflow_v1";
const SESSION_STORAGE_KEY = "orion_active_session_id";

function loadStoredSessionId() {
  try {
    return localStorage.getItem(SESSION_STORAGE_KEY) || "demo-session-001";
  } catch {
    return "demo-session-001";
  }
}

function persistSessionId(id) {
  try {
    localStorage.setItem(SESSION_STORAGE_KEY, id);
  } catch {
    /* ignore */
  }
}

const { Paragraph } = Typography;
const { Header, Content, Sider } = Layout;

const PAGE_LABELS = {
  chat: "智能问答",
  knowledge: "知识库管理",
  workflow: "多 Agent 流程图",
};

/** 与路由路径对齐：/chat | /knowledge | /workflow */
function pathToPage(pathname) {
  const seg = (pathname || "").replace(/^\//, "") || "chat";
  if (seg === "chat" || seg === "knowledge" || seg === "workflow") return seg;
  return "chat";
}

function fmtSize(bytes) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** 不把原始 score 暴露给普通用户，用标签表示匹配强弱 */
function refRelevanceTag(score) {
  const s = Number(score);
  if (Number.isNaN(s)) return { text: "参考", color: "default" };
  if (s >= 0.85) return { text: "很相关", color: "green" };
  if (s >= 0.65) return { text: "较相关", color: "blue" };
  return { text: "弱相关", color: "default" };
}

function refSourceTitle(metadata) {
  const raw = (metadata && (metadata.source || metadata.name)) || "";
  if (!raw) return "知识库片段";
  const name = String(raw).replace(/\\/g, "/").split("/").pop();
  return name || raw;
}

function refMetadataItems(r) {
  const m = r?.metadata || {};
  const src = m.source || m.name || "—";
  return [
    {
      key: "cite",
      label: "引用编号",
      children: r?.citation_index != null ? `[${r.citation_index}]` : "—",
    },
    { key: "cid", label: "Chunk ID", children: <span className="ref-mono">{String(r?.id || "—")}</span> },
    { key: "tag", label: "source_tag", children: m.source_tag ?? "—" },
    { key: "kind", label: "文档类型", children: m.doc_kind ?? "—" },
    { key: "idx", label: "切块序号", children: m.chunk_index != null ? String(m.chunk_index) : "—" },
    {
      key: "path",
      label: "完整来源",
      span: 2,
      children: <span className="ref-mono ref-path-wrap">{String(src)}</span>,
    },
  ];
}

export default function App() {
  const location = useLocation();
  const navigate = useNavigate();
  const page = pathToPage(location.pathname);

  const [themeKey, setThemeKey] = useState(getStoredThemeConfig());
  const [sessionId, setSessionId] = useState(loadStoredSessionId);
  const [retrievalTagFilter, setRetrievalTagFilter] = useState("");
  const [tenantId, setTenantId] = useState(() => {
    try {
      return localStorage.getItem("orion_tenant_id") || "";
    } catch {
      return "";
    }
  });
  const tenantHeaders = useMemo(() => buildTenantHeaders(tenantId), [tenantId]);
  const [query, setQuery] = useState("");
  const [sourceTag, setSourceTag] = useState("campus_policy");
  const [messagesData, setMessagesData] = useState([]);
  const [loading, setLoading] = useState(false);
  const [topK, setTopK] = useState(4);
  const [threshold, setThreshold] = useState(0.35);
  const [references, setReferences] = useState([]);
  const [retrievalMeta, setRetrievalMeta] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [docs, setDocs] = useState([]);
  const [kbStats, setKbStats] = useState(null);
  const [kbStatsLoading, setKbStatsLoading] = useState(false);
  const [docsLoading, setDocsLoading] = useState(false);
  const [chatHistoryLoading, setChatHistoryLoading] = useState(false);
  const [sessionsLoading, setSessionsLoading] = useState(false);
  const [chunkLabFile, setChunkLabFile] = useState([]);
  const [chunkLabSize, setChunkLabSize] = useState(750);
  const [chunkLabOverlap, setChunkLabOverlap] = useState(150);
  const [chunkLabSection, setChunkLabSection] = useState(true);
  const [chunkLabResult, setChunkLabResult] = useState(null);
  const [chunkLabBusy, setChunkLabBusy] = useState(false);
  const [toolRagOpen, setToolRagOpen] = useState(false);
  const [toolRagBusy, setToolRagBusy] = useState(false);
  const [toolRagResult, setToolRagResult] = useState(null);
  const [previewDoc, setPreviewDoc] = useState(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadStep, setUploadStep] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [fileList, setFileList] = useState([]);
  const [chatFileList, setChatFileList] = useState([]);
  const [themeSwitching, setThemeSwitching] = useState(false);
  const [flowExpanded, setFlowExpanded] = useState(false);
  const [workflowOptions, setWorkflowOptions] = useState([]);
  const [selectedWorkflowName, setSelectedWorkflowName] = useState("");
  const [selectedWorkflow, setSelectedWorkflow] = useState(null);
  /** 手动点「刷新工作流」后，流程条打勾状态清零，直到下次发起对话 */
  const [agentFlowProgressCleared, setAgentFlowProgressCleared] = useState(false);
  /** 仅在为「多 Agent 协同」跑 SSE 时为 true；空闲时不渲染横向流程可视化，避免与 RAG 流式共用 loading 时误启动动画 */
  const [multiAgentRunActive, setMultiAgentRunActive] = useState(false);
  const [msgApi, msgCtx] = message.useMessage();
  const sessionIdRef = useRef(sessionId);
  sessionIdRef.current = sessionId;
  const historyAbortRef = useRef(null);
  const selectedWorkflowNameRef = useRef(selectedWorkflowName);
  selectedWorkflowNameRef.current = selectedWorkflowName;

  const canSend = useMemo(() => query.trim().length > 0 && !loading, [query, loading]);
  const latestAssistant = useMemo(
    () => [...messagesData].reverse().find((m) => m.role === "assistant"),
    [messagesData]
  );
  const hasAssistantOutput = !!(latestAssistant?.content || "").trim();

  const flowColumns = useMemo(() => {
    const wfNodes = selectedWorkflow?.nodes || [];
    const wfEdges = selectedWorkflow?.edges || [];
    if (!wfNodes.length) {
      return [
        [{ id: "start", label: "试卷导入启动", colorClass: "role-purple" }],
        [{ id: "supervisor", label: "监管调度", colorClass: "role-blue" }],
        [
          { id: "exec-a", label: "主观题执行 Agent", colorClass: "role-green" },
          { id: "exec-b", label: "客观题执行 Agent", colorClass: "role-green" },
          { id: "exec-c", label: "异常复核执行 Agent", colorClass: "role-green" },
        ],
        [{ id: "checker", label: "结果校验 Agent", colorClass: "role-orange" }],
      ];
    }
    const inDegree = {};
    const level = {};
    const nextMap = {};
    wfNodes.forEach((n) => {
      inDegree[n.id] = 0;
      level[n.id] = 0;
      nextMap[n.id] = [];
    });
    wfEdges.forEach((e) => {
      if (typeof inDegree[e.target] !== "number") inDegree[e.target] = 0;
      inDegree[e.target] += 1;
      if (!nextMap[e.source]) nextMap[e.source] = [];
      nextMap[e.source].push(e.target);
    });
    const q = Object.keys(inDegree).filter((id) => inDegree[id] === 0);
    while (q.length) {
      const id = q.shift();
      (nextMap[id] || []).forEach((to) => {
        level[to] = Math.max(level[to] || 0, (level[id] || 0) + 1);
        inDegree[to] -= 1;
        if (inDegree[to] === 0) q.push(to);
      });
    }
    const maxLevel = Math.max(...Object.values(level), 0);
    const cols = Array.from({ length: maxLevel + 1 }, () => []);
    wfNodes.forEach((n) => {
      const role = n?.role || n?.data?.role || "executor";
      const label = n?.label || n?.data?.label || n?.id || "未命名节点";
      const colorClass =
        role === "supervisor"
          ? "role-blue"
          : role === "checker"
            ? "role-orange"
            : role === "start"
              ? "role-purple"
              : role === "end"
                ? "role-red"
                : "role-green";
      cols[level[n.id] || 0].push({ id: n.id, label, colorClass });
    });
    return cols.filter((x) => x.length > 0).slice(0, 6);
  }, [selectedWorkflow]);

  const dynamicFlowStages = useMemo(() => {
    const flatNodes = flowColumns.flat();
    const count = flatNodes.length || 1;
    if (!multiAgentRunActive) {
      return flatNodes.map(() => "pending");
    }
    if (agentFlowProgressCleared && !loading) {
      return flatNodes.map(() => "pending");
    }
    const progress = loading
      ? references.length > 0
        ? 0.9
        : hasAssistantOutput
          ? 0.6
          : 0.25
      : hasAssistantOutput || references.length > 0
        ? 1
        : 0;
    const doneCount = Math.floor(progress * count);
    const stages = flatNodes.map((_, idx) => {
      if (progress === 0) return "pending";
      if (idx < doneCount) return "completed";
      if (idx === doneCount && progress < 1) return "running";
      return "pending";
    });
    if (progress >= 1) {
      return flatNodes.map(() => "completed");
    }
    return stages;
  }, [
    flowColumns,
    loading,
    hasAssistantOutput,
    references.length,
    agentFlowProgressCleared,
    multiAgentRunActive,
  ]);

  const stageByNodeId = useMemo(() => {
    const flat = flowColumns.flat();
    const map = {};
    flat.forEach((n, idx) => {
      map[n.id] = dynamicFlowStages[idx] || "pending";
    });
    return map;
  }, [flowColumns, dynamicFlowStages]);

  const [themeState, setThemeState] = useState(() => applyThemeConfig(themeKey));
  const currentTheme = useMemo(() => ({ dark: !!themeState.isDark }), [themeState.isDark]);
  useEffect(() => {
    setThemeState(applyThemeConfig(themeKey));
  }, [themeKey]);

  useEffect(() => {
    try {
      localStorage.setItem("orion_tenant_id", tenantId);
    } catch {
      /* ignore */
    }
  }, [tenantId]);

  useEffect(() => {
    const p = location.pathname;
    if (p === "/" || p === "") {
      navigate("/chat", { replace: true });
      return;
    }
    if (!["/chat", "/knowledge", "/workflow"].includes(p)) {
      navigate("/chat", { replace: true });
    }
  }, [location.pathname, navigate]);

  function calcMaxRadius(x, y) {
    const corners = [
      [0, 0],
      [window.innerWidth, 0],
      [0, window.innerHeight],
      [window.innerWidth, window.innerHeight],
    ];
    return Math.max(...corners.map(([cx, cy]) => Math.hypot(cx - x, cy - y)));
  }

  async function handleThemeChange(nextThemeKey, e) {
    if (nextThemeKey === themeKey || themeSwitching) return;
    setThemeSwitching(true);
    const next = getThemePreset(nextThemeKey);
    const x = e?.clientX ?? window.innerWidth - 48;
    const y = e?.clientY ?? 48;
    document.documentElement.style.setProperty("--theme-origin-x", `${x}px`);
    document.documentElement.style.setProperty("--theme-origin-y", `${y}px`);
    document.documentElement.style.setProperty("--theme-radius", `${calcMaxRadius(x, y)}px`);
    const prevDark = !!themeState.isDark;
    const nextDark = !!next.dark;
    const direction = prevDark && !nextDark ? "in" : "out";
    document.documentElement.setAttribute("data-theme-transition", direction);
    try {
      if (document.startViewTransition) {
        await document.startViewTransition(() => {
          setThemeKey(nextThemeKey);
        }).finished;
      } else {
        setThemeKey(nextThemeKey);
      }
    } finally {
      setThemeSwitching(false);
    }
  }

  useEffect(() => {
    refreshSessions();
    refreshDocuments();
  }, []);

  useEffect(() => {
    void refreshWorkflowList({ silent: true });
  }, [tenantHeaders]);

  useEffect(() => {
    if (loading) {
      setAgentFlowProgressCleared(false);
    }
  }, [loading]);

  useEffect(() => {
    if (page === "knowledge") void refreshKbStats();
  }, [page, tenantHeaders]);

  useEffect(() => {
    if (page !== "chat") return;
    historyAbortRef.current?.abort();
    const ac = new AbortController();
    historyAbortRef.current = ac;
    let cancelled = false;
    (async () => {
      setChatHistoryLoading(true);
      try {
        const r = await fetch(
          `${API_BASE}/chat/sessions/${encodeURIComponent(sessionId)}/messages`,
          { signal: ac.signal, headers: { ...tenantHeaders } }
        );
        if (!r.ok) {
          if (!cancelled) setMessagesData([]);
          return;
        }
        const data = await r.json();
        if (cancelled) return;
        const msgs = (data.messages || []).map((m) => {
          const rawOb =
            m.orion_bubbles ?? m.orionBubbles ?? m.grok_bubbles ?? m.grokBubbles;
          const orionBubbles = Array.isArray(rawOb)
            ? rawOb.map((b) => ({
                codename: b.codename ?? "",
                display_name: b.display_name ?? "",
                role_label: b.role_label ?? "",
                model: b.model ?? "",
                body: b.body ?? "",
              }))
            : [];
          return {
            role: m.role,
            content: m.content || "",
            reasoning: m.reasoning || "",
            orionBubbles,
          };
        });
        setMessagesData(msgs);
      } catch (e) {
        if (e?.name === "AbortError") return;
        if (!cancelled) setMessagesData([]);
      } finally {
        setChatHistoryLoading(false);
      }
    })();
    return () => {
      cancelled = true;
      ac.abort();
    };
  }, [sessionId, page, tenantHeaders]);

  function parseWorkflowListPayload(data) {
    if (!data || typeof data !== "object") return [];
    if (Array.isArray(data.items)) {
      return data.items
        .map((x) => (typeof x?.name === "string" ? x.name.trim() : x?.name))
        .filter(Boolean)
        .map((name) => ({ name, source: "remote" }));
    }
    if (Array.isArray(data.names)) {
      return data.names
        .map((n) => (typeof n === "string" ? n.trim() : String(n)))
        .filter(Boolean)
        .map((name) => ({ name, source: "remote" }));
    }
    return [];
  }

  function cloneWorkflowForState(wf) {
    if (!wf || typeof wf !== "object") return null;
    const nodes = Array.isArray(wf.nodes) ? wf.nodes.map((n) => ({ ...n })) : [];
    const edges = Array.isArray(wf.edges) ? wf.edges.map((e) => ({ ...e })) : [];
    return { ...wf, nodes, edges };
  }

  async function loadWorkflowByName(name) {
    const key = (name || "").trim();
    if (!key) return false;
    if (key === "默认工作流") {
      try {
        const raw = localStorage.getItem(DAG_SINGLE_KEY);
        const parsed = JSON.parse(raw || "{}");
        setSelectedWorkflow(
          cloneWorkflowForState({
            name: "默认工作流",
            nodes: parsed.nodes || [],
            edges: parsed.edges || [],
          })
        );
        return true;
      } catch {
        setSelectedWorkflow(null);
        return false;
      }
    }
    try {
      const resp = await fetch(`${API_BASE}/workflow/load?name=${encodeURIComponent(key)}`, {
        headers: { ...tenantHeaders },
        cache: "no-store",
      });
      let data;
      try {
        data = await resp.json();
      } catch {
        throw new Error("响应不是 JSON");
      }
      if (!resp.ok || !data.ok) {
        throw new Error(data?.reason || `load ${resp.status}`);
      }
      setSelectedWorkflow(cloneWorkflowForState(data.workflow));
      return true;
    } catch {
      try {
        const raw = localStorage.getItem(DAG_LIBRARY_KEY);
        const list = JSON.parse(raw || "[]");
        const item = Array.isArray(list) ? list.find((x) => (x?.name || "").trim() === key) : null;
        if (item) {
          setSelectedWorkflow(
            cloneWorkflowForState({
              name: item.name,
              nodes: item.nodes || [],
              edges: item.edges || [],
            })
          );
          return true;
        }
      } catch {
        /* ignore */
      }
      setSelectedWorkflow(null);
      return false;
    }
  }

  async function refreshWorkflowList(opts = { silent: false }) {
    const silent = !!opts?.silent;
    if (!silent) {
      setAgentFlowProgressCleared(true);
    }
    const localItems = (() => {
      try {
        const raw = localStorage.getItem(DAG_LIBRARY_KEY);
        const list = JSON.parse(raw || "[]");
        if (!Array.isArray(list)) return [];
        const many = list
          .map((x) => {
            const n = typeof x?.name === "string" ? x.name.trim() : x?.name;
            return n ? { name: n, source: "local" } : null;
          })
          .filter(Boolean);
        const singleRaw = localStorage.getItem(DAG_SINGLE_KEY);
        if (singleRaw) {
          many.push({ name: "默认工作流", source: "local" });
        }
        return many;
      } catch {
        return [];
      }
    })();

    const applyOptions = async (options, { fromRemote } = { fromRemote: false }) => {
      setWorkflowOptions(options);
      const rawCurrent = (selectedWorkflowNameRef.current || "").trim();
      const match = rawCurrent
        ? options.find((o) => (o.value || "").trim() === rawCurrent || String(o.value) === rawCurrent)
        : null;
      const picked = (match?.value != null ? String(match.value).trim() : "") || rawCurrent;

      if (picked && options.some((o) => (o.value || "").trim() === picked)) {
        if (picked !== selectedWorkflowNameRef.current) {
          setSelectedWorkflowName(picked);
        }
        const ok = await loadWorkflowByName(picked);
        if (!ok && !silent) {
          msgApi.warning(`未能加载工作流「${picked}」，请确认已保存到后端或本地库`);
        } else if (fromRemote && !silent && ok) {
          msgApi.success(`工作流列表已更新（${options.length} 项）`);
        }
      } else if (options.length > 0) {
        const first = (options[0].value || "").trim();
        setSelectedWorkflowName(first);
        const ok = await loadWorkflowByName(first);
        if (!ok && !silent) {
          msgApi.warning(`未能加载工作流「${first}」`);
        } else if (fromRemote && !silent && ok) {
          msgApi.success(`工作流列表已更新（${options.length} 项）`);
        }
      } else {
        setSelectedWorkflowName("");
        setSelectedWorkflow(null);
        if (!silent) {
          msgApi.warning("暂无可用工作流（远端与本地均为空）");
        }
      }
    };

    try {
      const resp = await fetch(`${API_BASE}/workflow/list`, {
        headers: { ...tenantHeaders },
        cache: "no-store",
      });
      if (!resp.ok) {
        throw new Error(`list ${resp.status}`);
      }
      const data = await resp.json();
      const remoteItems = parseWorkflowListPayload(data);
      const merged = [...remoteItems, ...localItems];
      const seen = new Set();
      const options = merged
        .filter((x) => {
          if (!x.name || seen.has(x.name)) return false;
          seen.add(x.name);
          return true;
        })
        .map((x) => ({
          label: x.source === "local" ? `${x.name}（本地）` : x.name,
          value: x.name,
        }));
      await applyOptions(options, { fromRemote: true });
    } catch (e) {
      if (!silent) {
        msgApi.error(`拉取远端工作流列表失败：${e?.message || "网络异常"}，已回退本地`);
      }
      const options = localItems.map((x) => ({
        label: `${x.name}（本地）`,
        value: x.name,
      }));
      await applyOptions(options, { fromRemote: false });
    }
  }

  async function refreshKbStats() {
    setKbStatsLoading(true);
    try {
      const resp = await fetch(`${API_BASE}/knowledge/stats`, { headers: { ...tenantHeaders } });
      const data = await resp.json();
      setKbStats(data);
    } catch {
      setKbStats(null);
    } finally {
      setKbStatsLoading(false);
    }
  }

  async function refreshDocuments() {
    setDocsLoading(true);
    try {
      const resp = await fetch(`${API_BASE}/knowledge/documents`, { headers: { ...tenantHeaders } });
      const data = await resp.json();
      setDocs(data.documents || []);
    } catch {
      setDocs([]);
    } finally {
      setDocsLoading(false);
    }
    await refreshKbStats();
  }

  function closeUploadModal() {
    setUploadOpen(false);
    setUploadStep(0);
  }

  function openUploadModal() {
    setUploadStep(0);
    setFileList([]);
    setUploadOpen(true);
  }

  async function uploadFromModal() {
    if (!fileList.length) return;
    setUploading(true);
    try {
      const fd = new FormData();
      fileList.forEach((f) => fd.append("files", f.originFileObj));
      fd.append("source_tag", sourceTag);
      const resp = await fetch(`${API_BASE}/knowledge/upload_files`, {
        method: "POST",
        headers: { ...tenantHeaders },
        body: fd,
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "上传失败");
      await refreshDocuments();
      closeUploadModal();
      setFileList([]);
      msgApi.success(`导入成功：${data.loaded_files} 个文档，${data.total_chunks} 个切块`);
    } catch (e) {
      msgApi.error(`导入失败：${e.message}`);
    } finally {
      setUploading(false);
    }
  }

  async function previewDocument(source) {
    try {
      const resp = await fetch(
        `${API_BASE}/knowledge/documents/preview?source=${encodeURIComponent(source)}`,
        { headers: { ...tenantHeaders } }
      );
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "预览失败");
      setPreviewDoc(data.document);
    } catch (e) {
      msgApi.error(`预览失败：${e.message}`);
    }
  }

  async function runChunkPreview() {
    const f = chunkLabFile[0]?.originFileObj;
    if (!f) {
      msgApi.warning("请先选择要预览的文件");
      return;
    }
    setChunkLabBusy(true);
    setChunkLabResult(null);
    try {
      const fd = new FormData();
      fd.append("file", f);
      fd.append("chunk_size", String(Number(chunkLabSize) || 750));
      fd.append("chunk_overlap", String(Number(chunkLabOverlap) || 150));
      fd.append("prefer_section_split", String(chunkLabSection));
      const resp = await fetch(`${API_BASE}/knowledge/chunk_preview`, {
        method: "POST",
        headers: { ...tenantHeaders },
        body: fd,
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "预览失败");
      setChunkLabResult(data);
      msgApi.success(`已生成 ${data.chunk_count} 个切块预览`);
    } catch (e) {
      msgApi.error(e.message || "切块预览失败");
    } finally {
      setChunkLabBusy(false);
    }
  }

  async function runToolRagAgent() {
    if (!query.trim()) {
      msgApi.warning("请先输入问题");
      return;
    }
    setToolRagBusy(true);
    setToolRagResult(null);
    try {
      const resp = await fetch(`${API_BASE}/agents/tool_rag`, {
        method: "POST",
        headers: { ...tenantHeaders, "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          query: query.trim(),
          top_k: Number(topK),
          score_threshold: Number(threshold),
          source_tag_filter: retrievalTagFilter.trim() || null,
          tenant_id: tenantId.trim() || undefined,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "工具式检索失败");
      setToolRagResult(data);
      setToolRagOpen(true);
      await refreshSessions();
      msgApi.success("工具式多轮检索完成");
    } catch (e) {
      msgApi.error(e.message || "工具式检索失败");
    } finally {
      setToolRagBusy(false);
    }
  }

  async function deleteDocument(source) {
    try {
      const resp = await fetch(`${API_BASE}/knowledge/documents?source=${encodeURIComponent(source)}`, {
        method: "DELETE",
        headers: { ...tenantHeaders },
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) throw new Error(data.detail || "删除失败");
      msgApi.success("文档删除成功");
      await refreshDocuments();
    } catch (e) {
      msgApi.error(`文档删除失败：${e.message}`);
    }
  }

  async function askStream() {
    if (!canSend) return;
    historyAbortRef.current?.abort();
    const streamSessionId = sessionId;
    const attachedFile = chatFileList[0]?.originFileObj || null;
    const userMsg = {
      role: "user",
      content: attachedFile ? `${query}\n[附件] ${attachedFile.name}` : query,
    };
    setMessagesData((prev) => [...prev, userMsg, { role: "assistant", content: "", reasoning: "" }]);
    setLoading(true);
    setReferences([]);
    setRetrievalMeta(null);
    msgApi.success("问题发送成功，正在获取回复");

    try {
      const resp = attachedFile
        ? await (async () => {
            const fd = new FormData();
            fd.append("session_id", sessionId);
            fd.append("query", query);
            fd.append("top_k", String(Number(topK)));
            fd.append("score_threshold", String(Number(threshold)));
            const tf = retrievalTagFilter.trim();
            if (tf) fd.append("source_tag_filter", tf);
            fd.append("file", attachedFile);
            return fetch(`${API_BASE}/chat/ask_stream_with_file`, {
              method: "POST",
              headers: { ...tenantHeaders },
              body: fd,
            });
          })()
        : await fetch(`${API_BASE}/chat/ask_stream`, {
            method: "POST",
            headers: { ...tenantHeaders, "Content-Type": "application/json" },
            body: JSON.stringify({
              session_id: sessionId,
              query,
              top_k: Number(topK),
              score_threshold: Number(threshold),
              tenant_id: tenantId.trim() || undefined,
              ...(retrievalTagFilter.trim()
                ? { source_tag_filter: retrievalTagFilter.trim() }
                : {}),
            }),
          });
      if (!resp.ok) {
        const text = await resp.text();
        throw new Error(text || "请求失败");
      }
      const reader = resp.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      let assistantText = "";
      let reasoningText = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split("\n\n");
        buffer = chunks.pop() || "";
        for (const c of chunks) {
          if (!c.startsWith("data: ")) continue;
          const payload = JSON.parse(c.slice(6));
          if (payload.type === "token") {
            assistantText += payload.token;
            setMessagesData((prev) => {
              if (sessionIdRef.current !== streamSessionId) return prev;
              const copy = [...prev];
              copy[copy.length - 1] = {
                role: "assistant",
                content: assistantText,
                reasoning: reasoningText,
              };
              return copy;
            });
            await new Promise((r) => requestAnimationFrame(r));
          } else if (payload.type === "reasoning") {
            reasoningText += payload.token;
            setMessagesData((prev) => {
              if (sessionIdRef.current !== streamSessionId) return prev;
              const copy = [...prev];
              copy[copy.length - 1] = {
                role: "assistant",
                content: assistantText,
                reasoning: reasoningText,
              };
              return copy;
            });
            await new Promise((r) => requestAnimationFrame(r));
          } else if (payload.type === "done") {
            setReferences(payload.retrieved_chunks || []);
            setRetrievalMeta(payload.retrieval_meta ?? null);
            if (payload.reasoning) {
              setMessagesData((prev) => {
                if (sessionIdRef.current !== streamSessionId) return prev;
                const copy = [...prev];
                copy[copy.length - 1] = {
                  role: "assistant",
                  content: assistantText || payload.answer || "",
                  reasoning: payload.reasoning,
                };
                return copy;
              });
            }
            msgApi.success("回复已生成");
          }
        }
      }
      setQuery("");
      setChatFileList([]);
      await refreshSessions();
    } catch (e) {
      msgApi.error(`请求失败：${e.message}`);
    } finally {
      setLoading(false);
    }
  }

  async function solveByAgents() {
    if (!canSend) return;
    historyAbortRef.current?.abort();
    const streamSessionId = sessionId;
    const attachedFile = chatFileList[0]?.originFileObj || null;
    const userContent = attachedFile
      ? query.trim()
        ? `${query.trim()}\n[附件] ${attachedFile.name}`
        : `[附件] ${attachedFile.name}`
      : query;
    setMessagesData((prev) => [
      ...prev,
      { role: "user", content: userContent },
      { role: "assistant", content: "", reasoning: "", orionBubbles: [] },
    ]);
    setLoading(true);
    setMultiAgentRunActive(true);
    setRetrievalMeta(null);
    msgApi.success("多 Agent 已启动");
    try {
      let queryPayload = query;
      if (attachedFile) {
        const text = await attachedFile.text();
        queryPayload =
          `请严格依据提供内容执行，不得臆造。若信息不足请明确说明。\n` +
          `用户问题：${query}\n\n文件名：${attachedFile.name}\n文件内容：\n${text.slice(0, 12000)}`;
      }
      const resp = await fetch(`${API_BASE}/agents/solve_stream`, {
        method: "POST",
        headers: { ...tenantHeaders, "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          query: queryPayload,
          display_query: attachedFile
            ? query.trim()
              ? `${query.trim()}\n[附件] ${attachedFile.name}`
              : `[附件] ${attachedFile.name}`
            : query.trim(),
          workflow_name: selectedWorkflowName || undefined,
          nodes: selectedWorkflow?.nodes || undefined,
          edges: selectedWorkflow?.edges || undefined,
          tenant_id: tenantId.trim() || undefined,
        }),
      });
      if (!resp.ok) {
        const errText = await resp.text();
        throw new Error(errText || "执行失败");
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      let thinkingText = "";
      let finalAnswer = "";
      let finalRefs = [];
      let workflowMetaText = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split("\n\n");
        buffer = chunks.pop() || "";
        for (const c of chunks) {
          if (!c.startsWith("data: ")) continue;
          const payload = JSON.parse(c.slice(6));
          if (payload.type === "thinking") {
            thinkingText += payload.token || "";
            setMessagesData((prev) => {
              if (sessionIdRef.current !== streamSessionId) return prev;
              const copy = [...prev];
              const last = copy[copy.length - 1] || {};
              copy[copy.length - 1] = {
                ...last,
                role: "assistant",
                content: finalAnswer,
                reasoning: thinkingText,
                orionBubbles: last.orionBubbles || [],
              };
              return copy;
            });
            await new Promise((r) => requestAnimationFrame(r));
          } else if (payload.type === "agent_bubble") {
            setMessagesData((prev) => {
              if (sessionIdRef.current !== streamSessionId) return prev;
              const copy = [...prev];
              const last = copy[copy.length - 1] || {};
              const bubbles = [
                ...(last.orionBubbles || []),
                {
                  codename: payload.codename || "",
                  display_name: payload.display_name || "",
                  role_label: payload.role_label || "",
                  model: payload.model || "",
                  body: payload.body || "",
                },
              ];
              copy[copy.length - 1] = {
                ...last,
                role: "assistant",
                content: finalAnswer,
                reasoning: thinkingText,
                orionBubbles: bubbles,
              };
              return copy;
            });
            await new Promise((r) => requestAnimationFrame(r));
          } else if (payload.type === "done") {
            finalAnswer = payload.answer || "";
            finalRefs = payload.references || [];
            setRetrievalMeta(payload.retrieval_meta ?? null);
            workflowMetaText = payload.workflow_used
              ? `\n\n[流程来源] 已调用工作流：${payload.workflow_name || selectedWorkflowName || "未命名"}`
              : "\n\n[流程来源] 未命中已保存工作流，已使用默认协同链路";
            if (payload.trace_truncated) {
              workflowMetaText += "\n\n[提示] 执行轨迹过长，结果中仅保留末尾若干步。";
            }
            setMessagesData((prev) => {
              if (sessionIdRef.current !== streamSessionId) return prev;
              const copy = [...prev];
              const last = copy[copy.length - 1] || {};
              copy[copy.length - 1] = {
                ...last,
                role: "assistant",
                content: finalAnswer,
                reasoning: `${thinkingText}${workflowMetaText}`,
                orionBubbles: last.orionBubbles || [],
              };
              return copy;
            });
          }
        }
      }
      setReferences(finalRefs);
      setQuery("");
      setChatFileList([]);
      await refreshSessions();
      msgApi.success("多 Agent 回复完成");
    } catch (e) {
      msgApi.error(`多 Agent 失败：${e.message}`);
    } finally {
      setLoading(false);
      setMultiAgentRunActive(false);
    }
  }

  async function refreshSessions() {
    setSessionsLoading(true);
    try {
      const resp = await fetch(`${API_BASE}/chat/sessions`, { headers: { ...tenantHeaders } });
      const data = await resp.json();
      setSessions(data.sessions || []);
    } catch {
      setSessions([]);
    } finally {
      setSessionsLoading(false);
    }
  }

  async function removeSession(id) {
    await fetch(`${API_BASE}/chat/sessions/${encodeURIComponent(id)}`, {
      method: "DELETE",
      headers: { ...tenantHeaders },
    });
    if (id === sessionId) {
      const data = await (
        await fetch(`${API_BASE}/chat/sessions`, { headers: { ...tenantHeaders } })
      ).json();
      const list = data.sessions || [];
      const nextId = list[0]?.session_id || "demo-session-001";
      setSessionId(nextId);
      persistSessionId(nextId);
    }
    msgApi.success("会话已删除");
    await refreshSessions();
  }

  function startNewSession() {
    const id = `sess-${crypto.randomUUID()}`;
    setSessionId(id);
    persistSessionId(id);
    setMessagesData([]);
    void refreshSessions();
    msgApi.success("已创建新会话");
  }

  function selectSession(id) {
    setSessionId(id);
    persistSessionId(id);
  }

  const docColumns = [
    { title: "文档名称", dataIndex: "name", key: "name", ellipsis: true },
    {
      title: "来源标签",
      dataIndex: "source_tag",
      key: "source_tag",
      width: 140,
      ellipsis: true,
      render: (v) => v || <span style={{ color: "var(--ant-color-text-quaternary)" }}>—</span>,
    },
    { title: "导入时间", dataIndex: "imported_at", key: "imported_at", width: 180 },
    { title: "文档大小", dataIndex: "size_bytes", key: "size_bytes", width: 120, render: (v) => fmtSize(v) },
    {
      title: "状态",
      dataIndex: "status",
      key: "status",
      width: 120,
      render: (v) => <Tag color={v === "parsed" ? "success" : "processing"}>{v === "parsed" ? "已解析" : "解析中"}</Tag>,
    },
    {
      title: "操作",
      key: "actions",
      width: 150,
      render: (_, row) => (
        <Space>
          <Button size="small" icon={<EyeOutlined />} onClick={() => previewDocument(row.source)}>预览</Button>
          <Button size="small" danger icon={<DeleteOutlined />} onClick={() => deleteDocument(row.source)}>删除</Button>
        </Space>
      ),
    },
  ];

  return (
    <ConfigProvider
      theme={{
        algorithm: currentTheme.dark ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
        token: {
          borderRadius: 11,
          borderRadiusLG: 14,
          motionEaseInOut: "cubic-bezier(0.22, 1, 0.36, 1)",
          controlHeight: 36,
          controlHeightLG: 40,
        },
      }}
    >
      {msgCtx}
      <div className={`app-shell ${currentTheme.dark ? "dark" : "light"}`}>
        <Layout className="orion-shell-layout">
          <Sider
            className="orion-app-sider"
            breakpoint="lg"
            collapsedWidth={52}
            width={232}
            collapsible
          >
            <div className="orion-sider-brand">
              <RobotOutlined className="orion-sider-brand-icon" aria-hidden />
              <div className="orion-sider-brand-text">
                <div className="orion-sider-brand-title">Orion</div>
                <div className="orion-sider-brand-sub">垂直 RAG Lab</div>
              </div>
            </div>
            <Menu
              mode="inline"
              selectedKeys={[page]}
              className="orion-sider-menu"
              items={[
                {
                  key: "chat",
                  icon: <MessageOutlined />,
                  label: PAGE_LABELS.chat,
                  onClick: () => navigate("/chat"),
                },
                {
                  key: "knowledge",
                  icon: <BulbOutlined />,
                  label: PAGE_LABELS.knowledge,
                  onClick: () => navigate("/knowledge"),
                },
                {
                  key: "workflow",
                  icon: <ShareAltOutlined />,
                  label: PAGE_LABELS.workflow,
                  onClick: () => navigate("/workflow"),
                },
              ]}
            />
          </Sider>
          <Layout className="orion-shell-main">
            <Header className="orion-app-header">
              <div className="orion-app-header-left">
                <Breadcrumb
                  className="orion-breadcrumb"
                  items={[{ title: "工作台" }, { title: PAGE_LABELS[page] }]}
                />
              </div>
              <Space wrap size="middle" className="orion-app-header-right">
                <Input
                  style={{ width: 168 }}
                  placeholder="租户 X-Tenant-Id"
                  value={tenantId}
                  onChange={(e) => setTenantId(e.target.value)}
                  allowClear
                />
                <ThemeSwitcher value={themeKey} onChange={handleThemeChange} />
              </Space>
            </Header>
            <Content
              className={
                page === "workflow" ? "orion-app-content orion-app-content--workflow" : "orion-app-content"
              }
            >
              <div
                className={
                  page === "workflow"
                    ? "orion-content-inner orion-content-inner--workflow"
                    : "orion-content-inner"
                }
              >
                {page === "workflow" ? (
                  <motion.div
                    key="workflow"
                    className="orion-page-motion orion-workflow-motion"
                    initial={{ opacity: 0, y: 14 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.34, ease: [0.22, 1, 0.36, 1] }}
                  >
                    <Suspense
                      fallback={
                        <div className="orion-workflow-suspense">
                          <Spin size="large" tip="加载流程编排器…" />
                        </div>
                      }
                    >
                      <WorkflowStudio isDarkTheme={currentTheme.dark} />
                    </Suspense>
                  </motion.div>
                ) : null}

                {page === "knowledge" ? (
          <motion.div
            key="knowledge"
            className="kb-page orion-page-motion"
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
          >
            {kbStatsLoading && !kbStats ? (
              <Card className="pro-card kb-stats-card" title="库务与检索配置（服务端只读）">
                <Skeleton active paragraph={{ rows: 5 }} title={{ width: "38%" }} />
              </Card>
            ) : null}
            {kbStats ? (
              <Card
                className="pro-card kb-stats-card"
                title="库务与检索配置（服务端只读）"
                extra={kbStatsLoading ? <Spin size="small" /> : null}
              >
                <Row gutter={[16, 16]} className="kb-stat-row">
                  <Col xs={24} sm={8}>
                    <div className="kb-stat-tile">
                      <Statistic title="已登记文档" value={kbStats.registered_documents} />
                    </div>
                  </Col>
                  <Col xs={24} sm={8}>
                    <div className="kb-stat-tile">
                      <Statistic title="向量切块" value={kbStats.vector_chunks} />
                    </div>
                  </Col>
                  <Col xs={24} sm={8}>
                    <div className="kb-stat-tile">
                      <Statistic title="BM25 条目" value={kbStats.bm25?.entry_count ?? "—"} />
                    </div>
                  </Col>
                </Row>
                <Descriptions size="small" column={{ xs: 1, sm: 2, md: 3 }} bordered style={{ marginTop: 16 }}>
                  <Descriptions.Item label="已登记文档">{kbStats.registered_documents}</Descriptions.Item>
                  <Descriptions.Item label="向量切块数">{kbStats.vector_chunks}</Descriptions.Item>
                  <Descriptions.Item label="BM25 条目">{kbStats.bm25?.entry_count ?? "—"}</Descriptions.Item>
                  <Descriptions.Item label="BM25 模型就绪">{kbStats.bm25?.model_ready ? "是" : "否"}</Descriptions.Item>
                  <Descriptions.Item label="切块大小 / 重叠">
                    {kbStats.chunking?.chunk_size} / {kbStats.chunking?.chunk_overlap}
                  </Descriptions.Item>
                  <Descriptions.Item label="默认 top_k / 阈值">
                    {kbStats.retrieval_defaults?.top_k} / {kbStats.retrieval_defaults?.score_threshold}
                  </Descriptions.Item>
                  <Descriptions.Item label="Hybrid">{kbStats.retrieval_defaults?.hybrid_enabled ? "开" : "关"}</Descriptions.Item>
                  <Descriptions.Item label="查询改写">{kbStats.retrieval_defaults?.query_rewrite ? "开" : "关"}</Descriptions.Item>
                  <Descriptions.Item label="回答引用 [n]">{kbStats.retrieval_defaults?.answer_citations ? "开" : "关"}</Descriptions.Item>
                  <Descriptions.Item label="Embedding 模型" span={3}>
                    <span className="ref-mono ref-path-wrap">{kbStats.embedding_model || "—"}</span>
                  </Descriptions.Item>
                  <Descriptions.Item label="PDF 管线" span={3}>
                    {kbStats.pdf_pipeline || "—"}（pymupdf / mineru 见 .env）
                  </Descriptions.Item>
                </Descriptions>
                <Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0 }}>
                  对照业界：RAGFlow 强在版面解析与切块可视化；Dify 强在工作流编排与多应用；Langchain-Chatchat 偏本地一站式；Qwen-Agent 偏工具循环与复杂任务。
                  Orion 当前定位是「本地可控 + 轻量 RAG + 可观测检索链」。
                </Paragraph>
              </Card>
            ) : !kbStatsLoading ? (
              <Card className="pro-card kb-stats-card">
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description={
                    <Space direction="vertical" size={4}>
                      <span>未能加载知识库统计</span>
                      <Typography.Text type="secondary" style={{ fontSize: 13 }}>
                        请确认后端已启动，或检查租户 / 网络
                      </Typography.Text>
                    </Space>
                  }
                >
                  <Button type="primary" onClick={() => void refreshKbStats()}>
                    重试
                  </Button>
                </Empty>
              </Card>
            ) : null}
            <Card
              className="pro-card"
              title="切块实验室（不落库）"
              extra={
                <span style={{ fontSize: 12, color: "var(--ant-color-text-secondary)" }}>
                  与 Chatchat / RAGFlow 类似：仅预览分块结果
                </span>
              }
            >
              <Space wrap align="start">
                <Upload
                  beforeUpload={() => false}
                  maxCount={1}
                  fileList={chunkLabFile}
                  onChange={(info) => setChunkLabFile(info.fileList.slice(-1))}
                >
                  <Button icon={<UploadOutlined />}>选择样例文件</Button>
                </Upload>
                <Input
                  type="number"
                  addonBefore="chunk_size"
                  style={{ width: 140 }}
                  value={chunkLabSize}
                  onChange={(e) => setChunkLabSize(Number(e.target.value) || 750)}
                />
                <Input
                  type="number"
                  addonBefore="overlap"
                  style={{ width: 140 }}
                  value={chunkLabOverlap}
                  onChange={(e) => setChunkLabOverlap(Number(e.target.value) || 0)}
                />
                <Checkbox checked={chunkLabSection} onChange={(e) => setChunkLabSection(e.target.checked)}>
                  章节优先切分
                </Checkbox>
                <Button type="primary" loading={chunkLabBusy} onClick={runChunkPreview}>
                  生成切块预览
                </Button>
              </Space>
              {chunkLabResult?.chunks?.length ? (
                <List
                  style={{ marginTop: 14 }}
                  size="small"
                  bordered
                  dataSource={chunkLabResult.chunks}
                  locale={{ emptyText: "" }}
                  renderItem={(c) => (
                    <List.Item>
                      <Space direction="vertical" style={{ width: "100%" }} size={4}>
                        <Space>
                          <Tag color="blue">#{c.index}</Tag>
                          <span style={{ fontSize: 12, color: "var(--ant-color-text-secondary)" }}>
                            长度 {c.char_len} 字符
                          </span>
                        </Space>
                        <pre className="chunk-preview-snippet">{c.preview}</pre>
                      </Space>
                    </List.Item>
                  )}
                />
              ) : null}
            </Card>
            <Card className="pro-card" title="知识库文档列表" extra={<Button type="primary" icon={<UploadOutlined />} onClick={openUploadModal}>导入新文档</Button>}>
              <Table
                rowKey="source"
                dataSource={docs}
                columns={docColumns}
                loading={docsLoading}
                pagination={{ pageSize: 8, showSizeChanger: false, hideOnSinglePage: true }}
                locale={{
                  emptyText: (
                    <Empty
                      image={Empty.PRESENTED_IMAGE_SIMPLE}
                      description={
                        <Space direction="vertical" size={2}>
                          <span>知识库中还没有文档</span>
                          <Typography.Text type="secondary" style={{ fontSize: 13 }}>
                            上传文件或调用入库接口后即可检索
                          </Typography.Text>
                        </Space>
                      }
                    >
                      <Button type="primary" icon={<CloudUploadOutlined />} onClick={openUploadModal}>
                        导入文档
                      </Button>
                    </Empty>
                  ),
                }}
              />
            </Card>
          </motion.div>
        ) : null}

        {page === "chat" ? (
          <motion.div
            key="chat"
            className="chat-pro-layout orion-page-motion"
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
          >
            <Row gutter={16}>
              <Col xs={24} lg={7}>
                <Card
                  className="pro-card"
                  title="会话列表"
                  extra={
                    <Space>
                      <Button type="primary" onClick={startNewSession}>
                        新会话
                      </Button>
                      <Button onClick={refreshSessions}>刷新</Button>
                    </Space>
                  }
                >
                  <Spin spinning={sessionsLoading} tip="加载会话…" className="orion-session-spin">
                    <List
                      size="small"
                      dataSource={sessions}
                      locale={{
                        emptyText: (
                          <Empty
                            image={Empty.PRESENTED_IMAGE_SIMPLE}
                            description="暂无会话，点击「新会话」开始"
                            imageStyle={{ height: 56 }}
                          />
                        ),
                      }}
                      renderItem={(s) => (
                        <List.Item
                          actions={[
                            <Button
                              danger
                              size="small"
                              className="session-delete-btn"
                              onClick={() => removeSession(s.session_id)}
                            >
                              删除
                            </Button>,
                          ]}
                          onClick={() => selectSession(s.session_id)}
                          className={s.session_id === sessionId ? "session-active" : ""}
                        >
                          <List.Item.Meta
                            title={s.preview || s.session_id}
                            description={
                              <span>
                                <span className="session-id-muted">{s.session_id}</span>
                                <span> · {s.turns} 轮</span>
                              </span>
                            }
                          />
                        </List.Item>
                      )}
                    />
                  </Spin>
                </Card>
              </Col>
              <Col xs={24} lg={17}>
                <Card
                  className="pro-card chat-card orion-chat-card-shell"
                  title={<Space><RobotOutlined />Orion 智能问答</Space>}
                  extra={<Badge status={loading ? "processing" : "default"} text={loading ? "生成中" : "空闲"} />}
                >
                  <div className="orion-chat-card-inner">
                  <div className="pro-messages">
                    {chatHistoryLoading ? (
                      <div className="orion-chat-history-skeleton">
                        <Skeleton active avatar={{ shape: "square", size: "small" }} paragraph={{ rows: 4 }} title={{ width: "42%" }} />
                        <Skeleton active paragraph={{ rows: 3 }} title={{ width: "55%" }} style={{ marginTop: 20 }} />
                      </div>
                    ) : null}
                    {!chatHistoryLoading && messagesData.length === 0 ? (
                      <Empty
                        className="orion-chat-empty"
                        image={Empty.PRESENTED_IMAGE_SIMPLE}
                        description={
                          <Space direction="vertical" size={6}>
                            <span>开始你的第一条提问</span>
                            <Typography.Text type="secondary" style={{ fontSize: 13 }}>
                              支持 RAG 流式、多 Agent 协同与工具式多轮检索
                            </Typography.Text>
                          </Space>
                        }
                      >
                        <Space wrap>
                          <Tag icon={<MessageOutlined />} color="processing">
                            流式问答
                          </Tag>
                          <Tag icon={<RobotOutlined />} color="blue">
                            多 Agent
                          </Tag>
                          <Tag icon={<InboxOutlined />} color="default">
                            工具检索
                          </Tag>
                        </Space>
                      </Empty>
                    ) : null}
                    {!chatHistoryLoading &&
                      messagesData.map((m, idx) => (
                      <motion.div
                        key={idx}
                        initial={{ opacity: 0, y: 10 }}
                        animate={{ opacity: 1, y: 0 }}
                        transition={{ duration: 0.25 }}
                        className={`msg-bubble ${m.role}`}
                      >
                        <b>{m.role === "user" ? "你" : "助手"}</b>
                        {m.role === "assistant" && Array.isArray(m.orionBubbles) && m.orionBubbles.length ? (
                          <div className="orion-team-strip">
                            {m.orionBubbles.map((b, bi) => {
                              const cn = (b.codename || "").trim().toLowerCase();
                              const tone =
                                cn === "harper"
                                  ? "harper"
                                  : cn === "benjamin"
                                    ? "benjamin"
                                    : cn === "lucas"
                                      ? "lucas"
                                      : "neutral";
                              return (
                                <div key={bi} className={`orion-agent-bubble orion-tone-${tone}`}>
                                  <div className="orion-agent-bubble-head">
                                    <span className="orion-agent-avatar">👤</span>
                                    <span className="orion-agent-name">
                                      {b.display_name || b.codename || "Agent"}
                                    </span>
                                    {b.role_label ? (
                                      <Tag color="default" className="orion-agent-role-tag">
                                        {b.role_label}
                                      </Tag>
                                    ) : null}
                                    {b.model ? (
                                      <Tag color="processing" className="orion-agent-model-tag">
                                        {b.model}
                                      </Tag>
                                    ) : null}
                                  </div>
                                  <pre className="orion-agent-body">{b.body}</pre>
                                </div>
                              );
                            })}
                          </div>
                        ) : null}
                        <div>{m.content}</div>
                        {m.role === "assistant" && m.reasoning ? (
                          <details className="reasoning-box">
                            <summary>
                              思考过程
                              {loading && idx === messagesData.length - 1 ? "（实时）" : ""}
                            </summary>
                            <div className="reasoning-text">{m.reasoning}</div>
                          </details>
                        ) : null}
                      </motion.div>
                    ))}
                  </div>
                  <div className="orion-chat-composer">
                  <Space direction="vertical" style={{ width: "100%" }} size="middle">
                    <Input
                      addonBefore="检索标签"
                      placeholder="留空=全库；与入库 source_tag 一致时填写以限定课程"
                      value={retrievalTagFilter}
                      onChange={(e) => setRetrievalTagFilter(e.target.value)}
                      allowClear
                    />
                    <Input.TextArea
                      className="pro-input-focus"
                      placeholder="输入问题..."
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      autoSize={{ minRows: 3, maxRows: 6 }}
                    />
                    <Upload
                      beforeUpload={() => false}
                      fileList={chatFileList}
                      maxCount={1}
                      onChange={(info) => {
                        const next = info.fileList.slice(-1);
                        const fileObj = next[0]?.originFileObj;
                        const ext = (fileObj?.name?.split(".").pop() || "").toLowerCase();
                        const ok = ["txt", "md", "csv", "json"].includes(ext);
                        if (next.length && !ok) {
                          msgApi.error("仅支持文本文件：txt / md / csv / json");
                          setChatFileList([]);
                          return;
                        }
                        setChatFileList(next);
                      }}
                    >
                      <Button icon={<UploadOutlined />}>上传文本文件（txt/md/csv/json）</Button>
                    </Upload>
                    <Space wrap>
                      <Button type="primary" onClick={askStream} disabled={!canSend}>RAG 流式问答</Button>
                      <Button onClick={solveByAgents} disabled={!canSend}>多 Agent 协同</Button>
                      <Button onClick={runToolRagAgent} disabled={!canSend} loading={toolRagBusy}>
                        工具式多轮检索
                      </Button>
                      {loading ? <Spin size="small" /> : null}
                    </Space>
                  </Space>
                  </div>
                  </div>
                </Card>
                <Card
                  className="pro-card agent-flow-card"
                  title="多 Agent 执行流程"
                  extra={
                    <Space>
                      <Select
                        className="workflow-picker"
                        size="small"
                        placeholder="选择已保存工作流"
                        value={selectedWorkflowName || undefined}
                        options={workflowOptions}
                        onChange={async (v) => {
                          setAgentFlowProgressCleared(true);
                          setSelectedWorkflowName(v);
                          await loadWorkflowByName(v);
                        }}
                        style={{ minWidth: 220 }}
                      />
                      <Button type="link" onClick={() => void refreshWorkflowList({ silent: false })}>刷新</Button>
                      <Button type="link" onClick={() => setFlowExpanded((v) => !v)}>
                        {flowExpanded ? <DownOutlined /> : <RightOutlined />}
                        查看流程详情
                      </Button>
                    </Space>
                  }
                >
                  {multiAgentRunActive ? (
                    <div className="agent-flow-track-scroll">
                      <div className="agent-flow-lanes">
                        {flowColumns.map((col, idx) => (
                          <div className="agent-flow-lane" key={`col-${idx}`}>
                            {col.map((node) => (
                              <div
                                key={node.id}
                                className={`agent-flow-node ${node.colorClass} ${stageByNodeId[node.id] || "pending"}`}
                              >
                                <div className="agent-flow-label">{node.label}</div>
                                {stageByNodeId[node.id] === "completed" ? (
                                  <CheckCircleFilled className="agent-flow-ok" />
                                ) : null}
                              </div>
                            ))}
                            {idx < flowColumns.length - 1 ? <div className="agent-flow-link-v2" /> : null}
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : (
                    <Typography.Text type="secondary" style={{ fontSize: 13, display: "block", padding: "4px 0 8px" }}>
                      发起「多 Agent 协同」后在此显示节点进度；空闲时不渲染流程图。
                    </Typography.Text>
                  )}
                  {flowExpanded ? (
                    <div className="agent-flow-detail">
                      <div>当前工作流：{selectedWorkflowName || "未选择（使用默认三节点）"}</div>
                      <div>监管调度：分解任务并分配执行路径</div>
                      <div>任务执行：调用检索与生成链路产出答案</div>
                      <div>结果校验：根据证据与规则做一致性核验</div>
                    </div>
                  ) : null}
                </Card>
                <Card
                  className="pro-card ref-sources-card"
                  title="参考依据"
                  extra={
                    <Tooltip title="来自知识库检索，按与问题的相关程度排序；展开可查看引用原文摘要。开启编号 Context 时模型可答「根据[1]…」。">
                      <span style={{ fontSize: 12, color: "var(--ant-color-text-secondary)" }}>说明</span>
                    </Tooltip>
                  }
                >
                  {retrievalMeta ? (
                    <Collapse
                      size="small"
                      className="ref-trace-collapse"
                      style={{ marginBottom: 12 }}
                      items={[
                        {
                          key: "trace",
                          label: (
                            <Space>
                              <span>检索追踪</span>
                              <Tag color="blue">{retrievalMeta.retrieve_rerank_ms ?? 0} ms</Tag>
                              {retrievalMeta.hybrid_used ? <Tag color="green">Hybrid</Tag> : <Tag>向量</Tag>}
                              {retrievalMeta.query_rewritten ? <Tag color="orange">已改写检索式</Tag> : null}
                            </Space>
                          ),
                          children: (
                            <pre className="retrieval-meta-pre">{JSON.stringify(retrievalMeta, null, 2)}</pre>
                          ),
                        },
                      ]}
                    />
                  ) : null}
                  {references.length === 0 ? (
                    <Empty
                      image={Empty.PRESENTED_IMAGE_SIMPLE}
                      description={
                        <Space direction="vertical" size={4}>
                          <span>暂无引用片段</span>
                          <Typography.Text type="secondary" style={{ fontSize: 13 }}>
                            本轮可能未走检索、知识库无匹配，或阈值过高
                          </Typography.Text>
                        </Space>
                      }
                    />
                  ) : (
                    <Collapse
                      size="small"
                      bordered={false}
                      className="ref-collapse"
                      items={references.map((r, i) => {
                        const rel = refRelevanceTag(r.score);
                        const title = refSourceTitle(r.metadata);
                        return {
                          key: String(r.id ?? `ref-${i}`),
                          label: (
                            <Space size="small" wrap>
                              {r.citation_index != null ? (
                                <Tag color="purple">[{r.citation_index}]</Tag>
                              ) : null}
                              <Tag color={rel.color}>{rel.text}</Tag>
                              <span style={{ fontWeight: 500 }}>{title}</span>
                            </Space>
                          ),
                          children: (
                            <div className="ref-panel-body">
                              <Descriptions
                                className="ref-meta-desc"
                                size="small"
                                column={2}
                                bordered
                                items={refMetadataItems(r)}
                              />
                              <div className="ref-snippet-label">片段正文（最多约 1200 字）</div>
                              <Paragraph
                                className="ref-snippet"
                                style={{ marginBottom: 0, whiteSpace: "pre-wrap", fontSize: 13, lineHeight: 1.65 }}
                              >
                                {(r.content || "").trim() || "（无正文）"}
                              </Paragraph>
                              <div className="ref-score-raw">
                                相关度分数（rerank/融合后）：<code>{Number(r.score).toFixed(4)}</code>
                              </div>
                            </div>
                          ),
                        };
                      })}
                    />
                  )}
                </Card>
              </Col>
            </Row>
          </motion.div>
        ) : null}
              </div>
            </Content>
          </Layout>
        </Layout>
      </div>

      <Modal
        title="导入新文档"
        open={uploadOpen}
        onCancel={closeUploadModal}
        width={560}
        destroyOnClose
        footer={
          <div className="orion-upload-modal-footer">
            <Button onClick={closeUploadModal}>取消</Button>
            <Space>
              {uploadStep > 0 ? (
                <Button onClick={() => setUploadStep(0)} disabled={uploading}>
                  上一步
                </Button>
              ) : null}
              {uploadStep === 0 ? (
                <Button type="primary" disabled={!fileList.length} onClick={() => setUploadStep(1)}>
                  下一步
                </Button>
              ) : (
                <Button type="primary" loading={uploading} disabled={!fileList.length} onClick={() => void uploadFromModal()}>
                  开始导入
                </Button>
              )}
            </Space>
          </div>
        }
      >
        <Space direction="vertical" size="large" style={{ width: "100%" }}>
          <Steps
            size="small"
            current={uploadStep}
            items={[
              { title: "选择文件", description: "拖拽或点击添加" },
              { title: "来源标签", description: "与检索 source_tag 对齐" },
            ]}
          />
          {uploadStep === 0 ? (
            <Upload.Dragger multiple beforeUpload={() => false} fileList={fileList} onChange={(info) => setFileList(info.fileList)}>
              <p className="ant-upload-drag-icon">
                <UploadOutlined />
              </p>
              <p className="orion-upload-dragger-title">将文件拖到此处，或点击选择</p>
              <p className="orion-upload-dragger-hint">支持知识库已注册的后缀；可一次选择多个文件</p>
            </Upload.Dragger>
          ) : (
            <Space direction="vertical" style={{ width: "100%" }} size="middle">
              <Input addonBefore="来源标签" value={sourceTag} onChange={(e) => setSourceTag(e.target.value)} placeholder="如 campus_policy" />
              <div className="orion-upload-summary">
                <Typography.Text strong>待导入 {fileList.length} 个文件</Typography.Text>
                <ul className="orion-upload-file-list">
                  {fileList.map((f, i) => (
                    <li key={f.uid || i}>{f.name || `文件 ${i + 1}`}</li>
                  ))}
                </ul>
              </div>
            </Space>
          )}
        </Space>
      </Modal>

      <Modal
        title={previewDoc?.name || "文档预览"}
        open={!!previewDoc}
        onCancel={() => setPreviewDoc(null)}
        footer={null}
        width={720}
      >
        {previewDoc ? (
          <Space direction="vertical" style={{ width: "100%" }} size="middle">
            <Descriptions size="small" bordered column={2}>
              <Descriptions.Item label="来源路径" span={2}>
                <span className="ref-mono ref-path-wrap">{previewDoc.source || "—"}</span>
              </Descriptions.Item>
              <Descriptions.Item label="source_tag">{previewDoc.source_tag || "—"}</Descriptions.Item>
              <Descriptions.Item label="导入时间">{previewDoc.imported_at || "—"}</Descriptions.Item>
              <Descriptions.Item label="大小">{fmtSize(previewDoc.size_bytes)}</Descriptions.Item>
              <Descriptions.Item label="状态">{previewDoc.status || "—"}</Descriptions.Item>
            </Descriptions>
            <div className="kb-preview-body">{previewDoc.preview || ""}</div>
          </Space>
        ) : null}
      </Modal>

      <Modal
        title="工具式多轮检索结果"
        open={toolRagOpen}
        onCancel={() => setToolRagOpen(false)}
        footer={null}
        width={760}
        className="orion-tool-rag-modal"
      >
        {toolRagResult ? (
          <Tabs
            className="orion-tool-rag-tabs"
            size="middle"
            items={[
              {
                key: "answer",
                label: "回答",
                children: (
                  <div className="orion-tool-rag-tab-pane">
                    <Paragraph style={{ marginBottom: 0, whiteSpace: "pre-wrap", lineHeight: 1.7 }}>
                      {toolRagResult.answer || "（无正文）"}
                    </Paragraph>
                  </div>
                ),
              },
              {
                key: "meta",
                label: "运行摘要",
                children: (
                  <div className="orion-tool-rag-tab-pane">
                    <Descriptions size="small" bordered column={2}>
                      <Descriptions.Item label="检索轮次">{toolRagResult.rounds_used}</Descriptions.Item>
                      <Descriptions.Item label="结束原因">{toolRagResult.stopped}</Descriptions.Item>
                    </Descriptions>
                    <Paragraph type="secondary" style={{ marginTop: 14, marginBottom: 0, fontSize: 13 }}>
                      多轮工具检索会在每轮根据模型输出解析检索式并拉取片段，直至达到轮次上限或模型不再发起检索。
                    </Paragraph>
                  </div>
                ),
              },
              {
                key: "trace",
                label: "工具轨迹",
                children: (
                  <div className="orion-tool-rag-tab-pane">
                    <pre className="retrieval-meta-pre orion-tool-rag-trace-pre">
                      {JSON.stringify(toolRagResult.tool_log || [], null, 2)}
                    </pre>
                  </div>
                ),
              },
            ]}
          />
        ) : null}
      </Modal>
    </ConfigProvider>
  );
}
