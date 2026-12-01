import type { Config } from "tailwindcss";

// Colours are CSS variables (see globals.css) so light/dark share one set of semantic names.
const v = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

const config: Config = {
  darkMode: "class",
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-sans)", "Segoe UI", "Nirmala UI", "system-ui", "sans-serif"],
      },
      colors: {
        bg: v("bg"),
        surface: v("surface"),
        raised: v("raised"),
        line: v("line"),
        ink: v("ink"),
        muted: v("muted"),
        signal: { DEFAULT: v("signal"), strong: v("signal-strong"), on: v("on-signal") },
        // clinical triage colours: used only where they carry meaning (normal / attention / critical / information)
        ok: v("ok"),
        warn: v("warn"),
        crit: v("crit"),
        info: v("info"),
        // legacy names still referenced by older components, mapped onto the new palette
        brand: { 50: "#E6F6F4", 100: "#BFEAE5", 400: "#38C7B8", 500: "#0E8F86", 600: "#086B64", 900: "#091219" },
        gray: {
          50: "#F4F7F8", 100: "#EDF2F4", 200: "#DCE4E8", 300: "#C5D1D8", 400: "#8AA0AD",
          500: "#5C6E7A", 600: "#475862", 700: "#33434D", 800: "#1F3444", 900: "#0F1D27", 950: "#091219",
        },
      },
      borderRadius: { panel: "16px", control: "10px" },
      boxShadow: {
        panel: "0 1px 2px rgb(15 29 39 / 0.04), 0 4px 16px -8px rgb(15 29 39 / 0.10)",
        pop: "0 12px 40px -12px rgb(15 29 39 / 0.35)",
      },
      keyframes: {
        shimmer: { "100%": { transform: "translateX(100%)" } },
      },
      animation: { shimmer: "shimmer 1.6s infinite" },
    },
  },
  plugins: [],
};

export default config;
