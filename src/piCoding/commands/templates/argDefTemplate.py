from string import Template
from textwrap import dedent

argDefTemplate = Template(
    dedent(
        """def ${argName}(argParse):
    args = argParse.args
    printIt("def ${defName} executed.", label.INFO)
    printIt("Modify default behavour in src/piCoding/commands/${defName}.py", label.INFO)
    printIt(str(args), label.INFO)

"""
    )
)
