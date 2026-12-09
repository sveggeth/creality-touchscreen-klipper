# Stock touchscreen for the Ender-3 S1 Pro on Klipper

This brings the stock Creality touchscreen back to life under Klipper. The
screen stays plugged into the printer's mainboard, exactly as it is now. No
rewiring is needed, and it works with the DWIN and DACAI versions of the
screen.
[buy me a coffee](https://buymeacoffee.com/sveggeth)

![Klipper-style screen layout](docs/screenshots/overview.png)

*The optional Klipper-style layout. Images are rendered from the actual
screen firmware files by the project's screen simulator.*

## How it works

- **Printer firmware** (`src/stm32/screen_uart.c`): a small addition to
  Klipper's mainboard firmware. It passes bytes between Klipper and the
  screen's serial port (USART2, pins PA3/PA2) and does nothing else.
- **Klipper plugin** (`klippy/extras/creality_touchscreen.py`): speaks
  Creality's screen protocol. It was built from Creality's own published
  Marlin source and screen project files, so it uses the same pages, buttons
  and data addresses as the stock firmware.

Your screen keeps its stock Creality firmware. Don't flash a custom screen
UI.

## What works

| Screen area | Under Klipper |
|---|---|
| Home page temps, fan, Z offset | Live |
| File list (newest 20 G-code files from Klipper's gcodes folder) | Pick a file and print |
| Printing page: progress, elapsed and remaining time | Live, including prints started from Mainsail/Fluidd |
| Pause, resume, stop | Run `PAUSE`, `RESUME`, `CANCEL_PRINT` |
| Adjust during print: speed, temps, fan, Z offset (babystep) | Yes |
| Move axes (10 / 1 / 0.1 mm), home, motors off | Yes; homes first if needed |
| Temperature page, PLA/ABS preheat, cool down | Yes; presets you edit are remembered |
| Filament load/unload | Heats to 200 °C if the nozzle is cold, then extrudes or retracts |
| Leveling: 5-point paper check, Z offset, auto level | Auto level runs `BED_MESH_CALIBRATE` |
| Language | Remembered |
| Advanced: max velocity / accel / corner speed (X, Y) | Changes them live with `SET_VELOCITY_LIMIT` |
| Advanced: steps/mm, PID, Z/E limits | Shown but read-only; edit `printer.cfg` instead |
| Errors (thermal runaway etc.) | Error page shows the message. Tap OK to run `FIRMWARE_RESTART` |
| Power-loss resume, factory reset, laser module, Wi-Fi | Not available under Klipper |

## Install

You need SSH access to the Pi. Klipper's normal install already includes
the ARM compiler.

1. Download this project and run the installer:

   ```bash
   cd ~
   git clone https://github.com/sveggeth/creality-touchscreen-klipper.git
   cd creality-touchscreen-klipper
   bash install.sh          # STM32F401 board (most S1 Pro / S1 Plus)
   # bash install.sh f103   # STM32F103 boards
   ```

   This links the plugin into `~/klipper` and builds the printer firmware.
   Your settings are set automatically: 64 KiB bootloader, USART1 PA10/PA9
   at 250000 baud, plus the touchscreen. Keep the
   `~/creality-touchscreen-klipper` folder, because Klipper loads the plugin
   from it.
2. Flash the printer:
   - Copy `~/printer_data/config/touchscreen_firmware/STM32F4_UPDATE/firmware.bin`
     to an SD card, inside a folder named `STM32F4_UPDATE`. You can download
     the file from Mainsail's config folder.
   - Power the printer off, insert the card, then power it on. Wait about
     30 seconds and remove the card.
   - If it doesn't seem to flash, rename the file (e.g. `firmware2.bin`)
     and try again.
3. Add to `printer.cfg`:

   ```ini
   [creality_touchscreen]
   ```

   You also need `[virtual_sdcard]` and `[pause_resume]`. Mainsail and
   Fluidd configs already include them.
4. Add this to `moonraker.conf` so Mainsail shows updates for the plugin:

   ```ini
   [update_manager creality_touchscreen]
   type: git_repo
   path: ~/creality-touchscreen-klipper
   origin: https://github.com/sveggeth/creality-touchscreen-klipper.git
   primary_branch: main
   managed_services: klipper
   ```

5. Restart Klipper with `FIRMWARE_RESTART`. With the stock screen
   firmware, the screen shows a progress bar, beeps, and lands on the home
   page.

## Klipper-style screen 

Instead of Creality's menus, the screen can run a simpler Klipper-style
layout:

- **Home:** temperatures, Print a file, Temperature, Filament, Options,
  Home all, and part fan on/off.
- **Printing:** slicer thumbnail, percentage, time left, elapsed time,
  layer, temperatures, and buttons for Pause, Filament (change filament
  mid-print) and Nozzle temperature.
- **Paused:** Resume, Filament and Cancel (with a confirmation).
- **Temperature:** nozzle −10/−1/+1/+10, PLA/PETG/ABS presets, bed ±5, and
  cool down.
- **Filament:** heat, load, unload and purge, plus Resume print when
  paused.
- **Options:** eight buttons you can set in `printer.cfg`.
- **Level & Z offset:** paper test above each of the four bed screws, then
  `PROBE_CALIBRATE` with ±1 / ±0.1 / ±0.025 mm buttons, Accept, and Save.
- **Nozzle change:** heats to 250 °C and raises the head, then cools down
  when you tap Done.

This needs new firmware on the screen itself (a different SD card from the
printer's). You can always go back to Creality's.

### Screens

<table>
<tr>
<td align="center"><img src="docs/screenshots/home.png" width="200"><br>Home</td>
<td align="center"><img src="docs/screenshots/printing.png" width="200"><br>Printing</td>
<td align="center"><img src="docs/screenshots/paused.png" width="200"><br>Paused</td>
<td align="center"><img src="docs/screenshots/cancel_dialog.png" width="200"><br>Cancel confirmation</td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/files.png" width="200"><br>Files</td>
<td align="center"><img src="docs/screenshots/print_file.png" width="200"><br>Print a file</td>
<td align="center"><img src="docs/screenshots/temperature.png" width="200"><br>Temperature</td>
<td align="center"><img src="docs/screenshots/filament.png" width="200"><br>Filament</td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/options.png" width="200"><br>Options</td>
<td align="center"><img src="docs/screenshots/level.png" width="200"><br>Level &amp; Z offset</td>
<td align="center"><img src="docs/screenshots/level_screw.png" width="200"><br>Paper test at a screw</td>
<td align="center"><img src="docs/screenshots/probe_calibrate.png" width="200"><br>Probe Z offset</td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/nozzle_change.png" width="200"><br>Nozzle change</td>
<td align="center"><img src="docs/screenshots/error.png" width="200"><br>Error / restart</td>
<td align="center"><img src="docs/screenshots/print_finished.png" width="200"><br>Print finished</td>
<td></td>
</tr>
</table>

### Flash the screen

1. Use a micro SD card of 32 GB or less, formatted FAT32 with a 4096-byte
   allocation unit and an MBR (not GPT) partition table. For cards over
   8 GB, make a small partition (e.g. 2 GB) and format that.
2. Copy **both** folders from `screen_firmware` (`private` and `DWIN_SET`)
   to the root of the card. Your DACAI screen reads `private`; DWIN screens
   read `DWIN_SET`.
3. Power off the printer, remove the four screws on the back of the
   screen, and put the card in the slot on the screen's board.
4. Power on. A DACAI screen shows a blue background with red text while it
   copies the files. Wait until it finishes, power off, take the card out
   and close the screen.
5. In `printer.cfg`:

   ```ini
   [creality_touchscreen]
   layout: klipper
   ```

   Restart Klipper. The screen shows "Klipper Starting..." at power-on,
   then the home page once Klipper is ready.
6. Run `TOUCHSCREEN_THUMBNAIL_TEST` from the Mainsail console. If a red
   circle with a white bar appears on the screen, thumbnails work. If not,
   see "Thumbnails don't show" under Troubleshooting. Everything else works
   without thumbnails.

**Thumbnail support:** thumbnails are tested on the **DACAI** screen with
the screen software it ships with. No `firmware.zlib` or other Creality
update is needed. **DWIN** screens (the ones with a metal "box" module on
the back) can't show JPEG thumbnails with Creality's original screen
software, so there the plugin draws the thumbnail as small coloured blocks
instead. This is **experimental**: set `screen_type: dwin` under
`[creality_touchscreen]` and flash the current `DWIN_SET` folder. The rest
of the layout works on both screens.

**After updating this project**, flash `screen_firmware` again if it
changed (the release notes / commit message will say so). The plugin works
with older screen files too, but new pages only appear after flashing.

**To go back to Creality's screen:** download the Ender-3 S1 Pro firmware
from Creality's website, flash its `private` and `DWIN_SET` folders the
same way, and set `layout: stock` (or remove the line).

Thumbnails come from the G-code file (PrusaSlicer, OrcaSlicer, SuperSlicer,
Cura with the Moonraker thumbnail script, and Creality Print formats), or from
the copies Moonraker keeps in `gcodes/.thumbs`. Turn on thumbnails in your
slicer at 300x300 PNG. Mainsail's recommended slicer settings already do
this.

### Klipper-style layout options

```ini
[creality_touchscreen]
layout: klipper
#screen_type: dacai           # or dwin (DWIN screens use a fixed-width font,
                             # and get thumbnails drawn as coloured blocks)
#dwin_thumbnail: graphics    # DWIN only: graphics (blocks) or jpeg
#ready_timeout: 10           # seconds on the boot logo before showing
                             # the error page with a Restart button
#auto_restart: True          # run FIRMWARE_RESTART by itself when the
                             # printer board comes back after being
                             # switched off (or was off when Klipper started)
#pla_hotend_temp: 200
#pla_bed_temp: 60
#petg_hotend_temp: 235
#petg_bed_temp: 80
#abs_hotend_temp: 245
#abs_bed_temp: 100
#filament_change_temp: 220
#load_length: 50
#unload_length: 60
#purge_length: 10
#nozzle_change_temp: 250
#nozzle_change_lift: 50
#screw_positions: 30,30, 190,30, 190,190, 30,190
#   Paper-test spots. Taken from [bed_screws] if you have one.
#option1_label: Level & Z offset
#option1_gcode: __level__
#option2_label: Nozzle change
#option2_gcode: __nozzle_change__
#option3_label: Bed mesh
#option3_gcode: BED_MESH_CALIBRATE
#option3_confirm: True       # ask before running
#option3_save_config: True   # offer SAVE_CONFIG afterwards
#option4_label: Save Z offset
#option4_gcode: Z_OFFSET_APPLY_PROBE
#option5_label: Home all
#option5_gcode: G28
#option6_label: Motors off
#option6_gcode: M84
#option7_label: Firmware restart
#option7_gcode: FIRMWARE_RESTART
#option8_label:              # empty slot - add your own macro
#option8_gcode:
```

Multi-line G-code for a button goes on indented lines, like in a macro.
`TOUCHSCREEN_MESSAGE TITLE="Hi" MSG="text"` shows a message on the screen,
which is handy at the end of macros.

## Options (stock layout)

All options are optional. The defaults suit a stock S1 Pro.

```ini
[creality_touchscreen]
#baud: 115200                # screen serial speed (stock is 115200)
#language: 2                 # 1=Chinese 2=English 3=German 4=Spanish 5=French
                             # 6=Italian 7=Portuguese 8=Russian 9=Turkish
#pla_hotend_temp: 200
#pla_bed_temp: 60
#abs_hotend_temp: 240
#abs_bed_temp: 100
#filament_change_temp: 200   # used when loading/unloading with a cold nozzle
#filament_feedrate: 300      # mm/min for load/unload
#filament_sensor:            # name of a [filament_switch_sensor]; the first
                             # one is used if left out
#pause_gcode: PAUSE
#resume_gcode: RESUME
#cancel_gcode: CANCEL_PRINT
#level_gcode: BED_MESH_CALIBRATE
#level_time: 90              # rough seconds a mesh takes (for the progress bar)
#save_zoffset_gcode:         # run when you tick "save" on the Z offset page,
                             # e.g. Z_OFFSET_APPLY_PROBE
#move_feedrate: 3000
#z_move_feedrate: 600
#manual_level_positions: 110,110, 30,30, 190,30, 190,190, 30,190
#machine_name: Ender-3 S1 Pro
```

Changing the Z offset on the screen works like babystepping
(`SET_GCODE_OFFSET`). To make it permanent, run `Z_OFFSET_APPLY_PROBE`
then `SAVE_CONFIG`, or set `save_zoffset_gcode`.

## G-code commands

- `TOUCHSCREEN_REFRESH`: resend everything to the screen
- `TOUCHSCREEN_PAGE PAGE=n`: jump to a screen page (for testing)
- `TOUCHSCREEN_DEBUG ENABLE=1`: log every byte to and from the screen in
  `klippy.log`
- `TOUCHSCREEN_BEEP`
- `TOUCHSCREEN_THUMBNAIL_TEST`: show a test picture where thumbnails go
  (Klipper-style layout)
- `TOUCHSCREEN_THUMBNAIL_INFO [FILE=name.gcode]`: say which thumbnails a
  file has and why one would or wouldn't show

## Updating Klipper later

Update Klipper from Mainsail/Fluidd as normal. The plugin's files are
hidden from git, and the installer only changes Klipper's build files while
it compiles the firmware, so Klipper stays "clean" for the update manager.
The plugin is kept through updates.

If Klipper reports that the printer's firmware is out of date after an
update (an "MCU Protocol error" or version warning), rebuild and reflash:

```bash
cd ~/creality-touchscreen-klipper
bash install.sh
```

(`install.sh` is in `~/creality-touchscreen-klipper`.) Then flash
`touchscreen_firmware/STM32F4_UPDATE/firmware.bin` as before.
Don't build the firmware with plain `make menuconfig` / `make` in
`~/klipper`: that leaves out the screen bridge, and the screen goes blank.

## Troubleshooting

- **Thumbnails don't show:**
  1. Check which screen you have. A DWIN has a metal "box" module on the
     back of the screen board; a DACAI has a sticker saying 大彩.
     On a DWIN screen, add `screen_type: dwin` under
     `[creality_touchscreen]` (experimental block thumbnails).
  2. Run `TOUCHSCREEN_THUMBNAIL_TEST`. If the console says Pillow isn't
     installed, run `~/klippy-env/bin/pip install pillow` and restart
     Klipper.
  3. If the red circle shows but your prints don't, run
     `TOUCHSCREEN_THUMBNAIL_INFO FILE=yourfile.gcode`. It says whether the
     file (or Moonraker's `.thumbs` folder) has a thumbnail and what was
     sent.
  4. Make sure the screen was flashed with the current `screen_firmware`
     folders.

- **`Unknown command: "TOUCHSCREEN_..."` and the screen stays on the logo:**
  the plugin isn't loaded. Check that `[creality_touchscreen]` starts at
  the very beginning of a line in `printer.cfg`, outside any
  `[gcode_macro ...]`, with its options under it. Put it on its own
  near the top of the file:

  ```ini
  [creality_touchscreen]
  layout: klipper
  ```

  An indented `[creality_touchscreen]` (e.g. after a macro's G-code) counts
  as a line of that macro, not a section. `bash scripts/patch_klipper.sh`
  warns about this.


- **Klipper error mentioning `config_screen_uart`:** the printer is still
  running firmware without the touchscreen addition. Flash the new
  `firmware.bin` (step 3).
- **Screen stays on the Creality logo:** run `TOUCHSCREEN_DEBUG ENABLE=1`,
  tap the screen, then look in `klippy.log` for `touchscreen rx` lines.
  - If there are none, the screen isn't reaching the board. Check that the
    cable is seated and that the screen still has Creality's stock firmware.
- **A button does the wrong thing:** turn on debug, press it, and note the
  `key ... = n` line from the log. That shows exactly what the screen sent.

## Files

```
install.sh / uninstall.sh       add or remove the patch, build firmware
scripts/patch_klipper.sh        links the plugin into Klipper (no rebuild)
scripts/build_firmware.sh       builds the printer firmware with the screen bridge
src/stm32/screen_uart.c         mainboard firmware addition
klippy/extras/creality_touchscreen*.py  Klipper plugin (stock + Klipper layouts)
screen_firmware/                ready-to-flash screen files (private, DWIN_SET)
screen/                         builds screen_firmware from the layout
tests/                          offline tests, incl. a screen simulator
```

## Status and credits

This was written for an Ender-3 S1 Pro (STM32F401, DACAI screen) and has
been tested there. Other S1-family printers and DWIN screens should work
but haven't been tried. Please open an issue with your `klippy.log` (after
`TOUCHSCREEN_DEBUG ENABLE=1`) if something doesn't.

- Screen protocol, page numbers and addresses: Creality's published Marlin
  source and screen project (github.com/CrealityOfficial/Ender-3S1).
- `screen/assets/22_Config.bin` and `0_DWIN_ASC.HZK` come from Creality's
  stock screen files. Roboto is Apache-2.0 licensed.
- Thumbnail approach based on ThomasToka's E3S1PROFORKBYTT findings.

Licensed GPLv3, like Klipper (see LICENSE).
