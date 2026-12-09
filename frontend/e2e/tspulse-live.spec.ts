import { expect, test } from "@playwright/test";
import { writeFile } from "node:fs/promises";

test("TSPulse utilise le modèle réel dans le service déployé", async ({ page }, testInfo) => {
  test.skip(process.env.E2E_TSPULSE_REAL !== "1", "Requires official weights and a prepared SMD pilot profile");
  test.setTimeout(180_000);
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Lancer", exact: true })).toBeEnabled();
  const scenarios = (await (await page.request.get("/api/backend/api/v1/scenarios")).json()).items;
  const scenario = scenarios.find((item: { machine_id: string }) => item.machine_id === "machine-1-1");
  expect(scenario).toBeTruthy();
  await page.getByLabel("Machine", { exact: true }).selectOption(scenario.id);
  await page.getByLabel("Méthode d’analyse", { exact: true }).selectOption("tspulse-v1");
  await page.getByLabel("Cadence", { exact: true }).selectOption("60");
  const started = page.waitForResponse(response => response.url().endsWith("/commands") && response.request().method() === "POST", { timeout: 120_000 });
  await page.getByRole("button", { name: "Lancer", exact: true }).click();
  const response = await started;
  expect(response.status()).toBe(200);
  const run = await response.json();
  const endpoint = `/api/backend/api/v1/runs/${run.id}`;
  try {
    expect(run.detector_version).toBe("tspulse-v1");
    expect(run.detector_ready).toBe(false);
    await expect(page.locator(".analysis-context")).toContainText("512");
    await expect.poll(async () => (await (await page.request.get(endpoint)).json()).analyzed_index, { timeout: 60_000 }).toBeGreaterThan(560);
    await page.getByRole("button", { name: "Pause", exact: true }).click();
    await expect(page.getByRole("button", { name: "Reprendre", exact: true })).toBeEnabled();
    const paused = await (await page.request.get(endpoint)).json();
    expect(paused.detector_ready).toBe(true);
    expect(paused.cursor_index).toBe(paused.analyzed_index);
    await expect(page.locator(".analysis-context")).toHaveCount(0);
    const alerts = await (await page.request.get(endpoint + "/alerts")).json();
    for (const alert of alerts.items) {
      expect(alert.evidence.method).toBe("tspulse-v1");
      expect(alert.evidence.sample_index).toBeLessThanOrEqual(paused.cursor_index);
      expect(Number.isFinite(alert.evidence.score)).toBe(true);
    }
    await page.screenshot({ path: testInfo.outputPath("tspulse-live.png"), fullPage: true });
    await writeFile(testInfo.outputPath("tspulse-live-run.json"), JSON.stringify({
      run_id: run.id, machine: "machine-1-1", detector_version: paused.detector_version,
      cursor_index: paused.cursor_index, analyzed_index: paused.analyzed_index,
      detector_ready: paused.detector_ready, recorded_alerts: alerts.total,
      backend: "Docker service, official local safetensors, no route mocks",
    }, null, 2));
    expect(errors).toEqual([]);
  } finally {
    const current = await (await page.request.get(endpoint)).json();
    if (["created", "running", "paused"].includes(current.status))
      await page.request.post(endpoint + "/commands", { data: { command_id: crypto.randomUUID(), action: "stop" } });
  }
});
