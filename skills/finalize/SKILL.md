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
3. **Stage 3 — Fresh-Context Dual Independent Audit** *(two read-only `research` auditors verify the file; auto-tightens only the Markdown file up to 2 rounds; delivers an honest verdict + deliverables checklist)*

Resolve `<skill-dir>` to the directory containing this `SKILL.md` (default global path: `~/.gemini/config/plugins/session-finalizer/skills/finalize`).

---

## Non-Negotiable Rules

1. **No silent edits to user work.** Stage 1 is strictly read-only. Never modify project files, code, or existing deliverables behind the user's back.
2. **Always pause after Stage 1.** Even if Stage 1 looks completely clean, stop and present the concise Pre-Finalization Report so the user can review rough edges, catch anything missed, confirm disposable scratch files, confirm the save path, and explicitly trigger Stage 2.
3. **Keep chat replies short and glanceable.** Put deep lossless detail inside the Markdown file—not in giant chat messages.
4. **Quota & Turn-Batching Discipline (critical on long conversations):**
   - Every extra turn on a long conversation re-sends the entire chat context. Batch independent `read_file` / `run_command` calls in parallel so Stage 1 takes **at most 2 tool rounds**.
   - Stage 3's `audit_workflow.py` defaults to **`auditor_model: "pro"`** (Antigravity's frontier reasoning tier—upgrading lightweight `flash` sessions and decoupling auditor tier from the active chat model; switch the chat selector to Gemini before invoking `/finalize` if you want to conserve partner-model quota on long histories, and verify the resolved model in auditor transcripts if needed). Pass `auditor_model: "inherit"` **only** if the user explicitly asks to audit with the session's exact model. Stage 3 also enforces a default `max_tokens: 3000000` budget cap per round (counting cached prefix reads; override via `Args.max_tokens` if needed).
   - When `run_workflow` backgrounds in Stage 3, **end your turn immediately and wait for the reactive system wakeup**—never burn turns polling with `schedule` or `manage_task`.
5. **Exact Save Locations (unless the user specifies another path):**
   - **No active workspace:** Save directly onto Desktop (`%USERPROFILE%\Desktop\YYYY-MM-DD_<topic-slug>.md` on Windows, `~/Desktop/YYYY-MM-DD_<topic-slug>.md` on macOS/Linux). Do **NOT** create a subfolder on Desktop.
   - **Active workspace:** If the workspace's `AGENTS.md` (or vault guide) specifies a destination and frontmatter schema for `/finalize` or session records, follow it; otherwise save in an existing docs/notes/sessions folder (`docs/sessions`, `docs`, `sessions`, `notes`), or cleanly at the workspace root. Do **NOT** create a new nested directory unless requested.
   - **Collision vs. in-place re-finalize:** If the target filename already exists, inspect its top lines first: if its `conversation_id` (YAML frontmatter) or `Conversation ID` matches `<conversation-id>`, update it **in place**; if it belongs to a *different* session or topic, append a short suffix (e.g. `-2` or first 6 chars of `<conversation-id>`).
6. **Never leak raw secrets.** Never copy verbatim API keys, tokens, passwords, or credentials into the Markdown file. Record what the secret is and where it lives (redacted), and flag any exposed secret in Stage 1.
7. **Anti-false-confidence lock:**
   - Both auditors (`["transcript", "cold_reader"]`) MUST run together in every Stage 3 round.
   - You are strictly forbidden from issuing `SAFE TO DELETE` if `audit_workflow.py` returns `verdict_ceiling != "SAFE_TO_DELETE"` or `audit_incomplete == true`.
   - If `audit_workflow.py` errors, times out, or hits budget, NEVER fall back to self-grading—report `NOT SAFE TO DELETE (independent audit incomplete)` and offer to retry Stage 3.
   - If after 2 repair rounds an auditor still flags an item you believe is a false positive, keep the honest `verdict_ceiling` (do **not** upgrade to `SAFE TO DELETE`), and include a brief `Disputed Auditor Finding` note with concrete evidence so the user can judge for themselves.
8. **100% hands-off on deletion/archiving.** Never call `DeleteConversation` or `UpdateConversation`. The user always clicks Delete themselves.

---

## Stage 1 — Full-Session Recheck *(Read-Only + Mandatory Pause)*

1. Locate this conversation's `<BrainDir>` (your `<Artifact Directory Path>`, e.g. `C:\Users\<username>\.gemini\antigravity\brain\<conversation-id>`) and primary active workspace path (if any).
2. Run the deterministic extractor script ([extract_session.ps1](./scripts/extract_session.ps1)) so early or compacted turns, Q&A answers, command outputs, git status, and linked child-agent storage are inspected:
   - **Windows / PowerShell 7 (`pwsh`):**
     ```powershell
     pwsh -NoProfile -ExecutionPolicy Bypass -File "<skill-dir>/scripts/extract_session.ps1" -BrainDir "<Artifact Directory Path>" -WorkspacePath "<primary-workspace-or-semicolon-separated-workspaces-or-empty>"
     ```
   - *(macOS/Linux fallback: `v0.5.1` targets Windows / PowerShell 7; if `pwsh` is unavailable on macOS/Linux, read `transcript.jsonl`, inspect `<BrainDir>` excluding `.system_generated` and `.tempmediaStorage`, and write `<BrainDir>/scratch/_finalize_extract.md` with the same sections.)*
3. Read `<BrainDir>/scratch/_finalize_stage1_index.md` (the compact Stage 1 index—usually fits in one `read_file` call even on very long chats; consult `<BrainDir>/scratch/_finalize_extract.md` or spot-check specific lines of `transcript_full.jsonl` in parallel only if early compacted replies or substantive `[TRUNCATED]` outputs matter).
4. Cross-check the entire session for:
   - Unfinished user requests, contradictions, or rough edges
   - Claims or edits **not** empirically verified after the final change (including non-zero command exits in Section 9)
   - Files stranded **only** inside `<BrainDir>`, linked child-agent storage, or `tempmediaStorage` that would be lost or orphaned if the chat is deleted (note any obvious throwaway probe scripts so the user can confirm they are disposable)
   - Uncommitted/untracked workspace changes (if in a git repo), exposed secrets, any `## 0. Format-Drift / Parser Canaries` warnings, or any outside-workspace / non-upload media `read_file` paths flagged in Section 2's Read Scope Audit
5. **PAUSE and present a concise, glanceable Stage 1 Report** (~12–20 lines max):
   - **Session Scope:** 1–2 lines summarizing the main threads covered.
   - **Rough Edges / Unverified Items:** Bullet list (or `None found`). Include a 1-line note if Section 2's Read Scope Audit flagged any outside-workspace or non-upload media `read_file` paths.
   - **Files Inside Conversation Storage:** Any non-system files in `<BrainDir>` (separating deliverables, `.user_uploaded` pasted screenshots/attachments, and scratch files; internal `.tempmediaStorage` read-cache copies are already excluded) or real linked subagent/media storage (mention any `@[Side question]` or `@[conversation:...]` peer chats only as separate chats, not children of this one). Ask concisely whether `.user_uploaded/` and `scratch/` can be treated as **disposable** (note that whole folders like `".user_uploaded/"` or `"scratch/"` can be marked disposable, **and** note that marking `.user_uploaded/` disposable skips download/archival flagging—Stage 3 auditors may still spot-check key screenshots for accuracy, without archiving them, so only approve `.user_uploaded/` if local originals exist or untranscribed visual details aren't needed), or whether specific files should be flagged to copy out before deletion (or `None`).
   - **Worth Distilling? + Proposed Save Path:** Give an honest 1-line take if the session was short/routine and everything important already lives durably on disk (explicitly offer skipping Stages 2–3 when a Markdown handoff isn't needed); otherwise propose the exact save path following Rule 5.
   - **Next Step Prompt:** Ask concisely for the user's go-ahead—whether to skip finalizing, fix/verify/move anything first, change the save path, or seal & audit now.
   - **STOP HERE.** Do not run Stage 2 until the user responds.

---

## Stage 2 — Lossless, Re-Verifiable Distillation *(Create the File)*

Once the user gives the go-ahead:

1. **Batch in parallel (AFTER any Stage 1.5 fixes/commands finish):** Re-run `extract_session.ps1` so `_finalize_extract.md` is fresh and includes the user's Stage 1 checkpoint reply plus any approved fixes/commands (Stage 3 deterministically blocks on stale extracts!) AND read [output-template.md](./references/output-template.md) (plus check if the target save path already exists using `read_file` with `StartLine: 1, EndLine: 15`, not shell `Test-Path`).
2. Write the permanent Markdown file to the confirmed durable destination using `write_file`:
   - **Exclude `/finalize` self-mechanics** (don't narrate Stage 1's internal script calls or Stage 3's host/audit checks—frame live disk checks naturally as facts to verify—but DO reflect the user's Stage 1 decisions and accepted open loops).
   - **Top Layer (Human Glance):** Clear title, metadata, 3–5 bullet `At a Glance`, explicit `Deliverables & Where They Live` (including this finalized Markdown file itself under durable disk files, plus anything still inside conversation storage to download/copy—if **>10** undownloaded files remain, keep `Deliverables & Where They Live` as a short grouped summary and place itemized file paths in an `## Appendix: Ephemeral File Inventory` at the bottom so the top stays a 10-second human glance!), and `For a Future AI Picking This Up`.
   - **Deep Layer (Lossless & Re-Verifiable — Zero Legalistic Bloat):**
     - Preserve history, pivots, user preferences/constraints, rejected alternatives + *why*, and valuable meta-commentary.
     - Strictly separate **Verified Facts** (each paired with **Observed Evidence** AND **How to Re-Verify**—exact command, file+lines, URL/source, or check) from **Unverified Claims & Assumptions**. Keep caveats concrete and high-signal—do not pad with defensive legalistic boilerplate.
     - Redact any secrets; include non-reconstructible snippets/IDs/paths/quotes, all Open Loops, and a Thread Index if multi-topic.

---

## Stage 3 — Fresh-Context Dual Independent Audit

Immediately after writing the Markdown file:

1. Run [audit_workflow.py](./scripts/audit_workflow.py) via `run_workflow` (do not set `WaitMsBeforeAsync` above default or poll afterward—let it finish and wake you up):
   - `ScriptPath`: absolute path to `<skill-dir>/scripts/audit_workflow.py`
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
       "user_accepted_open_loops": "<concise summary of open loops user approved in Stage 1, or 'None'>",
       "user_disposable_files": ["<ONLY files or specific subfolders like 'scratch/' or '.user_uploaded/' the user actually approved disposable in Stage 1—Transcript Auditor verifies this against the transcript, and root '.' is rejected>"],
       "auditors": ["transcript", "cold_reader"],
       "round_num": 1
     }
     ```
   - **Disposable approval boundary:** Treat hesitant or hedged replies (e.g., `"unsure"`, `"yes(?)"`, `"maybe"`) as **NOT approved**. Explicit delegation (e.g., `"you decide"`) covers only already-transcribed UI screenshots and throwaway `scratch/` files—never unique non-image payloads (`.txt`, `.pdf`, scripts, exports) lacking a verified durable copy on disk.
2. Inspect the JSON output (`verdict_ceiling`, `verdict_display`, `handoff_caveats`, `audit_incomplete`, `body_fingerprint`, `host_blockers`—which includes extract freshness, format-drift canaries, fail-closed storage/inventory errors, empty-blocker auditor checks, expanded secret scanning, and broad-disposable checks—`host_protected_assets`, `verified_durable_copies`, plus both auditors' findings including `unapproved_disposables`, `unlisted_stranded_assets`, and `assets_requiring_download`).
3. **Bounded Auto-Tighten Loop (maximum 2 repair rounds, ONLY on the Markdown file):**
   - If `host_blockers` reports a stale `_finalize_extract.md`, re-run `extract_session.ps1` first before re-running Stage 3. If `host_blockers` reports an auditor returning `safe_to_delete=false` with zero listed findings, re-run Stage 3 without editing the Markdown (counts against the 2-repair-round cap). If `unapproved_disposables` flags entries the user didn't actually approve, remove them from `user_disposable_files` and list any resulting stranded items in the Markdown.
   - If the auditors or `host_blockers` flag **Markdown-fixable gaps** (omitted context, unclear cold-reader phrasing, missing re-verification steps, misclassified verified vs. unverified claims, unredacted secrets, or `unlisted_stranded_assets` missing from `"Still inside this conversation"`):
     - Edit **ONLY the distilled Markdown file** to fix every reported issue (NEVER touch project code/work files silently).
     - Re-run `audit_workflow.py` with `round_num: 2` (and `round_num: 3` at most if a second repair was needed), **always passing both `["transcript", "cold_reader"]`**.
   - If an auditor flags an **actual underlying work blocker** (e.g. an unverified code change) or **remaining `assets_requiring_download` / `host_protected_assets`** (unapproved non-scratch artifacts, uploads, or child deliverables lacking a SHA-256-verified durable copy on disk): do **NOT** touch project files; keep them accurately disclosed in the Markdown and surface them in the final verdict (`SAFE_AFTER_SAVING_ASSETS` if only downloads remain, else `NOT_SAFE_TO_DELETE`).
4. **Append the Audit Stamp Footer:** Once the final audit round finishes, append (or replace any existing `<!-- finalize-audit-stamp -->` block at the very bottom of the Markdown file) with:
   ```markdown
   <!-- finalize-audit-stamp -->
   ---
   *Finalization Audit: `<verdict_ceiling>` | Audited: YYYY-MM-DD | Rounds: `<N>` | Auditor tier: `<auditor_model>` | Body fingerprint (16-hex LF): `<body_fingerprint>`*
   ```
   *(Because `audit_workflow.py` strips only a trailing `<!-- finalize-audit-stamp -->` footer at the very end of the file via `STAMP_FOOTER_RE`, inline mentions inside the body are never truncated and `<body_fingerprint>` is a compact 16-hex LF-normalized SHA-256 fingerprint of the body above the stamp, ignoring CRLF/LF and trailing whitespace differences.)*

---

## Final Output — Honest Verdict + Deliverables Checklist

Present a **concise, balanced** closing summary (critical facts immediately glanceable without drowning in detail—the Markdown file itself holds the complete self-contained record; never auto-delete or archive):

1. **Verdict** — Must strictly obey `verdict_ceiling` and `verdict_display` from the final `audit_workflow.py` run:
   - **`SAFE TO DELETE`** *(ONLY when `verdict_ceiling == "SAFE_TO_DELETE"`, `audit_incomplete` is `false`, and zero open loops / unverified claims are recorded)*
   - **`SAFE TO DELETE (OPEN ITEMS RECORDED)`** *(when `verdict_ceiling == "SAFE_TO_DELETE"` and `audit_incomplete` is `false`, but `handoff_caveats` detects open loops or unverified claims inside the handoff—chat is genuinely safe to delete without data loss, while clearly signaling open/unverified items)*
   - **`SAFE TO DELETE ONLY AFTER DOWNLOADING/SAVING LISTED ITEMS`** *(when `verdict_ceiling == "SAFE_AFTER_SAVING_ASSETS"` and `audit_incomplete` is `false`)*
   - **`NOT SAFE TO DELETE`** *(when `verdict_ceiling == "NOT_SAFE_TO_DELETE"` or `audit_incomplete` is `true`, listing every remaining blocking reason verbatim)*
   - **Caveats line (when `handoff_caveats.caveats_summary` is non-empty):** Print the host-computed 1-line summary right under the verdict (e.g. `Recorded inside handoff: 2 open loops · 1 unverified claim · 3 uncommitted git files`), followed by at most **1–3 short bullets** naming the key open loops / unverified items so deleting without opening the file still carries zero surprises.
2. **Deliverables Checklist:**
   - **Order when `verdict_ceiling == "SAFE_AFTER_SAVING_ASSETS"`:** Put **Must download/copy before deleting** FIRST—directly under the verdict (and caveats line, if any), *above* **Already saved on disk**—so required downloads cannot be skipped on reflex.
   - **Already saved on disk:** Clickable `file://` link to the finalized Markdown file + any durable project/output files from the session *(noting that deleting the chat will NOT delete files saved on disk)*.
   - **Must download/copy before deleting:** Exact list of any remaining items from `assets_requiring_download` / `host_protected_assets`, **OR** explicitly confirm: *"Nothing else needs to be downloaded—every deliverable is already saved durably on disk."*
3. **Audit Receipts (3–5 short bullets):**
   - What the **Transcript Fidelity Auditor** and **Cold-Reader & Reality Auditor** verified.
   - Anything they caught and auto-tightened during Stage 3 (or `"Passed cleanly on Round 1"`).
   - Any substantive `minor_suggestions` (1 short bullet, or omit if none) and any disputed findings.
4. Remind briefly that you left the conversation untouched so they can click Delete whenever ready.
