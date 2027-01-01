/*
 * pagehost - lays out one web page with its CSS and paints it.
 *
 * litehtml does the layout, FreeType the letters, nanosvg the vector pictures;
 * the painting is done here, into plain memory. The page is one tall picture
 * that browser.py asks for in strips. HTML, CSS and fonts-from-disk go in,
 * pixels and the positions of links and fields come out.
 *
 * It handles data from the web in C and C++, so it is locked down like jshost:
 * no files, no network, no new processes. Style sheets and pictures are fetched
 * by browser.py; pictures arrive here already decoded (except SVG).
 *
 *   pagehost FONT_DIR
 *
 * Messages both ways: u32 length, u8 type, payload. Little endian.
 */
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <functional>
#include <map>
#include <set>
#include <memory>
#include <poll.h>
#include <string>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <unordered_map>
#include <vector>

#include "litehtml.h"
#include "litehtml/render_item.h"
#include <ft2build.h>
#include FT_FREETYPE_H
#include FT_ADVANCES_H
#include FT_OUTLINE_H
#include FT_SYNTHESIS_H
#include FT_MULTIPLE_MASTERS_H
#include FT_TRUETYPE_TABLES_H
#define NANOSVG_IMPLEMENTATION
#define NANOSVG_ALL_COLOR_KEYWORDS
#include "nanosvg.h"
#define NANOSVGRAST_IMPLEMENTATION
#include "nanosvgrast.h"
#include "gif.h"
#include <css_parser.h>
#include "../sandbox.h"
#include "pool.h"

namespace lh = litehtml;
using std::max;
using std::min;

// ---------------------------------------------------------------- messages
static void write_all(const void* p, size_t n)
{
    auto s = static_cast<const char*>(p);
    while(n)
    {
        ssize_t k = write(1, s, n);
        if(k < 0 && errno == EINTR) continue;
        if(k <= 0) _exit(0);
        s += k;
        n -= size_t(k);
    }
}
static void read_all(void* p, size_t n)
{
    auto s = static_cast<char*>(p);
    while(n)
    {
        ssize_t k = read(0, s, n);
        if(k < 0 && errno == EINTR) continue;
        if(k <= 0) _exit(0);        // browser.py is gone, or done with this page
        s += k;
        n -= size_t(k);
    }
}
static void say(char type, const std::string& body, const void* more = nullptr, size_t extra = 0)
{
    uint32_t n = uint32_t(body.size() + extra);
    std::string head(reinterpret_cast<char*>(&n), 4);
    head += type;
    head += body;
    write_all(head.data(), head.size());
    if(extra) write_all(more, extra);
}
static bool hear(char& type, std::string& body)
{
    uint32_t n;
    read_all(&n, 4);
    read_all(&type, 1);
    if(n > 96u << 20) _exit(3);
    body.resize(n);
    read_all(&body[0], n);
    return true;
}
struct Reader
{
    const std::string& s;
    size_t i = 0;
    template<class T> T get()
    {
        T v{};
        if(i + sizeof v > s.size()) _exit(3);
        memcpy(&v, s.data() + i, sizeof v);
        i += sizeof v;
        return v;
    }
    std::string text()
    {
        size_t e = s.find('\0', i);
        if(e == std::string::npos) e = s.size();
        std::string r = s.substr(i, e - i);
        i = min(e + 1, s.size());
        return r;
    }
    std::string rest() { return s.substr(i); }
};
template<class T> static void put(std::string& s, T v) { s.append(reinterpret_cast<char*>(&v), sizeof v); }

// ---------------------------------------------------------------- pixels: BGRA, premultiplied
typedef uint32_t Px;
static inline Px px(unsigned r, unsigned g, unsigned b, unsigned a)     // from plain color
{
    auto m = [a](unsigned v) { return (v * a + 127) / 255; };
    return a << 24 | m(r) << 16 | m(g) << 8 | m(b);
}
static inline Px scale(Px p, unsigned k)                                // k: 0..256
{
    return ((p & 0xff00ff) * k >> 8 & 0xff00ff) | ((p >> 8 & 0xff00ff) * k & 0xff00ff00);
}
static inline void over(Px& d, Px s)
{
    unsigned a = s >> 24;
    if(a == 255) d = s;
    else if(s) d = s + scale(d, 256 - a);
}
static inline void over(Px& d, Px s, float cov)
{
    if(cov >= 0.996f) over(d, s);
    else if(cov > 0.004f) over(d, scale(s, unsigned(cov * 256)));
}
static Px px(const lh::web_color& c) { return px(c.red, c.green, c.blue, c.alpha); }

struct Surface
{
    int w = 0, h = 0;
    std::vector<Px> data;
    Surface(int w, int h, Px p = 0) : w(w), h(h), data(size_t(w) * size_t(h), p) {}
    Px* row(int y) { return data.data() + size_t(y) * size_t(w); }
};

struct Matrix       // scale and move only; rotation keeps its size and centre
{
    float sx = 1, sy = 1, x = 0, y = 0;
};

struct Box
{
    float x0, y0, x1, y1;
    float rx[4] = {0, 0, 0, 0}, ry[4] = {0, 0, 0, 0};       // tl, tr, br, bl
    bool round = false;
    bool empty() const { return x1 <= x0 || y1 <= y0; }
    void settle()                                           // radii may not overlap
    {
        float w = x1 - x0, h = y1 - y0, k = 1;
        auto lim = [&k](float a, float b, float room) { if(a + b > room && a + b > 0) k = min(k, max(room, 0.f) / (a + b)); };
        lim(rx[0], rx[1], w); lim(rx[3], rx[2], w); lim(ry[0], ry[3], h); lim(ry[1], ry[2], h);
        round = false;
        for(int i = 0; i < 4; i++)
        {
            rx[i] *= k; ry[i] *= k;
            if(rx[i] < 0.5f || ry[i] < 0.5f) rx[i] = ry[i] = 0;
            else round = true;
        }
    }
    float cover(float x, float y) const                     // x, y: pixel centre, inside the rectangle
    {
        if(!round) return 1;
        int c = -1;
        float dx = 0, dy = 0;
        if(x < x0 + rx[0] && y < y0 + ry[0]) c = 0, dx = x0 + rx[0] - x, dy = y0 + ry[0] - y;
        else if(x > x1 - rx[1] && y < y0 + ry[1]) c = 1, dx = x - x1 + rx[1], dy = y0 + ry[1] - y;
        else if(x > x1 - rx[2] && y > y1 - ry[2]) c = 2, dx = x - x1 + rx[2], dy = y - y1 + ry[2];
        else if(x < x0 + rx[3] && y > y1 - ry[3]) c = 3, dx = x0 + rx[3] - x, dy = y - y1 + ry[3];
        if(c < 0) return 1;
        dx /= rx[c]; dy /= ry[c];
        float d = (1 - sqrtf(dx * dx + dy * dy)) * min(rx[c], ry[c]) + 0.5f;
        return d < 0 ? 0 : d > 1 ? 1 : d;
    }
};

struct Clip
{
    int x0, y0, x1, y1;
    std::vector<Box> rounds;
    float cover(float x, float y) const
    {
        float c = 1;
        for(auto& b : rounds) c *= b.cover(x, y);
        return c;
    }
};

#include "effects.h"

// ---------------------------------------------------------------- fonts
struct Face
{
    FT_Face ft = nullptr;
    bool bold = false, italic = false;
    int size = 0;
    std::unordered_map<uint32_t, uint32_t> glyphs;          // code point -> glyph index
    std::unordered_map<uint32_t, float> advances;           // glyph -> width in em
    struct Join { std::vector<uint32_t> rest; uint32_t into; };
    std::unordered_map<uint32_t, std::vector<Join>> joins;  // first glyph -> what it makes with the ones after it
    /** Icon fonts that are written as words, such as "shopping_cart": read which letters make which picture. */
    void read_joins()
    {
        uint32_t a = glyph('a');
        if(!a || FT_Load_Glyph(ft, a, FT_LOAD_NO_SCALE)) return;
        FT_BBox seen{};
        if(ft->glyph->outline.n_points) FT_Outline_Get_CBox(&ft->glyph->outline, &seen);
        if(seen.xMax > seen.xMin && seen.yMax > seen.yMin && glyph('A')) return;       // a font to read: its letters can be seen, big ones too
        FT_ULong size = 0;
        if(FT_Load_Sfnt_Table(ft, FT_MAKE_TAG('G', 'S', 'U', 'B'), 0, nullptr, &size) || size < 10 || size > 4u << 20) return;
        std::vector<uint8_t> t(size);
        if(FT_Load_Sfnt_Table(ft, FT_MAKE_TAG('G', 'S', 'U', 'B'), 0, t.data(), &size)) return;
        auto u16 = [&](size_t i) { return i + 2 <= t.size() ? uint32_t(t[i] << 8 | t[i + 1]) : 0u; };
        size_t total = 0, list = u16(8);
        for(uint32_t l = 0; l < min(u16(list), 200u); l++)
        {
            size_t lookup = list + u16(list + 2 + 2 * l);
            for(uint32_t n = 0; n < min(u16(lookup + 4), 200u); n++)
            {
                size_t sub = lookup + u16(lookup + 6 + 2 * n);
                uint32_t type = u16(lookup);
                if(type == 7) type = u16(sub + 2), sub += size_t(u16(sub + 4)) << 16 | u16(sub + 6);
                if(type != 4 || u16(sub) != 1) continue;
                std::vector<uint32_t> firsts;
                size_t cover = sub + u16(sub + 2);
                for(uint32_t i = 0; i < u16(cover + 2) && firsts.size() < 5000; i++)
                    if(u16(cover) == 1) firsts.push_back(u16(cover + 4 + 2 * i));
                    else for(uint32_t g = u16(cover + 4 + 6 * i); g <= u16(cover + 6 + 6 * i) && firsts.size() < 5000; g++) firsts.push_back(g);
                for(uint32_t s = 0; s < min(u16(sub + 4), uint32_t(firsts.size())); s++)
                {
                    size_t set = sub + u16(sub + 6 + 2 * s);
                    for(uint32_t i = 0; i < u16(set) && total < 20000; i++, total++)
                    {
                        size_t one = set + u16(set + 2 + 2 * i);
                        Join j{{}, u16(one)};
                        for(uint32_t c = 1; c < min(u16(one + 2), 80u); c++) j.rest.push_back(u16(one + 2 + 2 * c));
                        joins[firsts[s]].push_back(std::move(j));
                    }
                }
            }
        }
        for(auto& j : joins)        // the longest name first
            std::stable_sort(j.second.begin(), j.second.end(), [](auto& x, auto& y) { return x.rest.size() > y.rest.size(); });
    }
    uint32_t glyph(uint32_t cp)
    {
        auto it = glyphs.find(cp);
        return it != glyphs.end() ? it->second : glyphs[cp] = FT_Get_Char_Index(ft, cp);
    }
    float advance(uint32_t g)
    {
        auto it = advances.find(g);
        if(it != advances.end()) return it->second;
        FT_Fixed a = 0;
        FT_Get_Advance(ft, g, FT_LOAD_NO_SCALE, &a);
        return advances[g] = float(a) / float(ft->units_per_EM ? ft->units_per_EM : 1000);
    }
};
struct Glyph
{
    int left = 0, top = 0, w = 0, h = 0;
    std::vector<uint8_t> a;
};

static FT_Library ft;
static std::vector<std::unique_ptr<Face>> faces;            // sans R B I BI, serif R B, mono R B, spares
enum { SANS = 0, SERIF = 4, MONO = 6, SPARE = 8 };

static void open_face(const std::string& path, bool bold = false, bool italic = false)
{
    std::unique_ptr<Face> f(new Face);
    f->bold = bold;
    f->italic = italic;
    int fd = open(path.c_str(), O_RDONLY | O_CLOEXEC);
    struct stat st;
    if(fd >= 0 && !fstat(fd, &st) && st.st_size > 0)
    {
        void* p = mmap(nullptr, size_t(st.st_size), PROT_READ, MAP_PRIVATE, fd, 0);
        if(p != MAP_FAILED && FT_New_Memory_Face(ft, static_cast<const FT_Byte*>(p), st.st_size, 0, &f->ft)) f->ft = nullptr;
    }
    if(fd >= 0) close(fd);
    if(f->ft || faces.size() < SPARE) faces.push_back(std::move(f));
}

/** A font file of the page. Kept while the reader stays on it, however often scripts change it. */
struct WebFont
{
    enum { NEW, ASKED, READY, FAILED } state = NEW;
    uint32_t id = 0;
    std::string from, bytes;                                // address and base; the file
    std::vector<std::pair<int, std::unique_ptr<Face>>> cuts;     // weight, face. More than one if the file can do all weights
    Face* cut(int weight, bool bold, bool italic)
    {
        for(auto& c : cuts) if(c.first == weight || c.first == 0) return c.second.get();
        if(cuts.size() >= 3)
        {
            auto best = std::min_element(cuts.begin(), cuts.end(), [=](auto& a, auto& b) { return abs(a.first - weight) < abs(b.first - weight); });
            return best->second.get();
        }
        std::unique_ptr<Face> f(new Face);
        f->italic = italic;
        if(FT_New_Memory_Face(ft, reinterpret_cast<const FT_Byte*>(bytes.data()), FT_Long(bytes.size()), 0, &f->ft)) return nullptr;
        if(!FT_IS_SCALABLE(f->ft) || !f->ft->units_per_EM) { FT_Done_Face(f->ft); return nullptr; }
        bool varies = false;
        FT_MM_Var* mm = nullptr;
        if(!FT_Get_MM_Var(f->ft, &mm))
        {
            std::vector<FT_Fixed> at(mm->num_axis);
            for(FT_UInt i = 0; i < mm->num_axis; i++)
            {
                const FT_Var_Axis& axis = mm->axis[i];
                at[i] = axis.def;
                if(axis.tag == FT_MAKE_TAG('w', 'g', 'h', 't')) varies = true, at[i] = min(max(FT_Fixed(weight) << 16, axis.minimum), axis.maximum);
            }
            if(varies) FT_Set_Var_Design_Coordinates(f->ft, mm->num_axis, at.data());
            FT_Done_MM_Var(ft, mm);
        }
        f->bold = varies ? weight >= 600 : bold;
        f->read_joins();
        cuts.emplace_back(varies ? weight : 0, std::move(f));
        return cuts.back().second.get();
    }
};
static std::vector<std::unique_ptr<WebFont>> web_fonts;     // index = id - 1
static std::unordered_map<std::string, WebFont*> web_index;
static int web_asked;
constexpr int MAX_WEB_FONTS = 10;

struct Choice                       // one file that a Font may take letters from
{
    WebFont* file;
    bool bold, italic;              // what the file is
    std::vector<std::pair<uint32_t, uint32_t>> ranges;
    bool has(uint32_t cp) const
    {
        if(ranges.empty()) return true;
        for(auto& r : ranges) if(cp >= r.first && cp <= r.second) return true;
        return false;
    }
};

struct Font
{
    std::vector<Choice> web;        // these first
    uint8_t start[128] = {};        // of web, for the most common letters
    int weight = 400;
    bool words = false;             // for icons written as words, which nobody should see before the font is here
    int base = 0;                   // preferred face
    bool bold = false, italic = false;
    float size = 16;                // CSS px
    float ascent = 0, descent = 0;
    int lines = 0;
    lh::text_decoration_style line_style = lh::text_decoration_style_solid;
    lh::web_color line_color = lh::web_color::current_color;
    float thick = 0;
    float apart = 0, word_apart = 0;    // more room after letters, and after spaces
};

static uint32_t next_cp(const char*& s)
{
    auto u = reinterpret_cast<const unsigned char*>(s);
    uint32_t c = *u++;
    int more = c >= 0xf0 ? 3 : c >= 0xe0 ? 2 : c >= 0xc0 ? 1 : 0;
    if(more) c &= 0x3f >> more;
    while(more-- && (*u & 0xc0) == 0x80) c = c << 6 | (*u++ & 0x3f);
    s = reinterpret_cast<const char*>(u);
    return c;
}
static bool unseen(uint32_t c)      // takes no room: joiners, marks for emoji, private icons
{
    return c < 32 || (c >= 0x200b && c <= 0x200f) || c == 0xad || c == 0xfeff || (c >= 0xfe00 && c <= 0xfe0f) ||
           (c >= 0xe000 && c <= 0xf8ff) || (c >= 0x202a && c <= 0x202e) || (c >= 0x2060 && c <= 0x2064);
}
static bool private_icon(uint32_t c) { return (c >= 0xe000 && c <= 0xf8ff) || c >= 0xf0000; }
static bool skipped(const Font& f, uint32_t c) { return unseen(c) && !(private_icon(c) && !f.web.empty()); }
static void ask_font(WebFont& w)
{
    w.state = WebFont::FAILED;
    if(web_asked >= MAX_WEB_FONTS) return;
    web_asked++;
    w.state = WebFont::ASKED;
    std::string m;
    put<uint32_t>(m, w.id);
    say('w', m + w.from);
}
static std::unique_ptr<Face> icons;     // the browser's own, see ICONS in sdl.py
/** Emoji that buttons are often made of, for which no font here has a letter. */
static uint32_t icon_for(uint32_t cp)
{
    switch(cp)
    {
    case 0x1f50d: case 0x1f50e: return 0xe00d;      // magnifying glass
    case 0x1f504: case 0x1f503: return 0xe002;      // again
    case 0x1f3e0: case 0x1f3e1: return 0xe004;      // house
    case 0x2b50: case 0x1f31f: return 0xe005;       // star
    case 0x1f4dd: case 0x1f58a: case 0x1f58b: return 0xe008;    // pen
    case 0x1f4cc: case 0x1f4cd: return 0xe009;      // pin
    case 0x1f4cb: return 0xe00c;                    // clipboard
    case 0x1f4c4: case 0x1f4c3: case 0x1f4d1: return 0xe00e;    // page
    case 0x1f4d6: case 0x1f4da: return 0xe00f;      // book
    case 0x1f4f1: case 0x1f4f2: return 0xe010;      // phone
    case 0x1f4e5: return 0xe012;                    // download
    case 0x1f3ae: case 0x1f579: return 0xe013;      // gamepad
    }
    return 0;
}
static Face* pick_face(const Font& f, uint32_t cp, uint32_t& g)
{
    for(size_t i = cp < 128 ? f.start[cp] : 0; i < f.web.size(); i++)
    {
        const Choice& c = f.web[i];
        if(c.file->state == WebFont::FAILED || !c.has(cp)) continue;
        if(c.file->state == WebFont::NEW && cp != ' ') ask_font(*c.file);
        if(c.file->state == WebFont::ASKED) break;          // another file may not be needed
        if(c.file->state != WebFont::READY) continue;
        Face* face = c.file->cut(f.weight, c.bold, c.italic);
        if(face && (g = face->glyph(cp))) return face;
    }
    if(private_icon(cp)) return nullptr;
    Face* first = faces[size_t(f.base)].get();
    if(first->ft && (g = first->glyph(cp))) return first;
    for(size_t i = SPARE; i < faces.size(); i++)
        if((g = faces[i]->glyph(cp)) && (faces[i]->bold == f.bold || i + 1 >= faces.size() || faces[i]->bold == false))
            return faces[i].get();
    if(const uint32_t own = icons && icons->ft ? icon_for(cp) : 0) if((g = icons->glyph(own))) return icons.get();
    g = 0;
    return first->ft && cp < 0x2000 ? first : nullptr;      // no empty boxes where pictures were meant
}
/** Joins g with the letters that follow, if the font makes one picture of them. */
static void join(Face* face, const char*& s, uint32_t& g)
{
    auto it = face->joins.find(g);
    if(it == face->joins.end()) return;
    for(auto& j : it->second)
    {
        const char* at = s;
        size_t n = 0;
        while(n < j.rest.size() && *at && face->glyph(next_cp(at)) == j.rest[n]) n++;
        if(n == j.rest.size()) { s = at; g = j.into; return; }
    }
}
/** True for the name of an icon whose font is not here (yet). */
static bool nameless(const char* s, const Font& f)
{
    uint32_t g;
    if(!f.words || !*s) return false;
    pick_face(f, next_cp(s), g);            // asks for it
    return f.web.empty() || f.web[0].file->state != WebFont::READY;
}
static float text_width(const char* s, const Font& f)
{
    float w = 0, more = 0;
    if(nameless(s, f)) return f.size;
    while(*s)
    {
        uint32_t cp = next_cp(s), g;
        if(cp == '\t') { w += 4 * f.size * 0.28f; continue; }
        if(skipped(f, cp)) continue;
        if(cp == 0xa0) cp = ' ';
        if(Face* face = pick_face(f, cp, g)) join(face, s, g), w += face->advance(g), more += f.apart + (cp == ' ' ? f.word_apart : 0);
    }
    return w * f.size + more;
}

struct GlyphKey
{
    Face* face; uint32_t glyph; int size; int8_t sub, fake;
    bool operator<(const GlyphKey& o) const
    { return std::tie(face, glyph, size, sub, fake) < std::tie(o.face, o.glyph, o.size, o.sub, o.fake); }
};
static std::map<GlyphKey, Glyph> glyph_cache;
static size_t glyph_bytes;

static const Glyph& get_glyph(Face* face, uint32_t g, int size, int sub, bool bold, bool italic)
{
    int8_t fake = int8_t((bold && !face->bold) | (italic && !face->italic) << 1);
    GlyphKey key{face, g, size, int8_t(sub), fake};
    auto it = glyph_cache.find(key);
    if(it != glyph_cache.end()) return it->second;
    if(glyph_bytes > 6u << 20) glyph_cache.clear(), glyph_bytes = 0;
    Glyph& out = glyph_cache[key];
    if(face->size != size) FT_Set_Char_Size(face->ft, size, size, 72, 72), face->size = size;
    if(FT_Load_Glyph(face->ft, g, FT_LOAD_TARGET_LIGHT | FT_LOAD_NO_BITMAP)) return out;
    FT_GlyphSlot slot = face->ft->glyph;
    if(slot->format != FT_GLYPH_FORMAT_OUTLINE) return out;
    if(fake & 1) FT_Outline_EmboldenXY(&slot->outline, size / 24, 0);
    if(fake & 2) FT_GlyphSlot_Oblique(slot);
    FT_Outline_Translate(&slot->outline, sub * 16, 0);
    if(FT_Render_Glyph(slot, FT_RENDER_MODE_NORMAL)) return out;
    const FT_Bitmap& b = slot->bitmap;
    out.left = slot->bitmap_left;
    out.top = slot->bitmap_top;
    out.w = int(b.width);
    out.h = int(b.rows);
    out.a.resize(size_t(out.w) * size_t(out.h));
    for(int y = 0; y < out.h; y++) memcpy(&out.a[size_t(y * out.w)], b.buffer + y * b.pitch, size_t(out.w));
    glyph_bytes += out.a.size() + 100;
    return out;
}

static void draw_letters(Surface& out, const char* s, const Font& f, float x, float base_y, float size, float ratio, Px color, const Clip& c)
{
    int size26 = max(64, min(int(size * 64 + 0.5f), 400 * 64));
    int by = int(roundf(base_y));
    if(by - size * 1.5f > float(c.y1) || by + size < float(c.y0)) return;
    bool whole = c.rounds.empty();
    if(nameless(s, f)) return;
    while(*s)
    {
        uint32_t cp = next_cp(s), g;
        if(cp == '\t') { x += 4 * size * 0.28f; continue; }
        if(skipped(f, cp)) continue;
        if(cp == 0xa0) cp = ' ';
        Face* face = pick_face(f, cp, g);
        if(!face) continue;
        join(face, s, g);
        float step = (face->advance(g) * size + (f.apart + (cp == ' ' ? f.word_apart : 0)) * size / f.size) * ratio;
        if(cp != ' ' && x < float(c.x1) && x + step + size > float(c.x0))
        {
            float whole_x = floorf(x);
            const Glyph& q = get_glyph(face, g, size26, int((x - whole_x) * 4), f.bold, f.italic);
            int gx = int(whole_x) + q.left, gy = by - q.top;
            for(int y = max(gy, c.y0); y < min(gy + q.h, c.y1); y++)
            {
                const uint8_t* a = &q.a[size_t((y - gy) * q.w)];
                Px* row = out.row(y);
                for(int xx = max(gx, c.x0); xx < min(gx + q.w, c.x1); xx++)
                    if(unsigned k = a[xx - gx])
                    {
                        if(!whole) k = unsigned(float(k) * c.cover(float(xx) + 0.5f, float(y) + 0.5f));
                        over(row[xx], k == 255 ? color : scale(color, k + 1));
                    }
            }
        }
        x += step;
    }
}

// ---------------------------------------------------------------- pictures
struct Picture
{
    float w = 0, h = 0;                 // CSS size
    int bw = 0, bh = 0;
    std::vector<Px> data;
    std::string svg;
    std::string made_for;               // color the cached drawing was made with
    std::unique_ptr<Surface> scaled;    // last size used
    std::unique_ptr<Gif> gif;           // if it moves; its frames go into data
    uint32_t id = 0;
    std::vector<std::string> styles;    // of an inline one: what the page says about each element of it
    float shown_w = 0, shown_h = 0;     // CSS size it has on the page
    bool lacks = false;                 // something that belongs to it is not here yet
    bool whole = false;                 // asked for in full size, since it is shown in several: no more shrinking
    size_t bytes() const { return (data.size() + (svg.empty() && scaled ? scaled->data.size() : 0)) * sizeof(Px); }
};
/** Send a picture again: what we had was too small, or is let go because the reader is elsewhere. */
static void ask_again(const Picture& p, bool larger)
{
    std::string m;
    put<uint32_t>(m, p.id); put<uint32_t>(m, larger);
    say('j', m);
}

static std::string attribute(const std::string& tag, const char* name)
{
    size_t n = strlen(name), i = 0;
    while((i = tag.find(name, i)) != std::string::npos)
    {
        size_t e = i + n;
        if(i && strchr(" \t\r\n", tag[i - 1]) && e + 1 < tag.size() && tag[e] == '=' && (tag[e + 1] == '"' || tag[e + 1] == '\''))
        {
            size_t end = tag.find(tag[e + 1], e + 2);
            return end == std::string::npos ? "" : tag.substr(e + 2, end - e - 2);
        }
        i = e;
    }
    return "";
}
static std::string svg_tag(const std::string& s)
{
    size_t a = s.find("<svg");
    if(a == std::string::npos) return "";
    size_t b = s.find('>', a);
    return b == std::string::npos ? "" : s.substr(a, b - a + 1);
}
static void svg_dimensions(Picture& p)
{
    std::string t = svg_tag(p.svg);
    auto len = [&t](const char* n) {
        std::string v = attribute(t, n);
        return v.find('%') != std::string::npos || v.empty() ? 0.f
             : float(atof(v.c_str())) * (v.find("em") != std::string::npos ? 16.f : 1.f);
    };
    float w = len("width"), h = len("height"), vx, vy, vw = 0, vh = 0;
    std::string vb = attribute(t, "viewBox");
    if(vb.empty()) vb = attribute(t, "viewbox");
    std::replace(vb.begin(), vb.end(), ',', ' ');
    if(sscanf(vb.c_str(), "%f %f %f %f", &vx, &vy, &vw, &vh) != 4) vw = vh = 0;
    if(vw > 0 && vh > 0)
    {
        if(w <= 0 && h <= 0) w = vw, h = vh;
        else if(w <= 0) w = h * vw / vh;
        else if(h <= 0) h = w * vh / vw;
    }
    p.w = w > 0 ? min(w, 4000.f) : 300;
    p.h = h > 0 ? min(h, 4000.f) : 150;
}
static NSVGrasterizer* rasterizer;
static void draw_svg(Picture& p, Surface& out, const std::string& color, const std::string& fill);

static Surface* picture_at(Picture& p, int w, int h, const std::string& color = "#000000", const std::string& fill = "")
{
    std::string key = color + fill;
    if(p.scaled && p.scaled->w == w && p.scaled->h == h && (p.svg.empty() || p.made_for == key)) return p.scaled.get();
    if(p.svg.empty() && p.data.empty())
    {
        if(!p.scaled) return nullptr;
        p.bw = p.scaled->w; p.bh = p.scaled->h;     // only the size last shown was kept
        p.data = std::move(p.scaled->data);
        p.scaled.reset();
    }
    if(p.id && p.svg.empty() && !p.gif && !p.whole && ((float(w) > float(p.bw) * 1.15f && float(p.bw) < p.w) || (float(h) > float(p.bh) * 1.15f && float(p.bh) < p.h)))
    {
        p.whole = true;
        ask_again(p, true);
    }
    if(w < 1 || h < 1 || size_t(w) * size_t(h) > 6u << 20) return nullptr;
    p.scaled.reset(new Surface(w, h));
    p.made_for = key;
    Surface& out = *p.scaled;
    if(!p.svg.empty())
    {
        draw_svg(p, out, color, fill);
        return &out;
    }
    // Averages when shrinking, interpolates when growing; one axis at a time.
    std::vector<Px> mid(size_t(w) * size_t(p.bh));
    auto resample = [](const Px* in, int n, int step, Px* to, int m, int to_step) {
        float ratio = float(n) / float(m), reach = max(ratio, 1.f);
        for(int i = 0; i < m; i++)
        {
            float mid = (float(i) + 0.5f) * ratio, lo = mid - reach / 2, hi = mid + reach / 2, sum = 0, c[4] = {0, 0, 0, 0};
            if(n == m) { to[size_t(i) * size_t(to_step)] = in[size_t(i) * size_t(step)]; continue; }
            for(int j = int(floorf(lo)); float(j) < hi; j++)
            {
                float k = min(hi, float(j + 1)) - max(lo, float(j));
                if(k <= 0) continue;
                Px q = in[size_t(min(max(j, 0), n - 1)) * size_t(step)];
                for(int b = 0; b < 4; b++) c[b] += k * float(q >> (8 * b) & 255);
                sum += k;
            }
            Px q = 0;
            for(int b = 0; b < 4; b++) q |= Px(min(255.f, c[b] / sum + 0.5f)) << (8 * b);
            to[size_t(i) * size_t(to_step)] = q;
        }
    };
    for(int y = 0; y < p.bh; y++) resample(&p.data[size_t(y) * size_t(p.bw)], p.bw, 1, &mid[size_t(y) * size_t(w)], w, 1);
    for(int x = 0; x < w; x++) resample(&mid[size_t(x)], p.bh, w, &out.data[size_t(x)], h, w);
    if(p.id && !p.gif && !p.whole && w <= p.bw && h <= p.bh) std::vector<Px>().swap(p.data);
    return &out;
}

#include "svg.h"
static svg::Outside drawing_needs;                       // see Container
static void draw_svg(Picture& p, Surface& out, const std::string& color, const std::string& fill)
{
    svg::Outside needs = drawing_needs;
    if(p.id) needs.file = nullptr, needs.variable = nullptr;     // a file may not look into the page, or fetch others
    svg::Drawing d(needs);
    d.styles_of_page = p.styles;
    d.given_w = p.shown_w; d.given_h = p.shown_h;
    d.draw(p.svg, out, color, fill);
    p.lacks = d.lacks;
}

// ---------------------------------------------------------------- the page
static std::string hex(const lh::web_color& c)
{
    char s[8];
    snprintf(s, sizeof s, "#%02x%02x%02x", c.red, c.green, c.blue);
    return s;
}
static bool draws(lh::border_style s) { return s != lh::border_style_none && s != lh::border_style_hidden; }

/// <x-frame>: what page.py writes in place of an <iframe>. Style sheets see the frame itself.
class Frame : public lh::html_tag
{
public:
    using lh::html_tag::html_tag;
    void set_tagName(const char*) override { html_tag::set_tagName("iframe"); }
    void parse_attributes() override
    {
        html_tag::parse_attributes();
        if(const char* v = get_attr("width")) map_to_dimension_property(lh::_width_, v);
        if(const char* v = get_attr("height")) map_to_dimension_property(lh::_height_, v);
    }
    void compute_styles(bool recursive) override
    {
        html_tag::compute_styles(recursive);
        // The whole embedded page shows, without a scroll bar of its own.
        if(is_full()) css().set_height(lh::css_length::predef_value()), css().set_min_height(lh::css_length(0, lh::css_units_px)), css().set_max_height(lh::css_length::predef_value());
    }
    /// It shows the embedded page itself, not a box to open it.
    bool is_full() const
    {
        return get_attr("data-full") && css().get_position() != lh::element_position_absolute && css().get_position() != lh::element_position_fixed;
    }
};
/// What frames.py makes of an embedded page: <object data-in=NUMBER><x-html><x-body>.
class Inside : public lh::html_tag
{
public:
    using lh::html_tag::html_tag;
    void set_attr(const char* name, const char* value) override
    {
        html_tag::set_attr(name, value);
        if(!strcmp(name, "data-in")) set_inside(max(1, atoi(value)));
    }
};
class InsideRoot : public lh::html_tag
{
public:
    using lh::html_tag::html_tag;
    void set_tagName(const char* tag) override
    {
        html_tag::set_tagName(tag + 2);
        if(!strcmp(tag, "x-html")) set_pseudo_class(lh::_root_, true);
    }
};

class Container : public lh::document_container
{
  public:
    float view_w = 640, view_h = 422;       // CSS px
    std::map<std::string, int> image_ids;
    std::vector<std::unique_ptr<Picture>> pictures;     // index = id - 1
    std::vector<std::unique_ptr<Picture>> drawings;     // inline <svg>
    std::string base;
    lh::control_data focused;
    float zoom = 1;                         // device px per CSS px

    // -------------------------------------------------------- painting state
    std::vector<std::unique_ptr<Surface>> layers;
    std::vector<float> opacities;
    std::vector<std::vector<lh::mask_layer>> masks;
    std::vector<Matrix> matrices{Matrix()};
    std::string shape_color = "#000000";
    struct Aside                            // a part that is painted by itself first, then put on the page
    {
        int x = 0, y = 0;                   // its corner on the surface below
        std::vector<Matrix> matrices;       // to go back to
        Clip clip;                          // for the surface below
        size_t fences = 0;
        bool turned = false;
        Affine back;                        // from there to here
        Affine there;
        std::vector<Filter> filters;
        Shape shape;
        int blend = lh::mix_blend_mode_normal;
    };
    std::vector<Aside> asides;
    std::vector<const lh::clipping*> fences;        // clips that are left to the surface below
    bool only_letters = false;              // painting what shows a background through its text

    /** Region is in pixels of the current surface; reach is how much further things have to be painted. */
    void open_aside(Box region, const Clip& clip, float reach = 0)
    {
        Aside a;
        a.clip = clip;
        a.x = int(max(floorf(region.x0 - reach), float(clip.x0) - reach));
        a.y = int(max(floorf(region.y0 - reach), float(clip.y0) - reach));
        int x1 = int(min(ceilf(region.x1 + reach), float(clip.x1) + reach)), y1 = int(min(ceilf(region.y1 + reach), float(clip.y1) + reach));
        start_aside(std::move(a), x1 - int(max(floorf(region.x0 - reach), float(clip.x0) - reach)), y1 - int(max(floorf(region.y0 - reach), float(clip.y0) - reach)));
        for(Matrix& m : matrices) m.x -= float(asides.back().x), m.y -= float(asides.back().y);
    }
    void start_aside(Aside a, int w, int h)
    {
        if(w < 1 || h < 1 || size_t(w) * size_t(h) > 5u << 20) w = h = 1;      // out of sight, or too much
        a.matrices = matrices;
        a.fences = fences.size();
        layers.emplace_back(new Surface(w, h));
        asides.push_back(std::move(a));
    }
    void fence(const lh::clipping* chain) { for(; chain; chain = chain->parent()) fences.push_back(chain); }
    std::unique_ptr<Surface> take_layer()
    {
        std::unique_ptr<Surface> top = std::move(layers.back());
        layers.pop_back();
        return top;
    }
    /** Puts the top layer on the one below, k: 0..256. */
    void close_aside(unsigned k = 256, Surface* mask = nullptr)
    {
        std::unique_ptr<Surface> top = take_layer();
        Aside a = std::move(asides.back());
        asides.pop_back();
        matrices = std::move(a.matrices);
        fences.resize(min(a.fences, fences.size()));
        Surface& to = surface();
        const Clip& c = a.clip;
        if(a.turned) { put_turned(*top, to, a.there, a.back, c); return; }
        int x0 = max(max(a.x, c.x0), 0), x1 = min(min(a.x + top->w, c.x1), to.w), y0 = max(max(a.y, c.y0), 0), y1 = min(min(a.y + top->h, c.y1), to.h);
        for(int y = y0; y < y1; y++)
        {
            const Px* from = top->row(y - a.y) - a.x;
            const Px* by = mask ? mask->row(y - a.y) - a.x : nullptr;
            Px* into = to.row(y);
            for(int x = x0; x < x1; x++)
            {
                Px p = from[x];
                if(!p) continue;
                unsigned n = by ? k * ((by[x] >> 24) + 1) >> 8 : k;
                if(n < 256) p = scale(p, n);
                if(a.blend) p = blended(p, into[x], a.blend);
                if(c.rounds.empty()) over(into[x], p);
                else over(into[x], p, c.cover(float(x) + 0.5f, float(y) + 0.5f));
            }
        }
    }

    Surface& surface() { return *layers.back(); }

    static Box place(const lh::position& p, const lh::border_radiuses* r, const Matrix& m, bool snap = true)
    {
        Box b;
        b.x0 = p.x.value() * m.sx + m.x;
        b.y0 = p.y.value() * m.sy + m.y;
        b.x1 = b.x0 + p.width.value() * m.sx;
        b.y1 = b.y0 + p.height.value() * m.sy;
        if(snap)
        {
            bool w = b.x1 - b.x0 > 0.2f, h = b.y1 - b.y0 > 0.2f;
            b.x0 = roundf(b.x0); b.y0 = roundf(b.y0); b.x1 = roundf(b.x1); b.y1 = roundf(b.y1);
            if(w && b.x1 <= b.x0) b.x1 = b.x0 + 1;          // hairlines stay visible
            if(h && b.y1 <= b.y0) b.y1 = b.y0 + 1;
        }
        if(r)
        {
            const lh::pixel_t *v = &r->top_left_x;
            for(int i = 0; i < 4; i++) b.rx[i] = v[2 * i].value() * m.sx, b.ry[i] = v[2 * i + 1].value() * m.sy;
            b.settle();
        }
        return b;
    }
    Clip clip_of(const lh::clipping* chain)
    {
        Surface& s = surface();
        Clip c{0, 0, s.w, s.h, {}};
        for(; chain && (fences.empty() || std::find(fences.begin(), fences.end(), chain) == fences.end()); chain = chain->parent())
        {
            size_t depth = min(size_t(max(chain->transform_depth(), 0)), matrices.size() - 1);
            narrow(c, place(chain->pos(), &chain->radius(), matrices[depth]), chain->clips_x(), chain->clips_y());
        }
        return c;
    }
    static void narrow(Clip& c, const Box& b, bool x = true, bool y = true)
    {
        if(x) c.x0 = max(c.x0, int(max(b.x0, -1e6f))), c.x1 = min(c.x1, int(min(b.x1, 1e6f)));
        if(y) c.y0 = max(c.y0, int(max(b.y0, -1e6f))), c.y1 = min(c.y1, int(min(b.y1, 1e6f)));
        if(b.round && x && y) c.rounds.push_back(b);
    }
    /** Fill a box; color(x, y) gives the premultiplied pixel. */
    template<class F> void fill(const Box& b, const Clip& c, F color)
    {
        int x0 = max(c.x0, int(b.x0)), x1 = min(c.x1, int(ceilf(b.x1)));
        int y0 = max(c.y0, int(b.y0)), y1 = min(c.y1, int(ceilf(b.y1)));
        for(int y = y0; y < y1; y++)
        {
            Px* row = surface().row(y);
            float cy = float(y) + 0.5f;
            bool plain = c.rounds.empty() &&
                         (!b.round || (cy > b.y0 + max(b.ry[0], b.ry[1]) && cy < b.y1 - max(b.ry[2], b.ry[3])));
            if(plain) for(int x = x0; x < x1; x++) over(row[x], color(x, y));
            else for(int x = x0; x < x1; x++)
            {
                float k = b.cover(float(x) + 0.5f, cy);
                if(k > 0 && !c.rounds.empty()) k *= c.cover(float(x) + 0.5f, cy);
                if(k > 0) over(row[x], color(x, y), k);
            }
        }
    }
    const Matrix& now() const { return matrices.back(); }

    // -------------------------------------------------------- fonts
    /** The files of a family that suit a weight and style best; several if they share out the characters. */
    bool choose(Font& f, const std::string& family)
    {
        std::vector<std::pair<int, const lh::font_file*>> found;
        int best = 1 << 20;
        for(auto& file : lh::font_files)
        {
            if(file.family != family) continue;
            int above = file.weight_from - f.weight, below = f.weight - file.weight_to, k = 0;
            if(above > 0) k = f.weight > 500 || (f.weight >= 400 && file.weight_from <= 500) ? above : 2000 + above;
            else if(below > 0) k = f.weight < 400 ? below : 1000 + below;
            if(file.italic != f.italic) k += 10000;
            found.emplace_back(k, &file);
            best = min(best, k);
        }
        std::reverse(found.begin(), found.end());       // of two for the same letters, the later one counts
        for(auto& [k, file] : found)
        {
            if(k != best) continue;
            const std::string from = (file->baseurl.empty() ? base : file->baseurl) + '\0' + file->url;
            WebFont*& w = web_index[from];
            if(!w)
            {
                web_fonts.emplace_back(w = new WebFont);
                w->id = uint32_t(web_fonts.size());
                w->from = from;
            }
            f.web.push_back({w, file->weight_from >= 600, file->italic, file->ranges});
        }
        return !found.empty();
    }
    lh::uint_ptr create_font(const lh::font_description& d, const lh::document* doc, lh::font_metrics* fm) override
    {
        auto f = new Font;
        f->size = max(1.f, d.size.value());
        f->bold = d.weight >= 600;
        f->weight = max(100, min((int(d.weight) + 50) / 100 * 100, 900));
        f->italic = d.style == lh::font_style_italic;
        std::string all = d.family;
        for(char& ch : all) ch = char(tolower(ch));
        // First family we have a likeness of.
        size_t i = 0;
        int like = -1;              // what a font of the page looks like by its name, until it is here
        f->base = -1;
        while(i <= all.size() && f->base < 0)
        {
            size_t e = all.find(',', i);
            if(e == std::string::npos) e = all.size();
            std::string n = all.substr(i, e - i);
            i = e + 1;
            const size_t n0 = n.find_first_not_of(" \"'"), n1 = n.find_last_not_of(" \"'");
            n = n0 == std::string::npos ? std::string() : n.substr(n0, n1 - n0 + 1);
            if(n.find(" icons") != std::string::npos || n.find(" symbols") != std::string::npos) f->words = true;     // Material Icons, Google Symbols
            const bool ours = !lh::font_files.empty() && choose(*f, n);
            auto has = [&n](const char* w) { return n.find(w) != std::string::npos; };
            if(has("mono") || has("courier") || has("consol") || has("menlo") || has("terminal")) f->base = MONO + f->bold;
            else if(has("sans") || has("arial") || has("helvetica") || has("verdana") || has("system") || has("segoe") ||
                    has("roboto") || has("tahoma") || has("inter") || has("ubuntu")) f->base = SANS;
            else if(has("serif") || has("times") || has("georgia") || has("garamond") || has("palatino") || has("cambria") || has("charter"))
                f->base = SERIF + f->bold;
            if(ours && f->base >= 0) { if(like < 0) like = f->base; f->base = -1; }
        }
        if(f->base < 0) f->base = like;
        for(uint32_t cp = 0; cp < 128 && !f->web.empty(); cp++)
            while(f->start[cp] < min(f->web.size(), size_t(255)) && !f->web[f->start[cp]].has(cp)) f->start[cp]++;
        if(f->base <= SANS) f->base = SANS + f->bold + 2 * f->italic;
        if(!faces[size_t(f->base)]->ft) f->base = SANS;
        FT_Face ff = faces[size_t(f->base)]->ft;
        for(auto& c : f->web)       // the first one that is here sets the height of the lines
            if(c.file->state == WebFont::READY && (c.has('x') || !f->web[0].has('x')))
                if(Face* face = c.file->cut(f->weight, c.bold, c.italic)) { ff = face->ft; break; }
        float em = ff && ff->units_per_EM ? f->size / float(ff->units_per_EM) : f->size / 1000;
        f->ascent = ff ? float(ff->ascender) * em : f->size * 0.9f;
        f->descent = ff ? float(-ff->descender) * em : f->size * 0.22f;
        f->apart = d.letter_spacing;
        f->word_apart = d.word_spacing;
        f->lines = d.decoration_line;
        f->line_style = d.decoration_style;
        f->line_color = d.decoration_color;
        f->thick = max(1.f / zoom, f->size / 16);
        if(fm)
        {
            fm->font_size = f->size;
            fm->ascent = f->ascent;
            fm->descent = f->descent;
            fm->height = f->ascent + f->descent;
            fm->x_height = f->size * 0.52f;
            fm->ch_width = text_width("0", *f) - f->apart;
            fm->sub_shift = f->size / 5;
            fm->super_shift = f->size / 3;
            fm->draw_spaces = d.decoration_line != lh::text_decoration_line_none;
            if(!d.decoration_thickness.is_predefined())
            {
                lh::css_length t = d.decoration_thickness;
                f->thick = max(1.f / zoom, float(doc->to_pixels(t, *fm, d.size).value()));
            }
        }
        return lh::uint_ptr(f);
    }
    void delete_font(lh::uint_ptr f) override { delete reinterpret_cast<Font*>(f); }
    lh::pixel_t text_width(const char* text, lh::uint_ptr f) override { return ::text_width(text, *reinterpret_cast<Font*>(f)); }
    static float text_width(const char* text, const Font& f) { return ::text_width(text, f); }

    void letters(const char* s, const Font& f, float x, float base_y, Px color, const Clip& c)
    {
        const Matrix& m = now();
        draw_letters(surface(), s, f, x, base_y, f.size * m.sy, m.sy > 0 ? m.sx / m.sy : 1, color, c);
    }
    void draw_text(lh::uint_ptr, const char* text, const lh::draw_text_opt& o) override
    {
        auto& f = *reinterpret_cast<Font*>(o.font);
        if(!o.color.alpha && !only_letters) return;
        const lh::web_color text_color = only_letters ? lh::web_color(0, 0, 0) : o.color;
        const Matrix& m = now();
        Clip c = clip_of(o.clip);
        float top = o.pos.y.value() * m.sy + m.y, x = o.pos.x.value() * m.sx + m.x;
        float base_y = top + (o.pos.height.value() - f.descent) * m.sy;
        if(top > float(c.y1) + f.size * m.sy || top + (o.pos.height.value() + f.size) * m.sy < float(c.y0)) return;
        letters(text, f, x, base_y, px(text_color), c);
        if(f.lines && o.pos.width.value() > 0)
        {
            lh::web_color lc = only_letters || f.line_color.is_current_color ? text_color : f.line_color;
            auto line = [&](float dy) {
                float t = max(1.f, roundf(f.thick * m.sy)), y = roundf(base_y + dy * m.sy);
                Box b{floorf(x), y, ceilf(x + o.pos.width.value() * m.sx), y + t};
                int dash = f.line_style == lh::text_decoration_style_dashed ? int(4 * t) : f.line_style == lh::text_decoration_style_dotted ? int(2 * t) : 0;
                Px p = px(lc);
                fill(b, c, [=](int px_x, int) { return dash && px_x / (dash / 2) % 2 ? 0 : p; });
            };
            if(f.lines & lh::text_decoration_line_underline) line(f.size * 0.11f);
            if(f.lines & lh::text_decoration_line_line_through) line(-f.size * 0.28f);
            if(f.lines & lh::text_decoration_line_overline) line(-f.ascent * 0.95f);
        }
    }
    void draw_text_shadow(lh::uint_ptr, const char* text, const lh::text_shadow_paint& s, const lh::draw_text_opt& o) override
    {
        if(only_letters || s.color.alpha < 40 || s.blur.value() > 3) return;        // wide glows: not worth the time
        auto& f = *reinterpret_cast<Font*>(o.font);
        const Matrix& m = now();
        letters(text, f, (o.pos.x + s.x).value() * m.sx + m.x,
                (o.pos.y + s.y).value() * m.sy + m.y + (o.pos.height.value() - f.descent) * m.sy, px(s.color), clip_of(o.clip));
    }
    lh::pixel_t pt_to_px(float pt) const override { return pt * 96 / 72; }
    lh::pixel_t get_default_font_size() const override { return 16; }
    const char* get_default_font_name() const override { return "sans-serif"; }

    // -------------------------------------------------------- pictures
    lh::uint_ptr load_image(const std::string& src, const std::string& from, bool) override
    {
        const std::string key = (from.empty() ? base : from) + '\0' + src;
        auto it = image_ids.find(key);
        if(it != image_ids.end()) return lh::uint_ptr(it->second);
        pictures.emplace_back(new Picture);
        int id = image_ids[key] = int(pictures.size());
        pictures.back()->id = uint32_t(id);
        std::string m;
        put<uint32_t>(m, uint32_t(id));
        say('i', m + key);
        return lh::uint_ptr(id);
    }
    void get_image_size(lh::uint_ptr id, lh::size& sz) override
    {
        sz.width = sz.height = 0;
        if(id < 1 || size_t(id) > pictures.size()) return;
        sz.width = pictures[size_t(id) - 1]->w;
        sz.height = pictures[size_t(id) - 1]->h;
    }
    void paint_picture(const lh::background_layer& l, Picture& p, const Clip& outer, const std::string& color, const std::string& fillc = "")
    {
        const Matrix& m = now();
        Box tile = place(l.origin_box, nullptr, m, true), area = place(l.border_box, &l.border_radius, m);
        Clip c = outer;
        narrow(c, place(l.clip_box, nullptr, m));
        int w = int(tile.x1 - tile.x0), h = int(tile.y1 - tile.y0), ox = int(tile.x0), oy = int(tile.y0);
        if(w < 1 || h < 1) return;
        bool rx = l.repeat == lh::background_repeat_repeat || l.repeat == lh::background_repeat_repeat_x;
        bool ry = l.repeat == lh::background_repeat_repeat || l.repeat == lh::background_repeat_repeat_y;
        if(!rx) c.x0 = max(c.x0, ox), c.x1 = min(c.x1, ox + w);
        if(!ry) c.y0 = max(c.y0, oy), c.y1 = min(c.y1, oy + h);
        if(c.x0 >= c.x1 || c.y0 >= c.y1) return;
        Surface* s = picture_at(p, w, h, color, fillc);
        if(s)
            fill(area, c, [=](int x, int y) {
                int u = x - ox, v = y - oy;
                if(u < 0 || u >= w) u = ((u % w) + w) % w;
                if(v < 0 || v >= h) v = ((v % h) + h) % h;
                return s->row(v)[u];
            });
        else if(!p.data.empty())    // enormous: sample what is needed
            fill(area, c, [&p, ox, oy, w, h](int x, int y) {
                int64_t u = ((x - ox) % w + w) % w, v = ((y - oy) % h + h) % h;
                return p.data[size_t(v * p.bh / h) * size_t(p.bw) + size_t(u * p.bw / w)];
            });
    }
    void draw_image(lh::uint_ptr, const lh::background_layer& l, lh::uint_ptr id, const lh::clipping* clip) override
    {
        if(only_letters) return;
        if(id >= 1 && size_t(id) <= pictures.size()) paint_picture(l, *pictures[size_t(id) - 1], clip_of(clip), "#000000");
    }
    lh::uint_ptr svg_load(const char* code) override
    {
        drawings.emplace_back(new Picture);
        drawings.back()->svg = code;
        svg_dimensions(*drawings.back());
        ask_for_parts(drawings.back()->svg);
        return lh::uint_ptr(drawings.size());
    }
    /** Icons are often one line that names a part of a file: ask for the file now, not when it is painted. */
    void ask_for_parts(const std::string& code)
    {
        for(size_t at = code.find("href="); at != std::string::npos; at = code.find("href=", at + 5))
        {
            const size_t open = code.rfind('<', at);
            if(open == std::string::npos || (code.compare(open, 4, "<use") && code.compare(open, 6, "<image"))) continue;
            const char quote = at + 5 < code.size() ? code[at + 5] : 0;
            const size_t from = at + (quote == '"' || quote == '\'' ? 6 : 5);
            const size_t to = from > at + 5 ? code.find(quote, from) : code.find_first_of(" >", from);
            if(to == std::string::npos) return;
            std::string src = svg::entities(code.substr(from, to - from));
            if(code[open + 1] == 'u') src.resize(min(src.find('#'), src.size()));
            if(!src.empty()) load_image(src, "", false);
        }
    }
    void svg_style(lh::uint_ptr id, std::vector<std::string> styles) override
    {
        if(id < 1 || size_t(id) > drawings.size() || drawings[size_t(id) - 1]->styles == styles) return;
        drawings[size_t(id) - 1]->styles = std::move(styles);
        drawings[size_t(id) - 1]->scaled.reset();
    }
    /** What drawings refer to: pictures, and parts of other files or of other drawings on the page. */
    void help_drawings()
    {
        drawing_needs.picture = [this](const std::string& src) -> Picture* {
            Picture* p = pictures[size_t(load_image(src, "", false)) - 1].get();
            return p->bytes() || !p->svg.empty() ? p : nullptr;
        };
        drawing_needs.file = [this](const std::string& file, const std::string& id) -> const std::string* {
            if(!file.empty())
            {
                const Picture& p = *pictures[size_t(load_image(file, "", false)) - 1];
                return p.svg.empty() ? nullptr : &p.svg;
            }
            for(const std::string& what : {"id=\"" + id + "\"", "id='" + id + "'", "id=" + id})
                for(auto& d : drawings) if(d->svg.find(what) != std::string::npos) return &d->svg;
            return nullptr;
        };
    }
    lh::size svg_size(lh::uint_ptr id) override
    {
        if(id < 1 || size_t(id) > drawings.size()) return {};
        return {drawings[size_t(id) - 1]->w, drawings[size_t(id) - 1]->h};
    }
    void svg_draw(lh::uint_ptr, lh::uint_ptr id, const lh::position& pos, const lh::web_color& color, const lh::svg_paint& paint,
                  const lh::clipping* clip) override
    {
        if(only_letters) return;
        if(id < 1 || size_t(id) > drawings.size()) return;
        lh::background_layer l;
        l.border_box = l.clip_box = l.origin_box = pos;
        l.repeat = lh::background_repeat_no_repeat;
        std::string f = paint.type == lh::svg_paint::paint_none ? "none"
                      : paint.type == lh::svg_paint::paint_color ? hex(paint.color.is_current_color ? color : paint.color) : "";
        Picture& p = *drawings[size_t(id) - 1];
        if(p.shown_w != pos.width.value() || p.shown_h != pos.height.value()) p.scaled.reset(), p.shown_w = pos.width.value(), p.shown_h = pos.height.value();
        paint_picture(l, p, clip_of(clip), hex(color), f);
    }

    // -------------------------------------------------------- boxes
    void draw_solid_fill(lh::uint_ptr, const lh::background_layer& l, const lh::web_color& color, const lh::clipping* clip) override
    {
        if(only_letters) return;
        if(!color.alpha) return;
        Clip c = clip_of(clip);
        narrow(c, place(l.clip_box, nullptr, now()));
        Px p = px(color);
        fill(place(l.border_box, &l.border_radius, now()), c, [p](int, int) { return p; });
    }
    typedef std::vector<lh::background_layer::color_point> Stops;
    /** 256 colors along the gradient, premultiplied. */
    static std::vector<Px> ramp(const Stops& stops)
    {
        std::vector<Px> out(257);
        size_t k = 0;
        for(int i = 0; i <= 256 && !stops.empty(); i++)
        {
            float t = float(i) / 256;
            while(k + 1 < stops.size() && stops[k + 1].offset <= t) k++;
            const auto &a = stops[k], &b = stops[min(k + 1, stops.size() - 1)];
            float u = b.offset > a.offset ? min(1.f, max(0.f, (t - a.offset) / (b.offset - a.offset))) : 0;
            Px p = px(a.color), q = px(b.color), r = 0;
            for(int s = 0; s < 32; s += 8) r |= Px(float(p >> s & 255) * (1 - u) + float(q >> s & 255) * u + 0.5f) << s;
            out[size_t(i)] = r;
        }
        return out;
    }
    template<class F> void gradient(const lh::background_layer& l, const Stops& stops, const lh::clipping* clip, F where)
    {
        if(only_letters) return;
        if(stops.empty()) return;
        const Matrix& m = now();
        Clip c = clip_of(clip);
        narrow(c, place(l.clip_box, nullptr, m));
        std::vector<Px> colors = ramp(stops);
        float w = l.origin_box.width.value(), h = l.origin_box.height.value(), ox = l.origin_box.x.value(), oy = l.origin_box.y.value();
        if(w <= 0 || h <= 0) return;
        bool rx = l.repeat == lh::background_repeat_repeat || l.repeat == lh::background_repeat_repeat_x;
        bool ry = l.repeat == lh::background_repeat_repeat || l.repeat == lh::background_repeat_repeat_y;
        const Px* table = colors.data();
        fill(place(l.border_box, &l.border_radius, m), c, [=](int px_x, int px_y) -> Px {
            float x = (float(px_x) + 0.5f - m.x) / m.sx - ox, y = (float(px_y) + 0.5f - m.y) / m.sy - oy;
            if(x < 0 || x >= w) { if(!rx && (x < -1 || x > w + 1)) return 0; if(rx) x -= floorf(x / w) * w; }
            if(y < 0 || y >= h) { if(!ry && (y < -1 || y > h + 1)) return 0; if(ry) y -= floorf(y / h) * h; }
            float t = where(x + ox, y + oy);
            return table[t <= 0 ? 0 : t >= 1 ? 256 : int(t * 256)];
        });
    }
    void draw_linear_gradient(lh::uint_ptr, const lh::background_layer& l, const lh::background_layer::linear_gradient& g,
                              const lh::clipping* clip) override
    {
        float dx = g.end.x - g.start.x, dy = g.end.y - g.start.y, n = dx * dx + dy * dy, sx = g.start.x, sy = g.start.y;
        if(n <= 0) n = 1;
        gradient(l, g.color_points, clip, [=](float x, float y) { return ((x - sx) * dx + (y - sy) * dy) / n; });
    }
    void draw_radial_gradient(lh::uint_ptr, const lh::background_layer& l, const lh::background_layer::radial_gradient& g,
                              const lh::clipping* clip) override
    {
        float cx = g.position.x, cy = g.position.y, rx = max(g.radius.x, 0.01f), ry = max(g.radius.y, 0.01f);
        gradient(l, g.color_points, clip, [=](float x, float y) { x = (x - cx) / rx; y = (y - cy) / ry; return sqrtf(x * x + y * y); });
    }
    void draw_conic_gradient(lh::uint_ptr, const lh::background_layer& l, const lh::background_layer::conic_gradient& g,
                             const lh::clipping* clip) override
    {
        float cx = g.position.x, cy = g.position.y, turn = g.angle / 360;
        gradient(l, g.color_points, clip, [=](float x, float y) {
            float t = atan2f(x - cx, cy - y) / 6.2831853f - turn;
            return t - floorf(t);
        });
    }
    void draw_borders(lh::uint_ptr, const lh::borders& b, const lh::position& pos, bool, const lh::clipping* clip) override
    {
        if(only_letters) return;
        const Matrix& m = now();
        const lh::border* side[4] = {&b.top, &b.right, &b.bottom, &b.left};
        float w[4];
        Px color[4];
        bool any = false, same = true;
        for(int i = 0; i < 4; i++)
        {
            float v = side[i]->width.value() * (i % 2 ? m.sx : m.sy);
            w[i] = v > 0 && draws(side[i]->style) ? max(1.f, roundf(v)) : 0;
            color[i] = px(side[i]->color);
            if(w[i] > 0 && color[i]) any = true;
        }
        if(!any) return;
        for(int i = 1; i < 4; i++) same = same && color[i] == color[0] && side[i]->style == side[0]->style;
        same = same && side[0]->style != lh::border_style_dashed && side[0]->style != lh::border_style_dotted && side[0]->style != lh::border_style_double;
        Box out = place(pos, &b.radius, m), in = out;
        in.x0 += w[3]; in.x1 -= w[1]; in.y0 += w[0]; in.y1 -= w[2];
        for(int i = 0; i < 4; i++)
        {
            in.rx[i] = max(0.f, in.rx[i] - w[i == 0 || i == 3 ? 3 : 1]);
            in.ry[i] = max(0.f, in.ry[i] - w[i < 2 ? 0 : 2]);
        }
        in.settle();
        Clip c = clip_of(clip);
        int x0 = max(c.x0, int(out.x0)), x1 = min(c.x1, int(out.x1)), y0 = max(c.y0, int(out.y0)), y1 = min(c.y1, int(out.y1));
        float top = max(in.ry[0], in.ry[1]), bottom = max(in.ry[2], in.ry[3]);
        auto shade = [&](float x, float y) -> Px {
            if(same) return color[0];
            float d[4] = {w[0] > 0 ? (y - out.y0) / w[0] : 1e9f, w[1] > 0 ? (out.x1 - x) / w[1] : 1e9f,
                          w[2] > 0 ? (out.y1 - y) / w[2] : 1e9f, w[3] > 0 ? (x - out.x0) / w[3] : 1e9f};
            int s = int(std::min_element(d, d + 4) - d);
            auto st = side[s]->style;
            if(st == lh::border_style_double && w[s] >= 3 && d[s] > 0.34f && d[s] < 0.66f) return 0;
            if(st == lh::border_style_dashed || st == lh::border_style_dotted)
            {
                float along = s % 2 ? y - out.y0 : x - out.x0, unit = w[s] * (st == lh::border_style_dashed ? 3.f : 1.f);
                if(int(along / unit) % 2) return 0;
            }
            return color[s];
        };
        for(int y = y0; y < y1; y++)
        {
            Px* row = surface().row(y);
            float cy = float(y) + 0.5f;
            bool middle = cy > in.y0 + top && cy < in.y1 - bottom, inside_y = cy > in.y0 && cy < in.y1;
            for(int x = x0; x < x1; x++)
            {
                float cx = float(x) + 0.5f, k = out.cover(cx, cy);
                if(inside_y && cx > in.x0 && cx < in.x1)
                {
                    if(middle) { x = max(x, int(in.x1) - 1); continue; }
                    k *= 1 - in.cover(cx, cy);
                }
                if(k <= 0) continue;
                if(!c.rounds.empty()) k *= c.cover(cx, cy);
                if(same) { over(row[x], color[0], k); continue; }
                for(int q = 0; q < 4; q++)      // diagonal joins, and triangles made of borders
                {
                    Px p = shade(float(x) + (q & 1 ? 0.75f : 0.25f), float(y) + (q & 2 ? 0.75f : 0.25f));
                    if(p == shade(cx, cy) && q == 0 && p == shade(float(x) + 0.75f, float(y) + 0.75f) &&
                       p == shade(float(x) + 0.25f, float(y) + 0.75f)) { over(row[x], p, k); break; }
                    over(row[x], p, k / float(4 - q) );
                }
            }
        }
    }
    void draw_box_shadow(lh::uint_ptr, const lh::position& box, const lh::border_radiuses& radius, const lh::shadow_paint& s,
                         const lh::clipping* clip) override
    {
        if(only_letters) return;
        if(s.color.alpha < 6) return;
        const Matrix& m = now();
        Box b = place(box, &radius, m);
        float blur = max(1.f, s.blur.value() * m.sy), grow = s.spread.value() * m.sy * (s.inset ? -1.f : 1.f);
        Box t = b;
        t.x0 += s.x.value() * m.sx - grow; t.x1 += s.x.value() * m.sx + grow;
        t.y0 += s.y.value() * m.sy - grow; t.y1 += s.y.value() * m.sy + grow;
        if(t.empty() && !s.inset) return;
        float r = max(0.f, b.rx[0] + (b.rx[0] > 0 ? grow : 0)), hw = (t.x1 - t.x0) / 2, hh = (t.y1 - t.y0) / 2;
        float mx = (t.x0 + t.x1) / 2, my = (t.y0 + t.y1) / 2;
        r = min(r + blur / 2, max(0.f, min(hw, hh)));
        Px color = px(s.color);
        auto strength = [=](float x, float y) {     // distance to a rounded box, softened
            float qx = fabsf(x - mx) - hw + r, qy = fabsf(y - my) - hh + r;
            float ax = max(qx, 0.f), ay = max(qy, 0.f);
            float d = sqrtf(ax * ax + ay * ay) + min(max(qx, qy), 0.f) - r;
            float k = min(1.f, max(0.f, 0.5f - d / (2 * blur)));
            return k * k * (3 - 2 * k);
        };
        Clip c = clip_of(clip);
        if(s.inset) narrow(c, b);
        else narrow(c, Box{floorf(t.x0 - blur), floorf(t.y0 - blur), ceilf(t.x1 + blur), ceilf(t.y1 + blur)});
        for(int y = c.y0; y < c.y1; y++)
        {
            Px* row = surface().row(y);
            float cy = float(y) + 0.5f;
            for(int x = c.x0; x < c.x1; x++)
            {
                float cx = float(x) + 0.5f, k = strength(cx, cy);
                bool in = cx > b.x0 && cx < b.x1 && cy > b.y0 && cy < b.y1;
                if(s.inset) k = 1 - k;
                else if(in)
                {
                    float own = b.cover(cx, cy);
                    if(own >= 1) { if(!b.round) x = int(b.x1) - 1; continue; }
                    k *= 1 - own;
                }
                if(!c.rounds.empty()) k *= c.cover(cx, cy);
                over(row[x], color, k);
            }
        }
    }
    void draw_list_marker(lh::uint_ptr, const lh::list_marker& k, const lh::clipping* clip) override
    {
        if(k.image_id && *k.image_id >= 1 && size_t(*k.image_id) <= pictures.size() && pictures[size_t(*k.image_id) - 1]->w > 0)
        {
            lh::background_layer l;
            l.border_box = l.clip_box = l.origin_box = k.pos;
            l.repeat = lh::background_repeat_no_repeat;
            draw_image(0, l, *k.image_id, clip);
            return;
        }
        Box b = place(k.pos, nullptr, now());
        Px p = px(k.color);
        float r = (b.x1 - b.x0) / 2;
        if(k.marker_type != lh::list_style_type_square)
        {
            if(k.marker_type != lh::list_style_type_disc && k.marker_type != lh::list_style_type_circle) return;
            for(int i = 0; i < 4; i++) b.rx[i] = b.ry[i] = r;
            b.settle();
        }
        bool ring = k.marker_type == lh::list_style_type_circle;
        float cx = (b.x0 + b.x1) / 2, cy = (b.y0 + b.y1) / 2;
        fill(b, clip_of(clip), [=](int x, int y) { return ring && hypotf(float(x) + 0.5f - cx, float(y) + 0.5f - cy) < r - 1.2f ? 0 : p; });
    }
    void draw_combobox_marker(lh::uint_ptr, const lh::position& pos, const lh::web_color& color, const lh::clipping* clip) override
    {
        if(only_letters) return;
        Box b = place(pos, nullptr, now());
        Px p = px(color);
        float h = max(4.f, (b.x1 - b.x0) * 0.6f), my = (b.y0 + b.y1) / 2, mx = (b.x0 + b.x1) / 2;
        b.y0 = floorf(my - h / 2); b.y1 = b.y0 + h;
        fill(b, clip_of(clip), [=](int x, int y) { return fabsf(float(x) + 0.5f - mx) < (b.y1 - float(y)) * 0.8f ? p : 0; });
    }
    void tick(const lh::position& pos, bool on, bool off_limits, const lh::clipping* clip, bool ring)
    {
        if(only_letters) return;
        Box b = place(pos, nullptr, now());
        float s = min(b.x1 - b.x0, b.y1 - b.y0);
        b.x0 = roundf((b.x0 + b.x1 - s) / 2); b.x1 = b.x0 + s;
        b.y0 = roundf((b.y0 + b.y1 - s) / 2); b.y1 = b.y0 + s;
        for(int i = 0; i < 4; i++) b.rx[i] = b.ry[i] = ring ? s / 2 : 2;
        b.settle();
        Box in = b;
        in.x0++; in.y0++; in.x1--; in.y1--;
        for(int i = 0; i < 4; i++) in.rx[i] = in.ry[i] = ring ? s / 2 - 1 : 1.5f;
        in.settle();
        Clip c = clip_of(clip);
        Px edge = off_limits ? px(190, 190, 190, 255) : on ? px(0, 95, 184, 255) : px(118, 118, 118, 255);
        fill(b, c, [=](int, int) { return edge; });
        if(!on || ring) fill(in, c, [=](int, int) { return px(255, 255, 255, 255); });
        if(!on) return;
        if(ring)
        {
            Box dot = b;
            float k = s * 0.27f;
            dot.x0 += k; dot.y0 += k; dot.x1 -= k; dot.y1 -= k;
            for(int i = 0; i < 4; i++) dot.rx[i] = dot.ry[i] = s;
            dot.settle();
            fill(dot, c, [=](int, int) { return edge; });
            return;
        }
        fill(in, c, [=](int x, int y) -> Px {
            float u = (float(x) + 0.5f - b.x0) / s, v = (float(y) + 0.5f - b.y0) / s;
            auto near_line = [&](float ax, float ay, float bx, float by) {
                float t = min(1.f, max(0.f, ((u - ax) * (bx - ax) + (v - ay) * (by - ay)) / ((bx - ax) * (bx - ax) + (by - ay) * (by - ay))));
                return hypotf(u - ax - t * (bx - ax), v - ay - t * (by - ay));
            };
            float d = min(near_line(.22f, .52f, .42f, .72f), near_line(.42f, .72f, .78f, .28f)) * s;
            return d < 1.1f ? px(255, 255, 255, 255) : 0;
        });
    }
    void draw_checkbox(lh::uint_ptr, const lh::position& p, bool on, bool off, const lh::clipping* c) override { tick(p, on, off, c, false); }
    void draw_radio(lh::uint_ptr, const lh::position& p, bool on, bool off, const lh::clipping* c) override { tick(p, on, off, c, true); }

    // -------------------------------------------------------- groups
    Box here(const lh::position& p) { return place(p, nullptr, now()); }
    void push_opacity(lh::uint_ptr, float k, const lh::position& bounds) override
    {
        opacities.push_back(k);
        Surface& to = surface();
        open_aside(here(bounds), Clip{0, 0, to.w, to.h, {}});
    }
    void pop_opacity(lh::uint_ptr) override
    {
        unsigned k = unsigned(min(1.f, max(0.f, opacities.back())) * 256);
        opacities.pop_back();
        close_aside(k);
    }
    void push_mask(lh::uint_ptr, const std::vector<lh::mask_layer>& l, const lh::position& bounds) override
    {
        masks.push_back(l);
        Surface& to = surface();
        open_aside(here(bounds), Clip{0, 0, to.w, to.h, {}});
    }
    void pop_mask(lh::uint_ptr) override
    {
        std::vector<lh::mask_layer> ms = std::move(masks.back());
        masks.pop_back();
        layers.emplace_back(new Surface(surface().w, surface().h));     // the mask itself
        for(size_t i = ms.size(); i-- > 0;)
        {
            lh::background_layer l;
            lh::position far;
            far.x = far.y = -1e5f;
            far.width = far.height = 2e5f;
            l.border_box = far;
            l.clip_box = ms[i].no_clip ? far : ms[i].clip_box;
            l.origin_box = ms[i].origin_box;
            l.repeat = ms[i].repeat;
            lh::background source;
            source.m_image.push_back(ms[i].source);
            const bool letters_before = only_letters;
            only_letters = false;
            source.draw_layer(0, 0, l, this, nullptr);
            only_letters = letters_before;
        }
        std::unique_ptr<Surface> mask = take_layer();
        close_aside(256, mask.get());
    }
    void push_transform(lh::uint_ptr, const lh::transform_matrix& t, const lh::position& bounds, const lh::clipping* clip) override
    {
        const Matrix m = now();
        const float a = float(t.xx), b = float(t.yx), c = float(t.xy), d = float(t.yy);
        if(fabsf(b) + fabsf(c) < 1e-3f && a > 0 && d > 0)      // only moved or resized: painted right in its place
        {
            Matrix n;
            n.sx = m.sx * a; n.sy = m.sy * d;
            n.x = m.x + m.sx * float(t.x0); n.y = m.y + m.sy * float(t.y0);
            matrices.push_back(n);
            turns.push_back(false);
            return;
        }
        turns.push_back(true);
        Aside out;
        out.turned = true;
        out.clip = clip_of(clip);
        const float k = min(max(sqrtf(fabsf(a * d - b * c)), 0.1f), 4.f);
        Matrix n = m;
        n.sx *= k; n.sy *= k; n.x = n.y = 0;
        // from pixels of the layer to pixels of the page
        Affine css{1 / n.sx, 0, 0, 1 / n.sy, 0, 0}, turn{a, b, c, d, float(t.x0), float(t.y0)}, page{m.sx, 0, 0, m.sy, m.x, m.y};
        Affine there = page.after(turn).after(css), back;
        Box region = place(bounds, nullptr, n);
        if(there.inverse(back))                 // only what will be seen
        {
            float x0 = 1e9f, y0 = 1e9f, x1 = -1e9f, y1 = -1e9f, x, y;
            for(int i = 0; i < 4; i++)
            {
                back.move(float(i & 1 ? out.clip.x1 : out.clip.x0), float(i & 2 ? out.clip.y1 : out.clip.y0), x, y);
                x0 = min(x0, x); x1 = max(x1, x); y0 = min(y0, y); y1 = max(y1, y);
            }
            region.x0 = max(region.x0, floorf(x0) - 1); region.x1 = min(region.x1, ceilf(x1) + 1);
            region.y0 = max(region.y0, floorf(y0) - 1); region.y1 = min(region.y1, ceilf(y1) + 1);
        }
        out.there = there.after(Affine{1, 0, 0, 1, region.x0, region.y0});
        out.there.inverse(out.back);
        n.x = -region.x0; n.y = -region.y0;
        start_aside(std::move(out), int(region.x1 - region.x0), int(region.y1 - region.y0));
        fence(clip);
        matrices.push_back(n);
    }
    std::vector<char> turns;
    void pop_transform(lh::uint_ptr) override
    {
        if(turns.empty()) return;
        const bool turned = turns.back();
        turns.pop_back();
        if(turned) close_aside();
        else if(matrices.size() > 1) matrices.pop_back();
    }
    void push_blend(lh::uint_ptr, lh::mix_blend_mode mode, const lh::position& bounds, const lh::clipping* clip) override
    {
        open_aside(here(bounds), clip_of(clip));
        fence(clip);
        asides.back().blend = mode;
    }
    void pop_blend(lh::uint_ptr) override { close_aside(); }
    void push_effects(lh::uint_ptr, const lh::paint_effects& e, const lh::position& border, const lh::position& bounds, const lh::clipping* clip) override
    {
        const float k = now().sx;
        std::vector<Filter> filters = read_filters(e.filter, e.font_size, k);
        float reach = 0;
        for(auto& f : filters) reach += ceilf(f.reach());
        open_aside(here(bounds), clip_of(clip), min(reach, 400.f));
        fence(clip);
        asides.back().filters = std::move(filters);
        asides.back().shape = read_shape(e.clip_path, place(border, nullptr, now(), false), e.font_size, k);
    }
    void pop_effects(lh::uint_ptr) override
    {
        for(auto& f : asides.back().filters) f.apply(surface());
        asides.back().shape.cut(surface());
        close_aside();
    }
    void filter_backdrop(lh::uint_ptr, const lh::paint_effects& e, const lh::position& border, const lh::border_radiuses& radius,
                         const lh::clipping* clip) override
    {
        if(only_letters) return;
        std::vector<Filter> filters = read_filters(e.backdrop, e.font_size, now().sx);
        if(filters.empty()) return;
        Box b = place(border, &radius, now());
        Clip c = clip_of(clip);
        narrow(c, b);
        float reach = 0;
        for(auto& f : filters) reach += ceilf(f.reach());
        const int pad = int(min(reach, 60.f));
        Surface& to = surface();
        int x0 = max(c.x0 - pad, 0), y0 = max(c.y0 - pad, 0), x1 = min(c.x1 + pad, to.w), y1 = min(c.y1 + pad, to.h);
        if(c.x0 >= c.x1 || c.y0 >= c.y1 || x0 >= x1 || y0 >= y1) return;
        Surface part(x1 - x0, y1 - y0);
        for(int y = y0; y < y1; y++) memcpy(part.row(y - y0), to.row(y) + x0, size_t(x1 - x0) * 4);
        for(auto& f : filters) f.apply(part, true);
        for(int y = c.y0; y < c.y1; y++)
        {
            Px* into = to.row(y);
            const Px* from = part.row(y - y0) - x0;
            for(int x = c.x0; x < c.x1; x++)
            {
                const float n = c.rounds.empty() ? 1 : c.cover(float(x) + 0.5f, float(y) + 0.5f);
                if(n >= 0.996f) into[x] = from[x];
                else if(n > 0.004f) into[x] = scale(from[x], unsigned(n * 256)) + scale(into[x], 256 - unsigned(n * 256));
            }
        }
    }
    bool begin_text_clip(const lh::position& bounds) override
    {
        if(only_letters) return false;
        Surface& to = surface();
        open_aside(here(bounds), Clip{0, 0, to.w, to.h, {}});
        return true;
    }
    void middle_text_clip() override
    {
        layers.emplace_back(new Surface(surface().w, surface().h));
        only_letters = true;
    }
    void end_text_clip() override
    {
        only_letters = false;
        std::unique_ptr<Surface> mask = take_layer();
        close_aside(256, mask.get());
    }

    // -------------------------------------------------------- the rest of the interface
    void set_caption(const char*) override {}
    void set_base_url(const char*) override {}      // browser.py has put the right one in already
    void link(const std::shared_ptr<lh::document>&, const lh::element::ptr&) override {}
    void on_anchor_click(const char*, const lh::element::ptr&) override {}
    void on_mouse_event(const lh::element::ptr&, lh::mouse_event) override {}
    void set_cursor(const char*) override {}
    void transform_text(std::string& text, lh::text_transform t) override
    {
        bool start = true;
        std::string out;
        out.reserve(text.size());
        for(const char* at = text.c_str(); *at;)
        {
            uint32_t c = next_cp(at);
            const bool word = c >= 128 ? c != 0xa0 && (c < 0x2000 || c > 0x206f) : isalnum(int(c)) || c == '\'';
            if(t == lh::text_transform_uppercase || (t == lh::text_transform_capitalize && start)) c = other_case(c, true);
            else if(t == lh::text_transform_lowercase) c = other_case(c, false);
            start = !word;
            put_utf8(out, c);
        }
        text = std::move(out);
    }
    std::vector<std::pair<char, std::string>> later;        // messages that came while waiting for CSS
    int sheets = 0;
    void import_css(std::string& text, const std::string& url, std::string& from) override
    {
        text.clear();
        if(++sheets > 60) return;
        say('c', (from.empty() ? base : from) + '\0' + url);
        for(;;)
        {
            char type;
            std::string body;
            hear(type, body);
            if(type != 'C') { later.emplace_back(type, body); continue; }
            Reader r{body};
            from = r.text();
            text = r.rest();
            return;
        }
    }
    void get_viewport(lh::position& v) const override
    {
        v.x = v.y = 0;
        v.width = view_w;
        v.height = view_h;
    }
    lh::element::ptr create_element(const char* tag, const lh::string_map& attrs, const std::shared_ptr<lh::document>& d) override
    {
        if(!strcmp(tag, "x-frame")) return std::make_shared<Frame>(d);
        if(!strcmp(tag, "x-html") || !strcmp(tag, "x-body")) return std::make_shared<InsideRoot>(d);
        if(!strcmp(tag, "object") && attrs.count("data-in")) return std::make_shared<Inside>(d);
        return nullptr;
    }
    void get_media_features(lh::media_features& m) const override
    {
        m.type = lh::media_type_screen;
        m.width = m.device_width = view_w;
        m.height = m.device_height = view_h;
        m.color = 8;
        m.color_index = m.monochrome = 0;
        m.resolution = 96;
        m.hover = m.any_hover = lh::media_hover_none;
        m.pointer = m.any_pointer = lh::media_pointer_coarse;
    }
    void get_language(std::string& l, std::string& c) const override { l = "en"; c = "en-US"; }
    void on_focus_change(const lh::element::ptr&, const char*, lh::control_type, const lh::control_data& d) override { focused = d; }
};

static Container box;
static std::shared_ptr<lh::document> doc;
static float laid_width, page_w, page_h;
static int view_top = 0, view_height = 0;    // what is on the screen, see 'Y'
static uint32_t load_serial;
static std::unordered_map<int, lh::element::ptr> fields;
static std::set<int> flows;             // pictures whose own size decides where things go
static std::unordered_map<int, std::vector<lh::position>> spots;       // where pictures are seen
static std::unordered_map<int, float> first_at;  // and the first place of each, seen or not
struct Bar                              // a part that stays when the page scrolls
{
    std::weak_ptr<lh::render_item> item;
    lh::position box;                   // where it is on the page
    float top, end;                     // where it stops on the screen, and where on the page it has to stay behind
    float foot = -1, start = 0;         // the same at the bottom: how far from there it stops (-1: it does not), and what it stays below
    bool side = false;                  // a menu beside the text, painted without the page
};
static std::vector<Bar> bars;
struct Side                             // a part of the page that scrolls sideways
{
    std::weak_ptr<lh::render_item> item;
    lh::position box;                   // what is seen of it
    std::string name;                   // finds it again when the page is built anew
};
static std::vector<Side> sides;
static std::vector<Side> wells;         // and the few that scroll up and down by themselves: lists in a bar at the bottom of the screen
static std::map<std::string, float> slid, sunk_to;      // how far the reader moved them
static double layout_ms;                // how long the last layout took

static double now_ms()
{
    timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return double(t.tv_sec) * 1e3 + double(t.tv_nsec) / 1e6;
}

/** Something that keeps turning, blinking or going back and forth. It is played like a moving picture. */
struct Mover
{
    std::weak_ptr<lh::element> el;
    lh::position box;                   // it never leaves this
};
constexpr uint32_t MOVERS = 1u << 30;   // their numbers begin here, after those of pictures
static std::vector<Mover> movers;
static double opened;                   // when this page did
/** All the places it gets to. */
static bool reach_of(const lh::element::ptr& el, lh::position& out)
{
    if(el->renders().empty()) return false;
    auto item = el->renders().front().lock();
    if(!item) return false;
    const lh::position place = item->get_placement();
    lh::position b = item->pos();
    b += item->get_paddings();
    b += item->get_borders();
    const float x = (place.x - item->pos().x).value(), y = (place.y - item->pos().y).value();
    float x0 = 1e9f, y0 = 1e9f, x1 = -1e9f, y1 = -1e9f;
    const auto time = el->motion_time();
    for(int i = 0; i <= 12; i++)
    {
        el->move_to(double(time.second) + double(time.first) * 0.999 * i / 12);
        lh::transform_matrix t{};
        const bool turned = item->has_paint_transform() && item->compute_paint_transform(x, y, t);
        for(int c = 0; c < 4; c++)
        {
            const double u = double(x + (c & 1 ? b.right() : b.x).value()), v = double(y + (c & 2 ? b.bottom() : b.y).value());
            const float px_x = float(turned ? t.xx * u + t.xy * v + t.x0 : u), px_y = float(turned ? t.yx * u + t.yy * v + t.y0 : v);
            x0 = min(x0, px_x); x1 = max(x1, px_x); y0 = min(y0, px_y); y1 = max(y1, px_y);
        }
    }
    if(el->motion_count() < 0) el->move_to((now_ms() - opened) / 1000);
    out.x = x0 - 2; out.y = y0 - 2; out.width = x1 - x0 + 4; out.height = y1 - y0 + 4;
    return x1 > x0 && y1 > y0;
}

/** Something that fades or slides in once, or that a script or the pointer changed. */
struct Coming
{
    std::weak_ptr<lh::element> el;
    lh::position box;
    double start, takes;                // start below 0: when it is on the screen
    double* began;                      // where to remember that, in began_at
};
constexpr uint32_t COMING = MOVERS + (1u << 20);
static std::vector<Coming> coming;
static double coming_due;               // when the next picture of them is needed, or 0
static bool stand_still;                // the user does not want anything to move
static std::map<std::string, std::vector<std::unique_ptr<double>>> began_at;    // survives when the page is built anew
struct Looks { float opacity; lh::transform_vector transform; };
static std::unordered_map<uint64_t, Looks> looked;      // elements that change slowly, by their place in the tree
static bool same_transform(const lh::transform_vector& a, const lh::transform_vector& b)
{
    if(a.size() != b.size()) return false;
    for(size_t i = 0; i < a.size(); i++)
    {
        const auto &p = a[i], &q = b[i];
        if(p.type != q.type || p.a != q.a || p.b != q.b || p.c != q.c || p.d != q.d || p.e != q.e || p.f != q.f ||
           p.tx.val() != q.tx.val() || p.ty.val() != q.ty.val() || p.tx.units() != q.tx.units() || p.ty.units() != q.ty.units()) return false;
    }
    return true;
}
static void find_coming(const lh::element::ptr& el, uint64_t place, std::unordered_map<uint64_t, Looks>& looks,
                        std::map<std::string, size_t>& seen, std::vector<Coming>& out, bool apart = false, int depth = 0)
{
    if(depth > 500 || el->is_text() || el->css().get_display() == lh::display_none) return;
    place = (place ^ uint64_t(el->tag())) * 1099511628211u;
    if(!apart)
        for(auto& b : bars) if(auto item = b.item.lock()) apart = apart || item->src_el() == el;
    if(!stand_still && el->transition_time() >= 0.05f && looks.size() < 4000)
    {
        const auto rest = el->at_rest();
        auto before = looked.find(place);
        if(before != looked.end() && !el->is_animated() && !el->renders().empty() &&
           (fabsf(before->second.opacity - rest.first) > 0.05f || !same_transform(before->second.transform, rest.second)))
            el->start_transition(before->second.opacity, before->second.transform);
        looks[place] = Looks{rest.first, rest.second};
    }
    if(el->is_animated() && el->motion_count() >= 0)
    {
        const auto time = el->motion_time();
        Coming c{el, {}, -1, double(time.second) + double(time.first) * double(el->motion_count()), nullptr};
        bool known = false;
        if(!el->motion_name().empty())      // the same one may be here again, in a page that was built anew
        {
            const char *id = el->get_attr("id"), *cls = el->get_attr("class");
            const std::string key = el->motion_name() + '\n' + el->get_tagName() + '\n' + (id ? id : "") + '\n' + (cls ? cls : "");
            auto& times = began_at[key];
            const size_t n = seen[key]++;
            known = n < times.size();
            if(!known) times.emplace_back(new double(-1));
            c.began = times[n].get();
            c.start = *c.began;
        }
        for(auto& old : coming) if(!c.began && old.el.lock() == el) c.start = old.start;
        const double now = now_ms() / 1000;
        size_t area = 0;
        for(auto& o : out) area += size_t(o.box.width.value() * o.box.height.value() * box.zoom * box.zoom);
        bool plays = !stand_still && !apart && out.size() < 24 && (c.start < 0 || now < c.start + c.takes) && reach_of(el, c.box);
        if(plays)
        {
            const float right = min(c.box.right().value(), page_w);
            c.box.x = max(c.box.x.value(), 0.f); c.box.width = right - c.box.x.value();
            const float size = c.box.width.value() * c.box.height.value() * box.zoom * box.zoom, top = float(view_top) / box.zoom;
            plays = c.box.width.value() > 1 && size < 135000 && size + float(area) < 270000 &&
                    c.box.bottom().value() > top && c.box.y.value() < top + box.view_h;
        }
        if(plays)
        {
            el->move_to(c.start < 0 ? 0 : now - c.start);
            out.push_back(c);
        }
        else
        {
            if(c.began && c.start < 0) *c.began = 0;
            el->finish_motion();
        }
    }
    uint64_t n = 0;
    for(auto& c : el->children()) find_coming(c, (place + ++n) * 1099511628211u, looks, seen, out, apart, depth + 1);
}

struct Rects
{
    std::string out;
    std::string marks;
    std::string places;                 // where pictures are: number, y, and how large they are shown; some are in several
    uint32_t count = 0, marked = 0;
    std::set<int> placed;
    void rect(std::string& s, const lh::position& p) const
    {
        put<float>(s, p.x.value() * box.zoom); put<float>(s, p.y.value() * box.zoom);
        put<float>(s, p.width.value() * box.zoom); put<float>(s, p.height.value() * box.zoom);
    }
    static bool cut(lh::position& p, const lh::position& by)
    {
        float x0 = max(p.x.value(), by.x.value()), x1 = min(p.right().value(), by.right().value());
        float y0 = max(p.y.value(), by.y.value()), y1 = min(p.bottom().value(), by.bottom().value());
        p.x = x0; p.y = y0; p.width = x1 - x0; p.height = y1 - y0;
        return x1 - x0 > 1 && y1 - y0 > 1;
    }
    /** Boxes of an element; for an inline one holding blocks or pictures, those of its content. */
    void boxes(const lh::element::ptr& el, std::vector<lh::position>& list, int depth = 0)
    {
        size_t before = list.size();
        for(auto& weak : el->renders())
            if(auto r = weak.lock()) r->get_rendering_boxes([&](const lh::position& p) {
                if(p.width.value() > 1 && p.height.value() > 1 && list.size() < 40) list.push_back(p); }, false);
        if(depth < 6 && (list.size() == before || el->css().get_display() == lh::display_inline))
            for(auto& c : el->children())
                if(!c->is_text() && c->css().get_visibility() == lh::visibility_visible) boxes(c, list, depth + 1);
    }
    void walk(const lh::element::ptr& el, lh::position clip, int depth)
    {
        if(depth > 500 || el->is_text()) return;
        const auto& css = el->css();
        const char *id = el->get_attr("id"), *t = el->get_attr("data-t"), *name = el->get_attr("name"), *type = t ? el->get_attr("type") : nullptr;
        // Many a page draws its own box to tick, and lays the real one over it, unseen.
        const bool ticks = type && !strcmp(el->get_tagName(), "input") && (!strcmp(type, "checkbox") || !strcmp(type, "radio"));
        if(css.get_display() == lh::display_none || (css.get_opacity() < 0.02f && !ticks)) return;
        if(css.get_visibility() == lh::visibility_visible)
        {
            bool h1 = !strcmp(el->get_tagName(), "h1"), main = !strcmp(el->get_tagName(), "main");
            if(((id && *id) || h1 || main || (name && !strcmp(el->get_tagName(), "a"))) && marked < 4000)
            {
                std::vector<lh::position> l;
                boxes(el, l);
                float y = l.empty() ? el->get_placement().y.value() : l[0].y.value();
                auto add = [&](const std::string& n) { marks += n; marks += '\0'; put<float>(marks, y * box.zoom); marked++; };
                if(h1 || main) add(h1 ? "\1h1" : "\1main");
                if(id && *id) add(id);
                else if(name && *name) add(name);
            }
            if(el->is_animated() && el->motion_count() < 0 && movers.size() < 40)
            {
                Mover m{el, {}};
                if(reach_of(el, m.box) && cut(m.box, clip) && m.box.width.value() * m.box.height.value() * box.zoom * box.zoom < 160000) movers.push_back(m);
            }
            for(auto& weak : el->renders())
            {
                auto r = weak.lock();
                if(r && r->can_scroll_vertically() && wells.size() < 20 && r->get_max_v_scroll().value() > 6)
                {
                    Side s{r, r->get_placement(), {}};
                    if(cut(s.box, clip) && s.box.width.value() > 50 && s.box.height.value() > 30) wells.push_back(s);
                }
                if(!r || !r->can_scroll_horizontally() || sides.size() >= 60) continue;
                Side s{r, r->get_placement(), {}};
                if((r->get_max_h_scroll() - r->get_min_h_scroll()).value() > 6 && cut(s.box, clip) && s.box.width.value() > 50 && s.box.height.value() > 14) sides.push_back(s);
            }
            if(!strcmp(el->get_tagName(), "img"))
            {
                const char* src = el->get_attr("src");
                auto it = box.image_ids.find(box.base + '\0' + (src ? src : ""));
                lh::position seen = el->get_placement();
                const bool spot = it != box.image_ids.end() && cut(seen, clip) && spots[it->second].size() < 20;
                if(spot) spots[it->second].push_back(seen);
                // The first place counts even if it is out of sight: a picture that slides in is there by then.
                const bool first = it != box.image_ids.end() && placed.insert(it->second).second;
                if(first) first_at[it->second] = el->get_placement().y.value();
                if(first || spot)
                {
                    const lh::position p = el->get_placement();
                    put<uint32_t>(places, uint32_t(it->second)); put<float>(places, p.y.value() * box.zoom);
                    put<float>(places, p.width.value() * box.zoom); put<float>(places, p.height.value() * box.zoom);
                }
            }
            const Frame* frame = t ? dynamic_cast<const Frame*>(el.get()) : nullptr;
            if(t && count < 5000 && !(frame && (frame->is_full() || frame->get_attr("data-live"))))
            {
                std::vector<lh::position> l;
                boxes(el, l);
                std::string part;
                uint32_t n = 0;
                for(auto& p : l) if(cut(p, clip)) rect(part, p), n++;
                if(n)
                {
                    int number = atoi(t);
                    fields[number] = el;
                    put<uint32_t>(out, uint32_t(number)); put<uint32_t>(out, n);
                    out += part;
                    count++;
                }
            }
        }
        if(!narrow(el, clip)) return;
        for(auto& c : el->children()) walk(c, clip, depth + 1);
    }
    /** Leaves of clip what an element with overflow lets through. False if that is nothing. */
    bool narrow(const lh::element::ptr& el, lh::position& clip)
    {
        const auto& css = el->css();
        if(css.get_overflow_x() == lh::overflow_visible && css.get_overflow_y() == lh::overflow_visible) return true;
        std::vector<lh::position> l;
        boxes(el, l, 9);
        if(l.size() == 1)
        {
            lh::position p = l[0];
            if(css.get_overflow_y() == lh::overflow_visible) p.y = clip.y, p.height = clip.height;
            if(css.get_overflow_x() == lh::overflow_visible) p.x = clip.x, p.width = clip.width;
            cut(clip, p);
            return true;
        }
        return !l.empty() || css.get_overflow_y() == lh::overflow_visible       // then what is inside shows below it
               || css.get_display() == lh::display_inline || css.get_display() == lh::display_contents;
    }
};

/** The words of the page in one string, small letters, and which place each of them has. */
struct Words
{
    Rects r;
    std::string text;
    std::vector<std::pair<size_t, lh::position>> places;    // where in the string a word starts
    static std::string small(const std::string& s)
    {
        std::string out;
        for(size_t i = 0; i < s.size(); i++)
        {
            unsigned char c = s[i], d = i + 1 < s.size() ? s[i + 1] : 0;
            if(c >= 'A' && c <= 'Z') out += char(c + 32);
            else if(c == 0xc2 && d == 0xa0) out += ' ', i++;                                    // no-break space
            else if(c == 0xc2 && d == 0xad) i++;                                                // soft hyphen
            else if(c == 0xc3 && d >= 0x80 && d <= 0x9e && d != 0x97) out += char(c), out += char(d + 32), i++;     // A with accents
            else if((c == 0xc4 && d >= 0x80 && d <= 0xb7) || (c == 0xc5 && d >= 0x8a && d <= 0xb7)) out += char(c), out += char(d | 1), i++;
            else if(c == 0xc5 && d >= 0xb9 && d <= 0xbd && d % 2) out += char(c), out += char(d + 1), i++;
            else if(c == 0xce && d >= 0x91 && d <= 0x9f) out += char(c), out += char(d + 32), i++;      // Greek
            else if(c == 0xce && d >= 0xa0 && d <= 0xa9) out += char(0xcf), out += char(d - 32), i++;
            else if(c == 0xd0 && d >= 0x90 && d <= 0x9f) out += char(c), out += char(d + 32), i++;      // Cyrillic
            else if(c == 0xd0 && d >= 0xa0 && d <= 0xaf) out += char(0xd1), out += char(d - 32), i++;
            else out += char(c);
        }
        return out;
    }
    void gap(char c) { if(!text.empty() && text.back() != '\n' && (c == '\n' || text.back() != ' ')) text += c; }
    void walk(const lh::element::ptr& el, lh::position clip, int depth)
    {
        if(depth > 500 || text.size() > 4000000) return;
        const auto& css = el->css();
        if(css.get_display() == lh::display_none || css.get_opacity() < 0.02f) return;
        if(el->is_text())
        {
            if(css.get_visibility() != lh::visibility_visible) return;
            std::string s;
            el->get_text(s);
            s = small(s);
            if(s.find_first_not_of(" \t\r\n\f") == std::string::npos) { gap(' '); return; }
            std::vector<lh::position> l;
            r.boxes(el, l);
            if(l.empty() || !Rects::cut(l[0], clip)) return;
            places.emplace_back(text.size(), l[0]);
            text += s;
            return;
        }
        const bool block = css.get_display() != lh::display_inline && css.get_display() != lh::display_contents;
        if(block || el->tag() == lh::_br_) gap(block ? '\n' : ' ');
        if(!r.narrow(el, clip)) return;
        for(auto& c : el->children()) walk(c, clip, depth + 1);
        if(block) gap('\n');
    }
};

static bool scripts_ask;
/** What getComputedStyle has to tell about an element, as far as the style sheets decide it. */
static std::string looks_of(const lh::element::ptr& el)
{
    const auto& css = el->css();
    std::string s;
    char b[96];
    const auto say = [&](const char* name, const std::string_view value) { s += name; s += ':'; s += value; s += ';'; };
    const auto color = [&](const char* name, const lh::web_color& c)
    {
        if(c.alpha == 255) snprintf(b, sizeof b, "rgb(%d, %d, %d)", c.red, c.green, c.blue);
        else snprintf(b, sizeof b, "rgba(%d, %d, %d, %.3g)", c.red, c.green, c.blue, c.alpha / 255.0);
        say(name, b);
    };
    const auto number = [&](const char* name, float v, const char* unit) { snprintf(b, sizeof b, "%.5g%s", v, unit); say(name, b); };
    say("display", lh::style_display_strings[css.get_display()]);
    say("position", lh::element_position_strings[css.get_position()]);
    say("float", lh::element_float_strings[css.get_float()]);
    say("visibility", lh::visibility_strings[css.get_visibility()]);
    say("overflowX", lh::overflow_strings[css.get_overflow_x()]);
    say("overflowY", lh::overflow_strings[css.get_overflow_y()]);
    say("overflow", lh::overflow_strings[css.get_overflow_y()]);
    say("textAlign", lh::text_align_strings[css.get_text_align()]);
    say("whiteSpace", lh::white_space_strings[css.get_white_space()]);
    say("textTransform", lh::text_transform_strings[css.get_text_transform()]);
    say("boxSizing", lh::box_sizing_strings[css.get_box_sizing()]);
    if(css.get_display() == lh::display_flex || css.get_display() == lh::display_inline_flex) say("flexDirection", lh::flex_direction_strings[css.get_flex_direction()]);
    number("fontSize", css.get_font_size().value(), "px");
    if(!css.line_height().css_value.is_predefined()) number("lineHeight", css.line_height().computed_value.value(), "px");
    number("opacity", css.get_opacity(), "");
    if(css.get_position() != lh::element_position_static && css.get_z_index()) number("zIndex", float(css.get_z_index()), "");
    color("color", css.get_color());
    color("backgroundColor", css.get_bg().m_color);
    return s;
}
/** Where the elements are that the page's scripts ask about, in CSS pixels: the box with its borders, as
 *  getBoundingClientRect has it, then borders, padding and margins (left, top, right, bottom), and for
 *  those with an "s" after their number how they look. */
static void measure(const lh::element::ptr& el, std::string& out, Rects& r, int depth = 0)
{
    if(depth > 500 || el->is_text()) return;
    const bool gone = el->css().get_display() == lh::display_none;
    if(const char* n = el->get_attr("data-jsn"))
    {
        const bool styled = n[strspn(n, "0123456789")] == 's';
        if(gone && !styled) return;
        lh::position p = el->get_placement();
        lh::margins edges[3] = {};
        std::shared_ptr<lh::render_item> item;
        for(auto& weak : el->renders()) if((item = weak.lock())) break;
        if(item && !gone) edges[0] = item->get_borders(), edges[1] = item->get_paddings(), edges[2] = item->get_margins();
        std::vector<lh::position> l;
        const bool line = el->css().get_display() == lh::display_inline && el->css().get_position() != lh::element_position_absolute && el->css().get_float() == lh::float_none;
        if(!line && !gone)
        {
            p.width = max(0.f, p.width.value()); p.height = max(0.f, p.height.value());
            p.x -= edges[0].left + edges[1].left; p.width += edges[0].left + edges[1].left + edges[0].right + edges[1].right;
            p.y -= edges[0].top + edges[1].top; p.height += edges[0].top + edges[1].top + edges[0].bottom + edges[1].bottom;
        }
        if(gone) p = lh::position();
        else if(line || p.width.value() <= 0) r.boxes(el, l);
        if(!l.empty())
        {
            float x0 = 1e9f, y0 = 1e9f, x1 = -1e9f, y1 = -1e9f;
            for(auto& q : l)
                x0 = min(x0, q.x.value()), y0 = min(y0, q.y.value()), x1 = max(x1, q.right().value()), y1 = max(y1, q.bottom().value());
            p.x = x0; p.y = y0; p.width = x1 - x0; p.height = y1 - y0;
        }
        put<uint32_t>(out, uint32_t(atoi(n)));
        put<float>(out, p.x.value()); put<float>(out, p.y.value()); put<float>(out, p.width.value()); put<float>(out, p.height.value());
        for(auto& e : edges)
            put<float>(out, e.left.value()), put<float>(out, e.top.value()), put<float>(out, e.right.value()), put<float>(out, e.bottom.value());
        const std::string looks = styled ? looks_of(el) : std::string();
        put<uint16_t>(out, uint16_t(looks.size()));
        out += looks;
    }
    if(!gone) for(auto& c : el->children()) measure(c, out, r, depth + 1);
}

/** Does this box show anything that could lie on top of something else? */
static bool shows(const std::shared_ptr<lh::render_item>& item)
{
    const auto el = item->src_el();
    if(el->is_root() || el->is_body()) return false;                // behind everything
    for(auto up = el; up; up = up->parent())
        if(up->css().get_opacity() < 0.02f) return false;
    if(el->is_text()) return !el->is_white_space();
    if(el->is_replaced()) return true;
    const auto& css = el->css();
    if(css.get_bg().m_color.alpha > 12 || !css.get_bg().m_image.empty()) return true;
    const auto& b = css.get_borders();
    for(const lh::css_border* side : {&b.left, &b.right, &b.top, &b.bottom})
        if(draws(side->style) && side->width.val() > 0 && side->color.alpha > 12) return true;
    return false;
}
/** What lies on top at places of the page, for links and fields. */
struct Tops
{
    std::map<const lh::element*, int> numbers;
    Tops() { for(auto& f : fields) numbers[f.second.get()] = f.first; }
    int target(lh::element::ptr el) const
    {
        for(; el; el = el->parent())
        {
            auto it = numbers.find(el.get());
            if(it != numbers.end()) return it->second;
        }
        return -1;
    }
    lh::element::ptr top(float x, float y) const
    {
        const lh::pixel_t px(x / box.zoom), py(y / box.zoom);
        return doc->root_render()->get_element_by_point(px, py, px, py, px, py, [&](const std::shared_ptr<lh::render_item>& item) {
            return target(item->src_el()) >= 0 || shows(item); });
    }
    /** Nothing but what it stands on is there with target n. */
    bool free(int n, float x, float y) const
    {
        auto it = fields.find(n);
        if(it == fields.end()) return false;
        const auto on_top = top(x, y);
        bool so = !on_top || target(on_top) == n;
        for(auto up = it->second; up && !so; up = up->parent()) so = up == on_top;
        return so;
    }
};
/** Does something after it slide over it? "position: relative" on the rest of the page does that to a sticky picture. */
static bool goes_under(const lh::element::ptr& el, const lh::position& at)
{
    const auto parent = el->parent();
    if(!parent) return false;
    const int own = el->css().get_z_index();
    if(own < 0) return true;
    bool after = false;
    for(auto& c : parent->children())
    {
        if(c == el) { after = true; continue; }
        if(c->is_text() || c->css().get_display() == lh::display_none) continue;
        const auto where = c->css().get_position();
        const int z = c->css().get_z_index();
        if(where == lh::element_position_static || where == lh::element_position_sticky || c->css().was_fixed() || z < own || (z == own && !after)) continue;
        const lh::position p = c->get_placement();
        if(p.bottom().value() > at.bottom().value() + 1 && p.x.value() < at.right().value() && p.right().value() > at.x.value()) return true;
    }
    return false;
}
static bool scrolls_inside(const lh::element::ptr& el, int depth = 0)
{
    if(depth > 200 || el->is_text() || el->css().get_display() == lh::display_none) return false;
    for(auto& weak : el->renders())
        if(auto r = weak.lock(); r && r->can_scroll_vertically() && r->get_max_v_scroll().value() > 6) return true;
    for(auto& c : el->children()) if(scrolls_inside(c, depth + 1)) return true;
    return false;
}
/** How much of the screen a bar at its bottom may take. One with a list to scroll was opened by the reader, such as the songs of a player. */
static float most_of_screen(const lh::element::ptr& el)
{
    return box.view_h * (!scripts_ask ? .15f : el->css().was_fixed() && scrolls_inside(el) ? 1.f : .35f);
}
/** Is there nothing to see or press in it? A place for an advertisement that did not come, for example. */
static bool hollow(const lh::element::ptr& el, int depth = 0)
{
    if(depth > 200) return false;
    if(el->is_text())
    {
        std::string words;
        el->get_text(words);
        return words.find_first_not_of(" \t\r\n") == std::string::npos;
    }
    const auto& css = el->css();
    if(css.get_display() == lh::display_none) return true;
    if(el->get_attr("data-t") || lh::is_one_of(el->tag(), lh::_img_, lh::_input_) || !strcmp(el->get_tagName(), "svg") || !strcmp(el->get_tagName(), "canvas") ||
       !strcmp(el->get_tagName(), "iframe") || !strcmp(el->get_tagName(), "progress") || !strcmp(el->get_tagName(), "video")) return false;
    for(auto& b : css.get_bg().m_image) if(b.type == lh::image::type_url) return false;
    for(auto& c : el->children()) if(!hollow(c, depth + 1)) return false;
    return true;
}
/** Finds the parts that stay in sight: headers, bars at the bottom, menus at the side, and larger parts with room for them. */
static void find_bars(const lh::element::ptr& el, bool inside, int depth = 0)
{
    if(depth > 500 || el->is_text() || bars.size() >= 8) return;
    const auto& css = el->css();
    if(css.get_display() == lh::display_none || css.get_opacity() < 0.5f) return;
    const bool fixed = css.was_fixed(), sticky = css.get_position() == lh::element_position_sticky && !inside;
    const bool below = css.get_offsets().top.is_predefined();
    if((fixed || sticky) && css.get_visibility() == lh::visibility_visible && !(below && css.get_offsets().bottom.is_predefined()) && !el->renders().empty())
        if(auto r = el->renders().front().lock())
        {
            std::vector<lh::position> l;
            r->get_rendering_boxes([&](const lh::position& p) { l.push_back(p); }, false);
            const float w = l.empty() ? 0 : l[0].width.value(), h = l.empty() ? 0 : l[0].height.value();
            if(l.size() == 1 && h >= 8 && l[0].x.value() > -1 && l[0].right().value() <= page_w + 1)
            {
                Bar b{r, l[0], -1, page_h};
                const auto far = [&](const lh::css_length& from) { return doc->to_pixels(from, css.get_font_metrics(), box.view_h).value(); };
                const bool wide = w >= page_w * 0.5f;
                const bool large = wide && !below && h > box.view_h * 0.25f;
                b.side = !wide || large;
                if(below) b.foot = fixed ? page_h - b.box.bottom().value() : far(css.get_offsets().bottom);
                else b.top = fixed ? b.box.y.value() : far(css.get_offsets().top);
                if(sticky)
                    if(auto parent = el->parent())
                    {
                        std::vector<lh::position> around;
                        if(!parent->renders().empty())
                            if(auto pr = parent->renders().front().lock())
                                pr->get_rendering_boxes([&](const lh::position& p) { around.push_back(p); }, false);
                        if(around.size() == 1) b.end = around[0].bottom().value(), b.start = around[0].y.value();
                    }
                int same = 0;
                for(auto& other : bars) same += other.side == b.side && (other.foot >= 0) == below;
                bool stays;
                if(b.side)      // a menu beside the text, or a large part: if there is room, and nothing lies on it
                {
                    // Of a long menu, the end stays: that way all of it can be reached.
                    if(!wide && b.top + h > box.view_h) b.top = box.view_h - h;
                    stays = !below && same < 4 && w >= 40 && h >= 60 && b.top + h <= box.view_h + 1 && h <= box.view_h * 2.4f &&
                            page_h > max(box.view_h, h) * 1.1f && (!large || sticky || h <= box.view_h * 0.4f) &&
                            css.get_display() != lh::display_table_cell && css.get_transform().empty() && !goes_under(el, b.box);
                    const Tops tops;
                    for(float at : {.1f, .5f, .9f})
                        for(float down : {.1f, .5f, .9f})
                        {
                            if(!stays) break;
                            auto on = tops.top((b.box.x.value() + w * at) * box.zoom, (b.box.y.value() + h * down) * box.zoom);
                            const auto first = on;
                            while(on && on != el) on = on->parent();
                            auto up = el;
                            while(!on && up && up != first) up = up->parent();      // what it stands on shows through
                            stays = on || !first || up;
                        }
                }
                // Without scripts a notice can not be closed, so then only what is really small stays.
                else if(below) stays = same < 1 && b.foot > -1 && b.foot + h <= most_of_screen(el) && page_h > box.view_h;
                else stays = same < 3 && b.top + h >= 8 && b.top + h <= box.view_h * 0.3f;
                if(b.foot < 0 && below) b.foot = 0;
                if(stays && below && fixed && hollow(el)) stays = false;
                if(stays)
                {
                    bars.push_back(b);
                    if(b.side) lh::left_out.push_back(r.get());
                    return;
                }
            }
        }
    if(css.get_overflow_y() != lh::overflow_visible && el->tag() != lh::_html_ && el->tag() != lh::_body_) inside = true;
    for(auto& c : el->children()) find_bars(c, inside, depth + 1);
}

/** Backgrounds and pictures of a set size can arrive without moving anything. */
static void find_flows(const lh::element::ptr& el, int depth = 0)
{
    if(depth > 500 || el->is_text()) return;
    const auto& css = el->css();
    if(css.get_display() == lh::display_none) return;
    if(css.get_list_style_image_id()) flows.insert(int(*css.get_list_style_image_id()));
    if(el->tag() == lh::_img_ || el->tag() == lh::_input_)
    {
        auto set = [](const lh::css_length& l) { return !l.is_predefined() && l.units() != lh::css_units_percentage; };
        const char* src = el->get_attr("src");
        if(src && !(set(css.get_width()) && set(css.get_height())))
        {
            auto it = box.image_ids.find(box.base + '\0' + src);
            if(it != box.image_ids.end()) flows.insert(it->second);
        }
    }
    for(auto& c : el->children()) find_flows(c, depth + 1);
}
/** Boxes about as tall as the screen that cut off a scrolling area inside them: that one is laid out in
    full, so they have to let it through. Returns how far down such areas reach; opened tells of any change. */
static bool shut;      // <html> was opened for an earlier content, and would not be for this one
static float open_up(const lh::element::ptr& el, bool& opened, bool inside = false, int depth = 0)
{
    if(depth > 500 || el->is_text() || el->css().get_display() == lh::display_none) return 0;
    float reach = 0;
    const auto& css = el->css();
    inside = inside || (css.is_unrolled() && el->tag() != lh::_html_ && el->tag() != lh::_body_);
    for(auto& c : el->children()) reach = max(reach, open_up(c, opened, inside, depth + 1));
    const lh::position p = el->get_placement();
    const float bottom = p.bottom().value();
    if(!depth && css.is_opened()) shut = reach <= bottom + 1 || p.height.value() < box.view_h * 0.5f;
    if(css.get_overflow_y() == lh::overflow_visible) return inside ? max(reach, bottom) : reach;
    if(reach <= bottom + 1) return inside ? bottom : reach;
    if(p.height.value() < box.view_h * 0.5f) return inside ? bottom : 0;    // a small box may hide what it likes
    el->css().unroll();
    opened = true;
    return reach;
}
/** Bars fixed to the bottom of the screen: they go below the end of the page, not over the middle of it. */
static std::vector<std::pair<std::weak_ptr<lh::render_item>, float>> sunk;     // with how far they were moved
static void find_feet(const lh::element::ptr& el, std::vector<std::shared_ptr<lh::render_item>>& feet, float& tall, int depth = 0)
{
    if(depth > 500 || el->is_text()) return;
    const auto& css = el->css();
    if(css.get_display() == lh::display_none) return;
    if(css.was_fixed() && css.get_offsets().top.is_predefined() && !css.get_offsets().bottom.is_predefined() && !el->renders().empty())
        if(auto r = el->renders().front().lock())
        {
            lh::position p = r->get_placement();
            const float up = box.view_h - p.y.value();
            if(p.width.value() >= page_w * 0.5f && up > 0 && (up <= box.view_h * 0.35f || up <= most_of_screen(el)))
            {
                feet.push_back(r);
                tall = max(tall, up);
            }
            return;
        }
    for(auto& c : el->children()) find_feet(c, feet, tall, depth + 1);
}
static void sink_feet()
{
    std::vector<std::shared_ptr<lh::render_item>> feet;
    float tall = 0;
    if(!doc->root() || page_h <= box.view_h) return;
    find_feet(doc->root(), feet, tall);
    if(feet.empty()) return;
    page_h += tall;
    for(auto& r : feet)
    {
        r->pos().y += page_h - box.view_h;
        sunk.emplace_back(r, page_h - box.view_h);
    }
    doc->root_render()->calc_bounds();
}
static void lay_out()
{
    double began = now_ms();
    for(auto& s : sunk) if(auto r = s.first.lock()) r->pos().y -= s.second;
    sunk.clear();
    // Pages wider than the screen shrink a little, as on a phone, before anything is cut off.
    for(int turn = 0; turn < 2; turn++)
    {
        doc->render(box.view_w);
        float wide = doc->width().value();
        if(turn || wide < box.view_w * 1.03f || laid_width == box.view_w) break;
        float w = min(wide, box.view_w * 1.45f);
        box.zoom *= box.view_w / w;
        box.view_h *= w / box.view_w;
        box.view_w = w;
        doc->media_changed();
    }
    for(int turn = 0; turn < 3; turn++)     // again if @container changed something meanwhile
    {
        bool opened = false;
        shut = false;
        if(doc->root()) open_up(doc->root(), opened);
        if(shut && !turn)
        {
            doc->start_over();
            doc->render(box.view_w);
            turn = -1;
            continue;
        }
        if(!opened) break;
        doc->render(box.view_w);
    }
    laid_width = box.view_w;
    page_w = box.view_w;
    page_h = doc->height().value();
    sink_feet();
    flows.clear();
    if(doc->root()) find_flows(doc->root());
    layout_ms = now_ms() - began;
}
/** Finds everything that is told about the page. */
static void look_over(Rects& r)
{
    fields.clear();
    spots.clear();
    first_at.clear();
    movers.clear();
    sides.clear();
    wells.clear();
    lh::position all;
    all.x = all.y = 0;
    all.width = page_w;
    all.height = page_h;
    if(doc->root()) r.walk(doc->root(), all, 0);
    std::map<std::string, int> seen;
    for(auto* list : {&sides, &wells})
        for(auto& s : *list)
            if(auto item = s.item.lock())
            {
                auto el = item->src_el();
                const char *id = el->get_attr("id"), *cls = el->get_attr("class");
                s.name = std::string(el->get_tagName()) + '#' + (id ? id : "") + '.' + (cls ? cls : "");
                s.name += ' ' + std::to_string(seen[s.name]++);
            }
}
/** Parts the reader moved are moved again after a script changed the page. True if any was. */
static bool slide_again()
{
    bool any = false;
    if(!slid.empty())
        for(auto& s : sides)
        {
            auto it = slid.find(s.name);
            auto item = s.item.lock();
            if(it == slid.end() || !item) continue;
            float by = it->second - item->get_scroll_left().value();
            if(fabsf(by) > 0.5f && item->h_scroll(by).value() != 0) any = true;
        }
    if(!sunk_to.empty())
        for(auto& s : wells)
        {
            auto it = sunk_to.find(s.name);
            auto item = s.item.lock();
            if(it == sunk_to.end() || !item) continue;
            const float by = it->second - item->get_scroll_top().value();
            if(fabsf(by) > 0.5f && item->v_scroll(by).value() != 0) any = true;
        }
    if(any) doc->root_render()->calc_bounds();
    return any;
}
static void report()
{
    Rects r;
    look_over(r);
    if(slide_again()) r = Rects(), look_over(r);
    std::string m;
    put<uint32_t>(m, load_serial);
    put<float>(m, box.zoom); put<float>(m, box.view_w); put<float>(m, box.view_h); put<float>(m, page_h);
    if(scripts_ask && doc->root()) measure(doc->root(), m, r);
    say('m', m);
    m.clear();
    bars.clear();
    lh::left_out.clear();
    if(doc->root()) find_bars(doc->root(), false);
    for(auto& b : bars)
    {
        r.rect(m, b.box);
        put<float>(m, b.top * box.zoom); put<float>(m, b.end * box.zoom);
        put<float>(m, b.foot < 0 ? -1 : b.foot * box.zoom); put<float>(m, b.start * box.zoom);
        put<float>(m, b.side);
    }
    say('b', m);
    m.clear();
    std::unordered_map<uint64_t, Looks> looks;
    std::map<std::string, size_t> seen;
    std::vector<Coming> now_coming;
    if(doc->root()) find_coming(doc->root(), 14695981039346656037u, looks, seen, now_coming);
    looked.swap(looks);
    coming.swap(now_coming);
    coming_due = 0;             // goes on when the page is painted
    for(auto& s : sides)
        if(auto item = s.item.lock())
        {
            r.rect(m, s.box);
            put<float>(m, (item->get_scroll_left() - item->get_min_h_scroll()).value() * box.zoom);
            put<float>(m, (item->get_max_h_scroll() - item->get_min_h_scroll()).value() * box.zoom);
        }
    say('o', m);
    m.clear();
    for(auto& s : wells)
        if(auto item = s.item.lock())
        {
            r.rect(m, s.box);
            put<float>(m, item->get_scroll_top().value() * box.zoom);
            put<float>(m, item->get_max_v_scroll().value() * box.zoom);
        }
    say('u', m);
    m.clear();
    put<uint32_t>(m, load_serial);
    put<uint32_t>(m, uint32_t(min(ceilf(page_h * box.zoom), 400000.f)));
    put<uint32_t>(m, r.count);
    put<uint32_t>(m, r.marked);
    std::string moving;
    for(size_t i = 0; i < movers.size(); i++) put<uint32_t>(moving, MOVERS + uint32_t(i));
    say('a', moving);
    say('l', m + r.out + r.marks + r.places);
}

static std::string opened_as;            // size, address and own rules of the page that is open
static bool tell;                       // for tests: say how pages were opened
static bool typed_in;                   // its fields no longer show what the source says
/** Most of the time a script changed a detail of the page that is open: keep the rest. */
// ---- :hover

static std::weak_ptr<lh::element> hovered;      // what the pointer is on
static double hover_due;                        // when the page is laid out for it, 0: it need not be
static float hover_x = -1, hover_y = -1;        // where that was

// Shows the page as it is with the pointer on el. A new layout takes long, so that waits until the pointer rests,
// and where it takes very long, it is made only if something appears, such as a menu.
static void hover(const lh::element::ptr& el, bool rested)
{
    hover_due = 0;
    hovered = el;
    float from = 1e9, to = -1e9;
    const auto came = doc->point_at(el, rested, [&](const lh::position& p) {
        from = min(from, p.y.value()); to = max(to, (p.y + p.height).value()); });
    if(came == lh::document::pointing_paints)
    {
        std::string m;          // with room for shadows
        put<uint32_t>(m, load_serial);
        put<int32_t>(m, int32_t(floorf((from - 40) * box.zoom))); put<int32_t>(m, int32_t(ceilf((to + 40) * box.zoom)));
        if(from < to) say('e', m);
    }
    else if(came == lh::document::pointing_moves) report();
    else if(came == lh::document::pointing_lays_out) { lay_out(); report(); }
    else if(came == lh::document::pointing_would_show || (came == lh::document::pointing_would_size && layout_ms < 400))
        hover_due = now_ms() + (layout_ms > 150 ? 300 : 60);
    else if(came == lh::document::pointing_would_size && el) hover(nullptr, false);     // at least not what it was on before
}

static bool change_page(const std::string& as, const std::string& source, float width, float height, float zoom)
{
    if(!doc || typed_in || as != opened_as) return false;
    const auto on = doc->pointed();
    const auto nothing = [](const lh::position&) {};
    bool other = on && doc->point_at(nullptr, true, nothing) == lh::document::pointing_lays_out;
    const auto done = doc->update(source, box.zoom == zoom && laid_width == width / zoom);
    if(done == lh::document::update_failed) return false;
    auto up = on;
    while(up && up != doc->root()) up = up->parent();
    if(up) other = doc->point_at(on, true, nothing) == lh::document::pointing_lays_out || other;    // it is still there
    const bool asks = source.find(" data-jsn=\"") != std::string::npos;
    if(asks != scripts_ask) scripts_ask = asks, other = true;       // it decides which bars may stay
    if(done == lh::document::update_same && other) lay_out();
    if(done == lh::document::update_changed)
    {
        const bool shrunk = box.zoom != zoom;   // what was too wide may be gone, or be there only now
        box.zoom = zoom;
        box.view_w = width / zoom;
        box.view_h = height / zoom;
        laid_width = 0;
        if(shrunk) doc->media_changed();
        lay_out();
    }
    if(tell) say('d', "changed");
    report();
    return true;
}
static void open_page(const std::string& body, const std::string& master)
{
    Reader r{body};
    load_serial = r.get<uint32_t>();
    float width = r.get<float>(), height = r.get<float>(), zoom = r.get<float>();
    const std::string base = r.text(), extra = r.text(), source = r.rest();
    std::string as(body, 4, 12);
    as += base + '\0' + extra;
    if(change_page(as, source, width, height, zoom)) return;
    if(tell) say('d', "opened");
    hovered.reset();
    hover_due = 0;
    hover_x = hover_y = -1;
    opened_as = as;
    typed_in = false;
    if(box.base != base) slid.clear(), began_at.clear(), looked.clear();
    coming.clear();
    coming_due = 0;
    box.base = base;
    box.zoom = zoom;
    box.view_w = width / zoom;
    box.view_h = height / zoom;
    laid_width = 0;
    opened = now_ms();
    box.sheets = 0;
    lh::registered_properties.clear();
    lh::font_files.clear();
    lh::animations.clear();
    scripts_ask = source.find(" data-jsn=\"") != std::string::npos;
    movers.clear();
    fields.clear();             // the old page goes first: two of them would need twice the memory
    doc.reset();
    doc = lh::document::createFromString(lh::estring(source, lh::encoding::utf_8), &box, master, extra);
    lay_out();
    report();
}
/** True if the page has to be laid out again for it. */
static bool take_picture(const std::string& body)
{
    Reader r{body};
    uint32_t id = r.get<uint32_t>(), kind = r.get<uint32_t>();
    float w = r.get<float>(), h = r.get<float>();
    int bw = r.get<int32_t>(), bh = r.get<int32_t>();
    if(id < 1 || id > box.pictures.size()) return false;
    bool moves = flows.count(int(id));
    Picture& p = *box.pictures[id - 1];
    for(auto* all : {&box.pictures, &box.drawings}) for(auto& d : *all) if(d->lacks) d->scaled.reset(), d->lacks = false;
    if(kind == 1)
    {
        p.svg = r.rest();
        svg_dimensions(p);
        return moves;
    }
    if(bw < 1 || bh < 1 || bw > 8192 || bh > 8192 || body.size() - r.i != size_t(bw) * size_t(bh) * 4) return false;
    if(p.gif) return false;             // sent again just when it began to move
    moves = moves && (p.w != w || p.h != h);
    p.scaled.reset();
    p.w = w; p.h = h; p.bw = bw; p.bh = bh;
    p.data.resize(size_t(bw) * size_t(bh));
    memcpy(p.data.data(), body.data() + r.i, p.data.size() * 4);
    for(Px& q : p.data) if(q >> 24 != 255) q = px(q >> 16 & 255, q >> 8 & 255, q & 255, q >> 24);
    return moves;
}
/** A font file came. True if the page has to be laid out again for it. */
static bool take_font(const std::string& body)
{
    Reader r{body};
    uint32_t id = r.get<uint32_t>();
    if(id < 1 || id > web_fonts.size()) return false;
    WebFont& w = *web_fonts[id - 1];
    if(w.state != WebFont::ASKED) return false;
    w.bytes = r.rest();
    w.state = WebFont::READY;
    if(w.bytes.size() < 100 || !w.cut(400, false, false)) { w.state = WebFont::FAILED; w.bytes.clear(); return false; }
    w.cuts.clear();                 // made with its real weight and style when needed
    return true;
}
/** Gets box.layers[0] ready for part of the page, in screen pixels. Returns that part in CSS pixels. */
static lh::position start_surface(int x, int y, int w, int h, Px color)
{
    box.layers.clear();
    box.opacities.clear();
    box.masks.clear();
    box.asides.clear();
    box.fences.clear();
    box.turns.clear();
    box.only_letters = false;
    box.layers.emplace_back(new Surface(w, h, color));
    Matrix m;
    m.sx = m.sy = box.zoom;
    m.x = float(-x);
    m.y = float(-y);
    box.matrices.assign(1, m);
    lh::position clip;
    clip.x = float(x) / box.zoom;
    clip.y = float(y) / box.zoom;
    clip.width = float(w) / box.zoom;
    clip.height = float(h) / box.zoom;
    return clip;
}
static Surface& paint_part(int x, int y, int w, int h)
{
    lh::position clip = start_surface(x, y, w, h, 0xffffffff);
    doc->draw(0, 0, 0, &clip);
    return *box.layers[0];
}
/** Lets go of pictures far from what the reader sees, if there are many. They come back when that changes. */
static void spare_pictures(int y)
{
    constexpr size_t MOST = 24u << 20, ENOUGH = 18u << 20;
    size_t all = 0;
    for(auto& p : box.pictures) all += p->bytes();
    if(all < MOST) return;
    std::vector<std::pair<float, Picture*>> far;
    const float at = float(y) / box.zoom;
    for(auto& p : box.pictures)
    {
        auto it = spots.find(int(p->id));
        if(p->gif || !p->svg.empty() || !p->bytes() || it == spots.end() || it->second.empty()) continue;
        float away = 1e9f;
        // By the same places the app decides what to send: otherwise it came right back, again and again.
        if(auto f = first_at.find(int(p->id)); f != first_at.end()) away = fabsf(f->second - at);
        for(auto& s : it->second) away = min(away, max(max(s.y.value() - at, at - s.bottom().value()), 0.f));
        for(auto& b : bars) if(b.foot >= 0) for(auto& s : it->second) if(s.bottom().value() > b.box.y.value() && s.y.value() < b.box.bottom().value()) away = 0;
        if(away > box.view_h * 4) far.emplace_back(away, p.get());
    }
    std::sort(far.begin(), far.end(), [](const auto& a, const auto& b) { return a.first > b.first; });
    for(auto& f : far)
    {
        if(all < ENOUGH) break;
        all -= f.second->bytes();
        std::vector<Px>().swap(f.second->data);
        f.second->scaled.reset();
        ask_again(*f.second, false);
    }
}
static void paint(const std::string& body)
{
    Reader r{body};
    int y = r.get<int32_t>(), w = r.get<int32_t>(), h = r.get<int32_t>();
    if(!doc || w < 1 || h < 1 || w > 4096 || h > 4096) return;
    Surface& s = paint_part(0, y, w, h);
    std::string head;
    put<int32_t>(head, y); put<int32_t>(head, w); put<int32_t>(head, h);
    say('t', head, s.data.data(), s.data.size() * 4);
    spare_pictures(y);
}
/** What is behind everything: the color of the page itself. */
static Px backdrop()
{
    lh::element::ptr root = doc->root(), at = root;
    while(at)
    {
        lh::web_color c = at->css().get_bg().m_color;
        if(c.alpha == 255) return px(c);
        if(at != root) break;
        at = nullptr;
        for(auto& e : root->children()) if(e->tag() == lh::_body_) at = e;
    }
    return 0xffffffff;
}
/** One bar by itself, solid, to be shown over the page. */
static void paint_bar(const std::string& body)
{
    Reader r{body};
    uint32_t n = r.get<uint32_t>();
    if(!doc || n >= bars.size()) return;
    Bar& b = bars[n];
    auto item = b.item.lock();
    int x = int(floorf(b.box.x.value() * box.zoom)), y = int(floorf(b.box.y.value() * box.zoom));
    int w = min(int(ceilf(b.box.right().value() * box.zoom)), int(ceilf(box.view_w * box.zoom))) - x, h = int(ceilf(b.box.bottom().value() * box.zoom)) - y;
    if(!item || w < 1 || h < 1 || w > 4096 || h > 1024) return;
    // Beside the text there may be another color than behind all of the page.
    lh::position clip = start_surface(x, y, w, h, b.side ? 0xffffffff : backdrop()), place = item->get_placement();
    if(b.side) doc->draw(0, 0, 0, &clip);
    std::vector<const lh::render_item*> others;
    std::swap(others, lh::left_out);
    lh::draw_element_layer(item, 0, place.x - item->pos().x, place.y - item->pos().y, &clip, nullptr, nullptr, nullptr, nullptr);
    std::swap(others, lh::left_out);
    std::string head;
    put<uint32_t>(head, n); put<int32_t>(head, w); put<int32_t>(head, h);
    Surface& s = *box.layers[0];
    say('p', head, s.data.data(), s.data.size() * 4);
}
/** The file of a picture that is already here, in case it moves. */
static void take_gif(const std::string& body)
{
    Reader r{body};
    uint32_t id = r.get<uint32_t>();
    if(id < 1 || id > box.pictures.size()) return;
    Picture& p = *box.pictures[id - 1];
    std::unique_ptr<Gif> g(new Gif);
    if(!p.svg.empty() || !p.bytes() || !g->open(r.rest())) return;
    p.bw = g->w; p.bh = g->h;
    p.data.assign(size_t(p.bw) * size_t(p.bh), 0);
    g->next(p.data);
    p.scaled.reset();
    p.gif = std::move(g);
}
/** The next frame of a moving picture: only its place on the page is painted, with all that lies over it. */
static void play(const std::string& body)
{
    constexpr int FASTEST = 66;         // ms a frame stays at least; what comes sooner is skipped
    double began = now_ms();
    Reader r{body};
    uint32_t id = r.get<uint32_t>();
    int top = r.get<int32_t>(), bottom = r.get<int32_t>(), width = r.get<int32_t>(), late = r.get<int32_t>();
    std::string out;
    put<uint32_t>(out, id);
    Picture* p = id >= 1 && id <= box.pictures.size() ? box.pictures[id - 1].get() : nullptr;
    struct Area { int x, y, w, h; };
    std::vector<Area> areas;
    lh::element::ptr mover = id >= MOVERS && id - MOVERS < movers.size() ? movers[id - MOVERS].el.lock() : nullptr;
    std::vector<lh::position> places;
    if(mover) places.push_back(movers[id - MOVERS].box);
    else if(p && p->gif) places = spots[int(id)];
    if(doc && width > 0 && width <= 4096)
        for(auto& s : places)
        {
            int x0 = max(int(floorf(s.x.value() * box.zoom)), 0), y0 = max(int(floorf(s.y.value() * box.zoom)), 0);
            int x1 = min(int(ceilf(s.right().value() * box.zoom)), width), y1 = int(ceilf(s.bottom().value() * box.zoom));
            if(x1 > x0 && y1 > y0 && y1 > top && y0 < bottom && y1 - y0 <= 1024 && areas.size() < 4) areas.push_back({x0, y0, x1 - x0, y1 - y0});
        }
    int wait = mover || (p && p->gif) ? 0 : -1;                // 0: out of sight, -1: does not move (any more)
    if(!areas.empty() && mover)
    {
        mover->move_to((began - opened) / 1000);
        wait = FASTEST;
    }
    else if(!areas.empty())
    {
        Gif& g = *p->gif;
        late -= g.delay;
        bool more = g.next(p->data);
        for(int n = 0; more && late > g.delay && n < 6; n++) late -= g.delay, more = g.next(p->data);
        wait = more ? max(g.delay - max(late, 0), FASTEST) : -1;
        p->scaled.reset();
    }
    std::string parts;
    for(auto& a : areas)
    {
        put<int32_t>(parts, a.x); put<int32_t>(parts, a.y); put<int32_t>(parts, a.w); put<int32_t>(parts, a.h);
        Surface& s = paint_part(a.x, a.y, a.w, a.h);
        parts.append(reinterpret_cast<const char*>(s.data.data()), s.data.size() * 4);
    }
    // On a slow processor fewer frames, so that scrolling and clicks still get their turn.
    if(wait > 0) wait = max(wait, int((now_ms() - began) * 3));
    put<int32_t>(out, wait);
    put<uint32_t>(out, uint32_t(areas.size()));
    say('f', out + parts);
}
/** The next picture of what fades or slides in. */
static void play_coming()
{
    const double began = now_ms();
    bool going = false;
    for(auto& c : coming)
        if(auto el = c.el.lock())
        {
            if(c.start < 0) c.start = began / 1000;
            if(c.began) *c.began = c.start;
            if(began / 1000 < c.start + c.takes) el->move_to(began / 1000 - c.start), going = true;
            else el->finish_motion();
        }
    if(!going)
    {
        coming.clear();
        report();               // from now on it is part of the page
        return;
    }
    for(size_t i = 0; i < coming.size(); i++)
    {
        const lh::position& b = coming[i].box;
        const int x = int(floorf(b.x.value() * box.zoom)), y = max(int(floorf(b.y.value() * box.zoom)), 0);
        const int w = int(ceilf(b.right().value() * box.zoom)) - x, h = int(ceilf(b.bottom().value() * box.zoom)) - y;
        if(w < 1 || h < 1 || h > 1024 || !coming[i].el.lock()) continue;
        std::string out;
        put<uint32_t>(out, COMING + uint32_t(i)); put<int32_t>(out, 0); put<uint32_t>(out, 1);
        put<int32_t>(out, x); put<int32_t>(out, y); put<int32_t>(out, w); put<int32_t>(out, h);
        Surface& s = paint_part(x, y, w, h);
        say('f', out, s.data.data(), s.data.size() * 4);
    }
    const double took = now_ms() - began;
    coming_due = now_ms() + max(50., took * 1.5);
}
/** Move a part of the page sideways, or one of the wells down: those have numbers from DOWN on. */
constexpr uint32_t DOWN = 1u << 16;
static void slide(const std::string& body)
{
    Reader r{body};
    const uint32_t n = r.get<uint32_t>();
    const float by = r.get<float>();
    if(doc && n < sides.size() && by > -1e5f && by < 1e5f)
        if(auto item = sides[n].item.lock())
        {
            item->h_scroll(by / box.zoom);
            slid[sides[n].name] = item->get_scroll_left().value();
            doc->root_render()->calc_bounds();
        }
    if(doc && n >= DOWN && n - DOWN < wells.size() && by > -1e5f && by < 1e5f)
        if(auto item = wells[n - DOWN].item.lock())
        {
            item->v_scroll(by / box.zoom);
            sunk_to[wells[n - DOWN].name] = item->get_scroll_top().value();
            doc->root_render()->calc_bounds();
        }
    if(doc) report();
}
/** What the pointer is on: a question's number, its place, and links near it, the nearest first, each with its nearest point.
    What lies on top counts, by z-index and all. Boxes that show nothing do not hide what is behind them. */
/** Which of these links and fields can not be seen, because something else lies on them? */
static void find_covered(const std::string& body)
{
    Reader r{body};
    const uint32_t question = r.get<uint32_t>();
    std::string m;
    put<uint32_t>(m, load_serial); put<uint32_t>(m, question);
    if(doc && doc->root_render())
    {
        const Tops tops;
        for(int left = 200; left && r.i + 20 <= body.size(); left--)
        {
            const uint32_t n = r.get<uint32_t>();
            const float x = r.get<float>(), y = r.get<float>(), w = r.get<float>(), h = r.get<float>();
            bool seen = !fields.count(int(n));
            for(float at : {.5f, .1f, .9f})
                for(float down : {.5f, .15f, .85f}) seen = seen || tops.free(int(n), x + w * at, y + h * down);
            if(!seen) put<uint32_t>(m, n);
        }
    }
    say('k', m);
}
static void under_pointer(const std::string& body)
{
    Reader r{body};
    const uint32_t question = r.get<uint32_t>();
    int found = -1;
    const Tops tops;
    lh::element::ptr on;
    const float x = r.get<float>(), y = r.get<float>();
    if(doc && doc->root_render() && x >= 0)
    {
        found = tops.target(tops.top(x, y));
        for(int left = 6; found < 0 && left && r.i + 12 <= body.size(); left--)
        {
            const int n = int(r.get<uint32_t>());
            const float nx = r.get<float>(), ny = r.get<float>();
            if(tops.free(n, nx, ny)) found = n;
        }
        // Here it counts what is there, whether it shows anything or not.
        const lh::pixel_t px(x / box.zoom), py(y / box.zoom);
        if(x != hover_x || y != hover_y)
            on = doc->root_render()->get_element_by_point(px, py, px, py, px, py, nullptr);
        if(found >= 0 && tops.target(on) != found) on = fields[found];
    }
    std::string m;
    put<uint32_t>(m, load_serial); put<uint32_t>(m, question); put<int32_t>(m, found);
    say('q', m);
    // After a new layout it asks again about the same place. That something else came to be there does not count:
    // it could be due to the pointer, and then it would go to and fro.
    if(!doc || (x == hover_x && y == hover_y)) return;
    hover_x = x; hover_y = y;
    if(on && on->is_text()) on = on->parent();
    if(on != hovered.lock() || !on) hover(on, false);
}
/** The user filled in a field. */
static void set_field(const std::string& body)
{
    typed_in = true;
    Reader r{body};
    int t = r.get<int32_t>(), checked = r.get<int32_t>();
    std::string value = r.rest();
    auto it = fields.find(t);
    if(!doc || it == fields.end()) return;
    auto none = [](const lh::position&) {};
    box.focused = std::monostate();
    doc->set_focus(it->second, false, none);
    if(auto* b = std::get_if<bool>(&box.focused)) *b = checked;
    else if(auto* s = std::get_if<lh::text_control_data>(&box.focused)) s->text = value, s->caret = s->selection_start = s->selection_end = 0, s->caret_visible = false;
    else if(auto* o = std::get_if<lh::select_control_data>(&box.focused))
    {
        for(auto& g : o->groups) for(auto& e : g.options) e.selected = e.value == value;
    } else return;
    lh::control_data d = box.focused;
    doc->update_focused(d, none);
    doc->set_focus(nullptr, false, none);
}

/** Where some words are on the page: for each time, how many boxes, then those. */
static void find_words(const std::string& body)
{
    Reader r{body};
    std::string out, what;
    put<uint32_t>(out, r.get<uint32_t>());
    what = Words::small(r.rest());
    if(doc && doc->root() && !what.empty())
    {
        Words w;
        lh::position all;
        all.x = all.y = 0;
        all.width = page_w;
        all.height = page_h;
        w.walk(doc->root(), all, 0);
        uint32_t count = 0;
        for(size_t at = w.text.find(what), n = 0; at != std::string::npos && count < 500; at = w.text.find(what, at + what.size()))
        {
            while(n + 1 < w.places.size() && w.places[n + 1].first <= at) n++;
            std::vector<lh::position> l;
            for(size_t i = n; i < w.places.size() && w.places[i].first < at + what.size(); i++)
            {
                const lh::position& p = w.places[i].second;
                // Words next to each other share a box.
                if(!l.empty() && fabsf(l.back().y.value() - p.y.value()) < 2 && p.x.value() >= l.back().x.value())
                    l.back().width = p.right().value() - l.back().x.value();
                else l.push_back(p);
            }
            if(l.empty()) continue;
            put<uint32_t>(out, uint32_t(l.size()));
            for(auto& p : l) w.r.rect(out, p);
            count++;
        }
    }
    say('h', out);
}

namespace litehtml { extern bool dark_pages; }


// The next message to act on. What is quick and waited for goes before painting, and of what is to be painted
// first what is nearest to the screen. Nothing goes past a message that changes the page.
static void next_message(char& type, std::string& body)
{
    pollfd p{0, POLLIN, 0};
    size_t held = 0;            // the rest of many pictures better waits in the app, which has them anyway
    for(const auto& one : box.later) held += one.second.size();
    while(held < 256 << 10 && poll(&p, 1, 0) > 0)
    {
        hear(type, body);
        held += body.size();
        box.later.emplace_back(type, std::move(body));
    }
    if(box.later.empty()) { hear(type, body); return; }
    size_t best = 0;
    int nearest = INT_MAX;
    for(size_t i = 0; i < box.later.size() && strchr("TBNGHYK", box.later[i].first); i++)
    {
        const auto& [kind, words] = box.later[i];
        if(kind == 'H' || kind == 'Y' || kind == 'K') { best = i; break; }
        if(kind != 'T' || words.size() < 12)
        {
            if(nearest > 0) { best = i; nearest = 0; }
            continue;
        }
        Reader r{words};
        int y = r.get<int32_t>(); r.get<int32_t>();
        int h = r.get<int32_t>();
        int away = max(max(y - (view_top + view_height - 1), view_top - (y + h - 1)), 0);
        if(away < nearest) { best = i; nearest = away; }
    }
    type = box.later[best].first;
    body = std::move(box.later[best].second);
    box.later.erase(box.later.begin() + best);
}

int main(int argc, char** argv)
{
    if(argc < 2 || FT_Init_FreeType(&ft)) return 2;
    for(int i = 2; i < argc; i++) (!strcmp(argv[i], "dark") ? lh::dark_pages : stand_still) = true;
    std::string dir = std::string(argv[1]) + "/";
    const char* own[] = {"LiberationSans-Regular", "LiberationSans-Bold", "LiberationSans-Italic", "LiberationSans-BoldItalic",
                         "LiberationSerif-Regular", "LiberationSerif-Bold", "LiberationMono-Regular", "LiberationMono-Bold"};
    for(int i = 0; i < 8; i++) open_face(dir + own[i] + ".ttf", i % 2, i == 2 || i == 3);
    open_face(dir + "DejaVuSans-Bold.ttf", true);
    open_face(dir + "DejaVuSans.ttf");
    const size_t spares = faces.size();
    open_face(dir + "Icons.ttf");
    if(faces.size() > spares) icons = std::move(faces.back()), faces.pop_back();
    size_t before = faces.size();
    for(const char* cjk : {"/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"})
        if(faces.size() == before) open_face(cjk);
    if(!faces[0]->ft) return 2;

    box.help_drawings();
    tell = getenv("PAGEHOST_TELL") != nullptr;
    int locked = lock_down(2, 700);
    if(locked < 0) return 4;
    if(locked) (void)!write(2, "note: kernel has no seccomp filter\n", 35);

    // The last ones are what every browser does, but litehtml leaves to its users.
    const std::string master = std::string(lh::master_css) +
        "\nmark{background:#ff0;color:#000}template,dialog:not([open]),[hidden],[popover]:not([data-popover-open]){display:none}"
        "main,search,address{display:block}address{font-style:italic}"
        "[popover]{position:fixed;inset:0;margin:auto;width:fit-content;height:fit-content;padding:.25em;border:solid;overflow:auto;color:#000;background:#fff}"
        "progress,meter{display:inline-block;width:160px;height:8px;border-radius:4px;vertical-align:middle;overflow:hidden;font-size:0}"
        "input[type=range]{width:130px;height:16px;border:0;padding:0;margin:2px;color:transparent;vertical-align:middle}"
        "pre{white-space:pre-wrap}video,audio,iframe,canvas,object,embed{display:none}"
        "iframe[data-t]{display:inline-block;width:300px;height:150px;overflow:hidden;box-sizing:border-box;max-width:100%;vertical-align:bottom;text-indent:0}canvas[data-drawn]{display:inline-block}"
        "iframe[data-full]{width:100%}iframe[data-live]{border:2px inset;box-sizing:content-box;max-width:none}iframe[data-live]>object{position:relative;width:100%;height:100%;overflow:hidden}iframe[data-live]>object>html{height:100%}iframe[data-live]>object>html>body{min-height:100%;box-sizing:border-box}"
        "object[data-in]{display:block;color:#000;font:16px/normal serif;letter-spacing:normal;word-spacing:normal;text-align:start;text-transform:none;"
        "white-space:normal;direction:ltr;list-style:disc outside;visibility:visible;-webkit-text-fill-color:currentcolor;text-shadow:none}";
    bool stale = false, moved = false, restyle = false;
    double first = 0, last = 0;         // when pictures came since the last layout
    for(;;)
    {
        char type;
        std::string body;
        if(stale)               // more pictures on the way? then lay out once, after them
        {
            // The slower the page, the longer it pays to wait, but not forever.
            double quiet = moved ? min(max(30., layout_ms), 500.) : 30;
            double left = min(last + quiet, first + 4 * quiet) - now_ms();
            pollfd p{0, POLLIN, 0};
            if(box.later.empty() && (left <= 0 || poll(&p, 1, int(left) + 1) <= 0))
            {
                if(restyle) doc->fonts_changed();
                if(moved || restyle) lay_out();
                report();
                stale = moved = restyle = false;
                continue;
            }
        }
        if(hover_due)
        {
            double left = hover_due - now_ms();
            pollfd p{0, POLLIN, 0};
            if(box.later.empty() && (left <= 0 || poll(&p, 1, int(left) + 1) <= 0))
            {
                hover(hovered.lock(), true);
                continue;
            }
        }
        if(coming_due)
        {
            const double left = coming_due - now_ms();
            pollfd p{0, POLLIN, 0};
            if(box.later.empty() && (left <= 0 || poll(&p, 1, int(left) + 1) <= 0))
            {
                coming_due = 0;
                play_coming();
                continue;
            }
        }
        next_message(type, body);
        switch(type)
        {
        case 'L': open_page(body, master); stale = moved = restyle = false; break;
        case 'W':
        case 'I':
            if(type == 'W')
            {
                if(!take_font(body)) break;
                moved = restyle = true;
            }
            else if(take_picture(body)) moved = true;
            if(!doc) break;
            last = now_ms();
            if(!stale) first = last;
            stale = true;
            break;
        case 'T': paint(body); if(!coming.empty() && !coming_due) coming_due = now_ms() + 1; break;
        case 'B': paint_bar(body); break;
        case 'G': take_gif(body); break;
        case 'N': play(body); break;
        case 'V': set_field(body); break;
        case 'F': find_words(body); break;
        case 'S': slide(body); break;
        case 'H': under_pointer(body); break;
        case 'K': find_covered(body); break;
        case 'Y': { Reader r{body}; view_top = r.get<int32_t>(); view_height = r.get<int32_t>(); break; }
        default: break;
        }
    }
}
