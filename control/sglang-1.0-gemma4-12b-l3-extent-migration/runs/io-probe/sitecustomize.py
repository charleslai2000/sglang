"""Task-local L3 syscall counters, armed only by an explicit storage root.

Counters are scoped to file descriptors opened beneath the configured L3
storage root. USR1 snapshots are cumulative; exit writes the final snapshot.
No per-I/O logging or production instrumentation is added.
"""

import atexit
import json
import os
import threading

_aux_library = os.environ.get("SGLANG_KVCACHEIO_AUX_PATH")
if _aux_library:
    import torch

    torch.ops.load_library(_aux_library)

_trace_dir = os.environ.get("SGLANG_L3_IO_TRACE_DIR")
_storage_root = os.path.realpath(os.environ.get("SGLANG_L3_IO_TRACE_ROOT", ""))
if _trace_dir and _storage_root:
    import signal
    import time

    os.makedirs(_trace_dir, exist_ok=True)
    _original_open = os.open
    _original_close = os.close
    _original_calls = {
        name: getattr(os, name)
        for name in (
            "read",
            "write",
            "readv",
            "writev",
            "pread",
            "pwrite",
            "preadv",
            "pwritev",
            "fsync",
            "fdatasync",
        )
        if hasattr(os, name)
    }
    _lock = threading.Lock()
    _tracked_fds = {}
    _path_fds = {}
    _counts = {}

    def _category(path):
        name = os.path.basename(path)
        if name.startswith("hicache.data_"):
            return "data_file"
        if name.startswith("hicache.meta") and ".wal." in name:
            return "wal"
        if name.startswith("hicache.meta"):
            return "metadata"
        if name.endswith(".bin"):
            return "page_file"
        return "storage_other"

    def _tracked_path(path):
        try:
            candidate = os.path.realpath(os.fsdecode(path))
            return (
                candidate
                if os.path.commonpath((candidate, _storage_root)) == _storage_root
                else None
            )
        except (OSError, TypeError, ValueError):
            return None

    def _record_path_pathcall(operation, path, requested=0, returned=0):
        tracked = _tracked_path(path)
        if tracked is None:
            return False
        category = _category(tracked)
        with _lock:
            _record(operation, category, requested, returned)
        return True

    def _register_path_fd(fd, tracked):
        if tracked is None:
            return
        category = _category(tracked)
        with _lock:
            _tracked_fds[fd] = (tracked, category)
            _path_fds.setdefault(tracked, set()).add(fd)
            _record("open", category, 0, 0)

    def _open(path, flags, *args, **kwargs):
        dir_fd = kwargs.get("dir_fd")
        if dir_fd is None and len(args) >= 2:
            dir_fd = args[1]
        resolved = path
        if dir_fd is not None and not os.path.isabs(os.fsdecode(path)):
            try:
                resolved = os.path.join(
                    os.readlink(f"/proc/self/fd/{dir_fd}"), os.fsdecode(path)
                )
            except (OSError, TypeError, ValueError):
                pass
        tracked = _tracked_path(resolved)
        fd = _original_open(path, flags, *args, **kwargs)
        if tracked is None:
            # This also resolves symlinked/dirfd-backed opens without guessing
            # from the raw argument passed to open(2).
            try:
                descriptor_path = os.readlink(f"/proc/self/fd/{fd}")
                if descriptor_path.endswith(" (deleted)"):
                    descriptor_path = descriptor_path[:-10]
                tracked = _tracked_path(descriptor_path)
            except (OSError, TypeError, ValueError):
                tracked = None
        _register_path_fd(fd, tracked)
        return fd

    def _close(fd):
        with _lock:
            tracked = _tracked_fds.pop(fd, None)
            if tracked is not None:
                fds = _path_fds.get(tracked[0])
                if fds is not None:
                    fds.discard(fd)
                    if not fds:
                        _path_fds.pop(tracked[0], None)
                _record("close", tracked[1], 0, 0)
        return _original_close(fd)

    def _record(operation, category, requested_bytes, returned_bytes):
        bucket = _counts.setdefault(
            f"{category}.{operation}",
            {"calls": 0, "requested_bytes": 0, "returned_bytes": 0},
        )
        bucket["calls"] += 1
        bucket["requested_bytes"] += requested_bytes
        bucket["returned_bytes"] += returned_bytes

    def _wrap_io(name, original):
        def wrapped(fd, *args, **kwargs):
            try:
                tracked = _tracked_fds.get(fd)
            except TypeError:
                tracked = None
            if tracked is None:
                return original(fd, *args, **kwargs)
            requested = 0
            if name in {"read", "pread"}:
                requested = args[0] if args else kwargs.get("n", 0)
            elif name in {"write", "pwrite"}:
                data = args[0] if args else kwargs.get("data", b"")
                requested = len(data)
            elif name in {"readv", "writev", "preadv", "pwritev"}:
                buffers = args[0] if args else kwargs.get("buffers", ())
                requested = sum(len(buffer) for buffer in buffers)
            try:
                returned = original(fd, *args, **kwargs)
            except BaseException:
                with _lock:
                    _record(name, tracked[1], requested, 0)
                raise
            returned_bytes = (
                returned
                if isinstance(returned, int)
                else len(returned)
                if isinstance(returned, (bytes, bytearray, memoryview))
                else 0
            )
            with _lock:
                _record(name, tracked[1], requested, returned_bytes)
            return returned

        return wrapped

    def _stat(path, *args, **kwargs):
        tracked = _tracked_path(path)
        try:
            result = _original_stat(path, *args, **kwargs)
        except BaseException:
            if tracked is not None:
                with _lock:
                    _record("stat", _category(tracked), 0, 0)
            raise
        if tracked is not None:
            with _lock:
                _record("stat", _category(tracked), 0, 0)
        return result

    def _getsize(path):
        tracked = _tracked_path(path)
        try:
            result = _original_getsize(path)
        except BaseException:
            if tracked is not None:
                with _lock:
                    _record("stat", _category(tracked), 0, 0)
            raise
        if tracked is not None:
            with _lock:
                _record("stat", _category(tracked), 0, 0)
        return result

    def _replace(src, dst, *args, **kwargs):
        src_tracked = _tracked_path(src)
        dst_tracked = _tracked_path(dst)
        result = _original_replace(src, dst, *args, **kwargs)
        for tracked in (src_tracked, dst_tracked):
            if tracked is not None:
                with _lock:
                    _record("rename", _category(tracked), 0, 0)
        if src_tracked is not None:
            with _lock:
                fd = next(iter(_path_fds.get(src_tracked, ())), None)
                if fd is not None:
                    old = _tracked_fds.pop(fd, None)
                    _path_fds[src_tracked].discard(fd)
                    if not _path_fds[src_tracked]:
                        _path_fds.pop(src_tracked, None)
                    if old is not None and dst_tracked is not None:
                        _tracked_fds[fd] = (dst_tracked, old[1])
                        _path_fds.setdefault(dst_tracked, set()).add(fd)
        return result

    _original_stat = os.stat
    _original_getsize = os.path.getsize
    _original_replace = os.replace
    os.open = _open
    os.close = _close
    os.stat = _stat
    os.path.getsize = _getsize
    os.replace = _replace
    _original_os_write = os.write

    def _write(fd, data):
        try:
            tracked = _tracked_fds.get(fd)
        except TypeError:
            tracked = None
        if tracked is None:
            return _original_os_write(fd, data)
        try:
            returned = _original_os_write(fd, data)
        except BaseException:
            with _lock:
                _record("write", tracked[1], len(data), 0)
            raise
        with _lock:
            _record("write", tracked[1], len(data), returned)
        return returned

    os.write = _write
    for _name, _original in _original_calls.items():
        setattr(os, _name, _wrap_io(_name, _original))

    def _write_snapshot(signum=None, frame=None):
        timestamp_ns = time.time_ns()
        suffix = (
            f"{os.getpid()}-{timestamp_ns}.json" if signum else f"{os.getpid()}.json"
        )
        path = os.path.join(_trace_dir, f"io-{suffix}")
        with _lock:
            operations = json.loads(json.dumps(_counts))
        payload = {
            "pid": os.getpid(),
            "ppid": os.getppid(),
            "signal": signum,
            "timestamp_ns": timestamp_ns,
            "storage_root": _storage_root,
            "operations": operations,
        }
        try:
            fd = _original_open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                _original_calls["write"](
                    fd, (json.dumps(payload, sort_keys=True) + "\n").encode()
                )
            finally:
                _original_close(fd)
        except OSError:
            pass

    signal.signal(signal.SIGUSR1, _write_snapshot)
    atexit.register(_write_snapshot)
