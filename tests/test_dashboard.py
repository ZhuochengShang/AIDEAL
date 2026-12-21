"""Small offline catalogue. Generated pages must never score partial jobs."""
import base64
import csv
import gzip
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts import dashboard as dash


def table(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open('w', newline='') as dest:
        out = csv.DictWriter(dest, fieldnames=list(data[0]))
        out.writeheader()
        out.writerows(data)


def catalogue(tmp_path):
    folder = tmp_path/'study/review/vldb-test/failure-catalogue-2026-01-01'
    key = 'py:api</script>'
    table(folder/'Conditions.csv', [
        {'Bank':'Example', 'Code':c, 'Status':'Verified' if c=='O' else 'Queued', 'Targets':1,
         'R0 new passes':0, 'R1 new passes':1, 'R2 new passes':0, 'Passed by R2':1}
        for c in dash.CODES])
    table(folder/'Trials.csv', [
        {'Bank':'Example', 'Code':'O', 'API':key, 'R0':'Type error', 'R1':'Passed', 'R2':'',
         'Outcome by R2':'Passed R1', 'Separate R3':'', 'Model calls':2, 'Input tokens':88,
         'Output tokens':12, 'Recorded seconds':1.2}])
    table(folder/'passes/verified.csv',[dict(bank='Example',condition='O',api=key,round='R1')])
    table(folder/'Error-types.csv',[dict(Bank='Example',Group='Type',R0=1,R1=0,R2=0)])
    for name in ('Hint-reach.csv','Hint-deliveries.csv'):
        (folder/name).write_text('Bank,Code\n')
    (folder/'Audit.json').write_text(json.dumps(dict(cells=1,native_trials=1,native_attempts=2,
        native_nonpasses=1,exact_hint_deliveries=0,hint_repair_requests=0)))
    return folder


def test_audit_never_replaces_recorded_verdict_or_adds_partial_cells(tmp_path):
    folder = catalogue(tmp_path)
    before = (folder/'Trials.csv').read_bytes()
    out = tmp_path/'DASHBOARD.html'
    with patch.object(dash.subprocess,'run',side_effect=AssertionError('network in offline mode')):
        data = dash.build(folder,out)
    bank = data['banks'][0]
    assert bank['apis'][0]['first']=={'O':1}
    assert bank['apis'][0]['exclude']==['O']
    assert bank['states']['A']=='Queued' and 'A' not in bank['usage']
    assert (folder/'Trials.csv').read_bytes()==before
    assert 'py:api</script>' not in out.read_text()
    assert '/*DATA*/' not in out.read_text()


def test_inconsistent_counts_leave_previous_dashboard_in_place(tmp_path):
    folder = catalogue(tmp_path)
    dest = tmp_path/'DASHBOARD.html'
    dash.build(folder,dest)
    before = dest.read_bytes()
    path = folder/'Trials.csv'
    with path.open('a') as stream:
        stream.write(path.read_text().splitlines()[1]+'\n')
    with pytest.raises(ValueError,match='Duplicate'):
        dash.build(folder,dest)
    assert dest.read_bytes()==before


def test_wrong_audit_round_is_rejected(tmp_path):
    folder = catalogue(tmp_path)
    path = folder/'passes/verified.csv'
    path.write_text(path.read_text().replace('R1','R2'))
    with pytest.raises(ValueError,match='Flag mismatch'):
        dash.read_catalogue(folder)


def test_never_overwrite_an_unrelated_report(tmp_path):
    folder = catalogue(tmp_path)
    page = tmp_path/'other.html'
    page.write_text('user work')
    with pytest.raises(ValueError,match='Use a new HTML'):
        dash.build(folder,page)
    assert page.read_text()=='user work'


def test_screening_requires_matching_inputs_and_decisions(tmp_path):
    source = catalogue(tmp_path)
    data = dash.read_catalogue(source)
    folder = source.with_name('selection-audit-2026-01-01')
    folder.mkdir()
    name = data['banks'][0]['apis'][0]['name']
    (folder/'source-hashes.json').write_text(json.dumps({
        f'{source.name}/{f}':dash.sha256((source/f).read_bytes()).hexdigest()
        for f in ['Trials.csv', 'passes/verified.csv']}))
    ids = folder/'screened-ids.json'
    ids.write_text(json.dumps({'banks': {'Example':[name]}}))
    table(folder/'decisions.csv', [dict(Bank='Example', API=name, Decision='Retain in sensitivity analysis')])
    dash.attach_screening(source, data, {})
    assert data['held'] == {'Example': []}
    ids.write_text(json.dumps({'banks': {'Example':['different']}}))
    with pytest.raises(ValueError, match='list mismatch'):
        dash.attach_screening(source, data, {})
    (source/'Trials.csv').write_text('Changed')
    with pytest.raises(ValueError, match='Recompute'):
        dash.attach_screening(source, data, {})


def test_followups_are_separate_and_only_linked_when_all_reports_exist(tmp_path):
    folder = catalogue(tmp_path)
    dest = tmp_path/'DASHBOARD.html'
    study = folder.parent/'feedback-experiment-2026-01-01'
    reports = study/'reports'
    reports.mkdir(parents=True)
    (study/'RESULTS.html').write_text('test report')
    for name in ['sql','rdpro']:
        (reports/f'{name}.json').write_text('{}')
    before = dash.build(folder,dest)
    assert 'Controlled comparisons' not in before['links']
    (reports/'hints.json').write_text('{}')
    after = dash.build(folder,dest)
    assert after['links']['Controlled comparisons'].endswith('RESULTS.html')
    assert after['cells'] == before['cells'] == 1
    assert after['trials'] == before['trials'] == 1


def test_lab_closeout_requires_verified_counts(tmp_path):
    source = tmp_path/'status.json'
    cell = {'selected': 261, 'resolved': 260, 'completed': False}
    bank = {'targets': 261, 'cells': {}}
    record = {'at': '2026-12-21T01:00:00-08:00',
              'hints': {'rdpro': {'progress': {'alias_error_hints': cell}}},
              'verified_comparisons': {'RDPro Scala': bank}}

    def status():
        source.write_text(json.dumps(record))
        return dash.tracker_status(tmp_path/'review', override=source)['progress']['AH']

    assert 'reviewed' not in status()
    bank['cells']['AH'] = 40
    with pytest.raises(ValueError, match='Inconsistent'):
        status()
    cell.update(completed=True, resolved=261)
    assert status()['reviewed'] == 40
    bank['targets'] = 260
    with pytest.raises(ValueError, match='Inconsistent'):
        status()


def test_failure_log_without_optional_examples_keeps_audit(tmp_path):
    import base64
    import gzip

    folder = catalogue(tmp_path)
    attempt = {'Bank':'Example', 'Code':'O', 'API':'py:api</script>',
               'Round':'R0', 'Outcome by R2':'Passed R1'}
    table(folder/'Failures.csv', [attempt])
    out = tmp_path/'DASHBOARD.html'
    data = dash.build(folder,out)
    header, row = json.loads(gzip.decompress(base64.b64decode(data['errorsGz'])))
    fields = dict(zip(header, row))
    assert fields['Recorded by R2'] == 'Passed R1'
    assert fields['After skip audit'] == 'Withheld in skip audit'
    before = out.read_bytes()
    for change in [{'After skip audit':'Passed R1'}, {'Round':'R1'}]:
        table(folder/'Failures.csv', [dict(attempt, **change)])
        with pytest.raises(ValueError):
            dash.build(folder,out)
        assert out.read_bytes() == before


def test_task_result_requires_complete_independent_evidence(tmp_path):
    folder = catalogue(tmp_path)
    summary = folder.parent/'results-2026-01-01/rdpro-tasks.csv'
    attempts = folder/'task-bank/rdpro_attempts.csv'
    task = dict(Task='case1', Original='Initial', Generated='Initial', Revised='Repair 1')
    attempt = dict(case_id='case1', trial='trial_01', round='R0', verdict='pass', execution_pass='1',
                   oracle_pass='1', target_reached='1', provider_status='ok', checker_status='ok')
    actual = [dict(attempt, condition=condition) for condition in ('Original','Generated')]
    actual += [dict(attempt,condition='Repaired',verdict='fail',target_reached='0'),
               dict(attempt,condition='Repaired',round='R1')]
    table(summary,[task])
    table(attempts,actual)
    out = tmp_path/'DASHBOARD.html'
    assert dash.build(folder,out)['tasks'][0]['Revised'] == 'Repair 1'
    previous = out.read_bytes()
    for invalid in [[dict(task,Revised='')], [dict(task,Revised='Initial')], [task,task]]:
        table(summary,invalid)
        with pytest.raises(ValueError):
            dash.build(folder,out)
    table(summary,[task])
    for incomplete in [actual[:-1], actual[:2]+actual[3:], actual+actual[:1],
                       actual[:-1]+[dict(actual[-1],target_reached='0')],
                       actual[:-1]+[dict(actual[-1],provider_status='error')]]:
        table(attempts,incomplete)
        with pytest.raises(ValueError):
            dash.build(folder,out)
    assert out.read_bytes() == previous


def test_tslearn_preparation_never_counts_as_evaluation(tmp_path):
    source = tmp_path/'status.json'
    hint = {'validation': 'automatic_hint_validated_offline', 'checks': True,
            'author_receipt': True, 'progress': {}}
    comparison = {'targets': 354, 'cells': {'O': 293}}
    record = {'at': '2026-12-21T11:00:00-08:00', 'hints': {'tslearn': hint},
              'verified_comparisons': {'tslearn': comparison}}

    def status():
        source.write_text(json.dumps(record))
        return dash.tracker_status(tmp_path/'review', override=source)

    info = status()
    assert info['tsPrepared'] and info['verified'] == 1 and not info['tsProgress']
    hint['checks'] = False
    with pytest.raises(ValueError, match='preparation'):
        status()
    hint.update(checks=True, validation='partial',
                progress={'error_hints': {'selected': 354, 'resolved': 1, 'completed': False}})
    assert not status()['tsPrepared'] and 'reviewed' not in status()['tsProgress']['H']
    comparison['cells']['H'] = 0
    with pytest.raises(ValueError, match='Inconsistent'):
        status()


def test_december_scope_validates_before_filtering_and_preserves_archive(tmp_path, monkeypatch):
    folder = catalogue(tmp_path)
    folder = folder.rename(folder.with_name('failure-catalogue-2026-12-20'))
    names = ('RDPro Scala', 'RDPro Java')
    monkeypatch.setattr(dash, 'DECEMBER_TARGETS', dict.fromkeys(names, 1))
    for filename in ('Conditions.csv', 'Trials.csv', 'Error-types.csv', 'passes/verified.csv'):
        path = folder/filename
        header, content = path.read_text().split('\n', 1)
        path.write_text(header+'\n'+''.join(content.replace('Example', name) for name in names))
    audit = folder/'Audit.json'
    audit.write_text(json.dumps({key: 2*count for key, count in json.loads(audit.read_text()).items()}))
    report = folder/'Failures.csv'
    table(report, [{'Bank': name, 'Code': 'O', 'API': 'py:api</script>', 'Round': 'R0',
                    'Outcome by R2': 'Passed R1'} for name in names])
    original = report.read_bytes()
    source = tmp_path/'status.json'
    source.write_text(json.dumps(dict(at='2026-12-21T01:00:00-08:00',
        verified_comparisons={name: {'targets': 1, 'cells': {'O': 1}} for name in names})))

    out = tmp_path/'DASHBOARD.html'
    small = dash.build(folder, out, status=source)
    assert [b['name'] for b in small['banks']] == ['RDPro Scala']
    assert small['flags'] == small['failures'] == small['cells'] == small['trials'] == 1
    assert small['tracker']['verified'] == 1 and small['attempts'] == 2
    header, row = json.loads(gzip.decompress(base64.b64decode(small['errorsGz'])))
    assert row[header.index('Bank')] == 'RDPro Scala'
    assert 'Trial ledger' not in small['links']
    full = dash.build(folder, tmp_path/'archive.html', status=source, include_archive=True)
    assert len(full['banks']) == full['tracker']['verified'] == full['failures'] == 2
    assert full['attempts'] == 4 and 'Trial ledger' in full['links']
    assert report.read_bytes() == original

    # A scope change cannot cover up a damaged record in the excluded set.
    report.write_text(report.read_text().rsplit('Passed R1', 1)[0]+'Failed R2\n')
    with pytest.raises(ValueError, match='inconsistent failure'):
        dash.build(folder, out, status=source)
