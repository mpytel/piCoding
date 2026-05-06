#!/usr/bin/python
# -*- coding: utf-8 -*-
from textwrap import dedent
from string import Template

pyproject_template = Template(
    dedent(
        """[project]

name = "${packName}"
version = "${version}"
description = "${packName} related project"
readme = "${readme}"
license = {text = "${license}"}
authors = [
{name = "${authors}", email = "${authorsEmail}"}
]
maintainers = [
{name = "${authors}", email = "${authorsEmail}"}
]
dependencies = [
    "devtools==0.12.2",
    "pytest==9.0.3",
    "black==26.3.1",
    "prompt_toolkit==3.0.52",
    "setuptools==82.0.1"
]

[build-system]
requires = ["setuptools==82.0.1", "wheel"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["src"]
[project.scripts]
${packName} = "${packName}.main:main"
"""
    )
)
