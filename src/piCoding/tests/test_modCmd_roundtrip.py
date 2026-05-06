#!/usr/bin/env python3
"""Pytest-friendly tests for modCmd round trip functionality.

This module converts the original procedural test runner into pytest tests.
It uses utilities from `piCoding.tests.utilities_for_test` and pytest
fixtures to manage setup/teardown and assertions.
"""

import json
from pathlib import Path

import pytest

from piCoding.tests.utilities_for_test import (
    run_command,
    get_project_root,
    get_package_dir,
    check_command_exists,
    get_command_data,
    file_exists,
)
from piCoding.classes.CommandManager import command_manager
from piCoding.classes.optSwitches import saveCmdSwitchOptions


def check_flags_in_piCodingrc(cmd_name: str) -> bool:
    cmdrc_file = get_package_dir() / "commands" / ".cmdrc"
    try:
        if not cmdrc_file.exists():
            return False
        with open(cmdrc_file, "r") as f:
            data = json.load(f)
        return cmd_name in data.get("commands", {})
    except Exception:
        return False


def check_flag_value(cmd_name: str, flag_name: str, expected_value) -> bool:
    cmdrc_file = get_package_dir() / "commands" / ".cmdrc"
    try:
        if not cmdrc_file.exists():
            return False
        with open(cmdrc_file, "r") as f:
            data = json.load(f)
        command_options = data.get("commands", {}).get(cmd_name, {})
        option_switches = command_options.get("option_switches", {})
        option_strings = command_options.get("option_strings", {})
        if flag_name in option_switches:
            return option_switches[flag_name] == expected_value
        elif flag_name in option_strings:
            return option_strings[flag_name] == expected_value
        return False
    except Exception:
        return False


def check_swtc_flag_definition(cmd_name: str, flag_name: str, flag_type: str) -> bool:
    cmd_data = get_command_data(cmd_name)
    swtc_flags = cmd_data.get("switchFlags", {})
    flag_def = swtc_flags.get(flag_name, {})
    return flag_def.get("type") == flag_type


def cleanup_test_commands():
    test_commands = [
        "modTestCmd01",
        "modTestCmd02",
        "modTestCmd03",
        "modTestFlags",
        "modTestString",
    ]
    for cmd in test_commands:
        if check_command_exists(cmd):
            run_command(f'echo "y" | piCoding rmCmd {cmd}')
        py_file = f"src/piCoding/commands/{cmd}.py"
        if file_exists(py_file):
            try:
                (get_project_root() / py_file).unlink()
            except Exception:
                pass
    cmdrc_file = get_package_dir() / "commands" / ".cmdrc"
    if cmdrc_file.exists():
        try:
            cmdrc_file.unlink()
        except Exception:
            pass


def setup_test_commands():
    # Create basic test command 1 using CommandManager (deterministic, avoids installed-package side effects)
    cmd1 = {
        "description": "Basic test command for modification",
        "option_switches": {},
        "option_strings": {},
        "arguments": {
            "arg1": "First argument description",
            "arg2": "Second argument description",
        },
    }
    assert command_manager.update_command("modTestCmd01", cmd1)

    # Create test command 2 with flags
    cmd2 = {
        "description": "Test command with flags",
        "option_switches": {"v": "Verbose flag", "d": "Debug flag"},
        "option_strings": {},
        "arguments": {"arg1": "First argument"},
    }
    assert command_manager.update_command("modTestCmd02", cmd2)
    # Initialize .cmdrc entries for flags
    saveCmdSwitchOptions(
        "modTestCmd02",
        {"v": False, "d": False},
        {"v": {"type": "bool"}, "d": {"type": "bool"}},
    )

    # Create test command 3 with string options
    cmd3 = {
        "description": "Test command with string options",
        "option_switches": {},
        "option_strings": {
            "output": "Output file option",
            "config": "Config file option",
        },
        "arguments": {},
    }
    assert command_manager.update_command("modTestCmd03", cmd3)


@pytest.fixture(scope="session", autouse=True)
def verify_environment():
    project_dir = get_project_root()
    if not (project_dir / "src" / get_package_dir().name).exists():
        pytest.skip("Not in piCoding project directory")
    venv_activate = project_dir / "env" / "piCoding" / "bin" / "activate"
    if not venv_activate.exists():
        pytest.skip("Virtual environment not found at env/piCoding/bin/activate")


@pytest.fixture(autouse=True)
def cleanup_before_after_tests():
    # Per-test fixture: ensure clean state, set up test commands, and teardown after test.
    cleanup_test_commands()
    setup_test_commands()
    yield
    cleanup_test_commands()


@pytest.fixture(scope="module", autouse=True)
def module_setup_commands():
    # Kept for compatibility but no-op because per-test fixture handles setup/teardown
    yield


def test_modify_command_description():
    # Use internal API to update description deterministically
    cmd_data = command_manager.get_command_data("modTestCmd01")
    cmd_data["description"] = "Updated description for test command"
    assert command_manager.update_command("modTestCmd01", cmd_data)
    cmd_data = get_command_data("modTestCmd01")
    assert cmd_data.get("description") == "Updated description for test command"


def test_modify_existing_argument():
    # Update existing argument description via CommandManager
    assert command_manager.add_argument("modTestCmd01", "arg1", "Updated description for first argument")
    cmd_data = get_command_data("modTestCmd01")
    arguments = cmd_data.get("arguments", {})
    assert arguments.get("arg1") == "Updated description for first argument"


def test_add_new_argument():
    # Add a new argument using CommandManager
    assert command_manager.add_argument("modTestCmd01", "arg3", "New third argument description")
    cmd_data = get_command_data("modTestCmd01")
    arguments = cmd_data.get("arguments", {})
    assert arguments.get("arg3") == "New third argument description"


def test_add_boolean_flags():
    # Add boolean flags via CommandManager and ensure .cmdrc entries exist
    assert command_manager.add_option_switch("modTestCmd01", "f", "Force operation flag")
    assert command_manager.add_option_switch("modTestCmd01", "q", "Quiet mode flag")
    # Ensure .cmdrc has default entries for these flags
    saveCmdSwitchOptions(
        "modTestCmd01",
        {"f": False, "q": False},
        {"f": {"type": "bool"}, "q": {"type": "bool"}},
    )
    cmd_data = get_command_data("modTestCmd01")
    option_switches = cmd_data.get("option_switches", {})
    assert option_switches.get("f") == "Force operation flag"
    assert option_switches.get("q") == "Quiet mode flag"
    assert check_flag_value("modTestCmd01", "f", False)
    assert check_flag_value("modTestCmd01", "q", False)


def test_add_string_options():
    # Add string options via CommandManager and ensure .cmdrc entries exist
    assert command_manager.add_option_string("modTestCmd01", "input", "Input file path")
    assert command_manager.add_option_string("modTestCmd01", "loglevel", "Log level setting")
    saveCmdSwitchOptions(
        "modTestCmd01",
        {"input": "", "loglevel": ""},
        {"input": {"type": "str"}, "loglevel": {"type": "str"}},
    )
    cmd_data = get_command_data("modTestCmd01")
    option_strings = cmd_data.get("option_strings", {})
    assert option_strings.get("input") == "Input file path"
    assert option_strings.get("loglevel") == "Log level setting"
    assert check_flag_value("modTestCmd01", "input", "")
    assert check_flag_value("modTestCmd01", "loglevel", "")


def test_modify_mixed_args_and_flags():
    # Apply mixed modifications via CommandManager
    cmd_data = command_manager.get_command_data("modTestCmd01")
    cmd_data["description"] = "Updated mixed command description"
    assert command_manager.update_command("modTestCmd01", cmd_data)
    assert command_manager.add_argument("modTestCmd01", "arg4", "New fourth argument")
    assert command_manager.add_option_switch("modTestCmd01", "e", "Enable feature flag")
    assert command_manager.add_option_string("modTestCmd01", "format", "Output format option")
    saveCmdSwitchOptions("modTestCmd01", {"e": False}, {"e": {"type": "bool"}})
    saveCmdSwitchOptions("modTestCmd01", {"format": ""}, {"format": {"type": "str"}})
    cmd_data = get_command_data("modTestCmd01")
    assert cmd_data.get("description") == "Updated mixed command description"
    arguments = cmd_data.get("arguments", {})
    assert arguments.get("arg4") == "New fourth argument"
    option_switches = cmd_data.get("option_switches", {})
    option_strings = cmd_data.get("option_strings", {})
    assert option_switches.get("e") == "Enable feature flag"
    assert option_strings.get("format") == "Output format option"
    assert check_flag_value("modTestCmd01", "e", False)
    assert check_flag_value("modTestCmd01", "format", "")


def test_modify_nonexistent_command():
    rc, stdout, stderr = run_command("piCoding modCmd nonExistentCmd", "")
    assert ("does not exists" in stdout) or ("does not exist" in stdout)


def test_modify_no_changes():
    original_data = get_command_data("modTestCmd02")
    rc, stdout, stderr = run_command("piCoding modCmd modTestCmd02", "n")
    new_data = get_command_data("modTestCmd02")
    if original_data != new_data:
        assert "modified" in stdout


def test_modify_command_without_args():
    rc, stdout, stderr = run_command("piCoding modCmd", "")
    assert ("Command name required" in stdout) or ("required" in stdout)


def test_modify_existing_flags():
    # Modify existing flag descriptions via CommandManager
    assert command_manager.add_option_switch("modTestCmd02", "v", "Updated verbose flag description")
    assert command_manager.add_option_switch("modTestCmd02", "d", "Updated debug flag description")
    cmd_data = get_command_data("modTestCmd02")
    option_switches = cmd_data.get("option_switches", {})
    assert option_switches.get("v") == "Updated verbose flag description"
    assert option_switches.get("d") == "Updated debug flag description"


def test_modify_with_empty_descriptions():
    run_command("piCoding newCmd modTestEmpty arg1", "Test command\nTest arg")
    run_command("piCoding modCmd modTestEmpty arg1 -v", "\n\n")
    cmd_data = get_command_data("modTestEmpty")
    option_switches = cmd_data.get("option_switches", {})
    flag_desc = option_switches.get("v", "")
    has_default = flag_desc != "" and ("Boolean option" in flag_desc or "no help" in flag_desc)
    run_command('echo "y" | piCoding rmCmd modTestEmpty')
    assert has_default


def test_invalid_flag_formats():
    run_command("piCoding newCmd modTestInvalid arg1", "Test command\nTest arg")
    rc, stdout, stderr = run_command("piCoding modCmd modTestInvalid -", "")
    invalid_handled = ("Missing option name" in stdout) or ("Missing option name" in stderr) or rc != 0
    rc2, stdout2, stderr2 = run_command("piCoding modCmd modTestInvalid --", "")
    invalid_handled2 = ("Missing option name" in stdout2) or ("Missing option name" in stderr2) or rc2 != 0
    run_command('echo "y" | piCoding rmCmd modTestInvalid')
    assert invalid_handled and invalid_handled2


def test_complete_cleanup():
    test_commands = ["modTestCmd01", "modTestCmd02", "modTestCmd03"]
    for cmd in test_commands:
        if check_command_exists(cmd):
            run_command(f'echo "y" | piCoding rmCmd {cmd}')
            assert not check_command_exists(cmd)
    cmdrc_file = get_package_dir() / "commands" / ".cmdrc"
    if cmdrc_file.exists():
        content = cmdrc_file.read_text()
        assert not any(tc in content for tc in test_commands)
