# Plan 030: The website shows every section of the approved mockup in English and Polish: a working app-window demo in the hero, the cut modes, features, gallery, downloads and FAQ

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When done, update the status row for this plan
> in `plans/README.md`, unless a reviewer dispatched you and told you they
> maintain the index. **Never commit, push or tag**: the repository owner makes
> GPG-signed commits personally.
>
> **Drift check (run first)**: `git diff --stat cd8ad97..HEAD -- site plans/029-website-mockup.html`
> Plan 029 created `site/`, so `site/` shows up; that is expected. Check that the
> files plan 029 names exist (`site/src/i18n/en.ts`, `site/src/lib/url.ts`,
> `site/src/lib/downloads.ts`, `site/src/components/Home.astro`, `site/tests/`) and that
> `cd site && npm ci && npm run check && npm run build && npm test` passes before you start.
> If it doesn't, STOP. The mockup must be unchanged.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED. It's a lot of markup and copy in two languages. The interactive demo is the only real logic.
- **Depends on**: plans/029-website-foundation.md
- **Category**: direction
- **Planned at**: commit `cd8ad97`, 2026-12-12
- **Issue**: #38

## Why this matters

Plan 029 left a skeleton: header, hero text, footer and empty sections. This plan fills the page with the content the owner approved in the mockup `plans/029-website-mockup.html`, in English and Polish:
- the interactive app window in the hero;
- the "keep the moment" section for photographers and videographers;
- the explainer of the Fast and Accurate modes;
- six features, a screenshot gallery that takes real screenshots as soon as plan 031 adds them, the download section and the FAQ;
- the JS islands that show the latest version and pick the right download for Linux visitors;
- structured data for search engines.

Without JS the page must still show everything and every download must work.

## Owner decisions (fixed; do not reopen)

- **Look and order:** exactly the mockup: hero → why → modes → features → gallery → download → FAQ → footer. Copy and structure come from the mockup and the tables below.
- **Hero demo ("easter egg"):** the app window in the hero works.
  - The in/out handles and the playhead drag with the mouse or touch.
  - Scrubbing moves the sun and the boat in the "video".
  - The mode button switches between Fast and Accurate, and in Fast mode a dashed line marks the keyframe the clip starts at.
  - **Cut** shows a progress bar and then a message saying how much space the clip saves.
  - When the window has focus, the app's own keys work: `I`, `O`, `Space`, `←`/`→` (one frame; with Shift, 1 s), `Home`, `End`, `Ctrl+Enter`.
  - A small hint under the window tells visitors they can try it.
  - Without JS it is a still picture. With `prefers-reduced-motion`, nothing animates by itself.
- **Product story:** Clipper Pro exists for photographers and videographers who shoot long takes and want to keep only the part they need, losslessly and quickly, to save disk space. It gets its own short section ("why") and helps search engines. It isn't the headline.
- **Downloads:** fixed links `https://github.com/Sygnator/clipper-pro/releases/latest/download/<name>` (from `site/src/lib/downloads.ts`, plan 029). Without JS the main button downloads the Windows installer.
  - On Linux (by user agent), JS changes it to the AppImage.
  - On macOS, iOS and Android, it changes to "See downloads" → `#download`.
- **Version line:** a small JS island fetches `https://api.github.com/repos/Sygnator/clipper-pro/releases/latest`. It shows "Version X, released <date>" above the static requirements line. If the request fails (no JS, private repo, rate limit), the static line stays and nothing breaks.
- **Screenshots:** none exist yet; the owner records a video for them later (plan 031). The gallery shows the mockup's placeholders until image files appear in `site/src/assets/screenshots/`, then uses them with no code change. Images come in a light and a dark version and follow the theme.
- **Search engines:** JSON-LD `SoftwareApplication` with `offers.price` 0 and the GPL licence. Never invent ratings or reviews.

## Current state

- After plan 029:
  - `site/src/components/Home.astro` renders `<Hero />` and six empty sections (`why`, `modes`, `features`, `gallery`, `download`, `faq`), each with an `h2` from the dictionary;
  - `Hero.astro` has the text column and a static copy of the mockup's app window;
  - strings come from `t(locale, key)` in `site/src/i18n/index.ts`; `en.ts` is the source of keys, and `pl.ts` is typed `Record<keyof typeof en, string>`;
  - `site/src/lib/downloads.ts` exports `REPO`, `FILES` and `latest(file)`; `site/src/lib/url.ts` exports `url(path)`;
  - `.only-dark`/`.only-light` classes (in `global.css`) show an element in one theme only;
  - tests live in `site/tests/*.test.mjs` (Node's `node:test`), and `built-html.test.mjs` already checks base paths, `lang`, `h1`, canonical and `hreflang`.

  Read those files before starting and match their style: TypeScript in frontmatter, Tailwind token utilities, scoped `<style>` for what's easier as CSS.
- **The mockup** (`plans/029-website-mockup.html`) has every section's markup and CSS, and in its final `<script>` the hero demo logic. The block starts at the comment `// Hero demo: the app window works.` and ends before `const shots`. Port it; don't rewrite it. Its key constants are `DUR = 161` (seconds), `FPS = 30` and `KF = 10` (a keyframe every 10 s), with the initial state `a = 12.5, b = 41, t = 31.24`.
- **The app's own Polish UI strings**, which the demo must match (from `src/clipper/i18n/clipper_pl.ts`):
  - `Start:` → `Początek:`, `End:` → `Koniec:`
  - `Fast (lossless copy)` → `Szybki (kopia bez strat)`, `Accurate (re-encode)` → `Dokładny (ponowne kodowanie)`
  - `Cut` → `Przytnij`
  - `Snap start to keyframes` → `Przyciągaj początek do klatek kluczowych`
  - `Open in Clipper Pro` → `Otwórz w Clipper Pro`
  - the menus `File`, `Playback`, `Clip`, `Help` → `Plik`, `Odtwarzanie`, `Klip`, `Pomoc`

  The app calls a keyframe `klatka kluczowa` in Polish.
- **Facts the copy states** (checked against the code when this plan was written):
  - supported files `.mp4 .mov .mkv .avi .webm .m4v`;
  - Accurate uses H.264/AAC, or VP9/Opus for `.webm`;
  - the installer is per-user and needs no admin rights (Inno Setup `PrivilegesRequired=lowest`), with Windows 10 1809+ (`MinVersion=10.0.17763`), 64-bit;
  - the portable ZIP keeps settings, cache and logs next to the exe;
  - the AppImage needs glibc ≥ 2.35 and FUSE 3 or `--appimage-extract-and-run`;
  - the app makes no network requests;
  - a cancelled or failed cut leaves no file behind and never damages an existing one.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Install | `cd site && npm ci` | exit 0 |
| Check | `cd site && npm run check` | `0 errors` |
| Build | `cd site && npm run build` | exit 0 |
| Tests | `cd site && npm test` | all pass |
| Preview | `cd site && npm run preview` | `http://localhost:4321/clipper-pro/` |

## Scope

**In scope:**
- `site/src/i18n/en.ts`, `site/src/i18n/pl.ts` (new keys)
- `site/src/content.config.ts` (new), `site/src/content/features/{en,pl}/*.md` (new, 6 per locale), `site/src/content/faq/{en,pl}/*.md` (new, 5 per locale)
- `site/src/components/`: `Hero.astro`, `HeroDemo.astro` (new), `Why.astro`, `Modes.astro`, `Features.astro`, `FeatureIcon.astro`, `Gallery.astro`, `Downloads.astro`, `Faq.astro`, `ReleaseInfo.astro`, `StructuredData.astro` (all new except `Hero.astro`), `Home.astro`
- `site/src/data/screenshots.ts` (new)
- `site/src/components/Footer.astro`: only the licence sentence (Step 1, last paragraph)
- `site/src/assets/screenshots/README.md` (new: the folder layout, so plan 031 knows where to put files)
- `site/tests/content.test.mjs` (new), `site/tests/built-html.test.mjs` (extend)
- `site/tests/i18n.test.mjs`: only an explicit allowlist of the four keys whose Polish value is the same word as the English one: `modes.accurateFact2`, `download.portableOs`, `download.appimageOs`, `download.appimageTitle`
- `plans/README.md`: the status row only

**Out of scope:**
- `site/astro.config.mjs`, `global.css` tokens, `url.ts`, `downloads.ts`, the layout and header, and the footer apart from its licence sentence: plan 029 owns them. If one seems to need a change, STOP.
- Screenshot images, the Open Graph image, the `apple-touch-icon`, and `scripts/site_screenshots.py`: plan 031.
- Anything outside `site/` and the plans index.
- A video loop: the owner decided the first version has none.

## Git workflow

- Branch: the one the owner gives you (`feature/38-project-website` or a follow-up branch).
- Don't commit, push or tag.

## Steps

### Step 1: The dictionary keys

Add these keys to `en.ts` and `pl.ts`. Values may contain the inline tags `<b>`, `<kbd>` and `<code>`; render such values with `set:html` (the strings are ours, not user input). `{…}` are placeholders the scripts fill in.

| Key | English | Polish |
|---|---|---|
| `hero.downloadLinux` | `Download for Linux` | `Pobierz na Linuksa` |
| `hero.metaLinux` | `AppImage for x86_64 Linux.` | `AppImage dla Linuksa x86_64.` |
| `hero.seeDownloads` | `See downloads` | `Zobacz wersje do pobrania` |
| `hero.metaOther` | `Clipper Pro runs on Windows and Linux.` | `Clipper Pro działa na Windows i Linuksie.` |
| `release.line` | `Version {version}, released {date}.` | `Wersja {version}, wydana {date}.` |
| `demo.label` | `The Clipper Pro window: a video preview, a timeline with keyframe ticks and a selected range, and the start, end and mode controls` | `Okno Clipper Pro: podgląd filmu, oś czasu ze znacznikami klatek kluczowych i zaznaczonym zakresem oraz pola początku, końca i trybu` |
| `demo.file` | `harbour-sunset.mp4` | `zachod-slonca-w-porcie.mp4` |
| `demo.menu` | `File,Playback,Clip,Help` | `Plik,Odtwarzanie,Klip,Pomoc` |
| `demo.play` | `Play or pause` | `Odtwarzaj lub wstrzymaj` |
| `demo.start` | `Start:` | `Początek:` |
| `demo.end` | `End:` | `Koniec:` |
| `demo.fast` | `Fast (lossless copy)` | `Szybki (kopia bez strat)` |
| `demo.accurate` | `Accurate (re-encode)` | `Dokładny (ponowne kodowanie)` |
| `demo.cut` | `Cut` | `Przytnij` |
| `demo.ready` | `Ready` | `Gotowe` |
| `demo.copying` | `Copying…` | `Kopiowanie…` |
| `demo.encoding` | `Encoding…` | `Kodowanie…` |
| `demo.savedFast` | `Saved {file}: {len} of {dur}, about {pct}% less space, original quality.` | `Zapisano {file}: {len} z {dur}, około {pct}% mniej miejsca, oryginalna jakość.` |
| `demo.savedAccurate` | `Saved {file}: {len} of {dur}, starting on your frame.` | `Zapisano {file}: {len} z {dur}, od wybranej klatki.` |
| `demo.hint` | `Go on, drag the handles. Or click the window and use <kbd>I</kbd>, <kbd>O</kbd>, <kbd>Space</kbd> and <kbd>Ctrl</kbd> + <kbd>Enter</kbd>, like in the app.` | `Śmiało, przeciągnij uchwyty. Albo kliknij okno i użyj <kbd>I</kbd>, <kbd>O</kbd>, <kbd>Spacji</kbd> i <kbd>Ctrl</kbd> + <kbd>Enter</kbd>, jak w aplikacji.` |
| `why.text` | `Photographers and videographers shoot long takes to catch a few good seconds, and long takes fill disks. Clipper Pro cuts out the part you want without re-encoding, so the clip keeps the camera's original quality and you can delete the rest.` | `Fotografowie i filmowcy nagrywają długie ujęcia, żeby złapać kilka dobrych sekund, a długie ujęcia zapełniają dyski. Clipper Pro wycina potrzebny fragment bez ponownego kodowania, więc klip zachowuje oryginalną jakość z aparatu, a resztę możesz usunąć.` |
| `why.recording` | `Recording, 2:41` | `Nagranie, 2:41` |
| `why.clip` | `Your clip, 0:28.5` | `Twój klip, 0:28,5` |
| `why.recordingSize` | `1.9 GB` | `1,9 GB` |
| `why.clipSize` | `0.34 GB` | `0,34 GB` |
| `why.aria` | `Example: a 2 minute 41 second recording of 1.9 GB becomes a 28.5 second clip of about 0.34 GB` | `Przykład: nagranie 2 min 41 s o rozmiarze 1,9 GB daje klip 28,5 s o rozmiarze około 0,34 GB` |
| `why.note` | `Example figures. A lossless cut is about as large as its share of the recording.` | `Przykładowe wartości. Klip wycięty bez strat zajmuje mniej więcej taką część miejsca, jaką część nagrania obejmuje.` |
| `modes.sub` | `Videos are stored as keyframes with changes in between. Clipper Pro shows the keyframes on the timeline, so you can see in advance where your clip will start.` | `Film zapisany jest jako klatki kluczowe i zmiany pomiędzy nimi. Clipper Pro pokazuje klatki kluczowe na osi czasu, więc z góry widzisz, gdzie zacznie się klip.` |
| `modes.fast` | `Fast` | `Szybki` |
| `modes.fastSmall` | `lossless copy` | `kopia bez strat` |
| `modes.fastText` | `No re-encoding, so a clip is saved in seconds in the original quality. It starts at the keyframe before your start point. The timeline marks that keyframe with a dashed line, and <b>Snap start to keyframes</b> makes the handle jump there, so the clip starts exactly where you see it.` | `Bez ponownego kodowania, więc klip zapisuje się w kilka sekund w oryginalnej jakości. Zaczyna się od klatki kluczowej przed Twoim punktem początkowym. Oś czasu zaznacza tę klatkę przerywaną linią, a opcja <b>Przyciągaj początek do klatek kluczowych</b> przesuwa tam uchwyt, więc klip zaczyna się dokładnie tam, gdzie widzisz.` |
| `modes.fastFact1` | `Seconds, even for long videos` | `Sekundy, nawet przy długich filmach` |
| `modes.fastFact2` | `Original quality` | `Oryginalna jakość` |
| `modes.accurate` | `Accurate` | `Dokładny` |
| `modes.accurateSmall` | `re-encode` | `ponowne kodowanie` |
| `modes.accurateText` | `Starts exactly on the frame you chose. The clip is encoded again with H.264 and AAC, or VP9 and Opus for WebM, so it takes longer.` | `Zaczyna się dokładnie od wybranej klatki. Klip jest kodowany ponownie: H.264 i AAC, a dla WebM VP9 i Opus, więc trwa to dłużej.` |
| `modes.accurateFact1` | `Frame-exact start` | `Początek co do klatki` |
| `modes.accurateFact2` | `MP4, MKV, MOV, WebM` | `MP4, MKV, MOV, WebM` |
| `modes.keyframe` | `keyframe` | `klatka kluczowa` |
| `modes.yourStart` | `your start` | `Twój początek` |
| `features.sub` | `Open a video, preview it, mark the range and save. No project files and no import step.` | `Otwórz film, obejrzyj go, zaznacz zakres i zapisz. Bez plików projektu i bez importowania.` |
| `gallery.label` | `Screenshots` | `Zrzuty ekranu` |
| `gallery.prev` | `Previous screenshot` | `Poprzedni zrzut` |
| `gallery.next` | `Next screenshot` | `Następny zrzut` |
| `gallery.placeholder` | `Screenshot coming soon` | `Zrzut ekranu wkrótce` |
| `download.sub` | `Free, with no account, no ads and no telemetry. FFmpeg is included, so there is nothing else to install.` | `Darmowy, bez konta, reklam i telemetrii. FFmpeg jest w zestawie, więc nie trzeba nic doinstalowywać.` |
| `download.setupOs` | `Windows, recommended` | `Windows, polecany` |
| `download.setupTitle` | `Installer` | `Instalator` |
| `download.setupText` | `Installs for your user only, no admin rights needed. It can add <b>Open in Clipper Pro</b> to the Explorer menu for video files.` | `Instaluje tylko dla Twojego użytkownika, bez uprawnień administratora. Może dodać <b>Otwórz w Clipper Pro</b> do menu Eksploratora dla plików wideo.` |
| `download.setupButton` | `Download installer` | `Pobierz instalator` |
| `download.portableOs` | `Windows` | `Windows` |
| `download.portableTitle` | `Portable ZIP` | `Wersja przenośna ZIP` |
| `download.portableText` | `Unzip anywhere, even to a USB stick, and run <code>ClipperPro.exe</code>. Settings, cache and logs stay in that folder.` | `Rozpakuj w dowolnym miejscu, nawet na pendrive, i uruchom <code>ClipperPro.exe</code>. Ustawienia, pamięć podręczna i logi zostają w tym folderze.` |
| `download.portableButton` | `Download ZIP` | `Pobierz ZIP` |
| `download.appimageOs` | `Linux` | `Linux` |
| `download.appimageTitle` | `AppImage` | `AppImage` |
| `download.appimageText` | `One file for most distributions. Make it executable and run it. Settings can add it to the applications menu.` | `Jeden plik dla większości dystrybucji. Nadaj mu prawo do uruchamiania i uruchom. W Ustawieniach możesz dodać go do menu aplikacji.` |
| `download.appimageButton` | `Download AppImage` | `Pobierz AppImage` |
| `download.reqTitle` | `System requirements` | `Wymagania` |
| `download.reqWindows` | `Windows 10 (version 1809 or later) or Windows 11, 64-bit.` | `Windows 10 (wersja 1809 lub nowsza) albo Windows 11, 64-bit.` |
| `download.reqLinux` | `Linux x86_64 with glibc 2.35 or newer: Debian 12, Ubuntu 22.04, Fedora 36, Arch or later. FUSE 3, or run it with <code>--appimage-extract-and-run</code>.` | `Linux x86_64 z glibc 2.35 lub nowszym: Debian 12, Ubuntu 22.04, Fedora 36, Arch i nowsze. FUSE 3 albo uruchomienie z <code>--appimage-extract-and-run</code>.` |
| `download.reqFiles` | `Opens <code>.mp4 .mov .mkv .avi .webm .m4v</code>.` | `Otwiera <code>.mp4 .mov .mkv .avi .webm .m4v</code>.` |
| `download.allVersions` | `All versions and release notes` | `Wszystkie wersje i informacje o wydaniach` |
| `download.verifyTitle` | `Check your download` | `Sprawdź pobrany plik` |
| `download.verifyText` | `Compare the file's SHA-256 with {sums} from the same release.` | `Porównaj SHA-256 pliku z {sums} z tego samego wydania.` |
| `copy.copy` | `Copy` | `Kopiuj` |
| `copy.done` | `Copied` | `Skopiowano` |
| `copy.failed` | `Select and copy` | `Zaznacz i skopiuj` |

`{sums}` in `download.verifyText` becomes a link with the text `SHA256SUMS` to `latest("sums")`. Split the string on `{sums}` in the component; don't use `set:html` with a URL inside.

**Footer licence sentence (found in the review of 029):** `Footer.astro` links the licence name by splitting `footer.licence` on a hard-coded phrase. If the wording changes, the sentence silently breaks. Replace the key `footer.licence` with three keys, and render `{before}<a href={`${REPO}/blob/master/LICENSE`}>{link}</a>{after}` without any string splitting:

| Key | English | Polish |
|---|---|---|
| `footer.licenceBefore` | `Free software under the ` | `Wolne oprogramowanie na licencji ` |
| `footer.licenceLink` | `GNU GPL v3 or later` | `GNU GPL v3 lub nowszej` |
| `footer.licenceAfter` | `. It runs FFmpeg, a GPL build, as a separate program. The app carries every licence and the FFmpeg source offer in its licenses folder.` | `. Uruchamia FFmpeg (wersję GPL) jako osobny program. Aplikacja zawiera wszystkie licencje i ofertę udostępnienia źródeł FFmpeg w folderze licenses.` |

`npm run check` will fail on `pl.ts` until every key exists in both files. That's the parity check working.

**Verify**: `cd site && npm run check` → `0 errors`; `npm test` → `i18n.test.mjs` passes.

### Step 2: Content collections for features and FAQ

`site/src/content.config.ts`. Use the `glob` loader from `astro/loaders`. Import `z` from wherever the installed Astro version's docs say (`astro:content` in Astro 5, `astro/zod` in later versions). Check `node_modules/astro/package.json` for the version.

```ts
const features = defineCollection({
  loader: glob({ pattern: "**/*.md", base: "./src/content/features" }),
  schema: z.object({
    title: z.string(),
    icon: z.enum(["keyframes", "range", "folder", "shield", "theme", "keyboard"]),
    order: z.number(),
  }),
});
const faq = defineCollection({
  loader: glob({ pattern: "**/*.md", base: "./src/content/faq" }),
  schema: z.object({ question: z.string(), order: z.number(), open: z.boolean().default(false) }),
});
export const collections = { features, faq };
```

Entries are `src/content/<collection>/<locale>/<slug>.md`, so an entry's `id` starts with `en/` or `pl/`. Bodies may use Markdown and the inline tags `<kbd>`, `<b>` and `<code>`.

**Features** (same slugs in `en/` and `pl/`):

| Slug | order | icon | EN title | EN body | PL title | PL body |
|---|---|---|---|---|---|---|
| `keyframes` | 1 | keyframes | Keyframes you can see | Ticks on the timeline show every keyframe. <kbd>Ctrl</kbd> + wheel zooms around the playhead, and the wheel scrolls a zoomed timeline. | Widoczne klatki kluczowe | Znaczniki na osi czasu pokazują każdą klatkę kluczową. <kbd>Ctrl</kbd> + kółko przybliża wokół wskaźnika odtwarzania, a samo kółko przewija przybliżoną oś. |
| `range` | 2 | range | Set the range your way | Drag the handles, press <kbd>I</kbd> and <kbd>O</kbd> at the playhead, or type a time such as `12.5`, `1:02,5` or `00:01:02.500`. | Zakres po swojemu | Przeciągnij uchwyty, naciśnij <kbd>I</kbd> i <kbd>O</kbd> w miejscu wskaźnika albo wpisz czas, np. `12.5`, `1:02,5` lub `00:01:02.500`. |
| `file-manager` | 3 | folder | Opens from your file manager | Right-click a video in Explorer and choose **Open in Clipper Pro**. On Linux it joins the applications menu and **Open with**. More videos reuse the one open window. | Otwierasz z menedżera plików | Kliknij film prawym przyciskiem w Eksploratorze i wybierz **Otwórz w Clipper Pro**. Na Linuksie trafia do menu aplikacji i do **Otwórz za pomocą**. Kolejne filmy otwierają się w tym samym oknie. |
| `cancel` | 4 | shield | Safe to cancel | A progress bar shows the cut, and <kbd>Esc</kbd> cancels it. A cancelled or failed cut leaves no file behind and never damages an existing one. | Bezpieczne anulowanie | Pasek postępu pokazuje cięcie, a <kbd>Esc</kbd> je przerywa. Anulowane lub nieudane cięcie nie zostawia pliku i nigdy nie uszkadza istniejącego. |
| `desktop` | 5 | theme | Fits your desktop | Light, dark or the system's theme, switched live. Polish or English, following the system language or your choice in Settings. | Pasuje do Twojego pulpitu | Motyw jasny, ciemny albo systemowy, przełączany od razu. Polski lub angielski, według języka systemu albo wyboru w Ustawieniach. |
| `keyboard` | 6 | keyboard | Quick from the keyboard | (the shortcut grid below) | Szybko z klawiatury | (the shortcut grid below) |

The `keyboard` body is the mockup's `.keys` grid as inline HTML in the Markdown file:
- EN: <kbd>Space</kbd> Play or pause; <kbd>←</kbd> <kbd>→</kbd> Previous or next frame; <kbd>Ctrl</kbd> + <kbd>Enter</kbd> Cut;
- PL: <kbd>Spacja</kbd> Odtwarzaj lub wstrzymaj; <kbd>←</kbd> <kbd>→</kbd> Poprzednia lub następna klatka; <kbd>Ctrl</kbd> + <kbd>Enter</kbd> Przytnij.

**FAQ** (same slugs in both locales; `open: true` only on `smartscreen`):

| Slug | order | EN question | EN answer | PL question | PL answer |
|---|---|---|---|---|---|
| `smartscreen` | 1 | Windows says "Windows protected your PC". Is it safe? | The builds aren't code-signed yet, so SmartScreen doesn't recognise them. Choose **More info**, then **Run anyway**. To be sure the file is the one published here, check its SHA-256 first. | Windows pokazuje „System Windows ochronił ten komputer”. Czy to bezpieczne? | Wydania nie są jeszcze podpisane cyfrowo, więc SmartScreen ich nie rozpoznaje. Wybierz **Więcej informacji**, a potem **Uruchom mimo to**. Jeśli chcesz mieć pewność, że plik pochodzi stąd, najpierw sprawdź jego SHA-256. |
| `antivirus` | 2 | My antivirus flags the download. | Clipper Pro is compiled with Nuitka, and some antivirus engines flag programs built that way without finding anything real. Check the SHA-256 and, if in doubt, scan the file on VirusTotal. Please report the false alarm in GitHub Issues, so it can be sent to the vendor. | Antywirus zgłasza pobrany plik. | Clipper Pro jest kompilowany Nuitką, a niektóre antywirusy oznaczają tak zbudowane programy, choć nie znajdują w nich nic groźnego. Sprawdź SHA-256, a w razie wątpliwości przeskanuj plik w VirusTotal. Zgłoś fałszywy alarm w GitHub Issues, żeby można go było przekazać producentowi antywirusa. |
| `network` | 3 | Does Clipper Pro send anything over the internet? | No. There is no telemetry, no account and no update check. The app reads your video and writes the clip to your disk, and FFmpeg runs on your computer. Links in the About window open in your browser only when you click them. | Czy Clipper Pro wysyła coś do internetu? | Nie. Nie ma telemetrii, konta ani sprawdzania aktualizacji. Aplikacja czyta Twój film i zapisuje klip na dysku, a FFmpeg działa na Twoim komputerze. Linki w oknie „O programie” otwierają się w przeglądarce dopiero po kliknięciu. |
| `linux` | 4 | Which Linux distributions does the AppImage run on? | Any x86_64 distribution with glibc 2.35 or newer, such as Debian 12, Ubuntu 22.04, Fedora 36 and Arch. It uses your desktop's own graphics, fonts and sound libraries, and runs on X11 and, through XWayland, on Wayland. | Na jakich dystrybucjach Linuksa działa AppImage? | Na każdej dystrybucji x86_64 z glibc 2.35 lub nowszym, np. Debian 12, Ubuntu 22.04, Fedora 36 i Arch. Korzysta z bibliotek grafiki, czcionek i dźwięku Twojego pulpitu i działa w X11, a w Waylandzie przez XWayland. |
| `free` | 5 | Is it really free? | Yes. Clipper Pro is free software under the GNU GPL version 3 or later, including for use at work. The source code is on GitHub. | Czy to naprawdę za darmo? | Tak. Clipper Pro to wolne oprogramowanie na licencji GNU GPL w wersji 3 lub nowszej, również do użytku w pracy. Kod źródłowy jest na GitHubie. |

In the `free` answer, link "GitHub" (EN) / "GitHubie" (PL) to the repository.

**Verify**: `npm run check` → `0 errors`; `npm run build` → exit 0.

### Step 3: The sections

Port each section's markup and CSS from the mockup into its component. Strings come from `t()` or the collections, and every section takes the page locale from `localeOf(Astro.currentLocale)`.
- `Why.astro` (`id="why"`, white band): the mockup's `.story` grid with `why.*` keys. The bars are `role="img"` with `aria-label={t(locale, "why.aria")}`.
- `Modes.astro` (`id="modes"`, `bg-band`): two cards with the mini tracks, exactly as in the mockup (keyframes at 10/30/50/70/90 %, the Fast clip from 30 %, the dashed mark at 30 %, "your start" at 38 %). The labels come from `modes.keyframe` and `modes.yourStart`.
- `Features.astro` (`id="features"`): `getCollection("features", e => e.id.startsWith(locale + "/"))`, sorted by `data.order`. Render with `render(entry)` and `<Content />`. `FeatureIcon.astro` maps the six `icon` names to the mockup's six inline SVGs, in this order: keyframes, range, folder, shield, theme, keyboard.
- `Gallery.astro` (`id="gallery"`, `bg-band`): see Step 4.
- `Downloads.astro` (`id="download"`): three option cards. The installer card has the accent border and the primary button. Then two columns:
  - requirements, with "all versions" linking to `${REPO}/releases`;
  - checksums: `download.verifyText` with the SHA256SUMS link, then two `<pre>` blocks, `Get-FileHash .\ClipperPro-win64-setup.exe` and `sha256sum -c --ignore-missing SHA256SUMS`.

  Each block has a Copy button: a `<button type="button" data-copy="…">` with the `copy.*` strings in data attributes. The component's `<script>` calls `navigator.clipboard.writeText` and falls back to `copy.failed`. Use `latest(...)` for every file link, and show the file names (`FILES.*`) in `<code>`.
- `Faq.astro` (`id="faq"`, `bg-band`): one `<details>` per entry, sorted by `order`, `open` from the entry, `<summary>` with the question and the rendered body. No JS.
- `Home.astro`: replace the empty sections with these components in the mockup's order, and add `<StructuredData />` (Step 6).

**Verify**: `npm run build` → exit 0. `npm run preview`: both languages match the mockup section by section, in both themes, at 1280 px and at 400 px wide (no sideways scroll).

### Step 4: The gallery and its screenshot manifest

`site/src/data/screenshots.ts`:

```ts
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
```

`Gallery.astro`:
- Find images with `import.meta.glob("../assets/screenshots/**/*.png", { eager: true, import: "default" })`.
- For each shot in the page's locale:
  - **themed:** two `<Image>` (from `astro:assets`), the light one with class `only-light` and the dark one with `only-dark`;
  - **not themed:** one `<Image>` from `any/`;
  - **file missing:** the mockup's `.ph-img` placeholder with `gallery.placeholder`.
- Give every image `alt={caption}`, `widths={[720, 1440]}`, `sizes="(max-width: 900px) 78vw, 720px"` and `loading="lazy"`, and set the caption as `<figcaption>`.
- Keep the mockup's scroller and Previous/Next buttons: a `<script>` with `scrollBy`, honouring reduced motion, and arrow keys on the focused scroller.

`site/src/assets/screenshots/README.md`: the layout from the comment above, the five names, and "PNG, the window only, 1600×1000 px or larger".

**Verify**: `npm run build` → exit 0 with no screenshot files. Then copy any PNG to `site/src/assets/screenshots/en/light/main.png` and `.../en/dark/main.png`, rebuild, and check:
- `dist/index.html` has two `<img` for `main`, with `only-light` and `only-dark`;
- `dist/pl/index.html` still shows the placeholder.

Delete the test PNGs afterwards.

### Step 5: The hero demo, OS detection and the version line

`HeroDemo.astro` replaces the static window in `Hero.astro`:
1. **Markup:** the mockup's `<figure class="app" id="demo">` with its children, ids `d-*` unchanged, every visible string from the dictionary:
   - the menu from `demo.menu` split on `,`;
   - the title `{demo.file} - Clipper Pro`;
   - `demo.start`, `demo.end`, `demo.fast` and `demo.cut`, and the initial status `demo.ready`;
   - the hint paragraph `#d-hint` with `hidden` and `set:html={t(locale, "demo.hint")}`, inside the same `.demo` wrapper.

   The initial markup must show the mockup's initial state (start `00:00:12.500`, end `00:00:41.000`, playhead `00:00:31.240`), so the no-JS picture is complete. Put every string the script needs on the figure as `data-*` attributes (`data-fast`, `data-accurate`, `data-copying`, `data-encoding`, `data-saved-fast`, `data-saved-accurate`, `data-file`, `data-decimal` = `.` or `,`).
2. **Script:** a `<script>` in the component (Astro bundles it as a module). Port the mockup's demo block. Keep the logic; change only:
   - read strings from `demo.dataset` instead of literals;
   - fill `{file}`, `{len}`, `{dur}` and `{pct}` with `String.replace`;
   - `short()` uses `data-decimal` as the decimal separator;
   - guard on `document.getElementById("demo")` existing.
3. **OS detection**, in `Hero.astro`'s script. Detect the platform from `navigator.userAgentData?.platform`, falling back to `navigator.userAgent`:
   - **Linux, not Android:** set the primary button's `href` to `latest("appimage")`, its label to `hero.downloadLinux`, and the meta line to `hero.metaLinux`;
   - **macOS, iOS or Android:** `href="#download"`, label `hero.seeDownloads`, meta `hero.metaOther`;
   - **anything else:** leave the server-rendered Windows defaults.

   Pass the strings and URLs as `data-*` attributes on the button.
4. **`ReleaseInfo.astro`:** an empty `<p class="meta" data-release data-template={t(locale, "release.line")} data-locale={locale} hidden>` above the static meta line, plus a script:
   - fetch `https://api.github.com/repos/Sygnator/clipper-pro/releases/latest` with header `Accept: application/vnd.github+json`;
   - cache `{tag, date}` in `sessionStorage` (key `clipper-release`) for one hour;
   - on success, fill the template: `{version}` is `tag_name` without a leading `v`, and `{date}` is `new Intl.DateTimeFormat(locale, { dateStyle: "long" }).format(new Date(published_at))`. Then unhide the element;
   - on any error, do nothing.

   Set text with `textContent`, never `innerHTML`: it's data from outside.

**Verify**: `npm run build` → exit 0. In `npm run preview`:
- Drag both handles and the playhead: the fields and time update, and the sun moves.
- Mode button: the dashed line appears only in Fast mode.
- Cut: the bar fills and the message appears. In the Polish page it reads `Zapisano zachod-slonca-w-porcie.mp4: …` with decimal commas.
- Click the window, then press `I`, `O`, `Space`, `←`, `Shift+→`, `Home`, `End` and `Ctrl+Enter`.
- With reduced motion on (Windows: Settings → Accessibility → Visual effects → Animation effects off), Cut finishes at once.
- With JS disabled, the picture shows the initial state, the hint stays hidden, and the main button downloads the installer.
- DevTools → Network → offline: no error in the console from `ReleaseInfo`.

### Step 6: Structured data

`StructuredData.astro` renders `<script type="application/ld+json" set:html={JSON.stringify(data)} />` with:

```ts
const data = {
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  name: "Clipper Pro",
  description: t(locale, "meta.description"),
  applicationCategory: "MultimediaApplication",
  operatingSystem: "Windows 10, Windows 11, Linux",
  url: new URL(Astro.url.pathname, Astro.site).href,
  downloadUrl: latest("setup"),
  inLanguage: locale,
  isAccessibleForFree: true,
  license: "https://www.gnu.org/licenses/gpl-3.0.html",
  offers: { "@type": "Offer", price: "0", priceCurrency: "USD" },
};
```

Add nothing else: no `aggregateRating`, `review` or `softwareVersion` (it would go stale between site builds).

**Verify**: `npm run build`; the test in Step 7 parses it.

### Step 7: Tests

- `site/tests/content.test.mjs`: for `features` and `faq`, the set of file names in `src/content/<c>/en/` equals that in `src/content/<c>/pl/`, and each locale has 6 features and 5 FAQ entries.
- Extend `site/tests/built-html.test.mjs`. For both `dist/index.html` and `dist/pl/index.html`:
  - it contains the four `latest/download/` URLs (installer, ZIP, AppImage, SHA256SUMS);
  - it has the ids `demo`, `why`, `modes`, `features`, `gallery`, `download` and `faq`;
  - it has 5 `<details`;
  - the JSON-LD block parses with `JSON.parse`, has `"@type": "SoftwareApplication"`, `offers.price === "0"` and `inLanguage` equal to the page's language, and has no `aggregateRating` key;
  - the demo's initial markup contains `00:00:12.500` and `00:00:41.000`;
  - the Polish page contains `Przytnij` and `Szybki (kopia bez strat)`;
  - no page contains the word `Mockup`.

**Verify**: `npm run build && npm test` → all pass. Break one thing per test once (delete `src/content/faq/pl/free.md`; remove the SHA256SUMS link), see it fail, restore.

## Test plan

Above, in Step 7. Model new tests on `site/tests/built-html.test.mjs` from plan 029. The Python suite must not change: `.venv\Scripts\python.exe -m pytest -q` keeps its counts.

## Done criteria

- [ ] `cd site && npm ci && npm run check && npm run build && npm test` exits 0
- [ ] `content.test.mjs` passes, and `built-html.test.mjs` has the new assertions and passes
- [ ] `grep -rn "fonts.googleapis\|Mockup" site/dist` finds nothing
- [ ] `git diff --stat` lists only in-scope files
- [ ] the manual checks in Step 5's Verify are listed in your report, each with its result
- [ ] `plans/README.md` status row updated

## STOP conditions

Stop and report back (do not improvise) if:
- Plan 029's files or tests are missing, or its checks fail before you start.
- A fact in the copy looks wrong against the code: e.g. `PrivilegesRequired` isn't `lowest` in `packaging/windows/clipper.iss`, or the supported extensions in `src/clipper` differ. Report it; don't change the facts yourself.
- `astro:assets` `<Image>` can't take a glob-imported image, or content collections need a different loader API than this plan describes and the docs don't show an equivalent.
- The demo needs a change to the mockup's logic beyond the four listed in Step 5.2.
- Anything requires editing an out-of-scope file.

## Maintenance notes

- **Screenshots:** drop files into `src/assets/screenshots/<locale>/<theme>/` (plan 031 makes them). No code change is needed, and the placeholders disappear.
- **New FAQ entry or feature:** add the same slug to `en/` and `pl/`; `content.test.mjs` fails otherwise.
- **After 1.2.0**, the AppImage link works; before it, `latest/download/ClipperPro-x86_64.AppImage` returns 404 (v1.1.0 has no AppImage and versioned names). The site goes live with or after 1.2.0 (publication checklist in `plans/README.md`).
- **Reviewers:**
  - all text set from the GitHub API uses `textContent`;
  - `set:html` only on our own dictionary strings;
  - the demo honours reduced motion;
  - no third-party requests other than `api.github.com`.
- **Deferred:** an interactive "your start" slider in the modes section (an idea, not approved); a changelog subpage from `docs/releases/`; a video loop of a real cut (after the owner records the footage).
