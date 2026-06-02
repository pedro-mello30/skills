# Spec artifact formats

The structure the OS repo uses for `plan.md`, `tasks.md`, and `summary.md`.
Derived from the finalized `specs/0003-self-healing-runtime/` set. Treat the most
recent finalized spec in `specs/` as the live source of truth — match it if it
diverges from anything below.

All three files live in `specs/NNNN-name/` alongside `spec.md` and `metadata.yml`.

---

## plan.md

Purpose: the implementation plan. Dependency-ordered tracks, each independently
landable, each with an explicit Exit criterion. Tracks are the unit that becomes
Linear sub-issues.

```markdown
# Plan NNNN — <Spec Title>

Derived from `spec.md`. <One line on landing strategy — e.g. single-PR-per-track,
which prior spec it follows as precedent; tracks below are dependency-ordered.>

## Architecture (reference)

```
<ASCII diagram of the components and data flow — optional but used in 0003;
include when the spec has a non-trivial component graph>
```

<One or two prose lines on the key architectural invariant.>

## Implementation tracks (dependency-ordered)

### Track A — <Name> (<role, e.g. foundation>)

<Scope paragraph: what files/modules/schemas this track touches and what it adds.>

<Optional: numbered sub-items, code snippets for key functions, migration
surface, tables of test modules — as much concrete detail as the spec warrants.>

**Exit:** <objective, checkable completion criterion for this track.>

### Track B — <Name> (<e.g. parallel with A>)

... (repeat per track)

**Dependency graph:** A → {B, C, D} → E → G. F runs alongside E. H integrates after G.

## Risks

- **<Risk name>.** <Description.> *Mitigation:* <how it's handled.>

## Open implementation questions

- **<Question>.** <Context.> *Default:* <the chosen default if unresolved.>
```

Notes:
- Tracks are letter-named (Track A, B, C…) and ordered by dependency.
- Every track ends with a bold **Exit:** line — this is what "done" means for it.
- A `**Dependency graph:**` line near the end states the ordering compactly.
- Detail level scales with the spec: small specs may have 2–3 tracks and no
  architecture diagram; large ones (0003) have ~8 tracks with code snippets.

---

## tasks.md

Purpose: decompose each plan track into numbered, independently-verifiable tasks.

```markdown
# Tasks NNNN — <Spec Title>

From `plan.md`. <One line on landing order — track-by-track, each task
independently verifiable.>

## Track A — <Name>

- [ ] T1 <Concrete task. Reference exact files (`.os/...`), schema fields, or
      function signatures. Multi-line detail is indented under the bullet.>
- [ ] T2 <...>

## Track B — <Name>

- [ ] T8 <...>

...

**Total: ~N tasks** across M tracks (state if useful).

## Out of scope (do not include in this PR)

- <Explicitly excluded item> (<why / which spec it defers to>).
```

Notes:
- Tasks are globally numbered `T1, T2, …` and grouped under the same track
  headings as `plan.md` (same letters, same names).
- Each task is a checkbox `- [ ]` and should be independently verifiable.
- Include any manual gates (e.g. `G1`–`G5`) and an "Out of scope" section when
  the spec defines non-goals.

---

## summary.md

Purpose: executive summary. **Written in Portuguese** — this is the repo
convention (see 0003). Do not translate to English.

```markdown
# Spec NNNN — <Título>: Sumário Executivo

**Status:** <accepted> · **Data:** YYYY-MM-DD · **Método:** Spec-Driven Development

---

## Problema que resolve

<O problema, em prosa curta. Liste as falhas/lacunas concretas.>

---

## O que o spec entrega

<Prosa + tabela das capacidades novas.>

| Capacidade | Resumo |
|---|---|
| **<Nome>** | <Resumo de uma linha.> |

---

## O que não entra (YAGNI)

| Fora de escopo | Motivo |
|---|---|
| <Item> | <Motivo / spec futuro.> |

---

## Alinhamento constitucional

| Artigo | Como este spec se alinha |
|---|---|
| **Art. I — <nome>** | <alinhamento> |

---

## Decisões Locked (D<n>–D<m>)

| # | Decisão | Fundamento |
|---|---|---|
| D17 | <decisão> | <fundamento> |

(Espelha o bloco `decisions:` do metadata.yml.)

---

## Arquitetura em resumo

<Diagrama ASCII curto + tabelas de logs/modos/eventos conforme aplicável.>

---

## Tracks de implementação (dependency-ordered)

```
<diagrama de dependência dos tracks>
```

| Track | Entregável | Dependências |
|---|---|---|
| A | <entregável> | — |

---

## Critérios de aceitação (sumário)

- **F1–Fn:** <resumo dos critérios de aceitação do metadata.yml, agrupados.>

---

## Riscos principais

| Risco | Mitigação |
|---|---|
| <risco> | <mitigação> |
```

Notes:
- Sections are separated by `---` horizontal rules.
- The decisions table mirrors `metadata.yml` `decisions:`; the acceptance summary
  mirrors `metadata.yml` `acceptance:`; the track table mirrors `plan.md` tracks.
  Keep all three consistent with their sources.
- Header line carries Status / Data / Método.

---

## Cross-file consistency

The three files plus `metadata.yml` must agree:
- **Tracks**: same set and dependency order in `plan.md`, `tasks.md`, and the
  `summary.md` track table.
- **Decisions**: `summary.md` decisions table ⇄ `metadata.yml` `decisions:`.
- **Acceptance**: `summary.md` acceptance summary ⇄ `metadata.yml` `acceptance:`.
- **Status**: `summary.md` header Status ⇄ `metadata.yml` `status:` (`accepted`
  after this skill runs).

Inconsistency here propagates into Linear (Step 3 reads the tracks), so it's
worth a final read-through before moving on.
