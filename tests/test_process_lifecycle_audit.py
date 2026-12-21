"""Regression checks for cleanup, false success, and reusable adapter evidence."""
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import time
from unittest.mock import patch

import pytest
from aideal import execution as native
from workflow import execution as adapter
from workflow.evaluation_setup import verified_outcome
from workflow.evaluation_program_generation import model_response


@pytest.mark.parametrize('kind', ['native', 'adapter'])
def test_completed_program_cannot_leave_background_writer(tmp_path, kind):
    late = tmp_path / 'late-write.txt'
    child = f'import time;time.sleep(.5);open({str(late)!r},"w").write("escaped")'
    source = ('import subprocess,sys,json; '
              f'subprocess.Popen([sys.executable,"-c",{child!r}],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); '
              'print(json.dumps({"code":"finished"}))')
    command = [sys.executable, '-c', source]
    if kind == 'native':
        result = native.run_command(shlex.join(command), cwd=tmp_path, env=os.environ, timeout=5)
        assert result.returncode == 0
    else:
        result = adapter.invoke(command, {}, tmp_path / 'attempt', 5)
        assert result['status'] == 'ok'
    time.sleep(.8)
    assert not late.exists(), 'A background child survived completion and wrote after the verdict'


def test_genuine_cleanup_failure_is_not_a_success_and_blocks_retry(tmp_path):
    payload = {'execution_pass': True, 'oracle_pass': True, 'target_reached': True, 'code': 'answer'}
    command = [sys.executable, '-c', f'import json;print(json.dumps({payload!r}))']
    with patch.object(adapter, '_stop_process_group', return_value='synthetic denied cleanup'):
        result = adapter.invoke(command, {}, tmp_path / 'attempt_001', 5)
    assert result['status'] == 'cleanup_error'
    assert result['payload'] is None
    assert verified_outcome(result) is None
    assert model_response(result) is None
    assert (tmp_path / '.aideal_unreconciled_process.json').is_file()
    assert json.loads((tmp_path / 'attempt_001/process.json').read_text()) == result
    with patch.object(adapter.subprocess, 'Popen') as launch:
        with pytest.raises(RuntimeError, match='Unreconciled'):
            adapter.invoke(command, {}, tmp_path / 'attempt_002', 5)
        launch.assert_not_called()


def test_legacy_ok_payload_with_cleanup_error_is_rejected():
    process = {'status': 'ok', 'cleanup_error': 'not reconciled', 'payload': {
        'execution_pass': True, 'oracle_pass': True, 'target_reached': True, 'code': 'answer'}}
    assert verified_outcome(process) is None
    assert model_response(process) is None


@pytest.mark.parametrize('empty', [False, True])
def test_darwin_permission_error_requires_positive_empty_group_evidence(empty):
    with patch.object(native.sys, 'platform', 'darwin'), \
         patch.object(native.os, 'killpg', side_effect=PermissionError('synthetic')), \
         patch.object(native, '_group_is_empty', return_value=empty):
        if empty:
            native._signal_group(123456, signal.SIGKILL)
        else:
            with pytest.raises(PermissionError):
                native._signal_group(123456, signal.SIGKILL)


@pytest.mark.parametrize('output,expected', [('1 1\n2 2\n', True), ('1 1\n2 99\n', False),
                                         ('', False), ('invalid output', False)])
def test_process_table_reconciliation_fails_closed(output, expected):
    with patch.object(native.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, output, '')):
        assert native._group_is_empty(99) is expected


def test_adapter_timeout_has_durable_logs_and_can_start_fresh_attempt(tmp_path):
    command = [sys.executable, '-c', 'import sys,time;print("before timeout",flush=True);time.sleep(10)']
    first = adapter.invoke(command, {}, tmp_path / 'attempt_001', .15)
    assert first['status'] == 'timeout'
    assert 'before timeout' in (tmp_path / 'attempt_001/stdout.txt').read_text()
    second = adapter.invoke([sys.executable, '-c', 'print("{}")'], {}, tmp_path / 'attempt_002', 5)
    assert second['status'] == 'ok'


def test_interrupted_adapter_retains_receipt_before_reraising(tmp_path):
    real = adapter.subprocess.Popen
    def interrupted(*args, **kwargs):
        process = real(*args, **kwargs)
        process.communicate = lambda *_args, **_kwargs: (_ for _ in ()).throw(KeyboardInterrupt())
        return process
    with patch.object(adapter.subprocess, 'Popen', side_effect=interrupted):
        with pytest.raises(KeyboardInterrupt):
            adapter.invoke([sys.executable, '-c', 'import time;time.sleep(10)'], {}, tmp_path / 'attempt', 5)
    result = json.loads((tmp_path / 'attempt/process.json').read_text())
    assert result['status'] == 'interrupted'
    assert result['returncode'] is not None
