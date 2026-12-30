# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.12.0] - 2026-12-30

### Added

- **`list_issue_transitions` + `transition_issue`** (issue #63) — the
  workflow surface: read-only discovery of the transitions an issue
  currently offers (id, transition name, target status and category;
  capped at 200 rows), and the owner-confirmed write that moves an issue
  across the workflow — exact `transition_id` or `status_name` resolved
  against the discovered list (ambiguous or unknown names fail loudly
  with the capped candidate list, nothing is written), transition screen
  `fields` (a dated close is expressible) and an optional comment chained
  through the regular comment call AFTER the transition (the unverified
  Jira DC `update.comment` body shape is never sent). Closing issues
  through MCP only is now possible — the quarter-close gap.
- **`update_issue`** (issue #64) — owner-confirmed field edits on
  existing issues (`PUT /rest/api/2/issue/{key}`): duedate, description,
  custom fields; same validation as `create_issue` `extra_fields`
  (identity keys rejected, empty mapping rejected); workflow fields stay
  with `transition_issue`.
- Tool count **30 → 33**; docs registry, `docs/api` EN/RU sections,
  features/architecture/README counters and the shipped agent docs move
  with it.
- **Release train checklist** (`NOTES.md`, issue #66) — the repo-side
  release procedure distilled from 0.11.0/0.11.1, with a blocking
  cross-repo lockstep step: every server release must bump the
  `vesmaro/agent-plugins` launcher PIN (auto-train dispatch) and verify
  all three `mcp/run.sh` pins and `plugin.json` versions match, or the
  release is not closed (the mirror is part of the release).

### Changed

- **§Scenario 7** (shipped agent docs, issue #65) — exact «Complexity»
  option strings are now a MUST-discover-before-write rule via
  `list_field_options(field_id, project_key, issue_type)`; the hour
  bucket table is explicitly an illustration of one instance, and the
  worked example runs the discovery call before pinning the estimate.
- Shipped agent docs (§Hard rules / §Writes) — the stale "Never update or
  delete issues" prohibition is replaced by the explicit lifecycle write
  flows: status changes only via `transition_issue`, plain field edits
  only via `update_issue`, both under the same owner-confirmation gate
  class as `create_worklog`; deleting issues/links and editing comments
  still have no tool.

## [0.11.1] - 2026-12-30

### Changed

- **`list_jira_fields`** (F-6) — array fields now carry their item type:
  multi-selects read `array<option>` (option-bearing — `list_field_options`
  applies), labels/components `array<string>`/`array<json>`; a bare
  `array` stays only when Jira ships no items info.
- **`update_worklog`** (R-11) — the empty-change-set check is owned by the
  server handler alone: the client's duplicate error was dropped, the
  client is pure transport (like `delete_worklog`).
- **`update_worklog` description + docs** (F-3/F-4) — split/move ordering
  (shrink the source entry FIRST, create the counterpart only after it
  succeeds; the reverse order over-books the day) and absolute-value retry
  safety are now in the tool description, `docs/api`,
  `docs/examples/recipes` and the shipped agent/skill docs (EN + RU).
- Internal: `utils.FIELD_ID_RE` is its own anchored constant, decoupled
  from the `extra_fields` validator (R-9); pytest-asyncio's default
  fixture loop scope is pinned (deprecation warning gone).

### Fixed

- **`docs/deployment`** (EN/RU) — the image-tag table promised ghcr tags
  `0.11`/`0` that the registry never published; the table and prose now
  state the actual convention: full `X.Y.Z` + `latest` only, no short
  rolling tags, pre-releases carry no `latest`.

## [0.11.0] - 2026-12-29

Two waves of the live tracking-session findings — issues #56 (tool gaps
found running a real Jira DC + Tempo Timesheets week end-to-end through the
MCP server only; server tool count **25 → 30**) and #57 (the
tracking-style-profile capability).

### Added

Issue #56 (server tool count 25 → 30):

- **`update_worklog`** — corrects an existing Tempo worklog's time, comment,
  date and/or attributes in one call (`PUT {tempo}/worklogs/{id}`,
  `TimesheetWorklogUpdateBean`, partial update: only provided fields change).
  Worker and issue cannot be moved (Tempo's own limit) — documented with the
  delete+recreate fallback. Closes the "move 1h from DEVOPS-A to DEVOPS-B
  within a fixed daily budget" case that previously forced the UI.
- **`list_work_attributes`** — read-only discovery of Tempo work attributes:
  the exact underscore keys (`_Specialization_`), type, required flag and
  allowed values. Reuses the client's existing `get_work_attributes()`
  (previously only reachable inside the 400-error hint). Call it before
  writing on an unfamiliar instance.
- **`list_field_options`** — allowed values of a select-type custom field per
  project/issue-type via `GET /issue/create-meta` (both DC payload shapes
  handled). Lets Scenario 7 classification buckets («Complexity» etc.) be
  pinned from data instead of UI screenshots.
- **`list_projects` / `list_issue_types`** — lightweight project/type
  discovery (`GET /project`, `GET /project/{key}/statuses`) so a wrong project
  key surfaces directly instead of as an indirect JQL `400`.
- **Per-entry `attributes` in `create_worklogs`** — the batch now accepts
  Tempo work attributes on every entry (schema + validator +
  `ValidatedEntry` + pass-through to the existing client), so the
  "retrospective week in one call" scenario works on instances with required
  attributes. A `required`-looking failure appends the exact keys/values to
  add and says to retry ONLY the failed entries.

Issue #57 (tracking-style profile):

- **Tracking-style profile skill** — new shipped artefact
  `jira-tempo-tracking-profile.skill.md`: a per-user profile of how the user
  tracks time. Phase 0 reuse-before-collection (`profile-<username>.md` in
  `REPORT_OUTPUT_DIR`, delta refresh on rerun); Phase 1 read-only collection
  with an explicit what-we-read-and-why table and no side effects; Phase 2
  the persisted profile document (comment templates routine vs. substantive,
  day budget + granularity, recurring/period issues, required Tempo
  attribute keys/values, classification option ids from
  `list_field_options`, exclusions and plan-ceiling exemptions); Phase 3
  mandatory first-run questions (off-limits issues, per-issue wishes,
  narrative style from the user's own history) with the **per-day table
  confirmation as a hard gate before any write**; Phase 4 the encoded norms
  (8h/day, 40h/week, per-issue plan ceiling except listed quarterly
  issues); and the **decomposition → classification → tracking →
  reconciliation** loop: an overran «Complexity» bucket surfaces as a
  decompose-further/re-bucket signal, not a silent overage in `Time Spent`.
- **Scenario 8** in `JTM_AGENT.md` (the profile contract the agent honors),
  a `track-profile` mode in the JTM agent file, and Scenario 7's buckets are
  now explicitly instance data: option values/ids come from
  `list_field_options`, the documented table is an illustration.
- **Profile skill packaging** — the skill ships as package data and
  installs into every supported harness as a second skill dir
  (`jira-tempo-tracking-profile/` with `SKILL.md` + a copy of
  `JTM_AGENT.md`): `specialist.py` plans, `install.py`, the Makefile
  sync target and the integration-sync/scrub test surfaces all carry it.

### Changed

- **Attribute key form documented everywhere it was a guess** — the internal
  underscore-wrapped form (`_Name_`, not the display name) is now stated in
  the `create_worklog`/`create_worklogs`/`update_worklog` tool descriptions and
  in `docs/api.md` / `docs/api.ru.md`, with `list_work_attributes` as the
  discovery pointer (issue #56 item 2).
- **Readers carry the time-tracking triple + dates** (issue #56 item 6) —
  `list_issues_by_jql` always fetches and renders `created=`/`updated=` and a
  `spent=Xh/est=Yh` pair per row; `get_issue` compact mode now includes
  `Created:`/`Updated:` and the `Estimate:` line. The `fields` parameter's
  supported column set is stated in the tool description.
- **`list_jira_fields` shows the schema type** — every line gains
  `[type=<schema>]` so option-bearing fields (select/radio/multi-select) are
  identifiable for `list_field_options`.
- **JTM agent write scope now includes gated corrections** — `update_worklog`
  and `delete_worklog` move from "never in the agent scope" (ADR-0001) to
  **allowed only after the owner confirms the exact before/after table**
  (id, issue, date, duration). Updated `JTM_AGENT.md` §Hard rules + tool
  inventory, the agent file, and the reports skill accordingly.

### Fixed

- **`docs/api.md` batch `create_worklogs` returns block** matched the old
  "Created N of M" text instead of `render_batch_results`' actual
  `Batch result: X recorded, Y failed (of N).` format (docs-reality drift).

## [0.10.2] - 2026-12-17

### Fixed

- **VS Code agent tools grammar is current** — `copilot-integration/jtm-jira-tempo-reports.agent.md`
  carried two vintage tool names VS Code silently ignores: `todos` (the
  current built-in alias is `todo`) and a bare `vscode` (invalid under the
  current custom-agent grammar — only qualified `vscode/<tool>` references
  are legal; the bare entry was the legacy UI grant behind the
  `vscode_askQuestions` picker flow, which stays prose-described with its
  prose-question fallback). Valid grants `read`, `search`, `jira-tempo/*`
  are unchanged; the grammar is pinned by a comment in the frontmatter and
  by `tests/test_agent_grammar.py` (legacy names fail the suite). Same
  defect class GCW fixed in its VS Code converter (v0.56.1).

## [0.10.1] - 2026-12-15

### Fixed

- **Fractional durations fail loudly** — `parse_duration_to_seconds` now
  covers the whole string: `"0.5h"` / `"1.5h"` used to silently parse as
  **5 hours** (the rescan matched only the trailing `5h`); mixed
  garbage (`"1h 0.5h"`, `"1h; 45m"`) also raises instead of parsing a
  prefix.
- **Single `create_worklog` rejects a zero/negative duration** —
  `"0h"` would have created an empty worklog entry; the same
  `seconds > 0` guard the batch path already had now covers the single
  path too (loud `ValueError` before any HTTP call).
- **Creation-report lines are newline-neutral** — child keys/ids echoed
  from the Jira response and the failure/link-failure reasons are
  flattened to a single line, so a hostile or multi-line message cannot
  forge extra report lines.
- **`list_user_tasks`** — task cards carry the **last 2** comments (was 3);
  the docs already promised "last 2", the code now matches
  (`comment_count` still reports the full number).
- **`extract_issue_key`** (utils) — a worklog with a nested
  `{"key": null}` renders the `"?"` placeholder instead of the literal
  string `"None"`.
- **`create_issue_from_template`** — `extra_fields` are pre-validated
  before any HTTP call, mirroring `create_issue`: a bad shape or an
  identity key (`project` / `issuetype` / `parent`) fails as
  `Invalid input` (a `ValueError`, "fix the arguments, do not retry")
  instead of being attributed to the first child as an API error; in
  attach mode the rejection now happens before any child is created.
- Docs-reality fixes: the `list_report_templates` example now matches the
  actual registry output (`engine="Python"` for builtins, verbatim
  descriptions, alphabetical order); the team-report filename is
  documented with its real `users_hash` suffix; the `format_seconds`
  example shows the real latin rendering (`"1h 30m"`); the architecture
  CLI row lists all six subcommands; the features overview counts 6 CLI
  commands; the api.md / api.ru.md error tables gain the
  `Invalid input: …` channel row.

### Changed

- Identity-field keys (`project`, `issuetype`, `parent`) are now one
  public constant `utils.IDENTITY_FIELD_KEYS`, shared by the client, the
  server handlers and the task-template loader (replaces two private
  constants and an inline tuple with the same contents).
- `templates._shared.extract_issue_key` renamed to
  `extract_issue_key_or_none`: its filtering contract (`None` on absence)
  no longer shares a name with the display version in `utils`
  (`"?"` on absence).

## [0.10.0] - 2026-12-14

### Added

- **`create_issue_link` tool** — create a typed link between two existing
  issues (`POST /rest/api/2/issueLink`; default link type `Blocks`).
  Direction contract: the OUTWARD issue is the blocking side («blocks …»),
  the INWARD issue is the blocked side («is blocked by …»). Tool count
  23 → **25**.
- **`list_jira_fields` tool** — read-only discovery of Jira field
  definitions (`GET /rest/api/2/field`): `<id> — <name>` lines sorted by
  name, custom fields only by default (`[system]` marker with
  `custom_only=false`), output capped at 400 lines with an explicit
  truncation notice. The discovery surface for `extra_fields` keys.
- **`create_issue` parameters** — `estimate_hours` (positive hours, lands
  in the payload as `timetracking.originalEstimate`: `4` → `4h`, `1.5` →
  `90m`) and `extra_fields` (raw custom-field values merged into the
  payload `fields` last-wins; keys `^[a-zA-Z][a-zA-Z0-9_.]*$`, values
  scalars or flat `{"value": ...}` dicts — validated client-side).
- **`get_issue` parameter** — `include_custom_fields` (default `false`):
  drops the fields filter and appends a `Custom fields:` section with the
  issue's non-empty `customfield_*` values.
- **`list_jira_fields` parameter** — `search` (optional string):
  case-insensitive substring filter on the field id or name, applied
  BEFORE the name sort and the 400-line output cap — a target sitting past
  the cap is still found on instances with hundreds of fields.
- **`get_issue` output** — with `include_custom_fields=true` the response
  now also carries an `Estimate:` line rendered from the issue's
  `timetracking.originalEstimate` (when present) — the read surface for
  the parent estimate in the task-split flow.
- **Task-template loader warning** — unknown top-level keys and unknown
  keys inside `tasks` no longer vanish silently: the loader logs a warning
  naming them (e.g. a typo'd `estimates_hours`) and keeps loading; legacy
  files with the removed `project_key` stay warning-free.
- **Task-template schema** — `estimate_hours` and `fields` on every child,
  `fields` and `child_link_type` on the parent. All optional with
  defaults: legacy templates keep loading unchanged. `render()` now
  returns a `RenderedTemplate` NamedTuple whose `fields` values are raw
  passthrough (never jinja2-rendered).
- **Built-in `stand-preparation` template** — every child carries an
  `estimate_hours` equal to the hour count of its «Complexity» bucket
  (S/M/L options, 2–32h here). The live discovery confirmed the real
  `customfield_*` ids on 2026-12-14 and the fields are ACTIVE — and per
  the owner's public-repo anonymization rule real customfield ids and
  operator classification VALUES are not shipped: the shipped YAML
  carries placeholder examples only (`customfield_XXXXX`,
  `"Example Service"`), every child's `fields` block is empty, and the
  real values deploy through a user override in `JTM_TEMPLATES_DIR`
  (never in the repository). The S–XL hour-bucket options and label
  format remain the feature contract (shipped as documentation).

### Changed

- **`create_issue_from_template`** — new parameters: `parent_key` (attach
  children to an EXISTING parent; no parent is created, the report starts
  with «Attaching children to existing parent …»), `link_children`
  (default `true`) and `extra_fields` (merged over the template's fields
  for the parent AND every child, last-wins). Each created child is linked
  to the parent with the template's `child_link_type`; a failed link is
  reported as `! link failed: …` and never stops child creation. Child
  report lines now carry the estimate: `+ DEVOPS-117 (4h, created)`.
- **`child_link_type` template key (design note)** — new field, default
  `""` (no linking); the shipped `stand-preparation` template sets
  `child_link_type: "Blocks"` explicitly, so the built-in flow links
  every child. Custom templates that want blocker links must add the key
  explicitly — no previous released version ever linked by default.
- **Attach-mode honesty** — in `parent_key` mode the template parent fields
  (template `fields` / `extra_fields`) are merged onto EVERY child
  (merge order parent → child's own fields → `extra_fields`, last-wins):
  there is no parent update tool, so those fields reach the children only.
  When such fields are present the report adds «(attach mode: parent-side
  fields applied to children only — the parent already exists and is not
  updated)». This is a behaviour change for attach mode: previously the
  parent `fields` block was NOT applied to children at all.
- **Child created without a Jira key** — the handler no longer attempts a
  link with an empty outward handle; the child renders as
  `+ ? «<summary>» (created, key missing (id=…) — not linked)` so it stays
  locatable by its Jira id and recognizable by its summary.
- **`estimate_hours` validation unified** — one shared validator (moved to
  `utils`) for the client, the server AND the template layer: real numbers
  only (bools rejected), finite, > 0, at least one minute (`hours × 60 ≥ 1`)
  and at most 1,000,000 hours (a huge `10**400` int or a finite `1e308`
  float — whose minutes conversion would overflow to inf — yield an
  actionable «too large» error instead of an `OverflowError` leak).
  Server-side rejections surface as `Invalid input: …` instead of the
  catch-all API-error text.
- **`extra_fields` identity keys rejected** — `project`, `issuetype`,
  `parent` in `extra_fields` fail with an explicit «use the dedicated
  parameter» error before any HTTP call; content keys (`summary`,
  `description`, `timetracking`) stay overridable (last-wins).
- **Duplicate YAML keys rejected** — the task-template loader raises a
  `ValueError` on duplicate mapping keys (top-level or nested: two
  `fields:` blocks, a repeated `customfield_...` entry) instead of
  silently keeping the last one; a duplicated file is skipped from the
  registry with a warning.
- **Strict boolean arguments** — `link_children`, `custom_only`,
  `include_custom_fields`, `include_dropped` (weekly and team generators),
  `live`, `include_description`, `active_only` and `probe_apis` accept
  real booleans only: stringy `"false"` / `"true"` values raise
  `Invalid input` instead of being coerced by truthiness.
- **Shipped-layer anonymization (owner rule)** — the repository no longer
  carries org-specific strings in shipped paths: the builtin report
  template description and docs examples use generic wording, the
  `default` template description reads «Canonical weekly report — …», and
  docs examples use `customfield_XXXXX` / `Example Service` placeholders —
  real customfield ids and operator classification VALUES are not shipped;
  the S–XL hour-bucket options and label format remain the feature
  contract (shipped as documentation).
  Operator values live outside the repository. Wave-2 purge: the author
  placeholder in the builtin description reads `[Author]`, remaining
  personal-name, home-path and 5-digit org issue-key mentions are removed
  from docs and integration notes, and the anonymity guard now also
  enforces surname patterns (cyrillic + latin, case-insensitive) and
  `<KEY>-<5+ digits>` over the shipped template YAML, builtin template
  modules and both `JTM_AGENT.md` copies (meta-guarded).

## [0.9.0] — 2026-12-11

### Added

- **`doctor` subcommand** — local environment diagnostics, read-only (no
  network, no writes): Runtime (python vs `requires-python`, venv or not,
  package version + install shape recognition), SDK (installed `mcp` vs the
  supported range; mcp 1.x → «сломан: старый SDK, AttributeError
  list_tools; pip install 'mcp>=2,<3'», 3.x+ → unsupported major),
  Credentials (source env vs dotenv file + safe `len`/last-4 fingerprints —
  values are never printed; env-vs-file divergence — the «stale env
  overrides the file» incident mode — is flagged PROBLEM with an
  `unset JIRA_PAT JIRA_BASE_URL JIRA_USER` advice), Foreign installs
  (pipx / pip `--user` user-site / `~/.venvs/` / PATH duplicates, each with
  a removal command) and Legacy contours (VS Code `~/.config/Code/User/mcp.json`
  mentioning `jira-tempo`; distrobox dual-HOME note). Final verdict line
  `OK / WARN / PROBLEM` (INFO-only runs render `OK (замечаний INFO: N)` and
  stay exit `0`); exit `1` on any PROBLEM.
- **Foreign-install detection in `scripts/install.sh`** — before installing,
  the script scans the same foreign locations (pipx, user-site, stray
  `~/.venvs/`, PATH duplicates) and prints a loud warning block with removal
  commands; the dedicated installer venv is the only supported runtime.
- **`make ci-sdk-floor`** — floor gate: a throwaway venv against
  `mcp==2.0` (the oldest supported SDK) runs install + the full test suite,
  so future SDK majors break CI instead of user machines.

### Changed

- **`mcp>=2.0,<3`** — the server migrated from the mcp 1.x low-level
  decorators (`@server.list_tools()` / `@server.call_tool()`, removed in
  2.x) to the 2.x constructor API: handlers are passed via the
  `on_list_tools` / `on_call_tool` keyword arguments, receive
  `(ServerRequestContext, params)` and return protocol result types
  (`ListToolsResult` / `CallToolResult`). Error-as-content behaviour is
  preserved: unknown tools and validation errors are still returned as text
  content, not JSON-RPC errors.
- **`__version__` now comes from package metadata** (`importlib.metadata`,
  non-release fallback `0.0.0+unknown`) — the MCP `serverInfo` no longer
  reports a stale hardcoded version (releases 0.8.2–0.8.4 all served
  `0.8.1` because the bump commit missed `__init__.py`).
- **Transitive dependencies of mcp 2.x** (new since the migration):
  `httpx2` / `httpcore2`, `truststore`, `opentelemetry-api`.
- **Doctor hardening (cascade review)**: unknown severity strings rank as
  WARN without a KeyError mid-scan; any malformed `direct_url.json` content
  degrades to a no-origin wheel reading (boundary-guarded after three
  recurrences of the same crash seed — bad port, non-dict root, non-dict
  nested `dir_info`); the
  doctor's environment snapshot now also covers `HOME` / `MCP_ENV_FILE`, so
  dotenv merging can no longer redirect the scan roots; `scripts/install.sh`
  normalizes self-exclusion paths with `pwd -P` and quotes `rm` removal
  advice (paths with spaces / metacharacters).

### Tests

+45 doctor tests in `tests/test_doctor.py` (43 diagnostics + 2
single-source guards): every doctor mode on synthetic fixtures — fresh
install OK, mcp 1.x/3.x PROBLEMs, a 3-key x 3-mode no-secret-leak matrix
(divergence / file-only / env-only) plus leak asserts on the identical
env+file branch, URL userinfo masking incl.
malformed-URL fallback, short-secret fingerprints, foreign installs with
quoted pyvenv.cfg-aware removal commands (metachar case included),
legacy mcp.json info, distrobox note, missing credentials, verdict/render
formats (incl. the unknown-severity KeyError regression and INFO-only
verdict), env-snapshot root redirect (HOME / MCP_ENV_FILE); the guards pin
the doctor's SDK-range constant to the `pyproject.toml` specifier and the
`VERSION_UNKNOWN` sentinel to the package-level constant. +2 SDK-invocation
tests in `tests/test_mcp_compat.py`: the constructor-registered handlers
are invoked with fake `(ctx, params)` and must return protocol result
types (`ListToolsResult` / `CallToolResult`, error-as-content preserved),
and the `serverInfo` version/name must equal the installed package
metadata (regression: a stale hardcoded version shipped in serverInfo for
three releases). The mcp-compat drift guard protects the 2.x constructor
surface (installed major, `on_*` keyword-only handler kwargs, clean
import, constructor-without-run-loop).

## [0.8.4] — 2026-12-11

### Fixed

- **Skill YAML frontmatter quoted**: the `description` field of
  `jira-tempo-reports.skill.md` now quotes its colon-containing value —
  strict frontmatter parsers (VS Code) previously dropped the skill
  entirely.

### Added

- **Server: pre-flight tool argument validation** — before a tool handler
  runs, its arguments are validated against the tool's `inputSchema`;
  unknown arguments are rejected with a camelCase hint, unknown tool names
  are ignored. Revival of the external fix (credits: Arafel187;
  #33 / #35 / #46).

### Assets

- Accepted `jira-tempo-mcp` icon r3 (Jira chip tile) placed under
  `assets/icons/` (SVG + monochrome variant).

### Tests

+3 argument-validation tests in `tests/test_bugs_and_ux.py` (well-formed
arguments pass, unknown argument rejected with camelCase hint, unknown
tool ignored).

## [0.8.3] — 2026-12-08

### Changed

- **VS Code MCP registration moved to the supported contour**: VS Code 1.107
  marks the legacy user-level `~/.config/Code/User/mcp.json` as partially
  supported / unsupported; the supported contour is the GitHub Copilot MCP
  config `~/.copilot/mcp-config.json` (root `mcpServers`, verified live).
  Both installers (repo-root `install.py` and wheel-mode
  `jira-tempo-mcp install`) now write NEW user-level records there; the
  entry shape is unchanged (command / args / envFile / env). The legacy
  file is neither read for detection nor migrated — existing records stay
  untouched (migration is a separate machine task).
- **Skip-if-plugin-carrier**: before writing the user-level record both
  installers check for a VS Code agent-plugin carrier
  (`~/.vscode/agent-plugins/*/*/plugins/jira-tempo-mcp/` with at least one
  version subdirectory). A live carrier ships its own MCP wiring — the
  user-level record is skipped with
  `[i] MCP-носитель уже несётся плагином (<owner>/<repo>) — user-запись пропущена`.
  With a carrier present, `register_mcp_step` also keeps workspace entries
  (no user record is written, so there is no user/workspace conflict to
  resolve). The wheel installer now creates `~/.copilot/` and the config
  file when absent (the old "VS Code user directory not found → skip"
  guard applied to the legacy path and is superseded).
- Uninstall is symmetric: `install.py --uninstall` and
  `jira-tempo-mcp uninstall` remove the record from the Copilot contour
  AND still clean the legacy user-level `mcp.json` (records written by
  installers <= 0.8.2). Detection and conflict logic now treat the Copilot
  contour as the user level; user-facing diagnostics (`config.py` env-var
  hint) name `~/.copilot/mcp-config.json`.

### Tests

+15 installer tests: carrier detector (live carrier with owner/repo, missing
base, dir without version, files-only), carrier skip for `register_vscode`
(no user record, existing contour byte-identical) and for
`register_mcp_step` (workspace kept on the workspace path; default
registration skipped with the note), Copilot-contour write path (fresh
create, foreign servers preserved, corrupt JSON refused), legacy cleanup
via `remove_legacy_mcp_entry`, uninstall cleaning both contours. Existing
registration tests re-pointed to the contour. Both fixtures pin `Path.home`
so carrier detection never reads the real `~/.vscode`. Suite: 632 OK
(was 617).

## [0.8.2] — 2026-12-08

### Fixed

- `scripts/install.sh`: the package install step ran `pip install -e ".[dev]"`
  from the CALLER's working directory, so `curl | bash` from any directory
  other than the checkout failed ("does not appear to be a Python project");
  pip now runs from the project directory (the one printed as
  "Preparing project directory: ..."), with a loud guard when the checkout is
  missing or not a Python project root.
- `Makefile`: the `.venv` fallback is no longer silent — a broken `.venv`
  (e.g. dangling `bin/python` symlink, the zombie-venv case) aborts make with
  a recreate hint instead of quietly testing PATH tools; a missing `.venv`
  still falls back to PATH tools but prints a warning.
- `pyproject.toml`: deprecated `license = { text = "MIT" }` table replaced
  with the PEP 639 SPDX string `license = "MIT"`; the now-redundant
  `License :: OSI Approved :: MIT License` classifier removed (setuptools
  deprecation: table-form builds stop being supported by 2027-02).
- `pyproject.toml`: `build` added to the dev extras — the full `make ci` gate
  (lint + typecheck + test + build) reproduces on a fresh venv installed
  strictly from dev extras, without depending on a globally installed PEP 517
  frontend.

## [0.8.1] — 2026-10-31

### Fixed

- integration package copies of agent docs now build-synced with guard
  test; v0.8.0 wheels shipped 0.6.x-era agent docs despite 0.8.0 code
  (agents installed from wheel read stale instructions).

## [0.8.0] — 2026-10-31

### Added

- `list_worklogs` aggregation parameters (P5): optional `group_by`
  (`none` | `issue` | `day`, default `none`) and `include_totals`
  (default `false`) aggregate the SAME rows the tool already renders —
  `issue` gives hours per issue key (descending), `day` gives hours per
  date, `include_totals` appends the period sum. Default output stays
  byte-identical to the previous format (guarded by tests).
- `create_worklogs` batch tool (P7): up to 20 entries
  (`{issue_key, time_spent, comment?, date_started?}` each) in one call.
  ALL entries are validated BEFORE the first write — an invalid input
  writes nothing (and makes no network call at all). Valid entries are
  written sequentially with NO retries (non-idempotent POST); one entry's
  failure does not stop the rest. Response: per-entry OK (worklog ID) /
  FAILED (reason) plus a written/failed summary.
- `report_gaps` tool (P8, strictly read-only): lists the weeks (ISO,
  Mon–Fri render window / Mon–Sun data window) since `since` (default
  Jan 1st of the current year; look-back capped at 26 weeks, older values
  clamped and disclosed) in which the user tracked hours > 0, and checks
  each against the weekly report files (recursive
  `*_<monday>_<friday>.*` glob under the report output root). Response:
  per-week covered/missing with tracked hours, plus a summary line.

### Fixed

- `.gitignore` virtualenv patterns no longer end with a slash
  (`.venv/` → `.venv`): a trailing-slash pattern matches directories only
  and silently misses a `.venv` SYMLINK — the abc55c8 incident class. A
  guard test now fails CI if `git ls-files` or `git check-ignore` ever
  reports a virtualenv path again.

## [0.7.0] — 2026-10-30

### Added

- `health_check` tool: server/Python/MCP SDK versions, configuration paths
  (report/team output dirs, template dir, task template dir), and credential
  PRESENCE flags (`JIRA_PAT: set`) — secret values are never included in the
  response or logs; optional `probe_apis=true` probes Jira (`get_myself`) and
  Tempo (`find_worker_key`) read-only and reports `ok`/`FAILED` per API with
  the exception class name only.
- `include_dropped` flag on `generate_weekly_report` / `generate_team_report`:
  surfaces the lines the txt renderer drops as title echoes. txt — a
  `Dropped lines (N)` section WITH the dropped content is appended to the
  tool response (the report file stays byte-identical); json — a (currently
  always empty) `dropped` field; md — always `Dropped lines (0)` by
  construction. Server logs carry the `Dropped %d lines` counter only, never
  the content.
- `preview_report_template` live mode: new `live` (default `false`) and
  `target_date` parameters render the REAL worklogs of the target week in the
  tool response via the same fetch context as `generate_weekly_report` — no
  file is written; mock mode stays the default and never calls Jira/Tempo.
  Live works for every template, including custom `.py` ones (pre-existing
  in-process surface, gated by `REPORT_TEMPLATE_ALLOW_PY`).
- `week_status` tool (read-only): per-day tracked hours over the Mon–Sun data
  window of the target week, days without entries in the render window
  (Mon–Fri), totals vs the `expected_hours` norm (default 40), per-day
  overtime flags (day >8h); Sat/Sun entries are marked «вне окна рендера».
  Tracked TIME only — issue keys and comments are never included.

### Fixed

- Generator tools (`generate_weekly_report`, `generate_team_report`,
  `generate_tasks_report`, `preview_report_template`) now reject unknown
  parameters with an explicit error listing the valid names
  (`additionalProperties: false` in the schema + handler-side check).
  Previously extra keys (e.g. `date_from` on `generate_weekly_report`) were
  silently ignored, masking misconfigured calls.
- `default` template description now states the canonical output contract
  («Canonical weekly report — [Author] Отчет работы за
  неделю, Mon–Fri, issue-grouped with stable sections») and the rule that
  any change to a builtin template's render must update its description.
  «[Author]» is anonymized post-release; it was originally a personal name.

## [0.6.4] — 2026-10-02

### Added

- Wheel-mode `install` / `uninstall`: on a wheel/pip install (no git clone),
  `jira-tempo-mcp install` now configures everything itself instead of
  erroring with "requires a git clone" — collects
  `JIRA_BASE_URL` / `JIRA_USER` / `JIRA_PAT` / `JIRA_TIMEZONE` / `LOG_LEVEL`
  (priority: CLI flag → env var → existing `.env.local` → interactive prompt,
  PAT via hidden input), merges the VS Code user-level `.env.local` (foreign
  keys preserved, chmod 600, key names printed — never values), registers
  `jira-tempo` in user `mcp.json` (timestamped backup first, other servers
  preserved, `command` = the running interpreter with `-m jira_tempo_mcp.server`
  and an absolute `envFile`), delegates the specialist install to
  `install-specialist`, and performs a read-only `get_myself` connectivity
  check (failure-tolerant). New flags: `--skip-check`; `--non-interactive`,
  `--skip-vscode`, `--no-agent` shared with the repo installer, where a
  missing required variable exits `1` with a clear message instead of being
  masked by a placeholder. `jira-tempo-mcp uninstall` reverses the same steps
  (mcp.json backup, specialist cleanup, optional removal of the managed
  `JIRA_*` keys with a `pip uninstall` hint — the package itself is never
  auto-removed). Git-checkout installs keep driving the repo's `install.py`
  unchanged.

### Fixed

- Weekly/team report (txt renderers): a worklog comment echoing the Jira
  issue summary no longer re-prints that summary as a `+ ` detail line under
  the block title (title and echo compared whitespace-normalized, like the
  grouping key). A comment consisting only of the title still renders so its
  hours are never orphaned; md/json output keeps the raw comment untouched.
- `find_worker_key`: the expected Tempo `/workers` 404 (endpoint missing on
  some installations) now logs ONE WARNING line with explicit fallback
  wording instead of a full ERROR log line; subsequent occurrences stay at
  DEBUG via the existing availability cache. All other endpoints and status
  classes keep the previous ERROR logging.

## [0.6.3] — 2026-10-02

### Added

- `install-specialist`: three new harnesses — `zcode` (agent file in
  `~/.zcode/agents/` + skill dir in `~/.zcode/skills/jira-tempo-reports/`)
  and `pi` / `hermes` (skills-only: `~/.pi/agent/skills/jira-tempo-reports/`
  and `~/.hermes/skills/jira-tempo-reports/`). Registry order is now
  copilot, zcode, claude, pi, hermes, opencode; `codex` stays skipped.
- Specialist auto-refresh on update: `install-specialist` records the
  installed harnesses in a state file
  (`$XDG_STATE_HOME` or `~/.local/state/jira-tempo-mcp/specialist-state.json`);
  after a successful `jira-tempo-mcp update` the specialist is re-installed
  from the new package data into every recorded harness (per-harness
  failures warn and never change the exit code). A successful
  `install-specialist --remove` deletes the state file.

### Fixed

- Pinned `mcp>=1.0.0,<2`: mcp 2.x removed the low-level `Server` decorators
  (`list_tools` / `call_tool`) that `server.py` relies on, so a fresh
  `pip install jira-tempo-mcp` resolving mcp 2.x crashed at startup with an
  `AttributeError`. A drift-guard test (`tests/test_mcp_compat.py`) fails
  loudly if the API surface drifts again.

## [0.6.2] — 2026-10-02

### Changed

- `install-specialist`: the `claude` harness is now skills-only — no agent file
  is written to `~/.claude/agents/`. VS Code cross-scans the Claude agents dir
  alongside its own, so the identically-named file surfaced as a duplicate
  "JTM: Jira Tempo Reports" entry in the agent picker. Claude Code uses the
  skill under `~/.claude/skills/jira-tempo-reports/` either way.
- `install-specialist`: reinstall backups moved out of harness dirs into
  `~/.copilot/.backups/` — timestamped `.bak.*` files no longer accumulate next
  to live files in directories VS Code scans (a `.bak` with malformed
  frontmatter could surface as a bogus picker entry via the filename fallback).

### Fixed

- `install-specialist --remove` now purges leftovers of pre-skills-only
  installs: `jtm-*` files in `~/.claude/agents/` (including the legacy agent
  file behind the duplicate picker entry) and stale in-tree `.bak.*` backups
  sitting next to JTM targets in every harness dir. Foreign files are never
  touched.

## [0.6.1] — 2026-10-02

### Fixed

- Weekly/team reports: duplicated worklog blocks collapsed. Worklogs of the
  same issue whose comments share the first line (the row header — typical
  per-day re-logging, or entries differing only by a detail-line typo) now
  aggregate into ONE block with `timeSpentSeconds` summed (6h + 3h → `9h`),
  and detail lines present in only some entries are preserved in the merged
  body. All render paths (weekly txt/md/json, team txt/md/json, builtin
  templates) share the fixed helper. Fetch-level dedupe by Tempo worklog id
  (`tempoWorklogId`) added to weekly and team generators with a warning log;
  id-less worklogs are never dropped.

### Added

- README quick-start line for `jira-tempo-mcp update` self-update command
  (EN + RU), pointing wheel installs at `pip install --upgrade` and editable
  installs at `git pull` + reinstall.

## [0.6.0] — 2026-10-02

### Added

- `jira-tempo-mcp update` subcommand — self-update with install-mode detection: editable installs update via `git pull --ff-only` + `pip install -e .` in the checkout; wheel/package-index installs run `pip install --upgrade jira-tempo-mcp`; Docker / bare-`PYTHONPATH` runs get explicit guidance (no silent no-op). All pip invocations go through the current interpreter (`sys.executable -m pip`) so the update lands in the active environment; `--check` mode reports available updates without applying them.
- `jira-tempo-mcp install-specialist` subcommand with a harness registry — installs the preconfigured `jtm-jira-tempo-reports` agent + skill into the user's AI harness. Harnesses supported out of the box: `copilot` (`~/.copilot/agents/` + `~/.copilot/skills/`), `claude` (`~/.claude/agents/` + `~/.claude/skills/`), `opencode` (`~/.config/opencode/skills/`). `codex` is explicitly unsupported (no agent/skill file convention; `AGENTS.md` is machine-managed) — the refusal message is explicit rather than a silent `AGENTS.md` edit. Works from a wheel install (files ship inside the package via `importlib.resources`); no git clone required.
- npm wrapper package `jira-tempo-mcp` (dir `npm/jira-tempo-mcp/`) — installs the Python package from PyPI and runs it via a Node bin shim (`bin/cli.js`) with a `postinstall` bootstrap; Node >= 18. Lets npm-centric harnesses install the MCP server with a single `npm i -g jira-tempo-mcp`.
- Docs: `docs/cli.md` — `update` and `install-specialist` subcommand reference; `docs/installation.md` — PyPI / npm install paths and a harness-coverage table for `install-specialist`; README feature/quick-start lines updated to match.

## [0.5.0] — 2026-09-17

### Added

- `list_issue_templates` MCP tool (`server.py` + `task_templates.py`) — lists available task templates (builtin + user overrides from `JTM_TEMPLATES_DIR`), each with name, parent title pattern, child count, and parent/child issue types.
- `create_issue_from_template` MCP tool — creates a parent Jira issue plus sequentially created child subtasks from a YAML task template; on the first child failure it stops and reports created-so-far (no rollback). Built-in template `stand-preparation` (15 child tasks) ships with the package; user overrides via `JTM_TEMPLATES_DIR`.
- `task_templates.py` module — pydantic-validated template schema, sandboxed Jinja2 rendering (`summary`/`user_description`/`project_key`/`today` context), `importlib.resources` built-in loading, and name-based override precedence.
- Docs: `docs/task-templates.md` / `docs/task-templates.ru.md` (template YAML format, `JTM_TEMPLATES_DIR` override, example), contracts for both tools in `docs/api.md` / `docs/api.ru.md`, tool-count references updated 17 → 19 (api, architecture, README feature tables).
- 32 tests covering schema validation, built-in loading, jinja2 rendering (incl. sandbox escape), registry precedence, and both new tools (happy path, partial failure, parent-failure abort, validation).
- `create_issue` MCP tool (`server.py` + `client.py`) — creates a Jira issue via `POST /rest/api/2/issue` with project key, summary, optional description/issuetype (default `Task`), and optional `parent_key` (included as the `parent` field for subtasks or epic links). Returns the normalized `{key, id, self}` from Jira.
- `add_issue_comment` MCP tool (`server.py` + `client.py`) — posts a comment via `POST /rest/api/2/issue/{key}/comment`; returns normalized `{id, self, body}`. Server-side and client-side validation rejects empty comments.
- 19 tests (mock-transport client tests + handler-level tests) covering happy paths, the parent-field payload, validation errors, and API-error propagation.
- Docs: both tools added to `docs/api.md` / `docs/api.ru.md` (tool index + full contracts), tool-count references updated 15 → 17 in `architecture.md` / `architecture.ru.md`, and both README feature tables extended.

### Fixed

- `create_issue_from_template` no longer creates silently orphaned children when Jira's parent-create response lacks an issue `key` — the call aborts as a parent failure before any child is attempted (previously children were created unlinked with the `parent` field omitted while the report printed `Created parent ?`).
- Removed the dead `project_key` field from the task-template schema and docs (EN+RU) — it was documented as "default project key; may be overridden at call time" but never read by the handler; the target project is always provided at call time. Legacy template files containing `project_key` keep loading (pydantic ignores the unknown field).
- `JTM_TEMPLATES_DIR` now expands a leading `~` (matches the documented example) — previously a tilde path was taken literally and the override directory was silently missing in `.env` / systemd / docker contexts.
- Renamed the built-in task template `standup-preparation` → `stand-preparation` — the old name was a translation error (the owner's «стенд» / test environment was rendered as "standup", the scrum meeting). Parent description rewritten to «Подготовка нового стенда.»; the 15 child tasks were already environment-provisioning wording and stay unchanged. No migration needed: user override files re-key on `name: stand-preparation`.

## [0.4.3] — 2026-08-08

### Fixed

- `jira-tempo-mcp install` now shows clear guidance when invoked outside a git clone (wheel/Docker). Previously failed with terse "install.py not found". install.py is a dev-setup script requiring the repo tree (`.env.example`, `copilot-integration/`, `pyproject.toml`); it is intentionally NOT shipped in the wheel.
- Added tests covering the install-guidance message for non-clone installs.

### Docs

- `installation.md` / `installation.ru.md`: clarified that `jira-tempo-mcp install` requires git clone (editable install); Docker runs without install.

## [0.4.2] — 2026-08-08

### Documentation

- **`api.md`/`api.ru.md` — all 15 MCP tools documented** — the reference previously documented only 9 tools; the missing 6 (`preview_report_template`, `list_report_templates`, `get_tempo_worklogs`, `get_jira_issue`, `list_workspace_files`, `convert_report_template`) are now covered with full request/response contracts updated to v0.4.x.
- **`reports.md` — filename format ISO `YYYY-MM-DD`** — the weekly-report filename format was previously documented as `DDMMYY`; it is now documented as ISO `YYYY-MM-DD` (the actual implementation format). No `DDMMYY` references remain.
- **`mcp-integration.md` — phantom tool names fixed** — the MCP integration guide previously referenced tool names that do not exist in the server (phantom names); all references now resolve to real tool names.
- **`deployment.md` — GitHub Actions disabled status clarified** — the deployment guide previously implied CI workflows were active; it now documents explicitly that GitHub Actions are intentionally disabled and that `make ci` is the canonical local verification path.
- **`architecture.md` — tool count 9 → 15, CI reference updated** — the architecture overview previously stated "9 tools"; corrected to 15, with the CI reference updated to the current `make ci` flow.
- **`cli.md` — version 0.4.1, installer flags documented** — the CLI reference previously referenced version `0.1.0` and omitted installer flags; version corrected and installer flags documented.
- **`troubleshooting.md` — `pydantic` → `ConfigError`** — the troubleshooting guide previously attributed config-validation errors to `pydantic`; corrected to `ConfigError` (the actual exception class used by the server).
- **RU terminology unified** (`кастомные` → `пользовательские`) — the Russian documentation previously mixed `кастомные` (anglicism) and `пользовательские`; unified to `пользовательские` across all Russian docs.
- **Emoji-heading anchors fixed across all docs** — Markdown anchors generated from emoji-prefixed headings were broken (GitHub anchor algorithm strips emoji but leaves stray punctuation); all emoji-prefixed headings and their cross-references corrected across 14 files.

## [0.4.1] — 2026-08-08

### Fixed

- **`tasks_report` concurrency bounded** (`tasks_report.py`) — previously called `asyncio.gather` over all users without a `Semaphore`, risking Tempo API rate-limit storms (HTTP 429) and silent empty results on large teams. Now mirrors `team_report.py`: bounded concurrency (`TEMPO_MAX_CONCURRENT_REQUESTS`), inter-batch delay, and retry-on-429 via the shared `_fetch_with_retry` helper. Also caps `max_results` to prevent unbounded pagination.
- **Client retry on transient failures** (`client.py`) — `_request` now optionally retries idempotent GET requests on HTTP 5xx and `httpx.RequestError` with exponential backoff, controlled by `JIRA_HTTP_MAX_RETRIES` (default `0` = current behaviour, backwards-compatible). POST/PUT/DELETE are never retried (avoids duplicate worklogs).
- **Server distinguishes unexpected errors** (`server.py`) — the catch-all `except Exception` in `_call_tool` previously labelled every failure identically. Unexpected errors (not `JiraTempoError`/`ValueError`/`KeyError`) are now prefixed `[unexpected]` with a hint to enable DEBUG, so users can tell a validation error from a latent bug.
- **Tolerant `date_started` parsing in `create_worklog`** (`server.py`) — `datetime.fromisoformat` in Python 3.11 rejected `+0300` (no colon) and microsecond variants. A new `_parse_iso_datetime` helper normalizes these shapes before parsing.
- **Filename hash `md5` → `sha256`** (`team_report.py`) — the per-users filename hash now uses SHA-256 (6-char digest) instead of MD5, satisfying `ruff/B` and removing the only crypto-broken primitive from the codebase.
- **Jinja2 dependency contradiction resolved** (`templates/loader.py`) — the optional-import fallback (classes set to `None` on `ImportError`) was unreachable because `jinja2` is a declared `[project.dependencies]` entry. Jinja2 is now imported unconditionally; dead fallback branches removed.
- **`.py` template code-execution warning strengthened** (`templates/loader.py`) — `REPORT_TEMPLATE_PATH` pointing at a `.py` file previously loaded without warning (unlike `discover_custom_templates`, which warned). Now both paths log prominently; the threat model is also documented in `docs/templates.*`.
- **Secrets redacted from error response bodies** (`client.py`) — API error bodies logged at `ERROR` level (first 200 chars) are now passed through a `_redact_body` filter masking common token patterns (`ghp_`, `hvs.`, `Bearer …`, `sk-`, `xox[bpoa]-`).
- **22 additional low-severity quality fixes** across `client.py`, `config.py`, `report.py`, `_shared.py`, `server.py`, `utils.py`, and the builtin templates — dead-code removal (`format_date_short`, `_resolve_issue_titles` sync version), deterministic `group_worklogs_by_comment_raw` selection (longest raw wins), Unix-newline enforcement in report file writes, cached `extract_seconds` in sort keys, paginated `find_worker_key`, explicit `JiraTempoError.__init__`, `timezone` field validation at config load, duplicate-key fix in the `default` template's remaining-section header, and more.

### Security

- **Security test suite added** (`tests/test_security.py`, 8 tests) — path-traversal rejection in `_validate_output_dir`, Jinja2 sandbox dunder-escape (`{{ config.__class__… }}` blocked), 5xx retry/no-retry semantics, network-error propagation, and `.py`-template warning verification. Previously, security coverage was zero.
- **`Config.__repr__` secret masking now tested** (`tests/test_config.py`) — removed `# pragma: no cover`; asserts `jira_pat` value never appears in `repr(config)`.

### Changed

- **`report_common.py` shared module** (`src/jira_tempo_mcp/report_common.py`) — extracts `resolve_output_dir`, `sort_worklogs_by_issue`, and `write_report_file` helpers previously duplicated across `report.py`, `tasks_report.py`, and `team_report.py` (~40 lines deduplicated). Enforces deterministic Unix newlines in written report files.

### Docs

- **15 MCP tools documented** (`docs/api.md` + `docs/api.ru.md`) — was 9; added `search_users`, `list_user_tasks`, `list_issues_by_jql`, `get_current_user`, `generate_tasks_report`, `preview_report_template`. Contracts for `generate_weekly_report`, `generate_team_report`, `get_issue`, `create_worklog`, `list_report_templates` updated to match `server.py` (`format`, `username`, user-hash, 8 metadata fields, provenance, ISO filenames).
- **Legacy docs modernised** — `reports.md`/`.ru.md` filename format `DDMMYY` → ISO `YYYY-MM-DD`; `mcp-integration.md`/`.ru.md` phantom tool names (`get_tempo_worklogs`/`get_jira_issue`) replaced with real names (`list_worklogs`/`get_issue`); `deployment.md`/`.ru.md` clarifies GitHub Actions are disabled and `make ci` is the canonical gate; `architecture.md`/`.ru.md` tool count 9 → 15; `cli.md`/`.ru.md` version example and installer flags updated; `troubleshooting.md`/`.ru.md` pydantic → `ConfigError`.
- **Quick start Docker tag** (`README.md` + `README.ru.md`) — `:0.3.2` → `:0.4.0`; Features table lists all 15 tools.
- **Broken emoji-heading anchors fixed** across `api.md`, `configuration.md`/`.ru.md`, `reports.md`, `troubleshooting.md` — GitHub strips leading emojis from anchors, leaving a leading dash (`#-custom-templates`, not `#custom-templates`).
- **RU terminology unified** — "пользовательские" vs "кастомные" custom templates consolidated to a single term per doc.

## [0.4.0] — 2026-08-08

### Added

- **`preview_report_template` MCP tool** (`server.py`, `templates/`) — a read-only tool that renders any report template (builtin or custom) against deterministic mock Tempo worklogs without calling Jira/Tempo or writing a file. Three preset `sample_data` profiles (`default` realistic 7-worklog week, `minimal` single worklog, `empty` no worklogs) exercise full and empty-state rendering. The preview uses a fixed week (2026-06-15..19) for deterministic cross-run output, letting users explore templates before running a real report.
- **Template kind/engine provenance in `list_report_templates`** (`server.py`, `templates/loader.py`) — every builtin template (default, weekly_summary, team_report) and loader adapter (JinjaTemplate, PythonTemplate) now declares a `kind` (builtin/custom) and `engine` (Jinja2/Python) attribute. The listing surfaces them, e.g. `- default (builtin, Python): ...`, so users distinguish builtin from custom and Jinja2 from Python at a glance. A `getattr` fallback guards user-supplied `TEMPLATE` objects that may not set these.
- **Custom templates reference** (`docs/templates.md` + `docs/templates.ru.md`) — the author reference for custom report templates: full Jinja2 context table, worklog fields, the Python `ReportTemplate` protocol, the security model (SandboxedEnvironment), and the author workflow. Cross-linked from `docs/reports.md`/`.ru.md` and indexed in the READMEs + `docs/README`.
- **Ready-to-copy template examples** (`examples/templates/standup.j2` + `examples/templates/detailed.j2`) — a compact stand-up summary (total hours, top-3 by time) and a per-issue breakdown with comments and tracked time. Both render against the real sandboxed context.
- **"Custom templates" README section** (`README.md` + `README.ru.md`) — quickstart in 3 steps, the `preview_report_template` workflow, per-OS template directories, the two engines (Jinja2 recommended/sandboxed, Python opt-in), and cross-references to the full reference. EN and RU mirror content; identifiers stay in backticks.
- **"Template tools" section in MCP-integration docs** (`docs/mcp-integration.md` + `docs/mcp-integration.ru.md`) — documents the three template-related MCP tools (`list_report_templates`, `preview_report_template`, `generate_weekly_report` `template` parameter), the `preview_report_template` contract, and a recommended list → preview → generate workflow.

### Fixed

- **App version in MCP `serverInfo`** (`server.py`) — `Server()` was constructed with only a name, so MCP clients saw the SDK version (`SERVER_VERSION`) instead of the app version. The MCP SDK `Server` constructor accepts a `version` keyword, so `__version__` is now passed explicitly, letting clients (and operators) detect which jira-tempo-mcp release is running.

## [0.3.5] — 2026-08-08

### Fixed

- **`report_output_dir` field description corrected** (`config.py`) — the Field description claimed an empty value falls back to `./reports`, but `load_config()` actually substitutes `_DEFAULT_REPORT_DIR` (`~/.mcp/jira-tempo-mcp/reports/`) and never passes an empty string. Updated the description to match the real fallback path. No behavior change — the default value and resolution logic are untouched.
- **Four config tests isolated from the host `.env.local`** (`tests/test_config.py`) — the affected tests read the real `_env_local_candidates`, so a machine with a custom `.env.local` could leak its paths into test outcomes. Each test now patches `_env_local_candidates` to temp dotenv files, making the suite deterministic regardless of the host configuration.
- **RU configuration heading grammar fixed** (`docs/configuration.ru.md`) — corrected a singular/plural mismatch in a section heading.

## [0.3.4] — 2026-08-07

### Added

- **Tests for the dotenv priority chain + silent mkdir** (`tests/test_config.py`, 8 cases) — `TestResilientConfigLoading` (6 cases) covers the full priority chain: process env > `.env.local` > repo `.env` > defaults, idempotent re-application, and `MCP_ENV_FILE` override; `TestGenerateWeeklyReportSilentMkdir` (2 cases) covers silent nested `year/month/weekly` dir creation. Tests use temp dotenv files + `_env_local_candidates` patching so the real machine's `.env.local` never leaks into outcomes. Suite: 286 → 294, no regressions.
- **Agent ↔ MCP contract section** in RU and EN MCP-integration docs — MCP tools are the only sanctioned channel; direct Python/CLI calls from an agent chat are an anti-pattern; on MCP unavailability the agent retries with backoff and escalates a diagnosis, never delegating command execution to the user. RU/EN mirrors stay in sync.

### Changed

- **Config source priority chain documented** in RU and EN configuration docs — `process env > MCP-host .env.local > repo .env`, plus the `MCP_ENV_FILE` override and the default `REPORT_OUTPUT_DIR` (`~/.mcp/jira-tempo-mcp/reports`) with silent year/month/weekly subdirectory creation.

### Fixed

- **Resilient dotenv priority chain** (`config.py`) — direct terminal invocations of the Python module did not read the MCP-host `.env.local` (`~/.config/Code/User/.env.local`), so `REPORT_OUTPUT_DIR` set there was ignored and weekly reports fell back to the default path, forcing manual copies (problem 1, mnemos `735034da`). Added `_apply_dotenv_files()` which loads, with `override=False` (process env always wins), the MCP-host `.env.local` first then the repo `.env`, giving the documented chain: process env → `.env.local` → repo `.env` → defaults. The `.env.local` path is resolved via `MCP_ENV_FILE` override or the standard VS Code user-level locations (Linux/macOS/Windows).

## [0.3.3] — 2026-08-03

### Added

- **`docker-compose.yml`** — single-service compose for running the MCP server in a container, image pinned to the release tag (e.g. `:0.3.3`), secrets via `.env` file (gitignored). Use `docker compose up -d` to run as a managed service or `docker compose run --rm -T jira-tempo-mcp` to drive the server via stdio.
- **README Quick start Docker block expanded** — two options: `docker run --env-file .env ghcr.io/korrnals/jira-tempo-mcp:<version>` (one-liner) and `docker compose up -d` (managed). Image is published to ghcr for every release with version-pinned + `:latest` tags.
- **Tests for installer agent code paths** (`tests/test_install_agent.py`, 6 cases) — cover `install_copilot_agent` / `uninstall_copilot_agent`, `--no-agent` / `--skip-vscode` skip logic, file copy to correct install destinations, missing-source non-blocking skip, uninstall removes only JTM files (foreign agents/skills untouched), idempotent uninstall. Total suite: 280 → 286.

### Changed

- **`JTM_AGENT.md` fallback scenario** — added mention of read-only tools (`get_worklog`, `list_favorite_issues`, `list_user_tasks`, `search_users`) available in manual composition fallback. Write operations (`create_worklog`, `delete_worklog`) explicitly out of scope (agent is read-only on Jira).

### Fixed

- **README Quick start Docker block** previously used `:latest` tag — now pins to the versioned release tag for reproducibility, with `:latest` documented as the tracking option.

## [0.3.2] — 2026-08-03

### Added

- **Standalone JTM Copilot Chat agent** — a ready-to-use AI agent (`JTM: Jira Tempo Reports`) that produces Jira/Tempo worklog reports predictably via the `jira-tempo` MCP generators. Installs by default with `python install.py` into `~/.copilot/agents/` (agent) and `~/.copilot/skills/jira-tempo-reports/` (skill + universal knowledge doc). Escape hatches: `--no-agent` (skip agent on install), `--uninstall-agent` (remove only the agent, keep the MCP server). See README §"JTM Agent" for the full integration matrix.
- **Universal knowledge doc `JTM_AGENT.md`** — IDE-agnostic 7-type report matrix, MCP-tool mapping, work scenarios, and fallback rules. Works with any MCP-capable agent (Cursor, Claude Code, Continue, Aider) that reads it as context. The VS Code wrapper (`copilot-integration/jtm-jira-tempo-reports.agent.md` + `copilot-integration/jira-tempo-reports.skill.md`) adds the interactive `vscode_askQuestions` picker and VS Code-specific behavior on top of this universal layer.
- **Installer agent integration** — `install.py` extended with `install_copilot_agent()` / `uninstall_copilot_agent()`, `--no-agent` and `--uninstall-agent` flags, and a loud announcement block at the end of install confirming the agent location and one-click usage. Full uninstall (`python install.py uninstall`) now also removes the agent + skill + knowledge doc.
- **README §"JTM Agent"** — new section documenting the agent install locations, VS Code one-click usage, and a harness integration table (VS Code, Cursor, Claude Code, Continue, Aider) with the MCP server JSON entry for non-VS Code harnesses.
- **README Quick start uninstall one-liners** — two copy-pasteable one-liners: full uninstall (`python install.py uninstall` / `curl ... | bash -- --uninstall`) and agent-only uninstall (`python install.py --uninstall-agent`).

### Fixed

- **`JTM_AGENT.md` install location** — the universal knowledge doc was initially copied into `~/.copilot/agents/`, which VS Code Copilot Chat scans for agents — it appeared as a second fake agent in the picker. Fixed: `JTM_AGENT.md` now installs into `~/.copilot/skills/jira-tempo-reports/` (next to `SKILL.md`), which VS Code does not scan for agents.

## [0.3.1] — 2026-08-03

### Added

- **Non-interactive installer mode** (`install.py --non-interactive`).
  Enables setup from CI, scripts, and agents without a TTY. CLI flags
  (`--jira-base-url`, `--jira-user`, `--jira-pat`, `--jira-timezone`,
  `--log-level`) and env-var fallbacks replace interactive prompts.
  `--register-only` skips venv/pip and only writes `~/.config/Code/User/.env.local`
  + registers the MCP server in VS Code `mcp.json`. `--skip-vscode` skips
  VS Code registration. Missing required values exit 1 with a clear stderr
  message instead of raising `KeyError`.
- **`ConfigError` diagnostics for missing required env vars** (`config.py`).
  When `JIRA_BASE_URL`, `JIRA_USER`, or `JIRA_PAT` is empty after
  `load_dotenv()`, `load_config()` raises `ConfigError(ValueError)` with
  backend-specific remediation instructions (VS Code `envFile`, CLI `.env`,
  Docker `--env-file`). The message never contains the secret value —
  only the variable name. Replaces pydantic's generic "field required".
- **26 new tests** (19 for `install.py` non-interactive mode, 7 for
  `ConfigError` diagnostics). 245 → 271 total.

### Fixed

- **Broken bullet rendering in worklog reports (all types, all formats).**
  Multi-line worklog comments were collapsed into a single line and templates
  prepended their own marker, producing duplicated markers (`+ + …`) and merged
  actions. Fixed across TXT, Markdown, and JSON for weekly, team, weekly-summary
  and tasks reports:
  - New pure helpers in `templates/_shared.py`: `strip_bullet_marker`,
    `split_comment_lines`, `render_comment_lines` (TXT), `render_comment_cell`
    (MD `<br>`-joined cells), and `group_worklogs_by_comment_raw` (separates the
    normalized grouping key from the raw render payload so newlines survive).
  - Each action now renders as its own bullet with a single unified marker; the
    human-readable time suffix is attached to the last sub-item only.
  - Markdown cells stay table-safe (escaped pipes, `<br>` line breaks); JSON now
    round-trips the raw multi-line comment faithfully.
  - Grouping and time summation are unchanged.
  - 26 new regression tests (219 → 245).

- **Pagination in `client.py`** for `search_worklogs` / `list_user_tasks` / `search_issues` / `list_users` via a new `_paginated_get` helper. Jira REST responses with >100 items were silently truncated (single-page `maxResults`); now pages through `startAt` / `total`. Covered by new `tests/test_client_pagination.py`.
- **`JiraTempoError` attributes** `status_code` / `response_body` declared on the class — removed 3 unjustified `# type: ignore[attr-defined]`; mypy tracks them natively.
- **Bare `except` narrowed to `except ValueError`** in `_request` JSON-parse fallback (catches `json.JSONDecodeError`; no longer swallows `KeyboardInterrupt` / `SystemExit`).
- **Stale tool descriptions corrected** — `generate_weekly_report` / `generate_team_report` referenced a `<DDMMYY>` filename format, but the actual output uses ISO `<YYYY-MM-DD>`.
- **Version sync** — `__init__.py` `__version__` was `0.3.0` while pyproject was `0.3.1`; `cli --version` printed the wrong number.
- **`test_all_tools.py` internal refs removed** (internal hostname, real username) — parameterized, safe for public visibility.
- **LICENSE file added (MIT)** + MIT classifier in pyproject.
- **Local CI scaffold** — `Makefile` + `scripts/local-ci.sh` provide `make ci` / `test` / `lint` / `typecheck` / `build` (GitHub Actions intentionally disabled; local CI is the canonical gate).
- **README badges + Development section** — removed GitHub Actions status badges (Actions disabled); added a Development section documenting `make` targets.

## [0.3.0] — 2026-06-23


### Added

- **New MCP tools:**
  - `list_issues_by_jql` — arbitrary JQL search (read-only, max 100 results).
  - `get_current_user` — authenticated user info (username, displayName, email, key, active).
- **`REPORT_TEAM_USERS` env var** — default list of Jira usernames for team/tasks reports. When set, `generate_team_report` and `generate_tasks_report` can be called without the `users` parameter.
- **`username` parameter on `generate_weekly_report`** — generate weekly reports for any user, not just the configured `JIRA_USER`. Affects filename prefix, report header, and worker key resolution.
- **Dynamic Tempo work attributes** — `create_worklog` proactively queries Tempo for required work attributes on validation failure and returns an actionable hint with attribute names and types.
- **`get_work_attributes()` client method** — queries Tempo `/work-attributes` endpoint (graceful degradation on 404).
- **Report directory structure** — reports organized into subdirectories: `weekly/`, `team/`, `tasks/`, `tasks-team/` under the month directory.
- **`Reports directory:` line** in all report tool results — shows the output directory path.
- **Default report directory** — changed from `Path.cwd()/"reports"` to `~/.mcp/jira-tempo-mcp/reports` (stable across CWD changes).
- 34 new tests (185 → 219): bug/UX coverage, username override, REPORT_TEAM_USERS.

### Changed

- **Markdown report redesign** — all 3 MD report types (weekly, team, tasks) now use professional table-based layout: summary table at top, top-5 issues, per-user tables with total rows. Task summaries truncated to 50 chars, comments to 80 chars with `…`.
- **`get_issue` expanded** — now returns 8 fields (was 3): added priority, assignee, duedate, issuetype, components.
- **`get_worklog` formatted output** — structured key/value display instead of raw Python dict repr. Nested attributes expanded.
- **`list_user_tasks` shows comments** — last 2 comments displayed inline with 💬 marker (was only comment count).
- **`create_worklog` returns full details** — after successful creation, returns complete worklog info (no need for separate `get_worklog` call).
- **ISO dates in filenames** — all report filenames use `2026-06-15_2026-06-19` format (was `150626-190626`).
- **`.env.example` rewrite** — clean sections (Required / Optional / Report config / Advanced), all env vars documented.
- **`search_users` description** — updated to mention email fragment search.

### Fixed

- **`list_user_tasks` status_filter with Russian statuses** (BUG-1) — JQL now uses `statusCategory` mapping instead of localized `status` names. Russian status names ("В работе", "Ожидание", etc.) mapped to category keys.
- **`create_worklog` without required attributes** (BUG-2) — returns actionable error message listing required Tempo work attributes instead of raw API error.
- **`list_worklogs` invalid date** (BUG-3) — local date validation via `_validate_date` before API call (was 500 from server with Java stack trace).
- **`list_worklogs` reversed date range** (BUG-4) — validation error when `date_from > date_to` (was silent 0 results).
- **`generate_team_report` file overwrite** (BUG-5) — filename includes hash of sorted usernames, so different user sets produce different files.
- **`list_favorite_issues` 404 handling** (BUG-6) — distinguishes "endpoint unavailable" from "empty favorites list" with appropriate messages.
- **`parse_tempo_date` critical fix** (BUG-7) — Tempo API returns dates with space separator (`"2026-06-15 00:00:00.000"`) instead of ISO `T`. Now normalized before parsing. This was causing all weekly reports to show 0h.
- **404 noise from `/workers` endpoint** (UX-1) — class-level cache suppresses repeated 404 logs after first failure.

## [0.2.0] — 2026-06-20

### Added

- **Team reports** — new `generate_team_report` MCP tool aggregates worklogs
  for multiple Jira users into a single `.txt` report with per-user sections
  and an aggregate summary (per-user totals, grand total, top 5 issues).
- **Rate-limiting for team reports** — concurrent Tempo requests are bounded
  by `asyncio.Semaphore` (`TEMPO_MAX_CONCURRENT_REQUESTS`, default 3), with a
  configurable delay between batches (`TEMPO_REQUEST_DELAY_MS`, default 100 ms)
  and exponential backoff on HTTP 429 (`TEMPO_MAX_RETRIES`, default 3).
- **Custom report templates** — new template system with a `ReportTemplate`
  protocol and a `TemplateRegistry`. Builtin templates: `default`,
  `weekly_summary`, `team_report`.
- **Jinja2 templates** — `.j2` files discovered from `REPORT_TEMPLATE_DIR`
  are loaded into a `SandboxedEnvironment` (safe by default).
- **Python templates (opt-in)** — `.py` templates loaded only when
  `REPORT_TEMPLATE_ALLOW_PY=1` (code execution risk, explicit opt-in).
- **`list_report_templates` MCP tool** — lists builtin + custom templates.
- **`template` parameter** on `generate_weekly_report` and
  `generate_team_report` to select a template by name.
- New env vars: `TEMPO_MAX_CONCURRENT_REQUESTS`, `TEMPO_REQUEST_DELAY_MS`,
  `TEMPO_MAX_RETRIES`, `REPORT_TEAM_OUTPUT_DIR`, `REPORT_TEMPLATE`,
  `REPORT_TEMPLATE_PATH`, `REPORT_TEMPLATE_DIR`, `REPORT_TEMPLATE_ALLOW_PY`.
- `jinja2>=3.1` added to dependencies.

### Changed

- `generate_weekly_report` now resolves templates through the registry;
  without a `template` argument it falls back to the `default` builtin,
  preserving the exact previous output (backward compatible).
- Report rendering logic extracted into `src/jira_tempo_mcp/templates/`
  package; `report.py` delegates to the selected template.
- Architecture diagram updated to include the templates and team_report
  modules.

### Fixed

- Worklogs returned by Tempo with dates slightly outside the target week
  are now filtered out before rendering (defensive date-range check).

### Security

- Jinja2 templates run in `SandboxedEnvironment` — unsafe constructs
  (e.g. `{{ config.__class__ }}`) are blocked.
- Python templates require explicit opt-in via `REPORT_TEMPLATE_ALLOW_PY=1`
  and log a warning on load.
- `output_dir` for team reports is validated against path traversal, same
  as the weekly report.

### Documentation

- Bilingual docs (EN/RU) updated: `api.md`, `reports.md`,
  `configuration.md`, `architecture.md`, `README.md`.
- New sections: "Team reports", "Custom templates".
- New env vars documented in `configuration.md`.

## [0.1.0] — 2026-06-19

### Added

- Initial release — MCP server for self-hosted Jira (Server / Data Center)
  + Tempo Timesheets 4.
- MCP tools: `list_worklogs`, `get_worklog`, `create_worklog`,
  `delete_worklog`, `get_issue`, `list_favorite_issues`,
  `generate_weekly_report`.
- Async `httpx` client with PAT auth, TLS verification, no redirects.
- Pydantic-validated `Config` with secrets masked in `__repr__`.
- Interactive installer (`jira-tempo-mcp install`) for venv, `.env`, and
  VS Code MCP registration.
- Docker image (multi-stage, non-root, `.dockerignore` for secrets).
- CI/CD pipeline (ruff + mypy + pytest) and release workflow (PyPI + GHCR).
- Bilingual documentation (EN/RU).

### Security

- Tokens never logged; URLs redacted; API error bodies truncated to 200
  chars.
- `output_dir` validated against path traversal.
- `.env` gitignored and created with `0600` permissions.
