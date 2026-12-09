/**
 * CommonJS on purpose (.cjs): on current Node versions an ESM config is loaded through require(esm) and cached for the
 * life of the process, so a running dev server never sees edits to it. A CommonJS config is reloaded on change.
 * @type {import('tailwindcss').Config}
 */

module.exports = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      fontFamily: {
        sans: ["'Inter Variable'", "Inter", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"],
        display: ["'Plus Jakarta Sans Variable'", "'Inter Variable'", "ui-sans-serif", "system-ui", "sans-serif"],
        // Large figures and page greetings (system serif; no font download).
        serif: ["'Iowan Old Style'", "'Palatino Linotype'", "Palatino", "Georgia", "serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
      colors: {
        // Sidebar / deep surfaces (near-black green).
        navy: { 950: "#070d1e", 900: "#0a1226", 800: "#101b36", 700: "#1e2d52", 600: "#2c4a94" },
        // Brand scale (royal blue). accent-600 is the brand colour; see --brand in src/styles/index.css.
        accent: {
          50: "#eef2ff", 100: "#e0e7ff", 200: "#c3d0f8", 300: "#9db4fa", 400: "#7c98f0",
          500: "#4f6fea", 600: "#3157e0", 700: "#2447c4", 800: "#1d3db5", 900: "#172f8a",
        },
        surface: "#f6f8fd",
        // ---- Semantic tokens (values live in src/styles/index.css, light + dark). These are CSS variables, so
        // Tailwind opacity modifiers (e.g. bg-success/50) do not apply to them.
        brand: { DEFAULT: "var(--brand)", hover: "var(--brand-hover)", soft: "var(--brand-soft)" },
        success: { DEFAULT: "var(--success)", soft: "var(--success-soft)", line: "var(--success-line)", ink: "var(--success-ink)" },
        warning: { DEFAULT: "var(--warning)", soft: "var(--warning-soft)", line: "var(--warning-line)", ink: "var(--warning-ink)" },
        danger: { DEFAULT: "var(--danger)", soft: "var(--danger-soft)", line: "var(--danger-line)", ink: "var(--danger-ink)" },
        info: { DEFAULT: "var(--info)", soft: "var(--info-soft)", line: "var(--info-line)", ink: "var(--info-ink)" },
        page: "var(--bg)",
        card: "var(--card-solid)",
        raised: "var(--raised)",
        ink: "var(--ink)",
        muted: "var(--mut)",
        line: "var(--line)",
        focus: "var(--focus-ring)",
      },
      // xl / 2xl keep their long-standing values for existing pages; control / card / dialog are the token scale.
      borderRadius: {
        xl: "10px", "2xl": "12px",
        control: "var(--radius-sm)", card: "var(--radius-md)", dialog: "var(--radius-lg)",
      },
      height: { "control-sm": "var(--control-h-sm)", control: "var(--control-h)", "control-lg": "var(--control-h-lg)" },
      boxShadow: {
        card: "var(--shadow-card)",
        raised: "var(--shadow-raised)",
        overlay: "var(--shadow-overlay)",
      },
      opacity: { disabled: "var(--disabled-opacity)" },
      transitionDuration: { fast: "var(--duration-fast)", base: "var(--duration-base)" },
      transitionTimingFunction: { standard: "var(--ease-standard)" },
      // Only animations that are actually used. All of them (and every transition) are switched off under
      // prefers-reduced-motion by the rule at the end of src/styles/index.css.
      keyframes: {
        "fade-in": { from: { opacity: "0", transform: "translateY(4px)" }, to: { opacity: "1", transform: "none" } },
        "slide-in": { from: { opacity: "0", transform: "translateX(8px)" }, to: { opacity: "1", transform: "none" } },
        shimmer: { from: { backgroundPosition: "-400px 0" }, to: { backgroundPosition: "1400px 0" } },
        "grow-x": { from: { transform: "scaleX(0)" }, to: { transform: "scaleX(1)" } },
        // Route / page entrance: short fade with a 6px rise.
        // From-only keyframes: the end state is the element's own style, so hover transforms keep working afterwards.
        "page-in": { from: { opacity: "0", transform: "translateY(6px)" } },
        // Dialogs and popovers: fade with a slight scale from 96%.
        "scale-in": { from: { opacity: "0", transform: "translateY(4px) scale(.96)" } },
        fade: { from: { opacity: "0" } },
        float: { "0%,100%": { transform: "translate3d(0,0,0)" }, "50%": { transform: "translate3d(0,-10px,0)" } },
        wave: { "0%,60%,100%": { transform: "rotate(0deg)" }, "10%,30%": { transform: "rotate(14deg)" }, "20%": { transform: "rotate(-8deg)" }, "40%": { transform: "rotate(-4deg)" }, "50%": { transform: "rotate(10deg)" } },
      },
      animation: {
        "fade-in": "fade-in var(--duration-base) ease-out both",
        // Same movement as fade-in, slower: used for dialogs, hub panels and the sign-in card.
        rise: "fade-in var(--duration-slow) var(--ease-standard) both",
        "slide-in": "slide-in var(--duration-slow) var(--ease-standard) both",
        shimmer: "shimmer 1.8s ease-in-out infinite",
        "grow-x": "grow-x var(--duration-slow) var(--ease-standard) both",
        "page-in": "page-in 320ms var(--ease-standard) both",
        "scale-in": "scale-in 220ms var(--ease-standard) both",
        fade: "fade var(--duration-base) ease-out both",
        float: "float 8s ease-in-out infinite",
        wave: "wave 2.2s ease-in-out 0.4s 1 both",
      },
    },
  },
  plugins: [],
};
