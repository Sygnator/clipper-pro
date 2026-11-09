Clipper Pro: licences
=====================

Clipper Pro itself
  Free software under the GNU GPL version 3 or (at your option) any later version, see
  ClipperPro-NOTICE.txt and GPL-3.0.txt. Source: https://github.com/Sygnator/clipper-pro.
  Modified versions must use a different name and logo; ClipperPro-NOTICE.txt has the details.

Clipper Pro ships these programs and libraries alongside its own code.

FFmpeg (folder "ffmpeg")
  Windows: ffmpeg.exe, ffprobe.exe and their DLLs. Linux: ffmpeg/bin/ffmpeg, ffprobe and
  ffmpeg/lib/*.so*. Built by BtbN (https://github.com/BtbN/FFmpeg-Builds)
  with GPL components (libx264 and others). Licence: GNU GPL version 3, see GPL-3.0.txt and
  FFmpeg-LICENSE.txt. The exact build is named in FFmpeg-BUILD.txt. Clipper Pro starts FFmpeg
  as a separate program and never links to it. How to get the source: FFmpeg-source-offer.txt.

Qt and PySide6 (Windows: qt6*.dll, pyside6.abi3.dll, shiboken6.abi3.dll, the PySide6 and
shiboken6 folders, including the Qt plugins in PySide6\qt-plugins. Linux: libQt6*.so*,
libpyside6*.so*, libshiboken6*.so* and the same folders)
  Licence: GNU LGPL version 3, see LGPL-3.0.txt (which adds to GPL-3.0.txt), and
  Qt-PySide6-NOTICE.txt for where to get the source and how to replace these libraries.

Other system libraries (Linux)
  Listed in bundled-system-libraries.txt, each with its Ubuntu package's copyright file
  (system-<package>-copyright.txt).

Python (python312.dll, the *.pyd modules and the standard library compiled into the exe)
  Licence: Python Software Foundation License, see Python-LICENSE.txt.

Nuitka runtime (the C runtime compiled into ClipperPro.exe)
  Licence: Nuitka-LICENSE.txt with the Nuitka Runtime Library Exception in
  Nuitka-LICENSE-RUNTIME.txt, which allows programs of any licence. See also Nuitka-NOTICE.txt.
