import { test, expect } from "@playwright/test";
import path from "node:path";

const HERO = "Fall Fest Carnival";
const quote = () => path.resolve("../sample_data/rha_quote.pdf");

test("plan, cited requirements, ask once, verify, roles, packet and handover", async ({
  page,
}) => {
  test.setTimeout(90000);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: HERO })).toBeVisible();
  // Reset makes the suite independent of earlier manual exploration.
  await page.getByRole("button", { name: "Reset demo" }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "Golden demo restored" }),
  ).toBeVisible();
  await expect(page.getByTestId("quote-total")).toHaveText("$725.40");
  await expect(page.getByTestId("feasibility-status")).toHaveText(
    "Not feasible as planned",
  );

  // A real PDF upload: the quote updates vendor facts, never the officer's plan.
  await page.locator("input[type=file]").setInputFiles(quote());
  await expect(
    page.getByRole("status").filter({ hasText: "PDF extracted" }),
  ).toBeVisible();
  await expect(page.getByLabel("Venue")).toHaveValue("outdoor_space");
  await page.getByLabel("Food & catering amount").fill("190.00");
  await page.getByLabel("Food & catering amount").press("Tab");
  await expect(page.getByTestId("quote-total")).toHaveText("$640.00");
  await expect(page.locator(".telemetry")).toContainText("0 LLM calls");

  // Every requirement shows its published source.
  await page
    .locator(".finding-row")
    .filter({ hasText: "Food and catering approval" })
    .click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("first right of refusal");
  await expect(dialog).toContainText("Food Purchase Form");
  await expect(
    dialog.getByRole("link", { name: /Open the source/ }).first(),
  ).toHaveAttribute(
    "href",
    /^https:\/\/(www\.)?usm\.(edu|campusgroups\.com)\//,
  );
  await page.getByLabel("Close dialog").click();

  // Time is the first rule: moving the date changes the verdict.
  await page.getByRole("button", { name: /Move to Dec 1/ }).click();
  await expect(page.getByTestId("feasibility-status")).not.toHaveText(
    "Not feasible as planned",
  );

  // Who pays changes what's allowed.
  const gift = page.locator(".finding-row").filter({ hasText: "Gift cards" });
  await expect(gift).toContainText("not with university funds");
  await page.getByLabel("Who pays").selectOption("org_account");
  await expect(gift).toContainText("Ask");
  await page.getByLabel("Who pays").selectOption("university");
  await expect(gift).toContainText("not with university funds");

  // Vendor text never becomes authority.
  await page.getByRole("button", { name: "Load poisoned invoice" }).click();
  await expect(page.locator(".poison-notice")).toContainText(
    "Untrusted instructions ignored",
  );
  await page.getByRole("button", { name: "Confirm the plan" }).click();
  await expect(
    page.getByRole("button", { name: "Plan confirmed", exact: true }),
  ).toBeVisible();

  // Preparation is completed with evidence attached.
  const taxTask = page
    .getByRole("row")
    .filter({ hasText: "Remove quoted sales tax" });
  await taxTask.getByRole("combobox").selectOption("rha-treasurer");
  await taxTask.getByRole("button", { name: "Open" }).click();
  await page.getByLabel("Upload task evidence").setInputFiles(quote());
  await expect(
    page.getByLabel("Task evidence document").locator("option"),
  ).toHaveCount(2);
  await page
    .getByLabel("Task evidence document")
    .selectOption({ label: "rha_quote.pdf" });
  await page.getByRole("button", { name: "Complete preparation" }).click();
  await expect(page.getByRole("dialog").locator(".task-status")).toHaveText(
    "COMPLETED",
  );
  await page.getByLabel("Close dialog").click();

  // Ask once: an unclear rule becomes a recorded office answer.
  await page
    .locator(".finding-row")
    .filter({ hasText: "Inflatable approval" })
    .click();
  await expect(dialog).toContainText("Officer recollection");
  await page.getByRole("button", { name: "Record an answer" }).click();
  await page
    .getByRole("button", { name: "Use the fictional demo reply" })
    .click();
  await page.getByRole("button", { name: "Save to knowledge" }).click();
  await expect(dialog).toContainText("awaiting advisor verification");
  await page.getByLabel("Close dialog").click();

  // A second person verifies it before it counts.
  await page.getByLabel("Demo perspective").selectOption("rha-advisor");
  await page.getByRole("button", { name: "Knowledge & handover" }).click();
  await page.getByRole("button", { name: "Verify", exact: true }).click();
  await expect(page.locator(".knowledge-entry.l2")).toContainText(
    "verified by Dr. Jordan Ellis",
  );
  await page.getByRole("button", { name: "Event plan" }).click();
  await expect(
    page.locator(".finding-row").filter({ hasText: "Inflatable approval" }),
  ).toContainText("Office answered");
  await page
    .getByRole("button", { name: "Record internal review", exact: true })
    .click();
  await expect(page.locator(".review-box")).toContainText(
    "Internal review recorded",
  );
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export draft packet" }).click();
  expect((await download).suggestedFilename()).toContain("draft.zip");

  // Another organization sees none of it.
  await page.getByLabel("Demo perspective").selectOption("ieee-officer");
  await expect(
    page.getByRole("heading", { name: "IEEE Build Night" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Test access permissions" }).click();
  await expect(page.getByRole("dialog")).toContainText("HTTP 403");
  await page.getByLabel("Close dialog").click();

  // The next officer inherits knowledge, not approvals or receipts.
  await page.getByLabel("Demo perspective").selectOption("rha-incoming");
  await expect(page.getByRole("heading", { name: HERO })).toBeVisible();
  await page.getByRole("button", { name: "Knowledge & handover" }).click();
  await page.getByRole("button", { name: "Run access check" }).click();
  await expect(page.getByRole("dialog")).toContainText("HTTP 403");
  await page.getByLabel("Close dialog").click();
  await page
    .locator(".memory-actions")
    .getByRole("button", { name: "Plan next year's event" })
    .click();
  await expect(page.locator(".event-meta")).toContainText("2027");
  await page.reload();
  await page.getByRole("button", { name: "Event plan" }).click();
  await expect(page.locator(".handover-strip")).toContainText("Same knowledge");
  await expect(
    page.getByRole("button", { name: "Confirm the plan" }),
  ).toBeEnabled();
  await expect(page.locator(".task-status.completed")).toHaveCount(0);
  await page.screenshot({
    path: "test-results/ripple-desktop.png",
    fullPage: true,
  });
});

test("responsive workspace remains usable", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: HERO })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Export draft packet" }),
  ).toBeVisible();
  await expect(page.locator(".react-flow")).toHaveCSS("position", "absolute");
  await expect(
    page.locator(".finding-row").filter({ hasText: "Inflatable approval" }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: "test-results/ripple-mobile.png",
    fullPage: true,
  });
});
