from string import Template
from textwrap import dedent

asyncDefTemplate = Template(
    dedent(
        """# Generated using asyncDef template
import asyncio
from ..defs.logIt import printIt, label, cStr, color
from .commands import Commands

${commandJsonDict}

async def ${defName}_async(argParse):
    '''Async implementation of ${defName} command'''
    args = argParse.args
    theCmd = args.commands[0]
    theArgs = args.arguments

    printIt(f"Starting async {theCmd} command", label.INFO)

    if len(theArgs) == 0:
        printIt("No arguments provided", label.WARN)
        return

    # Process arguments asynchronously
    tasks = []
    for arg in theArgs:
        tasks.append(process_argument_async(arg))

    results = await asyncio.gather(*tasks)
    printIt(f"Completed processing {len(results)} arguments", label.PASS)

async def process_argument_async(arg):
    '''Process individual argument asynchronously'''
    # Simulate async work
    await asyncio.sleep(0.1)
    printIt(f"Processed: {arg}", label.INFO)
    return arg

def ${defName}(argParse):
    '''Entry point for async ${defName} command'''
    asyncio.run(${defName}_async(argParse))

"""
    )
)
