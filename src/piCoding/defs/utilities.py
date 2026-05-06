import os
import hashlib
import json
import re
import importlib.util
from pathlib import Path
from subprocess import run, DEVNULL, CompletedProcess
from types import ModuleType
from .logIt import printIt, label, cStr, color
import sys


def get_visual_length(text: str) -> int:
    """
    Get the visual length of text, excluding ANSI color codes.

    Args:
        text: Text that may contain ANSI color codes

    Returns:
        Visual length of the text as it appears in terminal
    """
    import re

    # Remove ANSI escape sequences (color codes)
    ansi_escape = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
    clean_text = ansi_escape.sub("", text)
    return len(clean_text)


def format_wrapped_text(title: str, text: str, max_width: int = 80) -> str:
    """
    Format text with proper wrapping and indentation after a title prefix.

    Args:
        title: The title prefix (e.g., "Description:", "  • +black/-black:")
        text: The text content to wrap
        max_width: Maximum line width including the label prefix (default 80)

    Returns:
        Formatted string with proper wrapping and indentation

    The function accounts for the "INFO: " prefix that gets added by label.INFO,
    so the actual content width is max_width - 6 characters.
    Indentation aligns with where the actual text content starts.
    """
    # Account for "INFO: " prefix from label.INFO
    lable_prefix_length = 6  # "INFO: " is 6 characters
    content_width = max_width - lable_prefix_length

    # Create the full title with space
    full_title_with_space = f"{title} "

    # Calculate visual position where content starts (after the title and space)
    # This needs to include the label prefix since that's where content will actually appear
    title_visual_length = get_visual_length(title)
    content_start_pos = lable_prefix_length + 1  # +1 for space after title

    # If title itself is too long, put text on next line with basic indentation
    if (title_visual_length + 1) >= content_width - 10:  # Leave some margin
        indent = " " * 4  # Basic 4-space indent
        wrapped_lines = []
        words = text.split()
        current_line = ""

        for word in words:
            if len(current_line + word) + 1 <= content_width - 4:
                if current_line:
                    current_line += " " + word
                else:
                    current_line = word
            else:
                if current_line:
                    wrapped_lines.append(current_line)
                current_line = word

        if current_line:
            wrapped_lines.append(current_line)

        result = full_title_with_space + "\n"
        for line in wrapped_lines:
            result += indent + line + "\n"
        return result.rstrip()

    # Normal wrapping logic
    words = text.split()
    lines = []

    # Start with title + space + first part of text
    current_line = full_title_with_space
    current_visual_length = title_visual_length + 1  # Position without INFO: prefix

    for word in words:
        # Calculate if adding this word would exceed the width
        word_length = len(word)
        space_needed = 1 if current_visual_length > (title_visual_length + 1) else 0
        test_length = current_visual_length + space_needed + word_length

        if test_length <= content_width:
            # Word fits on current line
            if current_visual_length == (title_visual_length + 1):
                # First word after title
                current_line += word
                current_visual_length += word_length
            else:
                # Add space + word
                current_line += " " + word
                current_visual_length += 1 + word_length
        else:
            # Word doesn't fit, start new line
            lines.append(current_line)

            # Create indent to align with content start position
            # The content should align with where text starts after "INFO: Title: "
            # So we need indent equal to the full visual position where content starts
            indent = " " * content_start_pos
            current_line = indent + word
            current_visual_length = content_start_pos + word_length

    # Add the last line
    if current_line:
        lines.append(current_line)

    return "\n".join(lines)


def safe_input(prompt: str, default: str | None = None) -> str:
    """Safe input wrapper used across piCoding.

    - Handles KeyboardInterrupt and EOFError centrally by printing a WARN and exiting.
    - If default is provided and the user enters an empty string, returns the default.
    """
    try:
        resp = input(prompt)
    except (KeyboardInterrupt, EOFError):
        try:
            print()
            printIt("Interrupted by user (Ctrl-C/EOF). Exiting.", label.WARN)
        except Exception:
            print("Interrupted by user (Ctrl-C/EOF). Exiting.")
        sys.exit(1)

    if resp == "" and default is not None:
        return default
    return resp


def calculate_md5(file_path: str) -> str:
    """Calculate MD5 hash of a file"""
    try:
        with open(file_path, "rb") as f:
            return hashlib.md5(f.read()).hexdigest()
    except Exception as e:
        printIt(f"Error calculating MD5 for {file_path}: {e}", label.ERROR)
        return ""


def walk_directory(directory: str) -> list[str]:
    """Get a list of all files in the specified directory and its subdirectories"""
    file_list = []
    for root, dirs, files in os.walk(directory):
        for file in files:
            file_path = os.path.join(root, file)
            file_list.append(file_path)
    return file_list


def split_args(inlist, moreStartsWithList: list[str] = []) -> tuple[list[str], list[str]]:
    """
    Split out option flags (starting with - or +) from the argument list.

    Args:
    - inlist: List of arguments to split.
    - moreStartsWithList: Additional prefixes to consider as option flags.
                          Or list of arguments to filter out of the main
                          arguments list.

    Returns a tuple containing two lists:
    - The first list contains arguments.
    - The second list contains option arguments.
    """
    startsWithList = ("-", "+") + tuple(moreStartsWithList)
    theArgs = [arg for arg in inlist if not str(arg).startswith(startsWithList)]
    optList = [arg for arg in inlist if not str(arg).startswith(startsWithList)]
    return (theArgs, optList)


def chkDir(dirName: str):
    """Create directory if it doesn't exist"""
    if not os.path.isdir(dirName):
        os.makedirs(dirName, exist_ok=True)


def list_files_os_walk(base_dir: str, extensions=None) -> list:
    """
    Lists all files matching any extension in a directory and its subdirectories.

    Args:
        base_dir (str): The root directory to start searching from.
        extensions (list or tuple): A list or tuple of file extensions (e.g., ['.py', '.json']).
    """
    if extensions is None:
        # Default to commonly used template extensions if none are provided
        extensions = (".py", ".json")

    template_files = []

    # os.walk yields (dirpath, dirnames, filenames)
    for root, _, files in os.walk(base_dir):
        for file in files:
            # Check if the file name ends with ANY of the specified extensions
            # os.path.splitext returns a tuple (root, ext)
            if os.path.splitext(file)[1] in extensions:
                # Construct the full path
                full_path = os.path.join(root, file)
                template_files.append(full_path)

    return template_files


def load_template(template_file_path: str, template_name: str | None = None) -> ModuleType:
    """
    Load a template dynamically from a templates directory structure.

    Args:
        template_file_path (str): Path to the template file relative to package root
        template_name (str): Name of the template object to extract (optional)

    Returns:
        Template object or content
    """
    # Get the package base directory (go up from defs to package root)
    if not os.path.isfile(template_file_path):
        package_dir = os.path.dirname(os.path.dirname(__file__))
        # Construct full path to template file
        full_template_path = os.path.join(package_dir, template_file_path)
    else:
        full_template_path = template_file_path

    # printIt(f"Loading template from: {full_template_path}", label.DEBUG)

    if not os.path.exists(full_template_path):
        raise FileNotFoundError(f"Template file not found: {full_template_path}")

    # Create a module spec
    spec = importlib.util.spec_from_file_location(template_name or "template_module", full_template_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load module spec from {full_template_path}")

    # Create the module
    module = importlib.util.module_from_spec(spec)

    # Execute the module
    spec.loader.exec_module(module)

    # Return the specific template object if name provided, otherwise return the module
    if template_name and hasattr(module, template_name):
        return getattr(module, template_name)

    return module


def runSubProc(cmdStr: str, noOutput=True) -> CompletedProcess:
    """Run subprocess command with optional output suppression"""
    if noOutput:
        rtn_cp = run(cmdStr, shell=True, stdout=DEVNULL, stderr=DEVNULL, text=True)
    else:
        rtn_cp = run(cmdStr, shell=True, capture_output=True, text=True)
    return rtn_cp


def init_git_repo() -> CompletedProcess:
    """Initialize git repository"""
    rtn_cp: CompletedProcess = runSubProc("git init")
    if rtn_cp.returncode == 0:
        printIt("Initialized git repository", label.PASS)
    else:
        printIt("Failed to initialize git repository", label.FAIL)
        printIt(
            f"Return Code: {rtn_cp.returncode}\nStd Output: {rtn_cp.stdout}",
            label.DEBUG,
        )
    return rtn_cp


def commitGitRepo(commit_msg: str = "commit") -> CompletedProcess:
    """Commit git repository changes."""
    rtn_cp: CompletedProcess = runSubProc("git add .")
    if rtn_cp.returncode == 0:
        rtn_cp = runSubProc(f'git commit -m "{commit_msg}"', noOutput=False)
    return rtn_cp


def sanitize_var_name(requested_name):
    """
    Replaces characters not allowed in a Python variable name with an underscore (_).

    Args:
        requested_name (str): The initial string to be converted into a variable name.

    Returns:
        str: A sanitized variable name.
    """
    # 1. Replace all invalid characters (anything NOT a letter, digit, or underscore) with '_'
    #    The pattern [^a-zA-Z0-9_] matches any character not in the allowed set.
    sanitized_name = re.sub(r"[^a-zA-Z0-9_]", "_", requested_name)

    # 2. Handle the starting character rule: cannot start with a digit.
    #    If the string starts with a digit, prepend an underscore.
    if sanitized_name and sanitized_name[0].isdigit():
        sanitized_name = "_" + sanitized_name

    # 3. Clean up multiple or leading/trailing underscores (optional, but good practice)
    #    This prevents names like '__my_var__' or 'my__var'
    sanitized_name = re.sub(r"_+", "_", sanitized_name).strip("_")

    # 4. Handle edge case where input was empty or only invalid chars (returns a single underscore)
    if not sanitized_name:
        return "_"

    return sanitized_name


def installModule(project_name: str, module_name: str) -> None:
    """Install the generated module in editable mode."""
    import subprocess

    activate_cmd = f". env/{project_name}/bin/activate"

    install_cmd = f"{activate_cmd} && pip install {module_name} --quiet"
    result = subprocess.run(install_cmd, shell=True, capture_output=True, text=True)
    if result.returncode == 0:
        printIt(f"{module_name} Installed ", label.PASS)
    else:
        printIt(f"Failed to install the module: {result.stderr}", label.FAIL)


import os
import string

import os
import re
import string


def is_valid_path_syntax(path_string: str, check_length: bool = True) -> bool:
    """
    Checks if a string has syntactically valid path components based on the OS.

    This function does NOT check if the path exists.
    """
    print(f"Checking path syntax: {path_string}")
    if not isinstance(path_string, str) or not path_string:
        return False

    # --- 1. Basic Path Length Check ---
    if check_length:
        # Standard limits (varies by OS/filesystem/kernel configuration)
        # These are commonly cited historical maximums for safety.
        MAX_PATH_LENGTH = 260 if os.name == "nt" else 4096
        if len(path_string) > MAX_PATH_LENGTH:
            return False

    # --- 2. POSIX (Linux/macOS) Checks ---
    if os.name == "posix":
        # Forbidden characters on POSIX systems are primarily the NULL byte (\x00)
        # and the path separator (which shouldn't appear in a single component).
        # We only check for the NULL byte, as path separators are valid separators.
        if "\x00" in path_string:
            return False

        # On POSIX, almost any character is allowed except NULL and '/' (separator).
        # We also check for component-level validity (e.g., cannot be empty)
        components = path_string.split(os.sep)
        for component in components:
            if component in [".", ".."]:
                # . and .. are special but valid components
                continue
            if not component and component != "":
                # Check for empty components (e.g., //) only valid if at root
                # Path parsing handles this; a simple check is sufficient here
                print(component)
                pass

    # --- 3. Windows ('nt') Checks ---
    elif os.name == "nt":
        # Forbidden characters on Windows are: < > : " / \ | ? *
        # We treat / and \ as separators but disallow them elsewhere if not at start/end
        FORBIDDEN_CHARS = r'[<>:"|?*]'
        if re.search(FORBIDDEN_CHARS, path_string):
            return False

        # Reserved Filenames (must be handled at the component level)
        RESERVED_NAMES = [
            "CON",
            "PRN",
            "AUX",
            "NUL",
            "COM1",
            "COM2",
            "COM3",
            "COM4",
            "COM5",
            "COM6",
            "COM7",
            "COM8",
            "COM9",
            "LPT1",
            "LPT2",
            "LPT3",
            "LPT4",
            "LPT5",
            "LPT6",
            "LPT7",
            "LPT8",
            "LPT9",
        ]

        # Use pathlib to robustly split the path into components
        try:
            p = Path(path_string)
            # Iterate through parts, excluding drive (C:) or root (/)
            components = [comp.upper() for comp in p.parts if comp not in ["", "\\", "/"]]
        except Exception:
            # Handle cases where Path() object creation fails badly
            return False

        for component in components:
            # Check for reserved names (case-insensitive and without extension)
            base_name = component.split(".")[0]
            if base_name in RESERVED_NAMES:
                return False

            # Check if component ends with a space or a period (illegal on Windows)
            if component.endswith(" ") or component.endswith("."):
                return False

    # --- 4. Final Fallback (If OS name is unknown/unhandled) ---
    else:
        # If we can't determine the OS, we apply a very strict set of rules
        # to ensure the path is safe across most systems.
        if re.search(r'[\x00<>:"|?*]', path_string):
            return False

    return True
