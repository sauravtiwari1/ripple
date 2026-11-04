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
  await expect(page.getByTestId("feasibility-status")).toHaveText(
    "Not possible on this date",
  );
}

async function audit(page: Page) {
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

test("five-step demo uses real APIs, no internet, no navigation, and restarts", async ({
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
  const step = (name: string) =>
    page.getByRole("button", { name, exact: true });
  let navigations = 0;
  page.on("framenavigated", (frame) => {
    if (frame === page.mainFrame()) navigations++;
  });
  const started = Date.now();
  const status = page.getByTestId("feasibility-status");
  await step("Describe the event").click();
  await expect(page.getByLabel("What are you planning?")).toHaveValue(
    /Fall Fest Carnival/,
  );
  await expect(step("Move to the first workable date")).toBeEnabled();
  await expect(status).toHaveText("Not possible on this date");
  await step("Move to the first workable date").click();
  await expect(status).not.toHaveText("Not possible on this date");
  await step("Record the office's answer").click();
  await expect(step("Advisor verifies")).toBeEnabled();
  await step("Advisor verifies").click();
  await expect(page.getByLabel("Demo perspective")).toHaveValue("rha-advisor");
  await expect(page.locator(".package")).toContainText(
    "Follow Event Services' answer",
  );
  await step("Hand over to next year").click();
  await expect(page.getByLabel("Demo perspective")).toHaveValue("rha-incoming");
  await expect(page.locator(".handover-strip")).toBeVisible();
  await expect(step("Hand over to next year")).toHaveCount(0);
  const events = await (await page.request.get("/api/events")).json();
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
  await page.getByRole("button", { name: "Restart", exact: true }).click();
  await expect(page.getByLabel("Demo perspective")).toHaveValue(
    "rha-treasurer",
  );
  await expect(page.locator(".handover-strip")).toHaveCount(0);
  await expect(status).toHaveText("Not possible on this date");
  expect((await (await page.request.get("/api/events")).json()).length).toBe(1);
});

test("accessible assistant, keyboard dialog, graph drag and responsive layouts", async ({
  page,
}) => {
  await golden(page);
  await page.screenshot({
    path: "test-results/ripple-gold-desktop.png",
    fullPage: true,
  });
  await audit(page);
  const item = page
    .locator(".pack-item")
    .filter({ hasText: "Ask Event Services about the inflatable" });
  await item.click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.getByLabel("Close dialog")).toBeFocused();
  await audit(page);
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
  await expect(item).toBeFocused();

  await page.getByRole("button", { name: "Details", exact: true }).click();
  const node = page.getByRole("button", { name: "Eagle Dining", exact: true });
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
  expect((await node.boundingBox())?.x).not.toBe(before.x);
  await audit(page);

  await page.getByRole("button", { name: "Assistant", exact: true }).click();
  for (const width of [390, 768, 1024]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBeTruthy();
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await audit(page);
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
    await page.getByRole("button", { name: /Move to Dec 1/ }).click();
    await expect(page.locator(".connection-banner")).toBeVisible();
    await expect(page.getByTestId("feasibility-status")).toHaveText(
      "Not possible on this date",
    );
    await expect(page.getByLabel("What are you planning?")).toBeDisabled();
    await page.route("**/api/health", (route) => route.continue());
    const healthy = page.waitForResponse(
      (response) =>
        response.url().endsWith("/api/health") && response.status() === 200,
    );
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await healthy;
    await expect(page.locator(".connection-banner")).toBeVisible();
    await expect(page.getByLabel("What are you planning?")).toBeDisabled();
    await page.unroute("**/api/health");
    await page.unroute("**/api/**");
    await page.getByRole("button", { name: "Reconnect", exact: true }).click();
    await expect(page.locator(".connection-banner")).toHaveCount(0);
    await page.getByRole("button", { name: "Details", exact: true }).click();
    await expect(page.getByLabel("Food & catering amount")).toHaveValue(
      "260.00",
    );
  });

test("knowledge, history and every dialog pass accessibility checks", async ({
  page,
}) => {
  test.setTimeout(60000);
  await golden(page);
  await page.getByRole("button", { name: "Knowledge", exact: true }).click();
  await audit(page);
  await page.getByRole("button", { name: "History", exact: true }).click();
  await audit(page);
  await page.getByRole("button", { name: "Details", exact: true }).click();
  await audit(page);
  await page
    .locator(".finding-row")
    .filter({ hasText: "Food and catering approval" })
    .click();
  await audit(page);
  await page.keyboard.press("Escape");
  await page
    .locator(".finding-row")
    .filter({ hasText: "Inflatable approval" })
    .click();
  await page.getByRole("button", { name: "Draft the question" }).click();
  await audit(page);
  await page.keyboard.press("Escape");
  await page
    .locator(".finding-row")
    .filter({ hasText: "Inflatable approval" })
    .click();
  await page.getByRole("button", { name: "Record an answer" }).click();
  await audit(page);
  await page.keyboard.press("Escape");
  await page
    .getByRole("row")
    .filter({ hasText: "Remove quoted sales tax" })
    .getByRole("button", { name: "Open" })
    .click();
  await audit(page);
  await page.keyboard.press("Escape");
});
