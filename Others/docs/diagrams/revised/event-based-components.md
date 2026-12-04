# Event-Based architecture — component definitions

Functional components subscribe to message topics and publish subsequent notifications through an **Event Bus**. The Event Bus provides communication and coordination. Handlers are methods of `ComponentHandlers`.

## Entry and read path

| Diagram component | Responsibility | Implementation |
|---|---|---|
| User Interface | Submits actions, polls operation status and displays application views and completed results. | `ScreenController` and shared Streamlit pages |
| Application Gateway | Maps a command to a request topic, enqueues the message and returns a pending receipt. Query and polling calls use the direct read path. | `EventGateway` |
| Query & Status Services | Returns read-only views and operation receipts through direct synchronous calls. | `QueryService`, `OperationStatusStore` |

## Functional components around the bus

| Diagram component | Responsibility and event role | Handler mapping |
|---|---|---|
| Account & Campaign Management | Command subscriber for account, campaign and profile actions. Related session-start and campaign-update commands are grouped here. Completes these operations through shared services and status updates. | `account`, `campaign`, `profile`, `start_session`, `update_session` |
| Campaign Editing | Subscriber/publisher group for preparing context, generating a proposal and retaining it for review. A separate subscriber handles proposal review. | `editor_requested`, `editor_model`, `editor_candidate`, `review_editor` |
| Gameplay Control | Subscriber/publisher group for turn admission, validation, disclosure and player-view projection. Also handles explicit retry and failed-attempt bookkeeping. | `turn_requested`, `validate_turn`, `retry`, `failure_consumer`; `fail_turn` translates errors into failure notifications |
| AI Generation | Subscriber/publisher group for action planning and narration. Planning and narration are distinct subscriptions, separated by Gameplay Control's validation. The narrator receives only the authorized player view. | `director_model`, `narrator_model` |
| Turn Persistence | Consumes narration-ready work, commits the validated turn atomically, then publishes its durable completion notice. | `commit_turn` → `GameplayService.commit` → repository |
| Result Delivery | Subscribes to the committed notification, places the live result into operation status, acknowledges result consumption and releases private work. The UI obtains the result by polling. | `result_consumer` |
| Reporting | Separately subscribes to the same committed notification and updates campaign statistics through the reporting service. | `report_consumer` |

## Event Bus connector

| Property | Current implementation |
|---|---|
| Type and role | Event connector providing communication and coordination through topic-based publish/subscribe. |
| Implementation | `InProcessBus`, `Message`, topic registrations and the dispatch loop. |
| Submission | Publication enqueues work and returns to the caller. |
| Dispatch | One background worker removes messages from a FIFO queue and invokes matching subscribers sequentially. |
| Subscription | Handlers are registered before the worker starts. The bus selects subscribers by topic. |
| Message data | Initial request messages carry command data; intermediate messages carry private-work references; committed notifications carry durable notice identities. |
| Buffering | Unbounded, in-memory, volatile queue. |
| Failure isolation | A subscriber exception is reported without preventing the bus from attempting the other subscribers for that message. |

## Topic sequence for one gameplay turn

| Input topic | Logical component / handler | Output topic |
|---|---|---|
| `turn.requested` | Gameplay Control / `turn_requested` | `turn.context_prepared` |
| `turn.context_prepared` | AI Generation / `director_model` | `turn.plan_proposed` |
| `turn.plan_proposed` | Gameplay Control / `validate_turn` | `turn.validated_for_narration` |
| `turn.validated_for_narration` | AI Generation / `narrator_model` | `turn.narration_proposed` |
| `turn.narration_proposed` | Turn Persistence / `commit_turn` | `turn.committed` |
| `turn.committed` | Result Delivery and Reporting / two registered subscribers | Operation-result update and statistics update |

## Shared support and recovery

Handlers call shared domain services, SQLite repositories, provider adapters and credential services synchronously. `WorkflowStateStore` holds private, in-memory stage data addressed by opaque references.

`CompletionRecovery` republishes identifiers from durable committed notices on startup. It does not replay provider calls or restore volatile queued messages. Both bootstraps mark interrupted running attempts failed.

Slow handlers delay queued work, and shutdown can discard messages that have not reached durable admission. New consumers register for topics and follow their payload contracts.
