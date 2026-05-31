import type { Config } from "tailwindcss";

/**
 * Tailwind is wired to consume the design tokens declared in
 * app/globals.css via CSS custom properties. Components NEVER hardcode
 * a hex value; they always go through these named utilities, which in
 * turn read `var(--c-...)`. To change the theme, change globals.css.
 */
const config: Config = {
  darkMode: ["class", '[data-theme="dark"]'],
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./lib/**/*.{ts,tsx}",
  ],
  theme: {
    container: { center: true, padding: "1.5rem" },
    extend: {
      colors: {
        bg:             "var(--c-bg)",
        "bg-elev":      "var(--c-bg-elev)",
        surface:        "var(--c-surface)",
        "surface-2":    "var(--c-surface-2)",
        "surface-3":    "var(--c-surface-3)",
        border:         "var(--c-border)",
        "border-soft":  "var(--c-border-soft)",
        "border-strong":"var(--c-border-strong)",
        text: {
          1: "var(--c-text-1)",
          2: "var(--c-text-2)",
          3: "var(--c-text-3)",
          "on-brand": "var(--c-text-on-brand)",
        },
        brand: {
          50:  "var(--c-brand-50)",
          100: "var(--c-brand-100)",
          300: "var(--c-brand-300)",
          500: "var(--c-brand-500)",
          600: "var(--c-brand-600)",
          700: "var(--c-brand-700)",
          900: "var(--c-brand-900)",
        },
        accent: {
          500: "var(--c-accent-500)",
          700: "var(--c-accent-700)",
        },
        success: {
          50:  "var(--c-success-50)",
          500: "var(--c-success-500)",
          700: "var(--c-success-700)",
        },
        warning: {
          50:  "var(--c-warning-50)",
          500: "var(--c-warning-500)",
          700: "var(--c-warning-700)",
        },
        danger: {
          50:  "var(--c-error-50)",
          500: "var(--c-error-500)",
          700: "var(--c-error-700)",
        },
        info: {
          50:  "var(--c-info-50)",
          500: "var(--c-info-500)",
          700: "var(--c-info-700)",
        },
      },
      borderRadius: {
        sm: "6px",
        md: "10px",
        lg: "14px",
        xl: "20px",
        "2xl": "24px",
      },
      boxShadow: {
        // Soft 1-px ring used to separate a surface from the background
        // without committing to a full shadow. Pairs well with bg + border.
        ring: "var(--shadow-ring-soft)",
        e1:    "var(--shadow-1)",
        e2:    "var(--shadow-2)",
        e3:    "var(--shadow-3)",
        e4:    "var(--shadow-4)",
        brand: "var(--shadow-brand)",
        focus:
          "0 0 0 2px var(--c-bg), 0 0 0 4px var(--c-brand-500)",
        // Inset top-highlight that fakes a soft light source. Used on
        // KPI cards + the brand button so they look "lit from above".
        glow:
          "inset 0 1px 0 0 rgba(255,255,255,0.16), 0 1px 2px rgba(20,22,27,0.06)",
      },
      fontFamily: {
        sans: [
          "Inter",
          "-apple-system",
          "SF Pro Text",
          "Segoe UI",
          "sans-serif",
        ],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      fontSize: {
        meta:    ["13px", { lineHeight: "20px" }],
        body:    ["14px", { lineHeight: "22px" }],
        h3:      ["15px", { lineHeight: "22px",   fontWeight: "600", letterSpacing: "-0.005em" }],
        h2:      ["18px", { lineHeight: "26px",   fontWeight: "600", letterSpacing: "-0.010em" }],
        h1:      ["26px", { lineHeight: "34px",   fontWeight: "650", letterSpacing: "-0.018em" }],
        display: ["36px", { lineHeight: "44px",   fontWeight: "650", letterSpacing: "-0.022em" }],
        kpi:     ["28px", { lineHeight: "32px",   fontWeight: "650", letterSpacing: "-0.020em" }],
      },
      transitionTimingFunction: {
        out:    "cubic-bezier(0.2, 0, 0, 1)",
        spring: "cubic-bezier(0.34, 1.56, 0.64, 1)",
      },
      transitionDuration: {
        fast: "120ms",
        base: "180ms",
        slow: "260ms",
      },
    },
  },
  plugins: [],
};

export default config;
