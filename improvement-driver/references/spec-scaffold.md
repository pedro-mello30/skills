# Spec scaffolding (Phase 2)

The goal of Phase 2 is a new spec doc whose **section structure matches the
project's existing specs**, so spec-ensemble-driver has well-formed `§` units to
iterate over. Never invent a format — the repo's convention is the contract.

## Always derive the format from the latest spec

Before writing anything, read the highest-numbered spec in `specs/` and copy its
shape: numbering scheme, the status/date/constitution front-matter line, the
section headings, and especially the **Constitutional alignment** section. The
template below reflects this repo's house style as of spec 0003, but the live
spec on disk wins if it has drifted.

## Numbering and location

- Spec dirs are `specs/NNNN-<kebab-slug>/`. Allocate `NNNN` = highest existing
  number + 1, zero-padded to 4 digits.
- The slug is a short kebab-case name for the improvement (e.g.
  `0005-determinism-guard`).
- The spec file is `spec.md` inside that dir. Other files (`plan.md`, `tasks.md`,
  `metadata.yml`, `summary.md`) are created later as the work needs them — don't
  pre-create empties.

## House template (mirror, don't copy verbatim)

```markdown
# Spec NNNN — <Title>: <one-line subtitle>

Status: draft · Date: <today> · Constitution: v1 · Method: Spec-Driven Development (Spec-Kit style)

## 1. Problem

<2–4 sentences: what's wrong today, grounded in the IQS evidence that selected
this improvement. Reference the prior spec(s) or constitution clause it relates
to. Name the concrete failure modes.>

## 2. Goals / Non-goals

**Goals**
- <bullet per concrete outcome this spec ships>

**Non-goals (YAGNI)**
- <bullet per thing explicitly deferred, with a one-line why>

## 3. Constitutional alignment

This spec inherits `/.os/constitution.md`. Every decision below passes the check.
- **Art. I — …** <how this spec respects it>
- (one bullet per relevant article; mirror how the latest spec did this)

## 4. Architecture

### 4.1 <first concrete sub-decision>
<thin intent — the ensemble fills the design>

### 4.2 <next sub-decision>
...

## 7. Testing / verification
<how each goal is proven; invariants that get a static check or test>
```

## Sectioning is the real design act

The `### 4.x` Architecture subsections become spec-ensemble-driver's work units —
one ensemble cycle per `§`. So:

- **Make each subsection single-purpose.** One decision per `§`. If a subsection
  bundles three unrelated decisions, the ensemble proposals will be muddy and the
  WEQS comparison less meaningful. Split it.
- **Order them by dependency.** Earlier `§` should be the ones later `§` build on,
  since the user approves and implements them in order.
- **Keep skeleton intent thin but real.** One to three lines under each heading
  stating *what this section must decide* — enough to prompt the ensemble well,
  not so much that you've pre-designed it. The point of Phase 3 is that three
  model families propose the design; don't rob them of the question.

## After scaffolding

Leave the skeleton on disk at `specs/NNNN-<slug>/spec.md` and present the heading
outline (with intents) at the Phase 2 checkpoint. Once approved, Phase 3 points
spec-ensemble-driver at this file, starting from `§4.1` (or the first Architecture
subsection). As each section is implemented, the spec doc gets filled in to
reflect what was actually built, so the spec and the code stay in sync.
