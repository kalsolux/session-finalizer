# Session Finalizer (`/finalize`)

A global Antigravity plugin providing the `/finalize` slash command to close out any conversation—coding, research, writing, planning, or sprawling multi-topic chats—without false confidence or runaway third-party model quota burn.

## Tip for Protecting Third-Party Model Quota (Claude / GPT)

Long conversations re-send the full chat history on every turn. If you used a third-party partner model (such as Claude Opus or GPT) during your session, **switch the model selector to a first-party Gemini model (e.g., Gemini Carbon or Gemini Neon) *before* running `/finalize`**. Because `/finalize` reads `transcript.jsonl` directly from disk, Gemini sees 100% of what happened in the conversation without spending extra partner-model quota—and Stage 3 automatically defaults its independent auditors to first-party `pro` reasoning.

## How It Works (3 Stages)

1. **Stage 1 — Full-Session Recheck (Read-Only + Mandatory Pause):**
   - Scans the conversation's actual `transcript.jsonl` / `transcript_full.jsonl` on disk (including `SYSTEM_MESSAGE` events, structured `exit_code`s, background task failures vs. completions, web search/subagent/workflow previews, ephemeral storage excluding internal `.tempmediaStorage` read-cache copies, linked subagent child storage vs. separate peer `@[Side question]` chats, and `tempmediaStorage`), checks workspace/git state if applicable, and emits a compact Stage 1 index (`_finalize_stage1_index.md`) alongside the full extract (`_finalize_extract.md`) so Stage 1 stays fast even on huge, attachment-heavy chats.
   - Presents a short, glanceable Pre-Finalization Report and **always pauses** for your go-ahead before touching or sealing anything (and supports whole-folder disposable approvals like `scratch/` or `.user_uploaded/`).
2. **Stage 2 — Lossless, Re-Verifiable Distillation:**
   - Writes a standalone, vault-ready Markdown source of truth with clean YAML frontmatter (`title`, `date`, `conversation_id`, `session_type`, `tags`, `status`, `workspace`), a true 10-second human glance layer at the top (keeping long ephemeral-attachment inventories in a bottom appendix when >10 files remain), and a full lossless, empirically re-verifiable record below (preserving reasoning, pivots, rejected alternatives, verified claims with re-verification proof steps, redacted secrets, quarantined assumptions, and open loops).
   - Saves directly to your **Desktop** when outside a workspace, or to an existing docs/notes/sessions folder (else workspace root) when inside a workspace. Re-running `/finalize` on the same conversation updates its existing file in place.
3. **Stage 3 — Fresh-Context Dual Independent Audit:**
   - Runs two read-only `research` auditors (no `write_file`/`edit_file` tools) via `run_workflow` on the `pro` tier by default, both starting from `NOT SAFE TO DELETE` and backed by host-verified disk/git/storage facts (excluding internal `.tempmediaStorage` caches, `/finalize`'s own prior auditor folders, and separate peer `@[Side question]` chats), SHA-256 disposable-copy deduplication (with directory-prefix support), grouped batch handling for large screenshot uploads, media-disciplined token guardrails, and deterministic host-side secret scanning:
     - **Transcript Fidelity Auditor** (checks every user ask, nuance, pivot, and decision in the transcript against the Markdown without wasting quota bulk-re-reading superseded screenshots).
     - **Cold-Reader, Reality & Asset Auditor** (reads only the Markdown + host-verified disk/storage facts to verify standalone clarity, empirical re-verification paths, unlisted stranded assets, and any remaining assets requiring download before deletion).
   - Automatically tightens *only* the Markdown file (up to 2 rounds) if auditors catch omissions, enforces strict code-computed verdict ceilings (`SAFE_TO_DELETE` / `SAFE_AFTER_SAVING_ASSETS` / `NOT_SAFE_TO_DELETE`), stamps the verified SHA-256 footer, and delivers an honest verdict plus a deliverables checklist. Deletion always stays 100% in your hands.

## Regression Tests

- **Manifest & extractor (`pwsh`):**
  ```powershell
  pwsh -NoProfile -ExecutionPolicy Bypass -File tests/test_extract.ps1
  ```
- **Stage 3 host logic & verdict ceilings (`run_workflow` or Python 3.10+):** Run `tests/test_audit_workflow.py` via `run_workflow` (`ScriptPath`) or `python tests/test_audit_workflow.py`.
