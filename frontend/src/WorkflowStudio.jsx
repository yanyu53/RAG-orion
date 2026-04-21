import { Suspense, lazy, useRef } from "react";
import {
  Badge,
  Button,
  ConfigProvider,
  Space,
  Spin,
  theme as antdTheme,
} from "antd";
import {
  DeleteOutlined,
  ClearOutlined,
  NodeIndexOutlined,
  PauseCircleOutlined,
  PlayCircleOutlined,
  PoweroffOutlined,
  SaveOutlined,
  FolderOpenOutlined,
} from "@ant-design/icons";

const InlineDagComposer = lazy(() => import("./InlineDagComposer"));

export default function WorkflowStudio({ isDarkTheme }) {
  const dagRef = useRef(null);

  return (
    <ConfigProvider
      theme={{
        algorithm: isDarkTheme ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
      }}
    >
      <div className={`workflow-theme-wrap ${isDarkTheme ? "dark" : "light"}`}>
        <div className="workflow-topbar">
          <Space>
            <Button icon={<PlayCircleOutlined />} type="primary" onClick={() => dagRef.current?.executeDag()}>启动</Button>
            <Button icon={<PauseCircleOutlined />} onClick={() => dagRef.current?.togglePause()}>暂停</Button>
            <Button icon={<PoweroffOutlined />} danger onClick={() => dagRef.current?.terminate()}>终止</Button>
            <Button icon={<SaveOutlined />} onClick={() => dagRef.current?.saveFlow()}>保存</Button>
            <Button icon={<FolderOpenOutlined />} onClick={() => dagRef.current?.loadFlow()}>加载</Button>
            <Button icon={<DeleteOutlined />} danger onClick={() => dagRef.current?.deleteSelected()}>删除选中</Button>
            <Button icon={<NodeIndexOutlined />} onClick={() => dagRef.current?.resetStatuses()}>重置状态</Button>
            <Button icon={<ClearOutlined />} onClick={() => dagRef.current?.clearFlow()}>清空画布</Button>
          </Space>
          <Space>
            <Badge status="processing" text="DAG 编排模式" />
          </Space>
        </div>

        <div className="workflow-layout">
          <main className="workflow-canvas-wrap">
            <Suspense
              fallback={
                <div className="workflow-canvas-loading">
                  <Spin size="large" tip="加载画布与节点编辑器…" />
                </div>
              }
            >
              <InlineDagComposer ref={dagRef} />
            </Suspense>
          </main>
        </div>
      </div>
    </ConfigProvider>
  );
}
