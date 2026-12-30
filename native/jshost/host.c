/*
 * jshost - runs the JavaScript of one web page, and nothing else.
 *
 * Talks JSON, one message per line, on stdin/stdout. Page scripts are hostile
 * input on a console whose user has passwordless sudo, so this process gives
 * everything up before the first line of web code runs: no new files, no new
 * processes, no privileges, no sockets. QuickJS's own "std" and "os" modules
 * are not compiled in. All networking is done, and policed, by browser.py.
 *
 *   jshost dom.js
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
            return line;
        }
        scanned = used;
        int64_t left = timeout < 0 ? -1 : end - now_ms();
        if (timeout >= 0 && left < 0) left = 0;
        struct pollfd p = {0, POLLIN, 0};
        int got = poll(&p, 1, (int)left);
        if (got < 0 && errno == EINTR) continue;
        if (got <= 0) return NULL;
        if (cap - used < 65536) {
            cap = cap ? cap * 2 : 262144;
            if (cap > LINE_LIMIT * 2 || !(buf = realloc(buf, cap))) _exit(3);
        }
        ssize_t n = read(0, buf + used, cap - used);
        if (n < 0 && (errno == EINTR || errno == EAGAIN)) continue;
        if (n <= 0) _exit(0);           /* the browser moved on */
        used += n;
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

static JSValue js_eval(JSContext *c, JSValueConst self, int argc, JSValueConst *argv) {
    size_t n;
    int module = JS_ToBool(c, argv[2]);
    const char *code = JS_ToCStringLen(c, &n, argv[0]);
    const char *name = JS_ToCString(c, argv[1]);
    JSValue v = JS_EXCEPTION;
    if (code && name) {
        if (module) {
            v = JS_Eval(c, code, n, name, JS_EVAL_TYPE_MODULE | JS_EVAL_FLAG_COMPILE_ONLY);
            if (!JS_IsException(v)) {
                JSValue meta = JS_GetImportMeta(c, JS_VALUE_GET_PTR(v));
                JS_DefinePropertyValueStr(c, meta, "url", JS_NewString(c, name), JS_PROP_C_W_E);
                JS_FreeValue(c, meta);
                v = JS_EvalFunction(c, v);
            }
        } else {
            v = JS_Eval(c, code, n, name, JS_EVAL_TYPE_GLOBAL);
        }
    }
    JS_FreeCString(c, code);
    JS_FreeCString(c, name);
    return v;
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
    JSValue f = JS_Eval(c, src, n, name, JS_EVAL_TYPE_MODULE | JS_EVAL_FLAG_COMPILE_ONLY);
    JS_FreeCString(c, src);
    if (JS_IsException(f)) return NULL;
    JSModuleDef *m = JS_VALUE_GET_PTR(f);
    JSValue meta = JS_GetImportMeta(c, m);
    JS_DefinePropertyValueStr(c, meta, "url", JS_NewString(c, name), JS_PROP_C_W_E);
    JS_FreeValue(c, meta);
    JS_FreeValue(c, f);
    return m;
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

static int run_jobs(void) {
    JSContext *c;
    int r, count = 0;
    deadline = now_ms() + SLICE_MS;
    while ((r = JS_ExecutePendingJob(rt, &c)) != 0) {
        count++;
        if (r < 0) report("job");
        if (now_ms() > deadline) break;
    }
    return count;
}

int main(int argc, char **argv) {
    if (argc < 2) return 2;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    rewind(f);
    char *boot = malloc(n + 1);
    if (!boot || fread(boot, 1, n, f) != (size_t)n) return 2;
    boot[n] = 0;
    fclose(f);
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
    JS_SetPropertyStr(ctx, global, "__host", JS_DupValue(ctx, host));

    int locked = lock_down(random_fd, 768);
    if (locked < 0) {
        (void)!write(2, "cannot drop privileges\n", 23);
        return 4;
    }
    if (locked) (void)!write(2, "note: kernel has no seccomp filter\n", 35);

    deadline = now_ms() + 60000;
    JSValue v = JS_Eval(ctx, boot, n, "dom.js", JS_EVAL_TYPE_GLOBAL);
    free(boot);
    if (JS_IsException(v)) { report("dom.js"); return 5; }
    JS_FreeValue(ctx, v);
    /* dom.js put its hooks on __host and removed that from the global object. */
    JSValue step = JS_GetPropertyStr(ctx, host, "step");
    JSValue message = JS_GetPropertyStr(ctx, host, "message");
    hook_resolve = JS_GetPropertyStr(ctx, host, "resolve");
    hook_source = JS_GetPropertyStr(ctx, host, "source");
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
