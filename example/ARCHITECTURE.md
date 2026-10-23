# CommentRake architecture

*[Русская версия](ARCHITECTURE.ru.md)*

## Document status

The document defines the target architecture. The names of entities may still be refined before the first stable version, but the safety boundaries and the separation of layers must be preserved.

## Core principles

- one independent core and several interfaces;
- local work by default;
- deterministic and explainable analysis;
- no changes during a scan;
- every change goes through an approved `EditPlan`;
- protected and risky comments are separate kinds;
- a parse error does not lead to a dangerous fallback removal;
- history, archive and restore are part of the domain model;
- interfaces display shared data and do not duplicate the rules.

## Layers

```text
┌──────────────────────────────────────────────────────────────┐
│                          Interfaces                          │
│    graphical      terminal      command line      agents     │
└────────────────────────────┬─────────────────────────────────┘
                             │
┌────────────────────────────▼─────────────────────────────────┐
│                     Application layer                        │
│         scan, review, planning and history scenarios         │
└────────────────────────────┬─────────────────────────────────┘
                             │
┌────────────────────────────▼─────────────────────────────────┐
│                             Core                             │
│  files and comments │ rules │ decisions │ map │ plans        │
└───────────────┬───────────────────────────────┬──────────────┘
                │                               │
┌───────────────▼──────────────┐  ┌─────────────▼──────────────┐
│ Tree-sitter language adapters│  │ SQLite storage and files   │
└──────────────────────────────┘  └────────────────────────────┘
```

## Core

The core does not import PySide6, Textual, Rich or a web wrapper and does not return their types. It holds the domain models and the pure services that can be checked without starting an interface.

`ReviewDataset` is a separate scan-local review model: it keeps only the comments that came from a successful parser-backed parse, their findings, priority indicators and protection reasons. The pure services of the core narrow this set by scope, filters and a stable sort, run a safe fragment search and freeze the exact selection. Neither a filter, nor a finding, nor a search match creates a user decision or an `EditPlan`.

`EditPlan` is the immutable contract between review and the future Apply. It holds only relative paths, the originating `ScanId`, exact ranges, the expected UTF-8 text, the replacement and file fingerprints; it stores no absolute path and performs no I/O. The application layer builds the plan out of explicit decisions, and a separate read-only dry run safely resolves paths under the project root, checks the fingerprint and the ranges and returns the differences. Any stale or unreachable entry blocks the whole plan until a repeated scan.

`CleanupSession` and `ArchiveEntry` record an Apply separately from project snapshots. The session and the archive intent are stored locally before the first write; after that the files are replaced atomically, one at a time. There is no global transaction spanning SQLite and several files: after a failure the session stays `partially_applied` with exact facts. Restore accepts only archive entries whose file matches the recorded post-cleanup state completely; an external change becomes a conflict, not an automatic merge.

The base domain objects are immutable and use `dataclass(frozen=True, slots=True)` or an
equivalent implementation. They check their own invariants on creation and perform no file
I/O, parsing, data storage or interface work.

Preliminary groups of entities:

### Project and source files

- `ProjectId`;
- `ScanId`;
- `ProjectRoot`;
- `ScanPolicy`;
- `DiscoveryManifest`;
- `SourceFile`;
- `SourceKind`;
- `ParseStatus`;
- `TestClassification`;
- `FileFingerprint`.

`ProjectId`, `ScanId` and `DecisionId` are created as UUIDv4. Stable
`SourceFileId` and `ProjectNodeId` are computed as UUIDv5 from the project identifier and the
canonical name. Inside the core a project path is stored only as a relative POSIX path, with no
absolute paths, no `.`/`..` and no Windows separators; the conversion to an operating-system
path is done by the file-system adapter.

`SourceFile` stores separately the kind of file, the language and the profile, the test/application
classification, the parse state, the size, the SHA-256 of the source bytes and the text format
(encoding, BOM, line endings and the trailing newline). Only a successful parser-backed parse permits
a rule or an ordinary automated selection. A separate approved lexical profile of a known text format
may supply an exact range only for a direct manual decision by the user; it does not create a rule
finding, a bulk selection or a way around a failed parser-backed parse.

Between `DiscoveryManifest` and `SourceFile` there are the interface-independent stages
`SourceDetectionManifest` and `TestClassificationManifest`. The first gives every included
text file an explainable status
`supported`, `unsupported`, `ambiguous` or `unknown`, the ground of the match and its source.
Ambiguity keeps every variant and does not depend on registration order. The descriptor registry
owns names, extensions, compound suffixes, path patterns, safe shebangs and the flag telling whether
a parser-backed adapter is available; the language adapters themselves attach the grammar and the
comment queries to it later.

`TestClassificationManifest` records, for every language-detection result, the value
`application`, `test` or `unknown`, the ground, the rule and the source of the decision. An exact
local rule takes precedence over the shared team policy and the built-in conventions. A conflict
between equal rules does not depend on registration order: it stays `unknown` with limited
diagnostics. The classification does not read the text, does not change the discovery decision and
does not create a finding, a decision or an edit plan. Language adapters may later supply exact
parser-backed ranges of test context inside a file; that does not turn file classification into a
vague `mixed` value.

Only an unambiguous `supported`, together with the already computed classification, is handed to the
source loader. It re-checks the metadata
before and after the full read, computes the SHA-256 of the exact bytes and determines the text
format. A changed file, a read error and an unsupported encoding stay safe results without a
`SourceFile`. A successfully loaded file gets `ParseStatus.NOT_ATTEMPTED`; language detection is not
a successful parse and does not permit range edits.
The machine schema of the core has been raised to version 11: JSON of versions 1–10 stays readable,
and the old `ParseStatus.UNSUPPORTED` of version 1 is migrated safely to `NOT_ATTEMPTED`. Versions
4–10 added metric types, `ProjectMap`, history, plans and their safe enumerations; version 11
adds the pure types of the translation boundary. New data is always written in version 11.

Before language detection the walk builds a flat versioned `DiscoveryManifest`.
It holds the canonicalised root, ordered relative paths, the available
metadata of the entries, the source and the exact rule behind every exclusion, and structured
diagnostics, but it holds no text of the source
files, no fingerprints, no `SourceFile` and no map nodes. An invalid or unreachable root is
returned as an unsuccessful manifest; a local error on an entry keeps the available part of the
result as a partial manifest. Before language detection the scanner drops files larger than the
configurable limit (10 MiB by default) and reads at most the first 64 KiB for the
preliminary check: a known BOM is recognised before NUL bytes. If a file disappeared or
changed its size or modification time between the prefix read and the metadata re-check,
it stays in the manifest with a safe status and is not a candidate for the next stage.
The walk creates no
files in the opened project. An interface may receive only the progress counters of the walk and
request cancellation; a cancelled run returns a partial manifest and writes no files.
With `follow_gitignore` enabled, the root and the nested `.gitignore` files are applied through
`pathspec.GitIgnoreSpec`; for an exclusion the relative path of the rules file, the number of the
line that fired and the pattern itself are recorded. An invalid `.gitignore` line produces a local
diagnostic with the line number but does not abort the walk. Git global excludes and `.git/info/exclude` are deliberately left out of
version 1, so that a scan does not depend on the local Git configuration.
Explicit `include` and `exclude` use relative POSIX patterns; `include`
overrides Git and the soft exclusions, but not the hard boundaries, binary or too
large files. A discovered path matching both lists is a configuration
error, not an implicit choice of precedence.

### Comments and rules

- `CommentSpan`;
- `CommentKind`;
- `ProtectionReason`;
- `Finding`;
- `RuleId`;
- `RuleResult`;
- `Evidence`;
- `RiskLevel`;
- `ReviewPriority` and the indicators that explain it;
- `CommentFragmentMatch` with an exact range inside the comment.

### Review and editing

- `Decision`;
- `PlanId`;
- `PlannedEdit`;
- `EditPlan`;
- `ApplyResult`;
- `RestoreResult`.

### Project map

- `ProjectNode`;
- `ProjectMetrics`;
- `MetricKind`;
- `ProjectMapViewModel` or an equivalent independent state model.

### History

- `ScanSnapshot`;
- `FileSnapshot`;
- `CleanupSession` or `EditBatch`;
- `ArchiveEntry`;
- `HistoryRange`.

### Optional integrations

- `NaturalLanguageTag`;
- `TranslationTransport`;
- `TranslationProviderMetadata`;
- `TranslationRequest`;
- `TranslationResult`;
- `TranslationProvider`;
- `NoOpTranslationProvider`.

This is only a contract, with no provider and no user-facing feature. `TranslationRequest` carries
the identifier of one explicitly selected comment, its text alone, an optional source tag,
a mandatory target tag, the transport and explicit consent for `network`; paths, the file name, the
code around the comment, the finding, the Decision, the EditPlan, storage, endpoint and credentials
are not part of it. `TranslationResult` does not keep the original text. Without a separate decision
no network provider is connected; `NoOpTranslationProvider` performs no I/O. Translation does not
affect classification, rules, decisions, the EditPlan, history, storage or the logs.

## Comment coordinates and identity

`CommentSpan` stores:

- the relative path;
- the language;
- the kind;
- the byte range;
- lines and columns;
- the source text with the comment markers and the line structure; adjacent compatible single comments form one logical group;
- the number of source lines of the logical comment;
- the normalised text, for analysis only;
- the fingerprint of the source fragment;
- the surrounding context;
- the protection and its reason;
- the rule hits;
- the user's decision.

For an edit the authoritative data is the byte range, the expected source text and the file fingerprint. Line numbers are not enough.

`ByteRange` uses half-open bounds `[start, end)`. `SourcePoint` stores zero-based
row and byte column numbers in Tree-sitter form; user-facing numbering is
rendered by the matching interface adapter. `SourceRange` keeps both coordinate
forms together and does not allow a contradictory range direction.

A logical `CommentSpan` keeps the source text without normalisation and consists of one
or more ordered non-overlapping parser-backed `CommentSegment`s. Several neighbouring
line comments therefore form one object without losing the markers and the
exact ranges of each line. The syntactic kind, the placement, the semantic kind and the
set of protection reasons are stored independently and can be combined.

## Discovery and parsing

The discovery sequence:

```text
project walk
   → exclusions and .gitignore
   → binary or text file detection
   → language and profile matching
   → application and test code classification
   → Tree-sitter parse or safe view mode
   → comment extraction
```

A language adapter supplies extensions, compound names, the grammar, the comment query, comment kinds, protected constructs and test fixtures. There must be no scattered extension checks in the core. The grammar supplier stays outside the adapter boundary: it uses only binaries downloaded in advance into the user's CommentRake directory, creates a separate parser per task and has no download operation during a scan.

Uncertain parsing permits reporting but forbids applying changes to undetermined ranges. An unavailable grammar and a syntax error in a file are different statuses; neither case creates a regex-based or any other destructive fallback path. For `.rc` and `.rc.in` a separate `windows-resource` profile works only after the text content has been checked, knows only `//` and `/* ... */`, skips string literals and stops at an undetermined construct. Its ranges permit only an explicit manual decision through the shared `EditPlan`.

Details: [comment analysis](docs/en/comment-analysis.md).

## Rules and decisions

A rule receives the comment data and the syntactic context, and returns an explainable hit. It does not change the file.

The implemented `Finding` belongs to the core and holds the finding identifier, the comment identifier, `rule_id`, the reason, the evidence, the recommended step, the strength of the signal and the risk flags. No variant of `Finding` holds a user decision or an `EditPlan` range. Ordinary rules run only for Tree-sitter-confirmed standalone ordinary comments; protection, documentation, the TODO family, inline comments, commented-out code and uncertain parsing are cut off earlier. A snapshot with findings also stores the version and the fingerprint of the rule policy.

Display priority is separate from risk, confidence and the suggested action. A structural marker or a date may raise a comment in the review list, but is not by itself a ground for removal.

The user's decision is separate from a rule hit. The same result may be kept, removed, shortened or excluded from the reach of the rule.

A match inside a comment is also separate from a decision. It may stay unchanged, become a pinpoint removal or a replacement, or help the user prepare a manual edit. Removing a fragment, editing manually and removing the whole comment are different kinds of `PlannedEdit`; each holds the expected source text and the exact range. The core does not widen the selected fragment to the whole comment automatically.

The foundational model represents matches and review-priority indicators
separately: they do not create a decision. The absence of a `Decision` object means the absence of
a decision. The explicit decision variants are keep, suppress the rule, remove the comment,
remove/replace the selected fragments, or edit the comment by hand; each one
holds an identifier and the source of the user's explicit choice.

Until a public machine interface appears, the foundational DTOs have an internal
versioned JSON representation with an explicit discriminator. Public JSON schemas,
compatibility and exit codes remain the task of block 24.

## Project map

The shared map model holds an immutable snapshot of the tree and the metrics of a single `ScanId`,
plus the derived current scope, test filter, navigation and metric selection. An unchanged
relative path has a stable `ProjectNodeId` across snapshots. The graphical radial
diagram, the terminal tree and the text output of the command-line interface are only different
views.

The display component does not read the file system or SQLite and does not define domain metrics.
The application layer marks a snapshot stale when the sources change, and after a new scan
moves the scope to the node of the same name or to an existing ancestor. The map does not mix old and
new metrics and does not try to watch file events on its own.

Details: [project map](docs/en/project-map.md).

## Application layer

The application layer organises the scenarios:

- open a project;
- scan;
- build the map and the report;
- save a snapshot;
- read and change decisions;
- create a plan;
- build the differences;
- run a dry run;
- apply the plan;
- open the archive and history;
- restore a change.

It does not depend on particular widgets or on the format of the terminal view.

`ProjectWorkflow` is the interface-independent scenario of one explicitly opened project. It coordinates the scan,
the retrieval of immutable Review data, the dry run, Apply, the archive, restore and local history; the GUI and the TUI pass
into it only an explicitly confirmed source of a decision. `ReviewSession` also belongs to application: changing the
scope, the filter, the sort or the search creates no decisions, and an `EditPlan` is built only out of an already recorded
`ReviewDecisionSet`. The adapters do not import each other and do not reach SQLite outside this scenario.

### Logging

The persistent log is configured in the application layer and is stored only in the user's CommentRake directory. The core writes no log files and does not depend on `logging`.

The log accepts only structured events with a closed list of technical fields. Free-form messages, source code, comment text, absolute and relative paths, environment variable values, secrets and full exception tracebacks are never passed into it. An error is represented by a safe type and by operation identifiers. The format is JSON Lines in UTF-8; rotation keeps the current file and no more than four archives of 2 MB.

## Plan and apply

```text
user decisions
   → EditPlan
   → fingerprint and overlap checks
   → differences and dry run
   → archive data
   → atomic write
   → result verification
   → new snapshot
```

A file changed after the scan is rejected. Restore checks for later changes and does not overwrite them silently.

Details: [safe file editing](docs/en/safe-editing.md).

## Storage

SQLite of version 1 stores the schema version, the registry of `ProjectId`, the known local locations
and whole scan snapshots in the user's CommentRake data directory by default. On
Windows this is `%LOCALAPPDATA%/CommentRake/state.sqlite3`; if the user chooses so explicitly, the
database may live in `<project>/.commentrake/state.sqlite3`. Cleanup sessions and archive entries
will appear only after their domain models in the Apply blocks. A scan and a dry run do not
create their own files or directories in the source project. The shared `commentrake.toml` and the local
`.commentrake/` are created only by a separate settings-saving scenario; changing `.gitignore`
is a standalone, idempotent action of that scenario. The full source code must not be
duplicated without need.

Access to SQLite is hidden behind narrow interfaces of the project registry and of the snapshots. Domain
entities must not depend on SQL strings or on a database connection. One snapshot is saved in one
transaction; an unknown future or a damaged database is not replaced automatically.

State history and the change archive remain different notions.

History timestamps are stored as the user's local ISO-8601 time with an explicit numeric
UTC offset; ordering and ranges compare the real instant, not the time string. A pure
comparison of snapshots separates a source change from a change in parser/rule facts and reports
policy compatibility and the completeness of the analysis. Attributing an Apply is possible only through exact before/after
fingerprints; a session falling inside the interval stays recorded evidence only.

Details: [project history](docs/en/history.md).

## Interfaces

### Command line

Typer and Rich turn commands and output into calls into the application layer. The JSON carries a schema version and stable exit codes and requires no interactive input in automatic mode.

### Terminal

Textual displays the shared map, the list of results, the plan, the archive and history. Background work and cancellation belong to the interface layer.

### Graphical

PySide6, Qt 6 and Qt Widgets display the approved mockups. Widgets do not edit files directly. The scan runs in the background without unsafe cross-thread Qt calls.

The Qt translation source catalogues live in `gui/i18n/`, and the compiled `.qm` files count as build artefacts. The GUI uses English by default and supports a Russian translation. The CLI stays English only; TUI localisation is optional and does not change the core contracts.

Syntax highlighting must use a ready-made mechanism compatible with the chosen parsing. Writing our own lexers for every supported language is to be avoided.

The shared navigation, the mandatory mockups and the criteria for approving them are described in the [interface design document](docs/en/interface-design.md).

### Future clients

Code editors, a local programmatic interface or a web client will be able to use the application layer and the versioned schemas. Raising a network server in the first version is not required.

## Configuration

The typed TOML configuration covers:

- included and excluded paths;
- language settings;
- enabled rules and their strictness;
- user protection patterns;
- archive settings;
- the caution profile;
- the schema version.

Interface presentation settings are stored separately from the meaningful project policy.

The schema version, file discovery, language mappings, tests, rules, protection and the evolution of the format are described in the [configuration document](docs/en/configuration.md).

## Dependencies

The preliminary stack:

- Python 3.12 and newer; the main development environment stays on Python 3.12;
- Tree-sitter;
- PySide6 and Qt 6;
- Typer and Rich;
- Textual;
- SQLite;
- TOML;
- pytest;
- Ruff;
- the chosen type checker.

Runtime, development and build dependencies are approved separately before installation.

## Preliminary package structure

```text
commentrake/
├── src/
│   └── commentrake/
│       ├── core/
│       ├── application/
│       ├── config/
│       ├── languages/
│       │   └── shared/
│       ├── rules/
│       ├── metrics/
│       ├── plugins/
│       ├── storage/
│       ├── integrations/
│       ├── cli/
│       ├── tui/
│       └── gui/
│           └── i18n/
├── tests/
│   ├── unit/
│   ├── fixtures/
│   ├── golden/
│   └── regression/
├── docs/
│   ├── ru/
│   ├── en/
│   └── ai/
├── .codex/
│   └── skills/
├── AGENTS.md
├── ARCHITECTURE.md
├── ARCHITECTURE.ru.md
├── CONTRIBUTING.md
├── CONTRIBUTING.ru.md
├── SECURITY.md
├── SECURITY.ru.md
├── LICENSE
├── README.md
└── README.ru.md
```

The structure may be refined after the first entities are created. The separation of the core, the application, the adapters, the storage and the interfaces must be preserved.

## Extension points

The `plugins/` package declares what can be extended in CommentRake and, more importantly, what
cannot. Four things are extensible:

| Point | What it adds |
|---|---|
| `LanguagePlugin` | one more parseable language |
| `RulePlugin` | one more rule entitled to report a candidate |
| `MetricPlugin` | one more derived metric over facts already collected |
| `ReportExportPlugin` | one more report output format |

Three things are not extensible, and that is deliberate — they are exactly what makes the tool safe
for someone else's source tree:

- **protection.** The list of protected constructs and the five categories of
  `docs/en/protected-constructs.md` belong to the core. An extension cannot lift protection from a
  directive, a documentation comment or a comment of the TODO family;
- **decisions.** An extension is entitled to report a `CommentFragmentMatch`; a `Decision` is created
  only by a person. A hit is not a decision, and turning one into the other across this boundary is impossible;
- **writing.** The sequence `EditPlan` → fingerprint check → diff → dry run → archive →
  atomic write has no extension point at all. An extension does not see the apply path and gets no
  writable handle to a source file.

Registration is an explicit call, not a scan of the environment. `PluginRegistry` accepts only an
object satisfying the protocol of its own point, with a unique kebab-case identifier and a matching
version of the extension contract; registration order is preserved so that a run is reproducible.
Discovery of third-party packages (through entry points, for example) is deliberately not implemented:
a tool that rewrites source code must not hand execution inside its own process
to anything that happens to be installed next to it. Such a mechanism would require a separate decision
by the owner and a trust model — a list of allowed suppliers, explicit enabling and a reflection of it
in the interface.

## Dependency direction

- Interfaces depend on the application layer.
- The application layer depends on the core and on the storage abstractions.
- Adapters implement the core protocols.
- The core does not depend on interfaces, SQLite or network services.
- Translation and future integrations are plugged in through separate protocols.
- `plugins/` depends only on the core and knows nothing about interfaces or storage.

The first scenario, `ScanProject`, lives in the application layer. It ties discovery,
configuration, language detection, test classification, verified reading, Tree-sitter and the
project map together in one place. It does not depend on Typer or Rich, does not save history and creates no data in the opened
project. The CLI only turns arguments into this scenario and displays its result.

`TranslationProvider` also belongs to the application layer, but is not yet connected to `ScanProject`,
the CLI, the TUI or the GUI. Its only implementation is the local `NoOpTranslationProvider`; a real
local or network provider requires a separate decision and cannot create or change an
`EditPlan`.

## Architecture verification

The main tests:

- a core without a graphical interface;
- identical results in every interface;
- protected comments;
- a parse error;
- unusual file names;
- idempotence;
- a stale plan;
- atomic write and failure;
- archive and a restore conflict;
- the SQLite schema version;
- Windows, Linux and macOS;
- no mandatory network.

The full test strategy, regression fixtures and performance measurements are described in the [quality assurance document](docs/en/quality.md).
