---
name: finalize
description: >-
  Use ONLY when the user explicitly invokes /finalize or explicitly asks at the
  end of a conversation to distill, archive, or formally audit the whole session
  into a durable Markdown record. Do NOT trigger on casual triage questions like
  "safe to delete?", "good to delete?", or "worth finalizing?" (answer those
  directly in 2–4 lines unless the user asks for a full /finalize audit), do NOT
  trigger on mid-task requests to finalize a single code change or document, and
  do NOT trigger when the user asks to review, edit, test, or audit the /finalize
  skill or plugin itself.
---

# Session Finalizer (`/finalize`)

Eliminate false confidence at the end of any conversation—coding, research, writing, planning, or multi-topic—through a strict **3-Stage** process:
1. **Stage 1 — Full-Session Recheck** *(read-only, ALWAYS pauses for user go-ahead)*
2. **Stage 2 — Lossless, Re-Verifiable Distillation** *(writes the permanent Markdown source of truth)*
3. **Stage 3 — Fresh-Context Dual Independent Audit** *(two read-only `research` auditors verify the file; auto-tightens only the Markdown file up to 3 total rounds; host stamps the footer and enforces the verdict)*

Resolve `<skill-dir>` to the directory containing this `SKILL.md` (e.g., global `~/.gemini/config/plugins/session-finalizer/skills/finalize` or workspace `.agents/plugins/session-finalizer/skills/finalize`), and `<BrainDir>` to your `<Artifact Directory Path>` (e.g., `~/.gemini/antigravity/brain/<conversation-id>`, `antigravity-cli`, or `antigravity-ide`).

---

## Non-Negotiable Rules

1. **No silent edits to user work.** Stage 1 is strictly read-only. Never modify project files, code, or existing deliverables behind the user's back.
2. **Always pause after Stage 1.** Even when Stage 1 looks clean, stop and present the concise Pre-Finalization Report so the user can review rough edges, copy out or mark disposable temporary files, confirm the save path, and trigger Stage 2.
3. **Keep chat replies short and glanceable.** Put deep lossless detail inside the Markdown file—not giant chat messages.
4. **Quota & Turn-Batching Discipline:**
   - Batch independent calls in parallel so Stage 1 takes **at most 2 tool rounds**.
   - Stage 3 defaults to **`auditor_model: "pro"`** (decoupled from the active chat model selector; pass `"inherit"` only if explicitly asked) and `max_tokens: 3000000` per round (override via `Args.max_tokens`).
   - When `run_workflow` backgrounds in Stage 3, **end your turn immediately and wait for the reactive wakeup**—never poll with `schedule` or `manage_task`.
5. **Exact Save Locations (unless the user specifies another path):**
   - **No active workspace:** Save directly onto Desktop (`YYYY-MM-DD_<topic-slug>.md`; use Stage 1's resolved `suggestedSaveDir`, never a Desktop subfolder).
   - **Active workspace:** Follow workspace `AGENTS.md` (or vault guide) rules if present; otherwise save in an existing `docs/sessions`, `docs`, `sessions`, or `notes` folder, or cleanly at the workspace root without creating new directories.
   - **Collision vs. in-place re-finalize:** Inspect lines 1–15 via `read_file` first: if `conversation_id` matches `<conversation-id>`, update **in place**; otherwise append a short suffix (`-2` or first 6 chars of `<conversation-id>`).
6. **Never leak raw secrets.** Never copy verbatim keys, tokens, passwords, or credential URLs into Markdown—record only what the secret is and where it lives (redacted), and flag exposed secrets in Stage 1.
7. **Anti-false-confidence lock:**
   - Both auditors (`["transcript", "cold_reader"]`) MUST run together in every Stage 3 round (enforced in code, max 3 rounds).
   - Never issue `SAFE TO DELETE` if `verdict_ceiling != "SAFE_TO_DELETE"` or `audit_incomplete == true`.
   - If `audit_workflow.py` fails, times out, or hits budget, never self-grade—report `NOT SAFE TO DELETE (independent audit incomplete)` and offer to retry Stage 3.
   - If an auditor still flags a disputed item after round 3, keep the honest `verdict_ceiling` and add a concise `Disputed Auditor Finding` note with concrete evidence.
8. **100% hands-off on deletion/archiving.** Never call `DeleteConversation` or `UpdateConversation`. The user always clicks Delete themselves.

---

## Stage 1 — Full-Session Recheck *(Read-Only + Mandatory Pause)*

1. Run [extract_session.py](./scripts/extract_session.py) synchronously via `run_workflow` (`WaitMsBeforeAsync: 10000`, works natively on Windows/macOS/Linux with host-level filesystem access):
   - `ScriptPath`: `<skill-dir>/scripts/extract_session.py`
   - `Description`: `"Stage 1 deterministic session extraction"`
   - `Args`:
     ```json
     {
       "brain_dir": "<BrainDir>",
       "workspace_paths": ["<workspace-if-any>"],
       "skill_dir": "<skill-dir>"
     }
     ```
2. Read `<BrainDir>/scratch/_finalize_stage1_index.md` (consult `<BrainDir>/scratch/_finalize_extract.md` or specific lines of `transcript_full.jsonl` in parallel only when early compacted replies or substantive `[TRUNCATED]` outputs matter).
3. Cross-check for unfinished asks, claims unverified after the final edit (including Section 9 non-zero exits), stranded files in `<BrainDir>` / linked subagent storage / `tempmediaStorage`, uncommitted git changes, exposed secrets, Section 0 `Format-Drift / Parser Canaries`, and Section 2's Read Scope Audit.
4. **PAUSE and present a concise Stage 1 Report** (~12–20 lines max):
   - **Session Scope:** 1–2 lines summarizing the main threads covered.
   - **Rough Edges / Unverified Items:** Bullet list (or `None found`), plus a 1-line note if Read Scope Audit flagged outside-workspace or non-upload media reads.
   - **Files Inside Conversation Storage:** Separate top-level artifacts, `.user_uploaded/` attachments, `scratch/` files, and linked subagent/media storage (note `@[Side question]` / `@[conversation:...]` peer chats only as separate chats). Include clickable `file://` folder links from Section 2 so the user can open/copy anything out right away in an optional **Stage 1.5** step before Stage 2—or confirm which files/folders (`"scratch/"`, `".user_uploaded/"`) are **disposable** (note: marking `.user_uploaded/` disposable skips download/archival flagging while still allowing targeted accuracy spot-checks, so only approve if originals exist locally or untranscribed visuals aren't needed).
   - **Worth Distilling? + Proposed Save Path:** Offer skipping Stages 2–3 when a short/routine chat already lives durably on disk; otherwise propose the exact save path per Rule 5.
   - **Next Step Prompt:** Ask whether to skip, run optional Stage 1.5 fixes/copy-outs first, change the save path, or seal & audit now.
   - **STOP HERE.** Do not run Stage 2 until the user responds.

---

## Stage 2 — Lossless, Re-Verifiable Distillation *(Create the File)*

Once the user gives the go-ahead (and after any approved Stage 1.5 fixes/copy-outs finish):

1. **Batch in parallel:** Re-run `extract_session.py` via `run_workflow` (`WaitMsBeforeAsync: 10000`) so `_finalize_extract.md` includes the user's Stage 1 reply and any Stage 1.5 changes (Stage 3 fails fast on stale extracts), read [output-template.md](./references/output-template.md), and check for target-path collision with `read_file` (`StartLine: 1, EndLine: 15`).
2. Write the permanent Markdown file with `write_file`:
   - **Exclude `/finalize` self-mechanics** (don't narrate Stage 1/3 internals; DO record the user's Stage 1 decisions and accepted open loops).
   - **Top Layer (10-second human glance):** Title, metadata, `At a Glance`, `Deliverables & Where They Live` (include this Markdown file under durable files; if **>10** undownloaded files remain, keep a grouped folder+count summary at top and list items in `## Appendix: Ephemeral File Inventory`), and `For a Future AI Picking This Up`.
   - **Deep Layer (Lossless & Re-Verifiable):** Preserve pivots, constraints, rejected alternatives + *why*, and meta-commentary; strictly separate **Verified Facts** (with **Observed Evidence** + **How to Re-Verify**) from **Unverified Claims & Assumptions**; redact secrets; include non-reconstructible IDs/paths/commands/quotes, Open Loops, and a Thread Index if multi-topic.

---

## Stage 3 — Fresh-Context Dual Independent Audit

Immediately after writing the Markdown file:

1. Run [audit_workflow.py](./scripts/audit_workflow.py) via `run_workflow` (leave default async wait and end your turn to await the reactive wakeup):
   - `ScriptPath`: `<skill-dir>/scripts/audit_workflow.py`
   - `Description`: `"Stage 3 independent dual audit of finalized session Markdown"`
   - `Args`:
     ```json
     {
       "markdown_path": "<absolute path to saved .md file>",
       "extract_path": "<BrainDir>/scratch/_finalize_extract.md",
       "transcript_path": "<BrainDir>/.system_generated/logs/transcript.jsonl",
       "transcript_full_path": "<BrainDir>/.system_generated/logs/transcript_full.jsonl",
       "brain_dir": "<BrainDir>",
       "workspace_paths": ["<workspace-if-any>"],
       "skill_dir": "<skill-dir>",
       "user_accepted_open_loops": "<concise summary of open loops user approved in Stage 1, or 'None'>",
       "user_disposable_files": ["<ONLY files or subfolders like 'scratch/' or '.user_uploaded/' the user clearly approved in Stage 1; root '.' is rejected>"],
       "auditors": ["transcript", "cold_reader"],
       "round_num": 1
     }
     ```
   - **Disposable boundary:** Treat hedged replies (`"unsure"`, `"yes(?)"`, `"maybe"`) as **NOT approved**. Delegation (`"you decide"`) covers only already-transcribed UI screenshots and throwaway `scratch/` files—never unique non-image payloads without a verified durable copy.
2. Inspect the JSON result: `verdict_ceiling`, `verdict_display`, `audit_skipped_preflight`, `audit_incomplete`, `body_fingerprint`, `stamp_result`, `auditor_observability` (per-auditor `conversation_id`, resolved `model`, and token breakdown), `handoff_caveats`, `host_blockers`, `host_protected_assets`, `download_asset_folders`, `verified_durable_copies`, and both auditors' findings.
3. **Bounded Auto-Tighten Loop (max 3 rounds total, enforced in code; ONLY edit the Markdown file):**
   - If `audit_skipped_preflight` is `true` (0 LLM tokens spent), fix the pre-flight cause first (e.g., re-run `extract_session.py` for a stale extract, move Markdown out of ephemeral brain storage, narrow `user_disposable_files`) before retrying.
   - If an auditor returned `safe_to_delete=false` with zero findings, retry Stage 3 without editing Markdown. If `unapproved_disposables` fired, remove those entries from `user_disposable_files` and disclose any stranded items in Markdown.
   - For **Markdown-fixable gaps** (omissions, unclear phrasing, missing re-verification steps, misclassified claims, unredacted secrets, or `unlisted_stranded_assets`), edit **ONLY the Markdown file** and re-run `audit_workflow.py` with `round_num: 2` (and `3` at most), always passing both `["transcript", "cold_reader"]`.
   - For **underlying work blockers** or remaining `assets_requiring_download` / `host_protected_assets`, do **NOT** touch project files or copy assets in Stage 3; keep them honestly disclosed and surface them in the verdict.
4. **Host-Side Atomic Audit Stamp:** `audit_workflow.py` automatically and atomically writes/replaces ONLY the trailing `<!-- finalize-audit-stamp -->` footer after re-verifying `body_fingerprint`—do **NOT** spend an extra turn editing the Markdown file to stamp it manually (only inspect `stamp_result.written` to confirm it succeeded).

---

## Final Output — Honest Verdict + Deliverables Checklist

Present a concise, glanceable closing summary (never auto-delete or archive):

1. **Verdict** — Strictly obey `verdict_ceiling` and `verdict_display`:
   - **`SAFE TO DELETE`** *(only when `verdict_ceiling == "SAFE_TO_DELETE"`, `audit_incomplete == false`, and zero open loops / unverified claims)*
   - **`SAFE TO DELETE (OPEN ITEMS RECORDED)`** *(when `verdict_ceiling == "SAFE_TO_DELETE"` and `handoff_caveats` detects recorded open loops or unverified claims)*
   - **`SAFE TO DELETE ONLY AFTER DOWNLOADING/SAVING LISTED ITEMS`** *(when `verdict_ceiling == "SAFE_AFTER_SAVING_ASSETS"` and `audit_incomplete == false`)*
   - **`NOT SAFE TO DELETE`** *(when `verdict_ceiling == "NOT_SAFE_TO_DELETE"` or `audit_incomplete == true`, listing every blocking reason verbatim)*
   - **Caveats line:** When `handoff_caveats.caveats_summary` is non-empty, print it right under the verdict with 1–3 brief bullets naming the key open/unverified items.
2. **Deliverables Checklist:**
   - **When `verdict_ceiling == "SAFE_AFTER_SAVING_ASSETS"`:** Put **Must download/copy before deleting** FIRST—directly under the verdict—with exact listed items AND clickable `file://` folder links from `download_asset_folders` so the user can open each folder in 1 click before deleting.
   - **Already saved on disk:** Clickable `file://` link to the finalized Markdown file + durable project/output files *(deleting the chat will NOT delete these)*.
   - **Must download/copy before deleting** *(when empty)*: Explicitly confirm *"Nothing else needs to be downloaded—every deliverable is already saved durably on disk."*
3. **Audit Receipts (3–5 short bullets):**
   - What both reviewers verified (citing resolved `model` from `auditor_observability` when available).
   - What was auto-tightened across rounds (or `"Passed cleanly on Round 1"`), plus confirmation of the host-written audit stamp (`body_fingerprint`).
   - Substantive `minor_suggestions` (1 bullet, or omit) and any disputed findings.
4. Remind briefly that the conversation was left untouched so the user can click Delete whenever ready.
