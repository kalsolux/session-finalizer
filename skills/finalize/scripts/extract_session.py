"""
Deterministic cross-platform Stage 1 session extractor for session-finalizer (v0.6.0).

Parses Antigravity's transcript.jsonl (auto-hydrating truncated user turns, tool calls,
ask_question prompts/answers, system messages, and command exits from transcript_full.jsonl),
inventories ephemeral brain/linked-child/tempmedia storage using shared finalize_core.py,
audits read_file scope, inspects workspace git state, and writes:
  - <brain_dir>/scratch/_finalize_extract.md        (lossless record for Stage 3 auditors)
  - <brain_dir>/scratch/_finalize_stage1_index.md   (compact index for Stage 1 review)

Dual entry point:
  1. Antigravity `run_workflow` (synchronous via WaitMsBeforeAsync=10000, zero pwsh / system Python needed)
  2. Standard CLI: `python extract_session.py --brain-dir <dir> [--workspace-path <ws>]`
"""
import argparse
import datetime
import importlib.util
import json
import os
import pathlib
import re
import sys

try:
    _WORKFLOW_ARGS = args if isinstance(args, dict) else None
except NameError:
    _WORKFLOW_ARGS = None

try:
    _WORKFLOW_WORKSPACES = list(WORKSPACES) if isinstance(WORKSPACES, (list, tuple)) else []
except NameError:
    _WORKFLOW_WORKSPACES = []

try:
    _SCRIPT_FILE = __file__
except NameError:
    _SCRIPT_FILE = None


def _load_finalize_core(raw_args=None, workspaces=None, script_file=None):
    """Explicit importlib loader that works in both Antigravity run_workflow (no __file__,
    LEGB-scoped args/WORKSPACES) and direct Python / CI execution across global and workspace layouts."""
    candidates: list[pathlib.Path] = []
    args_dict = raw_args if isinstance(raw_args, dict) else {}

    if args_dict.get("scripts_dir"):
        candidates.append(pathlib.Path(str(args_dict["scripts_dir"])) / "finalize_core.py")
    if args_dict.get("skill_dir"):
        candidates.append(pathlib.Path(str(args_dict["skill_dir"])) / "scripts" / "finalize_core.py")
    if args_dict.get("plugin_root"):
        candidates.append(pathlib.Path(str(args_dict["plugin_root"])) / "skills" / "finalize" / "scripts" / "finalize_core.py")
    if script_file:
        candidates.append(pathlib.Path(script_file).resolve().parent / "finalize_core.py")

    ws_list: list[str] = [str(w) for w in (workspaces or []) if w]
    raw_ws = args_dict.get("workspace_paths") or args_dict.get("workspace_path")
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

    core_path: pathlib.Path | None = None
    for cand in candidates:
        if cand.is_file():
            core_path = cand.resolve()
            break
    if core_path is None:
        raise ImportError("Could not locate finalize_core.py for extract_session.py")

    existing = sys.modules.get("finalize_core")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if pathlib.Path(existing.__file__).resolve() == core_path:
                return existing, core_path
        except OSError:
            pass

    spec = importlib.util.spec_from_file_location("finalize_core", str(core_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Failed to create module spec for {core_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["finalize_core"] = mod
    spec.loader.exec_module(mod)
    return mod, core_path


core, _CORE_PATH = _load_finalize_core(
    raw_args=_WORKFLOW_ARGS,
    workspaces=_WORKFLOW_WORKSPACES,
    script_file=_SCRIPT_FILE,
)

_USER_SETTINGS_RE = re.compile(r"(?s)<USER_SETTINGS_CHANGE>.*?</USER_SETTINGS_CHANGE>")
_ADDITIONAL_META_RE = re.compile(r"(?s)<ADDITIONAL_METADATA>(.*?)</ADDITIONAL_METADATA>")
_TIMESTAMP_HEADER_RE = re.compile(r"(?m)^(?:Created At|Completed At):[^\r\n]*\r?\n?")
_MCP_SECRET_ARG_RE = re.compile(
    r'(?i)("(?:password|passwd|secret|token|api_?key|authorization|cookie|private_?key|bearer)"\s*:\s*)"[^"]*"'
)


def clean_user_request(raw: str) -> str:
    if not raw:
        return ""
    s = _USER_SETTINGS_RE.sub("", raw)

    def _meta_repl(m: re.Match) -> str:
        inner = m.group(1)
        inner = re.sub(r"(?m)^\s*The current local time is:[^\r\n]*\r?\n?", "", inner)
        inner = re.sub(r"(?m)^\s*You can embed these images[^\r\n]*\r?\n?", "", inner)
        inner = inner.strip()
        if not inner:
            return ""
        return f"\n[Attachments / Metadata]\n{inner}"

    s = _ADDITIONAL_META_RE.sub(_meta_repl, s)
    s = re.sub(r"</?USER_REQUEST>", "", s)
    return s.strip()


def truncate_text(text: str, max_chars: int = 2200) -> str:
    if not text or len(text) <= max_chars:
        return text or ""
    head_len = int(max_chars * 0.65)
    tail_len = int(max_chars * 0.30)
    head = text[:head_len]
    tail = text[-tail_len:] if tail_len > 0 else ""
    dropped = len(text) - max_chars
    return f"{head}\n... [excerpted {dropped} chars; see transcript_full.jsonl for full text] ...\n{tail}"


def clean_single_line_preview(text: str, max_chars: int = 360) -> str:
    if not text:
        return ""
    clean = _TIMESTAMP_HEADER_RE.sub("", text).strip()
    clean = re.sub(r"\r?\n+", " | ", clean)
    clean = re.sub(r"\s{2,}", " ", clean)
    if len(clean) <= max_chars:
        return clean
    return clean[:max_chars] + " ..."


def clip_preview_with_line_ref(
    text: str,
    max_chars: int = 600,
    line_num: int = 0,
    keep_tail: bool = False,
) -> str:
    if not text:
        return ""
    clean = _TIMESTAMP_HEADER_RE.sub("", text).strip()
    clean = re.sub(r"\r?\n+", " | ", clean)
    clean = re.sub(r"\s{2,}", " ", clean)
    if len(clean) <= max_chars:
        return clean
    dropped = len(clean) - max_chars
    line_hint = f"; check line {line_num} of transcript_full.jsonl" if line_num > 0 else ""
    if keep_tail:
        return f"... [excerpted {dropped} chars{line_hint}] ... " + clean[-max_chars:]
    head_len = int(max_chars * 0.72)
    tail_len = max(40, max_chars - head_len)
    return f"{clean[:head_len]} ... [excerpted {dropped} chars{line_hint}] ... {clean[-tail_len:]}"


def is_task_failure_text(text: str) -> bool:
    if not text:
        return False
    if re.search(r"(?i)Command exited with code (?:-[1-9]\d*|[1-9]\d*)", text):
        return True
    if re.search(r"(?i)\bexit[_ ]code\s*[:=]\s*(?:-[1-9]\d*|[1-9]\d*)\b", text):
        return True
    if re.search(
        r'(?i)\b(?:BudgetExceeded|WorkflowError|Traceback \(most recent call last\)|Workflow failed|Task id ["\\]+[^"\\]+["\\]+ (?:failed|timed out|errored))',
        text,
    ):
        return True
    if re.search(r'(?i)"audit_incomplete"\s*:\s*true', text):
        return True
    if re.search(r"(?im)^\s*(?:ERROR|FATAL|EXCEPTION)\s*:", text):
        return True
    return False


def _register_task_resolution(
    task_resolutions: dict[str, dict],
    task_id: str,
    state: str,
    detail: str,
    line_num: int,
    step_idx: int,
) -> None:
    if not task_id or not task_id.strip():
        return
    if task_id in task_resolutions and task_resolutions[task_id]["state"] == "failed" and state != "failed":
        return
    task_resolutions[task_id] = {
        "state": state,
        "detail": detail,
        "line": line_num,
        "step_index": step_idx,
    }


def _inspect_task_notifications(
    task_resolutions: dict[str, dict],
    text: str,
    line_num: int,
    step_idx: int,
) -> None:
    if not text:
        return
    for m in re.finditer(
        r'(?i)Task id ["\\]*([A-Za-z0-9_.:/-]+)["\\]*\s+(finished|failed|timed out|errored|cancelled|canceled|killed|stopped)',
        text,
    ):
        tid = m.group(1).rstrip('"\\.,;')
        verb = m.group(2).lower()
        if verb in ("failed", "timed out", "errored") or is_task_failure_text(text):
            _register_task_resolution(task_resolutions, tid, "failed", clean_single_line_preview(text, 320), line_num, step_idx)
        elif verb in ("cancelled", "canceled", "killed", "stopped"):
            _register_task_resolution(task_resolutions, tid, "stopped", clean_single_line_preview(text, 240), line_num, step_idx)
        else:
            _register_task_resolution(task_resolutions, tid, "succeeded", clean_single_line_preview(text, 240), line_num, step_idx)

    for m in re.finditer(
        r"(?i)\bsender=((?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/)?task-[A-Za-z0-9_-]+)\b",
        text,
    ):
        tid = m.group(1).rstrip('"\\.,;')
        if is_task_failure_text(text):
            _register_task_resolution(task_resolutions, tid, "failed", clean_single_line_preview(text, 320), line_num, step_idx)
        else:
            _register_task_resolution(task_resolutions, tid, "fired", clean_single_line_preview(text, 240), line_num, step_idx)

    for m in re.finditer(
        r"(?im)\b((?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/)?task-[A-Za-z0-9_-]+)\b"
        r"[^\r\n]{0,140}\b(?:status\s*[:=]\s*(DONE|COMPLETED|KILLED|CANCELLED|CANCELED|FAILED|ERROR)|(killed|cancelled|canceled|completed|finished))\b",
        text,
    ):
        tid = m.group(1)
        st = (m.group(2) or m.group(3) or "").upper()
        if st in ("FAILED", "ERROR") or is_task_failure_text(text):
            _register_task_resolution(task_resolutions, tid, "failed", clean_single_line_preview(text, 320), line_num, step_idx)
        elif st in ("KILLED", "CANCELLED", "CANCELED"):
            _register_task_resolution(task_resolutions, tid, "stopped", clean_single_line_preview(text, 240), line_num, step_idx)
        else:
            _register_task_resolution(task_resolutions, tid, "succeeded", clean_single_line_preview(text, 240), line_num, step_idx)


def compact_stage1_user_turn(text: str, upload_slash: str, upload_back: str) -> str:
    if not text:
        return ""
    t = text.replace(upload_slash, ".user_uploaded/").replace(upload_back, ".user_uploaded\\")
    if "[Attachments / Metadata]" in t:
        parts = re.split(r"(?m)^\[Attachments / Metadata\]\r?\n?", t)
        rebuilt: list[str] = [parts[0].rstrip()]
        for part in parts[1:]:
            img_count = 0
            kept: list[str] = []
            for ln in part.splitlines():
                if re.search(r"(?i)\.user_uploaded[/\\][^\r\n]+\.(?:png|jpe?g|webp|gif|bmp|heic|heif)\b", ln):
                    img_count += 1
                elif re.match(
                    r"(?i)^\s*(?:The user (?:has )?attached the following images|The user attached images|Attached images)[^\r\n]*:?\s*$",
                    ln,
                ):
                    continue
                elif ln.strip():
                    kept.append(ln)
            if not kept and img_count > 0:
                rebuilt.append(f"[{img_count} image(s) attached]")
            elif kept:
                rebuilt.append("[Attachments / Metadata]")
                if img_count > 0:
                    rebuilt.append(f"[{img_count} image(s) attached]")
                rebuilt.extend(kept)
        t = "\n".join(rebuilt).strip()
    t = re.sub(r"(\r?\n[ \t]*){3,}", "\n\n", t)
    return truncate_text(t, 1000)


def _normalize_workspace_inputs(workspace_paths) -> list[str]:
    if not workspace_paths:
        return []
    raw_items: list[str] = []
    if isinstance(workspace_paths, str):
        raw_items = [w.strip() for w in workspace_paths.split(";") if w.strip()]
    else:
        for item in workspace_paths:
            if not item:
                continue
            for sub in str(item).split(";"):
                if sub.strip():
                    raw_items.append(sub.strip())
    return [w for w in raw_items if pathlib.Path(w).exists()]


def _build_slot_hint(tname: str, targs: dict) -> str:
    if tname in ("write_file", "edit_file", "read_file"):
        p = core.unwrap_transcript_arg(targs.get("Path"))
        return pathlib.Path(p).name if p else ""
    if tname == "manage_task":
        return core.unwrap_transcript_arg(targs.get("TaskId"))
    if tname == "search_web":
        return core.unwrap_transcript_arg(targs.get("query"))[:40]
    if tname == "run_workflow":
        return core.unwrap_transcript_arg(targs.get("Description"))[:40]
    if tname == "invoke_subagent":
        return core.unwrap_transcript_arg(targs.get("Role"))[:40]
    if tname.startswith("mcp_"):
        for v in targs.values():
            s = core.unwrap_transcript_arg(v)
            if 3 <= len(s) <= 40:
                return s
    return ""


def extract_session(
    brain_dir: str | pathlib.Path,
    workspace_paths: list[str] | str | None = None,
    out_path: str | pathlib.Path | None = None,
    stage1_out_path: str | pathlib.Path | None = None,
    skill_dir: str | pathlib.Path | None = None,
) -> dict:
    """Deterministically extract a session transcript and write both Stage 1 & Stage 3 index files."""
    brain_p = pathlib.Path(brain_dir)
    if not brain_p.is_dir():
        raise FileNotFoundError(f"Brain directory not found: {brain_dir}")
    brain_full_p = brain_p.resolve()
    brain_dir_full = str(brain_full_p)

    scratch_dir = brain_full_p / "scratch"
    scratch_dir.mkdir(parents=True, exist_ok=True)

    out_p = pathlib.Path(out_path) if out_path and str(out_path).strip() else (scratch_dir / "_finalize_extract.md")
    stage1_p = (
        pathlib.Path(stage1_out_path)
        if stage1_out_path and str(stage1_out_path).strip()
        else (scratch_dir / "_finalize_stage1_index.md")
    )

    transcript_p = brain_full_p / ".system_generated" / "logs" / "transcript.jsonl"
    transcript_full_p = brain_full_p / ".system_generated" / "logs" / "transcript_full.jsonl"
    has_full_transcript = transcript_full_p.is_file()

    if not transcript_p.is_file():
        raise FileNotFoundError(f"Transcript not found: {transcript_p}")

    canary_warnings: list[str] = []
    full_lines_cache: list[str] | None = None
    full_transcript_load_failed = False

    def get_full_transcript_entry(zero_based_idx: int) -> dict | None:
        nonlocal full_lines_cache, full_transcript_load_failed
        if not has_full_transcript:
            return None
        if full_lines_cache is None:
            try:
                full_lines_cache = transcript_full_p.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError as exc:
                full_lines_cache = []
                if not full_transcript_load_failed:
                    full_transcript_load_failed = True
                    canary_warnings.append(
                        f"Failed to load transcript_full.jsonl for truncated-step hydration: {exc!r}"
                    )
        if 0 <= zero_based_idx < len(full_lines_cache):
            try:
                return json.loads(full_lines_cache[zero_based_idx])
            except json.JSONDecodeError:
                return None
        return None

    lines = transcript_p.read_text(encoding="utf-8", errors="replace").splitlines()
    total_transcript_lines = len(lines)
    total_steps = 0
    last_step_index = -1
    extracted_at_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    user_turns: list[dict] = []
    qa_exchanges: list[dict] = []
    assistant_replies: list[dict] = []
    written_files: list[dict] = []
    read_file_calls: list[dict] = []
    commands_run: list[dict] = []
    web_searches: list[dict] = []
    subagents_and_workflows: list[dict] = []
    system_events: list[dict] = []
    other_tool_events: list[dict] = []
    problem_steps: list[dict] = []
    truncated_steps: list[dict] = []
    task_resolutions: dict[str, dict] = {}
    turn_tool_slots: list[dict] = []

    parse_error_count = 0
    non_self_tool_calls = 0
    generic_step_count = 0
    non_empty_user_turns = 0

    for i, raw_line in enumerate(lines):
        line_num = i + 1
        if not raw_line.strip():
            continue
        try:
            entry = json.loads(raw_line)
        except json.JSONDecodeError:
            parse_error_count += 1
            problem_steps.append({
                "line": line_num,
                "step_index": -1,
                "type": "PARSE_ERROR",
                "status": "ERROR",
                "detail": "Malformed JSON line",
            })
            continue

        total_steps += 1
        step_idx = int(entry["step_index"]) if entry.get("step_index") is not None else i
        if step_idx > last_step_index:
            last_step_index = step_idx
        step_type = str(entry.get("type") or "")
        status = str(entry.get("status") or "")
        created_at = str(entry.get("created_at") or "")
        trunc_fields = list(entry.get("truncated_fields") or [])
        has_trunc = len(trunc_fields) > 0

        if has_trunc:
            truncated_steps.append({
                "line": line_num,
                "step_index": step_idx,
                "type": step_type,
                "fields": ", ".join(str(f) for f in trunc_fields),
            })

        if status and status != "DONE":
            snippet = truncate_text(str(entry.get("content") or ""), 400) if entry.get("content") else ""
            problem_steps.append({
                "line": line_num,
                "step_index": step_idx,
                "type": step_type,
                "status": status,
                "detail": snippet,
            })

        if step_type == "USER_INPUT":
            turn_tool_slots.clear()
            user_content = str(entry.get("content") or "")
            hydrated = False
            if has_trunc:
                full_entry = get_full_transcript_entry(i)
                if full_entry and full_entry.get("content"):
                    user_content = str(full_entry["content"])
                    hydrated = True
            cleaned = clean_user_request(user_content)
            if cleaned.strip():
                non_empty_user_turns += 1
            # Deduplicate retried/re-sent messages sharing the same step_index
            user_turns = [u for u in user_turns if u["step_index"] != step_idx]
            user_turns.append({
                "line": line_num,
                "step_index": step_idx,
                "created_at": created_at,
                "text": cleaned,
                "truncated": (has_trunc and not hydrated),
            })

        elif step_type == "PLANNER_RESPONSE":
            turn_tool_slots.clear()
            raw_reply = str(entry.get("content") or "")
            if raw_reply.strip():
                assistant_replies.append({
                    "line": line_num,
                    "step_index": step_idx,
                    "created_at": created_at,
                    "model": str(entry.get("model") or ""),
                    "text": truncate_text(raw_reply, 4500),
                    "compact_text": truncate_text(raw_reply, 450),
                    "raw_length": len(raw_reply),
                    "truncated": has_trunc,
                })

            tc_list = list(entry.get("tool_calls") or [])
            if has_trunc and "tool_calls" in trunc_fields:
                full_entry = get_full_transcript_entry(i)
                if full_entry and full_entry.get("tool_calls") is not None:
                    tc_list = list(full_entry["tool_calls"])

            for tc in tc_list:
                tname = str(tc.get("name") or "")
                targs = tc.get("args") or {}
                if not isinstance(targs, dict):
                    targs = {}
                slot = {
                    "name": tname,
                    "step_index": step_idx,
                    "ref": None,
                    "hint": _build_slot_hint(tname, targs),
                }

                if tname in ("write_file", "edit_file"):
                    non_self_tool_calls += 1
                    fpath = core.unwrap_transcript_arg(targs.get("Path"))
                    wf_obj = {
                        "step_index": step_idx,
                        "tool": tname,
                        "path": fpath,
                        "created_at": created_at,
                        "outcome": "unknown",
                    }
                    written_files.append(wf_obj)
                    slot["ref"] = wf_obj

                elif tname == "run_command":
                    cmd = core.unwrap_transcript_arg(targs.get("CommandLine"))
                    is_self = core.is_sole_extract_command(cmd)
                    if not is_self:
                        non_self_tool_calls += 1
                    summary = core.unwrap_transcript_arg(targs.get("toolSummary"))
                    cmd_obj = {
                        "step_index": step_idx,
                        "summary": summary,
                        "command": truncate_text(cmd, 400),
                        "is_self": is_self,
                        "exit_info": "in-progress/unknown",
                        "exit_code": None,
                        "result_step": -1,
                        "task_id": None,
                        "output_snippet": "",
                    }
                    commands_run.append(cmd_obj)
                    slot["ref"] = cmd_obj

                elif tname == "search_web":
                    non_self_tool_calls += 1
                    ws_obj = {
                        "step_index": step_idx,
                        "query": core.unwrap_transcript_arg(targs.get("query")),
                        "domain": core.unwrap_transcript_arg(targs.get("domain")),
                        "result_preview": "",
                    }
                    web_searches.append(ws_obj)
                    slot["ref"] = ws_obj

                elif tname in ("invoke_subagent", "run_workflow", "schedule"):
                    is_self_wf = tname == "run_workflow" and core.is_stage1_extract_workflow_call(targs)
                    if not is_self_wf:
                        non_self_tool_calls += 1
                    cron_val = ""
                    if tname == "run_workflow":
                        desc = core.unwrap_transcript_arg(targs.get("Description"))
                        if not desc:
                            desc = pathlib.Path(core.unwrap_transcript_arg(targs.get("ScriptPath"))).name
                    elif tname == "schedule":
                        dur = core.unwrap_transcript_arg(targs.get("DurationSeconds"))
                        cron_val = core.unwrap_transcript_arg(targs.get("CronExpression"))
                        prm = truncate_text(core.unwrap_transcript_arg(targs.get("Prompt")), 120)
                        desc = f"cron ({cron_val}): {prm}" if cron_val else f"timer ({dur}s): {prm}"
                    else:
                        desc = f"{core.unwrap_transcript_arg(targs.get('TypeName'))} / {core.unwrap_transcript_arg(targs.get('Role'))}"
                    sw_obj = {
                        "step_index": step_idx,
                        "tool": tname,
                        "detail": desc,
                        "is_self": is_self_wf,
                        "is_cron": (tname == "schedule" and bool(cron_val.strip())),
                        "outcome": "unknown",
                        "task_id": None,
                        "result_preview": "",
                    }
                    subagents_and_workflows.append(sw_obj)
                    slot["ref"] = sw_obj

                elif tname == "manage_task":
                    non_self_tool_calls += 1
                    slot["ref"] = {
                        "step_index": step_idx,
                        "action": core.unwrap_transcript_arg(targs.get("Action")),
                        "task_id": core.unwrap_transcript_arg(targs.get("TaskId")),
                    }

                elif tname == "ask_question":
                    non_self_tool_calls += 1
                    slot["ref"] = {
                        "step_index": step_idx,
                        "questions_raw": core.unwrap_transcript_json_arg(targs.get("questions")),
                    }

                elif tname == "read_file":
                    non_self_tool_calls += 1
                    rf_path = core.unwrap_transcript_arg(targs.get("Path"))
                    if rf_path.strip():
                        read_file_calls.append({"step_index": step_idx, "path": rf_path})

                elif tname not in ("update_focus", "update_steps"):
                    non_self_tool_calls += 1
                    args_preview = ""
                    if targs:
                        try:
                            args_json = json.dumps(targs, separators=(",", ":"), ensure_ascii=False)
                            args_json = _MCP_SECRET_ARG_RE.sub(r'\1"[REDACTED]"', args_json)
                            args_preview = truncate_text(args_json, 240)
                        except (TypeError, ValueError):
                            args_preview = ""
                    ot_obj = {
                        "step_index": step_idx,
                        "tool": tname,
                        "args_preview": args_preview,
                        "outcome": "completed",
                        "preview": "",
                    }
                    slot["ref"] = ot_obj

                if tname not in ("update_focus", "update_steps"):
                    turn_tool_slots.append(slot)

        elif step_type == "SYSTEM_MESSAGE":
            sys_content = str(entry.get("content") or "")
            if has_trunc:
                full_entry = get_full_transcript_entry(i)
                if full_entry and full_entry.get("content"):
                    sys_content = str(full_entry["content"])
            _inspect_task_notifications(task_resolutions, sys_content, line_num, step_idx)
            sys_preview = clip_preview_with_line_ref(sys_content, 1200, line_num)
            if sys_preview.strip():
                system_events.append({
                    "line": line_num,
                    "step_index": step_idx,
                    "created_at": created_at,
                    "preview": sys_preview,
                    "is_failure": is_task_failure_text(sys_content),
                })

        elif step_type == "GENERIC":
            generic_step_count += 1
            content_str = str(entry.get("content") or "")
            has_json_exit = entry.get("exit_code") is not None
            json_exit_code = int(entry["exit_code"]) if has_json_exit else None
            matched_slot = core.take_matching_tool_slot(turn_tool_slots, content_str, has_json_exit)
            recorded_nonzero_cmd = False
            recorded_file_issue = False

            _inspect_task_notifications(task_resolutions, content_str, line_num, step_idx)

            if matched_slot is not None:
                mname = matched_slot["name"]
                mref = matched_slot["ref"]

                if mname == "ask_question" and mref is not None:
                    ans_text = content_str
                    hydrated = False
                    if has_trunc:
                        full_entry = get_full_transcript_entry(i)
                        if full_entry and full_entry.get("content"):
                            ans_text = str(full_entry["content"])
                            hydrated = True
                    qa_exchanges.append({
                        "question_step": mref["step_index"],
                        "answer_step": step_idx,
                        "line": line_num,
                        "questions_raw": mref["questions_raw"],
                        "answers": ans_text.strip(),
                        "truncated": (has_trunc and not hydrated),
                    })

                elif mname == "run_command" and mref is not None:
                    mref["result_step"] = step_idx
                    cmd_text = content_str
                    if has_trunc and not has_json_exit and not re.search(r"Command exited with code -?\d+", cmd_text):
                        full_entry = get_full_transcript_entry(i)
                        if full_entry and full_entry.get("content"):
                            cmd_text = str(full_entry["content"])
                    m_out = re.search(r"(?s)Command output:\s*(.+)$", cmd_text)
                    if m_out:
                        raw_out = m_out.group(1).strip()
                        if raw_out:
                            mref["output_snippet"] = clip_preview_with_line_ref(raw_out, 700, line_num, keep_tail=True)

                    if has_json_exit and json_exit_code is not None:
                        mref["exit_code"] = json_exit_code
                        mref["exit_info"] = f"exit code {json_exit_code}"
                        if json_exit_code != 0:
                            recorded_nonzero_cmd = True
                            problem_steps.append({
                                "line": line_num,
                                "step_index": step_idx,
                                "type": "RUN_COMMAND_NONZERO",
                                "status": f"EXIT_{json_exit_code}",
                                "detail": f"{mref['summary']} — {truncate_text(cmd_text, 350)}",
                            })
                    else:
                        m_code = re.search(r"Command exited with code (-?\d+)", cmd_text)
                        if m_code:
                            code = int(m_code.group(1))
                            mref["exit_code"] = code
                            mref["exit_info"] = f"exit code {code}"
                            if code != 0:
                                recorded_nonzero_cmd = True
                                problem_steps.append({
                                    "line": line_num,
                                    "step_index": step_idx,
                                    "type": "RUN_COMMAND_NONZERO",
                                    "status": f"EXIT_{code}",
                                    "detail": f"{mref['summary']} — {truncate_text(cmd_text, 350)}",
                                })
                        elif "No output from the command" in cmd_text:
                            mref["exit_code"] = 0
                            mref["exit_info"] = "exit code 0 (no output)"
                        elif "running as a background task" in cmd_text:
                            mref["exit_info"] = "backgrounded"
                            m_tid = re.search(r"task id:\s*(\S+)", cmd_text, re.I)
                            if m_tid:
                                mref["task_id"] = m_tid.group(1).rstrip(".,;")
                        elif status and status != "DONE":
                            mref["exit_info"] = f"status: {status}"
                        else:
                            mref["exit_info"] = "completed"

                elif mname in ("write_file", "edit_file") and mref is not None:
                    is_known_ok = bool(
                        re.search(
                            r"(?m)^(?:Created file\.|Overwrote file\.|Appended to file\.|Made \d+ replacement|Applied \d+ edit)",
                            content_str,
                        )
                    )
                    if status != "DONE" or (
                        not is_known_ok
                        and re.search(
                            r"(?im)(?:^|\b)(?:error:|failed|permission denied|target not found|could not|denied|already exists)",
                            content_str,
                        )
                    ):
                        mref["outcome"] = f"CHECK_ERROR ({status})"
                        recorded_file_issue = True
                        if status == "DONE":
                            problem_steps.append({
                                "line": line_num,
                                "step_index": step_idx,
                                "type": f"{mname.upper()}_ISSUE",
                                "status": "CHECK",
                                "detail": f"{mref['path']} — {truncate_text(content_str, 300)}",
                            })
                    else:
                        mref["outcome"] = "OK"

                elif mname == "search_web" and mref is not None:
                    mref["result_preview"] = clip_preview_with_line_ref(content_str, 600, line_num)

                elif mname in ("invoke_subagent", "run_workflow", "schedule") and mref is not None:
                    if status == "RUNNING" or re.search(
                        r"running as a background task|Timer scheduled|Cron scheduled|launched in the background",
                        content_str,
                    ):
                        mref["outcome"] = "backgrounded"
                        m_tid = re.search(r"task id:\s*(\S+)", content_str, re.I)
                        if m_tid:
                            mref["task_id"] = m_tid.group(1).rstrip(".,;")
                        else:
                            m_tid2 = re.search(r"\b(task-[A-Za-z0-9_-]+)\b", content_str)
                            if m_tid2:
                                mref["task_id"] = m_tid2.group(1)
                    elif status and status != "DONE":
                        mref["outcome"] = f"status: {status}"
                    else:
                        mref["outcome"] = "completed"
                    mref["result_preview"] = clip_preview_with_line_ref(content_str, 600, line_num)

                elif mname == "manage_task" and mref is not None:
                    mt_action = mref.get("action") or ""
                    mt_tid = mref.get("task_id") or ""
                    if mt_action == "kill" and mt_tid and status == "DONE":
                        _register_task_resolution(task_resolutions, mt_tid, "stopped", "killed via manage_task", line_num, step_idx)
                    elif mt_action == "status" and mt_tid:
                        if re.search(r"(?i)\b(?:DONE|COMPLETED|FINISHED)\b", content_str) and not is_task_failure_text(content_str):
                            _register_task_resolution(task_resolutions, mt_tid, "succeeded", clean_single_line_preview(content_str, 240), line_num, step_idx)
                        elif re.search(r"(?i)\b(?:KILLED|CANCELLED|CANCELED|STOPPED)\b", content_str):
                            _register_task_resolution(task_resolutions, mt_tid, "stopped", clean_single_line_preview(content_str, 240), line_num, step_idx)
                        elif is_task_failure_text(content_str):
                            _register_task_resolution(task_resolutions, mt_tid, "failed", clean_single_line_preview(content_str, 300), line_num, step_idx)

                elif mref is not None and mname not in ("read_file", "update_focus", "update_steps"):
                    mref["outcome"] = f"status: {status}" if (status and status != "DONE") else "completed"
                    mref["preview"] = clip_preview_with_line_ref(content_str, 500, line_num)
                    if (
                        status != "DONE"
                        or mname.startswith("mcp_")
                        or mname in (
                            "send_message",
                            "swarm",
                            "search_marketplace",
                            "list_plugin_accounts",
                            "manage_subagents",
                            "define_subagent",
                        )
                    ):
                        other_tool_events.append(mref)

            # Safety nets: never drop non-zero exit codes or file edit failures even on orphaned/out-of-order steps
            if has_json_exit and json_exit_code != 0 and not recorded_nonzero_cmd:
                problem_steps.append({
                    "line": line_num,
                    "step_index": step_idx,
                    "type": "UNMATCHED_NONZERO_COMMAND",
                    "status": f"EXIT_{json_exit_code}",
                    "detail": clean_single_line_preview(content_str, 350),
                })
            if (
                not recorded_file_issue
                and status == "DONE"
                and (matched_slot is None or matched_slot["name"] not in ("run_command", "read_file", "search_web"))
                and re.search(
                    r"(?im)(?:^|\b)(?:target not found|error editing file|failed to (?:edit|write) file|cannot overwrite existing file)",
                    content_str,
                )
            ):
                problem_steps.append({
                    "line": line_num,
                    "step_index": step_idx,
                    "type": "UNMATCHED_FILE_EDIT_ISSUE",
                    "status": "CHECK",
                    "detail": clean_single_line_preview(content_str, 350),
                })

    # Secondary task-resolution pass over system/tool/non-explicit-user steps only (immune to user prose spoofing)
    for k, raw in enumerate(lines):
        if "Task id" in raw or "task-" in raw or "sender=" in raw:
            try:
                tmp_obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            tmp_type = str(tmp_obj.get("type") or "")
            tmp_source = str(tmp_obj.get("source") or "")
            is_event_step = tmp_type in ("SYSTEM_MESSAGE", "GENERIC") or (
                bool(tmp_source) and tmp_source not in ("USER_EXPLICIT", "MODEL")
            )
            if is_event_step and tmp_obj.get("content"):
                tmp_step = int(tmp_obj["step_index"]) if tmp_obj.get("step_index") is not None else k
                _inspect_task_notifications(task_resolutions, str(tmp_obj["content"]), k + 1, tmp_step)

    for c in commands_run:
        if c["exit_info"] == "in-progress/unknown" and c["is_self"]:
            c["exit_info"] = "self-extraction (current step)"
    for sw in subagents_and_workflows:
        if sw["outcome"] == "unknown" and sw["is_self"]:
            sw["outcome"] = "self-extraction (current step)"

    reported_failed_task_ids: set[str] = set()
    for c in commands_run:
        tid = c.get("task_id")
        if tid and tid in task_resolutions:
            res = task_resolutions[tid]
            if res["state"] == "failed":
                c["exit_info"] = "backgrounded, FAILED later"
                reported_failed_task_ids.add(tid)
                problem_steps.append({
                    "line": res["line"],
                    "step_index": res["step_index"],
                    "type": "BACKGROUND_COMMAND_FAILED",
                    "status": "FAILED",
                    "detail": f"{c['summary']} ({tid}) — {res['detail']}",
                })
            elif res["state"] == "stopped":
                c["exit_info"] = "backgrounded, stopped/killed later"
            else:
                c["exit_info"] = "backgrounded, finished later"

    for sw in subagents_and_workflows:
        tid = sw.get("task_id")
        if tid and tid in task_resolutions:
            res = task_resolutions[tid]
            if res["state"] == "failed":
                sw["outcome"] = "backgrounded, FAILED later"
                reported_failed_task_ids.add(tid)
                problem_steps.append({
                    "line": res["line"],
                    "step_index": res["step_index"],
                    "type": "BACKGROUND_TASK_FAILED",
                    "status": "FAILED",
                    "detail": f"{sw['tool']}: {sw['detail']} ({tid}) — {res['detail']}",
                })
            elif res["state"] == "stopped":
                sw["outcome"] = "backgrounded, stopped/killed later"
            elif res["state"] == "fired":
                sw["outcome"] = "cron triggered (still active unless cancelled)" if sw["is_cron"] else "timer fired later"
            else:
                sw["outcome"] = "backgrounded, finished later"

    for tid, res in task_resolutions.items():
        if res["state"] == "failed" and tid not in reported_failed_task_ids:
            problem_steps.append({
                "line": res["line"],
                "step_index": res["step_index"],
                "type": "BACKGROUND_TASK_FAILED",
                "status": "FAILED",
                "detail": f"({tid}) — {res['detail']}",
            })

    # Clear resolved RUNNING problem entries (keeping active recurring Cron tasks listed!)
    remaining_problems: list[dict] = []
    for p in problem_steps:
        if p.get("status") == "RUNNING":
            detail = str(p.get("detail") or "")
            is_cron_prob = bool(re.search(r"Cron scheduled|Task Description:\s*Cron:", detail))
            ok_states = ("succeeded", "stopped") if is_cron_prob else ("succeeded", "stopped", "fired")
            m1 = re.search(r"task id:\s*(\S+)", detail, re.I)
            m2 = re.search(r"\b(task-[A-Za-z0-9_-]+)\b", detail)
            tid1 = m1.group(1).rstrip(".,;") if m1 else None
            tid2 = m2.group(1) if m2 else None
            if (tid1 and tid1 in task_resolutions and task_resolutions[tid1]["state"] in ok_states) or (
                tid2 and tid2 in task_resolutions and task_resolutions[tid2]["state"] in ok_states
            ):
                continue
        remaining_problems.append(p)
    problem_steps = remaining_problems

    # Format-drift parser canaries
    non_self_completed_cmds = 0
    recognized_cmd_outcomes = 0
    for c in commands_run:
        if c["is_self"]:
            continue
        if (
            c["result_step"] >= 0
            and not str(c["exit_info"]).startswith("backgrounded")
            and not str(c["exit_info"]).startswith("status:")
        ):
            non_self_completed_cmds += 1
            if c["exit_code"] is not None:
                recognized_cmd_outcomes += 1

    if parse_error_count > 0:
        canary_warnings.append(
            f"{parse_error_count} malformed JSON line(s) encountered in transcript.jsonl; transcript integrity cannot be guaranteed."
        )
    if total_transcript_lines > 0 and not user_turns and not assistant_replies:
        canary_warnings.append(
            f"Transcript has {total_transcript_lines} line(s) but 0 recognized USER_INPUT/PLANNER_RESPONSE entries — Antigravity transcript schema may have changed."
        )
    if user_turns and non_empty_user_turns == 0:
        canary_warnings.append(
            f"All {len(user_turns)} USER_INPUT step(s) produced empty content after parsing — user turn schema may have changed."
        )
    if non_self_tool_calls >= 2 and generic_step_count == 0:
        canary_warnings.append(
            f"{non_self_tool_calls} tool call(s) found in PLANNER_RESPONSE but 0 GENERIC result steps — tool result schema may have changed."
        )
    if non_self_completed_cmds >= 1 and recognized_cmd_outcomes == 0:
        canary_warnings.append(
            f"{non_self_completed_cmds} completed shell command(s) ran, but 0 command exit statuses matched — exit-code format may have changed."
        )

    # Shared linked-storage & brain-directory inventory (errors surface directly as Section 0 canaries!)
    linked_source = transcript_full_p if has_full_transcript else transcript_p
    linked_info = core.inspect_linked_storage(brain_full_p, linked_source, errors=canary_warnings)
    linked_children = linked_info["children"]
    linked_grandchild_count = linked_info["grandchild_count"]
    linked_peers = linked_info["peers"]
    temp_media_items = linked_info["temp_media"]

    own_assets = core.scan_dir_assets(brain_full_p, "this_conversation_storage", errors=canary_warnings)
    brain_artifacts: list[dict] = []
    brain_uploads: list[dict] = []
    brain_scratch: list[dict] = []
    for a in own_assets:
        fp = pathlib.Path(a["full_path"])
        try:
            lw = datetime.datetime.fromtimestamp(fp.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        except OSError:
            lw = "unknown"
        item = {
            "relative_path": a["relative_path"],
            "full_path": a["full_path"],
            "size_bytes": a["size_bytes"],
            "last_write": lw,
        }
        if a["location"] == "conversation_scratch":
            brain_scratch.append(item)
        elif a["location"] == "user_uploaded_attachment":
            brain_uploads.append(item)
        else:
            brain_artifacts.append(item)

    # Desktop & workspace inspection
    desktop_dir = str(core.resolve_desktop_dir())
    suggested_save_dir = desktop_dir
    workspace_info: list[str] = []
    workspace_inputs = _normalize_workspace_inputs(workspace_paths)

    # Deterministic Read Scope Audit
    finalize_skill_dir = pathlib.Path(skill_dir).resolve() if skill_dir else _CORE_PATH.parent.parent.resolve()
    own_uploads_dir = brain_full_p / ".user_uploaded"
    own_temp_cache_dir = brain_full_p / ".tempmediaStorage"
    workspace_full_dirs = [pathlib.Path(w).resolve() for w in workspace_inputs]

    scoped_read_map: dict[str, dict] = {}
    for rf in read_file_calls:
        rf_raw = str(rf["path"]).strip()
        if not rf_raw:
            continue
        rf_p = pathlib.Path(rf_raw)
        if not rf_p.is_absolute() and workspace_full_dirs:
            rf_p = workspace_full_dirs[0] / rf_p
        try:
            rf_resolved = rf_p.resolve()
            rf_str = str(rf_resolved)
        except (OSError, RuntimeError, ValueError):
            rf_resolved = rf_p
            rf_str = rf_raw

        if core.is_inside_dir(rf_resolved, finalize_skill_dir) or core.is_inside_dir(rf_resolved, own_temp_cache_dir):
            continue
        in_own_brain = core.is_inside_dir(rf_resolved, brain_full_p)
        in_own_uploads = core.is_inside_dir(rf_resolved, own_uploads_dir)
        in_any_ws = any(core.is_inside_dir(rf_resolved, ws_dir) for ws_dir in workspace_full_dirs)
        is_media = rf_resolved.suffix.lower() in core.AUDIT_MEDIA_EXTS

        reasons: list[str] = []
        if workspace_full_dirs and not in_any_ws and not in_own_brain:
            reasons.append("outside-workspace")
        if is_media and not in_own_uploads:
            reasons.append("non-upload-media")
        if reasons:
            norm_key = core.norm(rf_str)
            if norm_key not in scoped_read_map:
                scoped_read_map[norm_key] = {
                    "path": rf_str,
                    "reasons": ", ".join(reasons),
                    "first_step": rf["step_index"],
                    "count": 1,
                }
            else:
                scoped_read_map[norm_key]["count"] += 1
    scoped_read_audit = list(scoped_read_map.values())

    if workspace_inputs:
        for ws_index, ws_raw in enumerate(workspace_inputs, start=1):
            ws_full = str(pathlib.Path(ws_raw).resolve())
            ws_label = f"Workspace Path #{ws_index}" if len(workspace_inputs) > 1 else "Workspace Path"
            workspace_info.append(f"- **{ws_label}:** `{ws_full}`")
            if ws_index == 1:
                found_dir = None
                for cand in (pathlib.Path("docs") / "sessions", pathlib.Path("docs"), pathlib.Path("sessions"), pathlib.Path("notes")):
                    full_cand = pathlib.Path(ws_full) / cand
                    if full_cand.is_dir():
                        found_dir = str(full_cand)
                        break
                if found_dir:
                    suggested_save_dir = found_dir
                    workspace_info.append(f"- **Existing docs/notes folder found:** `{found_dir}`")
                else:
                    suggested_save_dir = ws_full
                    workspace_info.append("- **Existing docs/notes folder:** None (save cleanly at workspace root without creating new directories)")

            gs = core.git_state(ws_full)
            if not gs.get("git_available"):
                workspace_info.append("- **Git Check:** git not found")
            elif gs.get("error"):
                workspace_info.append(f"- **Git Check:** Unavailable ({gs['error']})")
            elif not gs.get("is_repo"):
                workspace_info.append("- **Git Repository:** No")
            else:
                workspace_info.append(f"- **Git Branch:** `{gs.get('branch', '')}`")
                dirty_entries = gs.get("dirty_entries") or []
                if dirty_entries:
                    workspace_info.append("- **Git Status (dirty/untracked):**")
                    for entry_line in dirty_entries[:40]:
                        workspace_info.append(f"  - `{entry_line}`")
                    if len(dirty_entries) > 40:
                        workspace_info.append(f"  - ... ({len(dirty_entries) - 40} more entries)")
                else:
                    workspace_info.append("- **Git Status:** Clean")
    else:
        workspace_info.append("- **Workspace Path:** None (non-workspace conversation)")
        workspace_info.append(f"- **Suggested Save Directory:** `{desktop_dir}` (directly onto Desktop, no subfolder)")

    def build_extract_markdown(compact_replies: bool = False) -> str:
        out_lines: list[str] = []
        if compact_replies:
            out_lines.append("# Stage 1 Compact Session Index (Full Assistant Replies in _finalize_extract.md)")
        else:
            out_lines.append("# Extracted Session Record (Deterministic Pre-Finalization Index)")
        out_lines.append("")
        out_lines.append(f"- **Brain Directory:** `{brain_dir_full}`")
        out_lines.append(f"- **Transcript (compact):** `{transcript_p}`")
        out_lines.append(f"- **Transcript (full):** `{transcript_full_p}` (exists: {has_full_transcript})")
        out_lines.append(
            f"- **Transcript Snapshot:** {total_transcript_lines} lines (last step_index: {last_step_index}, extracted_utc: {extracted_at_utc})"
        )
        out_lines.append(f"- **Suggested Save Directory:** `{suggested_save_dir}`")
        out_lines.append(
            f"- **Stats:** {total_steps} total steps | {len(user_turns)} user turns | {len(qa_exchanges)} Q&A exchanges | "
            f"{len(assistant_replies)} assistant replies | {len(written_files)} file write/edit calls | {len(commands_run)} shell commands | "
            f"{len(web_searches)} web searches | {len(system_events)} system events | {len(problem_steps)} errors/non-zero/non-DONE steps | "
            f"{len(truncated_steps)} truncated lines | {len(canary_warnings)} format canaries"
        )
        out_lines.append("")

        if canary_warnings:
            out_lines.append("## 0. Format-Drift / Parser Canaries")
            for cw in canary_warnings:
                out_lines.append(f"- **WARNING:** {cw}")
            out_lines.append("")

        out_lines.append("## 1. Workspace & Save Target")
        out_lines.extend(workspace_info)
        out_lines.append("")

        brain_uri = core.path_to_file_uri(brain_full_p)
        out_lines.append("## 2. Ephemeral Files Inside Conversation Brain Directory")
        out_lines.append(
            f"*(Base directory: [`{brain_dir_full}`]({brain_uri}). Anything valuable here is at risk if the conversation "
            "is deleted unless copied/saved outside it. Internal `.system_generated` and `.tempmediaStorage` read-caches are excluded.)*"
        )
        if not brain_artifacts and not brain_uploads and not brain_scratch:
            out_lines.append("- None (no user artifacts, uploads, or scratch files found).")
        else:
            if brain_artifacts:
                out_lines.append(f"### Artifacts / Top-Level Brain Files ({len(brain_artifacts)}) — [Open folder]({brain_uri})")
                for a in brain_artifacts:
                    out_lines.append(f"- `{a['relative_path']}` ({a['size_bytes']} B, {a['last_write']})")
            if brain_uploads:
                uploads_uri = core.path_to_file_uri(own_uploads_dir)
                out_lines.append(
                    f"### User-Uploaded Attachments (`.user_uploaded` — {len(brain_uploads)} file(s)) — [Open folder]({uploads_uri})"
                )
                if compact_replies and len(brain_uploads) > 12:
                    non_img_uploads = [u for u in brain_uploads if pathlib.Path(u["relative_path"]).suffix.lower() not in core.IMAGE_EXTS]
                    img_uploads = [u for u in brain_uploads if pathlib.Path(u["relative_path"]).suffix.lower() in core.IMAGE_EXTS]
                    for up in non_img_uploads:
                        out_lines.append(f"- `{up['relative_path']}` ({up['size_bytes']} B, {up['last_write']})")
                    if img_uploads:
                        img_bytes = sum(max(0, int(u["size_bytes"])) for u in img_uploads)
                        out_lines.append(
                            f"- **Uploaded images/screenshots:** {len(img_uploads)} file(s) ({img_bytes} B total in `.user_uploaded/` — full filenames in `_finalize_extract.md`)"
                        )
                else:
                    for up in brain_uploads:
                        out_lines.append(f"- `{up['relative_path']}` ({up['size_bytes']} B, {up['last_write']})")
            if brain_scratch:
                scratch_uri = core.path_to_file_uri(scratch_dir)
                out_lines.append(f"### Scratch Files (`scratch` — {len(brain_scratch)} file(s)) — [Open folder]({scratch_uri})")
                for s in brain_scratch:
                    out_lines.append(f"- `{s['relative_path']}` ({s['size_bytes']} B, {s['last_write']})")
        out_lines.append("")

        out_lines.append("### Linked Storage (subagent children, peer side-question chats & temp media)")
        if not linked_children and not linked_peers and not temp_media_items:
            out_lines.append("- None detected.")
        else:
            for lc in linked_children:
                lc_role = "Subagent/workflow grandchild" if lc["depth"] > 1 else "Subagent/workflow child"
                lc_uri = core.path_to_file_uri(lc["path"])
                out_lines.append(f"- {lc_role} `{lc['id']}` ([`{lc['path']}`]({lc_uri})): {lc['listing']}")
            for lp in linked_peers:
                out_lines.append(
                    f"- Referenced peer `@[Side question]` chat `{lp['id']}` (separate conversation, not a subagent child of this chat)"
                )
            for tm in temp_media_items:
                out_lines.append(f"- Uploaded/temp media referenced: `{tm['full_path']}`")
        out_lines.append("")

        out_lines.append("### Read Scope Audit (outside-workspace & non-upload media `read_file` calls)")
        if not scoped_read_audit:
            out_lines.append("- None")
        else:
            for sr in scoped_read_audit[:30]:
                cnt_note = f", {sr['count']} reads, first step {sr['first_step']}" if sr["count"] > 1 else f", step {sr['first_step']}"
                out_lines.append(f"- `{sr['path']}` ({sr['reasons']}{cnt_note})")
            if len(scoped_read_audit) > 30:
                out_lines.append(f"- ... ({len(scoped_read_audit) - 30} more)")
        out_lines.append("")

        out_lines.append("## 3. All User Turns (Complete Chronological Index)")
        own_upload_slash = brain_dir_full.replace("\\", "/") + "/.user_uploaded/"
        own_upload_back = brain_dir_full + "\\.user_uploaded\\"
        for u in user_turns:
            t_note = f" **[TRUNCATED in compact transcript — check line {u['line']} of transcript_full.jsonl]**" if u["truncated"] else ""
            out_lines.append(f"### Step {u['step_index']} (line {u['line']}, {u['created_at']}){t_note}")
            if compact_replies:
                out_lines.append(compact_stage1_user_turn(u["text"], own_upload_slash, own_upload_back))
            else:
                out_lines.append(u["text"])
            out_lines.append("")

        if qa_exchanges:
            out_lines.append("## 4. Interactive Q&A Exchanges (`ask_question`)")
            for qa in qa_exchanges:
                t_note = f" **[TRUNCATED — check line {qa['line']} of transcript_full.jsonl]**" if qa["truncated"] else ""
                out_lines.append(f"### Q Step {qa['question_step']} -> A Step {qa['answer_step']} (line {qa['line']}){t_note}")
                q_parsed = qa.get("questions_raw")
                if isinstance(q_parsed, dict):
                    q_parsed = [q_parsed]
                if isinstance(q_parsed, list) and q_parsed:
                    out_lines.append("**Questions Asked:**")
                    for q_idx, q_obj in enumerate(q_parsed, start=1):
                        q_text = q_obj.get("question") if isinstance(q_obj, dict) else str(q_obj)
                        out_lines.append(f"- **Q{q_idx}:** {q_text}")
                out_lines.append("**User Answers:**")
                out_lines.append(qa["answers"])
                out_lines.append("")

        if compact_replies:
            out_lines.append("## 5. Assistant Replies (Compact Previews — Full Excerpts in _finalize_extract.md)")
        else:
            out_lines.append("## 5. Assistant Replies (Chronological Excerpts)")
        for r in assistant_replies:
            t_note = f" **[TRUNCATED — check line {r['line']} of transcript_full.jsonl]**" if r["truncated"] else ""
            out_lines.append(f"### Step {r['step_index']} (line {r['line']}, {r['created_at']}, model: {r['model']}){t_note}")
            out_lines.append(r["compact_text"] if compact_replies else r["text"])
            out_lines.append("")

        out_lines.append("## 6. Files Written or Edited During Session")
        if not written_files:
            out_lines.append("- None")
        else:
            for wf in written_files:
                wfp = wf["path"]
                exists_now = "False"
                if wfp and wfp.strip():
                    try:
                        exists_now = "True" if pathlib.Path(wfp).exists() else "False"
                    except OSError:
                        exists_now = "unreadable (checked by Stage 3 host)"
                in_brain = core.is_inside_dir(pathlib.Path(wfp), brain_full_p) if wfp else False
                loc_tag = "EPHEMERAL_BRAIN" if in_brain else "DURABLE_DISK"
                out_lines.append(
                    f"- Step {wf['step_index']} ({wf['tool']}, {wf['outcome']}): `{wfp}` [exists: {exists_now}, location: {loc_tag}]"
                )
        out_lines.append("")

        out_lines.append("## 7. Commands Executed During Session")
        if not commands_run:
            out_lines.append("- None")
        else:
            for c in commands_run:
                is_nonzero_or_fail = (c["exit_code"] is not None and c["exit_code"] != 0) or bool(
                    re.search(r"FAILED|status:", str(c["exit_info"]))
                )
                cmd_disp = truncate_text(c["command"], 180) if compact_replies else c["command"]
                out_lines.append(f"- Step {c['step_index']} ({c['exit_info']}): **{c['summary']}** — `{cmd_disp}`")
                if c["output_snippet"] and (not compact_replies or is_nonzero_or_fail):
                    out_lines.append(f"  - Output tail: `{c['output_snippet']}`")
        out_lines.append("")

        if web_searches or subagents_and_workflows or system_events or other_tool_events:
            out_lines.append("## 8. Web Searches, Subagents, Workflows & System Events")
            for ws in web_searches:
                dom_note = f" (domain: {ws['domain']})" if ws["domain"] else ""
                out_lines.append(f"- Step {ws['step_index']} (search_web): `{ws['query']}`{dom_note}")
                if ws["result_preview"]:
                    out_lines.append(f"  - Result preview: `{ws['result_preview']}`")
            for sw in subagents_and_workflows:
                out_lines.append(f"- Step {sw['step_index']} ({sw['tool']}, {sw['outcome']}): {sw['detail']}")
                if sw["result_preview"]:
                    out_lines.append(f"  - Result preview: `{sw['result_preview']}`")
            for ot in other_tool_events:
                args_part = f" args: `{ot['args_preview']}`" if ot["args_preview"] else ""
                out_lines.append(f"- Step {ot['step_index']} ({ot['tool']}, {ot['outcome']}):{args_part} -> `{ot['preview']}`")
            for se in system_events:
                fail_tag = " **[FAILURE/ERROR SIGNAL]**" if se["is_failure"] else ""
                out_lines.append(f"- Step {se['step_index']} (SYSTEM_MESSAGE, line {se['line']}){fail_tag}: `{se['preview']}`")
            out_lines.append("")

        out_lines.append("## 9. Errors, Non-Zero Commands & Non-DONE Steps")
        if not problem_steps:
            out_lines.append("- None")
        else:
            for p in problem_steps:
                out_lines.append(
                    f"- Step {p['step_index']} (line {p['line']}, {p['type']}, status: **{p['status']}**): {p['detail']}"
                )
        out_lines.append("")

        out_lines.append("## 10. Truncated Lines Pointer (for `transcript_full.jsonl` Spot-Checks)")
        if not truncated_steps:
            out_lines.append("- None")
        else:
            for tr in truncated_steps:
                out_lines.append(f"- Line {tr['line']} (step {tr['step_index']}, {tr['type']}): truncated `{tr['fields']}`")

        out_str = "\n".join(out_lines) + "\n"
        if compact_replies:
            out_str = re.sub(r"(\r?\n[ \t]*){3,}", "\n\n", out_str)
        return out_str

    full_text = build_extract_markdown(compact_replies=False)
    stage1_text = build_extract_markdown(compact_replies=True)

    out_p.parent.mkdir(parents=True, exist_ok=True)
    stage1_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(full_text, encoding="utf-8", newline="\n")
    stage1_p.write_text(stage1_text, encoding="utf-8", newline="\n")

    return {
        "outPath": str(out_p),
        "stage1IndexPath": str(stage1_p),
        "fullExtractBytes": len(full_text.encode("utf-8")),
        "stage1IndexBytes": len(stage1_text.encode("utf-8")),
        "transcriptPath": str(transcript_p),
        "transcriptFullPath": str(transcript_full_p),
        "suggestedSaveDir": suggested_save_dir,
        "transcriptLines": total_transcript_lines,
        "lastStepIndex": last_step_index,
        "extractedAtUtc": extracted_at_utc,
        "totalSteps": total_steps,
        "userTurns": len(user_turns),
        "qaExchanges": len(qa_exchanges),
        "assistantReplies": len(assistant_replies),
        "writtenFiles": len(written_files),
        "commandsRun": len(commands_run),
        "webSearches": len(web_searches),
        "systemEvents": len(system_events),
        "problemSteps": len(problem_steps),
        "truncatedLines": len(truncated_steps),
        "brainArtifactsCount": len(brain_artifacts),
        "brainUploadsCount": len(brain_uploads),
        "brainScratchCount": len(brain_scratch),
        "linkedChildConversations": len(linked_children),
        "linkedGrandchildConversations": linked_grandchild_count,
        "linkedPeerSideQuestions": len(linked_peers),
        "tempMediaReferences": len(temp_media_items),
        "scopedReadAuditCount": len(scoped_read_audit),
        "formatCanaryCount": len(canary_warnings),
        "formatCanaryWarnings": list(canary_warnings),
    }


def _cli_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic Stage 1 session extractor for session-finalizer.")
    parser.add_argument("--brain-dir", default="", help="Path to conversation brain directory")
    parser.add_argument("--conversation-id", default="", help="Conversation ID (auto-resolves brain dir across Antigravity surfaces)")
    parser.add_argument("--workspace-path", action="append", default=[], help="Workspace path(s); may be passed multiple times or semicolon-separated")
    parser.add_argument("--out-path", default="", help="Override full extract Markdown path")
    parser.add_argument("--stage1-out-path", default="", help="Override compact Stage 1 index path")
    parser.add_argument("--skill-dir", default="", help="Override skill directory for Read Scope Audit exclusion")
    ns = parser.parse_args(argv)

    try:
        resolved_brain = core.resolve_brain_dir(ns.brain_dir or None, ns.conversation_id or None)
        summary = extract_session(
            brain_dir=resolved_brain,
            workspace_paths=ns.workspace_path or None,
            out_path=ns.out_path or None,
            stage1_out_path=ns.stage1_out_path or None,
            skill_dir=ns.skill_dir or None,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


try:
    _IS_MAIN = (__name__ == "__main__")
except NameError:
    _IS_MAIN = False

# Dual entry point: Antigravity run_workflow injects `args` dict into LEGB scope
if isinstance(_WORKFLOW_ARGS, dict):
    _wf_brain = core.resolve_brain_dir(_WORKFLOW_ARGS.get("brain_dir"), _WORKFLOW_ARGS.get("conversation_id"))
    if "workspace_paths" in _WORKFLOW_ARGS:
        _wf_ws = _WORKFLOW_ARGS["workspace_paths"]
    elif "workspace_path" in _WORKFLOW_ARGS:
        _wf_ws = _WORKFLOW_ARGS["workspace_path"]
    else:
        _wf_ws = list(_WORKFLOW_WORKSPACES)
    _wf_summary = extract_session(
        brain_dir=_wf_brain,
        workspace_paths=_wf_ws,
        out_path=_WORKFLOW_ARGS.get("out_path"),
        stage1_out_path=_WORKFLOW_ARGS.get("stage1_out_path"),
        skill_dir=_WORKFLOW_ARGS.get("skill_dir"),
    )
    print(json.dumps(_wf_summary, indent=2, ensure_ascii=False))
elif _IS_MAIN:
    raise SystemExit(_cli_main())
