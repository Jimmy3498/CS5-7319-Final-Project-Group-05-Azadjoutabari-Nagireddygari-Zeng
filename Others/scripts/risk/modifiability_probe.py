"""M1: add one completion observer in disposable application copies."""

import argparse
import difflib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--probe", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    results = []
    consumer = (
        "observed = []\n\n\n"
        "def consume(notice):\n"
        "    observed.append((notice.event_id, notice.session_id, notice.revision))\n"
    )
    for arch, folder, file, needle, addition in (
        (
            "layered",
            "Selected",
            "layered/application.py",
            '        s.gameplay.acknowledge("result", commit.notice.event_id)\n',
            "        consume(commit.notice)\n",
        ),
        (
            "event_based",
            "Unselected",
            "event_based/gateway.py",
            "        self.handlers.register()\n",
            '        self.bus.subscribe(Topic.TURN_COMMITTED, "scenario-audit", lambda m: consume(m.notice))\n',
        ),
    ):
        with tempfile.TemporaryDirectory(prefix="cs7319-change-exercise-") as tmp:
            root = Path(tmp)
            shutil.copytree(
                args.repo / folder,
                root / folder,
                ignore=shutil.ignore_patterns(".local", "__pycache__", "dist", "*.zip"),
            )
            target = root / folder / file
            before = target.read_text()
            assert before.count(needle) == 1
            after = before.replace(
                "from shared.", "from shared.audit_probe import consume\n\nfrom shared.", 1
            )
            after = after.replace(
                needle, needle + addition if arch == "layered" else addition + needle
            )
            target.write_text(after)
            (root / folder / "shared/audit_probe.py").write_text(consumer)
            changed = {file: (before, after), "shared/audit_probe.py": ("", consumer)}
            diff = "".join(
                "".join(
                    difflib.unified_diff(
                        old.splitlines(True),
                        new.splitlines(True),
                        fromfile="a/" + folder + "/" + name,
                        tofile="b/" + folder + "/" + name,
                    )
                )
                for name, (old, new) in changed.items()
            )
            (args.output / (arch + ".patch")).write_text(diff)
            added = sum(
                line.startswith("+") and not line.startswith("+++") for line in diff.splitlines()
            )
            run = subprocess.run(
                [
                    sys.executable,
                    str(args.probe),
                    "--repo",
                    str(root),
                    "--architecture",
                    arch,
                    "--audit",
                    "--delay",
                    "0",
                ],
                text=True,
                capture_output=True,
                timeout=30,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            if run.returncode:
                raise RuntimeError("Change exercise failed: " + arch)
            result = json.loads(run.stdout)
            assert result["audit_notifications"] == 1
            assert result["accepted_turns"] == result["revision"] == result["reported_turns"] == 1
            assert result["status"] == "completed" and result["replay_extra_calls"] == 0
            results.append(
                {
                    "architecture": arch,
                    "files_touched": list(changed),
                    "added_lines_including_blanks": added,
                    "trial": result,
                }
            )
    evidence = {
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=args.repo)
        .decode()
        .strip(),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "probe_sha256": hashlib.sha256(args.probe.read_bytes()).hexdigest(),
        "criterion": "At most two modules touched; no gameplay, provider, schema, or UI edits; "
        "one observer notification and one committed turn after duplicate submission.",
        "results": results,
    }
    (args.output / "results.json").write_text(json.dumps(evidence, indent=2) + "\n")
    print(
        json.dumps(
            {
                r["architecture"]: {
                    "files": len(r["files_touched"]),
                    "added_lines": r["added_lines_including_blanks"],
                }
                for r in results
            }
        )
    )


if __name__ == "__main__":
    main()
