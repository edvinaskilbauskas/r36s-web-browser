"""Reading view: finds the article on a page and leaves the rest away. Python 3.7 compatible."""

import html
import re
from html.parser import HTMLParser

VOID = {"img", "br", "hr", "input", "wbr", "source", "area", "col", "base", "link", "meta", "embed", "track", "param"}
DROP = {"script", "style", "template", "noscript", "svg", "iframe", "object", "video", "audio", "canvas", "nav", "form",
        "button", "input", "select", "textarea", "aside", "footer", "dialog", "head", "menu", "math"}
KEEP = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "blockquote", "pre", "code", "figure", "figcaption", "a",
        "strong", "em", "b", "i", "u", "s", "sub", "sup", "br", "hr", "table", "thead", "tbody", "tr", "td", "th", "caption",
        "dl", "dt", "dd", "kbd", "q", "small", "mark", "time"}
BLOCKS = {"div", "section", "article", "main", "header", "details", "summary", "center", "address", "fieldset"}
CLOSES = {"p": {"p"}, "li": {"li"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"}, "tr": {"tr", "td", "th"}, "td": {"td", "th"}, "th": {"td", "th"}}
ENDS_P = BLOCKS | {"ul", "ol", "table", "blockquote", "pre", "figure", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "dl", "form"}
# In class names and ids, word by word, so that "advice" is no ad.
CLUTTER = re.compile(r"(?:^|[\s_-])(?:ads?|advert\w*|sponsor\w*|promo\w*|share|sharing|social|related|recommend\w*|comments?|disqus|newsletter|"
                     r"subscribe|breadcrumbs?|sidebar|toolbar|navbox|infobox|navigation|menu|cookies?|popup|modal|editsection|noprint|toc|"
                     r"metadata|hidden|sr-only|visually-hidden|skip-link)(?:$|[\s_-])", re.I)
SPACE = re.compile(r"\s+")
ENOUGH = 350                    # letters; less is no article
STYLE = """<style>body{max-width:620px;margin:0 auto;padding:18px 20px 40px;font-family:sans-serif;font-size:19px;line-height:1.55;background:%s;color:%s}
h1{font-size:27px;line-height:1.25;margin:0 0 6px}h2{font-size:23px;margin:26px 0 8px;line-height:1.3}h3,h4,h5,h6{font-size:20px;margin:22px 0 6px}
p{margin:0 0 15px}a{color:%s}img{max-width:100%%;height:auto}figure{margin:16px 0}figcaption,.from{color:%s;font-size:15px}.from{margin:0 0 22px}
pre{padding:10px;background:%s;font-size:15px;line-height:1.4}code{font-size:16px}blockquote{margin:16px 0;padding:0 0 0 14px;border-left:3px solid #fa9820}
table{border-collapse:collapse;font-size:16px}td,th{border:1px solid %s;padding:4px 8px}li{margin:0 0 6px}</style>"""
LIGHT, DARK = ("#fbf9f4", "#23252a", "#1450be", "#6b6e76", "#efece4", "#cfccc4"), ("#16181d", "#d9dce3", "#82afff", "#969aa4", "#22262e", "#3a4150")


class Node:
    __slots__ = ("tag", "attrs", "inside", "up")

    def __init__(self, tag, attrs, up):
        self.tag, self.attrs, self.inside, self.up = tag, attrs, [], up


class Tree(HTMLParser):
    def __init__(self, source):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.root = self.at = Node("body", {}, None)
        self.depth = 0
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        ends = CLOSES.get(tag, set()) | ({"p"} if tag in ENDS_P else set())
        while self.at.tag in ends:
            self.leave()
        node = Node(tag, {k: v or "" for k, v in attrs}, self.at)
        self.at.inside.append(node)
        if tag not in VOID and self.depth < 400:
            self.at, self.depth = node, self.depth + 1

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.at.tag == tag and tag in ("svg", "path"):
            self.leave()

    def handle_endtag(self, tag):
        node = self.at
        while node.up and node.tag != tag:
            node = node.up
        if node.up:
            while self.at is not node:
                self.leave()
            self.leave()

    def leave(self):
        self.at, self.depth = self.at.up, self.depth - 1

    def handle_data(self, data):
        self.at.inside.append(data)


def dropped(node):
    a = node.attrs
    if node.tag in DROP or "hidden" in a or a.get("aria-hidden") == "true" and node.tag != "img" or \
            a.get("role") in ("navigation", "banner", "complementary", "search", "dialog") or \
            re.search(r"display\s*:\s*none", a.get("style", ""), re.I):
        return True
    return node.tag not in ("html", "body", "main", "article") and bool(CLUTTER.search(a.get("class", "") + " " + a.get("id", "")))


def weigh(node, scores, linked=False):
    """(letters, letters in links) of a node. Paragraphs count for what they are in, and half for one further up."""
    total = links = 0
    for child in node.inside:
        if isinstance(child, str):
            n = len(SPACE.sub(" ", child)) if child.strip() else 0
            total, links = total + n, links + (n if linked else 0)
        elif not dropped(child):
            n, inside = weigh(child, scores, linked or child.tag == "a")
            total, links = total + n, links + inside
    if node.tag in ("p", "pre", "blockquote") and total > 25 and links * 2 < total or node.tag in ("div", "td") and total - links > 200 and any(
            isinstance(c, str) and len(c.strip()) > 80 for c in node.inside):
        up, share = node.up if node.tag in ("p", "pre", "blockquote") else node, 1.0
        for _ in range(3):
            if up is None:
                break
            scores[id(up)] = (scores.get(id(up), (0, up))[0] + (total - links) * share, up)
            up, share = up.up, share * 0.5
    return total, links


def write(node, out, title, state):
    for child in node.inside:
        if isinstance(child, str):
            out.append(html.escape(child, quote=False))
            continue
        tag, a = child.tag, child.attrs
        if dropped(child):
            continue
        if tag == "h1" and not state["head"]:           # it is at the top already
            state["head"] = True
            continue
        if tag == "img":
            src = next((a[k] for k in ("data-src", "data-original", "data-lazy-src", "src") if a.get(k) and not a[k].startswith("data:")), "")
            if not src and a.get("srcset"):
                src = a["srcset"].split(",")[0].split()[0] if a["srcset"].split() else ""
            small = any(a.get(k, "").isdigit() and int(a[k]) < 40 for k in ("width", "height"))
            if src and not small:
                size = "".join(' %s="%s"' % (k, a[k]) for k in ("width", "height") if a.get(k, "").isdigit())
                out.append('<img src="%s" alt="%s"%s>' % (html.escape(src), html.escape(a.get("alt", "")), size))
            continue
        name = tag if tag in KEEP else "div" if tag in BLOCKS or tag == "body" else ""
        if name:
            extra = ""
            if tag == "a" and a.get("href"):
                extra = ' href="%s"' % html.escape(a["href"])
            if a.get("id"):
                extra += ' id="%s"' % html.escape(a["id"])
            for k in ("colspan", "rowspan", "start"):
                if a.get(k, "").isdigit():
                    extra += ' %s="%s"' % (k, a[k])
            out.append("<%s%s>" % (name, extra))
        write(child, out, title, state)
        if name and tag not in VOID:
            out.append("</%s>" % name)


def article(source, title="", site="", base="", dark=False):
    """The article of a page as a page of its own, or None if there is none."""
    tree = Tree(source)
    scores = {}
    weigh(tree.root, scores)
    if not scores:
        return None
    best = max(scores.values(), key=lambda s: s[0])[1]
    # Long ones come in several parts: go up while that brings in much more text than links.
    text, links = weigh(best, {})
    up = best.up
    while up and up.tag not in ("body", "html"):
        more, linked = weigh(up, {})
        if more - linked > (text - links) * 1.15 and linked - links < (more - text) * 0.3:
            best, text, links = up, more, linked
        up = up.up
    if text - links < ENOUGH:
        return None
    head = first(tree.root, "h1")
    name = words(head) if head else ""
    out = []
    write(best, out, title, {"head": not inside(best, head)})
    return "<title>%s</title><base href=\"%s\">%s<h1>%s</h1><p class=\"from\">%s</p>%s" % (
        html.escape(title), html.escape(base), STYLE % (DARK if dark else LIGHT), html.escape(name or title), html.escape(site), "".join(out))


def first(node, tag):
    for child in node.inside:
        if not isinstance(child, str) and child.tag not in DROP:
            found = child if child.tag == tag and words(child) else first(child, tag)
            if found:
                return found
    return None


def inside(node, wanted):
    while wanted is not None and wanted is not node:
        wanted = wanted.up
    return wanted is not None


def words(node):
    return SPACE.sub(" ", "".join(c if isinstance(c, str) else words(c) for c in node.inside)).strip()
