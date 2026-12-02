# Stock touchscreen support for the Creality Ender-3 S1 / S1 Pro / S1 Plus
# (DWIN T5L or DACAI panel running Creality's own screen firmware).
#
# The screen stays plugged into the mainboard. The MCU firmware passes
# raw bytes through USART2 (src/stm32/screen_uart.c) and this module
# speaks Creality's "RTS" protocol, following Creality's Marlin source
# (Marlin/src/lcd/dwin/lcd_rts.cpp).
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import collections, json, logging, os

######################################################################
# Protocol constants (Creality lcd_rts.h)
######################################################################

FRAME_HEAD = b'\x5a\xa5'
CMD_WRITE_VAR = 0x82
CMD_READ_VAR = 0x83

PAGE_ADDR = 0x0084
PAGE_BASE = 0x5A010000
SOUND_ADDR = 0x00A0
SOUND_START = 0x060480A0

VP_START_PROCESS_ICON = 0x1000
VP_PRINT_SPEED_RATE = 0x1006
VP_PRINT_PROCESS_ICON = 0x100E
VP_PRINT_TIME_HOUR = 0x1010
VP_PRINT_TIME_MIN = 0x1012
VP_PRINT_PROCESS = 0x1016
VP_ZOFFSET = 0x1026
VP_HEAD_SET_TEMP = 0x1034
VP_HEAD_CUR_TEMP = 0x1036
VP_BED_SET_TEMP = 0x103A
VP_BED_CUR_TEMP = 0x103C
VP_AXIS_X = 0x1048
VP_AXIS_Y = 0x104A
VP_AXIS_Z = 0x104C
VP_FILAMENT_LOAD_LEN = 0x1052
VP_FILAMENT_UNLOAD_LEN = 0x1054
VP_AUTO_BED_PREHEAT_HEAD = 0x108A
VP_AUTO_BED_LEVEL_TITLE = 0x108D
VP_FILAMENT_PRESENT_ICON = 0x108E
VP_PLA_NOZZLE = 0x1090
VP_PLA_BED = 0x1092
VP_ABS_NOZZLE = 0x1094
VP_ABS_BED = 0x1096
VP_FAN_SPEED_CONTROL = 0x109A
VP_LEVELING_PERCENT = 0x109C
VP_MAX_VELOCITY = (0x109E, 0x10A0, 0x10A2, 0x10A4)
VP_MAX_ACCEL = (0x10A6, 0x10A8, 0x10AA, 0x10AC)
VP_MAX_JERK = (0x10AE, 0x10B0, 0x10B2, 0x10B4)
VP_STEPS_MM = (0x10B6, 0x10B8, 0x10BA, 0x10BC)
VP_NOZZLE_PID = (0x10BE, 0x10C0, 0x10C2)
VP_BED_PID = (0x10C4, 0x10C6, 0x10C8)
VP_PRINTER_FAN_SPEED = 0x10CA
VP_CHANGE_SDCARD_ICON = 0x1168
VP_MOVEAXIS_UNIT_ICON = 0x116A
VP_PREHEAT_NOZZLE_ICON = 0x116B
VP_PREHEAT_BED_ICON = 0x116C
VP_REMAIN_TIME_HOUR = 0x1171
VP_REMAIN_TIME_MIN = 0x1173
VP_MOTOR_FREE_ICON = 0x1200
VP_FILE1_SELECT_ICON = 0x1221
VP_FILE1_TEXT = 0x200A
VP_SELECT_FILE_TEXT = 0x219A
VP_PRINT_FILE_TEXT = 0x21C0
VP_ABNORMAL_TEXT = 0x21D4
VP_LANGUAGE_FIRST = 0x1411
VP_MACHINE_TYPE_TEXT = 0x17B0
VP_FIRMWARE_VERSION_TEXT = 0x17C4
VP_HARDWARE_VERSION_TEXT = 0x17EC
VP_PRINT_SIZE_TEXT = 0x1800
VP_WEBSITE_TEXT = 0x1814
VP_FILENAME_NATURE = 0x6003

MAX_FILES = 20
FILES_PER_PAGE = 5
FILENAME_LEN = 20
TEXT_AREA = 40

COLOR_WHITE = 0xFFFF
COLOR_UNSELECTED = 0x073F

# Language dependent title icons (languagedisplayUpdate in lcd_rts.cpp)
LANGUAGE_TITLE_VPS = (
    list(range(0x1300, 0x1308)) + list(range(0x130D, 0x131D))
    + list(range(0x1321, 0x132C)) + [0x132D, 0x132E, 0x1332, 0x1333]
    + list(range(0x133E, 0x1345)) + list(range(0x1347, 0x134A))
    + [0x134B] + list(range(0x134D, 0x1381)) + list(range(0x1400, 0x1407))
    + [0x1170] + list(range(0x1381, 0x1390)))

# Pages (ExchangePageBase + n in lcd_rts.cpp)
PAGE_BOOT = 0
PAGE_MAIN = 1
PAGE_FILES = 2              # 2..5
PAGE_RUNOUT = 7
PAGE_RUNOUT_HEAT = 8
PAGE_PRINT_DONE = 9
PAGE_PRINTING = 10
PAGE_PAUSE_CONFIRM = 11
PAGE_PAUSED = 12
PAGE_STOP_CONFIRM = 13
PAGE_ADJUST = 14
PAGE_ADJUST_ZOFFSET = 15
PAGE_MOVE_10 = 16           # 16, 17, 18 for 10mm / 1mm / 0.1mm
PAGE_FILAMENT = 19
PAGE_TEMP = 20
PAGE_PREPARE = 21
PAGE_PLA_SET = 22
PAGE_ABS_SET = 23
PAGE_ABOUT = 24
PAGE_LEVEL = 25
PAGE_AUTO_LEVEL = 26
PAGE_LANGUAGE = 28
PAGE_HEAT_ERROR = 31
PAGE_ADVANCED = 33
PAGE_WAIT = 40
PAGE_ERROR = 41
PAGE_NO_FILAMENT = 46
PAGE_CONFIRM_FDM = 57

# Touch event addresses -> handler names (Addrbuf in lcd_rts.h)
KEY_ADDRS = {
    0x1002: 'main', 0x1004: 'adjust', 0x1006: 'print_speed',
    0x1008: 'stop_print', 0x100A: 'pause_print', 0x100C: 'resume_print',
    0x1026: 'zoffset', 0x1030: 'temp_control', 0x1032: 'cool_down',
    0x1034: 'nozzle_temp', 0x103A: 'bed_temp', 0x103E: 'prepare',
    0x1044: 'bed_level', 0x1046: 'auto_home', 0x1048: 'move_x',
    0x104A: 'move_y', 0x104C: 'move_z', 0x1052: 'filament_load',
    0x1054: 'filament_unload', 0x1056: 'filament_start',
    0x105C: 'language', 0x105F: 'power_continue', 0x1090: 'pla_nozzle',
    0x1092: 'pla_bed', 0x1094: 'abs_nozzle', 0x1096: 'abs_bed',
    0x1098: 'store_memory', 0x109A: 'fan_speed',
    0x109E: 'velocity_x', 0x10A0: 'velocity_y', 0x10A2: 'velocity_z',
    0x10A4: 'velocity_e', 0x10A6: 'accel_x', 0x10A8: 'accel_y',
    0x10AA: 'accel_z', 0x10AC: 'accel_e', 0x10AE: 'jerk_x',
    0x10B0: 'jerk_y', 0x10B2: 'jerk_z', 0x10B4: 'jerk_e',
    0x10B6: 'steps_x', 0x10B8: 'steps_y', 0x10BA: 'steps_z',
    0x10BC: 'steps_e', 0x10BE: 'pid', 0x10C0: 'pid', 0x10C2: 'pid',
    0x10C4: 'pid', 0x10C6: 'pid', 0x10C8: 'pid', 0x10CA: 'fan_speed',
    0x110E: 'change_page', 0x111A: 'error', 0x2198: 'start_file',
    0x2199: 'select_file', 0x2201: 'switch_device',
}

# Keys that do something slow (homing, heating) - the screen is told
# to wait and further presses are ignored until they finish.
TX_CHUNK = 48
TX_INTERVAL = 0.010
TX_CHUNKS_PER_INTERVAL = 1
STATUS_INTERVAL = 0.5
GCODE_EXTENSIONS = ('.gcode', '.g', '.gco')

def s16(value):
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


######################################################################
# Byte transport through the MCU
######################################################################

class ScreenLink:
    def __init__(self, config, on_frame):
        self.printer = printer = config.get_printer()
        self.reactor = printer.get_reactor()
        self.on_frame = on_frame
        mcu_name = config.get('mcu', 'mcu')
        mcu_module = __import__('mcu')
        self.mcu = mcu_module.get_printer_mcu(printer, mcu_name)
        self.baud = config.getint('baud', 115200, minval=2400)
        self.oid = self.mcu.create_oid()
        self.send_cmd = None
        self.debug = False
        self.txbuf = bytearray()
        self.rxbuf = bytearray()
        self.tx_timer = self.reactor.register_timer(self._flush_tx)
        self.mcu.register_config_callback(self._build_config)
    def _build_config(self):
        self.mcu.add_config_cmd("config_screen_uart oid=%d baud=%d"
                                % (self.oid, self.baud))
        cq = self.mcu.alloc_command_queue()
        self.send_cmd = self.mcu.lookup_command(
            "screen_uart_send oid=%c data=%*s", cq=cq)
        # Klipper before v0.13.0-2xx called this register_response
        register = getattr(self.mcu, 'register_serial_response', None) \
            or self.mcu.register_response
        register(self._handle_rx, "screen_uart_rx oid=%c flags=%c data=%*s",
                 self.oid)
    # Receive (called from the serial thread)
    def _handle_rx(self, params):
        data = bytes(params['data'])
        flags = params['flags']
        self.reactor.register_async_callback(
            (lambda e, d=data, f=flags: self._feed(d, f)))
    def _feed(self, data, flags):
        if flags & 1:
            logging.warning("creality_touchscreen: MCU receive overflow")
        if flags & 2:
            logging.warning("creality_touchscreen: MCU transmit overflow")
        if self.debug and data:
            logging.info("creality_touchscreen rx: %s", data.hex())
        self.rxbuf.extend(data)
        buf = self.rxbuf
        while True:
            start = buf.find(FRAME_HEAD)
            if start < 0:
                # Keep a trailing 0x5A in case the 0xA5 is still coming
                del buf[:max(0, len(buf) - 1)]
                if buf and buf[0] != 0x5A:
                    del buf[:]
                return
            del buf[:start]
            if len(buf) < 3:
                return
            flen = buf[2]
            if flen < 1:
                del buf[:2]
                continue
            if len(buf) < 3 + flen:
                return
            frame = bytes(buf[:3 + flen])
            del buf[:3 + flen]
            self._dispatch(frame)
    def _dispatch(self, frame):
        cmd = frame[3]
        if cmd != CMD_READ_VAR or len(frame) < 9:
            # Write acknowledgements ("OK") and register reads are ignored
            return
        addr = (frame[4] << 8) | frame[5]
        count = frame[6]
        words = []
        for i in range(count):
            pos = 7 + 2 * i
            if pos + 1 >= len(frame):
                break
            words.append((frame[pos] << 8) | frame[pos + 1])
        if words:
            self.on_frame(addr, words)
    # Transmit (paced so the 115200 baud link and the MCU buffer keep up)
    def send_frame(self, frame):
        if self.send_cmd is None:
            return
        if self.debug:
            logging.info("creality_touchscreen tx: %s", frame.hex())
        was_empty = not self.txbuf
        self.txbuf.extend(frame)
        if was_empty:
            self.reactor.update_timer(self.tx_timer, self.reactor.NOW)
    def _flush_tx(self, eventtime):
        for _ in range(TX_CHUNKS_PER_INTERVAL):
            if not self.txbuf:
                return self.reactor.NEVER
            chunk = bytes(self.txbuf[:TX_CHUNK])
            del self.txbuf[:TX_CHUNK]
            try:
                self.send_cmd.send([self.oid, chunk])
            except Exception:
                # Printer board not connected - drop what's queued
                logging.exception("creality_touchscreen: send failed")
                del self.txbuf[:]
                return self.reactor.NEVER
        if not self.txbuf:
            return self.reactor.NEVER
        return eventtime + TX_INTERVAL
    # Frame builders
    def write_words(self, addr, words):
        payload = bytearray([CMD_WRITE_VAR, (addr >> 8) & 0xFF, addr & 0xFF])
        for w in words:
            w = int(w) & 0xFFFF
            payload.extend([w >> 8, w & 0xFF])
        self.send_frame(bytes(FRAME_HEAD + bytes([len(payload)]) + payload))
    def write_int(self, addr, value):
        self.write_words(addr, [int(round(value))])
    def write_u32(self, addr, value):
        self.write_words(addr, [(value >> 16) & 0xFFFF, value & 0xFFFF])
    def write_text(self, addr, text, area=TEXT_AREA):
        raw = text.encode('ascii', 'replace')[:area]
        raw = raw + b'\x00' * (area - len(raw))
        payload = bytes([CMD_WRITE_VAR, (addr >> 8) & 0xFF, addr & 0xFF]) + raw
        self.send_frame(bytes(FRAME_HEAD + bytes([len(payload)]) + payload))
    def write_raw(self, addr, data):
        payload = bytes([CMD_WRITE_VAR, (addr >> 8) & 0xFF, addr & 0xFF]) \
            + bytes(data)
        self.send_frame(bytes(FRAME_HEAD + bytes([len(payload)]) + payload))
    def pending(self):
        return len(self.txbuf)
    def change_page(self, page):
        self.write_u32(PAGE_ADDR, PAGE_BASE + page)
    def beep(self):
        self.write_u32(SOUND_ADDR, SOUND_START)


######################################################################
# Screen logic
######################################################################

class CrealityTouchscreen:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.name = config.get_name()
        self.link = ScreenLink(config, self._on_key)
        self.gcode = self.printer.lookup_object('gcode')
        # Options
        self.machine_name = config.get('machine_name', 'Ender-3 S1 Pro')
        self.hardware_version = config.get('hardware_version',
                                           'CR-FDM-v24S1_301')
        self.language = config.getint('language', 2, minval=1, maxval=9)
        self.presets = [
            [config.getint('pla_hotend_temp', 200),
             config.getint('pla_bed_temp', 60)],
            [config.getint('abs_hotend_temp', 240),
             config.getint('abs_bed_temp', 100)]]
        self.filament_temp = config.getint('filament_change_temp', 200)
        self.filament_feedrate = config.getfloat('filament_feedrate', 300.)
        self.filament_sensor_name = config.get('filament_sensor', None)
        self.pause_gcode = config.get('pause_gcode', 'PAUSE')
        self.resume_gcode = config.get('resume_gcode', 'RESUME')
        self.cancel_gcode = config.get('cancel_gcode', 'CANCEL_PRINT')
        self.level_gcode = config.get('level_gcode', 'BED_MESH_CALIBRATE')
        self.level_time = config.getfloat('level_time', 90., minval=5.)
        self.save_zoffset_gcode = config.get('save_zoffset_gcode', '')
        self.home_feedrate = config.getfloat('move_feedrate', 3000.)
        self.z_feedrate = config.getfloat('z_move_feedrate', 600.)
        corners = config.get('manual_level_positions',
                             '110,110, 30,30, 190,30, 190,190, 30,190')
        nums = [float(v) for v in corners.replace('\n', ',').split(',')
                if v.strip()]
        if len(nums) != 10:
            raise config.error("manual_level_positions needs 5 x,y pairs")
        self.level_points = [(nums[i], nums[i + 1]) for i in range(0, 10, 2)]
        # State
        self.ready = False
        self.page = PAGE_BOOT
        self.busy = False
        self.key_queue = collections.deque()
        self.worker_running = False
        self.files = []
        self.selected_file = -1
        self.file_selected_for_print = False
        self.axis_unit_mode = 1
        self.edit_preset = 0
        self.edit_values = list(self.presets[0])
        self.load_len = 10.
        self.unload_len = 10.
        self.last_state = None
        self.last_targets = (None, None)
        self.last_progress = None
        self.boot_step = 0
        self.level_progress = None
        self.state_file = None
        # Objects (looked up when ready)
        self.toolhead = self.print_stats = self.vsd = None
        self.extruder = self.bed = self.fan = self.gcode_move = None
        self.filament_sensor = None
        self.status_timer = self.reactor.register_timer(self._status_update)
        self.boot_timer = self.reactor.register_timer(self._boot_update)
        self.level_timer = self.reactor.register_timer(self._level_update)
        self.printer.register_event_handler("klippy:ready", self._ready)
        self.printer.register_event_handler("klippy:shutdown",
                                            self._shutdown)
        self.gcode.register_command(
            'TOUCHSCREEN_PAGE', self.cmd_TOUCHSCREEN_PAGE,
            desc="Show a page on the Creality touchscreen")
        self.gcode.register_command(
            'TOUCHSCREEN_REFRESH', self.cmd_TOUCHSCREEN_REFRESH,
            desc="Resend everything to the Creality touchscreen")
        self.gcode.register_command(
            'TOUCHSCREEN_DEBUG', self.cmd_TOUCHSCREEN_DEBUG,
            desc="Log raw touchscreen traffic to klippy.log")
        self.gcode.register_command(
            'TOUCHSCREEN_BEEP', self.cmd_TOUCHSCREEN_BEEP,
            desc="Make the Creality touchscreen beep")
    # Startup / persistent settings
    def _ready(self):
        lookup = self.printer.lookup_object
        self.toolhead = lookup('toolhead')
        self.gcode_move = lookup('gcode_move')
        self.print_stats = lookup('print_stats', None)
        self.vsd = lookup('virtual_sdcard', None)
        self.extruder = lookup('extruder', None)
        self.bed = lookup('heater_bed', None)
        self.fan = lookup('fan', None)
        if self.filament_sensor_name:
            self.filament_sensor = lookup(
                'filament_switch_sensor ' + self.filament_sensor_name, None)
        else:
            for name, obj in self.printer.lookup_objects(
                    'filament_switch_sensor'):
                self.filament_sensor = obj
                break
        self._load_state()
        self.ready = True
        self.page = PAGE_BOOT
        self._send_all()
        self.boot_step = 0
        self.reactor.update_timer(self.boot_timer, self.reactor.NOW)
    def _state_path(self):
        cfg = self.printer.get_start_args().get('config_file', '')
        if not cfg:
            return None
        return os.path.join(os.path.dirname(os.path.abspath(cfg)),
                            '.creality_touchscreen.json')
    def _load_state(self):
        path = self._state_path()
        if not path or not os.path.exists(path):
            return
        try:
            with open(path) as f:
                data = json.load(f)
            self.language = int(data.get('language', self.language))
            presets = data.get('presets')
            if presets and len(presets) == 2:
                self.presets = [[int(v) for v in p[:2]] for p in presets]
        except Exception:
            logging.exception("creality_touchscreen: bad state file")
    def _save_state(self):
        path = self._state_path()
        if not path:
            return
        try:
            with open(path, 'w') as f:
                json.dump({'language': self.language,
                           'presets': self.presets}, f)
        except Exception:
            logging.exception("creality_touchscreen: can't save state")
    def _boot_update(self, eventtime):
        # Progress bar on the splash page, then the main page
        link = self.link
        link.change_page(PAGE_BOOT)
        link.write_int(VP_START_PROCESS_ICON, min(self.boot_step, 100))
        self.boot_step += 5
        if self.boot_step <= 100:
            return eventtime + 0.08
        link.beep()
        self.last_state = None
        self.page = PAGE_MAIN
        link.change_page(PAGE_MAIN)
        self.reactor.update_timer(self.status_timer, self.reactor.NOW)
        return self.reactor.NEVER
    def _shutdown(self):
        if not self.ready:
            return
        msg = self.printer.get_state_message()[0].strip().split('\n')[0]
        self.reactor.update_timer(self.status_timer, self.reactor.NEVER)
        self.reactor.update_timer(self.boot_timer, self.reactor.NEVER)
        self.reactor.update_timer(self.level_timer, self.reactor.NEVER)
        self.link.write_text(VP_ABNORMAL_TEXT, msg[:TEXT_AREA])
        self.show_page(PAGE_ERROR)
    # Helpers
    def show_page(self, page):
        self.page = page
        self.link.change_page(page)
    def run_gcode(self, script):
        logging.info("creality_touchscreen: %s", script.replace('\n', '; '))
        self.gcode.run_script(script)
    def _status(self, obj):
        if obj is None:
            return {}
        return obj.get_status(self.reactor.monotonic())
    def _print_state(self):
        return self._status(self.print_stats).get('state', 'standby')
    def _is_printing(self):
        return self._print_state() in ('printing', 'paused')
    def _homed(self, axes):
        homed = self._status(self.toolhead).get('homed_axes', '')
        return all(a in homed for a in axes)
    def _filament_present(self):
        if self.filament_sensor is None:
            return True
        st = self._status(self.filament_sensor)
        if not st.get('enabled', True):
            return True
        return st.get('filament_detected', True)
    def _setting(self, section, option, default=None):
        configfile = self.printer.lookup_object('configfile')
        settings = configfile.get_status(None).get('settings', {})
        return settings.get(section, {}).get(option, default)
    def _version(self):
        version = self.printer.get_start_args().get('software_version', '')
        return 'Klipper ' + version.split('-')[0] if version else 'Klipper'
    def _print_size(self):
        th = self._status(self.toolhead)
        mx = th.get('axis_maximum')
        if mx is None:
            return ''
        return '%d * %d * %d' % (mx[0], mx[1], mx[2])
    # Bulk updates
    def _send_all(self):
        link = self.link
        self._send_language()
        self._send_zoffset()
        link.write_int(VP_PRINT_SPEED_RATE, 100)
        link.write_int(VP_MOTOR_FREE_ICON, 1)
        link.write_int(VP_PLA_NOZZLE, self.presets[0][0])
        link.write_int(VP_PLA_BED, self.presets[0][1])
        link.write_int(VP_ABS_NOZZLE, self.presets[1][0])
        link.write_int(VP_ABS_BED, self.presets[1][1])
        link.write_int(VP_FILAMENT_LOAD_LEN, self.load_len * 10)
        link.write_int(VP_FILAMENT_UNLOAD_LEN, self.unload_len * 10)
        link.write_int(VP_PREHEAT_NOZZLE_ICON, 1)
        link.write_int(VP_PREHEAT_BED_ICON, 1)
        self._send_about()
        self._send_motion_settings()
        self._send_temps(force=True)
        self._clear_print_info()
        self._refresh_files()
    def _send_language(self):
        link = self.link
        for i in range(9):
            link.write_int(VP_LANGUAGE_FIRST + i,
                           1 if i == self.language - 1 else 0)
        for vp in LANGUAGE_TITLE_VPS:
            link.write_int(vp, self.language)
    def _send_about(self):
        link = self.link
        link.write_text(VP_MACHINE_TYPE_TEXT, self.machine_name, 20)
        link.write_text(VP_FIRMWARE_VERSION_TEXT, self._version(), 20)
        link.write_text(VP_HARDWARE_VERSION_TEXT, self.hardware_version, 20)
        link.write_text(VP_PRINT_SIZE_TEXT, self._print_size(), 20)
        link.write_text(VP_WEBSITE_TEXT, 'www.klipper3d.org', 20)
    def _send_motion_settings(self):
        link = self.link
        th = self._status(self.toolhead)
        vel = th.get('max_velocity', 0)
        accel = th.get('max_accel', 0)
        scv = th.get('square_corner_velocity', 0)
        zvel = self._setting('printer', 'max_z_velocity', vel)
        zacc = self._setting('printer', 'max_z_accel', accel)
        evel = self._setting('extruder', 'max_extrude_only_velocity', 0) or 0
        eacc = self._setting('extruder', 'max_extrude_only_accel', 0) or 0
        for vp, v in zip(VP_MAX_VELOCITY, (vel, vel, zvel, evel)):
            link.write_int(vp, v)
        for vp, v in zip(VP_MAX_ACCEL, (accel, accel, zacc, eacc)):
            link.write_int(vp, v)
        for vp, v in zip(VP_MAX_JERK, (scv, scv, 0, 0)):
            link.write_int(vp, v * 100)
        for vp, sec in zip(VP_STEPS_MM, ('stepper_x', 'stepper_y',
                                         'stepper_z', 'extruder')):
            rd = self._setting(sec, 'rotation_distance')
            micro = self._setting(sec, 'microsteps', 16)
            full = self._setting(sec, 'full_steps_per_rotation', 200)
            steps = full * micro / rd if rd else 0
            link.write_int(vp, steps * 10)
        for vps, sec, dscale in ((VP_NOZZLE_PID, 'extruder', 100),
                                 (VP_BED_PID, 'heater_bed', 10)):
            kp = self._setting(sec, 'pid_kp', 0) or 0
            ki = self._setting(sec, 'pid_ki', 0) or 0
            kd = self._setting(sec, 'pid_kd', 0) or 0
            link.write_int(vps[0], kp * 100)
            link.write_int(vps[1], ki * 100)
            link.write_int(vps[2], kd * dscale)
    def _send_zoffset(self):
        z = self._status(self.gcode_move).get('homing_origin', [0, 0, 0])[2]
        self.link.write_int(VP_ZOFFSET, z * 100)
    def _send_position(self):
        pos = self._status(self.gcode_move).get('gcode_position')
        if pos is None:
            return
        self.link.write_int(VP_AXIS_X, max(0., pos[0]) * 10)
        self.link.write_int(VP_AXIS_Y, max(0., pos[1]) * 10)
        self.link.write_int(VP_AXIS_Z, max(0., pos[2]) * 10)
    def _send_temps(self, force=False):
        link = self.link
        ext = self._status(self.extruder)
        bed = self._status(self.bed)
        link.write_int(VP_HEAD_CUR_TEMP, ext.get('temperature', 0))
        link.write_int(VP_BED_CUR_TEMP, bed.get('temperature', 0))
        targets = (int(ext.get('target', 0)), int(bed.get('target', 0)))
        if force or targets != self.last_targets:
            link.write_int(VP_HEAD_SET_TEMP, targets[0])
            link.write_int(VP_BED_SET_TEMP, targets[1])
            self.last_targets = targets
    def _clear_print_info(self):
        link = self.link
        for vp in (VP_PRINT_PROCESS_ICON, VP_PRINT_PROCESS,
                   VP_PRINT_TIME_HOUR, VP_PRINT_TIME_MIN,
                   VP_REMAIN_TIME_HOUR, VP_REMAIN_TIME_MIN):
            link.write_int(vp, 0)
        link.write_text(VP_PRINT_FILE_TEXT, '')
        self.last_progress = None
    # Periodic status
    def _status_update(self, eventtime):
        if not self.ready or self.printer.is_shutdown():
            return self.reactor.NEVER
        try:
            self._do_status_update()
        except Exception:
            logging.exception("creality_touchscreen: status update failed")
        return eventtime + STATUS_INTERVAL
    def _do_status_update(self):
        link = self.link
        self._send_temps()
        fan = self._status(self.fan).get('speed', 0.)
        link.write_int(VP_PRINTER_FAN_SPEED, fan * 255)
        link.write_int(VP_FILAMENT_PRESENT_ICON,
                       1 if self._filament_present() else 0)
        link.write_int(VP_CHANGE_SDCARD_ICON, 1 if self.vsd else 0)
        ps = self._status(self.print_stats)
        state = ps.get('state', 'standby')
        if state != self.last_state:
            self._print_state_changed(self.last_state, state, ps)
            self.last_state = state
        if state in ('printing', 'paused'):
            progress = self._status(self.vsd).get('progress', 0.)
            pct = int(progress * 100)
            if pct != self.last_progress:
                link.write_int(VP_PRINT_PROCESS_ICON, pct)
                link.write_int(VP_PRINT_PROCESS, pct)
                self.last_progress = pct
            elapsed = int(ps.get('print_duration', 0.))
            link.write_int(VP_PRINT_TIME_HOUR, elapsed // 3600)
            link.write_int(VP_PRINT_TIME_MIN, (elapsed % 3600) // 60)
            remain = 0
            if progress >= 0.02:
                remain = int(max(0., elapsed / progress - elapsed))
            link.write_int(VP_REMAIN_TIME_HOUR, remain // 3600)
            link.write_int(VP_REMAIN_TIME_MIN, (remain % 3600) // 60)
            speed = self._status(self.gcode_move).get('speed_factor', 1.)
            link.write_int(VP_PRINT_SPEED_RATE, speed * 100)
            pos = self._status(self.gcode_move).get('gcode_position')
            if pos is not None:
                link.write_int(VP_AXIS_Z, max(0., pos[2]) * 10)
            self._send_zoffset()
    def _print_state_changed(self, old, new, ps):
        link = self.link
        if new == 'printing':
            if old != 'paused':
                name = os.path.basename(ps.get('filename', '') or '')
                link.write_text(VP_PRINT_FILE_TEXT, self._display_name(name))
                link.write_int(VP_PRINT_SPEED_RATE, 100)
                self._send_zoffset()
            if self.page not in (PAGE_ADJUST, PAGE_ADJUST_ZOFFSET):
                self.show_page(PAGE_PRINTING)
        elif new == 'paused':
            if self.page not in (PAGE_RUNOUT, PAGE_RUNOUT_HEAT,
                                 PAGE_NO_FILAMENT, PAGE_ADJUST,
                                 PAGE_ADJUST_ZOFFSET):
                self.show_page(PAGE_PAUSED)
        elif new == 'complete' and old in ('printing', 'paused'):
            link.write_int(VP_PRINT_PROCESS, 100)
            link.write_int(VP_PRINT_PROCESS_ICON, 100)
            link.write_int(VP_REMAIN_TIME_HOUR, 0)
            link.write_int(VP_REMAIN_TIME_MIN, 0)
            self.show_page(PAGE_PRINT_DONE)
        elif old in ('printing', 'paused'):
            # cancelled / error
            self._clear_print_info()
            self.show_page(PAGE_MAIN)
    # Files
    def _display_name(self, name):
        base = name
        for ext in GCODE_EXTENSIONS:
            if base.lower().endswith(ext):
                base = base[:-len(ext)]
                break
        if len(base) >= FILENAME_LEN:
            base = base[:FILENAME_LEN - 3] + '..'
        return base
    def _refresh_files(self):
        files = []
        if self.vsd is not None:
            root = self.vsd.sdcard_dirname
            try:
                for name, size in self.vsd.get_file_list(check_subdirs=True):
                    if not name.lower().endswith(GCODE_EXTENSIONS):
                        continue
                    try:
                        mtime = os.path.getmtime(os.path.join(root, name))
                    except OSError:
                        mtime = 0.
                    files.append((mtime, name))
            except Exception:
                logging.exception("creality_touchscreen: can't list files")
        files.sort(reverse=True)
        self.files = [name for mtime, name in files[:MAX_FILES]]
        self.selected_file = -1
        self.file_selected_for_print = False
        link = self.link
        for i in range(MAX_FILES):
            addr = VP_FILE1_TEXT + i * 20
            if i < len(self.files):
                link.write_text(addr, self._display_name(
                    os.path.basename(self.files[i])))
            else:
                link.write_text(addr, '')
            link.write_int(VP_FILENAME_NATURE + (i + 1) * 16, COLOR_WHITE)
            link.write_int(VP_FILE1_SELECT_ICON + i, 0)
        link.write_text(VP_SELECT_FILE_TEXT, '')
    # Touch handling
    def _on_key(self, addr, words):
        handler_name = KEY_ADDRS.get(addr)
        if handler_name is None or not self.ready:
            return
        if self.busy:
            logging.info("creality_touchscreen: busy, ignoring %s",
                         handler_name)
            return
        self.key_queue.append((handler_name, addr, words[0]))
        if not self.worker_running:
            self.worker_running = True
            self.reactor.register_callback(self._key_worker)
    def _key_worker(self, eventtime):
        try:
            while self.key_queue:
                name, addr, value = self.key_queue.popleft()
                logging.info("creality_touchscreen: key %s (0x%04x) = %d",
                             name, addr, value)
                try:
                    getattr(self, 'key_' + name)(value, addr)
                except self.printer.command_error as e:
                    self.gcode.respond_info("Touchscreen: %s" % (str(e),))
                    self._recover_page()
                except Exception:
                    logging.exception("creality_touchscreen: key %s failed",
                                      name)
                    self._recover_page()
        finally:
            self.busy = False
            self.worker_running = False
    def _recover_page(self):
        state = self._print_state()
        if state == 'printing':
            self.show_page(PAGE_PRINTING)
        elif state == 'paused':
            self.show_page(PAGE_PAUSED)
        elif self.page == PAGE_WAIT:
            self.show_page(PAGE_MAIN)
    def _slow(self, wait_page, script, done_page=None):
        # Run something that takes a while with the screen locked
        self.busy = True
        try:
            if wait_page is not None:
                self.show_page(wait_page)
            self.run_gcode(script)
        finally:
            self.busy = False
        if done_page is not None:
            self.show_page(done_page)
    def _back_to_print(self):
        if self._print_state() == 'paused':
            self.show_page(PAGE_PAUSED)
        else:
            self.show_page(PAGE_PRINTING)
    def _move_page(self):
        return PAGE_MOVE_10 + self.axis_unit_mode - 1
    def _ensure_homed(self, axes='xyz'):
        if not self._homed(axes):
            self._slow(PAGE_WAIT, 'G28')
    # --- individual keys -------------------------------------------------
    def key_main(self, value, addr):
        if value == 1:
            self._refresh_files()
            self.show_page(PAGE_FILES)
        elif value == 2:
            self.axis_unit_mode = 1
            self._ensure_homed()
            self._send_position()
            self.show_page(PAGE_MOVE_10)
        elif value == 3:
            self.show_page(PAGE_PREPARE)
        elif value == 4:
            self.link.write_int(VP_MOTOR_FREE_ICON, 0)
            self._slow(PAGE_LEVEL, 'G28\nG90\nG1 Z0 F%d' % self.z_feedrate)
            self._send_zoffset()
        elif value == 5:
            if not self._is_printing():
                self._clear_print_info()
            self.show_page(PAGE_MAIN)
        elif value == 6:
            self._auto_level()
        elif value == 8:
            self._clear_print_info()
            self.show_page(PAGE_MAIN)
        elif value == 9:
            self.show_page(PAGE_PAUSE_CONFIRM)
        elif value == 10:
            self.show_page(PAGE_STOP_CONFIRM)
    def _auto_level(self):
        link = self.link
        link.write_int(VP_AUTO_BED_LEVEL_TITLE, 1)
        link.write_int(VP_AUTO_BED_PREHEAT_HEAD, 0)
        link.write_int(VP_LEVELING_PERCENT, 0)
        link.write_int(VP_MOTOR_FREE_ICON, 0)
        self.show_page(PAGE_AUTO_LEVEL)
        self.level_progress = 0.
        self.reactor.update_timer(self.level_timer, self.reactor.NOW)
        try:
            script = self.level_gcode
            if not self._homed('xyz'):
                script = 'G28\n' + script
            self._slow(None, script)
        finally:
            self.level_progress = None
            self.reactor.update_timer(self.level_timer, self.reactor.NEVER)
        link.write_int(VP_LEVELING_PERCENT, 100)
        link.write_int(VP_AUTO_BED_LEVEL_TITLE, 50)
        link.write_int(VP_AXIS_Z, 0)
        self.show_page(PAGE_AUTO_LEVEL)
    def _level_update(self, eventtime):
        # Klipper doesn't report probe progress, so estimate it
        if self.level_progress is None:
            return self.reactor.NEVER
        self.level_progress = min(95., self.level_progress
                                  + 100. / self.level_time)
        pct = int(self.level_progress)
        self.link.write_int(VP_LEVELING_PERCENT, pct)
        self.link.write_int(VP_AUTO_BED_LEVEL_TITLE, pct // 2)
        return eventtime + 1.
    def key_adjust(self, value, addr):
        if value == 1:
            self._send_zoffset()
            self.show_page(PAGE_ADJUST)
        elif value == 2:
            self._back_to_print()
        elif value == 5:
            self.show_page(PAGE_ADJUST_ZOFFSET)
        elif value == 7:
            if self.save_zoffset_gcode:
                self.run_gcode(self.save_zoffset_gcode)
            self.show_page(PAGE_ADJUST)
    def key_print_speed(self, value, addr):
        value = max(10, min(999, value))
        self.run_gcode('M220 S%d' % value)
        self.link.write_int(VP_PRINT_SPEED_RATE, value)
    def key_stop_print(self, value, addr):
        if value == 1:
            self.show_page(PAGE_STOP_CONFIRM)
        elif value == 2:
            self._cancel_print()
            self._clear_print_info()
            self.last_state = self._print_state()
            self.show_page(PAGE_MAIN)
        elif value == 3:
            self._back_to_print()
    def _cancel_print(self):
        # Klipper won't run anything else while M109/M190 waits for a
        # heater, so a cancel would only happen once heating finished.
        # While the cancel is pending, tell those waits they are done.
        # The print file then stops at the next line and CANCEL_PRINT
        # runs straight away.
        released = []
        pheaters = self.printer.lookup_object('heaters', None)
        if pheaters is not None:
            for name in ('extruder', 'heater_bed'):
                try:
                    heater = pheaters.lookup_heater(name)
                except Exception:
                    continue
                heater.check_busy = (lambda eventtime: False)
                released.append(heater)
        try:
            self._slow(PAGE_WAIT, self.cancel_gcode)
        finally:
            for heater in released:
                try:
                    del heater.check_busy
                except AttributeError:
                    pass
    def key_pause_print(self, value, addr):
        if value == 1:
            self.show_page(PAGE_PAUSE_CONFIRM)
        elif value == 2:
            if self._print_state() != 'printing':
                self._back_to_print()
                return
            ext = self._status(self.extruder)
            if ext.get('temperature', 0) < ext.get('target', 0) - 5:
                # Klipper would only pause once heating finishes
                self.gcode.respond_info(
                    "Touchscreen: can't pause while heating")
                self._back_to_print()
                return
            self._slow(PAGE_WAIT, self.pause_gcode, PAGE_PAUSED)
        elif value == 3:
            self._back_to_print()
    def key_resume_print(self, value, addr):
        if value in (1, 3, 4):
            if not self._filament_present():
                self.show_page(PAGE_RUNOUT)
                return
            self.show_page(PAGE_PRINTING)
            if self._print_state() == 'paused':
                self._slow(None, self.resume_gcode)
        elif value == 2:
            # Runout page: heat up so new filament can be loaded
            target = self._status(self.extruder).get('target', 0)
            if target < self.filament_temp - 30:
                target = self.filament_temp
            self.run_gcode('M104 S%d' % target)
            if self._filament_present():
                self.show_page(PAGE_RUNOUT_HEAT)
            else:
                self.show_page(PAGE_RUNOUT)
    def key_zoffset(self, value, addr):
        # The screen does the +/- itself and sends the new absolute value
        wanted = max(-5., min(5., s16(value) / 100.))
        move = ' MOVE=1' if self._homed('z') else ''
        self.run_gcode('SET_GCODE_OFFSET Z=%.3f%s' % (wanted, move))
        self._send_zoffset()
    def key_temp_control(self, value, addr):
        link = self.link
        if value == 2 or value == 8:
            self.show_page(PAGE_TEMP)
        elif value in (3, 4):
            self.edit_preset = value - 3
            self.edit_values = list(self.presets[self.edit_preset])
            vps = ((VP_PLA_NOZZLE, VP_PLA_BED),
                   (VP_ABS_NOZZLE, VP_ABS_BED))[self.edit_preset]
            link.write_int(vps[0], self.edit_values[0])
            link.write_int(vps[1], self.edit_values[1])
            self.show_page((PAGE_PLA_SET, PAGE_ABS_SET)[self.edit_preset])
        elif value in (5, 6):
            hotend, bed = self.presets[value - 5]
            self.run_gcode('M104 S%d\nM140 S%d' % (hotend, bed))
            self._send_temps(force=True)
        elif value == 7:
            self.show_page(PAGE_PREPARE)
    def key_cool_down(self, value, addr):
        if value == 1:
            self.run_gcode('TURN_OFF_HEATERS')
            self._send_temps(force=True)
        elif value == 2:
            self.show_page(PAGE_PREPARE)
    def key_nozzle_temp(self, value, addr):
        self.run_gcode('M104 S%d' % value)
        self._send_temps(force=True)
    def key_bed_temp(self, value, addr):
        self.run_gcode('M140 S%d' % value)
        self._send_temps(force=True)
    def _level_page(self):
        self._send_zoffset()
        self.show_page(PAGE_LEVEL)
        if self._homed('xyz') and not self._is_printing():
            self._slow(None, 'SAVE_GCODE_STATE NAME=__touchscreen\nG90\n'
                       'G1 Z0 F%d\nRESTORE_GCODE_STATE NAME=__touchscreen'
                       % (self.z_feedrate,))
            self.link.write_int(VP_AXIS_Z, 0)
    def key_prepare(self, value, addr):
        pages = {1: PAGE_LANGUAGE, 2: PAGE_ADVANCED, 7: 43, 9: PAGE_MAIN,
                 10: 42, 12: 44, 14: PAGE_ADVANCED, 17: PAGE_PREPARE}
        if value == 16:
            self._level_page()
        elif value in pages:
            if value == 14 and self.busy:
                return
            self.show_page(pages[value])
        elif value == 3:
            self._send_position()
            self.show_page(PAGE_MOVE_10)
            self.axis_unit_mode = 1
            self.link.write_int(VP_MOVEAXIS_UNIT_ICON, 3)
        elif value == 5:
            self._send_about()
            self.show_page(PAGE_ABOUT)
        elif value == 6:
            if not self._is_printing():
                self.run_gcode('M84')
                self.link.write_int(VP_MOTOR_FREE_ICON, 1)
        elif value == 8:
            self.presets[self.edit_preset] = list(self.edit_values)
            self._save_state()
            self.show_page(PAGE_PREPARE)
        elif value == 11:
            # "Restore factory settings" - nothing to restore in Klipper
            self.gcode.respond_info(
                "Touchscreen: factory reset does nothing under Klipper -"
                " edit printer.cfg instead")
            self._send_all()
            self.show_page(PAGE_MAIN)
        elif value == 13:
            self._send_motion_settings()
            self.show_page(PAGE_ADVANCED)
        elif value == 15:
            self._save_state()
            self.show_page(PAGE_PREPARE)
    def key_bed_level(self, value, addr):
        link = self.link
        if value == 1:
            link.write_int(VP_LEVELING_PERCENT, 0)
            link.write_int(VP_AUTO_BED_LEVEL_TITLE, 0)
            if self._is_printing():
                self.show_page(PAGE_AUTO_LEVEL)
            else:
                self._slow(PAGE_AUTO_LEVEL, 'G28')
        elif value in (2, 3):
            step = 0.01 if value == 2 else -0.01
            move = ' MOVE=1' if self._homed('z') else ''
            self.run_gcode('SET_GCODE_OFFSET Z_ADJUST=%.3f%s' % (step, move))
            self._send_zoffset()
        elif value == 4:
            self._level_page()
        elif 5 <= value <= 9:
            if self._is_printing():
                return
            x, y = self.level_points[value - 5]
            self._ensure_homed()
            self.busy = True
            try:
                self.run_gcode(
                    'SAVE_GCODE_STATE NAME=__touchscreen\nG90\n'
                    'G1 Z3 F%d\nG1 X%.1f Y%.1f F%d\nG1 Z0 F%d\n'
                    'RESTORE_GCODE_STATE NAME=__touchscreen'
                    % (self.z_feedrate, x, y, self.home_feedrate,
                       self.z_feedrate))
            finally:
                self.busy = False
            link.write_int(VP_AXIS_X, x * 10)
            link.write_int(VP_AXIS_Y, y * 10)
            link.write_int(VP_AXIS_Z, 0)
            self.show_page(PAGE_LEVEL)
        elif value == 10:
            self.show_page(PAGE_AUTO_LEVEL)
        link.write_int(VP_MOTOR_FREE_ICON, 0)
    def key_auto_home(self, value, addr):
        if value in (1, 2, 3):
            self.axis_unit_mode = value
            self.link.write_int(VP_MOVEAXIS_UNIT_ICON, 4 - value)
            self.show_page(self._move_page())
        elif value in (4, 5):
            script = 'G28 X Y' if value == 4 else 'G28'
            self._slow(PAGE_WAIT, script, self._move_page())
            self._send_position()
            self.link.write_int(VP_MOTOR_FREE_ICON, 0)
    def _move_axis(self, axis, value):
        if self._is_printing():
            self._send_position()
            return
        idx = 'xyz'.index(axis)
        th = self._status(self.toolhead)
        lo = th['axis_minimum'][idx]
        hi = th['axis_maximum'][idx]
        target = max(lo, min(hi, value / 10.))
        if not self._homed(axis):
            self._slow(PAGE_WAIT, 'G28', self._move_page())
        rate = self.z_feedrate if axis == 'z' else self.home_feedrate
        self.busy = True
        try:
            self.run_gcode(
                'SAVE_GCODE_STATE NAME=__touchscreen\nG90\n'
                'G1 %s%.2f F%d\nRESTORE_GCODE_STATE NAME=__touchscreen'
                % (axis.upper(), target, rate))
        finally:
            self.busy = False
        self._send_position()
        self.link.write_int(VP_MOTOR_FREE_ICON, 0)
    def key_move_x(self, value, addr):
        self._move_axis('x', value)
    def key_move_y(self, value, addr):
        self._move_axis('y', value)
    def key_move_z(self, value, addr):
        self._move_axis('z', value)
    def _heat_for_filament(self):
        ext = self._status(self.extruder)
        target = ext.get('target', 0)
        min_temp = self._setting('extruder', 'min_extrude_temp', 170)
        if target < min_temp:
            target = self.filament_temp
            self.run_gcode('M104 S%d' % target)
            self._send_temps(force=True)
        if ext.get('temperature', 0) < target - 5:
            self.run_gcode('TEMPERATURE_WAIT SENSOR=extruder MINIMUM=%d'
                           % (target - 5))
    def _extrude(self, length):
        if self._print_state() == 'printing':
            return
        self.busy = True
        try:
            self._heat_for_filament()
            self.run_gcode('SAVE_GCODE_STATE NAME=__touchscreen\nM83\n'
                           'G1 E%.1f F%d\n'
                           'RESTORE_GCODE_STATE NAME=__touchscreen'
                           % (length, self.filament_feedrate))
        finally:
            self.busy = False
    def key_filament_load(self, value, addr):
        self.load_len = value / 10.
        self.link.write_int(VP_FILAMENT_LOAD_LEN, value)
        if not self._filament_present():
            self.show_page(PAGE_NO_FILAMENT)
            return
        self._extrude(self.load_len)
    def key_filament_unload(self, value, addr):
        self.unload_len = value / 10.
        self.link.write_int(VP_FILAMENT_UNLOAD_LEN, value)
        self._extrude(-self.unload_len)
    def key_filament_start(self, value, addr):
        if value == 1:
            if not self._filament_present():
                self.show_page(PAGE_NO_FILAMENT)
                return
            if self.file_selected_for_print:
                # Came here from "no filament" while starting a print
                self.show_page(PAGE_MAIN)
                return
            ext = self._status(self.extruder)
            min_temp = self._setting('extruder', 'min_extrude_temp', 170)
            if ext.get('target', 0) < min_temp:
                self.run_gcode('M104 S%d' % self.filament_temp)
                self._send_temps(force=True)
        self.link.write_int(VP_FILAMENT_LOAD_LEN, self.load_len * 10)
        self.link.write_int(VP_FILAMENT_UNLOAD_LEN, self.unload_len * 10)
        self.show_page(PAGE_FILAMENT)
    def key_language(self, value, addr):
        if 1 <= value <= 9:
            self.language = value
            self._save_state()
        self._send_language()
    def key_power_continue(self, value, addr):
        # Power loss recovery is a Marlin feature - just go home
        self.show_page(PAGE_MAIN)
    def _preset_edit(self, preset, index, value):
        if preset != self.edit_preset:
            self.edit_preset = preset
            self.edit_values = list(self.presets[preset])
        self.edit_values[index] = value
        vps = ((VP_PLA_NOZZLE, VP_PLA_BED), (VP_ABS_NOZZLE, VP_ABS_BED))
        self.link.write_int(vps[preset][index], value)
    def key_pla_nozzle(self, value, addr):
        self._preset_edit(0, 0, value)
    def key_pla_bed(self, value, addr):
        self._preset_edit(0, 1, value)
    def key_abs_nozzle(self, value, addr):
        self._preset_edit(1, 0, value)
    def key_abs_bed(self, value, addr):
        self._preset_edit(1, 1, value)
    def key_store_memory(self, value, addr):
        pages = {1: 37, 3: PAGE_ADVANCED, 4: 34, 5: 39, 7: 38, 8: 36, 9: 37,
                 10: 35, 11: PAGE_ADVANCED, 12: 34, 13: PAGE_ADVANCED}
        if value == 2:
            self._send_motion_settings()
            self.show_page(PAGE_ADVANCED)
        elif value in pages:
            self._send_motion_settings()
            self.show_page(pages[value])
    def key_fan_speed(self, value, addr):
        value = max(0, min(255, value))
        self.run_gcode('M106 S%d' % value)
        self.link.write_int(VP_FAN_SPEED_CONTROL, value)
        self.link.write_int(VP_PRINTER_FAN_SPEED, value)
    def key_velocity_x(self, value, addr):
        self.run_gcode('SET_VELOCITY_LIMIT VELOCITY=%d' % max(1, value))
        self._send_motion_settings()
    key_velocity_y = key_velocity_x
    def key_accel_x(self, value, addr):
        self.run_gcode('SET_VELOCITY_LIMIT ACCEL=%d' % max(1, value))
        self._send_motion_settings()
    key_accel_y = key_accel_x
    def key_jerk_x(self, value, addr):
        self.run_gcode('SET_VELOCITY_LIMIT SQUARE_CORNER_VELOCITY=%.2f'
                       % (value / 100.))
        self._send_motion_settings()
    key_jerk_y = key_jerk_x
    def _read_only(self, value, addr):
        self.gcode.respond_info(
            "Touchscreen: that setting lives in printer.cfg under Klipper")
        self._send_motion_settings()
    key_velocity_z = key_velocity_e = key_accel_z = key_accel_e = _read_only
    key_jerk_z = key_jerk_e = key_pid = _read_only
    key_steps_x = key_steps_y = key_steps_z = key_steps_e = _read_only
    def key_change_page(self, value, addr):
        # Screen asks for a full refresh (e.g. after a language change)
        self._send_language()
        self._send_about()
        self._send_zoffset()
        self._send_temps(force=True)
        self.last_progress = None
        self.show_page(self.page)
    def key_error(self, value, addr):
        if value != 1:
            return
        if self.printer.is_shutdown():
            self.gcode.respond_info("Touchscreen: firmware restart")
            self.reactor.register_callback(
                lambda e: self.run_gcode('FIRMWARE_RESTART'))
            return
        self._recover_page()
        if self.page in (PAGE_ERROR, PAGE_HEAT_ERROR):
            self.show_page(PAGE_MAIN)
    def key_select_file(self, value, addr):
        link = self.link
        if 1 <= value <= len(self.files):
            self.selected_file = value - 1
            for i in range(1, len(self.files) + 1):
                link.write_int(VP_FILENAME_NATURE + i * 16, COLOR_UNSELECTED)
                link.write_int(VP_FILE1_SELECT_ICON + i - 1, 0)
            link.write_int(VP_FILENAME_NATURE + value * 16, COLOR_WHITE)
            link.write_int(VP_FILE1_SELECT_ICON + value - 1, 1)
            link.write_text(VP_SELECT_FILE_TEXT, self._display_name(
                os.path.basename(self.files[self.selected_file])))
            self.file_selected_for_print = True
        self.show_page(PAGE_MAIN)
    def key_start_file(self, value, addr):
        nav = {2: 3, 3: 2, 4: 4, 5: 3, 6: 5, 7: 4, 8: 5, 9: 2, 10: 5}
        if value in nav:
            self.show_page(nav[value])
            return
        if value != 1:
            return
        if (not self.file_selected_for_print or self.selected_file < 0
                or self.selected_file >= len(self.files)):
            return
        if self._is_printing():
            self._back_to_print()
            return
        if not self._filament_present():
            self.show_page(PAGE_NO_FILAMENT)
            return
        name = self.files[self.selected_file]
        self.file_selected_for_print = False
        self.link.write_text(VP_PRINT_FILE_TEXT, self._display_name(
            os.path.basename(name)))
        self.link.write_int(VP_PRINT_SPEED_RATE, 100)
        self.show_page(PAGE_PRINTING)
        self.run_gcode('SDCARD_PRINT_FILE FILENAME="%s"'
                       % (name.replace('"', ''),))
    def key_switch_device(self, value, addr):
        # Laser module selection - Klipper only drives the FDM head here
        if value == 1:
            self.show_page(PAGE_CONFIRM_FDM)
        else:
            self.show_page(PAGE_MAIN)
    # G-Code commands
    def cmd_TOUCHSCREEN_PAGE(self, gcmd):
        self.show_page(gcmd.get_int('PAGE', minval=0, maxval=255))
    def cmd_TOUCHSCREEN_REFRESH(self, gcmd):
        self._send_all()
        self.show_page(self.page)
    def cmd_TOUCHSCREEN_DEBUG(self, gcmd):
        self.link.debug = gcmd.get_int('ENABLE', 1) != 0
        gcmd.respond_info("Touchscreen traffic logging %s" % (
            "on" if self.link.debug else "off"))
    def cmd_TOUCHSCREEN_BEEP(self, gcmd):
        self.link.beep()

def load_config(config):
    layout = config.get('layout', 'stock')
    if layout == 'klipper':
        try:
            from . import creality_touchscreen_klipperui
        except ImportError:
            import creality_touchscreen_klipperui
        return creality_touchscreen_klipperui.KlipperUI(config)
    if layout != 'stock':
        raise config.error("layout must be 'stock' or 'klipper'")
    return CrealityTouchscreen(config)
