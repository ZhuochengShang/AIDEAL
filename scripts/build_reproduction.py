"""Build the portable study snapshot from public attempt tables and the evaluator."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import zipfile
from analyze_results import rows, write_csv, check
from followup_results import build
from verify_bundle import verify

ROOT=Path(__file__).resolve().parents[1]
TOOLS=['reproduce_demo','run_study','analyze_results','results_chart','followup_results','verify_bundle']
FIELDS=('bank','condition','targets','accepted_r0','accepted_by_r1','accepted_by_r2',
        'infrastructure','provider_pending','completion_sha256','launch_sha256')
COLUMNS=('Bank','Documentation','Aliases','Embedded hints','API','Attempt','Outcome',
         'Failure category','Model calls','Input tokens','Output tokens','Recorded seconds','Completion SHA256')


def public_copy(source, target, keys):
    """Publish only selected columns. Never include lab file locations or prompts."""
    clean=[]
    for row in rows(source):
        out={k:row[k] for k in keys}
        for v in out.values():
            check(not v.lstrip().startswith(('=','+','-','@')) and not any(c in v for c in ('/home/','/Users/','\0')),
                  'Unsafe value in export')
        clean.append(out)
    write_csv(target,clean)


def assemble(dest, source, third_csv, tasks_csv):
    for directory in ('data/library-results/attempts','scripts','tests','workflow'):
        (dest/directory).mkdir(parents=True,exist_ok=True)
    paths=[ROOT/'scripts'/(k+'.py') for k in TOOLS]
    paths.extend(ROOT/'tests'/n for n in ('test_analyze_results.py','test_reproduce_demo.py'))
    paths.extend((ROOT/'workflow').glob('*.py'))
    paths.extend(ROOT/n for n in ('requirements.txt','requirements-evaluation.txt','THIRD_PARTY_NOTICES.md'))
    for path in paths:
        shutil.copyfile(path,dest/path.relative_to(ROOT))
    shutil.copyfile(ROOT/'docs/REPRODUCE.md',dest/'README.md')
    data=dest/'data'
    public_copy(source/'CURRENT_RESULT_SOURCES.csv',data/'CURRENT_RESULT_SOURCES.csv',FIELDS)
    for f in sorted((source/'library-results/attempts').glob('*.csv')):
        if f.is_symlink() or not f.stem.replace('_','').isalnum():
            raise ValueError('Unexpected attempt filename')
        public_copy(f,data/'library-results/attempts'/f.name,COLUMNS)
    if third_csv:
        records=[r for r in rows(third_csv) if r['status']=='complete']
        if records:
            keys=('bank','documentation','scheduled_baseline_trials','passes_by_second_repair',
                  'eligible_for_third_repair','resolved_third_repairs','new_passes_observed',
                  'status','final_gain_percentage_points','attributed_model_calls','input_tokens',
                  'output_tokens','attributed_seconds')
            write_csv(data/'third_repair.csv',[{k:r[k] for k in keys} for r in records])
    if tasks_csv:
        public_copy(tasks_csv,data/'rdpro_tasks.csv',('case','group','condition','status','first_pass_round',
                    'calls','input_tokens','output_tokens','recorded_seconds'))
    build(data,dest/'reports')
    cells=list(rows(dest/'reports/native/rounds.csv'))
    n=sum(int(r['selected']) for r in cells)
    third=len(list(rows(data/'third_repair.csv'))) if (data/'third_repair.csv').exists() else 0
    rdpro=len(list(rows(data/'rdpro_tasks.csv'))) if (data/'rdpro_tasks.csv').exists() else 0
    # Eight resource combinations per interface represented in this export.
    planned = 8 * len({r['group'] for r in cells})
    summary={'verified_native_cells':len(cells),'planned_native_cells':planned,'native_trials':n,
             'completed_third_repair_groups':third,'rdpro_replication_trials':rdpro}
    (dest/'SCOPE.json').write_text(json.dumps(summary,indent=2)+'\n')
    hashes={}
    for path in sorted(dest.rglob('*')):
        if path.is_file():
            raw=path.read_bytes()
            check(b'/Users/' not in raw and b'/home/' not in raw,'Personal path in snapshot')
            hashes[path.relative_to(dest).as_posix()]=hashlib.sha256(raw).hexdigest()
    (dest/'SHA256.json').write_text(json.dumps(hashes,indent=2)+'\n')
    verify(dest)
    return summary


def package(source, output, third_csv=None, tasks_csv=None):
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        dest=Path(tmp)/'AIDEAL'
        scope=assemble(dest,source,third_csv,tasks_csv)
        bundle=Path(tmp)/'release.zip'
        with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for f in sorted(dest.rglob('*')):
                if f.is_file():
                    entry=zipfile.ZipInfo(f.relative_to(tmp).as_posix())
                    z.writestr(entry,f.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(bundle) as z:
            check(z.testzip() is None,'Damaged archive')
        os.replace(bundle,output)
    return scope


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--third',type=Path)
    parser.add_argument('--tasks',type=Path)
    args=parser.parse_args()
    if args.output.suffix.lower()!='.zip' or args.output.exists():
        parser.error('Choose a new .zip path')
    print(package(args.native,args.output,args.third,args.tasks))
