import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: {
          primary: "#000000",
          surface: "#141414",
          surfaceSecondary: "#0A0A0A",
          surfacePromo: "#21172B",
        },
        border: {
          subtle: "#292929",
          control: "#1F1F1F",
        },
        accent: {
          crimson: "#F30745",
          crimsonHover: "#F8104C",
          purpleStart: "#C546FB",
          magentaMid: "#D8239B",
          crimsonEnd: "#E80447",
        },
        badge: {
          green: "#00BF4C",
          avatarGreen: "#03BE4D",
          crimson: "#F30745",
        },
        search: {
          bg: "#E0E0E0",
          placeholder: "#AAAAAA",
          text: "#141414",
        },
        text: {
          primary: "#FFFFFF",
          secondary: "#8F8F8F",
          muted: "#848484",
        },
      },
      backgroundImage: {
        "gradient-brand":
          "linear-gradient(90deg, #C546FB 0%, #D8239B 50%, #E80447 100%)",
        "gradient-promo": "linear-gradient(90deg, #21172B 0%, #141414 100%)",
      },
      fontFamily: {
        display: [
          "Manrope",
          "Onest",
          "system-ui",
          "-apple-system",
          "sans-serif",
        ],
        body: ["Onest", "Manrope", "system-ui", "-apple-system", "sans-serif"],
        sans: ["Manrope", "Onest", "system-ui", "-apple-system", "sans-serif"],
      },
      fontSize: {
        h1: ["40px", { lineHeight: "1.15", fontWeight: "800", letterSpacing: "-0.02em" }],
        h2: ["24px", { lineHeight: "1.25", fontWeight: "700" }],
        "card-title": ["17px", { lineHeight: "1.3", fontWeight: "700" }],
        body: ["15px", { lineHeight: "1.45", fontWeight: "500" }],
        caption: ["13px", { lineHeight: "1.2", fontWeight: "600" }],
        badge: ["12px", { lineHeight: "1.2", fontWeight: "700" }],
      },
      fontWeight: {
        regular: "400",
        medium: "500",
        semibold: "600",
        bold: "700",
        extrabold: "800",
      },
      borderRadius: {
        sm: "8px",
        md: "12px",
        lg: "16px",
        xl: "20px",
        pill: "9999px",
      },
      aspectRatio: {
        poster: "2 / 3",
      },
    },
  },
  plugins: [],
};

export default config;
