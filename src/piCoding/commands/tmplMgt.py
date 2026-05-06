# Generated using classCall template
import os
import sys
import inspect

from ..defs.logIt import printIt, label, cStr, color
from ..defs.utilities import split_args, safe_input, is_valid_path_syntax
from .commands import Commands
from ..classes.optSwitches import getCmdSwitchOptions, saveCmdStrOptions
from ..classes.TemplateSyncer import TemplateSyncer
from ..classes.SourceSyncer import SourceSyncer

commandJsonDict = {
    "tmplMgt": {
        "description": "piCoding template management for transferring new or modified command files with supporting files back to an editable install of comPackage, and spawning new derivative packages",
        "option_switches": {
            "black": "Use +black to enable and -black to disable, tracked python file formatting before template generation, and the new template after generation.",
            "force": "Force template generation even if files are not modified.",
            "test": "Run tests on the spawned package to verify it works properly (spawn command only)",
            "defaults": "Use default values for all prompts (spawn command only)",
            "GenTempSyncDataWrite": "Write genTempSyncData.json file for tracking generated files (spawn command only)",
            "d": "Use defult values for spawning new packages.",
            "g": "Write genTempSyncData.json file for tracking generated files.",
            "t": "Run tests on the generated package to verify it works properly",
        },
        "option_strings": {"zone": "Directory to spawn new package in."},
        "arguments": {
            "status": "Show status of all tracked files",
            "scanFiles": "Show detailed file discovery report including exclusions",
            "listFiles": "List files by category: tracked, untracked, noTracked, or new",
            "sync": "Synchronize all tracked files that have changes",
            "trans": "Transfer new templates back to piCoding or check template alignment with 'chkTmpl'",
            "listNew": "List current set of templates",
            "track": "Track file or files using glob patterns for template sync (e.g., 'file.py', 'dir/*.py', 'dir/**/*.py')",
            "untrack": "Remove a template from being tracked",
            "spawn": "Create a new derivative package using piCoding templates (use with +d, +g, +t switches)",
            "push": "Write source files from tracked templates (use optional path to limit)",
        },
    }
}


class tmplMgtCommand:
    def __init__(self, argParse):
        self.argParse = argParse
        self.cmdObj = Commands()
        self.commands = self.cmdObj.commands
        self.args = argParse.args
        self.theCmd = self.args.commands[0]
        self.theArgNames = list(self.commands[self.theCmd].keys())
        self.theArgs: list[str] = self.args.arguments

        self.module = sys.modules[__name__]

    def execute(self):
        """Main execution method for tmplMgt command"""

        if len(self.theArgs) == 0:
            printIt("No arguments provided", label.WARN)
            return

        theArgs, optArgs = split_args(self.theArgs, [])

        argIndex = 0
        while argIndex < len(theArgs):
            anArg = theArgs[argIndex]
            method_name = str(anArg)
            # Check for direct function matches first
            if hasattr(self.module, method_name):
                # Store original arguments length to detect if arguments were consumed
                original_args = theArgs[:]

                # Dynamically calls use handle_ prefix to map to methods.
                getattr(self.module, method_name)(self.argParse)

                # Handle special cases where functions consume multiple arguments
                if method_name == "listFiles":
                    # listFiles consumes up to 2 additional arguments (type and optional directory filter)
                    # Skip to after all consumed arguments
                    remaining_args = len(theArgs) - argIndex - 1  # How many args are left after current
                    if remaining_args >= 2:
                        # Both type and directory_filter provided
                        argIndex += 3  # Skip listFiles, type, and directory_filter
                    elif remaining_args >= 1:
                        # Only type provided
                        argIndex += 2  # Skip listFiles and type
                    else:
                        # No additional args
                        argIndex += 1  # Skip just listFiles
                elif method_name == "trans":
                    # trans can consume 1 additional argument (chkTmpl)
                    remaining_args = len(theArgs) - argIndex - 1  # How many args are left after current
                    if remaining_args >= 1:
                        argIndex += 2  # Skip trans and chkTmpl
                    else:
                        argIndex += 1  # Skip just trans
                elif method_name in ["untrack", "track", "notrack", "push"]:
                    # untrack, track, and notrack consume all remaining arguments as filenames
                    # Skip to end of arguments since they process all remaining args
                    argIndex = len(theArgs)
                elif method_name == "spawn":
                    # spawn consumes 1 additional argument (project name)
                    remaining_args = len(theArgs) - argIndex - 1
                    if remaining_args >= 1:
                        argIndex += 2  # Skip spawn and project_name
                    else:
                        argIndex += 1  # Skip just spawn
                else:
                    argIndex += 1
            elif is_valid_path_syntax(method_name):
                argIndex += 1
            else:
                # Invalid function name - provide helpful warning
                valid_functions = [
                    "status",
                    "scanFiles",
                    "listFiles",
                    "sync",
                    "trans",
                    "track",
                    "untrack",
                    "notrack",
                    "spawn",
                    "push",
                ]
                printIt(f"Unknown tmplMgt function: '{method_name}'", label.WARN)
                printIt(
                    f"Valid tmplMgt functions are: {', '.join(valid_functions)}",
                    label.INFO,
                )
                argIndex += 1

    def get_external_helpers(self):
        """Gets and returns the names of all module-level functions."""

        # 1. Get all members (attributes) of the current module
        all_members = inspect.getmembers(self.module)

        # 2. Filter the members
        function_names = [
            name
            for name, obj in all_members
            if inspect.isfunction(obj)
            and obj.__module__
            == __name__  # Check if it's a function object  # Ensure it's defined in THIS file, not imported
            # Exclude internal/special functions like __init__
            and not name.startswith("_")
            # Exclude methods of the tmplMgt function
            and not name == "tmplMgt"
            # Optionally exclude the method doing the lookup
            and obj != self.get_external_helpers
        ]

        return function_names


def tmplMgt(argParse):
    """Entry point for tmplMgt command"""
    command_instance = tmplMgtCommand(argParse)
    command_instance.execute()


def status(argParse):
    """Show status of all tracked files or files matching patterns"""
    syncer = TemplateSyncer(argParse)

    args = argParse.args
    theArgs = args.arguments
    theArgs, optArgs = split_args(theArgs, ["status"])

    file_patterns = []
    for arg in theArgs:
        file_patterns.append(arg)

    if file_patterns:
        printIt(
            f"Showing status for files matching patterns: {', '.join(file_patterns)}",
            label.INFO,
        )

    syncer.show_status(file_patterns if file_patterns else None)


def sync(argParse):
    syncer = TemplateSyncer(argParse)

    args = argParse.args
    theArgs = args.arguments
    theArgs, optArgs = split_args(theArgs, ["sync"])

    file_patterns = []
    for arg in theArgs:
        printIt(f"arg: {arg}", label.DEBUG)
        file_patterns.append(arg)

    if file_patterns:
        printIt(
            f"Generating templates for files matching patterns: {', '.join(file_patterns)}",
            label.INFO,
        )

    syncer.sync_all_files(file_patterns if file_patterns else None)


def listFiles(argParse):
    """Unified list command for different file categories"""
    syncer = TemplateSyncer(argParse)

    args = argParse.args
    theArgs = args.arguments
    theArgs, optArgs = split_args(theArgs, ["listFiles"])

    if len(theArgs) == 0:
        # Default to showing help
        printIt("Usage: piCoding tmplMgt listFiles <type>", label.INFO)
        printIt("Available types:", label.INFO)
        printIt(f"  {cStr('tracked', color.GREEN)}   - Show all tracked files", label.INFO)
        printIt(
            f"  {cStr('untracked', color.CYAN)} - Show files that could be tracked but aren't",
            label.INFO,
        )
        printIt(
            f"  {cStr('noTracked', color.YELLOW)} - Show files in doNotTrack list",
            label.INFO,
        )
        printIt(
            f"  {cStr('new', color.MAGENTA)}       - Show generated template files",
            label.INFO,
        )
        printIt(f"  all       - Show all file types", label.INFO)
        response = safe_input("List all files? (y/n) [y]: ").strip().lower()
        if len(response) == 0 or response[0] == "y":
            syncer.list_all_files()
        else:
            printIt("Aborting listFiles. Please specify a type.", label.INFO)
        return

    list_type = theArgs[0].lower()
    directory_filter = theArgs[1] if len(theArgs) > 1 else None

    if list_type in ["tracked", "tk", "trackedFiles", "tracked-files"]:
        syncer.list_tracked_files(directory_filter)
    elif list_type in ["untracked", "utk", "untrackedFiles", "untracked-files"]:
        syncer.list_untracked_files(directory_filter)
    elif list_type in ["notracked", "notk", "nottracked", "not-tracked"]:
        syncer.list_not_tracked_files(directory_filter)
    elif list_type in ["new", "newFiles", "new-files"]:
        syncer.list_new_files(directory_filter)
    else:
        printIt(f"Unknown list type: {list_type}", label.WARN)
        printIt("Valid types: tracked, untracked, noTracked, new", label.INFO)


def trans(argParse):
    """Transfer templates or check template alignment

    Usage:
        piCoding tmplMgt trans                      # Transfer all templates to default location
        piCoding tmplMgt trans chkTmpl              # Check template alignment
        piCoding tmplMgt trans template.py          # Transfer specific template
        piCoding tmplMgt trans --dest /path/to/dir  # Transfer to custom destination
    """
    syncer = TemplateSyncer(argParse)

    args = argParse.args
    theArgs = args.arguments
    theArgs, optArgs = split_args(theArgs, ["trans"])

    option_strings = getattr(argParse, "cmd_options", {}) or {}
    destination_dir = option_strings.get("dest")

    # Check if chkTmpl argument is provided
    if len(theArgs) > 0 and theArgs[0].lower() in [
        "chktmpl",
        "checktmpl",
        "check",
        "chk",
    ]:
        syncer.check_template_alignment()
    else:
        # Allow an optional path argument to transfer a single template file.
        # Example: piCoding tmplMgt trans .github/copilot_instructions_template.py
        template_arg = theArgs[0] if len(theArgs) > 0 else None
        syncer.transfer_templates(template_arg)  # , destination_dir)


def scanFiles(argParse):
    """Show detailed file discovery report including exclusions"""
    syncer = TemplateSyncer(argParse)

    printIt(f"\n{cStr('File Discovery Scan Report', color.BLUE)}", label.INDENT)
    print("-" * 80)

    # Run discovery in verbose mode
    untracked_files = syncer._discover_untracked_files(verbose=True)

    printIt(f"\n{cStr('Summary:', color.GREEN)}", label.INDENT)
    printIt(f"Untracked files found: {len(untracked_files)}", label.INDENT)

    if untracked_files:
        printIt(f"\n{cStr('Untracked Files:', color.CYAN)}", label.INDENT)
        for file_path in untracked_files:
            rel_path = os.path.relpath(file_path, syncer.project_root)
            printIt(f"{rel_path}", label.INDENT)

    # discover modified files
    modified_files = syncer._discover_modified_files()
    printIt(f"\n{cStr('Modified Files:', color.YELLOW)}", label.INDENT)
    if modified_files:
        for file_path in modified_files:
            rel_path = os.path.relpath(file_path, syncer.project_root)
            printIt(f"{rel_path}", label.INDENT)
    else:
        printIt(f"No modified files", label.INDENT)


def track(argParse):
    syncer = TemplateSyncer(argParse)
    syncer.track_template()


def untrack(argParse):
    syncer = TemplateSyncer(argParse)
    syncer.untrack_template()


def notrack(argParse):
    syncer = TemplateSyncer(argParse)
    syncer.notrack_file()


def spawn(argParse):
    """Create a new piCoding-derived package using piCoding templates"""

    args = argParse.args
    theArgs = args.arguments
    theArgs, optArgs = split_args(theArgs, ["spawn"])
    option_strings = getattr(argParse, "cmd_options", {}) or {}
    targetZone = option_strings.get("zone")

    # Get command switches using the switch system
    cmd_flags = getCmdSwitchOptions("tmplMgt")
    option_switches = cmd_flags.get("option_switches", {})
    test_mode = option_switches.get("t", False)
    use_defaults = option_switches.get("d", False)
    gen_temp_sync_data = option_switches.get("g", False)

    # Get project name from arguments (after removing spawn)
    if not theArgs:
        printIt("No directory name specified for 'spawn' action", label.ERROR)
        printIt("Usage: piCoding tmplMgt spawn <dir-name> [+d] [+g] [+t]", label.INFO)
        return

    target_dir = theArgs[0]

    # Establish spawn directory
    target_base = ""
    if targetZone:
        # Handle tilde expansion for user home directory
        if "~" in targetZone:
            targetZone = os.path.expanduser(targetZone)

        if os.path.exists(targetZone) and os.path.isdir(targetZone):
            # Ask for confirmation using safe_input
            response = (
                safe_input(f"Use '{targetZone}' as the base directory for spawning packages? (y/n): ").strip().lower()
            )
            if len(response) == 0 or response[0] != "y":
                printIt(
                    "Aborting spawn. Please specify a different zone or use the default.",
                    label.INFO,
                )
                return
            target_base = targetZone
        else:
            # Offer to create the specified zone directory rather than failing outright
            response = safe_input(f"Zone '{targetZone}' does not exist. Create it? (y/n): ").strip().lower()
            if len(response) > 0 and response[0] == "y":
                try:
                    os.makedirs(targetZone, exist_ok=True)
                    printIt(f"Created zone directory: {targetZone}", label.INFO)
                    target_base = targetZone
                except Exception as e:
                    printIt(f"ERROR: Could not create zone '{targetZone}': {e}", label.ERROR)
                    return
            else:
                printIt(
                    f"Aborting spawn. Specified zone '{targetZone}' not available.",
                    label.ERROR,
                )
                return
    else:
        target_base = os.path.expanduser("~/cm2p_spawn")
        if not os.path.exists(target_base):
            printIt(f"Creating target base directory: {target_base}", label.INFO)
            os.makedirs(target_base, exist_ok=True)
        printIt(
            f"No zone specified. Using default target directory for spawning packages.\n{target_base}",
            label.INFO,
        )

    # Handle both relative and absolute paths
    if os.path.isabs(target_dir):
        if not target_dir.startswith(target_base):
            printIt(f"ERROR: spawn can only create packages in {target_base}", label.ERROR)
            return
        project_name = os.path.basename(target_dir)
        parent_dir = os.path.dirname(target_dir)
    else:
        # Relative path - create under target_base
        project_name = target_dir
        parent_dir = target_base
        target_dir = os.path.join(target_base, project_name)

    # Store original working directory before any operations
    original_cwd = os.getcwd()

    try:
        # Ensure parent directory exists
        os.makedirs(parent_dir, exist_ok=True)

        # Change to parent directory
        os.chdir(parent_dir)

        # Use the ensure_and_cd_to_directory function to create and cd to target
        success = ensure_and_cd_to_directory(project_name)
        if not success:
            printIt(f"Failed to create or access directory: {target_dir}", label.ERROR)
            return

        # Now we're in the target directory - proceed with package creation
        printIt(f"Creating package '{project_name}' in {os.getcwd()}", label.INFO)

        # Import the required classes from the local piCoding package
        from ..classes.writePyProject import writePyProject
        from ..defs.createzVirtualEnv import createzVirtualEnv
        from ..defs.utilities import commitGitRepo, installModule

        # Create the package using piCoding classes
        fields = writePyProject(use_defaults, gen_temp_sync_data_write=False)

        # Update the name field to use our project name
        fields["name"] = project_name

        # Write CLI package structure
        from ..classes.writeCLIPackage import writeCLIPackage

        writeCLIPackage(fields, gen_temp_sync_data)

        # Create virtual environment
        createzVirtualEnv(fields)

        # Initialize git if requested
        if fields.get("git_initialized") == "True":
            commitGitRepo("finalize package setup")

        # Install modules
        installModuleList = [
            "--upgrade pip",
            "-e .",
            "devtools",
            "pytest",
            "black",
            "prompt_toolkit",
        ]
        for module in installModuleList:
            installModule(project_name, module)

        # Run tests if requested
        if test_mode:
            printIt(f"Running tests on {project_name} package", label.INFO)
            test_result = test_generated_package(project_name)
            if test_result:
                printIt("✅ All tests passed!", label.INFO)
            else:
                printIt("❌ Some tests failed!", label.ERROR)

        # Show completion message
        printIt(f"*** {project_name} package created successfully ***", label.INFO)
        printIt(f"Location: {os.getcwd()}", label.INFO)
        printIt(f"Activate environment: . env/{project_name}/bin/activate", label.INFO)
        printIt(f"Install package: pip install -e .", label.INFO)

        if gen_temp_sync_data:
            printIt(
                "*** genTempSyncData.json file written for template tracking ***",
                label.INFO,
            )

        saveCmdStrOptions("tmplMgt", option_strings)

        printIt(f"cd {target_dir}", label.IMPORT)

    except Exception as e:
        printIt(f"Error creating package: {e}", label.ERROR)
        import traceback

        traceback.print_exc()

    finally:
        # Always restore original working directory
        os.chdir(original_cwd)


def pull(argParse):
    """Pull tracked files from another package's newTemplates directory

    Usage:
        piCoding tmplMgt pull /path/to/source/package
    """
    syncer = SourceSyncer(argParse)

    args = argParse.args
    theArgs = args.arguments
    theArgs, optArgs = split_args(theArgs, ["pull"])

    if len(theArgs) < 1:
        printIt("Error: Please provide the source package path", label.ERROR)
        printIt("Usage: piCoding tmplMgt pull /path/to/source/package", label.INFO)
        return

    source_package_path = theArgs[0]
    syncer.pull_tracked_files(source_package_path)


def push(argParse):
    """Generate source files from templates. When called without arguments,
    all tracked source files will be overwritten from their templates. If a
    template path or pattern is provided, only matching templates will be used.

    Usage:
      piCoding tmplMgt push                           # Push all templates
      piCoding tmplMgt push template.py               # Push specific template
      piCoding tmplMgt push --target /path/to/target  # Push to target directory
    """
    syncer = SourceSyncer(argParse)

    args = argParse.args
    theArgs = args.arguments
    force = getCmdSwitchOptions("tmplMgt").get("option_switches", {}).get("force", False)
    theArgs, optArgs = split_args(theArgs, ["push"])

    option_strings = getattr(argParse, "cmd_options", {}) or {}
    target_dir = option_strings.get("target")

    patterns: list[str] = []
    for a in theArgs:
        patterns.append(a)

    if patterns:
        printIt(
            f"Generating source files for templates matching: {', '.join(patterns)}",
            label.INFO,
        )
        syncer.push_tracked_files(force, patterns, target_dir)
    else:
        if target_dir:
            printIt(f"Generating source files to target directory: {target_dir}", label.INFO)
        else:
            printIt("Generating source files for all tracked templates", label.INFO)
        syncer.push_tracked_files(force, None, target_dir)


def ensure_and_cd_to_directory(target_dir_name: str) -> bool:
    """
    Checks if a target directory exists in the current working directory.
    If it exists, changes the current working directory to it.
    If it does not exist, creates the directory and then changes the working directory to it.

    Args:
        target_dir_name: The name of the target directory (e.g., "my_project").

    Returns:
        True if the operation was successful, False otherwise.
    """
    from pathlib import Path

    # Get the current working directory
    current_cwd = os.getcwd()
    current_cwd_path = Path(current_cwd)
    target_path = current_cwd_path.joinpath(target_dir_name)

    try:
        # Check if the directory already exists
        if target_path.is_dir():
            files = list(target_path.iterdir())
            if len(files) == 0:
                if current_cwd_path.stem != target_dir_name:
                    os.chdir(target_path)
                    printIt(f"Changed working directory to: {os.getcwd()}", label.INFO)
            else:
                printIt(f"Directory exists and contains files: {target_path}", label.WARN)
                return False
        else:
            # Directory does not exist, create it
            os.makedirs(target_path)
            os.chdir(target_path)
            printIt(f"Created and changed to directory: {os.getcwd()}", label.INFO)
        return True
    except OSError as e:
        printIt(
            f"Error: Could not process directory '{target_dir_name}'. Reason: {e}",
            label.ERROR,
        )
        return False


def test_generated_package(project_name: str) -> bool:
    """
    Test the generated package to ensure it works properly.
    Simplified version of the test from piCoding main.py
    """
    import subprocess
    import shutil
    from pathlib import Path

    test_passed = True

    try:
        # Test 1: Check if virtual environment was created
        printIt("🔍 Test 1: Checking virtual environment...", label.INFO)
        venv_path = Path(f"env/{project_name}")
        if venv_path.exists():
            printIt(f"  ✅ Virtual environment created at {venv_path}", label.INFO)
        else:
            printIt(f"  ❌ Virtual environment not found at {venv_path}", label.ERROR)
            test_passed = False

        # Test 2: Check if package structure was created
        printIt("🔍 Test 2: Checking package structure...", label.INFO)
        required_dirs = [
            f"src/{project_name}",
            f"src/{project_name}/commands",
            f"src/{project_name}/classes",
            f"src/{project_name}/defs",
        ]

        for dir_path in required_dirs:
            if Path(dir_path).exists():
                printIt(f"  ✅ Directory {dir_path} exists", label.INFO)
            else:
                printIt(f"  ❌ Directory {dir_path} missing", label.ERROR)
                test_passed = False

        # Test 3: Check if key files were created
        printIt("🔍 Test 3: Checking key files...", label.INFO)
        required_files = [
            f"src/{project_name}/main.py",
            f"src/{project_name}/defs/logIt.py",
            f"src/{project_name}/classes/argParse.py",
            f"src/{project_name}/commands/commands.py",
            "pyproject.toml",
        ]

        for file_path in required_files:
            if Path(file_path).exists():
                printIt(f"  ✅ File {file_path} exists", label.INFO)
            else:
                printIt(f"  ❌ File {file_path} missing", label.ERROR)
                test_passed = False

        # Test 4: Install and test basic functionality
        printIt("🔍 Test 4: Testing package functionality...", label.INFO)
        try:
            activate_cmd = f". env/{project_name}/bin/activate"
            install_cmd = f"{activate_cmd} && pip install -e . --quiet"

            result = subprocess.run(install_cmd, shell=True, capture_output=True, text=True)
            if result.returncode == 0:
                printIt("  ✅ Package installed successfully", label.INFO)

                # Test help command
                help_cmd = f"{activate_cmd} && {project_name} -h"
                result = subprocess.run(help_cmd, shell=True, capture_output=True, text=True)
                if result.returncode == 0:
                    printIt("  ✅ Help command works", label.INFO)
                else:
                    printIt(
                        "  ⚠️  Help command may have issues but package is functional",
                        label.WARN,
                    )
            else:
                printIt(f"  ❌ Package installation failed: {result.stderr}", label.ERROR)
                test_passed = False

        except Exception as e:
            printIt(f"  ❌ Package testing failed: {e}", label.ERROR)
            test_passed = False

    except Exception as e:
        printIt(f"❌ Test execution failed: {e}", label.ERROR)
        test_passed = False

    return test_passed
