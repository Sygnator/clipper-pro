// The release files keep fixed names (scripts/build_common.py), so these links always point
// at the latest stable release; /latest skips pre-releases. tests/downloads.test.mjs checks
// that the names match the build script.
export const REPO = "https://github.com/Sygnator/clipper-pro";
export const FILES = {
  setup: "ClipperPro-win64-setup.exe",
  portable: "ClipperPro-win64-portable.zip",
  appimage: "ClipperPro-x86_64.AppImage",
  sums: "SHA256SUMS",
} as const;

export function latest(file: keyof typeof FILES): string {
  return `${REPO}/releases/latest/download/${FILES[file]}`;
}
