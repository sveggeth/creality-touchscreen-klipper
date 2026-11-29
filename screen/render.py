# Draws page backgrounds (static parts) and previews (with sample data).
import math, os
from PIL import Image, ImageDraw, ImageFont
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                '..', 'klippy', 'extras'))
import creality_touchscreen_layout as ui

FONT_PATHS = [
    '/usr/share/fonts/truetype/google-fonts/ofl/roboto/Roboto[wdth,wght].ttf',
    os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets',
                 'Roboto-Regular.ttf'),
]
_fonts = {}

def font(size, weight='Regular'):
    key = (size, weight)
    if key not in _fonts:
        for path in FONT_PATHS:
            if os.path.exists(path):
                f = ImageFont.truetype(path, size)
                try:
                    f.set_variation_by_name(weight)
                except Exception:
                    pass
                _fonts[key] = f
                break
        else:
            _fonts[key] = ImageFont.load_default()
    return _fonts[key]

# ---------------------------------------------------------------- icons
def draw_icon(d, name, x, y, s, c):
    """Simple line icons drawn inside the box (x, y, s, s)."""
    lw = max(3, s // 12)
    cx, cy = x + s / 2, y + s / 2
    def L(*pts, w=lw):
        d.line(pts, fill=c, width=w, joint='curve')
    if name == 'back':
        L((x + s * .65, y + s * .2), (x + s * .3, cy), (x + s * .65, y + s * .8))
    elif name in ('up', 'down'):
        sg = -1 if name == 'up' else 1
        L((cx, cy - sg * s * .32), (cx, cy + sg * s * .32))
        L((cx - s * .28, cy + sg * s * .05), (cx, cy + sg * s * .32),
          (cx + s * .28, cy + sg * s * .05))
    elif name == 'play':
        d.polygon([(x + s * .25, y + s * .15), (x + s * .85, cy),
                   (x + s * .25, y + s * .85)], fill=c)
    elif name == 'pause':
        d.rounded_rectangle((x + s * .2, y + s * .15, x + s * .42, y + s * .85),
                            3, fill=c)
        d.rounded_rectangle((x + s * .58, y + s * .15, x + s * .8, y + s * .85),
                            3, fill=c)
    elif name == 'stop':
        d.rounded_rectangle((x + s * .2, y + s * .2, x + s * .8, y + s * .8),
                            4, fill=c)
    elif name == 'check':
        L((x + s * .15, cy), (x + s * .4, y + s * .78), (x + s * .88, y + s * .22))
    elif name == 'close':
        L((x + s * .2, y + s * .2), (x + s * .8, y + s * .8))
        L((x + s * .8, y + s * .2), (x + s * .2, y + s * .8))
    elif name == 'files' or name == 'file':
        d.rounded_rectangle((x + s * .18, y + s * .08, x + s * .82, y + s * .92),
                            s // 10, outline=c, width=lw)
        for i in range(3):
            yy = y + s * (.35 + i * .17)
            L((x + s * .32, yy), (x + s * .68, yy), w=max(2, lw - 1))
    elif name == 'thermo':
        d.rounded_rectangle((cx - s * .1, y + s * .06, cx + s * .1, y + s * .66),
                            s * .1, outline=c, width=lw)
        d.ellipse((cx - s * .2, y + s * .58, cx + s * .2, y + s * .98), fill=c)
        L((cx, y + s * .3), (cx, y + s * .7))
    elif name == 'nozzle':
        d.rectangle((x + s * .2, y + s * .05, x + s * .8, y + s * .4), fill=c)
        d.polygon([(x + s * .3, y + s * .4), (x + s * .7, y + s * .4),
                   (x + s * .56, y + s * .7), (x + s * .44, y + s * .7)], fill=c)
        for i in range(3):
            xx = x + s * (.3 + i * .2)
            d.arc((xx - s * .07, y + s * .74, xx + s * .07, y + s * .98),
                  -90, 90, fill=c, width=max(2, lw - 1))
    elif name == 'bed':
        d.rounded_rectangle((x + s * .05, y + s * .55, x + s * .95, y + s * .72),
                            3, fill=c)
        for i in range(3):
            xx = x + s * (.28 + i * .22)
            pts = [(xx + math.sin(t / 3.0) * s * .05, y + s * (.1 + t * .04))
                   for t in range(11)]
            d.line(pts, fill=c, width=max(2, lw - 1))
    elif name == 'spool':
        d.ellipse((x + s * .08, y + s * .08, x + s * .92, y + s * .92),
                  outline=c, width=lw)
        d.ellipse((cx - s * .14, cy - s * .14, cx + s * .14, cy + s * .14),
                  fill=c)
        L((x + s * .92, cy), (x + s * 1.0, y + s * .98))
    elif name == 'gear':
        r1, r2 = s * .46, s * .32
        pts = []
        for i in range(16):
            a = i * math.pi / 8
            r = r1 if i % 2 == 0 else r2
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        d.polygon(pts, fill=c)
        d.ellipse((cx - s * .14, cy - s * .14, cx + s * .14, cy + s * .14),
                  fill=ui.PANEL_HI)
    elif name == 'home':
        d.polygon([(cx, y + s * .1), (x + s * .92, y + s * .5),
                   (x + s * .08, y + s * .5)], outline=c, width=lw)
        d.rectangle((x + s * .2, y + s * .5, x + s * .8, y + s * .9),
                    outline=c, width=lw)
        d.rectangle((cx - s * .1, y + s * .62, cx + s * .1, y + s * .9), fill=c)
    elif name == 'fan':
        for i in range(3):
            a = i * 2 * math.pi / 3
            ex = cx + math.cos(a) * s * .38
            ey = cy + math.sin(a) * s * .38
            d.ellipse((min(cx, ex) - s * .08, min(cy, ey) - s * .08,
                       max(cx, ex) + s * .08, max(cy, ey) + s * .08), fill=c)
        d.ellipse((cx - s * .1, cy - s * .1, cx + s * .1, cy + s * .1),
                  fill=ui.PANEL)
    elif name == 'snow':
        for i in range(3):
            a = i * math.pi / 3
            dx, dy = math.cos(a) * s * .42, math.sin(a) * s * .42
            L((cx - dx, cy - dy), (cx + dx, cy + dy))
    elif name == 'drop':
        d.polygon([(cx, y + s * .08), (x + s * .78, y + s * .6),
                   (x + s * .22, y + s * .6)], fill=c)
        d.ellipse((x + s * .22, y + s * .4, x + s * .78, y + s * .95), fill=c)
    elif name == 'hourglass':
        d.polygon([(x + s * .2, y + s * .08), (x + s * .8, y + s * .08),
                   (cx, cy), (x + s * .8, y + s * .92),
                   (x + s * .2, y + s * .92), (cx, cy)], outline=c, width=lw)
    elif name == 'warning':
        d.polygon([(cx, y + s * .05), (x + s * .97, y + s * .92),
                   (x + s * .03, y + s * .92)], outline=c, width=lw)
        L((cx, y + s * .35), (cx, y + s * .65))
        d.ellipse((cx - lw, y + s * .74, cx + lw, y + s * .74 + 2 * lw), fill=c)
    elif name == 'restart':
        d.arc((x + s * .12, y + s * .12, x + s * .88, y + s * .88), 40, 330,
              fill=c, width=lw)
        d.polygon([(x + s * .9, y + s * .1), (x + s * .9, y + s * .42),
                   (x + s * .6, y + s * .3)], fill=c)
    elif name == 'klipper':
        # Stylised "K" mark
        d.rounded_rectangle((x, y, x + s, y + s), s // 5, fill=c)
        k = ui.BG
        L((x + s * .32, y + s * .2), (x + s * .32, y + s * .8), w=s // 8)
        L((x + s * .72, y + s * .2), (x + s * .38, y + s * .52), w=s // 8)
        L((x + s * .45, y + s * .45), (x + s * .74, y + s * .8), w=s // 8)
        d.line([(x + s * .32, y + s * .2), (x + s * .32, y + s * .8)], fill=k,
               width=s // 8)
        d.line([(x + s * .72, y + s * .2), (x + s * .38, y + s * .52)],
               fill=k, width=s // 8)
        d.line([(x + s * .45, y + s * .45), (x + s * .74, y + s * .8)],
               fill=k, width=s // 8)

# ---------------------------------------------------------------- pages
def num_text(el, value):
    if el.decimals:
        txt = ('%.' + str(el.decimals) + 'f') % (value / 10. ** el.decimals)
    else:
        txt = '%d' % value
    return txt

def draw_page(elements, preview):
    img = Image.new('RGB', (ui.W, ui.H), ui.BG)
    d = ImageDraw.Draw(img)
    for el in elements:
        if isinstance(el, ui.Panel):
            d.rounded_rectangle((el.x, el.y, el.x + el.w - 1, el.y + el.h - 1),
                                el.r, fill=el.color, outline=el.outline,
                                width=2 if el.outline else 0)
        elif isinstance(el, ui.Label):
            d.text((el.x, el.y), el.text, fill=el.color,
                   font=font(el.size, el.weight), anchor=el.anchor)
        elif isinstance(el, ui.Icon):
            draw_icon(d, el.name, el.x, el.y, el.size, el.color)
        elif isinstance(el, ui.Button):
            if el.color is not None:
                d.rounded_rectangle((el.x, el.y, el.x + el.w - 1,
                                     el.y + el.h - 1), 14, fill=el.color)
            f = font(el.size, 'Medium')
            cx, cy = el.x + el.w / 2, el.y + el.h / 2
            if el.icon and el.label and el.layout == 'row':
                tw = d.textlength(el.label, font=f)
                total = el.icon_size + 18 + tw
                ix = cx - total / 2
                draw_icon(d, el.icon, ix, cy - el.icon_size / 2,
                          el.icon_size, el.fg)
                d.text((ix + el.icon_size + 18, cy), el.label, fill=el.fg,
                       font=f, anchor='lm')
            elif el.icon and el.label:
                gap = 12
                total = el.icon_size + gap + el.size
                top = cy - total / 2
                draw_icon(d, el.icon, cx - el.icon_size / 2, top,
                          el.icon_size, el.fg)
                d.text((cx, top + el.icon_size + gap), el.label, fill=el.fg,
                       font=f, anchor='mt')
            elif el.icon:
                draw_icon(d, el.icon, cx - el.icon_size / 2,
                          cy - el.icon_size / 2, el.icon_size, el.fg)
            elif el.label:
                d.text((cx, cy), el.label, fill=el.fg, font=f, anchor='mm')
        elif isinstance(el, ui.Marker):
            draw_marker(d, el)
        elif isinstance(el, ui.Thumb):
            if preview:
                draw_sample_thumb(d, el)
        elif isinstance(el, ui.Num) and preview:
            txt = num_text(el, el.sample)
            f = font(el.size, 'Medium')
            anchor = 'ra' if el.align == 'right' else 'la'
            x = el.x + (font(el.size).getlength('0') * el.digits
                        if el.align == 'right' else 0)
            d.text((x, el.y), txt, fill=el.color, font=f, anchor=anchor)
        elif isinstance(el, ui.Text) and preview and el.sample:
            f = font(el.size)
            if el.align == 'center':
                d.text((el.x + el.w / 2, el.y + el.h / 2), el.sample,
                       fill=el.color, font=f, anchor='mm')
            elif el.align == 'right':
                d.text((el.x + el.w, el.y + el.h / 2), el.sample,
                       fill=el.color, font=f, anchor='rm')
            else:
                d.text((el.x, el.y + el.h / 2), el.sample, fill=el.color,
                       font=f, anchor='lm')
    return img

def draw_marker(d, el):
    x, y = el.x, el.y
    if el.kind == 'probe':
        c = ui.RED if el.active else ui.DIM
        if el.active:
            d.ellipse((x - 40, y - 40, x + 40, y + 40), outline=ui.RED, width=4)
        d.ellipse((x - 22, y - 22, x + 22, y + 22), outline=c, width=4)
        d.line((x - 30, y, x + 30, y), fill=c, width=3)
        d.line((x, y - 30, x, y + 30), fill=c, width=3)
        d.text((x, y + 46), 'probe', fill=c, font=font(18), anchor='mt')
        return
    if el.active:
        d.ellipse((x - 40, y - 40, x + 40, y + 40), fill=ui.RED_DARK,
                  outline=ui.RED, width=4)
    d.ellipse((x - 20, y - 20, x + 20, y + 20), fill=(90, 92, 98),
              outline=ui.TEXT if el.active else (120, 122, 128), width=3)
    d.line((x - 11, y - 11, x + 11, y + 11), fill=ui.BG, width=4)

def draw_sample_thumb(d, el):
    # A little isometric "benchy-ish" block so the preview isn't empty
    x, y, s = el.x, el.y, el.size
    d.rectangle((x, y, x + s, y + s), fill=(36, 37, 40))
    cx = x + s / 2
    top = [(cx, y + s * .22), (x + s * .85, y + s * .4), (cx, y + s * .58),
           (x + s * .15, y + s * .4)]
    d.polygon(top, fill=(235, 90, 70))
    d.polygon([(x + s * .15, y + s * .4), (cx, y + s * .58),
               (cx, y + s * .85), (x + s * .15, y + s * .67)],
              fill=(190, 60, 48))
    d.polygon([(cx, y + s * .58), (x + s * .85, y + s * .4),
               (x + s * .85, y + s * .67), (cx, y + s * .85)],
              fill=(150, 45, 38))

def render_all(outdir, preview=True):
    os.makedirs(outdir, exist_ok=True)
    paths = {}
    for page, els in sorted(ui.PAGES.items()):
        img = draw_page(els, preview)
        path = os.path.join(outdir, '%d_%s.png' % (page, ui.PAGE_NAMES[page]))
        img.save(path)
        paths[page] = path
    return paths

if __name__ == '__main__':
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else '/tmp/screen_preview'
    render_all(out, preview=True)
    print('rendered to', out)
