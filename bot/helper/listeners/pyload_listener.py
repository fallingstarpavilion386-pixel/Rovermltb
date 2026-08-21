# This file is a part of Rovermltb (github.com/YOUR_USERNAME/Rovermltb)

from asyncio import sleep
from time import time

from aiofiles.os import makedirs, path as aiopath
from aioshutil import move

from bot import LOGGER
from bot.core.config_manager import Config
from bot.core.pyload_client import PyloadClient, PyloadClientError

# pyLoad file status codes (see https://docs.pyload.net/api)
_FINISHED = 0
_FAILED_STATUSES = {1, 8, 9}  # offline, failed, aborted


class PyloadListener:
    def __init__(self, listener, path, pid):
        self.listener = listener
        self._path = path
        self._pid = pid
        self._client = PyloadClient()
        self._proc_bytes = 0
        self._total_bytes = 0
        self._speed = 0
        self._last_bytes = 0
        self._last_time = 0.0
        self.is_cancelled = False

    @property
    def processed_bytes(self):
        return self._proc_bytes

    @property
    def speed(self):
        return self._speed

    async def cancel_task(self):
        self.is_cancelled = True
        self.listener.is_cancelled = True
        await self._client.delete_package(self._pid)
        await self.listener.on_download_error("Task cancelled by user")

    async def _poll(self):
        self._last_time = time()
        stalled_since = None
        while True:
            if self.is_cancelled or self.listener.is_cancelled:
                return "cancelled", None

            try:
                info = await self._client.get_package_info(self._pid)
            except PyloadClientError as e:
                return "error", str(e)

            if not info:
                return "error", "pyLoad package disappeared (removed manually?)"

            self._total_bytes = int(info.get("sizetotal", 0) or 0)
            links_total = int(info.get("linkstotal", 0) or 0)
            links_done = int(info.get("linksdone", 0) or 0)
            size_done = int(info.get("sizedone", 0) or 0)

            now = time()
            elapsed = now - self._last_time
            if elapsed >= 1:
                gained = size_done - self._last_bytes
                self._speed = max(0, int(gained / elapsed))
                self._last_bytes = size_done
                self._last_time = now
                stalled_since = now if gained == 0 else stalled_since
            self._proc_bytes = size_done

            fids = info.get("fids") or []
            if fids:
                statuses = []
                for fid in fids:
                    try:
                        finfo = await self._client.get_file_info(fid)
                        statuses.append(finfo.get("status"))
                    except PyloadClientError:
                        continue
                if statuses and all(s == _FINISHED for s in statuses):
                    return "done", info
                if statuses and any(s in _FAILED_STATUSES for s in statuses) and all(
                    s == _FINISHED or s in _FAILED_STATUSES for s in statuses
                ):
                    return "error", "One or more files failed/went offline in pyLoad"
            elif links_total and links_done >= links_total:
                return "done", info

            await sleep(2)

    async def download(self):
        status, info = await self._poll()

        if status == "cancelled":
            return
        if status == "error":
            LOGGER.error(f"pyLoad download failed: {info}")
            await self.listener.on_download_error(str(info)[:4000])
            return

        # status == "done": move files from pyLoad's storage into our task path
        folder = info.get("folder") or info.get("name") or ""
        root = Config.PYLOAD_DOWNLOAD_DIR.rstrip("/")
        if not root:
            await self.listener.on_download_error(
                "PYLOAD_DOWNLOAD_DIR is not configured, cannot retrieve completed files."
            )
            return

        src = f"{root}/{folder}"
        if not await aiopath.exists(src):
            await self.listener.on_download_error(
                f"Completed pyLoad folder not found on disk: {src}. "
                "Check PYLOAD_DOWNLOAD_DIR points to pyLoad's actual storage root."
            )
            return

        try:
            await makedirs(self._path, exist_ok=True)
            dest = f"{self._path}/{self.listener.name}"
            await move(src, dest)
        except Exception as e:
            LOGGER.error(f"Failed to move completed pyLoad files: {e}")
            await self.listener.on_download_error(f"Failed to move completed files: {e}")
            return
        finally:
            await self._client.delete_package(self._pid)

        await self.listener.on_download_complete()
