import { en } from "./en";
import { pl } from "./pl";

export const locales = ["en", "pl"] as const;
export type Locale = (typeof locales)[number];
export type Key = keyof typeof en;

const dictionaries: Record<Locale, Record<Key, string>> = { en, pl };

/** The UI string for a key in a locale. */
export function t(locale: Locale, key: Key): string {
  return dictionaries[locale][key];
}

/** The locale of the current page, from Astro.currentLocale. */
export function localeOf(current: string | undefined): Locale {
  return current === "pl" ? "pl" : "en";
}
