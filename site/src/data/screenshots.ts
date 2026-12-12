// Screenshots live in src/assets/screenshots/<locale>/<theme>/<name>.png, where <theme> is
// light or dark (themed) or "any" (one picture for both). scripts/site_screenshots.py writes
// the themed ones; the owner adds the manual ones (plan 031). A missing file shows a placeholder.
export const shots = [
  { name: "main", themed: true, caption: { en: "The timeline with keyframes and a selected range.", pl: "Oś czasu z klatkami kluczowymi i zaznaczonym zakresem." } },
  { name: "zoom", themed: true, caption: { en: "Zoomed in, with the keyframe the clip starts at.", pl: "Przybliżenie z klatką kluczową, od której zacznie się klip." } },
  { name: "settings", themed: true, caption: { en: "Settings: language, theme, cut mode and thumbnails.", pl: "Ustawienia: język, motyw, tryb cięcia i miniatury." } },
  { name: "explorer", themed: false, caption: { en: "Open in Clipper Pro, from the Explorer menu.", pl: "Otwórz w Clipper Pro z menu Eksploratora." } },
  { name: "linux", themed: false, caption: { en: "On Linux, in KDE Plasma.", pl: "Na Linuksie, w KDE Plasma." } },
] as const;
