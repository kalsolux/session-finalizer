# Changelog

All notable changes to **`session-finalizer`** (`/finalize`) are documented in this file.

## [0.5.1] - 2026-12-27
*Fail-closed hardening, format-drift canaries, real-transcript fidelity fixes, and Stage 1/Stage 3 parity.*

### Added
- **Format-drift parser canaries (`extract_session.ps1`, `audit_workflow.py`):** Both Stage 1 (`## 0. Format-Drift / Parser Canaries` + `formatCanaryCount`) and Stage 3 (`check_transcript_canaries()`) now fail loudly when Antigravity's transcript schema stops matching expected patterns (malformed JSON lines, non-empty transcripts with zero recognized `USER_INPUT`/`PLANNER_RESPONSE` entries, tool calls with zero `GENERIC` results, or completed non-self shell commands with zero recognized exit statuses), surfacing as hard `host_blockers` in Stage 3.
- **Configurable Stage 3 `max_tokens` budget guard (`audit_workflow.py`, `SKILL.md`, `README.md`):** Added `max_tokens` (default `3_000_000` total tokens per round, accounting for cached prompt prefix reads; overrideable via `Args.max_tokens`) alongside `max_agents=4` and `max_seconds=1800`, and included `auditor_max_tokens` and `audit_tokens_used` in the Stage 3 JSON output.
- **Redacted real-transcript regression fixture & Stage 1/Stage 3 parity tests (`tests/fixtures/`, `tests/test_extract.ps1`, `tests/test_audit_workflow.py`):** Added redacted compact + full real-format Antigravity transcript fixtures covering JSON-string-encoded vs. native `tool_calls[].args`, `Created At:`/`Completed At:` headers, `ask_question` hydration, `SYSTEM_MESSAGE`, and structured `exit_code`s, plus cross-script linked-storage parity assertions.

### Fixed
- **Stale-extract blind spots & compact JSON-arg unwrapping (`audit_workflow.py`):** `check_extract_freshness()` now flags `ask_question`, `send_message`, and non-audit `run_workflow` calls occurring after the Stage 1 snapshot, unwraps compact `transcript.jsonl` JSON-encoded `tool_calls[].args` (`unwrap_transcript_arg()`), fails closed on read errors or malformed JSON lines after the snapshot, and replaces the loose `"extract_session.ps1"` substring check with quote-aware `is_sole_extract_command()` (preserving multi-workspace `-WorkspacePath "ws1;ws2"` while blocking chained commands or `-Command`/`$(...)` injection).
- **Fail-closed storage inventory (`audit_workflow.py`, `extract_session.ps1`):** `dir_birth_time()` now returns `None` instead of `0.0` on stat failure (preventing unreadable child conversations from being misclassified as older chats and skipped); `scan_dir_assets()` and `scan_linked_storage()` capture `os.walk` / stat / child-transcript / 60-child-cap errors into `host_blockers`; `extract_session.ps1` surfaces `Get-ChildItem` brain-scan errors and failed `transcript_full.jsonl` hydration loads as Section 0 canaries.
- **Empty-blocker `NOT_SAFE_TO_DELETE` anomaly (`audit_workflow.py`, `SKILL.md`):** When an auditor returns `safe_to_delete=false` with all finding arrays empty, `compute_verdict_summary()` now injects an explicit actionable `host_blocker` so `NOT_SAFE_TO_DELETE` never reports `blocking_count: 0`.
- **Honest audit stamp labeling (`audit_workflow.py`, `SKILL.md`, `output-template.md`, `README.md`):** Renamed the 16-hex LF-normalized stamp hash from `Content SHA-256` to `Body fingerprint (16-hex LF)` (emitting `body_fingerprint` alongside backwards-compatible `markdown_sha256` alias) and updated docs to accurately describe its normalization rather than claiming raw-file SHA-256 verifiability.
- **`ask_question` hydration from `transcript_full.jsonl` (`extract_session.ps1`):** Fixed a real-transcript bug where hydrating a truncated `ask_question` turn received `questions` as a native array of objects rather than a JSON string, causing `**Questions Asked:**` to be silently dropped.
- **Stage 1 / Stage 3 linked-storage parity & `rootConversationId` boundary bug (`audit_workflow.py`, `extract_session.ps1`):** Ported `rootConversationId` peer-chat detection (including JSON-escaped `\"rootConversationId\"` inside transcript strings) into `audit_workflow.py`, fixed a latent boundary bug where `conversationid` without a leading negative lookbehind matched `rootConversationId` as a launched child and overrode peer classification in both scripts, and ported bounded depth-2 grandchild traversal + 60-child cap into `extract_session.ps1` so both stages agree identically.
- **1-line transcript scalar-unwrapping bug (`extract_session.ps1`):** Wrapped `Get-Content` transcript reads in `@(...)` so 1-line `transcript.jsonl` / `transcript_full.jsonl` files aren't unwrapped to a scalar `[string]` where `$lines[0]` indexed `'{'` instead of line 0.

### Improved
- **Tighter trigger guard & honest `pro`-tier documentation (`SKILL.md`, `README.md`, `audit_workflow.py`):** Explicitly excluded self-audit/plugin-edit requests from triggering `/finalize`, trimmed redundant workflow prose from the always-loaded skill `description`, removed the unused `_test_model` fallback, documented direct `python tests/test_audit_workflow.py` execution, and hedged the unverified `"pro" = first-party Gemini` wording.

## [0.5.0] - 2026-12-27
*First public release (`0.x` preview) — payload/token scaling fixes, deterministic read-scope auditing, and public documentation.*

### Added
- **MIT `LICENSE` & public landing-page `README.md`:** Added MIT license (`Copyright (c) 2026 kalsolux`) and rewrote `README.md` covering why host-verified dual auditing beats prompt-only `/handoff`, a 3-stage Mermaid flowchart, the honest boundary between `/finalize` auditing and live interactive debugging, Windows / PowerShell 7 install & quickstart, a redacted sample verdict, and third-party model quota guidance.
- **Deterministic Read Scope Audit (`extract_session.ps1`, `SKILL.md`):** Summarizes any outside-workspace or non-upload media `read_file` calls in Stage 1 (`- None` when clean, deduplicated with read counts and skipping `/finalize`'s own skill files) and reports `scopedReadAuditCount` in the extractor JSON summary.

### Fixed
- **Compacted Stage 3 `common_report` storage payloads (`audit_workflow.py`):** Reused `prompt_storage_inventory`, `prompt_acknowledged_disposable`, and `prompt_verified_durable_copies` in `common_report`, cutting `output.txt` bloat by 50–75% on image-heavy sessions so trailing host facts aren't skipped by partial `read_file` windows.
- **Aligned Stage 1 disposable guidance & approval boundaries (`SKILL.md`, `audit_workflow.py`):** Corrected the doc-vs-code mismatch on `.user_uploaded/` image reads (marking disposable skips download/archival flagging; auditors may still spot-check key screenshots without archiving them) and defined hesitant replies (`"unsure"`, `"yes(?)"`, `"maybe"`) as NOT approved while scoping delegated approval (`"you decide"`) strictly to already-transcribed UI screenshots and throwaway `scratch/` files.
- **Windows `?` wildcard skip, peer-storage tagging & stricter `.user_uploaded` match (`audit_workflow.py`):** Extended Windows path-check wildcard skipping to `?`, added `in_other_conversation_storage` alongside `inside_ephemeral_conversation_storage`, and tightened the `.user_uploaded` protected-asset fallback to match normalized directory paths or standalone relative shorthand (preventing cross-chat path prefixes from suppressing protection).
- **Tool-explicit Stage 2 collision check (`SKILL.md`):** Clarified that Stage 2 checks for an existing target file via `read_file` (`StartLine: 1, EndLine: 15`) rather than shell `Test-Path`, avoiding sandbox `Access is denied` errors.
- **Pre-public hygiene audit:** Verified zero personal paths, private workspace references, or raw secrets across the repository and release history.

### Improved
- **Soft visual spot-check budget (`audit_workflow.py`):** Added a ~10–12 image soft cap at `MediaResolution: "low"` by default in `build_transcript_prompt()` to prevent multi-round Transcript Auditor token spikes on screenshot-heavy sessions.
- **Compact Stage 1 index scaling (`extract_session.ps1`):** In `$CompactReplies` mode only (`_finalize_stage1_index.md`), collapsed per-turn `.user_uploaded/` image bullet lists inside `[Attachments / Metadata]` to `[N image(s) attached]` (preserving non-image attachments), squeezed consecutive blank lines, and trimmed compact user-turn previews from `1,600` to `1,000` chars while keeping `_finalize_extract.md` lossless.
- **Safer `SAFE_AFTER_SAVING_ASSETS` checklist ordering (`SKILL.md`):** Required listing **Must download/copy before deleting** directly under the verdict—above **Already saved on disk**—when stranded assets remain.
- **Expanded regression coverage (`tests/test_extract.ps1`, `tests/test_audit_workflow.py`):** Added automated assertions for `LICENSE`, Stage 1 image-list collapsing & blank-line squeezing, deterministic Read Scope Audit, `common_report` batch compaction, Windows `?` skip, `in_other_conversation_storage`, cross-chat `.user_uploaded` protection, and prompt guardrails.

## [0.4.0] - 2026-12-26
*Live active-workspace & multi-chat friction polish.*

### Fixed
- **Eliminated hair-trigger `/finalize` launches on casual triage questions (`SKILL.md`):** Tightened the skill `description` to trigger only on `/finalize` or explicit requests to distill/archive/audit the session—explicitly excluding quick `"safe to delete?"` / `"worth finalizing?"` questions. Stage 1 now also recommends skipping Stages 2–3 when a lightweight chat already lives durably on disk.
- **Full `<guid>/task-<N>` background task & fired one-shot timer resolution (`extract_session.ps1`):** Added `/` to the `Task id` notification pattern (fixing a bug where real `<guid>/task-<N>` IDs never matched), added `sender=<guid>/task-<N>` detection for fired one-shot `schedule` timers while preserving active recurring `Cron:` tasks, and labeled the currently executing `extract_session.ps1` call cleanly instead of `in-progress/unknown`.
- **Separated `@[conversation:...]` and independent `USER_EXPLICIT` peer chats from subagent children (`extract_session.ps1`, `audit_workflow.py`):** Chats created after the current session and referenced via `@[conversation:...]` or `ConversationService` (starting with `USER_EXPLICIT`/`USER_INPUT` and not launched as subagents) are now skipped into `linked_storage_notes` rather than misclassified as stranded subagent children.
- **Disk-verified `tempmediaStorage` filtering in Stage 1 (`extract_session.ps1`):** When `tempmediaStorage` is readable on disk, regex matches that don't actually exist on disk (e.g., synthetic paths discussed in prose/tests) are no longer surfaced as stranded media in Stage 1.
- **Cleaner Deliverables path checks & UTF-8 git paths (`audit_workflow.py`):** Skipped OS junk names (`.DS_Store`, `Thumbs.db`, `desktop.ini`) in bare Deliverables path checks (preventing `.gitignore` examples from showing `exists: false`) and added `-c core.quotepath=false` to `git_state()`.

### Improved
- **De-noised caveat strip & leaner auditor `minor_suggestions` (`audit_workflow.py`):** Removed `"N minor auditor notes"` from the top `caveats_summary` banner (keeping it strictly to `open loops · unverified claims · uncommitted git files`) and capped `minor_suggestions` guidance at 3 genuinely helpful items to reduce micro-nit padding.
- **Workspace `AGENTS.md` / Obsidian vault harmony (`SKILL.md`, `output-template.md`, `README.md`):** Respects workspace `AGENTS.md` save paths and frontmatter schemas (using `session_status:` instead of `status:` when a vault reserves `status` for projects), and added a brief *"When to Use (and Skip) `/finalize`"* guide to `README.md`.

## [0.3.0] - 2026-12-25
*Anti-autopilot trust audit & blind-spot hardening.*

### Added
- **Qualified verdict display & host-computed handoff caveats (`audit_workflow.py`, `SKILL.md`):** Preserves the canonical 3-state `verdict_ceiling`, while deterministically parsing `## Open Loops` and `## Unverified Claims` (plus dirty git file count and auditor `minor_suggestions`) to emit `verdict_display: "SAFE TO DELETE (OPEN ITEMS RECORDED)"` + a concise `caveats_summary` whenever open/unverified items live inside the handoff.
- **Cross-auditor verification of `user_disposable_files` (`audit_workflow.py`):** Passed `user_disposable_files` into the Transcript Fidelity Auditor (`unapproved_disposables` hard blocker) so disposables must match the user's actual Stage 1 approval; rejected overly broad root paths (`.`, `brain_dir`, or parents) deterministically on the host.
- **Smart balanced asset protection (`audit_workflow.py`):** Auto-ignores obviously useless junk (0-byte files, OS/Python cache files, `.tmp`/`.bak`/`.log` in `scratch/`), auto-clears brain/upload files whose SHA-256 matches an existing durable file on disk (`verified_durable_copies`), keeps LLM non-triviality judgment for `scratch/` probe scripts, and enforces a deterministic `SAFE_AFTER_SAVING_ASSETS` floor for unapproved, uncopied non-scratch artifacts, `.user_uploaded/` attachments, linked subagent deliverables, and `tempmediaStorage` files.
- **Extract freshness check (`audit_workflow.py`, `extract_session.ps1`):** Emits `Transcript Snapshot` metadata in `_finalize_extract.md` and deterministically blocks Stage 3 if new user replies, non-handoff file edits, shell commands, or subagents ran after extraction (while permitting expected Stage 2/3 Markdown & audit activity).
- **Depth-2 grandchild subagent traversal, `git diff --stat`, and 4 new secret families (`audit_workflow.py`):** Discovers grandchild subagent deliverables, passes `git diff --stat` / `--cached --stat` to Cold-Reader, blocks saving the Markdown anywhere inside `brain_dir.parent`, and adds deterministic secret detection for DB URLs with passwords, `Authorization: Bearer` tokens, HuggingFace/npm/PyPI/SendGrid tokens, and inline `.env` password/secret assignments.

### Fixed
- **Clipped tool/system output blind spots (`extract_session.ps1`):** Replaced bare `" ..."` clipping on `SYSTEM_MESSAGE` (bumped to 1,200 chars), `run_command` (700 chars), `search_web` (600 chars), `invoke_subagent`/`run_workflow`/`schedule` (600 chars), and `mcp_*` events (500 chars + redacted arg previews) with explicit `[excerpted N chars; check line L of transcript_full.jsonl]` pointers so the Transcript Auditor knows when to spot-check `transcript_full.jsonl`.
- **Out-of-order parallel `edit_file`/`write_file` failure capture (`extract_session.ps1`):** Replaced blind FIFO queue matching with signature-aware slot matching (`Take-MatchingToolSlot`) plus an `UNMATCHED_FILE_EDIT_ISSUE` safety net so a fast `edit_file` failure arriving ahead of a sibling `run_command` can never vanish.
- **OneDrive Known Folder Move Desktop & path/media edge cases (`extract_session.ps1`, `audit_workflow.py`):** Resolved Desktop via `[Environment]::GetFolderPath('Desktop')` and the Windows `User Shell Folders` registry before falling back safely inside Windows sandboxes; added semicolon-separated multi-root `-WorkspacePath` support; expanded `extract_and_check_referenced_paths` to validate workspace-root files inside Deliverables and paths with spaces/parentheses; added disk-backed `tempmediaStorage` detection for spaced/unicode/nested filenames; removed `(Round N)` leniency framing from auditor prompt bodies; added `repository` URL to `plugin.json` and end-to-end `dry_run` regression tests for directory-prefix disposables + SHA-256 dedup.

## [0.2.5] - 2026-12-25
### Added
- **Permanent regression test suite (`tests/`):**
  - `tests/test_extract.ps1` — Zero-dependency PowerShell 7 test runner validating `plugin.json`, bundle layout, and 13 synthetic `extract_session.ps1` assertions.
  - `tests/test_audit_workflow.py` — Host Python / `run_workflow` test runner validating AST syntax, `STAMP_FOOTER_RE`, all 8 `SECRET_PATTERNS`, `.tempmediaStorage` & internal auditor exclusion, `@[Side question]` peer separation, image batching, durable-path prioritization, and all 6 `compute_verdict_summary` verdict-ceiling cases.
- **Plugin icon & repo hygiene:** Added monochrome outline `assets/logo.svg` (wired via `plugin.json`), `.gitignore`, and `CHANGELOG.md`; initialized local Git repository on `main`.

### Fixed
- **Cold-Reader isolation (`audit_workflow.py`):** Explicitly barred the Cold-Reader Auditor from reading raw files inside `.user_uploaded/` so it stays strictly cold against Host-Verified Disk Facts A–D and avoids unnecessary image-read token burn.
- **Standalone handoff phrasing (`SKILL.md`):** Extended the `/finalize` self-mechanics exclusion to Stage 3 host checks so handoffs frame disk observations naturally without meta-phrasing.

## [0.2.0] - 2026-12-25
*Hardened from real-world attachment-heavy stress testing (244-step, 41-upload session).*

### Fixed
- **Killed self-poisoning `.tempmediaStorage` & auditor-child loop:** Excluded internal `.tempmediaStorage` read-cache directories alongside `.system_generated` in both `audit_workflow.py` and `extract_session.ps1`, and added `is_finalize_auditor_dir()` so `/finalize`'s own prior or aborted Stage 3 auditor folders are never scanned as stranded deliverables.
- **Separated peer `@[Side question]` chats from subagent children:** Independent `@[Side question (conversation ...)]` peer chats are surfaced cleanly in `linked_storage_notes` instead of dumping unrelated uploads into stranded-asset blockers, while genuine `invoke_subagent`/`run_workflow` child deliverables remain fully scanned.
- **Global `tempmediaStorage` regex & out-of-order `exit_code` safety net:** Prevented `.tempmediaStorage/` and JSON `\n` escapes from triggering false temp-media matches; moved `UNMATCHED_NONZERO_COMMAND` outside the `else` branch so out-of-order parallel tool completions never drop non-zero exit codes.
- **Durable-path prioritization (`extract_and_check_referenced_paths`):** Bucketed Desktop/workspace durable paths ahead of `brain/` paths so large upload lists cannot crowd out durable file checks.

### Improved
- **Whole-folder disposables & batched screenshot handling:** `user_disposable_files` now supports directory prefixes (e.g., `"scratch/"`, `".user_uploaded/"`) with SHA-256 deduplication; `compact_storage_for_prompt()` batches >8 uploaded screenshots into one concise entry; `output-template.md` moves >10 undownloaded files into a bottom `## Appendix: Ephemeral File Inventory` to preserve the 10-second top-layer glance.
- **Media & quota discipline + Stage 1 compactness:** Guided Transcript Auditors to avoid bulk-reading superseded screenshots at high resolution and to avoid defensive legalistic nitpicks; shrunk `_finalize_stage1_index.md` via directory-header deduping, >12 screenshot batching, and omitting passing command output tails (while keeping `_finalize_extract.md` lossless).

## [0.1.5] - 2026-12-24
*Independent audit, verdict-ceiling bug fixes, and vault-ready metadata.*

### Fixed
- **Verdict inversion bug (`audit_workflow.py`):** Split Cold-Reader asset tracking into `unlisted_stranded_assets` (hard blocker → `NOT_SAFE_TO_DELETE`) vs. `assets_requiring_download` (asset cap → `SAFE_AFTER_SAVING_ASSETS`), with deterministic `compute_verdict_summary()` and fail-closed exception handling.
- **Extractor blind spots & false triggers (`extract_session.ps1`):** Added structured `$entry.exit_code` capture, `SYSTEM_MESSAGE` visibility, background failure preservation, `schedule`/`manage_task` timer resolution, and prose-spoof / sync-workflow guards.

### Added
- Host-side deterministic secret scanning (`scan_potential_secrets`, 8 high-confidence secret families) with redacted previews.
- Dual extract output (`_finalize_stage1_index.md` compact + `_finalize_extract.md` full).
- Vault-ready YAML frontmatter (`title`, `date`, `conversation_id`, `session_type`, `tags`, `status`, `workspace`) in `output-template.md`.
- SHA-256 disposable deduplication and workspace-relative path + CLI-command filtering.

## [0.1.0] - 2026-12-24
- Initial global `session-finalizer` Antigravity plugin implementing the 3-stage `/finalize` anti-false-confidence workflow: deterministic PowerShell 7 Stage 1 extraction with mandatory user pause, inverted-pyramid lossless Markdown distillation, and Stage 3 fresh-context dual `research` audits (`pro` tier default) with host-side disk/git verification and code-enforced deletion verdicts.
