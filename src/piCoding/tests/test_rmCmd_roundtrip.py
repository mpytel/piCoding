#!/usr/bin/env python3
"""Pytest-friendly refactor of rmCmd round trip tests.

These tests use the internal CommandManager API to deterministically create
and update command metadata and minimal command source files in
`src/<package>/commands/` so tests are reliable and do not depend on the
installed package in the venv.
"""

import json
from pathlib import Path
import pytest

from piCoding.classes.CommandManager import command_manager
from piCoding.classes.optSwitches import saveCmdSwitchOptions
from piCoding.tests.utilities_for_test import (
    run_command,
    get_project_root,
    get_package_dir,
    check_command_exists,
    get_command_data,
    file_exists,
    file_contains,
)


PACKAGE_DIR = get_package_dir()
print(f"****** Using package directory: {PACKAGE_DIR}")
COMMANDS_DIR = PACKAGE_DIR / "commands"


def _write_command_file(cmd_name: str, cmd_json: dict):
    """Write a minimal Python command file containing a commandJsonDict.

    This lets tests assert that the source file exists and contains
    switchFlags/commandJsonDict fragments when necessary.
    """
    file_path = COMMANDS_DIR / f"{cmd_name}.py"
    content = f"""# Auto-generated test command file for {cmd_name}
commandJsonDict = {json.dumps({cmd_name: cmd_json}, indent=2)}

def {cmd_name}(argParse):
    print('Executing {cmd_name}')
"""
    file_path.write_text(content)


def check_flag_in_piCodingrc(cmd_name: str, flag_name: str) -> bool:
    cmdrc_file = COMMANDS_DIR / ".cmdrc"
    try:
        with open(cmdrc_file, "r") as f:
            data = json.load(f)
            command_options = data.get("commands", {}).get(cmd_name, {})
            option_switches = command_options.get("option_switches", {})
            option_strings = command_options.get("option_strings", {})
            return flag_name in option_switches or flag_name in option_strings
    except Exception:
        return False


def file_contains_flag(file_path: str, flag_name: str) -> bool:
    full_path = get_project_root() / file_path
    try:
        with open(full_path, "r") as f:
            content = f.read()
            return flag_name in content and "switchFlags" in content
    except Exception:
        return False


def check_swtc_flag_definition(cmd_name: str, flag_name: str, flag_type: str) -> bool:
    cmd_data = get_command_data(cmd_name)
    option_switches = cmd_data.get("option_switches", {})
    option_strings = cmd_data.get("option_strings", {})
    if flag_type in ("bool", "boolean") and flag_name in option_switches:
        return True
    if flag_type == "string" and flag_name in option_strings:
        return True
    swtc_flags = cmd_data.get("switchFlags", {})
    flag_def = swtc_flags.get(flag_name, {})
    return flag_def.get("type") == flag_type


def cleanup_commands(cmds=None):
    if cmds is None:
        cmds = ["rmTestCmd01", "rmTestCmd02", "testVerify"]
    # remove commands from commands.json and delete files
    for c in cmds:
        try:
            command_manager.remove_command(c)
        except Exception:
            pass
        # remove .py file
        p = COMMANDS_DIR / f"{c}.py"
        if p.exists():
            try:
                p.unlink()
            except Exception:
                pass
    # clean .cmdrc entries
    for c in cmds:
        try:
            command_manager.remove_cmdrc_flag(c, "dummy")
        except Exception:
            # remove_cmdrc_flag expects actual flag names; use save to wipe cmd entry
            try:
                cmdrc = command_manager.get_cmdrc_data()
                if "commands" in cmdrc and c in cmdrc["commands"]:
                    del cmdrc["commands"][c]
                    command_manager.save_cmdrc_data(cmdrc)
            except Exception:
                pass


@pytest.fixture(autouse=True)
def setup_commands():
    # Provide a fresh baseline for each test and clean up afterwards
    cleanup_commands()

    cmd1 = {
        "description": "RM test command",
        "option_switches": {},
        "option_strings": {},
        "arguments": {"arg1": "First test argument", "arg2": "Second test argument"},
    }
    command_manager.update_command("rmTestCmd01", cmd1)
    _write_command_file("rmTestCmd01", cmd1)

    cmd2 = {
        "description": "RM test command 2",
        "option_switches": {},
        "option_strings": {},
        "arguments": {},
    }
    command_manager.update_command("rmTestCmd02", cmd2)
    _write_command_file("rmTestCmd02", cmd2)

    yield

    cleanup_commands()


def test_create_command():
    # Baseline created by fixture
    assert check_command_exists("rmTestCmd01")
    assert file_exists("src/piCoding/commands/rmTestCmd01.py")


def test_add_flags_and_arguments():
    # Add flags
    assert command_manager.add_option_switch("rmTestCmd01", "verbose", "Verbose output flag")
    assert command_manager.add_option_switch("rmTestCmd01", "debug", "Debug mode flag")
    # Add args (idempotent - they may exist from fixture)
    assert command_manager.add_argument("rmTestCmd01", "arg1", "First test argument")
    assert command_manager.add_argument("rmTestCmd01", "arg2", "Second test argument")

    # Ensure .cmdrc entries exist and default to False
    saveCmdSwitchOptions(
        "rmTestCmd01",
        {"verbose": False, "debug": False},
        {"verbose": {"type": "bool"}, "debug": {"type": "bool"}},
    )

    verbose_ok = check_swtc_flag_definition("rmTestCmd01", "verbose", "bool")
    debug_ok = check_swtc_flag_definition("rmTestCmd01", "debug", "bool")
    verbose_piCodingrc = check_flag_in_piCodingrc("rmTestCmd01", "verbose")
    debug_piCodingrc = check_flag_in_piCodingrc("rmTestCmd01", "debug")

    cmd_data = get_command_data("rmTestCmd01")
    arguments = cmd_data.get("arguments", {})
    assert "arg1" in arguments and "arg2" in arguments
    assert verbose_ok and debug_ok and verbose_piCodingrc and debug_piCodingrc


def test_remove_regular_argument():
    # Remove arg1
    assert command_manager.remove_argument("rmTestCmd01", "arg1")

    cmd_data = get_command_data("rmTestCmd01")
    arguments = cmd_data.get("arguments", {})
    assert "arg1" not in arguments
    assert "arg2" in arguments
    assert file_exists("src/piCoding/commands/rmTestCmd01.py")


def test_remove_swtc_flag():
    # Add flag then remove it to simulate flow
    assert command_manager.add_option_switch("rmTestCmd01", "verbose", "Verbose flag")
    saveCmdSwitchOptions("rmTestCmd01", {"verbose": False}, {"verbose": {"type": "bool"}})
    # remove_flag_from_all_locations may return False when legacy storage isn't present;
    # we check the effective removal results instead of relying on the boolean return.
    _ = command_manager.remove_flag_from_all_locations("rmTestCmd01", "verbose")

    verbose_removed_json = not check_swtc_flag_definition("rmTestCmd01", "verbose", "bool")
    verbose_removed_piCodingrc = not check_flag_in_piCodingrc("rmTestCmd01", "verbose")
    verbose_removed_source = not file_contains_flag("src/piCoding/commands/rmTestCmd01.py", "verbose")

    # other items should remain
    assert verbose_removed_json and verbose_removed_piCodingrc and verbose_removed_source


def test_remove_remaining_items():
    # Ensure arg2 exists then remove it
    assert command_manager.add_argument("rmTestCmd01", "arg2", "Second test argument")
    assert command_manager.add_option_switch("rmTestCmd01", "debug", "Debug flag")
    saveCmdSwitchOptions("rmTestCmd01", {"debug": False}, {"debug": {"type": "bool"}})

    assert command_manager.remove_argument("rmTestCmd01", "arg2")
    _ = command_manager.remove_flag_from_all_locations("rmTestCmd01", "debug")

    cmd_data = get_command_data("rmTestCmd01")
    assert "arg2" not in cmd_data.get("arguments", {})
    assert not check_swtc_flag_definition("rmTestCmd01", "debug", "bool")
    assert file_exists("src/piCoding/commands/rmTestCmd01.py")
    assert check_command_exists("rmTestCmd01")


# here for remo
# pytest -q src/piCoding/n_tests/test_rmCmd_roundtrip.py::test_template_system_cleanup -r s


def test_template_system_cleanup():
    cmd_name = "testVerify"

    # create new command using simple template
    input_text = "\nTest command\nTest arg\nOutput option\n"
    theCmd = f"piCoding newCmd {cmd_name} arg1 --output --template=simple<<INTXT{input_text}INTXT"
    rc, out, err = run_command(theCmd)
    assert rc == 0

    # track the command
    rc, out, err = run_command(f"piCoding tmplMgt track src/piCoding/commands/{cmd_name}.py")
    assert rc == 0

    # verify command is tracked
    assert check_in_gentemp_sync_data(cmd_name)
    # verify command is in commands.json
    assert check_in_commands_json_dict(cmd_name)

    # remove the command
    rc, out, err = run_command(f'echo "y" | piCoding rmCmd {cmd_name}')
    assert rc == 0

    # force removal of command from gentemp_sync_data using status command
    rc, out, err = run_command("piCoding tmplMgt status")
    assert rc == 0

    # verify command is removed from commands.json
    assert not check_in_commands_json_dict(cmd_name)
    # verify command is removed from genTempSyncData
    assert not check_in_gentemp_sync_data(cmd_name)


def check_in_gentemp_sync_data(cmd_name: str) -> bool:
    sync_data_path = get_project_root() / "genTempSyncData.json"
    try:
        with open(sync_data_path, "r") as f:
            return cmd_name in f.read()
    except Exception:
        return False


def check_in_commands_json_dict(cmd_name: str) -> bool:
    template_path = get_project_root() / "src" / "piCoding" / "commands" / "commands.json"
    try:
        print(f"Checking for {cmd_name} in {template_path}")
        content = template_path.read_text()
        dict_start = content.find(cmd_name)
        if dict_start == -1:
            return False
        return f'"{cmd_name}":' in content
    except Exception:
        return False


# here for remo
