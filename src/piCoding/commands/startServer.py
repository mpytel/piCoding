# Generated using classCall template
import os
import subprocess
import sys

from ..defs.logIt import printIt, label, cStr, color
from .commands import Commands
from ..defs.utilities import split_args

# hfpLLM lives inside the piCoding package tree
_HERE = os.path.dirname(os.path.abspath(__file__))
HFP_LLM_DIR = os.path.normpath(os.path.join(_HERE, "..", "hfpLLM"))
# Use the venv that lives alongside the piCoding project root (env/piCoding)
_PROJ_ROOT = os.path.normpath(os.path.join(_HERE, "..", "..", ".."))
VENV_PYTHON = os.path.join(_PROJ_ROOT, "env", "piCoding", "bin", "python")
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = "5511"

commandJsonDict = {
    "startServer": {
        "description": "Start the HuggingFace model server on a specified host and port",
        "option_switches": {},
        "option_strings": {
            "host": "Host address to bind the server (default: 0.0.0.0)",
            "port": "Port number for the server (default: 5511)",
        },
        "arguments": {
            "modelName": "Optional model name to load on startup (e.g. TinyLlama/TinyLlama-1.1B-Chat-v1.0)"
        },
    }
}


class startServerCommand:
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
        """Main execution method for startServer command"""
        theArgs, theOpts = split_args(self.theArgs)

        model_name = theArgs[0] if len(theArgs) > 0 else None

        cmd_options = self.argParse.cmd_options
        host = cmd_options.get("host", DEFAULT_HOST)
        port = cmd_options.get("port", DEFAULT_PORT)

        _run_server(host, port, model_name)


def startServer(argParse):
    """Entry point for startServer command"""
    command_instance = startServerCommand(argParse)
    command_instance.execute()


def _get_default_model() -> str:
    """Read default_model from hfpLLM/config.yaml."""
    config_path = os.path.join(HFP_LLM_DIR, "config.yaml")
    try:
        import yaml
        with open(config_path) as f:
            cfg = yaml.safe_load(f)
        return cfg.get("default_model", "(not set)")
    except Exception:
        return "(could not read config.yaml)"


def _run_server(host: str, port: str, model_name: str | None):
    """Launch hfpLLM/server.py using the piCoding virtual environment."""
    server_script = os.path.join(HFP_LLM_DIR, "server.py")

    display_model = model_name if model_name else _get_default_model()
    printIt("Starting HuggingFace Model Server...", label.INFO)
    printIt(f"Default model:               {display_model}", label.INFO)
    printIt(f"Server will be available at: http://{host}:{port}", label.INFO)
    printIt(f"API documentation at:        http://{host}:{port}/docs", label.INFO)
    printIt("Press Ctrl+C to stop the server", label.INFO)

    if not os.path.isfile(VENV_PYTHON):
        printIt(
            f"piCoding venv python not found at: {VENV_PYTHON}",
            label.ERROR,
        )
        printIt(
            f"Install server dependencies with:\n"
            f"  cd {HFP_LLM_DIR} && pip install -r requirements.txt",
            label.INFO,
        )
        sys.exit(1)

    cmd = [VENV_PYTHON, server_script, "--host", host, "--port", str(port)]

    if model_name:
        printIt(f"Using specified model: {model_name}", label.INFO)

    try:
        subprocess.run(cmd, cwd=HFP_LLM_DIR)
    except KeyboardInterrupt:
        printIt("Server stopped.", label.INFO)

