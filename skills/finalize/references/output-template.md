# Finalized Session Markdown Template

Use this structure when writing the Stage 2 Markdown file. Adapt depth and sections naturally to the conversation (coding, research, writing, brainstorming, or multi-topic)—never invent filler, and never strip out meaningful reasoning, pivots, constraints, or meta-commentary.

Keep the **top layer (~20–30 lines)** scannable for a human glancing in 10 seconds, and put the **full lossless, re-verifiable record** below the fold for future AIs and deeper human reading.

*(If an active workspace's `AGENTS.md` defines its own frontmatter schema—such as an Obsidian vault reserving `status` for projects—merge its required properties and use `session_status:` instead of `status:` so this note never collides with vault views.)*

---

```markdown
---
title: "<Clear, Descriptive Session Title>"
date: YYYY-MM-DD
conversation_id: "<conversation-id>"
session_type: "<Coding | Research | Planning | Writing | Mixed>"
tags: ["<topic-tag-1>", "<topic-tag-2>", "<topic-tag-3>"]
status: "<completed | completed-with-open-loops | in-progress>"
workspace: "<workspace path or none>"
---

# <Clear, Descriptive Session Title>

## At a Glance
- **Goal:** <1–2 sentences on what the user set out to do>
- **Outcome:** <What was actually achieved vs. not achieved>
- **Key Takeaway / Decision:** <Most important result or choice>
- **Open Loops:** <"None" or concise list of unresolved items>

## Deliverables & Where They Live
- **Already saved durably on disk:**
  - `<absolute path to this finalized Markdown file>` — Finalized session source of truth
  - `<absolute or workspace-relative path>` — <other durable deliverables, if any>
- **Still inside this conversation (download/copy before deleting):**
  - <Exact list of any stranded artifacts/files in `brain/<conversation-id>/`, OR if >10 files remain, a concise grouped summary (folder path + counts by type) pointing to `## Appendix: Ephemeral File Inventory` at the bottom so the top stays scannable in 10 seconds, OR explicitly: `None — all deliverables are saved durably on disk.`>

## For a Future AI Picking This Up
> **How to use this handoff:**
> - **Rely on directly:** <Decisions, user preferences, constraints, and resolved context captured below.>
> - **Re-verify empirically before acting on:** <Specific code states, command outputs, external facts, or environment assumptions that may have changed—use the exact proof steps in *Verified Facts & Empirical Re-Verification Guide*.>
> - **Do not assume is settled:** <Point directly to *Unverified Claims & Assumptions* and *Open Loops*.>

---

## Context, Evolution & Key Pivots
- Capture how the conversation actually unfolded: initial framing, important shifts in direction, user preferences/constraints voiced along the way, and valuable meta-commentary that explains *why* things ended up where they did.

## Decisions Made & Rejected Alternatives
- **Decision:** <What was chosen>
  - **Why:** <Concrete reasoning and user preferences behind it>
  - **Rejected alternatives:** <What was ruled out and specifically *why*—so a future AI doesn't re-propose dead ends>

## Verified Facts & Empirical Re-Verification Guide
*(Only include claims that were actually checked, executed, read from authoritative sources, or observed in this session. If the session was purely conceptual with no empirical checks, explicitly write: "No empirical checks were run in this session; see Unverified Claims & Assumptions.")*

- **Claim:** <Exact fact, test result, file state, or sourced finding>
  - **Observed Evidence:** <Concise proof—actual output, metric, quote, or observed file behavior>
  - **How to Re-Verify:** <Exact command to rerun, file path + line range to inspect, URL/source to re-check, or reproduction step so a future AI can confirm reality independently>

## Unverified Claims, Assumptions & Hypotheses
*(Quarantine everything discussed, inferred, or proposed that was NOT empirically verified—including anything edited after the last test/check.)*
- <Item> — <Why it is unverified and what would verify it>

## Key Snippets, Exact Values & Migrated Assets
*(Include exact non-reconstructible details: IDs, commands, flags, URLs, config values, verbatim user phrasing where nuance matters, and confirmation of any files migrated out of ephemeral conversation storage. NEVER copy raw API keys, tokens, or passwords verbatim—describe what the secret is and where it lives, redacted. Omit boilerplate if none apply.)*

## Open Loops, Unresolved Questions & Next Steps
- [ ] <Specific unfinished task, unanswered question, edge case, or user-accepted rough edge — with enough context to pick up cold>

## Thread Index *(Include when the chat spanned multiple distinct topics or tangents)*
- **Thread 1 — <Topic>:** <Outcome + where details live above>
- **Thread 2 — <Topic>:** <Outcome + where details live above>

## Appendix: Ephemeral File Inventory *(Include ONLY when >10 undownloaded files remain in conversation storage, so the top layer stays a 10-second human glance)*
- <Itemized key documents/dumps + grouped batch summary for bulk screenshots (folder path, count, size range)>

<!-- Written automatically and atomically by Stage 3 (audit_workflow.py) after verifying body_fingerprint; do not add manually in Stage 2. -->
<!-- finalize-audit-stamp -->
---
*Finalization Audit: `<verdict_ceiling>` | Audited: YYYY-MM-DD | Rounds: `<N>` | Auditor tier: `<auditor_model>` | Body fingerprint (16-hex LF): `<body_fingerprint>`*
```
