# Klipper-style UI for the Creality Ender-3 S1 / S1 Pro touchscreen.
#
# Needs the custom screen firmware built by screen/build_screen.py
# (flashed from the screen's micro SD card). Pages, addresses and button
# codes come from creality_touchscreen_layout.py.
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import base64, collections, io, logging, os, re, threading

try:
    from . import creality_touchscreen_layout as ui
    from .creality_touchscreen import ScreenLink
except ImportError:
    import creality_touchscreen_layout as ui
    from creality_touchscreen import ScreenLink

STATUS_INTERVAL = 0.5
FILES_PER_PAGE = 5
GCODE_EXTENSIONS = ('.gcode', '.g', '.gco')
THUMB_CHUNK = 240

OPTION_DEFAULTS = [
    ('Level & Z offset', '__level__', False, False),
    ('Nozzle change', '__nozzle_change__', False, False),
    ('Bed mesh', 'BED_MESH_CALIBRATE', True, True),
    ('Save Z offset', 'Z_OFFSET_APPLY_PROBE', True, True),
    ('Home all', 'G28', False, False),
    ('Motors off', 'M84', False, False),
    ('Firmware restart', 'FIRMWARE_RESTART', True, False),
    ('', '', False, False),
]

# Roboto advance widths (1/1000 em) for ASCII 32..126, used to centre text
# on the DACAI screen, which draws text with Roboto.
ROBOTO_WIDTHS = [
    248, 258, 320, 616, 562, 732, 622, 175, 342, 348, 431, 567, 197, 276,
    264, 413, 562, 562, 562, 562, 562, 562, 562, 562, 562, 562, 242, 211,
    508, 549, 523, 473, 898, 652, 623, 651, 656, 568, 553, 681, 713, 272,
    552, 627, 539, 873, 713, 688, 631, 688, 616, 594, 597, 648, 637, 887,
    627, 601, 599, 265, 411, 265, 418, 451, 309, 544, 562, 523, 564, 530,
    348, 562, 551, 243, 239, 507, 243, 877, 552, 570, 562, 568, 339, 516,
    327, 551, 484, 751, 496, 473, 496, 338, 244, 338, 680]

def text_width(text, size, monospace=False):
    if monospace:
        return len(text) * max(4, size // 2)
    return sum(ROBOTO_WIDTHS[ord(c) - 32] if 32 <= ord(c) < 127 else 562
               for c in text) * size / 1000.

def fmt_duration(seconds):
    seconds = int(max(0, seconds))
    h, m = seconds // 3600, (seconds % 3600) // 60
    if h:
        return '%dh %02dm' % (h, m)
    return '%dm' % (m,)


######################################################################
# G-code file metadata and thumbnails
######################################################################

TIME_PATTERNS = [
    (re.compile(r';\s*estimated printing time.*?=\s*(.+)'), 'dhms'),
    (re.compile(r';TIME:\s*(\d+)'), 'seconds'),
    (re.compile(r';\s*total estimated time:\s*(.+)'), 'dhms'),
]
FILAMENT_PATTERNS = [
    re.compile(r';\s*filament used \[m\]\s*=\s*([\d.]+)'),
    re.compile(r';Filament used:\s*([\d.]+)m'),
    re.compile(r';\s*total filament used \[g\]\s*=\s*([\d.]+)'),
]
# PrusaSlicer/Orca/SuperSlicer/Cura: "; thumbnail[_PNG|_JPG|_QOI] begin WxH n"
# Creality Print / Creality slicer:   "; png begin W*H n ..." / "; jpg begin"
THUMB_BEGIN = re.compile(
    r';\s*(?:thumbnail(?:_(JPG|QOI|PNG))?|(png|jpg))\s+begin\s+'
    r'(\d+)\s*[x*]\s*(\d+)', re.IGNORECASE)
THUMB_END = re.compile(r';\s*(?:thumbnail(?:_\w+)?|png|jpg)\s+end',
                       re.IGNORECASE)

def parse_dhms(text):
    total = 0
    found = False
    for value, unit in re.findall(r'(\d+)\s*([dhms])', text):
        found = True
        total += int(value) * {'d': 86400, 'h': 3600, 'm': 60, 's': 1}[unit]
    return total if found else None

def read_metadata(path):
    """Returns (estimated_seconds, filament_text, [(w, h, fmt, bytes)])."""
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as f:
            head = f.read(512 * 1024)
            f.seek(max(0, size - 64 * 1024))
            tail = f.read()
    except OSError:
        return None, '', []
    text = head.decode('utf-8', 'replace') + '\n' + \
        tail.decode('utf-8', 'replace')
    est = None
    for pat, kind in TIME_PATTERNS:
        m = pat.search(text)
        if m:
            est = int(m.group(1)) if kind == 'seconds' else parse_dhms(
                m.group(1))
            if est:
                break
    filament = ''
    for i, pat in enumerate(FILAMENT_PATTERNS):
        m = pat.search(text)
        if m:
            filament = ('%s g' if i == 2 else '%s m') % (m.group(1),)
            break
    thumbs = []
    lines = head.decode('utf-8', 'replace').split('\n')
    i = 0
    while i < len(lines):
        m = THUMB_BEGIN.match(lines[i].strip())
        if not m:
            i += 1
            continue
        fmt = (m.group(1) or m.group(2) or 'PNG').upper()
        w, h = int(m.group(3)), int(m.group(4))
        data = []
        i += 1
        while i < len(lines) and not THUMB_END.match(lines[i].strip()):
            data.append(lines[i].strip().lstrip(';').strip())
            i += 1
        try:
            raw = ''.join(data)
            raw += '=' * (-len(raw) % 4)
            thumbs.append((w, h, fmt, base64.b64decode(raw)))
        except Exception:
            pass
        i += 1
    # Moonraker's .thumbs folder often has a bigger picture than the file
    # (e.g. the 300x300 snapshot Cura uploads alongside the G-code)
    thumbs += moonraker_thumbnails(path)
    return est, filament, thumbs

MOONRAKER_THUMB = re.compile(r'(?:-(\d+)x(\d+))?\.(png|jpg|jpeg)$',
                             re.IGNORECASE)

def image_size(data):
    """Width/height of a PNG or JPEG without decoding it."""
    if data[:8] == b'\x89PNG\r\n\x1a\n' and len(data) >= 24:
        return (int.from_bytes(data[16:20], 'big'),
                int.from_bytes(data[20:24], 'big'))
    try:
        from PIL import Image
        return Image.open(io.BytesIO(data)).size
    except Exception:
        return (0, 0)

def moonraker_thumbnails(path):
    """Thumbnails Moonraker already extracted to <dir>/.thumbs/."""
    folder = os.path.join(os.path.dirname(path), '.thumbs')
    base = os.path.splitext(os.path.basename(path))[0]
    found = []
    try:
        names = os.listdir(folder)
    except OSError:
        return found
    for name in names:
        if not name.startswith(base):
            continue
        m = MOONRAKER_THUMB.search(name)
        if not m or name[:m.start()] != base:
            continue
        try:
            with open(os.path.join(folder, name), 'rb') as f:
                data = f.read()
        except OSError:
            continue
        fmt = 'PNG' if m.group(3).lower() == 'png' else 'JPG'
        w, h = image_size(data)
        if not w:
            continue
        found.append((w, h, fmt, data))
    return found

def thumbnail_image(thumbs, size, background):
    """Best thumbnail as an RGB image of size x size, or (None, reason)."""
    try:
        from PIL import Image
    except ImportError:
        return None, ("Pillow isn't installed for Klipper - run"
                      " ~/klippy-env/bin/pip install pillow")
    usable = [t for t in thumbs if t[2] in ('PNG', 'JPG')]
    if not usable:
        return None, "no usable thumbnail"
    usable.sort(key=lambda t: t[0] * t[1])
    pick = next((t for t in usable if t[0] >= size), usable[-1])
    try:
        img = Image.open(io.BytesIO(pick[3])).convert('RGBA')
    except Exception as e:
        return None, "couldn't read the thumbnail (%s)" % (e,)
    scale = float(size) / max(img.width, img.height)
    img = img.resize((max(1, int(round(img.width * scale))),
                      max(1, int(round(img.height * scale)))),
                     getattr(Image, 'Resampling', Image).LANCZOS)
    canvas = Image.new('RGB', (size, size), background)
    canvas.paste(img, ((size - img.width) // 2, (size - img.height) // 2),
                 img)
    return canvas, "%dx%d" % (pick[0], pick[1])

def thumbnail_rects(img, origin, background, max_rects):
    """Turn an image into filled rectangles (x0, y0, x1, y1, rgb565),
    merging runs of similar colour and skipping the background."""
    from PIL import Image
    size = img.width
    def rgb565(c):
        return ((c[0] >> 3) << 11) | ((c[1] >> 2) << 5) | (c[2] >> 3)
    bg = rgb565(background)
    for cell in (4, 5, 7, 8, 10, 14, 20):
        n = size // cell
        small = img.resize((n, n), getattr(Image, 'Resampling', Image).BOX)
        px = small.load()
        rects = []
        for gy in range(n):
            run_start, run_color = None, None
            for gx in range(n + 1):
                color = None
                if gx < n:
                    r, g, b = px[gx, gy][:3]
                    # Coarser colours merge into longer runs
                    color = rgb565(((r >> 4) << 4 | 8, (g >> 4) << 4 | 8,
                                    (b >> 4) << 4 | 8))
                    if abs(r - background[0]) + abs(g - background[1]) \
                            + abs(b - background[2]) < 24:
                        color = bg
                if color != run_color:
                    if run_color is not None and run_color != bg:
                        rects.append((origin[0] + run_start * cell,
                                      origin[1] + gy * cell,
                                      origin[0] + gx * cell - 1,
                                      origin[1] + (gy + 1) * cell - 1,
                                      run_color))
                    run_start, run_color = gx, color
        if len(rects) <= max_rects:
            return rects, cell
    return rects[:max_rects], cell

def make_thumbnail_jpeg(thumbs, size, background):
    """Pick the best thumbnail and convert it to a baseline JPEG."""
    jpeg, reason = thumbnail_jpeg_reason(thumbs, size, background)
    return jpeg

def thumbnail_jpeg_reason(thumbs, size, background):
    try:
        from PIL import Image
    except ImportError:
        return None, ("Pillow isn't installed for Klipper - run"
                      " ~/klippy-env/bin/pip install pillow")
    if not thumbs:
        return None, ("the file has no thumbnail - turn on thumbnails"
                      " (e.g. 300x300 PNG) in your slicer")
    usable = [t for t in thumbs if t[2] in ('PNG', 'JPG')]
    if not usable:
        return None, ("only %s thumbnails found - set the slicer's"
                      " thumbnail format to PNG" % (thumbs[0][2],))
    # Prefer the smallest one that is at least our size, else the largest
    usable.sort(key=lambda t: t[0] * t[1])
    pick = next((t for t in usable if t[0] >= size), usable[-1])
    try:
        img = Image.open(io.BytesIO(pick[3])).convert('RGBA')
    except Exception as e:
        return None, "couldn't read the thumbnail (%s)" % (e,)
    # Fit the box: shrink big thumbnails, and scale small ones up so a
    # 32x32 slicer thumbnail isn't a speck in the middle of the screen
    scale = float(size) / max(img.width, img.height)
    new_size = (max(1, int(round(img.width * scale))),
                max(1, int(round(img.height * scale))))
    resample = getattr(Image, 'Resampling', Image).LANCZOS
    img = img.resize(new_size, resample)
    canvas = Image.new('RGB', (size, size), background)
    canvas.paste(img, ((size - img.width) // 2, (size - img.height) // 2),
                 img)
    out = io.BytesIO()
    for quality in (85, 70, 55, 40):
        out = io.BytesIO()
        canvas.save(out, 'JPEG', quality=quality, optimize=False,
                    progressive=False, subsampling=0)
        # Must fit in the screen's memory above VP_THUMB
        if out.tell() <= (0x10000 - ui.VP_THUMB - 2) * 2:
            note = ''
            if max(pick[0], pick[1]) < size // 2:
                note = (" (small - set the slicer's thumbnail to 300x300"
                        " for a sharp picture)")
            return out.getvalue(), "sent %dx%d thumbnail as %d byte JPEG%s" % (
                pick[0], pick[1], out.tell(), note)
    return None, "thumbnail too large for the screen's memory"


######################################################################
# The UI
######################################################################

class KlipperUI:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self.link = ScreenLink(config, self._on_key)
        self.machine_name = config.get('machine_name', 'Ender-3 S1 Pro')
        self.presets = {
            ui.K_PRE_PLA: (config.getint('pla_hotend_temp', 200),
                           config.getint('pla_bed_temp', 60)),
            ui.K_PRE_PETG: (config.getint('petg_hotend_temp', 235),
                            config.getint('petg_bed_temp', 80)),
            ui.K_PRE_ABS: (config.getint('abs_hotend_temp', 245),
                           config.getint('abs_bed_temp', 100)),
        }
        self.filament_temp = config.getint('filament_change_temp', 220)
        self.load_length = config.getfloat('load_length', 50.)
        self.unload_length = config.getfloat('unload_length', 60.)
        self.purge_length = config.getfloat('purge_length', 10.)
        self.filament_speed = config.getfloat('filament_feedrate', 300.)
        self.pause_gcode = config.get('pause_gcode', 'PAUSE')
        self.resume_gcode = config.get('resume_gcode', 'RESUME')
        self.cancel_gcode = config.get('cancel_gcode', 'CANCEL_PRINT')
        self.nozzle_change_temp = config.getint('nozzle_change_temp', 250)
        self.nozzle_change_lift = config.getfloat('nozzle_change_lift', 50.)
        self.screw_override = config.get('screw_positions', None)
        # DWIN panels use a fixed-width font, DACAI panels draw Roboto
        self.monospace = config.get('screen_type', 'dacai').lower() == 'dwin'
        # DWIN: draw thumbnails as rectangles ('graphics'), or try JPEG
        self.dwin_thumbnail = config.get('dwin_thumbnail', 'graphics').lower()
        self.thumb_origins = {}
        for page in (ui.P_PRINTING, ui.P_FILE):
            for el in ui.PAGES[page]:
                if isinstance(el, ui.Thumb):
                    self.thumb_origins[page] = (el.x, el.y)
        self.options = []
        for i, (label, gcode, confirm, save) in enumerate(OPTION_DEFAULTS):
            n = i + 1
            self.options.append((
                config.get('option%d_label' % n, label),
                config.get('option%d_gcode' % n, gcode).strip(),
                config.getboolean('option%d_confirm' % n, confirm),
                config.getboolean('option%d_save_config' % n, save)))
        # State
        self.ready = False
        self.page = ui.P_BOOT
        self.busy = False
        self.key_queue = collections.deque()
        self.worker_running = False
        self.files = []
        self.file_page = 0
        self.selected = None
        self.meta_cache = {}
        self.thumb_for = None
        self.last_state = None
        self.dialog_actions = (None, None)
        self.screw_index = None
        self.screws = []
        self.screws_done = set()
        self.status_timer = self.reactor.register_timer(self._status_update)
        # If Klipper hasn't become ready this long after starting, show
        # the error page with a Restart button instead of the boot logo.
        self.ready_timeout = config.getfloat('ready_timeout', 10., minval=3.)
        # Klipper stays stopped after the printer was switched off (or was
        # off when Klipper started). Restart it when the board is back.
        self.auto_restart = config.getboolean('auto_restart', True)
        self.restart_tries = 0
        self.next_restart = 0.
        self.watch_timer = self.reactor.register_timer(self._watch_mcu)
        self.boot_timer = self.reactor.register_timer(
            self._boot_timeout, self.reactor.monotonic() + self.ready_timeout)
        self.printer.register_event_handler("klippy:connect", self._connect)
        self.printer.register_event_handler("klippy:ready", self._ready)
        self.printer.register_event_handler("klippy:shutdown",
                                            self._shutdown)
        self.gcode.register_command(
            'TOUCHSCREEN_PAGE', self.cmd_TOUCHSCREEN_PAGE,
            desc="Show a page on the touchscreen")
        self.gcode.register_command(
            'TOUCHSCREEN_REFRESH', self.cmd_TOUCHSCREEN_REFRESH,
            desc="Resend everything to the touchscreen")
        self.gcode.register_command(
            'TOUCHSCREEN_DEBUG', self.cmd_TOUCHSCREEN_DEBUG,
            desc="Log raw touchscreen traffic to klippy.log")
        self.gcode.register_command(
            'TOUCHSCREEN_MESSAGE', self.cmd_TOUCHSCREEN_MESSAGE,
            desc="Show a message on the touchscreen")
        self.gcode.register_command(
            'TOUCHSCREEN_THUMBNAIL_TEST', self.cmd_TOUCHSCREEN_THUMBNAIL_TEST,
            desc="Show a test picture where thumbnails go")
        self.gcode.register_command(
            'TOUCHSCREEN_THUMBNAIL_INFO', self.cmd_TOUCHSCREEN_THUMBNAIL_INFO,
            desc="Report the thumbnail found in a G-code file")
        self.thumb_reason = ''
        self.screen_version = 0
    # ---------------------------------------------------------- helpers
    def _lookup(self, name):
        return self.printer.lookup_object(name, None)
    def _status(self, name):
        obj = self._lookup(name)
        if obj is None:
            return {}
        return obj.get_status(self.reactor.monotonic())
    def _setting(self, section, option, default=None):
        cfg = self._lookup('configfile')
        if cfg is None:
            return default
        return cfg.get_status(None).get('settings', {}).get(
            section, {}).get(option, default)
    def _state(self):
        return self._status('print_stats').get('state', 'standby')
    def _printing(self):
        return self._state() in ('printing', 'paused')
    def _homed(self, axes='xyz'):
        homed = self._status('toolhead').get('homed_axes', '')
        return all(a in homed for a in axes)
    def run(self, script):
        logging.info("touchscreen: %s", script.replace('\n', '; '))
        self.gcode.run_script(script)
    def show(self, page):
        self.page = page
        self.link.change_page(page)
    def set_text(self, field, value, align=None):
        el = self._text_el(field)
        chars = el.chars if el else 40
        value = (value or '').replace('…', '...')
        value = value.encode('ascii', 'replace').decode('ascii')[:chars]
        align = align or (el.align if el else 'left')
        if el is not None and align in ('center', 'right'):
            mono = self.monospace
            free = el.w - text_width(value, el.size, mono)
            if align == 'center':
                free /= 2.
            space = text_width(' ', el.size, mono)
            pad = int(max(0, free) / space)
            value = (' ' * pad + value)[-chars:] if pad else value
        self.link.write_text(ui.text(field), value[:chars], min(64, chars))
    _text_els = None
    def _text_el(self, field):
        if KlipperUI._text_els is None:
            KlipperUI._text_els = {}
            for els in ui.PAGES.values():
                for el in els:
                    if isinstance(el, ui.Text):
                        KlipperUI._text_els.setdefault(el.vp, el)
        return KlipperUI._text_els.get(ui.text(field))
    def set_num(self, field, value):
        self.link.write_int(ui.num(field), value)
    def busy_page(self, message):
        self.set_text(ui.T_BUSY, message)
        self.show(ui.P_BUSY)
    def dialog(self, title, msg1='', msg2='', left='Cancel', right='OK',
               on_left=None, on_right=None):
        self.set_text(ui.T_DLG_TITLE, title)
        self.set_text(ui.T_DLG_MSG1, msg1)
        self.set_text(ui.T_DLG_MSG2, msg2)
        one_button = not left and on_left is None
        if one_button and self.screen_version < 2:
            # Older screen firmware has no one-button page: show the
            # same button twice rather than an empty grey one
            left, on_left = right, on_right
        self.set_text(ui.T_DLG_LEFT, left)
        self.set_text(ui.T_DLG_RIGHT, right)
        self.dialog_actions = (on_left, on_right)
        if one_button and self.screen_version >= 2:
            self.show(ui.P_NOTICE)
        else:
            self.show(ui.P_DIALOG)
    def home_page(self):
        state = self._state()
        if state == 'printing':
            self.show(ui.P_PRINTING)
        elif state == 'paused':
            self.show(ui.P_PAUSED)
        else:
            self.show(ui.P_HOME)
    def slow(self, message, script):
        """Run something long with the busy page up; back where we were."""
        back = self.page
        self.busy = True
        try:
            self.busy_page(message)
            self.run(script)
        finally:
            self.busy = False
        if self.page == ui.P_BUSY:
            self.show(back)
    # ---------------------------------------------------------- startup
    def _connect(self):
        # The printer board is talking again (e.g. after a restart):
        # show the boot page until Klipper is ready.
        self.show(ui.P_BOOT)
    # ------------------------------------------------- automatic restart
    RESTART_MESSAGES = ('Unable to connect', 'Lost communication',
                        'Unable to open', 'Timeout on connect')
    def _needs_restart(self):
        msg = self.printer.get_state_message()[0]
        return any(m in msg for m in self.RESTART_MESSAGES)
    def _mcu_ports(self):
        ports = []
        cfg = self._lookup('configfile')
        if cfg is None:
            return ports
        for section, opts in cfg.get_status(None).get('settings', {}).items():
            if (section == 'mcu' or section.startswith('mcu ')) and \
                    isinstance(opts, dict) and opts.get('serial'):
                ports.append(opts['serial'])
        return ports
    def _watch_mcu(self, eventtime):
        if self.ready and not self.printer.is_shutdown():
            return self.reactor.NEVER
        if not self.auto_restart or not self._needs_restart():
            return eventtime + 5.
        if eventtime < self.next_restart:
            return eventtime + 2.
        missing = [p for p in self._mcu_ports() if not os.path.exists(p)]
        if missing:
            # Printer still off (USB port gone) - keep waiting
            return eventtime + 2.
        self.restart_tries += 1
        delay = min(120., 15. * (2 ** min(self.restart_tries - 1, 3)))
        self.next_restart = eventtime + delay
        logging.info("touchscreen: printer board looks available again -"
                     " FIRMWARE_RESTART (try %d)", self.restart_tries)
        self.reactor.register_callback(
            lambda e: self.run('FIRMWARE_RESTART'))
        return eventtime + 2.
    def _boot_timeout(self, eventtime):
        if self.ready or self.printer.is_shutdown():
            return self.reactor.NEVER
        self.reactor.update_timer(self.watch_timer, self.reactor.NOW)
        msg = self.printer.get_state_message()[0]
        lines = [l.strip() for l in msg.split('\n') if l.strip()]
        if len(lines) > 1 and lines[0].startswith('Printer is not ready'):
            lines = lines[1:]
        detail = lines[0] if lines else ''
        try:
            self.set_text(ui.T_ERROR1, "Klipper isn't ready yet:")
            self.set_text(ui.T_ERROR2, detail[:40])
            self.show(ui.P_ERROR)
        except Exception:
            logging.exception("touchscreen: can't show not-ready page")
        # Keep the message current while we wait
        return eventtime + 5.
    def _ready(self):
        self.ready = True
        self.restart_tries = 0
        self.reactor.update_timer(self.boot_timer, self.reactor.NEVER)
        self.reactor.update_timer(self.watch_timer, self.reactor.NEVER)
        self.last_state = None
        self._load_screws()
        self.set_text(ui.T_STATUS, self.machine_name)
        for i, (label, gcode, confirm, save) in enumerate(self.options):
            self.set_text(ui.T_OPT1 + i, label if gcode else '')
        for i in range(4):
            self.set_text(ui.T_SCREW_FL + i, '')
        self.link.write_words(ui.VP_THUMB, [0, 0])
        self.request_screen_version()
        self.show(ui.P_HOME)
        self.reactor.update_timer(self.status_timer, self.reactor.NOW)
    def request_screen_version(self):
        # Ask the screen for the layout version stored in its firmware
        vp = ui.VP_SCREEN_VERSION
        self.link.send_frame(bytes([0x5A, 0xA5, 0x04, 0x83, vp >> 8,
                                    vp & 0xFF, 0x01]))
    def _shutdown(self):
        self.reactor.update_timer(self.boot_timer, self.reactor.NEVER)
        self.reactor.update_timer(self.watch_timer,
                                  self.reactor.monotonic() + 5.)
        msg = self.printer.get_state_message()[0].strip().split('\n')[0]
        first, second = msg, ''
        if ': ' in msg[:34]:
            first, second = msg.split(': ', 1)
            first += ':'
        elif len(msg) > 34:
            cut = msg.rfind(' ', 0, 34)
            cut = cut if cut > 10 else 34
            first, second = msg[:cut], msg[cut:].strip()
        self.set_text(ui.T_ERROR1, first)
        self.set_text(ui.T_ERROR2, second)
        self.show(ui.P_ERROR)
    def _load_screws(self):
        pts = []
        if self.screw_override:
            nums = [float(v) for v in re.split(r'[,\s]+',
                                               self.screw_override.strip())
                    if v]
            pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
        else:
            for i in range(1, 10):
                v = self._setting('bed_screws', 'screw%d' % i)
                if v is None:
                    break
                if isinstance(v, str):
                    v = [float(x) for x in v.split(',')]
                pts.append((float(v[0]), float(v[1])))
        if len(pts) < 4:
            pts = [(30., 30.), (190., 30.), (190., 190.), (30., 190.)]
        # Order them front-left, front-right, back-right, back-left
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        def corner(p):
            return (p[0] > cx, p[1] > cy)
        order = [(False, False), (True, False), (True, True), (False, True)]
        result = []
        for want in order:
            match = [p for p in pts if corner(p) == want]
            result.append(match[0] if match else None)
        if None in result:
            result = pts[:4]
        self.screws = result
    # ---------------------------------------------------------- status
    def _status_update(self, eventtime):
        if not self.ready or self.printer.is_shutdown():
            return self.reactor.NEVER
        try:
            self._do_status()
        except Exception:
            logging.exception("touchscreen: status update failed")
        return eventtime + STATUS_INTERVAL
    def _do_status(self):
        ext = self._status('extruder')
        bed = self._status('heater_bed')
        self.set_num(ui.N_NOZZLE, ext.get('temperature', 0))
        self.set_num(ui.N_NOZZLE_T, ext.get('target', 0))
        self.set_num(ui.N_BED, bed.get('temperature', 0))
        self.set_num(ui.N_BED_T, bed.get('target', 0))
        self.set_num(ui.N_FAN, self._status('fan').get('speed', 0.) * 100)
        if self.page in ui.FILAMENT_PAGES:
            self._filament_message(ext)
            page = self._filament_page()
            if page != self.page:
                self.show(page)
        if self.page == ui.P_PROBE:
            mp = self._status('manual_probe')
            if mp.get('is_active') and mp.get('z_position') is not None:
                self.set_num(ui.N_PROBE_Z, mp['z_position'] * 1000)
        ps = self._status('print_stats')
        state = ps.get('state', 'standby')
        if state != self.last_state:
            old, self.last_state = self.last_state, state
            self._state_changed(old, state, ps)
        if state in ('printing', 'paused'):
            self._print_progress(ps)
    def _filament_message(self, ext):
        temp, target = ext.get('temperature', 0), ext.get('target', 0)
        min_temp = self._setting('extruder', 'min_extrude_temp', 170)
        if temp >= min_temp and target >= min_temp:
            msg = 'Hot enough to load'
        elif target >= min_temp:
            msg = 'Heating...'
        else:
            msg = 'Tap Heat nozzle first'
        self.set_text(ui.T_FILAMENT_MSG, msg)
    def _print_progress(self, ps):
        vsd = self._status('virtual_sdcard')
        progress = vsd.get('progress', 0.)
        self.set_num(ui.N_PROGRESS, int(progress * 100))
        elapsed = ps.get('print_duration', 0.)
        est = None
        name = ps.get('filename') or ''
        meta = self.meta_cache.get(name)
        if meta and meta[0]:
            est = meta[0]
        if est and elapsed > 0:
            remain = max(0., est - elapsed)
            if progress > 0.05:
                # Blend in the file-position estimate as the print goes on
                by_pos = elapsed / progress - elapsed
                remain = remain * (1 - progress) + by_pos * progress
        elif progress >= 0.02:
            remain = elapsed / progress - elapsed
        else:
            remain = None
        self.set_text(ui.T_REMAIN, fmt_duration(remain) if remain is not None
                      else '--')
        info = ps.get('info', {}) or {}
        line = 'Elapsed ' + fmt_duration(elapsed)
        if info.get('current_layer') and info.get('total_layer'):
            line += '  -  Layer %d / %d' % (info['current_layer'],
                                            info['total_layer'])
        self.set_text(ui.T_ELAPSED, line)
    def _state_changed(self, old, new, ps):
        if new == 'printing':
            name = ps.get('filename') or ''
            self.set_text(ui.T_FILENAME, self._display_name(name))
            if old != 'paused':
                self._prepare_print_info(name)
            if self.page in (ui.P_HOME, ui.P_PAUSED, ui.P_FILE, ui.P_FILES,
                             ui.P_BUSY, ui.P_BOOT):
                self.show(ui.P_PRINTING)
        elif new == 'paused':
            if self.page in (ui.P_PRINTING, ui.P_HOME, ui.P_BUSY):
                self.show(ui.P_PAUSED)
        elif new == 'complete' and old in ('printing', 'paused'):
            name = ps.get('filename') or ''
            def again():
                self.selected = name
                self._start_print()
            self.dialog('Print finished', self._display_name(name),
                        'Took ' + fmt_duration(ps.get('print_duration', 0)),
                        'Print again', 'Done', again, self.home_page)
        elif new in ('cancelled', 'error', 'standby') and old in (
                'printing', 'paused'):
            if new == 'error':
                self.dialog('Print failed', ps.get('message', '')[:34], '',
                            '', 'OK', None, self.home_page)
            elif self.page in (ui.P_PRINTING, ui.P_PAUSED, ui.P_BUSY):
                self.show(ui.P_HOME)
    def _display_name(self, name):
        base = os.path.basename(name)
        for ext in GCODE_EXTENSIONS:
            if base.lower().endswith(ext):
                base = base[:-len(ext)]
                break
        return base if len(base) <= 34 else base[:32] + '..'
    # ---------------------------------------------------------- files
    def _sd_path(self, name):
        vsd = self._lookup('virtual_sdcard')
        if vsd is None:
            return None
        return os.path.join(vsd.sdcard_dirname, name)
    def _metadata(self, name):
        if name not in self.meta_cache:
            path = self._sd_path(name)
            self.meta_cache[name] = read_metadata(path) if path else (
                None, '', [])
        return self.meta_cache[name]
    def _prepare_print_info(self, name):
        def load():
            return self._metadata(name)[2]
        self._send_thumbnail(name, load, ui.P_PRINTING)
    def _send_thumbnail(self, name, thumbs, page=None):
        # `thumbs` is a list or a callable returning one. The file read and
        # Pillow work are slow on a Pi Zero (hundreds of ms); stalling the
        # reactor that long makes the MCU shut down with "Timer too close".
        # So the conversion runs in a worker thread and only the UART writes
        # happen back on the reactor thread.
        graphics = self.monospace and self.dwin_thumbnail == 'graphics'
        if graphics:
            page = page or ui.P_FILE
            vp = (ui.VP_THUMB_GFX_FILE if page == ui.P_FILE
                  else ui.VP_THUMB_GFX_PRINT)
            key = (name, vp)
        else:
            key = name
        if self.thumb_for == key:
            return
        self.thumb_for = key
        if graphics:
            # Draw nothing while the new rectangles are being prepared
            self.link.write_words(vp, [0xFF00, 0])
            origin = self.thumb_origins[
                ui.P_FILE if page == ui.P_FILE else ui.P_PRINTING]
        def worker():
            try:
                t = thumbs() if callable(thumbs) else thumbs
                if graphics:
                    finish = self._convert_graphics(name, t, vp, origin)
                else:
                    finish = self._convert_jpeg(name, t)
            except Exception:
                logging.exception("touchscreen: thumbnail conversion failed")
                finish = None
            def done(eventtime):
                if finish is not None and self.thumb_for == key:
                    finish()
            self.reactor.register_async_callback(done)
        threading.Thread(target=worker, daemon=True).start()
    def _convert_jpeg(self, name, thumbs):
        jpeg, reason = thumbnail_jpeg_reason(thumbs, ui.THUMB_SIZE, ui.PANEL)
        def finish():
            self.thumb_reason = reason
            logging.info("touchscreen: thumbnail for %s: %s", name, reason)
            if not jpeg:
                self.link.write_words(ui.VP_THUMB, [0, 0])
                return
            # Hide the old picture first, otherwise the screen keeps
            # redrawing it from half-overwritten data while the new one
            # arrives
            self.link.write_words(ui.VP_THUMB, [0, 0])
            data = jpeg + (b'\x00' if len(jpeg) % 2 else b'')
            for off in range(0, len(data), THUMB_CHUNK):
                self.link.write_raw(ui.VP_THUMB + 2 + off // 2,
                                    data[off:off + THUMB_CHUNK])
            self.link.write_words(ui.VP_THUMB, [0x5AA5, len(jpeg)])
        return finish
    def _convert_graphics(self, name, thumbs, vp, origin):
        img, info = thumbnail_image(thumbs, ui.THUMB_SIZE, ui.PANEL)
        if img is None:
            def finish_none():
                self.thumb_reason = info
                logging.info("touchscreen: thumbnail for %s: %s", name, info)
            return finish_none
        rects, cell = thumbnail_rects(img, origin, ui.PANEL,
                                      ui.THUMB_GFX_MAX_RECTS)
        words = []
        for x0, y0, x1, y1, color in rects:
            words += [x0, y0, x1, y1, color]
        words.append(0xFF00)
        data = b''.join(bytes([(w >> 8) & 0xFF, w & 0xFF]) for w in words)
        def finish():
            for off in range(0, len(data), THUMB_CHUNK):
                self.link.write_raw(vp + 2 + off // 2,
                                    data[off:off + THUMB_CHUNK])
            # Command 0x0004 = filled rectangles, then how many
            self.link.write_words(vp, [0x0004, len(rects)])
            self.thumb_reason = ("drew %s thumbnail as %d rectangles (%d px"
                                 " blocks)" % (info, len(rects), cell))
            logging.info("touchscreen: thumbnail for %s: %s", name,
                         self.thumb_reason)
        return finish
    def _scan_files(self):
        vsd = self._lookup('virtual_sdcard')
        files = []
        if vsd is not None:
            try:
                for name, size in vsd.get_file_list(check_subdirs=True):
                    if not name.lower().endswith(GCODE_EXTENSIONS):
                        continue
                    try:
                        mtime = os.path.getmtime(os.path.join(
                            vsd.sdcard_dirname, name))
                    except OSError:
                        mtime = 0.
                    files.append((mtime, name))
            except Exception:
                logging.exception("touchscreen: can't list files")
        files.sort(reverse=True)
        self.files = [n for m, n in files]
    def _show_files(self):
        pages = max(1, (len(self.files) + FILES_PER_PAGE - 1)
                    // FILES_PER_PAGE)
        self.file_page = max(0, min(self.file_page, pages - 1))
        start = self.file_page * FILES_PER_PAGE
        for i in range(FILES_PER_PAGE):
            idx = start + i
            self.set_text(ui.T_FILE1 + i, self._display_name(
                self.files[idx]) if idx < len(self.files) else '')
        self.set_text(ui.T_FILE_PAGE, '%d / %d' % (self.file_page + 1, pages)
                      if self.files else 'no files')
        self.show(ui.P_FILES)
    def _show_file(self, idx):
        if idx >= len(self.files):
            return
        self.selected = self.files[idx]
        est, filament, thumbs = self._metadata(self.selected)
        self.set_text(ui.T_FILENAME, self._display_name(self.selected))
        info = []
        if est:
            info.append('Est. ' + fmt_duration(est))
        if filament:
            info.append(filament + ' filament')
        self.set_text(ui.T_FILE_INFO, '  -  '.join(info))
        self.show(ui.P_FILE)
        self._send_thumbnail(self.selected, thumbs, ui.P_FILE)
    # ---------------------------------------------------------- keys
    def _on_key(self, addr, words):
        if addr == ui.VP_SCREEN_VERSION:
            self.screen_version = words[0]
            logging.info("touchscreen: screen firmware layout version %d",
                         self.screen_version)
            return
        if addr != ui.VP_KEY:
            return
        if not self.ready:
            # Only the Restart button works before Klipper is ready
            if words[0] == ui.K_RESTART:
                logging.info("touchscreen: restart requested from screen")
                self.reactor.register_callback(
                    lambda e: self.run('FIRMWARE_RESTART'))
            return
        if self.busy:
            logging.info("touchscreen: busy, ignoring key %d", words[0])
            return
        self.key_queue.append(words[0])
        if not self.worker_running:
            self.worker_running = True
            self.reactor.register_callback(self._key_worker)
    def _key_worker(self, eventtime):
        try:
            while self.key_queue:
                key = self.key_queue.popleft()
                logging.info("touchscreen: key %d on page %d", key, self.page)
                try:
                    self._handle_key(key)
                except self.printer.command_error as e:
                    msg = str(e).split('\n')[0]
                    self.gcode.respond_info("Touchscreen: " + msg)
                    self.dialog('Error', msg[:34], msg[34:68], '', 'OK',
                                None, self.home_page)
                except Exception:
                    logging.exception("touchscreen: key %d failed", key)
                    self.home_page()
        finally:
            self.busy = False
            self.worker_running = False
    def _handle_key(self, key):
        K = ui
        page = self.page
        # Navigation
        if key == K.K_BACK:
            if page == K.P_FILE:
                self._show_files()
            elif page in K.CAL_PAGES():
                self._leave_level()
            else:
                self.home_page()
        elif key == K.K_FILES:
            self._scan_files()
            self.file_page = 0
            self._show_files()
        elif key == K.K_FILE_UP:
            self.file_page -= 1
            self._show_files()
        elif key == K.K_FILE_DOWN:
            self.file_page += 1
            self._show_files()
        elif K.K_FILE1 <= key <= K.K_FILE5:
            self._show_file(self.file_page * FILES_PER_PAGE + key - K.K_FILE1)
        elif key == K.K_PRINT:
            self._start_print()
        elif key == K.K_TEMPS:
            self.show(K.P_TEMPS)
        elif key == K.K_OPTIONS:
            self.show(K.P_OPTIONS)
        elif key == K.K_FILAMENT:
            self._filament_button()
        elif key == K.K_HOME:
            self.slow('Homing...', 'G28')
        elif key == K.K_FAN_TOGGLE:
            on = self._status('fan').get('speed', 0.) > 0
            self.run('M106 S0' if on else 'M106 S255')
        # Print control
        elif key == K.K_PAUSE:
            self._pause()
        elif key == K.K_RESUME:
            self._resume()
        elif key == K.K_CANCEL:
            self.dialog('Cancel print?', 'The print will stop and',
                        'the heaters turn off.', 'No', 'Yes',
                        self.home_page, self._cancel)
        # Temperatures
        elif key in (K.K_NOZ_M10, K.K_NOZ_M1, K.K_NOZ_P1, K.K_NOZ_P10):
            delta = {K.K_NOZ_M10: -10, K.K_NOZ_M1: -1, K.K_NOZ_P1: 1,
                     K.K_NOZ_P10: 10}[key]
            target = self._status('extruder').get('target', 0)
            if target == 0 and delta > 0:
                target = self.presets[K.K_PRE_PLA][0] - delta
            self._set_temp('extruder', max(0, target + delta))
        elif key in (K.K_BED_M5, K.K_BED_P5):
            target = self._status('heater_bed').get('target', 0)
            if target == 0 and key == K.K_BED_P5:
                target = self.presets[K.K_PRE_PLA][1] - 5
            self._set_temp('heater_bed', max(0, target + (
                5 if key == K.K_BED_P5 else -5)))
        elif key in self.presets:
            hotend, bed = self.presets[key]
            self._set_temp('extruder', hotend)
            self._set_temp('heater_bed', bed)
        elif key == K.K_COOL:
            if self._printing():
                self.dialog('Cool down?', 'This turns the heaters off',
                            'during the print.', 'No', 'Yes',
                            lambda: self.show(K.P_TEMPS), self._cool)
            else:
                self._cool()
        # Filament
        elif key == K.K_HEAT:
            target = max(self.filament_temp,
                         self._status('extruder').get('target', 0))
            self._set_temp('extruder', target)
            if self.page in ui.FILAMENT_PAGES:
                self.show(self._filament_page())
        elif key == K.K_NOZZLE_OFF:
            self._set_temp('extruder', 0)
            if self.page in ui.FILAMENT_PAGES:
                self.show(self._filament_page())
        elif key == K.K_LOAD:
            self._extrude(self.load_length, 'Loading...')
        elif key == K.K_UNLOAD:
            self._extrude(-self.unload_length, 'Unloading...',
                          tip=self.purge_length)
        elif key == K.K_PURGE:
            self._extrude(self.purge_length, 'Purging...')
        # Options
        elif K.K_OPT1 <= key <= K.K_OPT8:
            self._option(key - K.K_OPT1)
        # Level & probe
        elif key in (K.K_SCREW_FL, K.K_SCREW_FR, K.K_SCREW_BR, K.K_SCREW_BL):
            self._goto_screw([K.K_SCREW_FL, K.K_SCREW_FR, K.K_SCREW_BR,
                              K.K_SCREW_BL].index(key))
        elif key == K.K_NEXT_SCREW:
            nxt = 0 if self.screw_index is None else (self.screw_index + 1) % 4
            self._goto_screw(nxt)
        elif key == K.K_CAL_DONE:
            if self.screw_index is not None:
                self.screws_done.add(self.screw_index)
                self.set_text(ui.T_SCREW_FL + self.screw_index, 'OK')
            self._leave_level()
        elif key == K.K_CAL_PROBE:
            self._start_probe_calibrate()
        elif key in (K.K_Z_M1, K.K_Z_M01, K.K_Z_M0025, K.K_Z_P0025,
                     K.K_Z_P01, K.K_Z_P1):
            delta = {K.K_Z_M1: -1., K.K_Z_M01: -.1, K.K_Z_M0025: -.025,
                     K.K_Z_P0025: .025, K.K_Z_P01: .1, K.K_Z_P1: 1.}[key]
            if self._status('manual_probe').get('is_active'):
                self.run('TESTZ Z=%.3f' % delta)
                self._update_probe_z()
        elif key == K.K_ACCEPT:
            self._accept_probe()
        elif key == K.K_ABORT:
            if self._status('manual_probe').get('is_active'):
                self.run('ABORT')
            self.show(K.P_CAL)
        # Dialog / error
        elif key in (K.K_DLG_LEFT, K.K_DLG_RIGHT):
            action = self.dialog_actions[0 if key == K.K_DLG_LEFT else 1]
            self.dialog_actions = (None, None)
            if action is not None:
                action()
        elif key == K.K_RESTART:
            self.reactor.register_callback(
                lambda e: self.run('FIRMWARE_RESTART'))
    # ---------------------------------------------------------- actions
    def _set_temp(self, heater, target):
        target = int(max(0, target))
        if heater == 'extruder':
            self.run('M104 S%d' % target)
            self.set_num(ui.N_NOZZLE_T, target)
        else:
            self.run('M140 S%d' % target)
            self.set_num(ui.N_BED_T, target)
    def _cool(self):
        self.run('TURN_OFF_HEATERS')
        self.set_num(ui.N_NOZZLE_T, 0)
        self.set_num(ui.N_BED_T, 0)
        self.show(ui.P_TEMPS)
    def _start_print(self):
        if not self.selected or self._printing():
            self.home_page()
            return
        name = self.selected
        self.set_text(ui.T_FILENAME, self._display_name(name))
        self.set_text(ui.T_REMAIN, '--')
        self.set_text(ui.T_ELAPSED, 'Starting...')
        self.set_num(ui.N_PROGRESS, 0)
        self.show(ui.P_PRINTING)
        self.run('SDCARD_PRINT_FILE FILENAME="%s"' % name.replace('"', ''))
    def _pause(self):
        if self._state() != 'printing':
            self.home_page()
            return
        self.slow('Pausing...', self.pause_gcode)
        self.show(ui.P_PAUSED)
    def _resume(self):
        if self._state() != 'paused':
            self.home_page()
            return
        self.slow('Resuming...', self.resume_gcode)
        self.show(ui.P_PRINTING)
    def _cancel(self):
        # Klipper won't run anything while M109/M190 waits, so let those
        # waits finish early while the cancel is pending.
        released = []
        pheaters = self._lookup('heaters')
        if pheaters is not None:
            for name in ('extruder', 'heater_bed'):
                try:
                    heater = pheaters.lookup_heater(name)
                except Exception:
                    continue
                heater.check_busy = (lambda eventtime: False)
                released.append(heater)
        try:
            self.slow('Cancelling...', self.cancel_gcode)
        finally:
            for heater in released:
                try:
                    del heater.check_busy
                except AttributeError:
                    pass
        self.show(ui.P_HOME)
    def _filament_button(self):
        state = self._state()
        if state == 'printing':
            def change():
                self._pause()
                self.show(self._filament_page())
            self.dialog('Change filament?', 'The print will pause and',
                        'park the nozzle.', 'No', 'Pause',
                        lambda: self.show(ui.P_PRINTING), change)
            return
        if state == 'paused':
            target = self._status('extruder').get('target', 0)
            if target < self.filament_temp - 30:
                self._set_temp('extruder', self.filament_temp)
        self.show(self._filament_page())
    def _filament_page(self):
        """Filament page variant: Heat or Cool down, Resume or Done."""
        if self.screen_version < 3:
            return ui.P_FILAMENT
        hot = self._status('extruder').get('target', 0) > 0
        paused = self._state() == 'paused'
        if paused:
            return ui.P_FILAMENT_PAUSED_HOT if hot else ui.P_FILAMENT_PAUSED
        return ui.P_FILAMENT_HOT if hot else ui.P_FILAMENT
    def _extrude(self, length, message, tip=0.):
        if self._state() == 'printing':
            return
        ext = self._status('extruder')
        min_temp = self._setting('extruder', 'min_extrude_temp', 170)
        target = ext.get('target', 0)
        if target < min_temp:
            target = self.filament_temp
            self._set_temp('extruder', target)
        back = self.page
        self.busy = True
        try:
            if ext.get('temperature', 0) < target - 5:
                self.busy_page('Heating to %d C...' % target)
                self.run('TEMPERATURE_WAIT SENSOR=extruder MINIMUM=%d'
                         % (target - 5))
            self.busy_page(message)
            moves = ''
            if tip:
                moves += 'G1 E%.1f F%d\n' % (tip, self.filament_speed)
            moves += 'G1 E%.1f F%d' % (
                length, self.filament_speed if length > 0
                else self.filament_speed * 4)
            self.run('SAVE_GCODE_STATE NAME=__touchscreen\nM83\n' + moves +
                     '\nRESTORE_GCODE_STATE NAME=__touchscreen')
        finally:
            self.busy = False
        self.show(self._filament_page() if back in ui.FILAMENT_PAGES
                  else back)
    def _option(self, index):
        label, gcode, confirm, save = self.options[index]
        if not gcode:
            return
        if gcode == '__level__':
            self._enter_level()
            return
        if gcode == '__nozzle_change__':
            self.dialog('Nozzle change', 'Heats to %d C and raises' %
                        self.nozzle_change_temp, 'the head for a swap.',
                        'Cancel', 'Start', lambda: self.show(ui.P_OPTIONS),
                        self._nozzle_change)
            return
        if self._printing() and gcode.upper() not in ('M84',):
            self.dialog('Printer busy', 'Not available while', 'printing.',
                        '', 'OK', None, self.home_page)
            return
        def run_it():
            if gcode.upper().startswith('FIRMWARE_RESTART'):
                self.reactor.register_callback(lambda e: self.run(gcode))
                return
            self.slow(label + '...', gcode)
            if save:
                self.dialog('Save config?', 'Saves the result and',
                            'restarts Klipper.', 'Later', 'Save',
                            lambda: self.show(ui.P_OPTIONS),
                            lambda: self._save_config())
            else:
                self.show(ui.P_OPTIONS)
        if confirm:
            self.dialog(label + '?', '', '', 'Cancel', 'Run',
                        lambda: self.show(ui.P_OPTIONS), run_it)
        else:
            run_it()
    def _save_config(self):
        self.busy_page('Saving, Klipper restarts...')
        self.reactor.register_callback(lambda e: self.run('SAVE_CONFIG'))
    def _nozzle_change(self):
        th = self._status('toolhead')
        mn, mx = th.get('axis_minimum'), th.get('axis_maximum')
        x = (mn[0] + mx[0]) / 2. if mn else 117.
        y = max(mn[1], 0) + 10 if mn else 10.
        z_max = mx[2] if mx else 250.
        script = ''
        if not self._homed():
            script += 'G28\n'
        script += ('SAVE_GCODE_STATE NAME=__touchscreen\nG90\n'
                   'G1 Z%.1f F600\nG1 X%.1f Y%.1f F6000\n'
                   'RESTORE_GCODE_STATE NAME=__touchscreen\n'
                   'M109 S%d' % (min(z_max - 5, self.nozzle_change_lift),
                                 x, y, self.nozzle_change_temp))
        self.slow('Heating to %d C...' % self.nozzle_change_temp, script)
        self.dialog('Swap the nozzle', 'Nozzle is at %d C - use a' %
                    self.nozzle_change_temp, 'wrench and take care.',
                    'Keep hot', 'Done', lambda: self._nozzle_change_wait(),
                    self._nozzle_change_done)
    def _nozzle_change_wait(self):
        self.dialog('Swap the nozzle', 'Tap Done when the new',
                    'nozzle is tight.', '', 'Done', None,
                    self._nozzle_change_done)
    def _nozzle_change_done(self):
        self.run('M104 S0')
        self.dialog('Nozzle changed', 'Check the Z offset now?', '',
                    'Later', 'Level', self.home_page, self._enter_level)
    # ---------------------------------------------------------- level
    def _enter_level(self):
        if self._printing():
            self.dialog('Printer busy', 'Not available while', 'printing.',
                        '', 'OK', None, self.home_page)
            return
        self.screw_index = None
        self.screws_done = set()
        for i in range(4):
            self.set_text(ui.T_SCREW_FL + i, '')
        self.show(ui.P_CAL)
    def _leave_level(self):
        if self._status('manual_probe').get('is_active'):
            self.run('ABORT')
        self.screw_index = None
        self.show(ui.P_OPTIONS)
    def _goto_screw(self, index):
        if self.screw_index is not None and self.screw_index != index:
            self.screws_done.add(self.screw_index)
            self.set_text(ui.T_SCREW_FL + self.screw_index, 'OK')
        if self._status('manual_probe').get('is_active'):
            self.run('ABORT')
        x, y = self.screws[index]
        script = ''
        if not self._homed():
            script += 'G28\n'
        script += ('SAVE_GCODE_STATE NAME=__touchscreen\nG90\n'
                   'G1 Z5 F600\nG1 X%.1f Y%.1f F6000\nG1 Z0 F300\n'
                   'RESTORE_GCODE_STATE NAME=__touchscreen' % (x, y))
        self.screw_index = index
        self.slow('Moving to screw...', script)
        self.show([ui.P_CAL_FL, ui.P_CAL_FR, ui.P_CAL_BR,
                   ui.P_CAL_BL][index])
    def _start_probe_calibrate(self):
        if self.screw_index is not None:
            self.screws_done.add(self.screw_index)
            self.set_text(ui.T_SCREW_FL + self.screw_index, 'OK')
            self.screw_index = None
        if self._status('manual_probe').get('is_active'):
            self.show(ui.P_PROBE)
            return
        th = self._status('toolhead')
        mn, mx = th.get('axis_minimum'), th.get('axis_maximum')
        cx = (max(mn[0], 0) + mx[0]) / 2. if mn else 117.
        cy = (max(mn[1], 0) + mx[1]) / 2. if mn else 112.
        ox = oy = 0.
        probe = self._lookup('probe')
        if probe is not None and hasattr(probe, 'get_offsets'):
            try:
                ox, oy = probe.get_offsets()[:2]
            except Exception:
                pass
        script = ''
        if not self._homed():
            script += 'G28\n'
        script += ('SAVE_GCODE_STATE NAME=__touchscreen\nG90\nG1 Z10 F600\n'
                   'G1 X%.1f Y%.1f F6000\n'
                   'RESTORE_GCODE_STATE NAME=__touchscreen\nPROBE_CALIBRATE'
                   % (cx - ox, cy - oy))
        self.set_text(ui.T_PROBE_HINT, 'Lower until paper drags')
        self.slow('Probing...', script)
        self._update_probe_z()
        self.show(ui.P_PROBE)
    def _update_probe_z(self):
        mp = self._status('manual_probe')
        if mp.get('z_position') is not None:
            self.set_num(ui.N_PROBE_Z, mp['z_position'] * 1000)
    def _accept_probe(self):
        if not self._status('manual_probe').get('is_active'):
            self.show(ui.P_CAL)
            return
        self.run('ACCEPT')
        self.dialog('Z offset set', 'Save it to printer.cfg?',
                    'Klipper will restart.', 'Later', 'Save',
                    lambda: self.show(ui.P_CAL), self._save_config)
    # ---------------------------------------------------------- commands
    def cmd_TOUCHSCREEN_PAGE(self, gcmd):
        self.show(gcmd.get_int('PAGE', minval=0, maxval=255))
    def cmd_TOUCHSCREEN_REFRESH(self, gcmd):
        page = self.page
        self.thumb_for = None
        self._ready()
        if page not in (ui.P_BOOT, ui.P_HOME):
            self.home_page()
        gcmd.respond_info("Touchscreen refreshed")
    def cmd_TOUCHSCREEN_DEBUG(self, gcmd):
        self.link.debug = gcmd.get_int('ENABLE', 1) != 0
        gcmd.respond_info("Touchscreen traffic logging %s" % (
            "on" if self.link.debug else "off"))
    def cmd_TOUCHSCREEN_THUMBNAIL_TEST(self, gcmd):
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            raise gcmd.error("Python Pillow is not installed for Klipper -"
                             " run install.sh again")
        size = ui.THUMB_SIZE
        img = Image.new('RGB', (size, size), ui.PANEL)
        d = ImageDraw.Draw(img)
        for i in range(0, size, 20):
            d.line((i, 0, i, size), fill=(60, 60, 66))
            d.line((0, i, size, i), fill=(60, 60, 66))
        d.ellipse((40, 40, size - 40, size - 40), fill=ui.RED)
        d.rectangle((size // 2 - 50, size // 2 - 12, size // 2 + 50,
                     size // 2 + 12), fill=ui.TEXT)
        buf = io.BytesIO()
        img.save(buf, 'PNG')
        self.thumb_for = None
        self.selected = None
        self.set_text(ui.T_FILENAME, 'Thumbnail test')
        self.set_text(ui.T_FILE_INFO, 'A red circle should show above')
        self.show(ui.P_FILE)
        self._send_thumbnail('__test__', [(size, size, 'PNG',
                                           buf.getvalue())])
        gcmd.respond_info("Sent a test picture to the screen's file page.")
    def cmd_TOUCHSCREEN_THUMBNAIL_INFO(self, gcmd):
        name = gcmd.get('FILE', None)
        if name is None:
            name = (self._status('print_stats').get('filename')
                    or self.selected)
            if not name:
                self._scan_files()
                name = self.files[0] if self.files else None
        if not name:
            raise gcmd.error("No G-code files found")
        path = self._sd_path(name)
        if path is None or not os.path.exists(path):
            raise gcmd.error("Can't find %s" % (name,))
        est, filament, thumbs = read_metadata(path)
        lines = ["File: %s" % (name,)]
        if thumbs:
            lines.append("Thumbnails: " + ", ".join(
                "%dx%d %s" % (w, h, fmt) for w, h, fmt, d in thumbs))
        else:
            lines.append("Thumbnails: none found in the file or .thumbs")
        jpeg, reason = thumbnail_jpeg_reason(thumbs, ui.THUMB_SIZE, ui.PANEL)
        lines.append("Result: " + reason)
        gcmd.respond_info("\n".join(lines))
    def cmd_TOUCHSCREEN_MESSAGE(self, gcmd):
        title = gcmd.get('TITLE', 'Message')
        msg = gcmd.get('MSG', '')
        self.dialog(title, msg[:34], msg[34:68], '', 'OK', None,
                    self.home_page)
