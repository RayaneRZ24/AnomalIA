import { expect, test } from "@playwright/test";
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import type { AddressInfo } from "node:net";

test("le relais laisse aboutir un diagnostic qui prend plus de huit secondes", async ({ request }) => {
  test.setTimeout(45_000);
  // Deliberately slow upstream: this tests transport, never model quality.
  const backend = createServer((req, res) => {
    req.resume();
    const timer = setTimeout(() => {
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ mode: "regles", resume: "Réponse de transport simulée." }));
    }, 9_000);
    res.on("close", () => clearTimeout(timer));
  });
  await new Promise<void>(resolve => backend.listen(0, "127.0.0.1", resolve));
  const backendPort = (backend.address() as AddressInfo).port;
  const reservation = createServer();
  await new Promise<void>(resolve => reservation.listen(0, "127.0.0.1", resolve));
  const frontendPort = (reservation.address() as AddressInfo).port;
  await new Promise<void>(resolve => reservation.close(() => resolve()));
  const frontend = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start",
    "--hostname", "127.0.0.1", "--port", String(frontendPort)], {
    env: { ...process.env, BACKEND_URL: `http://127.0.0.1:${backendPort}`, NEXT_TELEMETRY_DISABLED: "1" },
    stdio: "ignore", windowsHide: true,
  });
  const base = `http://127.0.0.1:${frontendPort}`;
  try {
    await expect.poll(async () => {
      try { return (await request.get(base, { timeout: 1_000 })).status(); }
      catch { return 0; }
    }, { timeout: 20_000 }).toBe(200);
    const started = Date.now();
    const response = await request.post(`${base}/api/backend/api/v1/runs/00000000-0000-0000-0000-000000000001/incidents/00000000-0000-0000-0000-000000000002/diagnosis`, { data: {}, timeout: 15_000 });
    expect(response.status()).toBe(200);
    expect((await response.json()).resume).toBe("Réponse de transport simulée.");
    expect(Date.now() - started).toBeGreaterThanOrEqual(9_000);
  } finally {
    frontend.kill();
    backend.closeAllConnections();
    await new Promise<void>(resolve => backend.close(() => resolve()));
  }
});
