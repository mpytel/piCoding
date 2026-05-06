# GitHub Copilot Instructions for piCoding piCoding use

## Project Overview

**piCoding** is a sophisticated command-line framework built on `piCoding` for creating, modifying, and managing custom commands with advanced template management and peer-to-peer synchronization capabilities. This project has evolved into a mature ecosystem featuring dynamic command generation, comprehensive template management, and strategic peer-to-peer template sharing with the broader piCoding ecosystem. When a new trmplate is recived from a peer or root piCoding pythpm package, it can be used to make a replacement copy of the source code file it represents.

**Current Status:** piCoding has successfully demonstrated end-to-end template transfer capabilities with piCoding, enabling derived packages like 'hc001' to be generated with full functionality. The project is now positioned as a foundation for the next-generation piCoding-beta framework.

## Important Features

- **Spawn (`tmplMgt spawn`) behavior & example:**
  - Example usage: `piCoding tmplMgt spawn hc001 +t +d +g --zone=~/cm2p_spawn`
  - The `--zone` option is read from option-strings (double-hyphen args). Tilde (`~`) is expanded. If the specified zone directory does not exist the user is prompted (via `safe_input`) to create it; if confirmed the directory is created and used as the spawn base. Absolute zones are enforced: spawn only creates packages under the chosen base.

- **Option-strings persistence:** Option-strings such as `--zone` are persisted into `src/piCoding/commands/.cmdrc` under `commands.<cmd>.option_strings` using the new helper `saveCmdStrOptions` (see `src/piCoding/classes/optSwitches.py`). This makes repeated spawns or runs more convenient.

- **genTempSyncData.json & template tracking improvements:**
  - `writeCLIPackage` now writes `tempFileName` entries as absolute paths that point to the originating package and guarantees a `tempMD5` entry for every tracked template (falls back to the MD5 of an empty string when a source is missing).
  - A migration/normalization script is available at `scripts/normalize_tempFileNames.py` to convert legacy `tempFileName` entries to the canonical form expected by the updated sync logic.
  - Transfer behavior is conservative: only `newTemplates/` files that map to tracked template entries are transferred back; orphan files in `newTemplates/` are ignored and logged to avoid accidental propagation.

- **Tests and package test-runner behavior:** 
  - A set of test are avaliable in a `src/piCoding/tests`. Run `pytest` to perform a smoke test.

- **Where to find the new helpers & scripts:**
  - `safe_input` — `src/piCoding/defs/utilities.py`
  - `saveCmdStrOptions` — `src/piCoding/classes/optSwitches.py`
  - Migration script — `scripts/normalize_tempFileNames.py`

Note: It's recommended to run the migration script to normalize existing `genTempSyncData.json` files before performing large sync/transfer operations across derived packages.

## Project Structure
Current structure reflects mature template management and peer-to-peer capabilities:
```
piCoding/
├── src/piCoding/ 
│   ├── main.py                     # Entry point - calls cmdSwitchbord
│   ├── classes/
│   │   ├── argParse.py             # Enhanced argument parsing logic
│   │   ├── CommandManager.py       # Centralized command management system
│   │   └── optSwitches.py          # Option flag management and .piCodingrc file handling
│   ├── commands/
│   │   ├── commands.json           # Central command registry and metadata
│   │   ├── cmdOptSwitchbord.py     # Command dispatcher/router for command line options
│   │   ├── cmdSwitchbord.py        # Command dispatcher/router
│   │   ├── commands.py             # Command loading and management
│   │   ├── fileDiff.py             # Use difflib to compare two files
│   │   ├── newCmd.py               # Create new commands
│   │   ├── modCmd.py               # Modify existing commands
│   │   ├── rmCmd.py                # Remove commands
│   │   ├── showCmd.py              # Display command information
│   │   ├── tmplMgt.py              # Advanced Template Management System
│   │   ├── genCode.py              # Code generation utilities
│   │   ├── germSeed.py             # Seed management for piCoding ecosystem
│   │   ├── resetPi.py              # Reset and cleanup utilities
│   │   └── templates/              # Code generation templates
│   │       ├── argCmdDef.py        # Default template with argument handling
│   │       ├── argDefTemplate.py   # Argument handling function template
│   │       ├── simple.py           # Minimal template
│   │       ├── classCall.py        # OOP template
│   │       └── asyncDef.py         # Async template
│   ├── defs/
│   │   ├── logIt.py                # Enhanced logging and colored output utilities
│   │   ├── utilities.py            # Common utility functions
│   │   ├── validation.py           # Input validation functions
│   │   └── config.py               # Configuration management
├── tests/  
│   ├── test_newCmd_roundtrip.py    # Tests for command creation
│   ├── test_modCmd_roundtrip.py    # Tests for command modification
│   ├── test_rmCmd_roundtrip.py     # Tests for command removal
│   ├── test_argCmdDef_roundtrip.py # Template-specific tests
│   └── test_showCmd.py             # Command display tests
│   └── utilities_for_test.py       # Shared utility methods used by tests
├── newTemplates/                   # Generated templates for peer-to-peer sharing
│   ├── src/                        # Template directory structure mirrors source
│   ├── tests/                      # Template test files
│   └── .github/                    # Template GitHub configurations
├── piSeeds/                        # Seed files for piCoding ecosystem
├── piGerms/                        # Germ management for piCoding development
├── genTempSyncData.json            # Advanced template tracking with doNotTrack support
├── pyproject.toml                  # Package configuration
├── README_Command_modifications.md # Command modification functionality
├── README.md                       # Package functionality overview
├── .github/
│   ├── copilot_instructions_cmd2packs_pi.md  # This file
│   └── adv_P2P_roadmap.md          # Strategic roadmap for peer-to-peer enhancements
└── .gitignore
```
## Core Concepts

### I1) Critical Instruction - Use Pi Commands, Not Manual Modifications
**ALWAYS use piCoding commands to manipulate piCoding project files instead of manual edits or bash scripts.**

**✅ CORRECT APPROACH:**
- Use `piCoding newCmd <name>` to create commands
- Use `piCoding modCmd <command> <arg>` to modify command descriptions  
- Use `piCoding tmplMgt track <file>` to add files to template management
- Use `piCoding tmplMgt notrack <pattern>` to exclude files from tracking
- Use `piCoding rmCmd <command>` to remove commands properly

**❌ AVOID:**
- Manual editing of `commands.json`
- Direct file creation/deletion in `src/piCoding/commands/`
- Bash scripts that bypass piCoding's command management
- Manual modifications without using piCoding's tracking system

**WHY:** Pi maintains internal consistency through its command management system, tracks file changes via MD5 checksums, and ensures proper template synchronization with the piCoding ecosystem. Manual modifications can break this sophisticated tracking and synchronization system.

### Virtual Environment
- piCoding is operated from the package base directory where the env directory lives
- Use `source env/piCoding/bin/activate` or `. env/piCoding/bin/activate`
- During the package generation process `pip install -e .` was executed
- Bash syntax executes piCoding commands `. env/piCoding/bin/activate && piCoding -h`
- `. env/piCoding/bin/activate &&` may be omitted with subsequent command in the same shell

### Advanced Template Management System
piCoding features a sophisticated template management system for peer-to-peer sharing with the piCoding ecosystem:

**Template Operations:**
- **`piCoding tmplMgt track <file>`** - Track files for template generation
- **`piCoding tmplMgt untrack <file>`** - Remove files from tracking or doNotTrack list
- **`piCoding tmplMgt notrack <file>`** - Add files to doNotTrack exclusion list  
- **`piCoding tmplMgt sync`** - Synchronize tracked files that have changes
- **`piCoding tmplMgt trans`** - Transfer templates to piCoding (with auto-directory creation)
- **`piCoding tmplMgt listFiles <type> [directory]`** - List files by category with directory filtering
  - Types: `tracked`, `untracked`, `notTracked`, `new`
  - Directory filtering: `src`, `.github`, `root`, specific paths

**Template Tracking System:**
- **genTempSyncData.json**: Comprehensive tracking of 34+ files with MD5 checksums
- **doNotTrack list**: Explicit exclusion of files like genTempSyncData.json, commands.json
- **Directory structure preservation**: Templates maintain source directory hierarchy
- **Bidirectional synchronization**: Proven transfer capabilities with piCoding

### Peer-to-Peer Template Ecosystem
piCoding participates in a broader peer-to-peer template sharing ecosystem:

**Validated Workflow:**
1. **Template Generation**: piCoding creates templates in `newTemplates/` directory
2. **Peer Transfer**: Templates transferred to piCoding with directory structure intact
3. **Package Derivation**: piCoding uses piCoding templates to generate new packages (e.g., 'hc001')
4. **Full Functionality**: Derived packages inherit complete piCoding functionality

**Strategic Position:**
- **Foundation for piCoding-beta**: piCoding serves as reference implementation
- **Template Quality Assurance**: 178+ tracked files ensure comprehensive coverage
- **Ecosystem Leadership**: Advanced features like directory filtering and conflict resolution

### Command Types and Templates
piCoding supports multiple command templates for different use cases:

1. **argCmdDef** (Default template) - Full-featured command with argument handling
2. **simple** - Minimal template for basic commands  
3. **classCall** - Object-oriented template for structured commands
4. **asyncDef** - Async template for concurrent operations

All templates are integrated with the template management system for peer-to-peer sharing.

### Command Management Flow
1. **Creation**: `newCmd` creates commands from templates
2. **Modification**: `modCmd` updates existing commands
3. **Removal**: `rmCmd` cleans up commands and their dependencies
4. **Testing**: Run the package's test-runner to validate functionality with various scenarios

### Configuration System
- **commands.json**: Central registry storing all command definitions and metadata
- **.piCodingrc**: User preferences file (generated at runtime)
- **Template variables**: Dynamic substitution using `${variable}` syntax

### Unconventional Persistence Storage Model
piCoding uses an unconventional approach for boolean flags that differs from standard CLI conventions:

**Standard CLI Convention:**
- `-flag` typically enables a feature (sets to true)
- `--no-flag` typically disables a feature (sets to false)

**Pi System Convention:**
- **`-d`** = silence **OFF** (d=false) - **prompts for user input**
- **`+d`** = silence **ON** (d=true) - **uses default values silently**

This inverted logic applies to all boolean flags in the piCoding system:
- **Minus (`-`) flags** = turn the feature **OFF** (false state)
- **Plus (`+`) flags** = turn the feature **ON** (true state)

**Examples:**
```bash
piCoding newCmd myCmd arg1 arg2 -d    # Will prompt for descriptions (silence OFF)
piCoding newCmd myCmd arg1 arg2 +d    # Will use defaults silently (silence ON)
```

**Important:** This unconventional model must be understood when:
- Implementing new commands with boolean flags
- Documenting command usage
- Writing tests for flag behavior
- Training users on the piCoding CLI interface

The persistence aspect means that flag states can be stored in `.piCodingrc` and maintain their inverted logic across sessions.

### Option Strings vs Option Switches
The piCoding system distinguishes between two types of command-line options:

**Option Strings (Double Hyphen `--`):**
- Use double hyphen prefix: `--option`
- Accept and store string values
- Examples: `--template argCmdDef`, `--output filename.json`
- Syntax: `--optionname value` or `--optionname=value`

**Option Switches (Single Hyphen `-`):**
- Use single hyphen prefix: `-switch`
- Boolean flags that store true/false states
- Examples: `-d`, `-v`, `-h`
- Syntax: `-switchname` (no value required)
- Follow the unconventional persistence model (minus=OFF, plus=ON)

**Key Distinctions:**
- **`--option`** = Stores a string value (option string)
- **`-switch`** = Stores a boolean state (option switch)
- **Double hyphen** = Value storage
- **Single hyphen** = State toggle

**Examples:**
```bash
piCoding newCmd myCmd --template classCall -d     # --template is option string, -d is option switch
piCoding modCmd existingCmd --help verbose +v     # --help is option string, +v is option switch
```

This distinction is crucial for:
- Argument parsing implementation
- Command definition in commands.json
- User interface consistency
- Template generation and validation

## Key Features

### Advanced Template Management System
piCoding features comprehensive template management capabilities:

**Template Lifecycle Management:**
- **Automatic Template Generation**: Creates templates from tracked source files
- **Directory Structure Preservation**: Maintains source hierarchy in template output
- **MD5-based Change Detection**: Tracks file modifications for intelligent synchronization
- **Conflict Resolution**: Handles template conflicts and version management
- **Bidirectional Synchronization**: Proven peer-to-peer template sharing

**Template Organization:**
- **Filtered Listing**: Directory-based filtering for organized template views
- **Exclusion Management**: doNotTrack system for explicit file exclusions
- **Professional Formatting**: Consistent color-coded output with modification dates
- **Comprehensive Tracking**: 34+ files tracked across complete project structure

### Peer-to-Peer Ecosystem Integration
**Validated Integration with piCoding:**
- **End-to-End Template Transfer**: Successfully transfers templates to piCoding
- **Package Generation**: Enables creation of derived packages (e.g., 'hc001' package)
- **Full Functionality Inheritance**: Derived packages maintain complete piCoding capabilities
- **Test Suite Compatibility**: All roundtrip tests pass in derived packages

### Dynamic Command Generation
Commands are generated from templates with sophisticated variable substitution:
- **Package-specific Variables**: Automatic substitution for package name, version
- **Template Inheritance**: Advanced template hierarchy and extension
- **Context-aware Generation**: Templates adapt to package-specific contexts
- **Quality Assurance**: Comprehensive test coverage for all generated commands

### Centralized Command Management
**CommandManager System:**
- **Unified Command Interface**: Centralized management of all command operations
- **Advanced Argument Processing**: Sophisticated handling of multi-argument commands
- **Error Recovery**: Robust error handling with informative feedback
- **Dynamic Loading**: Runtime command discovery and execution

### Interactive Help System
- **Colored Terminal Output**: Enhanced ANSI color support for better UX
- **Context-sensitive Help**: Intelligent help system for each command
- **Professional Formatting**: Consistent styling across all command outputs
- **Multi-level Help**: Command, argument, and option-level help documentation
- Context-sensitive help for each command
- Argument validation and error reporting

### Extensible Architecture
- Template-based command creation
- Plugin-style command loading
- Modular structure supporting easy extensions

## Development Guidelines

### Code Style
- Use f-strings for string formatting where possible
- Follow PEP 8 naming conventions
- Add docstrings to all classes and functions
- Use type hints for function parameters and return values

### Error Handling
- Implement graceful error handling with informative messages
- Use colored output for errors and warnings
- Validate user inputs thoroughly

### Testing
- Write comprehensive tests for each command type
- Test round-trip scenarios (create → modify → remove)
- Validate template generation and substitution
- Test error conditions and edge cases

### Template Development
- Templates are used to send changes to piCoding generated files back to piCoding for use by other derived packages
- Templates are generated using the `piCoding tmplMgt sync` command
- Use clear variable naming with `${variable}` syntax for substitution placeholders
- Use escaped variable naming `${variable}` when a template contains a template
- Include comprehensive help text and examples
- Test templates with various parameter combinations

## Common Tasks

### Template Management Operations

#### Tracking Files for Template Generation
```bash
# Track individual files
piCoding tmplMgt track src/piCoding/commands/newfile.py

# Track multiple files
piCoding tmplMgt track file1.py file2.py file3.py

# Track by keyword (finds associated files)
piCoding tmplMgt track newCmd
```

#### Managing Template Exclusions
```bash
# Add files to doNotTrack list
piCoding tmplMgt notrack temp_file.py debug_output.log

# Remove files from tracking or doNotTrack
piCoding tmplMgt untrack old_file.py

# List files in doNotTrack
piCoding tmplMgt listFiles notTracked
```

#### Template Synchronization and Transfer
```bash
# Synchronize tracked files that have changed
piCoding tmplMgt sync

# Transfer templates to piCoding (auto-creates directories)
piCoding tmplMgt trans

# View template status
piCoding tmplMgt status
```

#### Advanced File Listing
```bash
# List all tracked files
piCoding tmplMgt listFiles tracked

# List tracked files in specific directory
piCoding tmplMgt listFiles tracked src
piCoding tmplMgt listFiles tracked tests

# List untracked files (candidates for tracking)
piCoding tmplMgt listFiles untracked

# List new template files
piCoding tmplMgt listFiles new

# Directory filtering works with all list types
piCoding tmplMgt listFiles untracked commands
piCoding tmplMgt listFiles new src/classes
```

#### Template Quality Assurance
```bash
# Detailed file discovery report
piCoding tmplMgt scanFiles

# View comprehensive status
piCoding tmplMgt status src/piCoding/commands/specific_file.py
```

### Adding New Commands
1. Create command using template: `piCoding newCmd cmdname arg1 arg2`
2. Implement command logic in generated file
3. Track for template sharing: `piCoding tmplMgt track src/piCoding/commands/cmdname.py`
4. Test functionality: run the package's test-runner
5. Synchronize templates: `piCoding tmplMgt sync`
6. Transfer to ecosystem: `piCoding tmplMgt trans`

### Modifying Templates
1. Update source files as needed
2. Verify tracking status: `piCoding tmplMgt listFiles tracked`
3. Synchronize changes: `piCoding tmplMgt sync`
4. Test template generation: Check `newTemplates/` directory
5. Transfer updates: `piCoding tmplMgt trans`
6. Validate in derived packages

### Managing Project Evolution
1. **Regular Synchronization**: `piCoding tmplMgt sync` after significant changes
2. **Template Auditing**: `piCoding tmplMgt listFiles untracked` to find new candidates
3. **Exclusion Management**: `piCoding tmplMgt notrack` for temporary/debug files
4. **Peer Ecosystem Updates**: `piCoding tmplMgt trans` to share improvements

### Working with Derived Packages
1. **Generate New Package**: Use piCoding with piCoding templates
2. **Verify Functionality**: Run test suites in derived package
3. **Contribute Improvements**: Track new features and transfer back
4. **Maintain Synchronization**: Regular template updates between peers

### Debugging Issues
1. Check `commands.json` for command definitions
2. Verify template syntax and variables
3. Review log output for errors
4. Test with various input scenarios
5. Check file permissions and paths

## Architecture Notes

### Command Processing Pipeline
1. **argParse.py** - Parses command-line arguments
2. **cmdSwitchbord.py** - Routes to appropriate command handler
3. **commands.py** - Loads and manages command definitions
4. **Individual command files** - Execute specific functionality

### Template System
- Templates use Python's `string.Template` class
- Variable substitution with `${variable}` syntax
- Support for conditional logic and loops
- Extensible template inheritance

### Configuration Management
- Runtime configuration in `.piCodingrc`
- Command metadata in `commands.json`
- Template-specific settings per command type
- Advanced template tracking in `genTempSyncData.json`

## Strategic Position and Roadmap

### Current Achievement Status
piCoding has successfully achieved several strategic milestones:

**✅ Template Management Maturity:**
- 34+ files tracked with comprehensive MD5-based change detection
- Sophisticated directory filtering and exclusion management
- Proven bidirectional template transfer capabilities
- Professional-grade formatting and user experience

**✅ Peer-to-Peer Ecosystem Validation:**
- Successful template transfer to piCoding framework
- Derived package generation (hc001 package) with full functionality
- Complete test suite compatibility (45 test cases passing)
- End-to-end workflow validation from development to deployment

**✅ Advanced Command Management:**
- Centralized CommandManager architecture
- Multi-argument command processing
- Robust error handling and user feedback
- Extensible template system with inheritance

### Strategic Roadmap Integration
piCoding serves as the foundational reference implementation for the **piCoding-beta ecosystem** outlined in `.github/adv_P2P_roadmap.md`:

**Phase 1 Contributions:**
- **PeerPackageManager**: piCoding demonstrates mature peer package interaction
- **Template Registry**: Proven template tracking and synchronization
- **Conflict Resolution**: Working implementation of template version management

**Phase 2 Readiness:**
- **Information Graph Foundation**: Template tracking provides basis for advanced analytics
- **Evolution Tracking**: MD5-based change detection enables sophisticated lineage tracking
- **Usage Pattern Analysis**: Comprehensive file tracking supports future AI integration

**piCoding-beta Development Path:**
1. **Current piCoding (alpha)**: Mature template management and peer-to-peer capabilities
2. **piCoding-beta**: Enhanced peer-to-peer framework (utilizing piCoding templates)
3. **piCoding-beta**: Next-generation implementation built on mature piCoding-beta foundation

### Technical Leadership
piCoding has established technical leadership in several areas:

**Template Management Innovation:**
- Directory structure preservation in template generation
- Intelligent exclusion system with doNotTrack functionality  
- Professional formatting with color-coded output and modification timestamps
- Multi-level filtering capabilities (directory, type, status)

**Peer-to-Peer Architecture:**
- Proven template transfer workflow with automatic directory creation
- Sophisticated file tracking with MD5 checksums and metadata
- Successful integration testing with external package generation
- Quality assurance through comprehensive test suite validation

**Ecosystem Integration:**
- Foundation for advanced peer-to-peer template sharing
- Reference implementation for piCoding ecosystem standards
- Strategic platform for future AI-enhanced template management

This framework represents a mature, production-ready system that has successfully demonstrated end-to-end peer-to-peer template sharing capabilities. When working with piCoding, focus on:
- Clean separation of concerns
- Comprehensive error handling
- Thorough testing coverage
- Clear documentation and examples
- Consistent coding patterns across all modules
