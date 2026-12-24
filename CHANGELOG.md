# Changelog

All notable changes to **`session-finalizer`** (`/finalize`) are documented in this file.

## [0.2.5] - 2026-12-25
### Added
- **Permanent regression test suite (`tests/`):**
  - `tests/test_extract.ps1` — Zero-dependency PowerShell 7 test runner validating `plugin.json`, bundle layout, and 11 synthetic `extract_session.ps1` scenarios.
  - `tests/test_audit_workflow.py` — Host Python / `run_workflow` test runner validating AST syntax, `STAMP_FOOTER_RE`, all 8 `SECRET_PATTERNS`, `.tempmediaStorage` & internal auditor exclusion, `@[Side question]` peer separation, image batching, durable-path prioritization, directory-prefix disposables + SHA-256 dedup, and all 6 `compute_verdict_summary` verdict-ceiling cases.
- **Plugin icon & repo hygiene:** Added high-contrast transparent `assets/logo.svg` (wired via `plugin.json`), `.gitignore`, and `CHANGELOG.md`; initialized local Git repository on `main`.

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
