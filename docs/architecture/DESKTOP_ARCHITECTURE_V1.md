# Desktop Architecture v1

## Scope and dependency direction

The desktop package is a PySide6 adapter over application services. Widgets own layout,
presentation state and user intent only. They do not execute SQL, inspect SQLite tables,
implement geometry, or call numerical backends directly.

The dependency direction is:

`main → composition → shell/controllers → application services → repository ports`

The composition root is the only desktop package area allowed to import and assemble concrete
project-scoped storage adapters. `ProjectSession` depends on bootstrap/database protocols and a
typed service-bundle factory; it owns the resulting connection lifetime but exposes neither the
connection nor repositories to views. The composition root also owns application-scoped
registries, preferences and the background runner.

## Fifteen foundation blocks

The first shell implementation increment consists of these independently testable blocks:

1. Thin import-safe executable entry point.
2. Stable shell configuration and object identifiers.
3. Explicit `ApplicationComposition` with dependency overrides.
4. Stateful `ProjectSession` and factory.
5. Immutable project summary, capabilities and generation token.
6. Canonical error-to-presentation mapping.
7. Canonical action registry and project preconditions.
8. Versioned UI preferences and recent-project MRU.
9. Typed project-scoped selection store with origin propagation.
10. Immutable workspace descriptors and ordered registry.
11. Lazy `WorkspaceHost` lifecycle and failure isolation.
12. Orchestration-only `MainWindow` with stable dock layout.
13. Project navigator presentation and source selection publishing.
14. Inspector plus Operations/Results presentation hosts.
15. New/open/close/switch project coordination with characterization and boundary tests.

## Entry point and composition

`reconstellate_desktop.main` may create or reuse `QApplication`, create the default
composition, show one main window and enter the event loop. Importing it creates no widget,
connection, directory, project or backend.

`ApplicationComposition` owns application-scoped `UiPreferences`, `ActionRegistry`,
`WorkspaceRegistry`, `BackgroundRunner`, `SelectionStore` and `ProjectSessionFactory`.
Tests may supply any of these explicitly without a service locator or module-global mutable
state.

Concrete `reconstellate_storage` imports are confined to `composition`. An AST boundary test
enforces this rule for every other desktop module, so shell panels and workspaces cannot regain
direct storage access during later feature work.

## Project session

`ProjectSession` has `closed`, `opening`, `open`, `closing` and `failed` states. Create and
open share one assembly path after `ProjectBootstrapper` returns an `OpenProject`. The session
then owns the connection and project-scoped source/profile-library services. Failed assembly
closes a partially opened connection. Close is idempotent, drops service references and
increments the generation.

The shell sees only `ProjectSummary`, `ProjectCapabilities`, `ProjectSessionToken` and the
typed `ProjectServiceBundle`. A token is valid only while its project/generation remains the
active open session; asynchronous callbacks must use it to reject late results.

When the bundle provides an `AttemptRecoveryService`, opening a project runs its reopen pass
before the session becomes `open`: attempts that the previous application session left queued
or running are closed as `interrupted`, and the result is available as `recovery_report` until
the session closes. A record that cannot be closed is reported there instead of failing the
open, so project data stay reachable. The default bundle provides the service on top of the
profile-matching services it composes (fitting, retrieval, the combined workflow and the run
repository), so opening a project closes abandoned attempts and runs of every composed kind.

For compatibility with the existing automated workflow, `ReconstellateMainWindow` temporarily
retains `create_project_at`, `open_project_at` and `register_source_path`. These methods now
delegate to the same session and workspace paths as canonical actions and return presentation
summaries rather than exposing `OpenProject`. They are migration shims, not alternate
architecture.

## Shell and workspaces

`MainWindow` owns the persistent layout: Project Navigator, Workspace Host, Inspector,
Operations/Results and status bar. It coordinates actions and state transitions but does not
own database or feature algorithms. The no-project state is explicit, and switching projects
first creates the candidate session so a failed target cannot corrupt the active session.

Workspace descriptors have stable ids, ordering, supported selection kinds, optional
capability requirements and factories. `WorkspaceHost` creates a workspace lazily, suspends the
previous controller, activates it with the current selection, consults `can_close`, disposes
project views before closing their session, and substitutes a diagnostic unavailable view when
one factory fails. The registered ids are `source-profile`, `profile-library`, `mesh`,
`matching`, `reconstruction` and `benchmark`; unfinished workspaces create no domain data.
Switching away from an instantiated workspace rechecks `can_close`; refusal leaves the active
controller and selection intact. This is the shell-level dirty boundary. Save/discard/cancel is
resolved through typed close reason/request/decision contracts before workspace switch, project
switch, project close or application shutdown. The decision provider is injectable for tests;
the production shell uses a modal choice only while visible. A view may advertise Save only when
it owns an explicit persistence operation. `ProfileReviewWorkspace` currently advertises
discard/cancel because its draft is not independently persisted; the shell must not present a
false Save action.

Closing and switching a project also ask what the running jobs lose. A workspace that launches
background jobs reports them through the runtime-checkable `OperationReportingViewPort`
(`active_operations()`): one `ActiveOperation` per queued or running job with its kind, owner and,
for a job that stops at stage boundaries, the stage it has reached. The shell passes them to the
application contract `plan_project_close` (`reconstellate_services.operation_lifecycle`), which
reads the `OperationClosePolicy` registered for each kind in the composition. The rule belongs to
the service that owns the job; neither the widget nor the shell decides what a job loses. A job
that loses nothing (a page render, which is requested again) gives the researcher nothing to
decide, so the project closes without a question. Otherwise the shell asks through the injectable
close-guard decider or, while visible, through a modal dialog whose default is the safe choice; a
window that cannot ask keeps the project open. "Stop, then close" is offered only when a losing
job stops at stage boundaries and raises until a job coordinator exists. A kind without a
registered rule keeps the project open and reports the missing rule. Before the session closes,
each workspace cancels every job it still reports: the same registry that feeds the plan drives
the teardown, so a new job kind cannot be forgotten in a hand-kept cancel list and no late
result reaches the closed session.

After a session opens, the shell projects `recovery_report` through `project_recovery` into the
Operations queue: one row per interrupted operation with its kind, owner, the `interrupted`
status and the recovery the contract allows (continue from a checkpoint only for a run that has
one). A row carries no action until a command for it exists, so nothing is retried or continued
without an explicit command. Records the reopen pass could not close appear as warnings and the
status bar gives the count; a project without interrupted work shows no recovery rows.

A workspace that places its jobs in the Operations queue implements the runtime-checkable
`OperationQueueViewPort`: `connect_operation_changed` delivers an `OperationPresentation` for
each change of one of its rows, `cancel_operation` takes back a cancel requested from the queue,
and `teardown_project` stops its jobs before the session closes. The shell subscribes once per
workspace root, forgets the views together with their project and routes a queue cancel to the
view that owns the operation id. A row keeps its id for its whole life. On teardown the
workspace reports the row's final state without actions, because nobody is left to handle a
cancel. The `owner` of an `ActiveOperation` is shown verbatim in the close guard, so a
workspace puts there what the researcher recognises (a file name, a profile name), never an id.

The `matching` workspace is `CandidateSearchWorkspace` over five services of the bundle:
`CandidateSearchService` starts a search, `ProfileIndexService` lists the corpus and names the
descriptor, `ProfileRetrievalService` runs the phases after the start, `CandidateFitService` starts
the exact comparison of one candidate and `ProfileFittingService` runs its phases. The use case is
composed with the drawing tolerance of the domain pack. The setup screen
takes a catalogued accepted profile as the target and narrows the corpus by source namespace and
required tags; the results screen lists the ranked candidates with the overall score and every
component in its own column, and names the reference records the descriptor could not describe. A
candidate whose record is the target's own entry in the corpus is marked as such in its row: its
perfect descriptor match is no finding. The
workspace starts the attempt and submits only the ranking to the background runner: it never
builds the index, never ranks and never writes a match hypothesis. A profile selected in the
library becomes the target, and a profile accepted while the workspace is open appears among the
targets without reopening the project. Without these services the descriptor yields the
unavailable view, as for any other workspace whose services are not composed.

From the results screen the researcher selects one candidate and starts its exact comparison. The
worker runs only `ProfileFittingService.execute` over the frozen pair; the owner thread freezes,
prepares, completes or fails the attempt. The comparison screen lists every alternative per residual
channel (rank, score, reference interval, height direction, RMS, maximum, and whether it ties with
the best within the uncertainty) and shows every stored value of the selected alternative in an
inspector: score components, the placement of the target in the reference frame, intervals, the
residual summary of each channel, the residual tolerance the score is counted in, uncertainty,
warnings, and the method and backend. The workspace
never fits a pair and never picks a winner among tied alternatives. The comparison is one queue row,
`Exact fit · <target> ↔ <reference>`, with a cancel while it runs; the close guard names the pair and
the whole attempt as what is lost. Asking again for a finished comparison shows its stored result
and starts no job; a row is selected through the selection model, so a held modifier key cannot turn
that choice into a range.

The Profile Library joins the corpus from the selected accepted profile. `AddToReferenceCorpusDialog`
collects the source description as one `ReferenceOrigin` value, and the workspace passes it to
`link_accepted`. The dialog decides only whether the form is complete; the service decides whether
the profile may join and names the reason, which the library shows instead of a second record.
After a link the library announces `entities_changed`, so an open Matching workspace lists the new
reference without being recreated.

The Operations/Results panel belongs to the open project. Closing or switching a project returns
every tab to its placeholder rows (`clear_project`) before the next project's recovery rows are
presented: a row names an operation of one project, and once that project has closed nobody is left
to handle its actions.

The shell does not import concrete source or profile-library widget classes. It discovers their
limited behavior through runtime-checkable `SourceWorkspaceViewPort` and
`ProfileLibraryViewPort` contracts; composition remains responsible for constructing the concrete
widgets. This keeps `MainWindow` dependent on shell contracts while preserving typed source and
evidence-routing operations.

## Selection, actions and preferences

All user-facing desktop text crosses the localization boundary. Python modules, widgets,
action descriptors and presentation mappers contain stable English localization keys, never
source-language UI literals. The packaged `resources/translations/en.json` catalog is complete
and authoritative for fallback text; additional locale catalogs may override it without changing
code or stable command/workspace identifiers. Runtime formatting uses named placeholders whose
sets must match the English template exactly. Missing English keys, malformed catalogs and
placeholder mismatches are contract errors. Technical ids, diagnostic codes, file-format tokens
and user-provided values remain untranslated. An AST architecture test protects the direct Qt and
desktop-presentation sinks from reintroducing hardcoded translatable strings.

`SelectionStore` accepts stable ids only and validates the active project. Origin is retained so
navigator, workspace and inspector adapters can avoid feedback loops. Binding another project
clears selection before the old project views are disposed.

The navigator keeps a presentation-only source hierarchy (`source → page → region → calibration`)
built from application-service read APIs. Items carry stable entity id, selection kind, optional
parent id, label and search terms; they do not duplicate domain entities. Filtering matches label,
kind, id and metadata and retains every ancestor of a matching descendant. Clearing the filter
recreates visible rows from that cache and never mutates domain data. Typed navigator selection is
routed through `SelectionStore` and the workspace descriptor; a selection-aware view reveals the
page or ROI through service reads and never hashes a source implicitly. Workspace mutations emit a
presentation refresh intent only after the service write succeeds.
The inspector resolves typed selection presentations through a duplicate-safe registry and
always replaces identity, details, validation, provenance and actions, preventing stale fields
from a previous entity. Source inspector buttons emit canonical action ids; the shell invokes the
same `ActionRegistry` handlers and preconditions used by menus and toolbars.

`ActionRegistry` is the canonical identity/precondition source for menus and toolbars.
`ActionContext` combines project state, capabilities, selection, active workspace, jobs and
dirty state. Its pure policy returns one enabled state and disabled reason, which the handler
rechecks on invocation. Descriptors place the same `QAction` in Project, Data or View and the
global toolbar; workspace and dock actions retain stable ids.
Workspace controllers advertise transient command ids such as `reset-view` and
`clear-filters`. The shell creates their canonical actions once, then changes visibility and
enablement from the active controller's contribution set. Global shortcuts use window scope;
editor-local undo/redo and gestures remain widget-scoped and are not reused globally.

The source canvas uses original raster pixels as its authoritative scene extent. A reversible
coordinate adapter separates image and scene coordinates, while a preview pixmap may be scaled to
that extent without changing ROI or evidence coordinates. Zoom, pan, fit and per-page viewport
state are presentation-only. View state is keyed by stable page id, bounded to a reviewed scale
range and never persisted as a geometry transform. Cursor readout is pixel-valued by default and
adds physical units only when the selected scale region owns a valid calibration.

Canvas layers are presentation records with stable ids, z-order, visibility, opacity and
selectability. Graphics items carry only stable entity kind/id/layer metadata; authoritative
geometry remains in service read models. Current evidence ordering is raster, ROI, axis and
calibration. Reload replaces evidence items and indexes while preserving the raster and selection
context, preventing ghost overlays. Canvas and region-list intents publish to the same
project-scoped `SelectionStore`; shell subscribers update navigator and inspector silently, while
programmatic reveal suppresses feedback signals. Clearing the canvas background clears only an
evidence sub-selection and never mutates or discards domain/editor state.

Calibration setup is explicit per profile ROI. The application service validates the current
profile and calibration revisions, their roles and their shared page before returning a typed
`CalibrationSelection`; the widget cannot create a cross-page or cross-source link. Selecting a
combo-box row is only a preview until the user applies it, and unlink is a separate command. One
calibration may be selected by several profile ROIs. The inspector reports both current launch
selections and persisted dependency counts, while the canvas highlights the owning scale segment.
Pixel-only remains a separate explicit research mode. Numeric segment endpoints use the same
immutable service revision path and scale-ROI bounds checks as pointer input.

ROI gestures keep only transient preview geometry in `SourceCanvas` and `RoiGraphicsItem`.
Creation, movement, four-corner resize and keyboard nudge commit one immutable region revision
through `SourcePageWorkspaceService`; Escape drops the preview and writes nothing. The service
normalises drag direction, clamps bounds to the original page extent and enforces the shared
two-pixel minimum, so numeric, pointer and keyboard paths cannot diverge. Rename and duplicate are
also service operations. Duplicate creates a new logical id and first revision with copied role and
bounds but no axis, calibration, evidence, candidate or result links.

Region retirement is explicitly non-cascading. The repository projects dependency counts for
axes, calibrations, raster evidence, runs, candidates, reviews, accepted profiles and manual edit
histories; the application service returns a typed summary and rejects unconfirmed retirement.
The desktop confirmation names the target and retained dependency counts. Confirmation retires
only the logical ROI, preserving every immutable dependant as historical/stale evidence and never
touching the external source file. Canonical previous/next profile-ROI commands traverse the open
source without creating a parallel navigation state.

## Raster digitisation launch and result presentation

The desktop obtains `RasterDigitisationCapability` from an injected application/backend port.
Parameter name, label, description, type, range/options, default and advanced/basic grouping come
from that capability; the widget contains no OpenCV or other algorithm-specific constants. The
production composition currently supplies no raster backend, so the Run command remains disabled
with an exact capability explanation rather than fabricating a result.

Readiness is a pure application projection with one actionable blocker: active profile ROI,
available content-identical source, saved directed axis/side, an explicitly selected calibration
or pixel-only research mode, and an available backend. Launch freezes page, logical/exact ROI,
logical/exact axis, side, optional logical/exact calibration, pixel-only choice, backend
identity/version and canonical effective parameters in `RasterDigitisationLaunchSnapshot`.
Changing selection after launch cannot change that owner snapshot or navigate the canvas when a
result arrives.

Every job also owns the project id and project-session generation from composition. Project close
first invalidates callbacks and requests cancellation for every queued/running child, then the shell
closes the SQLite session. A backend that finishes later cannot persist through the closed session.

Worker-safe preparation and UI-thread persistence are separate port operations. Backend work runs
through the shared background runner. Only after `persist` succeeds may the adapter list candidates
as saved results. A persistence failure clears transient candidate presentation and offers retry or
a new run; it cannot make transient geometry look authoritative. Cancellation suppresses late
delivery and persistence.

The presentation state vocabulary is `queued`, `running`, `cancelling`, `cancelled`, `completed`,
`no_candidates` and `failed`. Completed results list rank, raw score or `not provided`, confidence
or `not provided`, open/closed topology, backend/version, run/evidence identity and creation time.
An application-marked ambiguous set selects the first row only for inspection and explicitly asks
for review; it never accepts one. `no_candidates` is a successful persisted outcome with diagnostics
and Adjust/Run again recovery. Backend exceptions, unavailable source, invalid contract/result and
persistence failure have separate messages. Run again creates a new frozen snapshot/job and keeps
earlier jobs and candidates in presentation/history.

Batch is an adapter over the same single-ROI contract. It accepts at least two profile ROIs from one
page with the same explicit calibration or pixel-only mode, then creates one immutable child
snapshot and background job per ROI. Aggregate presentation counts terminal, successful, failed,
cancelled and persisted-candidate totals. A failed child does not hide a successful child's
candidates. Result headers retain ROI/job ownership, and retry creates a new job carrying the prior
job id while preserving the failed record. No batch placeholder or cross-ROI candidate aggregate is
persisted.

`UiPreferences` is versioned JSON outside project SQLite. It stores application window/dock
state, optional theme, bounded recent-project records and a project-id-keyed namespace for
workspace, validated selection and non-authoritative workspace view settings. Writes replace a
same-directory temporary file atomically. Corrupt or unknown preference versions fall back to
safe defaults and never affect domain metadata. Geometry restore requires a visible rectangle
on a current screen; workspace and source selection restore only after capabilities and source
ids are reloaded.
Move, resize, dock-visibility and dock-location changes restart a short single-shot debounce
timer. Controlled shutdown stops the timer and performs one final save, avoiding a disk write for
every resize pixel while still flushing the last state.

## External source lifecycle

The shell derives chooser filters from active media capabilities and never infers validity from
an extension. Inspection, fingerprinting, explicit check and verified relink stay behind
`SourcePageWorkspaceService`. Registration inspection is a background operation; cancellation
suppresses its late result and explicitly states that underlying file reading may finish.
One-page documents proceed directly after successful inspection. Multi-page documents require
an explicit non-empty page selection before the atomic source-and-pages write.
Before that write the application service compares the prepared content fingerprint with all
registered sources. Identical content raises a typed duplicate result carrying the existing
source id; no second source or page row is written. Adding previously unselected pages remains a
separate explicit workflow on the existing source.

Navigator, inspector, workspace health and status use the persisted `available`, `missing` and
`changed` state. A changed file does not replace the registered fingerprint. Relink compares
identity in the service, preserves prior paths and leaves page, ROI and derived evidence ids
intact. Source files remain external and are never copied into the project by this workflow.
Opening a project lists persisted source records but does not hash every external file.
Availability checks remain explicit user/service operations so large corpora have no hidden
open-time cost.

## Background tasks and SQLite thread ownership

`QtBackgroundRunner` uses `QThreadPool`/`QRunnable` for non-SQLite work. Each keyed submission
creates an immutable task identity and observable snapshot containing generation, state,
timestamps, optional previous-task identity and terminal error type. Replacing or retrying a key
creates a new identity; it never reuses a completed handle. The state vocabulary is `running`,
`cancel_requested`, `cancelled`, `superseded`, `succeeded` and `failed`.

Cancellation is cooperative. A request removes presentation callbacks and increments the key
generation immediately, while the file read or decoder may physically finish later. Its queued Qt
signal then moves the matching snapshot from `cancel_requested` to `cancelled` without publishing
the result. Signals owned by the runner marshal successful and failed callbacks back to the
runner's Qt thread. Shutdown applies the same suppression before clearing queued work.

`BackgroundTaskProgress` defines the future transport payload: task id, optional owner project and
entity, stage, message key, optional current/total pair and timezone-aware timestamp. Continuous
progress transport is available through `submit_with_progress`. The worker-side reporter limits
intermediate signals to a configurable minimum interval before they enter the Qt event queue;
an update whose current value equals total always passes through. Progress callbacks use the same
generation checks and owner-thread delivery as terminal callbacks. The runner never invents
progress from elapsed time.

The active project SQLite connection never crosses into a worker. Current source inspection and
fingerprinting run in the worker, then the owner Qt thread performs the atomic service/repository
write. A future background job that needs persistence must return a pure result and use the same
owner-context boundary unless a separately reviewed thread-safe storage session is introduced.
This includes the checkpoint sink of a staged search running in a worker: the engine calls the
sink synchronously after each stage, so a desktop sink must hand the write to the owner thread
and wait for it, or use such a reviewed storage session; it must not touch the project
connection from the worker.
Candidate retrieval follows the same boundary in three owner/worker phases. The owner thread
runs `CandidateSearchService.start` and `ProfileRetrievalService.prepare` (indexing, the frozen
request and the persisted `running` attempt); the worker runs only `execute` over the frozen
`PreparedProfileRetrieval`; the owner thread runs `complete` or `fail`. The runner's cancel drops
the callbacks, and the storage predecessor check is the second guard: a ranking that arrives after
the attempt was cancelled is refused, and the stored state wins. Exact fitting follows the same
three phases over `CandidateFitService.start`, `ProfileFittingService.prepare`, `execute` and
`complete` or `fail`.
`SQLiteProjectDatabase.initialise` owns and always closes its temporary migration connection on
both success and failure; `ProjectSession` separately owns the long-lived project connection.

## Error and close policy

Project/bootstrap, source identity, unsupported media, validation, permission, I/O and future
schema errors map to stable presentation codes with a plain title, data-safety statement,
recovery action and technical details. Raw exception text is diagnostic detail, not the only
user message.
The Warnings surface stores the short recovery-oriented message. Technical details and an
optional diagnostic id are stored separately in Logs, so persistent diagnostics remain
inspectable without exposing raw exception text as the primary notification.
Operation and result rows render their advertised actions as buttons, but publish only typed
`row id + action id` intents to the shell. A successful source registration creates a persistent
Results row with an `open` action in addition to the transient status-bar message; persisted
success is therefore still discoverable after the toast expires.

Project close asks every instantiated workspace whether it can close, clears selection,
disposes project views, closes the session exactly once and restores the controlled no-project
shell. The current background source-inspection operation owns no project connection: close first
requests cancellation/late-result suppression, clears its presented active-job state, and only
then closes the project session. Operation rows publish typed action intent to the shell and never
call worker internals directly. Application close additionally flushes UI preferences, shuts down
the background runner and unsubscribes the selection listener. Future storage-owning jobs require
a coordinator with an explicit wait/cancel contract before they may use this teardown path.
