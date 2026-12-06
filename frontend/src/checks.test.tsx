import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, render, screen, within } from "@testing-library/react";
import { fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "./App";
import { AnswerCaption, AskSeason } from "./ask";
import { LenderView, sessionReliefToShow } from "./LenderView";
import { labelBox, labelBoxesOverlap, TrendChart, type PlacedLabel } from "./charts";
import { filipinoEnabled } from "./copy";
import { en } from "./copy.en";
import { fil } from "./copy.fil";
import { FarmerView } from "./FarmerView";
import { TriggerCompare } from "./TriggerCompare";
import { LimitsPanel } from "./LimitsPanel";
import { BANNED_WORDS, firstChanged, formatAmount, formatMm, formatPercent, reducedWindow, reliefSentence, showDeviation, strictlyBelow, withoutRawProbability } from "./numbers";
import { statusMessage } from "./status";
import type { DemoRun } from "./types";

describe("numbers", () => {
  it("shows the yield gap from the trend, and n/a when the harvest is missing", () => {
    expect(showDeviation(12, "en")).toBe("+12%");
    expect(showDeviation(-25, "en")).toBe("-25%");
    expect(showDeviation(0, "en")).toBe("0%");
    expect(showDeviation(null, "en")).toBe(en.na);
  });

  it("formats millimetres, percents, and amounts", () => {
    expect(formatMm(1363)).toBe("1,363.0 mm");
    expect(formatMm(1243.9)).toBe("1,243.9 mm");
    expect(formatPercent(0.08)).toBe("8%");
    expect(formatPercent(0.5)).toBe("50%");
    expect(formatAmount(470735)).toBe("4,707.35");
    expect(formatAmount(329514)).toBe("3,295.14");
    expect(formatAmount(11297634)).toBe("112,976.34");
    expect(formatAmount(11343680)).toBe("113,436.80");
    expect(formatAmount(46046)).toBe("460.46");
  });

  it("treats the payment line as strictly below", () => {
    expect(strictlyBelow(1362.9, 1363)).toBe(true);
    expect(strictlyBelow(1363, 1363)).toBe(false);
    expect(strictlyBelow(1363.1, 1363)).toBe(false);
  });

  it("reads the first changed payment and the relief window", () => {
    const before = [row(4, 470735), row(5, 470735), row(6, 470735)];
    const after = [row(4, 329514, "reduced 30%"), row(5, 329514, "reduced 30%"), row(6, 329514, "reduced 30%")];
    expect(firstChanged(before, after)).toEqual({ month: 4, before: 470735, after: 329514 });
    expect(reducedWindow(after)).toEqual({ count: 3, percent: 30 });
    expect(reliefSentence("en", 3, 30)).toBe("Your next 3 payments are 30% lower.");
    expect(reliefSentence("fil", 3, 30)).toBe("Your next 3 payments are 30% lower.");
  });
});

const reliefModel = JSON.parse(readFileSync(path.resolve("..", "backend", "models", "relief_loo.json"), "utf8")) as {
  payment_line_mm: number;
  trend: { season_totals_mm: { year: number; season_total_mm: number }[] };
};

describe("season rainfall labels", () => {
  it("keeps label boxes apart at 375px and 1280px", () => {
    for (const width of [375, 1280]) {
      const view = render(
        <TrendChart
          lang="en"
          animate={false}
          width={width}
          line={reliefModel.payment_line_mm}
          totals={reliefModel.trend.season_totals_mm}
          rolling={[]}
        />,
      );
      const labels = [...view.container.querySelectorAll("text[data-label]")].map((node) => {
        const text = node.textContent ?? "";
        const placed: PlacedLabel = {
          text,
          x: Number(node.getAttribute("x")),
          y: Number(node.getAttribute("y")),
          anchor: node.getAttribute("text-anchor") === "end" ? "end" : "start",
        };
        return { text, box: labelBox(placed) };
      });
      const joined = labels.map((label) => label.text).join(" ");
      expect(joined).toContain("2003");
      expect(joined).toContain("2004");
      expect(joined).toContain("2017");
      expect(joined).toContain("1,235");
      expect(joined).toContain("1,244");
      expect(joined).toContain("1,239");
      expect(joined).toContain("Payment line 1,363.0 mm");
      for (let i = 0; i < labels.length; i++) {
        for (let j = i + 1; j < labels.length; j++) {
          expect(
            labelBoxesOverlap(labels[i].box, labels[j].box),
            `${width}px: "${labels[i].text}" overlaps "${labels[j].text}"`,
          ).toBe(false);
        }
      }
      view.unmount();
    }
  });
});

describe("answer labels", () => {
  it("uses the AI label only for a model answer and the fixed-rules label for a template", async () => {
    const model = render(<AnswerCaption source="llm" />);
    expect(model.getByTestId("answer-caption").textContent).toContain("AI-generated from the numbers on this page");
    expect(model.container.textContent).not.toContain("Answer from fixed rules");
    model.unmount();

    const rules = render(<AnswerCaption source="template" />);
    expect(rules.getByTestId("answer-caption").textContent).toBe("Answer from fixed rules and the numbers on this page.");
    expect(rules.container.textContent).not.toContain("AI-generated");
    expect(rules.container.textContent).not.toContain("Gemini");
    rules.unmount();

    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init?: RequestInit) => {
        const body = JSON.parse(String(init?.body ?? "{}")) as { question?: string };
        const source = body.question === "template please" ? "template" : "llm";
        return {
          ok: true,
          json: async () => ({
            answer: "Relief follows the measured rainfall.",
            facts_used: [{ label: "Season", value: "2004" }],
            source,
            note: source === "template" ? "The AI assistant is not connected, so this is a basic answer." : null,
          }),
        };
      }),
    );
    const view = render(<AskSeason season={2004} week={21} />);
    fireEvent.click(screen.getByRole("button", { name: "What does this chance mean?" }));
    let answer = await screen.findByTestId("ask-answer");
    expect(answer.textContent).toContain("AI-generated from the numbers on this page");
    expect(answer.textContent).not.toContain("Answer from fixed rules");
    fireEvent.change(screen.getByRole("textbox", { name: "Ask in a short sentence" }), { target: { value: "template please" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    answer = await screen.findByText("Answer from fixed rules and the numbers on this page.");
    const block = answer.closest("[data-testid='ask-answer']");
    const text = block?.textContent ?? "";
    expect(text).toContain("The AI assistant is not connected, so this is a basic answer.");
    expect(text).not.toContain("AI-generated");
    expect(text).not.toContain("Gemini");
    view.unmount();
    vi.unstubAllGlobals();
  });
});

describe("copy", () => {
  it("uses the same keys in English and Filipino", () => {
    expect(Object.keys(fil).sort()).toEqual(Object.keys(en).sort());
  });

  it("keeps the Filipino draft and hides it until the flag is on", () => {
    expect(filipinoEnabled).toBe(false);
    expect(fil.pick).toBe("Pumili ng season");
    expect(fil.farmer).toBe("Magsasaka");
  });
});

describe("farmer view", () => {
  it("shows the relief banner in English and does not render the Filipino draft", () => {
    for (const lang of ["en", "fil"] as const) {
      const view = render(
        <>
          <FarmerView {...props(lang, true)} />
          <LimitsPanel lang={lang} />
        </>,
      );
      fireEvent.change(screen.getByRole("slider", { name: "Week" }), { target: { value: "21" } });
      const text = view.container.textContent ?? "";
      expect(text).toMatch(/Your next 3 payments are 30% lower/);
      expect(text).not.toContain("Pumili");
      expect(text).not.toContain("Magsasaka");
      expect(text).not.toContain("Linggo");
      expect(text).not.toContain("Payo lamang");
      expect(text).toMatch(/4,707\.35/);
      expect(text).toMatch(/3,295\.14/);
      expect(text).toMatch(/112,976\.34/);
      expect(text).toMatch(/113,436\.80/);
      expect(text).toMatch(/460\.46/);
      expect(text).not.toMatch(/2000-/);
      expect(text).toContain("Crop: wet-season rice, June to October");
      expect(text).not.toContain("Which trigger matches");
      expect(BANNED_WORDS.test(text)).toBe(false);
      view.unmount();
    }
  });

  it("shows the no-relief banner", () => {
    render(<FarmerView {...props("en", false)} />);
    fireEvent.change(screen.getByRole("slider", { name: "Week" }), { target: { value: "21" } });
    expect(screen.getByTestId("season-banner").textContent).toContain(
      "No relief this season: rainfall was above the payment line.",
    );
    expect(screen.getByTestId("season-banner").textContent).toContain(
      "Relief depends only on the final measured rainfall, not on the estimate.",
    );
  });

  it("shows one chance, defaults the slider to the season total, and keeps the status block out", () => {
    cleanup();
    for (const lang of ["en", "fil"] as const) {
      const view = render(<FarmerView {...props(lang, true)} />);
      const root = within(view.container);
      fireEvent.change(root.getByRole("slider", { name: "Week" }), { target: { value: "21" } });
      const text = view.container.textContent ?? "";
      expect(text).not.toContain("Automatic rule");
      expect(text).not.toContain("Pumili");
      expect(text).not.toMatch(/\d\.\d{4}/);
      expect(text).toContain("Chance of relief");
      expect(root.queryByRole("heading", { name: /Latest season|Current season|Where this year stands|Pinakabagong season|Katayuan ng kasalukuyang/ })).toBeNull();
      const replay = view.container.querySelector("[data-testid='replay']");
      expect(replay).not.toBeNull();
      expect(view.container.innerHTML.indexOf("data-testid=\"replay\"")).toBeGreaterThan(-1);
      expect(text.indexOf("2004")).toBeLessThan(text.indexOf("Try a different season total"));
      const rainfall = root.getByRole("slider", { name: "End-of-season rainfall" }) as HTMLInputElement;
      expect(rainfall.value).toBe("1243.9");
      const banner = root.getByTestId("season-banner").textContent ?? "";
      const whatIf = root.getByTestId("what-if").textContent ?? "";
      expect(banner).toContain("Your next 3 payments are 30% lower.");
      expect(whatIf).toContain("Your next 3 payments are 30% lower.");
      view.unmount();
    }
    expect(withoutRawProbability("The chance is 0.9600. Rainfall is 90.0% of normal.")).toBe("Rainfall is 90.0% of normal.");
  });

  it("shows the seasonal loan and keeps the monthly example as the default", () => {
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    const base = props("en", true);
    const seasonalDemo: DemoRun = {
      ...base.demo,
      loan_mode: "v2",
      loan: { principal_cents: 5_000_000, annual_rate_bps: 200, term_months: 4, id: 7 },
      oracle: { relief_applied: true, relief_kind: "DEFERRAL", relief_value: 2, evidence_hash: "0xevidence", tx_hash: "0xabc" },
      severity_percent: "8.7%",
      tier_months: 2,
      extension_months: 2,
      due_at_original_maturity_cents: 5_033_333,
      due_at_extended_maturity_cents: 5_050_000,
      extra_interest_cents: 16_667,
      design_choices: {
        tiers_and_cap: "Tiers and the cap are placeholders, not fitted.",
        viability_label: "ILLUSTRATIVE",
        viability_caveat: "ILLUSTRATIVE. No default data were used.",
        viability: [
          {
            label: "ILLUSTRATIVE",
            extension_months: 2,
            cost_of_funds_bps: 400,
            loss_given_default: "1",
            per_event: "The lender is better off only if relief lowers default by at least 0.3333 percentage points. This is not a finding that it does.",
            per_loan_year: "The lender is better off only if relief lowers default by at least 0.0385 percentage points. This is not a finding that it does.",
          },
        ],
      },
    };
    const seasonal = render(<FarmerView {...base} loanType="v2" demo={seasonalDemo} />);
    fireEvent.change(within(seasonal.container).getByRole("slider", { name: "Week" }), { target: { value: "21" } });
    const text = seasonal.container.textContent ?? "";
    expect(text).toContain("The due date moves 2 months");
    expect(text).toContain("50,333.33");
    expect(text).toContain("50,500.00");
    expect(text).toContain("166.67");
    expect(text).toContain("Example loan: PHP 50,000 at 2% a year, 4 months (ERCA-RCEF example)");
    expect(text).toContain("Simulation on a local test chain");
    expect(text).toContain("Extension lengths are design placeholders, not tested against farm outcomes");
    expect(text).toContain("The explanation box is off in this mode");
    expect(text).toContain("The chance estimate is shown in the monthly example");
    expect(text).not.toContain("Chance of relief");
    expect(text).not.toContain("What does this chance mean?");
    expect(text).not.toContain("4,707.35");
    expect(text).toContain("Crop: wet-season rice, June to October");
    expect(BANNED_WORDS.test(text)).toBe(false);
    seasonal.unmount();

    const monthly = render(<FarmerView {...base} loanType="v1" />);
    fireEvent.change(within(monthly.container).getByRole("slider", { name: "Week" }), { target: { value: "21" } });
    expect(monthly.container.textContent).toContain("4,707.35");
    expect(monthly.container.textContent).toContain("3,295.14");
    expect(monthly.container.textContent).toContain("Chance of relief");
    expect(monthly.container.textContent).not.toContain("The chance estimate is shown in the monthly example");
    expect(monthly.container.textContent).not.toContain("The due date moves 2 months");
    expect((within(monthly.container).getByRole("radio", { name: "Monthly instalments (v1 example)" }) as HTMLInputElement).checked).toBe(true);
    monthly.unmount();

    const quiet: DemoRun = { ...seasonalDemo, year: 2020, rainfall_line: { ...seasonalDemo.rainfall_line, fired: false, observed_rainfall_mm: 1653.8 }, extension_months: 0, tier_months: 0, extra_interest_cents: 0, due_at_extended_maturity_cents: 5_033_333, oracle: { relief_applied: false } };
    const none = render(<FarmerView {...base} loanType="v2" demo={quiet} />);
    fireEvent.change(within(none.container).getByRole("slider", { name: "Week" }), { target: { value: "21" } });
    expect(none.container.textContent).toContain("No relief this season");
    expect(none.container.textContent).toContain("The due date does not move.");
    none.unmount();

    const lender = render(
      <LenderView lang="en" demo={seasonalDemo} backtest={null} validation={null} risk={null} runStatus={null} />,
    );
    const card = within(lender.getByTestId("v2-card"));
    expect(card.getByText(/Severity: 8\.7%/)).toBeTruthy();
    expect(card.getByText(/Tier: 2 months/)).toBeTruthy();
    expect(lender.container.textContent).toContain("DEFERRAL, 2 months");
    expect(lender.container.textContent).toContain("deferral months record this extension");
    expect(lender.container.textContent).toContain("ILLUSTRATIVE");
    expect(lender.container.textContent).toContain("better off only if relief lowers default");
    expect(lender.container.textContent).toContain("not a finding");
    lender.unmount();
    vi.unstubAllGlobals();
  });

  it("shows the record-service message on 503 and plain words on 409", () => {
    const down = render(<FarmerView {...props("en", false)} runStatus={503} />);
    expect(down.container.textContent).toContain("The record service is not running");
    expect(down.container.textContent).toContain(".\\scripts\\dev.ps1");
    expect(statusMessage(0, "en")).toContain("The record service is not running");
    expect(statusMessage(409, "en")).toContain("conflicts with a record that already exists");
    down.unmount();
  });

  it("shows the recovery sentence when the API cannot be reached", async () => {
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
    const view = render(<App />);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("The record service is not running");
    expect(alert.textContent).toContain(".\\scripts\\dev.ps1");
    view.unmount();
    vi.unstubAllGlobals();
  });

  it("keeps the last relief hash visible after a no-relief season", () => {
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    const saved = demoRun(2004, true, "0xabc123");
    const later = demoRun(2020, false, null);
    expect(sessionReliefToShow(later, saved)?.year).toBe(2004);
    expect(sessionReliefToShow(saved, saved)).toBeNull();
    const view = render(
      <LenderView lang="en" demo={later} backtest={null} validation={null} risk={null} runStatus={null} sessionRelief={saved} />,
    );
    const kept = within(view.getByTestId("session-relief"));
    expect(kept.getByText(/season 2004/i)).toBeTruthy();
    expect(view.container.textContent).toContain("0xabc123");
    expect(view.container.textContent).toContain("Season 2020");
    view.unmount();
    vi.unstubAllGlobals();
  });
});

function demoRun(year: number, relief: boolean, hash: string | null): DemoRun {
  return {
    year,
    oracle: {
      relief_applied: relief,
      tx_hash: hash,
      evidence_hash: relief ? "0xevidence" : null,
      season_total_mm: relief ? 1243.9 : 1653.8,
      trigger_mm: 1363,
    },
  };
}

function row(month: number, payment_cents: number, note = ""): { month: number; payment_cents: number; note?: string } {
  return { month, payment_cents, note };
}

function props(lang: "en" | "fil", relief: boolean) {
  const scheduleBefore = [row(1, 470735), row(4, 470735), row(5, 470735), row(6, 470735)];
  const scheduleAfter = relief
    ? [row(1, 470735), row(4, 329514, "reduced 30%"), row(5, 329514, "reduced 30%"), row(6, 329514, "reduced 30%")]
    : scheduleBefore;
  const demo: DemoRun = {
    year: relief ? 2004 : 2020,
    weekly: [
      {
        week_index: 21,
        cumulative_rainfall_mm: relief ? 1243.9 : 1653.8,
        rain_pct_of_normal: 0.9,
        p_relief: relief ? 0.96 : 0.12,
        rule_score: 0.5,
        projected_total_mm: { p10: 1200, p50: 1400, p90: 1600 },
        explanations: {
          en: "By week 21, rainfall so far is 90.0% of normal. The chance the season total ends below the 1363.0 mm payment line is 0.9600. This score is advisory.",
          fil: "Sa ika-21 na linggo, ang ulan sa ngayon ay 90.0% ng normal. Ang posibilidad ay 0.9600. Payo lamang ang markang ito.",
        },
      },
    ],
    rainfall_line: {
      trigger_rainfall_mm: 1363,
      observed_rainfall_mm: relief ? 1243.9 : 1653.8,
      fired: relief,
    },
    loan: { principal_cents: 10_000_000, annual_rate_bps: 1200, term_months: 24 },
    schedule_before: scheduleBefore,
    schedule_after: scheduleAfter,
    summary: {
      baseline_total_paid_cents: 11297634,
      relief_total_paid_cents: relief ? 11343680 : 11297634,
      extra_cost_cents: relief ? 46046 : 0,
      baseline_months: 24,
      relief_months: 24,
    },
  };
  return {
    lang,
    years: [
      { year: 2004, role: "relief", p_relief_by_week: [] },
      { year: 2017, role: "relief", p_relief_by_week: [] },
      { year: 2020, role: "model false alarm, no relief", p_relief_by_week: [] },
    ],
    selectedYear: demo.year,
    onSelect: () => undefined,
    onRun: () => undefined,
    running: false,
    runStatus: null as number | null,
    demo,
    seasonTotal: relief ? 1243.9 : 1653.8,
    paymentLine: 1363,
    onOpenRecord: () => undefined,
  };
}

describe("trigger comparison", () => {
  it("renders the simulation card from mocked rows and leaves the payment preview labelled as a simulation", async () => {
    const compared = {
      threshold: -10,
      thresholds: [-5, -10, -15],
      primary_threshold: -10,
      trend_method: "expanding window fitted on prior years only, minimum 8 prior years",
      rainfall_rule: "season rainfall strictly below 1,363.0 mm",
      yield_rule: "expanding-window deviation <= -10%",
      loss_rule: "expanding-window deviation <= -10%",
      rows: [
        { year: 2004, rainfall_mm: 1243.9, rainfall_fired: true, yield_deviation_pct: 4, yield_fired: false, loss_year: false, in_evaluation: true },
        { year: 2001, rainfall_mm: null, rainfall_fired: null, yield_deviation_pct: null, yield_fired: null, loss_year: null, in_evaluation: false },
      ],
      summary: {
        rainfall: { evaluation_years: 1, times_fired: 1, fire_rate: "1/1", loss_years: 0, hits: 0, misses: 0, paid_without_loss: 1, miss_rate: null },
        yield: { evaluation_years: 1, times_fired: 0, fire_rate: "0/1", loss_years: 0, hits: null, misses: null, paid_without_loss: null, miss_rate: "n/a: this trigger defines the loss label", performance: "n/a: this trigger defines the loss label" },
      },
      shows: ["In the recorded seasons the rainfall rule fired once."],
      does_not_show: ["It pays in those years by definition."],
      fired_set_note: null,
      findings: ["It pays in those years by definition."],
      notes: ["The yield is province-level, not farm-level."],
      label: "Exploration on the same data used to define the triggers. Not a validation. Not on-chain.",
      sources: [{ name: "Philippine Statistics Authority OpenSTAT, as republished by PhilRice PalayStat", what: "Nueva Ecija wet-season palay yield" }],
    };
    const preview = {
      before: [{ month: 4, due: "2001-03-01", payment_cents: 470735 }],
      after: [{ month: 4, due: "2001-03-01", payment_cents: 329514 }],
      summary: { baseline_total_paid_cents: 11297634, relief_total_paid_cents: 11343680 },
    };
    vi.stubGlobal("fetch", (input: string) => {
      const url = String(input);
      const payload = url.includes("trigger-compare") ? compared : preview;
      return Promise.resolve({ ok: true, json: () => Promise.resolve(payload) });
    });
    render(<TriggerCompare />);
    expect(await screen.findByText("Which trigger matches real losses? (simulation)")).toBeTruthy();
    expect(screen.getByText(compared.label)).toBeTruthy();
    expect(screen.getByTestId("trigger-reading").textContent).toContain("What this shows and does not show");
    expect(screen.getByTestId("trigger-reading").textContent).toContain("by definition");
    const marks = screen.getAllByText("n/a*");
    expect(marks.length).toBe(4);
    for (const mark of marks) {
      expect(mark.closest("td")?.getAttribute("aria-describedby")).toBe("yield-loss-label-note");
    }
    expect(document.getElementById("yield-loss-label-note")?.textContent).toBe(
      "* n/a: this trigger defines the loss label, so these counts would be true by definition and are not a performance measure.",
    );
    expect(screen.getByTestId("trigger-counts-scroll").tabIndex).toBe(0);
    fireEvent.click(screen.getByRole("button", { name: "View as table" }));
    const yearScroll = screen.getByTestId("trigger-year-scroll");
    expect(yearScroll.tabIndex).toBe(0);
    expect(yearScroll.className).toContain("overflow-x-auto");
    expect(yearScroll.querySelector("td")?.className).toContain("break-words");
    expect(yearScroll.textContent).not.toContain("ellipsis");
    expect(screen.getByTestId("trigger-compare").textContent).not.toMatch(/better|outperforms|validated|proves|supports|catches|accurate/);
    expect(screen.getAllByText("2001").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/not available/).length).toBeGreaterThan(0);
    const effect = await screen.findByTestId("trigger-payment");
    expect(effect.textContent).toContain("simulation");
    expect(effect.textContent).toContain("4,707.35");
    expect(effect.textContent).toContain("3,295.14");
    expect(effect.textContent).toContain("112,976.34");
    expect(effect.textContent).toContain("113,436.80");
    vi.unstubAllGlobals();
  });
});
