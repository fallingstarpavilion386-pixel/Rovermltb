# This file is a part of Rovermltb (github.com/YOUR_USERNAME/Rovermltb)

from bot.helper.ext_utils.status_utils import (
    EngineStatus,
    MirrorStatus,
    get_readable_file_size,
    get_readable_time,
)


class StreamlinkStatus:
    def __init__(self, listener, obj, gid):
        self._gid = gid
        self._obj = obj
        self.listener = listener
        self.engine = EngineStatus().STATUS_STREAMLINK

    def gid(self):
        return self._gid

    def progress_raw(self):
        # Live streams have no known total size ahead of time.
        try:
            if self.listener.size:
                return round(self._obj.processed_bytes / self.listener.size * 100, 2)
        except Exception:
            pass
        return 0

    def progress(self):
        return f"{self.progress_raw()}%" if self.listener.size else "Live"

    def speed(self):
        return f"{get_readable_file_size(self._obj.speed)}/s"

    def name(self):
        return self.listener.name

    def size(self):
        return (
            get_readable_file_size(self.listener.size)
            if self.listener.size
            else "Unknown"
        )

    def eta(self):
        try:
            if self.listener.size and self._obj.speed:
                seconds = (self.listener.size - self._obj.processed_bytes) / self._obj.speed
                return get_readable_time(seconds)
        except Exception:
            pass
        return "-"

    def status(self):
        return MirrorStatus.STATUS_DOWNLOAD

    def processed_bytes(self):
        return get_readable_file_size(self._obj.processed_bytes)

    def task(self):
        return self._obj
