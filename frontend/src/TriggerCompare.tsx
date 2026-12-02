import { useEffect, useMemo, useState } from "react";
import { getTriggerCompare, previewSchedule } from "./api";
import type { SchedulePreview } from "./types";

const PREVIEW = { principal_cents: 10_000_000, rate_bps: 1200, term: 24, kind: "REDUCTION" as const, value: 3000, start_month: 4 };

type Row = {
  year: number;
  rainfall_mm: number | null;
  rainfall_fired: boolean | null;
  yield_deviation_pct: number | null;
  yield_fired: boolean | null;
  loss_year: boolean | null;
  in_evaluation: boolean;
};

type Counts = {
  evaluation_years: number;
  times_fired: number;
  fire_rate: string | null;
  loss_years: number;
  hits: number | null;
  misses: number | null;
  paid_without_loss: number | null;
  miss_rate: string | null;
  performance?: string | null;
};

type Body = {
  threshold: number;
  thresholds: number[];
  primary_threshold: number;
  trend_method: string;
  rainfall_rule: string;
  yield_rule: string;
  loss_rule: string;
  rows: Row[];
  summary: { rainfall: Counts; yield: Counts };
  findings: string[];
  shows: string[];
  does_not_show: string[];
  fired_set_note: string | null;
  notes: string[];
  label: string;
  sources: { name: string; what?: string; licence?: string }[];
};

type SortKey = "year" | "rainfall_mm" | "yield_deviation_pct";

function pesos(cents: number | undefined): string {
  if (cents === undefined) return "not available";
  return (cents / 100).toLocaleString("en-PH", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function yesNo(value: boolean | null): string {
  if (value === null) return "not available";
  return value ? "yes" : "no";
}

function mm(value: number | null): string {
  if (value === null) return "not available";
  return `${value.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} mm`;
}

const PERFORMANCE_NOTE_ID = "yield-loss-label-note";
const PERFORMANCE_NOTE = "* n/a: this trigger defines the loss label, so these counts would be true by definition and are not a performance measure.";

function definesLossLabel(counts: Counts): boolean {
  const text = counts.performance ?? counts.miss_rate;
  return typeof text === "string" && text.startsWith("n/a");
}

function countText(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "not available";
  return String(value);
}

function Summary({ title, counts, yieldTrigger }: { title: string; counts: Counts; yieldTrigger?: boolean }) {
  return (
    <div>
      <h3 className="font-display text-lg font-bold text-water">{title}</h3>
      <ul className="mt-1 list-disc space-y-1 pl-5 text-sm leading-6">
        <li>Fired {counts.times_fired} {counts.times_fired === 1 ? "time" : "times"} ({counts.fire_rate ?? "not available"}).</li>
        {yieldTrigger ? null : <li>Loss years: {counts.loss_years}.</li>}
      </ul>
    </div>
  );
}

function PerformanceTable({ rainfall, yieldCounts }: { rainfall: Counts; yieldCounts: Counts }) {
  const defined = definesLossLabel(yieldCounts);
  const headers = ["Fired in a loss year", "Loss year, did not fire", "Fired in a year that was not a loss year", "Miss rate"];
  const rainfallCells = [countText(rainfall.hits), countText(rainfall.misses), countText(rainfall.paid_without_loss), countText(rainfall.miss_rate)];
  const yieldCells = defined
    ? ["n/a*", "n/a*", "n/a*", "n/a*"]
    : [countText(yieldCounts.hits), countText(yieldCounts.misses), countText(yieldCounts.paid_without_loss), countText(yieldCounts.miss_rate)];
  return (
    <div className="mt-4">
      <div className="max-w-full overflow-x-auto" tabIndex={0} role="region" aria-label="Trigger performance counts" data-testid="trigger-counts-scroll">
        <table className="w-full text-left text-sm" data-testid="trigger-counts">
          <caption className="sr-only">Trigger performance counts</caption>
          <thead>
            <tr>
              <th scope="col" className="whitespace-normal break-words py-1 pr-3 align-top font-bold">
                <span className="sr-only">Trigger</span>
              </th>
              {headers.map((header) => (
                <th key={header} scope="col" className="whitespace-normal break-words py-1 pr-3 align-top font-bold">
                  {header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr className="border-t border-line">
              <th scope="row" className="whitespace-normal break-words py-1 pr-3 align-top">Rainfall trigger</th>
              {rainfallCells.map((cell, index) => (
                <td key={headers[index]} className="whitespace-normal break-words py-1 pr-3 align-top">{cell}</td>
              ))}
            </tr>
            <tr className="border-t border-line">
              <th scope="row" className="whitespace-normal break-words py-1 pr-3 align-top">Yield trigger</th>
              {yieldCells.map((cell, index) => (
                <td
                  key={headers[index]}
                  className="whitespace-normal break-words py-1 pr-3 align-top"
                  {...(defined ? { "aria-describedby": PERFORMANCE_NOTE_ID } : {})}
                >
                  {cell}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
      {defined ? (
        <p id={PERFORMANCE_NOTE_ID} className="mt-2 text-sm leading-6">
          {PERFORMANCE_NOTE}
        </p>
      ) : null}
    </div>
  );
}

export function TriggerCompare() {
  const [threshold, setThreshold] = useState(-10);
  const [body, setBody] = useState<Body | null>(null);
  const [error, setError] = useState("");
  const [asTable, setAsTable] = useState(false);
  const [sortKey, setSortKey] = useState<SortKey>("year");
  const [sortAsc, setSortAsc] = useState(true);
  const [year, setYear] = useState<number | null>(null);
  const [preview, setPreview] = useState<SchedulePreview | null>(null);

  useEffect(() => {
    let live = true;
    setError("");
    getTriggerCompare<Body>(threshold)
      .then((next) => {
        if (!live) return;
        setBody(next);
        setYear((current) => current ?? next.rows.find((row) => row.in_evaluation)?.year ?? next.rows[0]?.year ?? null);
      })
      .catch(() => {
        if (!live) return;
        setBody(null);
        setError("The comparison could not be loaded.");
      });
    return () => {
      live = false;
    };
  }, [threshold]);

  useEffect(() => {
    let live = true;
    previewSchedule(PREVIEW)
      .then((next) => {
        if (live) setPreview(next);
      })
      .catch(() => {
        if (live) setPreview(null);
      });
    return () => {
      live = false;
    };
  }, []);

  const rows = useMemo(() => {
    const list = [...(body?.rows ?? [])];
    list.sort((left, right) => {
      const a = left[sortKey];
      const b = right[sortKey];
      if (a === null && b === null) return left.year - right.year;
      if (a === null) return 1;
      if (b === null) return -1;
      return sortAsc ? Number(a) - Number(b) : Number(b) - Number(a);
    });
    return list;
  }, [body, sortKey, sortAsc]);

  function sort(next: SortKey) {
    if (next === sortKey) setSortAsc((value) => !value);
    else {
      setSortKey(next);
      setSortAsc(true);
    }
  }

  const selected = rows.find((row) => row.year === year) ?? null;

  return (
    <section className="min-w-0 break-words rounded-2xl border border-line bg-panel p-4" data-testid="trigger-compare">
      <h2 className="font-display text-2xl font-bold text-water">Which trigger matches real losses? (simulation)</h2>
      <p className="mt-2 text-sm leading-6">{body?.label ?? "Exploration on the same data used to define the triggers. Not a validation. Not on-chain."}</p>
      {error ? <p role="alert" className="mt-2 text-sm">{error}</p> : null}
      {body ? (
        <>
          <p className="mt-3 text-sm leading-6">Rainfall trigger: {body.rainfall_rule}. Yield trigger: {body.yield_rule}. Loss years: {body.loss_rule}.</p>
          <p className="mt-1 text-sm leading-6">Trend: {body.trend_method}.</p>
          <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Yield threshold">
            {body.thresholds.map((cut) => (
              <button
                key={cut}
                type="button"
                aria-pressed={cut === threshold}
                onClick={() => setThreshold(cut)}
                className="min-h-11 rounded-xl border border-water px-3 text-sm text-water"
              >
                {cut}%{cut === body.primary_threshold ? " primary" : ""}
              </button>
            ))}
          </div>
          {body.fired_set_note ? <p className="mt-3 text-sm leading-6">{body.fired_set_note}</p> : null}
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Summary title="Rainfall trigger" counts={body.summary.rainfall} />
            <Summary title="Yield trigger" counts={body.summary.yield} yieldTrigger />
          </div>
          <PerformanceTable rainfall={body.summary.rainfall} yieldCounts={body.summary.yield} />
          <div className="mt-4 rounded-xl border border-line p-3" data-testid="trigger-reading">
            <h3 className="font-display text-lg font-bold text-water">What this shows and does not show</h3>
            <h4 className="mt-2 text-sm font-bold">Shows</h4>
            <ul className="mt-1 list-disc space-y-2 pl-5 text-sm leading-6">
              {(body.shows ?? []).map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
            <h4 className="mt-3 text-sm font-bold">Does not show</h4>
            <ul className="mt-1 list-disc space-y-2 pl-5 text-sm leading-6">
              {(body.does_not_show ?? body.findings).map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </div>
          <button
            type="button"
            aria-pressed={asTable}
            onClick={() => setAsTable((value) => !value)}
            className="mt-4 min-h-11 rounded-xl border border-water px-3 text-sm text-water"
          >
            {asTable ? "View as list" : "View as table"}
          </button>
          {asTable ? (
            <div className="mt-3 max-w-full overflow-x-auto" tabIndex={0} role="region" aria-label="Seasons by trigger" data-testid="trigger-year-scroll">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr>
                    <th className="whitespace-normal break-words py-1 pr-3 align-top"><button type="button" className="min-h-11 whitespace-normal break-words text-left" onClick={() => sort("year")}>Year</button></th>
                    <th className="whitespace-normal break-words py-1 pr-3 align-top"><button type="button" className="min-h-11 whitespace-normal break-words text-left" onClick={() => sort("rainfall_mm")}>Rainfall</button></th>
                    <th className="whitespace-normal break-words py-1 pr-3 align-top">Rainfall trigger</th>
                    <th className="whitespace-normal break-words py-1 pr-3 align-top"><button type="button" className="min-h-11 whitespace-normal break-words text-left" onClick={() => sort("yield_deviation_pct")}>Yield deviation</button></th>
                    <th className="whitespace-normal break-words py-1 pr-3 align-top">Yield trigger</th>
                    <th className="whitespace-normal break-words py-1 align-top">Loss year</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr key={row.year} className="border-t border-line">
                      <td className="whitespace-normal break-words py-1 pr-3 align-top">{row.year}</td>
                      <td className="whitespace-normal break-words py-1 pr-3 align-top">{mm(row.rainfall_mm)}</td>
                      <td className="whitespace-normal break-words py-1 pr-3 align-top">{yesNo(row.rainfall_fired)}</td>
                      <td className="whitespace-normal break-words py-1 pr-3 align-top">{row.yield_deviation_pct === null ? "not available" : `${row.yield_deviation_pct}%`}</td>
                      <td className="whitespace-normal break-words py-1 pr-3 align-top">{yesNo(row.yield_fired)}</td>
                      <td className="whitespace-normal break-words py-1 align-top">{yesNo(row.loss_year)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <ul className="mt-3 space-y-2 break-words text-sm leading-6">
              {rows.map((row) => (
                <li key={row.year} className="rounded-xl border border-line p-3">
                  <p className="font-bold">{row.year}</p>
                  <p>Rainfall {mm(row.rainfall_mm)}. Rainfall trigger {yesNo(row.rainfall_fired)}.</p>
                  <p>Yield deviation {row.yield_deviation_pct === null ? "not available" : `${row.yield_deviation_pct}%`}. Yield trigger {yesNo(row.yield_fired)}.</p>
                  <p>Loss year {yesNo(row.loss_year)}.</p>
                </li>
              ))}
            </ul>
          )}
          <div className="mt-4">
            <label className="text-sm" htmlFor="trigger-year">Year for a payment simulation</label>
            <select
              id="trigger-year"
              className="mt-1 min-h-11 w-full rounded-xl border border-line bg-panel px-3"
              value={year ?? ""}
              onChange={(event) => setYear(Number(event.target.value))}
            >
              {rows.map((row) => (
                <option key={row.year} value={row.year}>{row.year}</option>
              ))}
            </select>
            <p className="mt-2 text-sm leading-6">Simulation. Example loan, PHP 100,000. This does not change the recorded loan.</p>
            {selected && preview ? <PaymentEffect row={selected} preview={preview} /> : <p className="mt-2 text-sm">The payment simulation is not available.</p>}
          </div>
          <ul className="mt-4 list-disc space-y-2 pl-5 text-sm leading-6">
            {body.notes.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <p className="mt-3 text-sm leading-6 text-muted">
            {body.sources.map((source) => `${source.what ?? "Source"}: ${source.name}${source.licence ? ` (${source.licence})` : ""}`).join(". ")}.
          </p>
        </>
      ) : null}
    </section>
  );
}

function PaymentEffect({ row, preview }: { row: Row; preview: SchedulePreview }) {
  const before = preview.before.find((item) => item.month === 4);
  const after = preview.after.find((item) => item.month === 4);
  const beforePay = before?.payment_cents;
  const totalBefore = preview.summary.baseline_total_paid_cents;
  const totalRelief = preview.summary.relief_total_paid_cents;

  function line(name: string, fired: boolean | null) {
    if (fired === null || beforePay === undefined) return `${name}: not available.`;
    const payment = fired ? after?.payment_cents : beforePay;
    const total = fired ? totalRelief : totalBefore;
    return `${name}: month 4 payment ${pesos(beforePay)} before / ${pesos(payment)} after. Total repaid ${pesos(totalBefore)} before / ${pesos(total)} after.`;
  }

  return (
    <div className="mt-2 space-y-1 text-sm leading-6" data-testid="trigger-payment">
      <p>{line("Rainfall trigger, simulation", row.rainfall_fired)}</p>
      <p>{line("Yield trigger, simulation", row.yield_fired)}</p>
    </div>
  );
}
