"""Isolated AST execution of unchanged functions with synthetic dependencies."""
import ast
import logging
from pathlib import Path
import sys
import time
from types import SimpleNamespace, ModuleType
from typing import Any, Dict

ROOT=Path(__file__).resolve().parents[1]
def extract(file, name):
    tree=ast.parse((ROOT/file).read_text(encoding='utf-8-sig'))
    node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name)
    namespace={'Dict':Dict,'Any':Any,'logger':logging.getLogger('audit'),'time':time}
    exec(compile(ast.Module(body=[node],type_ignores=[]),file,'exec'),namespace)
    return namespace[name],namespace

registry=ModuleType('core.register_tools')
registry.default_tool_registry=SimpleNamespace(get_tool=lambda n: True,execute_tool=lambda *a,**k:SimpleNamespace(success=False,message='synthetic denial'))
sys.modules['core.register_tools']=registry
macro,_=extract('agent/macros.py','run_macro')
result=macro(SimpleNamespace(get_macro=lambda n:{'name':'fixture','steps':[{'tool':'denied'}]}),'fixture')
assert result['success'] is True
print('CONFIRMED: macro reports success after synthetic failed tool')
workflow,_=extract('agent/workflow_engine.py','run_workflow')
step=SimpleNamespace(step_number=1,status='',result=None,condition='',max_retries=1,tool_name='denied',parameters={})
wf=SimpleNamespace(name='fixture',steps=[step],run_count=0)
result=workflow(SimpleNamespace(get_workflow=lambda n:wf,_save_workflows=lambda:None),'fixture')
assert result['success'] is True
print('CONFIRMED: workflow reports success after synthetic failed tool')
search,ns=extract('actions/browser_search.py','search_in_browser')
sentinel=SimpleNamespace(run=lambda value,**kwargs:value)
module=ModuleType('actions.browser_automation');module.browser_automation_engine=sentinel
sys.modules['actions.browser_automation']=module
ns['_search']=lambda query,limit,browser,engine:engine
assert search('fixture',engine='bing') is sentinel
print('CONFIRMED: browser engine string replaced with automation object')
for file,name,field in [('core/tool_registry.py','execute','timeout'),('agent/workflow_engine.py','run_workflow','timeout_seconds')]:
    tree=ast.parse((ROOT/file).read_text(encoding='utf-8-sig'))
    node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name)
    assert not any(isinstance(n,ast.Attribute) and n.attr==field for n in ast.walk(node))
    print('STATIC: '+file+' '+name+' does not read '+field)
