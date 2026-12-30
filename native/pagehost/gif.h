/* Moving GIF pictures, one frame at a time.
 *
 * Only the file and one or two frames are in memory, however long it plays. The file
 * comes from any website, so every read is checked, and a damaged one just stops. */
#ifndef GIF_H
#define GIF_H
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

struct Gif
{
    static constexpr int MOST_PIXELS = 1200 * 1000;
    std::string raw;
    int w = 0, h = 0;
    int delay = 100;                    // how long the current frame stays, in ms
    bool ended = false;

    /** False if it does not move, or is not a picture we can play. */
    bool open(std::string data)
    {
        raw = std::move(data);
        if(raw.size() < 13 || raw.compare(0, 4, "GIF8")) return false;
        at = 6;
        w = word(); h = word();
        if(w < 1 || h < 1 || w > MOST_PIXELS / h) return false;
        int flags = byte();
        at += 2;
        shared = at;
        shared_size = flags & 128 ? 2 << (flags & 7) : 0;
        first = at = shared + size_t(shared_size) * 3;
        int frames = 0;
        while(frames < 2 && find_frame())
        {
            at += 8;
            int f = byte();
            if(f & 128) at += size_t(3) * (size_t(2) << (f & 7));
            at++;
            skip_blocks();
            frames++;
        }
        rewind();
        return frames > 1;
    }

    /** Draws the next frame over the last one. Pixels are BGRA. False at the end. */
    bool next(std::vector<uint32_t>& canvas)
    {
        if(ended) return false;
        if(canvas.size() != size_t(w) * size_t(h)) canvas.assign(size_t(w) * size_t(h), 0), drawn = false;
        if(!find_frame())
        {
            // No count in the file: once. 0: forever. Else that many times more.
            if(!drawn || loops < 0 || (loops > 0 && ++played > loops)) { ended = true; return false; }
            rewind();
            if(!find_frame()) { ended = true; return false; }
        }
        if(!drawn) std::fill(canvas.begin(), canvas.end(), 0u);
        else if(after == 2) each_row([&](int y) { std::fill_n(&canvas[size_t(y) * size_t(w) + size_t(x0)], x1 - x0, 0u); });
        else if(after == 3 && saved.size() == canvas.size()) canvas = saved;

        int left = word(), top = word(), fw = word(), fh = word(), flags = byte();
        x0 = std::min(left, w); y0 = std::min(top, h);
        x1 = std::min(left + fw, w); y1 = std::min(top + fh, h);
        after = dispose;
        delay = wait < 2 ? 100 : wait * 10;         // as other browsers do
        if(after == 3) saved = canvas;
        else saved.clear();
        size_t colors = shared;
        int count = shared_size;
        if(flags & 128) { colors = at; count = 2 << (flags & 7); at += size_t(count) * 3; }
        uint32_t table[256];
        for(int i = 0; i < 256; i++)
        {
            size_t c = colors + size_t(i) * 3;
            table[i] = 0xff000000u;
            if(i < count && c + 2 < raw.size()) table[i] |= uint32_t(u8(c)) << 16 | uint32_t(u8(c + 1)) << 8 | u8(c + 2);
        }
        if(fw && fh) unpack(canvas, left, top, fw, fh, flags & 64, table);
        else { at++; skip_blocks(); }
        drawn = true;
        dispose = 0; wait = 0; clear = -1;          // these are said anew for each frame
        return true;
    }

private:
    size_t at = 0, first = 0, shared = 0;
    int shared_size = 0, loops = -1, played = 0;
    int dispose = 0, wait = 0, clear = -1;          // for the frame that comes next
    int after = 0, x0 = 0, y0 = 0, x1 = 0, y1 = 0;  // what to do with the last one, and where it is
    bool drawn = false;
    std::vector<uint32_t> saved;

    uint8_t u8(size_t i) const { return uint8_t(raw[i]); }
    int byte() { return at < raw.size() ? u8(at++) : 0; }
    int word() { int a = byte(); return a | byte() << 8; }
    void rewind() { at = first; drawn = false; after = dispose = wait = 0; clear = -1; }
    void skip_blocks() { while(int n = byte()) at += size_t(n); }
    template<class F> void each_row(F f) { if(x1 > x0) for(int y = y0; y < y1; y++) f(y); }

    /** Up to the next frame, reading what is said about it. False at the end of the file. */
    bool find_frame()
    {
        while(at < raw.size())
        {
            int kind = byte();
            if(kind == 0x2c) return at + 10 < raw.size();
            if(kind != 0x21) return false;
            int label = byte();
            if(label == 0xf9 && at + 5 < raw.size() && u8(at) >= 4)
            {
                int f = u8(at + 1);
                dispose = f >> 2 & 7;
                wait = u8(at + 2) | u8(at + 3) << 8;
                clear = f & 1 ? u8(at + 4) : -1;
            }
            else if(label == 0xff && at + 16 < raw.size() && u8(at) == 11 && !raw.compare(at + 1, 11, "NETSCAPE2.0") && u8(at + 12) >= 3)
                loops = u8(at + 14) | u8(at + 15) << 8;
            skip_blocks();
        }
        return false;
    }

    void unpack(std::vector<uint32_t>& canvas, int left, int top, int fw, int fh, bool woven, const uint32_t* table)
    {
        static uint16_t before[4096];
        static uint8_t last[4096], stack[4097];
        int least = byte();
        if(least < 1 || least > 8) { skip_blocks(); return; }
        const int reset = 1 << least, stop = reset + 1;
        int bits = least + 1, next = stop + 1, old = -1, have = 0, block = 0;
        uint32_t hold = 0;
        uint8_t head = 0;
        int x = 0, y = 0, pass = woven ? 0 : 4;
        static const int from[] = {0, 4, 2, 1, 0}, step[] = {8, 8, 4, 2, 1};
        for(int i = 0; i < reset; i++) before[i] = 0, last[i] = uint8_t(i);
        while(y < fh)
        {
            while(have < bits)
            {
                if(!block && !(block = byte())) return;             // no more data
                if(at >= raw.size()) return;
                hold |= uint32_t(byte()) << have;
                have += 8;
                block--;
            }
            int code = int(hold & ((1u << bits) - 1));
            hold >>= bits;
            have -= bits;
            if(code == stop) break;
            if(code == reset) { bits = least + 1; next = stop + 1; old = -1; continue; }
            if(code > next || (code == next && old < 0) || (old < 0 && code > stop)) break;     // damaged
            int n = 0, c = code;
            if(code == next) stack[n++] = head, c = old;
            while(c > stop && n < 4096) stack[n++] = last[c], c = before[c];
            head = last[c];
            stack[n++] = head;
            if(old >= 0 && next < 4096)
            {
                before[next] = uint16_t(old);
                last[next++] = head;
                if(next == 1 << bits && bits < 12) bits++;
            }
            old = code;
            while(n && y < fh)
            {
                int color = stack[--n], px = left + x, py = top + y;
                if(color != clear && px < w && py < h) canvas[size_t(py) * size_t(w) + size_t(px)] = table[color];
                if(++x == fw)
                {
                    x = 0;
                    y += step[pass];
                    while(y >= fh && pass < 3) y = from[++pass];
                }
            }
        }
        at += size_t(block);
        skip_blocks();
    }
};
#endif
