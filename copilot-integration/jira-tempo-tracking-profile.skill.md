---
name: jira-tempo-tracking-profile
description: "(JTM) Domain skill for per-user tracking-style profiles: read-only collection of how a user logs time, a persisted profile document, owner-confirmation gates, and the decomposition → classification → tracking → reconciliation loop. Tool contracts, scenarios and the comment-style rules live in JTM_AGENT.md next to this skill file in the plugin — do not duplicate them here."
user-invocable: false
---

# jira-tempo-tracking-profile

This skill turns "how this user tracks time" from a guess the agent
re-derives every session into a **persisted, reusable profile**. It
covers ONLY the profile procedure: what to read, what to persist, what
to ask the owner, and the confirmation gates. MCP tool parameters,
return shapes and the work scenarios they belong to live in
`JTM_AGENT.md` (§Scenarios 5–8, §Hard rules). **Do not duplicate tool
contracts here.**

## When to apply

- Time-tracking work for a user whose `profile-<username>.md` does not
  yet exist (first run) — build it read-only, then use it.
- Tracking requests that must match the user's style: routine vs.
  substantive comments, day shape, required Tempo attributes.
- Week-close reconciliation: compare tracked time against the plan /
  complexity bucket and surface overruns (see §Loop below).
- Profile refresh: re-read only the stale sections, never everything.

## When NOT to apply

- The user asked only for a report (no writes) — `jira-tempo-reports`
  skill / `JTM_AGENT.md` §Scenarios 1–4 cover that.
- Any write outside time tracking + issue creation, ungated
  `update_worklog`/`delete_worklog` (confirmation of the before/after
  table is mandatory — §Hard rules), analytics beyond raw aggregation,
  non-Jira data.
- When a profile exists and is fresh — do not re-collect (see Phase 0).

## Phase 0 — reuse before collection

1. Compute the profile path: `profile-<username>.md` inside
   `REPORT_OUTPUT_DIR` (the report-catalog root; the profile lives with
   the reports, **never** inside the server repository). The profile is
   read and written by the AGENT's own file tools — a
   shared-filesystem precondition; resolve the directory value from the
   `Paths` section of `health_check` (`report_output_dir`). On installs
   where the agent has no direct access to that directory (e.g. the
   server runs in Docker), profile reuse degrades: a fresh full
   collection is the documented fallback.
2. If it exists, its `collected_at:` stamp is recent enough (same
   quarter, or the user says nothing changed), **and** its
   `profile_version:` matches the version this skill writes (`1`), load
   it and refresh ONLY the delta: the recurring/period issue list,
   current-quarter issue keys, and classification option ids. Skip full
   collection. A version mismatch counts as stale → full refresh.
3. If it is missing or stale → run Phase 1, then Phase 2.

## Phase 1 — collection (read-only, minimal)

Read ONLY what this table names — no writes, no full-history dumps, no
unrelated fields. Weeks window: the last 4–8 weeks of the user's
worklogs.

| Purpose | Tool(s) | What to extract |
|---|---|---|
| Comment style | `list_worklogs` (per week, `date_from`/`date_to`) | verbatim comments: length distribution, language, line markers (`+ `), context prefixes (`[System]`, `[Service-NNNN]`, `Q<n> <year>. …`), verb-noun wording (`доработка`, `тестирование`); keep typos as-is — the profile mirrors the user, not corrects them |
| Day shape | `week_status` (2–4 weeks) | hours per day (is 8h/day the real norm?), entry granularity (`30m` / `1h` / `2h` / `4h`), weekend/holiday entries, how many issues a day splits across |
| Recurring vs. feature work | `list_favorite_issues`, `list_user_tasks` | routine/period issues (tracked with a one-line comment equal to the issue summary) vs. substantive issues (2–4 lines with context prefixes) |
| Required metadata | `get_worklog` on 1–2 sample entries + `list_work_attributes` | Tempo work attribute **accepted keys** (the internal `_Name_` form), their allowed values, and the location value — so new entries match existing ones |
| Report shape | `preview_report_template(live=true, …)` — write-free; the report generators are NOT used during collection | how the user's own weekly report groups data, to keep comments report-readable |

Every read is justified by a row of this table; anything else is out of
scope for collection.

## Phase 2 — the profile document

Persist `profile-<username>.md` in `REPORT_OUTPUT_DIR` with at least:

```markdown
# Tracking-style profile — <username>
collected_at: <YYYY-MM-DD>
profile_version: 1

## Norms
- daily budget: <8h> | weekly: <40h> | entry granularity: <30m/1h/2h/4h>
- plan ceiling: per-issue spent <= Original Estimate / Tempo plan
- exempt (no plan ceiling): <quarterly/period issue list>

## Comment style
- routine issues → one line, equal to the issue summary
- substantive issues → 2–4 lines, context prefixes, markers: <observed>
- language: <observed>; examples (verbatim): <2–4 quoted comments>

## Recurring / period issues
- <KEY>: <summary> — pattern: <weekly/quarterly>

## Tempo work attributes (instance-required)
- `_Attribute_A_`: <value chosen for routine / substantive use>
- location: <value>

## Classification fields (for the tracking loop)
- «Complexity» field: customfield_XXXXX; options (from list_field_options):
  S (2 hours)=id…, M (8 hours)=id…, L (14 hours)=id…, XL (80 hours)=id…
- classifier field: customfield_YYYYY; options: …

## Exclusions & wishes (owner answers, Phase 3)
- never track: <issue list>
- per-issue wishes: <fixed daily amount / minimum entries / wording>
```

Required sections — a profile missing any of them is treated as
incomplete and the missing parts are re-collected:

- `## Norms`
- `## Comment style`
- `## Recurring / period issues`
- `## Tempo work attributes (instance-required)`
- `## Classification fields (for the tracking loop)`
- `## Exclusions & wishes (owner answers, Phase 3)`

Freshness (Phase 0) keys off both stamps: `collected_at:` staleness as
before, and `profile_version:` — a profile written by an older/newer
version of this skill is stale → full Phase 1 collection, then rewrite
the document with the current `profile_version:`.

Real custom-field ids and option ids come from `list_field_options` /
`list_jira_fields` on the connected instance — record them **in the
profile only**, never in the repository. A rerun refreshes the delta
(recurring list, period issues, option ids) and updates
`collected_at:`.

## Phase 3 — first-run questions (mandatory, not guesses)

Ask the owner BEFORE writing anything:

1. **Exclusions** — which issues must NOT be tracked (deferred, parked,
   off-limits, exceptions)?
2. **Per-issue wishes** — fixed daily amount, minimum entries, specific
   wording?
3. **Narrative style** — offer options derived from the observed
   history (quote the samples); propose improved formulations where the
   user is known to write loosely, but keep the user's voice — typos in
   the profile are recorded as observed, style upgrades are the owner's
   choice.
4. **The per-day table gate** — before ANY write, show the day × issue
   × hours × comment table and get an explicit confirmation. This is a
   required gate, not a courtesy (same discipline as the Scenario 5
   batch confirmation; corrections go through Scenario 8).

## Phase 4 — norms the skill encodes

- **8h per working day, 40h per week; never more per day.** A day that
  cannot absorb the remaining hours after exclusions is reported to the
  owner, not silently over-filled.
- **Plan ceiling** — time per issue must not exceed its plan
  (`Original Estimate` / Tempo plan), **except** quarterly/period
  issues exempted in the profile.
- **Comment shapes** — routine: one line equal to the issue summary;
  substantive: 2–4 lines with context prefixes, no internal detail
  dump. Attributes and location are taken from the profile
  (underscore keys — see `list_work_attributes`), and batches carry them
  per entry (`create_worklogs`).
- **Overruns are signals, not silent writes** — see §Loop.

## Loop — decomposition → classification → tracking → reconciliation

The tracking profile is the return edge of Scenario 7, not a separate
island. Reference, don't restate:

1. **Decomposition** — Scenario 7 splits an issue into subtasks by
   «Complexity» buckets; the split inherits the project's classification
   fields except «Complexity» itself.
2. **Classification** — bucket option values/ids are pinned **from
   data** via `list_field_options` and recorded in the profile (the
   Scenario 7 hour table is an illustration; instances differ — the
   profile wins over it). The profile is a cached read of live data: on
   conflict the live option list (`list_field_options`) wins, and the
   profile is refreshed at that point.
3. **Tracking** — worklogs follow the profile style; the `spent=Xh/
   est=Yh` pair now visible on `list_issues_by_jql` rows and `get_issue`
   makes the comparison mechanical.
4. **Reconciliation** — at week close, for every tracked subtask under
   a Scenario 7 parent compare spent vs. its bucket hours. An issue
   that overran its S/M bucket surfaces as a **decompose-further /
   re-bucket proposal** to the owner (one line per affected issue with
   the numbers), never as a silent overage inside `Time Spent`. Fixes
   of already-written entries go through `update_worklog` (or
   `delete_worklog` when an update cannot express the correction) —
   both behind the Scenario 8 confirmation gate. When splitting or
   moving time, always apply the shrink to the source entry FIRST and
   only after it succeeds create the counterpart entry. If the
   counterpart fails, the day ends under-booked and is recoverable;
   the reverse order leaves the day over-booked — the exact #56 item-4
   defect this ordering prevents. `update_worklog` writes absolute
   values, not deltas: a failed or ambiguous update is safe to
   re-issue with the same values once the current state is confirmed.
   This contrasts with batched worklog creation, which must never be
   blindly retried.

## Hard rules

`JTM_AGENT.md` §Hard rules apply in full (MCP-only; writes scoped;
confirmation gates for batch writes and for `update_worklog` /
`delete_worklog`; no secrets; state file paths). Additionally in this
skill:

- Collection is **read-only**; the profile document is the only file a
  first run writes, and worklogs are written only after Phase 3.
- The profile is instance data: it lives in `REPORT_OUTPUT_DIR` and
  must never be committed to a repository or copied into one.
