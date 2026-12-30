/* Included before everything in pagehost and litehtml. There is only one thread, so
 * the counts of std::shared_ptr, which change all the time, need no atomic instructions. */
#define __atomic_add_fetch(p, v, order) (*(p) += (v))
