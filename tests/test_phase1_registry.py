"""Resolve registered lazy and inline wrapper imports without executing tools."""
import ast
import importlib
import inspect
import json
import textwrap
from pathlib import Path
import pytest
from core.register_tools import CANONICAL_TOOL_NAMES, EXPECTED_TOOL_COUNT, default_tool_registry


def test_registry_has_canonical_unique_public_names():
    names=default_tool_registry.list_tools()
    assert len(names)==len(set(names))==EXPECTED_TOOL_COUNT
    assert tuple(names)==CANONICAL_TOOL_NAMES


@pytest.mark.parametrize('name', default_tool_registry.list_tools())
def test_handler_and_schema_resolve(name):
    tool=default_tool_registry.get_tool(name)
    assert callable(tool.execute_func)
    inspect.signature(tool.execute_func)
    properties=tool.parameters.get('properties',{})
    assert set(tool.parameters.get('required',[])) <= set(properties)
    handler=tool.execute_func
    closure=inspect.getclosurevars(handler).nonlocals
    targets=[]
    if 'module_path' in closure:
        targets.append((closure['module_path'],closure['func_name']))
    else:
        tree=ast.parse(textwrap.dedent(inspect.getsource(handler)))
        for node in ast.walk(tree):
            if isinstance(node,ast.ImportFrom) and node.module:
                targets.extend((node.module,item.name) for item in node.names)
    resolved=[]
    for module,target in targets:
        value=getattr(importlib.import_module(module),target)
        if callable(value): inspect.signature(value)
        resolved.append(module+'.'+target)
    # Evidence records imports without pretending to exercise the wrapped operation.
    path=Path('phase1_registry_rows.json')
    try:
        rows=json.loads(path.read_text()) if path.exists() else {}
        rows[name]={'signature':str(inspect.signature(handler)),'targets':resolved,'risk':tool.risk_level.value,'schema':tool.parameters}
        path.write_text(json.dumps(rows,indent=2),encoding='utf-8')
    except OSError:
        pass
