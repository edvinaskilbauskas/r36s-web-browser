/* Reads a 7z or RAR file for the browser, locked in: it gets the open file as
 * descriptor 0, and can only read that, compute, and write to the pipe on 1.
 * archive.py decides about names and places, and writes the files.
 *
 *   unpackhost list        what is inside
 *   unpackhost all         the same, with the contents
 *   unpackhost one NUMBER  the contents of one file, counted from 0
 *
 * Answers: 'F' size(8, -1: unknown) length(4) name, 'D' length(4) data,
 * 'E' length(4) text on trouble, 'Z' when it is complete. */
#include <locale.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <archive.h>
#include <archive_entry.h>
#define SANDBOX_SEEK
#include "../sandbox.h"

static char input[256 * 1024];

static void put(const void *data, size_t size) {
    const char *p = data;
    while (size) {
        ssize_t n = write(1, p, size);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) _exit(1);           /* nobody listens any more */
        p += n; size -= (size_t)n;
    }
}
static void piece(char kind, const void *data, size_t size) {
    uint32_t n = (uint32_t)size;
    put(&kind, 1); put(&n, 4); put(data, size);
}
static int trouble(const char *text) {
    if (!text) text = "damaged";
    piece('E', text, strlen(text));
    return 1;
}

static la_ssize_t take(struct archive *a, void *data, const void **out) {
    (void)data;
    ssize_t n;
    do n = read(0, input, sizeof input); while (n < 0 && errno == EINTR);
    if (n < 0) archive_set_error(a, errno, "The file cannot be read");
    *out = input;
    return n;
}
static la_int64_t seek(struct archive *a, void *data, la_int64_t to, int whence) {
    (void)data;
    off_t at = lseek(0, to, whence);
    if (at < 0) { archive_set_error(a, errno, "The file cannot be read"); return ARCHIVE_FATAL; }
    return at;
}
static la_int64_t skip(struct archive *a, void *data, la_int64_t by) {
    (void)a; (void)data;
    off_t from = lseek(0, 0, SEEK_CUR), end = lseek(0, 0, SEEK_END);
    if (from < 0 || end < 0) return 0;
    if (by > end - from) by = end - from;
    return lseek(0, from + by, SEEK_SET) < 0 ? 0 : by;
}

int main(int argc, char **argv) {
    int all = argc > 1 && !strcmp(argv[1], "all");
    long want = argc > 2 && !strcmp(argv[1], "one") ? atol(argv[2]) : -1, number = 0;
    if (!setlocale(LC_CTYPE, "C.UTF-8")) setlocale(LC_CTYPE, "");
    /* If memory runs out, the system should stop this, not the browser. */
    FILE *first = fopen("/proc/self/oom_score_adj", "w");
    if (first) { fputs("1000", first); fclose(first); }
    if (lock_down(2, 400) < 0) return trouble("no sandbox");

    struct archive *a = archive_read_new();
    struct archive_entry *e;
    if (!a) return trouble("memory");
    archive_read_support_format_7zip(a);
    archive_read_support_format_rar(a);
    archive_read_support_format_rar5(a);
    archive_read_set_callback_data(a, NULL);        /* it crashes without */
    archive_read_set_read_callback(a, take);
    archive_read_set_seek_callback(a, seek);
    archive_read_set_skip_callback(a, skip);
    if (archive_read_open1(a) != ARCHIVE_OK) return trouble(archive_error_string(a));
    for (;;) {
        int r = archive_read_next_header(a, &e);
        if (r == ARCHIVE_EOF) break;
        if (r == ARCHIVE_RETRY) continue;
        if (r < ARCHIVE_WARN) return trouble(archive_error_string(a));
        if (archive_entry_is_encrypted(e)) return trouble("encrypted");
        /* no links, devices or folders: only what has contents */
        if (archive_entry_filetype(e) != AE_IFREG || archive_entry_hardlink(e) || archive_entry_symlink(e)) continue;
        const char *name = archive_entry_pathname_utf8(e);
        if (!name) name = archive_entry_pathname(e);
        if (!name) name = "?";
        int64_t size = archive_entry_size_is_set(e) ? archive_entry_size(e) : -1;
        uint32_t length = (uint32_t)strlen(name);
        if (want < 0 || want == number) {
            put("F", 1); put(&size, 8); put(&length, 4); put(name, length);
            if (all || want == number) {
                const void *data; size_t n; la_int64_t at, done = 0;
                while ((r = archive_read_data_block(a, &data, &n, &at)) == ARCHIVE_OK || r == ARCHIVE_WARN) {
                    if (at < done) return trouble("damaged");
                    static const char zeros[65536];
                    for (; done < at; done += at - done < (la_int64_t)sizeof zeros ? at - done : (la_int64_t)sizeof zeros)
                        piece('D', zeros, at - done < (la_int64_t)sizeof zeros ? (size_t)(at - done) : sizeof zeros);
                    if (n) piece('D', data, n);
                    done += (la_int64_t)n;
                }
                if (r != ARCHIVE_EOF) return trouble(archive_error_string(a));
                if (size >= 0 && done != size) return trouble("damaged");
            }
            if (want == number) break;
        }
        number++;
    }
    put("Z", 1);
    _exit(0);
}
