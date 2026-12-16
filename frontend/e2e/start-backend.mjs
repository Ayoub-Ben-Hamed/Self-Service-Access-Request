// Starts an isolated backend for the browser smoke test:
// a fresh SQLite file in the temp folder, migrated and seeded, Okta simulated, and the
// developer's .env ignored (ENV_FILE=""), so the smoke test can never reach a real org.

import { spawn, spawnSync } from "node:child_process";
import { existsSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const backend = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..", "backend");
const python =
  process.env.BACKEND_PYTHON ??
  join(backend, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
if (!existsSync(python)) {
  console.error(`No Python at ${python}. Create the backend venv first, or set BACKEND_PYTHON.`);
  process.exit(1);
}

const database = join(tmpdir(), "access-workflow-smoke.db");
rmSync(database, { force: true });
const env = {
  ...process.env,
  ENV_FILE: "",
  APP_ENV: "dev",
  OKTA_SIMULATED: "true",
  // Empty counts as unset: inherited real or placeholder Okta values must not apply.
  OKTA_DOMAIN: "",
  OKTA_API_TOKEN: "",
  OKTA_TEST_USER_ID: "",
  OKTA_TEST_APP_ID: "",
  OKTA_TEST_GROUP_ID: "",
  DATABASE_URL: `sqlite+aiosqlite:///${database.replaceAll("\\", "/")}`,
  OUTBOX_PATH: join(tmpdir(), "access-workflow-smoke-outbox.jsonl"),
  LOG_FORMAT: "text",
};

for (const args of [["-m", "alembic", "upgrade", "head"], ["-m", "app.seed"]]) {
  const step = spawnSync(python, args, { cwd: backend, env, stdio: "inherit" });
  if (step.status !== 0) process.exit(step.status ?? 1);
}

const port = process.env.SMOKE_API_PORT ?? "8765";
const server = spawn(python, ["-m", "uvicorn", "app.main:app", "--port", port], {
  cwd: backend,
  env,
  stdio: "inherit",
});
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => server.kill());
server.on("exit", (code) => process.exit(code ?? 0));
