// 职责：Tailwind 走 CSS 变量取色，不写死主题色。
/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        primary: "var(--c-primary)",
        "primary-strong": "var(--c-primary-strong)",
        success: "var(--c-success)",
        warn: "var(--c-warn)",
        danger: "var(--c-danger)",
        bg: "var(--bg)",
        surface: "var(--surface)",
        "surface-2": "var(--surface-2)",
        text: "var(--text)",
        "text-2": "var(--text-2)",
        border: "var(--border)",
      },
    },
  },
  plugins: [],
};
