"""
Zero-dependency cross-platform regression test suite for session-finalizer's
manifest, bundle layout, output-template contracts, and Stage 1 extract_session.py.

Can be executed either directly with Python 3.10+:
    python tests/test_extract_session.py
or via Antigravity's `run_workflow` (ScriptPath=<this file>).
"""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile


def _resolve_plugin_root() -> pathlib.Path:
    candidates: list[pathlib.Path] = []
    try:
        candidates.append(pathlib.Path(__file__).resolve().parent.parent)
    except NameError:
        pass
    try:
        wf_ws = WORKSPACES  # type: ignore[name-defined]
        if isinstance(wf_ws, (list, tuple)):
            for w in wf_ws:
                wp = pathlib.Path(str(w))
                candidates.extend([wp, wp / ".agents" / "plugins" / "session-finalizer"])
    except NameError:
        pass
    cwd = pathlib.Path.cwd()
    candidates.extend([cwd, cwd / ".agents" / "plugins" / "session-finalizer"])
    home = pathlib.Path.home()
    candidates.extend([
        home / ".gemini" / "config" / "plugins" / "session-finalizer",
        home / ".gemini" / "antigravity" / "plugins" / "session-finalizer",
        home / ".agents" / "plugins" / "session-finalizer",
    ])
    for cand in candidates:
        if (cand / "skills" / "finalize" / "scripts" / "finalize_core.py").is_file():
            return cand.resolve()
    raise FileNotFoundError("Could not locate session-finalizer plugin root.")


def _load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {name} from {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


PLUGIN_ROOT = _resolve_plugin_root()
SCRIPTS_DIR = PLUGIN_ROOT / "skills" / "finalize" / "scripts"
core = _load_module("finalize_core", SCRIPTS_DIR / "finalize_core.py")
extract_mod = _load_module("extract_session", SCRIPTS_DIR / "extract_session.py")

PLUGIN_JSON = PLUGIN_ROOT / "plugin.json"
EXTRACT_SCRIPT = SCRIPTS_DIR / "extract_session.py"
CORE_SCRIPT = SCRIPTS_DIR / "finalize_core.py"
AUDIT_SCRIPT = SCRIPTS_DIR / "audit_workflow.py"
SKILL_DOC = PLUGIN_ROOT / "skills" / "finalize" / "SKILL.md"
TEMPLATE_DOC = PLUGIN_ROOT / "skills" / "finalize" / "references" / "output-template.md"
LICENSE_DOC = PLUGIN_ROOT / "LICENSE"
GITATTRIBUTES_DOC = PLUGIN_ROOT / ".gitattributes"
CI_WORKFLOW = PLUGIN_ROOT / ".github" / "workflows" / "ci.yml"
REAL_FIXTURE = PLUGIN_ROOT / "tests" / "fixtures" / "redacted_real_transcript.jsonl"
REAL_FIXTURE_FULL = PLUGIN_ROOT / "tests" / "fixtures" / "redacted_real_transcript_full.jsonl"

# ---------------------------------------------------------------------------
# 1. Manifest, bundle layout, CI workflow & output-template.md contract checks
# ---------------------------------------------------------------------------
assert PLUGIN_JSON.is_file(), "plugin.json missing"
manifest = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
assert manifest.get("name") == "session-finalizer", f"Unexpected plugin name: {manifest.get('name')}"
assert manifest.get("version") == "0.6.0", f"Expected version 0.6.0, got: {manifest.get('version')}"
assert manifest.get("author") == "kalsolux", f"Expected author 'kalsolux', got: {manifest.get('author')}"
assert manifest.get("homepage") == "https://github.com/kalsolux/session-finalizer", f"Unexpected homepage: {manifest.get('homepage')}"
for req_file in (
    CORE_SCRIPT,
    EXTRACT_SCRIPT,
    AUDIT_SCRIPT,
    SKILL_DOC,
    TEMPLATE_DOC,
    LICENSE_DOC,
    GITATTRIBUTES_DOC,
    CI_WORKFLOW,
    REAL_FIXTURE,
    REAL_FIXTURE_FULL,
):
    assert req_file.is_file(), f"Required bundle file missing: {req_file}"
if manifest.get("logo"):
    assert (PLUGIN_ROOT / manifest["logo"]).is_file(), f"Manifest logo missing: {manifest['logo']}"

ci_text = CI_WORKFLOW.read_text(encoding="utf-8")
for ci_token in (
    "ubuntu-latest",
    "macos-latest",
    "windows-latest",
    '"3.10"',
    '"3.12"',
    "test_extract_session.py",
    "test_audit_workflow.py",
):
    assert ci_token in ci_text, f"CI workflow missing required token: {ci_token}"

# Retired PowerShell scripts must not remain once replaced by extract_session.py
assert not (SCRIPTS_DIR / "extract_session.ps1").exists(), "Legacy extract_session.ps1 should be removed"
assert not (PLUGIN_ROOT / "tests" / "test_extract.ps1").exists(), "Legacy tests/test_extract.ps1 should be removed"

# Contract test: output-template.md headings must match finalize_core.py parser regexes
tpl_text = TEMPLATE_DOC.read_text(encoding="utf-8")
m_code = re.search(r"```markdown\r?\n(.*?)```", tpl_text, re.S)
assert m_code, "output-template.md missing ```markdown block"
tpl_md = m_code.group(1)
assert core.DELIVERABLES_SECTION_RE.search(tpl_md), "DELIVERABLES_SECTION_RE does not match output-template.md"
assert core.UNVERIFIED_CLAIMS_SECTION_RE.search(tpl_md), "UNVERIFIED_CLAIMS_SECTION_RE does not match output-template.md"
assert core.OPEN_LOOPS_SECTION_RE.search(tpl_md), "OPEN_LOOPS_SECTION_RE does not match output-template.md"
assert core.STAMP_FOOTER_RE.search(tpl_md), "STAMP_FOOTER_RE does not match output-template.md footer"
generated_stamp = core.format_audit_stamp("SAFE_TO_DELETE", "2026-12-29", 2, "pro", "0123456789abcdef")
assert core.STAMP_FOOTER_RE.search("# Doc\n\n" + generated_stamp), "STAMP_FOOTER_RE failed to match format_audit_stamp()"
assert core.strip_audit_stamp("# Doc\n\n" + generated_stamp) == "# Doc\n"

# ---------------------------------------------------------------------------
# 2. Full 29-assertion synthetic regression suite (ported from test_extract.ps1)
# ---------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as td:
    tmp_root = pathlib.Path(td)
    tmp_parent = tmp_root / "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    tmp_peer = tmp_root / "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    tmp_mention_peer = tmp_root / "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
    tmp_root_peer = tmp_root / "99999999-9999-9999-9999-999999999999"
    tmp_child = tmp_root / "cccccccc-cccc-cccc-cccc-cccccccccccc"
    tmp_grandchild = tmp_root / "ffffffff-ffff-ffff-ffff-ffffffffffff"
    tmp_auditor = tmp_root / "dddddddd-dddd-dddd-dddd-dddddddddddd"
    tmp_ws = tmp_root / "sample_workspace"

    for d in (
        tmp_parent / ".system_generated" / "logs",
        tmp_parent / ".tempmediaStorage",
        tmp_parent / ".user_uploaded",
        tmp_parent / "scratch",
        tmp_root / "tempmediaStorage",
        tmp_peer / ".system_generated" / "logs",
        tmp_mention_peer / ".system_generated" / "logs",
        tmp_root_peer / ".system_generated" / "logs",
        tmp_child / ".system_generated" / "logs",
        tmp_grandchild / ".system_generated" / "logs",
        tmp_auditor / ".system_generated" / "logs",
        tmp_auditor / ".tempmediaStorage",
        tmp_ws / "docs" / "sessions",
    ):
        d.mkdir(parents=True)

    (tmp_ws / "inside.txt").write_text("inside", encoding="utf-8")
    (tmp_ws / "diagram.png").write_bytes(b"ws_img")
    (tmp_root / "outside_note.txt").write_text("outside", encoding="utf-8")
    (tmp_root / "outside_photo.png").write_bytes(b"outside_img")
    (tmp_parent / ".tempmediaStorage" / "should_skip.png").write_bytes(b"cache")
    (tmp_root / "tempmediaStorage" / "valid_pic.png").write_bytes(b"valid")
    (tmp_root / "tempmediaStorage" / "My Shot (1).png").write_bytes(b"spaced")
    (tmp_parent / ".user_uploaded" / "keep.pdf").write_bytes(b"pdf")
    for idx in range(1, 16):
        (tmp_parent / ".user_uploaded" / f"img_{idx}.png").write_bytes(f"img{idx}".encode("utf-8"))

    (tmp_peer / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "@[Quote] peer chat"}), encoding="utf-8"
    )
    (tmp_mention_peer / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "<USER_REQUEST>unrelated user chat</USER_REQUEST>"}),
        encoding="utf-8",
    )
    (tmp_mention_peer / "peer_only.png").write_bytes(b"peer_img")
    (tmp_root_peer / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "Root peer chat"}), encoding="utf-8"
    )
    (tmp_child / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": 'Generate image; spawned conversationId: "ffffffff-ffff-ffff-ffff-ffffffffffff"'}),
        encoding="utf-8",
    )
    (tmp_child / "generated.png").write_bytes(b"png")
    (tmp_grandchild / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "Grandchild worker"}), encoding="utf-8"
    )
    (tmp_grandchild / "grandchild_out.png").write_bytes(b"gc_png")
    (tmp_auditor / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "You are an independent, skeptical **Transcript Fidelity & Omission Auditor**."}),
        encoding="utf-8",
    )
    (tmp_auditor / ".tempmediaStorage" / "auditor_cache.png").write_bytes(b"cache")

    long_sys_tail = ("Z" * 1400) + " TAIL_END_MARKER_130"
    bg_guid_task = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/task-5"
    fired_timer_task = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/task-56"
    cron_task = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/task-57"

    t_lines = [
        json.dumps({
            "step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "status": "DONE",
            "created_at": "2026-12-25T00:00:00Z",
            "content": (
                "<USER_REQUEST>@[Side question (conversation bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb): Side] "
                '@[conversation:"Other"] is a [Conversation]:\nConversation ID: eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee '
                '{"rootConversationId":"99999999-9999-9999-9999-999999999999"} '
                r"check tempmediaStorage\n and .tempmediaStorage/nope.png and tempmediaStorage/fake_not_on_disk.png "
                "and tempmediaStorage/valid_pic.png and tempmediaStorage/My Shot (1).png and note task-open-5 finished in prose</USER_REQUEST>"
            ),
        }),
        json.dumps({
            "step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE",
            "created_at": "2026-12-25T00:00:01Z", "model": "test", "content": "Running tools",
            "tool_calls": [
                {"name": "read_file", "args": {"Path": str(tmp_ws / "inside.txt")}},
                {"name": "run_command", "args": {"CommandLine": "boom.exe", "toolSummary": "Out-of-order boom cmd"}},
                {"name": "run_command", "args": {"CommandLine": "echo ok", "toolSummary": "Pass cmd"}},
                {"name": "run_command", "args": {"CommandLine": "bad.exe", "toolSummary": "Truncated fail cmd"}},
                {"name": "run_command", "args": {"CommandLine": "bg_fail.exe", "toolSummary": "Bg fail cmd"}},
                {"name": "schedule", "args": {"DurationSeconds": "60", "Prompt": "check"}},
                {"name": "schedule", "args": {"DurationSeconds": "62", "Prompt": "push at :35"}},
                {"name": "schedule", "args": {"CronExpression": "*/5 * * * *", "Prompt": "poll"}},
                {"name": "run_workflow", "args": {"Description": "Still running workflow"}},
                {"name": "run_workflow", "args": {"Description": "Sync workflow"}},
                {"name": "manage_task", "args": {"Action": "status", "TaskId": "task-timer-9"}},
            ],
        }),
        json.dumps({
            "step_index": 2, "source": "MODEL", "type": "GENERIC", "status": "DONE", "exit_code": 9,
            "created_at": "2026-12-25T00:00:02Z",
            "content": "Command exited with code 9.\nCommand output:\nout_of_order_boom",
        }),
        json.dumps({
            "step_index": 3, "source": "MODEL", "type": "GENERIC", "status": "DONE",
            "created_at": "2026-12-25T00:00:02Z",
            "content": "Showing lines 1-3 of 3\nhello world",
        }),
        json.dumps({
            "step_index": 4, "source": "MODEL", "type": "GENERIC", "status": "DONE", "exit_code": 0,
            "created_at": "2026-12-25T00:00:03Z",
            "content": "Command exited with code 0.\nCommand output:\nPASSING_TAIL_MARKER_XYZ",
        }),
        json.dumps({
            "step_index": 5, "source": "MODEL", "type": "GENERIC", "status": "DONE", "exit_code": 2,
            "created_at": "2026-12-25T00:00:04Z",
            "content": "truncated output without exit text",
        }),
        json.dumps({
            "step_index": 6, "source": "MODEL", "type": "GENERIC", "status": "RUNNING",
            "created_at": "2026-12-25T00:00:05Z",
            "content": f"Tool is running as a background task with task id: {bg_guid_task}",
        }),
        json.dumps({
            "step_index": 7, "source": "MODEL", "type": "GENERIC", "status": "RUNNING",
            "created_at": "2026-12-25T00:00:06Z",
            "content": "Timer scheduled with task id: task-timer-9",
        }),
        json.dumps({
            "step_index": 8, "source": "MODEL", "type": "GENERIC", "status": "RUNNING",
            "created_at": "2026-12-25T00:00:06Z",
            "content": f"Tool is running as a background task with task id: {fired_timer_task}\nTask Description: Timer: 1m 2s, Prompt: push",
        }),
        json.dumps({
            "step_index": 9, "source": "MODEL", "type": "GENERIC", "status": "RUNNING",
            "created_at": "2026-12-25T00:00:06Z",
            "content": f"Tool is running as a background task with task id: {cron_task}\nTask Description: Cron: */5 * * * *, Prompt: poll",
        }),
        json.dumps({
            "step_index": 10, "source": "MODEL", "type": "GENERIC", "status": "RUNNING",
            "created_at": "2026-12-25T00:00:07Z",
            "content": "Tool is running as a background task with task id: task-open-5",
        }),
        json.dumps({
            "step_index": 11, "source": "MODEL", "type": "GENERIC", "status": "DONE",
            "created_at": "2026-12-25T00:00:08Z",
            "content": "Workflow completed. Mentioned background in result. conversationId: cccccccc-cccc-cccc-cccc-cccccccccccc",
        }),
        json.dumps({
            "step_index": 12, "source": "MODEL", "type": "GENERIC", "status": "DONE",
            "created_at": "2026-12-25T00:00:09Z",
            "content": "task-timer-9 status: DONE",
        }),
        json.dumps({
            "step_index": 13, "source": "SYSTEM", "type": "SYSTEM_MESSAGE", "status": "DONE",
            "created_at": "2026-12-25T00:00:10Z",
            "content": (
                f'Task id "{bg_guid_task}" finished with result: Command exited with code 1. '
                "BROWSER_HOST_FACTS_TEST. [agent:research] Transcript Fidelity Auditor (R1): "
                f"done (dddddddd-dddd-dddd-dddd-dddddddddddd). {long_sys_tail}"
            ),
        }),
        json.dumps({
            "step_index": 14, "source": "SYSTEM", "type": "SYSTEM_MESSAGE", "status": "DONE",
            "created_at": "2026-12-25T00:01:08Z",
            "content": f"[Message] timestamp=2026-12-25T00:01:08Z sender={fired_timer_task} priority=MESSAGE_PRIORITY_HIGH content=push at :35",
        }),
        json.dumps({
            "step_index": 15, "source": "SYSTEM", "type": "SYSTEM_MESSAGE", "status": "DONE",
            "created_at": "2026-12-25T00:05:00Z",
            "content": f"[Message] timestamp=2026-12-25T00:05:00Z sender={cron_task} priority=MESSAGE_PRIORITY_HIGH content=poll",
        }),
        json.dumps({
            "step_index": 16, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE",
            "created_at": "2026-12-25T00:00:11Z", "model": "test", "content": "Editing and querying",
            "tool_calls": [
                {"name": "run_command", "args": {"CommandLine": "echo parallel_ok", "toolSummary": "Parallel ok cmd"}},
                {"name": "edit_file", "args": {"Path": str(tmp_ws / "app.py")}},
                {"name": "mcp_demo_query", "args": {"table": "users", "api_key": "super_secret_should_redact"}},
            ],
        }),
        json.dumps({
            "step_index": 17, "source": "MODEL", "type": "GENERIC", "status": "DONE",
            "created_at": "2026-12-25T00:00:12Z",
            "content": f"Target not found in {tmp_ws / 'app.py'}",
        }),
        json.dumps({
            "step_index": 18, "source": "MODEL", "type": "GENERIC", "status": "DONE", "exit_code": 0,
            "created_at": "2026-12-25T00:00:13Z",
            "content": "Command exited with code 0.\nCommand output:\nparallel_ok",
        }),
        json.dumps({
            "step_index": 19, "source": "MODEL", "type": "GENERIC", "status": "DONE",
            "created_at": "2026-12-25T00:00:14Z",
            "content": "rows=3",
        }),
        json.dumps({
            "step_index": 20, "source": "MODEL", "type": "GENERIC", "status": "DONE", "exit_code": 7,
            "created_at": "2026-12-25T00:00:15Z",
            "content": "Orphaned boom",
        }),
        json.dumps({
            "step_index": 21, "source": "USER_EXPLICIT", "type": "USER_INPUT", "status": "DONE",
            "created_at": "2026-12-25T00:00:16Z",
            "content": (
                "<USER_REQUEST>Long turn start\n\n\n\n" + ("A" * 1250) + " LONG_TAIL_MARKER_V050</USER_REQUEST>\n"
                "<ADDITIONAL_METADATA>\n"
                "The user attached the following images to this message:\n"
                f"- {tmp_parent / '.user_uploaded' / 'media_1.png'}\n"
                f"- {tmp_parent / '.user_uploaded' / 'media_2.jpg'}\n"
                f"- {tmp_parent / '.user_uploaded' / 'media_3.webp'}\n"
                f"- {tmp_parent / '.user_uploaded' / 'media_4.png'}\n"
                f"- {tmp_parent / '.user_uploaded' / 'keep_notes.txt'}\n"
                "</ADDITIONAL_METADATA>"
            ),
        }),
        json.dumps({
            "step_index": 22, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE",
            "created_at": "2026-12-25T00:00:17Z", "model": "test", "content": "Inspecting files",
            "tool_calls": [
                {"name": "read_file", "args": {"Path": str(tmp_parent / ".user_uploaded" / "img_1.png")}},
                {"name": "read_file", "args": {"Path": str(SKILL_DOC)}},
                {"name": "read_file", "args": {"Path": str(tmp_root / "outside_note.txt")}},
                {"name": "read_file", "args": {"Path": str(tmp_root / "outside_note.txt")}},
                {"name": "read_file", "args": {"Path": str(tmp_root / "outside_photo.png")}},
                {"name": "read_file", "args": {"Path": str(tmp_ws / "diagram.png")}},
            ],
        }),
    ]
    (tmp_parent / ".system_generated" / "logs" / "transcript.jsonl").write_text("\n".join(t_lines) + "\n", encoding="utf-8")

    summary = extract_mod.extract_session(tmp_parent, workspace_paths=[str(tmp_ws)])
    full_md = (tmp_parent / "scratch" / "_finalize_extract.md").read_text(encoding="utf-8")
    s1_md = (tmp_parent / "scratch" / "_finalize_stage1_index.md").read_text(encoding="utf-8")

    sec2 = full_md.split("## 3. All User Turns")[0]
    sec3_s1 = s1_md.split("## 3. All User Turns")[1].split("## 5. Assistant Replies")[0]
    sec3_full = full_md.split("## 3. All User Turns")[1].split("## 5. Assistant Replies")[0]
    read_audit_block = sec2.split("### Read Scope Audit")[1]
    sec9 = full_md.split("## 9. Errors, Non-Zero Commands & Non-DONE Steps")[1]

    assert "Transcript Snapshot:** 23 lines" in full_md
    assert summary["transcriptLines"] == 23
    assert summary["suggestedSaveDir"] == str((tmp_ws / "docs" / "sessions").resolve())
    assert "file://" in sec2, "Clickable file:// folder links missing in Section 2"
    assert "should_skip.png" not in sec2
    assert (
        summary["tempMediaReferences"] == 2
        and "valid_pic.png" in sec2
        and "My Shot (1).png" in sec2
        and "nope.png" not in sec2
        and "fake_not_on_disk.png" not in sec2
    )
    assert summary["linkedPeerSideQuestions"] == 3, f"Expected 3 peers, got {summary['linkedPeerSideQuestions']}"
    assert summary["linkedChildConversations"] == 2, f"Expected 2 children (child+grandchild), got {summary['linkedChildConversations']}"
    assert summary["linkedGrandchildConversations"] == 1
    assert re.search(r"Subagent/workflow grandchild.*ffffffff-ffff-ffff-ffff-ffffffffffff.*grandchild_out\.png", sec2)
    assert summary["formatCanaryCount"] == 0 and "Format-Drift / Parser Canaries" not in full_md
    assert summary["scopedReadAuditCount"] == 3
    assert re.search(r"outside_note\.txt.*outside-workspace, 2 reads", read_audit_block)
    assert re.search(r"outside_photo\.png.*outside-workspace, non-upload-media", read_audit_block)
    assert re.search(r"diagram\.png.*non-upload-media", read_audit_block)
    assert "inside.txt" not in read_audit_block and "img_1.png" not in read_audit_block and "SKILL.md" not in read_audit_block
    assert "RUN_COMMAND_NONZERO, status: **EXIT_9**" in sec9
    assert "UNMATCHED_NONZERO_COMMAND, status: **EXIT_7**" in sec9
    assert "RUN_COMMAND_NONZERO, status: **EXIT_2**" in sec9
    assert re.search(r"EDIT_FILE_ISSUE.*app\.py", sec9) and "edit_file, CHECK_ERROR" in full_md
    assert "BACKGROUND_COMMAND_FAILED" in sec9 and "backgrounded, FAILED later" in full_md
    assert "task-timer-9" not in sec9
    assert "task-56" not in sec9 and "timer fired later" in full_md
    assert "task-57" in sec9 and "cron triggered" in full_md
    assert "task-open-5" in sec9
    assert "run_workflow, completed): Sync workflow" in full_md
    assert (
        "BROWSER_HOST_FACTS_TEST" in full_md
        and re.search(r"\[excerpted \d+ chars; check line 14 of transcript_full\.jsonl\]", full_md)
        and "TAIL_END_MARKER_130" in full_md
    )
    assert "mcp_demo_query" in full_md and "[REDACTED]" in full_md and "super_secret_should_redact" not in full_md
    assert "Uploaded images/screenshots:** 15 file" in s1_md
    assert "PASSING_TAIL_MARKER_XYZ" not in s1_md and "PASSING_TAIL_MARKER_XYZ" in full_md
    assert "[4 image(s) attached]" in sec3_s1 and "keep_notes.txt" in sec3_s1 and "media_1.png" not in sec3_s1
    assert "media_1.png" in sec3_full and "media_4.png" in sec3_full and "keep_notes.txt" in sec3_full
    assert re.search(r"\[excerpted \d+ chars", sec3_s1) and "LONG_TAIL_MARKER_V050" in sec3_s1
    assert not re.search(r"(\r?\n[ \t]*){3,}", s1_md)

# ---------------------------------------------------------------------------
# 3. Expanded parallel tool-slot matching + child/grandchild error canaries
# ---------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as td2:
    r2 = pathlib.Path(td2)
    b_par = r2 / "11111111-2222-4000-8000-000000000001"
    (b_par / ".system_generated" / "logs").mkdir(parents=True)
    # Parallel turn with 10 distinct tool types returning out-of-order
    par_lines = [
        json.dumps({"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "status": "DONE", "content": "<USER_REQUEST>parallel test</USER_REQUEST>"}),
        json.dumps({
            "step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE", "model": "test",
            "tool_calls": [
                {"name": "read_file", "args": {"Path": str(r2 / "a.txt")}},
                {"name": "search_web", "args": {"query": "python atomic replace", "domain": "docs.python.org"}},
                {"name": "invoke_subagent", "args": {"TypeName": "research", "Role": "Scout"}},
                {"name": "run_workflow", "args": {"Description": "Build pipeline"}},
                {"name": "manage_task", "args": {"Action": "kill", "TaskId": "task-kill-88"}},
                {"name": "mcp_analytics_fetch", "args": {"metric": "dau", "token": "secret_xyz_12345"}},
                {"name": "run_command", "args": {"CommandLine": "echo hi", "toolSummary": "Echo hi"}},
                {"name": "edit_file", "args": {"Path": str(r2 / "b.py")}},
                {"name": "schedule", "args": {"DurationSeconds": "30", "Prompt": "ping"}},
                {"name": "ask_question", "args": {"questions": json.dumps([{"question": "Proceed?"}])}},
            ],
        }),
        # Scrambled arrival order!
        json.dumps({"step_index": 2, "source": "MODEL", "type": "GENERIC", "status": "DONE", "content": "Duration: 5s\nA1: Yes"}),
        json.dumps({"step_index": 3, "source": "MODEL", "type": "GENERIC", "status": "RUNNING", "content": "Timer scheduled with task id: task-s-30"}),
        json.dumps({"step_index": 4, "source": "MODEL", "type": "GENERIC", "status": "DONE", "content": "MCP tool mcp_analytics_fetch returned dau=42"}),
        json.dumps({"step_index": 5, "source": "MODEL", "type": "GENERIC", "status": "DONE", "content": "Workflow completed cleanly with 0 errors"}),
        json.dumps({"step_index": 6, "source": "MODEL", "type": "GENERIC", "status": "DONE", "content": "[agent:research] Scout finished with summary"}),
        json.dumps({"step_index": 7, "source": "MODEL", "type": "GENERIC", "status": "DONE", "content": "Task killed: task-kill-88"}),
        json.dumps({"step_index": 8, "source": "MODEL", "type": "GENERIC", "status": "DONE", "content": "Search results for python atomic replace\nSources:\nhttps://docs.python.org/3/library/os.html"}),
        json.dumps({"step_index": 9, "source": "MODEL", "type": "GENERIC", "status": "DONE", "content": "Made 1 replacement in b.py"}),
        json.dumps({"step_index": 10, "source": "MODEL", "type": "GENERIC", "status": "DONE", "exit_code": 0, "content": "Command exited with code 0.\nCommand output:\nhi"}),
        json.dumps({"step_index": 11, "source": "MODEL", "type": "GENERIC", "status": "DONE", "content": "Showing lines 1-2 of 2\nhello"}),
    ]
    (b_par / ".system_generated" / "logs" / "transcript.jsonl").write_text("\n".join(par_lines) + "\n", encoding="utf-8")
    par_sum = extract_mod.extract_session(b_par)
    par_md = (b_par / "scratch" / "_finalize_extract.md").read_text(encoding="utf-8")
    assert par_sum["formatCanaryCount"] == 0, f"Parallel out-of-order run tripped canaries: {par_sum}"
    assert par_sum["qaExchanges"] == 1 and "Proceed?" in par_md and "A1: Yes" in par_md
    assert "edit_file, OK)" in par_md
    assert "Step 1 (exit code 0): **Echo hi**" in par_md
    assert "Step 1 (search_web): `python atomic replace`" in par_md and "docs.python.org" in par_md
    assert "Step 1 (invoke_subagent, completed): research / Scout" in par_md and "Scout finished" in par_md
    assert "Step 1 (run_workflow, completed): Build pipeline" in par_md and "Workflow completed cleanly" in par_md
    assert "Step 1 (schedule, backgrounded): timer (30s): ping" in par_md
    assert "mcp_analytics_fetch" in par_md and "dau=42" in par_md and "[REDACTED]" in par_md and "secret_xyz_12345" not in par_md

    # Child/grandchild directory or transcript read error must surface as Section 0 canary
    b_err = r2 / "11111111-2222-4000-8000-000000000002"
    c_err = r2 / "11111111-2222-4000-8000-000000000003"
    (b_err / ".system_generated" / "logs").mkdir(parents=True)
    (c_err / ".system_generated" / "logs").mkdir(parents=True)
    (c_err / ".system_generated" / "logs" / "transcript.jsonl").write_text(json.dumps({"content": "child"}), encoding="utf-8")
    (b_err / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "status": "DONE", "content": f'conversationId: "{c_err.name}"'}) + "\n",
        encoding="utf-8",
    )
    orig_walk = core.os.walk
    orig_open = pathlib.Path.open

    def _failing_walk(top, *a, **kw):
        if pathlib.Path(top).name == c_err.name and kw.get("onerror"):
            kw["onerror"](PermissionError(13, "Access denied", str(top)))
            return iter([])
        return orig_walk(top, *a, **kw)

    def _failing_open(self_p, *a, **kw):
        if c_err.name in str(self_p) and self_p.name.startswith("transcript"):
            raise PermissionError(13, "Access denied", str(self_p))
        return orig_open(self_p, *a, **kw)

    core.os.walk = _failing_walk
    pathlib.Path.open = _failing_open
    try:
        err_sum = extract_mod.extract_session(b_err)
    finally:
        core.os.walk = orig_walk
        pathlib.Path.open = orig_open

    err_md = (b_err / "scratch" / "_finalize_extract.md").read_text(encoding="utf-8")
    assert err_sum["formatCanaryCount"] >= 2, f"Child walk & transcript read errors were swallowed: {err_sum}"
    assert "## 0. Format-Drift / Parser Canaries" in err_md
    assert any("Access denied" in w for w in err_sum["formatCanaryWarnings"])

    # Parallel priority regression: read_file reading source containing "Command exited with code 0"
    # must NOT steal a sibling run_command slot when read_file returns first!
    b_prio = r2 / "11111111-2222-4000-8000-000000000009"
    (b_prio / ".system_generated" / "logs").mkdir(parents=True)
    prio_lines = [
        json.dumps({"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "status": "DONE", "content": "<USER_REQUEST>read source and run cmd</USER_REQUEST>"}),
        json.dumps({
            "step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE", "model": "test",
            "tool_calls": [
                {"name": "run_command", "args": {"CommandLine": "pytest -q", "toolSummary": "Run unit tests"}},
                {"name": "read_file", "args": {"Path": str(EXTRACT_SCRIPT)}},
                {"name": "read_file", "args": {"Path": str(r2 / "empty_note.txt")}},
            ],
        }),
        # read_file arrives FIRST and its body contains "Command exited with code 0" and "Target not found"
        json.dumps({
            "step_index": 2, "source": "MODEL", "type": "GENERIC", "status": "DONE",
            "content": "Created At: 2026-12-29T00:00:01Z\nShowing lines 1-50 of 200\n# snippet: Command exited with code 0.\n# Target not found",
        }),
        json.dumps({
            "step_index": 3, "source": "MODEL", "type": "GENERIC", "status": "DONE",
            "content": "The file is empty.",
        }),
        # run_command arrives LAST without JSON exit_code (text-only failure)
        json.dumps({
            "step_index": 4, "source": "MODEL", "type": "GENERIC", "status": "DONE",
            "content": "Command exited with code 3.\nCommand output:\nREAL_CMD_FAILURE_OUTPUT",
        }),
    ]
    (b_prio / ".system_generated" / "logs" / "transcript.jsonl").write_text("\n".join(prio_lines) + "\n", encoding="utf-8")
    prio_sum = extract_mod.extract_session(b_prio)
    prio_md = (b_prio / "scratch" / "_finalize_extract.md").read_text(encoding="utf-8")
    assert prio_sum["formatCanaryCount"] == 0, f"Priority slot test tripped canaries: {prio_sum}"
    assert "Step 1 (exit code 3): **Run unit tests**" in prio_md, f"read_file stole run_command slot: {prio_md}"
    assert "REAL_CMD_FAILURE_OUTPUT" in prio_md
    assert "RUN_COMMAND_NONZERO, status: **EXIT_3**" in prio_md

    # Desktop resolution returns a Path cleanly across all OSes
    assert isinstance(core.resolve_desktop_dir(), pathlib.Path)

# ---------------------------------------------------------------------------
# 4. Format-drift parser canary positive test
# ---------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as td3:
    tmp_drift = pathlib.Path(td3) / "12121212-1212-4000-8000-121212121212"
    (tmp_drift / ".system_generated" / "logs").mkdir(parents=True)
    drift_lines = [
        json.dumps({"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "status": "DONE", "created_at": "2026-12-27T00:00:00Z", "content": "<USER_REQUEST>run checks</USER_REQUEST>"}),
        json.dumps({"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE", "created_at": "2026-12-27T00:00:01Z", "model": "test", "tool_calls": [{"name": "run_command", "args": {"CommandLine": "pytest", "toolSummary": "Run pytest"}}]}),
        json.dumps({"step_index": 2, "source": "MODEL", "type": "GENERIC", "status": "DONE", "created_at": "2026-12-27T00:00:02Z", "content": "Finished (rc=1)"}),
        "{broken json line",
    ]
    (tmp_drift / ".system_generated" / "logs" / "transcript.jsonl").write_text("\n".join(drift_lines) + "\n", encoding="utf-8")
    drift_sum = extract_mod.extract_session(tmp_drift)
    drift_full = (tmp_drift / "scratch" / "_finalize_extract.md").read_text(encoding="utf-8")
    drift_s1 = (tmp_drift / "scratch" / "_finalize_stage1_index.md").read_text(encoding="utf-8")
    assert drift_sum["formatCanaryCount"] >= 2, f"Expected >=2 canaries, got {drift_sum['formatCanaryCount']}"
    assert "## 0. Format-Drift / Parser Canaries" in drift_full and "## 0. Format-Drift / Parser Canaries" in drift_s1

# ---------------------------------------------------------------------------
# 5. Redacted real-transcript fixture + CLI entrypoint test
# ---------------------------------------------------------------------------
cli_checked = False
with tempfile.TemporaryDirectory() as td4:
    tmp_real = pathlib.Path(td4) / "00000000-0000-4000-8000-000000000001"
    (tmp_real / ".system_generated" / "logs").mkdir(parents=True)
    (tmp_real / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        REAL_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    (tmp_real / ".system_generated" / "logs" / "transcript_full.jsonl").write_text(
        REAL_FIXTURE_FULL.read_text(encoding="utf-8"), encoding="utf-8"
    )

    real_sum = extract_mod.extract_session(tmp_real)
    real_full = (tmp_real / "scratch" / "_finalize_extract.md").read_text(encoding="utf-8")
    assert real_sum["formatCanaryCount"] == 0, f"Redacted real fixture tripped canaries: {real_sum['formatCanaryWarnings']}"
    assert real_sum["qaExchanges"] == 1
    assert "Which target should we deploy to?" in real_full and "Keep default" in real_full
    assert "RUN_COMMAND_NONZERO, status: **EXIT_1**" in real_full
    assert r"write_file, OK): `C:\Users\dev\workspace\notes.md`" in real_full

    # Exercise CLI entrypoint when running under a real Python executable
    if sys.executable and pathlib.Path(sys.executable).is_file() and "python" in pathlib.Path(sys.executable).name.lower():
        proc = subprocess.run(
            [sys.executable, str(EXTRACT_SCRIPT), "--brain-dir", str(tmp_real)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        assert proc.returncode == 0, f"CLI extract_session.py failed: {proc.stderr}"
        cli_sum = json.loads(proc.stdout)
        assert cli_sum["transcriptLines"] == 12 and cli_sum["qaExchanges"] == 1 and cli_sum["formatCanaryCount"] == 0
        cli_checked = True

    # Exercise LEGB-local workflow wrapper (args/WORKSPACES as function locals, no __file__, skill_dir resolution)
    import contextlib as _ctxlib
    import io as _io

    ext_src = EXTRACT_SCRIPT.read_text(encoding="utf-8")
    wrapped_ext = (
        "def _run_extract_wf(args, WORKSPACES):\n"
        + "\n".join(("    " + ln) if ln else "" for ln in ext_src.splitlines())
        + "\n"
    )
    ext_ns: dict = {}
    exec(compile(wrapped_ext, str(EXTRACT_SCRIPT), "exec"), ext_ns)
    wf_buf = _io.StringIO()
    with _ctxlib.redirect_stdout(wf_buf):
        ext_ns["_run_extract_wf"](
            {"brain_dir": str(tmp_real), "skill_dir": str(PLUGIN_ROOT / "skills" / "finalize")},
            [],
        )
    wf_sum = json.loads(wf_buf.getvalue())
    assert wf_sum["transcriptLines"] == 12 and wf_sum["qaExchanges"] == 1 and wf_sum["formatCanaryCount"] == 0

print(json.dumps({
    "all_extract_session_tests_passed": True,
    "plugin_root": str(PLUGIN_ROOT),
    "manifest_version": manifest.get("version"),
    "cli_entrypoint_checked": cli_checked,
}, indent=2))
