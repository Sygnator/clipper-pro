import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const dist = fileURLToPath(new URL("../dist", import.meta.url));
const BASE = "/clipper-pro/";

if (!existsSync(join(dist, "index.html"))) {
  assert.fail("run npm run build first");
}

function htmlFiles(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? htmlFiles(path) : path.endsWith(".html") ? [path] : [];
  });
}

/** Every URL in href, src and srcset attributes. */
function urls(html) {
  const found = [];
  for (const m of html.matchAll(/\s(?:href|src)="([^"]*)"/g)) found.push(m[1]);
  for (const m of html.matchAll(/\ssrcset="([^"]*)"/g)) {
    for (const part of m[1].split(",")) found.push(part.trim().split(/\s+/)[0]);
  }
  return found;
}

const pages = htmlFiles(dist).map((file) => ({
  name: relative(dist, file).replaceAll("\\", "/"),
  html: readFileSync(file, "utf8"),
}));

test("there are pages to check", () => {
  assert.ok(pages.length >= 2);
});

for (const { name, html } of pages) {
  test(`${name}: no root-relative URL bypasses the base`, () => {
    const bad = urls(html).filter(
      (u) => u.startsWith("/") && !u.startsWith("//") && !u.startsWith(BASE),
    );
    assert.deepEqual(bad, []);
  });

  test(`${name}: lang, h1, canonical and hreflang`, () => {
    const lang = name.startsWith("pl/") ? "pl" : "en";
    assert.ok(html.includes(`<html lang="${lang}"`), `html lang should be ${lang}`);
    assert.equal(html.match(/<h1[\s>]/g)?.length, 1);
    assert.match(html, /<link rel="canonical" href="https:\/\/[^"]+">/);
    for (const code of ["en", "pl", "x-default"]) {
      assert.ok(html.includes(`hreflang="${code}"`), `missing hreflang ${code}`);
    }
  });
}

test("the main button without JS downloads the Windows installer", () => {
  const html = readFileSync(join(dist, "index.html"), "utf8");
  assert.ok(
    html.includes(
      "https://github.com/Sygnator/clipper-pro/releases/latest/download/ClipperPro-win64-setup.exe",
    ),
  );
});

// Content added by plan 030.
const DOWNLOAD = "https://github.com/Sygnator/clipper-pro/releases/latest/download/";

for (const [name, lang] of [
  ["index.html", "en"],
  ["pl/index.html", "pl"],
]) {
  const html = pages.find((page) => page.name === name)?.html ?? "";

  test(`${name}: links the four release files`, () => {
    for (const file of [
      "ClipperPro-win64-setup.exe",
      "ClipperPro-win64-portable.zip",
      "ClipperPro-x86_64.AppImage",
      "SHA256SUMS",
    ]) {
      assert.ok(html.includes(DOWNLOAD + file), `missing ${file}`);
    }
  });

  test(`${name}: has every section`, () => {
    for (const id of ["demo", "why", "modes", "features", "download", "faq"]) {
      assert.ok(html.includes(`id="${id}"`), `missing id ${id}`);
    }
  });

  test(`${name}: has five FAQ entries`, () => {
    assert.equal(html.match(/<details[\s>]/g)?.length, 5);
  });

  test(`${name}: structured data parses and invents nothing`, () => {
    const match = html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/);
    assert.ok(match, "no JSON-LD block");
    const data = JSON.parse(match[1]);
    assert.equal(data["@type"], "SoftwareApplication");
    assert.equal(data.offers.price, "0");
    assert.equal(data.inLanguage, lang);
    assert.ok(!("aggregateRating" in data));
    assert.ok(!("review" in data));
  });

  test(`${name}: the demo starts in its initial state`, () => {
    assert.ok(html.includes("00:00:12.500"));
    assert.ok(html.includes("00:00:41.000"));
  });

  test(`${name}: is not the mockup`, () => {
    assert.ok(!html.includes("Mockup"));
  });
}

test("the Polish page uses the app's own Polish words", () => {
  const html = pages.find((page) => page.name === "pl/index.html")?.html ?? "";
  assert.ok(html.includes("Przytnij"));
  assert.ok(html.includes("Szybki (bez strat)"));
});

// Social preview and touch icon (plan 031).
for (const [name, lang] of [
  ["index.html", "en"],
  ["pl/index.html", "pl"],
]) {
  const html = pages.find((page) => page.name === name)?.html ?? "";

  test(`${name}: og:image, twitter card and touch icon`, () => {
    const image = html.match(/<meta property="og:image" content="([^"]+)"/)?.[1] ?? "";
    assert.match(image, new RegExp(`^https://.+/clipper-pro/og-${lang}\.png$`));
    assert.ok(html.includes('property="og:image:width" content="1200"'));
    assert.ok(html.includes('property="og:image:height" content="630"'));
    assert.ok(html.includes('name="twitter:card" content="summary_large_image"'));
    assert.ok(html.includes('rel="apple-touch-icon" href="/clipper-pro/apple-touch-icon.png"'));
  });
}

test("the social images and the touch icon are in the build", () => {
  for (const file of ["og-en.png", "og-pl.png", "apple-touch-icon.png"]) {
    assert.ok(existsSync(join(dist, file)), `${file} is missing from dist`);
  }
});
