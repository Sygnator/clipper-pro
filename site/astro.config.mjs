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
