# Supplementary scenario evidence

These tests support the [scenario assessment](SCENARIOS.md) and supplement the [original experiments](REPORT.md).

## Test setup

Both architectures used the same campaign and actions, with a fresh session for each trial. Tests ran one at a time, alternating architecture order. Controlled tests used fixed AI delays. Live tests used `deepseek-flash`. Measurements cover backend response time, successful completion and saved gameplay, excluding browser rendering.

The timing targets were successful completion within 15 seconds and an Event-Based pending receipt within 250 ms. Repeated requests had to produce no extra commits or AI calls.

## C1: Controlled turn latency

One movement action was repeated three times per architecture, with delays of six seconds for both planning and narration.

| Measurement | Layered | Event-Based |
|---|---:|---:|
| Completed within 15 seconds | 3 / 3 | 3 / 3 |
| Median completion, seconds | 12.033 | 12.031 |
| Completion range, seconds | 12.032–12.033 | 12.024–12.034 |
| Maximum time to pending receipt | — | 0.090 ms |

Both met the target. Each trial saved and reported one turn. Duplicate requests made no extra AI calls. Layered returned the completed result rather than a pending receipt.

[Recorded results and protocol](results/scenarios/C1/)

## D1: Live DeepSeek turns

Five actions were repeated three times per architecture: two movements, observing the room, greeting an NPC and picking up a visible item.

| Measurement | Layered | Event-Based |
|---|---:|---:|
| Completed within 15 seconds | 13 / 15 | 13 / 15 |
| Rejected | 2 | 2 |
| Median for successful turns, seconds | 4.704 | 5.914 |
| Range for successful turns, seconds | 3.634–8.118 | 4.174–12.888 |
| Maximum time to pending receipt | — | 0.107 ms |

All four rejections were pickup attempts and left gameplay unchanged. Every response arrived within 15 seconds, but neither architecture met the requirement that every turn succeed. Completed turns saved and reported once. Duplicate requests caused no extra AI calls.

The private test marker reached planning but was absent from narrator inputs, stored narration and complete receipts. No transport errors occurred.

Completion statistics exclude rejections. This small live sample does not establish a general speed advantage for either architecture.

[Recorded results and protocol](results/scenarios/D1/)

## D2: Pickup rejections

Two additional trials, one per architecture, returned “Plan cites information outside the player view.” The knowledge policy rejected unauthorized fact references before narration or commit. The offending identifiers were not retained, so the exact cause of each earlier D1 rejection remains unknown.

[Recorded results and protocol](results/scenarios/D2/)

## M1: Add a completion observer

An observer that records results in memory was added to temporary copies of both builds. The change was limited to two modules and had to record each completed turn once without changes to gameplay rules, providers, schema or UI.

| Architecture | Connection added | Modules changed | Lines added | Result |
|---|---|---:|---:|---|
| Layered | Direct coordinator call | 2 | 8 | One observation and committed turn |
| Event-Based | Topic subscription | 2 | 8 | One observation and committed turn |

Both passed, including duplicate-submission checks. Layered changed its coordinator. Event-Based left the publisher unchanged. Line counts include blanks. Developer time was not measured.

[Results and change patches](results/scenarios/M1/)

<details>
<summary>Reproduce the tests</summary>

Run from the repository root with its Python environment active. Use new output directories. For live tests, paste your API key when prompted. It will not appear on screen.

```bash
python Others/scripts/risk/scenario_probe.py --repo . --output /tmp/cs7319-C1-new --mode controlled
python Others/scripts/risk/scenario_probe.py --repo . --output /tmp/cs7319-D1-new --mode live --model deepseek-flash
python Others/scripts/risk/modifiability_probe.py --repo . --output /tmp/cs7319-M1-new --probe Others/scripts/risk/scenario_probe.py
python Others/docs/risk/results/scenarios/measured-source/pickup_diagnostic.py.txt --repo . --output /tmp/cs7319-D2-new --mode live --model deepseek-flash --repetitions 1
```

</details>
