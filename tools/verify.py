"""One reproducible command for unit, integration and saved-asset checks.

Plain system Python. Each script runs in its own clean, noninteractive Blender.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def blender_path():
    from_path = os.environ.get("BLENDER_BIN") or shutil.which("blender")
    if from_path:
        return from_path
    return str(
        Path(os.environ.get("ProgramFiles", "C:/Program Files"))
        / "Blender Foundation/Blender 5.3/blender.exe"
    )


def run(cmd):
    env = {**os.environ, "PYTHONUTF8": "1"}
    process = subprocess.run(
        cmd,
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf8",
        errors="replace",
    )
    if process.returncode:
        print(process.stdout[-5000:], file=sys.stderr)
        raise SystemExit(f"Failed ({process.returncode}): {cmd}")
    return process.stdout.splitlines()


def validate(path):
    result = json.loads(run(["node", "tools/validate_glb.cjs", str(path)])[-1])
    result["file"] = path.name
    if result["numWarnings"]:
        raise RuntimeError(f"glTF warnings: {result}")
    return result


def fingerprints(files):
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blender", default=blender_path())
    parser.add_argument("--out", type=Path, help="also verify previously built .blend/.glb pairs")
    parser.add_argument("--khronos", action="store_true", help="also run the optional Node validator")
    parser.add_argument(
        "--compact", action="store_true", help="also compare sleepy.compact.glb with the source asset"
    )
    parser.add_argument(
        "--stride", action="store_true", help="also verify the 120-frame stride action and alternate clips"
    )
    parser.add_argument("--trot", action="store_true", help="verify the quadruped gait and saved action")
    parser.add_argument("--edit", action="store_true", help="reopen and compare the reduced Stride copy")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--benchmark", action="store_true")
    opt = parser.parse_args()
    if (opt.khronos or opt.compact or opt.stride or opt.trot or opt.edit) and not opt.out:
        parser.error("--khronos, --compact, --stride, --edit and --trot require --out")
    if opt.report and opt.report.suffix.lower() != ".json":
        parser.error("report must be a JSON path")
    if (
        opt.report
        and opt.out
        and opt.report.resolve().parent == opt.out.resolve()
        and opt.report.stem.lower()
        in ("piper", "ember", "beacon", "sleepy", "team", "stride", "stride-edit", "trot", "silhouette")
    ):
        parser.error("refusing to replace a build manifest")
    cli = [opt.blender, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1", "-P"]
    data = {"tests": {}, "assets": {}}
    cases = [
        ("test_geometry.py", ["--", "--benchmark"] if opt.benchmark else []),
        ("test_exchange.py", []),
        ("test_pipeline.py", []),
        ("test_live.py", []),
        ("test_motion.py", []),
        ("test_reduction.py", []),
        ("test_drapery.py", []),
        ("test_rig.py", ["--", "--recipes", "--sleepy"]),
    ]
    if opt.benchmark:
        cases.append(("bench_rig.py", []))
    for name, args in cases:
        output = run([*cli, "tests/" + name, *args])
        summary = [s for s in output if s.startswith(("PASS", "BENCH", "geometry + UV", "DRAPERY"))]
        if not summary:
            raise RuntimeError(f"{name}: no checks reported")
        data["tests"][name] = summary
        print(name, "ok", *summary[-1:], flush=True)
    if opt.out:
        folder = opt.out.resolve()
        assets = ["piper", "ember", "beacon", "sleepy"]
        if opt.stride or opt.edit:
            assets.append("stride")
        if opt.trot:
            assets.append("trot")
        for name in assets:
            files = [folder / (name + ext) for ext in (".blend", ".glb", ".json")]
            before = fingerprints(files)
            if name in ("stride", "trot"):
                test = f"test_{name}.py"
                output = run([*cli, "tests/" + test, "--", "--out", str(folder)])
                data["tests"][test] = [s for s in output if s.startswith("PASS")]
            else:
                output = run([*cli, "tests/roundtrip.py", "--", "--asset", name, "--out", str(folder)])
            report = json.loads(next(s.split(" ", 1)[1] for s in output if s.startswith("ROUNDTRIP ")))
            if opt.khronos:
                report["khronos"] = validate(files[1])
            metadata = json.loads(files[2].read_text(encoding="utf-8"))["assets"][name]
            if (
                not metadata["ok"]
                or metadata["counts"] != report["counts"]
                or fingerprints(files) != before
            ):
                raise RuntimeError(f"asset integrity mismatch: {name}")
            report["sha256"] = before
            data["assets"][name] = report
            print(
                "PASS",
                name,
                report["vertex_samples"],
                "samples, max error",
                report["max_position_error_m"],
                flush=True,
            )
        if opt.edit:
            files = [folder / ("stride-edit" + ext) for ext in (".blend", ".json")]
            before = fingerprints(files)
            output = run([*cli, "tests/test_reduction.py", "--", "--out", str(folder)])
            report = json.loads(next(s.split(" ", 1)[1] for s in output if s.startswith("REDUCTION ")))
            if fingerprints(files) != before:
                raise RuntimeError("reduced action file changed during validation")
            data["edit"] = dict(report, sha256=before)
            print("PASS edit", report["world"]["vertex_samples"], "samples", flush=True)
        if opt.compact:
            files = [folder / ("sleepy" + ext) for ext in (".blend", ".glb", ".compact.glb")]
            before = fingerprints(files)
            args = ["--benchmark"] if opt.benchmark else []
            output = run([*cli, "tests/test_compact.py", "--", "--out", str(folder), *args])
            report = {
                s.split(" ", 1)[0][8:].lower(): json.loads(s.split(" ", 1)[1])
                for s in output
                if s.startswith("COMPACT_")
            }
            if not {"motion", "buffers"} <= report.keys() or fingerprints(files) != before:
                raise RuntimeError("compact asset integrity mismatch")
            if opt.khronos:
                report["khronos"] = validate(files[-1])
            report["sha256"] = before
            data["compact"] = report
            print("PASS compact", report["motion"]["vertex_samples"], "samples", flush=True)
    if opt.report:
        opt.report.parent.mkdir(parents=True, exist_ok=True)
        opt.report.write_text(
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf8"
        )


if __name__ == "__main__":
    main()
