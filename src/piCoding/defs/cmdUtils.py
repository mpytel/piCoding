# Utilities for command template generation and writing
import os
import sys
import importlib
from pathlib import Path
from string import Template
from json import dumps
from ..defs.logIt import printIt, label


def template_exists(template_name: str) -> bool:
    """
    Check if a template exists in the `commands/templates` directory adjacent to this package.
    """
    # argDefTemplate is internal only, not available for user selection
    if template_name == "argDefTemplate":
        return False

    template_dir = os.path.join(os.path.dirname(__file__), "..", "commands", "templates")
    template_dir = os.path.normpath(os.path.abspath(template_dir))
    template_file = os.path.join(template_dir, f"{template_name}.py")
    return os.path.isfile(template_file)


def cmdCodeBlock(
    theArgs: dict,
    newCommandCMDJson: dict,
    template_name: str = "simple",
    package_dir: str | None = None,
) -> str:
    """
    Construct the source code for a command using the requested template.
    - theArgs: dict of arguments/descriptions (includes _option_details)
    - newCommandCMDJson: command entry for commands.json (used to populate commandJsonDict)
    - template_name: name of template module in commands.templates
    - package_dir: optional package directory root path (Path(__file__).parent.parent) can be used to discover package name;
                   if omitted we attempt to infer packName from current runtime.
    """
    # Determine packName (top-level package name containing commands)
    packName = None
    try:
        if package_dir:
            p = Path(package_dir).resolve()
            if (p / "commands").exists():
                packName = p.name
        else:
            this_path = Path(__file__).resolve()
            for ancestor in this_path.parents:
                if (ancestor / "commands").exists():
                    packName = ancestor.name
                    break
    except Exception:
        packName = None

    if not packName:
        packName = os.path.basename(sys.argv[0]) or "piCoding"

    # Try to import the template module from the package
    argCmdDefTemplate = None
    argDefTemplate = None
    try:
        template_module = importlib.import_module(f"{packName}.commands.templates.{template_name}")
        template_var_names = {
            "argCmdDef": "cmdDefTemplate",
            "simple": "simpleTemplate",
            "asyncDef": "asyncDefTemplate",
            "classCall": "classCallTemplate",
        }
        template_var_name = template_var_names.get(template_name, f"{template_name}Template")
        argCmdDefTemplate = getattr(template_module, template_var_name)
        # argDefTemplate is optional but used by argCmdDef templates
        argDef = importlib.import_module(f"{packName}.commands.templates.argDefTemplate")
        argDefTemplate = getattr(argDef, "argDefTemplate", None)
    except Exception as e:
        printIt(
            f"Could not import template '{template_name}': {e}, using fallback argCmdDef",
            label.WARN,
        )
        try:
            from ..commands.templates.argCmdDef import (
                cmdDefTemplate as argCmdDefTemplate,
            )
            from ..commands.templates.argDefTemplate import (
                argDefTemplate as argDefTemplate,
            )
        except Exception:
            argCmdDefTemplate = None
            argDefTemplate = None

    # Build the commandJsonDict string for embedding in the generated file
    cmdName = list(theArgs.keys())[0]
    cmdCodeBlockJsonDict = {cmdName: newCommandCMDJson}
    commandJsonDictStr = "commandJsonDict = " + dumps(cmdCodeBlockJsonDict, indent=2)

    # Ensure we include argument descriptions (skipping _option_details)
    for argName in theArgs.keys():
        if argName != "_option_details":
            cmdCodeBlockJsonDict[argName] = theArgs[argName]

    # Use argCmdDefTemplate as the canonical code generator
    if argCmdDefTemplate is None:
        # Minimal fallback: generate a stub
        header = f"# Generated command for {cmdName}\n\n{commandJsonDictStr}\n\n"
        for argName in theArgs.keys():
            if argName != "_option_details":
                header += f"def {argName}():\n    pass\n\n"
        return header

    rtnStr = argCmdDefTemplate.substitute(packName=packName, defName=cmdName, commandJsonDict=commandJsonDictStr)

    # Append argument function definitions if template supports argDefTemplate
    argIndex = 1
    argNames = list(theArgs.keys())
    while argIndex < len(argNames):
        argName = argNames[argIndex]
        if argName != "_option_details" and argDefTemplate is not None:
            rtnStr += argDefTemplate.substitute(argName=argName, defName=cmdName, packName=packName)
        argIndex += 1

    return rtnStr


def writeCodeFile(
    theArgs: dict,
    newCommandCMDJson: dict,
    template_name: str = "simple",
    target_dir: str | None = None,
) -> str:
    """
    Write the generated command source file to disk.
    - theArgs: dict of argument descriptions (keys include command name)
    - newCommandCMDJson: commands.json dict for this command
    - template_name: which template to use
    - target_dir: directory where command .py file should be written (defaults to package commands dir)
    Returns label constant (label.SAVED or label.EXISTS) to match project helpers.
    """
    # Determine target directory (commands directory in this package)
    if target_dir:
        fileDir = target_dir
    else:
        # default: same directory as this module's sibling 'commands'
        fileDir = os.path.join(os.path.dirname(__file__), "..", "commands")
        fileDir = os.path.normpath(os.path.abspath(fileDir))

    os.makedirs(fileDir, exist_ok=True)
    fileName = os.path.join(fileDir, f"{list(theArgs.keys())[0]}.py")
    if os.path.isfile(fileName):
        return label.EXISTS

    ourStr = cmdCodeBlock(
        theArgs,
        newCommandCMDJson,
        template_name,
        package_dir=os.path.dirname(os.path.dirname(__file__)),
    )
    with open(fileName, "w", encoding="utf-8") as fw:
        fw.write(ourStr)
    return label.SAVED
