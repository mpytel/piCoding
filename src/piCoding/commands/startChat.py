# Generated using classCall template
import os
import subprocess
import sys

from ..defs.logIt import printIt, label, cStr, color
from .commands import Commands
from ..defs.utilities import split_args
from ..classes.optSwitches import getCmdSwitchOptions

# hfpLLM lives inside the piCoding package tree
_HERE = os.path.dirname(os.path.abspath(__file__))
HFP_LLM_DIR = os.path.normpath(os.path.join(_HERE, "..", "hfpLLM"))
_PROJ_ROOT = os.path.normpath(os.path.join(_HERE, "..", "..", ".."))
VENV_PYTHON = os.path.join(_PROJ_ROOT, "env", "piCoding", "bin", "python")
DEFAULT_URL = "http://0.0.0.0:5511"
DEFAULT_SESSION = "default"

commandJsonDict = {
    "startChat": {
        "description": "Start the interactive chat client to connect to the HuggingFace model server",
        "option_switches": {
            "force": "Connect even if the server health check fails"
        },
        "option_strings": {
            "url": "Server URL (default: http://0.0.0.0:5511)",
            "session": "Session ID for conversation history (default: default)",
            "model": "Model name to use for this session",
            "message": "Send a single message and exit (non-interactive mode)",
        },
        "arguments": {
            "modelName": "Optional model name to use for the session"
        },
    }
}


class startChatCommand:
    def __init__(self, argParse):
        self.argParse = argParse
        self.cmdObj = Commands()
        self.commands = self.cmdObj.commands
        self.args = argParse.args
        self.theCmd = self.args.commands[0]
        self.theArgNames = list(self.commands[self.theCmd].keys())
        self.theArgs = self.args.arguments
        self.module = sys.modules[__name__]

    def execute(self):
        """Main execution method for startChat command"""
        theArgs, theOpts = split_args(self.theArgs)

        model_name = theArgs[0] if len(theArgs) > 0 else None

        cmd_options = self.argParse.cmd_options
        url = cmd_options.get("url", DEFAULT_URL)
        session = cmd_options.get("session", DEFAULT_SESSION)
        message = cmd_options.get("message", None)
        # --model option overrides positional modelName
        if "model" in cmd_options:
            model_name = cmd_options["model"]

        cmd_flags = getCmdSwitchOptions("startChat").get("option_switches", {})
        force = cmd_flags.get("force", False)

        _run_client(url, session, model_name, message, force)


def startChat(argParse):
    """Entry point for startChat command"""
    command_instance = startChatCommand(argParse)
    command_instance.execute()


def _server_is_running(url: str) -> bool:
    """Return True if the server responds to a GET /."""
    try:
        import urllib.request
        with urllib.request.urlopen(url + "/", timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def _run_client(url: str, session: str, model_name: str | None, message: str | None, force: bool):
    """Launch hfpLLM/client.py using the piCoding virtual environment."""
    client_script = os.path.join(HFP_LLM_DIR, "client.py")

    printIt("Starting Interactive Chat Client...", label.INFO)

    if not os.path.isfile(VENV_PYTHON):
        printIt(
            f"piCoding venv python not found at: {VENV_PYTHON}",
            label.ERROR,
        )
        printIt(
            f"Install client dependencies with:\n"
            f"  cd {HFP_LLM_DIR} && pip install -r requirements.txt",
            label.INFO,
        )
        sys.exit(1)

    if not _server_is_running(url):
        printIt("Warning: server doesn't seem to be running at " + url, label.WARN)
        printIt("Start the server first with: piCoding startServer", label.WARN)
        if not force:
            answer = input("Try to connect anyway? (y/n): ").strip().lower()
            if answer not in ("y", "yes"):
                sys.exit(1)

    cmd = [VENV_PYTHON, client_script, "--url", url, "--session", session]

    if model_name:
        cmd += ["--model", model_name]

    if message:
        cmd += ["--message", message]

    try:
        subprocess.run(cmd, cwd=HFP_LLM_DIR)
    except KeyboardInterrupt:
        printIt("Chat client stopped.", label.INFO)

