# A small DGUS screen simulator: loads the generated DWIN_SET, applies
# the bytes Klipper sends, renders screenshots and turns taps into the
# key frames the real screen would send back.
import io, os, struct
from PIL import Image, ImageDraw, ImageFont

FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..',
                    'screen', 'assets', 'Roboto-Regular.ttf')

def rgb(c):
    return (((c >> 11) & 31) * 255 // 31, ((c >> 5) & 63) * 255 // 63,
            (c & 31) * 255 // 31)

class ScreenSim:
    def __init__(self, dwin_set):
        self.dir = dwin_set
        self.mem = [0] * 0x10000
        self.page = 0
        self.rx = bytearray()
        self.replies = []
        # Start-up variable values (2 bytes per VP)
        with open(os.path.join(dwin_set, '22_Config.bin'), 'rb') as f:
            init = f.read()
        for vp in range(0x10000):
            self.mem[vp] = init[2 * vp] << 8 | init[2 * vp + 1]
        with open(os.path.join(dwin_set, '14ShowFile.bin'), 'rb') as f:
            show = f.read()
        self.descs = {}
        for p in range(show[9] + 1):
            cnt, _, off = struct.unpack_from('>BBH', show, 16 + 4 * p)
            self.descs[p] = [show[off + 32 * i:off + 32 * i + 32]
                             for i in range(cnt)]
        with open(os.path.join(dwin_set, '13TouchFile.bin'), 'rb') as f:
            touch = f.read()
        self.touches = []
        for i in range(0, len(touch) - 31, 32):
            r = touch[i:i + 32]
            page = r[1]
            x1, y1, x2, y2 = struct.unpack_from('>HHHH', r, 2)
            vp, = struct.unpack_from('>H', r, 17)
            key, = struct.unpack_from('>H', r, 20)
            self.touches.append((page, x1, y1, x2, y2, vp, key))
        self.backgrounds = {}
        for f in os.listdir(dwin_set):
            if f.endswith('.jpg'):
                self.backgrounds[int(f.split('_')[0])] = os.path.join(
                    dwin_set, f)
        self.fonts = {}
    # Host -> screen
    def feed(self, data):
        self.rx.extend(data)
        while len(self.rx) >= 3:
            assert self.rx[:2] == b'\x5a\xa5', self.rx[:8].hex()
            n = self.rx[2]
            if len(self.rx) < 3 + n:
                break
            frame = bytes(self.rx[:3 + n])
            del self.rx[:3 + n]
            if frame[3] == 0x83:
                vp = frame[4] << 8 | frame[5]
                count = frame[6]
                reply = bytearray([0x5A, 0xA5, 4 + 2 * count, 0x83,
                                   frame[4], frame[5], count])
                for i in range(count):
                    reply += bytes([self.mem[vp + i] >> 8,
                                    self.mem[vp + i] & 0xFF])
                self.replies.append(bytes(reply))
                continue
            if frame[3] != 0x82:
                continue
            addr = frame[4] << 8 | frame[5]
            payload = frame[6:]
            for i in range(0, len(payload) - 1, 2):
                self.mem[addr + i // 2] = payload[i] << 8 | payload[i + 1]
            if len(payload) % 2:
                self.mem[addr + len(payload) // 2] = payload[-1] << 8
            if addr == 0x0084 and self.mem[0x84] == 0x5A01:
                self.page = self.mem[0x85] & 0xFF
    # Screen -> host
    def tap(self, x, y):
        for page, x1, y1, x2, y2, vp, key in self.touches:
            if page == self.page and x1 <= x <= x2 and y1 <= y <= y2:
                return bytes([0x5A, 0xA5, 0x06, 0x83, vp >> 8, vp & 0xFF, 1,
                              key >> 8, key & 0xFF])
        return None
    def keys_on_page(self):
        return [(key, (x1 + x2) // 2, (y1 + y2) // 2)
                for page, x1, y1, x2, y2, vp, key in self.touches
                if page == self.page]
    def read_text(self, vp, length):
        out = bytearray()
        for i in range((length + 1) // 2):
            w = self.mem[vp + i]
            out += bytes([w >> 8, w & 0xFF])
        out = bytes(out[:length])
        end = out.find(b'\x00')
        return (out if end < 0 else out[:end]).decode('ascii', 'replace')
    def _font(self, h):
        if h not in self.fonts:
            self.fonts[h] = ImageFont.truetype(FONT, h)
        return self.fonts[h]
    def fields(self):
        """Current page's dynamic content as {vp: value}."""
        out = {}
        for d in self.descs.get(self.page, []):
            vp = d[6] << 8 | d[7]
            if d[1] == 0x10:
                v = self.mem[vp]
                out[vp] = v - 0x10000 if v & 0x8000 else v
            elif d[1] == 0x11:
                out[vp] = self.read_text(vp, d[22] << 8 | d[23])
            elif d[1] == 0x08:
                out[vp] = self.mem[vp + 1] if self.mem[vp] == 0x5AA5 else 0
        return out
    def screenshot(self, path=None):
        img = Image.open(self.backgrounds[self.page]).convert('RGB')
        d = ImageDraw.Draw(img)
        for desc in self.descs.get(self.page, []):
            vp, x, y, color = struct.unpack_from('>HHHH', desc, 6)
            if desc[1] == 0x10:
                fx, align, digits, dec = desc[15], desc[16], desc[17], desc[18]
                v = self.mem[vp]
                v = v - 0x10000 if v & 0x8000 else v
                txt = ('%.*f' % (dec, v / 10. ** dec)) if dec else '%d' % v
                f = self._font(fx * 2)
                if align == 1:
                    d.text((x + fx * digits * 1.1, y), txt, fill=rgb(color),
                           font=f, anchor='ra')
                else:
                    d.text((x, y), txt, fill=rgb(color), font=f)
            elif desc[1] == 0x11:
                length = desc[22] << 8 | desc[23]
                d.text((x, y), self.read_text(vp, length), fill=rgb(color),
                       font=self._font(desc[27]))
            elif desc[1] == 0x21 and self.mem[vp] == 0x0004:
                # Basic graphics: filled rectangles, clipped to the box
                bx0, by0, bx1, by1 = struct.unpack_from('>HHHH', desc, 8)
                n = self.mem[vp + 1]
                for i in range(n):
                    x0, y0, x1, y1, c = self.mem[vp + 2 + 5 * i:
                                                 vp + 7 + 5 * i]
                    if x0 == 0xFF00:
                        break
                    x0, y0 = max(x0, bx0), max(y0, by0)
                    x1, y1 = min(x1, bx1), min(y1, by1)
                    if x1 >= x0 and y1 >= y0:
                        d.rectangle((x0, y0, x1, y1), fill=rgb(c))
            elif desc[1] == 0x08 and self.mem[vp] == 0x5AA5:
                n = self.mem[vp + 1]
                raw = bytearray()
                for i in range((n + 1) // 2):
                    w = self.mem[vp + 2 + i]
                    raw += bytes([w >> 8, w & 0xFF])
                try:
                    img.paste(Image.open(io.BytesIO(bytes(raw[:n]))), (x, y))
                except Exception as e:
                    d.text((x, y), 'BAD JPEG %s' % e, fill=(255, 0, 0))
        if path:
            img.save(path)
        return img
