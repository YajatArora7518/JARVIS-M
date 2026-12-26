"""Executed only by guarded disposable Phase 0.2 harness."""
import importlib
import inspect
import json
from core.register_tools import default_tool_registry
rows=[]
for name in default_tool_registry.list_tools():
    tool=default_tool_registry.get_tool(name)
    f=tool.execute_func
    closure=dict(zip(f.__code__.co_freevars,[c.cell_contents for c in (f.__closure__ or [])])) if hasattr(f,'__code__') else {}
    module=closure.get('module_path'); target=closure.get('func_name')
    row={'tool':name,'module':module,'target':target,'schema':tool.parameters}
    try:
        if module:
            handler=getattr(importlib.import_module(module),target)
            row.update(status='RESOLVED' if callable(handler) else 'NOT_CALLABLE',signature=str(inspect.signature(handler)))
        else: row.update(status='WRAPPER_ONLY',signature=str(inspect.signature(f)))
    except Exception as exc: row.update(status='BLOCKED_IMPORT',error=type(exc).__name__+': '+str(exc))
    rows.append(row)
print('AUDIT_JSON:'+json.dumps({'registry':rows}))
