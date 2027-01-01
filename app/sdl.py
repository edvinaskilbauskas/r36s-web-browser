"""The few SDL2 / SDL2_ttf / SDL2_image calls we need, through ctypes.

dArkOS ships all three libraries, so there is nothing to compile or install.
"""

import ctypes as C
import ctypes.util
import math
import os
import time
from collections import OrderedDict

import memory

P, I, U32, U8 = C.c_void_p, C.c_int, C.c_uint32, C.c_uint8


class Rect(C.Structure):
    _fields_ = [("x", I), ("y", I), ("w", I), ("h", I)]


class Mode(C.Structure):
    _fields_ = [("format", U32), ("w", I), ("h", I), ("refresh", I), ("data", P)]


class Color(C.Structure):
    _fields_ = [("r", U8), ("g", U8), ("b", U8), ("a", U8)]


class Surface(C.Structure):
    _fields_ = [("flags", U32), ("format", P), ("w", I), ("h", I), ("pitch", I), ("pixels", P)]


class AudioSpec(C.Structure):
    _fields_ = [("freq", I), ("format", C.c_uint16), ("channels", U8), ("silence", U8), ("samples", C.c_uint16),
                ("padding", C.c_uint16), ("size", U32), ("callback", P), ("userdata", P)]


class Guid(C.Structure):
    _fields_ = [("data", U8 * 16)]


def _load(name, soname):
    for candidate in (soname, ctypes.util.find_library(name)):
        if candidate:
            try:
                return C.CDLL(candidate)
            except OSError:
                pass
    raise SystemExit("Missing library: %s" % soname)


sdl = _load("SDL2-2.0", "libSDL2-2.0.so.0")
ttf = _load("SDL2_ttf-2.0", "libSDL2_ttf-2.0.so.0")
try:
    img = _load("SDL2_image-2.0", "libSDL2_image-2.0.so.0")
except SystemExit:
    img = None                      # pages still work, just without pictures


def _sig(lib, name, res, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = res, list(args)
    return fn


Init = _sig(sdl, "SDL_Init", I, U32)
Quit = _sig(sdl, "SDL_Quit", None)
GetVersion = _sig(sdl, "SDL_GetVersion", None, P)
VideoDriver = _sig(sdl, "SDL_GetCurrentVideoDriver", C.c_char_p)
AudioDriver = _sig(sdl, "SDL_GetCurrentAudioDriver", C.c_char_p)
GetError = _sig(sdl, "SDL_GetError", C.c_char_p)
SetHint = _sig(sdl, "SDL_SetHint", I, C.c_char_p, C.c_char_p)
GetTicks = _sig(sdl, "SDL_GetTicks", U32)
CreateWindow = _sig(sdl, "SDL_CreateWindow", P, C.c_char_p, I, I, I, I, U32)
CreateRenderer = _sig(sdl, "SDL_CreateRenderer", P, P, I, U32)
OutputSize = _sig(sdl, "SDL_GetRendererOutputSize", I, P, C.POINTER(I), C.POINTER(I))
SetDrawColor = _sig(sdl, "SDL_SetRenderDrawColor", I, P, U8, U8, U8, U8)
SetDrawBlend = _sig(sdl, "SDL_SetRenderDrawBlendMode", I, P, I)
Clear = _sig(sdl, "SDL_RenderClear", I, P)
FillRect = _sig(sdl, "SDL_RenderFillRect", I, P, C.POINTER(Rect))
DrawRect = _sig(sdl, "SDL_RenderDrawRect", I, P, C.POINTER(Rect))
SetClip = _sig(sdl, "SDL_RenderSetClipRect", I, P, C.POINTER(Rect))
Copy = _sig(sdl, "SDL_RenderCopy", I, P, P, C.POINTER(Rect), C.POINTER(Rect))
CopyEx = _sig(sdl, "SDL_RenderCopyEx", I, P, P, C.POINTER(Rect), C.POINTER(Rect), C.c_double, P, I)
TextureAlpha = _sig(sdl, "SDL_SetTextureAlphaMod", I, P, U8)
TextureBlend = _sig(sdl, "SDL_SetTextureBlendMode", I, P, I)
Present = _sig(sdl, "SDL_RenderPresent", None, P)
ReadPixels = _sig(sdl, "SDL_RenderReadPixels", I, P, C.POINTER(Rect), U32, P, I)
TextureFromSurface = _sig(sdl, "SDL_CreateTextureFromSurface", P, P, C.POINTER(Surface))
DisplayMode = _sig(sdl, "SDL_GetCurrentDisplayMode", I, I, C.POINTER(Mode))
SetTarget = _sig(sdl, "SDL_SetRenderTarget", I, P, P)
CreateTexture = _sig(sdl, "SDL_CreateTexture", P, P, U32, I, I, I)
UpdateTexture = _sig(sdl, "SDL_UpdateTexture", I, P, P, C.c_char_p, I)
TextureColor = _sig(sdl, "SDL_SetTextureColorMod", I, P, U8, U8, U8)
DestroyTexture = _sig(sdl, "SDL_DestroyTexture", None, P)
FreeSurface = _sig(sdl, "SDL_FreeSurface", None, C.POINTER(Surface))
CreateSurface = _sig(sdl, "SDL_CreateRGBSurfaceWithFormat", C.POINTER(Surface), U32, I, I, I, U32)
ConvertSurface = _sig(sdl, "SDL_ConvertSurfaceFormat", C.POINTER(Surface), C.POINTER(Surface), U32, U32)
BlitScaled = _sig(sdl, "SDL_UpperBlitScaled", I, C.POINTER(Surface), C.POINTER(Rect),
                  C.POINTER(Surface), C.POINTER(Rect))
SurfaceBlend = _sig(sdl, "SDL_SetSurfaceBlendMode", I, C.POINTER(Surface), I)
WaitEvent = _sig(sdl, "SDL_WaitEventTimeout", I, P, I)
PollEvent = _sig(sdl, "SDL_PollEvent", I, P)
PushEvent = _sig(sdl, "SDL_PushEvent", I, P)
StartTextInput = _sig(sdl, "SDL_StartTextInput", None)
ShowCursor = _sig(sdl, "SDL_ShowCursor", I, I)
NumJoysticks = _sig(sdl, "SDL_NumJoysticks", I)
IsController = _sig(sdl, "SDL_IsGameController", I, I)
OpenController = _sig(sdl, "SDL_GameControllerOpen", P, I)
AddMapping = _sig(sdl, "SDL_GameControllerAddMapping", I, C.c_char_p)
DeviceGuid = _sig(sdl, "SDL_JoystickGetDeviceGUID", Guid, I)
JoyName = _sig(sdl, "SDL_JoystickNameForIndex", C.c_char_p, I)
RWFromMem = _sig(sdl, "SDL_RWFromConstMem", P, C.c_char_p, I)
SetTitle = _sig(sdl, "SDL_SetWindowTitle", None, P, C.c_char_p)
InitMore = _sig(sdl, "SDL_InitSubSystem", I, U32)
OpenAudio = _sig(sdl, "SDL_OpenAudioDevice", U32, C.c_char_p, I, C.POINTER(AudioSpec), C.POINTER(AudioSpec), I)
PauseAudio = _sig(sdl, "SDL_PauseAudioDevice", None, U32, I)
QueueAudio = _sig(sdl, "SDL_QueueAudio", I, U32, C.c_char_p, U32)
QueuedAudio = _sig(sdl, "SDL_GetQueuedAudioSize", U32, U32)
ClearAudio = _sig(sdl, "SDL_ClearQueuedAudio", None, U32)
MixAudio = _sig(sdl, "SDL_MixAudioFormat", None, C.c_char_p, C.c_char_p, C.c_uint16, U32, I)
CloseAudio = _sig(sdl, "SDL_CloseAudioDevice", None, U32)
if img:
    LoadImage = _sig(img, "IMG_Load_RW", C.POINTER(Surface), P, I)
TtfInit = _sig(ttf, "TTF_Init", I)
OpenFont = _sig(ttf, "TTF_OpenFont", P, C.c_char_p, I)
SizeText = _sig(ttf, "TTF_SizeUTF8", I, P, C.c_char_p, C.POINTER(I), C.POINTER(I))
RenderText = _sig(ttf, "TTF_RenderUTF8_Blended", C.POINTER(Surface), P, C.c_char_p, Color)

ARGB8888 = 0x16362004
IYUV = 0x56555949
# The button layout of the RK3326 handhelds, for pads missing from the database.
FALLBACK_PAD = ("%s,%s,x:b2,a:b1,b:b0,y:b3,back:b12,start:b13,dpleft:b10,dpdown:b9,"
                "dpright:b11,dpup:b8,leftshoulder:b4,lefttrigger:b6,rightshoulder:b5,"
                "righttrigger:b7,leftstick:b14,rightstick:b15,leftx:a0,lefty:a1,"
                "rightx:a2,righty:a3,platform:Linux,")
# Icons.ttf has these, in this order: names of Font Awesome, "o:" for the outlined kind. See scripts/make_icons.py
ICONS = {n: chr(0xe000 + i) for i, n in enumerate("""
    arrow-left arrow-right rotate-right xmark house star o:star bars pen thumbtack thumbtack-slash arrow-up-right-from-square o:clone
    magnifying-glass file-lines book-open mobile-screen clock-rotate-left download gamepad magnifying-glass-plus code gear circle-question
    circle-arrow-up right-from-bracket chevron-left chevron-right music pause tower-broadcast puzzle-piece sd-card palette sliders lock""".split())}
CJK = ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
       "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf")


def about():
    """Version and drivers, for a problem report."""
    version = (U8 * 3)()
    GetVersion(version)
    mode = Mode()
    shown = "%d x %d at %d Hz" % (mode.w, mode.h, mode.refresh) if DisplayMode(0, C.byref(mode)) == 0 else "no screen"
    return "%d.%d.%d, picture %s, %s, sound %s" % (tuple(version) + ((VideoDriver() or b"none").decode(), shown, (AudioDriver() or b"not used yet").decode()))


def quieter(data, volume):
    """16 bit sound at a volume from 0 to 1."""
    out = C.create_string_buffer(len(data))
    MixAudio(out, data, 0x8010, len(data), int(128 * volume))
    return out.raw


def open_audio(rate):
    """A speaker for 16 bit stereo, still paused, or None. Give it sound with QueueAudio."""
    want = AudioSpec(freq=rate, format=0x8010, channels=2, samples=2048)
    device = OpenAudio(None, 0, C.byref(want), None, 0) if InitMore(0x10) == 0 else 0
    if not device:
        print("no sound:", GetError().decode("utf-8", "replace"))
    return device or None


def _load_image(raw, max_w, max_h, cover=None):
    """bytes -> (surface, natural w, natural h) or None. The caller frees the surface."""
    if not img:
        return None
    need = memory.picture_needs(raw)
    if not memory.fits(need):           # a photo of 100 megapixels is a small file, and would end the browser
        print("picture left out: it needs %d MB of memory" % (need >> 20))
        return None
    if need <= memory.LARGE:
        return _unpack_image(raw, max_w, max_h, cover)
    with memory.one_large:
        return _unpack_image(raw, max_w, max_h, cover)


def _unpack_image(raw, max_w, max_h, cover):
    surf = LoadImage(RWFromMem(raw, len(raw)), 1)
    if not surf:
        return None
    w, h = surf.contents.w, surf.contents.h
    scale = min(1.0, float(max_w) / w, float(max_h) / h)
    if cover:                       # no more than fills this size
        scale = min(scale, max(float(cover[0]) / w, float(cover[1]) / h))
    if scale < 1:
        conv = ConvertSurface(surf, ARGB8888, 0)
        small = CreateSurface(0, max(1, int(w * scale + 0.5)), max(1, int(h * scale + 0.5)), 32, ARGB8888)
        if conv and small:
            SurfaceBlend(conv, 0)
            BlitScaled(conv, None, small, None)
            FreeSurface(surf)
            surf, small = small, None
        for extra in (conv, small):
            if extra:
                FreeSurface(extra)
    return surf, w, h


def decode_image(raw, max_w, max_h, cover=None):
    """bytes -> (natural w, natural h, w, h, BGRA bytes) or None. Works on any thread."""
    got = _load_image(raw, max_w, max_h, cover)
    if not got:
        return None
    surf, w, h = got
    conv = ConvertSurface(surf, ARGB8888, 0)
    FreeSurface(surf)
    if not conv:
        return None
    s = conv.contents
    data = C.string_at(s.pixels, s.pitch * s.h)
    if s.pitch != s.w * 4:
        data = b"".join(data[y * s.pitch:y * s.pitch + s.w * 4] for y in range(s.h))
    out = (w, h, s.w, s.h, data)
    FreeSurface(conv)
    return out


def _disc(x, y):
    """White quarter circles, for round corners. 64 x 64."""
    return 255, 32.5 - math.hypot(x - 32, y - 32)


def _ring(x, y):
    """Corners of a frame 2 pixels thick. 16 x 16."""
    return 255, 1.5 - abs(math.hypot(x - 8, y - 8) - 7)


def _spinner(x, y):
    """A ring that fades out along the way round. 64 x 64."""
    turn = (math.atan2(y - 32, x - 32) / (2 * math.pi)) % 1.0
    edge = 4.5 - abs(math.hypot(x - 32, y - 32) - 26)
    if turn < 0.02:                     # soft start behind the head
        turn = 1.0 - turn * 50
    return 255, max(0.0, min(1.0, edge)) * turn ** 1.5


ARROW = ((2, 2), (2, 22), (7, 17.5), (10.5, 25.5), (14.5, 23.8), (11, 16), (17.5, 16))


def _arrow(x, y):
    """The mouse pointer: dark with a white rim. 20 x 28."""
    inside, near = False, 99.0
    for n, (x1, y1) in enumerate(ARROW):
        x2, y2 = ARROW[n - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
        along = ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / ((x2 - x1) ** 2 + (y2 - y1) ** 2)
        along = max(0.0, min(1.0, along))
        near = min(near, math.hypot(x - x1 - along * (x2 - x1), y - y1 - along * (y2 - y1)))
    depth = near if inside else -near
    dark = max(0.0, min(1.0, depth - 0.3))
    return int(255 - 225 * dark), depth + 1.8


def _lines(x, y, lines):
    """How deep a place is inside of the thickest of these lines with round ends: (x1, y1, x2, y2, half as wide as)."""
    best = -99.0
    for x1, y1, x2, y2, r in lines:
        long = (x2 - x1) ** 2 + (y2 - y1) ** 2
        along = max(0.0, min(1.0, ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / long))
        best = max(best, r - math.hypot(x - x1 - along * (x2 - x1), y - y1 - along * (y2 - y1)))
    return best


HAND = ((12, 5, 12, 24, 3), (17.5, 14, 17.5, 24, 3), (22.5, 15.5, 22.5, 24, 3), (27, 17.5, 27, 25, 2.8),     # fingers
        (5, 19, 11, 26, 2.8), (15, 25, 24, 25, 6.5), (16, 29, 23, 29, 5))                                      # thumb and palm
GAPS = ((14.8, 15.5, 14.8, 22, 0.5), (20, 16.5, 20, 22, 0.5), (24.9, 18, 24.9, 22, 0.5))


def _hand(x, y):
    """The pointer on what can be pressed, in the same colors. 32 x 36, the finger's tip at 12, 2."""
    depth = _lines(x, y, HAND)
    dark = max(0.0, min(1.0, depth - 0.3)) * (1 - 0.75 * max(0.0, min(1.0, _lines(x, y, GAPS) + 0.5)))
    return int(255 - 225 * dark), depth + 1.8


def _beam(x, y):
    """The pointer on what can be typed in. 16 x 32."""
    depth = _lines(x, y, ((8, 4, 8, 28, 1.4), (4, 3.5, 12, 3.5, 1.3), (4, 28.5, 12, 28.5, 1.3)))
    return int(255 - 225 * max(0.0, min(1.0, depth + 0.2))), depth + 1.8


def _stroke(x, y):
    """Across a line: solid, with soft edges. 4 x 16."""
    return 255, min(y, 16 - y) / 2.5


def _glow(x, y):
    """Light that fades outwards. 32 x 32."""
    return 255, max(0.0, 1 - math.hypot(x - 16, y - 16) / 16) ** 2


SHAPES = {"stroke": (4, 16, _stroke), "glow": (32, 32, _glow), "disc": (64, 64, _disc), "ring": (16, 16, _ring), "spinner": (64, 64, _spinner), "arrow": (20, 28, _arrow),
          "hand": (32, 36, _hand), "beam": (16, 32, _beam)}
POINTERS = {"arrow": (1, 1, 14, 20), "hand": (8, 2, 22, 25), "beam": (6, 11, 11, 22)}       # where it points, and its size


class Screen:
    def __init__(self, title, font_dir, windowed):
        SetHint(b"SDL_RENDER_SCALE_QUALITY", b"1")
        if Init(0x20 | 0x2000) != 0 or TtfInit() != 0:      # video, game controller
            raise SystemExit("SDL failed to start: %s" % GetError().decode())
        flags = 0 if windowed else 0x1001                   # fullscreen desktop
        self.window = CreateWindow(title.encode(), 0x2FFF0000, 0x2FFF0000, 640, 480, flags | 4)
        if not self.window:
            raise SystemExit("Cannot open the screen: %s" % GetError().decode())
        self.ren = CreateRenderer(self.window, -1, 4 | 2) or CreateRenderer(self.window, -1, 1)
        if not self.ren:
            raise SystemExit("Cannot draw: %s" % GetError().decode())
        SetDrawBlend(self.ren, 1)
        w, h = I(), I()
        OutputSize(self.ren, C.byref(w), C.byref(h))
        self.w, self.h = w.value, h.value
        if not windowed:
            ShowCursor(0)
        self.font_dir = font_dir
        self.fonts = {}
        self.sizes = {}
        self.textures = OrderedDict()
        self.shapes = {}
        self.keeps, self.target, self.shown = {}, None, 0.0
        mode = Mode()
        rate = mode.refresh if DisplayMode(0, C.byref(mode)) == 0 else 0
        self.period = 1000.0 / (rate if 30 <= rate <= 240 else 60)      # of the screen, in ms
        self.pads = {}
        for i in range(NumJoysticks()):
            self.add_pad(i)
        StartTextInput()

    def add_pad(self, index):
        if not IsController(index):
            guid = "".join("%02x" % b for b in DeviceGuid(index).data)
            name = (JoyName(index) or b"pad").decode("utf-8", "replace").replace(",", " ")
            AddMapping((FALLBACK_PAD % (guid, name)).encode("utf-8"))
        self.pads[index] = OpenController(index)

    def font(self, px, bold):
        key = (px, bold)
        if key not in self.fonts:
            path = os.path.join(self.font_dir, "Icons.ttf" if bold == "icons" else "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")
            font = OpenFont(path.encode(), px)
            if not font:
                raise SystemExit("Missing font: %s" % path)
            if bold != "icons" and hasattr(ttf, "TTF_AddFallbackFont"):
                for extra in CJK:
                    other = OpenFont(extra.encode(), px) if os.path.exists(extra) else None
                    if other:
                        _sig(ttf, "TTF_AddFallbackFont", I, P, P)(font, other)
                        break
            self.fonts[key] = font
        return self.fonts[key]

    def measure(self, text, px, bold=False):
        key = (text, px, bold)
        size = self.sizes.get(key)
        if size is None:
            w, h = I(), I()
            SizeText(self.font(px, bold), text.encode("utf-8", "replace"), C.byref(w), C.byref(h))
            if len(self.sizes) > 30000:
                self.sizes.clear()
            size = self.sizes[key] = (w.value, h.value)
        return size

    def text(self, x, y, text, px, color, bold=False, alpha=255):
        if not text.strip():
            return
        key = (text, px, bold)
        hit = self.textures.get(key)
        if hit is None:
            surf = RenderText(self.font(px, bold), text.encode("utf-8", "replace"), Color(255, 255, 255, 255))
            if not surf:
                return
            hit = (TextureFromSurface(self.ren, surf), surf.contents.w, surf.contents.h)
            FreeSurface(surf)
            self.textures[key] = hit
            if len(self.textures) > 400:
                DestroyTexture(self.textures.popitem(last=False)[1][0])
        else:
            self.textures.move_to_end(key)
        if hit[0]:
            TextureColor(hit[0], *color)
            if alpha < 255:
                TextureAlpha(hit[0], int(alpha))
            Copy(self.ren, hit[0], None, C.byref(Rect(int(x), int(y), hit[1], hit[2])))
            if alpha < 255:
                TextureAlpha(hit[0], 255)

    def icon(self, x, y, name, px, color, alpha=255):
        """With its middle at x, y."""
        w, h = self.measure(ICONS[name], px, "icons")
        self.text(round(x - w / 2.0), round(y - h / 2.0), ICONS[name], px, color, "icons", alpha)

    def fill(self, x, y, w, h, color, alpha=255):
        SetDrawColor(self.ren, color[0], color[1], color[2], alpha)
        FillRect(self.ren, C.byref(Rect(int(x), int(y), int(w), int(h))))

    def frame(self, x, y, w, h, color, thick=1):
        SetDrawColor(self.ren, color[0], color[1], color[2], 255)
        for i in range(thick):
            DrawRect(self.ren, C.byref(Rect(int(x) - i, int(y) - i, int(w) + 2 * i, int(h) + 2 * i)))

    def shape(self, name):
        """A small drawing with soft edges, made on first use."""
        if name not in self.shapes:
            w, h, paint = SHAPES[name]
            out = bytearray()
            for y in range(h):
                for x in range(w):
                    shade, cover = paint(x + 0.5, y + 0.5)
                    out += bytes((shade, shade, shade, int(255 * max(0.0, min(1.0, cover)))))
            self.shapes[name] = tex = self.strip(w, h, bytes(out))
            if tex:
                TextureBlend(tex, 1)
        return self.shapes[name]

    def _corners(self, name, size, x, y, w, h, r, color, alpha):
        tex = self.shape(name)
        if not tex:
            return
        TextureColor(tex, *color)
        TextureAlpha(tex, alpha)
        half = size // 2
        for right in (0, 1):
            for low in (0, 1):
                Copy(self.ren, tex, C.byref(Rect(right * half, low * half, half, half)),
                     C.byref(Rect(x + right * (w - r), y + low * (h - r), r, r)))

    def round(self, x, y, w, h, r, color, alpha=255):
        """A filled box with round corners."""
        x, y, w, h = int(x), int(y), int(w), int(h)
        r = min(int(r), w // 2, h // 2)
        if r < 1:
            self.fill(x, y, w, h, color, alpha)
            return
        self._corners("disc", 64, x, y, w, h, r, color, alpha)
        self.fill(x + r, y, w - 2 * r, r, color, alpha)
        self.fill(x, y + r, w, h - 2 * r, color, alpha)
        self.fill(x + r, y + h - r, w - 2 * r, r, color, alpha)

    def outline(self, x, y, w, h, color):
        """A frame with round corners."""
        x, y, w, h = int(x), int(y), int(w), int(h)
        if w < 18 or h < 18:
            self.frame(x, y, w, h, color, 2)
            return
        self._corners("ring", 16, x, y, w, h, 8, color, 255)
        for at in ((x + 8, y, w - 16, 2), (x + 8, y + h - 2, w - 16, 2), (x, y + 8, 2, h - 16), (x + w - 2, y + 8, 2, h - 16)):
            self.fill(*at, color=color)

    def spinner(self, x, y, size, color, seconds):
        tex = self.shape("spinner")
        if tex:
            TextureColor(tex, *color)
            CopyEx(self.ren, tex, None, C.byref(Rect(int(x), int(y), size, size)), seconds * 400 % 360, None, 0)

    def line(self, x1, y1, x2, y2, thick, color, alpha=1.0):
        """A stroke from one point to another, at any angle."""
        tex, size = self.shape("stroke"), math.hypot(x2 - x1, y2 - y1)
        if tex and size >= 0.5 and alpha > 0:
            TextureColor(tex, *color)
            TextureAlpha(tex, int(255 * min(1.0, alpha)))
            w, h = max(1, int(round(size))), max(2, int(round(thick)))
            CopyEx(self.ren, tex, None, C.byref(Rect(int(round((x1 + x2 - w) / 2)), int(round((y1 + y2 - h) / 2)), w, h)),
                   math.degrees(math.atan2(y2 - y1, x2 - x1)), None, 0)

    def glow(self, x, y, size, color, alpha):
        tex = self.shape("glow")
        if tex and alpha > 0:
            TextureColor(tex, *color)
            TextureAlpha(tex, int(255 * min(1.0, alpha)))
            Copy(self.ren, tex, None, C.byref(Rect(int(x - size / 2), int(y - size / 2), int(size), int(size))))

    def pointer(self, x, y, kind="arrow"):
        tex = self.shape(kind)
        if tex:
            left, up, w, h = POINTERS[kind]
            Copy(self.ren, tex, None, C.byref(Rect(int(x) - left, int(y) - up, w, h)))

    def clip(self, x=None, y=0, w=0, h=0):
        SetClip(self.ren, None if x is None else C.byref(Rect(x, y, w, h)))

    def clear(self, color):
        SetDrawColor(self.ren, color[0], color[1], color[2], 255)
        Clear(self.ren)

    def show(self):
        Present(self.ren)
        self.shown = time.time()

    def pace(self):
        """How long to wait for buttons (ms) while something moves, so that the next picture is there when the screen takes it."""
        return max(1, int(self.period - 4 - (time.time() - self.shown) * 1000))

    def kept(self, name, key, area, draw):
        """draw() paints this area, and all of it. Done again only when the key is another; None: every time."""
        old = self.keeps.get(name)
        if key is None or old is False:
            draw()
            return
        if not old or old[0] != key:
            tex, before = old[1] if old else CreateTexture(self.ren, ARGB8888, 2, self.w, self.h), self.target
            if not tex or SetTarget(self.ren, tex) != 0:
                self.keeps[name] = False                    # this screen cannot do that
                if tex:
                    DestroyTexture(tex)
                SetTarget(self.ren, before)
                draw()
                return
            TextureBlend(tex, 0)
            self.target = tex
            try:
                draw()
            finally:
                self.target = before
                SetTarget(self.ren, before)
            self.keeps[name] = old = (key, tex)
        rect = C.byref(Rect(*area))
        Copy(self.ren, old[1], rect, rect)

    def warm(self):
        """Make one of the small drawings before it is needed. False: all are there."""
        name = next((n for n in SHAPES if n not in self.shapes), None)
        return name is not None and bool(self.shape(name) or True)

    def image(self, raw):
        """bytes -> (texture, natural w, natural h) or None. Shrinks big pictures."""
        got = _load_image(raw, self.w, 720)
        if not got:
            return None
        surf, w, h = got
        tex = TextureFromSurface(self.ren, surf)
        FreeSurface(surf)
        return (tex, w, h) if tex else None

    def strip(self, w, h, pixels):
        """A texture from BGRA bytes."""
        tex = CreateTexture(self.ren, ARGB8888, 0, w, h)
        if tex:
            UpdateTexture(tex, None, pixels, w * 4)
        return tex

    def picture(self, tex, x, y, w, h):
        Copy(self.ren, tex, None, C.byref(Rect(int(x), int(y), int(w), int(h))))

    def small(self, draw, area, w, h):
        """What draw() paints, an area of it made small: BGRA bytes, or None if this screen cannot do that."""
        made, got = [], None
        try:
            for size in ((self.w, self.h), (w * 2, h * 2), (w, h)):       # in two steps, or letters turn to dust
                tex = CreateTexture(self.ren, ARGB8888, 2, *size)
                if not tex or SetTarget(self.ren, tex) != 0:
                    return None
                TextureBlend(tex, 0)
                if made:
                    Copy(self.ren, made[-1], C.byref(Rect(*area)) if len(made) == 1 else None, None)
                else:
                    draw()
                made.append(tex)
            buf = C.create_string_buffer(w * h * 4)
            got = buf.raw if ReadPixels(self.ren, None, ARGB8888, buf, w * 4) == 0 else None
        finally:
            SetTarget(self.ren, None)
            for tex in made:
                DestroyTexture(tex)
        return got

    def pixels(self):
        """Current frame as RGB bytes, for the tests."""
        buf = C.create_string_buffer(self.w * self.h * 3)
        ReadPixels(self.ren, None, 0x17101803, buf, self.w * 3)      # RGB24
        return buf.raw


KEYS = {0x4000004F: "right", 0x40000050: "left", 0x40000051: "down", 0x40000052: "up",
        13: "a", 27: "b", 8: "erase", 0x4000004B: "l1", 0x4000004E: "r1",
        0x4000003A: "start", 0x4000003B: "y", 0x4000003C: "x",
        0x4000003D: "select", 45: "l2", 61: "r2"}                 # F1 - F4, - and =
PAD = {0: "a", 1: "b", 2: "x", 3: "y", 4: "select", 6: "start", 7: "l3", 8: "r3", 9: "l1", 10: "r1",
       11: "up", 12: "down", 13: "left", 14: "right"}
REPEAT = {"up", "down", "left", "right", "l1", "r1", "x"}


def tilt(value):
    """-1 to 1, and exactly 0 around the middle, where worn sticks wobble."""
    return max(-1.0, min(1.0, (abs(value) - 6000) / 25000.0)) * (1 if value > 0 else -1) if abs(value) > 6000 else 0.0


class Input:
    """Turns SDL events into names, with auto-repeat for held directions."""

    def __init__(self, screen):
        self.screen = screen
        self.buf = C.create_string_buffer(128)
        self.held = {}
        self.stick = 0.0            # right stick, for smooth scrolling
        self.side = 0.0             # the same, sideways
        self.left = [0.0, 0.0]      # left stick, for the pointer
        self.pointing = False       # the left stick moves the pointer, and does not press directions
        self.down = set()

    def _press(self, name, out):
        self.down.add(name)
        if {"start", "select"} <= self.down:
            out.append("quit")
            return
        out.append(name)
        if name in REPEAT:
            self.held = {name: GetTicks() + 380}

    def _release(self, name):
        self.down.discard(name)
        self.held.pop(name, None)

    def get(self, wait=30):
        out = []
        more = WaitEvent(self.buf, wait)
        while more:
            b = self.buf.raw
            kind = int.from_bytes(b[0:4], "little")
            if kind == 0x100:
                out.append("quit")
            elif kind == 0x651:
                name = PAD.get(b[12])
                if name:
                    self._press(name, out)
            elif kind == 0x652:
                name = PAD.get(b[12])
                if name:
                    self._release(name)
            elif kind == 0x650:
                self._axis(b[12], int.from_bytes(b[16:18], "little", signed=True), out)
            elif kind == 0x653:
                self.screen.add_pad(int.from_bytes(b[8:12], "little"))
            elif kind == 0x300:
                name = KEYS.get(int.from_bytes(b[20:24], "little"))
                if name:
                    out.append(name)
            elif kind == 0x303:
                out.append(("text", b[12:44].split(b"\0")[0].decode("utf-8", "ignore")))
            more = PollEvent(self.buf)
        now = GetTicks()
        for name, due in list(self.held.items()):
            if now >= due:
                out.append(name)
                self.held[name] = now + 70
        return out

    def _axis(self, axis, value, out):
        if axis == 3:
            self.stick = tilt(value)
        elif axis == 2:
            self.side = tilt(value)
        elif axis in (0, 1):
            self.left[axis] = tilt(value)
            low, high = ("left", "right") if axis == 0 else ("up", "down")
            for name, on, off in ((low, value < -20000, value > -12000),
                                  (high, value > 20000, value < 12000)):
                key = "stick-" + name
                if on and key not in self.down and not self.pointing:
                    self.down.add(key)
                    out.append(name)
                    self.held = {name: GetTicks() + 380}
                elif off and key in self.down:
                    self.down.discard(key)
                    self.held.pop(name, None)
        elif axis in (4, 5):
            name = "l2" if axis == 4 else "r2"
            if value > 16000 and name not in self.down:
                self.down.add(name)
                out.append(name)
            elif value < 8000:
                self.down.discard(name)
