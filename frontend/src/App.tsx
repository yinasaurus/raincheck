import { useEffect, useState } from "react";
import { ApiError, getBacktest, getDemoYears, getRegion, getRisk, getValidation, runDemo, runSeasonalDemo } from "./api";
import { filipinoEnabled, shownLang, t, type Lang } from "./copy";
import { FarmerView } from "./FarmerView";
import { LenderView } from "./LenderView";
import { LimitsPanel } from "./LimitsPanel";
import { isNumber } from "./numbers";
import type { BacktestBody, DemoRun, DemoYear, RegionBody, RiskBody, ValidationBody } from "./types";

type Audience = "farmer" | "lender";

export default function App() {
  const [lang, setLang] = useState<Lang>("en");
  const [audience, setAudience] = useState<Audience>("farmer");
  const [years, setYears] = useState<DemoYear[]>([]);
  const [region, setRegion] = useState<RegionBody | null>(null);
  const [backtest, setBacktest] = useState<BacktestBody | null>(null);
  const [validation, setValidation] = useState<ValidationBody | null>(null);
  const [risk, setRisk] = useState<RiskBody | null>(null);
  const [loadStatus, setLoadStatus] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [selectedYear, setSelectedYear] = useState<number | null>(null);
  const [demo, setDemo] = useState<DemoRun | null>(null);
  const [sessionRelief, setSessionRelief] = useState<DemoRun | null>(null);
  const [loanType, setLoanType] = useState<"v1" | "v2">("v1");
  const [running, setRunning] = useState(false);
  const [runStatus, setRunStatus] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    Promise.allSettled([getDemoYears(), getRegion(), getBacktest(), getRisk(), getValidation()]).then((results) => {
      if (cancelled) return;
      const [yearResult, regionResult, backtestResult, riskResult, validationResult] = results;
      if (yearResult.status === "fulfilled") {
        setYears(yearResult.value.years);
        setSelectedYear(yearResult.value.years[0]?.year ?? null);
      }
      if (regionResult.status === "fulfilled") setRegion(regionResult.value);
      if (backtestResult.status === "fulfilled") setBacktest(backtestResult.value);
      if (riskResult.status === "fulfilled") setRisk(riskResult.value);
      if (validationResult.status === "fulfilled") setValidation(validationResult.value);
      const failed = results.find((result) => result.status === "rejected");
      if (failed && failed.status === "rejected") {
        setLoadStatus(failed.reason instanceof ApiError ? failed.reason.status : 0);
      }
      setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  async function onRun() {
    if (selectedYear === null) return;
    setRunning(true);
    setRunStatus(null);
    try {
      const next = loanType === "v2" ? await runSeasonalDemo(selectedYear) : await runDemo(selectedYear);
      setDemo(next);
      if (next.oracle?.relief_applied && next.oracle.tx_hash) setSessionRelief(next);
    } catch (error) {
      setDemo(null);
      setRunStatus(error instanceof ApiError ? error.status : 0);
    } finally {
      setRunning(false);
    }
  }

  const language = shownLang(lang);
  const place = region?.name && region?.crop ? `${region.name} · ${region.crop}` : t(language, "na");
  const paymentLine = backtest?.payment_line_mm ?? region?.trigger?.proposed_trigger_rainfall_mm ?? null;
  const seasonTotal = backtest?.rows?.find((row) => row.year === selectedYear)?.season_total_mm ?? null;

  return (
    <div className="min-h-screen overflow-x-hidden bg-ground text-ink">
      <header className="border-b border-line bg-panel">
        <div className="site-header mx-auto max-w-6xl px-4 py-4">
          <div className="site-brand">
            <h1 className="font-display text-2xl font-bold text-water">{t(language, "name")}</h1>
            <p className="text-sm text-muted">{place}</p>
          </div>
          {filipinoEnabled ? (
            <div className="site-lang flex gap-2 rounded-xl border border-line p-1" role="group" aria-label={t(language, "english")}>
              <button type="button" onClick={() => setLang("en")} className={`min-h-11 rounded-xl px-3 text-sm ${language === "en" ? "bg-ground" : ""}`}>
                {t(language, "english")}
              </button>
              <button type="button" onClick={() => setLang("fil")} className={`min-h-11 rounded-xl px-3 text-sm ${language === "fil" ? "bg-ground" : ""}`}>
                {t(language, "filipino")}
              </button>
            </div>
          ) : null}
          <div className="site-audience flex gap-2 rounded-xl border border-line p-1" role="group" aria-label={t(language, "farmer")}>
            <button type="button" onClick={() => setAudience("farmer")} className={`min-h-11 rounded-xl px-3 text-sm ${audience === "farmer" ? "bg-water text-panel" : "text-ink"}`}>
              {t(language, "farmer")}
            </button>
            <button type="button" onClick={() => setAudience("lender")} className={`min-h-11 rounded-xl px-3 text-sm ${audience === "lender" ? "bg-water text-panel" : "text-ink"}`}>
              {t(language, "lender")}
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto grid max-w-6xl gap-6 px-4 py-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0">
          {loadStatus === 0 || loadStatus === 503 ? (
            <p role="alert" className="mb-3 text-sm text-ink">
              {t(language, "down")}
            </p>
          ) : null}
          {loading ? (
            <div aria-busy="true" aria-label={t(language, "loading")} className="space-y-3">
              <div className="h-24 animate-pulse rounded-2xl bg-line" />
              <div className="h-24 animate-pulse rounded-2xl bg-line" />
              <div className="h-24 animate-pulse rounded-2xl bg-line" />
            </div>
          ) : audience === "farmer" ? (
            <FarmerView
              lang={language}
              years={years}
              selectedYear={selectedYear}
              onSelect={setSelectedYear}
              onRun={() => void onRun()}
              running={running}
              runStatus={runStatus}
              demo={demo}
              seasonTotal={isNumber(seasonTotal) ? seasonTotal : null}
              paymentLine={paymentLine}
              onOpenRecord={() => setAudience("lender")}
              loanType={loanType}
              onLoanType={(next) => {
                setLoanType(next);
                setDemo(null);
              }}
            />
          ) : (
            <LenderView lang={language} demo={demo} backtest={backtest} validation={validation} risk={risk} runStatus={runStatus} sessionRelief={sessionRelief} />
          )}
        </div>
        <LimitsPanel lang={language} />
      </main>
    </div>
  );
}
