import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";

export default defineConfig({
  plugins: [react()],
  build: { license: { fileName: "THIRD_PARTY_LICENSES.md" } },
  server: {
    port: 5173,
    fs: {
      allow: [fileURLToPath(new URL(".", import.meta.url)),
        fileURLToPath(new URL("../backend/sample_data/sample_transactions.csv", import.meta.url))],
    },
  },
});
