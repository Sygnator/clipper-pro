# One network request: a daily check for a newer release

Clipper Pro works offline, and until 1.2.0 it made no network requests. Users didn't find out about new versions, so from issue #47 on the app asks GitHub for the latest release, `GET https://api.github.com/repos/Sygnator/clipper-pro/releases/latest`, and shows a non-modal notice when it is newer. It asks at most once a day, 3 s after the window opens, and only when **Settings → Tell me when a new version is available** is on. It is on by default (the owner's decision). **Help → Check for updates…** asks on demand, whatever the setting. The request carries `User-Agent: ClipperPro` and nothing else about the user or the system; GitHub sees the IP address. Nothing is downloaded or installed: **Download** opens the release page, a URL the app builds from the validated tag, never one taken from the answer. The request goes through `QNetworkAccessManager` on the event loop (ADR 0004), and every failure is silent in the automatic check. On Windows it uses the system's TLS (schannel), not OpenSSL: Qt's OpenSSL backend loads `libssl-3-x64.dll` by name from the DLL search path, and one from another program on PATH (PostgreSQL, for one) next to Python's already loaded `libcrypto` crashed the app. On Linux it uses the system's OpenSSL. This is the only network access in the app; any other needs its own ADR.

## Considered options

- **Ask on first start whether to check:** more private, but an extra prompt for something that sends no personal data. The setting is one click away.
- **Off by default:** most users would never learn about new versions, which is the problem this solves.
- **Automatic download or install:** needs signed builds, a different path per package (installer, portable ZIP, AppImage) and much more trust. The user decides when to update.
- **`urllib` on a worker thread:** ADR 0004 forbids threads; `QNetworkAccessManager` needs none.
- **A version file on the website:** one more thing to publish on every release; GitHub's API already knows the latest release and skips pre-releases.
- **An installer option for the setting:** covers only the Windows installer, and the installer would have to write the app's settings file. Possible later as its own issue.
