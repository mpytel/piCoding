import os
import sys

from .classes.argParse import ArgParse
from .commands.cmdSwitchboard import cmdSwitchboard


def main():

    # packName = os.path.basename(sys.argv[0])
    argParse = ArgParse()
    cmdSwitchboard(argParse)
    print("Done.\n")


if __name__ == "__main__":
    main()
