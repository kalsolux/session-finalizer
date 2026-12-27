# Session Finalizer (`/finalize`)

An Antigravity plugin that turns substantial conversations—coding, research, architecture, writing, or sprawling multi-topic threads—into a **lossless, empirically re-verifiable Markdown source of truth**, audited by two fresh-context read-only reviewers against host-verified disk, git, and storage facts before you click Delete.

> **Platform Scope (`v0.5.1`):** Targets **Windows + PowerShell 7 (`pwsh`)** with a zero-dependency Stage 1 extractor (`extract_session.ps1`). Stage 3 (`audit_workflow.py`) runs inside Antigravity's Python `run_workflow` runtime; macOS/Linux users can still use the manual transcript fallback in [`SKILL.md`](skills/finalize/SKILL.md). `v1.0.0` is reserved for a cross-platform `run_workflow` extractor and multi-environment validation — see [`CHANGELOG.md`](CHANGELOG.md) for release history.

---

## Why Host-Verified Dual Auditing Beats Prompt-Only `/handoff`

Asking an agent inside a long chat to *"write a handoff summary—is it safe to delete?"* fails in predictable ways: early turns have been compacted out of memory, failed commands get glossed over, files sitting inside ephemeral `brain/<conversation-id>/` storage look "saved," and the same model grades its own homework.

| Failure Mode | Prompt-Only `/handoff` | `session-finalizer` (`/finalize`) |
| :--- | :--- | :--- |
| **Compacted history & failed exits** | Relies on lossy in-context recall | Deterministically parses `transcript.jsonl` + `transcript_full.jsonl` (including structured `exit_code`s, `SYSTEM_MESSAGE` events, out-of-order parallel tool failures, and background tasks) |
| **Self-grading bias** | Same chat grades its own summary | Two blind, fresh-context read-only `research` auditors (**Transcript Fidelity** + **Cold-Reader & Reality**) start from `NOT SAFE TO DELETE` |
| **Phantom files & stranded uploads** | Trusts prose claims about what is on disk | Python host checks real path existence, `git status` / `diff --stat`, SHA-256 durable-copy matching, linked subagent/grandchild storage, and 12-family secret scanning |
| **Optimistic "safe to delete" verdicts** | Prompt-level honor system | Code-computed `verdict_ceiling` + deterministic asset protection floor; main agent is forbidden from upgrading past host/auditor ceilings |
| **Silent partner-model quota burn** | Re-sends long chat history on Claude/GPT | Reads `transcript.jsonl` from disk (switch to Gemini first) and defaults Stage 3 auditors to the `pro` tier with a configurable `max_tokens` cap and soft visual spot-check budget |

---

## How It Works (3 Stages)

```mermaid
flowchart TD
    U(["User invokes /finalize"]) --> S1["Stage 1: extract_session.ps1 — full transcript, storage, git & Read Scope Audit"]
    S1 --> P{"Mandatory Human Pause — confirm rough edges, disposables & save path"}
    P -- "Skip (already durable)" --> DONE1(["Done — no file written"])
    P -- "Fix / verify first" --> FIX["User-approved follow-ups"] --> S2
    P -- "Proceed" --> S2["Stage 2: Fresh re-extract + lossless, re-verifiable Markdown on disk"]
    S2 --> H["Stage 3 Host Verification (audit_workflow.py) — paths · git diff --stat · SHA-256 copies · 12-family secrets"]
    H --> A1["Transcript Fidelity Auditor (read-only, fresh context)"]
    H --> A2["Cold-Reader & Reality Auditor (read-only, fresh context)"]
    A1 --> V["Code-Computed Verdict Ceiling + Protected Asset Floor"]
    A2 --> V
    V -- "Markdown-fixable gap (max 2 rounds)" --> T["Tighten Markdown ONLY (never edit user code)"] --> H
    V -- "Final round" --> STAMP["Append Audit Stamp (16-hex Body Fingerprint) + Honest Verdict & Deliverables Checklist"]
    STAMP --> DEL(["User clicks Delete when ready (100% hands-off)"])
```

1. **Stage 1 — Full-Session Recheck (Read-Only + Mandatory Pause):** Runs [`extract_session.ps1`](skills/finalize/scripts/extract_session.ps1) to build a compact Stage 1 index (`_finalize_stage1_index.md`) alongside the lossless full extract (`_finalize_extract.md`), runs format-drift parser canaries, checks workspace/git state, inventories ephemeral conversation & linked subagent/grandchild storage (excluding internal `.tempmediaStorage` read-caches and independent peer chats), runs a deterministic **Read Scope Audit** for any outside-workspace or non-upload media `read_file` calls, and **always pauses** for your review before writing anything.
2. **Stage 2 — Lossless, Re-Verifiable Distillation:** Re-runs the extractor so the snapshot includes your Stage 1 checkpoint reply, checks for filename collisions via `read_file`, and writes an inverted-pyramid Markdown source of truth using [`output-template.md`](skills/finalize/references/output-template.md): a 10-second human glance at the top (moving >10 undownloaded files into a bottom appendix) and full reasoning, pivots, rejected alternatives, empirically re-verifiable facts, redacted secrets, quarantined assumptions, and open loops below.
3. **Stage 3 — Fresh-Context Dual Independent Audit:** Runs [`audit_workflow.py`](skills/finalize/scripts/audit_workflow.py) via `run_workflow` with two structurally read-only `research` auditors (`pro` tier by default, bounded by a configurable `max_tokens` cap) backed by fail-closed host-computed disk, git, storage, extract-freshness, format-drift canary, and 12-family secret checks. Auto-tightens *only* the Markdown file (up to 2 rounds) if omissions are found, enforces code-computed verdict ceilings (`SAFE_TO_DELETE`, `SAFE_AFTER_SAVING_ASSETS`, `NOT_SAFE_TO_DELETE`), appends a 16-hex LF-normalized body fingerprint audit stamp footer, and leaves chat deletion 100% in your hands.

---

## Honest Boundary: `/finalize` vs. Live Interactive Debugging

`/finalize` Stage 3 is a **distillation-integrity and claim-overstatement auditor**, not a replacement for live interactive debugging—and it intentionally stays read-only.

| What `/finalize` Stage 3 Catches Reliably | What Belongs in Live Interactive Debugging |
| :--- | :--- |
| Claims in the handoff that overstate what scripts or commands actually checked in `transcript_full.jsonl` | Running new shell probes, test suites, or diagnostic scripts against live disks/environments |
| Bugs already visible in logged scripts that prose misattributed or glossed over | Executing fixed scripts and inspecting new runtime behavior or outputs |
| Claimed output files that don't actually exist on disk (`exists: false`) or live inside ephemeral brain storage | Manual inspection of binary files, rendered PDFs, or scrubbing video/media outputs |
| Hesitant or ambiguous Stage 1 disposal replies (`"unsure"`, `"yes(?)"`) and unapproved non-image discards | Exhaustive pixel-level privacy/content review across dozens of raw uploaded screenshots |
| Missing re-verification steps, dropped open loops, stranded child-agent deliverables, and leaked secret tokens | Deciding architectural trade-offs or performing risky destructive operations |

### When to Use (and Skip) `/finalize`

- **Use `/finalize`** at the end of substantial sessions with decisions, research, pivots, scripts, or attachments you'd regret losing after deleting the chat.
- **Skip `/finalize`** on quick one-off questions or tiny edits already committed cleanly on disk—casual `"safe to delete?"` or `"worth finalizing?"` questions won't auto-launch `/finalize`, and Stage 1 will honestly recommend skipping Stages 2–3 when a handoff isn't needed.

---

## Install & Quickstart

### Requirements
- **Antigravity** (with `run_workflow` support)
- **Windows** with **PowerShell 7 (`pwsh`)** on `PATH`
- **Git** *(optional; enables workspace dirty-file and `diff --stat` checks)*

### Install
Clone the plugin into Antigravity's global plugins directory:

```powershell
git clone https://github.com/kalsolux/session-finalizer.git "$HOME\.gemini\config\plugins\session-finalizer"
```

Reload/restart Antigravity if plugins aren't hot-reloaded, then confirm **Session Finalizer** is enabled in your Plugins Manager.

### Quickstart
1. At the end of a substantial session, type **`/finalize`**.
2. Review the short **Stage 1 Pre-Finalization Report** (rough edges, stranded files, Read Scope Audit, proposed save path). Reply with any fixes you want first, which folders are disposable (e.g., `scratch/`, `.user_uploaded/`), and your go-ahead.
3. Let Stages 2–3 distill, audit, tighten (if needed), and stamp the Markdown file.
4. Read the **Honest Verdict & Deliverables Checklist**, copy any listed stranded items if `SAFE_AFTER_SAVING_ASSETS` fired, and click **Delete** yourself when ready.

### Default Save Locations
- **No active workspace:** Saves directly onto your **Desktop** (`YYYY-MM-DD_<topic-slug>.md`, no subfolder; OneDrive Known Folder Move aware).
- **Active workspace:** Respects workspace `AGENTS.md` destination and frontmatter rules (e.g., `session_status:` when a vault reserves `status:` for projects); otherwise saves in an existing `docs/sessions`, `docs`, `sessions`, or `notes` folder, or cleanly at workspace root.
- **Re-finalizing the same chat:** Detects matching `conversation_id` via `read_file` and updates the existing file in place.

---

## Sample Final Verdict

```markdown
### Verdict: `SAFE TO DELETE (OPEN ITEMS RECORDED)`
Recorded inside handoff: 2 open loops · 1 unverified claim · 1 uncommitted git file
- Run the rollback script on staging before dropping the legacy schema
- Benchmark query latency at 10k concurrent rows (unverified: tested on a 500-row fixture only)

### Deliverables Checklist
- **Already saved on disk** *(safe—deleting this chat will NOT delete these)*:
  - `2026-12-27_schema-migration-audit.md` — Finalized session source of truth
  - `scripts/verify_migration.ps1` — Verification helper
- **Must download/copy before deleting:**
  - Nothing else needs to be downloaded—every deliverable is already saved durably on disk.

### Audit Receipts
- **Transcript Fidelity Auditor (`pro`):** Verified all user decisions, script pivots, and explicit Stage 1 disposal approval for `.user_uploaded/` UI screenshots.
- **Cold-Reader & Reality Auditor (`pro`):** Verified durable paths on disk, git state, and re-verification commands cleanly cold.
- **Stage 3 Auto-Tightening:** Round 1 caught one overstated `"100% verified"` claim against raw script output and one missing output file; tightened Markdown and passed cleanly on Round 2 (`Body fingerprint (16-hex LF): a1b2c3d4e5f60718`).

Conversation left untouched—click **Delete** whenever you're ready.
```

*(When `SAFE_AFTER_SAVING_ASSETS` fires instead, **Must download/copy before deleting** is placed directly under the verdict—above **Already saved on disk**—so required downloads are impossible to reflex-skip.)*

---

## Tip: Protect Third-Party Model Quota (Claude / GPT)

Long conversations re-send the full chat history on every turn. If you worked in a third-party partner model (such as Claude or GPT):

1. **Switch the chat model selector to a first-party Gemini model *before* typing `/finalize`.** Because `/finalize` reads `transcript.jsonl` directly from disk, Gemini sees 100% of the conversation without spending extra partner-model quota.
2. **Stage 3 automatically defaults to `auditor_model: "pro"`** (Antigravity's frontier reasoning tier—upgrading lightweight `flash` sessions and decoupling auditor tier from the chat's active selector; you can inspect each auditor's child `transcript.jsonl` `"model"` field to confirm what tier resolved), enforces a configurable `max_tokens: 3_000_000` budget cap per round (covering cached prefix reads), enforces a soft visual spot-check budget (~10–12 key receipt screenshots at low resolution), and compacts large screenshot inventories in host reports—keeping audit cost predictable even on 200+ step, image-heavy chats.

---

## Core Invariants

- **100% hands-off on deletion:** Never calls `DeleteConversation` or `UpdateConversation`.
- **Mandatory Stage 1 pause:** Never edits work files or writes the final handoff without explicit user go-ahead.
- **Read-only auditors & fail-closed ceilings:** Both Stage 3 auditors run on the `research` role (no write/edit tools); errors, timeouts, budget breaches, empty-blocker `safe_to_delete=false` verdicts, or single-auditor runs always fail closed to `NOT_SAFE_TO_DELETE`.
- **Fail-closed storage inventory & format-drift canaries:** Storage read/stat errors, unreadable transcripts, >60-child scan caps, and structural transcript format drift (e.g., shell commands completing with zero recognized exit codes) surface as hard blockers instead of silently shrinking the inventory.
- **Clear disposal boundaries:** Hesitant replies (`"unsure"`, `"yes(?)"`) never count as disposal approval; delegated approval (`"you decide"`) covers only already-transcribed UI screenshots and throwaway `scratch/` files—never unique non-image payloads without verified durable copies.
- **Zero-secret guarantee:** Host-side deterministic scanner blocks 12 high-confidence credential/token families before any `SAFE` verdict can pass.

---

## Regression Tests

Both suites are self-contained, include a redacted real-transcript format fixture (`tests/fixtures/`), and write only to temporary directories:

- **Manifest, bundle, format canaries & Stage 1 extractor (`pwsh`):**
  ```powershell
  pwsh -NoProfile -ExecutionPolicy Bypass -File tests/test_extract.ps1
  ```
- **Stage 3 host logic, fail-closed checks, Stage 1/3 parity, secret scanner, storage compaction & verdict ceilings:**
  ```powershell
  python tests/test_audit_workflow.py
  ```
  *(Also runs directly via Antigravity's `run_workflow` with `ScriptPath` pointing to `tests/test_audit_workflow.py`.)*

---

## License

[MIT](LICENSE) © 2026 kalsolux
