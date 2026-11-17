#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>

/* Scoped to dpkg repair: WSL 1 lacks Linux open-file-description locks.
 * Fall back to POSIX locks only when the OFD operation returns EINVAL. */
int fcntl64(int fd, int cmd, ...) {
    static int (*next)(int, int, ...);
    if (!next) next = dlsym(RTLD_NEXT, "fcntl64");
    switch (cmd) {
    case F_GETFD: case F_GETFL: case F_GETOWN: case F_GETSIG:
    case F_GETLEASE: case F_GETPIPE_SZ: case F_GET_SEALS:
        return next(fd, cmd);
    }
    va_list args;
    va_start(args, cmd);
    void *arg = va_arg(args, void *);
    va_end(args);
    int result = next(fd, cmd, arg);
    if (result == -1 && errno == EINVAL) {
        if (cmd == F_OFD_SETLK) return next(fd, F_SETLK, arg);
        if (cmd == F_OFD_SETLKW) return next(fd, F_SETLKW, arg);
        if (cmd == F_OFD_GETLK) return next(fd, F_GETLK, arg);
    }
    return result;
}
