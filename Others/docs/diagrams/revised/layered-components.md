# Layered architecture — component definitions

The application organizes functional components into four layers. Each layer exposes services to the layer above through an interface. Synchronous call/return is the main coordination mechanism.

## Presentation and application

| Diagram component | Responsibility | Implementation |
|---|---|---|
| User Interface | Collects author/player input and displays campaigns, sessions, operation results and reports. Calls the application gateway. | `ScreenController` and shared Streamlit pages |
| Application Gateway | Accepts commands, routes read queries, creates operation receipts and returns results or failures. | `LayeredGateway` |
| Workflow Coordinator | Selects the use case and orders its service calls. For a gameplay turn, coordinates preparation, planning, validation, narration, commit and reporting. | `LayeredApplication` |
| Operation Status | Stores request identity, progress, terminal state and result for submission and polling. | `OperationStatusStore` |

## Domain services

| Diagram component | Responsibility | Implementation |
|---|---|---|
| Account & Campaign Management | Handles accounts, campaign creation/publication and provider profiles. Related session-start and campaign-update operations use gameplay/update services. | `AccountService`, `WorldService`, `ProfileService`; supporting `GameplayService` and `UpdateService` |
| Campaign Editing | Manages structured campaign changes and reviewable AI proposals. AI-assisted editing uses the shared generation capability. | `EditorService`, with `WorldService` and `AIService` |
| Gameplay Control | Prepares sessions/turns, validates proposed effects, authorizes disclosure, constructs the player-visible view and commits accepted turns with their narration. | `GameplayService`, `KnowledgePolicy`, `UpdateService` |
| AI Generation | Generates action proposals, player-facing narration and editor proposals through a provider interface. Narration receives the authorized player view. | `AIService` |
| Reporting | Consumes committed-turn notices, updates statistics and retrieves reports. The coordinator invokes it directly after a successful commit. | `ReportingService` |
| Query Services | Returns read-only campaign, session and other application views without entering the command workflow. | `QueryService` |

## Infrastructure services

| Diagram component | Responsibility | Implementation |
|---|---|---|
| Persistence | Implements repository operations and atomic SQLite transactions, including durable turn state and completion notices. | `SQLiteStore` |
| Provider Access | Converts provider-neutral requests to the configured provider protocol and sends HTTP requests. | `CompatibleHttpProvider`, implementing `ProviderTransport` |
| Credential Services | Stores provider secrets through the OS vault and hashes/verifies account passwords. | `LocalCredentialStore`, `ScryptPasswordHasher` |

## Connectors and boundaries

| Connection | Connector type and behavior |
|---|---|
| UI → Application Gateway | **Procedure Call:** local synchronous submit, query and poll operations. |
| Application → Domain | **Procedure Call:** local synchronous calls through service interfaces. The coordinator explicitly controls command order. Queries go directly from the gateway to Query Services; polling reads Operation Status. |
| Domain Services → Persistence | **Data Access:** repository queries and atomic SQLite transactions read and update campaign, session and turn records. |
| AI Generation → Provider Access | **Adaptor:** converts application requests and provider responses between formats and protocols; exchanges messages with the external provider over HTTP. |
| Domain Services → Credential Services | **Procedure Call:** synchronously retrieves provider credentials and hashes or verifies passwords. |

Repository, provider and credential ports define the interfaces used by domain services. Local method calls implement these interfaces; SQLite transactions provide data-access semantics, and provider adapters supply protocol conversion and HTTP communication.

## One gameplay turn

1. The UI submits the action to the Application Gateway.
2. The Workflow Coordinator asks Gameplay Control to prepare the turn.
3. AI Generation proposes changes; Gameplay Control validates them and constructs the authorized player view.
4. AI Generation narrates that view.
5. Gameplay Control commits the turn through Persistence.
6. The coordinator invokes Reporting, and the gateway returns the operation result.

Intermediate values stay within the coordinated call. Reporting failure after commit does not undo the accepted turn; reporting can catch up from its durable notice. Provider and reporting delays extend the synchronous response.
