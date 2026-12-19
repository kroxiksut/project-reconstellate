# Desktop UI v1

## Users and context

### Primary persona: Researcher

`Researcher` is an archaeologist, collections researcher, conservator, or research
assistant who understands the visual conventions and measurement meaning of a
published profile, but is not expected to know image-processing terminology or
operate 3D software. They are comfortable with ordinary Windows applications,
file pickers, mouse selection, and spreadsheet-like metadata forms. They need a
clear explanation for automated results before they can use one as research
evidence.

The typical input is a locally stored scan, photograph, or publication sheet with
several profile drawings, one or more scale bars, labels, hatching, borders, and
other publication noise. The picker exposes every image format provided by the
approved decoder capability rather than presenting TIFF as the primary format;
the initial target set includes TIFF/TIF, PNG, JPEG/JPG, BMP, and WebP. Additional
still-image formats may be enabled by a backend without changing the workflow.
Animated or multi-frame images are outside the baseline. A one-page PDF or
CorelDRAW CDR document opens directly. For a multi-page PDF/CDR, the user marks
one or more pages containing drawings before confirming import; each selection
becomes a separately addressable raster sheet under the same external document.
The v1 UI does not claim to extract PDF/CDR vector paths.

Sessions commonly take 30--120 minutes. In one session the researcher may mark
several profile regions of interest (ROIs), add one calibration, compare their
candidate curves, and accept only the reliable results. The current source page,
selected ROI, zoom, layer visibility, active tool, and open inspector section
must remain coherent while they move between those operations. The UI may retain
that presentation state in preferences, but it is not domain truth.

Review sessions are shorter and start from an accepted profile. The researcher
must be able to inspect its source region, calibration, automatic candidate,
parameters, and recorded manual edits without rerunning digitisation. If an
external source is missing or has changed, stored geometry and provenance remain
available. The UI identifies the unavailable evidence, offers **Check source**
and **Relink source**, and never silently associates derived results with a
different file.

The central research goal is to turn one publication into one or more
reviewable vector profiles while preserving the source link and a comprehensible
record of both automated and human actions. A secondary goal is to find a prior
accepted profile quickly, inspect its evidence/provenance, and repeat the same
workflow against the same source when needed.

## Supported environment

Desktop UI v1 targets Windows 10 and Windows 11 with a mouse-and-keyboard
workstation. The application uses Qt logical (device-independent) pixels for
layout, hit testing, and canvas coordinates. Raster rendering may use a
device-pixel-aware backing image, but ROI and overlay geometry are transformed
through one explicit image-to-canvas transform so that selections do not drift
at high display scale.

The supported display-scale range is 100%, 125%, 150%, 175%, 200%, 225%, and
250%. At each scale, text is legible without relying on image smoothing, overlay
lines remain distinct from the source, and pointer targets are at least 24 by 24
logical pixels (32 by 32 for primary toolbar tools). Status, selection, and
errors have text labels and shapes/icons in addition to colour. Focus is always
visibly indicated.

The supported minimum window size is 1024 by 720 logical pixels. The useful
minimum canvas width is 640 logical pixels; below that size it is still
available but is not a supported productive layout. The normal initial window
size is 1200 by 800 logical pixels.

At 1280 logical pixels or wider, the default layout may show a left navigator,
central canvas, and a right inspector simultaneously. At 1024--1279, the canvas
retains its 640-pixel minimum: the inspector becomes a tabbed/collapsible dock
and the navigator can collapse to an icon-labelled rail. At the minimum size,
only one side dock is expanded at a time and neither dock may cover the image;
the user explicitly opens a dock or changes its tab. On wide or dual-monitor
setups, the user may keep both docks expanded or float the inspector/operations
view. This is a layout improvement only: it does not create a separate workflow
or duplicate source state.

The UI supports a single-monitor workflow first. Canvas controls (zoom, pan,
fit page, layer legend, selection) remain reachable while docks are collapsed.
All critical operations have a menu or toolbar command, an accessible label,
and a keyboard path where practicable. Canvas focus is announced and visibly
outlined before its keyboard commands apply.

| Input | Required behaviour | Optional behaviour | Keyboard/accessibility equivalent |
| --- | --- | --- | --- |
| Mouse with wheel | Click to select; drag to pan or make/edit ROI with the active tool; wheel zooms at pointer location. | Middle-button pan; context menu on selected source/ROI. | Arrow-key panning, `+`/`-` zoom, menu/context-menu key. |
| Touchpad | Two-finger scroll pans; pinch zooms; ordinary click/drag works for selection and ROI drawing. | Two-finger horizontal pan where the platform supplies it. | Same commands as mouse; touchpad gestures are never the sole route. |
| Keyboard | Tab order reaches menu, workspace chooser, navigator, canvas controls, inspector, and operation controls; `Escape` cancels an unfinished ROI drag or closes a non-destructive popover. | Configurable shortcuts later. | `Ctrl+N` new project, `Ctrl+O` open project, `Ctrl+Shift+O` register source, `F` fit page, `Space` temporary pan, `R` profile ROI tool, `S` scale ROI tool; every shortcut is also available through the visible menu/toolbar. |

Baseline accessibility requires logical tab order, visible focus, readable status
text, sufficient contrast for text and controls, and a non-colour distinction
for source/evidence/result state. The canvas must provide keyboard-accessible
commands for tool choice, zoom, pan, selection cycling, ROI creation/editing
entry, and cancelling a transient operation. Exact point placement may retain a
pointer interaction in v1, but no critical workflow outcome can depend only on
colour, hover text, a gesture, or a hidden context menu.

## Baseline scope

The first workspace is `SourceProfileWorkspace`:

```text
supported still image or selected PDF/CDR pages rendered as raster sheets
  -> profile and scale ROIs
  -> calibration
  -> explicit profile axis and technical-section side
  -> automatic vector candidates
  -> review/edit copy
  -> explicitly accepted local profiles
```

The profile-sheet source remains at its user-managed location. Importing it
registers a non-destructive reference and its fingerprint/metadata, not a copy
of the image, PDF, or CDR in the project. The import screen states this before
confirmation. Relinking uses the same explanation and displays the old and
proposed paths plus fingerprint result; a changed file needs an explicit new
source/evidence decision rather than an automatic rebinding.

In scope for this increment are project creation/opening; registration and
verification of a supported local image or PDF/CDR document; explicit page
selection for multi-page documents; raster display of selected sheets; multiple
profile and scale ROIs on a page; calibration; digitisation requests; candidate
review, edit copies, and explicit acceptance; and lookup of accepted profiles
in the local library. The canvas is the primary surface, with navigator,
inspector, and operations/results as docks around it.

The following are deliberately out of scope: corpus-scale/batch processing as a
separate product workflow, collaboration, cloud storage or compute, direct
PDF/CDR vector extraction, 3D editing, mesh workspace, matching, reconstruction,
fragment assembly, and benchmarking. Future destinations for matching, 3D
sections, and reconstruction may appear as disabled entry points or explanatory
empty states. They state the prerequisite and implementation status, create no
placeholder hypotheses or 3D entities, and do not imply that the feature works.

The desktop layer presents application-service state and retains only
presentation state such as dock layout, active view, selection, and viewport.
It must not make SQLite queries, mutate domain entities directly, or implement
image-processing, calibration, or geometry rules in widgets or event handlers.

## Interaction and state principles

The workspace must make provenance and reversibility understandable at the
point of action. Source evidence, automatic results, manual drafts, accepted
profiles, and unavailable sources are separately labelled; a status is never
communicated by colour alone. Closing, switching selection, or completing a
background operation never implies acceptance of a profile.

The user always has a safe route back to the source. When a raster cannot be
opened, profile geometry, source identity, prior path, calibration details, and
recorded provenance remain inspectable in a read-only evidence state. Operations
that require the raster are disabled with an explanation and recovery command,
rather than failing silently or discarding the derived result.

Long-running digitisation reports a non-blocking queued/running/completed/failed
state outside the canvas and preserves the user’s current view. The UI can ask
application services to start, cancel, retry, or inspect a job; the service is
the authority for the job and persisted results.

## User flows

The identifiers UF-01 through UF-10 are stable requirements identifiers. The service names below are responsibility boundaries, not widget APIs. The desktop UI renders the service result; it never becomes the authority for a domain decision.

### Flow contract

Each flow specifies goal, preconditions, happy path, branches, persisted result, retained presentation state, visible feedback, and completion. Every happy-path table separates the UI action, application-service responsibility, and persisted domain result. Immediate feedback is rendered in the current control; longer work is reported in the operations area; a warning names its affected entity and offers a safe recovery action.

### Flow map and design traceability

| ID | Goal | Future wireframe | Required state-matrix rows |
| --- | --- | --- | --- |
| UF-01 | Create an empty project | WF-01 Project start | no project; create form; empty workspace |
| UF-02 | Open a project safely | WF-01 Project start | opening; invalid/incompatible; restored workspace |
| UF-03 | Reopen persisted work safely | WF-02 Close/reopen guard | clean; dirty draft; restored context |
| UF-04 | Register source evidence | WF-03 Source registration | picker; checking; one-page direct route; multi-page detection; page marking; available selected sheets |
| UF-05 | Check or relink source | WF-04 Source health | available; missing; changed; verified relink; mismatch |
| UF-06 | Mark page ROIs | WF-05 Source canvas | idle; drawing; selected; invalid; uncalibrated |
| UF-07 | Calibrate ROIs | WF-06 Calibration inspector | editing; calibrated; pixel-only; invalid; stale dependents |
| UF-08 | Digitise one or more ROIs | WF-07 Operations/results | ready; queued; running; cancelled; failed; complete; no result |
| UF-09 | Review and decide on a candidate | WF-08 Candidate review | review; clean/dirty draft; accepted; rejected; stale |
| UF-10 | Find and inspect a profile | WF-09 Profile library | list; filtered empty; evidence available; evidence unavailable |

WF-01 through WF-09 and the state matrix are future design deliverables. This table is their binding traceability contract and does not claim that the wireframes or widgets already exist.

### UF-01 — Create project

**Goal and preconditions.** Create an empty local project from the no-project shell and arrive at application Home before entering a specialised workflow. The user has a valid display name and has chosen a writable, empty folder.

| UI action and feedback | Application service | Persisted result |
| --- | --- | --- |
| Choose New project, provide name and folder, and receive inline validation before Create is enabled. | Validate the bootstrap request and create the project package. | Versioned ProjectManifest and empty storage. |
| Confirm creation; show a short busy state, then project name and Home with available/planned workflow entry points. | Open the created project and provide its context. | No ExternalSource, ROI, calibration, candidate, profile, or sample data. |

**Branches.** Cancel makes no change. Invalid name, non-empty target, or inaccessible folder retains the form with a specific explanation. A storage error names the target and offers Choose another folder or Cancel; a partial project is never shown as open.

**Retained UI state and completion.** The default home workspace, default dock layout, and empty selection may be retained as preferences. Completion is an open project Home with an unambiguous Import profile sheet action for capability-supported still images and user-selected PDF/CDR pages.

### UF-02 — Open project

**Goal and preconditions.** Open a selected compatible project after resolving any current dirty work.

| UI action and feedback | Application service | Persisted result |
| --- | --- | --- |
| Choose Open project; show Checking project without replacing the safe current screen. | Validate manifest/storage compatibility and open project repositories. | Existing project data is read only after validation; none is changed by failed open. |
| On success, restore visible context in a defined order. | Return available workspaces and entities for safe restoration. | None; restoration reads persisted entities. |

**Restoration and branches.** Restore window layout/preferences, then last workspace, then selection only if the selected entity still exists and is available. Otherwise use home in its neutral state. Cancel, unreadable storage, incompatibility, or an unsupported future version returns to the prior project or no-project shell with an affected-package message and expandable technical details.

**Retained UI state and completion.** Only valid layout, workspace, and entity selection are retained. Completion is either a compatible project in a valid context or a known safe prior/no-project context.

### UF-03 — Close and reopen project

**Goal and preconditions.** Reopen committed sources, ROIs, calibrations, and accepted profiles without preserving an unsaved editor draft as though it were data.

| UI action and feedback | Application service | Persisted result |
| --- | --- | --- |
| Close project or application. A dirty draft opens a guard with Save, Discard, and Cancel. | Save or discard the editor session after the explicit choice; close project resources. | Save persists only the valid draft result; Discard persists nothing. |
| Reopen the project. | Load persisted records and validate their links. | Existing source, ROI, calibration, and accepted-profile records are recovered. |

**Branches.** Cancel returns to the unchanged editor. Failed save leaves the editor open and dirty with retry/cancel. A clean draft has no guard. A discarded or never-saved draft is not restored by reopening.

**Retained UI state and completion.** Restoration follows UF-02, but editor undo/redo and draft state reset on save/discard/close. Completion is a reopened project with persisted records and no accidentally revived draft.

### UF-04 — Register source

**Goal and preconditions.** Register a readable still image or one or more selected pages of a PDF/CDR document as external evidence while the project remains open.

| UI action and feedback | Application service | Persisted result |
| --- | --- | --- |
| Choose Import profile sheet, read that the file stays where it is, then choose a local file through `All supported sheets`, `Images`, `PDF`, or `CorelDRAW` filters. | Validate detected media type through the capability registry and inspect path, fingerprint, byte size, and modification time. | None until registration succeeds. |
| Preview a still image or inspect PDF/CDR page count. A one-page document continues directly; for multiple pages, mark every page containing drawings and see the selected count before confirmation. | Produce asynchronous page thumbnails and validate a non-empty selection without creating source records yet. | None until the user confirms the image or selected page set. |
| Confirm import and see the source with its selected sheets in navigator; open the first selected sheet in canvas. | Register one external source plus stable raster page references for selected indices and render selected-page evidence on demand. | ExternalSource with path, SHA-256, size, modified time, detected media type, availability and optional URI; selected `RasterPageReference` records contain source/page/render identity. External bytes are never copied. |

**Branches.** Picker or page-selection cancel creates no record. Unsupported, unreadable, encrypted, zero-page, or unknown-page-count media identifies the file and allows a new choice. A multi-page selection cannot continue with zero marked pages. Thumbnail failure is local to the affected page and offers retry/full-page preview without silently selecting it. A duplicate verified document opens its existing source and permits adding previously unselected pages instead of duplicating the `ExternalSource`.

**Retained UI state and completion.** Selected source/page, viewport, active tool, navigator expansion, and inspector tab may be retained. Completion is a navigator/inspector entry and visible raster evidence.

### UF-05 — Check or relink source

**Goal and preconditions.** Diagnose an unavailable or changed source, or check a source on demand, without losing derived data.

| UI action and feedback | Application service | Persisted result |
| --- | --- | --- |
| Choose Check source; see Available, Missing, or Changed with stored path and fingerprint summary. | Compare accessible file metadata/content with registered evidence. | Availability/check state or audit data under the storage policy. |
| Choose Relink source; select a proposed file and see old/new paths plus verification before confirm. | Verify proposed content and preserve relink provenance. | A verified same-content relink retains prior paths in audit history. |

**Branches and read-only state.** Verified source dismisses the warning. Missing source preserves geometry, ROIs, calibration, profiles, and provenance; raster-dependent controls explain the limitation and offer Check source/Relink source. A fingerprint mismatch never rebinds old derived data automatically: cancel leaves it unchanged, or register the file as a new source. The source-health banner remains until state changes.

**Completion.** The user sees verified evidence or an honest preserved missing/mismatch state with a recovery action.

### UF-06 — Prepare page with ROIs

**Goal and preconditions.** On an available source/page, draw at least two profile ROIs and one scale ROI. Calibration is not required before drawing.

| UI action and feedback | Application service | Persisted result |
| --- | --- | --- |
| Pan, zoom, fit page; select Profile ROI or Scale ROI; drag and see live outline and dimensions. | Validate image-space bounds and create/update the selected region. | RasterRegion with source/page, bounds, role, and calibration link if present. |
| Select from canvas/navigator; move, resize, or delete through a named command. | Apply update/deletion policy and report dependencies. | Revised region or explicit deletion result; dependents are not silently removed. |

**Interaction and branches.** Initial tool is Select. Profile and scale ROIs have different label and shape treatments in canvas, navigator, and inspector; selection has an additional non-colour treatment. Escape cancels an unfinished drag. Empty, too-small, or out-of-page regions are rejected before persistence with an adjustable explanation. An uncalibrated profile ROI is visibly Uncalibrated. Changing/deleting a ROI with dependent results reports them and offers cancel or an explicit stale-link route.

**Retained UI state and completion.** Page, viewport, active tool, selected ROI, layer visibility, navigator expansion, and inspector tab may be retained. Completion is two valid profile ROIs and one scale ROI represented consistently everywhere.

### UF-07 — Calibrate page

**Goal and preconditions.** Create an explicit mapping from a non-zero scale segment to a physical length and connect it to profile ROIs.

| UI action and feedback | Application service | Persisted result |
| --- | --- | --- |
| Select/draw scale segment; enter length, unit, optional uncertainty; preview units-per-pixel before save. | Validate segment, unit, length, and calculation inputs; create/update calibration. | Calibration with image-space references, physical length/unit, transform, and optional uncertainty. |
| Explicitly attach calibration to chosen profile ROIs; labels change to Calibrated. | Persist ROI-to-calibration links and report impact. | Updated RasterRegion calibration references. |

**Branches.** Zero/negative length, unknown unit, zero-length segment, and cancel do not modify calibration. Pixel-only is explicit and labelled Pixel-only — not metrically calibrated. Changing calibration after digitisation marks dependent candidates/results Stale result; it does not rewrite history. The user may run again or retain historical evidence.

**Retained UI state and completion.** Selected calibration/ROI, canvas overlay, and transient open-form values are retained only appropriately. Completion is a valid linked calibration whose length, unit, units-per-pixel, uncertainty, and status are visible.

### UF-08 — Digitise ROI

**Goal and preconditions.** Request automatic digitisation for a selected profile ROI with calibration or explicit pixel-only mode, a valid saved profile axis and an explicitly selected technical-section side, while a compatible backend is available.

| UI action and feedback | Application service | Persisted result |
| --- | --- | --- |
| Review basic parameters and Run digitisation; operations area instantly shows queued/running progress and Cancel. | Validate request and enqueue/start backend job. | Job/status record if owned by workflow storage; no accepted profile. |
| Continue navigation while progress changes; completion opens/list results with count and diagnostics. | Run backend for the selected half relative to the saved axis, persist candidate evidence/provenance, publish terminal status. | One or more immutable half-profile candidates, each linked to raster region, calibration and exact axis-evidence revision. |

**Branches.** Queued, cancelled, retryable failure, unavailable backend, no-candidate, and success are separate text states. On workspace close, the service lifecycle determines continuation/cancellation and the UI informs the user; no closure accepts a result. Batch processing selected ROIs is this same flow repeated with individual ROI, job, result, and partial-failure status. Candidate provenance shows backend/version, effective parameters, parent region/calibration, timestamps, and score/confidence when supplied; absent score is Not provided, not zero.

**Retained UI state and completion.** Selection, operation filters, result selection, layers, and viewport are presentation state; job/candidate status comes from services. Completion is an explicit terminal result or diagnostic, never implicit acceptance.

### UF-09 — Review, edit, accept, or reject candidate

**Goal and preconditions.** Review a candidate with raster evidence when available and make an explicit research decision.

| UI action and feedback | Application service | Persisted result |
| --- | --- | --- |
| Open review, toggle evidence/candidate layers, inspect provenance, then choose Accept, Reject, Edit copy, or Run again. | Supply candidate/evidence/provenance and perform selected workflow command. | Opening/closing/selecting/completing a job creates no accepted profile. |
| Edit copy starts an editor session with control-point changes, undo/redo, and visible dirty state. | Create draft referencing parent candidate; validate and save/discard edits. | Separate edited draft/manual history only on save, with parent candidate id. |
| Accept requires name/designation, ObservedProfile or contextually valid ReferenceProfile type, tags/notes, visible provenance link, and confirmation. | Validate acceptance and create accepted profile from candidate or saved draft. | New accepted profile; original candidate geometry is unchanged. |

**Branches.** Reject is reversible review status and preserves candidate geometry; request a reason only where later analysis needs it. Run again invokes UF-08 and cannot overwrite the candidate. Invalid edits stay editable with explanation. Switching selection, closing review, or a completed job cannot accept. Dirty exit provides Save/Discard/Cancel; undo/redo is limited to the editor session and resets after save/discard.

**Retained UI state and completion.** Candidate/layer selection, editor viewport/tool, and open-form text are presentation state. Completion is a visibly distinct accepted, rejected, or saved edited result with provenance while candidate geometry remains immutable.

### UF-10 — Find an accepted profile

**Goal and preconditions.** Find an accepted local profile, inspect its provenance, and return to source evidence where available.

| UI action and feedback | Application service | Persisted result |
| --- | --- | --- |
| Open Profile library; filter text/tags/type and sort name/date/source. Empty result explains that candidates/rejected items are not library entries. | Query accepted profiles and searchable metadata. | None. |
| Select entry; choose View evidence or Reveal source ROI. | Return accepted geometry, metadata, source/ROI/calibration/candidate links, and manual history. | None. |

**Branches.** Default library lists accepted profiles only. Candidate and rejected records remain review/history evidence. After reopen, links and manual history recover without a rerun. If source is unavailable, geometry/metadata/provenance remain visible while evidence viewer explains raster unavailability and routes to UF-05.

**Retained UI state and completion.** Filters/sort, selected profile, and source-evidence return context may be retained. Completion is a located accepted profile with traceable source ROI or honest unavailable-evidence state.

### Future entry points

An accepted profile may expose disabled Match profile, Use 3D section, and Create reconstruction commands. Each states that its future workflow is unimplemented, gives prerequisite/status information, and creates no placeholder ProfileMatchHypothesis, SectionDefinition, ReconstructionHypothesis, MeshObject, or any other 3D entity. These are navigational promises, not inactive domain operations.

## Non-negotiable interaction rules

### Result vocabulary and visual distinction

The following labels are immutable UI terms. They appear in this order where multiple related records are shown: Source evidence, Automatic candidate, Edited draft, Accepted profile, Rejected candidate, Stale result. A label is not replaced by a local synonym in canvas, navigator, inspector, operations, review, or library.

| State | Label, icon/shape, and colour | Required locations | Meaning and allowed transition |
| --- | --- | --- | --- |
| Registered raster/page | Source evidence; document icon; neutral blue-grey evidence frame | navigator, canvas legend/overlay, inspector, source-health banner | Immutable external evidence reference; a different file is a new source or explicit verified relink. |
| Backend output | Automatic candidate; spark/trace icon; solid amber line | canvas legend/overlay, navigator child, inspector, operations/results, review | Immutable result of a specific run; can be reviewed, rejected, used as parent of an edit copy, or accepted without mutation. |
| Manual work | Edited draft; pencil icon; dotted violet line | canvas legend/overlay, navigator child, inspector, editor/review | Session-derived copy with parent candidate; save/discard is explicit and draft is never confused with acceptance. |
| Library record | Accepted profile; check-in-circle icon; solid green line | navigator, canvas legend/overlay, inspector, review, library | Explicitly accepted profile with provenance; later correction creates a new result, never changes the accepted geometry silently. |
| Review outcome | Rejected candidate; strike-through candidate icon; dashed grey-amber line | navigator, inspector, operations/results, review/history | Reversible review status; geometry remains available as evidence and does not enter default library. |
| Historical dependency | Stale result; warning-triangle icon; dashed orange outline/line | canvas legend/overlay, navigator, inspector, operations/results, review | A parent ROI/calibration/source context changed or is unavailable; historical result remains readable but requires a new run for current inputs. |

Colour strengthens the state but is never the only signal: every row has a label, icon/shape, and line treatment. Every overlay legend must list visible layer name, entity label/short id, state, line style, and visibility control. The same item order and wording are required in all views.

Source raster, candidate geometry, calibration, and accepted profile are never hiddenly replaced. A source change creates a distinct source/evidence decision; changing calibration or ROI makes dependents stale; editing creates a draft; accepting creates a separate profile.

### Explicit decisions, reversibility, and preservation

Accept is an explicit final action. Its confirmation view names the source candidate/draft and short id, chosen profile name/designation and type, tags/notes, source/ROI/calibration link, and visible provenance link. Confirm creates and selects an Accepted profile; cancel creates nothing. Job completion, closing review, or changing selection cannot accept.

Reject is a reversible review-status action. Candidate geometry remains stored by default. A reason is requested only when a configured later-analysis requirement needs it; it is never invented merely to permit rejection.

| Command that looks destructive | Required confirmation context | Effect on derived data | Undo or recovery | External file |
| --- | --- | --- | --- | --- |
| Delete ROI | ROI name/short id, source/page, dependent candidate/profile count | No silent cascade. Cancel, or explicitly retain dependents as stale links according to service policy. | Recover through service-supported undo/history where available; otherwise use explicit stale evidence. | Never deleted. |
| Delete calibration | Calibration name/short id, unit, linked ROI and dependent-result count | No silent cascade; linked results become stale only after explicit confirmation. | Cancel or retain historical evidence; no implied recalculation. | Never deleted. |
| Discard edited draft | Draft name/short id, parent candidate, unsaved-change summary | Draft changes are discarded; parent candidate remains. | Editor-session undo before discard only; discard ends it. | Never deleted. |
| Delete accepted profile | Profile name/short id, provenance and library impact | Never deletes candidate, source, ROI, or calibration automatically. | Service-defined recovery/history must be shown before confirmation; otherwise the command is unavailable in v1. | Never deleted. |
| Remove project link or close project | Project name/path and open dirty-work summary | Closes project context, not domain evidence; dirty draft guard follows UF-03. | Reopen project; save/discard/cancel for draft. | Never deleted. |
| Remove source registration | Source name/short id, path, availability, and all dependent-result count | No silent destruction of derived evidence; remove is unavailable unless storage policy supplies explicit safe handling. | Cancel or preserve orphaned/stale evidence under explicit policy. | Never deleted. |

Undo and redo are limited to control-point and related operations within a single active editor session. History actions use readable action labels. They cannot undo source registration, job execution, calibration/ROI changes, acceptance, rejection, or unrelated project operations. The session history resets after Save or Discard.

Autosave is allowed only for presentation preferences: window geometry, dock arrangement, filters, selected tab, and viewport. Domain results, editor drafts, changes to ROIs/calibration, and profile acceptance follow their explicit save/confirmation paths. An autosaved preference must never be represented as saved domain evidence.

### Errors, evidence availability, and recovery

All errors use the same structure: a brief plain-language title, affected entity name/short id, what remains safe and available, a primary recovery action, optional secondary cancellation/back action, and expandable technical details/diagnostic id. Raw internal exception text is never the sole user message.

| Condition | User-facing recovery and consistency | Records that remain available |
| --- | --- | --- |
| Project open failure | Name selected project; offer Back/Choose another project; retain prior project or no-project shell. | Prior open project and its UI state; failed target is not partially opened. |
| SQLite or storage failure | Name attempted entity/operation; offer Retry or Cancel and details. Do not show transient write as saved. | Previously committed project data and unrelated UI context. |
| Unsupported or corrupted source | Name file and unsupported/corrupt condition; offer Choose another file. | No new registration; existing project records unchanged. |
| Missing source | Show Missing consistently in navigator, canvas banner, and inspector; offer Check source/Relink source. | Geometry, ROIs, calibration, candidates, profiles, provenance, prior paths. |
| Changed source | Show Changed and stored/observed fingerprint summary; offer Check or Relink. | Historical evidence and all derivatives; no automatic rebind. |
| Page rasterisation failure | Name source/page; offer Retry, source check, or page choice where relevant. | Source metadata and any other pages/derived records. |
| Digitisation failure | Name owner ROI/job; show Retry, Adjust parameters, or Cancel. | Source/ROI/calibration and any earlier candidates; failed job never creates accepted profile. |
| Operation cancelled | Name cancelled owner and terminal Cancelled status; offer Run again. | Existing records; incomplete result is not represented as completed. |
| Invalid calibration | Highlight invalid field/segment with allowed values; offer correction or Cancel. | Existing calibration and all dependent historical records. |

Availability vocabulary is a single source of presentation truth: Available, Missing, Changed, Checking, and Relink mismatch. Navigator uses labelled status plus icon; canvas uses the same status banner and disables only raster-dependent actions; inspector repeats the status, path/fingerprint summary, and recovery actions. No surface may show one source as available while another shows it as missing.

Relink presents a review screen before it writes: stored source identity/path/fingerprint, proposed path/fingerprint, match or mismatch, and intended effect. Confirmation is enabled only for verified same-content relink. Mismatch routes to registration of a new source or cancellation.

### Background operations and concurrent state

| Operation | Owner and fixed inputs at launch | Mandatory states and feedback | Cancellation and concurrent actions | Terminal link |
| --- | --- | --- | --- |
| Fingerprinting | Selected source path and file snapshot/metadata | queued, running, succeeded, failed, cancelled | Cancel before commit where supported; canvas/project remains usable. | External source or actionable error. |
| Page rasterisation | Source id, selected page, renderer/version/parameters | queued, running, succeeded, failed, cancelled, stale where page/source context changed | Cancel stops render request where possible; other pages remain selectable. | Page evidence preview or page error. |
| Opening large-source preview | Source id, selected page, requested preview scale | queued, running, succeeded, failed, cancelled, stale | Canvas shows safe loading placeholder; navigator/inspector remain usable. | Available preview or source/page recovery. |
| Digitisation | RasterRegion id and bounds, calibration id/version or explicit pixel-only choice, effective parameters, backend id/version | queued, running, succeeded, failed, cancelled, stale/outdated | Cancel requests cancellation; navigation and safe view changes remain available. | Candidate list, no-candidate diagnostic, or failure details. |
| Batch digitisation | A frozen list of individual digitisation requests, each with its own fixed inputs | queued, running, succeeded, failed, cancelled, stale/outdated per item and aggregate | Cancel batch or individual item per service contract; partial terminal results remain separately identified. | Per-ROI result/error and aggregate summary. |

At launch the service freezes owner identity and all material inputs. Moving a viewport or changing presentation selection never changes a job. Changing an owner ROI or calibration while a related job runs creates an explicit choice: keep the job as historical evidence for its frozen parents, request cancellation if still possible, or make a fresh run after the edit. It must not attach a late result to the changed parent.

Closing a project with active jobs presents their owner/count and service-defined continue/cancel options. If continuation is supported, results are visible on reopening only through their frozen parent links. If cancellation is chosen, each job reaches an explicit Cancelled terminal state. Long operations never use a modal busy dialog: the window and canvas remain usable for safe navigation, inspection, pan/zoom, and unrelated non-conflicting actions. An attempt that was queued or running when the application stopped is brought to the explicit Interrupted terminal state when the project is reopened: it is never shown as running, never resumes by itself, and offers only the recovery its service defines.

### UX-rule traceability

| UX rule | Affected flows | Wireframe states to show | Future check |
| --- | --- | --- | --- |
| External source is referenced, never copied or changed. | UF-01, UF-04, UF-05, UF-10 | registration notice; source health; evidence unavailable | Automated: package/source-byte boundary test. Manual: registration and relink walkthrough. |
| Result labels and non-colour legend are consistent. | UF-04 to UF-10 | source canvas; operations; review; library; compact layout | Manual visual/accessibility review; component tests for labels/legend data. |
| Candidate never becomes accepted implicitly. | UF-08, UF-09, UF-10 | job complete; review; accept summary; library | Automated integration test: completion/close/selection changes create no accepted profile. |
| Accepted profile has traceable provenance. | UF-09, UF-10 | accept summary; profile inspector; evidence view | Automated persistence/provenance test; manual evidence walkthrough. |
| Calibration/ROI changes preserve history and mark dependencies stale. | UF-06, UF-07, UF-08, UF-09 | dependency dialog; stale overlay; operations history | Automated dependency-state test; manual recovery walkthrough. |
| Missing/changed source preserves derived evidence. | UF-02, UF-05, UF-10 | health banner; read-only evidence; relink review | Automated availability/relink test; manual cross-panel consistency check. |
| Digitisation does not block the workspace and uses frozen inputs. | UF-06, UF-07, UF-08, UF-09 | running job; ROI/calibration change during job; terminal result | Offscreen/component concurrency test and manual responsiveness walkthrough. |
| Destructive-looking commands expose target/dependencies and preserve external files. | UF-03, UF-05, UF-06, UF-07, UF-09 | delete/close guards; stale-choice dialog | Integration tests for non-cascade behaviour; manual confirmation audit. |

### Stage 1 review gate

Stage 1 is ready for review when every UF-01 through UF-10 includes a recovery branch, the result vocabulary and recovery rules above can be represented directly in wireframes, and the traceability table gives each first-increment invariant a future automated and/or manual check. These rules are requirements for later widgets and do not license the desktop layer to bypass services, storage contracts, or provenance.

## Information architecture

### Main-window shell

The first increment uses one MainWindow, one active project context, and one Workspace Host. Independent project windows are not a normal workflow. The canonical top-to-bottom shell order is application menu, global toolbar, main content area, Operations / Results area, then status bar.

```text
+--------------------------------------------------------------------------------+
| Project  Edit  View  Workspace  Tools  Help                                  |
| [New] [Open] [Register source] [Source Profile v] [Panels v] [Reveal]         |
+-----------------------+-------------------------------------+------------------+
| Project Navigator     | Workspace Host                      | Inspector        |
|                       | workspace title · source/page       | SelectionContext |
| Sources               |                                     | identity/status  |
| Profiles              |              Canvas                 | workflow fields  |
| Assemblies             |                                     | validation       |
| Hypotheses             |                                     | provenance       |
| Library collections    |                                     | actions          |
| Runs                   |                                     |                  |
+-----------------------+-------------------------------------+------------------+
| Operations | Results | Warnings | Logs | Reproducibility                       |
+--------------------------------------------------------------------------------+
| project · workspace · source availability · unit · selection · job · help hint |
+--------------------------------------------------------------------------------+
```

| Stable id | Owner | Content | Normal minimum / resize rule | Visibility and persistence | Empty, loading, error state |
| --- | --- | --- | --- | --- | --- |
| application-menu | shell | global commands | full width; never auto-hidden | always visible; not persisted | unavailable commands stay visible with explanation |
| global-toolbar | shell | small global action set | full width; can wrap only outside supported minimum | visible preference; View restores it | disabled actions use tooltip/status explanation |
| project-navigator | shell | project hierarchy and selection navigation | 240 px preferred, 200 px minimum; collapses before Workspace Host | closable, auto-hide/dockable/second monitor; persisted | no project, empty groups, loading tree, source-health status |
| workspace-host | shell | exactly one active workspace root widget | takes remaining width; 640 px useful canvas target has first priority | not closable; active workspace is preference | project empty, workspace empty, loading, unavailable feature, isolated workspace error |
| inspector | shell | properties of current SelectionContext | 320 px preferred, 280 px minimum; drawer/tab in compact layout | closable, dockable/second monitor; persisted | no project, no selection, selection, unavailable source, validation/error |
| operations-results | shell | Operations, Results, Warnings, Logs, Reproducibility modes | 220 px preferred height, 120 px minimum; collapses before Host | closable/dockable; selected mode and height persisted | no jobs/results/warnings/logs; per-job errors |
| status-bar | shell | concise global live status | full width, one line; priority overflow | always visible; no domain persistence | project/no-project and contextual help text |

Workspace Host retains productive central space first. Navigator, inspector, and bottom area can collapse, tab, auto-hide, or move to a second monitor. View always contains checked panel commands plus Reset layout, so a hidden panel is recoverable. Normal workflow never replaces permanent areas with modal dialogs; a modal is restricted to system path choice or a brief irreversible confirmation.

**Normal initial constraints.** At 1200 by 800 logical pixels, Navigator starts at 260 px, Inspector at 340 px, bottom area collapsed, and Workspace Host receives the remaining width. Each side panel has its stated minimum; if the Host would fall below its useful width, bottom area collapses, then Inspector becomes a tab/drawer, then Navigator becomes a labelled rail. No dock overlays canvas without an explicit user action.

### Global command inventory

| Command id | Menu / label | Shortcut | Enabled rule and target workflow | Toolbar |
| --- | --- | --- | --- | --- |
| project.new | Project / New project | Ctrl+N | Always; UF-01 | Yes |
| project.open | Project / Open project | Ctrl+O | Always; UF-02 | Yes |
| project.recent | Project / Recent projects | — | Stored recent entries; opens selected project safely | No |
| project.close | Project / Close project | Ctrl+W | Project open; UF-03 guard applies | No |
| project.info | Project / Project information | — | Project open; read-only project summary | No |
| source.register | Data / Import profile sheet | Ctrl+Shift+O | Project open; UF-04; still-image or selected-page PDF/CDR evidence registration | Yes |
| profile.digitise | Data / Digitise profiles on sheet | — | Project open; routes to source-profile without creating a result | No |
| profile.library | Data / Open profile library | — | Project open and library workspace available | No |
| profile.import-vector | Data / Import ready geometry | — | Visible but disabled until vector importer/service contract and its supported exchange formats exist; separate from CDR sheet rasterisation | No |
| ground-truth.import | Data / Import ground-truth JSON | — | Visible but disabled until desktop application service is connected | No |
| mesh.register | Data / Add 3D model | — | Visible but disabled until Mesh Workspace increment | No |
| edit.undo / edit.redo | Edit / Undo, Redo | Ctrl+Z / Ctrl+Shift+Z | Active editor session only; workspace-specific contribution | No |
| edit.copy-identity | Edit / Copy identity | Ctrl+Shift+C | Selection has stable identity; copies display id only | No |
| view.panel.* | View / Navigator, Inspector, Operations | — | Always; toggles persistent panels | Yes through Panels menu |
| view.reset-layout | View / Reset layout | — | Always; resets UI only | No |
| view.zoom-in/out/fit | View / Zoom in, Zoom out, Fit | + / - / F | Active workspace advertises capability; delegated, never shell geometry | No |
| view.layers | View / Layers | — | Active workspace has layers; delegates layer controls | No |
| workspace.home | Workspace / Home | — | Always available; project summary when a project is open | Yes switcher |
| workspace.switch | Workspace / Source Profile and registry entries | Ctrl+1 for source-profile | Available workspace; unavailable entries remain disabled with status reason | Yes switcher |
| tools.diagnostics | Tools / Diagnostics | — | Always; local safe diagnostic information | No |
| tools.check-source | Tools / Check selected source | — | Source context selected; UF-05 | No |
| help.ui-guide | Help / UI guide | F1 | Always; local product/UI documentation | No |
| help.shortcuts | Help / Keyboard shortcuts | Ctrl+/ | Always; local shortcut reference | No |
| help.diagnostics | Help / Diagnostic information | — | Always; local diagnostics, no network required | No |

Project contains lifecycle and project-information commands only. Data owns source acquisition, profile digitisation/library navigation, and explicit import entry points. Import/export commands whose service contracts are not ready remain controlled unavailable entries with a reason; they cannot imitate a working flow or create entities. Edit contains only shared session commands; ROI/profile-specific actions remain contributions of the active workspace. Tools contains only general safe utilities and never becomes a second menu for ROI/profile workflows. Toolbar contains only project create/open, registration, workspace switcher, panel visibility, and safe context-sensitive Reveal; every toolbar action duplicates a menu command, has tooltip text, and does not expand into all local actions. A disabled global command remains visible with its disabled reason in tooltip/status bar; a context-menu command may be hidden when wholly inapplicable.

### Project Navigator

The navigator is the project hierarchy and global-selection source, not a duplicate canvas layer list or inspector form.

```text
Project
├─ Sources
│  └─ Source evidence: publication-page-01
│     └─ Page 12
│        ├─ Profile ROI: rim section
│        │  └─ Automatic candidate: candidate-01
│        ├─ Profile ROI: base section
│        ├─ Scale ROI: 50 mm bar
│        └─ Calibration: 50 mm / 312 px
├─ Profiles
│  └─ Accepted profile: rim-section-v1
├─ Assemblies                 (empty: available in a future workspace)
├─ Hypotheses                 (empty: available in a future workspace)
├─ Library collections         (empty or available library collections)
└─ Runs                       (empty until operation records exist)
```

| Node kind | Navigation view or domain entity | Title / secondary text | Actions and drag/drop |
| --- | --- | --- | --- |
| group | Navigation view | Localised group title; empty-state explanation | Expand/collapse, filter scope; no drag/drop |
| source | ExternalSource entity | User title/path; availability label/icon | Open source, Check source, Relink source, Show provenance; no arbitrary drag/drop |
| page | Source-page navigation context | Page number and preview status | Open page/Reveal; no domain drag/drop |
| profile ROI / scale ROI | RasterRegion entity | Name/short id; role, calibration/status | Reveal ROI, edit through workspace, Run digitisation for profile ROI; batch selection permits compatible profile ROIs only |
| calibration | Calibration entity | Label, unit, validity/stale status | Reveal, edit through workspace, Show dependencies |
| candidate | Candidate derived entity | Name/short id; automatic/rejected/stale status | Review candidate, Show provenance, Run again; no drag/drop |
| draft | Editor-session/derived result | Name/short id; dirty/validity | Resume editor, Save/Discard when applicable; no drag/drop |
| accepted profile | Accepted profile entity | Name/short id; type/tags/status | Open/Reveal evidence, Show provenance, Profile library |
| library collection | Collection entity | Name and accepted-profile count | Open library/filter; future explicit membership actions only |
| run | Operation/job navigation record | Owner, terminal state, elapsed time | Open result/error, retry where supported |

Each node has label, status text, icon/shape, availability indicator, and keyboard-accessible context menu. Single click changes the one global selection. Double click opens/reveals the item in its appropriate workspace. Context menu offers the same unambiguous action where valid. Selection synchronises Navigator, Workspace Host, Inspector, and Operations without changing geometry or starting a job. Baseline filter searches name, short id, and tags in the current project, highlights matches without changing data, and has visible Clear filter. Compact Navigator is auto-hide/tabbed, retaining tree expansion and scroll position with a View menu return route.

### Navigation and workspace registry

Global events are open project, close project, switch workspace, and select a navigator item. Local events are canvas tool change, viewport/layer change, opening review, and editor actions. One authoritative SelectionContext is active at a time. Opening a supported entity activates its workspace only through an explicit Open/Reveal action; ordinary tree browsing should not destroy a dirty draft. Breadcrumb convention is Project → source/page → ROI/candidate/profile.

| Workspace id | Title / icon | Requirement and supported kinds | Initial availability and message | Future owner |
| --- | --- | --- | --- | --- |
| home | Home / home icon | project summary and workflow entry points; no domain entity ownership | Available; start and safe fallback workspace | desktop shell/composition |
| source-profile | Source Profile / page icon | source, page, profile ROI, scale ROI, calibration, candidate, draft | Available; source/profile workflow | source-workspace, raster-digitizer, profile-editor |
| profile-library | Profile Library / books icon | accepted profile, library collection | Available only when library service exists; otherwise unavailable: Local library is not ready yet. | profile-library |
| mesh | Mesh Workspace / cube icon | mesh, assembly, section | Unavailable: 3D workspace is not implemented in Baseline A. | mesh-workspace |
| matching | Profile Matching / link icon | accepted profile | Available when the matching services are composed: candidate search for one accepted profile over the catalogued reference corpus; otherwise unavailable: Profile matching services are unavailable. | profile-matching |
| reconstruction | Reconstruction / form icon | profile, reconstruction hypothesis | Unavailable: reconstruction is not implemented in Baseline A. | reconstruction, fragment-placement |
| benchmark | Benchmark / chart icon | run, ground truth | Unavailable: benchmarking workspace is not implemented. | benchmarking |

Unavailable entries are visible controlled entries: they explain status, create no persistent entities, and never imitate a working workflow. New/open projects start at home. If a saved workspace is unavailable, the host falls back to home; opening a supported source/profile entity routes explicitly to source-profile. A future workspace is added only through composition-root registry, its own package, support contract, and a UI-document update; core and services never depend on this desktop registry.

### Workspace lifecycle

```text
not-created --lazy create--> created --activate--> active --switch--> suspended
                                  ^                 |                 |
                                  |                 +--failure------> failed
                                  +-----restore----- restoring          |
project close -------------------------------------------------------> disposed
failed --reload--> created; failed --return safe workspace--> suspended/disposed
```

| Lifecycle state | Host and workspace obligation |
| --- | --- |
| not-created | Host has registry metadata only. |
| created | Host lazily creates root widget using composition-level services; widget creates neither storage nor backend. |
| active | Host supplies project context and SelectionContext; workspace updates presentation only. |
| suspended | Workspace releases temporary render resources and retains permitted view/session state; global selection persists. |
| restoring | Host validates entity ids and source availability before restoring filters, view transform, or selection. |
| failed | Host isolates error; offers Reload, Open diagnostics, and Return to safe workspace without crashing MainWindow. |
| disposed | Project-close policy resolves dirty drafts and active jobs, releases references, and creates no empty entities. |

Minimal workspace contract: stable identity/title, root-widget factory, accepted SelectionContext kinds, action contributions, state snapshot/restore, and lifecycle hooks. Switching preserves allowed view/session state, withdraws temporary tools/overlays, and invokes dirty-draft guard before changing an editor context. Closing/hiding a workspace does not delete project entities or cancel finished jobs.

### Entity routing

| Entity kind | Single click | Double click / Open | Reveal / primary action | Fallback |
| --- | --- | --- | --- | --- |
| source | Select source | Activate source-profile and open source | Open source; Check/Relink source | Source-profile health view |
| page | Select page context | Activate source-profile at the selected sheet | Reveal sheet | Source-profile document/page selector |
| profile ROI | Select ROI | Activate source-profile | Reveal ROI; Run digitisation when valid | Source-profile with selection |
| scale ROI | Select ROI | Activate source-profile | Reveal ROI | Source-profile with selection |
| calibration | Select calibration | Activate source-profile inspector | Reveal calibration; edit when valid | Source-profile inspector |
| candidate | Select candidate | Activate source-profile review | Review candidate | Source-profile results/review |
| draft | Select draft | Activate source-profile editor | Resume editor | Dirty-draft guard/diagnostic |
| accepted profile | Select profile | Open source-profile evidence or profile-library when available | Reveal source ROI / View evidence | Source-profile evidence view |
| library collection | Select collection | Activate profile-library if available | Open library collection | Unavailable explanation |

The first increment has one active source canvas, not multiple simultaneous canvas tabs. Switching source/page is explicit and retains per-source viewport state. An active dirty draft invokes its guard before a switch. The workspace title/breadcrumb always exposes active source, ROI, and candidate together; a review cannot appear without the candidate parent ROI/source context. Navigator verbs are Open source, Reveal ROI, Review candidate, Show provenance, Check source, and Relink source.

### SelectionContext

SelectionContext contains project_id, workspace_id, primary_entity_kind, primary_entity_id, optional parent_path, optional sub_selection_kind/id, and origin. Baseline entity kinds are project, source, page, profile ROI, scale ROI, calibration, candidate, draft, accepted profile, library collection, and job result. Origins are navigator, canvas, inspector, operations-results, and programmatic-restore. Origin controls presentation update only; it never changes domain truth.

Invariants: primary entity belongs to active project; parent path matches primary entity; deleted/closed records leave no dangling id; no-selection is explicit; first-increment multi-selection is limited to compatible profile ROIs for batch digitisation and cannot mix kinds. One shell selection store publishes changes; Navigator, workspace, Inspector, and bottom panels subscribe and never synchronise directly.

| Primary selection | Navigator | Workspace focus | Inspector | Enabled actions |
| --- | --- | --- | --- | --- |
| none / project | Project or none | project/source empty state | project or no-selection summary | New, Open, Register source when project open |
| source / page | matching source/page | source canvas/page | identity, availability, source metadata | Open, Check, Relink, Register source |
| profile ROI / scale ROI | matching ROI | reveal canvas selection | geometry/role/calibration/dependencies | Edit, delete guard, calibrate, Run digitisation only for profile ROI |
| calibration | matching calibration | calibration overlay | validity, unit, dependencies, provenance | Edit, show dependencies |
| candidate | matching candidate | candidate overlay/review | provenance/status/parameters | Review, Edit copy, Reject, Accept, Run again |
| draft | matching draft | editor session | dirty/validation/parent | Save, Discard, editor undo/redo |
| accepted profile | matching profile | evidence or library view | identity, metadata, provenance | View evidence, Reveal ROI, Show provenance |
| library collection | matching collection | library view | collection summary | Open collection/filter |
| job result | matching run where shown | operations/result link | job owner/status/error | Cancel/retry/open result where valid |

### State ownership, persistence, and restoration

| State item | Owner / allowed writer | Persistence and lifetime | Restore rule |
| --- | --- | --- | --- |
| manifest, source, ROI, calibration, candidate, profile, review status, provenance, manual history | core/services/storage; only application-service requests write | Project package; durable domain lifetime | Validated as project data; never reconstructed from UI preferences. |
| window geometry, dock layout, panel visibility, theme, recent projects, last available workspace, workspace view transforms/filters | desktop shell/preferences store | Separate per-user UI-preferences namespace, versioned; durable UI lifetime | Restore only after data validation; ignored if unavailable/invalid. |
| active tool, hover, temporary selection, drag, uncommitted input, progress view, dismissible notice | shell/workspace presentation | Ephemeral session | Never required to restore; discard safely on close/error. |
| draft geometry, undo/redo, dirty state, validation, parent candidate | explicit editor-session controller/contract | Explicit session lifetime, not widget fields | Restore only under an explicitly specified saved-draft contract; otherwise guard/save/discard. |

Preferences must not serialize passwords, source content, raw raster bitmap cache, or transient exception stack. Preferences use a separate per-user versioned schema/namespace rather than project data. Unknown keys are ignored safely; breaking changes increment preference schema; corrupt preferences reset to defaults without blocking project open.

Safe restore order is: open project → validate project data → create shell/stable panels → restore layout → resolve workspace → validate selection → restore workspace view. Missing panel becomes default layout; removed workspace becomes home; deleted entity becomes nearest valid parent or no selection; unavailable source becomes source selection with warning. Reset layout, Reset current workspace view, Clear filters, and Forget recent project alter UI preferences only. Zoom/pan restoration is a view transform and is never a transform of raster/profile geometry.

### Presentation models and command dispatch

Each Baseline A presentation model exposes identity/title, status, availability, summary properties, provenance summary, validation, and action-capability flags. UI-only editable fields do not enter core entities; adapters form presentation models at desktop/service boundary. UI dispatch sends stable ids and input values to application services, receives success/result/warning/error through one result mapping, then updates presentation state.

| Command | Target and preconditions | Side effect / confirmation | Async and error mapping |
| --- | --- | --- | --- |
| source.register | project open | Register external reference; confirmation includes source-stays-local notice | fingerprint/page work may be async; source error mapping |
| source.relink | source selected and proposed file verified | Update path audit only after explicit fingerprint-match confirmation | check async; mismatch is recovery, not success |
| roi.delete | selected ROI and dependencies resolved | Explicit target/dependency guard; no silent cascade | standard service result/error; stale path explicit |
| calibration.edit | selected valid context | Validate input; dependent history becomes stale only after confirmation | standard result/error; invalid field mapping |
| digitisation.run | selected valid profile ROI, calibration/pixel-only, backend available | Freeze ROI/calibration/parameters/backend inputs and enqueue | async owner linked to originating ids even if selection changes |
| candidate.edit-copy | selected candidate | Start editor session with parent candidate id | session error/validation mapping |
| candidate.accept | selected eligible candidate/draft and required form data | Explicit confirmation creates new accepted profile | standard result/error; never derives from completion event |
| candidate.reject | selected candidate | Reversible review status; candidate retained | standard result/error |

Critical commands remain visible with disabled reason where their category is relevant; wholly inapplicable context-menu actions may be absent. All critical commands have unambiguous parent preconditions, preventing Accept candidate, Edit copy, Relink source, Delete ROI, or Run digitisation from running against a wrong parent.

### Stage 2 review gate

Stage 2 is ready for review when every persistent shell area, workspace id, entity route, command owner, and Baseline A selection has an explicit contract independent of concrete Qt widgets. Domain data, preferences, ephemeral state, and editor session state are separate. Normal, compact, and wide wireframes can now be drawn without new product decisions, and MainWindow can be implemented without business logic.

## Application Home — main screen

The complete visual set is grouped by workflow in the [wireframe catalog](wireframes/README.md). The catalog is navigational: SVG sources keep stable flat paths so shared assets and existing specification links remain valid.

The application-level main screen precedes every specialised workflow. Its Russian-language visual references are [main-window-home-ru.svg](wireframes/01-shell-operations/main-window-home-ru.svg) and [main-menu-map-ru.svg](wireframes/01-shell-operations/main-menu-map-ru.svg). The first shows the open-project Home workspace; the second is the review map for every classic menu section.

User-facing text is localization data, not widget or presentation-model source code. Every label,
menu title, action, tooltip, status, warning, recovery instruction and formatted presentation
message uses a stable localization key from its first implementation. English source text lives
in the packaged English catalog and is the mandatory fallback; Russian and future translations
use parallel catalogs without changing action ids, workspace ids or other technical terminology.
It is forbidden to postpone extraction until a second language is added.

Home answers three questions before the user enters a tool: which project is active, which workflows are available now, and which planned workflows are visible but unavailable. The user-facing term **profile-sheet import** means registering raster evidence from any image format exposed by the approved decoder, or from one or more user-selected pages of a PDF/CDR document; one sheet may contain several vessel drawings and scale bars. It is the available entry point into profile digitisation. **Ready-geometry import** is a separate future workflow for vector profile geometry and never aliases sheet registration or PDF/CDR rasterisation. Ground-truth JSON import is likewise shown as not connected to desktop UI even though lower-level exchange support exists. Future 3D, matching, reconstruction, and benchmark entries never create placeholder entities.

The classic Russian menu is `Проект`, `Правка`, `Данные`, `Вид`, `Рабочая область`, `Инструменты`, `Справка`. Project lifecycle stays in `Проект`; profile-sheet import, digitisation, library navigation, and ready-geometry import stay in `Данные`; selection/editor history stays in `Правка`; shell/workspace presentation stays in `Вид` and `Рабочая область`. Disabled ready-geometry import commands explain the missing vector-importer contract.

### Entry into profile digitisation

The next visual step is [source-profile-empty-ru.svg](wireframes/02-source-profile/source-profile-empty-ru.svg). It is the `source-profile` workspace before a source is registered. The Source stage is active; all later stages are visible but not started. The only primary action is `Выбрать лист профилей…`, with a secondary route to an already registered source. The picker labels image support generically and obtains its concrete extension list from the decoder capability; PDF/CDR documents add page marking only when multiple pages are detected. The Inspector explains exactly which external-source metadata the project will store and that source bytes stay outside the project.

The registration review is [source-registration-dialog-ru.svg](wireframes/02-source-profile/source-registration-dialog-ru.svg). It shows the selected path, detected format, availability/media summary, pixel dimensions for raster sources, page count for PDF/CDR, modification time, SHA-256 status, and optional publication URI. A still image or one-page PDF/CDR opens directly. For a multi-page document, [source-document-multipage-detected-ru.svg](wireframes/02-source-profile/source-document-multipage-detected-ru.svg) continues to [source-document-page-selection-ru.svg](wireframes/02-source-profile/source-document-page-selection-ru.svg), where one or more drawing pages are marked before confirmation. Cancel creates no `ExternalSource` or page references.

Opening a supported image, one-page document, or selected page of a multi-page document leads to [source-page-open-ru.svg](wireframes/02-source-profile/source-page-open-ru.svg): Source is completed, Regions is active, no ROI exists yet, and the primary action is to create a vessel ROI. The representative multiple-region state is [source-sheet-regions-ru.svg](wireframes/02-source-profile/source-sheet-regions-ru.svg), based on the structure of the provided example: four vessel drawings are separate profile ROIs while one scale ROI provides evidence for an explicitly shared calibration. These states deliberately precede digitisation, candidate review, and editing.

Scale evidence is not automatically page-global. A scale ROI supplies image-space evidence for a `Calibration`; each profile `RasterRegion` then explicitly references the chosen calibration. A page may therefore contain one shared calibration for several drawings, a separate calibration derived from the scale beside every drawing, or a mixture of shared and individual calibrations. Creating a scale ROI does not apply it to every profile ROI on the page. The assignment UI shows every affected vessel, prevents accidental overlap between incompatible calibrations, and preserves both scale evidence and the calibration-to-profile provenance used by later digitisation.

The mixed assignment state is visualised in [source-sheet-scale-assignment-ru.svg](wireframes/02-source-profile/source-sheet-scale-assignment-ru.svg): vessels 1 and 2 reference calibrations derived from their individual scales while vessels 3 and 4 explicitly share a third calibration. An unassigned vessel remains visibly uncalibrated or explicitly pixel-only; proximity on the image is never treated as an authoritative association.

### Visual approval log

On 2026-09-13 the owner approved the first four Russian visual references: Application Home, classic menu map, empty profile-digitisation workspace, and source-registration review. The owner then approved the revised import model and its visual states: the provided TIFF is only an example, the picker accepts an extensible still-image set, multi-page PDF/CDR documents continue through explicit page marking, selected pages become separate sheets under one document source, and individual/shared scale assignments coexist on one sheet. This approval includes [source-document-multipage-detected-ru.svg](wireframes/02-source-profile/source-document-multipage-detected-ru.svg), [source-document-page-selection-ru.svg](wireframes/02-source-profile/source-document-page-selection-ru.svg), [source-page-open-ru.svg](wireframes/02-source-profile/source-page-open-ru.svg), [source-sheet-regions-ru.svg](wireframes/02-source-profile/source-sheet-regions-ru.svg), and [source-sheet-scale-assignment-ru.svg](wireframes/02-source-profile/source-sheet-scale-assignment-ru.svg). Ready-geometry import remains separate. The owner also approved the calibration pair [calibration-segment-ru.svg](wireframes/02-source-profile/calibration-segment-ru.svg) and [calibration-ready-ru.svg](wireframes/02-source-profile/calibration-ready-ru.svg), including explicit assignment and the transition to digitisation.

On 2026-09-14 the owner corrected and then approved the raster-profile interpretation and digitisation-result sequence: the supplied publication drawings combine an artistic half with a technical profile half, and only the technical half is digitised. The centreline is captured as separate axis evidence for later surface-of-revolution reconstruction. In the normal case the already closed material-section contour in the source is traced; the application neither invents a closure nor adds an axis-to-rim mouth cap. This approval includes [profile-axis-ru.svg](wireframes/02-source-profile/profile-axis-ru.svg), [digitisation-setup-ru.svg](wireframes/02-source-profile/digitisation-setup-ru.svg), [digitisation-running-ru.svg](wireframes/02-source-profile/digitisation-running-ru.svg), and [digitisation-candidates-ru.svg](wireframes/02-source-profile/digitisation-candidates-ru.svg).

### Calibration workflow — visual design

The next review pair is [calibration-segment-ru.svg](wireframes/02-source-profile/calibration-segment-ru.svg) and [calibration-ready-ru.svg](wireframes/02-source-profile/calibration-ready-ru.svg). The first shows a new calibration before persistence; the second shows the persisted, explicitly assigned result and the transition to digitisation.

Calibration creation requires an available source/page and a selected scale ROI. `Scale segment` is a modal canvas tool with two endpoints. The first click anchors one endpoint and the second completes the draft segment; dragging an endpoint adjusts it. `Esc` cancels the unfinished segment, `Shift` constrains the current adjustment horizontally or vertically, arrow keys nudge the selected endpoint by one image pixel, and `Shift` + arrow uses a ten-pixel step. There is no silent content-based snap in Baseline A; a future backend may propose a snap, but the user must see and accept it.

The inspector keeps image and physical quantities distinct: segment length in pixels; positive real length; a unit selected from the service/domain contract; optional uncertainty in the same physical unit; and a read-only units-per-pixel preview. The UI does not persist a free-form unit string. A zero-length/non-finite segment, non-positive/non-finite real length, unsupported unit, region/source/page mismatch, or unavailable source blocks Create and identifies the affected field or canvas evidence. A short but non-zero segment is a warning rather than silently rejected evidence.

Create persists a versioned calibration only after validation succeeds. The resulting inspector shows calibration identity, scale ROI evidence, pixel length, real length/unit, units per pixel, uncertainty, and explicit profile-ROI assignment count. Creation never assigns the calibration to every profile ROI automatically. Assignment is a separate confirmation using the already approved mixed-scale screen; a profile ROI may select a calibration from the current source/page, explicitly remain uncalibrated, or enter the separately governed pixel-only mode.

The ready calibration state makes the next action local to the active profile ROI: `Задать ось Сосуда 1`. Editing segment geometry or physical values is an explicit calibration edit. It preserves the prior evidence/version according to the storage contract and marks dependent candidates as stale rather than recomputing or rewriting accepted profiles.

### Profile axis and section side — visual design

The explicit axis step is represented by [profile-axis-ru.svg](wireframes/02-source-profile/profile-axis-ru.svg). It reflects the source-sheet convention visible in the supplied Baikalskoe reference: an artistic exterior view occupies one side of the centreline while the technical section/profile occupies the other.

`Profile axis` is a modal two-point canvas tool in the active profile ROI. The two image-space observations define a non-zero directed line; the UI displays both endpoints, evidence length and deviation from display vertical without forcing the axis to be perfectly vertical. `Shift` constrains the current adjustment horizontally or vertically, arrows nudge a selected endpoint by one image pixel, and `Shift` + arrow uses ten pixels. Cancelling discards only the draft.

The user explicitly selects `Left of axis` or `Right of axis` as the technical-section side. The chosen side is interpreted relative to the directed axis, not screen orientation after arbitrary viewport rotation. The opposite artistic half remains visible raster evidence but never becomes profile geometry, a mirrored candidate or a reconstructed silhouette. The axis is a separate evidence entity and is not inserted into the extracted contour as a boundary segment.

For a complete hollow-object drawing, the candidate is a closed material-section loop: outer wall → base section → inner wall → rim thickness → outer wall. The open mouth between the axis and rim is not a contour edge. The UI must never auto-close the candidate by drawing an axis-to-rim segment, because revolving that segment would create an erroneous top cap. Topology validation distinguishes a valid closed material loop from an incomplete/open observation and from an invalid mouth-capped loop; it does not repair either silently.

Save persists source/page/ROI identity, axis observations, direction, selected side, revision and available uncertainty/provenance. A zero-length/non-finite axis, endpoints outside the active ROI, missing side, source/page mismatch or unavailable source blocks save with a local recovery action. Editing the axis or side later creates a new revision and marks dependent candidates stale; it never silently moves or mirrors historical candidates or accepted profiles.

### Automatic digitisation — visual design

The next workflow sequence is represented by [digitisation-setup-ru.svg](wireframes/02-source-profile/digitisation-setup-ru.svg), [digitisation-running-ru.svg](wireframes/02-source-profile/digitisation-running-ru.svg), and [digitisation-candidates-ru.svg](wireframes/02-source-profile/digitisation-candidates-ru.svg). It covers request preparation, a non-blocking background job, and persisted automatic half-profile candidates awaiting human review.

The setup state is local to the active profile ROI. `Run digitisation` is enabled only when the source and selected page are available and unchanged, the profile ROI is valid, the ROI has a valid calibration or an explicitly allowed pixel-only mode, a valid saved axis revision and technical-section side are selected, and a compatible backend is available. A failed precondition replaces the generic ready label with the exact blocking reason and a local recovery action. The read-only backend/version comes from application composition; the widget never imports or chooses a concrete implementation directly.

Baseline A initially exposes one advanced, reproducible component-selection control while retaining all other backend-owned effective values. The production UI contract is:

| Label | Type and options | Default | Validation and workflow effect |
| --- | --- | --- | --- |
| Target component rank | Backend-capability integer, 0–31 | 0 | `0` selects the largest deterministic component. A positive rank reruns one component identified by the preceding candidate preview; the effective value is recorded in run provenance. |

The service/backend capability contract supplies stable option identifiers, translated descriptions and validation. Unsupported stored values block launch and offer reset or backend change instead of silent substitution. `Advanced parameters` remains collapsed until requested and is described by the same typed capability contract. `Reset` restores the backend-declared defaults rather than UI constants. Immediately before enqueue, the application service receives one immutable request snapshot containing source/page identity, ROI identity and bounds, calibration revision or explicit pixel-only flag, profile-axis evidence identity/revision, selected section side, backend identity/version, and all effective parameter values. Presentation rounding never changes the snapshot.

The running state creates a job presentation item linked to that snapshot and originating ROI. It shows the textual stage, determinate progress when supplied or an indeterminate state otherwise, elapsed time, job short id, owner ROI, backend/version, and `Cancel`. The OpenCV adapter reports throttled `preprocess`, `section-side`, `components`, `vectorise`, and `complete` stages. Canvas selection, pan and zoom remain usable. Selecting another ROI does not change the job owner, and completion does not steal the current selection or viewport. Cancel sets a thread-safe cooperative flag checked between stages and before each component; an individual native OpenCV call may finish before the next checkpoint. Runner generation and project-session ownership independently suppress every late result, so cancellation never persists or implicitly accepts partial geometry.

Successful completion may create zero, one or several immutable automatic candidates for the selected technical half only. Each list item contains label/short id, rank, confidence or `Not provided`, backend/version, review state, creation time, parent ROI, calibration, axis revision, section side and explicit open/closed topology. Candidate overlays are independently visible and selectable; selection synchronises canvas, navigator, result list and inspector without modifying geometry. The saved axis is a separately styled overlay. The artistic half may remain visible beneath it as source evidence but is never traced or mirrored into the candidate. A complete candidate closes around wall/base/rim material while leaving the mouth open; no axis-to-rim cap is generated. Visibility, solo/compare and opacity are presentation-only settings. The first ranked candidate may be selected for convenience, but the workflow step remains `Review` and the accepted-profile count remains zero until an explicit acceptance command.

`Run again` copies effective values into a new parameter view and creates a new request/job/result set. Existing jobs and candidates remain addressable history. The normal job state path is `not run → queued → running → completed`; `no candidate`, `failed`, and `cancelled` are distinct terminal outcomes. A dependency change marks persisted candidates `stale` without overwriting them. Transient geometry that cannot be persisted is never styled or listed as a saved candidate.

Digitisation failures use a stable presentation mapping rather than exposing adapter exception classes. Invalid frozen inputs report `Invalid digitisation request/result` and retain the failed snapshot for retry. A missing or unreadable source reports `Source is unavailable` with check/relink recovery. Encoded-pixel or declared-dimension failures report `Raster decode failed` and suggest checking source rendering. A missing optional runtime reports `Raster backend is unavailable` and points to dependency setup. An unexpected computational exception reports `Backend failed`. Cancellation is a distinct user-requested terminal state and ignores late results. A persistence failure explicitly says that transient geometry is not shown as saved; it never presents an uncommitted candidate as project data. Batch jobs apply this mapping per ROI and preserve successful siblings.

### Candidate review, point editing and acceptance — visual design

The review sequence is represented by [candidate-review-ru.svg](wireframes/02-source-profile/candidate-review-ru.svg), [profile-edit-ru.svg](wireframes/02-source-profile/profile-edit-ru.svg), and [profile-accept-dialog-ru.svg](wireframes/02-source-profile/profile-accept-dialog-ru.svg). The three states deliberately separate inspection of immutable automatic output, a manual edit session over a copy, and the explicit creation of an accepted profile.

Review can be entered from a result item, its canvas overlay, its navigator item, or a completed-job notification. Every route resolves the same `SelectionContext`: project, source/page, profile ROI, calibration, axis revision and side, job, and candidate. The view shows raster evidence, ROI bounds, the saved axis and the selected candidate together. Previous/next and a visible queue position preserve the active candidate when several results exist. `Fit candidate`, raster/candidate opacity, independent visibility, solo/compare, and an optional accepted/reference overlay are presentation-only controls. A user-invoked magnifier or zoom at the pointer provides close inspection; the UI does not manufacture a discrepancy score or choose a suspicious point automatically.

The review inspector shows review state, rank, confidence or `Not provided`, topology, open-mouth status, axis/side, parent evidence and concise provenance. The available decisions are `Accept profile…`, `Edit copy`, `Reject`, `Run again`, and `Open provenance`. Accept and edit require a persisted, non-stale candidate; reject remains available for a readable candidate; run again requires usable source evidence and digitisation capability; provenance remains readable even when the source raster is unavailable. Rejection records a reversible review status and preserves geometry and provenance. A free note may be supplied, but Baseline A has no required domain-specific rejection taxonomy. Run again starts from copied effective parameters and creates new results. Opening provenance is read-only and returns to the same review context.

`Edit copy` is the only Baseline A editor entry. Direct manual profile creation from a ROI and reopening a persisted editable draft are deferred until their service contracts exist. The original automatic candidate remains immutable and visible as an amber comparison layer; the active session copy is a dotted violet layer with explicit control points. The saved axis is visible but not editable in this screen. Changing it returns to the Axis step and makes dependent results stale rather than moving their geometry.

Single click selects one control point; `Ctrl` + click adds or removes points from a multi-selection. Drag previews displacement and commits one history command on release; `Esc` cancels the active drag. Arrow keys move the selection by 0.1 physical unit and `Shift` + arrow by 1 unit when calibrated; pixel-only sessions use one and ten image pixels and label them as pixels. Numeric radius/height editing commits only after field validation. Insert-before, insert-after, replace and remove operate through `ProfileEditSession`; removal is blocked when it would violate the minimum valid loop. Segment selection is explicit. Smoothing/approximation is not performed in the widget and remains an unavailable future service-backed command. Snapping is off by default; any future advertised snap mode must be explicitly selected and visibly indicated. Pan uses the middle mouse button or Space + drag, wheel zooms around the pointer, and neither gesture moves a control point.

Every committed gesture has a readable session-history label and participates in session-scoped undo/redo. The dirty marker appears in the workspace header, editor inspector and status bar. Baseline A keeps only one active in-memory edit session and does not silently persist it across application restart. `Finish editing…` validates and commits a separate edited result with parent candidate id and manual history, then opens the acceptance form; `Discard changes` ends the session without changing the candidate. Selection, source, workspace, project or application navigation while dirty offers `Finish editing`, `Discard changes`, and `Cancel navigation`. Validation or storage failure leaves the session open and dirty with the failing geometry/input identified. Successful commit clears dirty state and yields a stable edited-result id; it does not accept the profile.

The acceptance form requires display name and a contextually valid profile kind; collection assignment, tags and notes are optional. It shows source/page/ROI, calibration or an explicit pixel-only warning, axis/side, units/frame, parent candidate/job/backend/version, topology and manual-edit summary as read-only provenance. `ObservedProfile`, `ReferenceProfile` and future approximation/hypothesis types remain distinct and the application service supplies the permitted choices. A duplicate display name is a warning unless the application contract reports an identity conflict; missing required values block confirmation. Storage failure keeps the form and entered metadata intact. `Accept profile` creates a new accepted entity with a new stable id, then refreshes navigator and library from the returned service result or reload rather than inserting widget-only state. Cancel creates nothing and preserves the candidate and any already committed edited result.

### Accepted profiles, library and archaeological context — visual design

The post-acceptance and local organisation sequence is represented by [accepted-profile-success-ru.svg](wireframes/02-source-profile/accepted-profile-success-ru.svg), [profile-library-ru.svg](wireframes/03-library-context/profile-library-ru.svg), [profile-collection-ru.svg](wireframes/03-library-context/profile-collection-ru.svg), and [profile-collection-create-dialog-ru.svg](wireframes/03-library-context/profile-collection-create-dialog-ru.svg). Successful acceptance exposes `Open in library`, `Return to source`, `Review next`, and optional membership in a **Profile collection / Подборка профилей**. A profile collection is a many-to-many working grouping with name and optional short description. It never owns or copies profile geometry and is deliberately not labelled as a museum collection, archaeological assemblage, excavation context or external database record.

The library displays accepted profiles only. Search and filtering include identity/source plus optional culture, time and geography required for later reconstruction work. Missing context is shown as missing, not inferred. A displayed cultural attribution, chronology or location carries its epistemic status and provenance; the compact row may use a question mark, while the inspector states whether the value is an imported external assertion or a researcher hypothesis, its confidence/uncertainty and its source. Collection summaries aggregate member coverage only and never turn those values into attributes of the collection itself.

The explicit entry form is [archaeological-context-hypothesis-ru.svg](wireframes/03-library-context/archaeological-context-hypothesis-ru.svg). It stores cultural attribution, an explicit chronological interval plus optional named period, a place/reference with spatial uncertainty, record character, confidence, author/method and supporting source. Several alternatives may coexist. Saving the form records a hypothesis or sourced assertion; it does not confirm identity, culture or date and does not alter profile geometry.

The downstream reference-search state is [reconstruction-reference-search-ru.svg](wireframes/07-reconstruction/reconstruction-reference-search-ru.svg). The target profile's active archaeological-context hypothesis supplies culture, time and spatial anchor/radius. Context constraints are soft by default: they influence ranking but do not hide strong geometric analogues. Strict filtering is explicit. Every result exposes geometry similarity/residual separately from cultural compatibility, chronological overlap and geographic distance, together with the reliability/source of its metadata. Selecting an analogue creates a reviewable `ProfileMatchHypothesis`; neither a high geometry score nor context agreement confirms the attribution or reconstruction automatically.

### Accepted-profile details and external-record linking — visual design

The full accepted-profile state is [accepted-profile-detail-ru.svg](wireframes/02-source-profile/accepted-profile-detail-ru.svg), with its parallel-attribution view in [profile-context-hypotheses-ru.svg](wireframes/03-library-context/profile-context-hypotheses-ru.svg). One stable profile remains the selected entity while tabs expose geometry, archaeological context, sources/provenance and external links. The Profile tab is read-only for accepted geometry: a geometry-changing action creates a new derived result and never edits the accepted curve in place. The context tab may contain several researcher hypotheses plus sourced external assertions. Exactly one hypothesis may be the working search default, but that role does not confirm it and never removes alternatives.

The external-link sequence is [external-record-link-dialog-ru.svg](wireframes/03-library-context/external-record-link-dialog-ru.svg) followed by [external-record-preview-ru.svg](wireframes/03-library-context/external-record-preview-ru.svg). Step one records the external system, record identifier, persistent URI when available, link role and verification method. A connector is optional: when it is unavailable, the user may retain a manually verified link without importing fields. Step two is a read-only attributed preview. The external link itself and every selected imported field are separate results; culture, chronology and place become sourced assertions with external-system, record, retrieval-time and mapping provenance.

Field selection is explicit and narrow. Reconstellate does not copy the complete museum or archaeological record, start background synchronisation or overwrite local hypotheses. Repository, inventory, descriptive and other out-of-scope fields remain visible through the external record when useful but need not be persisted locally. A later recheck produces a reviewable new snapshot and proposed assertions; conflicting or changed external values do not silently replace the current working hypothesis. Failure or removal of the connector leaves local profile geometry, provenance, collections and hypotheses usable.

On 2026-09-15 the owner approved this four-screen sequence and its interaction model: the accepted-profile detail card, parallel archaeological-context hypotheses, external-record link dialog and selective external-record preview. These references are the agreed baseline for the next contract-design step. Approval does not imply a generic database connector or automatic synchronisation; those remain outside the baseline.

### Controlled terms — visual design

The controlled-term state is [controlled-term-picker-ru.svg](wireframes/03-library-context/controlled-term-picker-ru.svg). It is invoked from a typed archaeological-context field, so culture, period, object type and material use the same picker but never mix incompatible concept types in one result list. Search covers preferred labels and synonyms. Every result exposes its concept type, stable local identifier, vocabulary source and version, plus an external URI only when an actual mapping exists. A cached vocabulary remains usable offline. If no suitable concept exists, the user may retain the entered label as an explicitly local value; the UI must not manufacture an authority match. Selecting a term does not confirm the archaeological attribution: the `ConceptRef` remains inside a sourced assertion or researcher hypothesis with its own confidence, author and evidence.

On 2026-09-16 the owner approved the controlled-term picker and clarified the product sequence: digitised publication profiles exist primarily for comparison, candidate retrieval and inspectable matching, not for immediately generating a 3D vessel from each accepted drawing. The next baseline visual workflow is therefore profile comparison and `ProfileMatchHypothesis` review.

### Deferred exploration: direct single-profile reconstruction

[reconstruction-create-ru.svg](wireframes/07-reconstruction/reconstruction-create-ru.svg), [reconstruction-context-ru.svg](wireframes/07-reconstruction/reconstruction-context-ru.svg), [reconstruction-analogues-method-ru.svg](wireframes/07-reconstruction/reconstruction-analogues-method-ru.svg), and [reconstruction-review-create-ru.svg](wireframes/07-reconstruction/reconstruction-review-create-ru.svg) are retained as exploratory references only. They are not an approved baseline workflow and must not drive desktop implementation or contract priority.

Direct surface-of-revolution from one complete accepted profile remains a future optional utility. Before it can return to the active design sequence, a concrete research use case must justify it and the reconstruction input must be an explicitly chosen complete-profile or combined-profile hypothesis. The main route from the profile library is `select target → search/compare profiles → inspect alignment and residuals → create ProfileMatchHypothesis`; reconstruction may consume a reviewed result later, but is not the automatic fourth step after profile acceptance.

### Reconstruction from a reviewed form and fragment placements — visual design

[reconstruction-hypothesis-setup-ru.svg](wireframes/07-reconstruction/reconstruction-hypothesis-setup-ru.svg) starts the active reconstruction scenario after profile matching and fragment placement. The researcher explicitly chooses one exact complete geometric basis and zero or more exact accepted FragmentPlacement revisions; the application never gathers every accepted placement implicitly. All included placements must use the same versioned common frame, physical units and scale as the basis.

The centre view is an input-alignment inspection layer, not generated reconstruction geometry. It may show the basis profile, common axis and source fragments at their accepted transforms, but it must not display a filled reconstructed surface before a method-specific preview succeeds. Opening the screen, changing the selection or advancing to method setup creates no ReconstructionHypothesis, GeneratedGeometryReference, FragmentJoin, assembly membership or merged source mesh.

This screen exposes a deliberate contract gap. Reconstruction schema v1 accepts one ObservedProfile-based setup and receives placement ids only at confirmation; the active desktop scenario requires a versioned extension that freezes a complete-profile or combined-profile hypothesis, exact placement revisions and their common frame before preview. Desktop rendering must consume a typed scene projection and must not implement compatibility, topology or staleness rules inside widgets.

[reconstruction-method-parameters-ru.svg](wireframes/07-reconstruction/reconstruction-method-parameters-ru.svg) is the method-selection step. The baseline selects the versioned surface-of-revolution capability and keeps unavailable non-rotational methods visible but disabled with a precise capability reason. Axisymmetry is shown as a persisted method assumption rather than a claim about the physical object.

The central drawing is explicitly a method schematic, not generated geometry. The only baseline numerical control is the backend-owned radial segment count within the contract range; topology, units and the open mouth are read-only consequences of the selected inputs and method. Source fragments remain separate validation inputs and do not deform the basis profile. Starting the operation creates a transient preview snapshot only; it creates no persistent hypothesis or generated-geometry reference, and any input or parameter change makes an earlier preview stale.

[reconstruction-preview-ru.svg](wireframes/07-reconstruction/reconstruction-preview-ru.svg) shows the successful transient preview. The scene keeps generated surface, source fragments, basis profile, axis/frame, uncertainty and intersection diagnostics as independent layers. Generated geometry is translucent and visually distinct from source evidence; a selected fragment remains identifiable by its own source id and accepted placement revision.

Orbit, pan, zoom, standard views, fit, grid, isolation and the axial clipping section are presentation commands only. Clipping never changes the generated mesh, and camera state is not persisted as a domain transform. The quick preview check reports only service-provided mesh/topology and snapshot-freshness facts; scientific agreement, residual inspection and researcher decision remain the next explicit step. Neither a successful preview nor its layer state creates a ReconstructionHypothesis or GeneratedGeometryReference.

[reconstruction-hypothesis-review-ru.svg](wireframes/07-reconstruction/reconstruction-hypothesis-review-ru.svg) is the explicit creation boundary. It freezes the successful preview snapshot and presents per-placement surface-distance RMS, 95th percentile and out-of-tolerance coverage separately; no aggregate score hides a weak fragment. These values are backend evidence and are never relabelled as researcher confidence. The scene is read-only and visualises the same versioned validation result shown in the table.

Closing the screen creates nothing. Confirmation atomically persists the exact input snapshot, a derived-geometry reference and one ReconstructionHypothesis with candidate status. It does not accept the reconstruction, reject alternatives, modify source fragments, create FragmentJoin entities or merge source meshes. Acceptance and rejection require a later manual decision revision.

The per-placement validation values expose another deliberate contract gap: Reconstruction schema v1 currently persists only radial-sample, vertex-count and triangle-count metrics. Before desktop implementation, a versioned validation contract must define sampling support, distance sign/convention, RMS/percentile/maximum or threshold coverage, tolerances, uncertainty, backend identity and exact surface/placement parents.

[reconstruction-hypothesis-created-ru.svg](wireframes/07-reconstruction/reconstruction-hypothesis-created-ru.svg) confirms the atomic creation result. It exposes stable ids for the frozen input snapshot, derived-geometry reference and ReconstructionHypothesis candidate, plus method/backend versions, exact profile and placement parents, mesh counts, uncertainty, integrity hash and storage ownership. A retry after an ambiguous write outcome must return the same stable candidate rather than duplicate the hypothesis or geometry.

The success state is not an acceptance state. Source profiles, fragment meshes and accepted placement revisions remain unchanged; no FragmentJoin, assembly, merged source mesh or accepted reconstruction is created. Other reconstruction candidates remain available. The primary continuation opens a separate manual decision flow where accept or reject creates a new immutable hypothesis revision with manual-history provenance.

[reconstruction-hypothesis-decision-ru.svg](wireframes/07-reconstruction/reconstruction-hypothesis-decision-ru.svg) is that manual decision boundary. The candidate geometry, exact parents and per-placement validation evidence are read-only. Algorithmic uncertainty remains visibly separate from the researcher's action and is not converted into researcher confidence.

Accept and reject each create revision 2 of the same ReconstructionHypothesis with accepted or rejected status, exact predecessor and a manual-history reference; candidate revision 1 and every other hypothesis remain immutable. Acceptance may include an optional decision note, while rejection requires a reason. Leaving the hypothesis as a candidate creates no new revision. An accepted reconstruction remains an explicit hypothesis rather than ground truth and does not modify or merge source geometry.

[reconstruction-hypothesis-decision-saved-ru.svg](wireframes/07-reconstruction/reconstruction-hypothesis-decision-saved-ru.svg) closes the normal flow after acceptance. It exposes accepted revision 2, immutable candidate revision 1, manual-history id, actor and timestamp, while reusing the same input snapshot and generated-geometry reference. A status decision must not duplicate or regenerate geometry.

The final state distinguishes the one changed fact—the hypothesis status revision—from unchanged source profiles, fragment meshes, placements, validation evidence and derived mesh. Other candidates remain available. Export and technical illustration are separate derived workflows; the primary continuation may start technical illustration, but opening it performs no implicit export or source mutation.

[reconstruction-comparison-setup-ru.svg](wireframes/07-reconstruction/reconstruction-comparison-setup-ru.svg) configures a read-only comparison of two to four exact immutable hypothesis revisions for the same object. It freezes geometry hashes, exact placement revisions, common frame and units, validation direction/version, sampling and tolerance. The card order controls layout only and is not a rank. Incompatible frames, units, parents or unavailable geometry block comparison before a snapshot is created.

[reconstruction-comparison-linked-ru.svg](wireframes/07-reconstruction/reconstruction-comparison-linked-ru.svg) presents the selected hypotheses with linked cameras, identical projection, layer visibility, residual range and sampling context. Camera centre, distance, orientation, clipping and visibility are presentation state: they never create `Transform3D`, change geometry or alter hypothesis status. A single residual colour scale is shared across all viewports, and every summary remains tied to the frozen directed-distance contract.

[reconstruction-comparison-validation-ru.svg](wireframes/07-reconstruction/reconstruction-comparison-validation-ru.svg) compares RMS, percentile, maximum, tolerance coverage and algorithmic uncertainty as separate evidence channels. A lower RMS under one directed sample does not become an automatic winner or researcher decision. Opening a candidate routes to its own manual accept/reject workflow; the comparison itself cannot accept, reject, merge or mutate any hypothesis, placement or generated mesh.

[reconstruction-comparison-frame-incompatible-ru.svg](wireframes/07-reconstruction/reconstruction-comparison-frame-incompatible-ru.svg) blocks snapshot creation when an exact hypothesis revision cannot be mapped into the selected common coordinate frame. Equal physical units and visually similar axes are not evidence of registration. The UI may exclude the incompatible hypothesis or route to a separate versioned registration workflow; comparison never estimates or persists a transform itself.

[reconstruction-comparison-geometry-missing-ru.svg](wireframes/07-reconstruction/reconstruction-comparison-geometry-missing-ru.svg) distinguishes an intact derived-geometry record from its unavailable external payload. Relinking accepts only a file with the recorded content hash, keeps an auditable path history and then reruns preflight. It must not substitute a similar file, regenerate geometry implicitly or present partial metrics as a complete comparison.

[reconstruction-comparison-placement-stale-ru.svg](wireframes/07-reconstruction/reconstruction-comparison-placement-stale-ru.svg) treats a superseded but available placement revision as historical rather than corrupt. The researcher may reproduce the exact hypothesis snapshot and expose the historical/current revision relationship in the comparison, exclude that hypothesis, or leave comparison to create a new reconstruction from the current placement. The current placement must never replace a frozen parent silently.

[reconstruction-preview-source-changed-ru.svg](wireframes/07-reconstruction/reconstruction-preview-source-changed-ru.svg) blocks preview before launch when an external source file is present but its content hash differs from the mesh referenced by a frozen placement. The old mesh identity, fingerprint, placement and provenance remain intact. Recovery either locates the exact original bytes or registers the observed content as a new source that requires new placements and reconstruction inputs; it never rebinds the old mesh implicitly.

[reconstruction-preview-failed-ru.svg](wireframes/07-reconstruction/reconstruction-preview-failed-ru.svg) is a terminal failed attempt tied to an exact input snapshot and backend version. It gives a plain-language reason, diagnostic id and optional technical details, retains editable configuration and attempt history, and offers retry or parameter revision. An invalid partial surface is discarded and cannot create a `ReconstructionHypothesis`, derived-geometry reference or validation metrics.

[reconstruction-preview-cancelled-ru.svg](wireframes/07-reconstruction/reconstruction-preview-cancelled-ru.svg) is a distinct terminal state reached only after cooperative cancellation is acknowledged at a safe checkpoint. Temporary data is discarded, existing project entities remain unchanged and no automatic retry occurs. Running again creates a new attempt while retaining the cancelled attempt and its exact input snapshot in operation history.

[reconstruction-preview-topology-unsupported-ru.svg](wireframes/07-reconstruction/reconstruction-preview-topology-unsupported-ru.svg) blocks execution when the exact basis geometry violates the selected method capability contract. The screen names the supported topology, detected component count and affected interval without repairing, joining or deleting evidence. Recovery returns to the basis revision or chooses a method whose versioned capability report accepts that topology; no preview attempt or effective-input snapshot is created before compatibility succeeds.

[reconstruction-preview-renderer-memory-ru.svg](wireframes/07-reconstruction/reconstruction-preview-renderer-memory-ru.svg) distinguishes successful geometry computation from a presentation-layer allocation failure. A reduced display may lower screen-space detail and layer residency only. It must not decimate the derived geometry reference, change physical coordinates, recompute metrics, alter uncertainty or persist a simplified mesh. Review and confirmation remain tied to the full transient result and exact input snapshot.

### Technical illustration from an accepted reconstruction — visual design

[technical-illustration-setup-ru.svg](wireframes/08-technical-illustration/technical-illustration-setup-ru.svg) starts a separate derived-document workflow from one exact accepted ReconstructionHypothesis revision. The researcher selects an explicit section plane and a supported illustration type before choosing sheet, drawing scale or style. The centre diagram is a source-to-section projection check, not a finished sheet or exported file.

The baseline axial technical section preserves the outer and inner material boundaries and can later produce generic section fill, contour, hatching, dimensions and labels. Unsupported volumetric illustration remains visible but unavailable with a capability reason. Advancing from this screen creates no TechnicalIllustrationScene and no export file, and never mutates the reconstruction, derived mesh, fragments or placements.

[technical-illustration-sheet-scale-ru.svg](wireframes/08-technical-illustration/technical-illustration-sheet-scale-ru.svg) defines the physical page independently from viewport presentation. Sheet size, orientation, margins, drawing scale and centring are expressed in millimetres. The live page preview contains rulers, printable-area bounds and model-space dimensions, while its zoom and scroll position are explicitly presentation-only state.

Initial fit diagnostics compare the scaled source bounds against the usable sheet area and must report overflow before continuation. After style and labels are resolved, the final check uses the complete visible-primitive envelope—including dimensions, arrowheads, leaders, labels and stroke extents—not merely the source contour. A 1:1 drawing means one model millimetre per sheet millimetre; it never means one screen pixel. Choosing an invalid scale does not rescale source geometry or silently crop the drawing. The configuration remains provisional and creates neither a scene revision nor an export file.

[technical-illustration-style-labels-ru.svg](wireframes/08-technical-illustration/technical-illustration-style-labels-ru.svg) selects one exact style provider, provider version and preset identity, then shows its effective physical parameters. The generic editor controls only universal primitive types, their layer order and label specifications. Archaeology-specific hatching or publication conventions come from the selected domain-pack preset and do not become rules in the geometry core.

Built-in presets are immutable. Editing their parameters starts an explicit versioned copy instead of mutating the provider-owned preset. The page preview checks font availability, label and leader collisions, layer order and printable bounds. Source-derived section geometry remains read-only, and the screen still creates neither a persisted TechnicalIllustrationScene nor an export file.

The current v1 service always emits a fixed seven-primitive sequence and generates horizontal hatching regardless of the preset's `hatch_convention` extension. The target flow therefore requires a typed provisional composition request for enabled primitive kinds and label policies, plus a backend contract that resolves the effective hatch convention into deterministic primitive geometry. The desktop preview must consume that result rather than implementing either rule itself.

[technical-illustration-review-ru.svg](wireframes/08-technical-illustration/technical-illustration-review-ru.svg) is the final provisional vector review before persistence. Its canvas exposes selection, pan, zoom, fit-to-sheet, rulers, grid, physical coordinates, ordered layers and draft undo/redo. Labels and sheet composition are editable draft state; source-derived section, contour and hatching geometry are visibly locked. Visibility and zoom remain presentation state.

The inspector edits the selected label in sheet coordinates and validates primitive count, the complete visible-primitive envelope against printable bounds, collisions, source availability and style availability. The primary action creates one new TechnicalIllustrationScene revision with exact source/style parents and a frozen sheet, scale and primitive snapshot. Until that save succeeds, no scene id is shown and export remains disabled. A persistence failure must retain the draft and its undo history for retry rather than presenting the scene as saved.

[technical-illustration-created-ru.svg](wireframes/08-technical-illustration/technical-illustration-created-ru.svg) is shown only after the scene write commits successfully. It replaces provisional state with a stable scene/revision id, a read-only saved preview, exact source/frame/style ancestry, primitive counts and the successful full-envelope check. The original reconstruction, generated geometry, fragments, placements and provider-owned style remain unchanged.

The saved scene is immutable. Any later sheet, style, primitive or label edit starts a new scene revision. The export area explicitly reports zero attempts and zero files immediately after scene creation; saving never writes an output file or silently chooses a format. The primary continuation opens a separate export configuration for this exact scene revision.

[technical-illustration-export-setup-ru.svg](wireframes/08-technical-illustration/technical-illustration-export-setup-ru.svg) configures an explicit export attempt for one exact saved scene revision. Format selection is capability-driven; the selected SVG configuration freezes destination, filename, overwrite policy, physical units, numerical precision, text handling and provenance embedding. Preflight checks scene availability, exporter capability/version, destination writability, filename collision and font handling without creating either an attempt or a probe file.

Starting export creates an immutable request snapshot and a queued attempt linked to the scene and exporter. Only successful completion publishes a file with path, byte size and content hash. Cancellation or failure retains attempt diagnostics but cannot mutate the scene or present a partial output as successful. The existing generic SVG/DXF framework is import-oriented; an illustration exporter needs a separate versioned capability/request/attempt/result contract rather than reusing importer semantics.

[technical-illustration-export-running-ru.svg](wireframes/08-technical-illustration/technical-illustration-export-running-ru.svg) shows a non-blocking running attempt with frozen source, exporter, destination, overwrite policy and format parameters. Progress is staged and inspectable: request persistence, validation, primitive serialization, temporary-result validation, atomic publication, then result hashing. The temporary preview is diagnostic only and explicitly labels primitives not yet serialized.

Closing or hiding the panel does not cancel the operation. Explicit cancellation is cooperative at safe checkpoints, removes temporary output and records a cancelled terminal attempt; it never deletes an earlier successful file. Before atomic publication, the configured target path is not presented as an output file. Scene state and past attempts remain unchanged.

[technical-illustration-export-completed-ru.svg](wireframes/08-technical-illustration/technical-illustration-export-completed-ru.svg) is the successful terminal state after temporary validation, atomic publication and a repeated content-hash calculation. It exposes exact attempt and scene identities, output path, physical dimensions, byte size, SHA-256, exporter/version and frozen parameters. Open and reveal actions target the external result; project storage retains metadata and provenance, not the exported bytes.

[technical-illustration-export-cancelled-ru.svg](wireframes/08-technical-illustration/technical-illustration-export-cancelled-ru.svg) is the terminal state reached only after a cooperative cancellation request is acknowledged at a safe checkpoint. It records the last completed stage, cancellation time, diagnostic identity and immutable request snapshot. Temporary output is removed, the target is not presented as a result, and previous successful files are untouched. `cancel_requested` and `cancelled` are therefore distinct lifecycle states; closing the panel is neither of them.

[technical-illustration-export-failed-ru.svg](wireframes/08-technical-illustration/technical-illustration-export-failed-ru.svg) maps an exporter or validation failure to a stable user-facing category, recovery action and diagnostic id. The example catches an unavailable font while validating the temporary SVG after all primitives have been serialized. The primary recovery is choosing an available replacement so text remains editable. Explicit OS-mediated installation is secondary and is offered only with a known source and licence review; the application never installs a font silently. Converting text to outlines remains a deliberate fallback with its editability trade-off. The failed attempt removes temporary output, does not occupy or overwrite the target path, retains the exact request and exposes technical details separately from the primary message.

[technical-illustration-export-retry-ru.svg](wireframes/08-technical-illustration/technical-illustration-export-retry-ru.svg) prepares a new request from the failed attempt without mutating it. Copied values and user changes are distinguished; the example replaces the unavailable font with an exporter-supported font while retaining live editable text, then re-runs font capability and destination preflight. No attempt id or file exists until explicit start. The resulting request records `retry_of = EXP-0043`, but receives its own identity, frozen parameters, progress and terminal result.

Changing format or parameters, or repeating after any terminal state, always creates a new export attempt. It never rewrites EXP-0041, EXP-0042 or EXP-0043, changes TIS-0012-R1, or treats a previous result as a transient cache. Automatic retry is not part of the baseline: the user reviews the copied parameters and explicitly starts the new attempt.

[technical-illustration-source-unavailable-ru.svg](wireframes/08-technical-illustration/technical-illustration-source-unavailable-ru.svg) blocks section projection when the exact `GeneratedGeometryReference` cannot be resolved. The saved reconstruction revision, reference id, expected size, content hash, coordinate frame and plane parameters remain visible and unchanged. Check and relink are project-service actions; relink commits only after exact hash verification. A mismatching file becomes a new source rather than silently replacing the frozen parent, and no projection or scene is created while the geometry is unavailable.

[technical-illustration-contour-invalid-ru.svg](wireframes/08-technical-illustration/technical-illustration-contour-invalid-ru.svg) presents a reproducible section-projection diagnostic when the material boundary is open. Endpoint count, physical gap, tolerance, method/version and exact parents are inspectable. The red gap is diagnostic notation, not an inserted segment. The vector canvas cannot close the contour or repair the mesh; changing the plane creates a new projection request, while topology repair belongs to the 3D workflow. An invalid contour never becomes a `TechnicalIllustrationScene`.

[technical-illustration-layout-overflow-ru.svg](wireframes/08-technical-illustration/technical-illustration-layout-overflow-ru.svg) is the final physical-layout guard after style and labels are resolved. It compares printable bounds with the complete envelope of visible primitives, including font metrics, leaders, arrowheads and stroke extents. The example identifies the exact label and dimension overflow independently from the source contour. Manual movement is stored in millimetres; changing scale, orientation or sheet reruns the whole calculation. Automatic layout may propose candidates, but no proposal is saved without confirmation, and the application never silently clips or rescales the illustration.

[technical-illustration-source-newer-revision-ru.svg](wireframes/08-technical-illustration/technical-illustration-source-newer-revision-ru.svg) handles a newer accepted reconstruction without declaring the older immutable revision invalid. A draft begun from R2 remains reproducible and may be saved with an explicit historical-parent marker. Choosing R3 starts a new projection and layout draft; sheet/style values may be copied, but geometry-dependent manual offsets and validation are recalculated. The application never rebinds the frozen parent automatically, and the decision becomes part of provenance.

[technical-illustration-type-unavailable-ru.svg](wireframes/08-technical-illustration/technical-illustration-type-unavailable-ru.svg) derives availability from registered builder capabilities. Unsupported volumetric illustration remains visible with a reason while supported axial and arbitrary sections are offered as explicit alternatives. Selecting an alternative creates a typed request of that type; it does not disguise the unavailable request or mutate the source. No composition request or scene is created until a supported type is chosen.

[technical-illustration-style-unavailable-ru.svg](wireframes/08-technical-illustration/technical-illustration-style-unavailable-ru.svg) preserves the exact provider id/version, preset version and effective-configuration hash when that provider cannot be loaded. Cached primitives do not impersonate the missing provider. Restoring a local provider package requires identity and licence checks; choosing another available style creates a new parameter snapshot and reruns composition, font and full-envelope validation. Similar-looking styles are never substituted silently.

[technical-illustration-export-format-unavailable-ru.svg](wireframes/08-technical-illustration/technical-illustration-export-format-unavailable-ru.svg) shows format availability before an attempt exists. The matrix comes from registered exporter capabilities and keeps unavailable PDF visible with its reason while offering SVG and DXF explicitly. Selecting an alternative exposes only that exporter's parameters; format-specific options are not carried across blindly. Component management is separate and never installs an exporter without another explicit confirmation.

[technical-illustration-export-destination-unavailable-ru.svg](wireframes/08-technical-illustration/technical-illustration-export-destination-unavailable-ru.svg) blocks launch when the selected directory cannot satisfy destination checks. The service checks existence, current-user access, target-name policy, atomic-publication support and estimated free space without leaving a hidden probe file. Choosing another directory remains provisional until checks pass. The application does not elevate permissions, create an attempt or write output during preflight.

[technical-illustration-export-target-exists-ru.svg](wireframes/08-technical-illustration/technical-illustration-export-target-exists-ru.svg) applies the configured stop-on-collision policy before an attempt exists. A conflict does not associate the external file with the scene or infer its provenance. The safe primary action proposes a free deterministic suffix; another name is also available. Replacement is a secondary path with a dedicated confirmation showing the exact path and file metadata, and its overwrite policy is frozen into the new request. Even then, the existing file changes only at successful atomic publication.

Technical Illustration schema v1 currently builds a scene directly from a ProfileContour2D. The reconstruction-driven desktop flow requires a versioned section-projection contract that freezes source reconstruction revision, generated-geometry reference, coordinate frame, plane and resulting contour before scene generation. The geometry service owns that projection; the desktop vector canvas only renders typed primitives.

### Profile comparison and matching — visual design

The active comparison sequence begins with [profile-match-setup-ru.svg](wireframes/04-profile-matching/profile-match-setup-ru.svg). One accepted profile is the immutable target. The user selects a reference-corpus scope containing accepted `ReferenceProfile` entities; raw automatic candidates and drafts are excluded from the normal workflow. The request freezes target identity/revision, corpus scope, backend/version and an optional `ReferenceSearchContext`. Context is soft by default and changes ranking only; the screen states that candidate retrieval precedes precise fitting and that no candidate becomes a hypothesis automatically.

[profile-match-results-ru.svg](wireframes/04-profile-matching/profile-match-results-ru.svg) shows the retrieval stage. Descriptor geometry, cultural compatibility, chronological overlap and geographic distance are distinct inspectable values. A candidate with a stronger geometry descriptor may rank below a context-compatible candidate in context-aware order, but the underlying component values do not change. The UI labels descriptor similarity as preliminary: reference intervals, transforms, residuals and uncertainty are unavailable until the user requests exact comparison for a pair. Context provenance and reliability remain visible. A candidate whose record is the target's own entry in the corpus is marked in its row as the target's own record; it is listed and can be compared like any other, and the mark keeps its perfect descriptor match from being read as a finding.

[profile-match-review-ru.svg](wireframes/04-profile-matching/profile-match-review-ru.svg) shows an immutable precise-fitting result for one target/reference pair. The main canvas overlays the complete target and the matched reference interval in a shared physical 2D frame; unmatched reference ends use a different line style. A separate residual plot uses matched-interval position on the horizontal axis and physical deviation on the vertical axis. The inspector reports target/reference intervals, transform, RMS/max residual, uncertainty and backend/version. For physically calibrated profiles the normal baseline keeps scale at `1.000`; any future scale-tolerant or dimensionless comparison must be an explicitly named mode, never a hidden fitting degree of freedom. Geometry and context remain separate. View visibility, opacity and fit-to-view do not modify the persisted fitting result.

Profile thumbnails and comparison fixtures must not imply that pottery is normally spherical. Following the owner correction on 2026-09-16, the default visual example is a cup/jar-like archaeological profile with a defined rim, near-linear or gently changing walls and an explicit base. The fixture set must still cover several materially different shape families; one decorative silhouette must never become an implicit geometric prior, type classifier or default reconstruction form.

On 2026-09-16 the owner accepted the setup, retrieval and precise-comparison direction provisionally after this shape correction. The revised cup/jar-like fixture is the current visual baseline for these screens; the explicit decision screen remains to be designed and reviewed separately.

The explicit decision and success states are [profile-match-decision-ru.svg](wireframes/04-profile-matching/profile-match-decision-ru.svg) and [profile-match-created-ru.svg](wireframes/04-profile-matching/profile-match-created-ru.svg). The decision dialog presents the fitting result as read-only and separates algorithmic geometry score from optional researcher confidence. Confidence is never prefilled from the score. The user may close without a domain write, record a reversible rejection/review status for the pair, or create one `ProfileMatchHypothesis` with status `proposed`. An optional note records reasoning or limitations.

Successful creation assigns a stable hypothesis id and retains links to target, reference, immutable precise-fitting result, retrieval run, frozen search context, backend/version, actor and timestamp. It does not copy geometry or confirm identity, culture or chronology. The success state offers `Open hypothesis`, `Compare next`, `Return to profile` and `Library`. Target/reference geometry, archaeological-context hypotheses and ranking history remain unchanged. Storage failure must keep the decision form and entered note/confidence available for retry rather than showing this success state.

On 2026-09-16 the owner approved the decision and successful-creation states. They complete the normal single-target comparison path; implementation must retain the score/confidence separation and the no-write exit.

### Candidate search — implemented increment (2026-12-18)

The first implemented slice of the `matching` workspace covers the setup and retrieval screens.
The wireframes above remain the design baseline; the slice differs from them as follows.

- Target and corpus. The target is any catalogued accepted profile; without one the screen says so
  and the search cannot start. The corpus scope is a source namespace and required tags. An
  archaeological context (working hypothesis, soft/strict mode, component weights) is not part of
  the slice: the culture, time and distance columns appear only when a request carries a context.
- Descriptor. The screen names the descriptor method and version it ranks with
  (`bbox-outline-summary 1.0`, see §5.2 of `PROFILE_WORKFLOW_CONTRACTS_V1.md`).
- Reference records the descriptor cannot describe are named under the results, so that an empty
  or short candidate list can be read correctly.
- States. Running, completed with candidates, completed without candidates, failed (error code,
  attempt and correlation id), cancelled and "was not started" (the request was refused) are
  separate texts. "Search again" is offered only when nothing started or the attempt failed, was
  cancelled or was interrupted; a finished search offers "New search" back to the setup.
- Operations queue. A search is one row, `Candidate search · <target name>`, with a Cancel action
  while it runs; a cancel from the queue closes the attempt at once. Closing the project over a
  running search asks what is lost (the whole attempt); the row then reads `Interrupted` and
  offers nothing, and the next opening lists the attempt among the recovery rows.
- Reference corpus. The corpus is filled from the Profile Library: `Add to reference corpus…` on a
  selected accepted profile opens a form for the reference name, the source kind (publication,
  reference object, reference corpus), source namespace, record id, citation and licence, with an
  optional source URI and tags. `Add to corpus` stays disabled until the source is stated; no
  source field is prefilled. The inspector then reads `In the reference corpus: <name> ·
  <namespace> / <record id>`. A profile in pixels reads why it cannot join, and a repeated link is
  refused with its reason.
- Operations queue scope. Closing or switching a project empties the queue; a reopened project
  shows only its own recovery rows, so an interrupted search appears once.
- Not in this slice: the decision, no-results and ambiguity screens, the context setup, and
  importing reference profiles from DXF.

### Exact comparison — implemented increment (2026-12-18)

The first implemented slice of the precise-comparison screen (`profile-match-review-ru.svg`) shows
the result as values. The overlay and the residual plot of the wireframe are not built yet.

- Entry. On the results screen the researcher selects one candidate row. `Compare precisely` is
  enabled only for exactly one selected row and only while no search or comparison is running.
- Result. Every alternative is one table row per residual channel: rank, score, channel, reference
  interval, height direction, RMS and maximum in the unit of the pair, and whether it ties with the
  best alternative within the uncertainty. Tied alternatives are listed side by side; none is chosen
  as the winner. Selecting a row fills the inspector with every stored value of that alternative:
  score components with their weights and explanations, scale, rotation and translation of the
  target in the reference frame, height direction and reference height offset, intervals, sample
  count and coverage of each channel, mean absolute residual, the residual tolerance the score is
  counted in (two millimetres at full scale for a published pottery drawing), uncertainty with its
  note, warnings, and method with backend and version.
- Score. The score says how many residual tolerances the RMS amounts to: `1 / (1 + RMS / tolerance)`.
  It is comparable between pairs drawn in millimetres and in centimetres, and it is read together
  with the RMS in the unit of the pair.
- Places. The part of the reference compared with the target is as long as the target's part, in
  the unit of the pair. Up to five places of the reference are listed, each in both height
  directions where it fits; a place that fits at any position along a straight stretch is listed
  once. A fragment is found by its length: a fragment 30 mm long is looked for as a 30 mm window
  of the reference, not as the same share of the curve.
- States. Running, finished, no placement found, failed (error code, attempt and correlation id),
  cancelled and "was not started" (the comparison was refused, with the reason) are separate texts.
  `Retry comparison` is offered when nothing started or the attempt failed or was cancelled; a
  retry is a new attempt of the same request, and the earlier attempt stays in history. `Back to
  candidates` returns to the results of the search and is hidden while the comparison runs.
- Repeating. Asking for the same comparison again shows its stored result and starts no new job.
- Units. A pair drawn in two different units is refused before an attempt exists, and the reason
  names both units.
- Operations queue. A comparison is one row, `Exact fit · <target> ↔ <reference>`, with a Cancel
  action while it runs. Closing the project over a running comparison asks what is lost (the whole
  attempt), and the next opening lists the attempt among the recovery rows.
- Own record. When the corpus holds the target itself as a record, that candidate row ends with
  `the target's own record`. It is listed, not hidden: the researcher sees that the corpus contains
  the profile, and its perfect match is not mistaken for a comparison with another vessel.
- Not in this slice: the overlay of target and reference interval in a shared frame, the residual
  plot, the per-row `Compare` buttons of the wireframe, choosing intervals before the comparison,
  and the decision that follows the review.

### Profile matching — no-result, ambiguity and failure states

[profile-match-no-results-ru.svg](wireframes/04-profile-matching/profile-match-no-results-ru.svg) represents a successfully completed retrieval run with zero candidates. It is not styled or reported as a backend error. The state shows the searched corpus, geometry mode, threshold, context mode and backend/version, and offers a new run with a changed corpus or retrieval parameters. Soft context did not hide geometry results. The zero-result run remains reproducible, but creates neither a precise-fitting result nor a match hypothesis.

[profile-match-ambiguous-ru.svg](wireframes/04-profile-matching/profile-match-ambiguous-ru.svg) represents two precise fits whose difference is smaller than their combined uncertainty. The application does not select a winner, merge scores or hide the lower-ranked alternative. Geometry and context remain separate; the user may inspect either fit, compare them side by side, preserve zero, one or several alternative `ProfileMatchHypothesis` entities, and creating one does not reject another automatically.

[profile-match-fit-failed-ru.svg](wireframes/04-profile-matching/profile-match-fit-failed-ru.svg) represents a failed precise-fitting attempt after a successful retrieval run. Target, reference, retrieval candidates and immutable input snapshot remain available. No partial fit geometry is promoted to a `ProfileMatchHypothesis`. Retry creates a new attempt identity while preserving the failed attempt and diagnostics; the user may instead return to candidates or change backend/effective parameters. Failure must expose a stable error code, correlation id, backend/version and diagnostic links without requiring raw logs to understand the recovery action.

On 2026-09-16 the owner approved these three exceptional states. They are part of the accepted single-profile comparison baseline and must remain distinct from each other in implementation.

### Combined partial profiles — visual design

[combined-profile-setup-ru.svg](wireframes/05-combined-profiles/combined-profile-setup-ru.svg) starts a combined-profile workflow from two or more accepted partial profiles. Each input keeps its stable identity, revision, source evidence, calibration, axis and assigned role such as upper/rim, middle/wall or lower/base. The screen explicitly states that association with one vessel is a hypothesis, not a fact inferred from shared publication, collection or archaeological context. Inputs must use compatible physical units in the baseline, and calibrated scale remains fixed at `1.000`.

[combined-profile-placement-ru.svg](wireframes/05-combined-profiles/combined-profile-placement-ru.svg) places the inputs in a shared two-dimensional hypothesis frame. Each partial profile is rendered as its closed material-section loop rather than a single centreline; a rim-bearing part closes through the rim material while its vessel mouth remains open, with no axis-to-rim cap. Each part has its own transform, uncertainty and manual/backend history. A common-axis and vertical-order constraint may be proposed and reviewed, while automatic suggestions never mutate a placement without acceptance. Unobserved space remains a labelled gap: the application does not connect the loops or synthesize a wall between them. Several alternative placements may coexist without overwriting the source profiles or a previous alternative.

[combined-profile-placement-edit-ru.svg](wireframes/05-combined-profiles/combined-profile-placement-edit-ru.svg) defines manual placement editing for one selected part. Dragging or arrow-key commands translate the part, a separate rotate tool or numeric field changes its angle, and X/Y/angle fields provide exact input. Canvas pan remains a distinct middle-button or `Space` + drag gesture and cannot move a part. Profile geometry is read-only and calibrated scale remains locked at `1.000`; the editor changes only the part's rigid 2D transform. Common-axis snapping may be disabled explicitly, but the resulting offset remains visible and saving requires a warning rather than hidden correction. Vertical role order and overlap are validated independently. One drag is one session-history command, `Esc` cancels an active gesture, and undo/redo is session-scoped.

Saving the edit creates a new immutable placement alternative. It never rewrites the source profile, the previous placement, or a precise fit that references that placement. The new alternative therefore requires a separate fit before it can participate in a reviewed `CombinedProfileHypothesis`.

On 2026-09-17 the owner approved this manual placement editor, including pointer and numeric transforms, separate canvas pan, locked calibrated scale, explicit axis-snap warning and immutable save-as-alternative behaviour.

[combined-profile-placement-validation-ru.svg](wireframes/05-combined-profiles/combined-profile-placement-validation-ru.svg) shows the blocking validation state. Common-axis agreement, vertical role order and contour overlap are evaluated and reported independently. A role-order violation or material-loop overlap disables save while leaving the draft session editable and undoable. The application may preview the nearest valid placement, but it never applies that correction without explicit acceptance and never changes profile geometry.

[combined-profile-placement-saved-ru.svg](wireframes/05-combined-profiles/combined-profile-placement-saved-ru.svg) confirms the new stable placement id and separates persistence from fitting. Any previous fit remains attached to its exact immutable placement and stays historically valid. The new placement begins with no fit result; the user may inspect reference and effective parameters before explicitly launching a new fit attempt, or leave the screen without starting computation.

On 2026-09-17 the owner approved the blocking validation and saved/refit states. They establish that invalid role order or material-loop overlap prevents commit, while a valid manual transform is saved as a new placement and never inherits a previous fit.

[combined-profile-placement-constraints-ru.svg](wireframes/05-combined-profiles/combined-profile-placement-constraints-ru.svg) edits the effective validation policy for the current draft. Common-axis handling has an explicit warning/snap policy and tolerance; vertical role order and closed material-loop overlap are independent hard constraints with their own tolerances. Applying the settings revalidates the draft but does not translate, rotate, rescale or rewrite any profile. The effective constraint snapshot and revision belong in placement provenance.

[combined-profile-placement-correction-preview-ru.svg](wireframes/05-combined-profiles/combined-profile-placement-correction-preview-ru.svg) compares the invalid current transform with a backend-proposed nearest valid transform. The preview lists exact deltas and which hard constraints become satisfied while preserving any configured axis warning. It is never applied automatically. Explicit acceptance adds one undoable command to the open draft; it neither commits a placement nor starts fitting, and changing the constraint revision invalidates the preview.

On 2026-09-17 the owner approved the constraint editor and explicit correction preview. Constraint changes only revalidate the draft, and a proposed nearest valid transform enters history only through an explicit, undoable apply command.

[combined-profile-refit-setup-ru.svg](wireframes/05-combined-profiles/combined-profile-refit-setup-ru.svg) is the preflight for fitting a newly saved placement. It freezes the exact placement and reference revisions, per-part transforms, calibrated scale, backend/version and effective parameters. Both outer and inner surfaces of every part are mandatory in this precise mode, and the unobserved gap remains excluded. A previous fit is preserved against its original placement; launch creates a new attempt identity rather than recalculating or replacing it.

[combined-profile-refit-running-ru.svg](wireframes/05-combined-profiles/combined-profile-refit-running-ru.svg) shows stage-aware background execution while keeping navigation available. Preparation, outer-surface fitting, inner-surface fitting, combined residual/uncertainty calculation and immutable result creation are distinct stages. Intermediate numerical output is not exposed as a reviewable fit and cannot create a hypothesis. Cancel or failure preserves attempt provenance but yields no fit result; successful completion routes to the existing combined exact-review screen.

On 2026-09-17 the owner approved the refit preflight and running states after correcting the reference depiction to one radial profile half. Longitudinal completeness means coverage from rim to base on that half, not a mirrored bilateral silhouette.

[combined-profile-refit-cancelled-ru.svg](wireframes/05-combined-profiles/combined-profile-refit-cancelled-ru.svg) is the user-cancelled terminal state. The attempt record retains frozen inputs, method/version, parameters, timestamps and cancellation reason, but intermediate residuals are not published and no stable fit or hypothesis is created. Placement and reference remain available; retry returns to preflight and creates a new attempt identity rather than resuming or overwriting the cancelled attempt.

[combined-profile-refit-completed-ru.svg](wireframes/05-combined-profiles/combined-profile-refit-completed-ru.svg) confirms creation of a stable fit result for the new placement. The reference is still one profile half relative to the axis, and the summary keeps outer/inner metrics separate for each part while excluding the unobserved gap. A previous fit remains attached to its original placement. Completion is not acceptance: no `CombinedProfileHypothesis` exists until the user opens the existing exact-review and decision flow.

On 2026-09-18 the owner approved the cancelled and completed refit outcomes. Cancellation preserves attempt provenance without a result, while completion creates a fit but still requires the existing explicit review and decision.

[combined-profile-fit-compare-ru.svg](wireframes/05-combined-profiles/combined-profile-fit-compare-ru.svg) compares two placement/fit pairs against the same one-half reference. Per-part outer and inner metrics, placement axis offset, gap estimate and uncertainty remain visible side by side. A better combined score does not select a winner or write a preference automatically.

[combined-profile-placement-history-ru.svg](wireframes/05-combined-profiles/combined-profile-placement-history-ru.svg) lists immutable placement alternatives with parent/method, validation state, fit and hypothesis references, actor and timestamp. Referenced variants cannot be deleted; filtering or hiding never removes stable ids or provenance links.

[combined-profile-fit-stale-ru.svg](wireframes/05-combined-profiles/combined-profile-fit-stale-ru.svg) distinguishes historical correctness from current applicability. A fit remains valid for its frozen profile revisions, but a newer selected profile revision makes it stale in the current workflow. The user may inspect the historical snapshot, compare revisions, or begin a new placement and fit; values are never transferred automatically.

[combined-profile-reference-unavailable-ru.svg](wireframes/05-combined-profiles/combined-profile-reference-unavailable-ru.svg) keeps cached reference geometry and historical fits inspectable when the external evidence file is missing. New fitting and new evidence extraction are blocked until check/relink validates fingerprint and page identity. Missing source status propagates to dependent views without deleting derived data.

[operations-queue-ru.svg](wireframes/01-shell-operations/operations-queue-ru.svg) is the project-wide operations queue. Queued, running, completed, failed and cancelled attempts share a consistent owner/input snapshot and actions, while attempt status remains distinct from any created domain result or review decision.

[operation-attempt-detail-ru.svg](wireframes/01-shell-operations/operation-attempt-detail-ru.svg) exposes one immutable attempt snapshot: inputs, effective parameters, backend/method/version, actor, correlation id, stages, timings, warnings, diagnostics and output link. It describes computation only; review status and hypothesis creation remain in the domain workflow.

[close-project-active-jobs-ru.svg](wireframes/01-shell-operations/close-project-active-jobs-ru.svg) is the guard shown when a project with queued or running jobs is closed. It lists every active job with its owner and inputs, the stage it has reached and what the job's service defines for this case: stopping at the next cooperative boundary and keeping its checkpoint, or ending without a result; queued jobs are cancelled. The primary choice waits for those boundaries and then closes, `Close now` interrupts immediately and names what is lost — for a sweep the stage in progress, for an attempt without checkpoints the whole attempt — and returning to the project leaves everything running. The guard never leaves a job running without the window, and an unsaved editor draft is handled by its own close rule. A job whose service defines that stopping it loses nothing (a page render that is requested again) does not by itself open the guard: closing cancels it and there is nothing to decide. `Stop, then close` appears only while at least one losing job stops at boundaries; with checkpoint-less jobs alone the choice is between returning and closing now, and `Return to project` is the default.

[operations-queue-interrupted-ru.svg](wireframes/01-shell-operations/operations-queue-interrupted-ru.svg) is the operations queue right after the project is reopened. Attempts left running by the previous session carry the Interrupted status with a ring marker; the queue states for each what survived and which recovery its service allows — continue a checkpointed sweep, retry an attempt from scratch, or clean up and retry an export whose destination files were never written — and lists what completed before the close as available results. Nothing is retried or continued until the researcher chooses it: until a command for it exists, the row states the allowed recovery as text and offers no action.

[operations-queue-mesh-ru.svg](wireframes/01-shell-operations/operations-queue-mesh-ru.svg) shows the same project-wide queue filtered to the 3D operations: sweeps, section families, registration, circle refinement and merged-mesh export in every state, including a resumed run that names the interrupted run it continues and what it inherits from it. Attempt status stays distinct from the created domain result: a finished registration shows its candidate transform, a finished family its family, and review or acceptance happens in the domain workflow.

#### Profile-workflow visual closure gate

The 2026-09-18 closure pass completes the desktop design baseline for source import, page marking, digitisation, library/context metadata, retrieval, one-part comparison, combined partial-profile placement, precise fitting, review, hypothesis decisions and operation recovery. Normal, empty, loading, unavailable, stale, ambiguous, cancelled, failed and completed states now have an explicit screen or a defined reuse of an existing state.

The visual gate requires every pottery profile view to preserve the same geometry semantics: one radial profile half relative to a visible rotation axis; a closed material-section loop with separate outer and inner boundaries; an open vessel mouth; no axis-to-rim cap; and no invented geometry across an unobserved gap. Comparison views show outer and inner agreement together. Combined-profile views allow explicit part movement but never rewrite source profiles, inherit a previous fit or choose among uncertain alternatives automatically. Russian wireframes use Russian user-facing labels; stable ids, error codes and backend identifiers remain technical values.

The application and persistence boundary behind these screens is versioned in [Profile Workflow Contracts v1](../architecture/PROFILE_WORKFLOW_CONTRACTS_V1.md). No additional profile-workflow screen is required for the approved baseline. A new screen is added only when a new use case, contract state or recovery branch cannot be represented by this inventory; implementation detail alone is not a reason to expand it.

[combined-profile-match-results-ru.svg](wireframes/05-combined-profiles/combined-profile-match-results-ru.svg) ranks longitudinally complete reference profiles that explain all selected parts. A reference is displayed and processed as one radial profile half relative to the rotation axis; a mirrored bilateral vessel silhouette is redundant and must not be used as the default representation. That half retains the closed material-section contour, open vessel mouth, and separate outer and inner boundaries. Every candidate exposes outer- and inner-surface residuals separately for every input, alongside coverage, uncertainty and a separate combined geometry score. A strong rim fit cannot hide a weak base fit, and a good exterior fit cannot hide disagreement on the interior surface. The reference contour through an unobserved gap is shown only as analogue evidence, never as measured or reconstructed target geometry. Archaeological context remains a separate, soft-by-default ranking component and does not establish that the parts belong to one vessel.

These screens cover input selection, placement and candidate results. Exact multi-part comparison, alternative-placement review and the explicit create/reject decision for `CombinedProfileHypothesis` are specified in the following visual increment.

On 2026-09-17 the owner approved the selection, placement and candidate-results direction after correcting both partial profiles to closed material-section contours with an open vessel mouth. This topology rule is part of the accepted baseline, not merely a drawing convention.

### Combined partial profiles — exact review and decision

[combined-profile-review-ru.svg](wireframes/05-combined-profiles/combined-profile-review-ru.svg) presents one immutable precise-fit result for a selected placement/reference pair. The reference contour, upper partial loop and lower partial loop remain separate layers in one physical frame. The upper loop closes through rim material while the mouth stays open. Within every part, outer and inner material boundaries are matched and rendered separately; each boundary has its own coverage, residual samples/summary and uncertainty. Per-part and combined scores are summaries and must not conceal disagreement on the inner surface. The unobserved gap is excluded from residuals and combined geometry metrics; reference geometry crossing that gap remains analogue evidence only.

[combined-profile-alternatives-ru.svg](wireframes/05-combined-profiles/combined-profile-alternatives-ru.svg) compares alternative placements of the same input revisions against the same reference. Every alternative shows both outer and inner reference boundaries and fits the corresponding outer and inner boundaries of each partial loop; the comparison must never regress to an exterior-only silhouette. Each alternative retains its own transforms, axis agreement, gap estimate, uncertainty and fit identity. Selecting a placement for the current decision does not overwrite, delete or implicitly reject another placement. A combined score helps comparison but never chooses an alternative automatically or hides a poor per-surface or per-input fit.

[combined-profile-decision-ru.svg](wireframes/05-combined-profiles/combined-profile-decision-ru.svg) separates the read-only algorithmic result from the researcher's decision. The user may close without a domain write, record a reversible rejection for the selected placement/reference pair, or create a proposed `CombinedProfileHypothesis`. Research confidence is optional and is not copied from the combined geometry score. Creation links both input profile revisions, selected placement, per-input precise fits, reference, retrieval run and frozen search context. It neither merges source contours nor inserts reference geometry into the gap, and it does not confirm common-vessel identity, missing shape, culture or chronology. A storage failure must retain the selection, note and confidence for retry.

On 2026-09-17 the owner approved exact review, placement alternatives and the decision state after requiring both the outer and inner reference boundaries to be visible in every comparison. Exterior-only silhouettes are not an acceptable fallback in any combined-profile matching view.

### Combined partial profiles — created and detail states

[combined-profile-created-ru.svg](wireframes/05-combined-profiles/combined-profile-created-ru.svg) confirms successful creation with a stable `CombinedProfileHypothesis` id and proposed status. It links both immutable profile revisions, the selected placement, precise fit, reference candidate, retrieval run and frozen context. The summary keeps outer and inner residuals separate, states that the gap has no geometry, and offers `Open hypothesis`, `Compare another reference`, `Open parts` and `Library`. Storage failure must return to the populated decision state rather than showing this success screen.

[combined-profile-detail-ru.svg](wireframes/05-combined-profiles/combined-profile-detail-ru.svg) is the persistent hypothesis card. Its overview preserves the same open-mouth, closed-loop and dual-surface presentation. The `Parts and placement` section owns input roles, transforms, scale and uncertainty; `Matches` owns per-surface coverage/residuals and candidate history; `Context` shows non-confirmed archaeological assertions separately; `Provenance` exposes parents, methods, versions, parameters, actor and timestamp. The overview explicitly reports `Common geometry in gap: not defined`. A reference profile remains comparison evidence and is not copied into the combined profile without a separate explicit hypothetical-geometry method.

On 2026-09-17 the owner approved the created and persistent-detail states. They complete the normal combined-profile path while preserving the absence of geometry in the gap.

### Combined partial profiles — conflict, ambiguity and failure states

[combined-profile-surface-conflict-ru.svg](wireframes/05-combined-profiles/combined-profile-surface-conflict-ru.svg) represents a completed precise fit whose outer boundaries agree but whose inner boundary has a materially larger residual. This is neither a backend failure nor a successful match hidden behind one combined score. The UI highlights the conflicting surface, preserves all per-surface metrics and offers review of the inner contour, another reference or another placement. It creates no hypothesis automatically.

[combined-profile-placement-ambiguous-ru.svg](wireframes/05-combined-profiles/combined-profile-placement-ambiguous-ru.svg) represents two placement/reference fits whose score intervals overlap. Both alternatives expose outer and inner metrics, gap uncertainty and immutable fit identities. The system declares no winner. The researcher may preserve zero, one or several proposed alternatives, and creating one does not reject the other.

[combined-profile-fit-failed-ru.svg](wireframes/05-combined-profiles/combined-profile-fit-failed-ru.svg) represents a failed precise-fit attempt, for example divergence of inner-surface correspondence. Input profile revisions, selected placement, reference, candidate run and effective parameters remain available. Partial numerical output is not promoted to a fit result or `CombinedProfileHypothesis`. Retry creates a new attempt identity while preserving the failed attempt, error code, correlation id and diagnostics.

## Baseline B — main 3D workspace

The first Baseline B visual pair is [mesh-workspace-main-ru.svg](wireframes/06-mesh-3d/mesh-workspace-main-ru.svg) and [mesh-workspace-menu-map-ru.svg](wireframes/06-mesh-3d/mesh-workspace-menu-map-ru.svg). The main screen is a landing state rather than a geometry editor. After the owner correction on 2026-09-18, it explains the product sequence in four visible steps: add external meshes, analyse per-fragment geometry and alternative orientations, extract profile candidates with separate outer/inner boundaries and thickness, then compare them with the profile corpus to propose non-contacting placements. Physical assembly is a separate optional branch for parts that may directly contact and is not a prerequisite for profile extraction. One primary action starts file selection, while a separate continuation list resumes an analysis set, extracted 3D profile or pending mesh object. The active 3D viewport appears only after the user opens or imports concrete objects.

The landing state groups persisted navigation into 3D objects, assemblies, orientations, sections/profiles and operations. It explicitly distinguishes direct physical assembly in Baseline B from later placement of non-contacting parts in Reconstruction Workspace. The later object/assembly editor will expose path, format, units, size, mesh summary, fingerprint/availability and context-specific actions. Any viewport-only layout remains presentation state and creates no `Transform3D`, `FragmentAssembly` or `FragmentJoin`. Source OBJ/PLY/STL bytes remain external and immutable.

Background operations in Baseline B follow the shell rules above. The audit of 2026-12-15 checked each operation for inputs frozen at launch, an explicit terminal state for cancelled, failed and interrupted work, and a recovery that never attaches a late result to a changed parent:

| Operation | Fixed at launch | States with wireframes | Cancellation, interruption and recovery | Terminal link |
| --- | --- | --- | --- | --- |
| Mesh import, single and batch | file snapshot, paths, explicit units | batch review, completed, duplicate, invalid files, unavailable, verified relink, relink mismatch, unit conflict | Reviewed interactively; unsupported or corrupt files are excluded explicitly and the valid files continue | 3D objects with stable ids |
| Fragment analysis: base, wall, rim, weak curvature | mesh revision, feature result | supported, candidate, weak or ambiguous | No checkpointed job; a weak or ambiguous result stays an undetermined candidate until a hypothesis is created | orientation and axis candidates |
| Circle refinement | seed points, region, mesh revision | results with indistinguishable alternatives, invalid seed | An invalid seed produces no radius; a new selection starts again | orientation hypothesis after an explicit choice |
| Section-family extraction | mesh revision, orientation revision, plane set, tolerances, budget | setup, running, results, review, cancelled, failed, stale, interrupted | Cancelled at a cooperative checkpoint without a partial family; failed keeps inputs and diagnostic; interrupted ends without a result on reopening and is retried from scratch; a stale family stays read-only | section family and reviewed `ObservedProfile` candidates |
| Orientation sweep | mesh revision, feature result, common-frame revision, method versions, references, budget, parameter snapshot | setup, running, interrupted, stopped, failed, exhausted, results, decision | A checkpoint after every stage; resume as a new run under the same snapshot; a failed stage is retried from the checkpoint; the examined boundary is reported; rank never accepts | placement candidates created by an explicit decision |
| Profile-reference matching and fitting | target profile, references and intervals, surface policy | results, decision, created, fit failed | A failed fit keeps target, references and snapshot for retry; the decision keeps zero, one or several hypotheses | `ProfileMatchHypothesis` |
| Fragment placement | fragment revisions, common-frame revision, profile-match revisions, policy snapshot | setup, editor, alternatives, review, saved, thickness review | Interactive; decisions create immutable revisions; nothing is joined | accepted or rejected placement revision |
| Registration | source and moving revisions, correspondences | correspondences, coarse preview, refinement review, cancelled, failed, stale | Cancellation and non-convergence leave no transform; an interrupted attempt leaves no transform and is retried; a stale result is historical | candidate `Transform3D` |
| Physical join and nested assembly | join evidence, member revisions | review, decision, apply preview and confirmation, saved, cycle blocked, incompatible units, stale parent | Interactive; apply is atomic and reversible through history | confirmed `FragmentJoin`, assembly revision |
| Merged-mesh export | assembly revision, target pair, format capability | setup, preflight, review, replace confirmation, completed, failed, cancelled, target exists, ambiguous pair, format unavailable | Cancelled at a checkpoint with temporary outputs removed; an interrupted attempt leaves the destination files unwritten, its temporary files are removed on reopening and the export is retried | exported files; never ground truth |

The classic application menu remains stable. `Data` gains `Add 3D model`, batch add, source verification and controlled unavailable import/export commands. Camera, projection, mesh display and layer visibility belong to `View` and cannot mutate domain geometry. Move, rotate, point/region correspondence, registration and section-plane commands remain local to the selected object and active workspace mode rather than turning `Tools` into a second geometry menu. Undo/redo is scoped to an open assembly, orientation or section-definition draft.

[mesh-import-review-ru.svg](wireframes/06-mesh-3d/mesh-import-review-ru.svg) is the normal batch-import review state, grounded in the three supplied Tvorogovo B120 examples: two binary PLY fragments with vertex colours and one binary STL fragment without colour. Each file remains a separate prospective mesh object with its own name, source identity, fingerprint, format, geometry summary and preview. The screen does not infer an assembly merely because the files were selected together or share a filename prefix.

PLY and STL do not provide a reliable physical-unit declaration in these examples. The importer therefore presents raw geometry first and requires explicit unit confirmation before commit. A group unit assignment is convenient but remains visible on every selected file; it is not inferred from plausible dimensions. Previewing, renaming and assigning units create no project entities. Confirmation creates three external mesh references, preserves PLY vertex colour, assigns only a presentation colour to colourless STL when requested, and leaves source coordinates and orientation unchanged.

[mesh-import-completed-ru.svg](wireframes/06-mesh-3d/mesh-import-completed-ru.svg) is the successful commit state. It assigns stable ids to three independent mesh objects, shows the real preview and key geometry summary for each, and confirms source availability and common user-confirmed units. Shared selection and filename context do not create an assembly or a join. The user may open one object, open the object overview, or explicitly begin a new assembly draft. Beginning that draft still confirms no physical contact; join decisions belong to the later assembly-review flow.

[mesh-import-duplicate-ru.svg](wireframes/06-mesh-3d/mesh-import-duplicate-ru.svg) detects an exact already-registered source before commit by content fingerprint and source identity rather than filename similarity. It routes to the existing mesh object or excludes the row while allowing other new files to proceed. The import service must not create a second `MeshObject`, copy source bytes, rename the existing object or infer an assembly merely to preserve the batch shape.

[mesh-import-invalid-files-ru.svg](wireframes/06-mesh-3d/mesh-import-invalid-files-ru.svg) separates unsupported format from structurally truncated or corrupt content. Each file receives its own stable reason and diagnostic id. Invalid rows create no source identity, decoded cache, preview or project object, while valid rows remain available after explicit exclusion of failures. Decoder exception text belongs in technical diagnostics and is not the primary message.

[mesh-import-unit-conflict-ru.svg](wireframes/06-mesh-3d/mesh-import-unit-conflict-ru.svg) blocks commit when a group unit assignment conflicts with a file-level choice. It shows the physical bounds implied by each interpretation but does not infer correctness from apparent object size. The explicit per-file decision records user provenance without rewriting source coordinates; unresolved units remain allowed as an inspection state but block physical calculations.

[mesh-source-unavailable-ru.svg](wireframes/06-mesh-3d/mesh-source-unavailable-ru.svg) applies one consistent missing-source state to navigator, viewport and inspector. Persisted identity, fingerprint, units, transforms, annotations, manual history and derived results remain inspectable, while source-mesh rendering and new geometry-dependent operations are blocked. The viewer must not expose stale decoded geometry as if the source were available; check and relink are explicit project-service actions.

[mesh-source-relink-succeeded-ru.svg](wireframes/06-mesh-3d/mesh-source-relink-succeeded-ru.svg) confirms a relink only after the proposed file matches the recorded content hash, size, format and structural checks. Commit changes the active external path and appends an audit event while preserving the previous path. It does not create a new mesh object, regenerate geometry or revise transforms and derived results.

[mesh-source-relink-mismatch-ru.svg](wireframes/06-mesh-3d/mesh-source-relink-mismatch-ru.svg) blocks relink when the proposed content differs. Expected and observed hashes, sizes and geometry summaries remain visible, the existing object stays unavailable, and its dependencies remain attached to the expected source identity. The observed file may be selected away or registered as a new independent source; no transform, profile or hypothesis is transferred automatically.

[mesh-registration-correspondences-ru.svg](wireframes/06-mesh-3d/mesh-registration-correspondences-ru.svg) starts the optional direct-contact registration branch with explicit fixed and moving mesh revisions. Numbered point pairs store both picked coordinates, precision and ordering; region pairs remain distinct typed evidence. At least three distinct non-collinear point pairs are required for the baseline rigid seed. Synchronized cameras, isolation and viewport navigation are presentation state. Confirmation creates an immutable `RegistrationSeed`, not a registration result, assembly transform or `FragmentJoin`.

[mesh-registration-coarse-preview-ru.svg](wireframes/06-mesh-3d/mesh-registration-coarse-preview-ru.svg) solves a rigid, scale-preserving transform from the exact seed and exposes per-pair residuals, summary distance, numerical translation/rotation, frames and method version before persistence. Saving creates a candidate registration result with seed lineage and leaves the assembly and participants unchanged. The optional region pair is evidence unless the selected versioned method explicitly declares it as an input.

[mesh-registration-refinement-review-ru.svg](wireframes/06-mesh-3d/mesh-registration-refinement-review-ru.svg) runs refinement from the immutable coarse result rather than from mutable viewport state. It compares coarse and refined metrics, limits residual colouring to the declared overlap/evaluation region and records convergence, threshold, iterations, sampling support, backend/version and exact parents. A converged registration can be persisted as a candidate transform but cannot confirm contact, create a `FragmentJoin` or update an assembly revision; those require a separate researcher decision.

[mesh-registration-failed-ru.svg](wireframes/06-mesh-3d/mesh-registration-failed-ru.svg) is the terminal non-convergence state. The failure exposes a stable diagnostic, attempted parameters, completed iteration count and retained exact coarse parent. Any partial refinement transform is discarded; retry creates a new attempt and no refined result, assembly revision or `FragmentJoin` exists.

[mesh-registration-cancelled-ru.svg](wireframes/06-mesh-3d/mesh-registration-cancelled-ru.svg) acknowledges cancellation only after a safe backend checkpoint. Partial refinement data is removed while the immutable seed, coarse result and reproducible parameters remain inspectable. A late completion event from the cancelled attempt must be ignored, and restarting creates a separately identified attempt.

[mesh-registration-stale-ru.svg](wireframes/06-mesh-3d/mesh-registration-stale-ru.svg) distinguishes historical validity from current applicability. A result calculated from an earlier correspondence seed remains available with its original transform, residuals, method version and parents, but becomes stale when the current correspondence revision changes. The desktop cannot silently transfer that transform or its metrics; the user may inspect the historical result or run a new registration from the current seed.

[mesh-fragment-join-review-ru.svg](wireframes/06-mesh-3d/mesh-fragment-join-review-ru.svg) opens the separate physical-contact review for one exact registration result and exact participant revisions. It visualises near-contact area, gap, penetration, uncertainty and the original typed point/region evidence without treating any algorithmic value as a domain status. View controls and layer visibility remain presentation state. Leaving the screen creates no `FragmentJoin`, assembly revision or merged geometry.

[mesh-fragment-join-decision-ru.svg](wireframes/06-mesh-3d/mesh-fragment-join-decision-ru.svg) is the explicit researcher boundary. Candidate, probable, confirmed and rejected are distinct choices; researcher confidence and rationale are recorded separately from algorithmic metrics. Saving creates a new immutable `FragmentJoin` revision for the frozen participants, registration result and evidence. It never rewrites a prior decision, mutates a source mesh or silently applies the proposed transform to an assembly.

[mesh-fragment-join-saved-ru.svg](wireframes/06-mesh-3d/mesh-fragment-join-saved-ru.svg) confirms the stable join revision, status, exact parents, proposed transform, evidence, method/version, uncertainty and manual-history reference. Retrying an ambiguous save must return the same revision rather than duplicate it. Applying the proposed transform remains a separate preview-and-confirm command that creates a new assembly revision; merged geometry remains a separate derivative operation.

[mesh-assembly-join-apply-preview-ru.svg](wireframes/06-mesh-3d/mesh-assembly-join-apply-preview-ru.svg) starts that separate command from one exact current assembly revision and one exact confirmed join revision. It compares the current and proposed member transform, exposes the numerical delta and validates participant identity, frames, units, staleness, affected manual edits and conflicts with other confirmed joins. The preview mutates nothing and cannot overwrite its assembly parent.

[mesh-assembly-join-apply-confirm-ru.svg](wireframes/06-mesh-3d/mesh-assembly-join-apply-confirm-ru.svg) is the persistence boundary. It presents the exact member-transform replacement, join reference, predecessor and manual-history note before one atomic command creates the successor assembly revision. The join is referenced rather than copied; unaffected member transforms, source meshes, prior revisions and derived results remain unchanged.

[mesh-assembly-revision-saved-ru.svg](wireframes/06-mesh-3d/mesh-assembly-revision-saved-ru.svg) confirms the stable successor id and its complete snapshot: exact members, per-member transforms, included join revisions, predecessor and provenance. Retrying the same ambiguous command is idempotent. No merged mesh, whole-form placement or reconstruction is implied; a merged export remains a separate derived operation.

[mesh-assembly-history-ru.svg](wireframes/06-mesh-3d/mesh-assembly-history-ru.svg) presents the immutable revision chain as complete snapshots rather than a mutable activity log. Each row identifies its predecessor, timestamp, operation, affected members/joins and manual-history reference. Selecting two revisions only prepares a read-only comparison; it never changes which revision is current.

[mesh-assembly-revision-compare-ru.svg](wireframes/06-mesh-3d/mesh-assembly-revision-compare-ru.svg) compares two exact snapshots with linked cameras, projection, scale and layers. Visual differences are backed by a typed structural diff that lists added or removed members, changed member transforms, join-revision changes and nested-assembly changes. The screen has no winner or accept action and cannot mutate either side.

[mesh-assembly-revision-detail-ru.svg](wireframes/06-mesh-3d/mesh-assembly-revision-detail-ru.svg) opens any historical snapshot read-only with exact member revisions, transforms in the assembly frame, join revisions, predecessor, provenance, manual history and integrity/availability state. Opening an old revision does not make it current. Restoring an old arrangement, if later supported, must create a new successor from the current revision rather than overwrite or splice the chain.

[mesh-nested-assembly-select-ru.svg](wireframes/06-mesh-3d/mesh-nested-assembly-select-ru.svg) adds a nested assembly by exact child revision, never by a floating latest-revision reference. The selector validates identity, units, coordinate-frame availability and the complete ancestor/descendant graph before placement. The parent itself and any candidate that would create a direct or indirect cycle remain visible but disabled with a stable reason.

[mesh-nested-assembly-place-ru.svg](wireframes/06-mesh-3d/mesh-nested-assembly-place-ru.svg) treats the selected child revision as one rigid member in the parent frame. Move, rotate, pivot and numerical controls edit only the parent-to-child transform; internal child members, transforms and joins are locked. Validation includes transform direction, rigid scale, source availability, cycle freedom and parent-scene conflicts before a new parent revision can be saved.

[mesh-nested-assembly-saved-ru.svg](wireframes/06-mesh-3d/mesh-nested-assembly-saved-ru.svg) confirms one atomic successor of the parent with an exact child-revision reference and one parent-to-child transform. The child snapshot, both predecessor chains and all source meshes remain unchanged. A later child revision cannot propagate silently; updating the reference requires an explicit preview and another parent revision. No geometry is flattened or merged by nesting.

[mesh-nested-assembly-cycle-blocked-ru.svg](wireframes/06-mesh-3d/mesh-nested-assembly-cycle-blocked-ru.svg) is the terminal graph-validation state for a direct or indirect cycle. It exposes the complete identity path that returns to the proposed parent and a stable diagnostic category. Placement and persistence remain disabled; the service never breaks an existing edge, substitutes another revision or edits either assembly to manufacture a valid graph.

[mesh-nested-assembly-parent-stale-ru.svg](wireframes/06-mesh-3d/mesh-nested-assembly-parent-stale-ru.svg) handles optimistic-concurrency failure when the placement draft was created from an assembly revision that is no longer current. The exact child revision and temporary numerical draft may remain inspectable, but they cannot be silently rebased or merged. The user compares the old and new parent snapshots, recreates the draft from the current revision and explicitly reapplies any useful values.

[mesh-nested-assembly-incompatible-ru.svg](wireframes/06-mesh-3d/mesh-nested-assembly-incompatible-ru.svg) blocks placement when physical units or the required child coordinate frame are absent or incompatible. Geometry dimensions are not used to guess units, and the nesting workflow cannot create an ad-hoc frame. Corrective work creates a versioned child revision first; the incompatible historical revision remains unchanged.

[mesh-assembly-merged-export-setup-ru.svg](wireframes/06-mesh-3d/mesh-assembly-merged-export-setup-ru.svg) starts an explicit derived export from one exact assembly revision. The baseline method recursively resolves exact nested revisions, composes every parent-to-child transform into the root assembly frame and concatenates transformed source triangles without welding, remeshing, hole filling, overlap removal or source mutation. The request freezes format, coordinate frame, units, destination, overwrite policy, numeric precision, colour/group policy and a provenance-sidecar destination.

[mesh-assembly-merged-export-review-ru.svg](wireframes/06-mesh-3d/mesh-assembly-merged-export-review-ru.svg) presents transient calculated geometry before external publication. It verifies leaf-source count, transform finiteness/direction, face-origin ranges, normals, topology diagnostics and destination availability. Historical open boundaries and degenerate triangles remain visible warnings rather than being repaired silently. Leaving or changing settings discards the transient result and creates no file or project entity.

[mesh-assembly-merged-export-completed-ru.svg](wireframes/06-mesh-3d/mesh-assembly-merged-export-completed-ru.svg) confirms atomic publication of the mesh and its versioned provenance map as one consistent result. The attempt records exact assembly/nested/source parents, method/version, parameters, destination paths, byte sizes and cryptographic hashes. A partial pair is never success; temporary files are removed after failure or confirmed cancellation. Exported bytes do not become authoritative source geometry or a new project mesh automatically.

[mesh-assembly-merged-export-cancelled-ru.svg](wireframes/06-mesh-3d/mesh-assembly-merged-export-cancelled-ru.svg) is a terminal, auditable cancellation state. Cancellation is acknowledged at a cooperative checkpoint, both temporary outputs are removed and neither destination is published. The attempt retains its frozen request, exact inputs, progress checkpoint and cancellation time; a late backend completion cannot publish into that attempt. Repeating the work creates a new attempt rather than reopening the cancelled one.

[mesh-assembly-merged-export-failed-ru.svg](wireframes/06-mesh-3d/mesh-assembly-merged-export-failed-ru.svg) handles a failed two-file publication such as a full destination disk. It exposes a stable diagnostic and safe recovery actions while keeping raw operating-system details secondary. Temporary outputs are cleaned up, existing destination files remain unchanged and a partial mesh/map pair is never reported as success. Retrying after the user changes the destination or frees space creates a new attempt linked to the failed one.

[mesh-assembly-merged-export-target-exists-ru.svg](wireframes/06-mesh-3d/mesh-assembly-merged-export-target-exists-ru.svg) is a preflight conflict shown before any export attempt or transient file is created. The safe default assigns one common suffix to both output names. Explicit replacement requires a separate confirmation of the exact pair and applies one overwrite policy atomically; the user cannot replace only the mesh or only its provenance map. Existing files are not treated as a verified Reconstellate pair merely because their names match.

[mesh-assembly-merged-export-replace-confirm-ru.svg](wireframes/06-mesh-3d/mesh-assembly-merged-export-replace-confirm-ru.svg) is the destructive external-file boundary for an explicit pair replacement. It identifies both exact existing paths and metadata, both proposed outputs and the single replacement policy. Confirmation creates a new frozen request; it never edits an earlier attempt. The publisher stages and verifies both new files, preserves the old pair until the new pair is verified, and rolls back both paths on any incomplete commit. If the destination cannot support that guarantee, replacement remains unavailable.

[mesh-assembly-merged-export-ambiguous-ru.svg](wireframes/06-mesh-3d/mesh-assembly-merged-export-ambiguous-ru.svg) handles a lost acknowledgement after destination names may already have been published. The attempt remains neither success nor failure and blocks blind retry to the same pair. Read-only reconciliation hashes both files, validates the versioned sidecar, its attempt identity and embedded mesh hash, and compares them with the frozen request. A complete match finalises the original attempt; mismatch or temporary unavailability records evidence without deleting, replacing or adopting unknown external files.

[mesh-assembly-merged-export-format-unavailable-ru.svg](wireframes/06-mesh-3d/mesh-assembly-merged-export-format-unavailable-ru.svg) reports a missing format capability before an attempt, transient geometry or file is created. It exposes supported alternatives and their material limitations without silently substituting one. External component installation is an explicit trusted workflow with source and licence review, never a side effect of pressing Export. Format adapters define external encoding capabilities only and cannot change the assembly domain model or provenance contract.

[mesh-object-view-ru.svg](wireframes/06-mesh-3d/mesh-object-view-ru.svg) defines the normal single-object viewer. Surface rendering and colour are independent presentation dimensions. Surface rendering offers `Solid`, `Solid with edges`, `Wireframe`, and `Points`; `Solid` is the default inspection mode and must not expose polygon edges. Colour offers preserved source colour where present, a user-assigned per-object display colour, and a neutral material. A colourless STL may receive an assigned display colour, while an object with PLY vertex colour may temporarily hide it without discarding it.

Viewer colour, material, lighting, edge visibility, and point visibility are presentation state only. They must not rewrite external source bytes, mutate mesh geometry, create a `Transform3D`, change assembly membership, or affect registration, section extraction, matching, or scientific results. The Inspector always identifies whether the visible colour is source, assigned, or neutral; source colour remains recoverable after switching modes.

[mesh-assembly-draft-create-ru.svg](wireframes/06-mesh-3d/mesh-assembly-draft-create-ru.svg) is the explicit transition from an inspection selection to a persisted physical-assembly draft. It lists every selected member with stable identity, source status, units and display treatment, and requires one reference member whose coordinate frame becomes the initial assembly frame. Choosing a reference member is a coordinate decision, not evidence of contact, correctness or vessel identity.

The normal new-draft path starts every member with an identity transform and performs no automatic registration. An optional side-by-side overview is viewport-only and cannot be persisted as member transforms. Creation records revision 1 with the exact member identities and initial transforms, zero joins and zero contact decisions, then opens manual alignment. Existing compatible saved transforms may be chosen explicitly; they are never silently reused.

[mesh-assembly-manual-align-ru.svg](wireframes/06-mesh-3d/mesh-assembly-manual-align-ru.svg) is the active manual-alignment workspace. The canvas shows every member in a common assembly frame, while the Navigator identifies the locked reference member, current selection, visibility and unsaved state. Move, rotate and pivot tools operate only on the selected member. The same transform can be edited numerically in assembly or local coordinates, with explicit length and angular units, snapping and a selectable pivot.

Every completed gesture or applied numeric edit adds an undoable session-history entry. Saving does not overwrite the prior assembly: it creates the next immutable revision with the exact per-member transforms and manual-method provenance. A manual transform alone creates neither a registration candidate nor a `FragmentJoin`; contact review remains a later explicit step.

These two assembly screens remain valid for the optional direct-contact branch, but they are no longer the next mandatory screens after mesh import. The next visual design increment is per-fragment geometry/orientation analysis followed by section-family review.

[mesh-fragment-analysis-base-ru.svg](wireframes/06-mesh-3d/mesh-fragment-analysis-base-ru.svg) is the first corrected per-fragment analysis screen, grounded in the supplied colourless STL base fragment. It separates detected generic regions from domain interpretation: planar, curved, boundary and fracture regions are backend evidence, while `base/lower part`, `wall`, `rim` and `unknown` remain pottery-domain candidates. The selected base-plane candidate still has two possible normal directions and more than one axis/centre alternative; no orientation is accepted automatically.

The screen exposes manual plane, axis and three-point-circle seeds. A three-point circle is explicitly labelled as an initial constraint only; recomputation refines it over the selected curved region and section family. Profile extraction remains blocked until the researcher reviews the plane side and an axis alternative, because the imported STL pose and a flat plane alone are insufficient evidence for a meaningful meridional section.

[mesh-base-concentric-evidence-ru.svg](wireframes/06-mesh-3d/mesh-base-concentric-evidence-ru.svg) continues base analysis in a view along the base-plane normal. Concentric circle candidates are evidence for the centre and axis: each keeps its own radius, angular support, supporting slices, residual and uncertainty, and circles that agree within the declared tolerance jointly support one centre candidate with its stated uncertainty. Radial section lines are preliminary previews only. Nothing is accepted from this screen — the researcher still verifies the normal direction and one axis alternative, and a manual three-point circle remains a seed for robust refinement.

[mesh-base-flat-ambiguous-ru.svg](wireframes/06-mesh-3d/mesh-base-flat-ambiguous-ru.svg) keeps a flat base ambiguous when the fragment carries no circles, arcs, ridges or steps beyond the plane itself. The plane and the chosen normal direction are stored, while the centre, the axis position and radial sections are reported as undetermined, with the spread of possible centres shown instead of a guessed axis. This is a valid terminal analysis result, not a method failure: the researcher may change the region, add manual support or persist the ambiguity, but no orientation hypothesis, section definition or observed profile is created, and neither fragment extents nor the import pose supply the missing axis.

[mesh-fragment-analysis-wall-ru.svg](wireframes/06-mesh-3d/mesh-fragment-analysis-wall-ru.svg) is the corresponding curved-wall state. Generic evidence comprises selected surface regions, local normals, curvature estimates, fracture masks and several axis candidates. The pottery-domain label `wall` does not change the backend contract. Candidates remain simultaneously inspectable when their difference is below the declared distinguishability threshold; the import pose is never promoted to an orientation. Meridional extraction remains unavailable until an axis and inner/outer side are explicitly reviewed.

[mesh-fragment-analysis-rim-ru.svg](wireframes/06-mesh-3d/mesh-fragment-analysis-rim-ru.svg) separates the material rim boundary from fracture edges and preserves outer and inner boundary evidence independently. Circle candidates expose angular support, sampled boundary points, supporting slices, uncertainty and excluded damaged intervals. A short arc may support several nearby centres and axes, so the highest-ranked fit is not accepted automatically and the domain interpretation `rim` remains a hypothesis.

[mesh-fragment-analysis-weak-curvature-ru.svg](wireframes/06-mesh-3d/mesh-fragment-analysis-weak-curvature-ru.svg) defines insufficient curvature as a valid terminal analysis result rather than an algorithmic failure. Several nearly equivalent axis or near-planar explanations are retained with wide radius uncertainty. The user may refine the region, add manual evidence or persist the ambiguity, but cannot create a meaningful `SectionDefinition` or `ObservedProfile` from the source/import coordinate pose.

[mesh-three-point-circle-seed-ru.svg](wireframes/06-mesh-3d/mesh-three-point-circle-seed-ru.svg) uses shared point-picking semantics to store three ordered points in one exact source frame. Preflight rejects duplicate or near-collinear points and reports short angular span and conditioning without presenting a false precise radius. A valid seed starts a separately identified robust refinement over many boundary/surface samples and several slices. The seed itself creates no accepted circle, axis, orientation or profile, and refinement may return several alternatives.

[mesh-circle-refinement-results-ru.svg](wireframes/06-mesh-3d/mesh-circle-refinement-results-ru.svg) reviews all alternatives returned by one exact robust-refinement attempt. Each candidate retains the same source, manual seed, selected boundary, slice family, included/excluded samples, method/version, residuals and uncertainty. Ranking is evidence rather than a decision: candidates below the distinguishability threshold remain coequal, reviewing one does not delete another, and no axis or orientation is accepted from the result list alone.

[mesh-three-point-circle-invalid-ru.svg](wireframes/06-mesh-3d/mesh-three-point-circle-invalid-ru.svg) blocks duplicate, nearly collinear or inadequately separated picks before persistence or computation. It exposes a stable diagnostic and conditioning measures, but deliberately omits an unstable radius. Correction edits only the ephemeral picking draft; no seed, attempt, circle, axis or orientation exists until validation succeeds.

[mesh-orientation-compare-wall-ru.svg](wireframes/06-mesh-3d/mesh-orientation-compare-wall-ru.svg) compares wall-axis candidates with linked camera, scale and presentation layers while preserving their independent origins, transforms and uncertainty. Preliminary zero-angle sections are fast evidence previews, not accepted profiles or full section-family scores. Selecting one candidate creates a working `OrientationHypothesis` for the next operation without rejecting or mutating the other candidate.

[mesh-orientation-search-setup-ru.svg](wireframes/06-mesh-3d/mesh-orientation-search-setup-ru.svg) configures the resource-bounded sweep over orientation × axis × section family × profile approximation × reference interval. The space is shown per dimension with the estimated combination count before pruning, followed by the candidate, time and memory budget and the checkpoint policy. Pruning rules are declared up front: a variant is pruned only with a recorded reason, and variants within uncertainty of the cutoff are kept together. Launch freezes one deterministic parameter snapshot with the exact mesh revision, feature result, common-frame revision, method versions and selected references; cancelling, resuming and retrying all refer to that snapshot, and ranking never becomes acceptance.

[mesh-orientation-search-running-ru.svg](wireframes/06-mesh-3d/mesh-orientation-search-running-ru.svg) is the non-blocking run of the sweep. Progress follows the six stages — fragment features, orientation and axis candidates, section families, profile approximations, reference intervals and placement candidates — with per-stage evaluated, kept and pruned counts and the recorded pruning reasons. The last safe checkpoint, elapsed time, candidate count and memory are visible against the budget. Cancellation takes effect at the next stage boundary: the stopped run keeps its completed stages with every kept or pruned candidate and the recorded pruning reasons, and a new run resumed from it continues with the same parameter snapshot. Exhausting a budget ends the run under that snapshot: the time budget is checked only at stage boundaries, and a larger limit requires a new sweep with a new snapshot. While a run is in progress neither a ranking nor a placement exists: ranks are built once when the run ends, and placement candidates only after the last stage.

[mesh-orientation-search-interrupted-ru.svg](wireframes/06-mesh-3d/mesh-orientation-search-interrupted-ru.svg) is the sweep after the application was closed while a stage was running and the project was opened again later. A background run lives only in the application process: the stage in progress is lost and is never finished or published by itself, while the checkpoint written after the last completed stage keeps its stages, kept and pruned candidates, recorded pruning reasons and parameter snapshot. Before offering continuation the application compares the frozen parents — mesh revision, feature result, common-frame revision, method versions and selected references — with the project: when all are unchanged, a new run continues from the interrupted stage under the same snapshot and references the interrupted run; when any parent changed, continuation is unavailable and only a new sweep remains. Until continuation is started the run stays interrupted and nothing is recalculated. The shell close guard for a running sweep offers to stop at the next stage boundary before closing or to close immediately, names what an immediate close loses, and never leaves the job running without the window.

[mesh-orientation-search-stopped-ru.svg](wireframes/06-mesh-3d/mesh-orientation-search-stopped-ru.svg) is the sweep after its cancellation took effect at a stage boundary. The run keeps its completed stages, every candidate they produced — kept or pruned with its recorded reason — and the parameter snapshot as a checkpoint, with the elapsed time and the share of the candidate budget already spent; the next stage did not start, so no placement exists. The screen names the exact resume point: a new run continues from the next stage under the same parameter snapshot, context hypotheses and seeds, inherits the saved stages, counts the candidates and memory already spent against its budget and references the stopped run. Changing parameters or the budget is only possible as a new sweep with a new snapshot from the first stage. Budget exhaustion and stage failure are listed beside as the other outcomes that leave a usable checkpoint: a failed stage can be retried from the checkpoint under the same snapshot with its diagnostic preserved; after the time budget a new run continues under the same snapshot, whereas a larger candidate or memory limit needs a new sweep with a new snapshot.

[mesh-orientation-search-failed-ru.svg](wireframes/06-mesh-3d/mesh-orientation-search-failed-ru.svg) is the sweep whose stage failed. The failed stage did not complete: its candidates are neither saved nor published, the completed stages remain as a checkpoint, and the failed run stays in history with its inputs, snapshot and diagnostic. The error follows the common structure — plain title, affected run and stage, what remains safe, primary recovery and expandable technical details with a diagnostic code; raw exception text stays in the diagnostic. `Retry from stage` starts a new run from the checkpoint under the same snapshot and helps only when the failure was transient; a failure caused by the data needs a new sweep with other parameters. A provider that returns more candidates than the remaining budget is reported as a second failure category and cannot be removed by retrying.

[mesh-orientation-search-exhausted-ru.svg](wireframes/06-mesh-3d/mesh-orientation-search-exhausted-ru.svg) is the sweep that ended because a resource budget was exhausted. The screen draws the boundary of what was examined: the completed stages with their evaluated counts, the candidates not generated because the limit was reached, and the stages that never started. The time budget is checked only at stage boundaries, so a stage may overrun the remaining time. After the candidate or memory budget no continuation exists, because the budget belongs to the parameter snapshot: a larger limit needs a new sweep with a new snapshot from the first stage, which recalculates the completed stages. After the time budget a new run may continue under the same snapshot with a fresh time allowance. No conclusion is drawn beyond the examined boundary: placements that were never generated are reported as not examined, never as absent.

[mesh-orientation-search-results-ru.svg](wireframes/06-mesh-3d/mesh-orientation-search-results-ru.svg) is the completed sweep whose best placement candidates cannot be separated within their uncertainty. Every candidate is listed with its orientation and axis, section family, reference and interval, score and uncertainty; the selected one also shows its score components, and every candidate keeps the exact parent chain, method versions, parameter snapshot and the recorded pruning reasons of the rest. Candidates within the uncertainty of the best one are marked as one group: they are neither pruned nor ordered into a single winner. Opening, comparing or moving to a decision creates no placement and accepts nothing; keeping zero, one or several candidates is a separate explicit decision.

[mesh-orientation-search-decision-ru.svg](wireframes/06-mesh-3d/mesh-orientation-search-decision-ru.svg) is the explicit selection that follows a completed sweep. The researcher marks which placement alternatives become placement candidates; the rank neither preselects nor excludes anything, and selecting none is a recorded decision as well. Each selected alternative creates one `FragmentPlacement` candidate for the fragment in the frozen common-frame revision, with the run, node, parameter snapshot, orientation revision, section family, approximation and reference interval as exact parents, the node's method, residuals and uncertainty, and the policy snapshot; it then appears in the fragment's alternatives comparison and goes through placement review like any other candidate. Unselected alternatives stay in the run with their scores and pruning reasons and can be selected by a later decision. The selection itself accepts, joins and merges nothing.

[mesh-section-family-setup-wall-ru.svg](wireframes/06-mesh-3d/mesh-section-family-setup-wall-ru.svg) freezes the exact wall mesh and selected orientation revision before configuring meridional planes through its axis. Angular range, step, tolerances, gap policy, boundary policy and resource budget are explicit. Every result preserves raw intersection chains, outer and inner boundaries, thickness intervals, fracture/gap diagnostics and uncertainty. Calculation creates a reproducible attempt and reviewable family, never an automatically accepted `ObservedProfile`.

[mesh-section-family-running-wall-ru.svg](wireframes/06-mesh-3d/mesh-section-family-running-wall-ru.svg) is a non-blocking, resource-bounded extraction attempt. Progress is staged by persisted request, input validation, triangle intersections, chain construction, boundary/thickness analysis and final validation. Per-angle data remains temporary until the whole family passes validation. Cooperative cancellation is acknowledged only at a safe checkpoint, and a late result from a cancelled attempt cannot create a family or profile.

[mesh-section-family-results-wall-ru.svg](wireframes/06-mesh-3d/mesh-section-family-results-wall-ru.svg) preserves all successful, incomplete and damaged angle results rather than retaining only the longest curve. Each section exposes raw chains, outer and inner boundaries, thickness samples, open gaps, fracture intervals, coverage and uncertainty. Ranking is a navigation aid, not acceptance; opening one result starts an explicit review and creates no profile by itself.

[mesh-section-boundary-classification-ru.svg](wireframes/06-mesh-3d/mesh-section-boundary-classification-ru.svg) reviews outer/inner classification and material intervals against immutable raw intersection chains. Manual decisions can swap classifications, split intervals, mark fracture contamination or retain ambiguity, but cannot draw synthetic closure or modify source geometry. Thickness is absent wherever boundary pairing is unresolved. Saving creates a successor review-decision revision while the computed section remains unchanged.

[mesh-section-extraction-cancelled-ru.svg](wireframes/06-mesh-3d/mesh-section-extraction-cancelled-ru.svg) is the terminal cancellation state. It records exact inputs, method/version, parameters, initiator, time and last safe checkpoint, deletes all temporary per-angle data, and publishes no partial family or profile. Retry always creates a new attempt and parameter snapshot; the cancelled identifier cannot later persist a delayed backend result.

[mesh-section-extraction-failed-ru.svg](wireframes/06-mesh-3d/mesh-section-extraction-failed-ru.svg) is the terminal computation-failure state of one extraction attempt. The screen names the attempt, its exact mesh and orientation revisions, the angle and stage where the computational method stopped, a stable plain-language cause and a diagnostic code; raw exception text is available only under expandable technical details. Temporary per-angle data is deleted and no partial family, section or profile is published, while earlier families, the source mesh and the orientation remain unchanged. Retry always creates a new attempt with its own parameter snapshot, and the failed identifier cannot later persist a delayed backend result.

[mesh-section-family-stale-ru.svg](wireframes/06-mesh-3d/mesh-section-family-stale-ru.svg) distinguishes historical validity from current applicability after the orientation hypothesis receives a new revision. A family calculated for the earlier orientation revision remains readable with its original planes, boundaries, thickness, method version and exact parents, but carries the Stale result label and does not apply to the current revision. The desktop never re-projects sections or recomputes boundaries and thickness onto the new orientation, and a profile candidate for the current orientation cannot be created from stale sections. The user may inspect the historical results read-only or run a new family from the current revision. Any profile already derived from the earlier revision keeps its geometry and provenance, receives the same stale state and is never rewritten.

[mesh-section-invalid-ru.svg](wireframes/06-mesh-3d/mesh-section-invalid-ru.svg) reviews a section whose plane does not intersect the mesh at all. The screen names the family and angle, shows the recorded plane beside the fragment in a view along the orientation axis, and exposes the stable reason with zero chains, boundaries and thickness. The result stays part of the family with its plane and angle; the other sections and the family are unchanged. Manual classification is unavailable because there is nothing to classify, and candidate creation is disabled — neither the researcher nor the desktop can invent geometry where the plane misses the fragment.

[mesh-alignment-tools-ru.svg](wireframes/06-mesh-3d/mesh-alignment-tools-ru.svg) defines the reusable 3D alignment palette. It separates `camera only`, `object orientation`, and `coordinate frame` before offering point, line/axis, plane/normal, three-point circle, three-point plane, principal-axis/bounds and frame-to-frame sources. Targets are explicit world, local, assembly, reconstruction or selected reference axes/planes. Plane-to-plane alignment independently chooses the target plane, normal sign and origin policy.

Alignment commands follow one command registry: a command id has the same geometric semantics in fragment analysis, section definition, physical assembly, `FragmentPlacement` and registration seeding, and a workspace only enables or disables it. Camera commands change presentation state only: they never create a `Transform3D` or any other domain entity, stay outside domain undo/redo, and the status text names them as view changes. Geometry alignment always runs as preview, apply or cancel: the preview shows the numeric delta, the constraints, degeneracy and ambiguity diagnostics, method and parameters, the parent revision and the uncertainty, and only apply writes the context-specific output — a working orientation hypothesis, a section definition, a join, a placement candidate or a registration seed. Baseline alignment is rigid with scale `1.000`; similarity and non-uniform scale are not added implicitly and exist only as a separate versioned mode.

Every geometry-changing command opens a before/after preview and is cancellable. Acceptance creates the context-appropriate derived result — orientation hypothesis, undoable draft transform, placement candidate or registration seed — with the same generic command/provenance contract. Camera alignment remains presentation-only. No alignment command changes scale unless a separately versioned scale-capable mode is explicitly introduced; baseline rigid alignment keeps scale at `1.000`.

[mesh-orientation-compare-base-ru.svg](wireframes/06-mesh-3d/mesh-orientation-compare-base-ru.svg) compares the three base-fragment orientation candidates with synchronised camera and scale. Each card keeps the candidate plane, normal/height direction, axis and a preliminary radial section visible. The first two candidates intentionally share the same plane and geometry but reverse the height direction; the third demonstrates a weaker curvature-derived tilted axis. Preliminary section lines are evidence previews only and never become accepted profiles from this screen.

The comparison reports support and unresolved decisions without fabricating precise residuals before a section-family run. Choosing one candidate creates a working `OrientationHypothesis` for the next operation while preserving every alternative. The Inspector exposes unresolved inner/outer-side classification, centre/axis ambiguity and the future thickness calculation, and links back to the reusable alignment preview for manual refinement.

[mesh-section-family-setup-base-ru.svg](wireframes/06-mesh-3d/mesh-section-family-setup-base-ru.svg) configures and previews a radial `SectionFamilyDefinition` around the selected orientation axis. The setup fixes the exact mesh revision, orientation hypothesis, axis/origin, units, angular range and step, boundary layers and gap policy. Raw triangle-plane chains remain inspectable and are not silently bridged. The source mesh is never transformed or edited by extraction.

The preview presents every angular section as a reviewable result with outer and inner material boundaries, thickness samples, continuity/gap state, length, coverage and uncertainty. The longest section is only a candidate highlight. Fixing the family persists a reproducible derived result and proceeds to section review; it does not yet create or accept an `ObservedProfile`.

[mesh-section-family-review-ru.svg](wireframes/06-mesh-3d/mesh-section-family-review-ru.svg) continues with human review of all 13 angular results. Sections are assigned to an internally coherent group A, a visibly different group B, or an excluded-damaged set; separate groups are never silently averaged. The common-scale overlay keeps outer boundaries blue, inner boundaries orange and thickness samples neutral grey, while group identity is carried by solid versus dashed line style rather than changing boundary colours.

The selected 60-degree section demonstrates the per-section decisions: verify or swap outer/inner classification, edit material intervals, preserve a raw gap as open, move the section to another group, or exclude it. Fracture edges and chipped boundaries remain `SectionProfileEvidence` with the raw intersection chains and masks, but are not inserted into the longitudinal wall profile. Exclusion is a retained manual decision, not deletion of evidence.

The primary action creates two independent `ObservedProfile` candidates, P-01 from group A and P-02 from group B. Each retains exact source sections and intervals, automated assessments, manual decisions, outer and inner boundaries, thickness samples and uncertainty; rejected sections remain linked evidence. Neither candidate is accepted by this action, and the workflow does not force a single winner or combine the two shape groups.

[mesh-section-profile-candidate-created-ru.svg](wireframes/06-mesh-3d/mesh-section-profile-candidate-created-ru.svg) is the created-candidate state for one explicitly selected reviewed section. Converting an explicitly selected section creates one `ObservedProfile` candidate with separate `SectionProfileEvidence` and exact mesh, orientation, family, section and review-decision revisions. A section without any intersection is invalid and cannot become a profile. A degenerate section — one with open gaps, fracture contamination, branched intersections or ignored coplanar triangles — reaches conversion only through the explicit review with saved manual decisions, never directly from the result list. The candidate keeps outer and inner boundaries, included material intervals, thickness samples only over paired boundaries and the declared uncertainty. Excluded fracture intervals remain linked evidence and open gaps stay open: no synthetic closure, mirroring or complete silhouette is produced. Creation accepts nothing — the candidate is presented as an unaccepted Automatic candidate, matching and placement do not become available from it, and the source mesh, the family and the other sections are unchanged.

[mesh-section-profile-accept-confirm-ru.svg](wireframes/06-mesh-3d/mesh-section-profile-accept-confirm-ru.svg) is the explicit accept confirmation for a section-derived candidate. It names the candidate and its short id and collects the profile name, observed type, units, optional collection, tags and note, while the provenance block stays read-only: candidate version, mesh, orientation, family and section, review decision and a geometry summary including the open gap. A visible link opens the full provenance. Confirm is enabled only with the required fields; cancel creates nothing, and the dialog never edits the candidate, the section or the family.

[mesh-section-profile-accepted-ru.svg](wireframes/06-mesh-3d/mesh-section-profile-accepted-ru.svg) closes acceptance for a section-derived candidate through the same explicit accept confirmation as raster profiles, naming the candidate, profile name/designation, observed type, units and the section provenance instead of raster ROI and calibration. Confirm creates and selects a new Accepted profile with a stable id; the candidate, the family, the section and the source mesh remain unchanged, and a repeated save creates no duplicate. The accepted geometry stays a partial open chain with its open gap and is never mirrored or closed. The profile appears in the local library and may be selected as a matching target; neither acceptance nor opening the matching or placement entry screens creates a match hypothesis or a placement.

[mesh-section-profile-rejected-ru.svg](wireframes/06-mesh-3d/mesh-section-profile-rejected-ru.svg) is the reversible review outcome for a section-derived candidate. Rejection stores the decision with its time and an optional researcher comment; a reason is requested only where a configured later analysis requires it. The candidate keeps its geometry, intervals and manual decisions as evidence, leaves the default review queue and the library, cannot become a matching target, and changes neither the section, the family, nor accepted profiles. A repeated rejection changes nothing, and returning the candidate to review creates a new decision while the rejection history remains.

[mesh-section-profile-detail-ru.svg](wireframes/06-mesh-3d/mesh-section-profile-detail-ru.svg) is the library card of an accepted section-derived profile. It shows the accepted geometry in a common scale with its open gap and excluded fracture evidence, type, units, extent, collections and tags, and links every parent: candidate, mesh, orientation, family and section, and review decision. `Show evidence` opens the exact section in the 3D workspace at its exact revision read-only, and `Show source mesh` opens the unchanged source. Opening matching from the card starts its setup only; no match hypothesis or placement is created.

[mesh-section-profile-stale-ru.svg](wireframes/06-mesh-3d/mesh-section-profile-stale-ru.svg) shows an accepted section-derived profile after its parent orientation receives a new revision. The profile stays accepted and unchanged with its decision, evidence and exact parents, and carries the single Stale result label that the navigator, inspector, operations and review read from one state. Nothing is recalculated onto the new orientation, deleted or silently replaced. The provenance chain names the superseded orientation revision, the family, the section, the candidate and the acceptance, and contrasts it with the current revision, which has no family yet. The profile remains readable with its evidence and cannot be edited or matched against; a profile for the current orientation exists only through a new family, a new candidate, a new review decision and an explicit acceptance.

[mesh-profile-reference-matching-results-ru.svg](wireframes/06-mesh-3d/mesh-profile-reference-matching-results-ru.svg) shows the next matching state for an exact eligible revision of partial profile P-01; P-02 remains a separately selectable target and is never merged into the same request. The screen compares P-01 with several precise-fit alternatives over explicit intervals of complete reference profiles. A common-scale overlay keeps outer boundaries blue and inner boundaries orange while solid target curves and dashed reference curves preserve entity identity without changing the surface colour convention.

Each alternative exposes reference and target intervals, height direction, scale `1.000`, outer, inner and thickness residual channels, coverage and uncertainty. Thickness continuity and gradient are separate soft score components and do not encode universal monotonicity. Archaeological culture, chronology and geography remain separate soft context components; they can affect ranking but cannot hide the geometric evidence or confirm identity.

Opening, selecting or ranking a fit alternative writes no expert conclusion. The primary action proceeds to an explicit decision state where zero, one or several close alternatives may be preserved as `ProfileMatchHypothesis` entities. No `FragmentPlacement` is created on this screen; placement in the common vessel frame is a later workflow with its own review and provenance.

[mesh-profile-reference-match-decision-ru.svg](wireframes/06-mesh-3d/mesh-profile-reference-match-decision-ru.svg) is the explicit multi-alternative decision state for the 3D-derived partial profile. It keeps all three immutable fits visible and allows the researcher to select zero, one or several alternatives independently. Each selected alternative has its own optional researcher confidence and decision comment; neither value is copied from algorithmic score or shared implicitly between alternatives. Closing without a decision creates nothing, and creating one hypothesis never rejects another fit.

[mesh-profile-reference-match-created-ru.svg](wireframes/06-mesh-3d/mesh-profile-reference-match-created-ru.svg) confirms creation of two independent proposed `ProfileMatchHypothesis` entities for REF-0031 and REF-0008. Each receives a stable id and freezes the exact P-01 revision, fit alternative, reference interval, retrieval run, search-context snapshot, residual channels, backend/version, actor and timestamp. The third fit remains available without a hypothesis. Source profile geometry, reference geometry, archaeological context and ranking history are unchanged.

The success state offers comparison and provenance inspection plus an explicit entry point to a later placement workflow. Merely opening that workflow creates no placement. A future `FragmentPlacement` must choose one exact match hypothesis, the fragment orientation revision and a common vessel frame, and must remain distinct from `FragmentJoin`.

[mesh-fragment-placement-setup-ru.svg](wireframes/06-mesh-3d/mesh-fragment-placement-setup-ru.svg) is the explicit entry state for that placement workflow. It selects one exact `ProfileMatchHypothesis`, one source-fragment orientation revision and one versioned common vessel frame before any operation begins. The preview is read-only; opening the screen or changing these selections creates neither a placement nor a direct join. Scale remains `1.000`, source mesh coordinates remain unchanged, and height/radius constraints come from the frozen reference interval.

The setup exposes profile geometry, thickness continuity and thickness gradient as separate inspectable signals. The latter two remain soft signals rather than universal rules. Starting the operation freezes all input revisions and parameters and creates only an operation attempt plus placement candidates for later comparison. Persisting a `FragmentPlacement` requires a separate review state, and no step in this workflow creates a `FragmentJoin`.

[mesh-fragment-placement-editor-ru.svg](wireframes/06-mesh-3d/mesh-fragment-placement-editor-ru.svg) makes manual and automatic placement explicit. A researcher can select, translate, rotate, numerically adjust, reset and lock one fragment at a time. Automatic profile-guided placement creates several alternatives without overwriting the current manual draft. Full-surface 3D optimisation remains visibly unavailable until a production backend exists. Several fragments share one common frame, keep independent identities and transforms, and can be evaluated together for height order, overlap, profile residuals, thickness continuity and thickness gradient. Joint evaluation ranks alternatives but neither persists a winner nor creates a direct join.

[mesh-fragment-placement-alternatives-ru.svg](wireframes/06-mesh-3d/mesh-fragment-placement-alternatives-ru.svg) compares three immutable candidates for one selected fragment while holding the common-frame revision and every neighbouring placement fixed. The three cards use linked cameras, identical scale and identical visibility so a visual difference always comes from the candidate transform rather than presentation state. Each card keeps method, joint rank, uncertainty and constraint state visible; the comparison table exposes height-interval order, surface intersection, profile residual and thickness continuity separately.

The joint rank is decision support, not acceptance. Selecting or marking a candidate for review does not mutate its transform, reject another candidate or persist a placement decision. The primary action opens a separate review state for one exact candidate revision. A manual candidate and an automatic candidate remain comparable without pretending that the manual result has an algorithmic confidence, and no comparison action creates a FragmentJoin.

[mesh-fragment-placement-review-ru.svg](wireframes/06-mesh-3d/mesh-fragment-placement-review-ru.svg) is the explicit decision boundary for one exact placement candidate revision. It keeps the selected fragment, fixed neighbouring placements, common-frame revision, parent profile-match and orientation revisions, rigid transform, policy snapshot, residual channels and uncertainty visible before a decision. The algorithmic score remains read-only and is never relabelled as researcher confidence. Its thickness row shows the stored residual with its tolerance as a soft signal and opens the thickness review.

[mesh-fragment-placement-thickness-review-ru.svg](wireframes/06-mesh-3d/mesh-fragment-placement-thickness-review-ru.svg) inspects the thickness-continuity residual of one exact placement candidate revision. The thickness series of the fragment and of the reference are drawn against height on common axes over the placement interval, with the reference tolerance band, the per-measurement uncertainty and the point of largest deviation marked. The residual and tolerance are read from the stored placement residual and the score effect from the joint evaluation of the set when one exists; the presentation recomputes neither. Thickness continuity is a soft constraint: a satisfied residual lowers the placement's score in the joint evaluation by at most 0.25 in proportion to residual over tolerance, an unsatisfied one also adds a recorded violation reason, and neither blocks the candidate nor replaces the researcher's decision. No monotonicity of thickness is assumed, and continuity and gradient remain separate score components wherever thickness is fitted. `Show boundaries` opens the paired exterior and interior boundary revisions, `Open thickness series` the measurements with their provenance and uncertainty, and `Return to review` leaves the candidate unchanged.

The researcher may close without a decision, accept the placement or reject it. Accept and reject each create revision 2 of the same FragmentPlacement with accepted or rejected status and a manual-history reference; the candidate revision and all alternatives remain immutable. A comment is optional for acceptance and required by the UI for rejection. Returning to the editor creates a new candidate rather than mutating the reviewed one. Neither decision creates a FragmentJoin, assembly membership or merged mesh.

[mesh-fragment-placement-saved-ru.svg](wireframes/06-mesh-3d/mesh-fragment-placement-saved-ru.svg) closes the workflow after acceptance. It confirms the exact accepted FragmentPlacement revision, its superseded candidate revision, actor, timestamp, manual-history reference, rigid transform, score, uncertainty, method and every frozen parent. The accepted result remains a researcher-reviewed hypothesis in the common frame rather than ground truth.

Other candidate alternatives remain unchanged and available for later review; accepting candidate A does not reject B or C. The success state names the absent outputs explicitly: no FragmentJoin, assembly membership, merged mesh or ReconstructionHypothesis is created. Its primary continuation starts placement of another fragment, while opening provenance or history remains read-only.

### Editor tool-panel audit

Every screen with direct geometric manipulation exposes a local tool panel; read-only result, decision and provenance screens do not imitate editing controls. The same action name keeps the same geometric meaning across workspaces.

| Screen family | Local tools required | Persistence boundary |
| --- | --- | --- |
| Raster/profile evidence | Select, pan, zoom, ROI/scale segment/axis tool, keyboard nudge | Draft evidence only until explicit save |
| Profile point editor | Select/move point, add/delete point, undo/redo, numeric coordinates | New profile draft/revision; source candidate unchanged |
| 3D object viewer | Orbit/pan/zoom, view direction, fit view, surface/layer display | Presentation state only; no `Transform3D` |
| 3D analysis and section definition | Select region/plane/axis/section, alignment preview, recompute, fit view | New analysis/definition revision; source mesh unchanged |
| Section-family review | Boundary, interval and group tools, swap sides, exclude with retained evidence | Manual decision history; raw evidence retained |
| Assembly and combined-profile editors | Select part, translate/rotate, numeric delta, lock, undo/redo, nearest-valid preview | New immutable placement/member-transform alternative |
| Fragment-placement editor | Select fragment, translate/rotate, control points, lock, profile-guided alternatives, joint evaluation | New placement candidate/revision only after explicit review; never `FragmentJoin` |

The audited existing wireframes already carry local tool surfaces for calibration, profile axis, profile point editing, 3D viewing, geometry analysis, alignment, section-family setup, combined-profile placement and physical-assembly alignment. The section-family review now exposes its boundary/interval/group tools explicitly, and the new fragment-placement editor adds the previously missing manual/automatic and multi-fragment controls.

All active 3D canvases now share one viewport-navigation surface. Orbit, Pan, Zoom, standard view selection, fit-to-view and axes/grid visibility are camera or presentation commands only. The view selector contains front/back, left/right and top/bottom directions plus perspective/orthographic projection. Orientation comparison keeps cameras linked across cards; multi-fragment assembly and placement additionally expose isolation of the selected member without changing its persisted visibility or transform.

Geometry tools remain contextual. Analysis screens select regions, planes, axes and section definitions; assembly and placement screens additionally expose a transform gizmo, explicit assembly/local frame, pivot, snapping, locking and numeric rigid-transform fields. Scale is never presented as an ordinary manipulator in calibrated workflows. Vertex/edge/face editing, sculpting and source-mesh modification are deliberately absent: Reconstellate is an evidence and hypothesis editor, not a destructive polygon modeller.

The corrected human-first flow is:

```text
external OBJ/PLY/STL
  -> verify identity, availability and physical units
  -> analyse each fragment: planar regions, curvature, boundaries and surface normals
  -> preserve several base/rim/wall/unknown orientation and axis hypotheses
  -> define section families and extract outer/inner profile candidates plus thickness
  -> review and accept an ObservedProfile candidate
  -> approximate and match partial profile intervals against the reference corpus
  -> create one or more FragmentPlacement hypotheses in a common vessel frame
  -> optionally investigate direct physical neighbours in a separate assembly/join branch
```

`FragmentJoin` is reserved for direct physical contact. Non-contacting placement relative to a proposed whole form remains `FragmentPlacement` in Reconstruction Workspace. A registration result is a transform candidate, not confirmation of either relationship. Exporting a merged mesh is a separate derived operation and never replaces source fragment identities or per-member transforms.

The three-point circle interaction is only a manual seed for a curved patch. Final radius and axis candidates require robust refinement over many samples or several slices, and must expose conditioning, support and uncertainty. A wall fragment in its import pose cannot be sectioned as if that pose were meaningful. A base fragment first needs support/base-plane candidates; because a flat plane alone cannot identify a unique vessel axis, the UI preserves alternative centres/axes until boundary, wall, concentric or reference-profile evidence discriminates them.

Every 3D-derived profile retains separate outer and inner material boundaries and thickness samples. Matching and placement expose shape and thickness agreement separately. Thick-to-thin continuity helps distinguish whether a wall interval belongs nearer the base or the upper body, but it is a soft, inspectable component rather than a universal monotonic rule because bases, rims, necks and manufacturing transitions can thicken locally.

## Source Profile Workspace — workflow screen

### Normal-layout design target

This is the first specialised workflow-screen design after Application Home: the normal single-monitor source-opened state. It uses the shell contracts above and does not introduce a second navigation model. The workspace local header is intentionally small; Navigator owns project hierarchy, Inspector owns selected-entity properties, and Operations / Results owns asynchronous state.

The visual reference is [source-profile-normal.svg](wireframes/02-source-profile/source-profile-normal.svg). It is the visual artifact for the normal-layout wireframe; the following text remains its interaction and ownership contract.

```text
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ Project     Edit     View     Workspace     Tools     Help                                                  │
├──────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ [New] [Open] [Register source]  │  Workspace: Source Profile ▾  │  Panels ▾  │  Reveal in workspace       │
├──────────────────────┬────────────────────────────────────────────────────────────┬──────────────────────┤
│ PROJECT NAVIGATOR    │ SOURCE PROFILE                                              │ INSPECTOR            │
│ Search project…      │ Source evidence • publication-page-01.pdf  › Page 12         │ Profile ROI           │
│                      │ Available   •   2 profile ROIs   •   calibration valid       │ rim section · ROI-04  │
│ ▾ Sources            ├────────────────────────────────────────────────────────────┤ status: Calibrated   │
│   ▾ publication…     │  Source ─ Regions ─ Calibration ─ Axis ─ Digitisation ─       │                      │
│     ▾ Page 12        │  Review ─ Accepted profile                                    │ Identity & status     │
│       ◉ rim section  │       active       completed        ready                     │ Bounds                │
│       ○ base section ├────────────────────────────────────────────────────────────┤ Calibration           │
│       ╱ 50 mm bar    │ Page 12 of 24   [‹] [›]   125% ▾   Fit page   Layers (3)     │ Validation            │
│       ⌁ 50 mm /312px ├────────────────────────────────────────────────────────────┤ Dependencies          │
│       ✧ candidate-01 │                                                            │ Provenance summary    │
│ ▾ Profiles           │                                                            │                      │
│   ✓ rim-section-v1   │                      CANVAS VIEWPORT                         │ [Run digitisation]   │
│                      │       raster evidence + ROI / calibration / result layers    │ [Reveal on canvas]   │
│ Assemblies            │                                                            │                      │
│ Hypotheses            │                                                            │ Advanced details ▸    │
│ Library collections   │                                                            │                      │
│ Runs                  │                                                            │                      │
├──────────────────────┴────────────────────────────────────────────────────────────┴──────────────────────┤
│ Operations (0)   Results (1)   Warnings (0)   Logs   Reproducibility        collapsed; expand on request  │
├──────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ Project: Field notebook     Source: available     50 mm / 312 px     ROI-04     No jobs     Select tool   │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

The shown record names and counts are illustrative presentation data, never seed data created by the screen. Empty project replaces the centre with a Register source call to action; no project replaces all project-dependent areas with their no-project states.

### Component map

| Stable id | Purpose and minimum content | Presentation-state owner | Empty / loading / error | Normal-layout position and compact behaviour |
| --- | --- | --- | --- | --- |
| source-profile.header | Breadcrumb source → page → ROI/candidate/draft/profile; source availability; workflow/dirty/stale indicator; local Reveal action | source-profile controller | No source: workspace title and Register source path; loading: context skeleton; error: concise source/workspace recovery | Above strip; title/status truncate middle while preserving status icon/label |
| source-profile.workflow-strip | Source, Regions, Calibration, Axis, Digitisation, Review, Accepted profile with aggregate and active-ROI state | source-profile controller from service presentation data | Empty/not-started, blocked reason, warning state | Below header; horizontally scrolls only as final compact fallback; never becomes a modal wizard |
| source-profile.page-controls | Source/page label, page previous/next, page count, source selector entry, zoom/fit entry | source-profile controller | Disabled source controls with reason; page render loading/error | Above canvas; compact controls collapse into labelled overflow menu, current page remains visible |
| source-profile.canvas-tools | Select, Pan, Profile ROI, Scale ROI, Scale segment, Profile axis, Edit points | canvas controller | Tools disabled when no/failed raster with source recovery hint | Left canvas rail; compact becomes labelled toolbar/popup, active tool remains visible |
| source-profile.canvas-viewport | Raster evidence and non-destructive overlays; keyboard-focusable canvas | canvas controller | Empty source guidance, page loading, render error with retry/check action | Central and largest area; cannot be covered by automatic panels |
| source-profile.layer-controls | Visible-layer indicator, legend entry, raster/vector opacity and Solo active result | canvas controller | No layers: disabled explanatory control | Top-right canvas overlay/popup; Layers (n) indicator always remains visible |
| source-profile.review-results | Current result/review summary, candidate navigation, comparison entry, primary review action | source-profile controller | No candidates, queued/running job, candidate failure, unavailable evidence | Normal: contextual panel beneath/alongside Inspector action section; wide may show side-by-side; compact is workspace mode, not a separate entity view |

Canvas owns only view transform, tool mode, hover, overlay visibility, and temporary gesture state. It asks services for IDs and presentation models. Navigator supplies global source/entity navigation; Inspector supplies properties and commands for the active SelectionContext; Operations/Results supplies jobs, result history, errors, and reproducibility. The workspace must not reproduce those complete panels.

### Workflow strip

| Stage | Not started | Ready | Active | Completed | Warning | Blocked | Navigation / primary feedback |
| --- | --- | --- | --- | --- | --- | --- |
| Source | no source registered | source can be registered | selected source/page is opening | source/page evidence available | source changed | source missing/render failure | Opens source/page context; status explains Check/Relink/Retry |
| Regions | no profile ROI | available source page | ROI tool or selected ROI | one or more valid profile ROI | ROI stale/dependency notice | unavailable page or invalid ROI | Selects relevant ROI; shows Create profile ROI or Reveal ROI |
| Calibration | no calibration | scale ROI/segment ready | calibration editor selected | calibration valid and linked | too-short segment or pixel-only | invalid segment/unit or unavailable page | Opens calibration context; shows units-per-pixel after commit |
| Digitisation | not requested | active ROI request is valid | queued/running request | candidate or no-candidate terminal result | stale historical result | no valid ROI/calibration/backend/source | Opens readiness/operation result; Run digitisation is explicit |
| Review | no candidate | selectable candidate | candidate review active | reviewed candidate has a decision | ambiguous/stale candidate | source evidence unavailable for comparison | Opens review with candidate and parents visible |
| Accepted profile | no accepted derivative | eligible candidate/draft exists | accept form active | accepted profile exists | pixel-only/metadata caution | incomplete/invalid accept form | Opens accepted profile/library evidence context |

Each stage represents the active context and an aggregate badge for the current page, for example Regions 2/2 or Digitisation 1 running, 1 complete. It is not a wizard: any stage may be revisited, another ROI may become active, and result comparison remains available while dependencies are valid. Completed means an output exists for that stage; it never means a candidate is accepted.

Selecting a stage creates the appropriate SelectionContext and reveals the relevant area without changing domain data. It exposes only commands whose preconditions hold and gives immediate feedback through selected state, focused panel/canvas region, or a blocked-reason message.

### Classic top menu bar

The menu bar is always visible in normal and compact layouts. It is keyboard-operable through standard mnemonic navigation and shows disabled commands rather than removing relevant actions. Workspace-specific actions remain in the workspace, Inspector, canvas toolbar, or context menu; the global menu is not an alternative canvas toolbar.

| Menu | Ordered items | Behaviour |
| --- | --- | --- |
| Проект | Создать проект…; Открыть проект…; Недавние проекты ›; separator; Информация о проекте; Закрыть проект; Выход | Create/Open are always available. Close/Exit apply the dirty-draft and active-job guard. |
| Правка | Отменить; Повторить; separator; Копировать идентификатор | Undo/Redo are contributed only by an active editor session; otherwise visible and disabled with Нет активной сессии редактирования. |
| Данные | Импортировать лист профилей…; Оцифровать профили на листе…; Открыть библиотеку профилей; separator; Импортировать готовую геометрию…; Импортировать ground-truth JSON…; Добавить 3D-модель… | Supported still-image and selected-page PDF/CDR sheet import plus digitisation are available in Baseline A. Ready-geometry, ground-truth, and 3D imports remain unavailable until their service contracts are connected, with a specific reason. |
| Вид | Навигатор проекта; Инспектор; Операции и результаты; separator; Сбросить расположение панелей; separator; Масштаб и размещение ›; Слои › | Panel commands toggle persistent shell areas. Canvas commands delegate only when the active workspace declares capability. |
| Рабочая область | Главная; Оцифровка профилей; Библиотека профилей; separator; Работа с 3D-фрагментами; Сопоставление профилей; Реконструкция; Бенчмарки | Home and Source Profile are available; registry availability controls other entries. Unavailable entries explain status and create no entities. |
| Инструменты | Проверить выбранный источник; Диагностика | Source check requires source context; Diagnostics is local and safe. ROI/profile processing does not move here. |
| Справка | Руководство по интерфейсу; Сочетания клавиш; Диагностическая информация; separator; О программе Reconstellate | Help is available offline. Diagnostic details supplement, rather than replace, recovery guidance. |

**Menu-state rules.** A menu action receives a stable command id, label, shortcut where defined, target selection kinds, preconditions, side effect, confirmation rule, async behaviour, and standard error mapping from the command registry. Disabled actions have an explanatory tooltip and status-bar hint, for example Run canvas command: select an available source page. Context menus may omit actions that are wholly unrelated to their target. Menu actions and toolbar actions execute the same command, not parallel code paths.

### Global toolbar

The toolbar intentionally contains only New project, Open project, Register source, active workspace switcher, Panels menu, and Reveal in workspace. It has labelled icons/tooltips and mirrors menu commands. It never contains the full ROI, editing, review, or digitisation command set; those remain near the selected context.

### Normal-layout focus and overflow

Focus order is application menu → toolbar → Navigator search/tree → workspace header → workflow strip → page controls → canvas tools → canvas viewport → layer controls → Inspector sections/actions → Operations/Results tabs → status bar. A keyboard user can reach every primary action without pointer-only hover.

At 1200 by 800 logical pixels, Navigator is 260 px, Inspector 340 px, the bottom area is collapsed, and Canvas viewport takes the remaining central height and width. Long source paths truncate in the middle with full text in accessible tooltip/Inspector; status labels and primary action labels do not truncate. Page controls retain current page, source availability, and Layers indicator before secondary controls move to a More menu.

### Main-screen states covered by this design

| State | Header and canvas | Workflow / Inspector / operations | Primary action |
| --- | --- | --- | --- |
| No project | no-project shell; no canvas source | all project areas show neutral state | New project or Open project |
| Empty project | Source Profile header; source-empty canvas | Source not started; Inspector no selection | Register source |
| Source opened | full normal layout and available raster | Source complete; Regions ready; Inspector source/page/ROI | Create profile ROI or Select ROI |
| Multiple ROI | active ROI prominent, other ROIs subdued | aggregate badges; Inspector active ROI; result context stays parent-linked | Reveal/next ROI or calibrate/digitise |
| Digitisation running | canvas remains usable; no unexpected zoom | Digitisation active; Operations shows owner/progress/cancel | Inspect job or continue safely |
| Candidate review | candidate plus raster evidence/legend visible | Review active; result/review controls and provenance | Accept, Reject, Edit copy, or Run again |
| Accepted profile | evidence may remain visible; profile style distinct | Accepted profile complete; Inspector/profile library link | Open in library or Return to source |

### Main-screen acceptance boundary

This design completes the main-screen and classic-menu portion of Stage 3. It intentionally leaves compact/wide wireframes, canvas coordinate/rendering rules, ROI/calibration gesture specifications, candidate/review/editor detail, full Inspector matrices, and final state matrix for their dedicated tasks. No widget implementation is implied by this design artifact.
