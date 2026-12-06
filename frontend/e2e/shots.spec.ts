import { createHash } from "node:crypto";
import { execSync, spawn } from "node:child_process";
import { readdirSync, readFileSync, unlinkSync } from "node:fs";
import path from "node:path";
import { expect, test, type Locator, type Page } from "@playwright/test";

const out = path.resolve("..", "docs", "screenshots");
const backend = path.resolve("..", "backend");
const python = path.join(backend, ".venv", "Scripts", "python.exe");

const stems = [
  "farmer-mid",
  "farmer-2004",
  "farmer-2020",
  "lender-verify",
  "backtest",
  "harvest",
  "trigger-compare",
  "limits",
  "farmer-answer",
  "api-down",
  "farmer-v2-2004",
  "farmer-v2-2020",
  "lender-v2",
];

test("capture the farmer and lender screens", async ({ page }) => {
  test.setTimeout(360000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("button", { name: /2004/ })).toBeVisible();
  await openLimits(page);
  await shot(page, page.locator("aside"), "limits");

  await runYear(page, "2004");
  await scrub(page, "8");
  await shot(page, page.getByTestId("replay"), "farmer-mid");
  await scrub(page, "21");
  await expect(page.getByTestId("season-banner")).toContainText("30% lower");
  await expect(page.getByText("4,707.35")).toBeVisible();
  await shot(page, page.getByTestId("replay"), "farmer-2004");
  await page.getByRole("button", { name: "What does this chance mean?" }).click();
  await expect(page.getByTestId("ask-answer")).toBeVisible({ timeout: 20000 });
  await expect(page.getByTestId("ask-answer")).toContainText("Answer from fixed rules");
  await shot(page, page.getByTestId("ask-answer"), "farmer-answer");

  await page.getByRole("button", { name: "See the public record" }).click();
  await page.getByRole("button", { name: "Verify" }).click();
  await expect(page.getByTestId("verify-result")).toContainText("Match");
  await shot(page, page.getByTestId("relief-events"), "lender-verify");
  await shot(page, page.getByTestId("backtest-table"), "backtest");
  await shot(page, page.getByTestId("harvest-check"), "harvest");
  await expect(page.getByTestId("trigger-compare")).toContainText("Not a validation");
  await shot(page, page.getByTestId("trigger-compare"), "trigger-compare");

  await page.getByRole("button", { name: "Farmer" }).click();
  await runYear(page, "2020");
  await scrub(page, "21");
  await expect(page.getByTestId("season-banner")).toContainText("No relief this season");
  await shot(page, page.getByTestId("replay"), "farmer-2020");
  expect(await pageOverflow(page)).toEqual([]);

  await page.getByRole("radio", { name: "Seasonal loan, one payment at harvest (v2)" }).check();
  await runYear(page, "2004");
  await scrub(page, "21");
  await expect(page.getByTestId("season-banner")).toContainText("The due date moves 2 months");
  await expect(page.getByTestId("v2-payments")).toContainText("50,333.33");
  await expect(page.getByTestId("v2-assistant-note")).toBeVisible();
  await shot(page, page.getByTestId("replay"), "farmer-v2-2004");
  await page.getByRole("button", { name: "See the public record" }).click();
  await expect(page.getByTestId("v2-card")).toContainText("DEFERRAL, 2 months");
  await page.getByTestId("v2-card").getByRole("button", { name: "Verify" }).click();
  await expect(page.getByTestId("v2-verify-result")).toContainText("Match", { timeout: 20000 });
  await shot(page, page.getByTestId("v2-card"), "lender-v2");
  await page.getByRole("button", { name: "Farmer" }).click();
  await runYear(page, "2020");
  await scrub(page, "21");
  await expect(page.getByTestId("season-banner")).toContainText("No relief this season");
  await expect(page.getByTestId("v2-payments")).toContainText("The due date does not move.");
  await shot(page, page.getByTestId("replay"), "farmer-v2-2020");

  await captureApiDown(page);
  assertUniqueScreenshots();
});

async function openLimits(page: Page) {
  const open = page.getByRole("button", { name: "How this works and its limits" });
  if (await open.count()) await open.click();
  await expect(page.getByRole("button", { name: "Hide how it works" })).toBeVisible();
}

async function shot(page: Page, locator: Locator, stem: string) {
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: width === 1280 ? 900 : 844 });
    await locator.scrollIntoViewIfNeeded();
    await locator.screenshot({ path: path.join(out, `${stem}-${width}.png`) });
  }
}

async function captureApiDown(page: Page) {
  const pid = listeningPid(8000);
  expect(pid, "an API should be listening on port 8000").not.toBeNull();
  execSync(`taskkill /F /PID ${pid}`);
  try {
    await page.goto("/", { waitUntil: "domcontentloaded" });
    const alert = page.getByRole("alert");
    await expect(alert).toContainText("The record service is not running", { timeout: 15000 });
    await shot(page, page.locator("main"), "api-down");
  } finally {
    const env = { ...process.env };
    delete env.GEMINI_API_KEY;
    const child = spawn(python, ["-m", "uvicorn", "app.main:app", "--port", "8000"], {
      cwd: backend,
      detached: true,
      stdio: "ignore",
      env: {
        ...env,
        RPC_URL: process.env.RPC_URL || "http://127.0.0.1:8545",
        DEPLOYMENT_PATH: process.env.DEPLOYMENT_PATH || path.join(backend, "chain", "deployment.json"),
        ORACLE_PRIVATE_KEY: process.env.ORACLE_PRIVATE_KEY || oracleKey(),
      },
    });
    child.unref();
    await waitForPort(8000);
  }
}

function oracleKey(): string {
  const script = readFileSync(path.resolve("..", "scripts", "dev.ps1"), "utf8");
  const found = script.match(/ORACLE_PRIVATE_KEY = "(0x[0-9a-fA-F]+)"/);
  if (!found) throw new Error("scripts/dev.ps1 has no oracle key line");
  return found[1];
}

function listeningPid(port: number): number | null {
  const output = execSync("netstat -ano -p tcp", { encoding: "utf8" });
  const match = output.match(new RegExp(`(?:127\\.0\\.0\\.1|0\\.0\\.0\\.0):${port}\\s+\\S+\\s+LISTENING\\s+(\\d+)`));
  return match ? Number(match[1]) : null;
}

async function waitForPort(port: number) {
  for (let attempt = 0; attempt < 150; attempt += 1) {
    if (listeningPid(port)) return;
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  throw new Error(`port ${port} did not open`);
}

function assertUniqueScreenshots() {
  const expected = new Set(stems.flatMap((stem) => [`${stem}-1280.png`, `${stem}-390.png`]));
  for (const file of readdirSync(out)) {
    if (file.endsWith(".png") && !expected.has(file)) unlinkSync(path.join(out, file));
  }
  const seen = new Map<string, string>();
  const clashes: string[] = [];
  for (const file of [...expected].sort()) {
    const hash = createHash("sha256").update(readFileSync(path.join(out, file))).digest("hex");
    console.log(`${hash}  ${file}`);
    const previous = [...seen.entries()].find(([, value]) => value === hash);
    if (previous) clashes.push(`${file} matches ${previous[0]}`);
    seen.set(file, hash);
  }
  expect(clashes, clashes.join("\n")).toEqual([]);
}

async function runYear(page: Page, year: string) {
  const replay = page.getByTestId("replay");
  const previousLoan = (await replay.count()) ? await replay.getAttribute("data-loan") : "";
  await page.getByRole("button", { name: new RegExp(year) }).click();
  await page.getByRole("button", { name: "Run this season" }).click();
  await expect(replay).toHaveAttribute("data-year", year, { timeout: 90000 });
  await expect(replay).not.toHaveAttribute("data-loan", previousLoan ?? "");
  await expect(page.getByRole("button", { name: "Run this season" })).toBeVisible();
  await expect(page.getByRole("slider", { name: "Week" })).toHaveValue("1");
}

async function scrub(page: Page, week: string) {
  const slider = page.getByRole("slider", { name: "Week" });
  await slider.fill(week);
  await expect(slider).toHaveValue(week);
  await expect(page.getByText(`As of week ${week}`)).toBeVisible();
}

async function pageOverflow(page: Page): Promise<string[]> {
  await page.setViewportSize({ width: 375, height: 812 });
  return page.evaluate(() => {
    const width = document.documentElement.clientWidth;
    const found: string[] = [];
    for (const el of document.querySelectorAll("body *")) {
      let parent = el.parentElement;
      let insideScroll = false;
      while (parent) {
        const overflow = getComputedStyle(parent).overflowX;
        if (overflow === "auto" || overflow === "scroll") {
          insideScroll = true;
          break;
        }
        parent = parent.parentElement;
      }
      if (insideScroll) continue;
      const box = el.getBoundingClientRect();
      if (box.right > width + 2 && box.width > 8) found.push(`${el.tagName} ${(el.textContent || "").slice(0, 48)}`);
      if (found.length >= 6) break;
    }
    return found;
  });
}
