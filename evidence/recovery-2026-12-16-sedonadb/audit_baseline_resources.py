"""Audit the two completed SedonaDB conditions with the treatment report's receipt readers."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys

study, output = map(Path, sys.argv[1:3])
import importlib.util
report_path = Path(sys.argv[3]).resolve(strict=True)
spec = importlib.util.spec_from_file_location("sedona_resource_report", report_path)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)
bind, cost = report.bind, report.cost
verify_binding, verify_round = report.verify_binding, report.verify_round
scan_operational_round = report.scan_operational_round

source = study/"ablation-2026-11-27/matched-native-repair-2/sedonadb-interpreter-fix2"
launcher = study/"review_snapshot/operator/resume-2026-11-27-interpreter-fix2/sedona/STATE.json"
proof = json.loads((output/"BASELINE_FEEDBACK_AUDIT.json").read_bytes())
state = json.loads(launcher.read_bytes())
assert state["status"] == "complete"
start, finish = [datetime.fromisoformat(state[key]) for key in ("started_at_utc","finished_at_utc")]
summary = {"price_usd_per_million":{"input":0.25,"output":1.50},
    "controller_started_utc":start.isoformat(),"controller_finished_utc":finish.isoformat(),
    "controller_elapsed_seconds":(finish-start).total_seconds(),"controller_state_sha256":bind(launcher)["sha256"],
    "conditions":{}, "reporter_sha256":bind(report_path)["sha256"]}
rows=[]
fields=["condition","api","round","outcome","model_calls","input_tokens","output_tokens",
        "provider_seconds","native_execution_seconds","recorded_round_seconds","cost_usd"]
def check(args):
    arm, root, api, number, row=args
    seen=set(); refs=set()
    r=verify_round(api,row,number,root,seen,refs)
    return ([arm,api,number,row["outcome"],r["calls"],r["input_tokens"],r["output_tokens"],
             r["provider_seconds"],r["native_execution_seconds"],r["recorded_round_seconds"],
             cost(r["input_tokens"],r["output_tokens"],Decimal(".25"),Decimal("1.50"))],refs)
for arm in ("original","generated_d1"):
    root=source/arm
    raw=(root/"completion.json").read_bytes()
    assert proof["conditions"][arm]["completion_sha256"]==hashlib.sha256(raw).hexdigest()
    v=json.loads(raw); verify_binding(v["launch"])
    assert v["complete"] and len(v["rows"])==v["selected"]==217
    args=[(arm,root,api,n,row) for api,chain in v["rows"].items() for n,row in enumerate(chain)]
    refs=set(); arm_rows=[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for result, found in pool.map(check,args):
            assert not refs.intersection(found)
            refs.update(found); arm_rows.append(result)
    rows.extend(arm_rows)
    seen=set(); totals=Counter(); phases={}
    for n in range(3):
        op=scan_operational_round(root,n,refs,seen)
        timed=[r for r in arm_rows if r[2]==n]
        assert len(timed) == proof["conditions"][arm]["counts"][f"R{n}_rounds"]
        for i,key in ((4,"calls"),(5,"input_tokens"),(6,"output_tokens")):
            if op[key]<sum(row[i] for row in timed): raise ValueError("Incomplete operational receipt scan")
        op["recorded_round_seconds"]=sum(r[9] for r in timed)
        op["attempted_chains"]=len(timed)
        op["newly_accepted"]=sum(r[3]=="pass" for r in timed)
        totals.update(op)
        phases[f"R{n}"]={**op,"cost_usd":cost(op["input_tokens"],op["output_tokens"],Decimal(".25"),Decimal("1.50"))}
    assert {p.resolve() for p in root.rglob("provider.json")}==seen
    assert refs<={p.parent for p in seen}
    assert sum(v["terminal_counts"].values())==217 and totals["newly_accepted"]==v["terminal_counts"]["pass"]
    totals["cost_usd"]=cost(totals["input_tokens"],totals["output_tokens"],Decimal(".25"),Decimal("1.50"))
    summary["conditions"][arm]={"rounds":phases,"total":dict(totals),"completion_sha256":hashlib.sha256(raw).hexdigest()}
with (output/"BASELINE_PER_API_ROUND.csv").open("x") as f:
    w=csv.writer(f,lineterminator="\n");w.writerow(fields);w.writerows(rows)
with (output/"BASELINE_COST_AND_TIME.json").open("x") as f:
    json.dump(summary,f,indent=2,default=lambda v:float(v) if isinstance(v,Decimal) else str(v));f.write("\n")
for arm,r in summary["conditions"].items():
    print(arm,r["total"])
print("Controller elapsed seconds",summary["controller_elapsed_seconds"])
