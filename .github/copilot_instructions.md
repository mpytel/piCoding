# GitHub Copilot Instructions for piCoding system development

## Specific Copilot Chat Instructions

**I-1)** When copilot creates a new shell, for code modification or testing piCoding, copilot WILL run `source env/piCoding/bin/activate` to set the vertual environment. All subsequent piCoding commands will NOT included this source command.

**I-2)** Small focused changes can be implimented automaticly. If rather large refactoring is reqiured, work with the programmer on the disign change before implement and code changes.

**I-3)** Copilot WILL explain back piCoding concepts before implementing changes.

**I-4)** Copilot MUST NOT perform any automated testing without asking the Programmer to proceed.

**I-6)** Copilot CAN provide a list of CLI command to run, but the Programmer WILL execute them in a sperate zsh shell and paste results into the Copilot chat.

**I-7)** Intentional or accidental misspellings in code and documentation ("fraimwork", "challanges", "experance") WILL be encouterd. Copilot will point this out so it can be corrected. piFraimwork is such a case and piFramework is not.

For detailed implementation and piCoding framework information, see `copilot_instructions_cmd2packs_pi.md`.