# This file is a part of Rovermltb (github.com/YOUR_USERNAME/Rovermltb)

from bot.helper.ext_utils.status_utils import (
    EngineStatus,
    MirrorStatus,
    get_readable_file_size,
    get_readable_time,
)


class PyloadStatus:
    def __init__(self, listener, obj, gid):
        self._gid = gid
        self._obj = obj
        self.listener = listener
        self.engine = EngineStatus().STATUS_PYLOAD

    def gid(self):
        return self._gid

    def progress_raw(self):
        try:
            return round(self._obj.processed_bytes / self._obj._total_bytes * 100, 2)
        except Exception:
            return 0

    def progress(self):
        return f"{self.progress_raw()}%"

    def speed(self):
        return f"{get_readable_file_size(self._obj.speed)}/s"

    def name(self):
        return self.listener.name

    def size(self):
        return get_readable_file_size(self._obj._total_bytes)

    def eta(self):
        try:
            seconds = (self._obj._total_bytes - self._obj.processed_bytes) / self._obj.speed
            return get_readable_time(seconds)
        except Exception:
            return "-"

    def status(self):
        return MirrorStatus.STATUS_DOWNLOAD

    def processed_bytes(self):
        return get_readable_file_size(self._obj.processed_bytes)

    def task(self):
        return self._obj
