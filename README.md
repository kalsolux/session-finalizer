# <img src="assets/logo.svg" width="28" alt="" /> Session Finalizer (`/finalize`)

Turn a long Antigravity chat into a verifiable Markdown record and check whether it's safe to delete the conversation.

Built for **Windows + PowerShell 7 (`pwsh`)**. Stage 3 runs through Antigravity's `run_workflow` runtime. macOS/Linux users can still use the manual fallback in [`SKILL.md`](skills/finalize/SKILL.md).

---

## Install

Requires Antigravity (with `run_workflow`), Windows with **PowerShell 7 (`pwsh`)** on `PATH`, and Git *(optional, enables dirty-file and diff checks)*.

```powershell
git clone https://github.com/kalsolux/session-finalizer.git "$HOME\.gemini\config\plugins\session-finalizer"
```

Reload Antigravity if needed and make sure **Session Finalizer** is enabled in the Plugins Manager. To update later, run `git pull` in that directory.

---

## Usage

1. Run **`/finalize`** at the end of a substantial session.
2. Review the **Stage 1 report** (open items, files trapped in chat storage, read-scope check, and proposed save path). Reply with anything you want fixed first, which temporary folders are safe to drop, and your go-ahead.
3. The plugin writes the Markdown record, verifies it, and prints a **verdict and checklist**.
4. Copy out any files listed under **Must download/copy before deleting**, then delete the chat yourself.

**Picking up later:** Open a new chat and reference the saved `.md` file to continue where you left off.

**Where files are saved:**
- **No workspace open:** Your **Desktop** (`YYYY-MM-DD_<topic-slug>.md`).
- **Workspace open:** Follows your workspace's `AGENTS.md` rules if present; otherwise uses a standard docs/notes folder or the workspace root.
- **Running `/finalize` again on the same chat:** Updates the existing file in place.

---

## Why not just ask for a summary?

Asking a long chat to summarize itself and confirm it's safe to delete misses a few things:

- Early messages get compacted away, so failed commands and dead ends disappear.
- Files sitting inside temporary chat storage look "saved" even though deleting the chat removes them.
- The same conversation grades its own summary, which leans optimistic.

`/finalize` reads the full transcript from disk, checks real file paths, git status, and duplicate copies, and asks **two independent, read-only reviewers** to audit the result starting from `NOT SAFE TO DELETE`.

---

## How it works

```mermaid
flowchart TD
    U(["/finalize"]) --> S1["1. Recheck transcript, git & chat storage"]
    S1 --> P{"Pause for your confirmation"}
    P -- "Skip" --> D1(["Done — nothing written"])
    P -- "Fix first" --> F["User-approved fixes"] --> S2
    P -- "Proceed" --> S2["2. Write Markdown record"]
    S2 --> H["3. Host checks (paths, git, copies, secrets)"]
    H --> A1["Transcript reviewer (read-only)"]
    H --> A2["Cold-reader reviewer (read-only)"]
    A1 --> V["Final verdict & checklist"]
    A2 --> V
    V -- "Fixable gap" --> T["Tighten Markdown only"] --> H
    V -- "Done" --> DEL(["You click Delete when ready"])
```

1. **Recheck & pause** ([`extract_session.ps1`](skills/finalize/scripts/extract_session.ps1)): Parses the full transcript, checks git and child-agent storage, flags any unexpected file reads, and waits for your go-ahead. It also runs parser sanity checks so transcript format changes fail instead of silently dropping data.
2. **Write the record** ([`output-template.md`](skills/finalize/references/output-template.md)): Saves a short overview at the top, followed by decisions, pivots, rejected approaches, verifiable facts, redacted secrets, and open loops.
3. **Audit & stamp** ([`audit_workflow.py`](skills/finalize/scripts/audit_workflow.py)): Checks real disk paths, git state, durable copies, and common secret patterns, then runs two read-only reviewers. If something is missing or overstated, it tightens *only* the Markdown file before stamping it with a 16-hex LF-normalized body fingerprint and returning `SAFE_TO_DELETE`, `SAFE_AFTER_SAVING_ASSETS`, or `NOT_SAFE_TO_DELETE`.

---

## What you get

### 1. A saved Markdown record *(snippet)*

```markdown
## At a Glance
- **Outcome:** Schema migration script validated on staging fixture; rollback pending.
- **Key decision:** Kept legacy columns read-only for one release instead of dropping in place.
- **Open loops:** Run rollback on staging · Benchmark at 10k rows (only tested at 500).

## Decisions & Pivots
- Tried in-place `ALTER TABLE` first; hit table locks in `tests/migrate.ps1` and switched to dual-write.

## Verification
- Re-run: `pwsh scripts/verify_migration.ps1`

<!-- finalize-audit-stamp -->
---
*Finalization Audit: `SAFE_TO_DELETE` | Audited: 2026-12-27 | Rounds: `2` | Auditor tier: `pro` | Body fingerprint (16-hex LF): `a1b2c3d4e5f60718`*
```

### 2. Delete-readiness verdict

```markdown
### Verdict: `SAFE TO DELETE (OPEN ITEMS RECORDED)`
Recorded inside handoff: 2 open loops · 1 unverified claim · 1 uncommitted git file
- Run the rollback script on staging before dropping the legacy schema
- Benchmark query latency at 10k concurrent rows (only tested at 500)

### Deliverables Checklist
- **Already saved on disk** *(safe—deleting this chat will NOT delete these)*:
  - `2026-12-27_schema-migration-audit.md` — Finalized session record
  - `scripts/verify_migration.ps1` — Verification helper
- **Must download/copy before deleting:**
  - Nothing else needs to be downloaded—every deliverable is saved durably.

### Audit Receipts
- **Transcript Fidelity Reviewer (`pro`):** Confirmed decisions, pivots, and disposal approval for `.user_uploaded/` screenshots.
- **Cold-Reader & Reality Reviewer (`pro`):** Confirmed durable paths, git state, and re-verification steps cold.
- **Auto-tightening:** Caught one overstated claim and one missing path in round 1; passed in round 2 (`Body fingerprint: a1b2c3d4e5f60718`).

Conversation left untouched—click **Delete** whenever you're ready.
```

*(Example values and fingerprint above are illustrative; the stamp in the saved file records the verdict ceiling, e.g. `SAFE_TO_DELETE`, even when open items are noted in the display heading.)*

If `SAFE_AFTER_SAVING_ASSETS` is returned instead, **Must download/copy before deleting** moves above **Already saved on disk** at the top of the checklist.

---

## Boundaries

`/finalize` checks whether the summary matches what actually happened. It does not replace live debugging.

| Good fit for `/finalize` | Better handled live |
| :--- | :--- |
| Claims that go further than what commands actually checked | Running new tests, probes, or diagnostics |
| Missing paths or files stuck in temporary chat storage | Executing fixes and checking new runtime behavior |
| Dropped open loops, stranded child-agent files, or leaked secrets | Reviewing binaries, PDFs, videos, or pixel-level screenshots |

- **Use it** after substantial sessions with decisions, research, scripts, or attachments you don't want to lose.
- **Skip it** for quick questions or small committed edits. Casual `"safe to delete?"` questions won't trigger `/finalize`, and Stage 1 will recommend skipping when a record isn't worth writing.

---

## Safeguards

- **No automatic deletion:** The plugin never deletes or modifies a conversation.
- **No silent edits:** Stage 1 always pauses before writing the record, and Stage 3 only edits the Markdown file (never your code).
- **Fail-closed checks:** Reviewers use Antigravity's read-only `research` agent type (`pro` tier by default; runtime-enforced read-only, no network) with default caps of **`3,000,000` tokens/round** (counting cached prefix reads, max 3 rounds, 4 agents, 30 min/round) and a soft budget of **~10–12 low-res image spot-checks**. Errors, timeouts, unreadable storage, parser sanity-check failures, or secret matches block a `SAFE` verdict and return `NOT_SAFE_TO_DELETE`.
- **What `SAFE_TO_DELETE` means:** It means no blocking gaps, detected secrets, or unverified stranded assets turned up in the host checks and two reviews—not a mathematical guarantee. The main agent still supplies `user_disposable_files` (cross-checked by the transcript reviewer against your Stage 1 reply), relays the verdict, and appends the stamp.
- **Pattern-based secret scan:** Deterministic checks cover 12 common formats (provider keys, PEM blocks, JWTs, DB URLs with credentials, bearer tokens, and selected `*_PASSWORD`/`*_SECRET` env assignments). Generic values like `API_KEY=...` or `password: ...` are not caught by regex, so skim the saved Markdown before committing or sharing it.
- **Cautious disposal rules:** Ambiguous replies never approve discarding files, and unique non-image files require a verified durable copy.

---

## FAQ

- **Can I run this on macOS or Linux?** Stage 1's PowerShell script is Windows-only for now. You can use the manual fallback described in [`SKILL.md`](skills/finalize/SKILL.md).
- **Why PowerShell instead of Python for Stage 1?** Stage 1 is a zero-dependency script so it doesn't rely on a system Python install. Stage 3 uses the Python runtime inside Antigravity's `run_workflow`. Cross-platform extraction is planned later.
- **Why not just keep old chats?** If that works for you, skip this. `/finalize` is for pruning long threads without losing decisions or stranded files, or saving a portable Markdown record in your repo.
- **How heavy is Stage 3 on tokens?** Both reviewers are fresh-context and read from disk instead of inheriting your active chat history. The caps in **Safeguards** are hard ceilings, not typical usage (override with `Args.max_tokens`).
- **What if I want zero-risk preservation before deleting?** Back up the raw conversation folder (`transcript_full.jsonl`, `.user_uploaded/`, artifacts, and linked child outputs) to a local folder **outside Git** first—raw transcripts can contain secrets. `/finalize` is built for clean, readable handoffs rather than replacing a raw backup.
- **Why did I get `NOT_SAFE_TO_DELETE` even though the notes look complete?** A host check likely failed closed. Check the output for a secret match, unreadable path or child storage, parser sanity check failure, or reviewer timeout/budget limit.

---

## Tests

Both test suites run in temporary directories:

```powershell
# Manifest, bundle, parser checks & Stage 1 extractor
pwsh -NoProfile -ExecutionPolicy Bypass -File tests/test_extract.ps1

# Stage 3 host checks, fail-closed rules, secret scanning & verdict logic
python tests/test_audit_workflow.py
```

The Python suite can also run directly inside Antigravity via `run_workflow`.

---

## License

[MIT](LICENSE) © 2026 kalsolux
