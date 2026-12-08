from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any


def is_lightworker_stdio(entry: Any) -> bool:
    """Recognize a direct LightWorker entry point in a user-owned MCP configuration."""
    if not isinstance(entry, dict):
        return False
    if any(key in entry for key in ("url", "serverUrl", "server_url", "httpUrl")):
        return False
    if entry.get("type", "stdio") != "stdio" or entry.get("transport", "stdio") != "stdio":
        return False
    command, args = entry.get("command", ""), entry.get("args", [])
    if not isinstance(command, str) or not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
        return False
    executable = os.path.normcase(Path(command).name).removesuffix(".exe")
    if executable != "lightworker":
        if command != sys.executable and not re.fullmatch(r"pythonw?(?:\d+(?:\.\d+)*)?|py", executable):
            return False
        # Only consume interpreter options before the module, never arguments to another program.
        if args[:2] == ["-X", "utf8"]:
            args = args[2:]
        if args[:2] != ["-m", "lightworker"]:
            return False
        args = args[2:]
    while args:
        option, equals, value = args[0].partition("=")
        if option not in {"--home", "--config"}:
            break
        if equals:
            if not value:
                return False
            args = args[1:]
        else:
            if len(args) < 2 or not args[1] or args[1].startswith("-"):
                return False
            args = args[2:]
    return args in (["mcp"], ["mcp", "--lite"])
