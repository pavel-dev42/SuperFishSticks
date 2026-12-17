import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  base: "/static/",
  build: {
    rollupOptions: {
      input: "src/main.tsx",
      output: {
        entryFileNames: "app.js",
        assetFileNames: asset => asset.names[0]?.endsWith(".css") ? "app.css" : "assets/[name][extname]",
      },
    },
  },
});
