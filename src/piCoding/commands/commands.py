import json
import os
import inspect

from ..classes.CommandManager import CommandManager
from ..defs.logIt import printIt, label, cStr, color
from ast import literal_eval


class Commands(object):
    def __init__(self) -> None:
        self.project_root = os.getcwd()
        self.package_name = os.path.basename(self.project_root)
        self.cmdFileDir = os.path.dirname(inspect.getfile(self.__class__))
        self.cmdFileName = os.path.join(self.cmdFileDir, "commands.json")
        self._commands: dict = {}
        self._switchFlags: dict = {}
        if not os.path.isfile(self.cmdFileName):
            printIt(f"{self.cmdFileName} not found. Rebuilding...", label.WARN)
            self.rebuildCommandsJson()
        else:
            try:
                with open(self.cmdFileName, "r") as fr:
                    rawJson: dict = json.load(fr)
                    # set global switch flags
                self.switchFlags = rawJson.get("switchFlags", {})
                if not self.switchFlags:
                    self.rebuildCommandsJson()
                else:
                    del rawJson["switchFlags"]
                    # set commands
                    self.commands = rawJson
                    # print("checkForUpdates") # repeted call to this object is technical dept

                    self.checkForUpdates()
                    # print("_verify_integrity") # repeted call to this object is technical dept

                    # Verify commands.json integrity with tracked Python files
                    self._verify_integrity()

            except json.decoder.JSONDecodeError as e:
                printIt(f"Error parsing {self.cmdFileName}: {e}", label.ERROR)
                self.rebuildCommandsJson()

    def _verify_integrity(self):
        """Verify commands.json integrity and auto-repair if needed"""
        try:
            from ..classes.CommandManager import command_manager

            # Quick integrity check
            if not command_manager.verify_commands_json_integrity():
                # Attempt auto-repair
                print("⚠️  Commands.json integrity issues detected. Auto-repairing...")
                if command_manager.repair_commands_json_from_python_files():
                    print("✅ Commands.json successfully repaired from Python files")
                    # Reload the commands after repair
                    with open(self.cmdFileName, "r") as fr:
                        rawJson = json.load(fr)
                        self.switchFlags["switchFlags"] = rawJson["switchFlags"]
                        self._commands = rawJson
                        del self._commands["switchFlags"]
                else:
                    print("❌ Failed to repair commands.json - manual intervention required")
        except Exception as e:
            # Don't let integrity check break the normal operation
            print(f"Warning: Could not verify commands.json integrity: {e}")

    @property
    def commands(self):
        return self._commands

    @commands.setter
    def commands(self, aDict: dict):
        self._commands = aDict
        self._writeCmdJsonFile()

    @property
    def switchFlags(self):
        return self._switchFlags

    @switchFlags.setter
    def switchFlags(self, aDict: dict):
        self._switchFlags = aDict
        self._writeCmdJsonFile()

    def _writeCmdJsonFile(self):
        outJson = {}
        # printIt(json.dumps(self._commands,indent=2), label.INFO)
        outJson["switchFlags"] = self._switchFlags
        outJson.update(self._commands)
        with open(self.cmdFileName, "w") as fw:
            json.dump(outJson, fw, indent=2)

    def checkForUpdates(self):
        dirList = os.listdir(self.cmdFileDir)
        for aFile in dirList:
            if aFile[-3:] == ".py":
                if not aFile in [
                    "commands.py",
                    "__init__.py",
                    "cmdOptSwitchboard.py",
                    "cmdSwitchboard.py",
                ]:
                    chkName = aFile[:-3]
                    addCmd = False
                    if chkName == "switchFlags":
                        if self._switchFlags == {}:
                            addCmd = True
                    elif chkName not in self.commands:
                        addCmd = True

                    if addCmd:
                        print(f"checkForUpdates: {chkName} not in commands.json, adding...")
                        commandJsonDict = self.extractCommandJsonDict(aFile)
                        if chkName == "switchFlags":
                            self._switchFlags = commandJsonDict
                        else:
                            self._commands[chkName] = commandJsonDict[chkName]
        self._writeCmdJsonFile()

    def rebuildCommandsJson(self):
        dirList = os.listdir(self.cmdFileDir)
        self._commands = {}
        for aFile in dirList:
            if aFile[-3:] == ".py":
                if not aFile in [
                    "commands.py",
                    "__init__.py",
                    "cmdOptSwitchboard.py",
                    "cmdSwitchboard.py",
                ]:
                    chkName = aFile[:-3]
                    printIt(f"Processing {chkName} in commands.json", label.INFO)
                    commandJsonDict = self.extractCommandJsonDict(aFile)
                    # if commandJsonDict:
                    #     printIt(f"{json.dumps(commandJsonDict,indent=4)}", label.INFO)
                    if chkName == "switchFlags":
                        self._switchFlags = commandJsonDict
                    else:
                        self._commands[chkName] = commandJsonDict[chkName]
        self._writeCmdJsonFile()

    def extractCommandJsonDict(self, fileName: str) -> dict:
        cmdJsonDict = {}
        filePath = os.path.join(self.cmdFileDir, fileName)
        with open(filePath, "r") as fr:
            fileLines = fr.read()

        # Look for commandJsonDict
        lines = fileLines.split("\n")
        start_line = -1
        end_line = -1
        brace_count = 0
        in_dict = False

        for i, line in enumerate(lines):
            if "commandJsonDict" in line and "=" in line and "{" in line:
                start_line = i
                in_dict = True
                brace_count = line.count("{") - line.count("}")
            elif in_dict:
                brace_count += line.count("{") - line.count("}")
                if brace_count == 0:
                    end_line = i
                    break

        if start_line == -1 or end_line == -1:
            # No commandJsonDict found - this might be OK for some files
            return cmdJsonDict

        dict_lines = lines[start_line : end_line + 1]
        dict_content = "\n".join(dict_lines)
        equals_index = dict_content.find("=")
        if equals_index != -1:
            python_dict_part = dict_content[equals_index + 1 :].strip()
            cmdJsonDict = literal_eval(python_dict_part)

        return cmdJsonDict
