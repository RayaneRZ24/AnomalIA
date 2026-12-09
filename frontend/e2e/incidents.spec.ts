import { expect, test } from "@playwright/test";

test("un incident ouvre ses vérifications, son diagnostic et son graphique de bout en bout", async ({ page }, testInfo) => {
  test.setTimeout(120_000);
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Lancer", exact: true })).toBeEnabled();
  const scenarios = (await (await page.request.get("/api/backend/api/v1/scenarios")).json()).items;
  await page.getByLabel("Machine", { exact: true }).selectOption(scenarios[0].id);
  await page.getByLabel("Méthode d’analyse", { exact: true }).selectOption("robust-mad-v1");
  await page.getByLabel("Cadence", { exact: true }).selectOption("60");
  const started = page.waitForResponse(r => r.url().endsWith("/commands") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Lancer", exact: true }).click();
  const run = await (await started).json();
  const endpoint = `/api/backend/api/v1/runs/${run.id}`;
  const panel = page.getByRole("region", { name: "Incidents", exact: true });
  try {
    // CI uses a single-indicator synthetic anomaly; production uses the prepared registry.
    await panel.getByRole("button", { name: /^Tous/ }).click();
    await expect(panel.locator(".incident-entry").first()).toBeVisible({ timeout: 20_000 });
    await page.getByRole("button", { name: "Pause", exact: true }).click();
    await expect(page.getByRole("button", { name: "Reprendre" })).toBeEnabled();
    const paused = await (await page.request.get(endpoint)).json();
    const data = await (await page.request.get(`${endpoint}/incidents`)).json();
    expect(data.items.length).toBeGreaterThan(0);
    expect(data.items.every((i: { end_index: number }) => i.end_index <= paused.cursor_index)).toBe(true);
    const filtered = await (await page.request.get(`${endpoint}/incidents?corroborated=true`)).json();
    expect(filtered.items.every((i: { corroborated: boolean }) => i.corroborated)).toBe(true);
    const entry = panel.locator(".incident-entry").first();
    await entry.getByRole("button", { name: "Vérifications recommandées" }).click();
    await expect(entry.locator(".incident-checks li").first()).toBeVisible();
    const answer = page.waitForResponse(r => r.url().endsWith("/diagnosis") && r.request().method() === "POST", { timeout: 90_000 });
    await entry.getByRole("button", { name: "Diagnostic par l’agent" }).click();
    const response = await answer;
    expect(response.ok()).toBe(true);
    const diagnosis = await response.json();
    expect(["agent", "regles"]).toContain(diagnosis.mode);
    expect(diagnosis.resume.length).toBeGreaterThan(0);
    const allowed = data.items.find((i: { id: string }) => i.id === diagnosis.incident_id).indicators.map((i: { feature_id: string }) => i.feature_id);
    expect(diagnosis.hypotheses.every((h: { indicateurs: string[] }) => h.indicateurs.every(id => allowed.includes(id)))).toBe(true);
    await expect(entry.getByLabel("Diagnostic", { exact: true })).toContainText(diagnosis.resume);
    await entry.getByRole("button", { name: "Afficher sur le graphique" }).click();
    await expect(page.getByLabel("Indicateur", { exact: true })).toHaveValue(allowed[0]);
    await panel.getByRole("button", { name: /^Plusieurs indicateurs/ }).click();
    await expect(panel.getByRole("button", { name: /^Plusieurs indicateurs/ })).toHaveAttribute("aria-pressed", "true");
    await expect(panel.locator(".incident-entry")).toHaveCount(filtered.items.length);
    await panel.getByRole("button", { name: /^Tous/ }).click();
    await expect(panel.getByRole("button", { name: /^Tous/ })).toHaveAttribute("aria-pressed", "true");
    await page.screenshot({ path: testInfo.outputPath("incidents.png"), fullPage: true });
  } finally {
    await page.request.post(endpoint + "/commands", { data: { command_id: crypto.randomUUID(), action: "stop" } });
  }
});

for (const status of [200, 503]) {
  test(status === 503 ? "une panne du service incidents reste visible" : "une réponse incidents sans items laisse le panneau utilisable", async ({ page }) => {
    const run = { id: "failure", scenario_id: "machine", machine_id: "machine", status: "completed", cursor_index: 2, speed: 60, detector_name: "robust-mad-v1" };
    await page.route("**/api/backend/api/v1/**", route => {
      const path = new URL(route.request().url()).pathname;
      if (path.endsWith("/scenarios")) return route.fulfill({ json: { items: [{ id: "machine", display_name: "Machine", sample_count: 3, features: [{ id: "cpu_r", label: "CPU", group: "cpu", unit: "normalized" }] }] } });
      if (path.endsWith("/runs")) return route.fulfill({ json: { items: [run] } });
      if (path.endsWith("/events")) return route.fulfill({ contentType: "text/event-stream", body: "" });
      if (path.endsWith("/incidents")) return route.fulfill({ status, json: status === 503 ? { error: { message: "Regroupement indisponible pour cet essai." } } : { total: 0 } });
      if (path.endsWith("/metrics") || path.endsWith("/alerts")) return route.fulfill({ json: { items: [], total: 0, resource_counts: {}, feature_counts: {} } });
      return route.fulfill({ json: run });
    });
    await page.goto("/");
    if (status === 503) await expect(page.locator(".error-banner")).toContainText("Regroupement indisponible", { timeout: 15_000 });
    else await expect(page.getByRole("region", { name: "Incidents", exact: true })).toContainText("Aucun incident pour le moment.");
  });
}
