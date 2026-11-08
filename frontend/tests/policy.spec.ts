import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Campus policy review: a reviewer changes a rule's number without code, sees the impact on
// recorded events with the exact source passage, approves it, and rolls it back.

async function audit(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  expect(
    results.violations,
    JSON.stringify(
      results.violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      })),
      null,
      2,
    ),
  ).toEqual([]);
}

async function reset(page: Page) {
  await page.request.post("/api/demo/session", {
    data: { user_id: "rha-treasurer" },
  });
  await page.request.post("/api/demo/reset");
  await page.request.post("/api/demo/session", {
    data: { user_id: "rha-treasurer" },
  });
}

// The demo's first two steps, so Fall Fest has a dated plan for the preview to show.
async function plannedEvent(page: Page) {
  await reset(page);
  await page.goto("/");
  await page
    .getByRole("button", { name: "Describe the event", exact: true })
    .click();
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

test.afterEach(async ({ page }) => {
  await reset(page);
});

test("students can't review policy; the reviewer edits, previews, approves and rolls back", async ({
  page,
}) => {
  test.setTimeout(90000);
  await plannedEvent(page);

  // A treasurer is refused, by the server as well as the page.
  expect((await page.request.get("/api/policy/rules")).status()).toBe(403);
  await page.goto("/policy");
  await expect(
    page.getByRole("heading", { name: "Policy review" }),
  ).toBeVisible();
  await audit(page);
  await page
    .getByRole("button", { name: "Sign in as the demo policy reviewer" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Policy rules" }),
  ).toBeVisible();

  await page
    .getByRole("button", { name: /Register the event in Eagle Hub/ })
    .click();
  await expect(
    page.getByRole("heading", { name: "Register the event in Eagle Hub" }),
  ).toBeVisible();
  await audit(page);

  // A threshold edit: no Python, no JSON typing.
  await page.getByRole("button", { name: "New draft" }).click();
  await page
    .getByLabel("cases[special event on campus].then.lead.days")
    .fill("21");
  await page
    .getByLabel("Why (goes into the history)")
    .fill("LSI now asks 3 weeks for special events");
  await page.getByRole("button", { name: "Save draft and preview" }).click();

  const preview = page.getByRole("region", { name: "Impact preview" });
  await expect(preview).toBeVisible();
  await expect(preview).toContainText(
    "cases[special event on campus].then.lead.days",
  );
  await expect(preview).toContainText("four (4) weeks"); // the exact LSI passage
  await expect(preview).toContainText("Fall Fest Carnival");
  await expect(preview).toContainText("Lead time (days): 28 → 21");
  await audit(page);

  await preview
    .getByRole("button", { name: /Approve and publish from/ })
    .click();
  await expect(page.getByRole("status")).toHaveText("Approved and published.");
  const versions = page.getByRole("table").first();
  await expect(
    versions.getByRole("row", { name: /v3 in effect/ }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Roll back to v2" }).click();
  const rollback = page.getByRole("region", { name: "Impact preview" });
  await expect(rollback).toContainText("Lead time (days): 21 → 28");
  await rollback
    .getByRole("button", { name: "Roll back", exact: true })
    .click();
  await expect(page.getByRole("alert")).toContainText("Write the reason first");
  await rollback
    .getByLabel("Reason for the rollback (required)")
    .fill("Handbook change postponed");
  await rollback
    .getByRole("button", { name: "Roll back", exact: true })
    .click();
  await expect(page.getByRole("status")).toHaveText("Rolled back.");
  await expect(
    versions.getByRole("row", { name: /v2 in effect/ }),
  ).toBeVisible();
  await expect(page.getByText("Handbook change postponed")).toBeVisible();
});

test("source changes lists every watched page and passes accessibility checks", async ({
  page,
}) => {
  await reset(page);
  await page.request.post("/api/demo/session", {
    data: { user_id: "policy-admin" },
  });
  await page.goto("/policy");
  await page.getByRole("button", { name: /Source changes/ }).click();
  const section = page.getByRole("region", { name: "Source changes" });
  await expect(section.getByText("No source changes waiting.")).toBeVisible();
  // One row per cited page (13), plus the header row; nothing has been read yet.
  await expect(section.getByRole("row")).toHaveCount(14);
  await expect(section.getByText("not checked").first()).toBeVisible();
  await audit(page);
  // A page the watcher can't read is supplied as a copy saved from the reviewer's browser.
  const sga = "https://www.southernmisssga.org/new-page-26";
  await section.getByLabel(`Upload a saved copy of ${sga}`).setInputFiles({
    name: "sga.html",
    mimeType: "text/html",
    buffer: Buffer.from(
      "<html><body><p>The Student Government Association funds registered student " +
        "organizations each semester through Student Organization Funding.</p>" +
        "<p>No purchases will be made after the date of the event. Copies of all receipts " +
        "from purchases made with the grant funding must be submitted to the SGA Advisor " +
        "no more than two weeks following the event.</p></body></html>",
    ),
  });
  await expect(page.getByRole("status")).toHaveText(
    "Saved copy read. Later copies will be compared with this one.",
  );
  await expect(section.getByText("Saved copy from policy-admin")).toBeVisible();
  await audit(page);
  // The rule page says whether AI proposals are available on this server (a key and online
  // mode), and offers to ask only when they are. Nothing is asked here.
  const { ai_available } = await (
    await page.request.get("/api/policy/rules")
  ).json();
  await page
    .getByRole("button", { name: /Receipts and report for SGA/ })
    .click();
  const ai = page.getByRole("region", { name: "AI proposals" });
  if (ai_available) {
    await expect(
      ai.getByRole("button", { name: "Ask AI for a proposal" }),
    ).toBeDisabled(); // needs a written request first
  } else {
    await expect(ai).toContainText("AI proposals are off");
  }
  await expect(ai).toContainText("No proposals yet.");
});
