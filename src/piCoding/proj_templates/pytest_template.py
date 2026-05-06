#!/usr/bin/python
# -*- coding: utf-8 -*-
from textwrap import dedent
from string import Template

pytest_template = Template(
    dedent("""# pytest.ini
[pytest]
# Directories listed here will not be searched for tests
norecursedirs = 
    .git
    .env
    build
    src/${packName}/newTemplates
    src/${packName}/templates
 """)
)