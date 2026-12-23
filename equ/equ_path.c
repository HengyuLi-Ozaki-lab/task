/* equ_path.c -- what a path names, for the file checks of libequapi.so
 * (equ_api.f90: host_file_refusal). Not part of the C interface
 * (equ_api.h): on macOS and Linux the symbol is hidden in the shared
 * library.
 *
 * 0  the name does not exist (ENOENT)
 * 1  a regular file
 * 2  something else: a directory, pipe, FIFO, socket, terminal, device
 * 3  a regular file that is the process's standard input, output or
 *    error (the same device and inode as fd 0, 1 or 2)
 * 4  stat(2) failed otherwise: a loop of links, a name too long, a part
 *    that is not a directory, no access
 *
 * stat(2) follows symbolic links, so /dev/stdin, /proc/self/fd/0 and any
 * link to them give the kind of the file they reach.
 *
 * Windows has a version of its own, below: there stat gives every file the
 * inode 0, so files cannot be told apart by it.
 */
#ifndef _WIN32

#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

static int is_std_stream(const struct stat *st)
{
    struct stat sf;
    int fd;

    for (fd = 0; fd <= 2; fd++)
        if (fstat(fd, &sf) == 0 && sf.st_dev == st->st_dev && sf.st_ino == st->st_ino)
            return 1;
    return 0;
}

__attribute__((visibility("hidden")))
int equ_path_kind(const char *path)
{
    struct stat st, so;
    int fd, k;

    if (stat(path, &st) != 0)
        return errno == ENOENT ? 0 : 4;
    if (!S_ISREG(st.st_mode))
        return 2;
    /* The file as an open reaches it. On macOS /dev/fd/N (and a link to
     * it) duplicates descriptor N, and stat(2) of it reports the inode of
     * the file but the st_dev of /dev/fd: the file is opened (without
     * blocking, creating or truncating it) and the descriptor compared. */
    fd = open(path, O_RDONLY | O_NONBLOCK | O_NOCTTY | O_CLOEXEC);
    if (fd < 0)
        fd = open(path, O_WRONLY | O_NONBLOCK | O_NOCTTY | O_CLOEXEC);
    if (fd >= 0) {
        k = fstat(fd, &so);
        close(fd);
        if (k == 0) {
            if (!S_ISREG(so.st_mode))
                return 2;
            if (is_std_stream(&so))
                return 3;
        }
    }
    return is_std_stream(&st) ? 3 : 1;
}

#else /* _WIN32: MinGW-w64 with the Universal C Runtime (MSYS2's UCRT64) */

#include <io.h>
#include <stdint.h>
#include <windows.h>

/* A descriptor number means something in one C runtime only. The UCRT is a
 * DLL (ucrtbase.dll) that python.org's Python uses too, so 0, 1 and 2 are
 * here what they are in Python. MSVCRT, the runtime of MSYS2's MINGW64,
 * keeps a table of its own. */
#ifndef _UCRT
#error "equ_path.c needs the Universal C Runtime: build with MSYS2's UCRT64"
#endif

/* Is the file one of the standard streams: the same volume and file index?
 * A stream that is not a file on a disk is asked its type only. Descriptors
 * 0 to 2 must be open, and no thread may be reading a pipe on them, here as
 * for the gfortran runtime (docs/equ-library/architecture.md). _get_osfhandle
 * gives -1 for no handle and -2 for a standard descriptor without a stream,
 * as in a process without a console. */
static int is_std_stream(const BY_HANDLE_FILE_INFORMATION *file)
{
    BY_HANDLE_FILE_INFORMATION s;
    intptr_t h;
    int fd;

    for (fd = 0; fd <= 2; fd++) {
        h = _get_osfhandle(fd);
        if (h != -1 && h != -2 && GetFileType((HANDLE)h) == FILE_TYPE_DISK
            && GetFileInformationByHandle((HANDLE)h, &s)
            && s.dwVolumeSerialNumber == file->dwVolumeSerialNumber
            && s.nFileIndexHigh == file->nFileIndexHigh
            && s.nFileIndexLow == file->nFileIndexLow)
            return 1;
    }
    return 0;
}

/* The answers above, from one handle in place of stat and open; it creates
 * and truncates nothing and follows links. It asks for no access, so that a
 * file another process holds without sharing is a regular file here and the
 * caller's OPEN is what fails. FILE_FLAG_BACKUP_SEMANTICS lets a directory
 * open. The DLL exports this symbol, as it does the library's others. */
int equ_path_kind(const char *path)
{
    BY_HANDLE_FILE_INFORMATION file;
    HANDLE h;
    DWORD err;
    int kind;

    h = CreateFileA(path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                    NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
    if (h == INVALID_HANDLE_VALUE) {
        err = GetLastError();
        return err == ERROR_FILE_NOT_FOUND || err == ERROR_PATH_NOT_FOUND ? 0 : 4;
    }
    if (GetFileType(h) != FILE_TYPE_DISK)
        kind = 2;
    else if (!GetFileInformationByHandle(h, &file))
        kind = 4;
    else if (file.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)
        kind = 2;
    else
        kind = is_std_stream(&file) ? 3 : 1;
    CloseHandle(h);
    return kind;
}

#endif
