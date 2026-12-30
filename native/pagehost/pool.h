/* Memory for pagehost's many small objects.
 *
 * A page is hundreds of thousands of them, and the general allocator took about a fifth of
 * the time. This process has one thread, and starts over with every page, so lists of free
 * blocks by size are enough. What was given back is used again, but stays with the process. */
#ifndef POOL_H
#define POOL_H
#include <cstdlib>
#include <new>

namespace pool
{
constexpr std::size_t STEP = 16, LARGEST = 512, CHUNK = 256 * 1024;
struct Free { Free* next; };
static Free* lists[LARGEST / STEP + 1];
static char *at, *end;

static void* refill(std::size_t n)
{
    if(std::size_t(end - at) < n)
    {
        at = static_cast<char*>(std::malloc(CHUNK));
        if(!at) { end = nullptr; throw std::bad_alloc(); }
        end = at + CHUNK;
    }
    void* p = at;
    at += n;
    return p;
}
static inline void* take(std::size_t n)
{
    // The size is kept in front of the block, because not every delete knows it.
    std::size_t k = (n + STEP + STEP - 1) / STEP;
    char* p;
    if(k > LARGEST / STEP)
    {
        p = static_cast<char*>(std::malloc(n + STEP));
        if(!p) throw std::bad_alloc();
        k = 0;
    }
    else if(lists[k]) { p = reinterpret_cast<char*>(lists[k]); lists[k] = lists[k]->next; }
    else p = static_cast<char*>(refill(k * STEP));
    *reinterpret_cast<std::size_t*>(p) = k;
    return p + STEP;
}
static inline void give(void* block)
{
    if(!block) return;
    char* p = static_cast<char*>(block) - STEP;
    std::size_t k = *reinterpret_cast<std::size_t*>(p);
    if(!k) { std::free(p); return; }
    Free* f = reinterpret_cast<Free*>(p);
    f->next = lists[k];
    lists[k] = f;
}
} // namespace pool

void* operator new(std::size_t n) { return pool::take(n); }
void* operator new[](std::size_t n) { return pool::take(n); }
void operator delete(void* p) noexcept { pool::give(p); }
void operator delete[](void* p) noexcept { pool::give(p); }
void operator delete(void* p, std::size_t) noexcept { pool::give(p); }
void operator delete[](void* p, std::size_t) noexcept { pool::give(p); }
#endif
