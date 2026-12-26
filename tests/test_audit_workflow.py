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
    # Allowed Stage 2/3 tail: writing durable_abs + run_workflow
    t_fresh.write_text("\n".join(base_lines + [
        json.dumps({"step_index": 2, "type": "PLANNER_RESPONSE", "tool_calls": [
            {"name": "write_file", "args": {"Path": str(durable_abs)}},
            {"name": "run_workflow", "args": {"Description": "Stage 3"}},
        ]}),
    ]), encoding="utf-8")
    assert ns["check_extract_freshness"](ext_file, t_fresh, durable_abs, parent) == []

    # Stale tail: new USER_INPUT
    t_fresh.write_text("\n".join(base_lines + [
        json.dumps({"step_index": 2, "type": "USER_INPUT", "content": "also fix X"}),
    ]), encoding="utf-8")
    assert len(ns["check_extract_freshness"](ext_file, t_fresh, durable_abs, parent)) == 1

    # Stale tail: non-handoff workspace file edit
    t_fresh.write_text("\n".join(base_lines + [
        json.dumps({"step_index": 2, "type": "PLANNER_RESPONSE", "tool_calls": [
            {"name": "edit_file", "args": {"Path": str(ws / "README.md")}},
        ]}),
    ]), encoding="utf-8")
    assert len(ns["check_extract_freshness"](ext_file, t_fresh, durable_abs, parent)) == 1

    # Stale tail: non-extract shell command
    t_fresh.write_text("\n".join(base_lines + [
        json.dumps({"step_index": 2, "type": "PLANNER_RESPONSE", "tool_calls": [
            {"name": "run_command", "args": {"CommandLine": "pytest"}},
        ]}),
    ]), encoding="utf-8")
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
own_upload_batch = [
    {"location": "user_uploaded_attachment", "relative_path": f".user_uploaded/s_{i:02d}.png", "full_path": f"C:\\brain\\11111111-1111-1111-1111-111111111111\\.user_uploaded\\s_{i:02d}.png", "size_bytes": 100}
    for i in range(10)
]
c_other_chat_dl = dict(clean_c, safe_to_delete=False, assets_requiring_download=["10 images in C:\\brain\\22222222-2222-2222-2222-222222222222\\.user_uploaded"])
res_cross_chat = ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_other_chat_dl}, [], own_upload_batch, cav_clean)
assert len(res_cross_chat["host_protected_assets"]) == 1, f"Other chat's .user_uploaded suppressed own batch protection: {res_cross_chat}"
c_own_rel_dl = dict(clean_c, safe_to_delete=False, assets_requiring_download=["10 images in .user_uploaded/"])
res_own_rel = ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_own_rel_dl}, [], own_upload_batch, cav_clean)
assert res_own_rel["host_protected_assets"] == [], f"Relative .user_uploaded/ shorthand caused duplicate host_protected_assets: {res_own_rel}"
c_own_slash_dl = dict(clean_c, safe_to_delete=False, assets_requiring_download=["10 images in C:/brain/11111111-1111-1111-1111-111111111111/.user_uploaded"])
res_own_slash = ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_own_slash_dl}, [], own_upload_batch, cav_clean)
assert res_own_slash["host_protected_assets"] == [], f"Slash-normalized own dir caused duplicate host_protected_assets: {res_own_slash}"

c_dl = dict(clean_c, safe_to_delete=False, assets_requiring_download=["10 images in .user_uploaded/"])
assert ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_dl}, [])["verdict_ceiling"] == "SAFE_AFTER_SAVING_ASSETS"
c_unlisted = dict(clean_c, safe_to_delete=False, unlisted_stranded_assets=["diagram.png"], assets_requiring_download=["diagram.png"])
assert ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_unlisted}, [])["verdict_ceiling"] == "NOT_SAFE_TO_DELETE"
c_anom = dict(clean_c, safe_to_delete=False)
assert ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_anom}, [])["verdict_ceiling"] == "NOT_SAFE_TO_DELETE"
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

print(json.dumps({
    "all_audit_workflow_regression_tests_passed": True,
    "plugin_root": str(PLUGIN_ROOT),
    "checks_passed": 16,
}, indent=2))
