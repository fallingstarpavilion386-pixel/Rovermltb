# This file is a part of Rovermltb (github.com/YOUR_USERNAME/Rovermltb)

from re import compile as re_compile
from secrets import token_hex

from bot import LOGGER, task_dict, task_dict_lock
from bot.core.config_manager import Config
from bot.core.pyload_client import PyloadClient, PyloadClientError
from bot.helper.ext_utils.task_manager import (
    check_running_tasks,
    stop_duplicate_check,
    limit_checker,
)
from bot.helper.listeners.pyload_listener import PyloadListener
from bot.helper.mirror_leech_utils.status_utils.pyload_status import PyloadStatus
from bot.helper.mirror_leech_utils.status_utils.queue_status import QueueStatus
from bot.helper.telegram_helper.message_utils import send_status_message

_UNSAFE_NAME_CHARS = re_compile(r'[/\\\x00:*?"<>|]')


def _sanitise_name(name):
    if not name:
        return token_hex(5)
    cleaned = _UNSAFE_NAME_CHARS.sub("_", str(name)).strip()
    cleaned = cleaned.lstrip(".").rstrip(". ")
    return cleaned or token_hex(5)


async def add_pyload_download(listener, path):
    if not Config.PYLOAD_API_URL:
        await listener.on_download_error(
            "pyLoad is not configured. Set PYLOAD_API_URL in bot settings."
        )
        return

    if not listener.name:
        listener.name = _sanitise_name(listener.link.rstrip("/").split("/")[-1] or "pyload_download")
    else:
        listener.name = _sanitise_name(listener.name)

    msg, button = await stop_duplicate_check(listener)
    if msg:
        await listener.on_download_error(msg, button)
        return

    if limit_exceeded := await limit_checker(listener):
        await listener.on_download_error(limit_exceeded, is_limit=True)
        return

    client = PyloadClient()
    try:
        pid = await client.add_package(listener.name, [listener.link])
    except PyloadClientError as e:
        await listener.on_download_error(f"pyLoad: {e}")
        return

    if pid is None or (isinstance(pid, bool) and pid is False):
        await listener.on_download_error("pyLoad rejected the link (addPackage failed)")
        return

    gid = token_hex(5)
    add_to_queue, event = await check_running_tasks(listener)
    if add_to_queue:
        LOGGER.info(f"Added to Queue/Download: {listener.name}")
        async with task_dict_lock:
            task_dict[listener.mid] = QueueStatus(listener, gid, "dl")
        await listener.on_download_start()
        if listener.multi <= 1:
            await send_status_message(listener.message)
        await event.wait()
        if listener.is_cancelled:
            await client.delete_package(pid)
            return

    pyload_helper = PyloadListener(listener, path, pid)

    async with task_dict_lock:
        task_dict[listener.mid] = PyloadStatus(listener, pyload_helper, gid)

    if add_to_queue:
        LOGGER.info(f"Start Queued Download from pyLoad: {listener.name}")
    else:
        LOGGER.info(f"Download with pyLoad: {listener.name}")
        await listener.on_download_start()
        if listener.multi <= 1:
            await send_status_message(listener.message)

    await pyload_helper.download()
