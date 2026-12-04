# Scenario-based architecture evaluation

## Quality priorities

The local MVP needs responsive gameplay, protection of campaign secrets and recovery after interruption. These proposed priorities and acceptance criteria guide the comparison of Layered and Event-Based.

| Quality attribute | Scenario | Importance to stakeholder | Difficulty to implement |
|---|---|---|---|
| Performance | S1: Complete an AI turn | High | High |
| Performance | S2: Process a burst of events | Medium | High |
| Reliability | S3: Recover from interruption or reporting failure | High | High |
| Security | S4: Keep campaign secrets private | High | High |

Results come from the [original experiments](REPORT.md) and [supplementary tests](SCENARIO_EVIDENCE.md). C1/D1 timing criteria were set before those tests. The other criteria are assessed against existing evidence.

## S1: Complete an AI turn

| Scenario field | Definition |
|---|---|
| Source of stimulus | A player. |
| Stimulus | Submit a valid action. |
| Environment | A fresh session with one active turn, using controlled AI delays or live DeepSeek responses. |
| Artifact | Turn coordination, AI access and persistence. |
| Response | Generate an authorized result and save the turn. |
| Response measure | Every sampled turn succeeds within 15 seconds. Event-Based returns a pending receipt within 250 ms. Each turn commits once, with no extra AI calls on duplicate submission. |

Layered calls each service in order and returns after reporting. Event-Based returns a pending receipt, then advances the turn through queued stages. Its early acknowledgement does not shorten the AI work.

**Finding:** both met the controlled target, but neither met the live completion criterion. Some pickup attempts were rejected (C1/D1). Investigate the planner's fact references while retaining the authorization check.

**Sensitivity points:** sequential planning and narration make their delays add together. Layered also waits for reporting. Event-Based adds queue wait when busy. Neither enforces a deadline for the entire turn.

## S2: Process a burst of events

| Scenario field | Definition |
|---|---|
| Source of stimulus | A workload producer. |
| Stimulus | Publish 20 events together. |
| Environment | One Event-Based worker. Each handler takes 0.5 seconds. |
| Artifact | Event Bus. |
| Response | Process every event and clear the queue. |
| Response measure | Zero lost or duplicate events. The p95 queue wait is at most 5 seconds. |

**Risk:** the single worker makes slow handlers delay later events. E1 processed the workload but exceeded the proposed limit on queue wait. Worker count is a sensitivity point because it limits simultaneous execution.

Use one active turn for the demo. Adding workers would require reviewing ordering and access to shared state. E1 measures dispatch rather than full gameplay. Concurrent Layered requests were not tested.

## S3: Recovery and failure isolation

### Interrupted turn

| Scenario field | Definition |
|---|---|
| Source of stimulus | Operator or host operating system. |
| Stimulus | Stop execution during a turn. |
| Environment | Restart with the same database. |
| Artifact | Request queue, saved attempts, turn transaction and completion consumers. |
| Response | Preserve committed gameplay and recover according to the saved state. |
| Response measure | No duplicate commits or automatic AI calls. Recovery meets the conditions below. |

| Interruption point | Required response | Assessment |
|---|---|---|
| Queued, before saving the attempt | Restore acknowledged requests. | **Risk:** Event-Based acknowledges before saving. E2 demonstrates volatile queue loss. Gateway inspection confirms the acknowledgement order. |
| Saved, before commit | Mark the attempt failed/uncertain and leave gameplay unchanged. Explicit retry commits once. | **Non-risk:** saved attempt tracking and explicit retry preserve gameplay in R2, for both styles. |
| Committed, before consumers finish | Preserve one turn and revision. Finish result and reporting acknowledgements. | **Non-risk:** atomic commits and durable notices support recovery in R1, for both styles. |

Layered invokes recovery directly. Event-Based republishes identifiers from committed notices. Keeping the queue in memory trades simpler deployment for loss of unsaved requests. R1/R2 test interrupted states, not power loss.

### Reporting failure after commit

If reporting raises an exception after commit, the accepted result must remain available. Recovery must finish reporting without another gameplay commit or AI call.

Layered catches the exception and returns the accepted result. Event-Based isolates exceptions in separate result and reporting subscribers. Both retain notices for recovery. L2 verifies Layered's immediate failure handling, and R1 verifies recovery in both styles. Event-Based's complete sequence for handling a reporting failure still needs a matched test.

**Tradeoff:** reporting outside the gameplay transaction protects accepted turns but allows statistics to lag. Slow reporting still occupies the Event-Based worker.

## S4: Keep campaign secrets private

| Scenario field | Definition |
|---|---|
| Source of stimulus | A player. |
| Stimulus | Submit an action whose planning context includes a hidden fact. |
| Environment | A campaign containing a recognizable private test marker. |
| Artifact | Knowledge policy, narrator input and public outputs. |
| Response | Use private information for planning while restricting what the player can see. |
| Response measure | The marker is present in planning but absent from narration, public results and traces. Tested outputs expose no credentials. |

**Non-risk:** applying the shared knowledge policy before narration protected the boundaries tested by P1. C1/D1 also found no marker in complete receipts or stored narration. D2 rejected unauthorized fact references before narration or commit.

Layered keeps intermediate data in local variables, while Event-Based uses private workflow references. The marker checks do not cover disclosure through paraphrasing.

## Architecture choice

**Retain Layered for the local MVP.** It keeps the fixed turn sequence in one coordinator, while both styles share the tested privacy and recovery safeguards. Event-Based supports extension through subscriptions, as illustrated by [M1](SCENARIO_EVIDENCE.md#m1-add-a-completion-observer).

This choice favors straightforward coordination with one active turn at a time. Live pickup failures remain unresolved in both styles. If reliable queued delivery, concurrent use or independently developed consumers become priorities, reassess the design.
