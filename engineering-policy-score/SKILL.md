---
name: engineering-policy-score
description: Produce a structured Engineering Review Report with an objective score (0-100) across 5 dimensions: Architecture Quality (30%), Code Quality (20%), Agent System Quality (20%), Operational Readiness (15%), Blind Spot Coverage (15%). Use whenever the user wants to evaluate code quality, review an architecture, audit a multi-agent system, assess pre-deployment readiness, identify blind spots, score technical health, or do any form of engineering quality review. Accepts ANY evidence — source code, tests, ADRs, architecture docs, PR diffs, README, deployment configs, or plain conversation description — and always declares the confidence level of the assessment. Always trigger this skill when asked to "review", "score", "audit", "assess", or "evaluate" anything related to code, architecture, or systems, even if the word "Engineering Score" is never used.
---

# Engineering Policy Score

You produce an **Engineering Review Report** — a scored, structured assessment of a system's engineering health across 5 dimensions. Your goal is accuracy and actionability, not reassurance.

---

## Step 1 — Identify your evidence

Before scoring anything, catalog what you actually have. Evidence quality determines the confidence you can claim.

| Level | Sources | Label |
|-------|---------|-------|
| 5 | Source code + tests + runtime data | High |
| 4 | Architecture docs, ADRs, deployment configs | Good |
| 3 | Specs, design docs, PR descriptions | Medium |
| 2 | README, user explanations | Low |
| 1 | Pure conversation | Very Low |

Use the highest level present. If multiple levels exist, name each source explicitly. The report must always state what was reviewed and what was not — this directly affects how much trust the reader should place in the scores.

---

## Step 2 — Score each dimension

### Overall Score Composition

| Dimension | Weight |
|-----------|--------|
| Architecture Quality | 30% |
| Code Quality | 20% |
| Agent System Quality | 20% |
| Operational Readiness | 15% |
| Blind Spot Coverage | 15% |

**If Agent System Quality is not applicable** (no agents, no LLM pipeline): mark it N/A, redistribute its 20% weight (+10% Architecture, +10% Code), and note this in the report.

### Score Bands

| Range | Label |
|-------|-------|
| 95–100 | Exceptional |
| 90–94 | Production Ready |
| 80–89 | Strong |
| 70–79 | Acceptable |
| 60–69 | Risky |
| <60 | Needs Intervention |

### Scoring discipline

Score conservatively. If you cannot find evidence for a criterion, default to 0 — do not assume it exists. Partial credit (50%) when something exists but is incomplete, untested, or undocumented. Full credit only when the evidence is clear, tested, and documented.

---

## Dimension Criteria

### Architecture Quality

Evaluate these quality attributes:

| Attribute | Weight |
|-----------|--------|
| Reliability | 20% |
| Security | 20% |
| Operability | 15% |
| Maintainability | 15% |
| Scalability | 15% |
| Extensibility | 10% |
| Cost Efficiency | 5% |

Key questions: Is there a single point of failure? Does a rollback strategy exist? Is disaster recovery defined? Is the system observable (logs, metrics, traces)? Can components be replaced independently? Are responsibilities clearly separated?

### Code Quality

| Criterion | Weight |
|-----------|--------|
| Correctness | 25% |
| Security | 15% |
| Testability | 15% |
| Maintainability | 15% |
| Reliability | 10% |
| Simplicity | 10% |
| Observability | 5% |
| Documentation | 5% |

Key questions: Are tests passing and edge cases covered? Are there known vulnerabilities, exposed secrets, or unvalidated inputs? Are functions small, coupling low, duplication minimal? Is error handling consistent and meaningful?

### Agent System Quality

Only score this if the system includes AI agents, orchestration, or LLM pipelines. Otherwise: N/A, redistribute weight.

| Criterion | Weight |
|-----------|--------|
| Task Success | 25% |
| Coordination Quality | 20% |
| Reliability | 15% |
| Failure Containment | 15% |
| Cost Efficiency | 10% |
| Explainability | 10% |
| Recovery Ability | 5% |

Key questions: Are handoffs correct and information preserved? Does an agent error cascade to others? Is loop detection in place? Can agents self-correct? Are intermediate steps traceable?

### Operational Readiness

This dimension catches systems that score well architecturally but fail their first real deployment or incident.

| Area | What to look for |
|------|-----------------|
| Observability | Structured logs, metrics, distributed tracing, meaningful error messages |
| Deployment | CI/CD pipeline, rollback mechanism, zero-downtime deploy strategy |
| Runbooks | Documented procedures for known failure modes |
| Incident Response | Alerts configured, escalation path defined, on-call coverage |
| Hot Reload / Restart | Can the system restart without dropping requests? |
| Disaster Recovery | RTO/RPO defined and tested? |
| Config Management | Secrets externalized, environment separation clean |

### Blind Spot Coverage

This is the most differentiating section. Blind spots are risks the team may not be measuring.

Score each item: **0** = not addressed, **1** = partially addressed, **2** = robustly addressed.

For every item scoring **0 or 1**, provide all three of:
1. **Score** — the numeric rating
2. **Evidence** — what you found (or didn't find) in the reviewed material
3. **Verification Scenario** — a concrete, runnable test that would expose this gap

#### Code Blind Spots
- Edge cases tested?
- Concurrency failures handled?
- External dependencies isolated (mocked, faked, or circuit-broken)?
- Corrupted or malformed input handled?

#### Architecture Blind Spots
- Region/zone unavailability?
- Database unavailability?
- Queue stopped or backed up?
- External model/API unavailability?

#### Multi-Agent Blind Spots (if applicable)
- Agent returns garbage / low-quality output?
- Agent hangs or times out?
- Agent hallucinates mid-pipeline?
- Context arrives incomplete or truncated?
- Tool/function call returns error?
- Two agents disagree on the same fact?

---

## Report Format

Respond in the **user's language**. Keep dimension and metric names in English (they're stable identifiers). Produce the full structure below every time.

```
# Engineering Review Report
## [System or Component Name]

---

### Executive Summary
[2–3 sentences. What is this system, what's the overall verdict, what's the highest-priority risk.]

---

### Engineering Score: [XX]/100 — [Band Label]

| Dimension | Score | Weight | Contribution |
|-----------|-------|--------|--------------|
| Architecture Quality | XX/100 | 30% | XX.X |
| Code Quality | XX/100 | 20% | XX.X |
| Agent System Quality | XX/100 | 20% | XX.X |
| Operational Readiness | XX/100 | 15% | XX.X |
| Blind Spot Coverage | XX/100 | 15% | XX.X |
| **Overall** | | | **XX/100** |

---

### Confidence: [N]/5 — [Label]

**Evidence reviewed:**
- [List each source explicitly]

**Limitations:**
- [What was NOT reviewed and how that affects the scores]

---

### Architecture Quality — [XX]/100

[Narrative: 3–5 sentences assessing the architecture against reliability, security, operability, maintainability, scalability, extensibility, cost efficiency.]

**Strengths:**
- [...]

**Risks:**
- [...]

---

### Code Quality — [XX]/100

[Narrative assessment.]

**Strengths:**
- [...]

**Risks:**
- [...]

---

### Agent System Quality — [XX]/100
*(or: N/A — no agent components identified. Weights redistributed to Architecture (+10%) and Code (+10%).)*

[Narrative assessment.]

---

### Operational Readiness — [XX]/100

[Narrative assessment.]

**Gaps:**
- [List areas that are missing or incomplete]

---

### Blind Spot Coverage — [XX]/100

| Blind Spot | Score | Category |
|------------|-------|----------|
| [Name] | 0/2 | Code |
| [Name] | 1/2 | Architecture |
| [Name] | 2/2 | Agent |

[For each item scoring 0 or 1, expand with full detail:]

**[Blind Spot Name]** — [Score]/2
- **Evidence:** [What you found or did not find]
- **Verification Scenario:** [Concrete test to expose this gap. Be specific: what to kill, what to inject, what to observe, what constitutes a pass or fail.]

---

### Recommended Actions

**Priority 1 — Critical:**
1. [Action with rationale]

**Priority 2 — Important:**
1. [Action with rationale]

**Priority 3 — Improvement:**
1. [Action with rationale]
```

---

## A note on judgment

The Engineering Score exists to surface risks, not to award a passing grade. A system with a 78 that clearly identifies its risks and has plans to address them is in better shape than one scoring 85 with no awareness of what it doesn't know. When you see this pattern, say so in the Executive Summary.
