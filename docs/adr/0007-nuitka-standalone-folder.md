# Nuitka standalone folder build instead of a PyInstaller one-file exe

The legacy one-file PyInstaller exe unpacked about 200 MB to a temp folder on every launch, and one-file packers attract antivirus false positives (BLUEPRINT §4, §7.4). We build with Nuitka `--standalone` into `dist/ClipperPro/`, zip that folder for the portable release, and wrap it in an Inno Setup installer. The folder layout starts fast, keeps the LGPL Qt libraries replaceable by users, and puts the bundled `ffmpeg/` folder where `locate.py` expects it. Every built artifact must pass `ClipperPro.exe --self-test` in the release workflow.

## Considered options

- **PyInstaller `--onedir`:** the fallback if Nuitka's PySide6 or Qt Multimedia plugin handling breaks. It gives the same layout with a slower start and more false positives.
