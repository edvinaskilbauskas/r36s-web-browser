/* What is done to a part of the page once it is painted: filter, clip-path, and turning. Also the
 * bits of text handling that SVG and text-transform share. Included by pagehost.cpp. */

struct Affine       // x' = a x + c y + x0, y' = b x + d y + y0
{
    float a = 1, b = 0, c = 0, d = 1, x = 0, y = 0;
    void move(float px, float py, float& to_x, float& to_y) const { to_x = a * px + c * py + x; to_y = b * px + d * py + y; }
    /** First o, then this. */
    Affine after(const Affine& o) const
    {
        return {a * o.a + c * o.b, b * o.a + d * o.b, a * o.c + c * o.d, b * o.c + d * o.d, a * o.x + c * o.y + x, b * o.x + d * o.y + y};
    }
    bool inverse(Affine& out) const
    {
        const float det = a * d - b * c;
        if(!(fabsf(det) > 1e-9f)) { out = Affine(); return false; }
        out = {d / det, -b / det, -c / det, a / det, (c * y - d * x) / det, (b * x - a * y) / det};
        return true;
    }
};

/** mix-blend-mode: what to paint over d so that it looks as if s was mixed with it. */
static Px blended(Px s, Px d, int mode)
{
    const unsigned sa = s >> 24, da = d >> 24;
    if(!sa || !da) return s;
    Px out = sa << 24;
    for(int shift = 0; shift < 24; shift += 8)
    {
        const float ps = float(s >> shift & 255), a = min(1.f, ps / float(sa)), b = min(1.f, float(d >> shift & 255) / float(da));
        auto hard = [](float x, float y) { return x <= .5f ? 2 * x * y : 1 - 2 * (1 - x) * (1 - y); };
        float m = a;
        switch(mode)
        {
        case lh::mix_blend_mode_multiply: m = a * b; break;
        case lh::mix_blend_mode_screen: m = a + b - a * b; break;
        case lh::mix_blend_mode_overlay: m = hard(b, a); break;
        case lh::mix_blend_mode_darken: m = min(a, b); break;
        case lh::mix_blend_mode_lighten: m = max(a, b); break;
        case lh::mix_blend_mode_color_dodge: m = b <= 0 ? 0 : a >= 1 ? 1 : min(1.f, b / (1 - a)); break;
        case lh::mix_blend_mode_color_burn: m = b >= 1 ? 1 : a <= 0 ? 0 : 1 - min(1.f, (1 - b) / a); break;
        case lh::mix_blend_mode_hard_light: m = hard(a, b); break;
        case lh::mix_blend_mode_soft_light:
            m = a <= .5f ? b - (1 - 2 * a) * b * (1 - b) : b + (2 * a - 1) * ((b <= .25f ? ((16 * b - 12) * b + 4) * b : sqrtf(b)) - b); break;
        case lh::mix_blend_mode_difference: m = fabsf(a - b); break;
        case lh::mix_blend_mode_exclusion: m = a + b - 2 * a * b; break;
        case lh::mix_blend_mode_plus_lighter: m = min(1.f, a + b); break;
        default: break;
        }
        const float k = float(da) / 255;
        out |= Px(min(float(sa), (1 - k) * ps + k * m * float(sa)) + .5f) << shift;
    }
    return out;
}

/** Puts a turned picture on another one, smoothly. */
static void put_turned(Surface& from, Surface& to, const Affine& there, const Affine& back, const Clip& clip)
{
    if(from.w < 2 && from.h < 2) return;
    float x0 = 1e9f, y0 = 1e9f, x1 = -1e9f, y1 = -1e9f, px_x, px_y;
    for(int i = 0; i < 4; i++)
    {
        there.move(float(i & 1 ? from.w : 0), float(i & 2 ? from.h : 0), px_x, px_y);
        x0 = min(x0, px_x); x1 = max(x1, px_x); y0 = min(y0, px_y); y1 = max(y1, px_y);
    }
    const int left = int(max(floorf(x0), float(max(clip.x0, 0)))), right = int(min(ceilf(x1), float(min(clip.x1, to.w))));
    const int top = int(max(floorf(y0), float(max(clip.y0, 0)))), bottom = int(min(ceilf(y1), float(min(clip.y1, to.h))));
    auto at = [&from](int x, int y) -> Px { return x < 0 || y < 0 || x >= from.w || y >= from.h ? 0 : from.row(y)[x]; };
    for(int y = top; y < bottom; y++)
        for(int x = left; x < right; x++)
        {
            float u, v;
            back.move(float(x) + 0.5f, float(y) + 0.5f, u, v);
            u -= 0.5f; v -= 0.5f;
            if(u <= -1 || v <= -1 || u >= float(from.w) || v >= float(from.h)) continue;
            const int ix = int(floorf(u)), iy = int(floorf(v));
            const unsigned fx = unsigned((u - float(ix)) * 256), fy = unsigned((v - float(iy)) * 256);
            const Px a = at(ix, iy), b = at(ix + 1, iy), c = at(ix, iy + 1), d = at(ix + 1, iy + 1);
            if(!(a | b | c | d)) continue;
            const Px p = scale(scale(a, 256 - fx) + scale(b, fx), 256 - fy) + scale(scale(c, 256 - fx) + scale(d, fx), fy);
            if(clip.rounds.empty()) over(to.row(y)[x], p);
            else over(to.row(y)[x], p, clip.cover(float(x) + 0.5f, float(y) + 0.5f));
        }
}

// ---------------------------------------------------------------- words
static std::string strip(const std::string& s)
{
    const size_t a = s.find_first_not_of(" \t\r\n"), b = s.find_last_not_of(" \t\r\n");
    return a == std::string::npos ? "" : s.substr(a, b - a + 1);
}
/** Splits outside of parentheses. Without a comma, at spaces. */
static std::vector<std::string> split(const std::string& s, char at)
{
    std::vector<std::string> out;
    std::string part;
    int depth = 0;
    for(char c : s + at)
    {
        if(c == '(') depth++;
        if(c == ')') depth--;
        if(c != at || depth > 0) { part += c; continue; }
        part = strip(part);
        if(!part.empty()) out.push_back(part);
        part.clear();
    }
    return out;
}
struct Call { std::string name, inside; };
/** "blur(4px) invert(1)" -> each function with what is in it. */
static std::vector<Call> calls(const std::string& s)
{
    std::vector<Call> out;
    for(const std::string& part : split(s, ' '))
    {
        const size_t open = part.find('('), close = part.rfind(')');
        if(open != std::string::npos && close != std::string::npos && close > open)
            out.push_back({strip(part.substr(0, open)), strip(part.substr(open + 1, close - open - 1))});
    }
    return out;
}
/** A length in px; percentages are of whole. Sums such as calc(100% - 10px) too. */
static float length_of(std::string s, float whole, float em)
{
    for(size_t i; (i = s.find("calc")) != std::string::npos;) s.erase(i, 4);
    float sum = 0, sign = 1;
    for(size_t i = 0; i < s.size();)
    {
        if(s[i] == '(' || s[i] == ')' || s[i] == ' ') { i++; continue; }
        if((s[i] == '-' || s[i] == '+') && i + 1 < s.size() && s[i + 1] == ' ') { sign = s[i] == '-' ? -1.f : 1.f; i++; continue; }
        char* end;
        const float n = strtof(&s[i], &end);
        size_t e = size_t(end - s.data());
        if(e == i) { i++; continue; }
        const char* unit = s.c_str() + e;
        const float k = *unit == '%' ? whole / 100 : !strncmp(unit, "rem", 3) ? 16.f : !strncmp(unit, "em", 2) ? em : !strncmp(unit, "pt", 2) ? 4 / 3.f : 1.f;
        sum += sign * n * k;
        sign = 1;
        while(e < s.size() && (isalpha(static_cast<unsigned char>(s[e])) || s[e] == '%')) e++;
        i = e;
    }
    return sum;
}
static bool read_color(const std::string& s, lh::web_color& out)
{
    const auto tokens = lh::normalize(s, lh::f_componentize | lh::f_remove_whitespace);
    return tokens.size() == 1 && lh::parse_color(tokens[0], out, nullptr);
}
static void put_utf8(std::string& s, uint32_t c)
{
    if(c < 0x80) s += char(c);
    else if(c < 0x800) s += char(0xc0 | c >> 6), s += char(0x80 | (c & 63));
    else if(c < 0x10000) s += char(0xe0 | c >> 12), s += char(0x80 | (c >> 6 & 63)), s += char(0x80 | (c & 63));
    else s += char(0xf0 | c >> 18), s += char(0x80 | (c >> 12 & 63)), s += char(0x80 | (c >> 6 & 63)), s += char(0x80 | (c & 63));
}
/** The capital of a small letter, or the other way round: Latin, Greek, Cyrillic, Armenian. */
static uint32_t other_case(uint32_t c, bool up)
{
    if(c < 128) return up ? uint32_t(toupper(int(c))) : uint32_t(tolower(int(c)));
    struct Range { uint32_t from, to; int step; };              // small letters, and how far away their capitals are
    static const Range ranges[] = {{0xe0, 0xf6, -32}, {0xf8, 0xfe, -32}, {0xff, 0xff, 121}, {0x3ac, 0x3ac, -38}, {0x3ad, 0x3af, -37},
                                   {0x3b1, 0x3c1, -32}, {0x3c3, 0x3cb, -32}, {0x3cc, 0x3cc, -64}, {0x3cd, 0x3ce, -63},
                                   {0x430, 0x44f, -32}, {0x450, 0x45f, -80}, {0x4cf, 0x4cf, -15}, {0x561, 0x586, -48}};
    for(const Range& r : ranges)
    {
        if(up && c >= r.from && c <= r.to) return uint32_t(int(c) + r.step);
        if(!up && int(c) - r.step >= int(r.from) && int(c) - r.step <= int(r.to)) return uint32_t(int(c) - r.step);
    }
    static const struct { uint32_t from, to; bool odd; } pairs[] = {     // capital and small letter side by side
        {0x100, 0x12f, false}, {0x132, 0x137, false}, {0x139, 0x148, true}, {0x14a, 0x177, false}, {0x179, 0x17e, true}, {0x1cd, 0x1dc, true},
        {0x1de, 0x1ef, false}, {0x1f8, 0x21f, false}, {0x222, 0x233, false}, {0x460, 0x481, false}, {0x48a, 0x4bf, false}, {0x4c1, 0x4ce, true},
        {0x4d0, 0x52f, false}, {0x1e00, 0x1e95, false}, {0x1ea0, 0x1eff, false}};
    for(auto& p : pairs)
        if(c >= p.from && c <= p.to)
        {
            const bool capital = (c & 1) == (p.odd ? 1u : 0u);
            return up && !capital ? c - 1 : !up && capital ? c + 1 : c;
        }
    return c;
}
/** Text of an SVG file: white space as one space, and the common entities. */
static std::string plain_words(const std::string& s)
{
    std::string out;
    static const struct { const char* name; const char* is; } names[] = {{"&amp;", "&"}, {"&lt;", "<"}, {"&gt;", ">"}, {"&quot;", "\""}, {"&apos;", "'"}, {"&nbsp;", " "}};
    for(size_t i = 0; i < s.size(); i++)
    {
        if(strchr(" \t\r\n", s[i])) { if(!out.empty() && out.back() != ' ') out += ' '; continue; }
        if(s[i] == '&')
        {
            bool known = false;
            for(auto& n : names) if(!s.compare(i, strlen(n.name), n.name)) { out += n.is; i += strlen(n.name) - 1; known = true; break; }
            const size_t end = known ? 0 : s.find(';', i);
            if(!known && s.size() > i + 2 && s[i + 1] == '#' && end != std::string::npos && end < i + 10)
            {
                const uint32_t c = uint32_t(s[i + 2] == 'x' ? strtoul(&s[i + 3], nullptr, 16) : strtoul(&s[i + 2], nullptr, 10));
                if(c >= 32 && c < 0x110000) put_utf8(out, c);
                i = end;
                known = true;
            }
            if(known) continue;
        }
        out += s[i];
    }
    return out;
}
static Affine svg_transform(const std::string& s)
{
    Affine out;
    size_t i = 0;
    while((i = s.find_first_not_of(" ,\t\r\n", i)) != std::string::npos)
    {
        const size_t open = s.find('(', i), close = s.find(')', i);
        if(open == std::string::npos || close == std::string::npos || close < open) break;
        const std::string name = strip(s.substr(i, open - i));
        float v[6] = {0, 0, 0, 0, 0, 0};
        int n = 0;
        const char* at = s.c_str() + open + 1;
        while(n < 6 && at < s.c_str() + close)
        {
            char* end;
            const float f = strtof(at, &end);
            if(end == at) { at++; continue; }
            v[n++] = f;
            at = end;
        }
        Affine m;
        if(name == "translate") m.x = v[0], m.y = v[1];
        else if(name == "scale") m.a = v[0], m.d = n > 1 ? v[1] : v[0];
        else if(name == "matrix") m = {v[0], v[1], v[2], v[3], v[4], v[5]};
        else if(name == "rotate")
        {
            const float r = v[0] * 0.017453293f, c = cosf(r), k = sinf(r);
            m = {c, k, -k, c, v[1] - c * v[1] + k * v[2], v[2] - k * v[1] - c * v[2]};
        }
        out = out.after(m);
        i = close + 1;
    }
    return out;
}

// ---------------------------------------------------------------- filter
/** Three runs of a moving average come close to a real blur. Wide ones are done on a smaller copy.
    With edge, what lies outside looks like the edge; else it is empty. */
static void blur(Surface& s, float sigma, bool edge)
{
    if(sigma < 0.3f || s.w < 1 || s.h < 1) return;
    int down = 1;
    while(sigma / float(down) > 4 && down < 32) down *= 2;
    const int w = (s.w + down - 1) / down, h = (s.h + down - 1) / down;
    std::vector<Px> small, other(size_t(max(w, 1)) * size_t(h));
    if(down == 1) small = s.data;
    else
    {
        small.resize(size_t(w) * size_t(h));
        for(int y = 0; y < h; y++) for(int x = 0; x < w; x++)
        {
            unsigned c[4] = {0, 0, 0, 0}, n = 0;
            const int step = max(1, down / 4);                 // a few samples of each block will do
            for(int v = y * down; v < min((y + 1) * down, s.h); v += step) for(int u = x * down; u < min((x + 1) * down, s.w); u += step, n++)
            {
                const Px p = s.row(v)[u];
                for(int b = 0; b < 4; b++) c[b] += p >> (8 * b) & 255;
            }
            const unsigned all = edge ? n : unsigned(((down + step - 1) / step) * ((down + step - 1) / step));
            Px p = 0;
            for(int b = 0; b < 4; b++) p |= Px(c[b] / max(all, 1u)) << (8 * b);
            small[size_t(y) * size_t(w) + size_t(x)] = p;
        }
    }
    const float each = sigma / float(down);
    const int r = max(1, int(roundf((sqrtf(4 * each * each + 1) - 1) / 2)));     // three boxes of 2r+1
    auto line = [&](const Px* in, Px* out, int n, int in_step, int out_step) {
        unsigned c[4] = {0, 0, 0, 0};
        const unsigned size = unsigned(2 * r + 1), by = 65536 / size;
        auto at = [&](int i) -> Px { return i < 0 ? (edge ? in[0] : 0) : i >= n ? (edge ? in[(n - 1) * in_step] : 0) : in[i * in_step]; };
        for(int i = -r; i <= r; i++) { const Px p = at(i); for(int b = 0; b < 4; b++) c[b] += p >> (8 * b) & 255; }
        for(int i = 0; i < n; i++)
        {
            Px p = 0;
            for(int b = 0; b < 4; b++) p |= Px(min((c[b] * by + 32768) >> 16, 255u)) << (8 * b);
            out[i * out_step] = p;
            const Px come = at(i + r + 1), go = at(i - r);
            for(int b = 0; b < 4; b++) c[b] += (come >> (8 * b) & 255) - (go >> (8 * b) & 255);
        }
    };
    for(int turn = 0; turn < 3; turn++)
    {
        for(int y = 0; y < h; y++) line(&small[size_t(y) * size_t(w)], &other[size_t(y) * size_t(w)], w, 1, 1);
        for(int x = 0; x < w; x++) line(&other[size_t(x)], &small[size_t(x)], h, w, w);
    }
    if(down == 1) { s.data = std::move(small); return; }
    for(int y = 0; y < s.h; y++)
    {
        const float v = (float(y) + 0.5f) / float(down) - 0.5f;
        const int y0 = min(max(int(floorf(v)), 0), h - 1), y1 = min(y0 + 1, h - 1);
        const unsigned fy = unsigned(min(max(v - float(y0), 0.f), 1.f) * 256);
        const Px *a = &small[size_t(y0) * size_t(w)], *b = &small[size_t(y1) * size_t(w)];
        Px* out = s.row(y);
        for(int x = 0; x < s.w; x++)
        {
            const int whole = 2 * x + 1 - down, x0 = whole < 0 ? 0 : min(whole / (2 * down), w - 1), x1 = min(x0 + 1, w - 1);
            const unsigned fx = whole < 0 ? 0 : unsigned(whole % (2 * down)) * 128 / unsigned(down);
            out[x] = scale(scale(a[x0], 256 - fx) + scale(a[x1], fx), 256 - fy) + scale(scale(b[x0], 256 - fx) + scale(b[x1], fx), fy);
        }
    }
}

struct Filter
{
    enum Kind { COLORS, BLUR, SHADOW } kind = COLORS;
    float m[12] = {1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0};     // r g b and a constant, for each of r g b
    float alpha = 1, sigma = 0, dx = 0, dy = 0;
    Px color = 0;

    float reach() const { return kind == COLORS ? 0 : 2.6f * sigma + max(fabsf(dx), fabsf(dy)); }
    void then(const float n[12])
    {
        float out[12];
        for(int r = 0; r < 3; r++) for(int c = 0; c < 4; c++)
        {
            out[r * 4 + c] = c == 3 ? n[r * 4 + 3] : 0;
            for(int k = 0; k < 3; k++) out[r * 4 + c] += n[r * 4 + k] * m[k * 4 + c];
        }
        memcpy(m, out, sizeof m);
    }
    void apply(Surface& s, bool edge = false) const
    {
        if(kind == BLUR) { blur(s, sigma, edge); return; }
        if(kind == SHADOW)
        {
            Surface under(s.w, s.h);
            const int x0 = int(roundf(dx)), y0 = int(roundf(dy));
            for(int y = max(0, y0); y < min(s.h, s.h + y0); y++)
                for(int x = max(0, x0); x < min(s.w, s.w + x0); x++)
                    if(unsigned a = s.row(y - y0)[x - x0] >> 24) under.row(y)[x] = scale(color, a + 1);
            blur(under, sigma, false);
            for(size_t i = 0; i < s.data.size(); i++) { Px p = under.data[i]; over(p, s.data[i]); s.data[i] = p; }
            return;
        }
        int k[12];
        for(int i = 0; i < 12; i++) k[i] = int(lroundf(m[i] * 1024));
        const unsigned fade = unsigned(min(max(alpha, 0.f), 1.f) * 256);
        for(Px& p : s.data)
        {
            if(!p) continue;
            const int a = int(p >> 24), r = int(p >> 16 & 255), g = int(p >> 8 & 255), b = int(p & 255);
            Px out = Px(a) << 24;
            for(int i = 0; i < 3; i++)
            {
                const int v = (k[i * 4] * r + k[i * 4 + 1] * g + k[i * 4 + 2] * b + k[i * 4 + 3] * a + 512) >> 10;
                out |= Px(min(max(v, 0), a)) << (16 - 8 * i);
            }
            p = fade < 256 ? scale(out, fade) : out;
        }
    }
};
static std::vector<Filter> read_filters(const std::string& text, float em, float zoom)
{
    std::vector<Filter> out;
    if(text.empty()) return out;
    auto colors = [&out]() -> Filter& { if(out.empty() || out.back().kind != Filter::COLORS) out.emplace_back(); return out.back(); };
    for(const Call& c : calls(text))
    {
        if(out.size() > 8) break;
        const float n = c.inside.empty() ? 1 : float(atof(c.inside.c_str())) / (c.inside.find('%') != std::string::npos ? 100 : 1);
        if(c.name == "blur")
        {
            Filter f;
            f.kind = Filter::BLUR;
            f.sigma = min(length_of(c.inside, 0, em) * zoom, 200.f);
            if(f.sigma >= 0.3f) out.push_back(f);
        }
        else if(c.name == "drop-shadow")
        {
            Filter f;
            f.kind = Filter::SHADOW;
            float l[3] = {0, 0, 0};
            int count = 0;
            lh::web_color color(0, 0, 0);
            for(const std::string& part : split(c.inside, ' '))
            {
                if(count < 3 && (isdigit(static_cast<unsigned char>(part[0])) || strchr("-.+", part[0]))) l[count++] = length_of(part, 0, em) * zoom;
                else read_color(part, color);
            }
            f.dx = l[0]; f.dy = l[1]; f.sigma = min(l[2], 100.f); f.color = px(color);
            if(color.alpha) out.push_back(f);
        }
        else if(c.name == "opacity") colors().alpha *= min(max(n, 0.f), 1.f);
        else if(c.name == "brightness") { const float m[12] = {n, 0, 0, 0, 0, n, 0, 0, 0, 0, n, 0}; colors().then(m); }
        else if(c.name == "contrast") { const float o = (1 - n) / 2, m[12] = {n, 0, 0, o, 0, n, 0, o, 0, 0, n, o}; colors().then(m); }
        else if(c.name == "invert") { const float k = min(n, 1.f), d = 1 - 2 * k, m[12] = {d, 0, 0, k, 0, d, 0, k, 0, 0, d, k}; colors().then(m); }
        else if(c.name == "saturate" || c.name == "grayscale")
        {
            const float k = c.name[0] == 's' ? n : 1 - min(n, 1.f), r = .213f * (1 - k), g = .715f * (1 - k), b = .072f * (1 - k);
            const float m[12] = {r + k, g, b, 0, r, g + k, b, 0, r, g, b + k, 0};
            colors().then(m);
        }
        else if(c.name == "sepia")
        {
            const float k = 1 - min(n, 1.f);
            const float m[12] = {.393f + .607f * k, .769f - .769f * k, .189f - .189f * k, 0, .349f - .349f * k, .686f + .314f * k, .168f - .168f * k, 0,
                                 .272f - .272f * k, .534f - .534f * k, .131f + .869f * k, 0};
            colors().then(m);
        }
        else if(c.name == "hue-rotate")
        {
            const float turn = c.inside.find("turn") != std::string::npos ? 360.f : c.inside.find("grad") != std::string::npos ? .9f
                             : c.inside.find("rad") != std::string::npos ? 57.29578f : 1.f;
            const float r = float(atof(c.inside.c_str())) * turn * 0.017453293f, o = cosf(r), i = sinf(r);
            const float m[12] = {.213f + o * .787f - i * .213f, .715f - o * .715f - i * .715f, .072f - o * .072f + i * .928f, 0,
                                 .213f - o * .213f + i * .143f, .715f + o * .285f + i * .140f, .072f - o * .072f - i * .283f, 0,
                                 .213f - o * .213f - i * .787f, .715f - o * .715f + i * .715f, .072f + o * .928f + i * .072f, 0};
            colors().then(m);
        }
    }
    return out;
}

// ---------------------------------------------------------------- clip-path
struct Shape
{
    enum { NONE, ROUND, POINTS } kind = NONE;
    Box box{0, 0, 0, 0};
    std::vector<std::pair<float, float>> points;
    bool even_odd = false;

    void cut(Surface& s) const
    {
        if(kind == NONE) return;
        for(int y = 0; y < s.h; y++)
        {
            Px* row = s.row(y);
            if(kind == ROUND)
            {
                for(int x = 0; x < s.w; x++)
                {
                    if(!row[x]) continue;
                    const float cx = float(x) + 0.5f, cy = float(y) + 0.5f;
                    float k = min(1.f, max(0.f, min(min(cx - box.x0, box.x1 - cx), min(cy - box.y0, box.y1 - cy)) + 0.5f));
                    if(k > 0) k *= box.cover(cx, cy);
                    if(k < 0.996f) row[x] = scale(row[x], unsigned(k * 256));
                }
                continue;
            }
            constexpr int LINES = 4;                // looked at within each row of pixels
            std::vector<float> cover(size_t(s.w) + 1, 0.f);
            for(int n = 0; n < LINES; n++)
            {
                const float at = float(y) + (float(n) + 0.5f) / LINES;
                std::vector<std::pair<float, int>> cross;
                for(size_t i = 0; i < points.size(); i++)
                {
                    const auto &a = points[i], &b = points[(i + 1) % points.size()];
                    if((a.second <= at) != (b.second <= at))
                        cross.emplace_back(a.first + (at - a.second) / (b.second - a.second) * (b.first - a.first), a.second < b.second ? 1 : -1);
                }
                std::sort(cross.begin(), cross.end());
                int inside = 0;
                for(size_t i = 0; i + 1 < cross.size(); i++)
                {
                    inside += even_odd ? 1 : cross[i].second;
                    if(even_odd ? !(inside & 1) : !inside) continue;
                    const float x0 = min(max(cross[i].first, 0.f), float(s.w)), x1 = min(max(cross[i + 1].first, 0.f), float(s.w));
                    for(int x = int(x0); x < s.w && float(x) < x1; x++) cover[size_t(x)] += (min(x1, float(x + 1)) - max(x0, float(x))) / LINES;
                }
            }
            for(int x = 0; x < s.w; x++) if(row[x] && cover[size_t(x)] < 0.996f) row[x] = scale(row[x], unsigned(cover[size_t(x)] * 256));
        }
    }
};
static Shape read_shape(const std::string& text, const Box& b, float em, float zoom)
{
    Shape out;
    const std::vector<Call> all = calls(text);
    if(all.empty()) return out;
    const std::string& name = all[0].name;
    const float w = (b.x1 - b.x0) / zoom, h = (b.y1 - b.y0) / zoom;     // CSS px
    auto place = [&](const std::string& s, bool across) {
        const float whole = across ? w : h;
        return (across ? b.x0 : b.y0) + zoom * (s == "center" ? whole / 2 : s == "left" || s == "top" ? 0 : s == "right" || s == "bottom" ? whole : length_of(s, whole, em));
    };
    std::vector<std::string> words = split(all[0].inside, ' ');
    if(name == "circle" || name == "ellipse")
    {
        float cx = (b.x0 + b.x1) / 2, cy = (b.y0 + b.y1) / 2;
        std::vector<std::string> sizes;
        for(size_t i = 0; i < words.size(); i++)
        {
            if(words[i] != "at") { sizes.push_back(words[i]); continue; }
            if(i + 1 < words.size() && (words[i + 1] == "top" || words[i + 1] == "bottom") ) { cy = place(words[i + 1], false); if(i + 2 < words.size()) cx = place(words[i + 2], true); }
            else { if(i + 1 < words.size()) cx = place(words[i + 1], true); if(i + 2 < words.size()) cy = place(words[i + 2], false); }
            break;
        }
        const float left = cx - b.x0, right = b.x1 - cx, top = cy - b.y0, bottom = b.y1 - cy;
        auto radius = [&](size_t i, float near_side, float far_side, float whole) {
            return sizes.size() <= i || sizes[i] == "closest-side" ? near_side : sizes[i] == "farthest-side" ? far_side : zoom * length_of(sizes[i], whole, em);
        };
        float rx, ry;
        if(name == "circle") rx = ry = radius(0, min(min(left, right), min(top, bottom)), max(max(left, right), max(top, bottom)), sqrtf((w * w + h * h) / 2));
        else rx = radius(0, min(left, right), max(left, right), w), ry = radius(1, min(top, bottom), max(top, bottom), h);
        out.kind = Shape::ROUND;
        out.box = Box{cx - rx, cy - ry, cx + rx, cy + ry};
        for(int i = 0; i < 4; i++) out.box.rx[i] = rx, out.box.ry[i] = ry;
        out.box.settle();
    }
    else if(name == "inset" || name == "xywh" || name == "rect")
    {
        std::vector<float> sides, corners;
        const auto rounded = std::find(words.begin(), words.end(), "round");
        for(auto i = words.begin(); i != rounded; ++i) sides.push_back(length_of(*i, sides.size() % 2 ? w : h, em) * zoom);
        for(auto i = rounded; i != words.end() && *i != "/"; ++i) if(*i != "round") corners.push_back(length_of(*i, w, em) * zoom);
        if(sides.empty()) return out;
        if(name != "inset")                         // left, top, width, height; or where the sides are, from the corner at the top left
        {
            if(sides.size() != 4) return out;
            for(size_t i = 0; i < 4; i++) sides[i] = length_of(words[i], name == "rect" ? (i % 2 ? w : h) : (i % 2 ? h : w), em) * zoom;
            const float wide = b.x1 - b.x0, high = b.y1 - b.y0;
            if(name == "xywh") sides = {sides[1], wide - sides[0] - sides[2], high - sides[1] - sides[3], sides[0]};
            else sides = {words[0] == "auto" ? 0 : sides[0], words[1] == "auto" ? 0 : wide - sides[1], words[2] == "auto" ? 0 : high - sides[2], words[3] == "auto" ? 0 : sides[3]};
        }
        auto side = [](const std::vector<float>& v, size_t i) { return v.empty() ? 0.f : v[i < v.size() ? i : i == 3 && v.size() > 1 ? 1 : 0]; };
        out.kind = Shape::ROUND;
        out.box = Box{b.x0 + side(sides, 3), b.y0 + side(sides, 0), b.x1 - side(sides, 1), b.y1 - side(sides, 2)};
        for(size_t i = 0; i < 4; i++) out.box.rx[i] = out.box.ry[i] = side(corners, i);
        out.box.settle();
    }
    else if(name == "polygon")
    {
        for(const std::string& point : split(all[0].inside, ','))
        {
            const std::vector<std::string> xy = split(point, ' ');
            if(xy.size() == 1) { out.even_odd = xy[0] == "evenodd"; continue; }
            if(xy.size() != 2 || out.points.size() > 500) return out;
            out.points.emplace_back(place(xy[0], true), place(xy[1], false));
        }
        if(out.points.size() > 2) out.kind = Shape::POINTS;
    }
    else if(name == "path")
    {
        const size_t from = all[0].inside.find_first_of("\"'"), to = all[0].inside.find_last_of("\"'");
        if(from == std::string::npos || to <= from + 1 || to - from > 20000) return out;
        out.even_odd = all[0].inside.compare(0, 7, "evenodd") == 0;
        const std::string d = all[0].inside.substr(from + 1, to - from - 1);
        if(d.find_first_of("<>\"'") != std::string::npos) return out;
        std::string svg = "<svg xmlns=\"http://www.w3.org/2000/svg\"><path d=\"" + d + "\"/></svg>";
        NSVGimage* im = nsvgParse(&svg[0], "px", 96);
        if(!im) return out;
        // The parts hang together by lines there and back, which enclose nothing.
        for(NSVGshape* shape = im->shapes; shape; shape = shape->next)
            for(NSVGpath* p = shape->paths; p && out.points.size() < 4000; p = p->next)
            {
                const size_t start = out.points.size();
                auto add = [&](float x, float y) { out.points.emplace_back(b.x0 + x * zoom, b.y0 + y * zoom); };
                add(p->pts[0], p->pts[1]);
                for(int i = 0; i + 3 < p->npts; i += 3)
                {
                    const float* q = &p->pts[i * 2];
                    for(int n = 1; n <= 8; n++)
                    {
                        const float t = float(n) / 8, u = 1 - t, k0 = u * u * u, k1 = 3 * u * u * t, k2 = 3 * u * t * t, k3 = t * t * t;
                        add(k0 * q[0] + k1 * q[2] + k2 * q[4] + k3 * q[6], k0 * q[1] + k1 * q[3] + k2 * q[5] + k3 * q[7]);
                    }
                }
                const auto first = out.points[start], origin = out.points[0];
                out.points.push_back(first);
                if(start) out.points.push_back(origin);
            }
        nsvgDelete(im);
        if(out.points.size() > 2) out.kind = Shape::POINTS;
    }
    return out;
}
