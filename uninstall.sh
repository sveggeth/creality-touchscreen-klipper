#!/bin/bash
# Removes the touchscreen plugin files from Klipper.
set -e
KLIPPER="${KLIPPER:-$HOME/klipper}"
cd "$KLIPPER"
git diff --quiet -- src/stm32/Kconfig src/stm32/Makefile || \
    git checkout -- src/stm32/Kconfig src/stm32/Makefile
rm -f src/stm32/screen_uart.c klippy/extras/creality_touchscreen*.py
echo "Touchscreen plugin removed. Remove [creality_touchscreen] from"
echo "printer.cfg too."
