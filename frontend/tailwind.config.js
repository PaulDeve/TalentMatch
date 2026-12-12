/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#101012",
        sidebar: "#111113",
        panel: "#1B1B1F",
        card: "#222226",
        border: "#303035",
        brand: "#9854DB",
        teal: "#19B6AC",
        muted: "#A1A1AA"
      }
    }
  },
  plugins: []
};
