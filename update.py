from logging import (
    FileHandler,
    StreamHandler,
    INFO,
    basicConfig,
    info as log_info,
    getLogger,
    ERROR,
)
from os import path, remove

getLogger("pymongo").setLevel(ERROR)

if path.exists("log.txt"):
    with open("log.txt", "r+") as f:
        f.truncate(0)

if path.exists("rlog.txt"):
    remove("rlog.txt")

basicConfig(
    format="[%(asctime)s] [%(levelname)s] - %(message)s",
    datefmt="%d-%b-%y %I:%M:%S %p",
    handlers=[FileHandler("log.txt"), StreamHandler()],
    level=INFO,
)

# Rovermltb no longer self-updates from any remote git repository, and no
# longer auto-upgrades its own Python dependencies on startup. This file is
# intentionally a no-op now — update Rovermltb by pulling your own changes
# and rebuilding the Docker image yourself.
log_info("Startup check complete. Auto-update and auto-package-upgrade are disabled in Rovermltb.")
