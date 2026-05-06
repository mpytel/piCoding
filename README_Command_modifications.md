# piCoding
version - 0.1.0

A dynamic command-line tool for creating, modifying, and managing custom commands with interactive help and argument parsing.

## Overview

piCoding is a Python package that provides a framework for building extensible command-line applications. It allows you to dynamically create new commands, modify existing ones, and manage command arguments through an interactive interface.

## Features

- **Dynamic Command Creation**: Add new commands with custom arguments on-the-fly
- **Command-Specific Option Flags**: Create boolean and string option flags for commands
- **Persistent Flag Storage**: Command flags are automatically saved to `.piCodingrc` configuration file
- **Flag Toggle Syntax**: Use `+flag` and `-flag` syntax to enable/disable boolean flags
- **Multiple Code Templates**: Choose from different templates when creating commands (simple, class-based, asyncDef)
- **Interactive Help System**: Colored, formatted help text that adapts to terminal width
- **Command Management**: Modify or remove existing commands and their arguments
- **Flexible Argument Parsing**: Support for both string and integer arguments
- **Template-Based Code Generation**: Automatically generates Python files for new commands
- **JSON-Based Configuration**: Commands and their descriptions stored in JSON format
- **Comprehensive Test Runner**: A set of test are avaliable in a `src/piCoding/tests`. Run `pytest` to perform a smoke test.

## Installation

### From Source
```bash
git clone <repository-url>
cd piCoding
pip install -e .
```

### Using pip (if published)
```bash
pip install piCoding
```

## Usage

After installation, you can use the `piCoding` command from anywhere in your terminal:

```bash
piCoding --help
```

### Command Management

#### Create a New Command
```bash
piCoding newCmd mycommand "Description of my command"
```

#### Create a Command with Arguments
```bash
piCoding newCmd mycommand "Description" --args "arg1:str:Description of arg1" "arg2:int:Description of arg2"
```

#### Create a Command with Template
```bash
piCoding newCmd mycommand "Description" --template classCall
```

#### Modify an Existing Command
```bash
piCoding modCmd mycommand --description "New description"
piCoding modCmd mycommand --add-args "newarg:str:New argument description"
piCoding modCmd mycommand --remove-args newarg
```

#### Remove a Command
```bash
piCoding rmCmd mycommand
```

### Option Flags Management

#### Create Boolean Flags
```bash
piCoding newCmd mycommand "Description" --flags "verbose:bool:Enable verbose output"
```

#### Create String Flags
```bash
piCoding newCmd mycommand "Description" --flags "output:str:Output file path"
```

#### Use Flags in Commands
```bash
piCoding mycommand +verbose --output result.txt
piCoding mycommand -verbose  # Disable verbose flag
```

### Available Templates

1. **argCmdDef** (Default): Full-featured template with argument handling
2. **simple**: Minimal template for basic commands
3. **classCall**: Object-oriented template for structured commands
4. **asyncDef**: Async template for concurrent operations

## Project Structure

After installation, piCoding creates the following structure in your working directory:

```
piCoding/
├── pyproject.toml                  # Package configuration
├── pytest.ini                      # pytest configuration
├── README_Command_modifications.md # this file
├── README.md                       # basic README for spawned package to agment
└── src
    └──piCoding
    ├── main.py                                             # Entry point
    ├── classes/
    │   ├── argParse.py                                     # Argument parsing logic
    │   ├── CommandManager.py
    │   ├── optSwitches.py
    │   ├── SourceSyncer.py
    │   ├── TemplateSyncer.py
    │   ├── writeCLIPackage.py
    │   └── writePyProject.py
    │   └── optSwitches.py                                 # Option flag management
    ├── commands/
    │   ├── commands.json                                  # Command registry
    │   ├── cmdSwitchbord.py                               # Command disptcer
    │   ├── commands.py                                    # Command loading
    │   ├── newCmd.py                                      # Command creation
    │   ├── modCmd.py                                      # Command modification
    │   ├── rmCmd.py                                       # Command removal
    │   └── templates/                                     # Code templates
    │       ├── argCmdDef.py                               # Default template
    │       ├── simple.py                                  # Simple template
    │       ├── classCall.py                               # Class template
    │       └── asyncDef.py                                # Async template
    └── defs/
    │   ├── logIt.py                                       # Enhanced logging and colored output utilities
    │   ├── utilities.py                                   # Common utility functions
    │   ├── validation.py                                  # Input validation functions
    │   └── config.py                                      # Configuration management
    │   └── createzVirtualEnv.py                           # Helper function to create a virtual environment
    ├── proj_templates
    │   ├── classifiers_line.py
    │   ├── classifiers_template.py
    │   ├── pyproject_template.py
    │   └── README_template.py
    ├── templates
    │   └── piCoding
    │       ├── classes
    │       │   ├── argParse_template.py
    │       │   ├── CommandManager_template.py
    │       │   ├── optSwitches_template.py
    │       │   ├── SourceSyncer_template.py
    │       │   ├── TemplateSyncer_template.py
    │       │   ├── writeCLIPackage_template.py
    │       │   └── writePyProject_template.py
    │       ├── commands
    │       │   ├── .cmdrc
    │       │   ├── cmdOptSwitchbord_template.py
    │       │   ├── cmdSwitchbord_template.py
    │       │   ├── commands_template.json
    │       │   ├── commands_template.py
    │       │   ├── fileDiff_template.py
    │       │   ├── modCmd_template.py
    │       │   ├── newCmd_template.py
    │       │   ├── resetPi_template.py
    │       │   ├── rmCmd_template.py
    │       │   ├── showCmd_template.py
    │       │   ├── templates
    │       │   │   ├── argCmdDef_template.py
    │       │   │   ├── argDefTemplate_template.py
    │       │   │   ├── asyncDef_template.py
    │       │   │   ├── classCall_template.py
    │       │   │   └── simple_template.py
    │       │   └── tmplMgt_template.py
    │       ├── defs
    │       │   ├── config_template.py
    │       │   ├── createzVirtualEnv_template.py
    │       │   ├── logIt_template.py
    │       │   ├── utilities_template.py
    │       │   └── validation_template.py
    │       ├── main_template.py
    │       ├── README_Command_modifications_template.py
    │       ├── README_template.py
    │       └── tests
    │           ├── cleanup_test_artifacts_template.py
    │           ├── test_argCmdDef_roundtrip_template.py
    │           ├── test_modCmd_roundtrip_template.py
    │           ├── test_newCmd_roundtrip_template.py
    │           ├── test_rmCmd_roundtrip_template.py
    │           ├── test_showCmd_template.py
    │           └── utilities_for_test_template.py
    └── tests                                              # Test file
        ├── test_argCmdDef_roundtrip.py
        ├── test_modCmd_roundtrip.py
        ├── test_newCmd_roundtrip.py
        ├── test_rmCmd_roundtrip.py
        ├── test_showCmd.py
        └── utilities_for_test.py
```

## Configuration

piCoding uses two main configuration files:

### commands.json
Stores command definitions, arguments, flags, and metadata:

```json
{
  "commands": {
    "mycommand": {
      "description": "My custom command",
      "args": {
        "arg1": {
          "type": "str",
          "description": "First argument"
        }
      },
      "flags": {
        "verbose": {
          "type": "bool",
          "description": "Enable verbose output",
          "default": false
        }
      }
    }
  }
}
```

### .cmdrc
Stores user preferences and persistent flag values:

```json
{
  "option_switches": {},
  "option_strings": {},
  "commands": {
    "mycommand": {
      "option_switches": {
        "verbose": true
      },
      "option_strings": {
        "output": "/path/to/file"
      }
    }
  }
}
```

## Command File Templates
These templates are used to generate command files ready to modify my user of AI tools. Each struture has advantages and disadvantages depending of the type of methoud, system interations, and state condtions are required by the new command.

### argCmdDef Template
Full-featured template with comprehensive argument handling:
- Automatic help generation
- Argument validation
- Flag processing
- Error handling

### simple Template
Minimal template for basic commands:
- Basic structure
- Simple argument access
- Minimal boilerplate

### classCall Template
Object-oriented template:
- Class-based command structure
- Method organization
- State management

### asyncDef Template
Asynchronous template:
- Async/await support
- Concurrent operations
- Non-blocking execution

## Advanced Usage

### Complex Flag Scenarios
```bash
# Create command with multiple flag types
piCoding newCmd deploy "Deploy application" \
  --flags "env:str:Target environment" \
          "force:bool:Force deployment" \
          "rollback:bool:Enable rollback"

# Use the command with flags
piCoding deploy +force --env production
```

### Template Customization
Commands are generated from templates that can be customized by modifying the template files in the `commands/templates/` directory.

### Test Automation
```bash
# Run comprehensive test suite
pytest
```

## Troubleshooting

### Common Issues

1. **Command not found**: Ensure piCoding is installed and in your PATH
2. **Permission errors**: Check file permissions in the project directory
3. **JSON parsing errors**: Verify commands.json syntax
4. **Template errors**: Check template file syntax and variable substitution

### Debug Mode
Use verbose output for debugging:
```bash
piCoding <command> --verbose
```

### Log Files
piCoding maintains logs for debugging and audit purposes. Check the logs directory for detailed execution information.

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests for new functionality
5. Submit a pull request

## License

This project is licensed under the  - see the LICENSE file for details.

## Version History

- **0.1.0**: Current version with enhanced template system and comprehensive testing
- Previous versions: See CHANGELOG.md for detailed version history

## Support

For issues, questions, or contributions:
- Create an issue on the project repository
- Check the documentation for common solutions
- Review the test files for usage examples

---

*piCoding - Dynamic Command-Line Framework*
