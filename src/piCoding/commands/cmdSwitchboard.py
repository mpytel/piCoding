import sys
import traceback
import os
import importlib

from argparse import Namespace
from ..defs.logIt import printIt, label, cStr, color
from .commands import Commands
from .cmdOptSwitchboard import cmdOptSwitchboard
from ..classes.argParse import ArgParse
from ..classes.optSwitches import toggleCmdSwitchOption
from .switchFlags import SWITCH_HANDLERS

cmdObj = Commands()
commands = cmdObj.commands
# Handle both old and new global switch structure
if hasattr(cmdObj, "switchFlags") and "switchFlags" in cmdObj.switchFlags:
    switchFlags = cmdObj.switchFlags["switchFlags"]
else:
    # Try new structure or fallback to empty
    switchFlags = cmdObj.switchFlags.get("option_switches", {})


def printCommandHelp(cmdName: str):
    """Print help for a specific command"""
    if cmdName not in commands:
        printIt(f"Command '{cmdName}' not found", label.ERROR)
        return

    cmdInfo = commands[cmdName]

    # Print command description
    description = cmdInfo.get("description", "No description available")
    printIt(f"\n{cStr(cmdName, color.YELLOW)}: {description}\n", label.INFO)

    # Build usage line
    usage_parts = [f"piCoding {cmdName}"]

    # Add arguments
    args = []
    # Handle new structure with "arguments" or old structure with direct key-value pairs
    if "arguments" in cmdInfo:
        # New structure - get arguments from the "arguments" section
        for key, value in cmdInfo["arguments"].items():
            if isinstance(value, str):
                args.append(f"<{key}>")
    else:
        # Old structure - get arguments from direct key-value pairs
        for key, value in cmdInfo.items():
            if key not in [
                "description",
                "switchFlags",
                "option_switches",
                "option_strings",
            ] and isinstance(value, str):
                args.append(f"<{key}>")

    if args:
        usage_parts.extend(args)

    # Add option flags - handle both old and new structure
    flag_parts = []

    # Check new structure first
    option_switches = cmdInfo.get("option_switches", {})
    option_strings = cmdInfo.get("option_strings", {})

    # Add boolean switches
    for flagName in option_switches.keys():
        flag_parts.append(f"[+{flagName}|-{flagName}]")

    # Add string options
    for flagName in option_strings.keys():
        flag_parts.append(f"[--{flagName} <value>]")

    # Fallback to old structure if no new structure found
    if not option_switches and not option_strings:
        switchFlags = cmdInfo.get("switchFlags", {})
        if switchFlags:
            for flagName, flagInfo in switchFlags.items():
                if flagInfo.get("type") == "bool":
                    flag_parts.append(f"[+{flagName}|-{flagName}]")
                elif flagInfo.get("type") == "str":
                    flag_parts.append(f"[--{flagName} <value>]")

    usage_parts.extend(flag_parts)

    # Print usage
    usage = " ".join(usage_parts)
    printIt(f"{cStr('Usage:', color.CYAN)} {usage}\n", label.INFO)

    # Print arguments section
    if args:
        printIt(f"{cStr('Arguments:', color.CYAN)}", label.INFO)
        # Handle new structure with "arguments" or old structure
        if "arguments" in cmdInfo:
            # New structure - get arguments from the "arguments" section
            for key, value in cmdInfo["arguments"].items():
                if isinstance(value, str):
                    printIt(f"  {cStr(f'<{key}>', color.WHITE)}  {value}", label.INFO)
        else:
            # Old structure - get arguments from direct key-value pairs
            for key, value in cmdInfo.items():
                if key not in [
                    "description",
                    "switchFlags",
                    "option_switches",
                    "option_strings",
                ] and isinstance(value, str):
                    printIt(f"  {cStr(f'<{key}>', color.WHITE)}  {value}", label.INFO)
        print()  # Extra line

    # Print option flags section - handle both old and new structure
    has_options = bool(
        option_switches
        or option_strings
        or (not option_switches and not option_strings and cmdInfo.get("switchFlags", {}))
    )

    if has_options:
        printIt(f"{cStr('Option Flags:', color.CYAN)}", label.INFO)

        # Handle new structure first
        # Boolean switches
        for flagName, flagDesc in option_switches.items():
            printIt(
                f"  {cStr(f'+{flagName}', color.GREEN)}   Enable: {flagDesc}",
                label.INFO,
            )
            printIt(
                f"  {cStr(f'-{flagName}', color.RED)}   Disable: {flagDesc}",
                label.INFO,
            )

        # String options
        for flagName, flagDesc in option_strings.items():
            printIt(
                f"  {cStr(f'--{flagName}', color.YELLOW)} <value>  {flagDesc}",
                label.INFO,
            )

        print()  # Extra line

    # Print examples if the command has flags
    if has_options:
        printIt(f"{cStr('Examples:', color.CYAN)}", label.INFO)
        example_parts = [f"piCoding {cmdName}"]
        if args:
            example_parts.append("arg1")

        # Show flag examples - handle both old and new structure
        bool_flags = list(option_switches.keys()) if option_switches else []
        str_flags = list(option_strings.keys()) if option_strings else []

        # Fallback to old structure
        if not bool_flags and not str_flags:
            switchFlags = cmdInfo.get("switchFlags", {})
            bool_flags = [name for name, info in switchFlags.items() if info.get("type") == "bool"]
            str_flags = [name for name, info in switchFlags.items() if info.get("type") == "str"]

        if str_flags:
            example_parts.append(f"--{str_flags[0]} value")
        if bool_flags:
            example_parts.append(f"+{bool_flags[0]}")

        printIt(f"  {' '.join(example_parts)}", label.INFO)

        if bool_flags:
            printIt(
                f"  piCoding {cmdName} -{bool_flags[0]}  # Disable {bool_flags[0]} flag",
                label.INFO,
            )


def cmdSwitchboard(argParse: ArgParse):
    global commands
    theCmd = "notSet"
    flag_toggle_occurred = False  # Track if a flag toggle happened
    try:
        print("sys.argv", sys.argv)
        chk4Pi = os.path.basename(sys.argv[0])
        if chk4Pi == "piCoding" or len(sys.argv) > 1:
            # Handle direct help flags like 'piCoding -s' by dispatching to switch handlers
            if len(sys.argv) == 2 and sys.argv[1] in SWITCH_HANDLERS.keys():
                # Try to dispatch to a handler defined in src/piCoding/commands/switchFlags.py
                try:
                    from .switchFlags import get_switch_handlers

                    handlers = get_switch_handlers()
                    # map both '-s' and '--splash' to the 's' handler
                    handler = handlers.get(sys.argv[1])
                    if handler:
                        try:
                            rc = handler(
                                args=None,
                                cmd_options=getattr(argParse, "cmd_options", {}),
                            )
                            # if handler returns an int exit code, use it
                            if isinstance(rc, int):
                                exit(rc)
                            else:
                                exit(0)
                        except Exception as e:
                            printIt(f"Error running switch handler -s: {e}", label.ERROR)
                            exit(1)
                except Exception:
                    # On any import error or missing handler, fall back to old splash behavior
                    ascii_art02 = r"""
                     _   ____                     _        
   ___ _ __ ___   __| | |___ \   _ __   __ _  ___| | _____ 
  / __| '_ ` _ \ / _` |   __) | | '_ \ / _` |/ __| |/ / __|
 | (__| | | | | | (_| |  / __/  | |_) | (_| | (__|   <\__ \
  \___|_| |_| |_|\__,_| |_____| | .__/ \__,_|\___|_|\_\___/
                                |_|                        """
                    print(ascii_art02)
                    exit(0)

            # Handle direct help flags like 'piCoding -h'
            if len(sys.argv) == 2 and sys.argv[1] in ["-h", "--help"]:
                printIt("Global Help:", label.INFO)
                argParse.parser.print_help()
                exit(0)

            if len(sys.argv) > 2:
                # Handle command-specific help: piCoding command -h or piCoding command --help
                if sys.argv[2] in ["-h", "--help"]:
                    cmdName = sys.argv[1]
                    printCommandHelp(cmdName)
                    exit(0)

                # Check for flag toggle operations anywhere in the arguments
                cmdName = sys.argv[1]
                for i in range(2, len(sys.argv)):
                    arg = sys.argv[i]
                    if arg[0] in "-+?" and not arg.startswith("--") and len(arg) > 1:
                        flagName = arg[1:]

                        # Check if it's a global swtc flag first
                        if flagName in switchFlags.keys():
                            cmdOptSwitchboard(arg, switchFlags)

                        # Check if it's a command-specific flag
                        if cmdName in commands:
                            cmd_info = commands[cmdName]

                            # Check new structure first
                            option_switches = cmd_info.get("option_switches", {})
                            if flagName in option_switches:
                                # This is a command-specific boolean flag in new structure
                                setValue = arg[0] == "+"
                                toggleCmdSwitchOption(cmdName, flagName, setValue)
                                flag_toggle_occurred = True
                            # Fallback to old structure
                            elif "switchFlags" in cmd_info:
                                cmdswitchFlags = cmd_info["switchFlags"]
                                if flagName in cmdswitchFlags and cmdswitchFlags[flagName].get("type") == "bool":
                                    # This is a command-specific boolean flag in old structure
                                    setValue = arg[0] == "+"
                                    toggleCmdSwitchOption(cmdName, flagName, setValue)
                                    flag_toggle_occurred = True

                # Handle old logic for backward compatibility only if flag toggle didn't occur above
                if not flag_toggle_occurred:
                    swtcFlagChk = sys.argv[2]
                    # Only handle single hyphen options here, let double hyphen pass through
                    if len(sys.argv) == 3 and swtcFlagChk[0] in "-+?" and not swtcFlagChk.startswith("--"):
                        flagName = swtcFlagChk[1:]

                        # Check if it's a global swtc flag first
                        if flagName in switchFlags.keys():
                            cmdOptSwitchboard(swtcFlagChk, switchFlags)
                            exit()

                        # Check if it's a command-specific flag
                        cmdName = sys.argv[1]
                        if cmdName in commands:
                            cmd_info = commands[cmdName]

                            # Check new structure first
                            option_switches = cmd_info.get("option_switches", {})
                            if flagName in option_switches:
                                # This is a command-specific boolean flag in new structure
                                setValue = swtcFlagChk[0] == "+"
                                toggleCmdSwitchOption(cmdName, flagName, setValue)
                                flag_toggle_occurred = True
                                # Don't exit here - let the command execute with the new flag setting
                            # Fallback to old structure
                            elif "switchFlags" in cmd_info:
                                cmdswitchFlags = cmd_info["switchFlags"]
                                if flagName in cmdswitchFlags and cmdswitchFlags[flagName].get("type") == "bool":
                                    # This is a command-specific boolean flag in old structure
                                    setValue = swtcFlagChk[0] == "+"
                                    toggleCmdSwitchOption(cmdName, flagName, setValue)
                                    flag_toggle_occurred = True
                                    # Don't exit here - let the command execute with the new flag setting

                        # Not a recognized flag
                        if not flag_toggle_occurred:
                            if swtcFlagChk not in ["-h", "--help"]:
                                printIt(f"{swtcFlagChk} not defined", label.WARN)
                            else:
                                argParse.parser.print_help()
                            exit()

            args: Namespace = argParse.args
            theCmd = args.commands[0]
            if theCmd in commands.keys():
                # Save command-specific swtc flags before executing command
                # Skip if a flag toggle already occurred to avoid overwriting the toggle
                if hasattr(argParse, "cmd_options") and argParse.cmd_options and not flag_toggle_occurred:
                    cmdswitchFlags = commands[theCmd].get("switchFlags", {})
                    if cmdswitchFlags:
                        printIt(
                            f"Saving command-specific switch flags for {theCmd}",
                            label.INFO,
                        )
                        redFixStr = cStr("FIX", color.RED)
                        printIt(
                            f"{redFixStr} saveCmdswitchFlags(theCmd, argParse.cmd_options, cmdswitchFlags)",
                            label.DEBUG,
                        )
                        # saveCmdswitchFlags(theCmd, argParse.cmd_options, cmdswitchFlags)

                # Dynamic import using importlib instead of exec

                # We assume this module is in the same package as the command modules
                # The package argument is required for relative imports (starting with .)
                # If __package__ is not set (e.g. running as script), we might need a fallback,
                # but in this architecture it should be imported as part of the package.
                module = importlib.import_module(f".{theCmd}", package=__package__)
                command_func = getattr(module, theCmd)
                command_func(argParse)
            else:
                theArgs = args.arguments
                argIndex = 0
                while argIndex < len(theArgs):
                    anArg = theArgs[argIndex]
                    printIt(f"argument {str(argIndex).zfill(2)}: {anArg}", label.INFO)
                    argIndex += 1
                if len(theArgs) == 0:
                    printIt(f"no argument(s) entered for {theCmd}", label.INFO)
        else:
            argParse.parser.print_help()
    except Exception as e:
        tb_str = "".join(traceback.format_exception(None, e, e.__traceback__))
        printIt(f"{theCmd}\n{tb_str}", label.ERROR)
        exit()
