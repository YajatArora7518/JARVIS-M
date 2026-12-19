"""Pycparser 3 replaced PLY tables with a recursive descent parser."""
from PyInstaller.utils.hooks import check_requirement

hiddenimports = [] if check_requirement("pycparser>=3") else [
    "pycparser.lextab", "pycparser.yacctab"
]
