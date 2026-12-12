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
