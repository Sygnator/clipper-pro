import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const root = new URL("..", import.meta.url);
const script = readFileSync(new URL("../scripts/build_common.py", root), "utf8");
const downloads = readFileSync(new URL("src/lib/downloads.ts", root), "utf8");

const names = [
  ...script.matchAll(/^(WINDOWS_PORTABLE_ZIP|WINDOWS_SETUP_EXE|LINUX_APPIMAGE) = "([^"]+)"$/gm),
].map((m) => m[2]);

test("the build script defines the release file names", () => {
  assert.equal(names.length, 3, "build_common.py has no release file names: is PR #37 merged?");
});

test("the site links to the names the build script produces", () => {
  for (const name of [...names, "SHA256SUMS"]) {
    assert.ok(downloads.includes(`"${name}"`), `downloads.ts lacks "${name}"`);
  }
});
