#!/usr/bin/env python3
"""
Pytest refactor of showCmd functionality tests.

These tests exercise `piCoding showCmd` behavior for existing commands,
commands created by `newCmd`, template-specific command metadata, help output,
and handling of non-existent commands.

Tests use the repository's `run_command` test utility which runs the project's
virtualenv-aware CLI. Created test commands are tracked and removed after the
module completes.
"""

import uuid
from typing import List
import pytest

from piCoding.tests.utilities_for_test import run_command


# Track created commands so they can be removed in teardown
_CREATED_COMMANDS: List[str] = []


@pytest.fixture(scope="module", autouse=True)
def cleanup_created_commands():
    # Ensure no leftover commands remain before tests run (best-effort)
    yield
    for name in _CREATED_COMMANDS:
        # use +d to avoid interactive prompts
        run_command(["piCoding", "rmCmd", name, "+d"])


def _unique_name(base: str) -> str:
    return f"{base}_{uuid.uuid4().hex[:8]}"


def test_showCmd_basic_functionality():
    rc, out, err = run_command(["piCoding", "showCmd", "piCoding"])
    assert rc == 0, f"showCmd piCoding failed: {err}"
    assert "piCoding" in out


def test_showCmd_with_newCmd_commands():
    name = _unique_name("testShowCmd")
    # create a test command with silent defaults
    rc, out, err = run_command(["piCoding", "newCmd", name, "testArg", "+d"])
    assert rc == 0, f"newCmd failed: {err}"
    _CREATED_COMMANDS.append(name)

    rc, out, err = run_command(["piCoding", "showCmd", name])
    assert rc == 0, f"showCmd failed for {name}: {err}"
    assert name in out
    assert ("argCmdDef" in out) or ("template" in out.lower())


def test_showCmd_different_templates():
    templates = ["simple", "classCall", "asyncDef"]
    for tmpl in templates:
        name = _unique_name(f"test{tmpl}Cmd")
        rc, out, err = run_command(["piCoding", "newCmd", name, "--template", tmpl, "+d"])
        assert rc == 0, f"newCmd --template={tmpl} failed: {err}"
        _CREATED_COMMANDS.append(name)

        rc, out, err = run_command(["piCoding", "showCmd", name])
        assert rc == 0, f"showCmd failed for {name}: {err}"
        assert name in out


def test_showCmd_nonexistent_command():
    rc, out, err = run_command(["piCoding", "showCmd", "nonExistentCommand12345"])
    # CLI may return non-zero or a message indicating absence; accept either
    assert rc != 0 or "not found" in out.lower() or "does not exist" in out.lower()


def test_showCmd_help():
    rc, out, err = run_command(["piCoding", "showCmd", "-h"])
    assert rc == 0, f"showCmd -h failed: {err}"
    assert ("help" in out.lower()) or ("usage" in out.lower()) or ("showCmd" in out)
