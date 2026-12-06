import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
});

test("play advances the week", async ({ page }) => {
  await openFarmer(page);
  await runYear(page, "2004");
  await page.getByRole("button", { name: "Play" }).click();
  await expect(page.getByRole("slider", { name: "Week" })).not.toHaveValue("1", { timeout: 5000 });
  await page.getByRole("button", { name: "Pause" }).click();
});

test("the what-if slider asks for a preview and updates the result", async ({ page }) => {
  await openFarmer(page);
  await runYear(page, "2004");
  const slider = page.getByRole("slider", { name: "End-of-season rainfall" });
  await expect(slider).toHaveValue("1243.9");
  await expect(page.getByTestId("what-if")).toContainText("Your next 3 payments are 30% lower.");
  await slider.scrollIntoViewIfNeeded();
  const preview = page.waitForRequest((request) => request.url().includes("/api/schedule/preview"), { timeout: 15000 });
  await dragSlider(page, slider, 1243.9, 1100);
  await expect(slider).not.toHaveValue("1243.9");
  const request = await preview;
  expect(request.url()).toContain("/api/schedule/preview");
  await expect(page.getByTestId("what-if")).toContainText("Relief would apply");
  await expect(page.getByTestId("what-if")).toContainText("4,707.35");
});

test("Filipino stays hidden until it is enabled", async ({ page }) => {
  await openFarmer(page);
  await expect(page.getByRole("button", { name: "Filipino" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Pumili ng season" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Pick a season" })).toBeVisible();
  await expect(page.getByText("Crop: wet-season rice, June to October")).toBeVisible();
});

test("the limits panel hides and opens again", async ({ page }) => {
  await openFarmer(page);
  await expect(page.getByText("wet-season rice (June to October)")).toBeVisible();
  await expect(page.getByText("does not cover multi-year crops such as coconut")).toBeVisible();
  await expect(page.getByText("This is a prototype and a simulation.")).toBeVisible();
  await page.getByRole("button", { name: "Hide how it works" }).click();
  const opener = page.getByRole("button", { name: "How this works and its limits" });
  await expect(opener).toBeVisible();
  await expect(page.getByText("This is a prototype and a simulation.")).toHaveCount(0);
  await opener.click();
  await expect(page.getByText("This is a prototype and a simulation.")).toBeVisible();
});

test("lender copy and verify", async ({ page }) => {
  await openFarmer(page);
  await runYear(page, "2004");
  await page.getByRole("button", { name: "See the public record" }).click();
  await expect(page.getByRole("heading", { name: "Current season status" })).toBeVisible();
  await page.getByRole("button", { name: "Copy" }).first().click();
  await expect(page.getByRole("button", { name: "Copied" }).first()).toBeVisible();
  await page.getByRole("button", { name: "Verify" }).click();
  await expect(page.getByTestId("verify-result")).toContainText("Match", { timeout: 20000 });
});

test("the 26-season table shows the harvest beside each season", async ({ page }) => {
  await openFarmer(page);
  await expect(page.getByText("not a proven predictor of yield loss")).toHaveCount(0);
  await page.getByRole("button", { name: "Lender and auditor" }).click();
  await expect(page.getByText("wet-season rice (June to October)")).toBeVisible();
  await expect(page.getByTestId("harvest-2004")).toHaveText("+12%");
  await expect(page.getByTestId("harvest-2017")).toHaveText("+2%");
  await expect(page.getByTestId("harvest-2026")).toHaveText("not available");
  await expect(page.getByTestId("harvest-source")).toHaveText("source: PhilRice PalayStat, not used by the model or the trigger");
  const card = page.getByTestId("harvest-check");
  await expect(card).toContainText("Does rainfall match real harvests?");
  await expect(card).toContainText("not a proven predictor of yield loss here");
  await expect(card.getByRole("img")).toBeVisible();
  await card.getByRole("button", { name: "View as table" }).click();
  await expect(card.getByRole("table")).toContainText("2015");
  await expect(card).toContainText("palaystat.philrice.gov.ph");
  await expect(card).toContainText("Philippine Statistics Authority");
  await expect(card).toContainText("https://openstat.psa.gov.ph/Terms");
  await expect(card).toContainText("rounded to 0.01 tonnes per hectare");
  await expect(card).toContainText("The sample is small");
});

test("the farmer flow works from the keyboard", async ({ page }) => {
  await openFarmer(page);
  await focusByText(page, "2004");
  await page.keyboard.press("Enter");
  await focusByText(page, "Run this season");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("replay")).toHaveAttribute("data-year", "2004", { timeout: 90000 });
  await focusByLabel(page, "Week");
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("slider", { name: "Week" })).toHaveValue("2");
  await expect(page.getByText("As of week 2")).toBeVisible();
  await focusByText(page, "Play");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("slider", { name: "Week" })).not.toHaveValue("2", { timeout: 5000 });
});

test("the seasonal loan works from the keyboard", async ({ page }) => {
  await openFarmer(page);
  await focusRadio(page, "Monthly instalments (v1 example)");
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("radio", { name: "Seasonal loan, one payment at harvest (v2)" })).toBeChecked();
  await focusByText(page, "2004");
  await page.keyboard.press("Enter");
  await focusByText(page, "Run this season");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("replay")).toHaveAttribute("data-year", "2004", { timeout: 180000 });
  await focusByLabel(page, "Week");
  await page.keyboard.press("End");
  await expect(page.getByRole("slider", { name: "Week" })).toHaveValue("21");
  await expect(page.getByTestId("season-banner")).toContainText("The due date moves 2 months");
  await expect(page.getByTestId("v2-payments")).toContainText("50,500.00");
  await expect(page.getByTestId("v2-assistant-note")).toBeVisible();
  await expect(page.getByTestId("v2-chance-note")).toHaveText("The chance estimate is shown in the monthly example.");
  await expect(page.getByText("Chance of relief")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "What does this chance mean?" })).toHaveCount(0);
  await focusByText(page, "2020");
  await page.keyboard.press("Enter");
  await focusByText(page, "Run this season");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("replay")).toHaveAttribute("data-year", "2020", { timeout: 180000 });
  await focusByLabel(page, "Week");
  await page.keyboard.press("End");
  await expect(page.getByTestId("season-banner")).toContainText("No relief this season");
  await expect(page.getByTestId("v2-payments")).toContainText("The due date does not move.");
});

test("axe finds no serious issues on the seasonal loan at 390 and 1280", async ({ page }) => {
  await openFarmer(page);
  await page.getByRole("radio", { name: "Seasonal loan, one payment at harvest (v2)" }).check();
  await runYear(page, "2004");
  await page.getByRole("slider", { name: "Week" }).fill("21");
  await expect(page.getByTestId("season-banner")).toContainText("The due date moves 2 months");
  const found = [];
  for (const width of [390, 1280]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    const results = await new AxeBuilder({ page }).analyze();
    for (const violation of results.violations) {
      found.push({
        width,
        view: "seasonal-farmer",
        id: violation.id,
        impact: violation.impact,
        help: violation.help,
        nodes: violation.nodes.slice(0, 3).map((node) => node.target.join(" ")),
      });
    }
  }
  await page.getByRole("button", { name: "See the public record" }).click();
  await expect(page.getByTestId("v2-card")).toContainText("ILLUSTRATIVE");
  for (const width of [390, 1280]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    const results = await new AxeBuilder({ page }).analyze();
    for (const violation of results.violations) {
      found.push({
        width,
        view: "seasonal-lender",
        id: violation.id,
        impact: violation.impact,
        help: violation.help,
        nodes: violation.nodes.slice(0, 3).map((node) => node.target.join(" ")),
      });
    }
  }
  console.log(`AXE_V2 ${JSON.stringify(found)}`);
  expect(found).toEqual([]);
});

test("axe finds no serious issues at 390 and 1280", async ({ page }) => {
  await openFarmer(page);
  await expect(page.getByText("wet-season rice (June to October)")).toBeVisible();
  const found = [];
  for (const width of [390, 1280]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    const results = await new AxeBuilder({ page }).include("aside").analyze();
    for (const violation of results.violations) {
      found.push({
        width,
        view: "limits",
        id: violation.id,
        impact: violation.impact,
        help: violation.help,
        nodes: violation.nodes.slice(0, 3).map((node) => node.target.join(" ")),
      });
    }
  }
  await runYear(page, "2004");
  await page.getByRole("slider", { name: "Week" }).fill("21");
  await expect(page.getByTestId("season-banner")).toContainText("30% lower");
  await page.getByRole("button", { name: "What does this chance mean?" }).click();
  await expect(page.getByTestId("ask-answer")).toBeVisible({ timeout: 20000 });
  for (const width of [390, 1280]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    const results = await new AxeBuilder({ page }).analyze();
    for (const violation of results.violations) {
      found.push({
        width,
        view: "farmer-answer",
        id: violation.id,
        impact: violation.impact,
        help: violation.help,
        nodes: violation.nodes.slice(0, 3).map((node) => node.target.join(" ")),
      });
    }
  }
  await page.getByRole("button", { name: "See the public record" }).click();
  await page.getByRole("button", { name: "Audit note" }).click();
  await expect(page.getByTestId("audit-note")).toContainText("mm", { timeout: 20000 });
  for (const width of [390, 1280]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    const results = await new AxeBuilder({ page }).analyze();
    for (const violation of results.violations) {
      found.push({
        width,
        view: "lender-audit",
        id: violation.id,
        impact: violation.impact,
        help: violation.help,
        nodes: violation.nodes.slice(0, 3).map((node) => node.target.join(" ")),
      });
    }
  }
  console.log(`AXE ${JSON.stringify(found)}`);
  expect(found).toEqual([]);
});

test("lender text is not clipped at 375 and 1280", async ({ page }) => {
  await openFarmer(page);
  await page.getByRole("button", { name: "Lender and auditor" }).click();
  const card = page.getByTestId("trigger-compare");
  await expect(card.getByText("n/a*", { exact: true }).first()).toBeVisible({ timeout: 20000 });
  const note = card.locator("#yield-loss-label-note");
  await expect(note).toHaveText("* n/a: this trigger defines the loss label, so these counts would be true by definition and are not a performance measure.");
  await expect(card.locator("td[aria-describedby='yield-loss-label-note']")).toHaveCount(4);
  for (const width of [375, 390, 1280]) {
    await settleLayout(page, width, width === 1280 ? 900 : width === 390 ? 844 : 812);
    expect(await clippedText(page)).toEqual([]);
  }
  await card.getByRole("button", { name: "View as table" }).click();
  await expect(card.getByTestId("trigger-year-scroll")).toBeVisible();
  for (const width of [375, 390, 1280]) {
    await settleLayout(page, width, width === 1280 ? 900 : width === 390 ? 844 : 812);
    expect(await clippedText(page)).toEqual([]);
  }
});

test("prefers-reduced-motion leaves no running animation", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openFarmer(page);
  await runYear(page, "2004");
  const running = await page.evaluate(() =>
    document.getAnimations().filter((animation) => {
      const duration = Number(animation.effect?.getComputedTiming().duration ?? 0);
      return duration > 50 && animation.playState === "running";
    }).length,
  );
  expect(running).toBe(0);
  const scroll = await page.evaluate(() => getComputedStyle(document.documentElement).scrollBehavior);
  expect(scroll === "auto" || scroll === "").toBe(true);
});

async function settleLayout(page: Page, width: number, height: number) {
  await page.setViewportSize({ width, height });
  await page.evaluate(async () => {
    await document.fonts.ready;
  });
  await expect(page.getByRole("heading", { name: "Loan terms and caps" })).toBeVisible();
  await expect(page.getByTestId("trigger-compare").getByText("n/a*", { exact: true }).first()).toBeVisible();
  await page.waitForFunction(() => {
    const shell = document.querySelector<HTMLElement>(".min-h-screen");
    if (!shell) return false;
    return shell.scrollWidth <= shell.clientWidth + 1;
  });
}

async function clippedText(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const found: string[] = [];
    for (const el of document.querySelectorAll<HTMLElement>("body *")) {
      const style = getComputedStyle(el);
      if (style.display === "none" || style.visibility === "hidden") continue;
      const rect = el.getBoundingClientRect();
      if (rect.width <= 1 || rect.height <= 1) continue;
      const text = (el.innerText || "").replace(/\s+/g, " ").trim();
      if (!text) continue;
      const hidden = style.overflow === "hidden" || style.overflowX === "hidden" || style.overflowY === "hidden";
      if (!hidden) continue;
      if (el.scrollWidth > el.clientWidth + 1) found.push(`${el.tagName} ${text.slice(0, 80)}`);
      if (found.length >= 8) break;
    }
    return found;
  });
}

async function openFarmer(page: Page) {
  await page.goto("/");
  await expect(page.getByRole("button", { name: /2004/ })).toBeVisible();
}

async function runYear(page: Page, year: string) {
  const replay = page.getByTestId("replay");
  const previousLoan = (await replay.count()) ? await replay.getAttribute("data-loan") : "";
  await page.getByRole("button", { name: new RegExp(year) }).click();
  await page.getByRole("button", { name: "Run this season" }).click();
  // A busy machine can delay the chain reply. A miss here is a test flake, not a product bug.
  await expect(replay).toHaveAttribute("data-year", year, { timeout: 180000 });
  await expect(replay).not.toHaveAttribute("data-loan", previousLoan ?? "");
}

async function focusByText(page: Page, text: string) {
  for (let step = 0; step < 40; step += 1) {
    const name = await page.evaluate(() => {
      const el = document.activeElement;
      if (!(el instanceof HTMLButtonElement)) return "";
      return (el.textContent ?? "").replace(/\s+/g, " ").trim();
    });
    if (name.includes(text)) return;
    await page.keyboard.press("Tab");
  }
  throw new Error(`Tab did not reach ${text}`);
}

async function focusRadio(page: Page, name: string) {
  for (let step = 0; step < 40; step += 1) {
    const matched = await page.evaluate((wanted) => {
      const el = document.activeElement;
      if (!(el instanceof HTMLInputElement) || el.type !== "radio") return false;
      const label = el.labels?.[0]?.textContent ?? el.getAttribute("aria-label") ?? "";
      return label.replace(/\s+/g, " ").includes(wanted);
    }, name);
    if (matched) return;
    await page.keyboard.press("Tab");
  }
  throw new Error(`Tab did not reach ${name}`);
}

async function focusByLabel(page: Page, label: string) {
  for (let step = 0; step < 40; step += 1) {
    const name = await page.evaluate(() => document.activeElement?.getAttribute("aria-label") ?? "");
    if (name === label) return;
    await page.keyboard.press("Tab");
  }
  throw new Error(`Tab did not reach ${label}`);
}

async function dragSlider(page: Page, slider: ReturnType<Page["getByRole"]>, from: number, to: number) {
  await slider.scrollIntoViewIfNeeded();
  const box = await slider.boundingBox();
  if (!box) throw new Error("slider has no box");
  const xFor = (value: number) => box.x + 8 + ((value - 900) / (2200 - 900)) * (box.width - 16);
  const y = box.y + box.height / 2;
  await page.mouse.move(xFor(from), y);
  await page.mouse.down();
  await page.mouse.move(xFor(to), y, { steps: 20 });
  await page.mouse.up();
}
