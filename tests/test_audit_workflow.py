"""
Regression test suite for session-finalizer's Stage 3 audit_workflow.py.

Can be executed either via Antigravity's `run_workflow` (ScriptPath=<this file>)
or directly with any standard Python 3.10+ interpreter:
    python tests/test_audit_workflow.py
"""
import ast
import hashlib
import json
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

# 3. scan_potential_secrets across all 8 families + placeholder/public-key skip
secret_lines = [
    "-----BEGIN RSA PRIVATE KEY-----",
    "sk-ant-api03-abcdefghijklmnopqrstuvwxyz123456",
    "ghp_1234567890abcdefghijklmnopqrstuv",
    "AIzaSyD-1234567890abcdefghijklmnopqrstu",
    "AKIA1234567890ABCDEF",
    "xoxb-1234567890-1234567890123-AbCdEfGhIjKlMnOpQrStUvWx",
    "AGE-SECRET-KEY-1QQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQ",
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc123def456ghi789",
    # Non-secrets (must NOT trigger):
    "AKIAIOSFODNN7EXAMPLE",
    "sk-ant-REDACTED-placeholder-value-1234567890",
    "xoxb-EXAMPLE-1234567890-placeholder",
    "age1xyz999publicrecipientkey000000000000000000000000000000",
]
findings = ns["scan_potential_secrets"]("\n".join(secret_lines))
assert len(findings) == 8, f"Expected 8 secret detections across all 8 families, got {len(findings)}: {findings}"
assert all("AbCdEfGhIjKlMnOpQrStUvWx" not in f and "abcdefghijklmnopqrstuvwxyz" not in f for f in findings), "Raw secret leaked in preview"

# 4. Storage scanning, .tempmediaStorage exclusion, auditor & peer skip, real child capture, image batching, durable-path priority
with tempfile.TemporaryDirectory() as td:
    root = pathlib.Path(td)
    brain_root = root / "brain"
    parent = brain_root / "11111111-1111-1111-1111-111111111111"
    auditor = brain_root / "22222222-2222-2222-2222-222222222222"
    peer = brain_root / "33333333-3333-3333-3333-333333333333"
    real_child = brain_root / "44444444-4444-4444-4444-444444444444"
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
        real_child / ".system_generated" / "logs",
        real_child / ".tempmediaStorage",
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
    (parent / "scratch" / "_finalize_extract.md").write_text("internal", encoding="utf-8")

    (auditor / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "You are an independent, skeptical **Cold-Reader, Reality & Asset Auditor** (Round 1)."}),
        encoding="utf-8",
    )
    (auditor / ".tempmediaStorage" / "a.png").write_bytes(b"a")

    (peer / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "<USER_REQUEST> @[Quote] side chat </USER_REQUEST>"}),
        encoding="utf-8",
    )
    (peer / ".user_uploaded" / "peer.png").write_bytes(b"peer")

    (real_child / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"content": "Generate diagram"}),
        encoding="utf-8",
    )
    (real_child / "diagram.png").write_bytes(b"diagram")
    (real_child / ".tempmediaStorage" / "c.png").write_bytes(b"c")

    (brain_root / "tempmediaStorage" / "uploaded_copy.png").write_bytes(b"pdfdata")  # same hash as spec.pdf for dedup test
    (brain_root / "tempmediaStorage" / "unique_media.png").write_bytes(b"unique")

    tfile = parent / ".system_generated" / "logs" / "transcript.jsonl"
    tfile.write_text("\n".join([
        f"@[Side question (conversation {peer.name}): Side Topic]",
        f"[agent:research] Cold-Reader & Reality Auditor (R1): done ({auditor.name})",
        f'conversationId: "{real_child.name}"',
        r"tempmediaStorage\n .tempmediaStorage/ignored.png tempmediaStorage/uploaded_copy.png tempmediaStorage/unique_media.png",
    ]), encoding="utf-8")

    own = ns["scan_dir_assets"](parent, "this_conversation_storage")
    assert len(own) == 12, f"Expected 12 own assets (1 pdf + 10 png + 1 scratch), got {len(own)}"
    assert not any(".tempmediaStorage" in x["relative_path"] for x in own)

    comp = ns["compact_storage_for_prompt"](own)
    assert sum(1 for x in comp if x["location"] == "user_uploaded_attachment_image_batch") == 1
    assert sum(1 for x in comp if x["location"] == "user_uploaded_attachment") == 1

    linked, notes = ns["scan_linked_storage"](parent, tfile)
    linked_pairs = [(x["location"], x["relative_path"]) for x in linked]
    assert linked_pairs == [
        (f"linked_child_conversation:{real_child.name}", "diagram.png"),
        ("temp_media_storage", "unique_media.png"),
        ("temp_media_storage", "uploaded_copy.png"),
    ], f"Unexpected linked assets: {linked_pairs} | notes={notes}"
    assert any(auditor.name in n and "internal /finalize" in n for n in notes)
    assert any(peer.name in n and "peer side-question" in n for n in notes)

    # Durable path prioritization + workspace-relative + CLI skip
    (ws / "docs" / "real.md").write_text("# ok", encoding="utf-8")
    durable_abs = desktop_dir / "final_handoff.md"
    durable_abs.write_text("# handoff", encoding="utf-8")
    md_sample = "\n".join(
        ["## Deliverables & Where They Live"]
        + [f"- `{parent / '.user_uploaded' / f'shot_{i:02d}.png'}`" for i in range(50)]
        + [
            f"- `{durable_abs}`",
            "- `docs/real.md`",
            "- `docs/missing.md`",
            "- `pwsh.exe -NoProfile -File extract.ps1`",
        ]
    )
    ref_checks = ns["extract_and_check_referenced_paths"](md_sample, parent, [str(ws)])
    ref_by_path = {pathlib.Path(r["path"]).name: r["exists"] for r in ref_checks}
    assert ref_by_path.get("final_handoff.md") is True, f"Durable path crowded out: {ref_checks}"
    assert ref_by_path.get("real.md") is True
    assert ref_by_path.get("missing.md") is False
    assert not any("pwsh.exe" in r["path"] for r in ref_checks)

# 5. Cold-Reader prompt enforces .user_uploaded/ isolation
assert ".user_uploaded/" in SRC[SRC.index("def build_cold_reader_prompt("):]

# 6. All 6 compute_verdict_summary cases
clean_t = {"safe_to_delete": True, "blocking_omissions": [], "unverified_or_exaggerated_claims": [], "open_loop_gaps": []}
clean_c = {"safe_to_delete": True, "cold_reader_gaps": [], "reverification_gaps": [], "disk_mismatches": [], "unlisted_stranded_assets": [], "assets_requiring_download": []}

assert ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": dict(clean_c)}, [])["verdict_ceiling"] == "SAFE_TO_DELETE"
c_dl = dict(clean_c, safe_to_delete=False, assets_requiring_download=["10 images in .user_uploaded/"])
assert ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_dl}, [])["verdict_ceiling"] == "SAFE_AFTER_SAVING_ASSETS"
c_unlisted = dict(clean_c, safe_to_delete=False, unlisted_stranded_assets=["diagram.png"], assets_requiring_download=["diagram.png"])
assert ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_unlisted}, [])["verdict_ceiling"] == "NOT_SAFE_TO_DELETE"
c_anom = dict(clean_c, safe_to_delete=False)
assert ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": c_anom}, [])["verdict_ceiling"] == "NOT_SAFE_TO_DELETE"
single = ns["compute_verdict_summary"]({"transcript": dict(clean_t)}, [])
assert single["verdict_ceiling"] == "NOT_SAFE_TO_DELETE" and single["audit_incomplete"] is True
assert ns["compute_verdict_summary"]({"transcript": dict(clean_t), "cold_reader": dict(clean_c)}, ["Secret detected"])["verdict_ceiling"] == "NOT_SAFE_TO_DELETE"

print(json.dumps({
    "all_audit_workflow_regression_tests_passed": True,
    "plugin_root": str(PLUGIN_ROOT),
    "checks_passed": 6,
}, indent=2))
