/* Shared by the helpers: after this, the process can only compute and
 * talk over the pipes it already has. All handle data straight from the web. */
#ifndef SANDBOX_H
#define SANDBOX_H
#include <errno.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <stddef.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/syscall.h>

#if defined(__aarch64__)
#define THIS_ARCH AUDIT_ARCH_AARCH64
#elif defined(__x86_64__)
#define THIS_ARCH AUDIT_ARCH_X86_64
#else
#error "unsupported architecture"
#endif
#define ALLOW(nr) \
    BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, (nr), 0, 1), \
    BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW)

/* Returns 0, 1 if the kernel lacks seccomp filters, or -1 on failure.
 * last_fd: highest descriptor in use. */
static int lock_down(int last_fd, unsigned megabytes) {
    struct sock_filter rules[] = {
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, (__u32)offsetof(struct seccomp_data, arch)),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, THIS_ARCH, 1, 0),
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL),
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr)),
        ALLOW(__NR_read), ALLOW(__NR_write), ALLOW(__NR_ppoll),
#ifdef SANDBOX_SEEK                     /* in the files it already has */
        ALLOW(__NR_lseek),
#endif
#ifdef __NR_poll
        ALLOW(__NR_poll),
#endif
        ALLOW(__NR_brk), ALLOW(__NR_mmap), ALLOW(__NR_munmap), ALLOW(__NR_mremap),
        ALLOW(__NR_madvise), ALLOW(__NR_futex), ALLOW(__NR_clock_gettime),
        ALLOW(__NR_gettimeofday), ALLOW(__NR_getrandom), ALLOW(__NR_rt_sigreturn),
        ALLOW(__NR_restart_syscall), ALLOW(__NR_exit), ALLOW(__NR_exit_group),
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ERRNO | EPERM),
    };
    struct sock_fprog prog = {(unsigned short)(sizeof rules / sizeof *rules), rules};
    struct rlimit none = {0, 0};
    struct rlimit mem = {(rlim_t)megabytes << 20, (rlim_t)megabytes << 20};
    /* These three hold even on kernels built without seccomp filters. */
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)) return -1;
    setrlimit(RLIMIT_AS, &mem);
    setrlimit(RLIMIT_CORE, &none);
    if (setrlimit(RLIMIT_NPROC, &none)) return -1;
    /* poll() needs nfds <= limit, so allow exactly the descriptors in use. */
    struct rlimit files = {(rlim_t)last_fd + 1, (rlim_t)last_fd + 1};
    if (setrlimit(RLIMIT_NOFILE, &files)) return -1;
    return prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &prog) ? 1 : 0;
}
#endif
