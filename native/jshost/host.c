/*
 * jshost - runs the JavaScript of one web page, and nothing else.
 *
 * Talks JSON, one message per line, on stdin/stdout. Page scripts are hostile
 * input on a console whose user has passwordless sudo, so this process gives
 * everything up before the first line of web code runs: no new files, no new
 * processes, no privileges, no sockets. QuickJS's own "std" and "os" modules
 * are not compiled in. All networking is done, and policed, by browser.py.
 *
 * Compiling is slow on such a console, so dom.js comes compiled, and so do large
 * scripts from the second visit on: browser.py keeps what is sent here with
 * {"t":"code"}, for the same site only, and hands it back with the script's name.
 *
 *   jshost dom.bin              run pages (dom.js works too)
 *   jshost --compile dom.js dom.bin
 */
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include "quickjs.h"
#include "../sandbox.h"

#define MEMORY_LIMIT (224u * 1024 * 1024)
#define LINE_LIMIT (32u * 1024 * 1024)
#define SLICE_MS 15000          /* longest a single script may run */
#define RAW_LIMIT (16u * 1024 * 1024)
#define WORTH_KEEPING 10000     /* characters of source */

static JSRuntime *rt;
static JSContext *ctx;
static int64_t deadline;
static int random_fd = -1;

static int64_t now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static int interrupted(JSContext *c, void *opaque) {
    (void)c; (void)opaque;
    return now_ms() > deadline;
}

/* ---- input: buffered lines from stdin ---- */
static char *buf;
static size_t used, cap, scanned;

static void more_input(void) {
    if (cap - used < 65536) {
        cap = cap ? cap * 2 : 262144;
        if (cap > LINE_LIMIT * 2 || !(buf = realloc(buf, cap))) _exit(3);
    }
    ssize_t n = read(0, buf + used, cap - used);
    if (n < 0 && (errno == EINTR || errno == EAGAIN)) return;
    if (n <= 0) _exit(0);               /* the browser moved on */
    used += n;
}

/* Compiled code that came right after the last line, see take_raw. */
static uint8_t *raw;
static size_t raw_size;

static void take_raw(size_t n) {
    free(raw);
    raw = NULL;
    raw_size = 0;
    if (!n) return;
    if (n > RAW_LIMIT || !(raw = malloc(n))) _exit(3);
    while (used < n) {
        struct pollfd p = {0, POLLIN, 0};
        poll(&p, 1, -1);
        more_input();
    }
    memcpy(raw, buf, n);
    raw_size = n;
    memmove(buf, buf + n, used - n);
    used -= n;
}

/* Returns a line (without \n) the caller frees, or NULL on timeout. Exits at EOF. */
static char *read_line(int timeout) {
    int64_t end = now_ms() + timeout;
    for (;;) {
        char *nl = used > scanned ? memchr(buf + scanned, '\n', used - scanned) : NULL;
        if (nl) {
            size_t n = nl - buf;
            char *line = malloc(n + 1);
            if (!line) _exit(3);
            memcpy(line, buf, n);
            line[n] = 0;
            memmove(buf, nl + 1, used - n - 1);
            used -= n + 1;
            scanned = 0;
            take_raw(strncmp(line, "{\"raw\": ", 8) ? 0 : strtoul(line + 8, NULL, 10));
            return line;
        }
        scanned = used;
        int64_t left = timeout < 0 ? -1 : end - now_ms();
        if (timeout >= 0 && left < 0) left = 0;
        struct pollfd p = {0, POLLIN, 0};
        int got = poll(&p, 1, (int)left);
        if (got < 0 && errno == EINTR) continue;
        if (got <= 0) return NULL;
        more_input();
    }
}

static void write_all(const char *s, size_t n) {
    while (n) {
        ssize_t w = write(1, s, n);
        if (w < 0 && errno == EINTR) continue;
        if (w <= 0) _exit(0);
        s += w;
        n -= w;
    }
}

/* ---- functions for dom.js ---- */
static JSValue js_send(JSContext *c, JSValueConst self, int argc, JSValueConst *argv) {
    size_t n;
    const char *s = JS_ToCStringLen(c, &n, argv[0]);
    if (!s) return JS_EXCEPTION;
    if (n < LINE_LIMIT && !memchr(s, '\n', n)) {
        write_all(s, n);
        write_all("\n", 1);
    }
    JS_FreeCString(c, s);
    return JS_UNDEFINED;
}

/* recv(ms): next message or null. Waiting does not count as running. */
static JSValue js_recv(JSContext *c, JSValueConst self, int argc, JSValueConst *argv) {
    int ms = 0;
    if (JS_ToInt32(c, &ms, argv[0])) return JS_EXCEPTION;
    int64_t began = now_ms();
    char *line = read_line(ms < 0 ? 0 : ms);
    deadline += now_ms() - began;
    if (!line) return JS_NULL;
    JSValue v = JS_NewString(c, line);
    free(line);
    return v;
}

static void report(const char *where) {
    JSValue e = JS_GetException(ctx);
    const char *s = JS_ToCString(ctx, e);
    char line[400];
    int n = snprintf(line, sizeof line, "%s: %.300s\n", where, s ? s : "?");
    if (n > 0) (void)!write(2, line, n < (int)sizeof line ? n : (int)sizeof line - 1);
    JS_FreeCString(ctx, s);
    JS_FreeValue(ctx, e);
}

/* ---- compiled code ---- */
static char keep_as[65];        /* browser.py's name for the script that is compiled next */
static JSValue unpacked = JS_UNDEFINED;     /* ready to run; never visible to JavaScript */

/* raw(): what came with the last message, as an ArrayBuffer, or null */
static JSValue js_raw(JSContext *c, JSValueConst self, int argc, JSValueConst *argv) {
    if (!raw) return JS_NULL;
    JSValue v = JS_NewArrayBufferCopy(c, raw, raw_size);
    take_raw(0);
    return v;
}

/* unpack(buffer): true if it is code that the next eval() or module load will run */
static JSValue js_unpack(JSContext *c, JSValueConst self, int argc, JSValueConst *argv) {
    size_t n;
    uint8_t *p = JS_GetArrayBuffer(c, &n, argv[0]);
    if (!p) return JS_EXCEPTION;
    JS_FreeValue(c, unpacked);
    unpacked = JS_ReadObject(c, p, n, JS_READ_OBJ_BYTECODE);
    if (JS_IsException(unpacked)) {         /* from another version, perhaps */
        JS_FreeValue(c, JS_GetException(c));
        unpacked = JS_UNDEFINED;
        return JS_FALSE;
    }
    return JS_TRUE;
}

/* keep(name): send the next script back compiled, under this name */
static JSValue js_keep(JSContext *c, JSValueConst self, int argc, JSValueConst *argv) {
    const char *s = JS_ToCString(c, argv[0]);
    if (!s) return JS_EXCEPTION;
    size_t n = strspn(s, "0123456789abcdef");
    if (n < sizeof keep_as && !s[n]) memcpy(keep_as, s, n + 1);
    JS_FreeCString(c, s);
    return JS_UNDEFINED;
}

/* Compiles, or takes what unpack() prepared. */
static JSValue compiled(JSContext *c, const char *code, size_t n, const char *name, int module) {
    if (!JS_IsUndefined(unpacked)) {
        JSValue v = unpacked;
        unpacked = JS_UNDEFINED;
        return v;
    }
    char key[sizeof keep_as];               /* compiling a module compiles what it imports */
    memcpy(key, keep_as, sizeof key);
    keep_as[0] = 0;
    JSValue v = JS_Eval(c, code, n, name, (module ? JS_EVAL_TYPE_MODULE : JS_EVAL_TYPE_GLOBAL) | JS_EVAL_FLAG_COMPILE_ONLY);
    if (key[0] && n >= WORTH_KEEPING && !JS_IsException(v)) {
        size_t size;
        uint8_t *out = JS_WriteObject(c, &size, v, JS_WRITE_OBJ_BYTECODE);
        if (!out) JS_FreeValue(c, JS_GetException(c));
        else if (size <= RAW_LIMIT) {
            char head[128];
            write_all(head, snprintf(head, sizeof head, "{\"t\":\"code\",\"k\":\"%s\",\"n\":%zu}\n", key, size));
            write_all((char *)out, size);
        }
        js_free(c, out);
    }
    return v;
}

static void set_module_url(JSContext *c, JSValueConst module, const char *name) {
    JSValue meta = JS_GetImportMeta(c, JS_VALUE_GET_PTR(module));
    JS_DefinePropertyValueStr(c, meta, "url", JS_NewString(c, name), JS_PROP_C_W_E);
    JS_FreeValue(c, meta);
}

static JSValue js_eval(JSContext *c, JSValueConst self, int argc, JSValueConst *argv) {
    size_t n;
    int module = JS_ToBool(c, argv[2]);
    const char *code = JS_ToCStringLen(c, &n, argv[0]);
    const char *name = JS_ToCString(c, argv[1]);
    JSValue v = JS_EXCEPTION;
    if (code && name) {
        v = compiled(c, code, n, name, module);
        if (!JS_IsException(v)) {
            if (JS_VALUE_GET_TAG(v) == JS_TAG_MODULE) {
                if (JS_ResolveModule(c, v) < 0) {
                    JS_FreeValue(c, v);
                    v = JS_EXCEPTION;
                } else set_module_url(c, v, name);
            }
            if (!JS_IsException(v)) v = JS_EvalFunction(c, v);
        }
    }
    JS_FreeCString(c, code);
    JS_FreeCString(c, name);
    return v;
}

/* ---- finding elements ----
 * scan(node, end, name, how, value) goes along the document's list of nodes, from node up
 * to end. Returns the first attribute called name whose value fits, or with name null the
 * first element with tag value (any if that is null); and also any <template>, since what
 * is inside those is for the caller to skip. Null if there is nothing. */
static JSAtom a_next, a_value, a_type, a_name, a_tag;

static int one_of_the_words(const char *s, size_t n, const char *w, size_t k) {
    for (size_t i = 0; i + k <= n;) {
        while (i < n && strchr(" \n\t\r\f", s[i]) && s[i]) i++;
        size_t from = i;
        while (i < n && !(strchr(" \n\t\r\f", s[i]) && s[i])) i++;
        if (i - from == k && !memcmp(s + from, w, k)) return 1;
        if (i >= n) break;
    }
    return 0;
}
static int value_fits(JSContext *c, JSValueConst value, char how, JSValueConst want, const char *w, size_t k) {
    if (!how) return 1;
    if (how == '=') return JS_IsStrictEqual(c, value, want);
    size_t n;
    const char *s = JS_ToCStringLen(c, &n, value);
    if (!s) { JS_FreeValue(c, JS_GetException(c)); return 0; }
    int yes = 0;
    if (how == '~') yes = one_of_the_words(s, n, w, k);
    else if (n >= k) switch (how) {
        case '^': yes = !memcmp(s, w, k); break;
        case '$': yes = !memcmp(s + n - k, w, k); break;
        case '*': yes = memmem(s, n, w, k) != NULL; break;
    }
    JS_FreeCString(c, s);
    return yes;
}
static JSValue js_scan(JSContext *c, JSValueConst self, int argc, JSValueConst *argv) {
    JSValueConst end = argv[1], name = argv[2], want = argv[4];
    int tags = JS_IsNull(name), any = JS_IsNull(want);
    size_t k = 0, how_n = 0;
    const char *how_s = JS_ToCStringLen(c, &how_n, argv[3]), *w = JS_ToCStringLen(c, &k, want);
    char how = how_s ? how_s[0] : 0;
    JSValue template = JS_NewString(c, "template"), node = JS_DupValue(c, argv[0]), found = JS_NULL;
    if (how_s && w) while (JS_IsObject(node) && !JS_IsStrictEqual(c, node, end)) {
        JSValue type = JS_GetProperty(c, node, a_type);
        int kind = JS_VALUE_GET_TAG(type) == JS_TAG_INT ? JS_VALUE_GET_INT(type) : 0, yes = 0;
        JS_FreeValue(c, type);
        if (kind == 1) {
            JSValue tag = JS_GetProperty(c, node, a_tag);
            yes = (tags && (any || JS_IsStrictEqual(c, tag, want))) || JS_IsStrictEqual(c, tag, template);
            JS_FreeValue(c, tag);
        } else if (kind == 2 && !tags) {
            JSValue its = JS_GetProperty(c, node, a_name);
            if (JS_IsStrictEqual(c, its, name)) {
                JSValue value = JS_GetProperty(c, node, a_value);
                yes = value_fits(c, value, how, want, w, k);
                JS_FreeValue(c, value);
            }
            JS_FreeValue(c, its);
        }
        if (yes) { found = JS_DupValue(c, node); break; }
        JSValue next = JS_GetProperty(c, node, a_next);
        JS_FreeValue(c, node);
        node = next;
    }
    JS_FreeValue(c, node);
    JS_FreeValue(c, template);
    JS_FreeCString(c, how_s);
    JS_FreeCString(c, w);
    return found;
}
/* symbols(next, value): the keys that linkedom keeps these under */
static JSValue js_symbols(JSContext *c, JSValueConst self, int argc, JSValueConst *argv) {
    a_next = JS_ValueToAtom(c, argv[0]);
    a_value = JS_ValueToAtom(c, argv[1]);
    a_type = JS_NewAtom(c, "nodeType");
    a_name = JS_NewAtom(c, "name");
    a_tag = JS_NewAtom(c, "localName");
    return JS_UNDEFINED;
}

static JSValue js_random(JSContext *c, JSValueConst self, int argc, JSValueConst *argv) {
    uint32_t v = 0;
    if (read(random_fd, &v, sizeof v) != sizeof v) return JS_ThrowInternalError(c, "no entropy");
    return JS_NewUint32(c, v);
}

/* ---- ES modules: dom.js resolves names and fetches the source ---- */
static JSValue hook_resolve, hook_source;

static char *mod_normalize(JSContext *c, const char *base, const char *name, void *opaque) {
    JSValue args[2] = {JS_NewString(c, base), JS_NewString(c, name)};
    JSValue v = JS_Call(c, hook_resolve, JS_UNDEFINED, 2, (JSValueConst *)args);
    JS_FreeValue(c, args[0]);
    JS_FreeValue(c, args[1]);
    if (JS_IsException(v)) return NULL;
    const char *s = JS_ToCString(c, v);
    JS_FreeValue(c, v);
    if (!s) return NULL;
    char *out = js_strdup(c, s);
    JS_FreeCString(c, s);
    return out;
}

static JSModuleDef *mod_load(JSContext *c, const char *name, void *opaque) {
    JSValue arg = JS_NewString(c, name);
    JSValue v = JS_Call(c, hook_source, JS_UNDEFINED, 1, (JSValueConst *)&arg);
    JS_FreeValue(c, arg);
    if (JS_IsException(v)) return NULL;
    size_t n;
    const char *src = JS_ToCStringLen(c, &n, v);
    JS_FreeValue(c, v);
    if (!src) return NULL;
    JSValue f = compiled(c, src, n, name, 1);
    JS_FreeCString(c, src);
    if (JS_IsException(f)) return NULL;
    if (JS_VALUE_GET_TAG(f) != JS_TAG_MODULE) {
        JS_FreeValue(c, f);
        JS_ThrowTypeError(c, "not a module");
        return NULL;
    }
    JSModuleDef *m = JS_VALUE_GET_PTR(f);
    set_module_url(c, f, name);
    JS_FreeValue(c, f);
    return m;
}

static int run_jobs(void) {
    static int inside;
    JSContext *c;
    int r, count = 0;
    if (inside) return 0;
    inside = 1;
    deadline = now_ms() + SLICE_MS;
    while ((r = JS_ExecutePendingJob(rt, &c)) != 0) {
        count++;
        if (r < 0) report("job");
        if (now_ms() > deadline) break;
    }
    inside = 0;
    return count;
}

/* What promises wait for. dom.js asks after a script and a timer, when no other code of the page is under way. */
static JSValue js_jobs(JSContext *c, JSValueConst self, int argc, JSValueConst *argv) {
    int64_t before = deadline;
    if (run_jobs()) before = now_ms() + SLICE_MS;
    deadline = before;
    return JS_UNDEFINED;
}

/* A promise failed and nobody listens, or somebody does after all. */
static JSValue hook_rejected;
static void rejected(JSContext *c, JSValueConst promise, JSValueConst reason, bool handled, void *opaque) {
    JSValueConst args[3] = {promise, reason, handled ? JS_TRUE : JS_FALSE};
    JSValue v = JS_Call(c, hook_rejected, JS_UNDEFINED, 3, args);
    if (JS_IsException(v)) JS_FreeValue(c, JS_GetException(c));
    JS_FreeValue(c, v);
}

/* At build time: dom.js to dom.bin. */
static int compile_file(const char *code, size_t n, const char *to) {
    rt = JS_NewRuntime();
    ctx = JS_NewContext(rt);
    JSValue v = JS_Eval(ctx, code, n, "dom.js", JS_EVAL_TYPE_GLOBAL | JS_EVAL_FLAG_COMPILE_ONLY);
    if (JS_IsException(v)) { report("dom.js"); return 5; }
    size_t size;
    uint8_t *out = JS_WriteObject(ctx, &size, v, JS_WRITE_OBJ_BYTECODE | JS_WRITE_OBJ_STRIP_SOURCE);
    FILE *f = out ? fopen(to, "wb") : NULL;
    return f && fwrite(out, 1, size, f) == size && !fclose(f) ? 0 : 2;
}

int main(int argc, char **argv) {
    int compile = argc == 4 && !strcmp(argv[1], "--compile");
    if (compile) argv++;
    else if (argc != 2) return 2;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    rewind(f);
    char *boot = malloc(n + 1);
    if (!boot || fread(boot, 1, n, f) != (size_t)n) return 2;
    boot[n] = 0;
    fclose(f);
    if (compile) return compile_file(boot, n, argv[2]);
    size_t length = strlen(argv[1]);
    int ready_made = length > 4 && !strcmp(argv[1] + length - 4, ".bin");
    random_fd = open("/dev/urandom", O_RDONLY);
    if (random_fd < 0) return 2;
    clearenv();
    tzset();                    /* reads /etc/localtime while we still can */

    rt = JS_NewRuntime();
    JS_SetMemoryLimit(rt, MEMORY_LIMIT);
    JS_SetMaxStackSize(rt, 2 * 1024 * 1024);
    JS_SetInterruptHandler(rt, interrupted, NULL);
    ctx = JS_NewContext(rt);
    JSValue global = JS_GetGlobalObject(ctx), host = JS_NewObject(ctx);
    JS_SetPropertyStr(ctx, host, "send", JS_NewCFunction(ctx, js_send, "send", 1));
    JS_SetPropertyStr(ctx, host, "recv", JS_NewCFunction(ctx, js_recv, "recv", 1));
    JS_SetPropertyStr(ctx, host, "eval", JS_NewCFunction(ctx, js_eval, "eval", 3));
    JS_SetPropertyStr(ctx, host, "random", JS_NewCFunction(ctx, js_random, "random", 0));
    JS_SetPropertyStr(ctx, host, "raw", JS_NewCFunction(ctx, js_raw, "raw", 0));
    JS_SetPropertyStr(ctx, host, "unpack", JS_NewCFunction(ctx, js_unpack, "unpack", 1));
    JS_SetPropertyStr(ctx, host, "keep", JS_NewCFunction(ctx, js_keep, "keep", 1));
    JS_SetPropertyStr(ctx, host, "scan", JS_NewCFunction(ctx, js_scan, "scan", 5));
    JS_SetPropertyStr(ctx, host, "jobs", JS_NewCFunction(ctx, js_jobs, "jobs", 0));
    JS_SetPropertyStr(ctx, host, "symbols", JS_NewCFunction(ctx, js_symbols, "symbols", 2));
    JS_SetPropertyStr(ctx, global, "__host", JS_DupValue(ctx, host));

    int locked = lock_down(random_fd, 768);
    if (locked < 0) {
        (void)!write(2, "cannot drop privileges\n", 23);
        return 4;
    }
    if (locked) (void)!write(2, "note: kernel has no seccomp filter\n", 35);

    deadline = now_ms() + 60000;
    JSValue v;
    if (ready_made) {
        v = JS_ReadObject(ctx, (uint8_t *)boot, n, JS_READ_OBJ_BYTECODE);
        if (!JS_IsException(v)) v = JS_EvalFunction(ctx, v);
    } else v = JS_Eval(ctx, boot, n, "dom.js", JS_EVAL_TYPE_GLOBAL);
    free(boot);
    if (JS_IsException(v)) { report("dom.js"); return 5; }
    JS_FreeValue(ctx, v);
    /* dom.js put its hooks on __host and removed that from the global object. */
    JSValue step = JS_GetPropertyStr(ctx, host, "step");
    JSValue message = JS_GetPropertyStr(ctx, host, "message");
    hook_resolve = JS_GetPropertyStr(ctx, host, "resolve");
    hook_source = JS_GetPropertyStr(ctx, host, "source");
    hook_rejected = JS_GetPropertyStr(ctx, host, "rejected");
    JS_SetHostPromiseRejectionTracker(rt, rejected, NULL);
    JS_SetModuleLoaderFunc(rt, mod_normalize, mod_load, NULL);
    write_all("{\"t\":\"ready\"}\n", 14);

    for (;;) {
        int wait = 1000;
        run_jobs();
        deadline = now_ms() + SLICE_MS;
        v = JS_Call(ctx, step, JS_UNDEFINED, 0, NULL);
        if (JS_IsException(v)) report("step");
        else JS_ToInt32(ctx, &wait, v);
        JS_FreeValue(ctx, v);
        /* Promise callbacks may have set timers or changed the page: look again. */
        if (run_jobs()) wait = 0;
        char *line = read_line(wait);
        if (line) {
            JSValue arg = JS_NewString(ctx, line);
            free(line);
            deadline = now_ms() + SLICE_MS;
            v = JS_Call(ctx, message, JS_UNDEFINED, 1, (JSValueConst *)&arg);
            if (JS_IsException(v)) report("message");
            JS_FreeValue(ctx, v);
            JS_FreeValue(ctx, arg);
        }
    }
}
