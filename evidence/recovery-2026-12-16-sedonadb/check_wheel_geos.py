"""Prepare the lab linker path from the GEOS binaries used by the Original wheel."""
import ctypes
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def prepare(output):
    wheel = importlib.metadata.distribution("sedonadb")
    if wheel.version != "0.5.0":
        raise ValueError("Expected the measured SedonaDB 0.5.0 wheel")
    binaries = {}
    for name in ("geos", "geos_c"):
        matches = [wheel.locate_file(item).resolve(strict=True) for item in wheel.files or []
                   if re.fullmatch(rf"sedonadb\.libs/lib{name}-[0-9a-f]+\.so\.[\d.]+", str(item))]
        if len(matches) != 1:
            raise ValueError(f"Expected one wheel-bundled {name} library, found {len(matches)}")
        binaries[name] = matches[0]
    library = ctypes.CDLL(str(binaries["geos_c"]))
    library.GEOSversion.restype = ctypes.c_char_p
    reported = library.GEOSversion().decode("ascii")
    version = reported.split("-")[0]
    if tuple(map(int, version.split("."))) < (3, 12, 0):
        raise ValueError("The SedonaDB source requires GEOS 3.12 or newer")
    output.mkdir(parents=True, exist_ok=False)
    (output / "libgeos_c.so").symlink_to(binaries["geos_c"])
    # Use the Original wheel's location to resolve both hashed ELF names.
    wheel_dir = binaries["geos_c"].parent
    flags = f"-C link-arg=-Wl,-rpath,{wheel_dir}"
    source = output / "geos.rs"
    source.write_text('extern "C" { fn GEOSversion() -> *const std::os::raw::c_char; }\n'
                      'fn main() { let v = unsafe {std::ffi::CStr::from_ptr(GEOSversion())};'
                      'println!("{}",v.to_str().unwrap()); }\n')
    executable = output / "check-geos"
    subprocess.run(["rustc", source, "-L", str(output), "-l", "dylib=geos_c",
                    *flags.split(), "-o", executable], check=True)
    clean = {key: value for key, value in os.environ.items() if key not in ("LD_PRELOAD", "LD_LIBRARY_PATH")}
    observed = subprocess.check_output([executable], text=True, env=clean).strip()
    ldd = subprocess.check_output(["ldd", executable], text=True, env=clean)
    if observed != reported or not all(str(path) in ldd for path in binaries.values()):
        raise RuntimeError(f"Standalone link did not select the measured wheel libraries:\n{ldd}")
    return {"version": reported, "linked_version": observed, "ldd": ldd,
            "libraries": {key: {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                          for key, path in binaries.items()},
            "build_environment": {"GEOS_LIB_DIR": str(output), "GEOS_VERSION": version,
                                  "CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS": flags}}


if __name__ == "__main__":
    target = Path(sys.argv[1]).absolute()
    proof = prepare(target)
    (target / "READY.json").write_text(json.dumps(proof, indent=2)+"\n")
    print(proof["linked_version"])
