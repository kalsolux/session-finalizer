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
if ($manifest.logo) {
    $logoPath = Join-Path $pluginRoot $manifest.logo
    Assert-True (Test-Path -LiteralPath $logoPath) "Manifest logo missing: $logoPath"
}
Write-Output "PASS [1/2]: plugin.json (v$($manifest.version)) and bundle layout valid"

# 2. Synthetic regression suite for extract_session.ps1
$tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("session_finalizer_test_" + [guid]::NewGuid().ToString("N"))
$tmpParent = Join-Path $tmpRoot "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
$tmpPeer = Join-Path $tmpRoot "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
$tmpChild = Join-Path $tmpRoot "cccccccc-cccc-cccc-cccc-cccccccccccc"
$tmpAuditor = Join-Path $tmpRoot "dddddddd-dddd-dddd-dddd-dddddddddddd"

try {
    New-Item -ItemType Directory -Force -Path `
        "$tmpParent\.system_generated\logs", `
        "$tmpParent\.tempmediaStorage", `
        "$tmpParent\.user_uploaded", `
        "$tmpParent\scratch", `
        "$tmpPeer\.system_generated\logs", `
        "$tmpChild\.system_generated\logs", `
        "$tmpAuditor\.system_generated\logs", `
        "$tmpAuditor\.tempmediaStorage" | Out-Null

    Set-Content -Path "$tmpParent\.tempmediaStorage\should_skip.png" -Value "cache"
    Set-Content -Path "$tmpParent\.user_uploaded\keep.pdf" -Value "pdf"
    1..15 | ForEach-Object { Set-Content -Path "$tmpParent\.user_uploaded\img_$_.png" -Value "img$_" }

    Set-Content -Path "$tmpPeer\.system_generated\logs\transcript.jsonl" -Value (@{content="@[Quote] peer chat"} | ConvertTo-Json -Compress)
    Set-Content -Path "$tmpChild\.system_generated\logs\transcript.jsonl" -Value (@{content="Generate image"} | ConvertTo-Json -Compress)
    Set-Content -Path "$tmpChild\generated.png" -Value "png"
    Set-Content -Path "$tmpAuditor\.system_generated\logs\transcript.jsonl" -Value (@{content="You are an independent, skeptical **Transcript Fidelity & Omission Auditor** (Round 1)."} | ConvertTo-Json -Compress)
    Set-Content -Path "$tmpAuditor\.tempmediaStorage\auditor_cache.png" -Value "cache"

    $tLines = @(
        # Step 0: User turn referencing peer side question + tempmediaStorage edge cases + prose spoof attempt for task-open-5
        (@{step_index=0;source="USER_EXPLICIT";type="USER_INPUT";status="DONE";created_at="2026-12-25T00:00:00Z";content="<USER_REQUEST>@[Side question (conversation bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb): Side] check tempmediaStorage\n and .tempmediaStorage/nope.png and tempmediaStorage/valid_pic.png and note task-open-5 finished in prose</USER_REQUEST>"} | ConvertTo-Json -Compress -Depth 6),
        # Step 1: Planner launching read_file, passing cmd, truncated failing cmd, background cmd, schedule timer, open bg task, sync workflow mentioning "background"
        (@{step_index=1;source="MODEL";type="PLANNER_RESPONSE";status="DONE";created_at="2026-12-25T00:00:01Z";model="test";content="Running tools";tool_calls=@(
            @{name="read_file";args=@{Path="foo.txt"}},
            @{name="run_command";args=@{CommandLine="echo ok";toolSummary="Pass cmd"}},
            @{name="run_command";args=@{CommandLine="bad.exe";toolSummary="Truncated fail cmd"}},
            @{name="run_command";args=@{CommandLine="bg_fail.exe";toolSummary="Bg fail cmd"}},
            @{name="schedule";args=@{DurationSeconds="60";Prompt="check"}},
            @{name="run_workflow";args=@{Description="Still running workflow"}},
            @{name="run_workflow";args=@{Description="Sync workflow"}},
            @{name="manage_task";args=@{Action="status";TaskId="task-timer-9"}}
        )} | ConvertTo-Json -Compress -Depth 6),
        # Step 2 (out-of-order): exit_code=9 arrives first and pairs against read_file slot
        (@{step_index=2;source="MODEL";type="GENERIC";status="DONE";exit_code=9;created_at="2026-12-25T00:00:02Z";content="Command exited with code 9.`nCommand output:`nout_of_order_boom"} | ConvertTo-Json -Compress -Depth 6),
        # Step 3: passing command
        (@{step_index=3;source="MODEL";type="GENERIC";status="DONE";exit_code=0;created_at="2026-12-25T00:00:03Z";content="Command exited with code 0.`nCommand output:`nPASSING_TAIL_MARKER_XYZ"} | ConvertTo-Json -Compress -Depth 6),
        # Step 4: truncated non-zero command (no "Command exited with code" text, only JSON exit_code: 2)
        (@{step_index=4;source="MODEL";type="GENERIC";status="DONE";exit_code=2;created_at="2026-12-25T00:00:04Z";content="truncated output without exit text"} | ConvertTo-Json -Compress -Depth 6),
        # Step 5: background command that later fails
        (@{step_index=5;source="MODEL";type="GENERIC";status="RUNNING";created_at="2026-12-25T00:00:05Z";content="Tool is running as a background task with task id: task-bgfail-1"} | ConvertTo-Json -Compress -Depth 6),
        # Step 6: schedule timer that later completes via manage_task
        (@{step_index=6;source="MODEL";type="GENERIC";status="RUNNING";created_at="2026-12-25T00:00:06Z";content="Timer scheduled with task id: task-timer-9"} | ConvertTo-Json -Compress -Depth 6),
        # Step 7: still-running workflow (should NOT be cleared by user prose in Step 0)
        (@{step_index=7;source="MODEL";type="GENERIC";status="RUNNING";created_at="2026-12-25T00:00:07Z";content="Tool is running as a background task with task id: task-open-5"} | ConvertTo-Json -Compress -Depth 6),
        # Step 8: synchronous workflow mentioning word "background" (should stay completed)
        (@{step_index=8;source="MODEL";type="GENERIC";status="DONE";created_at="2026-12-25T00:00:08Z";content="Workflow completed. Mentioned background in result. conversationId: cccccccc-cccc-cccc-cccc-cccccccccccc"} | ConvertTo-Json -Compress -Depth 6),
        # Step 9: manage_task status DONE for timer
        (@{step_index=9;source="MODEL";type="GENERIC";status="DONE";created_at="2026-12-25T00:00:09Z";content="task-timer-9 status: DONE"} | ConvertTo-Json -Compress -Depth 6),
        # Step 10: SYSTEM_MESSAGE reporting bg command failure + browser facts + internal auditor reference
        (@{step_index=10;source="SYSTEM";type="SYSTEM_MESSAGE";status="DONE";created_at="2026-12-25T00:00:10Z";content="Task id `"task-bgfail-1`" finished with result: Command exited with code 1. BROWSER_HOST_FACTS_TEST. [agent:research] Transcript Fidelity Auditor (R1): done (dddddddd-dddd-dddd-dddd-dddddddddddd)"} | ConvertTo-Json -Compress -Depth 6)
    )
    Set-Content -Path "$tmpParent\.system_generated\logs\transcript.jsonl" -Value $tLines -Encoding UTF8

    $rawJson = & pwsh -NoProfile -ExecutionPolicy Bypass -File $extractScript -BrainDir $tmpParent -WorkspacePath ""
    Assert-True ($LASTEXITCODE -eq 0) "extract_session.ps1 exited with $LASTEXITCODE"
    $summary = $rawJson | ConvertFrom-Json

    $fullMd = Get-Content -Raw -LiteralPath "$tmpParent\scratch\_finalize_extract.md"
    $s1Md = Get-Content -Raw -LiteralPath "$tmpParent\scratch\_finalize_stage1_index.md"
    $sec2 = ($fullMd -split "## 3\. All User Turns")[0]
    $sec9 = ($fullMd -split "## 9\. Errors, Non-Zero Commands & Non-DONE Steps")[1]

    Assert-True ($sec2 -notmatch "should_skip\.png") ".tempmediaStorage leaked into Section 2"
    Assert-True ($summary.tempMediaReferences -eq 1 -and $sec2 -match "valid_pic\.png" -and $sec2 -notmatch "nope\.png") "tempMediaReferences filter failed"
    Assert-True ($summary.linkedPeerSideQuestions -eq 1) "Expected 1 peer side question, got $($summary.linkedPeerSideQuestions)"
    Assert-True ($summary.linkedChildConversations -eq 1) "Expected 1 real subagent child (skipping auditor & peer), got $($summary.linkedChildConversations)"
    Assert-True ($sec9 -match "UNMATCHED_NONZERO_COMMAND, status: \*\*EXIT_9\*\*") "Out-of-order exit_code:9 missed"
    Assert-True ($sec9 -match "RUN_COMMAND_NONZERO, status: \*\*EXIT_2\*\*") "Truncated JSON exit_code:2 missed"
    Assert-True ($sec9 -match "BACKGROUND_COMMAND_FAILED" -and $fullMd -match "backgrounded, FAILED later") "Background command failure not preserved"
    Assert-True ($sec9 -notmatch "task-timer-9") "Resolved schedule timer task-timer-9 still listed in Section 9"
    Assert-True ($sec9 -match "task-open-5") "Prose spoof falsely cleared still-running task-open-5"
    Assert-True ($fullMd -match "run_workflow, completed\): Sync workflow") "Sync workflow mentioning 'background' mislabeled"
    Assert-True ($fullMd -match "BROWSER_HOST_FACTS_TEST") "SYSTEM_MESSAGE not captured in Section 8"
    Assert-True ($s1Md -match "Uploaded images/screenshots:\*\* 15 file") "Stage 1 image batching missing"
    Assert-True ($s1Md -notmatch "PASSING_TAIL_MARKER_XYZ" -and $fullMd -match "PASSING_TAIL_MARKER_XYZ") "Stage 1 vs full passing output tail mismatch"

    Write-Output "PASS [2/2]: all 13 synthetic extract_session.ps1 regression assertions passed!"
} finally {
    if (Test-Path -LiteralPath $tmpRoot) {
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $tmpRoot
    }
}
exit 0
