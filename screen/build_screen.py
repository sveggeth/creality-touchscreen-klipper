#!/usr/bin/env python3
# Builds the touchscreen firmware from ui.py.
#
#   python3 build_screen.py OUTDIR
#
# Produces OUTDIR/DWIN_SET (DWIN panels) and OUTDIR/private (DACAI
# panels). Copy both folders to the root of the screen's micro SD card;
# each panel only reads its own folder.
import os, shutil, struct, sys, zlib
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'klippy', 'extras'))
import creality_touchscreen_layout as ui
import render
import glob, dwin_icl

ASSETS = os.path.join(HERE, 'assets')

def rgb565(c):
    r, g, b = c
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)

def font_dims(size):
    """DGUS ASCII fonts are x wide and 2x tall."""
    y = int(round(size * 1.0))
    x = max(4, y // 2)
    return x, y

# ---------------------------------------------------------------- touch
def touch_record(page, btn):
    x1, y1 = max(0, btn.x), max(0, btn.y)
    x2 = min(ui.W - 1, btn.x + btn.w - 1)
    y2 = min(ui.H - 1, btn.y + btn.h - 1)
    rec = bytearray(32)
    rec[0] = 0x0C                       # touch flags as used by Creality
    rec[1] = page
    struct.pack_into('>HHHH', rec, 2, x1, y1, x2, y2)
    rec[10:12] = b'\xff\x00'            # no page switch on the screen
    rec[12:14] = b'\xff\x00'            # no "pressed" image
    rec[14:16] = b'\xfe\x05'            # function: return key code
    rec[16] = 0xFE
    struct.pack_into('>H', rec, 17, ui.VP_KEY)
    rec[19] = 0x00
    struct.pack_into('>H', rec, 20, btn.key)
    return bytes(rec)

def build_touch():
    out = bytearray()
    for page, els in sorted(ui.PAGES.items()):
        for el in els:
            if isinstance(el, ui.Button):
                out += touch_record(page, el)
    out += b'\xff\xff'
    return bytes(out)

# ---------------------------------------------------------------- display
def num_desc(el):
    fx, fy = font_dims(el.size)
    d = bytearray(32)
    d[0], d[1] = 0x5A, 0x10
    struct.pack_into('>HH', d, 2, 0xFFFF, 0x000D)
    struct.pack_into('>HHHH', d, 6, el.vp, el.x, el.y, rgb565(el.color))
    d[14] = 0x00                        # font library 0
    d[15] = fx
    d[16] = {'left': 0, 'right': 1, 'center': 2}[el.align]
    d[17] = el.digits
    d[18] = el.decimals
    d[19] = 0x00                        # signed 16 bit integer
    return bytes(d)

def text_desc(el):
    fx, fy = font_dims(el.size)
    d = bytearray(32)
    d[0], d[1] = 0x5A, 0x11
    struct.pack_into('>HH', d, 2, 0xFFFF, 0x000D)
    # The screen draws text from the top of the box: centre it vertically
    ty = el.y + max(0, (el.h - fy) // 2)
    struct.pack_into('>HHHH', d, 6, el.vp, el.x, ty, rgb565(el.color))
    struct.pack_into('>HHHH', d, 14, el.x, ty, el.x + el.w - 1,
                     el.y + el.h - 1)
    struct.pack_into('>H', d, 22, el.chars)
    d[24], d[25] = 0x00, 0x00           # font libraries
    d[26], d[27] = fx, fy
    d[28] = 0x02                        # encoding (ASCII compatible)
    return bytes(d)

def thumb_desc(el):
    # "Icon overlay" control Creality uses for G-code previews: JPEG data
    # written to VP (header 0x5AA5, length) then data from VP + 2.
    d = bytearray(32)
    d[0], d[1] = 0x5A, 0x08
    struct.pack_into('>HH', d, 2, 0xFFFF, 0x0007)
    struct.pack_into('>HHH', d, 6, ui.VP_THUMB, el.x, el.y)
    struct.pack_into('>HH', d, 12, 0x0046, 0x001E)
    return bytes(d)

def thumb_gfx_desc(el, vp):
    # DGUS "basic graphics" control (as Creality uses for its bed mesh
    # view): draws the rectangle list stored at VP, clipped to the box.
    d = bytearray(32)
    d[0], d[1] = 0x5A, 0x21
    struct.pack_into('>HH', d, 2, 0xFFFF, 0x0008)
    struct.pack_into('>HHHHH', d, 6, vp, el.x, el.y, el.x + el.size - 1,
                     el.y + el.size - 1)
    return bytes(d)

def build_show(dwin_graphics=False):
    pages = sorted(ui.PAGES)
    maxpage = max(pages)
    header = bytearray(16)
    header[0] = 0x14
    header[1:7] = b'DGUS_2'
    header[7] = 0x10
    header[9] = maxpage
    table = bytearray(0x4000 - 16)
    descs = bytearray()
    for page in range(maxpage + 1):
        recs = []
        for el in ui.PAGES.get(page, []):
            if isinstance(el, ui.Num):
                recs.append(num_desc(el))
            elif isinstance(el, ui.Text):
                recs.append(text_desc(el))
            elif isinstance(el, ui.Thumb):
                recs.append(thumb_desc(el))
                if dwin_graphics:
                    vp = (ui.VP_THUMB_GFX_FILE if page == ui.P_FILE
                          else ui.VP_THUMB_GFX_PRINT)
                    recs.append(thumb_gfx_desc(el, vp))
        if len(recs) > 255:
            raise SystemExit("page %d has too many fields" % page)
        offset = 0x4000 + len(descs)
        struct.pack_into('>BBH', table, 4 * page, len(recs), 0, offset)
        for r in recs:
            descs += r
    end = 0x4000 + len(descs)
    for page in range(maxpage + 1, len(table) // 4):
        struct.pack_into('>BBH', table, 4 * page, 0, 0, end & 0xFFFF)
    return bytes(header + table + descs)

# ---------------------------------------------------------------- images
def zbmp(img):
    """DACAI image: 16 byte header + zlib(RGB565 LE), rotated 180."""
    img = img.convert('RGB').rotate(180)
    w, h = img.size
    raw = bytearray(w * h * 2)
    px = img.tobytes()
    for i in range(w * h):
        r, g, b = px[3 * i], px[3 * i + 1], px[3 * i + 2]
        v = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
        raw[2 * i] = v & 0xFF
        raw[2 * i + 1] = v >> 8
    head = struct.pack('<HH', w, h) + b'\xff' + bytes(11)
    return head + zlib.compress(bytes(raw), 9)

# ---------------------------------------------------------------- build
def build(outdir):
    dwin = os.path.join(outdir, 'DWIN_SET')
    priv = os.path.join(outdir, 'private')
    for d in (dwin, os.path.join(priv, 'bin'), os.path.join(priv, 'image'),
              os.path.join(priv, 'truefont')):
        os.makedirs(d, exist_ok=True)
    touch = build_touch()
    show = build_show()
    with open(os.path.join(dwin, '13TouchFile.bin'), 'wb') as f:
        f.write(touch)
    with open(os.path.join(dwin, '14ShowFile.bin'), 'wb') as f:
        f.write(build_show(dwin_graphics=True))
    # 22_Config.bin holds the screen's start-up variable values (2 bytes
    # per VP address). Store our layout version in it.
    with open(os.path.join(ASSETS, '22_Config.bin'), 'rb') as f:
        config22 = bytearray(f.read())
    struct.pack_into('>H', config22, 2 * ui.VP_SCREEN_VERSION,
                     ui.SCREEN_VERSION)
    with open(os.path.join(dwin, '22_Config.bin'), 'wb') as f:
        f.write(config22)
    shutil.copy(os.path.join(ASSETS, '0_DWIN_ASC.HZK'), dwin)
    with open(os.path.join(priv, 'bin', '13.bin'), 'wb') as f:
        f.write(touch)
    with open(os.path.join(priv, 'bin', '14.bin'), 'wb') as f:
        f.write(show)
    with open(os.path.join(priv, 'bin', '22.bin'), 'wb') as f:
        f.write(config22)
    with open(os.path.join(priv, 'config.txt'), 'w') as f:
        f.write('R1=07; 115200\nR2=6C;\nR6=40; BL ON(0x00~0x40)\n'
                'R7=06; BL OFF(0x00~0x40)\nR8=12C; TIME\n')
    shutil.copy(os.path.join(ASSETS, 'Roboto-Regular.ttf'),
                os.path.join(priv, 'truefont'))
    with open(os.path.join(priv, 'truefont', 'truefont.ini'), 'w') as f:
        f.write('[setting]\nfont0=Roboto-Regular.ttf\n')
    for page, els in sorted(ui.PAGES.items()):
        img = render.draw_page(els, preview=False)
        img.save(os.path.join(dwin, '%d_%s.jpg' % (
            page, ui.PAGE_NAMES[page])), quality=92, subsampling=0)
        with open(os.path.join(priv, 'image', '%d.zbmp' % page), 'wb') as f:
            f.write(zbmp(img))
    pics = {}
    for p in glob.glob(os.path.join(dwin, "*.jpg")):
        pid = int(os.path.basename(p).split("_")[0])
        pics[pid] = open(p, "rb").read()
    with open(os.path.join(dwin, "28_screen.icl"), "wb") as f:
        f.write(dwin_icl.make_icl(pics, ui.W, ui.H))
    shutil.copy(os.path.join(ASSETS, "T5LCFG_CRZ2.CFG"), dwin)
    return dwin, priv

if __name__ == '__main__':
    out = sys.argv[1] if len(sys.argv) > 1 else 'build'
    dwin, priv = build(out)
    print('Built', dwin, 'and', priv)
