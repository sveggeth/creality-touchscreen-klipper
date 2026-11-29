#!/bin/bash
# Installs the touchscreen plugin and builds the printer firmware.
#   ./install.sh            STM32F401 board (most S1 Pro / S1 Plus)
#   ./install.sh f103       STM32F103 board
#   KLIPPER=~/klipper ./install.sh
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
KLIPPER="${KLIPPER:-$HOME/klipper}"
"$HERE/scripts/patch_klipper.sh" "$KLIPPER"
"$HERE/scripts/build_firmware.sh" "$KLIPPER" "${1:-f401}"
echo
echo "Add [creality_touchscreen] to printer.cfg and restart Klipper."
