#!/usr/bin/env python3
"""Shared test utilities for test scripts in src/piCoding/tests

Provides:
- get_project_root(): locate the repository root containing src/piCoding
- run_command(...): run commands in the project virtualenv and return (rc, stdout, stderr)

Place small, stable helpers here so individual test files remain concise.
"""
from pathlib import Path
import subprocess
from typing import Tuple, Union
import json
import os
import re


def get_project_root() -> Path:
    """Find the repository root that contains src/piCoding by walking ancestors.

    This supports running tests whether they live at repo-root/tests or
    src/piCoding/tests by walking up from this file location.
    """
    this_path = Path(__file__).resolve()
    # Prefer the nearest ancestor that contains a top-level 'src' directory
    for ancestor in this_path.parents:
        if (ancestor / "src").exists():
            return ancestor

    # fallback to two levels up for compatibility
    return Path(__file__).parent.parent


def get_package_name() -> str:
    """Detect the package name under the repository 'src' directory.

    This finds the first directory under <repo>/src that contains a 'commands'
    subdirectory and returns its name. Falls back to 'piCoding' if detection
    fails (backwards compatibility).
    """
    project_root = get_project_root()
    src_dir = project_root / "src"
    try:
        for child in src_dir.iterdir():
            if child.is_dir() and (child / "commands").exists():
                return child.name
    except Exception:
        pass
    return "piCoding"


def get_package_dir() -> Path:
    """Return the absolute Path to the detected package directory under src."""
    return get_project_root() / "src" / get_package_name()


def run_command(
    cmd: Union[str, list],
    input_text: str = "",
    capture_output: bool = True,
    timeout: int = 30,
) -> Tuple[int, str, str]:
    """Run a shell command inside the project's virtualenv and return (returncode, stdout, stderr).

    cmd may be a string or a list of arguments. The command will be run with a sourced
    virtualenv at env/piCoding/bin/activate from the project root.
    """
    try:
        project_dir = get_project_root()

        # Normalize cmd to a single shell string
        if isinstance(cmd, (list, tuple)):
            cmd_str = " ".join(str(c) for c in cmd)
        else:
            cmd_str = str(cmd)

        full_cmd = f"cd {project_dir} && source env/piCoding/bin/activate && {cmd_str}"

        result = subprocess.run(
            full_cmd,
            shell=True,
            input=input_text,
            text=True,
            capture_output=capture_output,
            executable="/bin/bash",
            timeout=timeout,
        )
        return result.returncode, result.stdout, result.stderr
    except Exception as e:
        return 1, "", str(e)


def _commands_file_path() -> Path:
    return get_package_dir() / "commands" / "commands.json"


def check_command_exists(cmd_name: str) -> bool:
    """Return True if cmd_name exists in commands.json."""
    try:
        with open(_commands_file_path(), "r") as f:
            data = json.load(f)
        return cmd_name in data
    except Exception:
        return False


def get_command_data(cmd_name: str) -> dict:
    """Return the commands.json entry for cmd_name or {}."""
    try:
        with open(_commands_file_path(), "r") as f:
            data = json.load(f)
        return data.get(cmd_name, {})
    except Exception:
        return {}


def file_exists(file_path: str) -> bool:
    """Check if a file (relative to project root) exists."""
    full_path = get_project_root() / file_path
    return full_path.exists()


def file_contains(file_path: str, search_text: str) -> bool:
    """Check if a file at project-relative path contains search_text."""
    full_path = get_project_root() / file_path
    try:
        with open(full_path, "r") as f:
            return search_text in f.read()
    except Exception:
        return False


def get_command_file_path(cmd_name: str) -> str:
    """Return absolute path to a command .py file for cmd_name."""
    return str(get_package_dir() / "commands" / f"{cmd_name}.py")


def check_template_type(cmd_name: str) -> str:
    """Return the template type string detected from the command source file's first line."""
    file_path = Path(get_command_file_path(cmd_name))
    if not file_path.exists():
        return "none"
    try:
        with open(file_path, "r") as f:
            first_line = f.readline().strip()
            if "argCmdDef template" in first_line:
                return "argCmdDef"
            elif "simple template" in first_line:
                return "simple"
            else:
                return "unknown"
    except Exception:
        return "error"


def check_function_exists_in_file(file_path: str, function_name: str) -> bool:
    """Return True if function definition exists in the given file path."""
    try:
        with open(file_path, "r") as file:
            content = file.read()
            pattern = rf"^def {re.escape(function_name)}\s*\("
            return bool(re.search(pattern, content, re.MULTILINE))
    except FileNotFoundError:
        return False


def get_all_function_names_in_file(file_path: str) -> list:
    try:
        with open(file_path, "r") as file:
            content = file.read()
        pattern = r"^def (\w+)\s*\("
        return re.findall(pattern, content, re.MULTILINE)
    except FileNotFoundError:
        return []


def verify_function_template_content(file_path: str, function_name: str, cmd_name: str) -> bool:
    """Verify the function body contains expected argDef template fragments."""
    try:
        with open(file_path, "r") as file:
            content = file.read()

        expected_patterns = [
            f"def {function_name}(argParse):",
            "args = argParse.args",
            f'printIt("def {cmd_name} executed.", label.INFO)',
            f'printIt("Modify default behavour in src/piCoding/commands/{cmd_name}.py", label.INFO)',
            "printIt(str(args), label.INFO)",
        ]

        func_pattern = rf"def {re.escape(function_name)}\(.*?\):(.*?)(?=def \w+\(|$)"
        func_mtc = re.search(func_pattern, content, re.DOTALL)
        if not func_mtc:
            return False
        func_content = func_mtc.group(1)
        for pat in expected_patterns[1:]:
            if pat not in func_content:
                return False
        return True
    except FileNotFoundError:
        return False
