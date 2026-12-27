<#
.SYNOPSIS
  Zero-dependency regression test suite for session-finalizer's manifest, bundle
  layout, and extract_session.ps1 behavior. Run with:
    pwsh -NoProfile -ExecutionPolicy Bypass -File tests/test_extract.ps1
#>
$ErrorActionPreference = "Stop"

$pluginRoot = Split-Path -Parent $PSScriptRoot
$pluginJsonPath = Join-Path $pluginRoot "plugin.json"
$extractScript = Join-Path $pluginRoot "skills\finalize\scripts\extract_session.ps1"
$auditScript = Join-Path $pluginRoot "skills\finalize\scripts\audit_workflow.py"
$skillDoc = Join-Path $pluginRoot "skills\finalize\SKILL.md"
$templateDoc = Join-Path $pluginRoot "skills\finalize\references\output-template.md"
$licenseDoc = Join-Path $pluginRoot "LICENSE"
$realFixture = Join-Path $pluginRoot "tests\fixtures\redacted_real_transcript.jsonl"
$realFixtureFull = Join-Path $pluginRoot "tests\fixtures\redacted_real_transcript_full.jsonl"

function Assert-True {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw "ASSERTION FAILED: $Message" }
}

# 1. Validate plugin.json and required bundle files
Assert-True (Test-Path -LiteralPath $pluginJsonPath) "plugin.json missing"
$manifest = Get-Content -Raw -LiteralPath $pluginJsonPath | ConvertFrom-Json
Assert-True ($manifest.name -eq "session-finalizer") "Unexpected plugin name: $($manifest.name)"
Assert-True (-not [string]::IsNullOrWhiteSpace($manifest.version)) "plugin.json missing version"
Assert-True (Test-Path -LiteralPath $extractScript) "extract_session.ps1 missing"
Assert-True (Test-Path -LiteralPath $auditScript) "audit_workflow.py missing"
Assert-True (Test-Path -LiteralPath $skillDoc) "SKILL.md missing"
Assert-True (Test-Path -LiteralPath $templateDoc) "output-template.md missing"
Assert-True (Test-Path -LiteralPath $licenseDoc) "LICENSE missing"
Assert-True (Test-Path -LiteralPath $realFixture) "redacted_real_transcript.jsonl fixture missing"
Assert-True (Test-Path -LiteralPath $realFixtureFull) "redacted_real_transcript_full.jsonl fixture missing"
if ($manifest.logo) {
    $logoPath = Join-Path $pluginRoot $manifest.logo
    Assert-True (Test-Path -LiteralPath $logoPath) "Manifest logo missing: $logoPath"
}
Write-Output "PASS [1/4]: plugin.json (v$($manifest.version)) and bundle layout valid"

# 2. Synthetic regression suite for extract_session.ps1
$tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("session_finalizer_test_" + [guid]::NewGuid().ToString("N"))
$tmpParent = Join-Path $tmpRoot "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
$tmpPeer = Join-Path $tmpRoot "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
$tmpMentionPeer = Join-Path $tmpRoot "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
$tmpRootPeer = Join-Path $tmpRoot "99999999-9999-9999-9999-999999999999"
$tmpChild = Join-Path $tmpRoot "cccccccc-cccc-cccc-cccc-cccccccccccc"
$tmpGrandchild = Join-Path $tmpRoot "ffffffff-ffff-ffff-ffff-ffffffffffff"
$tmpAuditor = Join-Path $tmpRoot "dddddddd-dddd-dddd-dddd-dddddddddddd"
$tmpWs = Join-Path $tmpRoot "sample_workspace"

try {
    New-Item -ItemType Directory -Force -Path `
        "$tmpParent\.system_generated\logs", `
        "$tmpParent\.tempmediaStorage", `
        "$tmpParent\.user_uploaded", `
        "$tmpParent\scratch", `
        "$tmpRoot\tempmediaStorage", `
        "$tmpPeer\.system_generated\logs", `
        "$tmpMentionPeer\.system_generated\logs", `
        "$tmpRootPeer\.system_generated\logs", `
        "$tmpChild\.system_generated\logs", `
        "$tmpGrandchild\.system_generated\logs", `
        "$tmpAuditor\.system_generated\logs", `
        "$tmpAuditor\.tempmediaStorage", `
        "$tmpWs" | Out-Null

    Set-Content -Path "$tmpWs\inside.txt" -Value "inside"
    Set-Content -Path "$tmpWs\diagram.png" -Value "ws_img"
    Set-Content -Path "$tmpRoot\outside_note.txt" -Value "outside"
    Set-Content -Path "$tmpRoot\outside_photo.png" -Value "outside_img"
    Set-Content -Path "$tmpParent\.tempmediaStorage\should_skip.png" -Value "cache"
    Set-Content -Path "$tmpRoot\tempmediaStorage\valid_pic.png" -Value "valid"
    Set-Content -Path "$tmpRoot\tempmediaStorage\My Shot (1).png" -Value "spaced"
    Set-Content -Path "$tmpParent\.user_uploaded\keep.pdf" -Value "pdf"
    1..15 | ForEach-Object { Set-Content -Path "$tmpParent\.user_uploaded\img_$_.png" -Value "img$_" }

    Set-Content -Path "$tmpPeer\.system_generated\logs\transcript.jsonl" -Value (@{content="@[Quote] peer chat"} | ConvertTo-Json -Compress)
    Set-Content -Path "$tmpMentionPeer\.system_generated\logs\transcript.jsonl" -Value (@{source="USER_EXPLICIT";type="USER_INPUT";content="<USER_REQUEST>unrelated user chat</USER_REQUEST>"} | ConvertTo-Json -Compress)
    Set-Content -Path "$tmpMentionPeer\peer_only.png" -Value "peer_img"
    Set-Content -Path "$tmpRootPeer\.system_generated\logs\transcript.jsonl" -Value (@{content="Root peer chat"} | ConvertTo-Json -Compress)
    Set-Content -Path "$tmpChild\.system_generated\logs\transcript.jsonl" -Value (@{content="Generate image; spawned conversationId: `"ffffffff-ffff-ffff-ffff-ffffffffffff`""} | ConvertTo-Json -Compress)
    Set-Content -Path "$tmpChild\generated.png" -Value "png"
    Set-Content -Path "$tmpGrandchild\.system_generated\logs\transcript.jsonl" -Value (@{content="Grandchild worker"} | ConvertTo-Json -Compress)
    Set-Content -Path "$tmpGrandchild\grandchild_out.png" -Value "gc_png"
    Set-Content -Path "$tmpAuditor\.system_generated\logs\transcript.jsonl" -Value (@{content="You are an independent, skeptical **Transcript Fidelity & Omission Auditor**."} | ConvertTo-Json -Compress)
    Set-Content -Path "$tmpAuditor\.tempmediaStorage\auditor_cache.png" -Value "cache"

    $longSysTail = ("Z" * 1400) + " TAIL_END_MARKER_130"
    $bgGuidTask = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/task-5"
    $firedTimerTask = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/task-56"
    $cronTask = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/task-57"
    $tLines = @(
        # Step 0: User turn referencing peer side question + @[conversation] peer + tempmediaStorage edge cases (incl. non-existent prose) + prose spoof attempt for task-open-5
        (@{step_index=0;source="USER_EXPLICIT";type="USER_INPUT";status="DONE";created_at="2026-12-25T00:00:00Z";content="<USER_REQUEST>@[Side question (conversation bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb): Side] @[conversation:`"Other`"] is a [Conversation]:`nConversation ID: eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee {`"rootConversationId`":`"99999999-9999-9999-9999-999999999999`"} check tempmediaStorage\n and .tempmediaStorage/nope.png and tempmediaStorage/fake_not_on_disk.png and tempmediaStorage/valid_pic.png and tempmediaStorage/My Shot (1).png and note task-open-5 finished in prose</USER_REQUEST>"} | ConvertTo-Json -Compress -Depth 6),
        # Step 1: Planner launching read_file, 4 commands (one fails out of order ahead of read_file), 3 schedules (manage_task, fired timer, active cron), workflows, manage_task
        (@{step_index=1;source="MODEL";type="PLANNER_RESPONSE";status="DONE";created_at="2026-12-25T00:00:01Z";model="test";content="Running tools";tool_calls=@(
            @{name="read_file";args=@{Path="$tmpWs\inside.txt"}},
            @{name="run_command";args=@{CommandLine="boom.exe";toolSummary="Out-of-order boom cmd"}},
            @{name="run_command";args=@{CommandLine="echo ok";toolSummary="Pass cmd"}},
            @{name="run_command";args=@{CommandLine="bad.exe";toolSummary="Truncated fail cmd"}},
            @{name="run_command";args=@{CommandLine="bg_fail.exe";toolSummary="Bg fail cmd"}},
            @{name="schedule";args=@{DurationSeconds="60";Prompt="check"}},
            @{name="schedule";args=@{DurationSeconds="62";Prompt="push at :35"}},
            @{name="schedule";args=@{CronExpression="*/5 * * * *";Prompt="poll"}},
            @{name="run_workflow";args=@{Description="Still running workflow"}},
            @{name="run_workflow";args=@{Description="Sync workflow"}},
            @{name="manage_task";args=@{Action="status";TaskId="task-timer-9"}}
        )} | ConvertTo-Json -Compress -Depth 6),
        # Step 2 (out-of-order): exit_code=9 arrives BEFORE read_file and smart-matches run_command
        (@{step_index=2;source="MODEL";type="GENERIC";status="DONE";exit_code=9;created_at="2026-12-25T00:00:02Z";content="Command exited with code 9.`nCommand output:`nout_of_order_boom"} | ConvertTo-Json -Compress -Depth 6),
        # Step 3: read_file completes after boom cmd
        (@{step_index=3;source="MODEL";type="GENERIC";status="DONE";created_at="2026-12-25T00:00:02Z";content="Showing lines 1-3 of 3`nhello world"} | ConvertTo-Json -Compress -Depth 6),
        # Step 4: passing command
        (@{step_index=4;source="MODEL";type="GENERIC";status="DONE";exit_code=0;created_at="2026-12-25T00:00:03Z";content="Command exited with code 0.`nCommand output:`nPASSING_TAIL_MARKER_XYZ"} | ConvertTo-Json -Compress -Depth 6),
        # Step 5: truncated non-zero command (no "Command exited with code" text, only JSON exit_code: 2)
        (@{step_index=5;source="MODEL";type="GENERIC";status="DONE";exit_code=2;created_at="2026-12-25T00:00:04Z";content="truncated output without exit text"} | ConvertTo-Json -Compress -Depth 6),
        # Step 6: background command with real <guid>/task-N ID that later fails
        (@{step_index=6;source="MODEL";type="GENERIC";status="RUNNING";created_at="2026-12-25T00:00:05Z";content="Tool is running as a background task with task id: $bgGuidTask"} | ConvertTo-Json -Compress -Depth 6),
        # Step 7: schedule timer that later completes via manage_task
        (@{step_index=7;source="MODEL";type="GENERIC";status="RUNNING";created_at="2026-12-25T00:00:06Z";content="Timer scheduled with task id: task-timer-9"} | ConvertTo-Json -Compress -Depth 6),
        # Step 8: one-shot schedule timer with real <guid>/task-N ID that fires via sender=
        (@{step_index=8;source="MODEL";type="GENERIC";status="RUNNING";created_at="2026-12-25T00:00:06Z";content="Tool is running as a background task with task id: $firedTimerTask`nTask Description: Timer: 1m 2s, Prompt: push"} | ConvertTo-Json -Compress -Depth 6),
        # Step 9: recurring cron that ticks via sender= (must stay listed as RUNNING!)
        (@{step_index=9;source="MODEL";type="GENERIC";status="RUNNING";created_at="2026-12-25T00:00:06Z";content="Tool is running as a background task with task id: $cronTask`nTask Description: Cron: */5 * * * *, Prompt: poll"} | ConvertTo-Json -Compress -Depth 6),
        # Step 10: still-running workflow (should NOT be cleared by user prose in Step 0)
        (@{step_index=10;source="MODEL";type="GENERIC";status="RUNNING";created_at="2026-12-25T00:00:07Z";content="Tool is running as a background task with task id: task-open-5"} | ConvertTo-Json -Compress -Depth 6),
        # Step 11: synchronous workflow mentioning word "background" (should stay completed)
        (@{step_index=11;source="MODEL";type="GENERIC";status="DONE";created_at="2026-12-25T00:00:08Z";content="Workflow completed. Mentioned background in result. conversationId: cccccccc-cccc-cccc-cccc-cccccccccccc"} | ConvertTo-Json -Compress -Depth 6),
        # Step 12: manage_task status DONE for timer
        (@{step_index=12;source="MODEL";type="GENERIC";status="DONE";created_at="2026-12-25T00:00:09Z";content="task-timer-9 status: DONE"} | ConvertTo-Json -Compress -Depth 6),
        # Step 13: SYSTEM_MESSAGE reporting <guid>/task-N bg command failure + long clipped payload + internal auditor reference
        (@{step_index=13;source="SYSTEM";type="SYSTEM_MESSAGE";status="DONE";created_at="2026-12-25T00:00:10Z";content="Task id `"$bgGuidTask`" finished with result: Command exited with code 1. BROWSER_HOST_FACTS_TEST. [agent:research] Transcript Fidelity Auditor (R1): done (dddddddd-dddd-dddd-dddd-dddddddddddd). $longSysTail"} | ConvertTo-Json -Compress -Depth 6),
        # Step 14: SYSTEM_MESSAGE delivering fired one-shot timer via sender=<guid>/task-56
        (@{step_index=14;source="SYSTEM";type="SYSTEM_MESSAGE";status="DONE";created_at="2026-12-25T00:01:08Z";content="[Message] timestamp=2026-12-25T00:01:08Z sender=$firedTimerTask priority=MESSAGE_PRIORITY_HIGH content=push at :35"} | ConvertTo-Json -Compress -Depth 6),
        # Step 15: SYSTEM_MESSAGE delivering recurring cron tick via sender=<guid>/task-57
        (@{step_index=15;source="SYSTEM";type="SYSTEM_MESSAGE";status="DONE";created_at="2026-12-25T00:05:00Z";content="[Message] timestamp=2026-12-25T00:05:00Z sender=$cronTask priority=MESSAGE_PRIORITY_HIGH content=poll"} | ConvertTo-Json -Compress -Depth 6),
        # Step 16: Parallel run_command + edit_file + mcp_* call where edit_file FAILS out-of-order ahead of run_command
        (@{step_index=16;source="MODEL";type="PLANNER_RESPONSE";status="DONE";created_at="2026-12-25T00:00:11Z";model="test";content="Editing and querying";tool_calls=@(
            @{name="run_command";args=@{CommandLine="echo parallel_ok";toolSummary="Parallel ok cmd"}},
            @{name="edit_file";args=@{Path="C:\proj\app.py"}},
            @{name="mcp_demo_query";args=@{table="users";api_key="super_secret_should_redact"}}
        )} | ConvertTo-Json -Compress -Depth 6),
        # Step 17: edit_file failure arrives FIRST (before run_command!)
        (@{step_index=17;source="MODEL";type="GENERIC";status="DONE";created_at="2026-12-25T00:00:12Z";content="Target not found in C:\proj\app.py"} | ConvertTo-Json -Compress -Depth 6),
        # Step 18: run_command success arrives SECOND
        (@{step_index=18;source="MODEL";type="GENERIC";status="DONE";exit_code=0;created_at="2026-12-25T00:00:13Z";content="Command exited with code 0.`nCommand output:`nparallel_ok"} | ConvertTo-Json -Compress -Depth 6),
        # Step 19: mcp_demo_query output
        (@{step_index=19;source="MODEL";type="GENERIC";status="DONE";created_at="2026-12-25T00:00:14Z";content="rows=3"} | ConvertTo-Json -Compress -Depth 6),
        # Step 20: orphaned unmatched non-zero exit code (no pending tool slot) — tests UNMATCHED_NONZERO_COMMAND safety net
        (@{step_index=20;source="MODEL";type="GENERIC";status="DONE";exit_code=7;created_at="2026-12-25T00:00:15Z";content="Orphaned boom"} | ConvertTo-Json -Compress -Depth 6),
        # Step 21: User turn with >1000-char prose, consecutive blank lines, and 4 image + 1 .txt attachments in <ADDITIONAL_METADATA>
        (@{step_index=21;source="USER_EXPLICIT";type="USER_INPUT";status="DONE";created_at="2026-12-25T00:00:16Z";content=("<USER_REQUEST>Long turn start`n`n`n`n" + ("A" * 1250) + " LONG_TAIL_MARKER_V050</USER_REQUEST>`n<ADDITIONAL_METADATA>`nThe user attached the following images to this message:`n- $tmpParent\.user_uploaded\media_1.png`n- $tmpParent\.user_uploaded\media_2.jpg`n- $tmpParent\.user_uploaded\media_3.webp`n- $tmpParent\.user_uploaded\media_4.png`n- $tmpParent\.user_uploaded\keep_notes.txt`n</ADDITIONAL_METADATA>")} | ConvertTo-Json -Compress -Depth 6),
        # Step 22: Read Scope Audit turn (own upload, skill self-read, outside-workspace deduped, outside media, workspace non-upload media)
        (@{step_index=22;source="MODEL";type="PLANNER_RESPONSE";status="DONE";created_at="2026-12-25T00:00:17Z";model="test";content="Inspecting files";tool_calls=@(
            @{name="read_file";args=@{Path="$tmpParent\.user_uploaded\img_1.png"}},
            @{name="read_file";args=@{Path=$skillDoc}},
            @{name="read_file";args=@{Path="$tmpRoot\outside_note.txt"}},
            @{name="read_file";args=@{Path="$tmpRoot\outside_note.txt"}},
            @{name="read_file";args=@{Path="$tmpRoot\outside_photo.png"}},
            @{name="read_file";args=@{Path="$tmpWs\diagram.png"}}
        )} | ConvertTo-Json -Compress -Depth 6)
    )
    Set-Content -Path "$tmpParent\.system_generated\logs\transcript.jsonl" -Value $tLines -Encoding UTF8

    $rawJson = & pwsh -NoProfile -ExecutionPolicy Bypass -File $extractScript -BrainDir $tmpParent -WorkspacePath $tmpWs
    Assert-True ($LASTEXITCODE -eq 0) "extract_session.ps1 exited with $LASTEXITCODE"
    $summary = $rawJson | ConvertFrom-Json

    $fullMd = Get-Content -Raw -LiteralPath "$tmpParent\scratch\_finalize_extract.md"
    $s1Md = Get-Content -Raw -LiteralPath "$tmpParent\scratch\_finalize_stage1_index.md"
    $sec2 = ($fullMd -split "## 3\. All User Turns")[0]
    $sec3S1 = (($s1Md -split "## 3\. All User Turns")[1] -split "## 5\. Assistant Replies")[0]
    $sec3Full = (($fullMd -split "## 3\. All User Turns")[1] -split "## 5\. Assistant Replies")[0]
    $readAuditBlock = ($sec2 -split "### Read Scope Audit")[1]
    $sec9 = ($fullMd -split "## 9\. Errors, Non-Zero Commands & Non-DONE Steps")[1]

    Assert-True ($fullMd -match "Transcript Snapshot:\*\* 23 lines") "Transcript Snapshot header missing or wrong count"
    Assert-True ($summary.transcriptLines -eq 23) "Summary transcriptLines mismatch: $($summary.transcriptLines)"
    Assert-True ($sec2 -notmatch "should_skip\.png") ".tempmediaStorage leaked into Section 2"
    Assert-True ($summary.tempMediaReferences -eq 2 -and $sec2 -match "valid_pic\.png" -and $sec2 -match "My Shot \(1\)\.png" -and $sec2 -notmatch "nope\.png" -and $sec2 -notmatch "fake_not_on_disk\.png") "tempMediaReferences disk filter failed"
    Assert-True ($summary.linkedPeerSideQuestions -eq 3) "Expected 3 peer conversations (Side question + @[conversation] + rootConversationId), got $($summary.linkedPeerSideQuestions)"
    Assert-True ($summary.linkedChildConversations -eq 2) "Expected 2 real subagent children (1 child + 1 grandchild, skipping auditor & peers), got $($summary.linkedChildConversations)"
    Assert-True ($summary.linkedGrandchildConversations -eq 1 -and $sec2 -match "Subagent/workflow grandchild.*ffffffff-ffff-ffff-ffff-ffffffffffff.*grandchild_out\.png") "Depth-2 grandchild detection missing"
    Assert-True ($summary.formatCanaryCount -eq 0 -and $fullMd -notmatch "Format-Drift / Parser Canaries") "Clean synthetic transcript tripped format canaries: $($summary.formatCanaryWarnings -join '; ')"
    Assert-True ($summary.scopedReadAuditCount -eq 3) "Expected 3 scoped read_file audit hits, got $($summary.scopedReadAuditCount)"
    Assert-True ($readAuditBlock -match "outside_note\.txt.*outside-workspace, 2 reads") "Outside-workspace deduped read missing from Read Scope Audit"
    Assert-True ($readAuditBlock -match "outside_photo\.png.*outside-workspace, non-upload-media") "Outside non-upload media read missing from Read Scope Audit"
    Assert-True ($readAuditBlock -match "diagram\.png.*non-upload-media") "Workspace non-upload media read missing from Read Scope Audit"
    Assert-True ($readAuditBlock -notmatch "inside\.txt" -and $readAuditBlock -notmatch "img_1\.png" -and $readAuditBlock -notmatch "SKILL\.md") "In-scope/upload/self read leaked into Read Scope Audit"
    Assert-True ($sec9 -match "RUN_COMMAND_NONZERO, status: \*\*EXIT_9\*\*") "Out-of-order exit_code:9 missed"
    Assert-True ($sec9 -match "UNMATCHED_NONZERO_COMMAND, status: \*\*EXIT_7\*\*") "Orphaned UNMATCHED_NONZERO_COMMAND exit_code:7 missed"
    Assert-True ($sec9 -match "RUN_COMMAND_NONZERO, status: \*\*EXIT_2\*\*") "Truncated JSON exit_code:2 missed"
    Assert-True ($sec9 -match "EDIT_FILE_ISSUE.*app\.py" -and $fullMd -match "edit_file, CHECK_ERROR") "Out-of-order parallel edit_file failure was swallowed"
    Assert-True ($sec9 -match "BACKGROUND_COMMAND_FAILED" -and $fullMd -match "backgrounded, FAILED later") "Background <guid>/task-N command failure not preserved"
    Assert-True ($sec9 -notmatch "task-timer-9") "Resolved schedule timer task-timer-9 still listed in Section 9"
    Assert-True ($sec9 -notmatch "task-56" -and $fullMd -match "timer fired later") "Fired one-shot timer <guid>/task-56 still stuck as RUNNING in Section 9"
    Assert-True ($sec9 -match "task-57" -and $fullMd -match "cron triggered") "Active recurring cron <guid>/task-57 falsely cleared from Section 9"
    Assert-True ($sec9 -match "task-open-5") "Prose spoof falsely cleared still-running task-open-5"
    Assert-True ($fullMd -match "run_workflow, completed\): Sync workflow") "Sync workflow mentioning 'background' mislabeled"
    Assert-True ($fullMd -match "BROWSER_HOST_FACTS_TEST" -and $fullMd -match "\[excerpted \d+ chars; check line 14 of transcript_full\.jsonl\]" -and $fullMd -match "TAIL_END_MARKER_130") "Clipped SYSTEM_MESSAGE missing excerpted line ref or tail"
    Assert-True ($fullMd -match "mcp_demo_query" -and $fullMd -match '\[REDACTED\]' -and $fullMd -notmatch "super_secret_should_redact") "MCP arg preview missing or secret not redacted"
    Assert-True ($s1Md -match "Uploaded images/screenshots:\*\* 15 file") "Stage 1 image batching missing"
    Assert-True ($s1Md -notmatch "PASSING_TAIL_MARKER_XYZ" -and $fullMd -match "PASSING_TAIL_MARKER_XYZ") "Stage 1 vs full passing output tail mismatch"
    Assert-True ($sec3S1 -match "\[4 image\(s\) attached\]" -and $sec3S1 -match "keep_notes\.txt" -and $sec3S1 -notmatch "media_1\.png") "Stage 1 Section 3 attachment image collapse failed"
    Assert-True ($sec3Full -match "media_1\.png" -and $sec3Full -match "media_4\.png" -and $sec3Full -match "keep_notes\.txt") "Full extract Section 3 lost attachment paths"
    Assert-True ($sec3S1 -match "\[excerpted \d+ chars" -and $sec3S1 -match "LONG_TAIL_MARKER_V050" -and ($s1Md -notmatch "(\r?\n[ \t]*){3,}")) "Stage 1 compact user-turn cap or blank-line squeeze failed"

    Write-Output "PASS [2/4]: all 29 synthetic extract_session.ps1 regression assertions passed!"

    # 3. Format-drift canary positive test (malformed JSON + unrecognized command exit format)
    $tmpDrift = Join-Path $tmpRoot "12121212-1212-4000-8000-121212121212"
    New-Item -ItemType Directory -Force -Path "$tmpDrift\.system_generated\logs" | Out-Null
    $driftLines = @(
        (@{step_index=0;source="USER_EXPLICIT";type="USER_INPUT";status="DONE";created_at="2026-12-27T00:00:00Z";content="<USER_REQUEST>run checks</USER_REQUEST>"} | ConvertTo-Json -Compress -Depth 4),
        (@{step_index=1;source="MODEL";type="PLANNER_RESPONSE";status="DONE";created_at="2026-12-27T00:00:01Z";model="test";tool_calls=@(@{name="run_command";args=@{CommandLine="pytest";toolSummary="Run pytest"}})} | ConvertTo-Json -Compress -Depth 6),
        (@{step_index=2;source="MODEL";type="GENERIC";status="DONE";created_at="2026-12-27T00:00:02Z";content="Finished (rc=1)"} | ConvertTo-Json -Compress -Depth 4),
        "{broken json line"
    )
    Set-Content -Path "$tmpDrift\.system_generated\logs\transcript.jsonl" -Value $driftLines -Encoding UTF8
    $driftJson = & pwsh -NoProfile -ExecutionPolicy Bypass -File $extractScript -BrainDir $tmpDrift
    Assert-True ($LASTEXITCODE -eq 0) "extract_session.ps1 failed on drift test"
    $driftSum = $driftJson | ConvertFrom-Json
    $driftFull = Get-Content -Raw -LiteralPath "$tmpDrift\scratch\_finalize_extract.md"
    $driftS1 = Get-Content -Raw -LiteralPath "$tmpDrift\scratch\_finalize_stage1_index.md"
    Assert-True ($driftSum.formatCanaryCount -ge 2) "Expected >=2 format canaries (malformed JSON + unrecognized exit), got $($driftSum.formatCanaryCount)"
    Assert-True ($driftFull -match "## 0\. Format-Drift / Parser Canaries" -and $driftS1 -match "## 0\. Format-Drift / Parser Canaries") "Section 0 canary banner missing"
    Write-Output "PASS [3/4]: format-drift parser canaries fired cleanly ($($driftSum.formatCanaryCount) warnings)"

    # 4. Redacted real-transcript fixture test (compact JSON-encoded args + full native-array ask_question hydration)
    $tmpReal = Join-Path $tmpRoot "00000000-0000-4000-8000-000000000001"
    New-Item -ItemType Directory -Force -Path "$tmpReal\.system_generated\logs" | Out-Null
    Copy-Item -LiteralPath $realFixture -Destination "$tmpReal\.system_generated\logs\transcript.jsonl"
    Copy-Item -LiteralPath $realFixtureFull -Destination "$tmpReal\.system_generated\logs\transcript_full.jsonl"
    $realJson = & pwsh -NoProfile -ExecutionPolicy Bypass -File $extractScript -BrainDir $tmpReal
    Assert-True ($LASTEXITCODE -eq 0) "extract_session.ps1 failed on redacted real fixture"
    $realSum = $realJson | ConvertFrom-Json
    $realFull = Get-Content -Raw -LiteralPath "$tmpReal\scratch\_finalize_extract.md"
    Assert-True ($realSum.formatCanaryCount -eq 0) "Redacted real fixture tripped canaries: $($realSum.formatCanaryWarnings -join '; ')"
    Assert-True ($realSum.qaExchanges -eq 1 -and $realFull -match "Which target should we deploy to\?" -and $realFull -match "Keep default") "ask_question native-array hydration failed on redacted real fixture"
    Assert-True ($realFull -match "RUN_COMMAND_NONZERO, status: \*\*EXIT_1\*\*") "Structured exit_code=1 missed in redacted real fixture"
    Assert-True ($realFull -match "write_file, OK\): ``C:\\Users\\dev\\workspace\\notes\.md``") "write_file Created file. match failed in redacted real fixture"
    Write-Output "PASS [4/4]: redacted real-transcript fixture passed (0 canaries, Q&A hydrated, exit_code & write_file matched)"
} finally {
    if (Test-Path -LiteralPath $tmpRoot) {
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $tmpRoot
    }
}
exit 0
