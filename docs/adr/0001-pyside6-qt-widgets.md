# PySide6 (Qt 6.8 LTS) with Qt Widgets for the UI

The legacy Tkinter UI can't play video, draw a zoomable timeline or follow the system theme, and those are the core of the planned features (BLUEPRINT §7.2). We use PySide6 on the Qt 6.8 LTS line with Qt Widgets rather than QML: Qt Multimedia plays what FFmpeg plays, `QPainter` covers the custom timeline, and drag-and-drop, translations, palettes and Linux support come built in. The LTS pin (`PySide6>=6.8,<6.9`) trades newer features for a stable base during the rebuild.

## Considered options

- **Tkinter + python-vlc:** keeps the stack, but needs a second media engine and still has no theming or HiDPI story.
- **QML / Qt Quick:** smoother animation, but a second language and harder testing for a tool that is mostly forms and one custom widget.
- **Electron or Tauri:** a web stack and a much larger runtime for a single-window utility.
