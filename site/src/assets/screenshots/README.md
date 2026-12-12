# Screenshots for the gallery

The gallery (`src/components/Gallery.astro`) picks up files from here by name. Nothing in the
code changes when a file appears: the placeholder for that screenshot goes away.

Layout: `src/assets/screenshots/<locale>/<theme>/<name>.png`

- `<locale>` is `en` or `pl`.
- `<theme>` is `light` or `dark` for the themed shots (`main`, `zoom`, `settings`), and `any`
  for the shots that look the same in both themes (`explorer`, `linux`).
- `<name>` is one of `main`, `zoom`, `settings`, `explorer`, `linux`.

The list, the captions and which shots are themed live in `src/data/screenshots.ts`.

Format: PNG, the window only, 1600x1000 px or larger.
