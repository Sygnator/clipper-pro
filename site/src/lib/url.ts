// Every internal link and asset goes through here, so the site works under a base path
// (https://sygnator.github.io/clipper-pro/) and on a custom domain alike.
const BASE = import.meta.env.BASE_URL.replace(/\/+$/, "");

/** An absolute path under the site's base, e.g. url("favicon.svg") -> "/clipper-pro/favicon.svg". */
export function url(path = ""): string {
  return `${BASE}/${path.replace(/^\/+/, "")}`;
}
