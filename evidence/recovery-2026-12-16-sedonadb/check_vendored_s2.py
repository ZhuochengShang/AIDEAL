"""Reproduce the failed S2 lookup and check resolution from the pinned submodule."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def binding(path):
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    args = parser.parse_args()
    study = args.study.resolve(strict=True)
    failed = study / "native-caller-screen/s2-geos-matched-repair-policy/admission"
    proof = failed / "steps/01-build.json"
    if binding(proof)["sha256"] != "b7bbb339960d23485e496fed224881bb3e850619eeeb3db43f23a46bc3d6da6a":
        raise ValueError("Unexpected failed build")
    found = list((study / "cargo-intermediates").glob(
        "release/build/sedona-s2geography/*/out/share/s2/s2Config.cmake"))
    if len(found) != 1 or (found[0].parent / "s2Targets.cmake").exists():
        raise ValueError("The incomplete installed S2 config is no longer reproducible")
    original_toolchain = study / "source-build-openssl3-zlib/openssl.cmake"
    source = failed / "build/sources/baseline/c/sedona-s2geography"
    submodule = source / "s2geometry"
    revision = subprocess.check_output(["git", "-C", submodule, "rev-parse", "HEAD"], text=True).strip()
    path_entry = subprocess.check_output(["git", "-C", source, "ls-tree", "HEAD", "s2geometry"], text=True)
    if path_entry.split()[2] != revision:
        raise ValueError("S2 source differs from the pinned submodule")
    output = study / "s2-vendor-resolution"
    output.mkdir()
    fixed = output / "vendored-s2.cmake"
    fixed.write_text(original_toolchain.read_text() +
                     '\nset(CMAKE_DISABLE_FIND_PACKAGE_s2 TRUE CACHE BOOL "Use the pinned vendored S2" FORCE)\n')
    for name, toolchain in (("original", original_toolchain), ("corrected", fixed)):
        build = output / name
        command = ["cmake", "-S", str(source), "-B", str(build), "-G", "Ninja",
                   "-DCMAKE_C_COMPILER=/usr/bin/gcc", "-DCMAKE_CXX_COMPILER=/usr/bin/g++",
                   "-DCMAKE_BUILD_TYPE=Release", "-Ds2_DIR=" + str(found[0].parent),
                   "-DCMAKE_PREFIX_PATH=" + str(study / "native-s2-build/prefix"),
                   "-DCMAKE_TOOLCHAIN_FILE=" + str(toolchain)]
        run = subprocess.run(command, capture_output=True, text=True, timeout=180)
        log = run.stdout + run.stderr
        (output / (name + ".log")).write_text(log)
        if name == "original":
            if not run.returncode or "s2Targets.cmake" not in log:
                raise ValueError("The original probe did not reproduce the recorded failure")
        else:
            run.check_returncode()
            subprocess.run(["ninja", "-C", build, "-t", "query", "s2geometry/libs2.a"],
                           stdout=subprocess.DEVNULL, check=True)
            if "CMAKE_DISABLE_FIND_PACKAGE_s2:BOOL=TRUE" not in (build / "CMakeCache.txt").read_text():
                raise ValueError("The corrected probe did not select the vendored geometry library")
    result = {"failed_receipt": binding(proof), "incomplete_config": binding(found[0]),
              "pinned_s2_revision": revision, "toolchain": binding(fixed),
              "previous_toolchain": binding(original_toolchain),
              "original_configure_failed": True, "corrected_configure_passed": True,
              "vendored_s2_target_present": True, "model_calls": 0, "audience_trials": 0}
    (output / "READY.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
