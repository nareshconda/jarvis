/* The front part of the AppImage. It unpacks the app once into the cache folder and starts it from there.
   So it needs no FUSE on the computer, and the second start is as fast as an installed program. */
#define _GNU_SOURCE
#include <squashfuse/squashfuse.h>
#include <dirent.h>
#include <elf.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

static void die(const char *what) { fprintf(stderr, "Jarvis couldn't start: %s (%s)\n", what, strerror(errno)); exit(1); }
static void join(char *out, const char *a, const char *b) { if (snprintf(out, PATH_MAX, "%s/%s", a, b) >= PATH_MAX) { errno = ENAMETOOLONG; die(a); } }

static uint64_t front(int fd) {
    Elf64_Ehdr h;
    if (pread(fd, &h, sizeof h, 0) != sizeof h) die("reading itself");
    return h.e_shoff + (uint64_t)h.e_shnum * h.e_shentsize;
}

/* Opens an AppImage of ours: the front part with the packed app behind it. */
static int whole(const char *path, char *self, uint64_t *at) {
    char real[PATH_MAX], magic[4];
    Elf64_Ehdr h;
    if (!path || !*path) return -1;
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return -1;
    if (pread(fd, &h, sizeof h, 0) == sizeof h && !memcmp(h.e_ident, ELFMAG, SELFMAG)) {
        *at = front(fd);
        if (pread(fd, magic, 4, *at) == 4 && !memcmp(magic, "hsqs", 4)) {
            if (!realpath(path, real)) snprintf(real, sizeof real, "%s", path);
            strcpy(self, real);
            return fd;
        }
    }
    close(fd);
    return -1;
}

/* AppImageLauncher starts only a copy of this front part, from memory, and says in these variables where the real file is.
   It also loads a helper into every program that pretends /proc/self/exe is the AppImage. That would confuse the app itself. */
static void alone(void) {
    const char *l = getenv("LD_PRELOAD");
    if (l && *l) {
        char keep[8192] = "", all[8192];
        snprintf(all, sizeof all, "%s", l);
        for (char *p = strtok(all, " :"); p; p = strtok(NULL, " :"))
            if (!strstr(p, "binfmt-bypass") && !strstr(p, "appimagelauncher")) { if (*keep) strcat(keep, ":"); strcat(keep, p); }
        if (*keep) setenv("LD_PRELOAD", keep, 1); else unsetenv("LD_PRELOAD");
    }
    unsetenv("REDIRECT_APPIMAGE");
    unsetenv("TARGET_APPIMAGE");
}

static void make(const char *path) {                       /* like mkdir -p */
    char p[PATH_MAX];
    snprintf(p, sizeof p, "%s", path);
    for (char *s = p + 1; *s; s++) if (*s == '/') { *s = 0; mkdir(p, 0700); *s = '/'; }
    if (mkdir(p, 0700) && errno != EEXIST) die(path);
}

static void wipe(const char *path) {
    struct stat st;
    if (lstat(path, &st)) return;
    if (S_ISDIR(st.st_mode)) {
        DIR *d = opendir(path);
        struct dirent *e;
        while (d && (e = readdir(d))) if (strcmp(e->d_name, ".") && strcmp(e->d_name, "..")) { char p[PATH_MAX]; join(p, path, e->d_name); wipe(p); }
        if (d) closedir(d);
        rmdir(path);
    } else unlink(path);
}

static void unpack(int fd, uint64_t at, const char *to) {
    static char buf[1 << 20];
    sqfs fs;
    sqfs_traverse t;
    sqfs_err e;
    char p[PATH_MAX];
    if (sqfs_init(&fs, fd, at)) { errno = EINVAL; die("the file is damaged, download it again"); }
    if (sqfs_traverse_open(&t, &fs, sqfs_inode_root(&fs))) die("opening the app");
    make(to);
    while (sqfs_traverse_next(&t, &e)) {
        sqfs_inode i;
        if (t.dir_end) continue;
        if (sqfs_inode_get(&fs, &i, sqfs_dentry_inode(&t.entry))) die("unpacking");
        join(p, to, t.path);
        if (S_ISDIR(i.base.mode)) { if (mkdir(p, 0755) && errno != EEXIST) die(p); }
        else if (S_ISLNK(i.base.mode)) {
            size_t n = sizeof buf;
            if (sqfs_readlink(&fs, &i, buf, &n)) die("unpacking");
            if (symlink(buf, p)) die(p);
        } else if (S_ISREG(i.base.mode)) {
            int o = open(p, O_WRONLY | O_CREAT | O_EXCL, i.base.mode & 0755);
            if (o < 0) die(p);
            for (uint64_t done = 0; done < i.xtra.reg.file_size;) {
                sqfs_off_t n = sizeof buf;
                if (sqfs_read_range(&fs, &i, done, &n, buf) || n <= 0) { errno = EIO; die("unpacking"); }
                for (ssize_t w = 0, k; w < n; w += k) if ((k = write(o, buf + w, n - w)) <= 0) die("no room to unpack");
                done += n;
            }
            if (close(o)) die(p);
        }
    }
    if (e) die("the file is damaged, download it again");
    sqfs_traverse_close(&t);
    sqfs_destroy(&fs);
}

/* Unpacked copies of older versions, unless one is still running. */
static void old(const char *base, const char *keep) {
    DIR *d = opendir(base);
    struct dirent *e;
    while (d && (e = readdir(d))) {
        char p[PATH_MAX], l[PATH_MAX];
        if (strncmp(e->d_name, "app-", 4) || strlen(e->d_name) != 20 || strspn(e->d_name + 4, "0123456789abcdef") != 16 || !strcmp(e->d_name, keep)) continue;
        join(p, base, e->d_name);
        join(l, p, ".jarvis");
        int f = open(l, O_RDONLY | O_CLOEXEC);
        if (f >= 0 && !flock(f, LOCK_EX | LOCK_NB)) wipe(p);
        if (f >= 0) close(f);
    }
    if (d) closedir(d);
}

int main(int argc, char **argv) {
    char self[PATH_MAX], base[PATH_MAX], dir[PATH_MAX], tmp[PATH_MAX], mark[PATH_MAX], run[PATH_MAX], cwd[PATH_MAX], name[32];
    uint64_t at = 0;
    int fd = whole("/proc/self/exe", self, &at);
    if (fd < 0) fd = whole(getenv("TARGET_APPIMAGE"), self, &at);
    if (fd < 0) fd = whole(getenv("REDIRECT_APPIMAGE"), self, &at);
    if (fd < 0) fd = whole(argv[0], self, &at);
    if (fd < 0) fd = whole(getenv("APPIMAGE"), self, &at);
    if (fd < 0) { errno = ENOENT; die("I can't find my own file, or it is damaged. Download it again"); }
    alone();
    if (argc > 1 && !strcmp(argv[1], "--appimage-offset")) { printf("%llu\n", (unsigned long long)at); return 0; }
    if (argc > 1 && !strcmp(argv[1], "--appimage-extract")) { unpack(fd, at, "squashfs-root"); puts("squashfs-root"); return 0; }
    if (argc > 1 && !strncmp(argv[1], "--appimage-", 11)) { puts("--appimage-extract   unpack into ./squashfs-root\n--appimage-offset    where the packed part starts"); return 0; }

    unsigned char head[96];
    uint64_t h = 1469598103934665603ULL;
    if (pread(fd, head, sizeof head, at) != sizeof head) die("the file is damaged, download it again");
    for (size_t i = 0; i < sizeof head; i++) h = (h ^ head[i]) * 1099511628211ULL;
    snprintf(name, sizeof name, "app-%016llx", (unsigned long long)h);
    const char *x = getenv("XDG_CACHE_HOME"), *home = getenv("HOME");
    if (x && *x == '/') join(base, x, "jarvis-desk");
    else if (home && *home == '/') join(base, home, ".cache/jarvis-desk");
    else { errno = ENOENT; die("no home folder"); }
    make(base);
    join(dir, base, name);
    join(mark, dir, ".jarvis");
    join(tmp, base, ".lock");
    int lock = open(tmp, O_RDWR | O_CREAT | O_CLOEXEC, 0600);
    if (lock < 0 || flock(lock, LOCK_EX)) die(tmp);             /* two starts at once: one unpacks, the other waits */
    if (access(mark, F_OK)) {
        wipe(dir);
        join(tmp, base, ".unpacking");
        wipe(tmp);
        unpack(fd, at, tmp);
        join(run, tmp, ".jarvis");
        int m = open(run, O_WRONLY | O_CREAT | O_CLOEXEC, 0600);
        if (m < 0) die(run);
        close(m);
        if (rename(tmp, dir)) die(dir);
    }
    int alive = open(mark, O_RDONLY);                          /* stays open in the app, so a newer version leaves this copy alone */
    if (alive >= 0) flock(alive, LOCK_SH | LOCK_NB);
    old(base, name);
    close(lock);

    setenv("APPIMAGE", self, 1);
    setenv("APPDIR", dir, 1);
    setenv("ARGV0", argv[0], 1);
    if (getcwd(cwd, sizeof cwd)) setenv("OWD", cwd, 1);
    join(run, dir, "AppRun");
    argv[0] = run;
    execv(run, argv);
    die(run);
}
