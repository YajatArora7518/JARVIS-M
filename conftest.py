"""Collect diagnostic scripts without running their live actions at import time.

Every original script remains a collected, executable item. They run under the
same external-operation guard as automated tests, in their own Python process.
Unconfigured live prerequisites fail visibly; they are never skipped or passed.
"""
from pathlib import Path
import subprocess
import sys
import pytest


class DiagnosticScript(pytest.Module):
    def collect(self):
        yield DiagnosticExecution.from_parent(self, name='script_execution')


class DiagnosticExecution(pytest.Item):
    def runtest(self):
        runner=Path(__file__).parent/'tools'/'phase1_test_runner.py'
        command=[sys.executable,'-B',str(runner),'--child','--script',str(self.path)]
        try:
            result=subprocess.run(command,cwd=runner.parent.parent,capture_output=True,
                                  text=True,encoding='utf-8',errors='replace',timeout=20)
        except subprocess.TimeoutExpired as exc:
            raise AssertionError('LIVE_SCRIPT_TIMEOUT: bounded diagnostic did not complete; not accepted') from exc
        assert result.returncode == 0, result.stdout[-6000:]+'\n'+result.stderr[-3000:]


def pytest_pycollect_makemodule(module_path,parent):
    root=Path(__file__).parent
    if module_path.parent in {root/'scripts',root/'scratch'}:
        return DiagnosticScript.from_parent(parent,path=module_path)
