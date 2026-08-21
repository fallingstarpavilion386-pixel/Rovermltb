# This file is a part of Rovermltb (github.com/YOUR_USERNAME/Rovermltb)

from re import compile as re_compile
from secrets import token_hex
from time import strftime

from bot import LOGGER, task_dict, task_dict_lock
from bot.core.config_manager import Config
from bot.helper.ext_utils.task_manager import (
    check_running_tasks,
    stop_duplicate_check,
    limit_checker,
)
from bot.helper.listeners.streamlink_listener import StreamlinkListener
from bot.helper.mirror_leech_utils.status_utils.streamlink_status import StreamlinkStatus
from bot.helper.mirror_leech_utils.status_utils.queue_status import QueueStatus
from bot.helper.telegram_helper.message_utils import send_status_message

_UNSAFE_NAME_CHARS = re_compile(r'[/\\\x00:*?"<>|]')


def _sanitise_name(name):
    if not name:
        return token_hex(5)
    cleaned = _UNSAFE_NAME_CHARS.sub("_", str(name)).strip()
    cleaned = cleaned.lstrip(".").rstrip(". ")
    return cleaned or token_hex(5)


async def add_streamlink_download(listener, path):
    if not Config.STREAMLINK_EXECUTABLE:
        await listener.on_download_error(
            "Streamlink is not configured. Set STREAMLINK_EXECUTABLE in bot settings."
        )
        return

    if not listener.name:
        listener.name = f"stream_{strftime('%Y%m%d_%H%M%S')}"
    listener.name = _sanitise_name(listener.name)
    if not listener.name.lower().endswith((".ts", ".mp4", ".mkv")):
        listener.name = f"{listener.name}.ts"

    msg, button = await stop_duplicate_check(listener)
    if msg:
        await listener.on_download_error(msg, button)
        return

    if limit_exceeded := await limit_checker(listener):
        await listener.on_download_error(limit_exceeded, is_limit=True)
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
            return

    out_path = f"{path}/{listener.name}"
    quality = getattr(listener, "stream_quality", None)
    streamlink_helper = StreamlinkListener(listener, listener.link, out_path, quality)

    async with task_dict_lock:
        task_dict[listener.mid] = StreamlinkStatus(listener, streamlink_helper, gid)

    if add_to_queue:
        LOGGER.info(f"Start Queued Stream Capture: {listener.name}")
    else:
        LOGGER.info(f"Capturing stream with Streamlink: {listener.name}")
        await listener.on_download_start()
        if listener.multi <= 1:
            await send_status_message(listener.message)

    await streamlink_helper.download()
