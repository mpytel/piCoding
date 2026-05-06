from ..classes.optSwitches import optSwitches as optSwtch


def cmdOptSwitchboard(swtcFlag: str, switchFlags: dict):
    optSwitches = optSwtch(switchFlags)
    optSwitches.toggleSwtcFlag(swtcFlag)
