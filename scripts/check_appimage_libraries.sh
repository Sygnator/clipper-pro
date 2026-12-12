#!/bin/sh
# Checks the AppImage the way a desktop would run it (release.yml runs this in clean Debian 12
# and Arch containers with a desktop's libraries installed): every library the app, Qt's X11
# and Wayland platform plugins, Qt Multimedia, Qt Network and Qt D-Bus need must be found,
# then --self-test must pass (ADR 0009).
#
#     sh scripts/check_appimage_libraries.sh /path/to/ClipperPro-<version>-x86_64.AppImage
set -eu
app="$1"
work="$(mktemp -d)"
cd "$work"
"$app" --appimage-extract >/dev/null
root=squashfs-root/usr/lib/clipper-pro
if [ -z "$(find "$root" -name libqxcb.so -type f)" ]; then
    echo "libqxcb.so is not in the AppImage"
    exit 1
fi
missing="$(find "$root" -type f \( -name ClipperPro -o -name libqxcb.so -o -name 'libqwayland-*.so' \
    -o -name libffmpegmediaplugin.so -o -name 'libQt6XcbQpa.so.*' -o -name 'libQt6Multimedia.so.*' \
    -o -name 'libQt6Network.so.*' -o -name 'libQt6DBus.so.*' \) -exec ldd {} \; \
    | grep 'not found' | sort -u || true)"
if [ -n "$missing" ]; then
    echo "Libraries not found:"
    echo "$missing"
    exit 1
fi
echo "libraries: OK"
"$app" --self-test
