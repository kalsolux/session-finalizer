import datetime
import importlib.util
import json
import pathlib
import sys

# Stage 3 Fresh-Context Dual Independent Audit Workflow (v0.6.0)
#
# Design:
# - Pre-flight fail-fast gate runs deterministic host checks BEFORE launching auditors
#   so stale extracts, broken transcript canaries, invalid round_num, broad disposables,
#   or Markdown saved inside conversation storage return NOT_SAFE_TO_DELETE at 0 LLM tokens.
# - Both auditors run as `research` agents (structurally read-only) with per-auditor
#   observability (conversation_id, token breakdown, and resolved model from transcript.jsonl).
# - The verdict ceiling is enforced in finalize_core.compute_verdict_summary().
# - The trailing <!-- finalize-audit-stamp --> footer is atomically written on the host
#   after re-verifying body_fingerprint, closing the main-agent self-stamping gap.


try:
    _WORKFLOW_ARGS = args if isinstance(args, dict) else {}
except NameError:
    _WORKFLOW_ARGS = {}

try:
    _WORKFLOW_WORKSPACES = list(WORKSPACES) if isinstance(WORKSPACES, (list, tuple)) else []
except NameError:
    _WORKFLOW_WORKSPACES = []

try:
    _SCRIPT_FILE = __file__
except NameError:
    _SCRIPT_FILE = None


def _load_finalize_core(raw_args=None, workspaces=None, script_file=None):
    """Explicit importlib loader that works in Antigravity run_workflow (no __file__,
    LEGB-scoped args/WORKSPACES) and direct Python / test execution across global and workspace layouts."""
    candidates = []
    args_dict = raw_args if isinstance(raw_args, dict) else {}

    if args_dict.get("scripts_dir"):
        candidates.append(pathlib.Path(str(args_dict["scripts_dir"])) / "finalize_core.py")
    if args_dict.get("skill_dir"):
        candidates.append(pathlib.Path(str(args_dict["skill_dir"])) / "scripts" / "finalize_core.py")
    if args_dict.get("plugin_root"):
        candidates.append(pathlib.Path(str(args_dict["plugin_root"])) / "skills" / "finalize" / "scripts" / "finalize_core.py")
    if script_file:
        candidates.append(pathlib.Path(script_file).resolve().parent / "finalize_core.py")

    ws_list = [str(w) for w in (workspaces or []) if w]
    raw_ws = args_dict.get("workspace_paths")
    if isinstance(raw_ws, str):
        ws_list.extend(w.strip() for w in raw_ws.split(";") if w.strip())
    elif isinstance(raw_ws, (list, tuple)):
        ws_list.extend(str(w).strip() for w in raw_ws if str(w or "").strip())

    for ws in ws_list:
        wp = pathlib.Path(ws)
        candidates.extend([
            wp / "skills" / "finalize" / "scripts" / "finalize_core.py",
            wp / ".agents" / "plugins" / "session-finalizer" / "skills" / "finalize" / "scripts" / "finalize_core.py",
            wp / ".gemini" / "plugins" / "session-finalizer" / "skills" / "finalize" / "scripts" / "finalize_core.py",
        ])

    cwd = pathlib.Path.cwd()
    candidates.extend([
        cwd / "skills" / "finalize" / "scripts" / "finalize_core.py",
        cwd / ".agents" / "plugins" / "session-finalizer" / "skills" / "finalize" / "scripts" / "finalize_core.py",
    ])

    home = pathlib.Path.home()
    candidates.extend([
        home / ".gemini" / "config" / "plugins" / "session-finalizer" / "skills" / "finalize" / "scripts" / "finalize_core.py",
        home / ".gemini" / "antigravity" / "plugins" / "session-finalizer" / "skills" / "finalize" / "scripts" / "finalize_core.py",
        home / ".gemini" / "antigravity-cli" / "plugins" / "session-finalizer" / "skills" / "finalize" / "scripts" / "finalize_core.py",
        home / ".gemini" / "antigravity-ide" / "plugins" / "session-finalizer" / "skills" / "finalize" / "scripts" / "finalize_core.py",
        home / ".agents" / "plugins" / "session-finalizer" / "skills" / "finalize" / "scripts" / "finalize_core.py",
    ])

    core_path = None
    for cand in candidates:
        if cand.is_file():
            core_path = cand.resolve()
            break
    if core_path is None:
        raise ImportError("Could not locate finalize_core.py for audit_workflow.py")

    existing = sys.modules.get("finalize_core")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if pathlib.Path(existing.__file__).resolve() == core_path:
                return existing
        except OSError:
            pass

    spec = importlib.util.spec_from_file_location("finalize_core", str(core_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Failed to create module spec for {core_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["finalize_core"] = mod
    spec.loader.exec_module(mod)
    return mod


core = _load_finalize_core(
    raw_args=_WORKFLOW_ARGS,
    workspaces=_WORKFLOW_WORKSPACES,
    script_file=_SCRIPT_FILE,
)
ctx = core.prepare_stage3_context(_WORKFLOW_ARGS, _WORKFLOW_WORKSPACES)


def _build_prompts(audit_md_read_path: str):
    t_prompt = core.build_transcript_prompt(
        extract_path=ctx["extract_path"],
        markdown_path=ctx["markdown_path"],
        md_fingerprint=ctx["md_fingerprint"],
        audit_md_read_path=audit_md_read_path,
        transcript_full_path=ctx["transcript_full_path"],
        user_accepted_open_loops=ctx["user_accepted_open_loops"],
        user_disposable_files=ctx["user_disposable_files"],
    )
    c_prompt = core.build_cold_reader_prompt(
        markdown_path=ctx["markdown_path"],
        md_fingerprint=ctx["md_fingerprint"],
        audit_md_read_path=audit_md_read_path,
        workspace_paths=ctx["workspace_paths"],
        brain_dir=ctx["brain_dir"],
        referenced_path_checks=ctx["referenced_path_checks"],
        prompt_storage_inventory=ctx["prompt_storage_inventory"],
        prompt_acknowledged_disposable=ctx["prompt_acknowledged_disposable"],
        git_states=ctx["git_states"],
        prompt_verified_durable_copies=ctx["prompt_verified_durable_copies"],
        linked_notes=ctx["linked_notes"],
    )
    return t_prompt, c_prompt


async def run_audits(scope, audit_md_read_path: str):
    round_num = ctx["round_num"]
    auditor_model = ctx["auditor_model"]
    requested_auditors = ctx["requested_auditors"]
    t_prompt, c_prompt = _build_prompts(audit_md_read_path)

    phase(f"Stage 3 Independent Audit (Round {round_num})")
    tasks = []
    if "transcript" in requested_auditors:
        tasks.append((
            "transcript",
            agent(
                t_prompt,
                schema=core.TRANSCRIPT_AUDITOR_SCHEMA,
                role=f"Transcript Fidelity Auditor (R{round_num})",
                type_name="research",
                workspace="inherit",
                model=auditor_model,
            ),
        ))
    if "cold_reader" in requested_auditors:
        tasks.append((
            "cold_reader",
            agent(
                c_prompt,
                schema=core.COLD_READER_SCHEMA,
                role=f"Cold-Reader & Reality Auditor (R{round_num})",
                type_name="research",
                workspace="inherit",
                model=auditor_model,
            ),
        ))
    if not tasks:
        raise ValueError("No valid auditors requested.")

    results_list = await parallel(tasks, lambda pair: pair[1])
    spent = tokens_used(scope)
    log("Audit tokens used:", spent)

    brain_root = ctx["brain_p"].parent
    observability = {}
    for role_key, handle in tasks:
        observability[role_key] = core.collect_auditor_observability(
            handle, brain_root, tokens_used_fn=tokens_used
        )

    return {pair[0]: res for pair, res in zip(tasks, results_list)}, spent, observability


common_report = ctx["common_report"]
staged_md_path = ctx["staged_md_path"]

if ctx["dry_run"]:
    t_prompt_preview, c_prompt_preview = _build_prompts(str(staged_md_path))
    live_preflight = list(ctx["preflight_blockers"]) + list(ctx["freshness_issues"]) + list(ctx["canary_warnings"])
    today_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    if ctx["write_stamp"]:
        if live_preflight:
            dry_stamp_result = {"written": False, "reason": "dry_run_preflight_blocked"}
        elif not ctx["md_p"].is_file():
            dry_stamp_result = {"written": False, "reason": "markdown_missing"}
        elif not ctx["md_fingerprint"]:
            dry_stamp_result = {"written": False, "reason": "markdown_empty"}
        else:
            dry_stamp_result = core.atomic_write_audit_stamp(
                md_path=ctx["md_p"],
                expected_fingerprint=ctx["md_fingerprint"],
                verdict_ceiling="DRY_RUN",
                rounds=ctx["round_num"],
                auditor_model=ctx["auditor_model"],
                audited_date=today_utc,
            )
    else:
        dry_stamp_result = {"written": False, "reason": "dry_run_read_only"}
    print(json.dumps({
        "dry_run": True,
        "requested_auditors": ctx["requested_auditors"],
        "markdown_exists": ctx["md_p"].exists(),
        "markdown_inside_conversation_storage": ctx["md_in_storage"],
        "host_blockers": ctx["host_blockers"],
        "preflight_blockers": ctx["preflight_blockers"],
        "freshness_issues": ctx["freshness_issues"],
        "canary_warnings": ctx["canary_warnings"],
        "would_skip_preflight": bool(live_preflight),
        "handoff_caveats": core.extract_handoff_caveats(ctx["md_text"], ctx["git_states"]),
        "stamp_preview": core.format_audit_stamp(
            "DRY_RUN", today_utc, ctx["round_num"], ctx["auditor_model"], ctx["md_fingerprint"]
        ) if ctx["md_fingerprint"] else "",
        "stamp_result": dry_stamp_result,
        "prompt_lengths": {
            "transcript": len(t_prompt_preview),
            "cold_reader": len(c_prompt_preview),
        },
        **common_report,
    }, indent=2, ensure_ascii=False))
elif ctx["preflight_blockers"]:
    # Pre-flight fail-fast gate: return NOT_SAFE_TO_DELETE at 0 LLM tokens before launching any auditor.
    caveats = core.extract_handoff_caveats(ctx["md_text"], ctx["git_states"])
    print(json.dumps({
        "verdict_ceiling": "NOT_SAFE_TO_DELETE",
        "verdict_display": "NOT SAFE TO DELETE",
        "audit_incomplete": True,
        "audit_skipped_preflight": True,
        "preflight_blockers": ctx["preflight_blockers"],
        "host_blockers": ctx["host_blockers"],
        "host_protected_assets": [],
        "blocking_count": len(ctx["host_blockers"]),
        "unlisted_stranded_assets_count": 0,
        "assets_requiring_download_count": 0,
        "stranded_assets_count": 0,
        "audit_tokens_used": 0,
        "auditor_observability": {},
        "auditors": {},
        "handoff_caveats": caveats,
        "stamp_result": {"written": False, "reason": "audit_skipped_preflight"},
        **common_report,
    }, indent=2, ensure_ascii=False))
else:
    audit_results = None
    audit_tokens_spent = None
    auditor_observability = {}
    staged_md_path.parent.mkdir(parents=True, exist_ok=True)
    staged_md_path.write_text(ctx["md_text"], encoding="utf-8", newline="\n")
    try:
        audit_results, audit_tokens_spent, auditor_observability = await with_budget(
            lambda scope: run_audits(scope, str(staged_md_path)),
            max_tokens=ctx["auditor_max_tokens"],
            max_agents=4,
            max_seconds=1800,
        )
    except BudgetExceeded as exc:
        print(json.dumps({
            "verdict_ceiling": "NOT_SAFE_TO_DELETE",
            "verdict_display": "NOT SAFE TO DELETE",
            "audit_incomplete": True,
            "audit_skipped_preflight": False,
            "audit_error": f"BudgetExceeded: {exc}",
            "host_blockers": ctx["host_blockers"],
            "blocking_count": len(ctx["host_blockers"]) + 1,
            "auditor_observability": auditor_observability,
            "auditors": {},
            "stamp_result": {"written": False, "reason": "audit_incomplete"},
            **common_report,
        }, indent=2, ensure_ascii=False))
    except Exception as exc:
        # Intentional top-level fail-closed safety net: any unexpected workflow runtime error
        # forces NOT_SAFE_TO_DELETE + audit_incomplete=True instead of masking failure.
        print(json.dumps({
            "verdict_ceiling": "NOT_SAFE_TO_DELETE",
            "verdict_display": "NOT SAFE TO DELETE",
            "audit_incomplete": True,
            "audit_skipped_preflight": False,
            "audit_error": f"{type(exc).__name__}: {exc}",
            "host_blockers": ctx["host_blockers"],
            "blocking_count": len(ctx["host_blockers"]) + 1,
            "auditor_observability": auditor_observability,
            "auditors": {},
            "stamp_result": {"written": False, "reason": "audit_incomplete"},
            **common_report,
        }, indent=2, ensure_ascii=False))
    finally:
        try:
            if staged_md_path.exists():
                staged_md_path.unlink()
        except OSError:
            # Best-effort cleanup of temporary staged audit copy in scratch/.
            pass

    if audit_results is not None:
        caveats = core.extract_handoff_caveats(ctx["md_text"], ctx["git_states"], audit_results)
        summary = core.compute_verdict_summary(
            audit_results,
            ctx["host_blockers"],
            protected_assets=ctx["protected_non_scratch_assets"],
            handoff_caveats=caveats,
        )
        if ctx["write_stamp"]:
            stamp_result = core.atomic_write_audit_stamp(
                md_path=ctx["md_p"],
                expected_fingerprint=ctx["md_fingerprint"],
                verdict_ceiling=summary["verdict_ceiling"],
                rounds=ctx["round_num"],
                auditor_model=ctx["auditor_model"],
            )
            if not stamp_result.get("written"):
                err_msg = stamp_result.get("error") or f"Host audit stamp failed ({stamp_result.get('reason')})."
                summary["host_blockers"].append(err_msg)
                summary["blocking_count"] += 1
                summary["verdict_ceiling"] = "NOT_SAFE_TO_DELETE"
                summary["verdict_display"] = "NOT SAFE TO DELETE"
        else:
            stamp_result = {"written": False, "reason": "write_stamp_disabled"}

        print(json.dumps({
            **summary,
            "audit_skipped_preflight": False,
            "audit_tokens_used": audit_tokens_spent,
            "auditor_observability": auditor_observability,
            "stamp_result": stamp_result,
            **common_report,
        }, indent=2, ensure_ascii=False))
