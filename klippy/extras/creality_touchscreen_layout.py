# Page layout for the Klipper-style touchscreen UI (480x800 portrait).
# Shared by the screen firmware builder (screen/build_screen.py) and the
# Klipper plugin, so both agree on pages, addresses and button codes.
#
# Each page is a list of elements. Static parts (panels, labels, icons)
# are baked into the page background image. Dynamic parts become DGUS
# display variables the Klipper plugin writes to, and buttons become
# touch areas that return a key code on VP_KEY.

W, H = 480, 800

# Colours (Mainsail-like dark theme with Klipper red)
BG = (18, 18, 20)
PANEL = (30, 31, 34)
PANEL_HI = (42, 43, 47)
LINE = (52, 54, 58)
TEXT = (235, 235, 235)
DIM = (150, 152, 158)
RED = (196, 43, 51)          # Klipper red
RED_DARK = (120, 28, 33)
BLUE = (33, 150, 243)        # Mainsail blue
ORANGE = (255, 152, 0)
GREEN = (76, 175, 80)

# Memory map on the screen (word addresses)
VP_KEY = 0x5000              # every button writes its code here
VP_NUM = 0x5100              # numbers (2 words each)
VP_TEXT = 0x5200             # text fields (32 words / 64 chars each)
TEXT_WORDS = 0x20
VP_THUMB = 0xB000            # JPEG thumbnail buffer
# DWIN screens can't decode JPEG thumbnails, so there the thumbnail is
# drawn as filled rectangles ("basic graphics"). Coordinates are absolute,
# so the printing pages and the file page each have their own buffer.
VP_THUMB_GFX_PRINT = 0x6000
VP_THUMB_GFX_FILE = 0x8000
THUMB_GFX_MAX_RECTS = 1600   # 5 words each, must fit below the next buffer
# Version of the screen firmware layout, stored in the screen's start-up
# variable file so the plugin can ask which pages the screen has.
VP_SCREEN_VERSION = 0x5F00
SCREEN_VERSION = 3           # 2: adds P_NOTICE (one-button message)
                             # 3: filament page variants (hot / paused)
THUMB_SIZE = 280

# Page numbers
P_BOOT, P_HOME, P_PRINTING, P_PAUSED, P_FILES, P_FILE, P_TEMPS, \
    P_FILAMENT, P_OPTIONS, P_PROBE, P_DIALOG, P_BUSY, P_ERROR, \
    P_CAL, P_CAL_FL, P_CAL_FR, P_CAL_BR, P_CAL_BL, P_NOTICE, \
    P_FILAMENT_HOT, P_FILAMENT_PAUSED, P_FILAMENT_PAUSED_HOT = range(22)
# P_FILAMENT: nozzle off, no paused print (screen version 3+). With
# screen version 2 it is the old page with Heat + Resume print.
# P_PROBE is the calibrate page with the centre (probe) point active

# Number fields
N_NOZZLE, N_NOZZLE_T, N_BED, N_BED_T, N_PROGRESS, N_PROBE_Z, \
    N_FAN, N_SPEED, N_ZOFF = range(9)

def num(i):
    return VP_NUM + 2 * i

# Text fields
(T_STATUS, T_FILENAME, T_REMAIN, T_ELAPSED, T_LAYER, T_FILE1, T_FILE2,
 T_FILE3, T_FILE4, T_FILE5, T_FILE_PAGE, T_DLG_TITLE, T_DLG_MSG1,
 T_DLG_MSG2, T_DLG_LEFT, T_DLG_RIGHT, T_BUSY, T_ERROR1, T_ERROR2,
 T_OPT1, T_OPT2, T_OPT3, T_OPT4, T_OPT5, T_OPT6, T_OPT7, T_OPT8,
 T_FILE_INFO, T_PROBE_HINT, T_FILAMENT_MSG, T_SCREW_FL, T_SCREW_FR,
 T_SCREW_BR, T_SCREW_BL) = range(34)

def text(i):
    return VP_TEXT + TEXT_WORDS * i

# Button codes
(K_FILES, K_TEMPS, K_FILAMENT, K_OPTIONS, K_BACK, K_PAUSE, K_RESUME,
 K_CANCEL, K_FILE_UP, K_FILE_DOWN, K_FILE1, K_FILE2, K_FILE3, K_FILE4,
 K_FILE5, K_PRINT, K_NOZ_M10, K_NOZ_M1, K_NOZ_P1, K_NOZ_P10, K_BED_M5,
 K_BED_P5, K_PRE_PLA, K_PRE_PETG, K_PRE_ABS, K_COOL, K_LOAD, K_UNLOAD,
 K_PURGE, K_HEAT, K_OPT1, K_OPT2, K_OPT3, K_OPT4, K_OPT5, K_OPT6,
 K_OPT7, K_OPT8, K_Z_M1, K_Z_M01, K_Z_M0025, K_Z_P0025, K_Z_P01, K_Z_P1,
 K_ACCEPT, K_ABORT, K_DLG_LEFT, K_DLG_RIGHT, K_RESTART, K_HOME,
 K_FAN_TOGGLE, K_SCREW_FL, K_SCREW_FR, K_SCREW_BR, K_SCREW_BL,
 K_CAL_PROBE, K_NEXT_SCREW, K_CAL_DONE, K_NOZZLE_OFF) = range(1, 60)


class Panel:
    def __init__(self, x, y, w, h, color=PANEL, r=14, outline=None):
        self.x, self.y, self.w, self.h = x, y, w, h
        self.color, self.r, self.outline = color, r, outline

class Label:
    def __init__(self, x, y, text, size=22, color=DIM, anchor='la',
                 weight='Regular'):
        self.x, self.y, self.text, self.size = x, y, text, size
        self.color, self.anchor, self.weight = color, anchor, weight

class Icon:
    def __init__(self, name, x, y, size=40, color=TEXT):
        self.name, self.x, self.y, self.size, self.color = \
            name, x, y, size, color

class Button:
    def __init__(self, key, x, y, w, h, label='', icon=None, color=PANEL_HI,
                 fg=TEXT, size=24, icon_size=40, layout='col'):
        self.key, self.x, self.y, self.w, self.h = key, x, y, w, h
        self.label, self.icon, self.color, self.fg = label, icon, color, fg
        self.size, self.icon_size, self.layout = size, icon_size, layout

class Num:
    """Integer shown by the screen. decimals > 0 shows value/10^d."""
    def __init__(self, vp, x, y, size=36, color=TEXT, digits=3,
                 decimals=0, align='left', sample=0, signed=False):
        self.vp, self.x, self.y, self.size, self.color = vp, x, y, size, color
        self.digits, self.decimals, self.align = digits, decimals, align
        self.sample, self.signed = sample, signed

class Text:
    def __init__(self, vp, x, y, w, h, size=22, color=TEXT, sample='',
                 chars=40, align='left'):
        self.vp, self.x, self.y, self.w, self.h = vp, x, y, w, h
        self.size, self.color, self.sample = size, color, sample
        # Centred / right-aligned text is padded with leading spaces, so
        # give those fields room for them (max 64 bytes per field)
        if align != 'left':
            chars = max(chars, 60)
        self.chars, self.align = chars, align

class Thumb:
    def __init__(self, x, y, size):
        self.x, self.y, self.size = x, y, size


def header(title, back=True):
    els = [Panel(0, 0, W, 72, PANEL, 0),
           Panel(0, 70, W, 2, RED, 0)]
    if back:
        els.append(Button(K_BACK, 0, 0, 90, 72, icon='back', color=PANEL,
                          icon_size=34))
        els.append(Label(100, 36, title, 30, TEXT, 'lm', 'Medium'))
    else:
        els.append(Icon('klipper', 20, 14, 44, RED))
        els.append(Label(78, 36, title, 30, TEXT, 'lm', 'Medium'))
    return els

def temp_strip(y):
    """Nozzle and bed temperature cards."""
    els = []
    for i, (icon, cur, tgt) in enumerate((
            ('nozzle', N_NOZZLE, N_NOZZLE_T), ('bed', N_BED, N_BED_T))):
        x = 16 + i * 232
        els += [Panel(x, y, 216, 92),
                Icon(icon, x + 14, y + 22, 46, ORANGE if i == 0 else BLUE),
                Num(num(cur), x + 72, y + 14, 40, TEXT, 3, sample=(
                    213 if i == 0 else 60)),
                Label(x + 150, y + 20, '°C', 22, DIM),
                Label(x + 74, y + 62, 'target', 18, DIM),
                Num(num(tgt), x + 134, y + 60, 22, DIM, 3, sample=(
                    215 if i == 0 else 60))]
    return els

def option_buttons():
    els = []
    for i in range(8):
        col, row = i % 2, i // 2
        x, y = 16 + col * 232, 96 + row * 120
        els.append(Button(K_OPT1 + i, x, y, 216, 104, color=PANEL_HI))
        els.append(Text(text(T_OPT1 + i), x + 12, y + 30, 192, 44, 24,
                        TEXT, ['Level & Z offset', 'Nozzle change',
                               'Bed mesh', 'Save Z offset', 'Home all',
                               'Motors off', 'Firmware restart',
                               ''][i], 18, 'center'))
    return els


PAGES = {}

PAGES[P_BOOT] = [
    Icon('klipper', 180, 260, 120, RED),
    Label(W // 2, 430, 'Klipper', 44, TEXT, 'mm', 'Medium'),
    Label(W // 2, 480, 'Starting…', 24, DIM, 'mm'),
]

PAGES[P_HOME] = header('Ready', back=False) + [
    Text(text(T_STATUS), 220, 22, 244, 30, 22, DIM, 'Ender-3 S1 Pro', 24,
         'right'),
] + temp_strip(90) + [
    Button(K_FILES, 16, 202, 448, 150, 'Print a file', 'files', RED,
           size=30, icon_size=64, layout='row'),
    Button(K_TEMPS, 16, 368, 216, 150, 'Temperature', 'thermo'),
    Button(K_FILAMENT, 248, 368, 216, 150, 'Filament', 'spool'),
    Button(K_OPTIONS, 16, 534, 216, 150, 'Options', 'gear'),
    Button(K_HOME, 248, 534, 216, 150, 'Home all', 'home'),
    Panel(16, 700, 448, 84, PANEL),
    Icon('fan', 32, 720, 44, DIM),
    Label(90, 742, 'Part fan', 22, DIM, 'lm'),
    Num(num(N_FAN), 330, 724, 34, TEXT, 3, align='right', sample=0),
    Label(400, 742, '%', 22, DIM, 'lm'),
    Button(K_FAN_TOGGLE, 16, 700, 448, 84, color=None),
]

def print_page(paused):
    els = header('Paused' if paused else 'Printing', back=False) + [
        Panel(16, 88, 448, 300, PANEL),
        Thumb(100, 98, THUMB_SIZE),
        Text(text(T_FILENAME), 16, 396, 448, 34, 26, TEXT,
             'benchy_0.2mm_PLA', 34, 'center'),
        Panel(16, 440, 448, 116, PANEL),
        Num(num(N_PROGRESS), 30, 452, 64, TEXT, 3, sample=47),
        Label(150, 486, '%', 34, DIM, 'lm'),
        Label(250, 462, 'Time left', 20, DIM, 'la'),
        Text(text(T_REMAIN), 250, 488, 200, 40, 34, TEXT, '1h 23m', 12),
        Text(text(T_ELAPSED), 30, 524, 420, 28, 20, DIM,
             'Elapsed 1h 05m  ·  Layer 42 / 120', 40),
    ] + temp_strip(568)
    if paused:
        els += [
            Button(K_RESUME, 16, 676, 140, 108, 'Resume', 'play', GREEN,
                   size=22),
            Button(K_FILAMENT, 170, 676, 140, 108, 'Filament', 'spool',
                   size=22),
            Button(K_CANCEL, 324, 676, 140, 108, 'Cancel', 'stop', RED_DARK,
                   size=22),
        ]
    else:
        els += [
            Button(K_PAUSE, 16, 676, 140, 108, 'Pause', 'pause', RED,
                   size=22),
            Button(K_FILAMENT, 170, 676, 140, 108, 'Filament', 'spool',
                   size=22),
            Button(K_TEMPS, 324, 676, 140, 108, 'Nozzle', 'thermo',
                   size=22),
        ]
    return els

PAGES[P_PRINTING] = print_page(False)
PAGES[P_PAUSED] = print_page(True)

PAGES[P_FILES] = header('Files') + [
    Text(text(T_FILE_PAGE), 300, 22, 164, 30, 22, DIM, '1 / 3', 10,
         'right'),
] + sum([[Button(K_FILE1 + i, 16, 90 + i * 112, 448, 100, color=PANEL),
          Icon('file', 32, 116 + i * 112, 44, DIM),
          Text(text(T_FILE1 + i), 92, 122 + i * 112, 360, 36, 24, TEXT,
               ['benchy_0.2mm_PLA', 'calibration_cube', 'phone_stand_v2',
                'cable_clip_x4', 'spool_holder'][i], 32)]
         for i in range(5)], []) + [
    Button(K_FILE_UP, 16, 660, 216, 124, 'Previous', 'up'),
    Button(K_FILE_DOWN, 248, 660, 216, 124, 'Next', 'down'),
]

PAGES[P_FILE] = header('Print file') + [
    Panel(16, 88, 448, 360, PANEL),
    Thumb(100, 128, THUMB_SIZE),
    Text(text(T_FILENAME), 16, 462, 448, 36, 26, TEXT, 'benchy_0.2mm_PLA',
         34, 'center'),
    Text(text(T_FILE_INFO), 16, 504, 448, 30, 22, DIM,
         'Est. 1h 52m  ·  12.4 m filament', 40, 'center'),
    Button(K_PRINT, 16, 560, 448, 120, 'Print', 'play', RED, size=32,
           icon_size=52, layout='row'),
    Button(K_BACK, 16, 696, 448, 88, 'Back', None, PANEL_HI, size=26),
]

PAGES[P_TEMPS] = header('Temperature') + [
    Panel(16, 88, 448, 300, PANEL),
    Icon('nozzle', 32, 108, 46, ORANGE),
    Label(90, 130, 'Nozzle', 26, TEXT, 'lm', 'Medium'),
    Num(num(N_NOZZLE), 260, 104, 44, TEXT, 3, align='right', sample=180),
    Label(334, 112, '/', 34, DIM),
    Num(num(N_NOZZLE_T), 356, 104, 44, ORANGE, 3, sample=215),
    Button(K_NOZ_M10, 32, 172, 96, 84, '−10', size=28),
    Button(K_NOZ_M1, 136, 172, 96, 84, '−1', size=28),
    Button(K_NOZ_P1, 248, 172, 96, 84, '+1', size=28),
    Button(K_NOZ_P10, 352, 172, 96, 84, '+10', size=28),
    Button(K_PRE_PLA, 32, 276, 128, 92, 'PLA', size=26),
    Button(K_PRE_PETG, 176, 276, 128, 92, 'PETG', size=26),
    Button(K_PRE_ABS, 320, 276, 128, 92, 'ABS', size=26),
    Panel(16, 404, 448, 200, PANEL),
    Icon('bed', 32, 424, 46, BLUE),
    Label(90, 446, 'Bed', 26, TEXT, 'lm', 'Medium'),
    Num(num(N_BED), 260, 420, 44, TEXT, 3, align='right', sample=58),
    Label(334, 428, '/', 34, DIM),
    Num(num(N_BED_T), 356, 420, 44, BLUE, 3, sample=60),
    Button(K_BED_M5, 32, 496, 200, 88, '−5', size=28),
    Button(K_BED_P5, 248, 496, 200, 88, '+5', size=28),
    Button(K_COOL, 16, 620, 448, 110, 'Cool down', 'snow', BLUE, size=30,
           icon_size=48, layout='row'),
]

def filament_page(hot, paused):
    els = header('Filament') + [
        Panel(16, 88, 448, 110, PANEL),
        Icon('nozzle', 32, 116, 50, ORANGE),
        Num(num(N_NOZZLE), 100, 108, 52, TEXT, 3, sample=212 if hot else 24),
        Label(200, 116, '/', 40, DIM),
        Num(num(N_NOZZLE_T), 226, 108, 52, ORANGE, 3,
            sample=220 if hot else 0),
        Label(330, 124, '\u00b0C', 28, DIM),
        Text(text(T_FILAMENT_MSG), 100, 166, 350, 26, 20, DIM,
             'Hot enough to load' if hot else 'Tap Heat nozzle first', 36),
    ]
    if hot:
        els.append(Button(K_NOZZLE_OFF, 16, 214, 448, 110, 'Cool down',
                          'snow', BLUE, size=28, icon_size=46, layout='row'))
    else:
        els.append(Button(K_HEAT, 16, 214, 448, 110, 'Heat nozzle', 'thermo',
                          ORANGE, size=28, icon_size=46, layout='row'))
    els += [
        Button(K_LOAD, 16, 340, 216, 150, 'Load', 'down'),
        Button(K_UNLOAD, 248, 340, 216, 150, 'Unload', 'up'),
        Button(K_PURGE, 16, 506, 448, 110, 'Purge 10 mm', 'drop', size=28,
               icon_size=40, layout='row'),
    ]
    if paused:
        els.append(Button(K_RESUME, 16, 632, 448, 152, 'Resume print', 'play',
                          GREEN, size=30, icon_size=52, layout='row'))
    else:
        els.append(Button(K_BACK, 16, 632, 448, 152, 'Done', 'check',
                          PANEL_HI, size=30, icon_size=44, layout='row'))
    return els

PAGES[P_FILAMENT] = filament_page(False, False)
PAGES[P_FILAMENT_HOT] = filament_page(True, False)
PAGES[P_FILAMENT_PAUSED] = filament_page(False, True)
PAGES[P_FILAMENT_PAUSED_HOT] = filament_page(True, True)
FILAMENT_PAGES = (P_FILAMENT, P_FILAMENT_HOT, P_FILAMENT_PAUSED,
                  P_FILAMENT_PAUSED_HOT)

PAGES[P_OPTIONS] = header('Options') + option_buttons()

# ------------------------------------------------- bed level + probe
# Bed drawn to scale (235 x 225 mm) with the four screws and the centre
BED_X, BED_Y, BED_W, BED_H = 92, 96, 296, 284
SCREWS = [  # key, text field, corner position on the drawing, label
    (K_SCREW_FL, T_SCREW_FL, (BED_X + 36, BED_Y + BED_H - 36), 'FL'),
    (K_SCREW_FR, T_SCREW_FR, (BED_X + BED_W - 36, BED_Y + BED_H - 36), 'FR'),
    (K_SCREW_BR, T_SCREW_BR, (BED_X + BED_W - 36, BED_Y + 36), 'BR'),
    (K_SCREW_BL, T_SCREW_BL, (BED_X + 36, BED_Y + 36), 'BL'),
]
CENTRE = (BED_X + BED_W // 2, BED_Y + BED_H // 2)

class Marker:
    """Screw / probe point on the bed drawing (drawn into the image)."""
    def __init__(self, x, y, active, kind='screw'):
        self.x, self.y, self.active, self.kind = x, y, active, kind

def bed_drawing(active):
    """active: None, 0-3 for a screw, or 'probe'."""
    els = [Panel(BED_X - 12, BED_Y - 12, BED_W + 24, BED_H + 24, PANEL, 16),
           Panel(BED_X, BED_Y, BED_W, BED_H, (48, 50, 55), 6),
           Label(W // 2, BED_Y + BED_H + 4, 'front', 18, DIM, 'mt'),
           Label(BED_X + BED_W // 2, BED_Y - 4, 'back', 18, DIM, 'mb')]
    for i, (key, field, (x, y), name) in enumerate(SCREWS):
        els.append(Marker(x, y, active == i))
        els.append(Button(key, x - 48, y - 48, 96, 96, color=None))
        # "OK" appears next to a screw once it has been tested
        tx = x - 26 if x < CENTRE[0] else x - 26
        ty = y + 26 if y < CENTRE[1] else y - 54
        els.append(Text(text(field), tx, ty, 52, 26, 20, GREEN,
                        'OK' if (active == 'probe' or (
                            isinstance(active, int) and i < active)) else '',
                        3,
                        'center'))
    els.append(Marker(CENTRE[0], CENTRE[1], active == 'probe', 'probe'))
    els.append(Button(K_CAL_PROBE, CENTRE[0] - 50, CENTRE[1] - 50, 100, 100,
                      color=None))
    return els

def cal_page(active):
    els = header('Level & Z offset', back=(active != 'probe')) + \
        bed_drawing(active)
    if active is None:
        els += [
            Label(W // 2, 420, '1. Tap each screw and do the paper test', 21,
                  TEXT, 'mt'),
            Label(W // 2, 452, '2. Tap the centre to set the probe Z offset',
                  21, TEXT, 'mt'),
            Button(K_SCREW_FL, 16, 520, 448, 110, 'Start at front left',
                   'play', RED, size=28, icon_size=40, layout='row'),
            Button(K_CAL_PROBE, 16, 646, 448, 110, 'Probe Z offset', 'nozzle',
                   size=28, icon_size=40, layout='row'),
        ]
    elif active == 'probe':
        els += [
            Panel(16, 404, 220, 120, PANEL),
            Label(126, 418, 'Nozzle height', 20, DIM, 'mt'),
            Num(num(N_PROBE_Z), 40, 446, 52, TEXT, 4, decimals=3,
                sample=1250),
            Text(text(T_PROBE_HINT), 250, 404, 214, 120, 20, DIM,
                 'Lower until paper drags', 24, 'center'),
            Button(K_Z_P1, 16, 538, 140, 72, '+1', size=24),
            Button(K_Z_P01, 170, 538, 140, 72, '+0.1', size=24),
            Button(K_Z_P0025, 324, 538, 140, 72, '+0.025', size=24),
            Button(K_Z_M1, 16, 620, 140, 72, '\u22121', size=24),
            Button(K_Z_M01, 170, 620, 140, 72, '\u22120.1', size=24),
            Button(K_Z_M0025, 324, 620, 140, 72, '\u22120.025', size=24),
            Button(K_ACCEPT, 16, 704, 216, 80, 'Accept', 'check', GREEN,
                   size=26, icon_size=34, layout='row'),
            Button(K_ABORT, 248, 704, 216, 80, 'Abort', 'close', RED_DARK,
                   size=26, icon_size=34, layout='row'),
        ]
    else:
        name = ['Front left', 'Front right', 'Back right', 'Back left'][active]
        els += [
            Label(W // 2, 416, name + ' screw', 30, TEXT, 'mt', 'Medium'),
            Label(W // 2, 460, 'Slide paper under the nozzle and turn', 21,
                  DIM, 'mt'),
            Label(W // 2, 488, 'the knob until it just drags', 21, DIM, 'mt'),
            Button(K_NEXT_SCREW, 16, 540, 448, 110, 'Next screw', 'play', RED,
                   size=28, icon_size=36, layout='row'),
            Button(K_CAL_PROBE, 16, 666, 216, 118, 'Probe Z', 'nozzle',
                   size=24, icon_size=36),
            Button(K_CAL_DONE, 248, 666, 216, 118, 'Done', 'check', size=24,
                   icon_size=36),
        ]
    return els

PAGES[P_CAL] = cal_page(None)
PAGES[P_CAL_FL] = cal_page(0)
PAGES[P_CAL_FR] = cal_page(1)
PAGES[P_CAL_BR] = cal_page(2)
PAGES[P_CAL_BL] = cal_page(3)
PAGES[P_PROBE] = cal_page('probe')

PAGES[P_DIALOG] = [
    Panel(24, 200, 432, 400, PANEL, 20, LINE),
    Text(text(T_DLG_TITLE), 24, 236, 432, 44, 32, TEXT, 'Cancel print?', 30,
         'center'),
    Text(text(T_DLG_MSG1), 40, 310, 400, 34, 22, DIM,
         'The print will stop and', 36, 'center'),
    Text(text(T_DLG_MSG2), 40, 346, 400, 34, 22, DIM,
         'the heaters turn off.', 36, 'center'),
    Button(K_DLG_LEFT, 48, 476, 180, 96, color=PANEL_HI),
    Text(text(T_DLG_LEFT), 48, 506, 180, 36, 26, TEXT, 'No', 14, 'center'),
    Button(K_DLG_RIGHT, 252, 476, 180, 96, color=RED),
    Text(text(T_DLG_RIGHT), 252, 506, 180, 36, 26, TEXT, 'Yes', 14,
         'center'),
]

PAGES[P_NOTICE] = [
    Panel(24, 200, 432, 400, PANEL, 20, LINE),
    Text(text(T_DLG_TITLE), 24, 236, 432, 44, 32, TEXT, 'Print finished', 30,
         'center'),
    Text(text(T_DLG_MSG1), 40, 310, 400, 34, 22, DIM,
         'benchy_0.2mm_PLA', 36, 'center'),
    Text(text(T_DLG_MSG2), 40, 346, 400, 34, 22, DIM,
         'Took 1h 52m', 36, 'center'),
    Button(K_DLG_RIGHT, 120, 476, 240, 96, color=RED),
    Text(text(T_DLG_RIGHT), 120, 506, 240, 36, 26, TEXT, 'OK', 14,
         'center'),
]

PAGES[P_BUSY] = [
    Icon('hourglass', 200, 280, 80, RED),
    Text(text(T_BUSY), 16, 400, 448, 44, 30, TEXT, 'Homing…', 34,
         'center'),
    Label(W // 2, 470, 'Please wait', 22, DIM, 'mm'),
]

PAGES[P_ERROR] = [
    Icon('warning', 190, 150, 100, RED),
    Label(W // 2, 300, 'Klipper stopped', 34, TEXT, 'mm', 'Medium'),
    Text(text(T_ERROR1), 16, 350, 448, 34, 22, DIM,
         "MCU 'mcu' shutdown:", 40, 'center'),
    Text(text(T_ERROR2), 16, 388, 448, 34, 22, DIM, 'Thermal runaway', 40,
         'center'),
    Button(K_RESTART, 16, 600, 448, 120, 'Restart', 'restart', RED, size=32,
           icon_size=50, layout='row'),
]

PAGE_NAMES = {P_BOOT: 'boot', P_HOME: 'home', P_PRINTING: 'printing',
              P_PAUSED: 'paused', P_FILES: 'files', P_FILE: 'file',
              P_TEMPS: 'temps', P_FILAMENT: 'filament',
              P_OPTIONS: 'options', P_PROBE: 'probe', P_DIALOG: 'dialog',
              P_BUSY: 'busy', P_ERROR: 'error', P_CAL: 'level',
              P_CAL_FL: 'level_fl', P_CAL_FR: 'level_fr',
              P_CAL_BR: 'level_br', P_CAL_BL: 'level_bl',
              P_NOTICE: 'notice', P_FILAMENT_HOT: 'filament_hot',
              P_FILAMENT_PAUSED: 'filament_paused',
              P_FILAMENT_PAUSED_HOT: 'filament_paused_hot'}

def CAL_PAGES():
    return (P_CAL, P_CAL_FL, P_CAL_FR, P_CAL_BR, P_CAL_BL, P_PROBE)
