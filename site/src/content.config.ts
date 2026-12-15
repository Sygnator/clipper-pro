import { defineCollection } from "astro:content";
import { z } from "astro/zod";
import { glob } from "astro/loaders";

// Entries live in src/content/<collection>/<locale>/<slug>.md, so an entry's id starts with
// "en/" or "pl/". The same slugs must exist in both locales (tests/content.test.mjs).
const features = defineCollection({
  loader: glob({ pattern: "**/*.md", base: "./src/content/features" }),
  schema: z.object({
    title: z.string(),
    icon: z.enum(["keyframes", "range", "folder", "shield", "theme", "keyboard", "queue", "waveform"]),
    order: z.number(),
  }),
});

const faq = defineCollection({
  loader: glob({ pattern: "**/*.md", base: "./src/content/faq" }),
  schema: z.object({ question: z.string(), order: z.number(), open: z.boolean().default(false) }),
});

export const collections = { features, faq };
