"""Handlers for global switch flags defined in `commands.json`.

Each switch-flag (like `-s`) can be handled by a function in this module.
Add real behaviour here. This file contains placeholder handlers so that
when `piCoding -s` is invoked the corresponding handler can be called.

The module exposes `SWITCH_HANDLERS` mapping from single-letter flag
to a callable: `{'s': handle_s, ...}`.
"""

from typing import Any, Dict, Optional
from piCoding.defs.logIt import cStr, color
from random import randint

commandJsonDict = {"switchFlags": {"s": "show splash"}}


def handle_s(args: Optional[Any] = None, cmd_options: Optional[Dict[str, Any]] = None) -> int:
    """
    Handle direct help flags 'piCoding -s' by dispatching to switch handlers
    """
    colorList = [
        color.GREEN,
        color.YELLOW,
        color.BLUE,
        color.CYAN,
        color.MAGENTA,
        color.RED,
        color.WHITE,
    ]
    ascii_art02 = r"""
                    _   ____                     _        
  ___ _ __ ___   __| | |___ \   _ __   __ _  ___| | _____ 
 / __| '_ ` _ \ / _` |   __) | | '_ \ / _` |/ __| |/ / __|
| (__| | | | | | (_| |  / __/  | |_) | (_| | (__|   <\__ \
 \___|_| |_| |_|\__,_| |_____| | .__/ \__,_|\___|_|\_\___/
                               |_|                        """

    for i in range(len(colorList) - 1):
        print(cStr(ascii_art02, colorList[i % len(colorList)]))
        random_color_index = randint(0, len(colorList) - 1)
        random_color = colorList[random_color_index]
        # For now, just use the first color
        print(cStr(ascii_art02, random_color))
    return 0


# Mapping from flag letter to handler function. The command runner can import
# this and dispatch when a global switch flag is present (e.g., '-s').
SWITCH_HANDLERS: Dict[str, Any] = {
    "-s": handle_s,
}


def get_switch_handlers() -> Dict[str, Any]:
    """Return the mapping of switch handlers.

    Helper accessor to avoid importing module-level names directly.
    """
    return SWITCH_HANDLERS
