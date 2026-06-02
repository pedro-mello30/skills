---
name: spec-finalizer
description: >-
  Finalize a spec after spec-ensemble-driver has worked through every section.
  Runs the four-step closeout: (1) approve the spec by flipping
  metadata.yml status draft → accepted, (2) write the full planning set —
  plan.md, tasks.md, and the Portuguese summary.md — derived from spec.md in the
  repo's established format, (3) create the Linear work breakdown (one parent
  issue per spec + one sub-issue per implementation track), and (4) run
  make validate then commit the finalized spec on a branch. Use this whenever the
  user says the ensemble run is done and wants to finalize, approve, lock in, or
  "close out" a spec; wants the full plan/tasks/summary written for a spec that
  only has spec.md + metadata.yml so far; wants a spec turned into Linear issues
  or a Linear work breakdown; or chains "approve the spec, write the plan, add it
  to Linear." Trigger on "finalize spec", "approve spec NNNN", "the ensemble
  finished, now plan it and add to Linear", "write the plan/tasks/summary for
  spec NNNN", "lock in the spec" — even if the user doesn't name this skill.
  This is the closeout step that runs AFTER spec-ensemble-driver, not the
  section-by-section design loop itself.
---

# Spec Finalizer

`spec-ensemble-driver` designs and implements a spec one § at a time and stops
for approval after each section. When the last section is done, the spec is
*designed* but not *closed out*: `metadata.yml` still says `draft`, there may be
no consolidated plan, and nothing tracks the remaining implementation work.

This skill is that closeout. It does four things, in order, and each one is
reversible-by-inspection (you show your work and stop if something looks wrong):

1. **Approve** — flip `metadata.yml` `status: draft → accepted`.
2. **Plan** — write `plan.md`, `tasks.md`, `summary.md` from `spec.md`.
3. **Linear** — create one parent issue for the spec + one sub-issue per track.
4. **Validate & commit** — `make validate`, then commit on a branch (no push).

The value is a clean handoff: an approved spec with an auditable plan and a
Linear board that mirrors the plan's tracks, all consistent with each other.

## When this applies

The user has a spec in `specs/NNNN-name/` whose sections are done (typically via
`spec-ensemble-driver`) and wants to close it out. If they're still *designing*
sections, that's `spec-ensemble-driver`'s job, not this — say so and defer. If
they only want one of the four steps (e.g. "just write the plan"), do that step
and skip the rest; the steps are independent enough to run à la carte.

## Before you start: confirm the target and readiness

1. **Pick the spec.** If the user named a number (`0004`) or path, use it.
   Otherwise list `specs/*/` with their `metadata.yml` status and ask which one.
   Read its `spec.md` and `metadata.yml` fully — everything downstream derives
   from them, so don't skim.

2. **Confirm it's actually ready to finalize.** This skill assumes the design
   work is complete. If `spec.md` still has open `§` design questions, TBDs in
   acceptance criteria, or the user isn't sure the ensemble run finished, ask
   before approving — approving a half-designed spec is the one genuinely
   hard-to-walk-back move here. A spec that's ready has a populated `decisions`
   list and concrete `acceptance` criteria in `metadata.yml`.

Then walk the four steps. Present a short result after each and keep going
unless something contradicts the spec.

## Step 1 — Approve

Edit `metadata.yml`: change `status: draft` to `status: accepted`. Leave
everything else (`id`, `decisions`, `acceptance`, `constitution_version`)
untouched — approval records that the design is locked, not that it changed.

Why `accepted` and not `implemented`: `accepted` means "design approved, cleared
to build." `implemented` is set later, when the code actually lands and PRs
merge — which is outside this skill's scope. Marking `implemented` here would
claim work that hasn't shipped. (Valid statuses, from `spec.schema.json`:
`draft → in_review → accepted → implemented → superseded`.)

## Step 2 — Write the full plan

Produce three files in `specs/NNNN-name/`, all derived from `spec.md`. The exact
section structure, heading style, and conventions live in
`references/artifact-formats.md` — **read it before writing**, and also open the
most recent already-finalized spec in `specs/` as a live exemplar (its format is
the source of truth if it diverges from the reference).

- **`plan.md`** — the implementation plan. An architecture reference block, then
  dependency-ordered **tracks** (Track A, B, C…), each with a scope paragraph and
  an explicit **Exit** criterion. Ends with Risks and Open questions. The tracks
  are the unit that Step 3 turns into Linear sub-issues, so make them coherent,
  independently-landable slices — this is the most important file to get right.
- **`tasks.md`** — decomposes each track into numbered, independently-verifiable
  tasks (`- [ ] T1 …`). Group by the same tracks as `plan.md`.
- **`summary.md`** — the executive summary. **Written in Portuguese**, matching
  the existing summaries (this is the repo's convention; don't switch to English).
  Problema, o que entrega, o que não entra (YAGNI), alinhamento constitucional,
  decisões locked, riscos.

If any of these files already exist, don't blindly overwrite — the user may have
hand-edited them. Show what you'd change and confirm, or refresh in place
preserving their edits.

Quality bar: the plan must be faithful to `spec.md` and internally consistent —
tracks in `plan.md`, tasks in `tasks.md`, and the track table in `summary.md`
must agree on the same set of tracks and dependencies. An inconsistent planning
set is worse than none, because Linear will then mirror the inconsistency.

## Step 3 — Create the Linear work breakdown

Map the plan onto Linear as **one parent issue per spec + one sub-issue per
track**. This mirrors the plan structure so the board is navigable and each track
is a trackable unit of work.

**First, load the Linear tools — this is where the step silently fails.** The
Linear tools are provided by an MCP server and are usually *deferred*: they exist
but their schemas aren't loaded, so calling them by name does nothing. Their real,
namespaced names are:

- `mcp__claude_ai_Linear__list_teams`
- `mcp__claude_ai_Linear__list_issues`
- `mcp__claude_ai_Linear__save_issue` (creates **and** updates — pass `id` to update)

Before calling any of them, make them callable by loading their schemas:

```
ToolSearch with query "select:mcp__claude_ai_Linear__list_teams,mcp__claude_ai_Linear__list_issues,mcp__claude_ai_Linear__save_issue"
```

If `ToolSearch` returns no matches, or the names don't resolve, **Linear is not
connected in this environment** — stop the step, tell the user Linear is
unavailable and no issues were created, and offer to retry once it's connected (or
to skip to Step 4). Never silently move on having created nothing, and never use
the bare names (`save_issue`, `list_teams`) — those are not callable tools.

1. **Find the team.** Call `mcp__claude_ai_Linear__list_teams`. If there's exactly
   one, use it. If several, ask which. Don't hardcode a team name.

2. **Dedupe first.** Search existing issues with `mcp__claude_ai_Linear__list_issues`
   (`query: "Spec NNNN"` or the spec title) before creating anything. If the spec
   already has a parent issue, update it and reconcile sub-issues rather than
   creating duplicates — re-running this skill should be idempotent, not a
   board-spammer.

3. **Create the parent issue** (`mcp__claude_ai_Linear__save_issue`):
   - `title`: `Spec NNNN — <spec title>`
   - `team`: the team from step 1
   - `description`: a tight summary — the problem, what the spec delivers, the
     track list with one line each, the path `specs/NNNN-name/spec.md`, and the
     acceptance criteria from `metadata.yml`. Use literal newlines, not `\n`.
   - Capture the returned issue identifier (e.g. `LIN-12`) — you need it as the
     parent for the sub-issues.

   - Capture the returned issue identifier (e.g. `LIN-12`). `save_issue` returns
     the created issue object — read the identifier off it; don't assume the call
     worked. If the call returns an error or no identifier, the issue was **not**
     created: stop and report, don't proceed to sub-issues.

4. **Create one sub-issue per track** (`mcp__claude_ai_Linear__save_issue` with
   `parentId` = the parent identifier):
   - `title`: `Track A — <track name>`
   - `description`: the track's scope and its **Exit** criterion from `plan.md`,
     plus its `T#` task list from `tasks.md` as a checklist so the issue is
     self-contained.
   - Set `blockedBy` to reflect the plan's dependency graph where the tool allows
     it (e.g. Track C blocked by Track A). If a dependency's issue doesn't exist
     yet, create the issues first and wire `blockedBy` in a second pass.

5. **Verify before reporting.** Call `mcp__claude_ai_Linear__list_issues` with
   `parentId` = the parent identifier and confirm the sub-issues actually came
   back. This catches the silent-failure case: if the list is empty or short, the
   creation didn't land — say so plainly instead of reporting issues that don't
   exist.

Surface every created/updated issue with its identifier and URL so the user can
click through. If Linear isn't connected or any call fails, stop and report it —
don't fabricate issue IDs or silently skip the step.

## Step 4 — Validate and commit

1. **Validate.** Run `make validate` from the repo root and confirm it's green —
   the new `status: accepted` and any schema-touching content must still pass.
   If it fails, fix the cause (usually a metadata or format slip) before
   committing; report the actual output, don't claim green you didn't see.

2. **Commit on a branch.** If the working branch is the default (`master`/`main`),
   create a branch first — e.g. `spec-NNNN-finalize` — so finalization doesn't
   land directly on the trunk. Stage only the spec's directory
   (`specs/NNNN-name/`) plus any managed files `make validate`/`make render`
   regenerated, and commit with a message matching the repo's style (look at
   recent `git log` — these read like `Spec NNNN: <what changed>`). Do **not**
   push — leave that to the user.

   End the commit message with the project's required trailer:

   ```
   Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>
   ```

## Closing summary

After all four steps, give the user one compact report:

```
## Spec NNNN — <title> finalized

**Approved:** status draft → accepted
**Plan written:** plan.md (N tracks), tasks.md (M tasks), summary.md
**Linear:** parent <LIN-x> + N track sub-issues — <urls>
**Validate:** make validate green
**Committed:** <branch> @ <short-sha> (not pushed)
```

If you stopped early (e.g. the spec wasn't ready, or Linear failed), say exactly
which steps completed and which didn't, so the user knows the real state.

## Notes on judgment

- The four steps are ordered for a reason: approval gates planning, the plan
  defines the Linear breakdown, and validation confirms the whole set is
  coherent before it's committed. But they're independent enough to run singly
  when the user asks for just one.
- Re-running on an already-finalized spec should be safe: status is already
  `accepted` (no-op), plans get refreshed-with-confirmation, and Linear dedupes.
  Aim for idempotence, not blind re-creation.
- This skill produces an *approved, planned, tracked* spec. It does not implement
  the tracks — that's normal development work that happens against the Linear
  board afterward.
