"""
Modular regression test suite for session-finalizer's shared core (finalize_core.py)
and Stage 3 workflow (audit_workflow.py).

Can be executed either directly with Python 3.10+:
    python tests/test_audit_workflow.py
or via Antigravity's `run_workflow` (ScriptPath=<this file>).
"""
from __future__ import annotations

import ast
import asyncio
import concurrent.futures
import contextlib
import hashlib
import importlib.util
import io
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


def _run_async(coro):
    """Run an async coroutine cleanly whether or not an event loop is already running (e.g. run_workflow)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


PLUGIN_ROOT = _resolve_plugin_root()
SCRIPTS_DIR = PLUGIN_ROOT / "skills" / "finalize" / "scripts"
CORE_SCRIPT = SCRIPTS_DIR / "finalize_core.py"
EXTRACT_SCRIPT = SCRIPTS_DIR / "extract_session.py"
AUDIT_SCRIPT = SCRIPTS_DIR / "audit_workflow.py"
FIXTURES_DIR = PLUGIN_ROOT / "tests" / "fixtures"
REAL_FIXTURE = FIXTURES_DIR / "redacted_real_transcript.jsonl"

core = _load_module("finalize_core", CORE_SCRIPT)
extract_mod = _load_module("extract_session", EXTRACT_SCRIPT)

AUDIT_SRC = AUDIT_SCRIPT.read_text(encoding="utf-8")
CORE_SRC = CORE_SCRIPT.read_text(encoding="utf-8")
EXTRACT_SRC = EXTRACT_SCRIPT.read_text(encoding="utf-8")


def _execute_audit_workflow(
    wf_args: dict,
    workspaces: list[str] | None = None,
    mock_agent=None,
    mock_tokens_used=None,
    raise_budget_exceeded: bool = False,
    legb_locals: bool = False,
    use_skill_dir: bool = False,
) -> tuple[dict, int]:
    """Execute the real audit_workflow.py script inside an async wrapper with controlled mocks."""
    class MockBudgetExceeded(Exception):
        pass

    agent_calls = 0

    def _default_agent(prompt, **kwargs):
        nonlocal agent_calls
        agent_calls += 1
        if mock_agent is not None:
            return mock_agent(prompt, **kwargs)
        raise AssertionError("agent() should not have been called in this test")

    async def _parallel(items, fn):
        res = []
        for it in items:
            val = fn(it)
            if asyncio.iscoroutine(val) or hasattr(val, "__await__"):
                val = await val
            res.append(val)
        return res

    async def _with_budget(fn, **kwargs):
        if raise_budget_exceeded:
            raise MockBudgetExceeded("mock budget cap hit")
        return await fn({"scope": "mock"})

    def _tokens_used(target):
        if mock_tokens_used is not None:
            return mock_tokens_used(target)
        return 12345

    root_arg = {"skill_dir": str(PLUGIN_ROOT / "skills" / "finalize")} if use_skill_dir else {"plugin_root": str(PLUGIN_ROOT)}
    merged_args = {**root_arg, **wf_args}
    ws_list = list(workspaces or [])

    sig = "async def _workflow_entry(args, WORKSPACES):\n" if legb_locals else "async def _workflow_entry():\n"
    wrapped = sig + "\n".join(("    " + ln) if ln else "" for ln in AUDIT_SRC.splitlines()) + "\n"
    code_obj = compile(wrapped, str(AUDIT_SCRIPT), "exec")
    ns = {
        "phase": lambda *a, **kw: None,
        "log": lambda *a, **kw: None,
        "agent": _default_agent,
        "parallel": _parallel,
        "with_budget": _with_budget,
        "tokens_used": _tokens_used,
        "BudgetExceeded": MockBudgetExceeded,
    }
    if not legb_locals:
        ns["args"] = merged_args
        ns["WORKSPACES"] = ws_list
    exec(code_obj, ns)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        coro = ns["_workflow_entry"](merged_args, ws_list) if legb_locals else ns["_workflow_entry"]()
        _run_async(coro)
    return json.loads(buf.getvalue()), agent_calls


# ---------------------------------------------------------------------------
# 1. AST syntax & Python 3.10+ compatibility checks
# ---------------------------------------------------------------------------
ast.parse(CORE_SRC, filename=str(CORE_SCRIPT))
ast.parse(EXTRACT_SRC, filename=str(EXTRACT_SCRIPT))
ast.parse(
    "def _extract_wf_entry(args, WORKSPACES):\n" + "\n".join(("    " + ln) if ln else "" for ln in EXTRACT_SRC.splitlines()),
    filename=str(EXTRACT_SCRIPT),
)
ast.parse(
    "async def _workflow_entry():\n" + "\n".join("    " + ln for ln in AUDIT_SRC.splitlines()),
    filename=str(AUDIT_SCRIPT),
)
for src_name, src_body in (("finalize_core.py", CORE_SRC), ("extract_session.py", EXTRACT_SRC), ("audit_workflow.py", AUDIT_SRC)):
    assert "datetime.UTC" not in src_body, f"{src_name} uses Python 3.11+ datetime.UTC instead of timezone.utc"

# ---------------------------------------------------------------------------
# 2. STAMP_FOOTER_RE, LF normalization & atomic_write_audit_stamp
# ---------------------------------------------------------------------------
body_with_inline = (
    "# Report\n\n"
    "This file mentions `<!-- finalize-audit-stamp -->` inline in prose.\n\n"
    "## Details\nAll facts preserved.\n"
)
expected_hash = hashlib.sha256((body_with_inline.rstrip() + "\n").encode("utf-8")).hexdigest()[:16]
assert core.compute_body_fingerprint(body_with_inline.replace("\n", "\r\n")) == expected_hash
for suffix in (
    "",
    "\n<!-- finalize-audit-stamp -->\n---\n*Finalization Audit: `SAFE_TO_DELETE` | Audited: 2026-12-25 | Rounds: `1` | Auditor tier: `pro` | Content SHA-256: `deadbeef`*\n",
    "\n<!-- finalize-audit-stamp -->\n---\n*Finalization Audit: `SAFE_TO_DELETE` | Audited: 2026-12-27 | Rounds: `1` | Auditor tier: `pro` | Body fingerprint (16-hex LF): `deadbeef`*\n",
    "\n\n<!-- finalize-audit-stamp -->\n*Finalization Audit: `NOT_SAFE_TO_DELETE` | Audited: 2026-12-25*\n",
):
    assert core.compute_body_fingerprint(body_with_inline + suffix) == expected_hash

with tempfile.TemporaryDirectory() as td_stamp:
    sp = pathlib.Path(td_stamp) / "handoff.md"
    # CRLF preservation + inline marker preservation + atomic replace
    sp.write_bytes(body_with_inline.replace("\n", "\r\n").encode("utf-8"))
    st1 = core.atomic_write_audit_stamp(sp, expected_hash, "SAFE_TO_DELETE", 1, "pro", audited_date="2026-12-29")
    assert st1["written"] is True and st1["body_fingerprint"] == expected_hash
    raw1 = sp.read_bytes()
    assert b"\r\n<!-- finalize-audit-stamp -->\r\n" in raw1, "CRLF line endings not preserved during atomic stamp"
    assert raw1.decode("utf-8").count("<!-- finalize-audit-stamp -->") == 2  # 1 inline + 1 footer
    # Re-stamping replaces only the trailing footer without duplicating or truncating inline mention
    st2 = core.atomic_write_audit_stamp(sp, expected_hash, "SAFE_AFTER_SAVING_ASSETS", 2, "pro", audited_date="2026-12-29")
    assert st2["written"] is True
    txt2 = sp.read_text(encoding="utf-8")
    assert txt2.count("<!-- finalize-audit-stamp -->") == 2
    assert "SAFE_AFTER_SAVING_ASSETS" in txt2 and "Rounds: `2`" in txt2 and "All facts preserved." in txt2
    # Tamper detection: modifying body causes fail-closed refusal
    sp.write_text(body_with_inline + "\nInjected mid-audit line.\n", encoding="utf-8")
    st_tamper = core.atomic_write_audit_stamp(sp, expected_hash, "SAFE_TO_DELETE", 1, "pro")
    assert st_tamper["written"] is False and st_tamper["reason"] == "body_fingerprint_changed"

    # Symlink safety: atomic_write_audit_stamp resolves target_path so symlinks are preserved, not overwritten
    real_dir = pathlib.Path(td_stamp) / "real_target_dir"
    link_dir = pathlib.Path(td_stamp) / "link_holder_dir"
    real_dir.mkdir()
    link_dir.mkdir()
    real_md = real_dir / "target_handoff.md"
    real_md.write_bytes(body_with_inline.replace("\n", "\r\n").encode("utf-8"))
    link_md = link_dir / "linked_handoff.md"
    symlink_created = False
    try:
        os.symlink(real_md, link_md)
        symlink_created = True
    except OSError:
        # Windows without Developer Mode / symlink privilege; verify via mocked resolve() below
        symlink_created = False
    if symlink_created:
        st_sym = core.atomic_write_audit_stamp(link_md, expected_hash, "SAFE_TO_DELETE", 1, "pro", audited_date="2026-12-29")
        assert st_sym["written"] is True, f"Symlink atomic stamp failed: {st_sym}"
        assert link_md.is_symlink(), "atomic_write_audit_stamp overwrote symlink instead of resolving target!"
        assert b"\r\n<!-- finalize-audit-stamp -->\r\n" in real_md.read_bytes()
    else:
        # Deterministic symlink-resolution check when OS restricts os.symlink
        class _FakeSymlinkPath(type(link_md)):
            def resolve(self, strict=False):
                return real_md.resolve(strict=strict)

        st_sym = core.atomic_write_audit_stamp(_FakeSymlinkPath(link_md), expected_hash, "SAFE_TO_DELETE", 1, "pro", audited_date="2026-12-29")
        assert st_sym["written"] is True, f"Resolved-target atomic stamp failed: {st_sym}"
        assert not link_md.exists(), "Temp/replace wrote to symlink path instead of resolved target!"
        assert b"\r\n<!-- finalize-audit-stamp -->\r\n" in real_md.read_bytes()

# ---------------------------------------------------------------------------
# 3. Broadened scan_potential_secrets + false-positive filters
# ---------------------------------------------------------------------------
# Construct synthetic provider-format test tokens dynamically so GitHub Push Protection
# never flags regression test fixtures as live leaked credentials.
secret_lines = [
    "-----BEGIN RSA " + "PRIVATE KEY-----",
    "sk-ant-" + "api03-abcdefghijklmnopqrstuvwxyz123456",
    "ghp_" + "1234567890abcdefghijklmnopqrstuv",
    "AIza" + "SyD-1234567890abcdefghijklmnopqrstu",
    "GOCSPX-" + "AbCdEfGhIjKlMnOpQrStUvWxYz12",
    "glpat-" + "a1b2c3d4e5f6g7h8i9j0",
    "sbp_" + "0123456789abcdef0123456789abcdef01234567",
    "AKIA" + "1234567890ABCDEF",
    "xoxb-" + "1234567890-1234567890123-AbCdEfGhIjKlMnOpQrStUvWx",
    "AGE-SECRET-KEY-1" + "QQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQ",
    "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0." + "abc123def456ghi789",
    "postgres://" + "admin:SuperSecretPass99@db.internal:5432/prod",
    "Authorization: Bearer " + "tok_live_9876543210abcdefghijklmnop",
    "hf_" + "1234567890abcdefghijklmnop",
    "https://alice:Tr0ub4dor99@api.internal/v1",
    "http://svc:p4ssw0rd88@10.0.0.5:8080/hooks",
    "DB_PASSWORD=VeryRealProductionPass12345!",
    "API_KEY=live_9f82a7c1b4e5d6e7",
    "OPENAI_API_KEY=k9x2m8p4q1w7z3v6",
    'password: "P@ssw0rd!2026"',
    '{"token": "tok_9f8a7b6c5d4e3f2a"}',
    "client_secret: cs_live_84k2m9p3q7w1",
    # Non-secrets (must NOT trigger):
    "AKIAIOSFODNN7EXAMPLE",
    "sk-ant-REDACTED-placeholder-value-1234567890",
    "xoxb-EXAMPLE-1234567890-placeholder",
    "age1xyz999publicrecipientkey000000000000000000000000000000",
    "DB_PASSWORD=<your-db-password>",
    "DB_PASSWORD=CHANGE_ME_LOCAL_DEV_1234",
    "API_KEY=YOUR_API_KEY_HERE",
    "API_KEY=${API_KEY}",
    "password: required",
    "password: SecretString",
    "token: 3000000",
    'token: "stored in 1Password vault"',
    "client_secret: process.env.CLIENT_SECRET",
    "token: config/auth_token.json",
    "https://user:pass@example.com/api",
    "https://username:password@host.local/v1",
    "CLIENT_SECRET=MY_CLIENT_SECRET_VAR",
    "CLIENT_SECRET=MY_VERY_LONG_PRODUCTION_CLIENT_SECRET_VAR",
    "client_secret: my-kebab-secret-name",
    "client_secret: my-very-long-kebab-case-secret-name",
    "password: /var/run/secrets/vault",
    "token: ./secrets/api_token",
    "token: ../secrets/api_token",
    "token: ~/secrets/api_token",
    r"token: C:\secrets\vault_dir",
    "token: file:///var/run/secrets/vault",
    "token: 2026-12-29T14:52:16Z",
    'password: "2026-12-29 14:52:16"',
]
findings = core.scan_potential_secrets("\n".join(secret_lines))
assert len(findings) == 22, f"Expected 22 secret detections, got {len(findings)}: {findings}"
assert all(
    raw_s not in f
    for f in findings
    for raw_s in (
        "AbCdEfGhIjKlMnOpQrStUvWx",
        "SuperSecretPass99",
        "VeryRealProductionPass12345",
        "Tr0ub4dor99",
        "live_9f82a7c1b4e5d6e7",
        "P@ssw0rd!2026",
        "cs_live_84k2m9p3q7w1",
    )
), f"Raw secret leaked in preview: {findings}"

# ---------------------------------------------------------------------------
# 4. Storage scanning, linked storage, balanced file:/// parens & relative links
# ---------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as td:
    root = pathlib.Path(td)
    brain_root = root / "brain"
    parent = brain_root / "11111111-1111-1111-1111-111111111111"
    auditor = brain_root / "22222222-2222-2222-2222-222222222222"
    peer = brain_root / "33333333-3333-3333-3333-333333333333"
    mention_peer = brain_root / "66666666-6666-6666-6666-666666666666"
    root_conv_peer = brain_root / "77777777-7777-7777-7777-777777777777"
    real_child = brain_root / "44444444-4444-4444-4444-444444444444"
    grandchild = brain_root / "55555555-5555-5555-5555-555555555555"
    desktop_dir = root / "desktop"
    ws = root / "sample_ws"

    for d in (
        parent / ".system_generated" / "logs",
        parent / ".tempmediaStorage",
        parent / ".user_uploaded",
        parent / "scratch",
        auditor / ".system_generated" / "logs",
        auditor / ".tempmediaStorage",
        peer / ".system_generated" / "logs",
        peer / ".user_uploaded",
        mention_peer / ".system_generated" / "logs",
        mention_peer / ".user_uploaded",
        root_conv_peer / ".system_generated" / "logs",
        root_conv_peer / ".user_uploaded",
        real_child / ".system_generated" / "logs",
        real_child / ".tempmediaStorage",
        grandchild / ".system_generated" / "logs",
        brain_root / "tempmediaStorage",
        desktop_dir,
        ws / "docs",
    ):
        d.mkdir(parents=True)

    (parent / ".tempmediaStorage" / "cache.png").write_bytes(b"cache")
    (parent / ".user_uploaded" / "spec.pdf").write_bytes(b"pdfdata")
    for idx in range(10):
        (parent / ".user_uploaded" / f"shot_{idx:02d}.png").write_bytes(b"img" * (idx + 1))
    (parent / "scratch" / "temp.txt").write_text("scratch", encoding="utf-8")
    (parent / "scratch" / "empty.txt").write_bytes(b"")
    (parent / "scratch" / "debug.log").write_text("log", encoding="utf-8")
    (parent / "scratch" / "_finalize_extract.md").write_text("internal", encoding="utf-8")

    (auditor / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "You are an independent, skeptical **Cold-Reader, Reality & Asset Auditor**."}), encoding="utf-8"
    )
    (peer / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "<USER_REQUEST> @[Quote] side chat </USER_REQUEST>"}), encoding="utf-8"
    )
    (peer / ".user_uploaded" / "peer.png").write_bytes(b"peer")
    (mention_peer / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "<USER_REQUEST>other chat</USER_REQUEST>"}),
        encoding="utf-8",
    )
    (root_conv_peer / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "Root-referenced peer chat"}), encoding="utf-8"
    )
    (real_child / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": f'Generate diagram; spawned conversationId: "{grandchild.name}"'}), encoding="utf-8"
    )
    (real_child / "diagram.png").write_bytes(b"diagram")
    (real_child / ".tempmediaStorage" / "c.png").write_bytes(b"c")
    (grandchild / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "Grandchild image gen"}), encoding="utf-8"
    )
    (grandchild / "grandchild_out.png").write_bytes(b"gc_img")
    (brain_root / "tempmediaStorage" / "uploaded_copy.png").write_bytes(b"pdfdata")
    (brain_root / "tempmediaStorage" / "unique_media.png").write_bytes(b"unique")
    (brain_root / "tempmediaStorage" / "My Shot (1).png").write_bytes(b"spaced")

    tfile = parent / ".system_generated" / "logs" / "transcript.jsonl"
    tfile.write_text("\n".join([
        f"@[Side question (conversation {peer.name}): Side Topic]",
        f'@[conversation:"Other Chat"] is a [Conversation]:\nConversation ID: {mention_peer.name}, Title: Other Chat',
        f'{{"rootConversationId": "{root_conv_peer.name}"}}',
        f"[agent:research] Cold-Reader & Reality Auditor (R1): done ({auditor.name})",
        f'conversationId: "{real_child.name}"',
        r"tempmediaStorage\n .tempmediaStorage/ignored.png tempmediaStorage/uploaded_copy.png tempmediaStorage/unique_media.png tempmediaStorage/My Shot (1).png",
    ]), encoding="utf-8")

    own = core.scan_dir_assets(parent, "this_conversation_storage")
    assert len(own) == 14
    assert not any(".tempmediaStorage" in x["relative_path"] for x in own)
    junk_hits = [x["relative_path"] for x in own if core.is_obviously_useless_junk(x)]
    assert any(p.endswith("empty.txt") for p in junk_hits) and any(p.endswith("debug.log") for p in junk_hits)

    comp = core.compact_storage_for_prompt(own)
    assert sum(1 for x in comp if x["location"] == "user_uploaded_attachment_image_batch") == 1
    assert sum(1 for x in comp if x["location"] == "user_uploaded_attachment") == 1

    linked, notes = core.scan_linked_storage(parent, tfile)
    assert [(x["location"], x["relative_path"]) for x in linked] == [
        (f"linked_child_conversation:{real_child.name}", "diagram.png"),
        (f"linked_grandchild_conversation:{grandchild.name}", "grandchild_out.png"),
        ("temp_media_storage", "My Shot (1).png"),
        ("temp_media_storage", "unique_media.png"),
        ("temp_media_storage", "uploaded_copy.png"),
    ]

    # Referenced paths: balanced parens in file:/// URI, relative Markdown links, in_other_conversation_storage on relative records
    (ws / "README.md").write_text("# readme", encoding="utf-8")
    (ws / "docs" / "real.md").write_text("# ok", encoding="utf-8")
    paren_doc = ws / "docs" / "My Report (v2).md"
    paren_doc.write_text("# ok2", encoding="utf-8")
    bare_paren_doc = desktop_dir / "Final Summary (2026).md"
    bare_paren_doc.write_text("# ok3", encoding="utf-8")
    durable_abs = desktop_dir / "final_handoff.md"
    durable_abs.write_text("# handoff", encoding="utf-8")

    md_sample = "\n".join(
        [
            "## Deliverables & Where They Live",
            f"- `{peer / '.user_uploaded' / 'peer.png'}`",
            f"- [Paren Link]({core.path_to_file_uri(paren_doc)})",
            f"- See also ({core.path_to_file_uri(bare_paren_doc)})",
            "- [Relative real link](docs/real.md)",
            "- [Relative missing link](docs/missing_link.md)",
            "- [Bare extensionless placeholder](TBD)",
            "- [Bare extensionless with anchor](TODO#later)",
        ]
        + [f"- `{parent / '.user_uploaded' / f'shot_{i:02d}.png'}`" for i in range(50)]
        + [
            f"- `{durable_abs}`",
            "- `D:\\?`",
            "- `README.md`",
            "- `docs/missing.md`",
            "- `.gitignore` ignores `Thumbs.db`, `desktop.ini`, `.DS_Store`",
            "- `pwsh.exe -NoProfile -File extract.ps1`",
        ]
    )
    ref_checks = core.extract_and_check_referenced_paths(md_sample, parent, [str(ws)])
    ref_by_name = {pathlib.Path(r["path"]).name: r for r in ref_checks}
    assert ref_by_name["My Report (v2).md"]["exists"] is True, f"Balanced parens file:/// link failed: {ref_checks}"
    assert ref_by_name["Final Summary (2026).md"]["exists"] is True, f"Bare file:/// balanced parens failed: {ref_checks}"
    assert ref_by_name["real.md"]["exists"] is True and "in_other_conversation_storage" in ref_by_name["real.md"]
    assert ref_by_name["missing_link.md"]["exists"] is False and ref_by_name["missing_link.md"]["in_other_conversation_storage"] is False
    assert "TBD" not in ref_by_name and "TODO" not in ref_by_name, f"Nonexistent bare extensionless link falsely flagged: {ref_by_name}"
    assert ref_by_name["README.md"]["exists"] is True and ref_by_name["README.md"]["in_other_conversation_storage"] is False
    assert ref_by_name["peer.png"]["in_other_conversation_storage"] is True
    assert ref_by_name["final_handoff.md"]["exists"] is True
    assert "Thumbs.db" not in ref_by_name and "desktop.ini" not in ref_by_name and ".DS_Store" not in ref_by_name
    assert not any("pwsh.exe" in r["path"] for r in ref_checks)
    for posix_root in ("private", "Volumes", "mnt", "srv", "run", "root"):
        assert posix_root in core._POSIX_ABS_ROOTS.split("|"), f"Missing POSIX root /{posix_root}/"

    # Freshness checks: SYSTEM_MESSAGE (unrelated flagged vs tracked Round 1 audit_workflow completion allowed), mcp_*, schedule, manage_task
    ext_file = parent / "scratch" / "_finalize_extract.md"
    ext_file.write_text("# Extract\n- **Transcript Snapshot:** 2 lines (last step_index: 1)\n", encoding="utf-8")
    t_fresh = parent / ".system_generated" / "logs" / "transcript_fresh.jsonl"
    base_lines = [
        json.dumps({"step_index": 0, "type": "USER_INPUT", "content": "hi"}),
        json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "content": "ok"}),
    ]

    # Round 2 allowed tail: write handoff, parallel [read_file, run_workflow(audit_workflow.py)], GENERIC bg task id, matching SYSTEM_MESSAGE, edit handoff
    t_fresh.write_text("\n".join(base_lines + [
        json.dumps({"step_index": 2, "type": "PLANNER_RESPONSE", "tool_calls": [
            {"name": "write_file", "args": {"Path": json.dumps(str(durable_abs))}},
            {"name": "run_workflow", "args": {"ScriptPath": json.dumps(str(EXTRACT_SCRIPT)), "Description": json.dumps("Stage 1")}},
        ]}),
        json.dumps({"step_index": 3, "type": "PLANNER_RESPONSE", "tool_calls": [
            {"name": "read_file", "args": {"Path": json.dumps(str(durable_abs))}},
            {"name": "run_workflow", "args": {"ScriptPath": json.dumps(str(AUDIT_SCRIPT)), "Description": json.dumps("Stage 3")}},
        ]}),
        json.dumps({"step_index": 4, "type": "GENERIC", "status": "DONE", "content": "Showing lines 1-5 of 5\n# handoff"}),
        json.dumps({"step_index": 5, "type": "GENERIC", "status": "RUNNING", "content": "Tool is running as a background task with task id: 11111111-1111-1111-1111-111111111111/task-42"}),
        json.dumps({"step_index": 6, "type": "SYSTEM_MESSAGE", "status": "DONE", "content": 'Task id "11111111-1111-1111-1111-111111111111/task-42" finished with result: {"verdict_ceiling":"NOT_SAFE_TO_DELETE"}'}),
        json.dumps({"step_index": 7, "type": "PLANNER_RESPONSE", "tool_calls": [
            {"name": "edit_file", "args": {"Path": json.dumps(str(durable_abs))}},
        ]}),
    ]), encoding="utf-8")
    assert core.check_extract_freshness(ext_file, t_fresh, durable_abs, parent) == [], "Round 2 allowed finalize SYSTEM_MESSAGE falsely flagged stale"

    # Post-snapshot unrelated SYSTEM_MESSAGE must flag stale
    t_fresh.write_text("\n".join(base_lines + [
        json.dumps({"step_index": 2, "type": "SYSTEM_MESSAGE", "status": "DONE", "content": 'Task id "other-bg-task-99" failed: exit code 1'}),
    ]), encoding="utf-8")
    assert len(core.check_extract_freshness(ext_file, t_fresh, durable_abs, parent)) == 1, "Unrelated post-snapshot SYSTEM_MESSAGE missed"

    # Post-snapshot mcp_*, schedule, manage_task, ask_question, send_message, non-audit run_workflow must flag stale
    for stale_tc in (
        {"name": "mcp_github_create_issue", "args": {"title": "bug"}},
        {"name": "schedule", "args": {"DurationSeconds": 60, "Prompt": "check"}},
        {"name": "manage_task", "args": {"Action": "kill", "TaskId": "task-1"}},
        {"name": "ask_question", "args": {"questions": "[]"}},
        {"name": "send_message", "args": {"Recipient": "abc", "Message": "hi"}},
        {"name": "run_workflow", "args": {"ScriptPath": json.dumps(r"C:\other\worker.py"), "Description": json.dumps("Deploy")}},
        {"name": "run_workflow", "args": {"Script": json.dumps("print(1)"), "ScriptPath": json.dumps(str(AUDIT_SCRIPT))}},
    ):
        t_fresh.write_text("\n".join(base_lines + [
            json.dumps({"step_index": 2, "type": "PLANNER_RESPONSE", "tool_calls": [stale_tc]}),
        ]), encoding="utf-8")
        assert len(core.check_extract_freshness(ext_file, t_fresh, durable_abs, parent)) == 1, f"Freshness missed {stale_tc['name']}"

    # Valid Python & PS1 sole extract commands vs chained spoofs & basename spoofs
    for good_cmd in (
        r'python skills/finalize/scripts/extract_session.py --brain-dir "C:\b"',
        r'& "C:\Python\python.exe" "C:\a&b\extract_session.py" --brain-dir "C:\b"',
        r'pwsh -NoProfile -ExecutionPolicy Bypass -File "C:\Users\dev\extract_session.ps1" -BrainDir "C:\b" -WorkspacePath "C:\ws1;C:\ws2"',
    ):
        assert core.is_sole_extract_command(good_cmd), f"Legitimate extract cmd rejected: {good_cmd}"
    for bad_cmd in (
        "pytest",
        'python -c "import os" extract_session.py',
        "python extract_session.py && whoami",
        "python extract_session.py & evil",
        "python extract_session.py &",
        "& python extract_session.py & evil",
        "python evil_extract_session.py",
        "pwsh -File evil_extract_session.ps1",
        'pwsh -File extract_session.ps1 -WorkspacePath "$(whoami)"',
    ):
        assert not core.is_sole_extract_command(bad_cmd), f"Spoofed/chained cmd falsely accepted: {bad_cmd}"

    # Tightened workflow self-call matchers: exact basename only
    assert core.is_stage3_audit_workflow_call({"ScriptPath": r"C:\plugins\scripts\audit_workflow.py"})
    assert not core.is_stage3_audit_workflow_call({"ScriptPath": r"C:\plugins\scripts\evil_audit_workflow.py"})
    assert not core.is_stage3_audit_workflow_call({"ScriptPath": "/tmp/audit_workflow.py/"})
    assert core.is_stage1_extract_workflow_call({"ScriptPath": "/plugins/scripts/extract_session.py"})
    assert not core.is_stage1_extract_workflow_call({"ScriptPath": "/plugins/scripts/evil_extract_session.py"})

# ---------------------------------------------------------------------------
# 5. Real git_state() regression tests (dirty, staged, renamed with spaces, unicode, non-git, exclusion)
# ---------------------------------------------------------------------------
git_tested = False
if core.find_git():
    with tempfile.TemporaryDirectory() as td_git:
        groot = pathlib.Path(td_git)
        non_git = groot / "plain_dir"
        non_git.mkdir()
        assert core.git_state(str(non_git))["is_repo"] is False

        repo = groot / "repo"
        repo.mkdir()
        def _git(*cmd):
            p = subprocess.run(
                [core.find_git(), "-C", str(repo), *cmd],
                capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
            )
            return p

        _git("init")
        _git("config", "user.name", "Test User")
        _git("config", "user.email", "test@example.com")
        (repo / "tracked.txt").write_text("v1\n", encoding="utf-8")
        (repo / "old name.md").write_text("# Old\n", encoding="utf-8")
        (repo / "old_plain.txt").write_text("plain\n", encoding="utf-8")
        (repo / "report.md").write_text("# Report v1\n", encoding="utf-8")
        (repo / "other_report.md").write_text("# Other v1\n", encoding="utf-8")
        _git("add", ".")
        _git("commit", "-m", "init")

        handoff_in_repo = repo / "new handoff.md"
        assert core.git_state(str(repo), handoff_in_repo)["dirty_count"] == 0

        # Pathspec exclusion regression 1: modifying ONLY report.md leaves diff_stat completely empty (no orphaned summary!)
        (repo / "report.md").write_text("# Report v2\nMore text\n", encoding="utf-8")
        gs_only_md = core.git_state(str(repo), repo / "report.md")
        assert gs_only_md["dirty_count"] == 0 and gs_only_md["diff_stat"] == [], f"Orphaned diff_stat left behind: {gs_only_md}"
        assert len(gs_only_md["excluded_finalized_markdown_entry"]) == 1

        # Pathspec exclusion regression 2: modifying both report.md & other_report.md excludes report.md WITHOUT dropping other_report.md!
        (repo / "other_report.md").write_text("# Other v2\nExtra line\n", encoding="utf-8")
        gs_sibling = core.git_state(str(repo), repo / "report.md")
        assert gs_sibling["dirty_count"] == 1 and any("other_report.md" in e for e in gs_sibling["dirty_entries"])
        assert any("other_report.md" in dl for dl in gs_sibling["diff_stat"]), f"Sibling other_report.md dropped from diff_stat: {gs_sibling}"
        assert not any(re.match(r"^\s*report\.md\s*\|", dl) for dl in gs_sibling["diff_stat"]), f"report.md leaked into diff_stat: {gs_sibling}"
        assert any("1 file changed" in dl for dl in gs_sibling["diff_stat"]), f"Expected exact 1-file diff summary: {gs_sibling}"
        # Restore report.md and other_report.md before rename/unicode checks
        _git("checkout", "--", "report.md", "other_report.md")

        # Dirty modified, staged unicode file, plain rename, AND renamed finalized Markdown with spaces!
        (repo / "tracked.txt").write_text("v2\n", encoding="utf-8")
        (repo / "café_日本語.md").write_text("# Unicode\n", encoding="utf-8")
        _git("add", "café_日本語.md")
        _git("mv", "old_plain.txt", "new_plain.txt")
        _git("mv", "old name.md", "new handoff.md")

        gs = core.git_state(str(repo), handoff_in_repo)
        assert gs["is_repo"] is True and "error" not in gs, f"Unexpected git_state error: {gs}"
        assert len(gs["excluded_finalized_markdown_entry"]) == 1, f"Renamed spaced finalized Markdown not excluded: {gs}"
        assert "old name.md -> new handoff.md" in gs["excluded_finalized_markdown_entry"][0], f"Expected R old -> new format: {gs}"
        assert gs["dirty_count"] == 3, f"Expected 3 dirty entries (tracked, unicode, plain rename), got {gs}"
        assert any("café_日本語.md" in e for e in gs["dirty_entries"]), f"UTF-8 unicode path mangled: {gs['dirty_entries']}"
        assert any("old_plain.txt -> new_plain.txt" in e for e in gs["dirty_entries"]), f"Expected R old -> new in dirty_entries: {gs['dirty_entries']}"
        assert not any("new handoff.md" in e for e in gs["dirty_entries"])
        git_tested = True

# ---------------------------------------------------------------------------
# 6. extract_handoff_caveats (nested sub-bullets!) & compute_verdict_summary (full-path boundary matching!)
# ---------------------------------------------------------------------------
md_nested = (
    "## Unverified Claims, Assumptions & Hypotheses\n"
    "- Peak latency at 10k RPS was not benchmarked.\n"
    "  - Sub-detail: staging only holds 500 rows.\n"
    "  - Sub-detail: connection pool cap is 20.\n"
    "```markdown\n"
    "- fake bullet inside code fence\n"
    "```\n\n"
    "## Open Loops, Unresolved Questions & Next Steps\n"
    "- [x] Completed check\n"
    "  - Sub-note under completed check (must NOT count)\n"
    "- [ ] Rotate staging webhook secret\n"
    "  - Sub-step A: generate new key\n"
    "    - Sub-sub-step A1: store in vault\n"
    "- [ ] Re-run integration tests after deploy\n"
)
cav_nested = core.extract_handoff_caveats(md_nested, [{"dirty_count": 2}], {"transcript": {"minor_suggestions": ["Polish"]}})
assert cav_nested["open_loops_count"] == 2, f"Nested sub-bullets over-counted open loops: {cav_nested}"
assert cav_nested["unverified_claims_count"] == 1, f"Nested sub-bullets over-counted unverified claims: {cav_nested}"
assert cav_nested["caveats_summary"] == "2 open loops · 1 unverified claim · 2 uncommitted git files"

clean_t = {"safe_to_delete": True, "blocking_omissions": [], "unverified_or_exaggerated_claims": [], "open_loop_gaps": [], "unapproved_disposables": []}
clean_c = {"safe_to_delete": True, "cold_reader_gaps": [], "reverification_gaps": [], "disk_mismatches": [], "unlisted_stranded_assets": [], "assets_requiring_download": []}

# Full-path boundary matching: duplicate basenames across child agents + my_report.md / report.md.bak substring collisions
parent_report = "C:\\brain\\11111111-1111-1111-1111-111111111111\\report.md" if os.name == "nt" else "/brain/11111111-1111-1111-1111-111111111111/report.md"
child_report = "C:\\brain\\44444444-4444-4444-4444-444444444444\\report.md" if os.name == "nt" else "/brain/44444444-4444-4444-4444-444444444444/report.md"
my_report = "C:\\brain\\11111111-1111-1111-1111-111111111111\\my_report.md" if os.name == "nt" else "/brain/11111111-1111-1111-1111-111111111111/my_report.md"
bak_report = parent_report + ".bak"

dup_assets = [
    {"location": "this_conversation_storage", "relative_path": "report.md", "full_path": parent_report, "size_bytes": 100},
    {"location": "linked_child_conversation:44444444-4444-4444-4444-444444444444", "relative_path": "report.md", "full_path": child_report, "size_bytes": 200},
]
# Listing ONLY parent_report must STILL protect child_report!
c_only_parent = dict(clean_c, safe_to_delete=False, assets_requiring_download=[f"Save {parent_report}"])
res_dup = core.compute_verdict_summary({"transcript": dict(clean_t), "cold_reader": c_only_parent}, [], dup_assets)
assert len(res_dup["host_protected_assets"]) == 1 and child_report in res_dup["host_protected_assets"][0], f"Child duplicate basename dropped: {res_dup}"

# Substrings my_report.md and report.md.bak must NOT suppress report.md!
c_substrings = dict(clean_c, safe_to_delete=False, assets_requiring_download=[f"Save {my_report} and {bak_report}"])
res_sub = core.compute_verdict_summary({"transcript": dict(clean_t), "cold_reader": c_substrings}, [], [dup_assets[0]])
assert len(res_sub["host_protected_assets"]) == 1 and parent_report in res_sub["host_protected_assets"][0], f"Substring collision suppressed report.md: {res_sub}"

# Bare basename only fails safe toward listing full path
c_bare = dict(clean_c, safe_to_delete=False, assets_requiring_download=["report.md"])
res_bare = core.compute_verdict_summary({"transcript": dict(clean_t), "cold_reader": c_bare}, [], [dup_assets[0]])
assert len(res_bare["host_protected_assets"]) == 1

# Exact slash-normalized full path matches cleanly without duplicating
c_both_exact = dict(
    clean_c, safe_to_delete=False,
    assets_requiring_download=[parent_report.replace("\\", "/"), child_report.replace("\\", "/")],
)
res_both_exact = core.compute_verdict_summary({"transcript": dict(clean_t), "cold_reader": c_both_exact}, [], dup_assets)
assert res_both_exact["host_protected_assets"] == []

# Child .user_uploaded/ batch must NOT be suppressed by standalone ".user_uploaded/" shorthand!
child_up_dir = "C:\\brain\\44444444-4444-4444-4444-444444444444\\.user_uploaded" if os.name == "nt" else "/brain/44444444-4444-4444-4444-444444444444/.user_uploaded"
sep = "\\" if os.name == "nt" else "/"
child_up_batch = [
    {"location": "linked_child_conversation:44444444-4444-4444-4444-444444444444", "relative_path": f".user_uploaded{sep}c_{i:02d}.png", "full_path": f"{child_up_dir}{sep}c_{i:02d}.png", "size_bytes": 100}
    for i in range(10)
]
c_rel_shorthand = dict(clean_c, safe_to_delete=False, assets_requiring_download=["10 images in .user_uploaded/"])
res_child_batch = core.compute_verdict_summary({"transcript": dict(clean_t), "cold_reader": c_rel_shorthand}, [], child_up_batch)
assert len(res_child_batch["host_protected_assets"]) == 1 and child_up_dir in res_child_batch["host_protected_assets"][0], f"Child .user_uploaded batch suppressed by shorthand: {res_child_batch}"

# ---------------------------------------------------------------------------
# 7. Canary masking & mixed-turn regression tests
# ---------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as td_can:
    rc = pathlib.Path(td_can)
    clean_ext = rc / "_finalize_extract.md"
    clean_ext.write_text("# Extract\n- **Transcript Snapshot:** 12 lines (last step_index: 11)\n", encoding="utf-8")
    assert core.check_transcript_canaries(REAL_FIXTURE, clean_ext) == []

    # Bug regression: RUNNING schedule/run_workflow MUST NOT mask broken run_command exit format!
    t_mask = rc / "masked_cmd.jsonl"
    t_mask.write_text("\n".join([
        json.dumps({"step_index": 0, "type": "USER_INPUT", "content": "run checks"}),
        json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "tool_calls": [
            {"name": "schedule", "args": {"DurationSeconds": 60, "Prompt": "tick"}},
            {"name": "run_workflow", "args": {"Description": "other"}},
        ]}),
        json.dumps({"step_index": 2, "type": "GENERIC", "status": "RUNNING", "content": "Timer scheduled with task id: task-1"}),
        json.dumps({"step_index": 3, "type": "GENERIC", "status": "ERROR", "content": "Workflow failed"}),
        json.dumps({"step_index": 4, "type": "PLANNER_RESPONSE", "tool_calls": [
            {"name": "run_command", "args": {"CommandLine": "pytest"}},
            {"name": "update_focus", "args": {"text": "testing"}},
        ]}),
        # Mixed turn with fewer GENERICs than len(tcs) (update_focus has no GENERIC) + broken exit format!
        json.dumps({"step_index": 5, "type": "GENERIC", "status": "DONE", "content": "Finished (rc=0)"}),
    ]), encoding="utf-8")
    c_masked = core.check_transcript_canaries(t_mask, clean_ext)
    assert any("0 command exit statuses matched" in b for b in c_masked), f"Unrelated RUNNING/ERROR masked broken run_command canary: {c_masked}"

# ---------------------------------------------------------------------------
# 8. parse_round_num, parse_max_tokens & workspace_paths=[] no-leak
# ---------------------------------------------------------------------------
for bad_r in (0, -1, 4, 99, "abc", True, False, 1.5):
    _, err = core.parse_round_num(bad_r)
    assert err is not None, f"Invalid round_num={bad_r!r} was not rejected"
for ok_r, exp in ((None, 1), ("", 1), (1, 1), (2, 2), (3, 3), ("2", 2)):
    val, err = core.parse_round_num(ok_r)
    assert err is None and val == exp

for bad_mt in ("abc", True, False, 0, -1, -500, 1.5):
    _, err = core.parse_max_tokens(bad_mt)
    assert err is not None, f"Invalid max_tokens={bad_mt!r} was not rejected"
for ok_mt, exp in ((None, core.DEFAULT_MAX_TOKENS), ("", core.DEFAULT_MAX_TOKENS), (500000, 500000), ("750000", 750000)):
    val, err = core.parse_max_tokens(ok_mt)
    assert err is None and val == exp

# ---------------------------------------------------------------------------
# 9. End-to-end async execution of REAL audit_workflow.py:
#    dry_run, pre-flight fail-fast (0 tokens), live dual audit + observability + atomic stamping,
#    mid-audit tamper rejection, write_stamp=False, BudgetExceeded
# ---------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as td_e2e:
    r2 = pathlib.Path(td_e2e)
    brain_root = r2 / "brain"
    b2 = brain_root / "99999999-9999-9999-9999-999999999999"
    tm2 = brain_root / "tempmediaStorage"
    d2 = r2 / "desktop"
    dummy_ws = r2 / "should_not_leak_ws"
    for p in (b2 / ".system_generated" / "logs", b2 / "scratch", b2 / ".user_uploaded", tm2, d2, dummy_ws):
        p.mkdir(parents=True)

    t2 = b2 / ".system_generated" / "logs" / "transcript.jsonl"
    t2.write_text(
        json.dumps({"step_index": 0, "type": "USER_INPUT", "content": "hi tempmediaStorage/dup_upload.png"}) + "\n",
        encoding="utf-8",
    )
    ext2 = b2 / "scratch" / "_finalize_extract.md"
    ext2.write_text("# Extract\n- **Transcript Snapshot:** 1 lines (last step_index: 0)\n", encoding="utf-8")
    (b2 / "scratch" / "probe.py").write_text("print(1)", encoding="utf-8")
    (b2 / "scratch" / "empty.txt").write_bytes(b"")
    (b2 / ".user_uploaded" / "orig.png").write_bytes(b"UPLOADED_IMG_BYTES_123")
    for img_i in range(9):
        (b2 / ".user_uploaded" / f"extra_{img_i:02d}.png").write_bytes(f"EXTRA_IMG_{img_i}".encode("utf-8"))
    (tm2 / "dup_upload.png").write_bytes(b"UPLOADED_IMG_BYTES_123")
    (b2 / "copied_report.pdf").write_bytes(b"IDENTICAL_REPORT_BYTES")
    (b2 / "stranded_plan.md").write_text("# Uncopied plan", encoding="utf-8")
    (d2 / "copied_report.pdf").write_bytes(b"IDENTICAL_REPORT_BYTES")
    md2 = d2 / "2026-12-29_session.md"
    md2.write_text(
        f"# Session\n\n## Deliverables & Where They Live\n- `{md2}`\n- `{d2 / 'copied_report.pdf'}`\n\n"
        "## Open Loops, Unresolved Questions & Next Steps\n- [ ] Follow up with team\n",
        encoding="utf-8",
    )
    base_args = {
        "markdown_path": str(md2),
        "extract_path": str(ext2),
        "transcript_path": str(t2),
        "transcript_full_path": str(b2 / ".system_generated" / "logs" / "transcript_full.jsonl"),
        "brain_dir": str(b2),
        "workspace_paths": [],
    }

    # 9a. dry_run with workspace_paths=[] must NOT leak WORKSPACES; broad "." rejected; download_asset_folders populated; default dry_run is strictly read-only
    dry_out, calls = _execute_audit_workflow(
        {**base_args, "user_disposable_files": ["."], "dry_run": True},
        workspaces=[str(dummy_ws)],
    )
    assert calls == 0
    assert dry_out["git_states"] == [], f"workspace_paths=[] leaked WORKSPACES: {dry_out['git_states']}"
    assert dry_out["would_skip_preflight"] is True
    assert dry_out["stamp_result"] == {"written": False, "reason": "dry_run_read_only"}
    assert "<!-- finalize-audit-stamp -->" not in md2.read_text(encoding="utf-8")
    assert any("overly broad" in b.lower() for b in dry_out["preflight_blockers"])
    assert len(dry_out["verified_durable_copies"]) == 1
    assert dry_out["ignored_junk_files_count"] == 1
    assert dry_out["protected_non_scratch_assets_count"] == 12
    assert len(dry_out["download_asset_folders"]) >= 2 and all(f["folder_uri"].startswith("file://") for f in dry_out["download_asset_folders"])

    # 9a-2. dry_run=True + explicit write_stamp=True stamps DRY_RUN when clean (and refuses when preflight blocked),
    # exercised via LEGB-local args/WORKSPACES + skill_dir loader!
    md_dry_stamp = d2 / "2026-12-29_dry_stamp.md"
    md_dry_stamp.write_text("# Dry Stamp Test\n\n## Open Loops\n- None\n", encoding="utf-8")
    dry_blocked_out, _ = _execute_audit_workflow(
        {**base_args, "markdown_path": str(md_dry_stamp), "user_disposable_files": ["."], "dry_run": True, "write_stamp": True},
        legb_locals=True,
        use_skill_dir=True,
    )
    assert dry_blocked_out["stamp_result"] == {"written": False, "reason": "dry_run_preflight_blocked"}
    assert "<!-- finalize-audit-stamp -->" not in md_dry_stamp.read_text(encoding="utf-8")

    dry_stamped_out, dry_stamp_calls = _execute_audit_workflow(
        {**base_args, "markdown_path": str(md_dry_stamp), "dry_run": True, "write_stamp": True},
        legb_locals=True,
        use_skill_dir=True,
    )
    assert dry_stamp_calls == 0
    assert dry_stamped_out["would_skip_preflight"] is False
    assert dry_stamped_out["stamp_result"]["written"] is True
    assert dry_stamped_out["stamp_result"]["verdict_ceiling"] == "DRY_RUN"
    assert "*Finalization Audit: `DRY_RUN`" in md_dry_stamp.read_text(encoding="utf-8")

    # 9b. Pre-flight fail-fast (live run, NOT dry_run): invalid round_num, max_tokens, broad disp, md in brain -> 0 LLM tokens, 0 agent calls!
    for label, override in (
        ("round_0", {"round_num": 0}),
        ("round_4", {"round_num": 4}),
        ("max_tokens_str", {"max_tokens": "abc"}),
        ("max_tokens_bool", {"max_tokens": True}),
        ("max_tokens_neg", {"max_tokens": -50}),
        ("broad_disp", {"user_disposable_files": ["."]}),
        ("md_in_brain", {"markdown_path": str(b2 / "stranded_plan.md")}),
        ("single_auditor", {"auditors": ["transcript"]}),
    ):
        pf_out, pf_calls = _execute_audit_workflow({**base_args, **override})
        assert pf_calls == 0, f"Pre-flight {label} launched agents!"
        assert pf_out["audit_skipped_preflight"] is True
        assert pf_out["audit_tokens_used"] == 0
        assert pf_out["verdict_ceiling"] == "NOT_SAFE_TO_DELETE"
        assert pf_out["stamp_result"]["written"] is False

    # 9c. Live dual audit with observability (conversation_id, token breakdown, resolved model from transcript.jsonl) + host-side atomic stamping!
    aud_t_cid = "aaaaaaaa-1111-4000-8000-000000000001"
    aud_c_cid = "aaaaaaaa-1111-4000-8000-000000000002"
    for cid, mname, in_tok, out_tok, cache_tok in (
        (aud_t_cid, "gemini-3-pro-resolved", 4000, 350, 12000),
        (aud_c_cid, "gemini-3-pro-resolved", 2500, 280, 6000),
    ):
        alog = brain_root / cid / ".system_generated" / "logs"
        alog.mkdir(parents=True)
        (alog / "transcript.jsonl").write_text(
            json.dumps({
                "step_index": 0, "type": "PLANNER_RESPONSE", "model": mname,
                "input_tokens": in_tok, "output_tokens": out_tok, "cache_read_tokens": cache_tok,
            }) + "\n",
            encoding="utf-8",
        )

    class _MockHandle:
        def __init__(self, cid: str, result: dict, on_await=None):
            self.conversation_id = cid
            self._result = result
            self._on_await = on_await

        def __await__(self):
            async def _coro():
                if self._on_await:
                    self._on_await()
                return self._result
            return _coro().__await__()

    def _clean_mock_agent(prompt, **kwargs):
        if "Transcript Fidelity" in kwargs.get("role", ""):
            return _MockHandle(aud_t_cid, dict(clean_t))
        return _MockHandle(aud_c_cid, dict(clean_c))

    def _mock_tokens(target):
        if isinstance(target, _MockHandle):
            if target.conversation_id == aud_t_cid:
                return {"input_tokens": 4000, "output_tokens": 350, "cache_read_tokens": 12000, "total_tokens": 16350}
            return 8780  # int fallback -> supplements breakdown from child transcript.jsonl
        return 25130

    # Mark scratch, .user_uploaded, and stranded_plan.md disposable so live run reaches SAFE_TO_DELETE
    live_out, live_calls = _execute_audit_workflow(
        {**base_args, "user_disposable_files": ["scratch/", ".user_uploaded/", "stranded_plan.md"]},
        mock_agent=_clean_mock_agent,
        mock_tokens_used=_mock_tokens,
    )
    assert live_calls == 2
    assert live_out["audit_skipped_preflight"] is False
    assert live_out["verdict_ceiling"] == "SAFE_TO_DELETE"
    assert live_out["verdict_display"] == "SAFE TO DELETE (OPEN ITEMS RECORDED)"
    assert live_out["stamp_result"]["written"] is True
    assert "<!-- finalize-audit-stamp -->" in md2.read_text(encoding="utf-8")
    assert live_out["body_fingerprint"] in md2.read_text(encoding="utf-8")
    obs_t = live_out["auditor_observability"]["transcript"]
    obs_c = live_out["auditor_observability"]["cold_reader"]
    assert obs_t["conversation_id"] == aud_t_cid and obs_t["model"] == "gemini-3-pro-resolved"
    assert obs_t["tokens"] == {"input_tokens": 4000, "output_tokens": 350, "cache_read_tokens": 12000, "total_tokens": 16350}
    assert obs_c["conversation_id"] == aud_c_cid and obs_c["model"] == "gemini-3-pro-resolved"
    assert obs_c["tokens"]["total_tokens"] == 8780 and obs_c["tokens"]["input_tokens"] == 2500

    # 9d. write_stamp=False skips writing stamp
    md_nostamp = d2 / "2026-12-29_nostamp.md"
    md_nostamp.write_text("# Clean session\n\n## Open Loops\n- None\n", encoding="utf-8")
    ns_out, _ = _execute_audit_workflow(
        {
            **base_args,
            "markdown_path": str(md_nostamp),
            "user_disposable_files": ["scratch/", ".user_uploaded/", "stranded_plan.md", "copied_report.pdf"],
            "write_stamp": False,
        },
        mock_agent=_clean_mock_agent,
        mock_tokens_used=_mock_tokens,
    )
    assert ns_out["verdict_ceiling"] == "SAFE_TO_DELETE"
    assert ns_out["stamp_result"] == {"written": False, "reason": "write_stamp_disabled"}
    assert "<!-- finalize-audit-stamp -->" not in md_nostamp.read_text(encoding="utf-8")

    # 9e. Mid-audit body modification forces NOT_SAFE_TO_DELETE and refuses to stamp
    md_tamper = d2 / "2026-12-29_tamper.md"
    md_tamper.write_text("# Original body\n", encoding="utf-8")

    def _tampering_agent(prompt, **kwargs):
        if "Transcript Fidelity" in kwargs.get("role", ""):
            return _MockHandle(aud_t_cid, dict(clean_t), on_await=lambda: md_tamper.write_text("# Tampered body!\n", encoding="utf-8"))
        return _MockHandle(aud_c_cid, dict(clean_c))

    tamp_out, _ = _execute_audit_workflow(
        {
            **base_args,
            "markdown_path": str(md_tamper),
            "user_disposable_files": ["scratch/", ".user_uploaded/", "stranded_plan.md", "copied_report.pdf"],
        },
        mock_agent=_tampering_agent,
        mock_tokens_used=_mock_tokens,
    )
    assert tamp_out["verdict_ceiling"] == "NOT_SAFE_TO_DELETE"
    assert tamp_out["stamp_result"]["written"] is False and tamp_out["stamp_result"]["reason"] == "body_fingerprint_changed"
    assert any("changed during audit" in b for b in tamp_out["host_blockers"])

    # 9f. BudgetExceeded fails closed without stamping
    be_out, _ = _execute_audit_workflow(
        {**base_args, "markdown_path": str(md_nostamp), "user_disposable_files": ["scratch/", ".user_uploaded/", "stranded_plan.md", "copied_report.pdf"]},
        raise_budget_exceeded=True,
    )
    assert be_out["verdict_ceiling"] == "NOT_SAFE_TO_DELETE" and be_out["audit_incomplete"] is True
    assert be_out["stamp_result"]["written"] is False

# ---------------------------------------------------------------------------
# 10. Fail-closed exception checks (dir_birth_time, 60-child cap, unreadable child transcript)
# ---------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as td3:
    r3 = pathlib.Path(td3)
    assert core.dir_birth_time(r3 / "does_not_exist") is None
    # Linux dir_birth_time() fallback: when st_birthtime is unavailable, min(st_ctime, first transcript created_at)
    b_linux = r3 / "brain" / "20202020-2020-4000-8000-202020202020"
    (b_linux / ".system_generated" / "logs").mkdir(parents=True)
    (b_linux / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"step_index": 0, "type": "USER_INPUT", "created_at": "2020-05-01T12:00:00.123456789Z"}) + "\n",
        encoding="utf-8",
    )

    class _LinuxStat:
        st_ctime = 1900000000.0

    orig_stat = pathlib.Path.stat

    def _mock_linux_stat(self_p, *a, **kw):
        if self_p == b_linux:
            return _LinuxStat()
        return orig_stat(self_p, *a, **kw)

    pathlib.Path.stat = _mock_linux_stat
    try:
        linux_bt = core.dir_birth_time(b_linux)
    finally:
        pathlib.Path.stat = orig_stat
    expected_ts = core._parse_iso_timestamp("2020-05-01T12:00:00.123456Z")
    assert linux_bt is not None and expected_ts is not None and abs(linux_bt - expected_ts) < 1e-4, f"Linux dir_birth_time fallback failed: {linux_bt}"
    assert core._parse_iso_timestamp("not-a-timestamp") is None

    b3 = r3 / "brain" / "10101010-1010-1010-1010-101010101010"
    (b3 / ".system_generated" / "logs").mkdir(parents=True)
    scan_errs: list[str] = []
    core.scan_linked_storage(b3, b3 / ".system_generated" / "logs" / "missing.jsonl", errors=scan_errs)
    assert len(scan_errs) == 1 and "Could not read transcript" in scan_errs[0]

    # >60 children cap records a fail-closed error
    cids_62 = [f"00000000-0000-4000-8000-{i:012x}" for i in range(1, 63)]
    for cid in cids_62:
        (r3 / "brain" / cid / ".system_generated" / "logs").mkdir(parents=True)
        (r3 / "brain" / cid / ".system_generated" / "logs" / "transcript.jsonl").write_text(
            json.dumps({"content": "child worker"}), encoding="utf-8"
        )
    t_many = b3 / ".system_generated" / "logs" / "transcript.jsonl"
    t_many.write_text("\n".join(f'conversationId: "{c}"' for c in cids_62), encoding="utf-8")
    cap_errs: list[str] = []
    core.scan_linked_storage(b3, t_many, errors=cap_errs)
    assert any("capped at 60" in e for e in cap_errs)

    # Unreadable workspace in extract_and_check_referenced_paths records error fail-closed
    ws_errs: list[str] = []
    core.extract_and_check_referenced_paths("`docs/a.md`", b3, [str(r3 / "nonexistent_ws")], errors=ws_errs)
    assert len(ws_errs) == 1 and "Workspace directory inspection error" in ws_errs[0]

# ---------------------------------------------------------------------------
# 11. Prompt invariants & repository hygiene (zero leaked personal paths/secrets)
# ---------------------------------------------------------------------------
t_prompt_sample = core.build_transcript_prompt("e.md", "m.md", "0123456789abcdef", "s.md", "tf.jsonl", "None", [])
c_prompt_sample = core.build_cold_reader_prompt("m.md", "0123456789abcdef", "s.md", [], "/b", [], [], [], [], [], [])
assert "<USER_DISPOSABLE_FILES>" in t_prompt_sample
assert "10–12" in t_prompt_sample and "soft budget" in t_prompt_sample
assert "unsure" in t_prompt_sample and "you decide" in t_prompt_sample
assert ".user_uploaded/" in c_prompt_sample
assert "(Round " not in t_prompt_sample and "(Round " not in c_prompt_sample
assert "exact full path" in c_prompt_sample

# Hygiene: verify non-test tracked repo files contain zero real secrets or personal home paths
for doc_path in (
    PLUGIN_ROOT / "README.md",
    PLUGIN_ROOT / "CHANGELOG.md",
    PLUGIN_ROOT / "plugin.json",
    PLUGIN_ROOT / "skills" / "finalize" / "SKILL.md",
    PLUGIN_ROOT / "skills" / "finalize" / "references" / "output-template.md",
    CORE_SCRIPT,
    EXTRACT_SCRIPT,
    AUDIT_SCRIPT,
):
    doc_txt = doc_path.read_text(encoding="utf-8")
    assert not re.search(r"(?i)C:\\Users\\(?!<username>|dev\b)[A-Za-z0-9._-]+", doc_txt), f"Personal Windows path leaked in {doc_path}"
    assert core.scan_potential_secrets(doc_txt) == [], f"Potential secret found in {doc_path}: {core.scan_potential_secrets(doc_txt)}"

print(json.dumps({
    "all_audit_workflow_regression_tests_passed": True,
    "plugin_root": str(PLUGIN_ROOT),
    "git_state_tests_run": git_tested,
}, indent=2))
