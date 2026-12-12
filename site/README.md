# Clipper Pro website

The product website: an Astro + Tailwind v4 static site, English at `/clipper-pro/` and Polish at `/clipper-pro/pl/`.

| Purpose | Command (from `site/`) | Expected on success |
|---|---|---|
| Install exactly | `npm ci` | exit 0 |
| Type and Astro check | `npm run check` | `0 errors` |
| Build | `npm run build` | exit 0, `dist/index.html` and `dist/pl/index.html` exist |
| Tests | `npm test` | all pass (run after `build`) |
| Preview | `npm run preview` | serves `http://localhost:4321/clipper-pro/` |

## Where things live

- `src/i18n/`: the short UI strings, one dictionary per language. A new string goes into both; `npm run check` fails until it does.
- `src/components/`, `src/layouts/`: the page pieces.
- `src/lib/url.ts`: every internal URL goes through `url()` (or `getRelativeLocaleUrl` for a language's home page), never a hand-written `/...` path. `tests/built-html.test.mjs` fails on a root-relative URL that bypasses the base.
- `src/lib/downloads.ts`: the release download links; `tests/downloads.test.mjs` checks the file names against `scripts/build_common.py`.

## Adding a language

1. Add the code to `i18n.locales` in `astro.config.mjs` and to the sitemap's `locales`.
2. Add a dictionary in `src/i18n/` and register it in `src/i18n/index.ts`.
3. Add `src/pages/<lang>/index.astro`.

## Deploying

`.github/workflows/pages.yml` builds and tests on every PR and push that touches the site. It deploys to GitHub Pages only when the repository variable `PAGES_ENABLED` is `true`.
