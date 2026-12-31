// Regenerates the typed v2 API client from the backend's OpenAPI schema.
// The schema is dumped with drf-spectacular inside the running backend container
// (override the name with AJAPAIK_CONTAINER) and committed, so the frontend builds without the backend.
import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const container = process.env.AJAPAIK_CONTAINER ?? "ajapaik";
const schemaPath = fileURLToPath(new URL("../openapi/schema.yml", import.meta.url));

const schema = execFileSync(
  "docker",
  ["exec", container, "python", "manage.py", "spectacular", "--validate", "--fail-on-warn"],
  { encoding: "utf-8", maxBuffer: 64 * 1024 * 1024, stdio: ["ignore", "pipe", "inherit"] },
);
writeFileSync(schemaPath, schema);
execFileSync("pnpm", ["exec", "openapi-ts"], {
  stdio: "inherit",
  shell: process.platform === "win32",
});
