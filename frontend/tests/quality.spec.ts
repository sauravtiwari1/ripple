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
  // The demo opens on a new event with only the question showing.
  await expect(
    page.getByRole("heading", { name: "New event", exact: true }),
  ).toBeVisible();
  await expect(page.getByTestId("feasibility-status")).toHaveCount(0);
}

// The demo's first step: the plan is described and the answer appears.
async function described(page: Page) {
  await golden(page);
  await page
    .getByRole("button", { name: "Describe the event", exact: true })
    .click();
  await expect(page.getByTestId("feasibility-status")).toHaveText(
    "Not possible on this date",
  );
}

// The demo's second step: the date moves and the full answer (money and lists) appears.
async function planned(page: Page) {
  await described(page);
  await page
    .getByRole("button", {
      name: "Move to the first workable date",
      exact: true,
    })
    .click();
  await expect(page.getByTestId("feasibility-status")).toHaveText(
    "Doable, with questions to ask",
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

test("seven-step demo uses real APIs, no internet, no navigation, and restarts", async ({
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
  // Page loads, not tab changes: the open tab is kept in the URL without reloading.
  let navigations = 0;
  page.on("load", () => navigations++);
  const started = Date.now();
  const status = page.getByTestId("feasibility-status");
  await step("Describe the event").click();
  // The message moves into the answer and the box clears for the next one.
  await expect(page.locator(".you-said")).toContainText("Fall Fest Carnival");
  await expect(page.getByLabel("What are you planning?")).toHaveValue("");
  await expect(step("Move to the first workable date")).toBeEnabled();
  // Dec 2 is 23 days from Nov 9: under LSI's 4-week minimum.
  await expect(status).toHaveText("Not possible on this date");
  await expect(page.locator(".pack-head")).toContainText("23 days");
  await step("Move to the first workable date").click();
  await expect(status).not.toHaveText("Not possible on this date");
  // Dec 7 meets the deadline (and, on the saved campus calendar, has no similar events).
  await expect(page.locator(".event-meta")).toContainText("Dec 7, 2026");
  // Add the quote: Details opens and the caterer's prices reach what it takes.
  await step("Add the caterer's quote").click();
  await expect(
    page.getByRole("tab", { name: "Details", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(
    page.locator(".finding-row").filter({ hasText: "Food and catering" }),
  ).toContainText("$317.20");
  await expect(page.getByTestId("quote-total")).toHaveText("$335.40");
  // Track it: confirming the plan unlocks the tasks and shows them.
  await step("Confirm the plan and track it").click();
  await expect(
    page.getByRole("tab", { name: "Details", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  const progress = page.getByTestId("task-progress");
  await expect(progress).toContainText("1 of");
  await expect(page.locator(".task-hint")).toHaveCount(0);
  // Ask once, on screen: the rule, last year's note, and the office's reply.
  await step("Ask Physical Plant once").click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("awaiting advisor verification");
  await expect(dialog).toContainText("Officer recollection");
  // The saved notice sits fully above the dialog's buttons, not under them.
  const notice = dialog.locator(".dialog-toast");
  await expect(notice).toContainText("Answer saved");
  const [box, buttons] = await Promise.all([
    notice.boundingBox(),
    dialog.locator(".task-detail-actions").boundingBox(),
  ]);
  expect(box!.y + box!.height).toBeLessThanOrEqual(buttons!.y + 1);
  await page.getByLabel("Close dialog").click();
  await step("Advisor verifies").click();
  await expect(page.getByLabel("Demo perspective")).toHaveValue("rha-advisor");
  await expect(dialog).toContainText("verified by Dr. Jordan Ellis");
  await page.getByLabel("Close dialog").click();
  // The question is done and following the answer is the next dated task.
  await expect(progress).toContainText("2 of");
  await expect(
    page.getByRole("row").filter({ hasText: "Follow Physical Plant's answer" }),
  ).toContainText("To do");
  // Hand over: next year's treasurer sees what the org knows, on last year's read-only event.
  await step("Hand over to next year").click();
  await expect(page.getByLabel("Demo perspective")).toHaveValue("rha-incoming");
  await expect(
    page.getByRole("tab", { name: "Knowledge", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(".info-banner")).toContainText(
    "Last year's event is read-only.",
  );
  await expect(page.locator(".knowledge-entry.l2")).toContainText(
    "verified by Dr. Jordan Ellis",
  );
  await expect(step("Hand over to next year")).toHaveCount(0);
  // No new event is created by the demo; "Plan next year's event" stays a live click.
  expect((await (await page.request.get("/api/events")).json()).length).toBe(1);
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
  // Back to the blank new event, ready to describe again.
  await expect(
    page.getByRole("heading", { name: "New event", exact: true }),
  ).toBeVisible();
  await expect(status).toHaveCount(0);
  expect((await (await page.request.get("/api/events")).json()).length).toBe(1);
});

test("reloading mid-demo continues instead of saving the answer twice", async ({
  page,
}) => {
  test.setTimeout(60000);
  await golden(page);
  const step = (name: string) =>
    page.getByRole("button", { name, exact: true });
  for (const name of [
    "Describe the event",
    "Move to the first workable date",
    "Add the caterer's quote",
    "Confirm the plan and track it",
  ]) {
    await expect(step(name)).toBeEnabled();
    await step(name).click();
  }
  await expect(step("Ask Physical Plant once")).toBeEnabled();
  await step("Ask Physical Plant once").click();
  await expect(page.getByRole("dialog")).toContainText(
    "awaiting advisor verification",
  );
  await page.getByLabel("Close dialog").click();
  // The bar's step lives in the page; the saved answer lives on the server.
  await page.reload();
  await expect(step("Advisor verifies")).toBeVisible();
  await expect(step("Ask Physical Plant once")).toHaveCount(0);
  const [event] = await (await page.request.get("/api/events")).json();
  const view = await (await page.request.get(`/api/events/${event.id}`)).json();
  expect(
    view.guidance.filter((g: { level: number }) => g.level === 2),
  ).toHaveLength(1);
});

test("accessible assistant, keyboard dialog, graph drag and responsive layouts", async ({
  page,
}) => {
  await planned(page);
  await page.screenshot({
    path: "test-results/ripple-gold-desktop.png",
    fullPage: true,
  });
  await audit(page);
  const item = page
    .locator(".pack-item")
    .filter({ hasText: "Ask Physical Plant about the inflatable" });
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

  await page.getByRole("tab", { name: "Details", exact: true }).click();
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

  await page.getByRole("tab", { name: "Assistant", exact: true }).click();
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
    await described(page);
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
    await page.getByRole("button", { name: /^Move to Dec / }).click();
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
    // The move made during the outage never happened: the date is still Dec 2.
    await page.getByRole("tab", { name: "Details", exact: true }).click();
    await expect(page.getByLabel("Event date", { exact: true })).toHaveValue(
      "2026-12-02",
    );
  });

test("knowledge, history and every dialog pass accessibility checks", async ({
  page,
}) => {
  test.setTimeout(60000);
  await planned(page);
  await page.getByRole("tab", { name: "Knowledge", exact: true }).click();
  await audit(page);
  await page.getByRole("tab", { name: "History", exact: true }).click();
  await audit(page);
  await page.getByRole("tab", { name: "Details", exact: true }).click();
  await audit(page);
  await page
    .locator(".finding-row")
    .filter({ hasText: "Food and catering" })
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
    .filter({ hasText: "Pay for the shirts another way" })
    .getByRole("button", { name: "Open" })
    .click();
  await audit(page);
  await page.keyboard.press("Escape");
});

test("a mistaken new event can be deleted after confirming; recorded events can't", async ({
  page,
}) => {
  await described(page);
  // The demo event has documents and answers, so it stays on record.
  await expect(page.getByRole("button", { name: "Delete event" })).toHaveCount(
    0,
  );
  await page.getByRole("button", { name: "New event", exact: true }).click();
  // The demo event is also called "New event" until it's described, so wait for what only
  // an empty new event has: a delete button.
  await expect(
    page.getByRole("button", { name: "Delete event" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Delete event" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("can’t be undone");
  await audit(page);
  await dialog.getByRole("button", { name: "Delete event" }).click();
  await expect(
    page.getByRole("heading", { name: "Fall Fest Carnival" }),
  ).toBeVisible();
  await expect(page.locator(".toast")).toContainText("Event deleted");
  expect((await (await page.request.get("/api/events")).json()).length).toBe(1);
});

test("a new event is named from its description, keeps follow-ups, and totals with zero gratuity", async ({
  page,
}) => {
  test.setTimeout(60000);
  await golden(page);
  await page.getByRole("button", { name: "New event", exact: true }).click();
  // The demo event is also called "New event" until it's described, so wait for what only
  // an empty new event has: a delete button.
  await expect(
    page.getByRole("button", { name: "Delete event" }),
  ).toBeVisible();
  const ask = async (text: string) => {
    await page.getByLabel("What are you planning?").fill(text);
    await page.getByRole("button", { name: "Check my plan" }).click();
    await expect(page.locator(".you-said")).toContainText(text.slice(0, 20));
  };
  await ask(
    "Mugs and Movies inside the RHA center on Dec 10, about 120 students. Food from Eagle dining. It's a larger event paid with our own funds.",
  );
  await expect(
    page.getByRole("heading", { name: "Mugs and Movies", exact: true }),
  ).toBeVisible();
  // Campus dining with the organization's own money is an order, not an approval.
  await expect(page.locator(".package")).toContainText(
    "Order through Eagle Dining",
  );
  await expect(page.locator(".package")).not.toContainText("needs approval");
  // A follow-up adds to the plan instead of replacing it.
  await ask("We'll also have a DJ.");
  await expect(page.locator(".package")).toContainText(
    "Order through Eagle Dining",
  );
  // Rename by hand.
  await page.getByRole("button", { name: "Rename event" }).click();
  const nameField = page.getByLabel("Event name", { exact: true });
  await nameField.fill("Mugs & Movies Night");
  await nameField.press("Enter");
  await expect(
    page.getByRole("heading", { name: "Mugs & Movies Night", exact: true }),
  ).toBeVisible();
  // The quote total says what it needs, and 0 is a real answer.
  await page.getByRole("tab", { name: "Details", exact: true }).click();
  await expect(page.getByTestId("quote-total")).toHaveText("Unknown");
  await expect(page.locator(".quote-missing")).toContainText(
    "food & catering, gratuity % and sales tax",
  );
  for (const [label, value] of [
    ["Food & catering amount", "300.00"],
    ["Gratuity percent", "0"],
    ["Sales tax", "0"],
  ]) {
    await page.getByLabel(label).fill(value);
    await page.getByLabel(label).press("Tab");
  }
  await expect(page.getByTestId("quote-total")).toHaveText("$300.00");
  await expect(page.locator(".quote-missing")).toHaveCount(0);
  await audit(page);
});

test("a banned activity asks for a change, and taking it out clears it", async ({
  page,
}) => {
  test.setTimeout(60000);
  await golden(page);
  await page.getByRole("button", { name: "New event", exact: true }).click();
  // The demo event is also called "New event" until it's described, so wait for what only
  // an empty new event has: a delete button.
  await expect(
    page.getByRole("button", { name: "Delete event" }),
  ).toBeVisible();
  const status = page.getByTestId("feasibility-status");
  const ask = async (text: string) => {
    await page.getByLabel("What are you planning?").fill(text);
    await page.getByRole("button", { name: "Check my plan" }).click();
    await expect(page.locator(".you-said")).toContainText(text.slice(0, 20));
  };
  await ask(
    "Winter raffle night in the Hub on Dec 15, 60 students, tickets $5, paid with our own funds.",
  );
  await expect(status).toHaveText("Change the plan first");
  const cant = page.locator(".pack-col.fail");
  await expect(cant).toContainText("Can't do as planned");
  await expect(cant).toContainText("Raffles aren't allowed on campus");
  await expect(cant).toContainText("Not allowed on campus");
  // Selling tickets means a paid campus police officer.
  await expect(page.locator(".package")).toContainText("Pay for a UPD officer");
  await audit(page);
  await ask("No raffle.");
  await expect(status).not.toHaveText("Change the plan first");
  await expect(page.locator(".package")).not.toContainText(
    "Raffles aren't allowed",
  );
});

test("an answer the advisor records counts as verified", async ({ page }) => {
  await planned(page);
  await page.getByLabel("Demo perspective").selectOption("rha-advisor");
  await expect(page.getByLabel("Demo perspective")).toHaveValue("rha-advisor");
  await page
    .locator(".pack-item")
    .filter({ hasText: "Ask Physical Plant about the inflatable" })
    .click();
  await page.getByRole("button", { name: "Record an answer" }).click();
  await page.getByRole("button", { name: "Use demo reply" }).click();
  await page.getByRole("button", { name: "Save to knowledge" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText(
    "recorded and verified by Dr. Jordan Ellis",
  );
  await expect(dialog.getByRole("button", { name: "Verify" })).toHaveCount(0);
  await page.getByLabel("Close dialog").click();
  await expect(page.locator(".package")).toContainText(
    "Follow Physical Plant's answer",
  );
});

test("a similar campus event is a heads-up, never a no", async ({ page }) => {
  await described(page);
  // The campus calendar changes daily, so this test supplies the backend's heads-up itself.
  const clash = (title: string, start: string, suggested: string) => ({
    clashes: [
      {
        title,
        host: "Division of Student Affairs and Student Government Association",
        type: "Social & Entertainment",
        start,
        time: "6 PM",
        url: "https://usm.campusgroups.com/rsvp?id=1",
        campus_wide: true,
      },
    ],
    when: "the same evening",
    suggested_date: suggested,
    source: { fetched_at: "2026-11-09T11:00:00+00:00", count: 400 },
  });
  let calendar = clash(
    "Lighting the Way for the Holidays",
    "2026-12-02T18:00:00-06:00",
    "2026-12-07",
  );
  await page.route("**/api/events/*/assistant", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    json.view.calendar = calendar;
    await route.fulfill({ response, json });
  });
  const ask = async (text: string) => {
    await page.getByLabel("What are you planning?").fill(text);
    await page.getByRole("button", { name: "Check my plan" }).click();
  };
  const status = page.getByTestId("feasibility-status");
  const tip = page.getByRole("note", { name: "Campus calendar heads-up" });

  // Too soon and the evening of a campus tradition: both show, with one date to move to.
  await ask("Let's do Dec 2 at 6 pm.");
  await expect(status).toHaveText("Not possible on this date");
  await expect(tip).toContainText(
    "a similar event, “Lighting the Way for the Holidays”, is happening the same evening",
  );
  await expect(tip).toContainText("campus-wide");
  await expect(tip).toContainText("Dec 7 meets every deadline");
  await expect(tip.getByRole("button")).toHaveCount(0);
  await expect(page.locator(".event-meta")).toContainText("6 PM");
  await audit(page);
  await page.getByRole("button", { name: /^Move to Dec 7/ }).click();
  await expect(page.locator(".event-meta")).toContainText("Dec 7, 2026");

  // A workable date with a clash: only a heads-up, and the verdict stays the same.
  calendar = clash("Winter Social", "2026-12-10T18:00:00-06:00", "2026-12-11");
  await ask("Move it to Dec 10 at 6 pm.");
  await expect(status).toHaveText("Doable, with questions to ask");
  await expect(tip).toContainText("Dec 11 also meets every deadline");
  await tip.getByRole("button", { name: "Use Dec 11" }).click();
  await expect(page.locator(".event-meta")).toContainText("Dec 11, 2026");
});

test("a presentation clicker runs the demo with PageDown or the right arrow", async ({
  page,
}) => {
  await golden(page);
  const status = page.getByTestId("feasibility-status");
  await page.keyboard.press("PageDown");
  await expect(status).toHaveText("Not possible on this date");
  await page.keyboard.press("ArrowRight");
  await expect(status).toHaveText("Doable, with questions to ask");
  // Typing in the plan box is never taken over.
  await page.getByLabel("What are you planning?").fill("About 150 people");
  await page.getByLabel("What are you planning?").press("ArrowRight");
  await expect(
    page.getByRole("tab", { name: "Assistant", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
});
