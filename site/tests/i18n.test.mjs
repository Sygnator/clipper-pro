import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const root = new URL("..", import.meta.url);

// Keys are quoted in the dictionaries because they contain dots.
function entries(file) {
  const text = readFileSync(new URL(`src/i18n/${file}`, root), "utf8");
  const found = new Map();
  const re = /^\s*"([a-z]+\.[a-zA-Z.]+)":\s*("(?:[^"\\]|\\.)*")?/gm;
  let match;
  while ((match = re.exec(text))) {
    let value = match[2];
    if (value === undefined) {
      // The value sits on the next line.
      const rest = text.slice(re.lastIndex).match(/^\s*("(?:[^"\\]|\\.)*")/);
      value = rest ? rest[1] : "";
    }
    found.set(match[1], value);
  }
  return found;
}

const en = entries("en.ts");
const pl = entries("pl.ts");

test("the dictionaries are not empty", () => {
  assert.ok(en.size > 10);
});

test("English and Polish have the same keys", () => {
  assert.deepEqual([...pl.keys()].sort(), [...en.keys()].sort());
});

test("no Polish value is left in English", () => {
  const same = [...en].filter(([key, value]) => pl.get(key) === value).map(([key]) => key);
  assert.deepEqual(same, []);
});
