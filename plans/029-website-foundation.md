# Plan 029: `site/` is an Astro + Tailwind project that builds the page skeleton in two themes and two languages, and GitHub Actions checks it on PRs and can deploy it to Pages

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When done, update the status row for this plan
> in `plans/README.md`, unless a reviewer dispatched you and told you they
> maintain the index. **Never commit, push or tag**: the repository owner makes
> GPG-signed commits personally.
>
> **Drift check (run first)**: `git diff --stat cd8ad97..HEAD -- .gitignore .github/workflows scripts/build_common.py CLAUDE.md site`
> Expected: the only differences come from PR #37 (`.github/workflows/release.yml`,
> `scripts/build_common.py`). `site/` must not exist yet. Anything else changed: compare it
> with the "Current state" excerpts; on a mismatch, STOP.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED. It's a new toolchain in the repo (Node, Astro, Tailwind v4). Package versions move fast, so the exact CLI flags or config keys may differ from this plan.
- **Depends on**: PR #37 merged (it adds the fixed release file names to `scripts/build_common.py`); the owner's approval of the mockup `plans/029-website-mockup.html` (given 2026-12-12)
- **Category**: direction
- **Planned at**: commit `cd8ad97`, 2026-12-12
- **Issue**: #38

## Why this matters

Clipper Pro gets a public product website before the repository goes public. It explains the app, offers the downloads, and must be easy to extend: new sections, subpages, translations. The owner chose the stack and the look in a planning session (2026-12-12), and approved a static HTML mockup, `plans/029-website-mockup.html`. This plan builds the foundation that plans 030 (content) and 031 (screenshots and README) build on:
- the Astro project in `site/`;
- the design tokens from the mockup in Tailwind v4;
- the light and dark themes and the EN/PL routing;
- one helper for every internal URL, the SEO tags in the page head;
- the GitHub Actions workflow;
- tests that keep these rules true.

## Owner decisions (fixed; do not reopen)

- **Stack:** Astro, static output, no client JS unless a component needs it. Tailwind CSS v4 for styling. The site lives in `site/` in this repo, as a Node project with `package.json` and `package-lock.json` committed.
- **Hosting:** GitHub Pages at `https://sygnator.github.io/clipper-pro/`, so Astro has `site: "https://sygnator.github.io"` and `base: "/clipper-pro"`. A custom domain may come later; then only `site`, `base` and a `CNAME` file change. Therefore **every internal link and asset URL goes through one helper** (Step 5), and a test fails on any root-relative URL that bypasses `base`.
- **Deploy:** its own workflow `.github/workflows/pages.yml`, triggered by a push to `master` that touches the site, and by `workflow_dispatch`. It builds and uploads with `actions/upload-pages-artifact` and deploys with `actions/deploy-pages`; Pages' source is "GitHub Actions". App releases do not rebuild the site. The repository is **private** until the owner publishes it, and Pages isn't enabled yet. So the deploy job runs only when the repository variable `PAGES_ENABLED` is `true`, which the owner sets on publication day. Until then the workflow only builds and tests.
- **Themes:** light and dark. With no choice saved, the page follows the system (`prefers-color-scheme`), which also works without JS. A toggle in the header saves the choice in `localStorage` under the key `theme` (`"light"` or `"dark"`). A tiny inline script in `<head>` applies the saved choice before the first paint.
- **Languages:** English (default) at `/clipper-pro/` and Polish at `/clipper-pro/pl/`. Astro's built-in i18n, with `prefixDefaultLocale: false`. A language switcher in the header, and `hreflang` alternates. There is no automatic redirect by browser language.
- **Short UI strings** live in one dictionary per locale. Longer content (features, FAQ) comes in plan 030 as Markdown content collections.
- **Structure:** one long page: hero, why, modes, features, gallery, download, FAQ, footer. The header navigation uses anchors (`#features`, `#download`, `#faq`) that work without JS. A shared layout makes a later subpage one file (e.g. `/changelog`).
- **Fonts:** Instrument Sans (text) and JetBrains Mono (timecodes, commands), **self-hosted** through Fontsource packages. No Google Fonts CDN: no third-party requests from the page.

## Current state

- `site/` does not exist. Nothing in the repo is JavaScript today.
- `.gitignore` (root) already ignores `dist/` at any depth, so `site/dist/` is covered. It does **not** ignore `node_modules/` or `.astro/`. Excerpt of the end of the file:

  ```
  # FFmpeg fetched by scripts/fetch_ffmpeg.py
  vendor/

  # Compiled translations (scripts/translations.py build)
  *.qm
  ```
- The Python tools don't look into `site/`:
  - `ruff` respects `.gitignore` and `site/` has no `.py` files;
  - `[tool.pyright] include = ["src", "tests"]`;
  - `[tool.pytest.ini_options] testpaths = ["tests"]`.

  Keep it that way: put no Python files in `site/`.
- After PR #37, `scripts/build_common.py` defines the fixed release file names (the site links to them):

  ```python
  # Release file names carry no version, so .../releases/latest/download/<name> stays a fixed
  # link for the website. The version is in the installer, the exe and Help -> About.
  WINDOWS_PORTABLE_ZIP = "ClipperPro-win64-portable.zip"
  WINDOWS_SETUP_EXE = "ClipperPro-win64-setup.exe"
  LINUX_APPIMAGE = "ClipperPro-x86_64.AppImage"
  ```
  The `publish` job of `.github/workflows/release.yml` uploads these three files and `SHA256SUMS`.
- Existing workflows use `actions/checkout@v4` and set `permissions: contents: read` at the top (`.github/workflows/ci.yml`). Match that style: a top-level `permissions` block, then extra permissions per job.
- **The approved mockup** is `plans/029-website-mockup.html`: one self-contained HTML file with inline CSS and JS. Open it in a browser before you start. Its `:root` block holds the design tokens to port:

  ```css
  :root{
    color-scheme:light dark;
    --bg:light-dark(#ffffff,#111215);
    --band:light-dark(#f1f3f6,#17181b);
    --surface:light-dark(#ffffff,#1d1e22);
    --line:light-dark(#dde0e5,#2c2e34);
    --ink:light-dark(#15171b,#e8eaed);
    --muted:light-dark(#585d66,#9aa0a6);
    --accent:light-dark(#1f6fe5,#4f97ff);
    --accent-ink:#ffffff;
    --accent-soft:light-dark(#e3eeff,#1a2b47);
    --playhead:light-dark(#d32f2f,#ff5252);
    --brand-a:#4f97ff;--brand-b:#1f5fd6;
    --win:light-dark(#e6e7ea,#202124);
    --win-base:light-dark(#ffffff,#17181a);
    --win-btn:light-dark(#fbfbfc,#2b2c30);
    --win-line:light-dark(#c9ccd1,#3a3c41);
    --tick:light-dark(#8c8f94,#6f7378);
    ...
  }
  :root[data-theme=light]{color-scheme:light}
  :root[data-theme=dark]{color-scheme:dark}
  ```
  `light-dark()` picks its first value when `color-scheme` is light and the second when dark. With `color-scheme: light dark` and no `data-theme`, the system decides, so the themes work without JS. This plan ports the tokens, the header, the footer and the hero's text and buttons. Plan 030 ports the remaining sections.
- **The logo** is the app icon. The app draws it in code (`scripts/build_common.py`, `render_icon`): a rounded square with a vertical gradient from `#4f97ff` to `#1f5fd6`, a white play triangle, and a timeline bar with in/out handles. The mockup has it as SVG (100×100 viewBox); copy that markup:

  ```html
  <svg viewBox="0 0 100 100"><defs><linearGradient id="lg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4f97ff"/><stop offset="1" stop-color="#1f5fd6"/></linearGradient></defs><rect x="4" y="4" width="92" height="92" rx="20" fill="url(#lg)"/><path d="M38 18v36l30-18z" fill="#fff"/><rect x="14" y="68" width="72" height="12" rx="4" fill="#fff" fill-opacity=".43"/><rect x="30" y="68" width="40" height="12" fill="#fff"/><rect x="27" y="62" width="6" height="24" rx="2" fill="#fff"/><rect x="67" y="62" width="6" height="24" rx="2" fill="#fff"/></svg>
  ```

## Commands you will need

Run from the repo root unless the command `cd`s. The owner's machine is Windows with Node 26 and npm 11. CI uses Linux.

| Purpose | Command | Expected on success |
|---|---|---|
| Install exactly | `cd site && npm ci` | exit 0 |
| Type and Astro check | `cd site && npm run check` | `0 errors` |
| Build | `cd site && npm run build` | exit 0, `site/dist/index.html` and `site/dist/pl/index.html` exist |
| Site tests | `cd site && npm test` | all pass (run after `build`) |
| Preview | `cd site && npm run preview` | serves `http://localhost:4321/clipper-pro/` |
| Python gate (must stay green) | `.venv\Scripts\python.exe -m ruff check .` ; `.venv\Scripts\python.exe -m ruff format --check .` ; `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe` ; `.venv\Scripts\python.exe -m pytest -q` | all clean, all pass |

## Suggested executor toolkit

- Astro docs: <https://docs.astro.build/en/guides/internationalization/>, <https://docs.astro.build/en/reference/configuration-reference/> (`site`, `base`, `trailingSlash`), <https://docs.astro.build/en/guides/deploy/github/>.
- Tailwind v4 with Vite/Astro: <https://tailwindcss.com/docs/installation/framework-guides/astro>, and `@theme inline` in <https://tailwindcss.com/docs/theme>.

## Scope

**In scope** (create or modify only these):
- `site/` (new): `package.json`, `package-lock.json`, `.nvmrc`, `astro.config.mjs`, `tsconfig.json`, `README.md`, `public/favicon.svg`, `src/styles/global.css`, `src/lib/url.ts`, `src/lib/downloads.ts`, `src/i18n/en.ts`, `src/i18n/pl.ts`, `src/i18n/index.ts`, `src/layouts/Base.astro`, `src/components/Logo.astro`, `src/components/Header.astro`, `src/components/ThemeToggle.astro`, `src/components/LanguageSwitch.astro`, `src/components/Footer.astro`, `src/components/Hero.astro`, `src/components/Home.astro`, `src/pages/index.astro`, `src/pages/pl/index.astro`, `tests/i18n.test.mjs`, `tests/built-html.test.mjs`, `tests/downloads.test.mjs`
- `.github/workflows/pages.yml` (new)
- `.gitignore` (add two lines)
- `CLAUDE.md`: add the site commands to the "Verification" section (Step 10)
- `plans/README.md`: the status row only

**Out of scope** (do NOT touch):
- Anything under `src/`, `tests/`, `scripts/`, `packaging/` and the other workflows. The site reads `scripts/build_common.py` in a test, but never changes it.
- `plans/029-website-mockup.html`: it's the approved reference; don't edit it.
- The why, modes, features, gallery, download and FAQ sections, the hero's interactive app-window demo, the version island and OS detection: plan 030 builds them. Here those sections are empty `<section>`s with their `id` and heading only.
- `robots.txt`: a `robots.txt` under `/clipper-pro/` is ignored by crawlers (it only counts at a host's root), so it waits for a custom domain.
- Open Graph image and `apple-touch-icon`: plan 031 renders them.
- Dependabot: a separate issue after publication.

## Git workflow

- Branch: `feature/38-project-website` (the owner creates or names it; work on the branch you are given).
- Don't commit, push or tag. When done, list the changed files for the owner.

## Steps

### Step 1: Ignore Node's output

Append to `.gitignore` (root), after the `vendor/` block:

```
# The website (site/): npm packages and Astro's generated types. site/dist/ is covered by dist/ above.
node_modules/
.astro/
```

**Verify**: `git check-ignore -v site/node_modules/x site/.astro/x site/dist/x` → three lines, each naming a `.gitignore` rule.

### Step 2: Create the Astro project

Create `site/` by hand; don't use `npm create astro`, because its prompts and templates change between versions.

1. `site/.nvmrc` containing `24` (Node 24 LTS; the owner's Node 26 builds it as well).
2. `site/package.json`:

   ```json
   {
     "name": "clipper-pro-site",
     "private": true,
     "type": "module",
     "scripts": {
       "dev": "astro dev",
       "build": "astro build",
       "preview": "astro preview",
       "check": "astro check",
       "test": "node --test tests/"
     }
   }
   ```
3. From `site/`, install the latest versions (npm writes them into `package.json` and `package-lock.json`):

   ```
   npm install astro @astrojs/sitemap tailwindcss @tailwindcss/vite @fontsource-variable/instrument-sans @fontsource-variable/jetbrains-mono
   npm install --save-dev @astrojs/check typescript
   ```
4. `site/tsconfig.json`:

   ```json
   {
     "extends": "astro/tsconfigs/strict",
     "include": [".astro/types.d.ts", "**/*"],
     "exclude": ["dist"]
   }
   ```
5. `site/astro.config.mjs`:

   ```js
   import { defineConfig } from "astro/config";
   import sitemap from "@astrojs/sitemap";
   import tailwindcss from "@tailwindcss/vite";

   // The site is served from https://sygnator.github.io/clipper-pro/. For a custom domain,
   // change site and base here and add public/CNAME; every link goes through src/lib/url.ts.
   export default defineConfig({
     site: "https://sygnator.github.io",
     base: "/clipper-pro",
     trailingSlash: "always",
     i18n: {
       locales: ["en", "pl"],
       defaultLocale: "en",
       routing: { prefixDefaultLocale: false },
     },
     integrations: [
       sitemap({ i18n: { defaultLocale: "en", locales: { en: "en", pl: "pl" } } }),
     ],
     vite: { plugins: [tailwindcss()] },
   });
   ```

**Verify**: `cd site && npm ci` → exit 0; `git status --short site` lists `package.json`, `package-lock.json`, `.nvmrc`, `astro.config.mjs`, `tsconfig.json` and no `node_modules`.

### Step 3: Design tokens and Tailwind

`site/src/styles/global.css`:
- First the imports, in this order: `@import "tailwindcss";`, `@import "@fontsource-variable/instrument-sans";`, `@import "@fontsource-variable/jetbrains-mono";`.
- Then the mockup's `:root` token block, with `--sans` and `--mono` replaced by the self-hosted families: `"Instrument Sans Variable", system-ui, -apple-system, "Segoe UI", sans-serif` and `"JetBrains Mono Variable", ui-monospace, Consolas, monospace`.
- Then the two `:root[data-theme=…]` rules.
- Then register the tokens for Tailwind utilities with `@theme inline`, so `bg-bg`, `text-ink`, `border-line` and so on follow the theme:

```css
@theme inline {
  --color-bg: var(--bg);
  --color-band: var(--band);
  --color-surface: var(--surface);
  --color-line: var(--line);
  --color-ink: var(--ink);
  --color-muted: var(--muted);
  --color-accent: var(--accent);
  --color-accent-ink: var(--accent-ink);
  --color-accent-soft: var(--accent-soft);
  --color-playhead: var(--playhead);
  --color-brand-a: var(--brand-a);
  --color-brand-b: var(--brand-b);
  --color-win: var(--win);
  --color-win-base: var(--win-base);
  --color-win-btn: var(--win-btn);
  --color-win-line: var(--win-line);
  --color-tick: var(--tick);
  --font-sans: var(--sans);
  --font-mono: var(--mono);
}
```

Then the base rules from the mockup's `*`, `html`, `body`, `a`, `:focus-visible`, `h1,h2,h3`, `code,kbd` rules, under `@layer base`. Last, the theme-specific image helpers, which plans 030 and 031 use to show the light or dark screenshot:

```css
/* An element with .only-dark shows in the dark theme, .only-light in the light one. */
.only-dark { display: none; }
:root[data-theme=dark] .only-dark { display: revert; }
:root[data-theme=dark] .only-light { display: none; }
@media (prefers-color-scheme: dark) {
  :root:not([data-theme=light]) .only-dark { display: revert; }
  :root:not([data-theme=light]) .only-light { display: none; }
}
```

Component markup uses Tailwind utilities with these token names (`bg-surface border border-line rounded-[18px]` etc.). Where a mockup rule is easier to keep as CSS (the timeline ticks, gradients, `::before`/`::after`), use a scoped `<style>` in that component. Don't add a `dark:` variant. The tokens switch by themselves, and `.only-dark`/`.only-light` covers images.

**Verify**: after Step 7, `cd site && npm run build` → exit 0, and `grep -l "light-dark(#ffffff,#111215)" site/dist/_astro/*.css` names one file. Minified CSS may print `light-dark(#fff,#111215)`; grep for `#111215` if the first grep finds nothing.

### Step 4: The dictionaries

`site/src/i18n/en.ts` exports `export const en = { … } as const;` with these keys and English values:

| Key | English |
|---|---|
| `meta.title` | `Clipper Pro: cut video clips losslessly, for Windows and Linux` |
| `meta.description` | `Free, open-source video trimmer. Mark the start and end on a timeline and save the clip in seconds without re-encoding, or frame-exact with a re-encode. For Windows and Linux.` |
| `nav.features` | `Features` |
| `nav.download` | `Download` |
| `nav.faq` | `FAQ` |
| `nav.home` | `Clipper Pro, home` |
| `nav.sections` | `Sections` |
| `theme.toggle` | `Switch between light and dark theme` |
| `lang.label` | `Language` |
| `hero.title` | `Cut a clip out of any video in seconds.` |
| `hero.lede` | `Mark the start and the end on the timeline and save. Losslessly in seconds, or frame-exact with a re-encode. Free and open source, for Windows and Linux.` |
| `hero.download` | `Download for Windows` |
| `hero.other` | `Other downloads` |
| `hero.meta` | `Windows 10 and 11, 64-bit. Linux AppImage.` |
| `section.why` | `Keep the moment, not the whole recording.` |
| `section.modes` | `Two ways to cut. You choose speed or precision.` |
| `section.features` | `Made for the one job of cutting a clip.` |
| `section.gallery` | `See it in action` |
| `section.download` | `Download Clipper Pro` |
| `section.faq` | `Questions` |
| `footer.licence` | `Free software under the GNU GPL v3 or later. It runs FFmpeg, a GPL build, as a separate program. The app carries every licence and the FFmpeg source offer in its licenses folder.` |
| `footer.project` | `Project` |
| `footer.source` | `Source code` |
| `footer.releases` | `Releases` |
| `footer.licences` | `Licences` |
| `footer.help` | `Help` |
| `footer.questions` | `Questions` |
| `footer.issues` | `Report a problem` |
| `footer.name` | `"Clipper Pro" and its logo identify this project and its official builds. The GPL covers the code, not the name: a modified version must use a different name and logo.` |

`site/src/i18n/pl.ts` exports `export const pl: Record<keyof typeof en, string> = { … };`. TypeScript then rejects a missing or extra key at `npm run check`. Polish values:

| Key | Polish |
|---|---|
| `meta.title` | `Clipper Pro: bezstratne przycinanie wideo na Windows i Linux` |
| `meta.description` | `Darmowy program open source do przycinania wideo. Zaznacz początek i koniec na osi czasu i zapisz klip w kilka sekund, bez ponownego kodowania, albo co do klatki z ponownym kodowaniem. Na Windows i Linux.` |
| `nav.features` | `Funkcje` |
| `nav.download` | `Pobierz` |
| `nav.faq` | `Pytania` |
| `nav.home` | `Clipper Pro, strona główna` |
| `nav.sections` | `Sekcje` |
| `theme.toggle` | `Przełącz motyw jasny lub ciemny` |
| `lang.label` | `Język` |
| `hero.title` | `Wytnij fragment z dowolnego filmu w kilka sekund.` |
| `hero.lede` | `Zaznacz początek i koniec na osi czasu i zapisz. Bezstratnie w kilka sekund albo co do klatki z ponownym kodowaniem. Darmowy i otwarty, na Windows i Linux.` |
| `hero.download` | `Pobierz na Windows` |
| `hero.other` | `Inne wersje` |
| `hero.meta` | `Windows 10 i 11, 64-bit. Linux jako AppImage.` |
| `section.why` | `Zachowaj ujęcie, nie całe nagranie.` |
| `section.modes` | `Dwa sposoby cięcia: szybkość albo precyzja.` |
| `section.features` | `Zrobiony do jednego zadania: wyciąć klip.` |
| `section.gallery` | `Zobacz, jak działa` |
| `section.download` | `Pobierz Clipper Pro` |
| `section.faq` | `Pytania` |
| `footer.licence` | `Wolne oprogramowanie na licencji GNU GPL v3 lub nowszej. Uruchamia FFmpeg (wersję GPL) jako osobny program. Aplikacja zawiera wszystkie licencje i ofertę udostępnienia źródeł FFmpeg w folderze licenses.` |
| `footer.project` | `Projekt` |
| `footer.source` | `Kod źródłowy` |
| `footer.releases` | `Wydania` |
| `footer.licences` | `Licencje` |
| `footer.help` | `Pomoc` |
| `footer.questions` | `Pytania` |
| `footer.issues` | `Zgłoś problem` |
| `footer.name` | `„Clipper Pro” i jego logo oznaczają ten projekt i jego oficjalne wydania. GPL obejmuje kod, a nie nazwę: zmodyfikowana wersja musi mieć inną nazwę i logo.` |

`site/src/i18n/index.ts`:

```ts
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
```

**Verify**: after Step 7, `cd site && npm run check` → `0 errors`. Then delete one key from `pl.ts`, re-run → an error naming that key; restore it.

### Step 5: One helper for every internal URL, and the download links

`site/src/lib/url.ts`:

```ts
// Every internal link and asset goes through here, so the site works under a base path
// (https://sygnator.github.io/clipper-pro/) and on a custom domain alike.
const BASE = import.meta.env.BASE_URL.replace(/\/+$/, "");

/** An absolute path under the site's base, e.g. url("favicon.svg") -> "/clipper-pro/favicon.svg". */
export function url(path = ""): string {
  return `${BASE}/${path.replace(/^\/+/, "")}`;
}
```

For a language's home page use `getRelativeLocaleUrl(locale)` from `astro:i18n`, which already includes `base`. In-page anchors (`#download`) need no helper.

`site/src/lib/downloads.ts`:

```ts
// The release files keep fixed names (scripts/build_common.py), so these links always point
// at the latest stable release; /latest skips pre-releases. tests/downloads.test.mjs checks
// that the names match the build script.
export const REPO = "https://github.com/Sygnator/clipper-pro";
export const FILES = {
  setup: "ClipperPro-win64-setup.exe",
  portable: "ClipperPro-win64-portable.zip",
  appimage: "ClipperPro-x86_64.AppImage",
  sums: "SHA256SUMS",
} as const;

export function latest(file: keyof typeof FILES): string {
  return `${REPO}/releases/latest/download/${FILES[file]}`;
}
```

**Verify**: `npm run check` → `0 errors`.

### Step 6: Layout, head and theme

`site/src/layouts/Base.astro` takes the props `title: string`, `description: string` and renders:
- `<html lang={locale}>`, where `locale = localeOf(Astro.currentLocale)`;
- in `<head>`, in this order:
  - `<meta charset="utf-8">`
  - `<meta name="viewport" content="width=device-width, initial-scale=1">`
  - `<title>{title}</title>`, `<meta name="description" content={description}>`
  - `<link rel="canonical" href={new URL(Astro.url.pathname, Astro.site)}>`
  - `hreflang` alternates for `en` (`/clipper-pro/`), `pl` (`/clipper-pro/pl/`) and `x-default` (the English URL), as absolute URLs built from `Astro.site` and `getRelativeLocaleUrl`
  - Open Graph: `og:type` = `website`, `og:site_name` = `Clipper Pro`, `og:title`, `og:description`, `og:url` (the canonical URL), `og:locale` (`en_US` or `pl_PL`) and `og:locale:alternate` (the other one)
  - `<meta name="theme-color" content="#ffffff" media="(prefers-color-scheme: light)">` and the same with `#111215` for dark
  - `<link rel="icon" href={url("favicon.svg")} type="image/svg+xml">`
  - `<link rel="sitemap" href={url("sitemap-index.xml")}>`
  - the theme script, inline and before any stylesheet:

    ```astro
    <script is:inline>
      try {
        const t = localStorage.getItem("theme");
        if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
      } catch {}
    </script>
    ```
  - `import "../styles/global.css";` in the frontmatter;
- in `<body>`: `<Header />`, `<main id="top"><slot /></main>`, `<Footer />`.

`site/public/favicon.svg`: the logo SVG above, with `xmlns="http://www.w3.org/2000/svg"` added.

`site/src/components/Logo.astro`: the logo SVG inline, `aria-hidden="true"`, with a `size` prop (default 30). Give the gradient a unique id per instance (e.g. pass an `id` prop), because two inline SVGs with the same gradient id break in some browsers.

`site/src/components/ThemeToggle.astro`: the mockup's theme button (`id="theme"`, the half-filled circle icon), with `aria-label={t(locale, "theme.toggle")}`. Its `<script>`, which Astro bundles:

```ts
const root = document.documentElement;
const button = document.getElementById("theme");
const isDark = () =>
  root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
button?.addEventListener("click", () => {
  root.dataset.theme = isDark() ? "light" : "dark";
  try { localStorage.setItem("theme", root.dataset.theme); } catch {}
});
```

`site/src/components/LanguageSwitch.astro`: two links, `EN` → `getRelativeLocaleUrl("en")` and `PL` → `getRelativeLocaleUrl("pl")`. The current one is bold with `aria-current="true"`, and each has `hreflang` and `lang`. Wrap them in `<nav aria-label={t(locale, "lang.label")}>`.

`site/src/components/Header.astro`: the mockup's `<header>` (sticky, blurred background, bottom border):
- the brand link to the current language's home page, using `Logo` and the text `Clipper Pro`;
- the section nav with `#features`, `#download` and `#faq`, hidden below 760px as in the mockup;
- `LanguageSwitch` and `ThemeToggle`.

`site/src/components/Footer.astro`: the mockup's footer, with every string from the dictionary. Links:
- Source code → `REPO`
- Releases → `${REPO}/releases`
- Licences → `${REPO}/tree/master/packaging/licenses`
- the licence name → `${REPO}/blob/master/LICENSE`
- Questions → `#faq`
- Report a problem → `${REPO}/issues`

Drop the mockup's line "Mockup: the version, date and screenshots are placeholders."

**Verify**: `npm run check` → `0 errors`.

### Step 7: The page skeleton in both languages

- `site/src/components/Hero.astro`: the mockup's hero left column: `h1`, lede, the primary button linking to `latest("setup")` with the download icon, a secondary button to `#download`, and the meta line (`hero.meta`). The right column holds, for now, the mockup's **static** app-window figure, copied as markup with its CSS moved into a scoped `<style>` (no script). Plan 030 turns it into the interactive demo.
- `site/src/components/Home.astro`: `<Hero />`, then empty sections in this order, each with its `id`, an `h2` from the dictionary, and the mockup's band classes (`alt` → `bg-band`):
  - `why` (`section.why`)
  - `modes` (`section.modes`)
  - `features` (`section.features`)
  - `gallery` (`section.gallery`)
  - `download` (`section.download`), with a plain link to `${REPO}/releases` so the anchor is useful before plan 030
  - `faq` (`section.faq`)
- `site/src/pages/index.astro` and `site/src/pages/pl/index.astro`: each renders `<Base title={t(locale, "meta.title")} description={t(locale, "meta.description")}><Home /></Base>` for its locale.

**Verify**: `cd site && npm run build` → exit 0, and `site/dist/index.html`, `site/dist/pl/index.html` and `site/dist/sitemap-index.xml` exist. `npm run preview`, then open `http://localhost:4321/clipper-pro/`:
- header, hero and footer look like the mockup in both themes (switch the OS theme, then use the toggle);
- `PL` opens `/clipper-pro/pl/` in Polish;
- with JavaScript disabled in the browser, the page still follows the OS theme and every link works.

### Step 8: Tests (Node's built-in runner, no extra packages)

All three files use `node:test` and `node:assert/strict`, and read files relative to `new URL("..", import.meta.url)` (= `site/`).

1. `site/tests/i18n.test.mjs`. Import the dictionaries with Node's TypeScript stripping if available. Otherwise (and simpler, so prefer this) read `src/i18n/en.ts` and `src/i18n/pl.ts` as text and extract keys with the regex `/^\s*"([a-z]+\.[a-zA-Z.]+)":/gm`. The keys are quoted because they contain dots; write them quoted in Step 4. Assert:
   - both files have the same set of keys;
   - no Polish value equals its English value, except `nav.faq`/`section.faq` if they're the same word. Don't allow exceptions you don't need.
2. `site/tests/built-html.test.mjs` (needs `npm run build` first; if `dist/index.html` is missing, fail with the message `run npm run build first`). For every `dist/**/*.html`:
   - every `href="…"`, `src="…"` and each URL in `srcset="…"` that starts with `/` must start with `/clipper-pro/`. Ignore `//` (protocol-relative) and `#…`.
   - each page has exactly one `<h1`, `<html lang="en">` or `<html lang="pl">` matching its folder, a canonical link, and `hreflang="en"`, `hreflang="pl"` and `hreflang="x-default"` alternates;
   - `dist/index.html` contains `https://github.com/Sygnator/clipper-pro/releases/latest/download/ClipperPro-win64-setup.exe`. Without JS the main button downloads the Windows installer.
3. `site/tests/downloads.test.mjs`: read `../scripts/build_common.py` and extract `WINDOWS_PORTABLE_ZIP`, `WINDOWS_SETUP_EXE` and `LINUX_APPIMAGE` with `/^(WINDOWS_PORTABLE_ZIP|WINDOWS_SETUP_EXE|LINUX_APPIMAGE) = "([^"]+)"$/gm`. Read `src/lib/downloads.ts` and assert it contains each of the three names in quotes, plus `"SHA256SUMS"`. If `build_common.py` has none of the constants, PR #37 isn't merged: fail with that message.

**Verify**: `cd site && npm run build && npm test` → all tests pass. Then make each test fail once on purpose and restore:
- add `<a href="/x">` to `Footer.astro`;
- rename one key in `pl.ts` (`npm run check` and `npm test` both fail);
- change `"ClipperPro-x86_64.AppImage"` in `downloads.ts`.

### Step 9: The workflow

`.github/workflows/pages.yml`:

```yaml
name: Pages

# Builds and tests the website (site/) on PRs and on master. It deploys to GitHub Pages only
# once the owner has enabled Pages and set the repository variable PAGES_ENABLED to true.
# App releases don't rebuild the site: a release created by GITHUB_TOKEN triggers no workflow.
on:
  push:
    branches: [master]
    paths: ["site/**", ".github/workflows/pages.yml", "scripts/build_common.py"]
  pull_request:
    paths: ["site/**", ".github/workflows/pages.yml", "scripts/build_common.py"]
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: pages-${{ github.ref }}
  cancel-in-progress: true

jobs:
  build:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: site
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-node@v4
        with:
          node-version-file: site/.nvmrc
          cache: npm
          cache-dependency-path: site/package-lock.json

      - run: npm ci
      - run: npm run check
      - run: npm run build
      - run: npm test

      - name: Upload the site
        if: github.event_name != 'pull_request'
        uses: actions/upload-pages-artifact@v3
        with:
          path: site/dist

  deploy:
    needs: build
    if: github.event_name != 'pull_request' && vars.PAGES_ENABLED == 'true'
    runs-on: ubuntu-latest
    permissions:
      pages: write
      id-token: write
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - id: deployment
        uses: actions/deploy-pages@v4
```

**Verify**: `.venv\Scripts\python.exe -c "import yaml,sys; yaml.safe_load(open('.github/workflows/pages.yml'))"`. If PyYAML is missing, skip this. The real check is the PR run after the owner pushes.

### Step 10: Document the commands

- `site/README.md`: what the folder is (one sentence), then the commands table from "Commands you will need", plus:
  - where things live: `src/i18n/` for UI strings, `src/components/`, and `src/lib/url.ts` with the rule that every internal URL goes through `url()` or `getRelativeLocaleUrl`;
  - how to add a language (add it to `astro.config.mjs` `i18n.locales` and to the sitemap's `locales`, then a dictionary, then `src/pages/<lang>/index.astro`);
  - that deploys wait for `PAGES_ENABLED`.
- `CLAUDE.md`, section "Verification": after the Python code block, add:

  ````
  For changes under `site/` (the website), also:

  ```
  cd site
  npm ci
  npm run check
  npm run build
  npm test
  ```
  ````

**Verify**: `git diff --stat` lists only in-scope files.

## Test plan

- `tests/i18n.test.mjs`: key parity between `en.ts` and `pl.ts`, and no untranslated value.
- `tests/built-html.test.mjs`: no root-relative URL bypasses `base`; `lang`, one `h1`, canonical and `hreflang` per page; the no-JS main button points at the Windows installer.
- `tests/downloads.test.mjs`: the site's file names equal the build script's.
- `npm run check` covers types, including the `Record<keyof typeof en, string>` parity.
- The Python suite must stay as it was: `.venv\Scripts\python.exe -m pytest -q` passes with the same counts as before (559 passed, 6 skipped on the owner's machine when this plan was written; PR #37 adds 3).

## Done criteria

- [ ] `cd site && npm ci && npm run check && npm run build && npm test` exits 0 (0 errors, all tests pass)
- [ ] `site/dist/index.html`, `site/dist/pl/index.html` and `site/dist/sitemap-index.xml` exist
- [ ] `grep -rn "fonts.googleapis\|fonts.gstatic" site/src site/dist` finds nothing
- [ ] `git status --short` shows no `node_modules`, `.astro` or `dist` paths
- [ ] the Python gate from CLAUDE.md is clean, and pytest's counts are unchanged
- [ ] `git diff --stat` lists only in-scope files
- [ ] `plans/README.md` status row updated

## STOP conditions

Stop and report back (do not improvise) if:
- `scripts/build_common.py` has no `WINDOWS_SETUP_EXE` (PR #37 isn't merged).
- An npm package named here doesn't exist, e.g. a Fontsource variable package for Instrument Sans. Report which; don't substitute a Google Fonts link.
- Astro rejects a config key used here (`i18n.routing.prefixDefaultLocale`, `trailingSlash`, the sitemap's `i18n`), or `getRelativeLocaleUrl` doesn't include `base` in its result.
- Tailwind v4 rejects `@theme inline` with `var()` values.
- `npm run check` reports errors you can't fix without `any` or `@ts-ignore`.
- Anything would require changing a file outside the in-scope list.

## Maintenance notes

- **Custom domain later:**
  - in `astro.config.mjs`, change `site` and drop `base`;
  - add `site/public/CNAME` with the domain;
  - set the domain in Settings → Pages.

  The built-HTML test's expected prefix comes from the base, so update it there too. A `robots.txt` pointing at the sitemap becomes useful then.
- **A new UI string** goes into both dictionaries; `npm run check` fails until both have it.
- **A new subpage:** `src/pages/<name>.astro` plus `src/pages/pl/<name>.astro`, both using `Base`. The sitemap picks them up.
- **Reviewers:**
  - no `href="/…"` written by hand;
  - no third-party requests (fonts, analytics);
  - the theme script stays inline in `<head>`, otherwise the page flashes the wrong theme.
- **Deferred:** Dependabot for `site/` (npm), after publication.
