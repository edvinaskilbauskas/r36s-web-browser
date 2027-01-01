/* Vector pictures. nanosvg turns paths into pixels; what it does not know is done here: styles, <use>, parts of
 * other files, masks, clips, patterns, pictures inside, percentages and text. Included by pagehost.cpp.
 *
 * The file is read into a tree. Shapes next to each other are written into a small plain SVG with all their
 * properties worked out, in pixels, and that goes through nanosvg. Only what has to be put together first,
 * such as something behind a mask, gets a picture of its own. */

namespace svg
{
struct Node
{
    std::string name, text;                 // small letters; no name: text
    std::vector<std::pair<std::string, std::string>> attrs;
    std::vector<std::unique_ptr<Node>> children;
    const Node* parent = nullptr;
    const std::string* find(const char* key) const
    {
        for(auto& a : attrs) if(a.first == key) return &a.second;
        return nullptr;
    }
    std::string get(const char* key) const { auto v = find(key); return v ? *v : std::string(); }
};

static std::string lower(std::string s)
{
    for(char& c : s) c = char(tolower(static_cast<unsigned char>(c)));
    return s;
}
static bool space(char c) { return c == ' ' || c == '\t' || c == '\r' || c == '\n' || c == '\f'; }
static std::string entities(const std::string& s)
{
    if(s.find('&') == std::string::npos) return s;
    std::string out;
    for(size_t i = 0; i < s.size(); i++)
    {
        if(s[i] != '&') { out += s[i]; continue; }
        const size_t end = s.find(';', i);
        if(end == std::string::npos || end > i + 12) { out += '&'; continue; }
        const std::string word = plain_words(s.substr(i, end - i + 1));
        if(word[0] == '&' && s.compare(i, 5, "&amp;")) { out += '&'; continue; }
        out += word;
        i = end;
    }
    return out;
}
/** Reads what files and pages have, tidy or not. */
static std::unique_ptr<Node> read(const std::string& s)
{
    std::unique_ptr<Node> root(new Node);
    Node* at = root.get();
    int depth = 0, count = 0;
    for(size_t i = 0; i < s.size() && count < 60000;)
    {
        if(s[i] != '<')
        {
            const size_t end = min(s.find('<', i), s.size());
            if(depth && (at->name == "text" || at->name == "tspan" || at->name == "textpath" || at->name == "a" || at->name == "style"))
            {
                std::unique_ptr<Node> n(new Node);
                n->text = s.substr(i, end - i);
                n->parent = at;
                at->children.push_back(std::move(n));
                count++;
            }
            i = end;
            continue;
        }
        if(!s.compare(i, 4, "<!--")) { i = s.find("-->", i + 4); if(i == std::string::npos) break; i += 3; continue; }
        if(!s.compare(i, 9, "<![CDATA["))
        {
            const size_t end = s.find("]]>", i);
            std::unique_ptr<Node> n(new Node);
            n->text = s.substr(i + 9, end == std::string::npos ? end : end - i - 9);
            n->parent = at;
            at->children.push_back(std::move(n));
            if(end == std::string::npos) break;
            i = end + 3;
            continue;
        }
        if(i + 1 < s.size() && (s[i + 1] == '?' || s[i + 1] == '!'))
        {
            size_t end = s.find('>', i);
            const size_t inner = s.find('[', i);
            if(s[i + 1] == '!' && inner < end) end = s.find("]", inner), end = end == std::string::npos ? end : s.find('>', end);
            if(end == std::string::npos) break;
            i = end + 1;
            continue;
        }
        const bool closes = i + 1 < s.size() && s[i + 1] == '/';
        size_t k = i + (closes ? 2 : 1);
        const size_t from = k;
        while(k < s.size() && !space(s[k]) && s[k] != '>' && s[k] != '/') k++;
        std::string name = lower(s.substr(from, k - from));
        const size_t colon = name.find(':');
        if(colon != std::string::npos) name = name.compare(0, 4, "svg:") ? "-" + name : name.substr(4);
        if(closes)
        {
            const Node* up = at;
            while(up && up->name != name) up = up->parent;
            if(up && up->parent) { while(at != up) at = const_cast<Node*>(at->parent), depth--; at = const_cast<Node*>(at->parent); depth--; }
            k = s.find('>', k);
            if(k == std::string::npos) break;
            i = k + 1;
            continue;
        }
        std::unique_ptr<Node> n(new Node);
        n->name = name;
        n->parent = at;
        bool alone = false;
        while(k < s.size() && s[k] != '>')
        {
            if(space(s[k])) { k++; continue; }
            if(s[k] == '/') { alone = k + 1 < s.size() && s[k + 1] == '>'; k++; continue; }
            const size_t a = k;
            while(k < s.size() && !space(s[k]) && s[k] != '=' && s[k] != '>' && !(s[k] == '/' && k + 1 < s.size() && s[k + 1] == '>')) k++;
            if(k == a) { k++; continue; }
            std::string key = lower(s.substr(a, k - a)), value;
            size_t b = k;
            while(b < s.size() && space(s[b])) b++;
            if(b < s.size() && s[b] == '=')
            {
                k = b + 1;
                while(k < s.size() && space(s[k])) k++;
                if(k < s.size() && (s[k] == '"' || s[k] == '\''))
                {
                    const size_t end = min(s.find(s[k], k + 1), s.size());
                    value = s.substr(k + 1, end - k - 1);
                    k = min(end + 1, s.size());
                }
                else
                {
                    const size_t c = k;
                    while(k < s.size() && !space(s[k]) && s[k] != '>') k++;
                    if(k > c && s[k - 1] == '/' && k < s.size() && s[k] == '>') k--;
                    value = s.substr(c, k - c);
                }
            }
            if(key == "xlink:href") key = "href";
            if(!n->find(key.c_str())) n->attrs.emplace_back(std::move(key), entities(value));
        }
        i = min(k + 1, s.size());
        count++;
        Node* made = n.get();
        at->children.push_back(std::move(n));
        if(!alone && depth < 150) at = made, depth++;
    }
    return root;
}

/** One rule of a <style> in the file. */
struct Part { char how = ' '; std::string name, id; std::vector<std::string> classes; };       // how: it stands to the one before
struct Rule { std::vector<Part> parts; int weight = 0; std::vector<std::pair<std::string, std::string>> what; };

static void declarations(const std::string& s, std::vector<std::pair<std::string, std::string>>& out)
{
    for(const std::string& one : split(s, ';'))
    {
        const size_t colon = one.find(':');
        if(colon == std::string::npos) continue;
        std::string name = strip(one.substr(0, colon)), value = strip(one.substr(colon + 1));
        const size_t important = value.find("!important");
        if(important != std::string::npos) value = strip(value.substr(0, important));
        if(name.compare(0, 2, "--")) name = lower(name);
        out.emplace_back(name, value);
    }
}
static bool selector(const std::string& s, Rule& rule)
{
    char how = ' ';
    for(size_t i = 0; i < s.size();)
    {
        if(space(s[i])) { i++; continue; }
        if(s[i] == '>') { how = '>'; i++; continue; }
        Part p;
        p.how = how;
        how = ' ';
        while(i < s.size() && !space(s[i]) && s[i] != '>')
        {
            const char kind = s[i];
            if(kind == '*') { i++; continue; }
            if(kind == '.' || kind == '#') i++;
            const size_t a = i;
            while(i < s.size() && (isalnum(static_cast<unsigned char>(s[i])) || s[i] == '-' || s[i] == '_' || (s[i] & 0x80) || s[i] == '\\')) i += s[i] == '\\' ? 2 : 1;
            if(i == a) return false;                    // more than such files need
            std::string word = s.substr(a, min(i, s.size()) - a);
            word.erase(std::remove(word.begin(), word.end(), '\\'), word.end());
            if(kind == '.') p.classes.push_back(word), rule.weight += 100;
            else if(kind == '#') p.id = word, rule.weight += 10000;
            else p.name = lower(word), rule.weight++;
        }
        rule.parts.push_back(std::move(p));
    }
    return !rule.parts.empty();
}
static void rules_of(const std::string& css, std::vector<Rule>& out)
{
    std::string s;
    for(size_t i = 0; i < css.size(); i++)
        if(css[i] == '/' && i + 1 < css.size() && css[i + 1] == '*') { i = css.find("*/", i + 2); if(i == std::string::npos) break; i++; }
        else s += css[i];
    for(size_t i = 0; i < s.size() && out.size() < 2000;)
    {
        const size_t open = s.find('{', i);
        if(open == std::string::npos) break;
        const std::string head = strip(s.substr(i, open - i));
        size_t end = open + 1;
        for(int depth = 1; end < s.size() && depth; end++) depth += s[end] == '{' ? 1 : s[end] == '}' ? -1 : 0;
        i = end;
        if(head.empty() || head[0] == '@') continue;    // it does not move, and has one size
        Rule rule;
        declarations(s.substr(open + 1, end - open - 2), rule.what);
        for(const std::string& one : split(head, ','))
        {
            Rule r;
            if(!selector(one, r)) continue;
            r.what = rule.what;
            out.push_back(std::move(r));
        }
    }
    std::stable_sort(out.begin(), out.end(), [](const Rule& a, const Rule& b) { return a.weight < b.weight; });
}
static bool fits(const Part& p, const Node& n)
{
    if(!p.name.empty() && p.name != n.name) return false;
    if(!p.id.empty() && p.id != n.get("id")) return false;
    if(p.classes.empty()) return true;
    const std::string* list = n.find("class");
    if(!list) return false;
    for(const std::string& c : p.classes)
    {
        bool has = false;
        for(size_t i = 0; !has && (i = list->find(c, i)) != std::string::npos; i += c.size())
            has = (!i || space((*list)[i - 1])) && (i + c.size() == list->size() || space((*list)[i + c.size()]));
        if(!has) return false;
    }
    return true;
}
static bool fits(const Rule& r, const Node& n)
{
    size_t k = r.parts.size() - 1;
    if(!fits(r.parts[k], n)) return false;
    const Node* at = n.parent;
    while(k)
    {
        const char how = r.parts[k--].how;
        if(how == '>') { if(!at || !fits(r.parts[k], *at)) return false; at = at->parent; continue; }
        while(at && !fits(r.parts[k], *at)) at = at->parent;
        if(!at) return false;
        at = at->parent;
    }
    return true;
}

struct State                                            // what is handed down
{
    Affine m;
    std::string fill = "#000", stroke = "none", color = "#000";
    float opacity = 1, fill_opacity = 1, stroke_opacity = 1, width = 1, miter = 4, offset = 0;
    std::string cap = "butt", join = "miter", dash;
    bool even_odd = false, clip_even_odd = false, seen = true, still = false;
    float vw = 100, vh = 100;                           // what percentages are of
    float size = 16;
    int anchor = 0, weight = 400;
    bool mono = false, serif = false, italic = false, middle = false;
};

struct Outside                                          // what the drawing may ask for
{
    std::function<Picture*(const std::string&)> picture;                    // by address; null while it is not here
    std::function<const std::string*(const std::string&, const std::string&)> file;        // the text with an id in it: address, id
    std::function<std::string(const std::string&)> variable;
};

class Drawing
{
    const Outside& ask;
    std::vector<std::unique_ptr<Node>> trees;
    std::vector<const std::string*> read_already;
    std::vector<Rule> rules;
    std::vector<std::unique_ptr<Surface>> layers;
    std::string shapes, defs;                           // not painted yet
    int grads = 0, pictures = 0, used = 0, steps = 0;
    typedef std::vector<std::pair<std::string, std::string>> Styles;

public:
    explicit Drawing(const Outside& o) : ask(o) {}

    void draw(const std::string& text, Surface& out, const std::string& color, const std::string& fill)
    {
        std::unique_ptr<Node> tree = read(text);
        const Node* top = first(*tree, "svg");
        if(!top) return;
        find_styles(*tree);
        if(!styles_of_page.empty()) number_all(*top);

        State st;
        st.color = color;
        trees.push_back(std::move(tree));
        layers.emplace_back(new Surface(out.w, out.h));
        Styles own = styles(*top);
        // What the page's style sheets say about the element itself has been worked out already.
        if(!fill.empty()) own.emplace_back("fill", fill);
        own.erase(std::remove_if(own.begin(), own.end(), [](auto& s) { return s.first == "display" || s.first == "opacity" || s.first == "transform" || s.first == "visibility"; }), own.end());
        apply(own, st);
        float box[4];
        const bool has = view_box(*top, box);
        float w = float(out.w), h = float(out.h);
        if(!has)
        {
            box[0] = box[1] = 0;
            box[2] = plain(*top, "width"); box[3] = plain(*top, "height");
            if(box[2] <= 0 || box[3] <= 0) box[2] = given_w > 0 ? given_w : w, box[3] = given_h > 0 ? given_h : h;
        }
        st.m = fit(box, w, h, top->get("preserveaspectratio"));
        st.vw = box[2]; st.vh = box[3];
        inside(*top, st);
        flush();
        out.data = std::move(layers.back()->data);
        layers.pop_back();
    }
    bool lacks = false;                                 // something of another file was not here
    std::vector<std::string> styles_of_page;            // for each element, in their order
    float given_w = 0, given_h = 0;                     // CSS size, for drawings that do not say their own

private:
    std::unordered_map<const Node*, size_t> numbers;
    void number_all(const Node& n)
    {
        numbers.emplace(&n, numbers.size());
        for(auto& c : n.children) if(!c->name.empty()) number_all(*c);
    }
    static const Node* first(const Node& n, const char* name)
    {
        for(auto& c : n.children)
        {
            if(c->name == name) return c.get();
            if(const Node* found = first(*c, name)) return found;
        }
        return nullptr;
    }
    static const Node* by_id(const Node& n, const std::string& id)
    {
        for(auto& c : n.children)
        {
            const std::string* own = c->find("id");
            if(own && *own == id) return c.get();
            if(const Node* found = by_id(*c, id)) return found;
        }
        return nullptr;
    }
    void find_styles(const Node& n)
    {
        for(auto& c : n.children)
        {
            if(c->name != "style") { find_styles(*c); continue; }
            std::string css;
            for(auto& t : c->children) css += t->text;
            rules_of(css, rules);
        }
    }
    const Node* refer(const std::string& href)
    {
        const size_t hash = href.find('#');
        if(hash == std::string::npos || hash + 1 >= href.size()) return nullptr;
        const std::string id = href.substr(hash + 1), file = href.substr(0, hash);
        if(file.empty())
            for(auto& t : trees) if(const Node* n = by_id(*t, id)) return n;
        const std::string* text = nullptr;
        if(file.empty())        // named inside another file: a part of that same file
            for(auto* t : read_already) if(t->find("id=\"" + id + "\"") != std::string::npos || t->find("id='" + id + "'") != std::string::npos) { text = t; break; }
        if(!text && ask.file) text = ask.file(file, id);
        if(!text) { lacks = lacks || !file.empty(); return nullptr; }
        // Files with hundreds of icons: only the one that is needed is read.
        size_t at = std::string::npos;
        for(const char* quote : {"\"", "'", ""})
        {
            const std::string what = std::string("id=") + quote + id + quote;
            for(at = text->find(what); at != std::string::npos; at = text->find(what, at + 1))
                if(at && space((*text)[at - 1]) && (*quote || at + what.size() >= text->size() || strchr(" \t\r\n/>", (*text)[at + what.size()]))) break;
            if(at != std::string::npos) break;
        }
        const size_t open = at == std::string::npos ? at : text->rfind('<', at);
        if(open == std::string::npos) return nullptr;
        size_t name_end = open + 1;
        while(name_end < text->size() && !space((*text)[name_end])) name_end++;
        const std::string name = text->substr(open + 1, name_end - open - 1), start = "<" + name, end = "</" + name;
        size_t to = text->find('>', at);
        if(to == std::string::npos) return nullptr;
        if((*text)[to - 1] != '/')
            for(int depth = 1; depth && to != std::string::npos;)
            {
                const size_t down = text->find(end, to), more = text->find(start, to);
                if(down == std::string::npos) { to = text->size() - 1; break; }
                if(more < down)
                {
                    to = text->find('>', more);
                    if(to != std::string::npos && (*text)[to - 1] != '/' && strchr(" \t\r\n>", (*text)[more + start.size()])) depth++;
                }
                else to = text->find('>', down), depth--;
            }
        if(to == std::string::npos) to = text->size() - 1;
        if(std::find(read_already.begin(), read_already.end(), text) == read_already.end())
        {
            read_already.push_back(text);
            const size_t style = text->find("<style");
            if(style != std::string::npos && text->size() < 100000) find_styles(*read(*text));
        }
        trees.push_back(read(text->substr(open, to - open + 1)));
        return by_id(*trees.back(), id);
    }

    Styles styles(const Node& n) const
    {
        static const std::set<std::string> known = {"fill", "stroke", "color", "opacity", "fill-opacity", "stroke-opacity", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-miterlimit",
            "stroke-dasharray", "stroke-dashoffset", "fill-rule", "clip-rule", "display", "visibility", "font-size", "font-weight", "font-family", "font-style", "text-anchor", "dominant-baseline",
            "mask", "clip-path", "filter", "transform", "stop-color", "stop-opacity", "vector-effect"};
        Styles out;
        for(auto& a : n.attrs) if(known.count(a.first)) out.push_back(a);
        for(auto& r : rules) if(fits(r, n)) out.insert(out.end(), r.what.begin(), r.what.end());
        if(numbers.size() == styles_of_page.size())
        {
            auto it = numbers.find(&n);
            if(it != numbers.end()) declarations(styles_of_page[it->second], out);
        }
        if(const std::string* s = n.find("style")) declarations(*s, out);
        for(auto& s : out)
            for(int turn = 0; turn < 4; turn++)         // var(--x, other)
            {
                const size_t at = s.second.find("var(");
                if(at == std::string::npos) break;
                size_t end = at + 4;
                for(int depth = 1; end < s.second.size() && depth; end++) depth += s.second[end] == '(' ? 1 : s.second[end] == ')' ? -1 : 0;
                const std::string in = s.second.substr(at + 4, end - at - 5);
                const size_t comma = in.find(',');
                const std::string name = strip(in.substr(0, comma));
                std::string value;
                bool found = false;
                for(const Node* up = &n; up && !found; up = up->parent)
                    if(const std::string* st = up->find("style"))
                    {
                        Styles own;
                        declarations(*st, own);
                        for(auto& o : own) if(o.first == name) value = o.second, found = true;
                    }
                if(!found && ask.variable) value = ask.variable(name), found = !value.empty();
                if(!found && comma != std::string::npos) value = strip(in.substr(comma + 1));
                s.second.replace(at, end - at, value);
            }
        return out;
    }
    static const std::string* last(const Styles& s, const char* name)
    {
        for(size_t i = s.size(); i-- > 0;) if(s[i].first == name) return &s[i].second;
        return nullptr;
    }
    static std::string number(float f)
    {
        char s[32];
        snprintf(s, sizeof s, "%g", std::isfinite(f) ? double(f) : 0.);
        return s;
    }
    static float share(const std::string& s) { return min(1.f, max(0.f, float(atof(s.c_str())) / (s.find('%') != std::string::npos ? 100 : 1))); }
    static float length(const std::string& s, float whole, float em)
    {
        if(s.find_first_of("(%a") == std::string::npos && s.find_first_not_of("0123456789.-+ ") == std::string::npos) return float(atof(s.c_str()));
        return length_of(s, whole, em);
    }
    void apply(const Styles& own, State& st) const
    {
        if(const std::string* c = last(own, "color")) if(*c != "inherit" && lower(*c) != "currentcolor") st.color = *c;
        for(auto& [name, value] : own)
        {
            if(value.empty() || value == "inherit") continue;
            const bool current = value.size() == 12 && lower(value) == "currentcolor";
            if(name == "fill") st.fill = current ? st.color : value;
            else if(name == "stroke") st.stroke = current ? st.color : value;
            else if(name == "fill-opacity") st.fill_opacity = share(value);
            else if(name == "stroke-opacity") st.stroke_opacity = share(value);
            else if(name == "stroke-width") st.width = length(value, sqrtf((st.vw * st.vw + st.vh * st.vh) / 2), st.size);
            else if(name == "stroke-linecap") st.cap = value;
            else if(name == "stroke-linejoin") st.join = value;
            else if(name == "stroke-miterlimit") st.miter = float(atof(value.c_str()));
            else if(name == "stroke-dasharray") st.dash = value == "none" ? "" : value;
            else if(name == "stroke-dashoffset") st.offset = length(value, st.vw, st.size);
            else if(name == "fill-rule") st.even_odd = value == "evenodd";
            else if(name == "clip-rule") st.clip_even_odd = value == "evenodd";
            else if(name == "visibility") st.seen = value == "visible";
            else if(name == "font-size") { const float f = length(value, st.size, st.size); if(f > 0) st.size = f; }
            else if(name == "font-weight") st.weight = value == "bold" ? 700 : value == "normal" ? 400 : max(100, atoi(value.c_str()));
            else if(name == "font-style") st.italic = value == "italic" || value == "oblique";
            else if(name == "font-family")
                st.mono = value.find("mono") != std::string::npos || value.find("ourier") != std::string::npos,
                st.serif = !st.mono && (value.compare(0, 5, "serif") == 0 || value.find("Georgia") != std::string::npos || value.find("Times") != std::string::npos);
            else if(name == "text-anchor") st.anchor = value == "middle" ? 1 : value == "end" ? 2 : 0;
            else if(name == "dominant-baseline") st.middle = value == "middle" || value == "central";
        }
    }
    static bool view_box(const Node& n, float out[4])
    {
        std::string vb = n.get("viewbox");
        std::replace(vb.begin(), vb.end(), ',', ' ');
        return sscanf(vb.c_str(), "%f %f %f %f", out, out + 1, out + 2, out + 3) == 4 && out[2] > 0 && out[3] > 0;
    }
    static float plain(const Node& n, const char* name)
    {
        const std::string v = n.get(name);
        return v.find('%') != std::string::npos ? 0 : length(v, 0, 16);
    }
    /** From the coordinates of a viewBox to those of a place w by h. */
    static Affine fit(const float box[4], float w, float h, const std::string& how)
    {
        float kx = w / box[2], ky = h / box[3], x = 0, y = 0;
        if(how.compare(0, 4, "none"))
        {
            const float k = how.find("slice") != std::string::npos ? max(kx, ky) : min(kx, ky);
            const auto side = [&](const char* least, const char* most) { return how.find(least) != std::string::npos ? 0.f : how.find(most) != std::string::npos ? 1.f : .5f; };
            x = (w - box[2] * k) * side("xMin", "xMax");
            y = (h - box[3] * k) * side("YMin", "YMax");
            kx = ky = k;
        }
        return Affine{kx, 0, 0, ky, x - box[0] * kx, y - box[1] * ky};
    }
    static std::string reference(const std::string* v)
    {
        if(!v) return "";
        const size_t a = v->find("url("), b = v->find(')', a == std::string::npos ? 0 : a);
        if(a == std::string::npos || b == std::string::npos) return "";
        std::string s = strip(v->substr(a + 4, b - a - 4));
        if(s.size() > 1 && (s[0] == '"' || s[0] == '\'')) s = s.substr(1, s.size() - 2);
        return s;
    }

    // ---- painting
    void flush()
    {
        if(shapes.empty()) return;
        Surface& to = *layers.back();
        std::string all = "<svg width=\"" + std::to_string(to.w) + "\" height=\"" + std::to_string(to.h) + "\"><defs>" + defs + "</defs>" + shapes + "</svg>";
        shapes.clear();
        defs.clear();
        NSVGimage* im = nsvgParse(&all[0], "px", 96);
        if(!im) return;
        if(!rasterizer) rasterizer = nsvgCreateRasterizer();
        bool fresh = true;
        for(size_t i = 0; fresh && i < to.data.size(); i++) fresh = !to.data[i];
        std::unique_ptr<Surface> other;
        if(!fresh) other.reset(new Surface(to.w, to.h));
        Surface& on = fresh ? to : *other;
        nsvgRasterize(rasterizer, im, 0, 0, 1, reinterpret_cast<unsigned char*>(on.data.data()), to.w, to.h, to.w * 4);
        nsvgDelete(im);
        for(size_t i = 0; i < on.data.size(); i++)
        {
            const Px q = on.data[i];
            if(!q) continue;
            const Px p = px(q & 255, q >> 8 & 255, q >> 16 & 255, q >> 24);
            if(fresh) to.data[i] = p;
            else over(to.data[i], p);
        }
    }
    void push() { flush(); layers.emplace_back(new Surface(layers.back()->w, layers.back()->h)); pictures++; }
    std::unique_ptr<Surface> pop() { flush(); auto top = std::move(layers.back()); layers.pop_back(); return top; }

    /** "red" -> fill="#ff0000", and how much can be seen of it. */
    std::string paint(const char* name, const std::string& value, float opacity, const State& st)
    {
        std::string out = std::string(" ") + name + "=\"";
        if(value == "none" || value.empty()) return out + "none\"";
        const std::string ref = reference(&value);
        std::string color = value;
        if(!ref.empty())
        {
            const Node* g = refer(ref);
            const std::string id = g ? gradient(*g, st) : "";
            if(!id.empty()) return out + "url(#" + id + ")\" " + name + "-opacity=\"" + number(opacity) + "\"";
            color = strip(value.substr(min(value.find(')') + 1, value.size())));
            if(color.empty()) return out + "none\"";
        }
        lh::web_color c;
        if(lower(color) == "currentcolor") color = st.color;
        if(!read_color(color, c)) return out + (ref.empty() && !strcmp(name, "fill") ? "#000000\"" : "none\"");
        char s[16];
        snprintf(s, sizeof s, "#%02x%02x%02x", c.red, c.green, c.blue);
        return out + s + "\" " + name + "-opacity=\"" + number(opacity * float(c.alpha) / 255) + "\"";
    }
    /** Writes a gradient for nanosvg, with what it takes from others. Returns its name there. */
    std::string gradient(const Node& g, const State& st)
    {
        if(g.name != "lineargradient" && g.name != "radialgradient") return "";
        const bool radial = g.name[0] == 'r';
        std::map<std::string, std::string> attrs;
        const Node *from = &g, *stops = nullptr;
        for(int n = 0; from && n < 6; n++)
        {
            for(auto& a : from->attrs) if(a.first != "id" && a.first != "href") attrs.insert(a);
            if(!stops) for(auto& c : from->children) if(c->name == "stop") { stops = from; break; }
            const std::string href = from->get("href");
            from = href.empty() ? nullptr : refer(href);
        }
        if(!stops) return "";
        const bool user = attrs["gradientunits"] == "userSpaceOnUse";
        const auto value = [&](const char* name, const char* start, float whole) {
            std::string v = attrs.count(name) ? attrs[name] : start;
            if(!user) return v;
            return number(length(v, whole, st.size));
        };
        const std::string id = "g" + std::to_string(grads++);
        std::string s = std::string(radial ? "<radialGradient" : "<linearGradient") + " id=\"" + id + "\" gradientUnits=\"" + (user ? "userSpaceOnUse" : "objectBoundingBox") + "\"";
        const auto put = [&](const char* name, const std::string& v) { s += std::string(" ") + name + "=\"" + v + "\""; };
        if(radial)
        {
            const float both = sqrtf((st.vw * st.vw + st.vh * st.vh) / 2);
            const std::string cx = value("cx", "50%", st.vw), cy = value("cy", "50%", st.vh);
            put("cx", cx); put("cy", cy); put("r", value("r", "50%", both));
            put("fx", attrs.count("fx") ? value("fx", "", st.vw) : cx); put("fy", attrs.count("fy") ? value("fy", "", st.vh) : cy);
        }
        else { put("x1", value("x1", "0%", st.vw)); put("y1", value("y1", "0%", st.vh)); put("x2", value("x2", "100%", st.vw)); put("y2", value("y2", "0%", st.vh)); }
        if(attrs.count("gradienttransform")) put("gradientTransform", matrix(svg_transform(attrs["gradienttransform"])));
        if(attrs.count("spreadmethod")) put("spreadMethod", attrs["spreadmethod"]);
        s += ">";
        for(auto& c : stops->children)
        {
            if(c->name != "stop") continue;
            const Styles own = styles(*c);
            const std::string *color = last(own, "stop-color"), *opacity = last(own, "stop-opacity");
            std::string text = color ? *color : "#000";
            if(lower(text) == "currentcolor") text = st.color;
            lh::web_color w(0, 0, 0);
            read_color(text, w);
            char is[16];
            snprintf(is, sizeof is, "#%02x%02x%02x", w.red, w.green, w.blue);
            s += "<stop offset=\"" + number(share(c->get("offset"))) + "\" stop-color=\"" + is + "\" stop-opacity=\"" +
                 number((opacity ? share(*opacity) : 1) * float(w.alpha) / 255) + "\"/>";
        }
        defs += s + (radial ? "</radialGradient>" : "</linearGradient>");
        return id;
    }
    static std::string matrix(const Affine& m)
    {
        return "matrix(" + number(m.a) + " " + number(m.b) + " " + number(m.c) + " " + number(m.d) + " " + number(m.x) + " " + number(m.y) + ")";
    }
    /** The shape itself, with numbers in place of percentages. */
    std::string geometry(const Node& n, const State& st, bool& ok) const
    {
        ok = true;
        const auto at = [&](const char* name, float whole) { const std::string* v = n.find(name); return v ? length(*v, whole, st.size) : 0.f; };
        const auto put = [](const char* name, float v) { return std::string(" ") + name + "=\"" + number(v) + "\""; };
        if(n.name == "path" || n.name == "polygon" || n.name == "polyline")
        {
            const std::string d = n.get(n.name == "path" ? "d" : "points");
            ok = !d.empty() && d.find_first_of("<>\"&") == std::string::npos;
            return ok ? (n.name == "path" ? " d=\"" : " points=\"") + d + "\"" : "";
        }
        if(n.name == "rect")
        {
            const float w = at("width", st.vw), h = at("height", st.vh);
            float rx = at("rx", st.vw), ry = at("ry", st.vh);
            if(!n.find("rx")) rx = ry;
            if(!n.find("ry")) ry = rx;
            ok = w > 0 && h > 0;
            return put("x", at("x", st.vw)) + put("y", at("y", st.vh)) + put("width", w) + put("height", h) + put("rx", max(rx, 0.f)) + put("ry", max(ry, 0.f));
        }
        if(n.name == "line") return put("x1", at("x1", st.vw)) + put("y1", at("y1", st.vh)) + put("x2", at("x2", st.vw)) + put("y2", at("y2", st.vh));
        const std::string centre = put("cx", at("cx", st.vw)) + put("cy", at("cy", st.vh));
        if(n.name == "circle") { const float r = at("r", sqrtf((st.vw * st.vw + st.vh * st.vh) / 2)); ok = r > 0; return centre + put("r", r); }
        float rx = at("rx", st.vw), ry = at("ry", st.vh);
        if(!n.find("rx")) rx = ry;
        if(!n.find("ry")) ry = rx;
        ok = rx > 0 && ry > 0;
        return centre + put("rx", rx) + put("ry", ry);
    }
    void shape(const Node& n, const State& st, bool still)
    {
        bool ok;
        const std::string where = geometry(n, st, ok);
        if(!ok || !st.seen) return;
        const std::string ref = reference(&st.fill);
        const Node* pattern = ref.empty() ? nullptr : refer(ref);
        if(pattern && pattern->name != "pattern") pattern = nullptr;
        const std::string head = "<" + n.name + where + " transform=\"" + matrix(st.m) + "\"";
        if(pattern && pictures < 60) tiles(*pattern, head, st);
        std::string s = head + (pattern ? " fill=\"none\"" : paint("fill", st.fill, st.fill_opacity * st.opacity, st)) + " fill-rule=\"" + (st.even_odd ? "evenodd" : "nonzero") + "\"";
        if(st.width > 0 && st.stroke != "none")
        {
            const float k = still ? sqrtf(fabsf(st.m.a * st.m.d - st.m.b * st.m.c)) : 1;
            s += paint("stroke", st.stroke, st.stroke_opacity * st.opacity, st) + " stroke-width=\"" + number(st.width / max(k, 1e-6f)) + "\" stroke-linecap=\"" + st.cap + "\" stroke-linejoin=\"" + st.join +
                 "\" stroke-miterlimit=\"" + number(st.miter) + "\"";
            if(!st.dash.empty() && st.dash.find_first_not_of("0123456789., pxem%-") == std::string::npos)
                s += " stroke-dasharray=\"" + st.dash + "\" stroke-dashoffset=\"" + number(st.offset) + "\"";
        }
        shapes += s + "/>";
        if(shapes.size() > 4u << 20) flush();
    }
    void tiles(const Node& p, const std::string& head, const State& st)
    {
        const Node* full = &p;
        for(int n = 0; n < 4 && full && full->children.empty(); n++) full = full->find("href") ? refer(full->get("href")) : nullptr;
        if(!full || full->children.empty()) return;
        push();
        shapes = head + " fill=\"#000\"/>";
        std::unique_ptr<Surface> mask = pop();
        const bool user = p.get("patternunits") == "userSpaceOnUse";
        float bounds[4] = {0, 0, st.vw, st.vh};
        if(!user || p.get("patterncontentunits") == "objectBoundingBox")
        {
            std::string one = "<svg>" + head.substr(0, head.rfind(" transform=")) + " fill=\"#000\"/></svg>";
            if(NSVGimage* im = nsvgParse(&one[0], "px", 96))
            {
                if(im->shapes) for(int i = 0; i < 4; i++) bounds[i] = im->shapes->bounds[i];
                nsvgDelete(im);
            }
        }
        const float bw = bounds[2] - bounds[0], bh = bounds[3] - bounds[1];
        const auto side = [&](const char* name, float whole, float all) {
            const std::string v = p.get(name);
            return user ? length(v, all, st.size) : (v.find('%') != std::string::npos ? share(v) : float(atof(v.c_str()))) * whole; };
        const float w = side("width", bw, st.vw), h = side("height", bh, st.vh), x = side("x", bw, st.vw) + (user ? 0 : bounds[0]), y = side("y", bh, st.vh) + (user ? 0 : bounds[1]);
        const Affine all = p.find("patterntransform") ? st.m.after(svg_transform(p.get("patterntransform"))) : st.m;
        Affine back;
        const float kx = hypotf(all.a, all.b), ky = hypotf(all.c, all.d);
        const int tw = int(ceilf(w * kx)), th = int(ceilf(h * ky));
        if(w <= 0 || h <= 0 || tw < 1 || th < 1 || size_t(tw) * size_t(th) > 4u << 20 || !all.inverse(back)) return;
        layers.emplace_back(new Surface(tw, th));
        pictures++;
        State in = start(st);
        const float sx = float(tw) / w, sy = float(th) / h;
        float box[4];
        if(view_box(p, box)) in.m = fit(box, float(tw), float(th), p.get("preserveaspectratio")), in.vw = box[2], in.vh = box[3];
        else if(p.get("patterncontentunits") == "objectBoundingBox") in.m = Affine{sx * bw, 0, 0, sy * bh, 0, 0};
        else in.m = user ? Affine{sx, 0, 0, sy, -x * sx, -y * sy} : Affine{sx, 0, 0, sy, 0, 0};
        inside(*full, in);
        std::unique_ptr<Surface> tile = pop();
        Surface& to = *layers.back();
        const unsigned k = unsigned(st.fill_opacity * st.opacity * 256);
        for(int v = 0; v < to.h; v++)
            for(int u = 0; u < to.w; u++)
            {
                const unsigned a = mask->row(v)[u] >> 24;
                if(!a) continue;
                float px_x, px_y;
                back.move(float(u) + .5f, float(v) + .5f, px_x, px_y);
                px_x = (px_x - x) / w; px_y = (px_y - y) / h;
                const Px q = tile->row(min(int((px_y - floorf(px_y)) * float(th)), th - 1))[min(int((px_x - floorf(px_x)) * float(tw)), tw - 1)];
                if(q) over(to.row(v)[u], scale(q, (a + 1) * k >> 8));
            }
    }
    /** For parts that take nothing from where they are used. */
    static State start(const State& st)
    {
        State s;
        s.vw = st.vw; s.vh = st.vh; s.m = st.m; s.color = st.color;
        return s;
    }
    void image(const Node& n, const State& st)
    {
        const std::string href = n.get("href");
        if(!st.seen || href.empty() || !ask.picture || pictures > 60) return;
        Picture* p = ask.picture(href);
        if(!p) { lacks = true; return; }
        float w = length(n.get("width"), st.vw, st.size), h = length(n.get("height"), st.vh, st.size);
        const float x = length(n.get("x"), st.vw, st.size), y = length(n.get("y"), st.vh, st.size);
        if(p->w <= 0 || p->h <= 0) return;
        if(w <= 0) w = h > 0 ? h * p->w / p->h : p->w;
        if(h <= 0) h = w * p->h / p->w;
        const float k = sqrtf(fabsf(st.m.a * st.m.d - st.m.b * st.m.c));
        const int bw = int(ceilf(w * k)), bh = int(ceilf(h * k));
        if(bw < 1 || bh < 1 || size_t(bw) * size_t(bh) > 4u << 20) return;
        float own[4] = {0, 0, p->w, p->h};
        const Affine place = fit(own, float(bw), float(bh), n.get("preserveaspectratio"));
        const int iw = max(1, int(p->w * place.a + .5f)), ih = max(1, int(p->h * place.d + .5f));
        Surface* s = picture_at(*p, iw, ih);
        if(!s) return;
        pictures++;
        flush();
        Surface part(bw, bh);
        const int left = int(roundf(place.x)), top = int(roundf(place.y));
        for(int v = max(0, top); v < min(bh, top + ih); v++) for(int u = max(0, left); u < min(bw, left + iw); u++) part.row(v)[u] = s->row(v - top)[u - left];
        const Affine there = st.m.after(Affine{w / float(bw), 0, 0, h / float(bh), x, y});
        Affine back;
        if(st.opacity < 1) for(Px& q : part.data) q = scale(q, unsigned(st.opacity * 256));
        Surface& to = *layers.back();
        if(there.inverse(back)) put_turned(part, to, there, back, Clip{0, 0, to.w, to.h, {}});
    }
    /** <text>: turned text stands upright where it begins. */
    void words(const Node& n, State st, float& x, float& y)
    {
        const auto shift = [&](const char* name, float& to, float whole, bool add) {
            const std::string* v = n.find(name);
            if(v && !v->empty()) to = (add ? to : 0) + length(v->substr(0, v->find_first_of(" ,")), whole, st.size); };
        shift("x", x, st.vw, false); shift("y", y, st.vh, false); shift("dx", x, st.vw, true); shift("dy", y, st.vh, true);
        const float k = sqrtf(fabsf(st.m.a * st.m.d - st.m.b * st.m.c));
        for(auto& c : n.children)
        {
            if(!c->name.empty())
            {
                if(c->name != "tspan" && c->name != "a" && c->name != "textpath") continue;
                State in = st;
                const Styles own = styles(*c);
                const std::string* display = last(own, "display");
                if(display && *display == "none") continue;
                apply(own, in);
                if(const std::string* o = last(own, "opacity")) in.opacity *= share(*o);
                words(*c, in, x, y);
                continue;
            }
            std::string s = plain_words(c->text);
            if(c == n.children.front() && !s.empty() && s[0] == ' ') s.erase(0, 1);
            if(c == n.children.back() && !s.empty() && s.back() == ' ') s.pop_back();
            if(s.empty()) continue;
            Font f;
            f.bold = st.weight >= 600;
            f.italic = st.italic;
            f.base = st.mono ? MONO + f.bold : st.serif ? SERIF + f.bold : SANS + f.bold + 2 * f.italic;
            f.size = st.size * k;
            lh::web_color color;
            const float wide = text_width(s.c_str(), f);
            float px_x, px_y;
            st.m.move(x, y, px_x, px_y);
            if(st.anchor) px_x -= st.anchor == 1 ? wide / 2 : wide;
            if(st.middle) px_y += f.size * .35f;
            const std::string fill = lower(st.fill) == "currentcolor" ? st.color : st.fill;
            if(st.seen && fill != "none" && f.size >= 1 && f.size < 400 && read_color(fill, color))
            {
                flush();
                Surface& to = *layers.back();
                draw_letters(to, s.c_str(), f, px_x, px_y, f.size, 1, px(color.red, color.green, color.blue, unsigned(float(color.alpha) * st.opacity * st.fill_opacity)), Clip{0, 0, to.w, to.h, {}});
            }
            x += wide / max(k, 1e-3f);
        }
    }
    void inside(const Node& n, const State& st)
    {
        for(auto& c : n.children) if(!c->name.empty()) one(*c, st);
    }
    /** Paints what a mask or clip-path lets through. */
    void through(const Node& by, const State& st, Surface& what)
    {
        const bool mask = by.name == "mask";
        push();
        State in = start(st);
        const char* units = mask ? "maskcontentunits" : "clippathunits";
        const bool box = by.get(units) == "objectBoundingBox";
        if(const std::string* t = by.find("transform")) in.m = in.m.after(svg_transform(*t));
        if(box) { pop(); return; }                      // rare, and then it all shows
        clipping += !mask;
        inside(by, in);
        clipping -= !mask;
        std::unique_ptr<Surface> layer = pop();
        const Styles own = styles(by);
        const bool alpha = !mask || by.get("mask-type") == "alpha" || (last(own, "mask-type") && *last(own, "mask-type") == "alpha");
        for(size_t i = 0; i < what.data.size(); i++)
        {
            if(!what.data[i]) continue;
            const Px m = layer->data[i];
            const unsigned k = alpha ? m >> 24 : ((m >> 16 & 255) * 54 + (m >> 8 & 255) * 183 + (m & 255) * 19) >> 8;
            what.data[i] = k == 255 ? what.data[i] : scale(what.data[i], k ? k + 1 : 0);
        }
        if(mask || !by.find("clip-path")) return;
        if(const Node* more = refer(reference(by.find("clip-path")))) if(more != &by && pictures < 60) through(*more, st, what);
    }
    int clipping = 0;
    /** A filter that only blurs: how much. Others are left out. */
    static float blurs(const Node& f)
    {
        float most = 0;
        for(auto& c : f.children)
        {
            if(c->name == "fegaussianblur") most = max(most, float(atof(c->get("stddeviation").c_str())));
            else if(c->name == "feoffset" || c->name == "fecolormatrix" || c->name == "feturbulence" || c->name == "fecomposite" || c->name == "femerge") return 0;
        }
        return most;
    }
    void one(const Node& n, const State& above)
    {
        static const std::set<std::string> leaves = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon"};
        const bool leaf = leaves.count(n.name), use = n.name == "use", svg = n.name == "svg";
        if(!leaf && !use && !svg && n.name != "g" && n.name != "a" && n.name != "image" && n.name != "text" && n.name != "switch") return;
        if(++steps > 100000) return;
        const Styles own = styles(n);
        const std::string* display = last(own, "display");
        if(display && *display == "none") return;
        State st = above;
        apply(own, st);
        if(clipping) st.fill = "#000", st.stroke = "none", st.opacity = st.fill_opacity = 1, st.even_odd = st.clip_even_odd;
        if(const std::string* t = last(own, "transform"); t && *t != "none") st.m = st.m.after(svg_transform(css_transform(*t)));
        const std::string *mask = last(own, "mask"), *clip = last(own, "clip-path"), *filter = last(own, "filter"), *opacity = last(own, "opacity");
        const float seen = opacity && !clipping ? share(*opacity) : 1;
        if(seen <= 0) return;
        const Node *by_mask = mask ? refer(reference(mask)) : nullptr, *by_clip = clip ? refer(reference(clip)) : nullptr, *by_filter = filter ? refer(reference(filter)) : nullptr;
        const float soft = by_filter && by_filter->name == "filter" ? blurs(*by_filter) * sqrtf(fabsf(st.m.a * st.m.d - st.m.b * st.m.c)) : 0;
        if(by_mask && by_mask->name != "mask") by_mask = nullptr;
        if(by_clip && by_clip->name != "clippath") by_clip = nullptr;
        bool plain_clip = false;                        // one that lets everything through, as drawing programs like to write
        if(by_clip && by_clip->children.size() == 1 && by_clip->children[0]->name == "rect" && by_clip->attrs.size() == 1)
        {
            const Node& r = *by_clip->children[0];
            plain_clip = !r.find("transform") && !r.find("rx") && length(r.get("x"), 1, 16) <= 0 && length(r.get("y"), 1, 16) <= 0 && length(r.get("width"), 1, 16) >= above.vw && length(r.get("height"), 1, 16) >= above.vh &&
                         !last(own, "transform") && n.parent && n.parent->name == "svg";
        }
        if(plain_clip) by_clip = nullptr;
        const bool apart = (by_mask || by_clip || soft > .3f || (seen < 1 && !leaf && n.children.size() != 1 && !use)) && pictures < 60 && used < 40;
        if(!apart) st.opacity *= seen;
        else push();
        if(apart) used++;
        if(leaf) { const std::string* e = last(own, "vector-effect"); shape(n, st, e && *e == "non-scaling-stroke"); }
        else if(n.name == "image") image(n, st);
        else if(n.name == "text") { float x = 0, y = 0; words(n, st, x, y); }
        else if(svg) place(n, st, length(n.get("x"), st.vw, st.size), length(n.get("y"), st.vh, st.size), n.get("width"), n.get("height"));
        else if(use)
        {
            const Node* what = n.find("href") ? refer(n.get("href")) : nullptr;
            for(const Node* up = &n; up && what; up = up->parent) if(up == what) what = nullptr;       // it would never end
            if(what && deep < 8)
            {
                deep++;
                const float x = length(n.get("x"), st.vw, st.size), y = length(n.get("y"), st.vh, st.size);
                if(what->name == "symbol" || what->name == "svg")
                {
                    apply(styles(*what), st);
                    place(*what, st, x, y, n.get("width"), n.get("height"));
                }
                else
                {
                    st.m = st.m.after(Affine{1, 0, 0, 1, x, y});
                    one(*what, st);
                }
                deep--;
            }
        }
        else if(n.name == "switch") { for(auto& c : n.children) if(!c->name.empty() && c->name != "foreignobject") { one(*c, st); break; } }
        else inside(n, st);
        if(!apart) return;
        std::unique_ptr<Surface> layer = pop();
        if(soft > .3f) blur(*layer, soft, false);
        if(by_mask) through(*by_mask, st, *layer);
        if(by_clip) through(*by_clip, st, *layer);
        const unsigned k = unsigned(seen * 256);
        Surface& to = *layers.back();
        for(size_t i = 0; i < to.data.size(); i++) if(layer->data[i]) over(to.data[i], k < 256 ? scale(layer->data[i], k) : layer->data[i]);
    }
    int deep = 0;
    /** <svg> in another, or a <symbol>: it has coordinates of its own. */
    void place(const Node& n, State st, float x, float y, const std::string& width, const std::string& height)
    {
        const float w = width.empty() || width == "auto" ? st.vw : length(width, st.vw, st.size), h = height.empty() || height == "auto" ? st.vh : length(height, st.vh, st.size);
        float box[4];
        st.m = st.m.after(Affine{1, 0, 0, 1, x, y});
        if(w <= 0 || h <= 0) return;
        if(view_box(n, box))
        {
            st.m = st.m.after(fit(box, w, h, n.get("preserveaspectratio")));
            st.vw = box[2]; st.vh = box[3];
        }
        else st.vw = w, st.vh = h;
        inside(n, st);
    }
    /** What style sheets write differently: translate(3px, 4px), rotate(.5turn). */
    static std::string css_transform(std::string s)
    {
        for(size_t i; (i = s.find("px")) != std::string::npos;) s.erase(i, 2);
        for(size_t i; (i = s.find("deg")) != std::string::npos;) s.erase(i, 3);
        return s;
    }
};
}   // namespace svg
