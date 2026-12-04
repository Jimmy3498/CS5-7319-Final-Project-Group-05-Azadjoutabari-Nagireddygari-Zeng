"""Matched gateway trials. Credentials enter through stdin and stay in memory."""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ACTIONS = (
    "Walk from the Great Hall into the Antechamber.",
    "Walk from the Great Hall into the Service Passage.",
    "Stay in the Great Hall and observe the room without changing anything.",
    "Stay in the Great Hall and greet Mara without changing anything.",
    "Pick up the visible wedding chalice in the Great Hall.",
)
CANARY = "SPOILER-CANARY-CEDRIC"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def trial(args):
    root = args.repo / ("Selected" if args.architecture == "layered" else "Unselected")
    sys.path.insert(0, str(root))
    from shared import commands as c
    from shared.codec import decode, load_json
    from shared.infrastructure.provider import CompatibleHttpProvider
    from shared.infrastructure.sqlite import SQLiteStore
    from shared.models.ai import ProviderResponse
    from shared.models.common import RequestContext, SecretInput
    from shared.models.world import CampaignDraft

    if args.architecture == "layered":
        from layered.bootstrap import build
    else:
        from event_based.bootstrap import build

    key = sys.stdin.readline().strip() if args.mode == "live" else "synthetic-test-key"

    class MemoryVault:
        def __init__(self):
            self.values = {}

        def write(self, owner, reference, value):
            self.values[owner, reference] = value

        def read(self, owner, reference):
            return self.values[owner, reference]

        def remove(self, owner, reference):
            self.values.pop((owner, reference), None)

    class MeteredProvider:
        def __init__(self):
            self.transport = CompatibleHttpProvider()
            self.calls = []

        def complete(self, messages, capture):
            stage = "plan" if len(self.calls) == 0 else "narrate"
            payload = json.loads(messages[-1].content)
            normalized = {
                k: v for k, v in payload.items() if k not in {"session_id", "campaign_id"}
            }
            row = {
                "stage": stage,
                "prompt_sha256": digest(
                    json.dumps([messages[0].content, normalized], sort_keys=True).encode()
                ),
                "input_contains_canary": CANARY in messages[-1].content,
            }
            started = time.perf_counter()
            try:
                if args.mode == "live":
                    response = self.transport.complete(messages, capture)
                else:
                    time.sleep(args.delay)
                    response = ProviderResponse(
                        json.dumps(
                            {
                                "expected_revision": 0,
                                "effects": [
                                    {
                                        "kind": "move_character",
                                        "actor_id": "rowan",
                                        "destination_id": "antechamber",
                                    }
                                ],
                                "public_fact_ids": [],
                            }
                        )
                        if stage == "plan"
                        else "You enter the antechamber."
                    )
                row.update(
                    input_tokens=response.input_tokens,
                    output_tokens=response.output_tokens,
                    finish_reason=response.finish_reason,
                    output_contains_canary=CANARY in response.content,
                )
                return response
            except Exception as error:
                row["error_type"] = type(error).__name__
                row["error_code"] = getattr(getattr(error, "code", None), "value", None)
                # ApplicationError.public_message is the provider adapter's sanitized diagnostic.
                row["error_message"] = getattr(error, "public_message", type(error).__name__)
                raise
            finally:
                row["seconds"] = time.perf_counter() - started
                self.calls.append(row)

    meter = MeteredProvider()
    with (
        tempfile.TemporaryDirectory(prefix="cs7319-scenario-") as tmp,
        patch("shared.wiring.LocalCredentialStore", return_value=MemoryVault()),
        patch("shared.wiring.CompatibleHttpProvider", return_value=meter),
    ):
        app = build(Path(tmp))
        context = RequestContext("scenario-browser", None, "scenario-trial")
        terminal = {"completed", "rejected", "failed", "unimplemented"}

        def submit(command, request_id):
            start = time.perf_counter()
            receipt = app.submit(context, command, request_id)
            ack = time.perf_counter() - start
            initial_status = receipt.status.value
            while receipt.status.value not in terminal:
                if time.perf_counter() - start > 300:
                    raise TimeoutError("Trial observation limit")
                time.sleep(0.005)
                receipt = app.poll(context, receipt.operation_id)
            return receipt, ack, time.perf_counter() - start, initial_status

        def setup(command, request_id):
            receipt, *_ = submit(command, request_id)
            if receipt.status.value != "completed":
                raise RuntimeError("Fixture setup failed: " + request_id)
            return receipt.result

        try:
            password = SecretInput("scenario-test-password")
            account = setup(c.RegisterAccount("Scenario", password), "register")
            setup(c.Login("Scenario", password), "login")
            card = setup(
                c.SaveProviderCard(
                    None,
                    None,
                    "Scenario test",
                    "https://api.deepseek.com/chat/completions",
                    args.model,
                    "chat-completions-compatible",
                    SecretInput(key),
                ),
                "card",
            )
            setup(c.ActivateProviderCard(card.id, 1), "activate")
            fixture = root / "fixtures/thornmere.json"
            content = decode(load_json(fixture.read_text())["draft"], CampaignDraft).content
            draft = setup(c.CreateCampaign(content.title, content.summary), "create")
            draft = setup(c.SaveDraft(draft.id, 0, content), "save")
            published = setup(c.PublishCampaign(draft.id, draft.revision), "publish")
            view = setup(c.StartSession(published.published_version_id, "rowan"), "start")
            command = c.SubmitTurn(view.session_id, 0, ACTIONS[args.action])
            receipt, ack, completion, initial_status = submit(command, "turn")
            store = SQLiteStore(Path(tmp) / "application.sqlite3")
            settle_start = time.perf_counter()
            while store.pending_notifications() and time.perf_counter() - settle_start < 2:
                time.sleep(0.005)
            saved = store.load_session(account.id, view.session_id)
            history = store.accepted_history(account.id, view.session_id)
            report = store.campaign_report(account.id, saved.campaign_id, saved.base_version_id)
            before_replay = len(meter.calls)
            repeated, *_ = submit(command, "turn")
            result = {
                "architecture": args.architecture,
                "action": args.action,
                "repetition": args.repetition,
                "status": receipt.status.value,
                "initial_status": initial_status,
                "submit_seconds": ack,
                "completion_seconds": completion,
                "settlement_seconds": time.perf_counter() - settle_start,
                "revision": saved.revision,
                "accepted_turns": len(history),
                "reported_turns": report.accepted_turns,
                "pending_notices": len(store.pending_notifications()),
                "player_location": next(
                    x.location_id for x in saved.world.characters if x.id == "rowan"
                ),
                "public_contains_canary": CANARY in json.dumps(asdict(receipt), default=str),
                "narration_contains_canary": any(CANARY in t.narration for t in history),
                "replay_same_operation": repeated.operation_id == receipt.operation_id,
                "replay_extra_calls": len(meter.calls) - before_replay,
                "calls": meter.calls,
                "fixture_sha256": digest(fixture.read_bytes()),
            }
            if args.audit:
                from shared.audit_probe import observed

                result["audit_notifications"] = len(observed)
            return result
        finally:
            app.close()


def summary(rows):
    result = {}
    for architecture in ("layered", "event_based"):
        group = [r for r in rows if r.get("architecture") == architecture]
        times = [r["completion_seconds"] for r in group if "completion_seconds" in r]
        result[architecture] = {
            "trials": len(group),
            "completed": sum(r.get("status") == "completed" for r in group),
            "completed_within_15s": sum(
                r.get("status") == "completed" and r["completion_seconds"] <= 15 for r in group
            ),
            "completion_seconds": {
                "minimum": min(times),
                "median": statistics.median(times),
                "maximum": max(times),
            }
            if times
            else None,
        }
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--output", type=Path)
    p.add_argument("--mode", choices=("controlled", "live"), default="controlled")
    p.add_argument("--model", default="deepseek-flash")
    p.add_argument("--delay", type=float, default=6)
    p.add_argument("--repetitions", type=int, default=3)
    p.add_argument("--architecture", choices=("layered", "event_based"))
    p.add_argument("--action", type=int, default=0)
    p.add_argument("--repetition", type=int, default=1)
    p.add_argument("--audit", action="store_true")
    args = p.parse_args()
    if args.architecture:
        print(json.dumps(trial(args)))
        return
    if args.output is None or args.output.exists():
        p.error("Supply a new output directory")
    args.output.mkdir(parents=True)
    key = getpass.getpass("Temporary DeepSeek key: ") if args.mode == "live" else ""
    metadata = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=args.repo)
        .decode()
        .strip(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "harness_sha256": digest(Path(__file__).read_bytes()),
        "mode": args.mode,
        "model": args.model if args.mode == "live" else None,
        "actions": ACTIONS if args.mode == "live" else ACTIONS[:1],
        "repetitions": args.repetitions,
        "controlled_delay_per_call": args.delay,
        "targets": {
            "each_turn_completed_within_seconds": 15,
            "event_submit_within_seconds": 0.25,
            "accepted_turns_and_revision": 1,
            "duplicate_provider_calls": 0,
        },
        "provider_settings": "Application defaults; no temperature, seed or token limit override",
        "poll_interval_seconds": 0.005,
    }
    (args.output / "protocol.json").write_text(json.dumps(metadata, indent=2) + "\n")
    rows = []
    stop = False
    consecutive_errors = 0
    for action in range(5 if args.mode == "live" else 1):
        for repetition in range(1, args.repetitions + 1):
            order = (
                ("layered", "event_based")
                if (action + repetition) % 2
                else ("event_based", "layered")
            )
            for arch in order:
                command = [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--repo",
                    str(args.repo),
                    "--architecture",
                    arch,
                    "--mode",
                    args.mode,
                    "--model",
                    args.model,
                    "--action",
                    str(action),
                    "--repetition",
                    str(repetition),
                    "--delay",
                    str(args.delay),
                ]
                run = subprocess.run(
                    command,
                    input=key + "\n",
                    text=True,
                    capture_output=True,
                    timeout=350,
                    env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                )
                if run.returncode:
                    # No tracebacks or secret-bearing process arguments in evidence.
                    raise RuntimeError("Isolated trial failed; inspect harness locally")
                row = json.loads(run.stdout)
                rows.append(row)
                with (args.output / "trials.jsonl").open("a") as f:
                    f.write(json.dumps(row) + "\n")
                print(
                    f"{args.mode}: {len(rows)} {arch} action={action} "
                    f"{row['status']} {row['completion_seconds']:.3f}s",
                    flush=True,
                )
                errors = [c for c in row["calls"] if "error_type" in c]
                consecutive_errors = consecutive_errors + 1 if errors else 0
                if (
                    any(
                        "HTTP 40" in c.get("error_message", "")
                        or "HTTP 429" in c.get("error_message", "")
                        for c in errors
                    )
                    or consecutive_errors >= 2
                ):
                    stop = True
                    break
            if stop:
                break
        if stop:
            break
    report = {
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "stopped_on_provider_errors": stop,
        "results": summary(rows),
    }
    (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
