import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync } from "node:fs";

const root = new URL("../src/content/", import.meta.url);

// How many entries each collection has per locale (features and FAQ of the approved mockup).
const expected = { features: 6, faq: 5 };

function names(collection, locale) {
  return readdirSync(new URL(`${collection}/${locale}/`, root))
    .filter((name) => name.endsWith(".md"))
    .sort();
}

for (const [collection, count] of Object.entries(expected)) {
  test(`${collection}: English and Polish have the same entries`, () => {
    assert.deepEqual(names(collection, "pl"), names(collection, "en"));
  });

  for (const locale of ["en", "pl"]) {
    test(`${collection}/${locale} has ${count} entries`, () => {
      assert.equal(names(collection, locale).length, count);
    });
  }
}
