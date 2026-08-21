# This file is a part of Rovermltb (github.com/YOUR_USERNAME/Rovermltb)

from httpx import AsyncClient, RequestError

from bot import LOGGER
from bot.core.config_manager import Config


class PyloadClientError(Exception):
    pass


class PyloadClient:
    """Thin async client for pyLoad's JSON REST API
    (https://docs.pyload.net/api). Logs in once per call site and reuses
    the resulting session cookie for the duration of that call."""

    def __init__(self):
        self._base = Config.PYLOAD_API_URL.rstrip("/")

    async def _login(self, client):
        try:
            resp = await client.post(
                f"{self._base}/api/login",
                data={
                    "username": Config.PYLOAD_USERNAME,
                    "password": Config.PYLOAD_PASSWORD,
                },
                timeout=30,
            )
        except RequestError as e:
            raise PyloadClientError(f"Could not reach pyLoad at {self._base}: {e}") from e
        if resp.status_code != 200 or resp.text.strip().lower() in ("false", ""):
            raise PyloadClientError(
                "pyLoad login failed. Check PYLOAD_API_URL/PYLOAD_USERNAME/PYLOAD_PASSWORD."
            )

    async def _call(self, client, method, **params):
        try:
            resp = await client.post(f"{self._base}/api/{method}", data=params, timeout=60)
        except RequestError as e:
            raise PyloadClientError(f"pyLoad API call '{method}' failed: {e}") from e
        if resp.status_code == 403:
            raise PyloadClientError("pyLoad session expired or unauthorized.")
        if resp.status_code != 200:
            raise PyloadClientError(
                f"pyLoad API call '{method}' returned HTTP {resp.status_code}"
            )
        try:
            return resp.json()
        except Exception as e:
            raise PyloadClientError(f"pyLoad API call '{method}' returned invalid JSON: {e}") from e

    async def add_package(self, name, links):
        if not self._base:
            raise PyloadClientError("PYLOAD_API_URL is not configured.")
        async with AsyncClient() as client:
            await self._login(client)
            pid = await self._call(
                client, "addPackage", name=f'"{name}"', links=str(links)
            )
            return pid

    async def get_package_info(self, pid):
        async with AsyncClient() as client:
            await self._login(client)
            return await self._call(client, "getPackageInfo", pid=str(pid))

    async def get_file_info(self, fid):
        async with AsyncClient() as client:
            await self._login(client)
            return await self._call(client, "getFileInfo", fid=str(fid))

    async def delete_finished(self):
        async with AsyncClient() as client:
            await self._login(client)
            try:
                await self._call(client, "deleteFinished")
            except PyloadClientError as e:
                LOGGER.warning(f"pyLoad deleteFinished cleanup failed: {e}")

    async def delete_package(self, pid):
        async with AsyncClient() as client:
            await self._login(client)
            try:
                await self._call(client, "deletePackages", pids=f"[{pid}]")
            except PyloadClientError as e:
                LOGGER.warning(f"pyLoad deletePackages cleanup failed: {e}")
