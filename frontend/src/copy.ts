import { en, enLimits } from "./copy.en";
import { fil, filLimits, filScopeDraft } from "./copy.fil";

export type Lang = "en" | "fil";
export type CopyKey = keyof typeof en;

/** Off until a native speaker reviews copy.fil.ts. Set VITE_ENABLE_FILIPINO=true to show it. */
export const filipinoEnabled = import.meta.env.VITE_ENABLE_FILIPINO === "true";

export function shownLang(lang: Lang): Lang {
  return filipinoEnabled && lang === "fil" ? "fil" : "en";
}

export function t(lang: Lang, key: CopyKey): string {
  return (shownLang(lang) === "fil" ? fil : en)[key];
}

/** Filipino scope stays unpublished until a native speaker reviews filScopeDraft. */
export const showFilipinoScope = false;

export function limits(lang: Lang): readonly string[] {
  if (shownLang(lang) === "fil") {
    return showFilipinoScope ? [...filLimits, filScopeDraft] : filLimits;
  }
  return enLimits;
}

export { en, fil };
