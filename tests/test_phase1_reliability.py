"""Actual registry/workflow logic with synthetic external handlers only."""
import asyncio
import threading
import time
from unittest.mock import patch
import pytest
from core.tool_registry import Tool, ToolRegistry, ToolResult
from core.security import SecurityManager, RiskLevel
from agent.macros import MacroManager
from agent.workflow_engine import WorkflowEngine


@pytest.fixture(autouse=True)
def isolate_browser_search():
    # These tests install explicit transport mocks, including the function under test.
    yield


@pytest.fixture
def managers(tmp_path, monkeypatch):
    monkeypatch.setattr('agent.macros.MACROS_FILE', tmp_path / 'macros.json')
    monkeypatch.setattr('agent.workflow_engine.WORKFLOWS_FILE', tmp_path / 'workflows.json')
    return MacroManager(), WorkflowEngine()


@pytest.mark.parametrize('output,expected', [
    ({'success': False}, 'FAILED'), ({'success': True, 'verified': False}, 'UNKNOWN'),
    (None, 'UNKNOWN'), ({'success': 'false'}, 'UNKNOWN'),
    ({'success': False, 'status': 'CANCELLED'}, 'CANCELLED'),
    ({'success': False, 'status': 'BLOCKED'}, 'BLOCKED'),
    ('Requested; completion not established', 'UNKNOWN'),
])
@pytest.mark.parametrize('kind', ['macro', 'workflow'])
def test_failed_step_stops_dependency(managers, output, expected, kind):
    macro, workflow = managers
    called = []
    registry = ToolRegistry()
    registry.register(Tool('first', '', {}, handler=lambda p: output))
    registry.register(Tool('second', '', {}, handler=lambda p: called.append(1)))
    steps = [{'tool': 'first'}, {'tool': 'second'}]
    macro.create_macro('test', '', steps)
    workflow.create_workflow('test', '', steps)
    with patch('core.register_tools.default_tool_registry', registry):
        result = macro.run_macro('test') if kind == 'macro' else workflow.run_workflow('test')
    assert not result['success']
    assert result['failure_status'] == expected
    assert result['failed_step'] == 1
    assert result['steps'][1]['status'] == 'BLOCKED'
    assert called == []


def test_partial_completion_and_exception_no_retry(managers):
    macro, workflow = managers
    calls = []
    def broken(p):
        calls.append(1)
        raise ValueError('synthetic failure')
    registry = ToolRegistry()
    registry.register(Tool('ok', '', {}, handler=lambda p: {'success': True, 'verified': True}))
    registry.register(Tool('bad', '', {}, handler=broken, risk_level=RiskLevel.LOW))
    workflow.create_workflow('test', '', [{'tool':'ok'}, {'tool':'bad', 'max_retries':5}, {'tool':'ok'}])
    with patch('core.register_tools.default_tool_registry', registry):
        result = workflow.run_workflow('test')
    assert result['status'] == 'PARTIALLY_COMPLETED'
    assert result['failed_step'] == 2 and result['failure_status'] == 'FAILED'
    assert calls == [1]


def test_timeout_bounds_wait_and_reports_continuing_worker():
    release, finished = threading.Event(), threading.Event()
    def slow(p):
        release.wait(2)
        finished.set()
        return {'success': True}
    tool = Tool('slow', '', {}, handler=slow, timeout=.03)
    try:
        start = time.monotonic()
        result = tool.execute({})
        assert time.monotonic() - start < .5
        assert not result.success and result.status == 'TIMED_OUT'
        assert result.data['execution_may_continue'] is True
    finally:
        release.set()
        assert finished.wait(1)


def test_workflow_timeout_stops_late_dependencies(managers):
    _, workflow = managers
    release, done = threading.Event(), threading.Event()
    calls = []
    def slow(p):
        release.wait(2)
        done.set()
        return {'success': True}
    registry = ToolRegistry()
    registry.register(Tool('slow', '', {}, handler=slow))
    registry.register(Tool('next', '', {}, handler=lambda p: calls.append(1)))
    workflow.create_workflow('test', '', [{'tool':'slow','timeout_seconds':.03}, {'tool':'next'}])
    try:
        with patch('core.register_tools.default_tool_registry', registry):
            result = workflow.run_workflow('test')
        assert not result['success'] and result['failure_status'] == 'TIMED_OUT'
    finally:
        release.set()
        assert done.wait(1)
    assert calls == []


def test_denied_action_never_invokes_handler():
    called = []
    registry = ToolRegistry(SecurityManager(lambda prompt: False))
    registry.register(Tool('consequential', '', {}, handler=lambda p: called.append(1), risk_level=RiskLevel.HIGH))
    result = registry.execute_tool('consequential', {})
    assert not result.success and result.status == 'BLOCKED' and not called


def test_async_result_is_awaited_and_loop_closed():
    async def handler(p):
        await asyncio.sleep(0)
        return {'success': True, 'message': 'fixture'}
    result = Tool('async', '', {}, handler=handler).execute({})
    assert result.success and result.message == 'fixture'


def test_browser_engine_forwarding():
    from actions.browser_search import search_in_browser
    async def search(query, limit, browser, engine):
        return [engine]
    with patch('actions.browser_search._search', search), patch('actions.browser_automation.browser_automation_engine.run', side_effect=lambda coro, **kw: asyncio.run(coro)):
        # conftest fallback isolation is deliberately not used for this direct unit call.
        assert search_in_browser('fixture', engine='bing') == ['bing']


@pytest.mark.parametrize('engine,host', [('google','www.google.com'),('bing','www.bing.com'),('duckduckgo','duckduckgo.com'),('brave','search.brave.com'),('yahoo','search.yahoo.com'),('youtube','www.youtube.com')])
def test_provider_url_and_label(tmp_path, monkeypatch, engine, host):
    from unittest.mock import MagicMock, AsyncMock
    from actions.browser_search import _search
    monkeypatch.setattr('actions.search_preferences._CONFIG', tmp_path/'preferences.json')
    page=MagicMock()
    page.url='https://'+host+'/search'
    page.goto=AsyncMock()
    body=MagicMock(); body.inner_text=AsyncMock(return_value='fixture')
    headings=MagicMock(); headings.first.wait_for=AsyncMock(); headings.count=AsyncMock(return_value=1)
    entry=MagicMock(); entry.inner_text=AsyncMock(return_value='fixture topic'); entry.evaluate=AsyncMock(return_value='a')
    entry.get_attribute=AsyncMock(return_value='https://example.org/fixture')
    headings.nth.return_value=entry
    page.locator.side_effect=lambda selector:body if selector=='body' else headings
    with patch('actions.browser_automation.is_cdp_active',return_value=True), patch('actions.browser_automation.browser_automation_engine.get_or_open_page',new=AsyncMock(return_value=page)) as get:
        result=asyncio.run(_search('fixture topic',3,engine=engine))
    assert host in page.goto.call_args.args[0]
    assert get.call_args.kwargs['allow_launch'] is False
    assert result[0]['search_provider'].lower() == 'browser '+engine.lower()


def test_missing_cdp_never_opens_browser():
    from actions.browser_search import _search
    with patch('actions.browser_automation.is_cdp_active',return_value=False), patch('actions.browser_automation.browser_automation_engine.get_or_open_page') as get:
        assert asyncio.run(_search('fixture',3)) == []
    get.assert_not_called()


def test_preferences_and_invalid_engine(tmp_path, monkeypatch):
    from actions.search_preferences import update_search_preferences, build_search_url
    monkeypatch.setattr('actions.search_preferences._CONFIG',tmp_path/'preferences.json')
    update_search_preferences(global_settings={'default_engine':'bing'})
    assert 'bing.com' in build_search_url('fixture',browser='chrome')
    assert 'google.com' in build_search_url('fixture',browser='chrome',explicit_engine='google')
    with pytest.raises(ValueError): build_search_url('fixture',explicit_engine='missing')


def test_cancelled_before_invocation_and_worker_cleanup():
    event=threading.Event(); event.set()
    called=[]
    result=Tool('fixture','',{},handler=lambda p:called.append(1)).execute({},_cancel_event=event)
    assert result.status=='CANCELLED' and not called
    for _ in range(25):
        assert Tool('fixture','',{},handler=lambda p:{'success':True}).execute({}).success
    assert not any(t.name=='jarvis-tool' and t.is_alive() for t in threading.enumerate())


def test_permission_revocation_blocks_next_dispatch(monkeypatch, tmp_path):
    from agent.awareness import permissions
    path = tmp_path / 'awareness.json'
    monkeypatch.setattr(permissions, 'CONFIG_FILE', path)
    calls = []
    registry = ToolRegistry()
    def handler(p):
        calls.append(1)
        return {'success': True, 'verified': calls == [1]}
    registry.register(Tool('fixture', '', {}, handler=handler, required_permissions=['CAMERA_ACCESS']))
    path.write_text('{"camera":true}')
    assert registry.execute_tool('fixture', {}).success
    path.write_text('{"camera":false}')
    assert registry.execute_tool('fixture', {}).status == 'BLOCKED'
    assert calls == [1]


def test_tool_result_object_failure_stays_failed():
    original=ToolResult(False,'fixture','denied',status='BLOCKED')
    result=Tool('fixture','',{},handler=lambda p:original).execute({})
    assert result is original and not result.success


def test_async_cancellation_is_a_result():
    async def cancelled(p):
        raise asyncio.CancelledError()
    result=Tool('fixture','',{},handler=cancelled).execute({})
    assert result.status=='CANCELLED' and not result.success


def test_repeated_dispatch_resource_measurement():
    import json
    import tracemalloc
    from pathlib import Path
    registry=ToolRegistry()
    registry.register(Tool('fixture','',{},handler=lambda p:{'success':True}))
    tracemalloc.start()
    before=tracemalloc.get_traced_memory()[0]
    samples=[]
    for _ in range(100):
        start=time.perf_counter()
        assert registry.execute_tool('fixture',{}).success
        samples.append((time.perf_counter()-start)*1000)
    current,peak=tracemalloc.get_traced_memory()
    tracemalloc.stop()
    workers=[t.name for t in threading.enumerate() if t.name=='jarvis-tool']
    Path('phase1_performance.json').write_text(json.dumps({'dispatch_count':100,'mean_ms':sum(samples)/len(samples),'max_ms':max(samples),'allocated_growth_bytes':current-before,'peak_bytes':peak,'remaining_tool_workers':workers}),encoding='utf-8')
    assert workers==[]


def test_safe_retry_exhaustion(managers):
    _,workflow=managers
    calls=[]
    registry=ToolRegistry()
    tool=Tool('read_only','',{},handler=lambda p:calls.append(1) or {'success':False})
    tool.retry_safe=True
    registry.register(tool)
    workflow.create_workflow('fixture','',[{'tool':'read_only','max_retries':2}])
    with patch('core.register_tools.default_tool_registry',registry):
        result=workflow.run_workflow('fixture')
    assert result['failure_status']=='FAILED' and calls==[1,1]


def test_workflow_cancel_during_handler(managers):
    _,workflow=managers
    started,release,finished=threading.Event(),threading.Event(),threading.Event()
    calls=[]
    def handler(p):
        started.set(); release.wait(2); finished.set()
        return {'success':True}
    registry=ToolRegistry()
    registry.register(Tool('slow','',{},handler=handler))
    registry.register(Tool('next','',{},handler=lambda p:calls.append(1)))
    workflow.create_workflow('fixture','',[{'tool':'slow'},{'tool':'next'}])
    results=[]
    with patch('core.register_tools.default_tool_registry',registry):
        worker=threading.Thread(target=lambda:results.append(workflow.run_workflow('fixture')))
        worker.start()
        try:
            assert started.wait(1)
            workflow.cancel()
            worker.join(1)
            assert not worker.is_alive()
            assert results[0]['failure_status']=='CANCELLED'
        finally:
            release.set(); worker.join(2)
            assert finished.wait(1)
    assert calls==[]


def test_malformed_verifier_cannot_confirm_success():
    result=Tool('fixture','',{},handler=lambda p:{'success':True},verify_func=lambda **kw:None).execute({})
    assert not result.success and not result.verification['verified']


def test_dispatch_does_not_log_private_arguments(caplog):
    with caplog.at_level('INFO',logger='JARVIS.ToolRegistry'):
        Tool('fixture','',{},handler=lambda p:{'success':True}).execute({'api_key':'fixture-secret-do-not-log','message':'private-fixture-message'})
    assert 'fixture-secret-do-not-log' not in caplog.text
    assert 'private-fixture-message' not in caplog.text
