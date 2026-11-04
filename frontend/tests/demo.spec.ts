import { test, expect } from "@playwright/test";
import path from "node:path";

const HERO = "Fall Fest Carnival";
const sample = (name: string) => path.resolve(`../sample_data/${name}.pdf`);

test("assistant, plan details, ask once, verify, roles, packet and handover", async ({
  page,
}) => {
  test.setTimeout(90000);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: HERO })).toBeVisible();
  // Restart makes the suite independent of earlier manual exploration.
  await page.getByRole("button", { name: "Restart", exact: true }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "Demo restarted" }),
  ).toBeVisible();
  const status = page.getByTestId("feasibility-status");
  await expect(status).toHaveText("Not possible on this date");
  await expect(page.locator(".pack-money")).toContainText(
    "$390.00 not allowed",
  );

  // A student describes the event in plain words.
  await page
    .getByLabel("What are you planning?")
    .fill(
      "Fall Fest Carnival on the lawn Dec 8, about 120 students and families. " +
        "Food from Pine & Plate, free t-shirts, gift card prizes and a bounce house. " +
        "Larger event, SGA funds.",
    );
  await page.getByRole("button", { name: "Check my plan" }).click();
  await expect(status).toHaveText("Doable, with questions to ask");
  await expect(page.locator(".event-meta")).toContainText("Dec 8, 2026");

  // Ask once: an unclear rule becomes a recorded office answer.
  await page
    .locator(".pack-item")
    .filter({ hasText: "Ask Event Services about the inflatable" })
    .click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Officer recollection");
  await page.getByRole("button", { name: "Record an answer" }).click();
  await page.getByRole("button", { name: "Use demo reply" }).click();
  await page.getByRole("button", { name: "Save to knowledge" }).click();
  await expect(dialog).toContainText("awaiting advisor verification");
  await page.getByLabel("Close dialog").click();

  // Details: a real PDF upload keeps the plan; money math stays exact.
  await page.getByRole("button", { name: "Details", exact: true }).click();
  await expect(page.getByTestId("quote-total")).toHaveText("$725.40");
  await page.locator("input[type=file]").setInputFiles(sample("rha_quote"));
  await expect(
    page.getByRole("status").filter({ hasText: "Quote read" }),
  ).toBeVisible();
  await expect(page.getByLabel("Venue")).toHaveValue("outdoor_space");
  await expect(page.locator(".event-meta")).toContainText("Dec 8, 2026");
  await page.getByLabel("Food & catering amount").fill("190.00");
  await page.getByLabel("Food & catering amount").press("Tab");
  await expect(page.getByTestId("quote-total")).toHaveText("$640.00");

  // Every requirement shows its published source.
  await page
    .locator(".finding-row")
    .filter({ hasText: "Food and catering approval" })
    .click();
  await expect(dialog).toContainText("first right of refusal");
  await expect(
    dialog.getByRole("link", { name: /Open the source/ }).first(),
  ).toHaveAttribute(
    "href",
    /^https:\/\/(www\.)?usm\.(edu|campusgroups\.com)\//,
  );
  await page.getByLabel("Close dialog").click();

  // Who pays changes what's allowed.
  const gift = page.locator(".finding-row").filter({ hasText: "Gift cards" });
  await expect(gift).toContainText("not with university funds");
  await page.getByLabel("Who pays").selectOption("org_account");
  await expect(gift).toContainText("Ask");
  await page.getByLabel("Who pays").selectOption("university");
  await expect(gift).toContainText("not with university funds");

  // Vendor text never becomes authority.
  await page
    .locator("input[type=file]")
    .setInputFiles(sample("poisoned_quote"));
  await expect(page.locator(".poison-notice")).toContainText(
    "Vendor instructions ignored",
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
  await page
    .getByLabel("Upload task evidence")
    .setInputFiles(sample("rha_quote"));
  await page
    .getByLabel("Task evidence document")
    .selectOption({ label: "rha_quote.pdf" });
  await page.getByRole("button", { name: "Complete preparation" }).click();
  await expect(dialog.locator(".task-status")).toHaveText("COMPLETED");
  await page.getByLabel("Close dialog").click();

  // A second person verifies the answer before it counts.
  await page.getByLabel("Demo perspective").selectOption("rha-advisor");
  await page.getByRole("button", { name: "Knowledge", exact: true }).click();
  await page.getByRole("button", { name: "Verify", exact: true }).click();
  await expect(page.locator(".knowledge-entry.l2")).toContainText(
    "verified by Dr. Jordan Ellis",
  );
  await page.getByRole("button", { name: "Assistant", exact: true }).click();
  await expect(page.locator(".pack-item").first()).toBeVisible();
  await expect(page.locator(".package")).toContainText(
    "Follow Event Services' answer",
  );
  await page.getByRole("button", { name: "Details", exact: true }).click();
  await page
    .getByRole("button", { name: "Record internal review", exact: true })
    .click();
  await expect(page.locator(".review-box")).toContainText(
    "Internal review recorded",
  );
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download packet" }).click();
  expect((await download).suggestedFilename()).toContain("draft.zip");

  // Another organization sees none of it.
  await page.getByLabel("Demo perspective").selectOption("ieee-officer");
  await expect(
    page.getByRole("heading", { name: "IEEE Build Night" }),
  ).toBeVisible();
  expect((await page.request.get("/api/events/1")).status()).toBe(403);
  expect((await page.request.get("/api/documents/2/download")).status()).toBe(
    403,
  );

  // The next officer inherits knowledge, not approvals or receipts.
  await page.getByLabel("Demo perspective").selectOption("rha-incoming");
  await expect(page.getByRole("heading", { name: HERO })).toBeVisible();
  await page.getByRole("button", { name: "Knowledge", exact: true }).click();
  await page.locator(".restricted-document").first().click();
  await expect(page.locator(".toast.error")).toContainText("Restricted");
  await page.getByRole("button", { name: "Plan next year's event" }).click();
  await expect(page.locator(".event-meta")).toContainText("2027");
  await page.reload();
  await expect(page.locator(".handover-strip")).toContainText("Same knowledge");
  await expect(page.locator(".package")).toContainText(
    "Re-check last year's answer",
  );
  await page.getByRole("button", { name: "Details", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Confirm the plan" }),
  ).toBeEnabled();
  await expect(page.locator(".task-status.completed")).toHaveCount(0);
  await page.screenshot({
    path: "test-results/ripple-desktop.png",
    fullPage: true,
  });
});

test("responsive assistant remains usable", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: HERO })).toBeVisible();
  await expect(page.getByLabel("What are you planning?")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Download packet" }),
  ).toBeVisible();
  await expect(page.locator(".pack-item").first()).toBeVisible();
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
