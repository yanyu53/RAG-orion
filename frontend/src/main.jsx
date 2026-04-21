import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { ConfigProvider, theme as antdTheme } from "antd";
import App from "./App";
import "./styles.css";

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <BrowserRouter>
      <ConfigProvider
        theme={{
          algorithm: antdTheme.defaultAlgorithm,
          token: {
            borderRadius: 11,
            borderRadiusLG: 14,
            motionDurationFast: "0.18s",
            motionDurationMid: "0.26s",
            motionDurationSlow: "0.36s",
            motionEaseInOut: "cubic-bezier(0.22, 1, 0.36, 1)",
            controlHeight: 36,
            controlHeightLG: 40,
            fontFamily:
              'ui-sans-serif, system-ui, -apple-system, "Segoe UI", Inter, "PingFang SC", "Microsoft YaHei", sans-serif',
          },
        }}
      >
        <App />
      </ConfigProvider>
    </BrowserRouter>
  </React.StrictMode>
);
