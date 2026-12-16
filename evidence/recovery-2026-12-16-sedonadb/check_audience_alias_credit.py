"""Exercise alias credit through the frozen audience scaffold without a model call."""
import argparse
import os
from pathlib import Path
import shlex
import subprocess

from replay_saved_programs import checked, read
from scripts.sedonadb.build_treatment_runtimes import alias_resources, atomic_json, bind, runtime_command


TARGET = "RS_FromGDALRaster"
SCAFFOLD_SHA = "d320b62cc235b9f35687c67129ed6e8a10053fd8fc4e574b44d0e16041e22989"
PLACEHOLDER = '    raise AssertionError("Audience snippet was not inserted")'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("screen", type=Path, help="Cluster native-caller-screen directory")
    p.add_argument("variant", choices=("baseline", "alias", "hint", "combined"))
    p.add_argument("output", type=Path)
    args = p.parse_args()
    screen = args.screen.resolve(strict=True)
    build = screen / "isolated-wheel-builds/admission/build"
    inputs = read(build / "INPUTS.json")
    plan = read(screen / "validated-isolated-wheels/evaluation-plan.json")
    original = read(checked(plan["original_spec"]))
    generated = read(checked(plan["generated_spec"]))
    if original["prepared_config"] != generated["prepared_config"]:
        raise ValueError("Documentation conditions use different scaffold configurations")
    config = checked(original["prepared_config"])
    scaffold = config.parents[1] / "inputs/api_test_scaffold.py"
    template = scaffold.read_text()
    if (bind(scaffold)["sha256"] != SCAFFOLD_SHA or template.count(PLACEHOLDER) != 1
            or "scaffold: inputs/api_test_scaffold.py" not in config.read_text()):
        raise ValueError("Expected the original study scaffold and its target check")

    manifest = build / "runtime-identity" / (args.variant + "-tree.json")
    tree = read(manifest)
    site = (build / "site-packages" / args.variant).resolve(strict=True)
    if tree["root"] != str(site):
        raise ValueError("Installed runtime does not match its selected variant")
    candidate = read(checked(inputs["alias_candidate"]))
    mapping, _ = alias_resources(candidate["aliases"])
    names = mapping[TARGET]
    if sorted(names) != ["rs_fromgeotiff", "st_fromgeoraster"]:
        raise ValueError("Unexpected registered alias candidates")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    active = args.variant in ("alias", "combined")
    alias_map = None
    if active:
        alias_map = out / "alias_map.json"
        atomic_json(alias_map, {"schema_version": 1, "aliases_by_target": mapping})
    command = runtime_command(Path(inputs["python"]["path"]), checked(inputs["runtime_launcher"]),
                              checked(inputs["runtime_helper"]), site, tree["tree_sha256"], alias_map)
    argv = shlex.split(command)
    if argv.pop() != "{test_file}":
        raise ValueError("Unexpected audience launcher command")
    env = {k: v for k, v in os.environ.items() if k not in (
        "GOOGLE_API_KEY", "GEMINI_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS")}
    env.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    rows = []
    for name in [TARGET, *names, "text_only"]:
        # All four return the right scalar when the SQL can run. The last query
        # mentions both aliases but executes neither, so target credit must fail.
        query = (f"SELECT RS_Width({name}(RS_AsGeoTiff(RS_Example())))" if name != "text_only"
                 else f"SELECT 64, '{names[0]}(' /* {names[1]}( */")
        body = (f"    width = sd.sql({query!r}).to_arrow_table().column(0)[0].as_py()\n"
                '    assert width == 64, f"Expected width 64, got {width}"\n'
                f'    print(f"__CHECK__ sql:{TARGET} width={{width}}")')
        folder = out / name
        folder.mkdir()
        program = folder / "ApiTest.py"
        program.write_text(template.replace(PLACEHOLDER, body))
        atomic_json(folder / "requested_target.json", {"api_id": "sql:" + TARGET, "display_name": TARGET})
        proc = subprocess.run([*argv, str(program)], cwd=folder, env=env,
                              capture_output=True, text=True, timeout=120)
        stdout, stderr = folder / "stdout.txt", folder / "stderr.txt"
        stdout.write_text(proc.stdout)
        stderr.write_text(proc.stderr)
        witness = f"__CHECK__ sql:{TARGET} width=64"
        if name == "text_only":
            expected = f"AssertionError: Target SQL function {TARGET} was not called and materialized through sd.sql"
            passed = proc.returncode != 0 and expected in proc.stderr.splitlines() and witness in proc.stdout
        elif name == TARGET or active:
            expected = "accepted"
            passed = proc.returncode == 0 and proc.stdout.splitlines() == [witness, "__DONE__"]
        else:
            expected = f"Invalid function '{name}'"
            passed = proc.returncode != 0 and any(
                line.startswith("sedonadb._lib.SedonaError:") and expected in line
                for line in proc.stderr.splitlines())
        rows.append({"case": name, "query": query, "expected": expected, "matched": passed,
                     "exit_code": proc.returncode, "program": bind(program),
                     "stdout": bind(stdout), "stderr": bind(stderr)})
    proof = {"variant": args.variant, "scaffold": bind(scaffold), "config": bind(config),
             "tree": bind(manifest), "alias_candidate": inputs["alias_candidate"],
             "command": command, "results": rows, "provider_calls": 0, "audience_trials": 0}
    atomic_json(out / "CHECKS.json", proof)
    if not all(row["matched"] for row in rows):
        raise ValueError(f"Audience target credit check failed. See {out / 'CHECKS.json'}")


if __name__ == "__main__":
    main()
