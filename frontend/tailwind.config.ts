import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
    "./pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      // Institutional font system: IBM Plex Sans, IBM Plex Mono, Newsreader
      fontFamily: {
        display: ["var(--font-serif)", "Georgia", "serif"],
        serif: ["var(--font-serif)", "Georgia", "serif"],
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
      },

      colors: {
        canvas: "#07090D",
        panel: "#0D1117",
        raised: "#131922",
        ink: "#F3F6FA",
        ink2: "#9AA5B4",
        muted: "#6B7686",
        copper: "#E89B3C",
        positive: "#34B37E",
        ref: "#4B9CD3",
        heat: {
          1: "#4B9CD3",
          2: "#E89B3C",
          3: "#D97724",
          4: "#E05252",
          5: "#9E2A2B",
        },
      },

      // Type scale (1.25 ratio on 16px base — do not invent sizes)
      fontSize: {
        "display": ["clamp(2.75rem,6vw,4.5rem)", { letterSpacing: "-0.02em", lineHeight: "1.05" }],
        "h1": ["2.25rem", { letterSpacing: "-0.01em", lineHeight: "1.1" }],
        "h2": ["1.5rem", { letterSpacing: "0", lineHeight: "1.25" }],
        "body-s": ["1.0625rem", { lineHeight: "1.6" }],
        "body-ui": ["0.875rem", { lineHeight: "1.5" }],
        "metric": ["clamp(1.75rem,3vw,2.5rem)", { letterSpacing: "-0.01em", lineHeight: "1" }],
        "data": ["0.8125rem", { letterSpacing: "-0.01em" }],
        "eye": ["0.6875rem", { letterSpacing: "0.14em", lineHeight: "1.4" }],
        "prov": ["0.6875rem", { lineHeight: "1.5" }],
      },
    },
  },
  plugins: [],
};

export default config;
