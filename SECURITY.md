# Security policy

## Supported versions

Security fixes go into the latest release only. Please check that the problem still happens in the [latest release](https://github.com/Sygnator/clipper-pro/releases/latest) before you report it.

## Reporting a vulnerability

Please don't open a public issue for a security problem. Report it privately instead:

1. Open the repository's [**Security** tab](https://github.com/Sygnator/clipper-pro/security).
2. Choose **Report a vulnerability**.

Only the maintainer sees the report. Please include:

- what an attacker could do, and under what conditions;
- the steps to reproduce it, with a sample file if one is needed;
- the Clipper Pro version (**Help → About**), and your system: Windows or Linux, and its version;
- whether you used the installer, the portable ZIP or the AppImage.

You'll get an answer in the report. Once a fix is released, the advisory is published, with credit to you if you want it.

## Scope

In scope:

- the Clipper Pro app;
- its installer, the portable ZIP and the AppImage;
- the Explorer menu entry and the Linux applications-menu entry;
- the release workflow and the published files.

FFmpeg is a separate project. Clipper Pro bundles a build of it and runs it as a separate program. Report a bug in FFmpeg itself to [FFmpeg](https://ffmpeg.org/security.html). If the bundled build is outdated or affected by a known FFmpeg vulnerability, report that here.
