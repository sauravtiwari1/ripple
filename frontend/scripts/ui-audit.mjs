// UI audit against Vercel's Web Interface Guidelines, run in a real browser.
// Checks every visible control on every tab for: a hit target of at least 24px (1440px and 390px),
// a hover change, a visible keyboard focus ring that isn't covered by the header or demo bar,
// plus sideways overflow, the Geist font, tabular numerals and reduced motion.
//
// It RESETS the demo data on the server you point it at, so use a disposable stack:
//   node scripts/ui-audit.mjs http://127.0.0.1:3001
import { chromium } from "@playwright/test";

const base = process.argv[2];
if (!base) {
  console.error("Usage: node scripts/ui-audit.mjs <app-url>   (resets that app's demo data)");
  process.exit(2);
}
const browser = await chromium.launch();
const findings = [];
const flag = (area, message) => findings.push(`${area}: ${message}`);
const tabs = ["Assistant", "Details", "Knowledge", "History"];

async function fresh(context) {
  const page = await context.newPage();
  await page.request.post(`${base}/api/demo/session`, { data: { user_id: "rha-treasurer" } });
  await page.request.post(`${base}/api/demo/reset`);
  await page.request.post(`${base}/api/demo/session`, { data: { user_id: "rha-treasurer" } });
  await page.goto(base);
  await page.getByTestId("feasibility-status").waitFor();
  return page;
}

// 1. Hit targets and overflow.
for (const width of [1440, 390]) {
  const context = await browser.newContext({ viewport: { width, height: 900 } });
  const page = await fresh(context);
  for (const tab of tabs) {
    await page.getByRole("tab", { name: tab, exact: true }).click();
    await page.waitForTimeout(500);
    const result = await page.evaluate(() => {
      const name = (el) =>
        `${el.tagName.toLowerCase()} "${(el.getAttribute("aria-label") || el.textContent || "").replace(/\s+/g, " ").trim().slice(0, 40)}"`;
      const small = [];
      const selector = 'button, a[href], select, textarea, input:not([type=hidden]), summary, [role="tab"]';
      for (const el of document.querySelectorAll(selector)) {
        if (el.closest(".react-flow__controls, .react-flow__attribution") || el.hidden) continue;
        const target = el.matches(".chip input, .evidence-upload input") ? el.parentElement : el;
        const box = target.getBoundingClientRect();
        if (!box.width || !box.height) continue;
        if (box.width < 24 || box.height < 24) small.push(`${name(target)} ${Math.round(box.width)}x${Math.round(box.height)}`);
      }
      return { small, overflow: document.documentElement.scrollWidth - innerWidth };
    });
    for (const s of result.small) flag(`target <24px @${width} ${tab}`, s);
    if (result.overflow > 0) flag(`overflow @${width} ${tab}`, `${result.overflow}px wider than the viewport`);
  }
  await context.close();
}

// 2. Hover feedback.
{
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await fresh(context);
  for (const tab of tabs) {
    await page.getByRole("tab", { name: tab, exact: true }).click();
    await page.waitForTimeout(500);
    const controls = await page.$$(
      "main button:not(:disabled), main a[href], main select:not(:disabled), main summary, .topbar a, .topbar select, .demo-guide button:not(:disabled)",
    );
    for (const control of controls) {
      const shown = await control.evaluate((el) => {
        const box = el.getBoundingClientRect();
        return box.width > 0 && box.height > 0 && !el.closest(".react-flow__controls");
      });
      if (!shown) continue;
      const label = await control.evaluate((el) => `${el.tagName.toLowerCase()} "${(el.getAttribute("aria-label") || el.textContent || "").trim().slice(0, 40)}"`);
      const snapshot = () =>
        control.evaluate((el) => {
          const styles = (e) => {
            if (!e) return "";
            const c = getComputedStyle(e);
            return [c.backgroundColor, c.color, c.borderColor, c.boxShadow, c.transform, c.textDecorationLine].join("|");
          };
          return styles(el) + styles(el.querySelector("svg")) + styles(el.closest("tr"));
        });
      await page.mouse.move(2, 890);
      await control.scrollIntoViewIfNeeded().catch(() => {});
      await page.waitForTimeout(140);
      const before = await snapshot();
      try {
        await control.hover({ timeout: 800 });
      } catch {
        flag(`hover ${tab}`, `${label} could not be hovered (covered?)`);
        continue;
      }
      await page.waitForTimeout(180);
      if (before === (await snapshot())) flag(`hover ${tab}`, `${label} has no hover change`);
    }
  }
  await context.close();
}

// 3. Keyboard focus: a visible ring, never hidden under the sticky header or the demo bar.
{
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await fresh(context);
  for (const tab of tabs) {
    await page.getByRole("tab", { name: tab, exact: true }).click();
    await page.waitForTimeout(400);
    await page.getByRole("tab", { name: tab, exact: true }).focus();
    const seen = new Set();
    for (let i = 0; i < 70; i++) {
      await page.keyboard.press("Tab");
      await page.waitForTimeout(60);
      const info = await page.evaluate(() => {
        const el = document.activeElement;
        if (!el || el === document.body) return null;
        const ring = (e) => {
          if (!e) return false;
          const c = getComputedStyle(e);
          return (c.outlineStyle !== "none" && parseFloat(c.outlineWidth) >= 1) || /rgb/.test(c.boxShadow);
        };
        const holder = el.closest(".chip, .money-field, .composer, .evidence-upload");
        const box = el.getBoundingClientRect();
        const x = Math.min(Math.max(box.left + box.width / 2, 1), innerWidth - 1);
        const y = Math.min(Math.max(box.top + Math.min(box.height / 2, 12), 1), innerHeight - 1);
        const top = document.elementFromPoint(x, y);
        const covered = top && !el.contains(top) && !top.contains(el) && !(holder && holder.contains(top));
        return {
          id: `${el.tagName.toLowerCase()} "${(el.getAttribute("aria-label") || el.textContent || "").trim().slice(0, 40)}"`,
          visible: ring(el) || ring(holder),
          covered: covered && !el.closest(".demo-guide"),
        };
      });
      if (!info || seen.has(info.id)) continue;
      seen.add(info.id);
      if (!info.visible) flag(`focus ${tab}`, `${info.id} has no visible focus ring`);
      if (info.covered) flag(`focus ${tab}`, `${info.id} is covered by another element`);
    }
  }
  await context.close();
}

// 4. Font, tabular numerals and reduced motion.
{
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" });
  const page = await fresh(context);
  const result = await page.evaluate(async () => {
    await document.fonts.ready;
    const probe = document.createElement("span");
    probe.style.cssText = "position:absolute;visibility:hidden;font:600 24px 'Geist Variable';font-variant-numeric:tabular-nums";
    document.body.append(probe);
    probe.textContent = "111111";
    const ones = probe.getBoundingClientRect().width;
    probe.textContent = "000000";
    const zeros = probe.getBoundingClientRect().width;
    probe.remove();
    return {
      geist: document.fonts.check("14px 'Geist Variable'"),
      tabular: Math.abs(ones - zeros) < 0.5,
      motion: getComputedStyle(document.querySelector(".pack-item")).transitionDuration,
    };
  });
  if (!result.geist) flag("font", "Geist did not load");
  if (!result.tabular) flag("font", "tabular numerals are not equal width");
  if (!/^(0s|1e-05s|0\.01ms)$/.test(result.motion)) flag("motion", `reduced motion still transitions (${result.motion})`);
  await context.close();
}

await browser.close();
console.log(`${findings.length} finding(s)`);
for (const finding of findings) console.log(` - ${finding}`);
// Expected: the already-selected "Offices" graph view has no hover change (clicking it does nothing).
