# Generated using argCmdDef template
import readline
import atexit
import os
import shlex  # Useful for splitting input into command and arguments
import json
import importlib
from .commands import Commands
from ..defs.logIt import printIt, label

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.history import FileHistory
from prompt_toolkit.completion import NestedCompleter

commandJsonDict = {
    "cliPrompt": {
        "description": "Interactive CLI. with [Tab] completion. Type 'help'.",
        "option_switches": {},
        "option_strings": {},
        "arguments": {},
    }
}


# --- Configuration ---
# Note: prompt_toolkit removed the standalone `run_in_terminal` helper in newer versions.
# Use the running PromptSession's `app.run_in_terminal()` instead.
PROMPTTK_SESSION = None


def _run_callable_in_terminal(func):
    """
    Execute `func()` in a context that temporarily yields control to the
    system terminal. Prefer the prompt_toolkit Application.run_in_terminal
    method when available.
    """
    sess = globals().get("PROMPTTK_SESSION")
    if sess and hasattr(sess, "app") and hasattr(sess.app, "run_in_terminal"):
        try:
            return sess.app.run_in_terminal(func)
        except Exception:
            # Fall through to direct call if something goes wrong
            pass

    # Last-resort: call directly (may not restore terminal fully on some platforms)
    try:
        return func()
    except Exception:
        return None


# Load commands and argument names from `commands.json` in this folder.
def load_command_definitions():
    base_dir = os.path.dirname(__file__)
    json_path = os.path.join(base_dir, "commands.json")
    commands = ["cliExit"]
    subcommands = {}
    try:
        with open(json_path, "r") as f:
            data = json.load(f)

        if isinstance(data, dict):
            for key, val in data.items():
                if isinstance(val, dict) and "option_switches" in val:
                    if key != "cliPrompt":  # Exclude the current command
                        commands.append(key)
                        args = []
                        if isinstance(val.get("arguments"), dict):
                            args = list(val["arguments"].keys())
                        subcommands[key] = args
            subcommands["showCmd"].extend(commands[1:])
    except FileNotFoundError:
        # fallback defaults
        commands = ["cliExit", "help"]
        subcommands = {"cliExit": []}
    except Exception as e:
        printIt(f"Warning: could not load commands.json: {e}", label.WARN)
        commands = ["cliExit"]
        subcommands = {"cliExit": []}

    return commands, subcommands


COMMANDS, SUBCOMMANDS = load_command_definitions()
PROMPT = "piCoding> "
DEBUGPRINT = label.DEBUG


# --- History Management ---
# Set the file where command history will be stored. Can be overridden with env `CMD2PACKS_HISTORY`.
HISTORY_PATH = os.environ.get("CMD2PACKS_HISTORY") or os.path.abspath("/tmp/.cmd2packs_history")


def cliPrompt(argParse):
    """The main loop for the interactive terminal."""

    setup_history()
    bound, completer_ok = setup_completion()

    # printIt("Welcome to the interactive CLI. Press [Tab] for completion or type 'help'.")
    # Ensure completer_pt is defined in all code paths to satisfy linters.
    completer_pt = None

    # Prefer prompt_toolkit by default for reliable completion, but allow forcing system readline
    # Set `CMD2PACKS_USE_READLINE=1` to force using system readline instead.
    use_readline = os.environ.get("CMD2PACKS_USE_READLINE") == "1"
    if use_readline:
        printIt("CMD2PACKS_USE_READLINE=1 detected: forcing system readline interactive mode")

    if not use_readline:

        # Use prompt_toolkit interactive loop (more reliable completion + history)
        history_obj = None
        if HISTORY_PATH:
            try:
                history_obj = FileHistory(HISTORY_PATH)
            except Exception:
                history_obj = None

        # Build a NestedCompleter from commands/subcommands. We assume
        # prompt_toolkit is installed; fall back to a flat WordCompleter only
        # if construction of the NestedCompleter fails for any reason.
        try:
            nested = {cmd: {s: None for s in (SUBCOMMANDS.get(cmd) or [])} for cmd in COMMANDS}
            completer_pt = NestedCompleter.from_nested_dict(nested)
        except Exception:
            all_words = list(COMMANDS)
            for v in SUBCOMMANDS.values():
                all_words.extend(v)
            completer_pt = WordCompleter(sorted(set(all_words)), ignore_case=True)

        # Create the PromptSession enabling completion while typing for more responsive TAB suggestions
        session = PromptSession(history=history_obj)
        # Expose session so `_run_callable_in_terminal` can use `session.app.run_in_terminal`.
        globals()["PROMPTTK_SESSION"] = session

        is_exiting = False
        while not is_exiting:
            try:
                line = session.prompt(PROMPT, completer=completer_pt, complete_while_typing=True)
                is_exiting = execute_command(line)
            except EOFError:
                printIt("\nExiting CLI...")
                is_exiting = True
            except KeyboardInterrupt:
                printIt("\nType 'cliExit' to quit.")
                continue
        return

    else:
        printIt("Using system readline for interactive input.")

    is_exiting = False
    while not is_exiting:
        try:
            # readline.get_line_input is used to read input with readline features
            line = input(PROMPT)
            is_exiting = execute_command(line)

        except EOFError:  # Handles Ctrl+D
            printIt("\nExiting CLI...")
            is_exiting = True
        except KeyboardInterrupt:  # Handles Ctrl+C
            printIt("\nType 'cliExit' to quit.")
            continue


def setup_history():
    """Sets up readline to load and save command history."""
    global HISTORY_PATH

    def safe_write_history():
        # If HISTORY_PATH is None we skip persisting history
        if not HISTORY_PATH:
            return
        try:
            readline.write_history_file(HISTORY_PATH)
        except PermissionError:
            printIt(f"Permission denied writing history file {HISTORY_PATH}. History not saved.")
        except OSError as e:
            printIt(f"Could not save history to {HISTORY_PATH}: {e}")

    try:
        # Load existing history from the file
        # printIt(f"Loading command history from {HISTORY_PATH} ...")
        readline.read_history_file(HISTORY_PATH)
    except FileNotFoundError:
        # No history file yet — that's fine
        pass
    except PermissionError:
        # If we can't access the configured path, attempt a safe fallback to the user's home
        fallback = os.path.expanduser("~/.cmd2packs_history")
        printIt(f"Permission denied reading {HISTORY_PATH}. Falling back to {fallback}.")
        HISTORY_PATH = fallback
        try:
            readline.read_history_file(HISTORY_PATH)
        except FileNotFoundError:
            pass
        except PermissionError:
            printIt(f"Could not read fallback history file: Permission denied")
            # Disable history persistence for this session
            HISTORY_PATH = None
        except Exception as e:
            printIt(f"Could not read fallback history file: {e}")

    # If both project and home fallbacks fail, try XDG_CACHE_HOME and /tmp
    if HISTORY_PATH is None:
        tried = []
        xdg = os.environ.get("XDG_CACHE_HOME")
        if xdg:
            try_path = os.path.join(xdg, ".cmd2packs_history")
            tried.append(try_path)
        else:
            try_path = None

        if try_path:
            try:
                os.makedirs(os.path.dirname(try_path), exist_ok=True)
                # test write
                with open(try_path, "a"):
                    pass
                HISTORY_PATH = try_path
                try:
                    readline.read_history_file(HISTORY_PATH)
                except Exception:
                    pass
            except Exception:
                HISTORY_PATH = None

    if HISTORY_PATH is None:
        # Last-resort: /tmp with uid to avoid collisions
        tmp_path = os.path.join("/tmp", f".cmd2packs_history")
        try:
            with open(tmp_path, "a"):
                pass
            HISTORY_PATH = tmp_path
            try:
                readline.read_history_file(HISTORY_PATH)
            except Exception:
                pass
            printIt(f"Using temporary history file: {HISTORY_PATH}", DEBUGPRINT)
        except Exception:
            HISTORY_PATH = None

    # Ensure history is saved when the program exits (use safe writer)
    if HISTORY_PATH:
        atexit.register(safe_write_history)
        # printIt(f"Command history will be saved to: {HISTORY_PATH}")
    else:
        # No writable history path available
        printIt("Warning: command history will not be saved for this session.")

    readline.set_history_length(1000)


# --- Autocompletion ---


def completer(text, state):
    """
    Custom tab completion function.

    'text' is the fragment to be completed.
    'state' is an index for multiple completions.
    """
    # Use the full buffer to determine context
    try:
        buf = readline.get_line_buffer()
        beg = readline.get_begidx()
    except Exception:
        buf = ""
        beg = 0

    # Determine whether we're completing the first word or a subsequent argument
    before_cursor = buf[:beg]
    tokens = before_cursor.split()

    if tokens:
        first = tokens[0]
    else:
        first = None

    if first and first in SUBCOMMANDS:
        # Completing an argument for a known command: suggest from SUBCOMMANDS[first]
        options = [s for s in SUBCOMMANDS.get(first, []) if s.startswith(text)]
    else:
        # Completing the command name itself
        options = [cmd for cmd in COMMANDS if cmd.startswith(text)]

    # If the state index is within the options list, return that option
    if state < len(options):
        return options[state]
    else:
        # End of suggestions
        return None


def setup_completion():
    """Sets up the custom completer function."""
    # Tell readline to use our custom completer function
    readline.set_completer(completer)
    # Attempt to set the completer delimiters in a portable way
    for fn in (
        "set_completer_delimiters",
        "set_completer_delims",
        "set_completer_delimiter",
    ):
        if hasattr(readline, fn):
            try:
                getattr(readline, fn)(" \t\n")
            except Exception:
                try:
                    # Some implementations accept a list/tuple
                    getattr(readline, fn)([" ", "\t", "\n"])
                except Exception:
                    pass
            break

    # Try a set of common parse_and_bind strings until one succeeds
    bind_strings = [
        "tab: complete",
        'bind "^I" rl_complete',
        'bind "\\t" rl_complete',
        'bind "\t" rl_complete',
        "bind ^I rl_complete",
        "bind \t rl_complete",
    ]

    bound = False
    for b in bind_strings:
        try:
            readline.parse_and_bind(b)
            bound = True
            bound_string = b
            break
        except Exception:
            continue

    # Check whether completer is installed and callable
    completer_ok = callable(completer)
    try:
        if hasattr(readline, "get_completer"):
            completer_ok = readline.get_completer() is completer
    except Exception:
        pass

    if not (bound and completer_ok):
        printIt("Warning: Tab completion may not be available. Consider installing GNU readline or prompt_toolkit.")

    return bound, completer_ok


# --- Command Execution Logic ---


def execute_command(command_line):
    """
    Processes and executes the user-entered command line.
    Returns True if the command was executed successfully, False otherwise.
    """
    if not command_line:
        return False

    # Allow shell shortcuts: leading '!' runs the remainder in zsh.
    s = command_line.strip()
    if s.startswith("!"):
        shell_cmd = s[1:].strip()
        if not shell_cmd:
            printIt("No shell command provided after '!'.")
            return False
        try:

            def _run_shell():
                # Use a pty so the child gets a real TTY (avoids job-control suspension).
                try:
                    import pty

                    # pty.spawn accepts argv list; use zsh -ic "<cmd>" so .zshrc is sourced for -i
                    pty.spawn(["/bin/zsh", "-ic", shell_cmd])
                except Exception:
                    # Fallback: attach /dev/tty to subprocess if pty isn't available
                    import subprocess

                    try:
                        with open("/dev/tty", "rb") as tty_r, open("/dev/tty", "wb") as tty_w:
                            subprocess.run(
                                ["/bin/zsh", "-ic", shell_cmd],
                                stdin=tty_r,
                                stdout=tty_w,
                                stderr=tty_w,
                            )
                    except Exception:
                        # Last resort: run normally (may not work for interactive programs)
                        subprocess.run(["/bin/zsh", "-ic", shell_cmd])

            _run_callable_in_terminal(_run_shell)
            return False
        except KeyboardInterrupt:
            printIt("\nShell command interrupted.")
            return False
        except Exception as e:
            printIt(f"Error running shell command: {e}")
            return False

    # Use shlex to safely split the line into command and arguments
    try:
        parts = shlex.split(command_line)
        command = parts[0]
        args = parts[1:]
    except ValueError as e:
        printIt(f"Error parsing command: {e}")
        return False

    if command == "cliExit":
        printIt("Exiting CLI...")
        return True

    elif command == "help":
        printIt("Available commands: " + ", ".join(COMMANDS))

    elif command in COMMANDS:
        # Attempt to import the command module and call its command function
        try:
            mod = importlib.import_module(f".{command}", package=__package__)
        except Exception as e:
            printIt(f"Could not import command module '{command}': {e}")
            return False

        # Resolve the callable inside the module (function named the same as the command)
        func = getattr(mod, command, None)
        if not callable(func):
            printIt(f"Command '{command}' has no callable '{command}' in module {mod}.")
            return False

        # Build a minimal ArgParse-like object expected by command functions
        class _ArgsObj:
            def __init__(self, arguments):
                self.arguments = arguments

        class _FakeArgParse:
            def __init__(self, arguments):
                self.args = _ArgsObj(arguments)
                self.cmd_options = {}

        fake_argparse = _FakeArgParse(args)

        # (No special-casing here) — call the command module and let it handle missing args/help.

        # Call the command function with the fake ArgParse
        try:
            func(fake_argparse)
        except TypeError:
            # Some commands may accept a different signature; try calling with a named param
            try:
                printIt(f"fake_argparse: {fake_argparse}")
                func(argParse=fake_argparse)
            except Exception as e:
                printIt(f"Error executing command '{command}': {e}")
                return False
        except Exception as e:
            printIt(f"Error executing command '{command}': {e}")
            return False
    elif command in ("sh", "bash"):
        # Run following args as a bash command string
        shell_cmd = " ".join(args)
        if not shell_cmd:
            printIt("Usage: sh <command>")
            return False
        try:

            def _run_shell():
                try:
                    import pty

                    pty.spawn(["/bin/bash", "-c", shell_cmd])
                except Exception:
                    import subprocess

                    try:
                        with open("/dev/tty", "rb") as tty_r, open("/dev/tty", "wb") as tty_w:
                            subprocess.run(
                                ["/bin/bash", "-c", shell_cmd],
                                stdin=tty_r,
                                stdout=tty_w,
                                stderr=tty_w,
                            )
                    except Exception:
                        subprocess.run(["/bin/bash", "-c", shell_cmd])

            _run_callable_in_terminal(_run_shell)
            return False
        except KeyboardInterrupt:
            printIt("\nShell command interrupted.")
        except Exception as e:
            printIt(f"Error running shell command: {e}")
        return False

    else:
        printIt(f"Unknown command: {command}. Type 'help' for a list of commands.")

    return False
