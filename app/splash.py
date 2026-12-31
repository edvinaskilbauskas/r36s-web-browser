"""The moving logo while the browser starts.

Everything is drawn from strokes and letters, by the clock: a slow console shows fewer
pictures, but it takes no longer. The start page loads behind it meanwhile.
"""

import math
import os
import time

import sdl

BACK, BLUE, WHITE = (13, 17, 25), (56, 182, 255), (255, 255, 255)
BIG = 72                        # height of the letters while they are large
LONG, LEAVE, LATEST = 1.35, 0.4, 5.0        # seconds: the show, the way into the page, and the longest wait for that
WORD, K = "EddieKBrowser", 5    # which letter the K is
# The K, in shares of the letter's box: from, to
STROKES = (((0.17, 0.94), (0.17, 0.06)), ((0.26, 0.62), (0.80, 0.06)), ((0.44, 0.45), (0.86, 0.94)))


def ease(t):
    """Quick at first, then gentle. 0 to 1."""
    return 1 - (1 - max(0.0, min(1.0, t))) ** 3


def part(now, start, length):
    return ease((now - start) / length)


class Splash:
    def __init__(self, screen, fonts):
        self.scr, self.letters, self.over = screen, [], False
        font = sdl.OpenFont(os.path.join(fonts, "LiberationSans-Bold.ttf").encode(), BIG)
        if not font:
            raise OSError("no font for the logo")
        w, h = sdl.I(), sdl.I()
        for n, letter in enumerate(WORD):
            sdl.SizeText(font, WORD[:n].encode(), sdl.C.byref(w), sdl.C.byref(h))
            surf = sdl.RenderText(font, letter.encode(), sdl.Color(255, 255, 255, 255))
            self.letters.append((sdl.TextureFromSurface(screen.ren, surf), w.value if n else 0, surf.contents.w, surf.contents.h))
            sdl.FreeSurface(surf)
        sdl.SizeText(font, WORD.encode(), sdl.C.byref(w), sdl.C.byref(h))
        self.w, self.h = float(w.value), float(h.value)

    def close(self):
        for tex, *_ in self.letters:
            sdl.DestroyTexture(tex)
        self.letters = []

    def letter(self, n, x, y, scale, color, alpha):
        tex, at, w, h = self.letters[n]
        if tex and alpha > 0:
            sdl.TextureColor(tex, *color)
            sdl.TextureAlpha(tex, int(255 * min(1.0, alpha)))
            sdl.Copy(self.scr.ren, tex, None, sdl.C.byref(sdl.Rect(int(x + at * scale), int(y), int(w * scale), int(h * scale))))

    def draw(self, t, leaving=0.0, goal=None):
        """t: seconds since the start. leaving: 0 to 1, on the way to goal, (x, middle, width) in the page."""
        s = self.scr
        big = min(1.0, (s.w - 60) / self.w)
        way = leaving * leaving * (3 - 2 * leaving)
        x, y, scale = (s.w - self.w * big) / 2, s.h * 0.46 - self.h * big / 2, big
        if goal and way:
            to = goal[2] / self.w
            scale += (to - scale) * way
            x, y = x + (goal[0] - x) * way, y + (goal[1] - self.h * to / 2 - y) * way
        alpha = 1 - max(0.0, leaving - 0.7) / 0.3
        _, k_at, k_w, k_h = self.letters[K]
        # The K starts in the middle of the screen, and makes room for the others.
        aside = (1 - part(t, 0.42, 0.42)) * (s.w / 2 - x - (k_at + k_w / 2) * scale)
        kx, ky = x + k_at * scale + aside, y
        mx, my = kx + k_w * scale / 2, ky + k_h * scale / 2
        if not leaving:
            self.light(t, mx, my, scale)
        for n in range(len(WORD)):
            if n != K:
                far = K - n if n < K else n - K         # they come out from behind the K, the nearest first
                come = part(t, 0.42 + 0.035 * far, 0.36)
                self.letter(n, x + aside + (1 - come) * (26 if n < K else -26) * scale, y, scale, WHITE, come * alpha)
        solid = part(t, 0.40, 0.18)
        if solid < 1:
            for n, (a, b) in enumerate(STROKES):
                grown = part(t, 0.04 + 0.11 * n, 0.26)
                if grown > 0:
                    top, high = ky + k_h * scale * 0.19, k_h * scale * 0.62         # the capital inside its line
                    p = [(kx + v[0] * k_w * scale, top + v[1] * high) for v in (a, b)]
                    s.line(p[0][0], p[0][1], p[0][0] + (p[1][0] - p[0][0]) * grown, p[0][1] + (p[1][1] - p[0][1]) * grown,
                           k_w * scale * 0.2, BLUE, 1 - solid)
        self.letter(K, x + aside, y, scale, BLUE, solid * alpha)
        run = part(t, 0.75, 0.55)
        if run and not leaving:                 # a line below, with a light that keeps running while the page is not there yet
            wide, ly = self.w * scale * run, y + self.h * scale + 14
            s.line(s.w / 2 - wide / 2, ly, s.w / 2 + wide / 2, ly, 3, (38, 50, 74), 1)
            at = (t * 0.9) % 1.0
            a, b = max(0.0, at - 0.16), min(1.0, at + 0.16)
            s.line(s.w / 2 + (a - 0.5) * wide, ly, s.w / 2 + (b - 0.5) * wide, ly, 3, BLUE, 1)

    def light(self, t, x, y, scale):
        s, size = self.scr, 300 * scale
        s.glow(x, y, size * (0.6 + 0.4 * part(t, 0, 0.5)), BLUE, 0.34 * part(t, 0, 0.35) * (1 - 0.55 * part(t, 0.7, 0.6)))
        for start in (0.30, 0.46):              # rings that go outwards
            far = part(t, start, 0.8)
            if 0 < far < 1:
                r, steps = 24 + far * 230 * scale, 36
                dots = [(x + r * math.cos(n * 2 * math.pi / steps), y + r * math.sin(n * 2 * math.pi / steps)) for n in range(steps + 1)]
                for a, b in zip(dots, dots[1:]):
                    s.line(a[0], a[1], b[0], b[1], 2.5, BLUE, 0.4 * (1 - far))
        far = part(t, 0.34, 0.9)
        if 0 < far < 1:
            for n in range(16):                 # sparks
                turn, reach = n * 2.39996, 0.55 + 0.45 * ((n * 7) % 16) / 15.0
                a, b = 34 + far * 260 * reach * scale, 34 + min(1.0, far + 0.10 * (1 - far)) * 260 * reach * scale
                s.line(x + a * math.cos(turn), y + a * math.sin(turn), x + (b + 5) * math.cos(turn), y + (b + 5) * math.sin(turn),
                       2.5, WHITE if n % 3 == 0 else BLUE, 0.75 * (1 - far))
