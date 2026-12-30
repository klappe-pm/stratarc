"""Safe Files 0.2.1: an atomic write, a bounded read and a folder boundary check. Standard library only.

If a write raises, this call did not replace or create the target. What fails after that is
returned, never raised. The one exception is KeyboardInterrupt, which can arrive at any moment.
What is not protected is listed in the README of the safe-files shared component.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import secrets
import stat
from collections.abc import Callable
from types import EllipsisType
from typing import Literal, NamedTuple

__version__ = "0.2.1"

Path = str | os.PathLike[str]
Data = str | bytes | bytearray | memoryview
Links = Literal["refuse", "resolve"]
Mode = Literal["keep", "private"] | int
Reason = Literal["link", "not-regular", "too-large", "conflict", "exists"]
FolderLinks = Literal["follow", "refuse"]
InsideReason = Literal[
    "inside",
    "root",
    "outside",
    "link",
    "link-outside",
    "empty",
    "nul",
    "backslash",
    "drive",
    "unc",
    "encoding",
    "unreadable",
]

_ERRNO: dict[Reason, int] = {
    "link": errno.ELOOP,
    "not-regular": errno.EINVAL,
    "too-large": errno.EFBIG,
    "conflict": errno.ESTALE,
    "exists": errno.EEXIST,
}
_CHUNK = 65536


class SafeFileError(OSError):
    """A refusal by this file. Every other system error passes through unchanged."""

    def __init__(self, reason: Reason, path: str, message: str) -> None:
        super().__init__(_ERRNO[reason], message, path)
        self.reason: Reason = reason

    def __reduce__(self) -> tuple[type[SafeFileError], tuple[str, str, str]]:
        # OSError would rebuild itself from its own arguments, and a process pool pickles errors.
        return type(self), (self.reason, self.filename, str(self.strerror))


class WriteResult(NamedTuple):
    """The file that was written, and whether its folder was synced."""

    path: str
    folder_synced: bool


class Inside(NamedTuple):
    """The answer of inside_folder. path is None for every refusal but "root"."""

    inside: bool
    reason: InsideReason
    path: str | None


def _check(path: Path, links: str, dir_fd: int | None) -> str:
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_NONBLOCK"):
        raise NotImplementedError("safe-files works on macOS and Linux only")
    name = os.fspath(path)
    if not isinstance(name, str):
        raise TypeError("path must be text")
    if links not in ("refuse", "resolve"):
        raise ValueError('links must be "refuse" or "resolve"')
    if dir_fd is not None and ("/" in name or links == "resolve"):
        raise ValueError('dir_fd needs one plain file name and links "refuse"')
    return name


def _to_bytes(data: Data) -> bytes:
    return data.encode() if isinstance(data, str) else bytes(memoryview(data))


def _target_stat(name: str, dir_fd: int | None) -> os.stat_result | None:
    """What is at the path, or None. Refuses a link and anything that is not a regular file."""
    try:
        found = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(found.st_mode):
        raise SafeFileError("link", name, "is a link")
    if not stat.S_ISREG(found.st_mode):
        raise SafeFileError("not-regular", name, "is not a regular file")
    return found


def _is_link(name: str, dir_fd: int | None) -> bool:
    try:
        return stat.S_ISLNK(os.stat(name, dir_fd=dir_fd, follow_symlinks=False).st_mode)
    except OSError:
        return False


def _resolve(name: str) -> str:
    if not os.path.islink(name):
        return name
    try:
        os.stat(name)  # before 3.13, realpath accepts "file/" and "file/../x", unlike the system
        return os.path.realpath(name, strict=True)
    except OSError as error:
        if error.errno not in (errno.ENOENT, errno.ELOOP):
            raise
        raise SafeFileError("link", name, "is a link that leads to no file") from error


def _holds(name: str, content: bytes, dir_fd: int | None) -> bool:
    try:
        return read_regular(name, max_bytes=len(content), dir_fd=dir_fd) == content
    except FileNotFoundError:
        return False
    except SafeFileError as error:
        if error.reason == "too-large":
            return False
        raise


def _same_access(old: os.stat_result | None, now: os.stat_result | None, mode: Mode) -> bool:
    """Whether the owner, and under "keep" the mode, taken from the old file is still true."""
    if mode == "private":
        return True
    if old is None or now is None or (old.st_uid, old.st_gid) != (now.st_uid, now.st_gid):
        return False
    return mode != "keep" or old.st_mode & 0o777 == now.st_mode & 0o777


def _sync(fd: int) -> None:
    """Sync as Node does: on macOS a plain fsync can leave the data in the drive's own cache."""
    import fcntl  # here, so that a program for other systems too can still import this file

    full = getattr(fcntl, "F_FULLFSYNC", None)
    if full is not None:
        with contextlib.suppress(OSError):
            fcntl.fcntl(fd, full)
            return
    os.fsync(fd)


def _sync_folder(folder: str, dir_fd: int | None) -> bool:
    try:
        fd = os.open(folder or ".", os.O_RDONLY | os.O_DIRECTORY, dir_fd=dir_fd)
        try:
            _sync(fd)
        finally:
            os.close(fd)
    except OSError:
        return False
    return True


def _fill(
    fd: int, content: bytes, old: os.stat_result | None, mode: int | None, sync: bool
) -> None:
    view = memoryview(content)
    while view:
        view = view[os.write(fd, view) :]
    if old is not None:
        mine = os.fstat(fd)
        if (mine.st_uid, mine.st_gid) != (old.st_uid, old.st_gid):
            os.fchown(fd, old.st_uid, old.st_gid)
    if mode is not None:
        os.fchmod(fd, mode)
    if sync:
        _sync(fd)


def write_atomic(
    path: Path,
    data: Data,
    *,
    mode: Mode = "keep",
    links: Links = "refuse",
    expected: Data | EllipsisType | None = ...,
    sync: bool = True,
    dir_fd: int | None = None,
) -> WriteResult:
    """Replace or create a file: complete, or not at all.

    mode: "keep" (a new file follows the umask), "private" (0600) or an exact number.
    links: "refuse", or "resolve" to write the real file and keep the link.
    expected: leave it out for no check, None to create only, or the exact old content.
    dir_fd: an open folder. The path is then one plain name inside it.
    """
    name = _check(path, links, dir_fd)
    if "\0" in name:
        raise ValueError("path must not hold a NUL character")
    if name.rpartition("/")[2] in ("", ".", ".."):
        raise ValueError("path must end in a file name")
    if mode not in ("keep", "private") and not (type(mode) is int and 0 <= mode <= 0o777):
        raise ValueError('mode must be "keep", "private" or a number from 0 to 0o777')
    if not isinstance(sync, bool):
        raise TypeError("sync must be True or False")
    content = _to_bytes(data)
    create = expected is None
    before = None if expected is None or expected is ... else _to_bytes(expected)

    # From here a resolved path is like any other: a link that turns up there is refused.
    target = _resolve(name) if links == "resolve" and not create else name
    old = None if create else _target_stat(target, dir_fd)
    final: int | None
    if mode == "keep":
        final = old.st_mode & 0o777 if old else None
    else:
        final = 0o600 if mode == "private" else int(mode)
    folder = os.path.dirname(target)
    temp = os.path.join(folder, f".safe-files-{secrets.token_hex(8)}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    # Private until its mode is set, so nobody can open it early. Only a new file with no mode
    # asked for is left to the umask.
    fd = os.open(temp, flags, 0o666 if final is None else 0o600, dir_fd=dir_fd)
    try:
        try:
            # Not for "private": the old owner could then read the new content.
            _fill(fd, content, None if mode == "private" else old, final, sync)
        except BaseException:
            with contextlib.suppress(OSError):
                os.close(fd)
            raise
        os.close(fd)
        if create:
            try:
                os.link(temp, target, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
            except FileExistsError as error:
                raise SafeFileError("exists", target, "already exists") from error
        else:
            if before is not None and not _holds(target, before, dir_fd):
                raise SafeFileError("conflict", target, "does not hold what was expected")
            now = _target_stat(target, dir_fd)
            if before is not None and not _same_access(old, now, mode):
                raise SafeFileError("conflict", target, "changed mode or owner during the write")
            os.rename(temp, target, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temp, dir_fd=dir_fd)
        raise
    if create:
        with contextlib.suppress(OSError):
            os.unlink(temp, dir_fd=dir_fd)
    return WriteResult(target, sync and _sync_folder(folder, dir_fd))


def write_json(
    path: Path,
    value: object,
    *,
    mode: Mode = "keep",
    links: Links = "refuse",
    expected: Data | EllipsisType | None = ...,
    sync: bool = True,
    dir_fd: int | None = None,
) -> WriteResult:
    """write_atomic for a JSON value: two spaces, insertion order, one final newline."""
    text = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    return write_atomic(
        path, text, mode=mode, links=links, expected=expected, sync=sync, dir_fd=dir_fd
    )


def read_regular(
    path: Path,
    *,
    max_bytes: int,
    links: Links = "refuse",
    check: Callable[[os.stat_result], None] | None = None,
    dir_fd: int | None = None,
) -> bytes:
    """Read a whole regular file of at most max_bytes. Never waits on a FIFO.

    check gets the stat of the open file before any byte is read. It refuses by raising, and
    must return nothing.
    """
    name = _check(path, links, dir_fd)
    if type(max_bytes) is not int or max_bytes < 0:
        raise ValueError("max_bytes must be a whole number from 0")
    if check is not None and not callable(check):
        raise TypeError("check must be a function")
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY
    try:
        fd = os.open(name, flags | (0 if links == "resolve" else os.O_NOFOLLOW), dir_fd=dir_fd)
    except OSError as error:
        # A loop in a folder above the file is the system's own error, as on a write.
        if error.errno == errno.ELOOP and _is_link(name, dir_fd):
            what = "is a link that leads to no file" if links == "resolve" else "is a link"
            raise SafeFileError("link", name, what) from error
        if error.errno in (errno.ENXIO, errno.EOPNOTSUPP):
            raise SafeFileError("not-regular", name, "is not a regular file") from error
        raise
    try:
        found = os.fstat(fd)
        if not stat.S_ISREG(found.st_mode):
            raise SafeFileError("not-regular", name, "is not a regular file")
        if check is not None:
            answer: object = check(found)
            if answer is not None:
                raise TypeError("check must return nothing: it refuses by raising")
        chunks: list[bytes] = []
        left = max_bytes + 1  # a reported size can be wrong or grow: count what arrives
        while found.st_size <= max_bytes and left > 0:
            chunk = os.read(fd, min(left, _CHUNK))
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)
            left -= len(chunk)
        raise SafeFileError("too-large", name, f"is larger than {max_bytes} bytes")
    finally:
        os.close(fd)


def _names(path: str) -> list[str]:
    return [name for name in path.split("/") if name not in ("", ".")]


def inside_folder(root: Path, path: Path, *, links: FolderLinks) -> Inside:
    """Is this path really inside this folder? Nothing is opened or read.

    Whole names are compared, never the start of a string. Links are looked at on the part of the
    path that exists: "refuse" refuses one at any name below the root, "follow" resolves it and
    refuses one that leads out. links has no default. The answer is a check and not a hold.
    """
    if links not in ("follow", "refuse"):
        raise ValueError('links must be "follow" or "refuse": there is no default')
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_NONBLOCK"):
        raise NotImplementedError("safe-files works on macOS and Linux only")
    top, name = os.fspath(root), os.fspath(path)
    if not isinstance(top, str) or not isinstance(name, str):
        raise TypeError("root and path must be text")
    if "\0" in top or not top.startswith("/") or top.startswith("//"):
        raise ValueError("root must be an absolute path with one leading slash")
    if name == "":
        return Inside(False, "empty", None)
    if "\0" in name:
        return Inside(False, "nul", None)
    try:
        os.fsencode(name)
    except UnicodeEncodeError:
        return Inside(False, "encoding", None)
    if "\\" in name:
        return Inside(False, "backslash", None)
    if name[1:2] == ":" and name[0].isascii() and name[0].isalpha():
        return Inside(False, "drive", None)
    if name.startswith("//"):
        return Inside(False, "unc", None)

    real_root = os.path.realpath(top, strict=True)
    if not os.path.isdir(real_root):
        raise NotADirectoryError(errno.ENOTDIR, os.strerror(errno.ENOTDIR), top)
    base = _names(real_root)
    rest = _names(name)
    if name.startswith("/"):
        # As the caller wrote the root, or as it really is. Any other spelling is refused.
        for head in (_names(top), base):
            if rest[: len(head)] == head:
                rest = rest[len(head) :]
                break
        else:
            return Inside(False, "outside", None)
    here = list(base)
    for part in rest:
        if part == "..":
            if len(here) == len(base):
                return Inside(False, "outside", None)
            here.pop()
            continue
        following = "/" + "/".join([*here, part])
        try:
            is_link = stat.S_ISLNK(os.lstat(following).st_mode)
        except (FileNotFoundError, NotADirectoryError):
            is_link = False  # nothing is there, so the rest of the path is kept as written
        except OSError:
            return Inside(False, "unreadable", None)
        if not is_link:
            here.append(part)
            continue
        if links == "refuse":
            return Inside(False, "link", None)
        try:
            os.stat(following)  # as in _resolve: before 3.13, realpath alone accepts "file/"
            real = os.path.realpath(following, strict=True)
        except OSError as error:
            lost = error.errno in (errno.ENOENT, errno.ELOOP)
            return Inside(False, "link" if lost else "unreadable", None)
        here = _names(real)
        if here[: len(base)] != base:
            return Inside(False, "link-outside", None)
    found = "/" + "/".join(here)
    if len(here) == len(base):
        return Inside(False, "root", found)
    return Inside(True, "inside", found)
