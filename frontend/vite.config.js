import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
import { resolve } from "node:path";

export default defineConfig({
  base: "/admin/",
  plugins: [vue()],
  build: {
    outDir: resolve(import.meta.dirname, "../backend/game/admin/dist"),
    emptyOutDir: true,
    rollupOptions: { output: { manualChunks: { vue: ["vue"] } } },
  },
  test: { environment: "jsdom" },
});
