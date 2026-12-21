"""Controls for individual error exports and isolated fixture staging."""
import csv
import gzip
import hashlib
import json

import pytest

from scripts import dashboard
from scripts.check_extra_fixtures import stage
from scripts.export_error_examples import export, rows, protect, file_signal


def test_assertion_and_exclusion_are_linked_without_inventing_a_value(tmp_path):
    d = tmp_path/'error-examples'
    audit = {'native_nonpasses':1,'groups':{'Assertion':1}}
    (tmp_path/'Audit.json').write_text(json.dumps(audit))
    (tmp_path/'passes').mkdir()
    (tmp_path/'passes/verified.csv').write_text('bank,condition,api\nPython,O,foo\n')
    keys = ['Bank','Condition','Code','API','Round','Diagnostic group','Symptom',
            'Next attempt','Outcome by R2','R0','R1','R2','Separate R3','Exact hint in request',
            'Review flag','Target definition','Lab attempt directory','Completion SHA256','Diagnostic excerpt']
    with (tmp_path/'Failures.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(keys)
        writer.writerow(['Python','Original','O','foo','R0','Assertion','Assertion failed',
                         'R1 · Passed','Passed R1','Assertion failed','Passed','','','','','','dir1','sha','AssertionError:'])
    raw = tmp_path/'lines.gz'
    record = dict(path='dir1',exit=1,source='api_test.py',line=8,statement='assert x == 2',
                  diagnostic='AssertionError',sha256={'execution.json':'abc'})
    with gzip.open(raw, 'wt') as f:
        f.write(json.dumps(record)+'\n')
    assert export(tmp_path, raw, d)['Assertions']==1
    row, = rows(d/'Assertions.csv')
    assert row['Diagnostic line']=='AssertionError'
    assert row['Check expression']=='assert x == 2'
    assert 'no assertion message' in row['Diagnostic source']
    assert row['After skip audit']=='Withheld in skip audit'
    assert row['Recorded by R2']=='Passed R1'
    # The dashboard independently checks each row against the trial ledger
    # and the recorded skip decision before exposing it in a download.
    (tmp_path/'Trials.csv').write_text(
        'Bank,Code,API,R0,R1,R2,Outcome by R2\n'
        'Python,O,foo,Assertion failed,Passed,,Passed R1\n')
    data = dict(failures=1, banks=[dict(name='Python', apis=[dict(name='foo', exclude=['O'])])])
    assert dashboard.attach_errors(tmp_path, data)['Assertion examples']==d/'Assertions.csv'
    with gzip.open(raw, 'wt') as f:
        f.write(json.dumps(record)+'\n'+json.dumps(record)+'\n')
    before = (d/'All-errors.csv').read_bytes()
    with pytest.raises(ValueError,match='Duplicate'):
        export(tmp_path, raw, d)
    assert before==(d/'All-errors.csv').read_bytes()
    (d/'All-errors.csv').write_text('changed')
    with pytest.raises(ValueError, match='changed'):
        dashboard.attach_errors(tmp_path, {'failures':1})


def test_executable_is_not_a_data_file():
    assert file_signal({'Symptom':'FileNotFoundError','Diagnostic excerpt':
        'FileNotFoundError: X3DNA binary unavailable'})=='Executable unavailable'
    for s in (' @bad','=bad','-cmd','+formula'):
        assert protect(s).startswith("'")


def test_jvm_path_hints_require_supporting_evidence(tmp_path):
    from aideal.doc_check_errors import _jvm_path_hint as hint
    grid=tmp_path/'small.png'
    grid.touch()
    files={'source_image':str(grid)}
    failure='java.io.FileNotFoundException: small.png (No such file or directory)'
    assert 'source_image' in hint('new File("small.png")',failure,files,'','')
    assert not hint('new File("other.png")',failure,files,'','')
    out='java.io.FileNotFoundException: /out/photo.png/a.jpg (No such file or directory)'
    pre='Path target = Paths.get(output_dir, "photo.png");'
    assert 'output_dir' in hint('target.resolve("a.jpg")',out,{},'/out',pre)
    assert not hint('target.resolve("a.jpg")',out,{},'/out','')
    uri='java.io.FileNotFoundException: file:/tmp/out/result.tif (No such file or directory)'
    assert 'URI' in hint('new File(output_dir)',uri,{},'file:///tmp/out','')
    assert not hint('new File(output_dir)',uri,{},'file:///tmp/other','')


def test_stage_does_not_modify_the_study_or_replace_old_inputs(tmp_path):
    root, out = tmp_path/'study', tmp_path/'new'
    root.mkdir()
    (root/'ref.lab').write_text('0 2 A\n')
    report={'music':dict(status='validated', staging={'bounds':dict(source='ref.lab',
           prepare='intervals_only',sha256=hashlib.sha256(b'0\t2\n').hexdigest())},
           proposed_sample_data_additions={'bounds':'ref.txt'})}
    with pytest.raises(ValueError,match='outside'):
        stage(root,root/'inputs',report)
    stage(root, out, report)
    try:
        assert (out/'music/ref.txt').read_bytes()==b'0\t2\n'
        assert (root/'ref.lab').read_text()=='0 2 A\n'
        with pytest.raises(FileExistsError):
            stage(root,out,report)
    finally:
        (out/'music').chmod(0o755)
