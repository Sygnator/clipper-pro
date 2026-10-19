# Clipper Pro (VideoCutter)

A simple Windows desktop app for trimming video files with ffmpeg. Pick (or drag in) a video, set the start and end points, and save the clip.

Cutting uses `-c copy`, so it is fast and lossless (no re-encoding). Because of that, cuts snap to the nearest keyframe and may not be frame-exact.

## Features

- Open a video via file dialog or drag and drop (`.mp4`, `.mov`, `.mkv`, `.avi`, `.webm`, `.m4v`)
- Set the range with sliders or by typing a time (`12.5` or `00:01:12.500`)
- Progress bar and cancel button
- Output defaults to `clip_<original name>` next to the source file

## Requirements

- Python 3.9+ with Tkinter
- `ffmpeg.exe` and `ffprobe.exe`, either on `PATH` or in the project folder
- Optional: `tkinterdnd2` for drag and drop

```sh
pip install tkinterdnd2
```

## Run

```sh
python video_cutter_gui.py
```

## Build a standalone .exe

Put `ffmpeg.exe` and `ffprobe.exe` in the project folder (they are not in git because of their size), then:

```sh
pip install pyinstaller
pyinstaller VideoCutter.spec
```

The single-file executable, with ffmpeg bundled, is written to `dist/VideoCutter.exe`.

## Note

The app's interface is in Polish.
