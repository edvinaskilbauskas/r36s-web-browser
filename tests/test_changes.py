#!/usr/bin/env python3
"""Pages that change: pagehost keeps what stayed the same, and must end up exactly where a new page would.

Random pages with random style sheets are changed at random. After every change, places and pixels are compared with
those of a page that was opened from the same source. Run: python3 tests/test_changes.py [FIRST SEED] [SEEDS]
"""

import concurrent.futures
import os
import platform
import random
import select
import struct
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
COMMAND = [os.environ.get("PAGEHOST") or os.path.join(ROOT, "app", "render", "pagehost-" + platform.machine()), os.path.join(ROOT, "app", "fonts")]

HEIGHT = 900
LIMIT = 10 * float(os.environ.get("SLOW", "1"))
TAGS = ["div", "p", "span", "b", "ul", "section", "a", "h3", "em", "li"]
CLASSES = ["a", "b", "c", "d", "on", "row", "unused"]
COLORS = ["#c00", "#0a0", "#00c", "#fa0", "#0aa", "#808", "#eee", "#333"]


class Host:
    """One pagehost process, asked in turn."""

    def __init__(self):
        self.p = subprocess.Popen(COMMAND, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, bufsize=0, env=dict(os.environ, PAGEHOST_TELL="1"))

    def send(self, kind, body):
        self.p.stdin.write(struct.pack("<I", len(body)) + kind + body)
        self.p.stdin.flush()

    def hear(self):
        if not select.select([self.p.stdout], [], [], LIMIT)[0]:
            raise TimeoutError
        head = self.read(5)
        if len(head) < 5:
            raise SystemExit("pagehost ended: %s" % self.p.wait())
        return chr(head[4]), self.read(struct.unpack("<I", head[:4])[0])

    def read(self, n):
        out = bytearray()
        while len(out) < n:
            some = self.p.stdout.read(n - len(out))
            if not some:
                break
            out += some
        return bytes(out)

    def show(self, html):
        """(how it was opened, everything it says about the page, its pixels)"""
        self.send(b"L", struct.pack("<Ifff", 1, 640, 440, 1.0) + b"https://a.test/\0\0" + html.encode())
        said, how = [], ""
        while True:
            kind, body = self.hear()
            if kind == "d":
                how = body.decode()
            else:
                said.append((kind, body))
            if kind == "l":
                break
        self.send(b"T", struct.pack("<iii", 0, 640, HEIGHT))
        while True:
            kind, body = self.hear()
            if len(body) > 100000:
                return how, said, body
            said.append((kind, body))

    def close(self):
        self.p.kill()
        self.p.stdin.close()
        self.p.wait(10)
        self.p.stdout.close()


class Node:
    def __init__(self, tag, attrs=(), kids=()):
        self.tag, self.attrs, self.kids = tag, dict(attrs), list(kids)

    def html(self):
        inside = "".join(k if isinstance(k, str) else k.html() for k in self.kids)
        attrs = "".join(' %s="%s"' % kv for kv in self.attrs.items())
        return "<%s%s>" % (self.tag, attrs) + (inside + "</%s>" % self.tag if self.tag not in ("input", "br", "hr") else "")

    def every(self):
        yield self
        for k in self.kids:
            if isinstance(k, Node):
                yield from k.every()


def words(r):
    return " ".join(r.choice(["one", "two", "three", "a", "longer words", "x"]) for _ in range(r.randint(1, 5))) + r.choice(["", " ", "."])


def attributes(r):
    out = {}
    if r.random() < 0.6:
        out["class"] = " ".join(r.sample(CLASSES, r.randint(1, 2)))
    if r.random() < 0.1:
        out["id"] = "i%d" % r.randint(1, 4)
    if r.random() < 0.15:
        out["style"] = r.choice(["color:%s" % r.choice(COLORS), "padding:%dpx" % r.randint(1, 9), "display:none", "--c:%s" % r.choice(COLORS),
                                 "font-size:%dpx" % r.randint(10, 24), "display:flex"])
    if r.random() < 0.15:
        out[r.choice(["data-x", "data-y", "aria-label", "title", "hidden", "data-t"])] = str(r.randint(1, 3))
    return out


def node(r, depth=0):
    kind = r.random()
    if kind < 0.04:
        return Node("input", dict(attributes(r), value=words(r)))
    if kind < 0.07:
        return Node("button", attributes(r), [words(r)])
    if kind < 0.10:
        rows = [Node("tr", attributes(r), [Node("td", attributes(r), [words(r)]) for _ in range(r.randint(1, 3))]) for _ in range(r.randint(1, 3))]
        return Node("table", attributes(r), [Node("tbody", {}, rows)])
    if kind < 0.12:
        return Node("svg", {"width": "20", "height": "20"}, ['<rect width="%d" height="9" fill="red"/>' % r.randint(1, 20)])
    if kind < 0.14:
        return Node("ol", attributes(r), [Node("li", attributes(r), [words(r)]) for _ in range(r.randint(1, 4))])
    if kind < 0.16:
        return Node("select", {}, [Node("option", {}, [words(r)]) for _ in range(2)])
    out = Node(r.choice(TAGS[:6] if depth < 2 else TAGS), attributes(r))
    if out.tag == "a":
        out.attrs["href"] = "/%d" % r.randint(1, 3)
    if out.tag == "p":                                  # may hold no blocks
        out.kids = [words(r)] + [Node(r.choice(["b", "span", "em"]), attributes(r), [words(r)]) for _ in range(r.randint(0, 3))]
        return out
    for _ in range(r.randint(0, 5 if depth < 3 else 1)):
        out.kids.append(words(r) if r.random() < 0.35 else node(r, depth + 1) if depth < 4 and out.tag != "a" else words(r))
    return out


def compound(r):
    out = r.choice(["", "", "div", "p", "span", "li", "*", "b", "td"]) + "".join("." + c for c in r.sample(CLASSES[:6], r.choice([0, 1, 1, 2])))
    if r.random() < 0.3:
        out += r.choice([":first-child", ":last-child", ":nth-child(2n)", ":nth-child(3)", ":nth-last-child(2)", ":only-child", ":empty",
                         ":not(.a)", ":not(:last-child)", ":not(:first-child)", ":is(.a, .b > .c)", ":first-of-type", ":last-of-type", "[data-x]",
                         "[data-x='1']", "[class*='o']", "#i1", ":nth-of-type(2)", ":nth-child(2 of .a)", ":nth-last-child(1 of .on)", ":not(.b + .c)", ":hover"])
    return out or "." + r.choice(CLASSES[:6])


def sheet(r):
    out = ["body{margin:4px;font:14px sans-serif}"]
    for _ in range(r.randint(3, 25)):
        sel = compound(r)
        for _ in range(r.choice([0, 0, 1, 1, 2])):
            sel += r.choice([" ", " ", " > ", " + ", " ~ "]) + compound(r)
        if r.random() < 0.05:
            sel += ":has(%s)" % r.choice([".a", "> b", "+ .c", "li:last-child", "span:first-child", "li"])
        if r.random() < 0.12:
            sel += r.choice(["::before", "::after"])
            out.append("%s{content:%s;color:%s}" % (sel, r.choice(["'*'", "attr(data-y)", "'>'", "counter(n)"]), r.choice(COLORS)))
            continue
        out.append("%s{%s}" % (sel, r.choice([
            "counter-increment:n", "color:" + r.choice(COLORS), "background:" + r.choice(COLORS), "margin:%dpx" % r.randint(0, 12), "padding:%dpx" % r.randint(0, 9),
            "border:%dpx solid %s" % (r.randint(1, 4), r.choice(COLORS)), "font-size:%d%%" % r.choice([80, 120, 150]), "display:" + r.choice(
                ["flex", "block", "inline-block", "none", "grid", "inline"]), "--c:" + r.choice(COLORS), "color:var(--c)", "float:left",
            "position:relative;left:9px", "width:50%", "text-transform:uppercase", "overflow:hidden;height:40px", "overflow:hidden;height:%dpx" % r.randint(230, 500),
            "overflow:auto;height:60px", "position:fixed;bottom:0;width:100%", "position:absolute;top:%dpx" % r.randint(0, 90)])))
    out += containers(random.Random(len(out[-1]) * 1000 + len(out)))
    return "\n".join(out)


def containers(r):
    """Now and then some boxes have rules about their width, and what is in them depends on it."""
    out = []
    if r.random() < 0.35:
        for c in r.sample(CLASSES[:6], r.choice([1, 2])):
            wide = r.randint(4, 30) * 10
            out.append(".%s{container:%s/inline-size;width:%dpx;min-width:%dpx;max-width:%dpx}" % (c, r.choice(["one", "two"]), wide, wide, wide))
        for _ in range(r.randint(1, 5)):
            out.append("@container %s(width%s%dpx){%s{%s}}" % (r.choice(["", "", "one ", "not "]), r.choice(["<", ">="]), r.randint(4, 30) * 10, compound(r), r.choice([
                "color:" + r.choice(COLORS), "padding:%dpx" % r.randint(0, 9), "display:none", "display:flex", "width:50cqw", "height:5cqi", "--c:" + r.choice(COLORS),
                "font-size:%d%%" % r.choice([80, 120])])))
    return out


def change(r, body):
    """One or a few things a script may do."""
    for _ in range(r.choice([1, 1, 1, 2, 4])):
        every = [n for n in body.every()]
        n = r.choice(every)
        what = r.random()
        plain = n.tag in ("div", "section", "ul", "span", "body")
        if what < 0.25:                                 # attributes
            if n is not body:
                keep = {k: v for k, v in n.attrs.items() if k in ("href", "value", "width", "height")}
                n.attrs = dict(attributes(r), **keep)
        elif what < 0.40:
            old = n.attrs.get("class", "").split()
            c = r.choice(CLASSES)
            n.attrs["class"] = " ".join([x for x in old if x != c] if c in old else old + [c])
        elif what < 0.55:
            texts = [i for i, k in enumerate(n.kids) if isinstance(k, str) and "<" not in k]
            if texts:
                n.kids[r.choice(texts)] = words(r)
        elif what < 0.75:
            if plain:
                n.kids.insert(r.randint(0, len(n.kids)), node(r, 3))
        elif what < 0.92:
            if n.kids and n.tag in ("div", "section", "ul", "span", "body", "ol", "tr", "p"):
                n.kids.pop(r.randrange(len(n.kids)))
        elif plain:
            r.shuffle(n.kids)


def page(body, css):
    number = 0
    for n in body.every():                              # as page.py numbers what can be chosen
        if n.tag in ("a", "input", "button"):
            n.attrs["data-t"], number = str(number), number + 1
        if number % 3 == 0:
            n.attrs["data-jsn"] = str(number + 1)
    return "<!DOCTYPE html><html><head><style>%s</style></head>%s</html>" % (css, body.html())


def run(seed, steps=12):
    """(how often the page was kept, what went wrong)"""
    r = random.Random(seed)
    css, body = sheet(r), Node("body", {}, [node(r) for _ in range(r.randint(1, 6))])
    kept, one, step, before, now = 0, Host(), -1, "", page(body, css)
    try:
        one.show(now)
        for step in range(steps):
            before = page(body, css)
            change(r, body)
            now = page(body, css)
            how, said, pixels = one.show(now)
            other = Host()
            try:
                _, want, picture = other.show(now)
            finally:
                other.close()
            kept += how == "changed"
            if said != want or pixels != picture:
                return kept, (seed, step, how, "places" if said != want else "pixels", before, now)
    except TimeoutError:
        return kept, (seed, step, "", "end: it hangs", before, now)
    finally:
        one.close()
    return kept, None


def main():
    first, count = int(sys.argv[1]) if len(sys.argv) > 1 else 1, int(sys.argv[2]) if len(sys.argv) > 2 else 60
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count() or 2) as pool:
        done = list(pool.map(run, range(first, first + count)))
    bad = [b for _, b in done if b]
    kept = sum(k for k, _ in done)
    for seed, step, how, what, _, _ in bad[:12]:
        print("FAIL  seed %d, change %d: %s, other %s" % (seed, step, how, what))
    if "-v" in sys.argv and bad:
        print(bad[0][4], "\n----\n", bad[0][5])
    print("%s  changed pages are like new ones (%d of %d changes kept the page)" % ("FAIL" if bad else "PASS", kept, count * 12))
    ok = not bad and kept > count * 4
    print("\nall checks passed" if ok else "\nFAILED")
    return not ok


if __name__ == "__main__":
    sys.exit(main())
