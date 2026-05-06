import os, copy, json, re, shutil
from ..defs.logIt import printIt, label
from ..defs.utilities import safe_input
from ..defs.validation import (
    validate_argument_name,
    check_command_uses_argcmddef_template,
)
from ..classes.argParse import ArgParse
from ..classes.optSwitches import saveCmdSwitchOptions
from ..classes.CommandManager import command_manager
from .commands import Commands
from .templates.argCmdDef import cmdDefTemplate
from .templates.argDefTemplate import argDefTemplate
from ..defs.cmdUtils import template_exists, cmdCodeBlock, writeCodeFile
import readline

commandJsonDict = {
    "modCmd": {
        "description": "Modify a command or argument descriptions, or add another argument for command. The cmdName.py file will not be modified.",
        "option_switches": {},
        "option_strings": {},
        "arguments": {
            "cmdName": "Name of command being modified",
            "argName": "(argName...) Optional names of argument(s) to modify.",
        },
    }
}

readline.parse_and_bind("tab: compleat")
readline.parse_and_bind("set editing-mode vi")


cmdObj = Commands()
commands = cmdObj.commands


def modCmd(argParse: ArgParse):
    args = argParse.args
    cmdObj = Commands()
    argsDict = args.arguments

    if len(argsDict) == 0:
        printIt("Command name required", label.ERROR)
        return

    modCmdName = args.arguments[0]
    if modCmdName in cmdObj.commands.keys():
        # Extract --template / --templates if provided so it's not treated as a command option
        template_name = None
        if hasattr(argParse, "cmd_options") and argParse.cmd_options:
            tv = argParse.cmd_options.get("template")
            if tv and tv is not True and tv != "__STRING_OPTION__":
                template_name = tv
            # Remove template-related entries so they are not added as command options
            if "template" in argParse.cmd_options:
                try:
                    del argParse.cmd_options["template"]
                except Exception:
                    pass
            if "templates" in argParse.cmd_options:
                try:
                    del argParse.cmd_options["templates"]
                except Exception:
                    pass

        # Combine regular arguments with option values from cmd_options
        combined_args = list(args.arguments)

        # Add option values to arguments for processing
        if hasattr(argParse, "cmd_options") and argParse.cmd_options:
            for option_name, option_value in argParse.cmd_options.items():
                if isinstance(option_value, bool):
                    # Boolean option (single hyphen) - add regardless of value for option definition
                    combined_args.append(f"-{option_name}")
                elif option_value == "__STRING_OPTION__" or not isinstance(option_value, bool):
                    # String option (double hyphen) - either has a value or is marked as string option
                    combined_args.append(f"--{option_name}")

        # Check if command uses argCmdDef template for validation
        uses_argcmddef = check_command_uses_argcmddef_template(modCmdName)
        theArgs, tracking = verifyArgsWithDiscriptions(cmdObj, combined_args, uses_argcmddef)
        # Check if there are actual modifications (excluding _option_details)
        actual_modifications = {k: v for k, v in theArgs.items() if k != "_option_details"}
        if len(actual_modifications) > 0 or (theArgs.get("_option_details") and len(theArgs["_option_details"]) > 0):
            # updateCMDJson(cmdObj, modCmdName, theArgs)
            command_manager.update_command_json(cmdObj, theArgs, cmd_name=modCmdName, mode="modify")

            # If a template was requested, regenerate the full command source using that template.
            template_regenerated = False
            if template_name:
                if not template_exists(template_name):
                    printIt(
                        f"ERROR: Template '{template_name}' not found. Skipping code regeneration.",
                        label.ERROR,
                    )
                else:
                    try:
                        # Get up-to-date command JSON for the command
                        newCommandCMDJson = command_manager.get_command_data(modCmdName)

                        # Prepare file paths
                        fileDir = os.path.dirname(__file__)
                        target_file = os.path.join(fileDir, f"{modCmdName}.py")

                        # Backup existing file if present
                        if os.path.isfile(target_file):
                            bak = f"{target_file}.bak"
                            try:
                                os.replace(target_file, bak)
                                printIt(
                                    f"Backed up {os.path.basename(target_file)} -> {os.path.basename(bak)}",
                                    label.INFO,
                                )
                            except Exception:
                                try:
                                    shutil.copy2(target_file, bak)
                                    printIt(
                                        f"Copied backup {os.path.basename(target_file)} -> {os.path.basename(bak)}",
                                        label.INFO,
                                    )
                                except Exception as e:
                                    printIt(
                                        f"Warning: could not make backup of existing file: {e}",
                                        label.WARN,
                                    )

                        # Generate and write new source using centralized helper
                        new_src = cmdCodeBlock(
                            theArgs,
                            newCommandCMDJson,
                            template_name,
                            package_dir=os.path.dirname(os.path.dirname(__file__)),
                        )
                        with open(target_file, "w", encoding="utf-8") as fw:
                            fw.write(new_src)
                        printIt(
                            f"Rewrote {os.path.basename(target_file)} using '{template_name}' template",
                            label.ModCmd,
                        )
                        template_regenerated = True
                    except Exception as e:
                        printIt(
                            f"Error regenerating source file with template '{template_name}': {e}",
                            label.ERROR,
                        )

            # If command uses argCmdDef template, add new argument functions to the .py file
            if uses_argcmddef and not template_regenerated:
                add_new_argument_functions(modCmdName, theArgs, tracking)

            # Save new option details to .piCodingrc if any were added
            option_details = theArgs.get("_option_details", {})
            if option_details:
                # Extract options for the command being modified
                new_cmd_options = {}

                for option_name, option_def in option_details.items():
                    option_type = option_def.get("type", "str")
                    if option_type == "bool":
                        # Boolean option - save with default value False
                        new_cmd_options[option_name] = False
                    elif option_type == "str":
                        # String option - save with empty string default
                        new_cmd_options[option_name] = ""

                # Save the options to .piCodingrc using the saveCmdSwitchOptions function
                if new_cmd_options:
                    saveCmdSwitchOptions(modCmdName, new_cmd_options, option_details)

            # Print detailed modification results
            print_modification_results(modCmdName, tracking)
        else:
            # Check if anything was requested but all rejected
            if len(tracking["requested"]) > 0:
                if len(tracking["rejected"]) == len(tracking["requested"]):
                    printIt(
                        f'All requested modifications for "{modCmdName}" were rejected.',
                        label.WARN,
                    )
                else:
                    printIt(f'"{modCmdName}" unchanged.', label.INFO)
            else:
                printIt(f'"{modCmdName}" unchanged.', label.INFO)
    else:
        printIt(f'"{modCmdName}" does not exists. use newCmd or add it.', label.INFO)


def print_modification_results(cmd_name: str, tracking: dict) -> None:
    """Print detailed results of modification operations"""
    modified = tracking.get("modified", [])
    rejected = tracking.get("rejected", [])
    requested = tracking.get("requested", [])

    if len(modified) > 0:
        if len(modified) == 1:
            printIt(f'"{cmd_name}" - modified {modified[0]}.', label.ModCmd)
        else:
            mod_list = ", ".join(modified)
            printIt(f'"{cmd_name}" - modified {mod_list}.', label.ModCmd)

    # Only show rejection summary if some items were modified (mixed results)
    if len(rejected) > 0 and len(modified) > 0:
        if len(rejected) == 1:
            printIt(f"Note: {rejected[0]} was rejected.", label.INFO)
        else:
            rej_list = ", ".join(rejected)
            printIt(f"Note: {rej_list} were rejected.", label.INFO)


def verifyArgsWithDiscriptions(cmdObj: Commands, theArgs, uses_argcmddef: bool = False) -> tuple[dict, dict]:
    rtnDict = {}
    option_details = {}
    cmdName = theArgs[0]

    # Track what was processed vs rejected
    tracking = {"modified": [], "rejected": [], "requested": []}

    # First pass: validate all arguments and separate them by type
    valid_args = []
    for argIndex in range(len(theArgs)):
        argName = theArgs[argIndex]

        # Track all requested items (skip command name)
        if argIndex > 0:
            tracking["requested"].append(argName)

            # Pre-validate regular arguments for argCmdDef template
            if not argName.startswith("-") and uses_argcmddef:
                if not validate_argument_name(argName, cmdName):
                    printIt(
                        f"Skipping invalid argument '{argName}' - cannot be used as function name",
                        label.WARN,
                    )
                    tracking["rejected"].append(f"argument {argName}")
                    continue

            valid_args.append((argIndex, argName))

    # Special case: if only command name provided, handle command description modification
    if len(theArgs) == 1:
        cmdName = theArgs[0]
        chgDisc = safe_input(f"3Replace description for {cmdName} (y/N): \n", default="N")
        if chgDisc.lower() == "y":
            theDict = safe_input(
                f"Enter help description for argument {cmdName}:\n",
                default=f"no help for {cmdName}",
            )
            rtnDict[cmdName] = theDict
            tracking["modified"].append(f"command {cmdName}")

    # Second pass: process only valid arguments with prompts
    for argIndex, argName in valid_args:
        saveDict = False

        if argName.startswith("--"):
            # Double hyphen option (stores value)
            if len(argName) <= 2:
                printIt("Missing option name after double hyphen.", label.WARN)
                exit(0)
            optionName = argName[2:]  # Remove --
            theDict = safe_input(
                f"Enter help description for option {argName} (stores value):\n",
                default=f"Value option {argName}",
            )
            option_details[optionName] = {"description": theDict, "type": "str"}
            tracking["modified"].append(f"option {argName}")
        elif argName.startswith("-"):
            # Single hyphen option (boolean option)
            if len(argName) <= 1:
                printIt("Missing option name after single hyphen.", label.WARN)
                exit(0)
            optionName = argName[1:]  # Remove -
            theDict = safe_input(
                f"Enter help description for option {argName} (true/false):\n",
                default=f"Boolean option {argName}",
            )
            option_details[optionName] = {"description": theDict, "type": "bool"}
            tracking["modified"].append(f"option {argName}")
        else:
            # Regular argument (not command description - that's handled above)
            theDict = ""
            saveDict = False

            if argName in cmdObj.commands[cmdName].keys():
                chgDisc = safe_input(f"Replace description for {argName} (y/N): \n", default="N")
                if chgDisc.lower() == "y":
                    saveDict = True
            else:  # add new arg
                saveDict = True
                newArg = True

            if saveDict:
                theDict = safe_input(
                    f"Enter help description for argument {argName}:\n",
                    default=f"no help for {argName}",
                )
                # only populate rtnDict with modified descriptions
                rtnDict[argName] = theDict
                tracking["modified"].append(f"argument {argName}")

        argIndex += 1

    # Store option details separately for later processing
    rtnDict["_option_details"] = option_details
    return rtnDict, tracking


# Delegated helpers for template generation/writing live in `..defs.cmdUtils`


def add_new_argument_functions(cmdName: str, theArgs: dict, tracking: dict) -> None:
    """Add new argument functions to the command's .py file if using argCmdDef template"""

    # Get list of newly added arguments (exclude command name, _option_details, and existing modifications)
    new_arguments = []
    modified_items = tracking.get("modified", [])

    for item in modified_items:
        if item.startswith("argument ") and not item.startswith("argument " + cmdName):
            # Extract argument name from "argument argname" format
            arg_name = item.replace("argument ", "")
            # Only add if this is a new argument (not command description modification)
            if arg_name != cmdName and arg_name in theArgs and arg_name != "_option_details":
                new_arguments.append(arg_name)

    if not new_arguments:
        return

    fileDir = os.path.dirname(__file__)
    fileName = os.path.join(fileDir, f"{cmdName}.py")

    if not os.path.isfile(fileName):
        printIt(f"Source file {fileName} not found", label.WARN)
        return

    # Read the current file content
    with open(fileName, "r") as fr:
        fileContent = fr.read()

    # Generate new function definitions using argDefTemplate
    new_functions = ""
    for argName in new_arguments:
        # Create function definition using the template
        argDescription = theArgs.get(argName, f"no help for {argName}")
        function_code = argDefTemplate.substitute(
            argName=argName, defName=cmdName, packName="piCoding"  # Use the package name
        )
        new_functions += function_code

    # Append new functions to the end of the file
    if new_functions:
        updated_content = fileContent + "\n" + new_functions

        # Write the updated content back to the file
        with open(fileName, "w") as fw:
            fw.write(updated_content)

        arg_list = ", ".join(new_arguments)
        printIt(f"Added function definitions for arguments: {arg_list}", label.INFO)
