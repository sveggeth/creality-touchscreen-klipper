#!/bin/bash
# Installs the touchscreen plugin and builds the printer firmware.
#   bash install.sh          STM32F401 board (most S1 Pro / S1 Plus)
#   bash install.sh f103     STM32F103 board
#   KLIPPER=~/klipper bash install.sh
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
KLIPPER="${KLIPPER:-$HOME/klipper}"
# Run with bash so it works even if the files lost their executable flag
# (e.g. uploaded through GitHub's website)
bash "$HERE/scripts/patch_klipper.sh" "$KLIPPER"
bash "$HERE/scripts/build_firmware.sh" "$KLIPPER" "${1:-f401}"
echo
echo "Add [creality_touchscreen] to printer.cfg and restart Klipper."
