import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
async function golden(page: Page) {
  await page.request.post("/api/demo/session", {
    data: { user_id: "rha-treasurer" },
  });
  await page.request.post("/api/demo/reset");
  await page.request.post("/api/demo/session", {
    data: { user_id: "rha-treasurer" },
  });
  await page.goto("/");
  await expect(page.getByTestId("quote-total")).toHaveText("$725.40");
}

test("five-beat pitch uses real APIs, no internet, no navigation and resets from incoming role", async ({
  page,
}) => {
  test.setTimeout(60000);
  await page.route("**/*", (route) => {
    const host = new URL(route.request().url()).hostname;
    return ["localhost", "127.0.0.1"].includes(host)
      ? route.continue()
      : route.abort();
  });
  await golden(page);
  await page.evaluate(() => window.dispatchEvent(new Event("offline")));
  const beat = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await expect(beat("Load the vendor quote")).toBeEnabled();
  let navigations = 0;
  page.on("framenavigated", (frame) => {
    if (frame === page.mainFrame()) navigations++;
  });
  const started = Date.now();
  await expect(page.getByTestId("feasibility-status")).toHaveText(
    "Not feasible as planned",
  );
  await beat("Load the vendor quote").click();
  await expect(beat("Move to the earliest workable date")).toBeEnabled();
  await beat("Move to the earliest workable date").click();
  await expect(page.getByTestId("feasibility-status")).not.toHaveText(
    "Not feasible as planned",
  );
  await expect(page.locator(".telemetry")).toContainText("0 LLM calls");
  await beat("Record Event Services' answer").click();
  await expect(beat("Advisor verifies the answer")).toBeEnabled();
  await beat("Advisor verifies the answer").click();
  await expect(page.getByLabel("Demo perspective")).toHaveValue("rha-advisor");
  await expect(
    page.locator(".finding-row").filter({ hasText: "Inflatable approval" }),
  ).toContainText("Office answered");
  await beat("Replay as next year's officer").click();
  await expect(page.getByLabel("Demo perspective")).toHaveValue("rha-incoming");
  await expect(page.locator(".handover-strip")).toBeVisible();
  const current = await page.request.get("/api/events");
  const events = await current.json();
  const future = events.find((e: { year: number }) => e.year === 2027);
  expect(future).toBeTruthy();
  const event = await (
    await page.request.get(`/api/events/${future.id}`)
  ).json();
  expect(
    event.tasks.every((t: { status: string }) => t.status !== "COMPLETED"),
  ).toBeTruthy();
  expect(event.documents).toHaveLength(0);
  expect(navigations).toBe(0);
  expect(Date.now() - started).toBeLessThan(60000);
  await page.screenshot({
    path: "test-results/pitch-replay.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Restart demo", exact: true }).click();
  await expect(page.getByLabel("Demo perspective")).toHaveValue(
    "rha-treasurer",
  );
  await expect(page.locator(".handover-strip")).toHaveCount(0);
  await expect(page.getByTestId("quote-total")).toHaveText("$725.40");
  expect((await (await page.request.get("/api/events")).json()).length).toBe(1);
});

test("accessible desktop, keyboard dialog, graph drag and responsive layouts", async ({
  page,
}) => {
  await golden(page);
  await expect(
    page.getByRole("button", { name: "Eagle Dining", exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/ripple-gold-desktop.png",
    fullPage: true,
  });
  const desktop = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  expect(
    desktop.violations,
    JSON.stringify(
      desktop.violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => ({
          target: n.target,
          summary: n.failureSummary,
        })),
      })),
      null,
      2,
    ),
  ).toEqual([]);
  const node = page.getByRole("button", {
    name: "Eagle Dining",
    exact: true,
  });
  await node.scrollIntoViewIfNeeded();
  const before = await node.boundingBox();
  if (!before) throw new Error("Node unavailable");
  await page.mouse.move(
    before.x + before.width / 2,
    before.y + before.height / 2,
  );
  await page.mouse.down();
  await page.mouse.move(
    before.x + before.width / 2 + 28,
    before.y + before.height / 2 + 15,
    { steps: 6 },
  );
  await page.mouse.up();
  const after = await node.boundingBox();
  expect(after?.x).not.toBe(before.x);
  const row = page
    .locator(".finding-row")
    .filter({ hasText: "Inflatable approval" });
  await row.click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.getByLabel("Close dialog")).toBeFocused();
  const dialogAudit = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  expect(
    dialogAudit.violations,
    JSON.stringify(
      dialogAudit.violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      })),
    ),
  ).toEqual([]);
  await page.getByLabel("Close dialog").focus();
  await page.keyboard.press("Shift+Tab");
  expect(
    await page.evaluate(
      () =>
        !!document.querySelector("dialog")?.contains(document.activeElement),
    ),
  ).toBeTruthy();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(row).toBeFocused();
  for (const width of [390, 768, 1024]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBeTruthy();
  }
  await page.setViewportSize({ width: 390, height: 844 });
  const mobile = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  expect(
    mobile.violations,
    JSON.stringify(
      mobile.violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      })),
    ),
  ).toEqual([]);
  await page.screenshot({
    path: "test-results/ripple-gold-mobile.png",
    fullPage: true,
  });
});

for (const outage of ["transport", "gateway"] as const)
  test(`backend ${outage} failure keeps last results read-only and reconnects without fabricated results`, async ({
    page,
  }) => {
    await golden(page);
    await page.route("**/api/**", (route) =>
      outage === "transport"
        ? route.abort("connectionfailed")
        : route.fulfill({
            status: 503,
            contentType: "application/json",
            body: JSON.stringify({
              detail: "Local API temporarily unavailable.",
            }),
          }),
    );
    await page
      .locator(".guide-steps")
      .getByRole("button", { name: /Reality/ })
      .click();
    await page
      .getByRole("button", {
        name: "Move to the earliest workable date",
        exact: true,
      })
      .click();
    await expect(page.locator(".connection-banner")).toBeVisible();
    await expect(page.getByTestId("feasibility-status")).toHaveText(
      "Not feasible as planned",
    );
    await expect(
      page.getByRole("button", { name: "Confirm the plan", exact: true }),
    ).toBeDisabled();
    await page.route("**/api/health", (route) => route.continue());
    const healthy = page.waitForResponse(
      (response) =>
        response.url().endsWith("/api/health") && response.status() === 200,
    );
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await healthy;
    await expect(page.locator(".connection-banner")).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Confirm the plan", exact: true }),
    ).toBeDisabled();
    await page.unroute("**/api/health");
    await page.unroute("**/api/**");
    await page.getByRole("button", { name: "Reconnect", exact: true }).click();
    await expect(page.locator(".connection-banner")).toHaveCount(0);
    await expect(page.getByLabel("Food & catering amount")).toHaveValue(
      "260.00",
    );
  });

test("playbook, activity and evidence dialogs pass accessibility checks", async ({
  page,
}) => {
  test.setTimeout(60000);
  await golden(page);
  async function audit() {
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
      .analyze();
    expect(
      results.violations,
      JSON.stringify(
        results.violations.map((v) => ({
          id: v.id,
          nodes: v.nodes.map((n) => ({
            target: n.target,
            summary: n.failureSummary,
          })),
        })),
        null,
        2,
      ),
    ).toEqual([]);
  }
  await page
    .getByRole("button", { name: "Knowledge & handover", exact: true })
    .click();
  await audit();
  await page.getByRole("button", { name: "Activity", exact: true }).click();
  await audit();
  await page.getByRole("button", { name: "Event plan", exact: true }).click();
  await page
    .locator(".finding-row")
    .filter({ hasText: "Food and catering approval" })
    .click();
  await audit();
  await page.keyboard.press("Escape");
  await page
    .locator(".finding-row")
    .filter({ hasText: "Inflatable approval" })
    .click();
  await page.getByRole("button", { name: "Draft the question" }).click();
  await audit();
  await page.keyboard.press("Escape");
  await page
    .locator(".finding-row")
    .filter({ hasText: "Inflatable approval" })
    .click();
  await page.getByRole("button", { name: "Record an answer" }).click();
  await audit();
  await page.keyboard.press("Escape");
  await page
    .getByRole("row")
    .filter({ hasText: "Remove quoted sales tax" })
    .getByRole("button", { name: "Open" })
    .click();
  await audit();
  await page.keyboard.press("Escape");
});
