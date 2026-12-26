# Session Finalizer (`/finalize`)

A global Antigravity plugin providing the `/finalize` slash command to close out any conversation—coding, research, writing, planning, or sprawling multi-topic chats—without false confidence or runaway third-party model quota burn.

## When to Use (and Skip) `/finalize`

- **Use `/finalize`** at the end of substantial chats with decisions, research, pivots, or files you'd regret losing when you delete the conversation.
- **Skip `/finalize`** on quick one-off questions or small tweaks where everything already lives cleanly on disk—casual `"safe to delete?"` or `"worth finalizing?"` questions won't auto-launch `/finalize`.

## Tip for Protecting Third-Party Model Quota (Claude / GPT)

Long conversations re-send the full chat history on every turn. If you used a third-party partner model (such as Claude Opus or GPT) during your session, **switch the model selector to a first-party Gemini model (e.g., Gemini Carbon or Gemini Neon) *before* running `/finalize`**. Because `/finalize` reads `transcript.jsonl` directly from disk, Gemini sees 100% of what happened in the conversation without spending extra partner-model quota—and Stage 3 automatically defaults its independent auditors to first-party `pro` reasoning.

## How It Works (3 Stages)

1. **Stage 1 — Full-Session Recheck (Read-Only + Mandatory Pause):**
   - Scans the conversation's actual `transcript.jsonl` / `transcript_full.jsonl` on disk (including `SYSTEM_MESSAGE` events, structured `exit_code`s, signature-aware parallel tool matching + out-of-order `edit_file`/`write_file` failure capture, full `<guid>/task-<N>` background task failures & fired one-shot timer resolution, `[excerpted ...; check line N]` pointers on clipped command/search/subagent/MCP outputs, redacted MCP tool argument summaries, ephemeral storage excluding internal `.tempmediaStorage` read-cache copies, linked subagent child storage vs. independent peer `@[Side question]` / `@[conversation:...]` chats, and disk-verified `tempmediaStorage`), checks single or multi-root workspace/git state, resolves Windows OneDrive Known Folder Move Desktop paths properly, and emits a compact Stage 1 index (`_finalize_stage1_index.md`) alongside the full extract (`_finalize_extract.md`) with snapshot freshness metadata.
   - Presents a short, glanceable Pre-Finalization Report—honestly advising when a lightweight chat isn't worth distilling—and **always pauses** for your go-ahead before touching or sealing anything (supporting whole-folder disposable approvals like `scratch/` or `.user_uploaded/` with a clear reminder that Stage 3 doesn't re-read raw images/PDFs marked disposable).
2. **Stage 2 — Lossless, Re-Verifiable Distillation:**
   - Writes a standalone, vault-ready Markdown source of truth with clean YAML frontmatter (respecting any active workspace `AGENTS.md` schema, e.g., using `session_status:` when a vault reserves `status:` for projects), a true 10-second human glance layer at the top (keeping long ephemeral-attachment inventories in a bottom appendix when >10 files remain), and a full lossless, empirically re-verifiable record below (preserving reasoning, pivots, rejected alternatives, verified claims with re-verification proof steps, redacted secrets, quarantined assumptions, and open loops).
   - Saves directly to your **Desktop** when outside a workspace, or follows workspace `AGENTS.md` / existing docs/notes/sessions folders (else workspace root) when inside a workspace. Re-running `/finalize` on the same conversation updates its existing file in place.
3. **Stage 3 — Fresh-Context Dual Independent Audit:**
   - Runs two blind, read-only `research` auditors (no `write_file`/`edit_file` tools) via `run_workflow` on the `pro` tier by default, both starting from `NOT SAFE TO DELETE` and backed by host-verified disk/git (`diff --stat`)/storage facts: extract freshness checking, broad-disposable guards, recursive depth-2 linked subagent/grandchild storage discovery (excluding independent peer user chats), automatic ignore of 0-byte/OS/scratch-cache junk, SHA-256 durable-copy matching + disposable dedup, grouped batch handling for large screenshot uploads, media-disciplined token guardrails, and 12-family host-side secret scanning:
     - **Transcript Fidelity Auditor** (checks every user ask, nuance, pivot, decision, and verifies `user_disposable_files` against your actual Stage 1 reply without wasting quota bulk-re-reading superseded screenshots).
     - **Cold-Reader, Reality & Asset Auditor** (reads only the Markdown + host-verified disk/git/storage facts to verify standalone clarity, empirical re-verification paths, unlisted stranded assets, and any remaining assets requiring download before deletion).
   - Automatically tightens *only* the Markdown file (up to 2 rounds) if auditors catch omissions, enforces code-computed verdict ceilings (`SAFE_TO_DELETE` / `SAFE_AFTER_SAVING_ASSETS` / `NOT_SAFE_TO_DELETE`) plus a deterministic floor protecting non-scratch artifacts/uploads/child deliverables while disregarding obviously useless scratch junk, distinguishes clean wrap-ups from `SAFE TO DELETE (OPEN ITEMS RECORDED)` with an actionable caveats strip (`open loops · unverified claims · uncommitted git files`), stamps the verified SHA-256 footer, and delivers a concise, honest closing summary. Deletion always stays 100% in your hands.

## Regression Tests

- **Manifest & extractor (`pwsh`):**
  ```powershell
  pwsh -NoProfile -ExecutionPolicy Bypass -File tests/test_extract.ps1
  ```
- **Stage 3 host logic & verdict ceilings (`run_workflow` or Python 3.10+):** Run `tests/test_audit_workflow.py` via `run_workflow` (`ScriptPath`) or `python tests/test_audit_workflow.py`.
