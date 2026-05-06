from string import Template
from textwrap import dedent

cmdDefTemplate = Template(
    dedent(
        """# Generated using argCmdDef template
from ..defs.logIt import printIt, label, cStr, color
from .commands import Commands

${commandJsonDict}

cmdObj = Commands()
commands = cmdObj.commands

def ${defName}(argParse):
    global commands
    args = argParse.args
    theCmd = args.commands[0]
    theArgNames = list(commands[theCmd].keys())
    # filter out 'description'a 'switchFlags' from argument names
    theArgNames = [arg for arg in theArgNames if arg not in ['description', 'switchFlags']]
    theArgs = args.arguments
    argIndex = 0
    nonCmdArg = True
    # printIt("Modify default behavour in src/piCoding/commands/${defName}.py", label.DEBUG)
    # delete place holder code bellow that loops though arguments provided
    # when this command is called when not needed.
    # Note: that function having a name that is entered as an argument part
    # of this code and is called using the built in exec function. while argIndex < len(theArgs):
    while argIndex < len(theArgs):
        anArg = theArgs[argIndex]
        if anArg in commands[theCmd]:
            nonCmdArg = False
            exec(f"{anArg}(argParse)")
        # process know and unknown aregument for this piCoding ${defName} command
        elif nonCmdArg:
            if argIndex+1 > len(theArgNames):
                printIt(f"unknown argument: {anArg}", label.INFO)
            else:
                printIt(f"{theArgNames[argIndex]}: {anArg}", label.INFO)
        argIndex += 1
    if len(theArgs) == 0:
        printIt("no argument(s) entered", label.INFO)


"""
    )
)

# argDefTemplate is now available from separate template file
