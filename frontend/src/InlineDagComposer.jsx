import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import {
  addEdge,
  Background,
  Controls,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  useEdgesState,
  useNodesState,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Badge, Card, Form, Input, Modal, Select, Space, Tag, message } from "antd";
import {
  ApartmentOutlined,
  FlagOutlined,
  StopOutlined,
  CheckCircleOutlined,
  SafetyCertificateOutlined,
  SelectOutlined,
} from "@ant-design/icons";

const DAG_KEY = "inline_dag_workflow_v1";
const DAG_LIBRARY_KEY = "inline_dag_workflow_library_v1";
const API_BASE = "http://127.0.0.1:8090";

const ROLE_META = {
  start: { label: "任务开始", color: "purple", icon: <FlagOutlined /> },
  supervisor: { label: "监管 Agent", color: "blue", icon: <SafetyCertificateOutlined /> },
  executor: { label: "执行 Agent", color: "green", icon: <ApartmentOutlined /> },
  checker: { label: "校验 Agent", color: "orange", icon: <SelectOutlined /> },
  end: { label: "任务结束", color: "red", icon: <StopOutlined /> },
};

const STATUS_META = {
  pending: { cls: "pending", text: "未执行" },
  running: { cls: "running", text: "执行中" },
  completed: { cls: "completed", text: "已完成" },
  failed: { cls: "failed", text: "异常" },
};

const ROLE_OPTIONS = [
  { value: "start", label: "任务开始" },
  { value: "supervisor", label: "监管 Agent" },
  { value: "executor", label: "执行 Agent" },
  { value: "checker", label: "校验 Agent" },
  { value: "end", label: "任务结束" },
];

/** 与后端 agent_orchestrator 校验节点 trigger 取值一致 */
const CHECKER_TRIGGER_OPTIONS = [
  { value: "lenient", label: "lenient · 有知识库命中或上游有足够输出（推荐，少误杀）" },
  { value: "refs", label: "refs · 仅要求至少一条知识库命中（不调 LLM）" },
  { value: "noop", label: "noop · 跳过校验，始终通过" },
  { value: "strict", label: "strict · 必须命中知识库（与 refs 类似，语义偏严）" },
  { value: "always", label: "always · 用 LLM 判定（提示已放宽，仍可能 FAIL）" },
];

function DagNode({ data }) {
  const role = ROLE_META[data.role] || ROLE_META.executor;
  const status = STATUS_META[data.status] || STATUS_META.pending;
  return (
    <div
      className={`dag-node ${status.cls} role-${data.role}`}
      title={`任务: ${data.task || "未填写"}\n触发: ${data.trigger || "always"}\n规则: ${data.ioRule || "input: context; output: result"}`}
    >
      {data.role !== "start" ? <Handle type="target" position={Position.Left} /> : null}
      <div className="dag-node-title">
        <span>{role.icon}</span>
        <b>{data.label}</b>
      </div>
      {data.role !== "start" && data.role !== "end" ? (
        <div className="dag-node-desc">{data.task || "填写任务说明"}</div>
      ) : null}
      <div className="dag-node-meta">
        <Tag color={role.color}>{role.label}</Tag>
        <Badge
          status={data.status === "running" ? "processing" : data.status === "completed" ? "success" : "default"}
          text={status.text}
        />
        {data.status === "completed" ? <CheckCircleOutlined className="dag-ok" /> : null}
      </div>
      {data.role !== "end" ? <Handle type="source" position={Position.Right} /> : null}
    </div>
  );
}

const nodeTypes = { dagNode: DagNode };

/** 后端存的是扁平节点；React Flow 需要 type + position + data */
function computeAutoLayoutPositions(flatNodes, edgeList) {
  const ids = flatNodes.map((n) => String(n.id));
  const inDegree = Object.fromEntries(ids.map((id) => [id, 0]));
  const children = Object.fromEntries(ids.map((id) => [id, []]));
  for (const e of edgeList || []) {
    const s = String(e.source);
    const t = String(e.target);
    if (inDegree[t] != null) inDegree[t] += 1;
    if (children[s]) children[s].push(t);
  }
  let queue = ids.filter((id) => inDegree[id] === 0);
  if (!queue.length && ids.length) queue = [ids[0]];
  const levelMap = {};
  const visited = new Set();
  let level = 0;
  const maxIter = ids.length + (edgeList?.length || 0) + 8;
  let iter = 0;
  while (queue.length && iter < maxIter) {
    iter += 1;
    const next = [];
    const round = [...queue];
    queue = [];
    let sawNew = false;
    for (const id of round) {
      if (visited.has(id)) continue;
      visited.add(id);
      sawNew = true;
      levelMap[id] = level;
      for (const t of children[id] || []) {
        if (!visited.has(t)) next.push(t);
      }
    }
    if (!sawNew) break;
    queue = next;
    level += 1;
    if (!queue.length && visited.size < ids.length) {
      const rest = ids.filter((id) => !visited.has(id));
      if (rest.length) queue = rest.slice(0, 1);
    }
  }
  for (const id of ids) {
    if (levelMap[id] == null) levelMap[id] = 0;
  }
  const byLevel = {};
  for (const id of ids) {
    const L = levelMap[id];
    if (!byLevel[L]) byLevel[L] = [];
    byLevel[L].push(id);
  }
  const pos = {};
  Object.keys(byLevel)
    .map(Number)
    .sort((a, b) => a - b)
    .forEach((L) => {
      byLevel[L].forEach((id, row) => {
        pos[id] = { x: L * 280, y: row * 120 };
      });
    });
  return pos;
}

function isReactFlowNode(n) {
  return (
    n &&
    typeof n === "object" &&
    n.data &&
    typeof n.data === "object" &&
    typeof n.data.role === "string" &&
    n.position &&
    typeof n.position.x === "number" &&
    typeof n.position.y === "number"
  );
}

function normalizeWorkflowForCanvas(rawNodes, rawEdges) {
  const nArr = Array.isArray(rawNodes) ? rawNodes : [];
  const eArr = Array.isArray(rawEdges) ? rawEdges : [];
  const simpleEdges = eArr.map((e) => ({ source: String(e.source), target: String(e.target) }));

  const needsFlatMap = nArr.length > 0 && !isReactFlowNode(nArr[0]);

  let nodes;
  if (!needsFlatMap) {
    nodes = nArr.map((n, i) => {
      const px = n.position?.x;
      const py = n.position?.y;
      return {
        ...n,
        id: String(n.id),
        type: n.type || "dagNode",
        position:
          typeof px === "number" && typeof py === "number"
            ? { x: px, y: py }
            : { x: (i % 4) * 280, y: Math.floor(i / 4) * 120 },
        data: {
          role: n.data?.role || "executor",
          label: n.data?.label || "",
          task: n.data?.task ?? "",
          trigger: n.data?.trigger || "always",
          ioRule: n.data?.ioRule || "input: context; output: result",
          injectPrompt: n.data?.injectPrompt ?? n.data?.inject_prompt ?? "",
          boundaryPrompt: n.data?.boundaryPrompt ?? n.data?.boundary_prompt ?? "",
          orionOutputContract:
            n.data?.orionOutputContract ??
            n.data?.orion_output_contract ??
            n.data?.grokOutputContract ??
            n.data?.grok_output_contract ??
            "",
          status: n.data?.status || "pending",
        },
      };
    });
  } else {
    const autoPos = computeAutoLayoutPositions(nArr, simpleEdges);
    nodes = nArr.map((n) => {
      const id = String(n.id);
      const px = n.position_x ?? n.position?.x;
      const py = n.position_y ?? n.position?.y;
      const fallback = autoPos[id] || { x: 0, y: 0 };
      return {
        id,
        type: "dagNode",
        position:
          typeof px === "number" && typeof py === "number" ? { x: px, y: py } : fallback,
        data: {
          role: n.role || "executor",
          label: n.label || "",
          task: n.task ?? "",
          trigger: n.trigger || "always",
          ioRule: n.io_rule || n.ioRule || "input: context; output: result",
          injectPrompt: n.inject_prompt || n.injectPrompt || "",
          boundaryPrompt: n.boundary_prompt || n.boundaryPrompt || "",
          orionOutputContract:
            n.orion_output_contract ||
            n.orionOutputContract ||
            n.grok_output_contract ||
            n.grokOutputContract ||
            "",
          status: "pending",
        },
      };
    });
  }

  const edges = eArr.map((e, i) => ({
    id: e.id || `e-${e.source}-${e.target}-${i}`,
    source: String(e.source),
    target: String(e.target),
    animated: true,
    className: "dag-edge",
    markerEnd: e.markerEnd || { type: "arrowclosed" },
  }));

  return { nodes, edges };
}

function createDagNode(role, x, y) {
  const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  return {
    id,
    type: "dagNode",
    position: { x, y },
    data: {
      role,
      label: ROLE_META[role]?.label || "执行 Agent",
      status: "pending",
      task: role === "start" ? "流程触发入口" : role === "end" ? "流程结束出口" : "填写任务说明",
      trigger: role === "checker" ? "lenient" : "always",
      ioRule: "input: context; output: result",
      injectPrompt: "",
      boundaryPrompt: "",
      orionOutputContract: "",
    },
  };
}

const InlineDagComposer = forwardRef(function InlineDagComposer(props, ref) {
  const [msgApi, msgCtx] = message.useMessage();
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [running, setRunning] = useState(false);
  const [selectedNodeIds, setSelectedNodeIds] = useState([]);
  const [workflowName, setWorkflowName] = useState("默认工作流");
  const [savedItems, setSavedItems] = useState([]);
  const [editorOpen, setEditorOpen] = useState(false);
  const [editingNodeId, setEditingNodeId] = useState("");
  const [form] = Form.useForm();
  const editorRole = Form.useWatch("role", form);
  const rfRef = useRef(null);
  const pauseRef = useRef(false);
  const stopRef = useRef(false);

  const normalizeSavedItems = useCallback((list) => {
    if (!Array.isArray(list)) return [];
    return list.map((x, idx) => ({
      id: x.id || x.name || `local-${idx}`,
      name: x.name || `工作流-${idx + 1}`,
      nodeCount: typeof x.nodeCount === "number" ? x.nodeCount : (x.nodes || []).length,
      edgeCount: typeof x.edgeCount === "number" ? x.edgeCount : (x.edges || []).length,
      updatedAt: x.updatedAt || "",
      nodes: x.nodes || [],
      edges: x.edges || [],
    }));
  }, []);

  const persistSavedItems = useCallback(
    (list) => {
      const normalized = normalizeSavedItems(list);
      setSavedItems(normalized);
      localStorage.setItem(DAG_LIBRARY_KEY, JSON.stringify(normalized));
    },
    [normalizeSavedItems]
  );

  const refreshSavedList = useCallback(async () => {
    try {
      const resp = await fetch(`${API_BASE}/workflow/list`);
      if (!resp.ok) throw new Error("network");
      const data = await resp.json();
      const mapped = (data.items || []).map((item) => ({
        id: item.name,
        name: item.name,
        nodeCount: item.node_count || 0,
        edgeCount: item.edge_count || 0,
        updatedAt: item.updated_at || "",
      }));
      persistSavedItems(mapped);
      return;
    } catch {
      // fallback to local cache
    }

    const raw = localStorage.getItem(DAG_LIBRARY_KEY);
    if (!raw) return;
    try {
      persistSavedItems(JSON.parse(raw));
    } catch {
      // ignore malformed local storage content
    }
  }, [persistSavedItems]);

  useEffect(() => {
    refreshSavedList();
  }, [refreshSavedList]);

  const onConnect = useCallback(
    (params) =>
      setEdges((eds) =>
        addEdge(
          { ...params, animated: true, className: "dag-edge", markerEnd: { type: "arrowclosed" } },
          eds
        )
      ),
    [setEdges]
  );

  const resetStatuses = useCallback(() => {
    setNodes((prev) =>
      prev.map((n) => ({
        ...n,
        data: { ...n.data, status: "pending" },
      }))
    );
  }, [setNodes]);

  const saveFlow = async () => {
    const payload = { nodes, edges };
    localStorage.setItem(DAG_KEY, JSON.stringify(payload));
    const normalizedName = (workflowName || "").trim() || `工作流-${new Date().toLocaleTimeString()}`;
    setWorkflowName(normalizedName);
    try {
      const resp = await fetch(`${API_BASE}/workflow/save`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: normalizedName,
          nodes: (nodes || []).map((n) => ({
            id: n.id,
            role: n.data?.role || "executor",
            label: n.data?.label || "",
            task: n.data?.task || "",
            trigger: n.data?.trigger || "always",
            io_rule: n.data?.ioRule || "",
            inject_prompt: n.data?.injectPrompt || "",
            boundary_prompt: n.data?.boundaryPrompt || "",
            orion_output_contract:
              n.data?.orionOutputContract || n.data?.grokOutputContract || "",
            position_x: typeof n.position?.x === "number" ? n.position.x : null,
            position_y: typeof n.position?.y === "number" ? n.position.y : null,
          })),
          edges: (edges || []).map((e) => ({ source: e.source, target: e.target })),
        }),
      });
      if (!resp.ok) throw new Error("save failed");
      await refreshSavedList();
      msgApi.success("工作流已保存到后端");
      return;
    } catch {
      const next = [...savedItems];
      const idx = next.findIndex((x) => x.name === normalizedName);
      const item = {
        id: idx >= 0 ? next[idx].id : `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        name: normalizedName,
        nodeCount: nodes.length,
        edgeCount: edges.length,
        updatedAt: new Date().toISOString(),
        nodes,
        edges,
      };
      if (idx >= 0) next[idx] = item;
      else next.unshift(item);
      persistSavedItems(next.slice(0, 30));
      msgApi.warning("后端不可用，已保存到本地");
    }
  };

  const loadFlow = async () => {
    if (savedItems.length) {
      const byName = savedItems.find((x) => x.name === workflowName);
      const item = byName || savedItems[0];
      await loadFlowById(item.id);
      return;
    }

    const raw = localStorage.getItem(DAG_KEY);
    if (raw) {
      try {
        const parsed = JSON.parse(raw);
        const { nodes: nn, edges: ee } = normalizeWorkflowForCanvas(parsed.nodes, parsed.edges);
        setNodes(nn);
        setEdges(ee);
        msgApi.success("已加载默认工作流");
        return;
      } catch {
        msgApi.error("工作流加载失败");
        return;
      }
    }
    msgApi.info("暂无已保存工作流");
  };

  const loadFlowById = async (id) => {
    const item = savedItems.find((x) => x.id === id);
    if (!item) return;
    try {
      const resp = await fetch(`${API_BASE}/workflow/load?name=${encodeURIComponent(item.name)}`);
      if (!resp.ok) throw new Error("load failed");
      const data = await resp.json();
      if (!data.ok || !data.workflow) throw new Error("not found");
      const { nodes: nn, edges: ee } = normalizeWorkflowForCanvas(
        data.workflow.nodes,
        data.workflow.edges
      );
      setNodes(nn);
      setEdges(ee);
      setWorkflowName(data.workflow.name || item.name || "默认工作流");
      msgApi.success(`已加载：${data.workflow.name || item.name || "默认工作流"}`);
      return;
    } catch {
      const { nodes: nn, edges: ee } = normalizeWorkflowForCanvas(item.nodes, item.edges);
      setNodes(nn);
      setEdges(ee);
      setWorkflowName(item.name || "默认工作流");
      msgApi.info(`已从本地加载：${item.name || "默认工作流"}`);
    }
  };

  const deleteFlowById = async (id) => {
    const item = savedItems.find((x) => x.id === id);
    if (!item) return;
    try {
      const resp = await fetch(`${API_BASE}/workflow/delete?name=${encodeURIComponent(item.name)}`, {
        method: "DELETE",
      });
      if (!resp.ok) throw new Error("delete failed");
      await refreshSavedList();
      msgApi.success("已从后端删除工作流");
      return;
    } catch {
      const next = savedItems.filter((x) => x.id !== id);
      persistSavedItems(next);
      msgApi.warning("后端不可用，已删除本地工作流");
    }
  };

  const clearFlow = () => {
    setNodes([]);
    setEdges([]);
    msgApi.success("画布已清空");
  };

  const deleteSelected = () => {
    if (!selectedNodeIds.length) {
      msgApi.info("请先选中要删除的节点");
      return;
    }
    setNodes((prev) => prev.filter((n) => !selectedNodeIds.includes(n.id)));
    setEdges((prev) =>
      prev.filter((e) => !selectedNodeIds.includes(e.source) && !selectedNodeIds.includes(e.target))
    );
    setSelectedNodeIds([]);
    msgApi.success("已删除选中节点");
  };

  const onDragStartPalette = (event, role) => {
    event.dataTransfer.setData("application/dag-role", role);
    event.dataTransfer.effectAllowed = "move";
  };

  const onDragOverPane = useCallback((event) => {
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
  }, []);

  const onDropPane = useCallback(
    (event) => {
      event.preventDefault();
      const role = event.dataTransfer.getData("application/dag-role");
      if (!role || !rfRef.current) return;
      const pos = rfRef.current.screenToFlowPosition({
        x: event.clientX,
        y: event.clientY,
      });
      const node = createDagNode(role, pos.x, pos.y);
      setNodes((prev) => [...prev, node]);
    },
    [setNodes]
  );

  const openEditorByNode = useCallback(
    (node) => {
      if (!node) return;
      setEditingNodeId(node.id);
      form.setFieldsValue({
        label: node.data?.label || "",
        role: node.data?.role || "executor",
        task: node.data?.task || "",
        trigger: node.data?.trigger || "always",
        ioRule: node.data?.ioRule || "input: context; output: result",
        injectPrompt: node.data?.injectPrompt || "",
        boundaryPrompt: node.data?.boundaryPrompt || "",
        orionOutputContract:
          node.data?.orionOutputContract || node.data?.grokOutputContract || "",
      });
      setEditorOpen(true);
    },
    [form]
  );

  const saveEditor = async () => {
    const values = await form.validateFields();
    const trigger =
      values.trigger ??
      (values.role === "checker" ? "lenient" : "always");
    setNodes((prev) =>
      prev.map((n) =>
        n.id === editingNodeId
          ? {
              ...n,
              data: {
                ...n.data,
                label: values.label,
                role: values.role,
                task: values.task,
                trigger,
                ioRule: values.ioRule,
                injectPrompt: values.injectPrompt || "",
                boundaryPrompt: values.boundaryPrompt || "",
                orionOutputContract: values.orionOutputContract || "",
              },
            }
          : n
      )
    );
    setEditorOpen(false);
    setEditingNodeId("");
    msgApi.success("节点配置已更新");
  };

  const executeDag = async () => {
    if (running || !nodes.length) return;
    setRunning(true);
    pauseRef.current = false;
    stopRef.current = false;
    resetStatuses();
    const inDegree = {};
    const nextMap = {};
    nodes.forEach((n) => {
      inDegree[n.id] = 0;
      nextMap[n.id] = [];
    });
    edges.forEach((e) => {
      if (!inDegree[e.target] && inDegree[e.target] !== 0) inDegree[e.target] = 0;
      inDegree[e.target] += 1;
      if (!nextMap[e.source]) nextMap[e.source] = [];
      nextMap[e.source].push(e.target);
    });

    let current = Object.keys(inDegree).filter((id) => inDegree[id] === 0);
    const safeGuard = nodes.length + 3;
    let step = 0;
    while (current.length && step < safeGuard) {
      if (stopRef.current) break;
      while (pauseRef.current && !stopRef.current) {
        await new Promise((r) => setTimeout(r, 120));
      }
      if (stopRef.current) break;
      step += 1;
      setNodes((prev) =>
        prev.map((n) => (current.includes(n.id) ? { ...n, data: { ...n.data, status: "running" } } : n))
      );
      await new Promise((r) => setTimeout(r, 700));
      setNodes((prev) =>
        prev.map((n) => (current.includes(n.id) ? { ...n, data: { ...n.data, status: "completed" } } : n))
      );

      const nextRoundSet = new Set();
      current.forEach((id) => {
        (nextMap[id] || []).forEach((to) => {
          inDegree[to] -= 1;
          if (inDegree[to] === 0) nextRoundSet.add(to);
        });
      });
      current = Array.from(nextRoundSet);
    }
    setRunning(false);
    if (stopRef.current) {
      msgApi.warning("DAG 执行已终止");
    } else {
      msgApi.success("DAG 执行完成");
    }
  };

  const togglePause = () => {
    if (!running) return;
    pauseRef.current = !pauseRef.current;
    msgApi.info(pauseRef.current ? "DAG 已暂停" : "DAG 已继续");
  };

  const terminate = () => {
    stopRef.current = true;
    pauseRef.current = false;
    resetStatuses();
  };

  useImperativeHandle(ref, () => ({
    executeDag,
    togglePause,
    terminate,
    saveFlow,
    loadFlow,
    clearFlow,
    resetStatuses,
    deleteSelected,
  }));

  const flowSummary = useMemo(
    () => `节点 ${nodes.length} / 连线 ${edges.length}`,
    [nodes.length, edges.length]
  );

  return (
    <div className="dag-page-shell">
      {msgCtx}
      <div className="inline-dag-shell full-height">
        <div className="inline-dag-toolbar">
          <Badge status={running ? "processing" : "default"} text={running ? "执行中" : flowSummary} />
        </div>
        <div className="dag-main-layout">
          <aside className="dag-palette-fixed">
            <div className="dag-palette-title">Agent 原子组件库</div>
            <Space direction="vertical" style={{ width: "100%" }}>
              {Object.entries(ROLE_META).map(([key, meta]) => (
                <Card
                  key={key}
                  size="small"
                  className="dag-palette-item"
                  draggable
                  onDragStart={(e) => onDragStartPalette(e, key)}
                >
                  <Space>
                    {meta.icon}
                    <span>{meta.label}</span>
                  </Space>
                </Card>
              ))}
            </Space>
            <div className="dag-palette-title" style={{ marginTop: 14 }}>已保存工作流</div>
            <Input
              size="small"
              placeholder="工作流名称（保存时使用）"
              value={workflowName}
              onChange={(e) => setWorkflowName(e.target.value)}
              style={{ marginBottom: 8 }}
            />
            <div className="saved-flow-list">
              {savedItems.length === 0 ? (
                <div className="saved-flow-empty">暂无已保存工作流</div>
              ) : (
                savedItems.map((item) => (
                  <div className="saved-flow-item" key={item.id}>
                    <div className="saved-flow-name" title={item.name}>{item.name}</div>
                    <div className="saved-flow-meta">节点 {item.nodeCount || 0} / 连线 {item.edgeCount || 0}</div>
                    <Space size={4}>
                      <button type="button" className="saved-flow-link-btn" onClick={() => loadFlowById(item.id)}>
                        加载
                      </button>
                      <button
                        type="button"
                        className="saved-flow-link-btn danger"
                        onClick={() => deleteFlowById(item.id)}
                      >
                        删除
                      </button>
                    </Space>
                  </div>
                ))
              )}
            </div>
          </aside>
          <div className="inline-dag-canvas full-height">
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              onInit={(inst) => (rfRef.current = inst)}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onNodeContextMenu={(event, node) => {
                event.preventDefault();
                openEditorByNode(node);
              }}
              onConnect={onConnect}
              onDragOver={onDragOverPane}
              onDrop={onDropPane}
              onSelectionChange={({ nodes: selected }) => setSelectedNodeIds((selected || []).map((n) => n.id))}
              fitView
              snapToGrid
              snapGrid={[16, 16]}
              panOnDrag
              panOnScroll
              nodesDraggable
              elementsSelectable
            >
              <MiniMap />
              <Controls />
              <Background />
            </ReactFlow>
          </div>
        </div>
      </div>
      <Modal
        title="编辑 Agent 节点"
        open={editorOpen}
        onOk={saveEditor}
        onCancel={() => setEditorOpen(false)}
        okText="保存"
        cancelText="取消"
      >
        <Form form={form} layout="vertical">
          <Form.Item label="节点名称" name="label" rules={[{ required: true, message: "请输入节点名称" }]}>
            <Input />
          </Form.Item>
          <Form.Item label="节点类型" name="role" rules={[{ required: true, message: "请选择节点类型" }]}>
            <Select options={ROLE_OPTIONS} />
          </Form.Item>
          <Form.Item label="执行任务" name="task" rules={[{ required: true, message: "请输入执行任务" }]}>
            <Input.TextArea rows={3} />
          </Form.Item>
          {editorRole === "supervisor" ? (
            <Form.Item
              label="监管角色边界（Orion 监管气泡）"
              name="boundaryPrompt"
              tooltip="Orion 模式下 Harper 用；留空不加。交接口径放此处，勿写死业务到代码。"
            >
              <Input.TextArea
                rows={5}
                placeholder="示例：书面交接目标与要点；禁代替下游给分、禁编造分数。"
              />
            </Form.Item>
          ) : null}
          {editorRole === "executor" || editorRole === "checker" ? (
            <Form.Item
              label="输出与格式要求（Orion 执行/校验）"
              name="orionOutputContract"
              tooltip="Orion 模式下写入本节点「输出与格式要求」；列定义、极简表等放此处。多执行节点时后续可见前面累计输出。"
            >
              <Input.TextArea
                rows={4}
                placeholder="示例：|题号|对错|得分|，格内从简勿抄题干；续写后勿重复整块表。"
              />
            </Form.Item>
          ) : null}
          {editorRole === "checker" ? (
            <Form.Item
              label="校验策略（触发条件）"
              name="trigger"
              tooltip="建议 lenient：有检索或上游输出够长即过，减少误杀。"
            >
              <Select
                showSearch
                optionFilterProp="label"
                options={CHECKER_TRIGGER_OPTIONS}
                allowClear
                placeholder="不选则保存为 lenient"
              />
            </Form.Item>
          ) : (
            <Form.Item label="触发条件" name="trigger">
              <Input placeholder="例如 always" />
            </Form.Item>
          )}
          <Form.Item label="输入输出规则" name="ioRule">
            <Input.TextArea rows={3} />
          </Form.Item>
          <Form.Item
            label="注入提示词（追加到该角色系统指令后）"
            name="injectPrompt"
            tooltip="追加在系统侧：可选 .env 角色前缀之后、节点任务与上下文之前；职责与输出格式请在本节点「执行任务」中写清。"
          >
            <Input.TextArea rows={5} placeholder="例如：满分 50；空白卷记 0 分并列入异常卷…" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
});

export default InlineDagComposer;

