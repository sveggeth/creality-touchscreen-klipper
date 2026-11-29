# Offline tests for creality_touchscreen.py using a fake Klipper host.
# Run: python3 tests/test_touchscreen.py
import os, sys, types, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'klippy', 'extras'))

class CommandError(Exception):
    pass

# ---------------------------------------------------------------- fakes
class FakeReactor:
    NOW = 0.
    NEVER = 9999999999999999.
    def __init__(self):
        self.timers = []
        self.time = 100.
    def monotonic(self):
        return self.time
    def register_timer(self, cb, waketime=NEVER):
        t = [cb, waketime]
        self.timers.append(t)
        return t
    def update_timer(self, t, waketime):
        t[1] = waketime
    def register_callback(self, cb, waketime=NOW):
        cb(self.time)
    def register_async_callback(self, cb, waketime=NOW):
        cb(self.time)
    def run(self, seconds=5.):
        end = self.time + seconds
        while True:
            due = [t for t in self.timers if t[1] <= end]
            if not due:
                break
            t = min(due, key=lambda t: t[1])
            self.time = max(self.time, t[1])
            t[1] = t[0](self.time)
        self.time = end

class FakeCmd:
    def __init__(self, sent):
        self.sent = sent
    def send(self, args):
        self.sent.append(bytes(args[1]))

class FakeMCU:
    def __init__(self):
        self.sent = []
        self.config_cmds = []
        self.config_cbs = []
        self.rx_cb = None
    def create_oid(self):
        return 7
    def register_config_callback(self, cb):
        self.config_cbs.append(cb)
    def add_config_cmd(self, cmd, is_init=False, on_restart=False):
        self.config_cmds.append(cmd)
    def alloc_command_queue(self):
        return object()
    def lookup_command(self, fmt, cq=None):
        assert fmt == "screen_uart_send oid=%c data=%*s", fmt
        return FakeCmd(self.sent)
    def register_serial_response(self, cb, fmt, oid=None):
        assert fmt == "screen_uart_rx oid=%c flags=%c data=%*s", fmt
        self.rx_cb = cb

class Obj:
    def __init__(self, **status):
        self.status = status
    def get_status(self, eventtime):
        return self.status

class FakeVSD(Obj):
    def __init__(self, path):
        Obj.__init__(self, progress=0., is_active=False)
        self.sdcard_dirname = path
    def get_file_list(self, check_subdirs=False):
        out = []
        for root, dirs, files in os.walk(self.sdcard_dirname):
            for f in files:
                full = os.path.join(root, f)
                out.append((full[len(self.sdcard_dirname) + 1:],
                            os.path.getsize(full)))
        return sorted(out)

class FakeHeater:
    def __init__(self):
        self.waiting = True
    def check_busy(self, eventtime):
        return self.waiting

class FakeHeaters:
    def __init__(self):
        self.heaters = {'extruder': FakeHeater(), 'heater_bed': FakeHeater()}
    def lookup_heater(self, name):
        return self.heaters[name]

class FakeGCode:
    def __init__(self, printer):
        self.printer = printer
        self.scripts = []
        self.info = []
        self.commands = {}
        self.fail_next = None
    def register_command(self, name, func, desc=None):
        self.commands[name] = func
    def run_script(self, script):
        self.scripts.append(script)
        if self.fail_next:
            msg, self.fail_next = self.fail_next, None
            raise CommandError(msg)
        self.printer.apply_script(script)
    def respond_info(self, msg):
        self.info.append(msg)

class FakePrinter:
    command_error = CommandError
    def __init__(self, sdpath, cfgpath):
        self.reactor = FakeReactor()
        self.handlers = {}
        self.shutdown = False
        self.cfgpath = cfgpath
        self.gcode = FakeGCode(self)
        self.objects = {
            'gcode': self.gcode,
            'toolhead': Obj(homed_axes='', axis_minimum=(-15, -8, -2, 0),
                            axis_maximum=(235, 225, 270, 0),
                            max_velocity=300., max_accel=3000.,
                            square_corner_velocity=5.),
            'gcode_move': Obj(homing_origin=[0., 0., 0., 0.],
                              gcode_position=[0., 0., 0., 0.],
                              speed_factor=1.),
            'print_stats': Obj(state='standby', filename='',
                               print_duration=0.),
            'virtual_sdcard': FakeVSD(sdpath),
            'extruder': Obj(temperature=24.6, target=0.),
            'heater_bed': Obj(temperature=23.1, target=0.),
            'fan': Obj(speed=0.),
            'configfile': Obj(settings={
                'printer': {'max_z_velocity': 5, 'max_z_accel': 100},
                'extruder': {'rotation_distance': 7.5, 'microsteps': 16,
                             'full_steps_per_rotation': 200,
                             'min_extrude_temp': 170, 'pid_kp': 23.5,
                             'pid_ki': 1.2, 'pid_kd': 110.},
                'stepper_x': {'rotation_distance': 40, 'microsteps': 16},
                'stepper_y': {'rotation_distance': 40, 'microsteps': 16},
                'stepper_z': {'rotation_distance': 8, 'microsteps': 16},
                'heater_bed': {}}),
            'heaters': FakeHeaters(),
            'filament_switch_sensor filament_sensor': Obj(
                filament_detected=True, enabled=True),
        }
    def get_reactor(self):
        return self.reactor
    def lookup_object(self, name, default=Exception):
        if name in self.objects:
            return self.objects[name]
        if default is Exception:
            raise KeyError(name)
        return default
    def lookup_objects(self, module=None):
        return [(n, o) for n, o in self.objects.items()
                if n.startswith(module + ' ')]
    def register_event_handler(self, event, cb):
        self.handlers[event] = cb
    def get_start_args(self):
        return {'config_file': self.cfgpath,
                'software_version': 'v0.13.0-450-ge6c3e65'}
    def is_shutdown(self):
        return self.shutdown
    def get_state_message(self):
        return ("MCU 'mcu' shutdown: Thermal runaway\nmore", 'shutdown')
    # Very small G-code "interpreter" for the bits the screen uses
    def apply_script(self, script):
        th = self.objects['toolhead'].status
        gm = self.objects['gcode_move'].status
        for line in script.split('\n'):
            parts = line.split()
            if not parts:
                continue
            cmd = parts[0]
            args = dict((p[0], p[1:]) for p in parts[1:] if len(p) > 1)
            if cmd == 'G28':
                axes = [a.lower() for a in parts[1:]] or ['x', 'y', 'z']
                th['homed_axes'] = ''.join(sorted(
                    set(th['homed_axes']) | set(axes)))
            elif cmd == 'G1':
                for i, a in enumerate('XYZ'):
                    if a in args:
                        if a.lower() not in th['homed_axes']:
                            raise CommandError("Must home axis first")
                        gm['gcode_position'][i] = float(args[a])
            elif cmd == 'CANCEL_PRINT':
                h = self.objects['heaters'].heaters
                self.cancel_saw_busy = [x.check_busy(0) for x in h.values()]
            elif cmd == 'M104':
                self.objects['extruder'].status['target'] = float(args['S'])
            elif cmd == 'M140':
                self.objects['heater_bed'].status['target'] = float(
                    args['S'])
            elif cmd == 'SET_GCODE_OFFSET':
                for p in parts[1:]:
                    k, v = p.split('=')
                    if k == 'Z':
                        gm['homing_origin'][2] = float(v)
                    elif k == 'Z_ADJUST':
                        gm['homing_origin'][2] += float(v)

class FakeConfig:
    error = Exception
    def __init__(self, printer, opts=None):
        self.printer = printer
        self.opts = opts or {}
    def get_printer(self):
        return self.printer
    def get_name(self):
        return 'creality_touchscreen'
    def get(self, name, default=None):
        return self.opts.get(name, default)
    def getint(self, name, default=None, minval=None, maxval=None):
        return int(self.opts.get(name, default))
    def getfloat(self, name, default=None, minval=None, maxval=None):
        return float(self.opts.get(name, default))

# ---------------------------------------------------------------- helpers
def parse_frames(data):
    frames = []
    i = 0
    while i < len(data):
        assert data[i:i + 2] == b'\x5a\xa5', "bad frame head at %d" % i
        n = data[i + 2]
        frame = data[i:i + 3 + n]
        assert len(frame) == 3 + n, "truncated frame"
        frames.append(frame)
        i += 3 + n
    return frames

def touch(addr, value):
    return bytes([0x5A, 0xA5, 0x06, 0x83, addr >> 8, addr & 0xFF, 0x01,
                  (value >> 8) & 0xFF, value & 0xFF])

class ScreenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        sd = os.path.join(self.tmp, 'gcodes')
        os.makedirs(os.path.join(sd, 'sub'))
        for i, name in enumerate(['cube.gcode',
                                  'A_really_long_benchy_name_PLA.gcode',
                                  'sub/part.gcode', 'notes.txt']):
            path = os.path.join(sd, name)
            with open(path, 'w') as fh:
                fh.write('G1 X1\n')
            os.utime(path, (1000 + i, 1000 + i))
        cfg = os.path.join(self.tmp, 'printer.cfg')
        with open(cfg, 'w') as fh:
            fh.write('')
        self.printer = FakePrinter(sd, cfg)
        self.mcu = FakeMCU()
        mcu_mod = types.ModuleType('mcu')
        mcu_mod.get_printer_mcu = lambda printer, name: self.mcu
        sys.modules['mcu'] = mcu_mod
        import creality_touchscreen
        self.ct_mod = creality_touchscreen
        self.ts = creality_touchscreen.load_config(
            FakeConfig(self.printer))
        for cb in self.mcu.config_cbs:
            cb()
        self.printer.handlers['klippy:ready']()
        self.printer.reactor.run(5.)
        self.gcode = self.printer.gcode
    # Utilities
    def sent(self):
        data = b''.join(self.mcu.sent)
        self.mcu.sent[:] = []
        return parse_frames(data)
    def drain(self):
        self.printer.reactor.run(3.)
        return self.sent()
    def pages(self, frames):
        return [f[-1] for f in frames
                if f[3] == 0x82 and f[4:6] == b'\x00\x84']
    def writes(self, frames, addr):
        return [f[6:] for f in frames
                if f[3] == 0x82 and (f[4] << 8 | f[5]) == addr]
    def press(self, addr, value):
        self.drain()
        self.mcu.rx_cb({'data': touch(addr, value), 'flags': 0})
        return self.drain()
    # Tests
    def test_config_and_chunking(self):
        self.assertEqual(self.mcu.config_cmds,
                         ['config_screen_uart oid=7 baud=115200'])
        self.ts.link.write_text(0x2000, 'x' * 40)
        self.printer.reactor.run(0.)
        sizes = [len(c) for c in self.mcu.sent]
        self.assertTrue(all(s <= 48 for s in sizes))
    def test_boot_ends_on_main_page(self):
        self.assertEqual(self.ts.page, self.ct_mod.PAGE_MAIN)
        self.assertTrue(self.ts.status_timer[1] < self.printer.reactor.NEVER)
    def test_files_and_print(self):
        f = self.press(0x1002, 1)
        self.assertEqual(self.pages(f)[-1], 2)
        names = [w.rstrip(b'\0') for w in self.writes(f, 0x200A)]
        self.assertEqual(names[-1], b'part')     # newest first
        long = [w.rstrip(b'\0') for w in self.writes(f, 0x201E)][-1]
        self.assertEqual(long, b'A_really_long_ben..')
        self.assertEqual(len(long), 19)
        self.assertFalse(any(b'notes' in fr for fr in f))
        f = self.press(0x2199, 2)
        self.assertEqual(self.pages(f)[-1], 1)
        self.assertEqual(self.writes(f, 0x219A)[-1].rstrip(b'\0'),
                         b'A_really_long_ben..')
        f = self.press(0x2198, 1)
        self.assertEqual(self.gcode.scripts[-1],
            'SDCARD_PRINT_FILE FILENAME="A_really_long_benchy_name_PLA.gcode"')
        self.assertEqual(self.pages(f)[-1], 10)
        # Starting twice does nothing
        n = len(self.gcode.scripts)
        self.press(0x2198, 1)
        self.assertEqual(len(self.gcode.scripts), n)
    def test_print_state_pages(self):
        ps = self.printer.objects['print_stats'].status
        vsd = self.printer.objects['virtual_sdcard'].status
        ps.update(state='printing', filename='sub/part.gcode',
                  print_duration=3725.)
        vsd['progress'] = 0.5
        f = self.drain()
        self.assertEqual(self.pages(f)[-1], 10)
        self.assertEqual(self.writes(f, 0x21C0)[-1].rstrip(b'\0'), b'part')
        self.assertEqual(self.writes(f, 0x1016)[-1], b'\x00\x32')
        self.assertEqual(self.writes(f, 0x1010)[-1], b'\x00\x01')  # 1 h
        self.assertEqual(self.writes(f, 0x1012)[-1], b'\x00\x02')  # 2 min
        self.assertEqual(self.writes(f, 0x1171)[-1], b'\x00\x01')  # remain
        ps['state'] = 'paused'
        self.assertEqual(self.pages(self.drain())[-1], 12)
        ps['state'] = 'printing'
        self.assertEqual(self.pages(self.drain())[-1], 10)
        ps['state'] = 'complete'
        self.assertEqual(self.pages(self.drain())[-1], 9)
        f = self.press(0x1002, 5)
        self.assertEqual(self.pages(f)[-1], 1)
    def test_cancel_from_external(self):
        ps = self.printer.objects['print_stats'].status
        ps['state'] = 'printing'
        self.drain()
        ps['state'] = 'cancelled'
        self.assertEqual(self.pages(self.drain())[-1], 1)
    def test_pause_resume_stop_buttons(self):
        ps = self.printer.objects['print_stats'].status
        ext = self.printer.objects['extruder'].status
        ps['state'] = 'printing'
        ext.update(temperature=200., target=200.)
        self.drain()
        self.assertEqual(self.pages(self.press(0x1002, 9))[-1], 11)
        f = self.press(0x100A, 2)
        self.assertEqual(self.gcode.scripts[-1], 'PAUSE')
        self.assertEqual(self.pages(f)[-2:], [40, 12])
        ps['state'] = 'paused'
        self.drain()
        self.assertEqual(self.pages(self.press(0x1002, 10))[-1], 13)
        f = self.press(0x100C, 1)
        self.assertEqual(self.gcode.scripts[-1], 'RESUME')
        self.assertEqual(self.pages(f)[-1], 10)
        ps['state'] = 'printing'
        self.drain()
        f = self.press(0x1008, 2)
        self.assertEqual(self.gcode.scripts[-1], 'CANCEL_PRINT')
        self.assertEqual(self.pages(f)[-1], 1)
    def test_cancel_while_heating(self):
        ps = self.printer.objects['print_stats'].status
        ps['state'] = 'printing'
        self.printer.objects['extruder'].status.update(temperature=120.,
                                                       target=210.)
        self.drain()
        f = self.press(0x1008, 2)
        self.assertEqual(self.gcode.scripts[-1], 'CANCEL_PRINT')
        # Heater waits were released during the cancel...
        self.assertEqual(self.printer.cancel_saw_busy, [False, False])
        # ...and are back to normal afterwards
        for h in self.printer.objects['heaters'].heaters.values():
            self.assertTrue(h.check_busy(0))
        self.assertFalse(self.ts.busy)
        self.assertEqual(self.pages(f)[-1], 1)
    def test_no_pause_while_heating(self):
        ps = self.printer.objects['print_stats'].status
        ps['state'] = 'printing'
        self.printer.objects['extruder'].status.update(temperature=120.,
                                                       target=210.)
        self.drain()
        n = len(self.gcode.scripts)
        f = self.press(0x100A, 2)
        self.assertEqual(len(self.gcode.scripts), n)
        self.assertEqual(self.pages(f)[-1], 10)
    def test_resume_without_filament(self):
        ps = self.printer.objects['print_stats'].status
        ps['state'] = 'paused'
        self.drain()
        self.printer.objects['filament_switch_sensor filament_sensor'] \
            .status['filament_detected'] = False
        f = self.press(0x100C, 1)
        self.assertEqual(self.pages(f)[-1], 7)
        self.assertNotIn('RESUME', self.gcode.scripts)
    def test_temperatures_fan_speed(self):
        self.press(0x1034, 215)
        self.assertEqual(self.gcode.scripts[-1], 'M104 S215')
        self.press(0x103A, 65)
        self.assertEqual(self.gcode.scripts[-1], 'M140 S65')
        self.press(0x1030, 5)
        self.assertEqual(self.gcode.scripts[-1], 'M104 S200\nM140 S60')
        self.press(0x1032, 1)
        self.assertEqual(self.gcode.scripts[-1], 'TURN_OFF_HEATERS')
        self.press(0x10CA, 128)
        self.assertEqual(self.gcode.scripts[-1], 'M106 S128')
        self.press(0x1006, 120)
        self.assertEqual(self.gcode.scripts[-1], 'M220 S120')
    def test_preset_edit_saved(self):
        self.press(0x1030, 4)                 # open ABS preset page
        self.press(0x1094, 250)
        self.press(0x1096, 105)
        self.press(0x103E, 8)                 # save
        self.assertEqual(self.ts.presets[1], [250, 105])
        # Persisted and reloaded
        self.ts.presets[1] = [0, 0]
        self.ts._load_state()
        self.assertEqual(self.ts.presets[1], [250, 105])
    def test_zoffset(self):
        self.printer.objects['toolhead'].status['homed_axes'] = 'xyz'
        f = self.press(0x1026, 0x10000 - 15)  # -0.15
        self.assertEqual(self.gcode.scripts[-1],
                         'SET_GCODE_OFFSET Z=-0.150 MOVE=1')
        self.assertEqual(self.writes(f, 0x1026)[-1], b'\xff\xf1')
    def test_move_axis_homes_first(self):
        f = self.press(0x1002, 2)
        self.assertEqual(self.gcode.scripts[-1], 'G28')
        self.assertEqual(self.pages(f)[-2:], [40, 16])
        self.press(0x1048, 1005)
        self.assertIn('G1 X100.50 F3000', self.gcode.scripts[-1])
        self.press(0x104C, 9999)
        self.assertIn('G1 Z270.00 F600', self.gcode.scripts[-1])
        self.press(0x1046, 3)
        self.assertEqual(self.ts.page, 18)
        f = self.press(0x1046, 4)
        self.assertEqual(self.gcode.scripts[-1], 'G28 X Y')
        self.assertEqual(self.pages(f)[-1], 18)
    def test_move_unhomed_axis_from_prepare(self):
        self.press(0x103E, 3)
        f = self.press(0x104A, 500)
        self.assertEqual(self.gcode.scripts[-2], 'G28')
        self.assertIn('G1 Y50.00', self.gcode.scripts[-1])
    def test_error_recovers(self):
        self.printer.objects['toolhead'].status['homed_axes'] = 'xyz'
        self.gcode.fail_next = 'Move out of range'
        self.press(0x1048, 100)
        self.assertIn('Touchscreen: Move out of range', self.gcode.info)
        self.assertFalse(self.ts.busy)
        self.press(0x1034, 190)
        self.assertEqual(self.gcode.scripts[-1], 'M104 S190')
    def test_filament_load_heats(self):
        self.press(0x1052, 500)
        script = '\n'.join(self.gcode.scripts[-3:])
        self.assertIn('M104 S200', script)
        self.assertIn('TEMPERATURE_WAIT SENSOR=extruder MINIMUM=195', script)
        self.assertIn('G1 E50.0 F300', script)
        self.press(0x1054, 300)
        self.assertIn('G1 E-30.0 F300', self.gcode.scripts[-1])
    def test_auto_level(self):
        f = self.press(0x1044, 1)
        self.assertEqual(self.gcode.scripts[-1], 'G28')
        self.assertEqual(self.pages(f)[-1], 26)
        f = self.press(0x1002, 6)
        self.assertEqual(self.gcode.scripts[-1], 'BED_MESH_CALIBRATE')
        self.assertEqual(self.writes(f, 0x109C)[-1], b'\x00\x64')
        self.assertEqual(self.pages(f)[-1], 26)
    def test_level_page_and_corners(self):
        self.press(0x1044, 1)
        f = self.press(0x103E, 16)
        self.assertEqual(self.pages(f)[0], 25)
        self.assertIn('G1 Z0 F600', self.gcode.scripts[-1])
        self.press(0x1044, 6)
        self.assertIn('G1 X30.0 Y30.0 F3000', self.gcode.scripts[-1])
    def test_language(self):
        f = self.press(0x105C, 1)
        self.assertEqual(self.ts.language, 1)
        self.assertEqual(self.writes(f, 0x1300)[-1], b'\x00\x01')
        self.assertEqual(self.writes(f, 0x1411)[-1], b'\x00\x01')
        self.assertEqual(self.writes(f, 0x1412)[-1], b'\x00\x00')
    def test_busy_ignores_presses(self):
        self.ts.busy = True
        self.press(0x1034, 200)
        self.assertNotIn('M104 S200', self.gcode.scripts)
        self.ts.busy = False
    def test_rx_parser_split_and_garbage(self):
        link = self.ts.link
        got = []
        link.on_frame = lambda a, w: got.append((a, w))
        stream = (b'\x00\x13' + b'\x5a\xa5\x03\x82\x4f\x4b' + touch(0x1034, 7)
                  + b'\x5a' + touch(0x103A, 9) + touch(0x1002, 1))
        for i in range(len(stream)):
            link._feed(stream[i:i + 1], 0)
        self.assertEqual(got, [(0x1034, [7]), (0x103A, [9]), (0x1002, [1])])
    def test_shutdown_page(self):
        self.printer.shutdown = True
        self.printer.handlers['klippy:shutdown']()
        f = self.drain()
        self.assertEqual(self.pages(f)[-1], 41)
        self.assertTrue(self.writes(f, 0x21D4)[-1].startswith(
            b"MCU 'mcu' shutdown: Thermal runaway"))
        self.press(0x111A, 1)
        self.assertEqual(self.gcode.scripts[-1], 'FIRMWARE_RESTART')
    def test_advanced_values(self):
        f = self.ts
        self.ts._send_motion_settings()
        frames = self.drain()
        self.assertEqual(self.writes(frames, 0x109E)[-1], b'\x01\x2c')  # 300
        self.assertEqual(self.writes(frames, 0x10BC)[-1],               # 426.6
                         (4267).to_bytes(2, 'big'))
        self.press(0x10A6, 2500)
        self.assertEqual(self.gcode.scripts[-1],
                         'SET_VELOCITY_LIMIT ACCEL=2500')
        self.press(0x10BA, 4000)
        self.assertIn('printer.cfg', self.gcode.info[-1])

if __name__ == '__main__':
    unittest.main(verbosity=1)
