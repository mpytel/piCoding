from string import Template
from textwrap import dedent

simpleTemplate = Template(
    dedent(
        """# Generated using simple template
from ..defs.logIt import printIt, label

${commandJsonDict}

def ${defName}(argParse):
    '''Simple ${defName} command implementation'''
    args = argParse.args
    arguments = args.arguments

    printIt(f"Running ${defName} command", label.INFO)

    if len(arguments) == 0:
        printIt("No arguments provided", label.WARN)
        return

    for i, arg in enumerate(arguments):
        printIt(f"Argument {i+1}: {arg}", label.INFO)

"""
    )
)
