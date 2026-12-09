import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

export default defineConfig({
  base: "./",
  build: {
    rollupOptions: {
      input: {
        panel: fileURLToPath(new URL("./index.html", import.meta.url)),
        microphone: fileURLToPath(new URL("./microphone.html", import.meta.url)),
        background: fileURLToPath(new URL("./src/background.ts", import.meta.url)),
      },
      output: { entryFileNames: "[name].js" },
    },
  },
});
