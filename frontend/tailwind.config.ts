import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./features/**/*.{ts,tsx}",
    "./lib/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        cream: {
          50: "#FDFBF7",
          100: "#FAF5EE",
          200: "#F2E8DA",
          300: "#E4D3BC",
        },
        espresso: {
          700: "#5C3D28",
          800: "#4A2F1E",
          900: "#3B2618",
          950: "#26170E",
        },
        amberbrand: {
          500: "#D97706",
          600: "#B45309",
          700: "#92400E",
        },
      },
    },
  },
  plugins: [],
};

export default config;
