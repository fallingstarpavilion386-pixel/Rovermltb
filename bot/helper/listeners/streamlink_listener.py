# This file is a part of Rovermltb (github.com/YOUR_USERNAME/Rovermltb)

from asyncio import create_subprocess_exec, create_task, sleep
from asyncio.subprocess import PIPE
from time import time

from aiofiles.os import path as aiopath, stat as aiostat

from bot import LOGGER
from bot.core.config_manager import Config


class StreamlinkListener:
    """Wraps a `streamlink` subprocess and reports progress by polling the
    size of the file it is writing to, since live streams have no known
    total size ahead of time and streamlink's own stdout does not emit a
    parseable percentage."""

    def __init__(self, listener, url, out_path, quality=None):
        self.listener = listener
        self._url = url
        self._out_path = out_path
        self._quality = quality or Config.STREAMLINK_DEFAULT_QUALITY or "best"
        self._proc = None
        self._proc_bytes = 0
        self._speed = 0
        self._last_bytes = 0
        self._last_time = 0.0
        self._poll_task = None
        self.is_cancelled = False

    @property
    def processed_bytes(self):
        return self._proc_bytes

    @property
    def speed(self):
        return self._speed

    async def _poll_size(self):
        self._last_time = time()
        while self._proc is not None and self._proc.returncode is None:
            try:
                if await aiopath.exists(self._out_path):
                    st = await aiostat(self._out_path)
                    now = time()
                    elapsed = now - self._last_time
                    if elapsed >= 1:
                        gained = st.st_size - self._last_bytes
                        self._speed = max(0, int(gained / elapsed))
                        self._last_bytes = st.st_size
                        self._last_time = now
                    self._proc_bytes = st.st_size
            except FileNotFoundError:
                pass
            except Exception as e:
                LOGGER.warning(f"Streamlink progress poll error: {e}")
            await sleep(1)

    async def cancel_task(self):
        self.is_cancelled = True
        self.listener.is_cancelled = True
        if self._proc is not None and self._proc.returncode is None:
            try:
                self._proc.terminate()
            except ProcessLookupError:
                pass
        await self.listener.on_download_error("Stream capture stopped by user")

    async def download(self):
        cmd = [
            Config.STREAMLINK_EXECUTABLE or "streamlink",
            "--force",
            "--retry-streams",
            "3",
            "--retry-max",
            "3",
            self._url,
            self._quality,
            "-o",
            self._out_path,
        ]
        LOGGER.info(f"Starting Streamlink capture: {self._url} [{self._quality}]")
        try:
            self._proc = await create_subprocess_exec(*cmd, stdout=PIPE, stderr=PIPE)
        except FileNotFoundError:
            await self.listener.on_download_error(
                "Streamlink executable not found. Check STREAMLINK_EXECUTABLE setting."
            )
            return

        self._poll_task = create_task(self._poll_size())
        _, stderr = await self._proc.communicate()
        if self._poll_task:
            self._poll_task.cancel()

        if self.is_cancelled or self.listener.is_cancelled:
            return

        return_code = self._proc.returncode
        if return_code == 0 and await aiopath.exists(self._out_path):
            st = await aiostat(self._out_path)
            if st.st_size > 0:
                self.listener.size = st.st_size
                await self.listener.on_download_complete()
                return
            error = "Streamlink produced an empty file (stream may have ended before capture started)"
        else:
            error = stderr.decode().strip() if stderr else "Streamlink exited with an error"
        LOGGER.error(f"Streamlink failed: {error}")
        await self.listener.on_download_error(error[:4000])
