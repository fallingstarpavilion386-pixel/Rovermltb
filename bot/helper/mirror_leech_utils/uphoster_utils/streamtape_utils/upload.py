# This file is a part of Rovermltb (github.com/YOUR_USERNAME/Rovermltb)

from io import BufferedReader
from logging import getLogger
from os import path as ospath
from os import walk as oswalk
from pathlib import Path

from aiofiles.os import path as aiopath
from aiohttp import ClientSession
from tenacity import (
    RetryError,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from bot.core.config_manager import Config
from bot.helper.ext_utils.bot_utils import SetInterval, sync_to_async

LOGGER = getLogger(__name__)


class ProgressFileReader(BufferedReader):
    def __init__(self, filename, read_callback=None):
        super().__init__(open(filename, "rb"))
        self.__read_callback = read_callback
        self.length = Path(filename).stat().st_size

    def read(self, size=None):
        size = size or (self.length - self.tell())
        if self.__read_callback:
            self.__read_callback(self.tell())
        return super().read(size)


class StreamTapeUpload:
    """Video-hosting upload backend for streamtape.com. StreamTape is a
    single-file streaming host (no real folder/container concept like
    GoFile) — for a directory, each video-type file inside is uploaded
    individually and all resulting links are combined into one message."""

    VIDEO_EXTS = (
        ".mp4", ".mkv", ".webm", ".mov", ".avi", ".flv", ".wmv", ".m4v", ".ts",
    )

    def __init__(self, listener, path):
        self.listener = listener
        self._updater = None
        self._path = path
        self._is_errored = False
        self.api_url = "https://api.streamtape.com/"
        self.__processed_bytes = 0
        self.last_uploaded = 0
        self.total_time = 0
        self.total_files = 0
        self.is_uploading = True
        self.update_interval = 3

        from bot import user_data

        user_dict = user_data.get(self.listener.user_id, {})
        self.login = user_dict.get("STREAMTAPE_LOGIN") or Config.STREAMTAPE_LOGIN
        self.key = user_dict.get("STREAMTAPE_KEY") or Config.STREAMTAPE_KEY
        self.folder_id = user_dict.get("STREAMTAPE_FOLDER_ID") or Config.STREAMTAPE_FOLDER_ID or ""

    @property
    def speed(self):
        try:
            return self.__processed_bytes / self.total_time
        except Exception:
            return 0

    @property
    def processed_bytes(self):
        return self.__processed_bytes

    def __progress_callback(self, current):
        chunk_size = current - self.last_uploaded
        self.last_uploaded = current
        self.__processed_bytes += chunk_size

    async def progress(self):
        self.total_time += self.update_interval

    async def __check_creds(self):
        if not self.login or not self.key:
            raise ValueError(
                "StreamTape login/key not configured! Please set your "
                "STREAMTAPE_LOGIN and STREAMTAPE_KEY in user settings or "
                "config.py."
            )
        async with ClientSession() as session:
            async with session.get(
                f"{self.api_url}account/info",
                params={"login": self.login, "key": self.key},
            ) as resp:
                res = await resp.json(content_type=None)
                if res.get("status") != 200:
                    raise Exception(
                        f"StreamTape credential check failed: {res.get('msg', res)}"
                    )

    async def __get_upload_url(self):
        params = {"login": self.login, "key": self.key}
        if self.folder_id:
            params["folder"] = self.folder_id
        async with ClientSession() as session:
            async with session.get(f"{self.api_url}file/ul", params=params) as resp:
                res = await resp.json(content_type=None)
                if res.get("status") != 200 or "result" not in res:
                    raise Exception(f"StreamTape API Error (file/ul): {res}")
                return res["result"]["url"]

    @retry(
        wait=wait_exponential(multiplier=2, min=4, max=8),
        stop=stop_after_attempt(3),
        retry=retry_if_exception_type(Exception),
    )
    async def __upload_single_file(self, file_path):
        upload_url = await self.__get_upload_url()
        filename = ospath.basename(file_path)

        reader = ProgressFileReader(file_path, read_callback=self.__progress_callback)
        try:
            data = {"file": reader}
            async with ClientSession() as session:
                async with session.post(upload_url, data=data) as resp:
                    res = await resp.json(content_type=None)
        finally:
            reader.close()

        if res.get("status") != 200 or not res.get("result"):
            raise Exception(f"StreamTape upload failed for {filename}: {res}")

        result = res["result"]
        file_info = result[0] if isinstance(result, list) else result
        file_id = file_info.get("id")
        if not file_id:
            raise Exception(f"StreamTape upload response missing file id: {res}")

        return f"https://streamtape.com/v/{file_id}/{filename}"

    async def upload(self):
        try:
            LOGGER.info(f"StreamTape Uploading: {self._path}")
            self._updater = SetInterval(self.update_interval, self.progress)

            await self.__check_creds()

            if self.listener.is_cancelled:
                return

            if await aiopath.isfile(self._path):
                link = await self.__upload_single_file(self._path)
                self.total_files = 1
                mime_type = "File"
            elif await aiopath.isdir(self._path):
                links = []
                for root, _dirs, files in await sync_to_async(oswalk, self._path):
                    if self.listener.is_cancelled:
                        break
                    for fn in files:
                        if not fn.lower().endswith(self.VIDEO_EXTS):
                            continue
                        fp = ospath.join(root, fn)
                        try:
                            link_ = await self.__upload_single_file(fp)
                            links.append(f"{fn}: {link_}")
                            self.total_files += 1
                        except Exception as e:
                            LOGGER.error(f"StreamTape failed for {fn}: {e}")
                if not links:
                    raise ValueError(
                        "No video files were uploaded to StreamTape "
                        "(StreamTape only accepts video content)."
                    )
                link = "\n".join(links)
                mime_type = "Multi-File"
            else:
                raise ValueError("Invalid file path!")

            if self.listener.is_cancelled:
                return

            LOGGER.info(f"Uploaded To StreamTape: {self.listener.name}")
            await self.listener.on_upload_complete(
                link, self.total_files, 0, mime_type, dir_id="",
            )

        except Exception as err:
            if isinstance(err, RetryError):
                LOGGER.info(f"Total Attempts: {err.last_attempt.attempt_number}")
                err = err.last_attempt.exception()
            err = str(err).replace(">", "").replace("<", "")
            LOGGER.error(err)
            await self.listener.on_upload_error(err)
            self._is_errored = True
        finally:
            if self._updater:
                self._updater.cancel()

    async def cancel_task(self):
        self.listener.is_cancelled = True
        if self.is_uploading:
            LOGGER.info(f"Cancelling StreamTape Upload: {self.listener.name}")
            await self.listener.on_upload_error("StreamTape upload has been cancelled!")
