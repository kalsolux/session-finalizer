"""
Regression test suite for session-finalizer's Stage 3 audit_workflow.py.

Can be executed either via Antigravity's `run_workflow` (ScriptPath=<this file>)
or directly with any standard Python 3.10+ interpreter:
    python tests/test_audit_workflow.py
"""
import ast
import hashlib
import json
import os
import pathlib
import tempfile

# Support both direct Python execution (__file__) and run_workflow exec (no __file__)
if "__file__" in globals():
    PLUGIN_ROOT = pathlib.Path(__file__).resolve().parent.parent
else:
    PLUGIN_ROOT = pathlib.Path.home() / ".gemini" / "config" / "plugins" / "session-finalizer"

AUDIT_SCRIPT = PLUGIN_ROOT / "skills" / "finalize" / "scripts" / "audit_workflow.py"
SRC = AUDIT_SCRIPT.read_text(encoding="utf-8")

# 1. AST syntax check (wrapped in async def to support run_workflow's top-level await)
ast.parse("async def _workflow_entry():\n" + "\n".join("  " + ln for ln in SRC.splitlines()))

# Load helper functions + compute_verdict_summary without executing top-level workflow I/O
prefix = SRC.split("\n# ---------------------------------------------------------------------------\n# Host-side validation", 1)[0]
verdict_src = SRC[SRC.index("def compute_verdict_summary("):SRC.index("\ncommon_report = {")]

ns = {
    "args": {
        "markdown_path": "dummy.md",
        "extract_path": "dummy_ext.md",
        "transcript_path": "dummy_t.jsonl",
        "transcript_full_path": "dummy_tf.jsonl",
        "brain_dir": tempfile.gettempdir(),
    },
    "WORKSPACES": [],
}
exec(prefix + "\n" + verdict_src, ns)

# 2. STAMP_FOOTER_RE inline preservation & trailing footer invariance
stamp_re = ns["STAMP_FOOTER_RE"]
body_with_inline = (
    "# Report\n\n"
    "This file mentions `<!-- finalize-audit-stamp -->` inline in prose.\n\n"
    "## Details\nAll facts preserved.\n"
)
expected_hash = hashlib.sha256((body_with_inline.rstrip() + "\n").encode("utf-8")).hexdigest()[:16]
for suffix in (
    "",
    "\n<!-- finalize-audit-stamp -->\n---\n*Finalization Audit: `SAFE_TO_DELETE` | Audited: 2026-12-25 | Rounds: `1` | Auditor tier: `pro` | Content SHA-256: `deadbeef`*\n",
    "\n<!-- finalize-audit-stamp -->\n---\n*Finalization Audit: `SAFE_TO_DELETE` | Audited: 2026-12-27 | Rounds: `1` | Auditor tier: `pro` | Body fingerprint (16-hex LF): `deadbeef`*\n",
    "\n\n<!-- finalize-audit-stamp -->\n*Finalization Audit: `NOT_SAFE_TO_DELETE` | Audited: 2026-12-25*\n",
):
    stripped = stamp_re.sub("", body_with_inline + suffix).rstrip() + "\n"
    got_hash = hashlib.sha256(stripped.encode("utf-8")).hexdigest()[:16]
    assert got_hash == expected_hash, f"STAMP_FOOTER_RE mismatch for suffix={suffix!r}"

# 3. scan_potential_secrets across all 12 families + placeholder/public-key skip
secret_lines = [
    "-----BEGIN RSA PRIVATE KEY-----",
    "sk-ant-api03-abcdefghijklmnopqrstuvwxyz123456",
    "ghp_1234567890abcdefghijklmnopqrstuv",
    "AIzaSyD-1234567890abcdefghijklmnopqrstu",
    "AKIA1234567890ABCDEF",
    "xoxb-1234567890-1234567890123-AbCdEfGhIjKlMnOpQrStUvWx",
    "AGE-SECRET-KEY-1QQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQ",
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc123def456ghi789",
    "postgres://admin:SuperSecretPass99@db.internal:5432/prod",
    "Authorization: Bearer tok_live_9876543210abcdefghijklmnop",
    "hf_1234567890abcdefghijklmnop",
    "DB_PASSWORD=VeryRealProductionPass12345!",
    # Non-secrets (must NOT trigger):
    "AKIAIOSFODNN7EXAMPLE",
    "sk-ant-REDACTED-placeholder-value-1234567890",
    "xoxb-EXAMPLE-1234567890-placeholder",
    "age1xyz999publicrecipientkey000000000000000000000000000000",
    "DB_PASSWORD=<your-db-password>",
    "DB_PASSWORD=CHANGE_ME_LOCAL_DEV_1234",
]
findings = ns["scan_potential_secrets"]("\n".join(secret_lines))
assert len(findings) == 12, f"Expected 12 secret detections across all 12 families, got {len(findings)}: {findings}"
assert all(
    raw_s not in f
    for f in findings
    for raw_s in ("AbCdEfGhIjKlMnOpQrStUvWx", "abcdefghijklmnopqrstuvwxyz", "SuperSecretPass99", "VeryRealProductionPass12345", "9876543210abcdefgh")
), f"Raw secret leaked in preview: {findings}"

# 4. Storage scanning, junk filter, .tempmediaStorage exclusion, auditor & peer skip, real child + grandchild capture, image batching, durable-path priority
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
        json.dumps({"content": "You are an independent, skeptical **Cold-Reader, Reality & Asset Auditor**."}),
        encoding="utf-8",
    )
    (auditor / ".tempmediaStorage" / "a.png").write_bytes(b"a")

    (peer / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "<USER_REQUEST> @[Quote] side chat </USER_REQUEST>"}),
        encoding="utf-8",
    )
    (peer / ".user_uploaded" / "peer.png").write_bytes(b"peer")

    (mention_peer / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "<USER_REQUEST>other chat</USER_REQUEST>"}),
        encoding="utf-8",
    )
    (mention_peer / ".user_uploaded" / "mention_peer.png").write_bytes(b"peer2")

    (root_conv_peer / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "Root-referenced peer chat"}),
        encoding="utf-8",
    )
    (root_conv_peer / ".user_uploaded" / "root_peer.png").write_bytes(b"peer3")

    (real_child / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": f'Generate diagram; spawned conversationId: "{grandchild.name}"'}),
        encoding="utf-8",
    )
    (real_child / "diagram.png").write_bytes(b"diagram")
    (real_child / ".tempmediaStorage" / "c.png").write_bytes(b"c")

    (grandchild / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "Grandchild image gen"}),
        encoding="utf-8",
    )
    (grandchild / "grandchild_out.png").write_bytes(b"gc_img")

    (brain_root / "tempmediaStorage" / "uploaded_copy.png").write_bytes(b"pdfdata")  # same hash as spec.pdf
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

    own = ns["scan_dir_assets"](parent, "this_conversation_storage")
    assert len(own) == 14, f"Expected 14 own assets (1 pdf + 10 png + 3 scratch), got {len(own)}"
    assert not any(".tempmediaStorage" in x["relative_path"] for x in own)
    assert any(x["location"] == "conversation_scratch" and x["relative_path"].endswith("temp.txt") for x in own)
    junk_hits = [x["relative_path"] for x in own if ns["is_obviously_useless_junk"](x)]
    assert any(p.endswith("empty.txt") for p in junk_hits) and any(p.endswith("debug.log") for p in junk_hits)
    assert not any(p.endswith("temp.txt") or p.endswith("spec.pdf") for p in junk_hits)

    comp = ns["compact_storage_for_prompt"](own)
    assert sum(1 for x in comp if x["location"] == "user_uploaded_attachment_image_batch") == 1
    assert sum(1 for x in comp if x["location"] == "user_uploaded_attachment") == 1

    linked, notes = ns["scan_linked_storage"](parent, tfile)
    linked_pairs = [(x["location"], x["relative_path"]) for x in linked]
    assert linked_pairs == [
        (f"linked_child_conversation:{real_child.name}", "diagram.png"),
        (f"linked_grandchild_conversation:{grandchild.name}", "grandchild_out.png"),
        ("temp_media_storage", "My Shot (1).png"),
        ("temp_media_storage", "unique_media.png"),
        ("temp_media_storage", "uploaded_copy.png"),
    ], f"Unexpected linked assets: {linked_pairs} | notes={notes}"
    assert any(auditor.name in n and "internal /finalize" in n for n in notes)
    assert any(peer.name in n and "independent peer" in n for n in notes)
    assert any(mention_peer.name in n and "independent peer" in n for n in notes)
    assert any(root_conv_peer.name in n and "independent peer" in n for n in notes)

    # Durable path prioritization + workspace root/spaced paths + OS junk/.gitignore & CLI skip
    (ws / "README.md").write_text("# readme", encoding="utf-8")
    (ws / "docs" / "real.md").write_text("# ok", encoding="utf-8")
    (ws / "docs" / "My Report (v2).md").write_text("# ok2", encoding="utf-8")
    durable_abs = desktop_dir / "final_handoff.md"
    durable_abs.write_text("# handoff", encoding="utf-8")
    md_sample = "\n".join(
        [
            "## Deliverables & Where They Live",
            f"- `{peer / '.user_uploaded' / 'peer.png'}`",
        ]
        + [f"- `{parent / '.user_uploaded' / f'shot_{i:02d}.png'}`" for i in range(50)]
        + [
            f"- `{durable_abs}`",
            "- `D:\\?`",
            "- `README.md`",
            "- `docs/real.md`",
            "- `docs/My Report (v2).md`",
            "- `docs/missing.md`",
            "- `.gitignore` ignores `Thumbs.db`, `desktop.ini`, `.DS_Store`",
            "- `pwsh.exe -NoProfile -File extract.ps1`",
        ]
    )
    ref_checks = ns["extract_and_check_referenced_paths"](md_sample, parent, [str(ws)])
    ref_by_path = {pathlib.Path(r["path"]).name: r["exists"] for r in ref_checks}
    ref_rec_by_name = {pathlib.Path(r["path"]).name: r for r in ref_checks}
    assert ref_by_path.get("final_handoff.md") is True, f"Durable path crowded out: {ref_checks}"
    assert ref_rec_by_name["final_handoff.md"].get("in_other_conversation_storage") is False
    assert ref_rec_by_name["peer.png"]["inside_ephemeral_conversation_storage"] is False
    assert ref_rec_by_name["peer.png"]["in_other_conversation_storage"] is True
    assert ref_rec_by_name["shot_00.png"]["inside_ephemeral_conversation_storage"] is True
    assert ref_rec_by_name["shot_00.png"]["in_other_conversation_storage"] is False
    if os.name == "nt":
        assert not any("?" in r["path"] for r in ref_checks), f"Windows '?' wildcard leaked into referenced_paths: {ref_checks}"
    assert ref_by_path.get("README.md") is True, f"Workspace root file not checked: {ref_checks}"
    assert ref_by_path.get("My Report (v2).md") is True, f"Spaced relative path not checked: {ref_checks}"
    assert ref_by_path.get("real.md") is True
    assert ref_by_path.get("missing.md") is False
    assert "Thumbs.db" not in ref_by_path and "desktop.ini" not in ref_by_path and ".DS_Store" not in ref_by_path
    assert not any("pwsh.exe" in r["path"] for r in ref_checks)

    # Extract freshness check (clean Stage 2/3 activity vs stale user/code/command activity)
    ext_file = parent / "scratch" / "_finalize_extract.md"
    ext_file.write_text("# Extract\n- **Transcript Snapshot:** 2 lines (last step_index: 1)\n", encoding="utf-8")
    t_fresh = parent / ".system_generated" / "logs" / "transcript_fresh.jsonl"
    base_lines = [
        json.dumps({"step_index": 0, "type": "USER_INPUT", "content": "hi"}),
        json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "content": "ok"}),
    ]
    # Allowed Stage 2/3 tail: writing durable_abs (including compact JSON-string Path) + sole extract_session.ps1 + Stage 3 run_workflow
    t_fresh.write_text("\n".join(base_lines + [
        json.dumps({"step_index": 2, "type": "PLANNER_RESPONSE", "tool_calls": [
            {"name": "write_file", "args": {"Path": json.dumps(str(durable_abs))}},
            {"name": "run_command", "args": {"CommandLine": json.dumps(r'pwsh -NoProfile -ExecutionPolicy Bypass -File "C:\My Plugins\extract_session.ps1" -BrainDir "C:\b" -WorkspacePath "C:\ws1;C:\ws2"')}},
            {"name": "run_workflow", "args": {"ScriptPath": json.dumps(r"C:\plugins\audit_workflow.py"), "Description": json.dumps("Stage 3")}},
        ]}),
    ]), encoding="utf-8")
    assert ns["check_extract_freshness"](ext_file, t_fresh, durable_abs, parent) == []

    # Stale tail: new USER_INPUT
    t_fresh.write_text("\n".join(base_lines + [
        json.dumps({"step_index": 2, "type": "USER_INPUT", "content": "also fix X"}),
    ]), encoding="utf-8")
    assert len(ns["check_extract_freshness"](ext_file, t_fresh, durable_abs, parent)) == 1

    # Stale tail: non-handoff workspace file edit (compact JSON-encoded Path)
    t_fresh.write_text("\n".join(base_lines + [
        json.dumps({"step_index": 2, "type": "PLANNER_RESPONSE", "tool_calls": [
            {"name": "edit_file", "args": {"Path": json.dumps(str(ws / "README.md"))}},
        ]}),
    ]), encoding="utf-8")
    assert len(ns["check_extract_freshness"](ext_file, t_fresh, durable_abs, parent)) == 1

    # Stale tail: non-extract shell command & chained extract_session.ps1 spoof (L3)
    for bad_cmd in (
        "pytest",
        "git commit -am x; echo extract_session.ps1",
        'pwsh -File extract_session.ps1 && whoami',
        'pwsh -Command "echo hi; # -File extract_session.ps1"',
        'pwsh -File extract_session.ps1 -WorkspacePath "$(whoami)"',
        "echo extract_session.ps1",
    ):
        assert not ns["is_sole_extract_command"](bad_cmd), f"Bad command slipped past is_sole_extract_command: {bad_cmd}"
        t_fresh.write_text("\n".join(base_lines + [
            json.dumps({"step_index": 2, "type": "PLANNER_RESPONSE", "tool_calls": [
                {"name": "run_command", "args": {"CommandLine": json.dumps(bad_cmd)}},
            ]}),
        ]), encoding="utf-8")
        assert len(ns["check_extract_freshness"](ext_file, t_fresh, durable_abs, parent)) == 1, f"Freshness missed bad_cmd={bad_cmd}"

    # Allowed sole extract_session.ps1 command variants (multi-workspace semicolon inside quotes, spaced paths, & operator)
    for good_cmd in (
        r'pwsh -NoProfile -ExecutionPolicy Bypass -File "C:\Users\dev\extract_session.ps1" -BrainDir "C:\b" -WorkspacePath "C:\ws1;C:\ws2"',
        r'& "C:\Program Files\PowerShell\7\pwsh.exe" -File extract_session.ps1 -BrainDir "C:\b"',
        r'pwsh -File extract_session.ps1 -BrainDir C:\b',
    ):
        assert ns["is_sole_extract_command"](good_cmd), f"Valid extract command rejected: {good_cmd}"
        assert ns["is_sole_extract_command"](json.dumps(good_cmd)), f"Compact JSON-wrapped valid command rejected: {good_cmd}"

    # Stale tail: ask_question, send_message, non-audit run_workflow (M1)
    for stale_tc in (
        {"name": "ask_question", "args": {"questions": "[]"}},
        {"name": "send_message", "args": {"Recipient": "abc", "Message": "hi"}},
        {"name": "run_workflow", "args": {"ScriptPath": json.dumps(r"C:\other\worker.py"), "Description": json.dumps("Deploy")}},
        {"name": "run_workflow", "args": {"Script": json.dumps("print(1)"), "Description": json.dumps("Ad-hoc")}},
    ):
        t_fresh.write_text("\n".join(base_lines + [
            json.dumps({"step_index": 2, "type": "PLANNER_RESPONSE", "tool_calls": [stale_tc]}),
        ]), encoding="utf-8")
        assert len(ns["check_extract_freshness"](ext_file, t_fresh, durable_abs, parent)) == 1, f"Freshness missed {stale_tc['name']}"

    # Fail-closed freshness: malformed JSON line after snapshot
    t_fresh.write_text("\n".join(base_lines + ["{not valid json"]), encoding="utf-8")
    assert len(ns["check_extract_freshness"](ext_file, t_fresh, durable_abs, parent)) == 1

# 5. Prompt invariants: Cold-Reader .user_uploaded/ isolation, Transcript <USER_DISPOSABLE_FILES>, soft image budget, hesitant/delegated rules, no "(Round " bias
t_prompt_src = SRC[SRC.index("def build_transcript_prompt("):SRC.index("def build_cold_reader_prompt(")]
c_prompt_src = SRC[SRC.index("def build_cold_reader_prompt("):SRC.index("async def run_audits(")]
assert "<USER_DISPOSABLE_FILES>" in t_prompt_src
assert "10–12" in t_prompt_src and "soft budget" in t_prompt_src
assert "unsure" in t_prompt_src and "you decide" in t_prompt_src
assert ".user_uploaded/" in c_prompt_src
assert "(Round {" not in t_prompt_src and "(Round {" not in c_prompt_src

# 6. extract_handoff_caveats & all compute_verdict_summary cases
md_clean = (
    "## Unverified Claims, Assumptions & Hypotheses\n"
    "*(Quarantine...)*\n"
    "- None — all claims were empirically verified.\n\n"
    "## Open Loops, Unresolved Questions & Next Steps\n"
    "- [x] Completed earlier check\n"
    "- None\n"
)
cav_clean = ns["extract_handoff_caveats"](md_clean, [{"dirty_count": 0}], {})
assert cav_clean["open_loops_count"] == 0 and cav_clean["unverified_claims_count"] == 0 and cav_clean["caveats_summary"] == ""

md_open = (
    "## Unverified Claims, Assumptions & Hypotheses\n"
    "- Timeout behavior under high load — not benchmarked.\n\n"
    "## Open Loops, Unresolved Questions & Next Steps\n"
    "- [ ] Rotate staging webhook secret\n"
    "- [ ] Re-run integration tests after deploy\n"
)
cav_open = ns["extract_handoff_caveats"](md_open, [{"dirty_count": 2}], {"transcript": {"minor_suggestions": ["Tighten wording"]}})
assert cav_open["open_loops_count"] == 2 and cav_open["unverified_claims_count"] == 1
assert cav_open["dirty_git_files_count"] == 2 and cav_open["minor_suggestions_count"] == 1
assert "minor auditor" not in cav_open["caveats_summary"], f"Minor notes leaked into top caveats_summary: {cav_open['caveats_summary']}"
assert cav_open["caveats_summary"] == "2 open loops · 1 unverified claim · 2 uncommitted git files"

clean_t = {"safe_to_delete": True, "blocking_omissions": [], "unverified_or_exaggerated_claims": [], "open_loop_gaps": [], "unapproved_disposables": []}
clean_c = {"safe_to_delete": True, "cold_reader_gaps": [], "reverification_gaps": [], "disk_mismatches": [], "unlisted_stranded_assets": [], "assets_requiring_download": []}

res_clean = ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": dict(clean_c)}, [], [], cav_clean)
assert res_clean["verdict_ceiling"] == "SAFE_TO_DELETE" and res_clean["verdict_display"] == "SAFE TO DELETE"

res_open = ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": dict(clean_c)}, [], [], cav_open)
assert res_open["verdict_ceiling"] == "SAFE_TO_DELETE" and res_open["verdict_display"] == "SAFE TO DELETE (OPEN ITEMS RECORDED)"

t_unapproved = dict(clean_t, safe_to_delete=True, unapproved_disposables=[".user_uploaded/ not explicitly approved"])
assert ns["compute_verdict_summary"]({"transcript": t_unapproved, "cold_reader": dict(clean_c)}, [])["verdict_ceiling"] == "NOT_SAFE_TO_DELETE"

# Protected non-scratch asset floor prevents LLM from silently waiving real artifacts/uploads to SAFE_TO_DELETE
protected_sample = [{"location": "this_conversation_storage", "relative_path": "plan.md", "full_path": "/brain/id/plan.md", "size_bytes": 512}]
res_prot = ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": dict(clean_c)}, [], protected_sample, cav_clean)
assert res_prot["verdict_ceiling"] == "SAFE_AFTER_SAVING_ASSETS" and len(res_prot["host_protected_assets"]) == 1

# Cross-chat .user_uploaded mention must NOT suppress own chat's protected image batch
if os.name == "nt":
    own_upload_dir = "C:\\brain\\11111111-1111-1111-1111-111111111111\\.user_uploaded"
    other_upload_dir = "C:\\brain\\22222222-2222-2222-2222-222222222222\\.user_uploaded"
    own_upload_slash = "C:/brain/11111111-1111-1111-1111-111111111111/.user_uploaded"
    upload_sep = "\\"
else:
    own_upload_dir = "/brain/11111111-1111-1111-1111-111111111111/.user_uploaded"
    other_upload_dir = "/brain/22222222-2222-2222-2222-222222222222/.user_uploaded"
    own_upload_slash = own_upload_dir
    upload_sep = "/"
own_upload_batch = [
    {"location": "user_uploaded_attachment", "relative_path": f".user_uploaded/s_{i:02d}.png", "full_path": f"{own_upload_dir}{upload_sep}s_{i:02d}.png", "size_bytes": 100}
    for i in range(10)
]
c_other_chat_dl = dict(clean_c, safe_to_delete=False, assets_requiring_download=[f"10 images in {other_upload_dir}"])
res_cross_chat = ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_other_chat_dl}, [], own_upload_batch, cav_clean)
assert len(res_cross_chat["host_protected_assets"]) == 1, f"Other chat's .user_uploaded suppressed own batch protection: {res_cross_chat}"
c_own_rel_dl = dict(clean_c, safe_to_delete=False, assets_requiring_download=["10 images in .user_uploaded/"])
res_own_rel = ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_own_rel_dl}, [], own_upload_batch, cav_clean)
assert res_own_rel["host_protected_assets"] == [], f"Relative .user_uploaded/ shorthand caused duplicate host_protected_assets: {res_own_rel}"
c_own_slash_dl = dict(clean_c, safe_to_delete=False, assets_requiring_download=[f"10 images in {own_upload_slash}"])
res_own_slash = ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_own_slash_dl}, [], own_upload_batch, cav_clean)
assert res_own_slash["host_protected_assets"] == [], f"Slash-normalized own dir caused duplicate host_protected_assets: {res_own_slash}"

c_dl = dict(clean_c, safe_to_delete=False, assets_requiring_download=["10 images in .user_uploaded/"])
assert ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_dl}, [])["verdict_ceiling"] == "SAFE_AFTER_SAVING_ASSETS"
c_unlisted = dict(clean_c, safe_to_delete=False, unlisted_stranded_assets=["diagram.png"], assets_requiring_download=["diagram.png"])
assert ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_unlisted}, [])["verdict_ceiling"] == "NOT_SAFE_TO_DELETE"
c_anom = dict(clean_c, safe_to_delete=False)
res_c_anom = ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_anom}, [])
assert res_c_anom["verdict_ceiling"] == "NOT_SAFE_TO_DELETE" and res_c_anom["blocking_count"] >= 1
assert any("without listing any blocking findings" in b for b in res_c_anom["host_blockers"]), f"M3 empty-reason guard missed cold_reader: {res_c_anom}"
t_anom = dict(clean_t, safe_to_delete=False)
res_t_anom = ns["compute_verdict_summary"]({"transcript": t_anom, "cold_reader": dict(clean_c)}, [])
assert res_t_anom["verdict_ceiling"] == "NOT_SAFE_TO_DELETE" and res_t_anom["blocking_count"] >= 1
assert any("without listing any blocking findings" in b for b in res_t_anom["host_blockers"]), f"M3 empty-reason guard missed transcript: {res_t_anom}"
single = ns["compute_verdict_summary"]({"transcript": dict(clean_t)}, [])
assert single["verdict_ceiling"] == "NOT_SAFE_TO_DELETE" and single["audit_incomplete"] is True
assert ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": dict(clean_c)}, ["Secret detected"])["verdict_ceiling"] == "NOT_SAFE_TO_DELETE"

# 7. End-to-end host-section dry_run execution (verifies broad-disposable guard, dir-prefix disposables + SHA-256 dedup, SHA-256 durable-copy match, junk ignore, protected non-scratch count)
with tempfile.TemporaryDirectory() as td2:
    r2 = pathlib.Path(td2)
    b2 = r2 / "brain" / "99999999-9999-9999-9999-999999999999"
    tm2 = r2 / "brain" / "tempmediaStorage"
    d2 = r2 / "desktop"
    for p in (b2 / ".system_generated" / "logs", b2 / "scratch", b2 / ".user_uploaded", tm2, d2):
        p.mkdir(parents=True)
    (b2 / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"step_index": 0, "type": "USER_INPUT", "content": "hi tempmediaStorage/dup_upload.png"}) + "\n",
        encoding="utf-8",
    )
    (b2 / "scratch" / "_finalize_extract.md").write_text(
        "# Extract\n- **Transcript Snapshot:** 1 lines (last step_index: 0)\n",
        encoding="utf-8",
    )
    (b2 / "scratch" / "probe.py").write_text("print(1)", encoding="utf-8")
    (b2 / "scratch" / "empty.txt").write_bytes(b"")
    (b2 / ".user_uploaded" / "orig.png").write_bytes(b"UPLOADED_IMG_BYTES_123")
    for img_i in range(9):
        (b2 / ".user_uploaded" / f"extra_{img_i:02d}.png").write_bytes(f"EXTRA_IMG_{img_i}".encode("utf-8"))
    (tm2 / "dup_upload.png").write_bytes(b"UPLOADED_IMG_BYTES_123")
    (b2 / "copied_report.pdf").write_bytes(b"IDENTICAL_REPORT_BYTES")
    (b2 / "stranded_plan.md").write_text("# Uncopied plan", encoding="utf-8")
    (d2 / "copied_report.pdf").write_bytes(b"IDENTICAL_REPORT_BYTES")
    md2 = d2 / "2026-12-25_session.md"
    md2.write_text(
        f"# Session\n\n## Deliverables & Where They Live\n- `{md2}`\n- `{d2 / 'copied_report.pdf'}`\n\n"
        "## Open Loops, Unresolved Questions & Next Steps\n- [ ] Follow up with team\n",
        encoding="utf-8",
    )
    import io, contextlib
    dry_src = SRC.split("\nelse:\n    audit_results = None", 1)[0]

    # 7a. Broad "." disposable rejected; durable copy matched; empty junk ignored; unapproved non-scratch protected
    buf = io.StringIO()
    dry_ns = {
        "args": {
            "markdown_path": str(md2),
            "extract_path": str(b2 / "scratch" / "_finalize_extract.md"),
            "transcript_path": str(b2 / ".system_generated" / "logs" / "transcript.jsonl"),
            "transcript_full_path": str(b2 / ".system_generated" / "logs" / "transcript_full.jsonl"),
            "brain_dir": str(b2),
            "workspace_paths": [],
            "user_disposable_files": ["."],
            "dry_run": True,
        },
        "WORKSPACES": [],
    }
    with contextlib.redirect_stdout(buf):
        exec(dry_src, dry_ns)
    dry_out = json.loads(buf.getvalue())
    assert any("overly broad" in b.lower() for b in dry_out["host_blockers"]), f"Broad '.' disposable not blocked: {dry_out['host_blockers']}"
    assert len(dry_out["verified_durable_copies"]) == 1 and dry_out["verified_durable_copies"][0]["relative_path"] == "copied_report.pdf"
    assert dry_out["ignored_junk_files_count"] == 1
    assert dry_out["protected_non_scratch_assets_count"] == 12  # stranded_plan.md + 10 .user_uploaded pngs + dup_upload.png
    # Verify common_report compacts large image batches instead of dumping individual filenames
    inv_batches = [x for x in dry_out["storage_inventory"] if x.get("location") == "user_uploaded_attachment_image_batch"]
    assert len(inv_batches) == 1 and inv_batches[0]["image_count"] == 10, f"common_report storage_inventory not compacted: {dry_out['storage_inventory']}"
    assert dry_out["handoff_caveats"]["open_loops_count"] == 1

    # 7b. Directory-prefix disposables ("scratch/", ".user_uploaded/") + SHA-256 dedup of tempmediaStorage copy + compacted acknowledged_disposable
    buf2 = io.StringIO()
    dry_ns2 = {
        "args": {
            **dry_ns["args"],
            "user_disposable_files": ["scratch/", ".user_uploaded/"],
        },
        "WORKSPACES": [],
    }
    with contextlib.redirect_stdout(buf2):
        exec(dry_src, dry_ns2)
    dry_out2 = json.loads(buf2.getvalue())
    assert dry_out2["host_blockers"] == [], f"Unexpected blockers: {dry_out2['host_blockers']}"
    disp_batches = [x for x in dry_out2["acknowledged_disposable"] if x.get("location") == "user_uploaded_attachment_image_batch"]
    assert len(disp_batches) == 1 and disp_batches[0]["image_count"] == 10, f"common_report acknowledged_disposable not compacted: {dry_out2['acknowledged_disposable']}"
    disp_rels = {x.get("relative_path") for x in dry_out2["acknowledged_disposable"] if x.get("relative_path")}
    assert "dup_upload.png" in disp_rels, f"SHA-256 disposable dedup missed tempmediaStorage copy: {disp_rels}"
    assert any(p.endswith("probe.py") for p in disp_rels)
    assert dry_out2["protected_non_scratch_assets_count"] == 1  # only stranded_plan.md remains
    # M2 + L4 + clean canary verification on dry_run output
    assert len(dry_out2["body_fingerprint"]) == 16 and dry_out2["body_fingerprint"] == dry_out2["markdown_sha256"]
    assert dry_out2["auditor_max_tokens"] == 3_000_000
    assert dry_out2["canary_warnings"] == []
    assert "max_tokens=auditor_max_tokens" in SRC and "_test_model" not in SRC

    # Custom max_tokens override
    buf3 = io.StringIO()
    dry_ns3 = {"args": {**dry_ns2["args"], "max_tokens": 500_000}, "WORKSPACES": []}
    with contextlib.redirect_stdout(buf3):
        exec(dry_src, dry_ns3)
    assert json.loads(buf3.getvalue())["auditor_max_tokens"] == 500_000

# 8. Fail-closed inventory checks (dir_birth_time -> None, unreadable transcript, >60-child cap)
with tempfile.TemporaryDirectory() as td3:
    r3 = pathlib.Path(td3)
    assert ns["dir_birth_time"](r3 / "does_not_exist") is None, "dir_birth_time must return None on stat error, not 0.0"
    b3 = r3 / "brain" / "10101010-1010-1010-1010-101010101010"
    (b3 / ".system_generated" / "logs").mkdir(parents=True)
    scan_errs = []
    ns["scan_linked_storage"](b3, b3 / ".system_generated" / "logs" / "missing.jsonl", errors=scan_errs)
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
    cap_errs = []
    ns["scan_linked_storage"](b3, t_many, errors=cap_errs)
    assert any("capped at 60" in e for e in cap_errs), f"60-child cap did not record fail-closed error: {cap_errs}"

# 9. Format-drift canaries + redacted real-transcript fixture validation
FIXTURES_DIR = PLUGIN_ROOT / "tests" / "fixtures"
REAL_FIXTURE = FIXTURES_DIR / "redacted_real_transcript.jsonl"
assert REAL_FIXTURE.is_file(), f"Missing redacted fixture: {REAL_FIXTURE}"
with tempfile.TemporaryDirectory() as td4:
    r4 = pathlib.Path(td4)
    clean_ext = r4 / "_finalize_extract.md"
    clean_ext.write_text("# Extract\n- **Transcript Snapshot:** 12 lines (last step_index: 11)\n", encoding="utf-8")
    assert ns["check_transcript_canaries"](REAL_FIXTURE, clean_ext) == [], "Clean redacted real fixture tripped canaries"
    # Freshness on real fixture: snapshot at 12 is fresh; snapshot at 6 flags compact-encoded write_file/ask_question
    assert ns["check_extract_freshness"](clean_ext, REAL_FIXTURE, r4 / "handoff.md", r4) == []
    stale_ext = r4 / "_finalize_extract_stale.md"
    stale_ext.write_text("# Extract\n- **Transcript Snapshot:** 6 lines (last step_index: 5)\n", encoding="utf-8")
    assert len(ns["check_extract_freshness"](stale_ext, REAL_FIXTURE, r4 / "handoff.md", r4)) == 1

    # Canary: completed command with unrecognized exit format
    t_drift_cmd = r4 / "drift_cmd.jsonl"
    t_drift_cmd.write_text("\n".join([
        json.dumps({"step_index": 0, "type": "USER_INPUT", "content": "run tests"}),
        json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "tool_calls": [{"name": "run_command", "args": {"CommandLine": "pytest"}}]}),
        json.dumps({"step_index": 2, "type": "GENERIC", "status": "DONE", "content": "Finished (rc=0)"}),
    ]), encoding="utf-8")
    c_cmd = ns["check_transcript_canaries"](t_drift_cmd, clean_ext)
    assert any("0 command exit statuses matched" in b for b in c_cmd), f"Command exit drift missed: {c_cmd}"

    # Canary: schema renamed (0 USER_INPUT/PLANNER_RESPONSE)
    t_drift_schema = r4 / "drift_schema.jsonl"
    t_drift_schema.write_text(json.dumps({"kind": "MSG_V2", "body": "hello"}) + "\n", encoding="utf-8")
    c_schema = ns["check_transcript_canaries"](t_drift_schema, clean_ext)
    assert any("0 recognized USER_INPUT/PLANNER_RESPONSE" in b for b in c_schema), f"Schema drift missed: {c_schema}"

    # Canary: malformed JSON line
    t_bad_json = r4 / "bad_json.jsonl"
    t_bad_json.write_text(json.dumps({"type": "USER_INPUT", "content": "ok"}) + "\n{broken\n", encoding="utf-8")
    c_bad = ns["check_transcript_canaries"](t_bad_json, clean_ext)
    assert any("malformed JSON" in b for b in c_bad), f"Malformed JSON canary missed: {c_bad}"

    # Canary: tool calls with 0 GENERIC steps
    t_no_gen = r4 / "no_gen.jsonl"
    t_no_gen.write_text("\n".join([
        json.dumps({"type": "USER_INPUT", "content": "check"}),
        json.dumps({"type": "PLANNER_RESPONSE", "tool_calls": [{"name": "read_file", "args": {"Path": "a"}}, {"name": "read_file", "args": {"Path": "b"}}]}),
    ]), encoding="utf-8")
    c_nogen = ns["check_transcript_canaries"](t_no_gen, clean_ext)
    assert any("0 GENERIC result steps" in b for b in c_nogen), f"Missing GENERIC canary missed: {c_nogen}"

    # Canary: Stage 1 Section 0 banner propagated to Stage 3 blockers
    canary_ext = r4 / "_finalize_extract_canary.md"
    canary_ext.write_text("# Extract\n## 0. Format-Drift / Parser Canaries\n- **WARNING:** bad\n", encoding="utf-8")
    c_s1 = ns["check_transcript_canaries"](REAL_FIXTURE, canary_ext)
    assert any("Stage 1 extractor reported" in b for b in c_s1), f"Stage 1 canary banner not propagated: {c_s1}"

# 10. Stage 1 (extract_session.ps1) vs Stage 3 (audit_workflow.py) linked-storage parity check
pwsh_bin = ns["shutil"].which("pwsh")
parity_checked = False
if pwsh_bin:
    with tempfile.TemporaryDirectory() as td5:
        r5 = pathlib.Path(td5)
        br = r5 / "brain"
        p5 = br / "aaaaaaaa-0000-4000-8000-000000000001"
        c5 = br / "aaaaaaaa-0000-4000-8000-000000000002"
        gc5 = br / "aaaaaaaa-0000-4000-8000-000000000003"
        peer_sq = br / "aaaaaaaa-0000-4000-8000-000000000004"
        peer_conv = br / "aaaaaaaa-0000-4000-8000-000000000005"
        peer_root = br / "aaaaaaaa-0000-4000-8000-000000000006"
        aud5 = br / "aaaaaaaa-0000-4000-8000-000000000007"
        tm5 = br / "tempmediaStorage"
        for d in (p5, c5, gc5, peer_sq, peer_conv, peer_root, aud5):
            (d / ".system_generated" / "logs").mkdir(parents=True)
        tm5.mkdir(parents=True)
        (c5 / "child_out.txt").write_text("child", encoding="utf-8")
        (c5 / ".system_generated" / "logs" / "transcript.jsonl").write_text(
            json.dumps({"content": f'spawned conversationId: "{gc5.name}"'}), encoding="utf-8"
        )
        (gc5 / "grandchild_out.txt").write_text("gc", encoding="utf-8")
        (gc5 / ".system_generated" / "logs" / "transcript.jsonl").write_text(
            json.dumps({"content": "grandchild work"}), encoding="utf-8"
        )
        (peer_sq / ".system_generated" / "logs" / "transcript.jsonl").write_text(json.dumps({"content": "side"}), encoding="utf-8")
        (peer_conv / ".system_generated" / "logs" / "transcript.jsonl").write_text(
            json.dumps({"source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "other"}), encoding="utf-8"
        )
        (peer_root / ".system_generated" / "logs" / "transcript.jsonl").write_text(json.dumps({"content": "root peer"}), encoding="utf-8")
        (aud5 / ".system_generated" / "logs" / "transcript.jsonl").write_text(
            json.dumps({"content": "You are an independent, skeptical **Transcript Fidelity & Omission Auditor**."}), encoding="utf-8"
        )
        (tm5 / "parity_pic.png").write_bytes(b"png")
        t5 = p5 / ".system_generated" / "logs" / "transcript.jsonl"
        t5.write_text("\n".join([
            json.dumps({
                "step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "status": "DONE",
                "content": (
                    f"<USER_REQUEST>@[Side question (conversation {peer_sq.name}): Side] "
                    f'@[conversation:"Other"] is a [Conversation]:\nConversation ID: {peer_conv.name} '
                    f'{{"rootConversationId":"{peer_root.name}"}} '
                    f'conversationId: "{c5.name}" '
                    f"[agent:research] Transcript Fidelity Auditor (R1): done ({aud5.name}) "
                    "tempmediaStorage/parity_pic.png</USER_REQUEST>"
                ),
            }),
        ]), encoding="utf-8")

        py_errs = []
        py_linked, py_notes = ns["scan_linked_storage"](p5, t5, errors=py_errs)
        assert py_errs == [], f"Unexpected Stage 3 errors: {py_errs}"
        ps_proc = ns["subprocess"].run(
            [pwsh_bin, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PLUGIN_ROOT / "skills" / "finalize" / "scripts" / "extract_session.ps1"), "-BrainDir", str(p5)],
            capture_output=True, text=True, timeout=60,
        )
        assert ps_proc.returncode == 0, f"extract_session.ps1 failed in parity test: {ps_proc.stderr}"
        ps_sum = json.loads(ps_proc.stdout)
        py_child_locs = {x["location"] for x in py_linked if x["location"].startswith(("linked_child_", "linked_grandchild_"))}
        py_gc_locs = {x["location"] for x in py_linked if x["location"].startswith("linked_grandchild_")}
        py_peer_notes = [n for n in py_notes if "independent peer conversation" in n]
        py_tm = [x for x in py_linked if x["location"] == "temp_media_storage"]
        assert ps_sum["linkedChildConversations"] == len(py_child_locs) == 2, f"Child parity mismatch: ps={ps_sum} py={py_child_locs}"
        assert ps_sum["linkedGrandchildConversations"] == len(py_gc_locs) == 1, f"Grandchild parity mismatch: ps={ps_sum} py={py_gc_locs}"
        assert ps_sum["linkedPeerSideQuestions"] == len(py_peer_notes) == 3, f"Peer parity mismatch: ps={ps_sum} py={py_peer_notes}"
        assert ps_sum["tempMediaReferences"] == len(py_tm) == 1, f"Temp media parity mismatch: ps={ps_sum} py={py_tm}"
        assert ps_sum["formatCanaryCount"] == 0, f"Unexpected canaries in parity fixture: {ps_sum}"
        parity_checked = True

print(json.dumps({
    "all_audit_workflow_regression_tests_passed": True,
    "plugin_root": str(PLUGIN_ROOT),
    "checks_passed": 26,
    "stage1_stage3_parity_checked": parity_checked,
}, indent=2))
