#!/bin/bash
# Builds Klipper's printer firmware with the touchscreen bridge added.
# Klipper's Kconfig/Makefile are changed only while compiling and put back
# afterwards, so the update manager keeps working.
# Usage: build_firmware.sh [path-to-klipper] [f401|f103]
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
KLIPPER="${1:-$HOME/klipper}"
CHIP="${2:-f401}"
KC="$KLIPPER/src/stm32/Kconfig"
MF="$KLIPPER/src/stm32/Makefile"

if [ ! -f "$KC" ]; then
    echo "Can't find Klipper at $KLIPPER" >&2
    exit 1
fi
if ! git -C "$KLIPPER" diff --quiet -- src/stm32/Kconfig src/stm32/Makefile
then
    git -C "$KLIPPER" checkout -- src/stm32/Kconfig src/stm32/Makefile
fi

restore() {
    git -C "$KLIPPER" checkout -- src/stm32/Kconfig src/stm32/Makefile
}
trap restore EXIT

cp "$HERE/src/stm32/screen_uart.c" "$KLIPPER/src/stm32/screen_uart.c"
python3 - "$KC" <<'PY'
import sys
path = sys.argv[1]
text = open(path).read()
block = '''# >>> creality_touchscreen
config SCREEN_UART
    bool "Creality touchscreen on USART2 (PA3/PA2)" if (MACH_STM32F1 || MACH_STM32F4) && !STM32_SERIAL_USART2
    default n
# <<< creality_touchscreen

'''
idx = text.rstrip().rfind('endif')
if idx < 0:
    sys.exit("Kconfig layout not recognised")
open(path, 'w').write(text[:idx] + block + text[idx:])
PY
echo 'src-$(CONFIG_SCREEN_UART) += stm32/screen_uart.c' >> "$MF"

cd "$KLIPPER"
case "$CHIP" in
    f401|F401)
        MACH=CONFIG_MACH_STM32F401=y
        FLASH=CONFIG_STM32_FLASH_START_10000=y
        ;;
    f103|F103)
        MACH=CONFIG_MACH_STM32F103=y
        FLASH=CONFIG_STM32_FLASH_START_7000=y
        ;;
    *)
        echo "Unknown chip '$CHIP' (use f401 or f103)" >&2
        exit 1
        ;;
esac
cat > .config <<CFG
CONFIG_LOW_LEVEL_OPTIONS=y
CONFIG_MACH_STM32=y
$MACH
$FLASH
CONFIG_STM32_CLOCK_REF_8M=y
CONFIG_STM32_SERIAL_USART1=y
CONFIG_SERIAL_BAUD=250000
CONFIG_SCREEN_UART=y
CFG
make olddefconfig >/dev/null
grep -q "CONFIG_SCREEN_UART=y" .config || { echo "Patch failed" >&2; exit 1; }
make clean >/dev/null
make -j"$(nproc)"

OUT="$HOME/printer_data/config/touchscreen_firmware"
rm -rf "$OUT"
mkdir -p "$OUT"
if [ "$CHIP" = "f103" ] || [ "$CHIP" = "F103" ]; then
    cp out/klipper.bin "$OUT/firmware.bin"
    WHERE="the root of the SD card"
else
    mkdir -p "$OUT/STM32F4_UPDATE"
    cp out/klipper.bin "$OUT/STM32F4_UPDATE/firmware.bin"
    WHERE="a folder called STM32F4_UPDATE on the SD card"
fi
echo
echo "Firmware is in $OUT"
echo "Copy firmware.bin to $WHERE, then power the printer on with the card in."
