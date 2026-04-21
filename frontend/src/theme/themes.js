export const THEME_STORAGE_KEY = "orion-theme-key";

export const THEME_PRESETS = [
  {
    key: "light",
    name: "Light",
    dark: false,
    colors: ["#ffffff", "#f5f8ff"],
    vars: {
      "--theme-color": "#5D87FF",
      "--color-primary": "#5D87FF",
      "--color-success": "#22c55e",
      "--color-danger": "#ef4444",
      "--color-bg": "#f5f8ff",
      "--color-bg-elevated": "#ffffff",
      "--color-text": "#1f2937",
      "--color-text-secondary": "#64748b",
      "--color-border": "#dbe2ef",
      "--color-grid": "rgba(93,135,255,0.16)",
      "--box-shadow":
        "0 0 0 1px rgba(15, 23, 42, 0.04), 0 2px 4px -1px rgba(15, 23, 42, 0.04), 0 20px 44px -18px rgba(15, 23, 42, 0.12)",
      "--border-radius": "14px",
      "--transition-timing-function": "cubic-bezier(0.2, 0.65, 0.3, 0.9)"
    }
  },
  {
    key: "dark",
    name: "Dark",
    dark: true,
    colors: ["#111827", "#0f172a"],
    vars: {
      "--theme-color": "#5D87FF",
      "--color-primary": "#5D87FF",
      "--color-success": "#34d399",
      "--color-danger": "#f87171",
      "--color-bg": "#0f172a",
      "--color-bg-elevated": "#111827",
      "--color-text": "#e5e7eb",
      "--color-text-secondary": "#94a3b8",
      "--color-border": "#243045",
      "--color-grid": "rgba(93,135,255,0.24)",
      "--box-shadow":
        "0 0 0 1px rgba(255, 255, 255, 0.06), 0 2px 8px -2px rgba(0, 0, 0, 0.45), 0 24px 48px -16px rgba(0, 0, 0, 0.55)",
      "--border-radius": "14px",
      "--transition-timing-function": "cubic-bezier(0.2, 0.65, 0.3, 0.9)"
    }
  },
  {
    key: "tech-blue",
    name: "Tech Blue",
    dark: true,
    colors: ["#08142a", "#0b1f45"],
    vars: {
      "--theme-color": "#1D84FF",
      "--color-primary": "#1D84FF",
      "--color-success": "#38C0FC",
      "--color-danger": "#f97316",
      "--color-bg": "#08142a",
      "--color-bg-elevated": "#0b1f45",
      "--color-text": "#dbeafe",
      "--color-text-secondary": "#93c5fd",
      "--color-border": "#1e3a8a",
      "--color-grid": "rgba(29,132,255,0.24)",
      "--box-shadow":
        "0 0 0 1px rgba(59, 130, 246, 0.12), 0 2px 10px -2px rgba(0, 0, 0, 0.5), 0 28px 56px -14px rgba(4, 23, 63, 0.55)",
      "--border-radius": "14px",
      "--transition-timing-function": "cubic-bezier(0.2, 0.65, 0.3, 0.9)"
    }
  },
  {
    key: "night-green",
    name: "Night Green",
    dark: true,
    colors: ["#071b16", "#0d2b23"],
    vars: {
      "--theme-color": "#22c55e",
      "--color-primary": "#22c55e",
      "--color-success": "#34d399",
      "--color-danger": "#f87171",
      "--color-bg": "#071b16",
      "--color-bg-elevated": "#0d2b23",
      "--color-text": "#d1fae5",
      "--color-text-secondary": "#86efac",
      "--color-border": "#14532d",
      "--color-grid": "rgba(34,197,94,0.20)",
      "--box-shadow":
        "0 0 0 1px rgba(52, 211, 153, 0.1), 0 2px 10px -2px rgba(0, 0, 0, 0.45), 0 28px 52px -14px rgba(3, 23, 15, 0.5)",
      "--border-radius": "14px",
      "--transition-timing-function": "cubic-bezier(0.2, 0.65, 0.3, 0.9)"
    }
  },
  {
    key: "minimal-white",
    name: "Minimal White",
    dark: false,
    colors: ["#ffffff", "#fafafa"],
    vars: {
      "--theme-color": "#111827",
      "--color-primary": "#111827",
      "--color-success": "#16a34a",
      "--color-danger": "#dc2626",
      "--color-bg": "#fafafa",
      "--color-bg-elevated": "#ffffff",
      "--color-text": "#111827",
      "--color-text-secondary": "#6b7280",
      "--color-border": "#e5e7eb",
      "--color-grid": "rgba(17,24,39,0.12)",
      "--box-shadow":
        "0 0 0 1px rgba(15, 23, 42, 0.06), 0 1px 2px rgba(15, 23, 42, 0.04), 0 16px 40px -20px rgba(15, 23, 42, 0.08)",
      "--border-radius": "12px",
      "--transition-timing-function": "cubic-bezier(0.2, 0.65, 0.3, 0.9)"
    }
  }
];

export function getThemePreset(themeKey) {
  return THEME_PRESETS.find((t) => t.key === themeKey) || THEME_PRESETS[0];
}

export function getStoredThemeConfig() {
  const raw = localStorage.getItem(THEME_STORAGE_KEY);
  return getThemePreset(raw || "light").key;
}

export function applyThemeConfig(themeKey) {
  const preset = getThemePreset(themeKey);
  const root = document.documentElement;
  root.setAttribute("data-theme-mode", preset.key);
  root.classList.toggle("dark", preset.dark);
  Object.entries(preset.vars).forEach(([k, v]) => root.style.setProperty(k, v));
  localStorage.setItem(THEME_STORAGE_KEY, preset.key);
  return { isDark: preset.dark, mode: preset.key, accent: preset.vars["--color-primary"] };
}
