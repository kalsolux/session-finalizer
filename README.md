# <img src="assets/logo.svg" width="28" alt="" /> Session Finalizer (`/finalize`)

Turn a long Antigravity chat into a verifiable Markdown record and check whether it's safe to delete the conversation.

Works natively across **Windows, macOS, and Linux** via Antigravity's built-in `run_workflow` Python runtime—no PowerShell or separate system Python install required.

---

## Install

Requires Antigravity (with `run_workflow`) and Git *(optional, enables dirty-file and diff checks)*.

**Global install (Windows PowerShell):**
```powershell
git clone https://github.com/kalsolux/session-finalizer.git "$HOME\.gemini\config\plugins\session-finalizer"
```

**Global install (macOS / Linux):**
```bash
git clone https://github.com/kalsolux/session-finalizer.git "$HOME/.gemini/config/plugins/session-finalizer"
```

You can also install per-workspace under `.agents/plugins/session-finalizer`. Reload Antigravity if needed and make sure **Session Finalizer** is enabled in the Plugins Manager. To update later, run `git pull` in the plugin directory.

---

## Usage

1. Run **`/finalize`** at the end of a substantial session.
2. Review the **Stage 1 report** (open items, files trapped in chat storage with clickable `file://` folder links, read-scope check, and proposed save path). Reply with any optional Stage 1.5 fixes or copy-outs, which temporary folders are safe to drop, and your go-ahead.
3. The plugin writes the Markdown record, runs host checks and two independent read-only audits, atomically stamps the file on the host, and prints a **verdict and checklist**.
4. Copy out any files listed under **Must download/copy before deleting** (using the clickable `file://` folder links), then delete the chat yourself.

**Picking up later:** Open a new chat and reference the saved `.md` file to continue where you left off.

**Where files are saved:**
- **No workspace open:** Your **Desktop** (`YYYY-MM-DD_<topic-slug>.md`, resolving OneDrive/XDG Desktop paths cleanly).
- **Workspace open:** Follows your workspace's `AGENTS.md` rules if present; otherwise uses a standard docs/notes folder (`docs/sessions`, `docs`, `sessions`, `notes`) or the workspace root.
- **Running `/finalize` again on the same chat:** Updates the existing file in place.

---

## Why not just ask for a summary?

Asking a long chat to summarize itself and confirm it's safe to delete misses a few things:

- Early messages get compacted away, so failed commands and dead ends disappear.
- Files sitting inside temporary chat storage look "saved" even though deleting the chat removes them.
- The same conversation grades its own summary, which leans optimistic.

`/finalize` reads the full transcript from disk, checks real file paths, git status, duplicate copies, and secrets, and asks **two independent, read-only reviewers** to audit the result starting from `NOT SAFE TO DELETE`.

---

## How it works

```mermaid
flowchart TD
    U(["/finalize"]) --> S1["1. Extract transcript, git & chat storage (extract_session.py)"]
    S1 --> P{"Pause for your confirmation"}
    P -- "Skip" --> D1(["Done — nothing written"])
    P -- "Fix / copy out first" --> F["Optional Stage 1.5 fixes or copy-outs"] --> S2
    P -- "Proceed" --> S2["2. Write Markdown record"]
    S2 --> G{"3a. Pre-flight fail-fast gate (0 LLM tokens)"}
    G -- "Fatal pre-flight blocker" --> V
    G -- "Pass" --> A1["Transcript reviewer (read-only)"]
    G -- "Pass" --> A2["Cold-reader reviewer (read-only)"]
    A1 --> ST["3b. Enforce verdict & atomically stamp footer on host"]
    A2 --> ST
    ST --> V["Final verdict & checklist"]
    V -- "Fixable Markdown gap (max 3 rounds)" --> T["Tighten Markdown only"] --> G
    V -- "Done" --> DEL(["You click Delete when ready"])
```

1. **Recheck & pause** ([`extract_session.py`](skills/finalize/scripts/extract_session.py) + [`finalize_core.py`](skills/finalize/scripts/finalize_core.py)): Runs synchronously on the host via `run_workflow` across Windows, macOS, and Linux. Parses the full transcript from disk, checks git and depth-2 child-agent storage, flags unexpected `read_file` paths, runs format-drift parser canaries, and pauses with clickable `file://` folder links before anything is written.
2. **Write the record** ([`output-template.md`](skills/finalize/references/output-template.md)): Saves a 10-second human overview at the top, followed by decisions, pivots, rejected approaches, empirically re-verifiable facts, redacted secrets, and open loops.
3. **Fail-fast gate, dual audit & host stamp** ([`audit_workflow.py`](skills/finalize/scripts/audit_workflow.py)): Rejects fatal pre-flight issues (stale extract, Markdown inside ephemeral brain storage, broad disposables, broken parser canaries, invalid round bounds) at **0 LLM tokens** before launching two read-only `research` reviewers (`pro` tier by default) with per-auditor token & resolved-model observability. Tightens *only* the Markdown file across up to 3 rounds, atomically stamps the trailing `<!-- finalize-audit-stamp -->` footer on the host after re-verifying `body_fingerprint`, and returns `SAFE_TO_DELETE`, `SAFE_AFTER_SAVING_ASSETS`, or `NOT_SAFE_TO_DELETE`.

---

## What you get

### 1. A saved Markdown record *(snippet)*

```markdown
## At a Glance
- **Outcome:** Schema migration script validated on staging fixture; rollback pending.
- **Key decision:** Kept legacy columns read-only for one release instead of dropping in place.
- **Open loops:** Run rollback on staging · Benchmark at 10k rows (only tested at 500).

## Decisions & Pivots
- Tried in-place `ALTER TABLE` first; hit table locks in `tests/migrate.py` and switched to dual-write.

## Verification
- Re-run: `python scripts/verify_migration.py`

<!-- finalize-audit-stamp -->
---
*Finalization Audit: `SAFE_TO_DELETE` | Audited: 2026-12-30 | Rounds: `2` | Auditor tier: `pro` | Body fingerprint (16-hex LF): `a1b2c3d4e5f60718`*
```

### 2. Delete-readiness verdict

```markdown
### Verdict: `SAFE TO DELETE (OPEN ITEMS RECORDED)`
Recorded inside handoff: 2 open loops · 1 unverified claim · 1 uncommitted git file
- Run the rollback script on staging before dropping the legacy schema
- Benchmark query latency at 10k concurrent rows (only tested at 500)

### Deliverables Checklist
- **Already saved on disk** *(safe—deleting this chat will NOT delete these)*:
  - `2026-12-30_schema-migration-audit.md` — Finalized session record
  - `scripts/verify_migration.py` — Verification helper
- **Must download/copy before deleting:**
  - Nothing else needs to be downloaded—every deliverable is saved durably.

### Audit Receipts
- **Transcript Fidelity Reviewer (`pro`):** Confirmed decisions, pivots, and disposal approval for `.user_uploaded/` screenshots.
- **Cold-Reader & Reality Reviewer (`pro`):** Confirmed durable paths, git state, and re-verification steps cold.
- **Auto-tightening & host stamp:** Caught one overstated claim and one missing path in round 1; passed and atomically stamped in round 2 (`Body fingerprint: a1b2c3d4e5f60718`).

Conversation left untouched—click **Delete** whenever you're ready.
```

*(Example values and fingerprint above are illustrative; the host-written stamp records the verdict ceiling, e.g. `SAFE_TO_DELETE`, even when open items are noted in the display heading.)*

If `SAFE_AFTER_SAVING_ASSETS` is returned instead, **Must download/copy before deleting** moves above **Already saved on disk** at the top of the checklist alongside clickable `file://` folder links.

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
- **No silent edits:** Stage 1 always pauses before writing the record, and Stage 3 only edits the Markdown file (never your code or stranded assets).
- **Fail-closed checks & host stamping:** Reviewers use Antigravity's read-only `research` agent type (`pro` tier by default; runtime-enforced read-only, no network) with default caps of **`3,000,000` tokens/round** (counting cached prefix reads, max 3 rounds enforced in code, 4 agents, 30 min/round) and a soft budget of **~10–12 low-res image spot-checks**. Fatal pre-flight issues fail fast at 0 LLM tokens, protected non-scratch assets use full-path boundary matching, and the host atomically writes the audit stamp only after verifying `body_fingerprint` hasn't changed mid-audit.
- **What `SAFE_TO_DELETE` means:** It means no blocking gaps, detected secrets, or unverified stranded assets turned up in the host checks and two reviews—not a mathematical guarantee. The main agent still supplies `user_disposable_files` (cross-checked by the transcript reviewer against your Stage 1 reply) and relays the final checklist.
- **Pattern-based secret scan:** Deterministic checks cover PEM blocks, OpenAI/Anthropic/Stripe/GitHub/Google/GOCSPX/GitLab/Supabase/AWS/Slack/age/HuggingFace/npm/PyPI/SendGrid tokens, JWTs, DB & HTTP(S) basic-auth URLs, bearer headers, and entropy-filtered `API_KEY=` / `*_API_KEY=` / YAML / JSON / env `password:` / `token:` / `client_secret:` assignments. Regexes still cannot catch every custom secret format, so skim the saved Markdown before committing or sharing it.
- **Cautious disposal rules:** Ambiguous replies never approve discarding files, and unique non-image files require a verified durable copy.

---

## FAQ

- **Does this work on macOS and Linux?** Yes. As of `v0.6.0`, both Stage 1 (`extract_session.py`) and Stage 3 (`audit_workflow.py`) share a zero-dependency Python core executed via Antigravity's `run_workflow` runtime—no PowerShell or system Python required.
- **Why not just keep old chats?** If that works for you, skip this. `/finalize` is for pruning long threads without losing decisions or stranded files, or saving a portable Markdown record in your repo.
- **How heavy is Stage 3 on tokens?** Both reviewers are fresh-context and read from disk instead of inheriting your active chat history. Fatal pre-flight errors short-circuit at 0 LLM tokens, and the caps in **Safeguards** are hard ceilings rather than typical usage (override with `Args.max_tokens`).
- **What if I want zero-risk preservation before deleting?** Back up the raw conversation folder (`transcript_full.jsonl`, `.user_uploaded/`, artifacts, and linked child outputs) to a local folder **outside Git** first—raw transcripts can contain secrets. `/finalize` is built for clean, readable handoffs rather than replacing a raw backup.
- **Why did I get `NOT_SAFE_TO_DELETE` even though the notes look complete?** A host check likely failed closed. Check `host_blockers` / `preflight_blockers` for a stale extract, secret match, unreadable path or child storage, parser sanity check failure, mid-audit body change, or reviewer timeout/budget limit.

---

## Tests

Both zero-dependency Python test suites run in temporary directories and are executed on **Windows, macOS, and Linux** in GitHub Actions CI:

```bash
# Manifest, bundle, Stage 1 extractor, parallel slot matching & real-transcript fixture
python tests/test_extract_session.py

# Stage 3 host checks, pre-flight fail-fast, atomic stamping, git_state, secrets & contract tests
python tests/test_audit_workflow.py
```

Both suites also run directly inside Antigravity via `run_workflow`.

---

## License

[MIT](LICENSE) © 2026 kalsolux
