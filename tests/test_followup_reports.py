"""Numerical guards for packaging follow-ups, independent of the live experiments."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS=Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(SCRIPTS))
from analyze_results import save_report,write_csv,rows
from followup_results import third,replication


class FollowupTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.data=self.folder/'trials.csv'

    def test_third_repair_uses_both_denominators(self):
        group=dict(bank='Example',documentation='Generated README',
                   scheduled_baseline_trials=15,passes_by_second_repair=10,
                   eligible_for_third_repair=4,resolved_third_repairs=4,new_passes_observed=2,
                   status='complete',final_gain_percentage_points=13.33,attributed_model_calls=4,
                   input_tokens=800,output_tokens=10,attributed_seconds=10)
        write_csv(self.data,[group])
        record,=third(self.data)['rows']
        self.assertEqual(50,record['final_percent'])
        self.assertEqual(13.333,record['gain_over_all_pp'])
        self.assertEqual(2,record['new_r3'])
        self.assertNotIn('new_r0',record)
        for bad in (dict(status='partial'),dict(resolved_third_repairs=3),dict(final_gain_percentage_points=50)):
            write_csv(self.data,[dict(group,**bad)])
            with self.assertRaises(ValueError):
                third(self.data)

    def test_replication_requires_exact_20_and_complete_pairs(self):
        tasks=[]
        for group in ('Microbenchmarks','Guided puzzles'):
            for j,arm in enumerate(('Original README','Generated README','Repaired README')):
                for i in range(10):
                    passed=i<=j
                    tasks.append(dict(case=f'{group}-{i}',group=group,condition=arm,
                        status='pass' if passed else 'fail',first_pass_round=j if passed else '',
                        calls=j+1 if passed else 3,input_tokens=100,output_tokens=20,recorded_seconds=1.5))
        write_csv(self.data,tasks)
        out=replication(self.data)
        save_report(out,self.folder/'reports')
        self.assertEqual(6,len(out['rows']))
        self.assertEqual([10,20,10]*2,[p['final_change_pp'] for p in out['comparisons']])
        self.assertEqual(6,len(list(rows(self.folder/'reports/rounds.csv'))))
        tasks[-1]['status']='generation_incomplete'
        write_csv(self.data,tasks)
        changed=replication(self.data)
        self.assertIsNone(changed['rows'][-1]['final_percent'])
        self.assertIsNone(changed['comparisons'][-1]['final_change_pp'])
        for invalid in (tasks[:-1],tasks+[tasks[-1]],tasks[:-1]+[dict(tasks[-1],case='other')]):
            write_csv(self.data,invalid)
            with self.assertRaises(ValueError):
                replication(self.data)

    def test_invalid_study_is_actionable_and_does_not_echo_yaml(self):
        config = self.folder / "study.yaml"
        output = self.folder / "output"
        for body in ("", "[]", "readme_evaluation: [invalid sample field",
                     "readme_evaluation: {}\ncondition_evaluation: {}"):
            with self.subTest(body=body):
                config.write_text(body)
                result = subprocess.run(
                    [sys.executable, str(SCRIPTS / "run_study.py"), "--config", str(config),
                     "--output", str(output)], capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 2)
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("invalid sample field", result.stderr)
                self.assertFalse((output / "freeze").exists())
                self.assertFalse((output / "results").exists())

    def test_general_runner_keeps_one_freeze(self):
        def launch(script,code,*args):
            command=[sys.executable,'-B',str(SCRIPTS/script),*map(str,args)]
            result=subprocess.run(command,cwd=self.folder,capture_output=True,text=True,timeout=90)
            self.assertEqual(result.returncode,code,result.stdout+result.stderr)
        demo=self.folder/'demo'
        run=self.folder/'run'
        launch('reproduce_demo.py',0,'--output',demo,'--pause-after-first')
        launch('run_study.py',0,'--output',run,'--config',demo/'inputs/study.json')
        self.assertFalse((run/'results').exists())
        launch('run_study.py',3,'--output',run,'--resume','--execute','--max-units',1)
        for _ in range(2):
            launch('run_study.py',0,'--output',run,'--resume','--execute')
            self.assertEqual(7,len(list(run.glob('results/*/*/round_*/provider_*/process.json'))))
        launch('run_study.py',2,'--output',run,'--config',demo/'inputs/study.json')


if __name__=='__main__':
    unittest.main()
