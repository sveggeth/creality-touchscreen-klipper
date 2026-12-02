#!/bin/bash
# Installs the touchscreen plugin in a Klipper checkout by linking the
# plugin files into klippy/extras. Updating this folder (git pull or
# Mainsail's update manager) then updates the plugin too.
# Only adds files git is told to ignore, so Klipper stays "clean" for
# Moonraker's update manager. Usage: patch_klipper.sh [path-to-klipper]
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
KLIPPER="${1:-$HOME/klipper}"

if [ ! -d "$KLIPPER/klippy/extras" ]; then
    echo "Can't find Klipper at $KLIPPER" >&2
    exit 1
fi

FILES="klippy/extras/creality_touchscreen.py
klippy/extras/creality_touchscreen_klipperui.py
klippy/extras/creality_touchscreen_layout.py"
for f in $FILES; do
    rm -f "$KLIPPER/$f"
    ln -s "$HERE/$f" "$KLIPPER/$f"
done

# Tell git to ignore our files
EXCL="$KLIPPER/.git/info/exclude"
if [ -d "$KLIPPER/.git/info" ]; then
    touch "$EXCL"
    for f in $FILES src/stm32/screen_uart.c; do
        grep -qx "$f" "$EXCL" || echo "$f" >> "$EXCL"
    done
fi

# Older versions of this installer left two build files modified
if git -C "$KLIPPER" diff --quiet -- src/stm32/Kconfig src/stm32/Makefile \
        2>/dev/null; then
    :
else
    git -C "$KLIPPER" checkout -- src/stm32/Kconfig src/stm32/Makefile
    echo "Restored Klipper's Kconfig/Makefile (no longer needed)"
fi

# Pillow turns slicer thumbnails into pictures the screen can show
if [ -x "$HOME/klippy-env/bin/pip" ]; then
    "$HOME/klippy-env/bin/python" -c "import PIL" 2>/dev/null || \
        "$HOME/klippy-env/bin/pip" install -q pillow || \
        echo "Couldn't install Pillow - thumbnails will be blank"
fi

# Check printer.cfg for the [creality_touchscreen] section
CFG="$HOME/printer_data/config/printer.cfg"
if [ -f "$CFG" ]; then
    if grep -qE '^[[:space:]]+\[creality_touchscreen\]' "$CFG"; then
        echo
        echo "WARNING: [creality_touchscreen] in printer.cfg is indented."
        echo "Klipper reads it as part of the section above (e.g. a macro),"
        echo "so the touchscreen plugin won't load. Move it to the start of"
        echo "a line, outside any macro, with its options under it."
        echo
    elif ! grep -qE '^\[creality_touchscreen\]' "$CFG"; then
        echo
        echo "Reminder: add a [creality_touchscreen] section to printer.cfg"
        echo
    fi
fi

echo "Touchscreen plugin installed in $KLIPPER"
