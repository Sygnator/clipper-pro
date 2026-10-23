# Portable mode is on when `settings.ini` sits next to the executable

Settings are a QSettings INI file. If `settings.ini` exists in the App dir, the app is in Portable mode: settings, thumbnail cache and logs all live beside the exe. Otherwise they go to the per-user locations: on Windows, settings in `%APPDATA%\ClipperPro` and cache and logs in `%LOCALAPPDATA%\ClipperPro`; on Linux, the XDG config, cache and state directories. The portable ZIP ships an empty `settings.ini`; the installer doesn't. One rule that users can see and change by hand beats a hidden flag or a registry check.

## Considered options

- **A `--portable` flag or a `portable.txt` marker:** the flag is easy to forget in shortcuts, and a separate marker is a second file whose only job is the one `settings.ini` can do itself.
