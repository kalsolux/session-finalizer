# Changelog

All notable changes to **`session-finalizer`** (`/finalize`) are documented in this file.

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

## [0.1.1] - 2026-12-24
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
