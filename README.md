#!/usr/bin/python
# -*- coding: utf-8 -*-
from string import Template
from textwrap import dedent

README_template = Template(dedent("""# piCoding
version: 0.1.0

A command line interface package for developers to build upon.

**The framework for adding/modifying piCoding commands is discribed in README_Command_modifications.md**

## Overview
TBD

## Installation
### From Source
```bash
git clone <repository-url>
cd piCoding
pip install -e .
```
"""))