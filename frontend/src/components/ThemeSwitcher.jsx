import { Button, Popover, Space } from "antd";
import { BgColorsOutlined, CheckCircleFilled } from "@ant-design/icons";
import { THEME_PRESETS } from "../theme/themes";

export default function ThemeSwitcher({ value, onChange }) {
  const content = (
    <div className="theme-switcher-panel">
      {THEME_PRESETS.map((item) => (
        <button
          type="button"
          key={item.key}
          className={`theme-card ${value === item.key ? "active" : ""}`}
          onClick={(e) => onChange?.(item.key, e)}
        >
          <div className="theme-preview">
            {item.colors.map((c, i) => (
              <span key={`${item.key}-${i}`} style={{ background: c }} />
            ))}
          </div>
          <Space size={6} className="theme-card-title">
            <span>{item.name}</span>
            {value === item.key ? <CheckCircleFilled className="theme-check" /> : null}
          </Space>
        </button>
      ))}
    </div>
  );

  return (
    <Popover trigger="click" placement="bottomRight" content={content}>
      <Button icon={<BgColorsOutlined />}>主题</Button>
    </Popover>
  );
}
