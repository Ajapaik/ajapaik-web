import { defineConfig } from "@hey-api/openapi-ts";

export default defineConfig({
  input: "./openapi/schema.yml",
  output: "src/core/api/generated",
  plugins: ["@hey-api/client-fetch", "@hey-api/typescript", "@hey-api/sdk"],
});
