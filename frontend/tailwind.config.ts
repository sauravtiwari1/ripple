import type { Config } from "tailwindcss";
export default {
  content: ["./index.html", "./main.tsx", "./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: { extend: {} },
  plugins: [],
} satisfies Config;
