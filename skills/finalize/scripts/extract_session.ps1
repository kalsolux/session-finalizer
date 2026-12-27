<#
.SYNOPSIS
  Deterministically extracts a complete timeline of an Antigravity conversation
  from transcript.jsonl (auto-hydrating truncated user turns and Q&A answers
  from transcript_full.jsonl), inventories ephemeral files in the conversation's
  brain directory, and inspects optional workspace/git state.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$BrainDir,

    [Parameter(Mandatory = $false)]
    [string]$WorkspacePath = "",

    [Parameter(Mandatory = $false)]
    [string]$OutPath = "",

    [Parameter(Mandatory = $false)]
    [string]$Stage1OutPath = ""
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $BrainDir)) {
    Write-Error "Brain directory not found: $BrainDir"
    exit 1
}

$brainDirFull = [System.IO.Path]::GetFullPath($BrainDir).TrimEnd('\', '/')
$scratchDir = Join-Path $brainDirFull "scratch"
if (-not (Test-Path -LiteralPath $scratchDir)) {
    New-Item -ItemType Directory -Path $scratchDir -Force | Out-Null
}

if ([string]::IsNullOrWhiteSpace($OutPath)) {
    $OutPath = Join-Path $scratchDir "_finalize_extract.md"
}
if ([string]::IsNullOrWhiteSpace($Stage1OutPath)) {
    $Stage1OutPath = Join-Path $scratchDir "_finalize_stage1_index.md"
}

$transcriptPath = Join-Path $brainDirFull ".system_generated\logs\transcript.jsonl"
$transcriptFullPath = Join-Path $brainDirFull ".system_generated\logs\transcript_full.jsonl"
$hasFullTranscript = Test-Path -LiteralPath $transcriptFullPath

if (-not (Test-Path -LiteralPath $transcriptPath)) {
    Write-Error "Transcript not found: $transcriptPath"
    exit 1
}

function Clean-UserRequest {
    param([string]$Raw)
    if ([string]::IsNullOrEmpty($Raw)) { return "" }
    $s = [regex]::Replace($Raw, '(?s)<USER_SETTINGS_CHANGE>.*?</USER_SETTINGS_CHANGE>', '')
    # Inside <ADDITIONAL_METADATA>, strip boilerplate timestamp/embed hints but KEEP uploaded image/file listings.
    $s = [regex]::Replace($s, '(?s)<ADDITIONAL_METADATA>(.*?)</ADDITIONAL_METADATA>', {
        param($m)
        $inner = $m.Groups[1].Value
        $inner = [regex]::Replace($inner, '(?m)^\s*The current local time is:[^\r\n]*\r?\n?', '')
        $inner = [regex]::Replace($inner, '(?m)^\s*You can embed these images[^\r\n]*\r?\n?', '')
        $inner = $inner.Trim()
        if ([string]::IsNullOrWhiteSpace($inner)) { return '' }
        return "`n[Attachments / Metadata]`n$inner"
    })
    $s = [regex]::Replace($s, '</?USER_REQUEST>', '')
    return $s.Trim()
}

function Truncate-Text {
    param([string]$Text, [int]$MaxChars = 2200)
    if ([string]::IsNullOrEmpty($Text)) { return "" }
    if ($Text.Length -le $MaxChars) { return $Text }
    $head = $Text.Substring(0, [int]($MaxChars * 0.65))
    $tail = $Text.Substring($Text.Length - [int]($MaxChars * 0.30))
    return "$head`n... [excerpted $($Text.Length - $MaxChars) chars; see transcript_full.jsonl for full text] ...`n$tail"
}

function Unwrap-Arg {
    param($Val)
    if ($null -eq $Val) { return "" }
    $s = [string]$Val
    if ($s.StartsWith('"') -and $s.EndsWith('"') -and $s.Length -ge 2) {
        try {
            return ($s | ConvertFrom-Json)
        } catch {
            return $s.Trim('"')
        }
    }
    return $s
}

function Test-PathInsideDir {
    param([string]$CandidatePath, [string]$BaseDirFull)
    if ([string]::IsNullOrWhiteSpace($CandidatePath)) { return $false }
    try {
        $candFull = [System.IO.Path]::GetFullPath($CandidatePath).TrimEnd('\', '/')
        return ($candFull.Equals($BaseDirFull, [System.StringComparison]::OrdinalIgnoreCase) -or
                $candFull.StartsWith($BaseDirFull + [System.IO.Path]::DirectorySeparatorChar, [System.StringComparison]::OrdinalIgnoreCase))
    } catch {
        return $false
    }
}

# Lazy loader for specific lines from transcript_full.jsonl so user prompts and Q&A
# answers are never truncated even in very long conversations.
$script:fullLinesCache = $null
$script:fullTranscriptLoadFailed = $false
$canaryWarnings = New-Object System.Collections.Generic.List[string]
function Get-FullTranscriptEntry {
    param([int]$ZeroBasedIndex)
    if (-not $hasFullTranscript) { return $null }
    if ($null -eq $script:fullLinesCache) {
        try {
            $script:fullLinesCache = @(Get-Content -LiteralPath $transcriptFullPath -Encoding UTF8 -ErrorAction Stop)
        } catch {
            $script:fullLinesCache = @()
            if (-not $script:fullTranscriptLoadFailed) {
                $script:fullTranscriptLoadFailed = $true
                $canaryWarnings.Add("Failed to load transcript_full.jsonl for truncated-step hydration: $($_.Exception.Message)")
            }
        }
    }
    if ($ZeroBasedIndex -ge 0 -and $ZeroBasedIndex -lt $script:fullLinesCache.Count) {
        try {
            return ($script:fullLinesCache[$ZeroBasedIndex] | ConvertFrom-Json -Depth 20)
        } catch {
            return $null
        }
    }
    return $null
}

function Clean-SingleLinePreview {
    param([string]$Text, [int]$MaxChars = 360)
    if ([string]::IsNullOrEmpty($Text)) { return "" }
    $clean = [regex]::Replace($Text, '(?m)^(?:Created At|Completed At):[^\r\n]*\r?\n?', '').Trim()
    $clean = ($clean -replace "\r?\n+", " | ") -replace "\s{2,}", " "
    if ($clean.Length -le $MaxChars) { return $clean }
    return $clean.Substring(0, $MaxChars) + " ..."
}

function Clip-PreviewWithLineRef {
    param(
        [string]$Text,
        [int]$MaxChars = 600,
        [int]$LineNum = 0,
        [switch]$KeepTail
    )
    if ([string]::IsNullOrEmpty($Text)) { return "" }
    $clean = [regex]::Replace($Text, '(?m)^(?:Created At|Completed At):[^\r\n]*\r?\n?', '').Trim()
    $clean = ($clean -replace "\r?\n+", " | ") -replace "\s{2,}", " "
    if ($clean.Length -le $MaxChars) { return $clean }
    $dropped = $clean.Length - $MaxChars
    $lineHint = if ($LineNum -gt 0) { "; check line $LineNum of transcript_full.jsonl" } else { "" }
    if ($KeepTail) {
        return "... [excerpted $dropped chars$lineHint] ... " + $clean.Substring($clean.Length - $MaxChars)
    }
    $headLen = [int]($MaxChars * 0.72)
    $tailLen = [Math]::Max(40, $MaxChars - $headLen)
    return $clean.Substring(0, $headLen) + " ... [excerpted $dropped chars$lineHint] ... " + $clean.Substring($clean.Length - $tailLen)
}

function Test-TaskFailureText {
    param([string]$Text)
    if ([string]::IsNullOrEmpty($Text)) { return $false }
    if ($Text -match '(?i)Command exited with code (?:-[1-9]\d*|[1-9]\d*)') { return $true }
    if ($Text -match '(?i)\bexit[_ ]code\s*[:=]\s*(?:-[1-9]\d*|[1-9]\d*)\b') { return $true }
    if ($Text -match '(?i)\b(?:BudgetExceeded|WorkflowError|Traceback \(most recent call last\)|Workflow failed|Task id ["\\]+[^"\\]+["\\]+ (?:failed|timed out|errored))') { return $true }
    if ($Text -match '(?i)"audit_incomplete"\s*:\s*true') { return $true }
    if ($Text -match '(?im)^\s*(?:ERROR|FATAL|EXCEPTION)\s*:') { return $true }
    return $false
}

$lines = @(Get-Content -LiteralPath $transcriptPath -Encoding UTF8)
$totalTranscriptLines = $lines.Count
$totalSteps = 0
$lastStepIndex = -1
$extractedAtUtc = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ")
$userTurns = New-Object System.Collections.Generic.List[object]
$qaExchanges = New-Object System.Collections.Generic.List[object]
$assistantReplies = New-Object System.Collections.Generic.List[object]
$writtenFiles = New-Object System.Collections.Generic.List[object]
$readFileCalls = New-Object System.Collections.Generic.List[object]
$commandsRun = New-Object System.Collections.Generic.List[object]
$webSearches = New-Object System.Collections.Generic.List[object]
$subagentsAndWorkflows = New-Object System.Collections.Generic.List[object]
$systemEvents = New-Object System.Collections.Generic.List[object]
$otherToolEvents = New-Object System.Collections.Generic.List[object]
$problemSteps = New-Object System.Collections.Generic.List[object]
$truncatedSteps = New-Object System.Collections.Generic.List[object]
$taskResolutions = @{}

function Register-TaskResolution {
    param([string]$TaskId, [string]$State, [string]$Detail, [int]$LineNum, [int]$StepIdx)
    if ([string]::IsNullOrWhiteSpace($TaskId)) { return }
    # Preserve failure if any resolution reported failure; otherwise record latest state.
    if ($taskResolutions.ContainsKey($TaskId) -and $taskResolutions[$TaskId].state -eq "failed" -and $State -ne "failed") {
        return
    }
    $taskResolutions[$TaskId] = [pscustomobject]@{
        state = $State
        detail = $Detail
        line = $LineNum
        step_index = $StepIdx
    }
}

function Inspect-TaskNotifications {
    param([string]$Text, [int]$LineNum, [int]$StepIdx)
    if ([string]::IsNullOrEmpty($Text)) { return }
    foreach ($m in [regex]::Matches($Text, 'Task id ["\\]*([A-Za-z0-9_.:/-]+)["\\]*\s+(finished|failed|timed out|errored|cancelled|canceled|killed|stopped)', 'IgnoreCase')) {
        $tid = $m.Groups[1].Value.TrimEnd('"', '\', '.', ',', ';')
        $verb = $m.Groups[2].Value.ToLowerInvariant()
        if ($verb -in @("failed", "timed out", "errored") -or (Test-TaskFailureText $Text)) {
            Register-TaskResolution $tid "failed" (Clean-SingleLinePreview $Text 320) $LineNum $StepIdx
        } elseif ($verb -in @("cancelled", "canceled", "killed", "stopped")) {
            Register-TaskResolution $tid "stopped" (Clean-SingleLinePreview $Text 240) $LineNum $StepIdx
        } else {
            Register-TaskResolution $tid "succeeded" (Clean-SingleLinePreview $Text 240) $LineNum $StepIdx
        }
    }
    # Catch fired one-shot schedule timers / task notifications delivered as sender=<guid>/task-<N> or sender=task-<N>
    foreach ($m in [regex]::Matches($Text, '(?i)\bsender=((?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/)?task-[A-Za-z0-9_-]+)\b')) {
        $tid = $m.Groups[1].Value.TrimEnd('"', '\', '.', ',', ';')
        if (Test-TaskFailureText $Text) {
            Register-TaskResolution $tid "failed" (Clean-SingleLinePreview $Text 320) $LineNum $StepIdx
        } else {
            Register-TaskResolution $tid "fired" (Clean-SingleLinePreview $Text 240) $LineNum $StepIdx
        }
    }
    # Catch manage_task / timer status outputs (e.g., task-126 or <guid>/task-126 ... status: DONE / killed / completed)
    foreach ($m in [regex]::Matches($Text, '(?im)\b((?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/)?task-[A-Za-z0-9_-]+)\b[^\r\n]{0,140}\b(?:status\s*[:=]\s*(DONE|COMPLETED|KILLED|CANCELLED|CANCELED|FAILED|ERROR)|(killed|cancelled|canceled|completed|finished))\b')) {
        $tid = $m.Groups[1].Value
        $st = if ($m.Groups[2].Success) { $m.Groups[2].Value.ToUpperInvariant() } else { $m.Groups[3].Value.ToUpperInvariant() }
        if ($st -in @("FAILED", "ERROR") -or (Test-TaskFailureText $Text)) {
            Register-TaskResolution $tid "failed" (Clean-SingleLinePreview $Text 320) $LineNum $StepIdx
        } elseif ($st -in @("KILLED", "CANCELLED", "CANCELED")) {
            Register-TaskResolution $tid "stopped" (Clean-SingleLinePreview $Text 240) $LineNum $StepIdx
        } else {
            Register-TaskResolution $tid "succeeded" (Clean-SingleLinePreview $Text 240) $LineNum $StepIdx
        }
    }
}

# Turn-scoped tool-slot matcher (cleared on every new USER_INPUT or PLANNER_RESPONSE).
# Uses signature-aware matching before FIFO fallback so out-of-order parallel tool results
# (e.g. a fast edit_file failure arriving ahead of a slower run_command) never mispair.
$turnToolSlots = New-Object System.Collections.Generic.List[object]

function Take-MatchingToolSlot {
    param(
        [System.Collections.Generic.List[object]]$Slots,
        [string]$ContentStr,
        [bool]$HasJsonExitCode
    )
    if ($Slots.Count -eq 0) { return $null }
    if ($Slots.Count -eq 1) {
        $s = $Slots[0]
        $Slots.RemoveAt(0)
        return $s
    }

    $preferredNames = $null
    if ($HasJsonExitCode -or $ContentStr -match 'Command exited with code (-?\d+)|No output from the command|Command output:') {
        $preferredNames = @("run_command")
    } elseif ($ContentStr -match '(?m)^(Created file\.|Overwrote file\.|Appended to file\.|Made \d+ replacement|Applied \d+ edit)' -or
              $ContentStr -match '(?i)\b(?:Target not found|Error editing file|Failed to (?:edit|write)|File already exists)\b') {
        $preferredNames = @("write_file", "edit_file")
    } elseif ($ContentStr -match 'Timer scheduled|Cron scheduled') {
        $preferredNames = @("schedule")
    } elseif ($ContentStr -match '(?m)^Duration:\s+\S+[\r\n]+A1:') {
        $preferredNames = @("ask_question")
    }

    if ($null -ne $preferredNames) {
        for ($idx = 0; $idx -lt $Slots.Count; $idx++) {
            if ($Slots[$idx].name -in $preferredNames) {
                $matched = $Slots[$idx]
                $Slots.RemoveAt($idx)
                return $matched
            }
        }
    }

    $fallback = $Slots[0]
    $Slots.RemoveAt(0)
    return $fallback
}

$parseErrorCount = 0
$nonSelfToolCalls = 0
$genericStepCount = 0
$nonEmptyUserTurns = 0

for ($i = 0; $i -lt $lines.Count; $i++) {
    $lineNum = $i + 1
    $rawLine = $lines[$i]
    if ([string]::IsNullOrWhiteSpace($rawLine)) { continue }

    try {
        $entry = $rawLine | ConvertFrom-Json -Depth 20
    } catch {
        $parseErrorCount++
        $problemSteps.Add([pscustomobject]@{
            line = $lineNum; step_index = -1; type = "PARSE_ERROR"; status = "ERROR"; detail = "Malformed JSON line"
        })
        continue
    }

    $totalSteps++
    $stepIdx = if ($null -ne $entry.step_index) { [int]$entry.step_index } else { $i }
    if ($stepIdx -gt $lastStepIndex) { $lastStepIndex = $stepIdx }
    $stepType = [string]$entry.type
    $status = [string]$entry.status
    $createdAt = [string]$entry.created_at
    $hasTrunc = ($null -ne $entry.truncated_fields -and @($entry.truncated_fields).Count -gt 0)

    if ($hasTrunc) {
        $truncatedSteps.Add([pscustomobject]@{
            line = $lineNum
            step_index = $stepIdx
            type = $stepType
            fields = (@($entry.truncated_fields) -join ", ")
        })
    }

    if ($status -and $status -ne "DONE") {
        $snippet = if ($entry.content) { Truncate-Text ([string]$entry.content) 400 } else { "" }
        $problemSteps.Add([pscustomobject]@{
            line = $lineNum; step_index = $stepIdx; type = $stepType; status = $status; detail = $snippet
        })
    }

    if ($stepType -eq "USER_INPUT") {
        $turnToolSlots.Clear()
        $userContent = [string]$entry.content
        $hydrated = $false
        if ($hasTrunc) {
            $fullEntry = Get-FullTranscriptEntry $i
            if ($null -ne $fullEntry -and -not [string]::IsNullOrEmpty([string]$fullEntry.content)) {
                $userContent = [string]$fullEntry.content
                $hydrated = $true
            }
        }
        $cleaned = Clean-UserRequest $userContent
        if (-not [string]::IsNullOrWhiteSpace($cleaned)) { $nonEmptyUserTurns++ }
        # A retried/re-sent message reuses the same step_index: keep only the latest copy.
        $dupes = @($userTurns | Where-Object { $_.step_index -eq $stepIdx })
        foreach ($d in $dupes) { [void]$userTurns.Remove($d) }
        $userTurns.Add([pscustomobject]@{
            line = $lineNum
            step_index = $stepIdx
            created_at = $createdAt
            text = $cleaned
            truncated = ($hasTrunc -and -not $hydrated)
        })
    }
    elseif ($stepType -eq "PLANNER_RESPONSE") {
        $turnToolSlots.Clear()
        if (-not [string]::IsNullOrWhiteSpace([string]$entry.content)) {
            $rawReply = [string]$entry.content
            $assistantReplies.Add([pscustomobject]@{
                line = $lineNum
                step_index = $stepIdx
                created_at = $createdAt
                model = [string]$entry.model
                text = Truncate-Text $rawReply 4500
                compact_text = Truncate-Text $rawReply 450
                raw_length = $rawReply.Length
                truncated = $hasTrunc
            })
        }

        if ($null -ne $entry.tool_calls) {
            $tcList = @($entry.tool_calls)
            if ($hasTrunc -and (@($entry.truncated_fields) -contains "tool_calls")) {
                $fullEntry = Get-FullTranscriptEntry $i
                if ($null -ne $fullEntry -and $null -ne $fullEntry.tool_calls) {
                    $tcList = @($fullEntry.tool_calls)
                }
            }

            foreach ($tc in $tcList) {
                $tName = [string]$tc.name
                $tArgs = $tc.args
                $slot = [pscustomobject]@{
                    name = $tName
                    step_index = $stepIdx
                    ref = $null
                }

                if ($tName -in @("write_file", "edit_file")) {
                    $nonSelfToolCalls++
                    $fpath = Unwrap-Arg $tArgs.Path
                    $wfObj = [pscustomobject]@{
                        step_index = $stepIdx
                        tool = $tName
                        path = $fpath
                        created_at = $createdAt
                        outcome = "unknown"
                    }
                    $writtenFiles.Add($wfObj)
                    $slot.ref = $wfObj
                }
                elseif ($tName -eq "run_command") {
                    $cmd = Unwrap-Arg $tArgs.CommandLine
                    if ($cmd -notmatch 'extract_session\.ps1') { $nonSelfToolCalls++ }
                    $summary = Unwrap-Arg $tArgs.toolSummary
                    $cmdObj = [pscustomobject]@{
                        step_index = $stepIdx
                        summary = $summary
                        command = Truncate-Text $cmd 400
                        exit_info = "in-progress/unknown"
                        exit_code = $null
                        result_step = -1
                        task_id = $null
                        output_snippet = ""
                    }
                    $commandsRun.Add($cmdObj)
                    $slot.ref = $cmdObj
                }
                elseif ($tName -eq "search_web") {
                    $nonSelfToolCalls++
                    $q = Unwrap-Arg $tArgs.query
                    $dom = Unwrap-Arg $tArgs.domain
                    $wsObj = [pscustomobject]@{
                        step_index = $stepIdx
                        query = $q
                        domain = $dom
                        result_preview = ""
                    }
                    $webSearches.Add($wsObj)
                    $slot.ref = $wsObj
                }
                elseif ($tName -in @("invoke_subagent", "run_workflow", "schedule")) {
                    $nonSelfToolCalls++
                    $desc = if ($tName -eq "run_workflow") {
                        Unwrap-Arg $tArgs.Description
                    } elseif ($tName -eq "schedule") {
                        $dur = Unwrap-Arg $tArgs.DurationSeconds
                        $cron = Unwrap-Arg $tArgs.CronExpression
                        $prm = Truncate-Text (Unwrap-Arg $tArgs.Prompt) 120
                        if ($cron) { "cron ($cron): $prm" } else { "timer (${dur}s): $prm" }
                    } else {
                        "$(Unwrap-Arg $tArgs.TypeName) / $(Unwrap-Arg $tArgs.Role)"
                    }
                    $swObj = [pscustomobject]@{
                        step_index = $stepIdx
                        tool = $tName
                        detail = $desc
                        is_cron = ($tName -eq "schedule" -and -not [string]::IsNullOrWhiteSpace($cron))
                        outcome = "unknown"
                        task_id = $null
                        result_preview = ""
                    }
                    $subagentsAndWorkflows.Add($swObj)
                    $slot.ref = $swObj
                }
                elseif ($tName -eq "manage_task") {
                    $nonSelfToolCalls++
                    $slot.ref = [pscustomobject]@{
                        step_index = $stepIdx
                        action = Unwrap-Arg $tArgs.Action
                        task_id = Unwrap-Arg $tArgs.TaskId
                    }
                }
                elseif ($tName -eq "ask_question") {
                    $nonSelfToolCalls++
                    $qVal = $tArgs.questions
                    if ($qVal -is [string]) { $qVal = Unwrap-Arg $qVal }
                    $slot.ref = [pscustomobject]@{
                        step_index = $stepIdx
                        questions_raw = $qVal
                    }
                }
                elseif ($tName -eq "read_file") {
                    $nonSelfToolCalls++
                    $rfPath = Unwrap-Arg $tArgs.Path
                    if (-not [string]::IsNullOrWhiteSpace($rfPath)) {
                        $readFileCalls.Add([pscustomobject]@{ step_index = $stepIdx; path = $rfPath })
                    }
                }
                elseif ($tName -notin @("read_file", "update_focus", "update_steps")) {
                    $nonSelfToolCalls++
                    $argsPreview = ""
                    if ($null -ne $tArgs) {
                        try {
                            $argsJson = ($tArgs | ConvertTo-Json -Compress -Depth 4)
                            $argsJson = [regex]::Replace($argsJson, '(?i)("(?:password|passwd|secret|token|api_?key|authorization|cookie|private_?key|bearer)"\s*:\s*)"[^"]*"', '$1"[REDACTED]"')
                            $argsPreview = Truncate-Text $argsJson 240
                        } catch { }
                    }
                    $otObj = [pscustomobject]@{
                        step_index = $stepIdx
                        tool = $tName
                        args_preview = $argsPreview
                        outcome = "completed"
                        preview = ""
                    }
                    $slot.ref = $otObj
                }

                $turnToolSlots.Add($slot)
            }
        }
    }
    elseif ($stepType -eq "SYSTEM_MESSAGE") {
        $sysContent = [string]$entry.content
        if ($hasTrunc) {
            $fullEntry = Get-FullTranscriptEntry $i
            if ($null -ne $fullEntry -and -not [string]::IsNullOrEmpty([string]$fullEntry.content)) {
                $sysContent = [string]$fullEntry.content
            }
        }
        Inspect-TaskNotifications $sysContent $lineNum $stepIdx
        $sysPreview = Clip-PreviewWithLineRef $sysContent 1200 $lineNum
        if (-not [string]::IsNullOrWhiteSpace($sysPreview)) {
            $systemEvents.Add([pscustomobject]@{
                line = $lineNum
                step_index = $stepIdx
                created_at = $createdAt
                preview = $sysPreview
                is_failure = (Test-TaskFailureText $sysContent)
            })
        }
    }
    elseif ($stepType -eq "GENERIC") {
        $genericStepCount++
        $contentStr = [string]$entry.content
        $hasJsonExitCode = ($null -ne $entry.PSObject.Properties['exit_code'] -and $null -ne $entry.exit_code)
        $jsonExitCode = if ($hasJsonExitCode) { [int]$entry.exit_code } else { $null }
        $matchedSlot = Take-MatchingToolSlot -Slots $turnToolSlots -ContentStr $contentStr -HasJsonExitCode $hasJsonExitCode
        $recordedNonZeroCmd = $false
        $recordedFileIssue = $false

        Inspect-TaskNotifications $contentStr $lineNum $stepIdx

        if ($null -ne $matchedSlot) {
            if ($matchedSlot.name -eq "ask_question") {
                $ansText = $contentStr
                $hydrated = $false
                if ($hasTrunc) {
                    $fullEntry = Get-FullTranscriptEntry $i
                    if ($null -ne $fullEntry -and -not [string]::IsNullOrEmpty([string]$fullEntry.content)) {
                        $ansText = [string]$fullEntry.content
                        $hydrated = $true
                    }
                }
                $qaExchanges.Add([pscustomobject]@{
                    question_step = $matchedSlot.ref.step_index
                    answer_step = $stepIdx
                    line = $lineNum
                    questions_raw = $matchedSlot.ref.questions_raw
                    answers = $ansText.Trim()
                    truncated = ($hasTrunc -and -not $hydrated)
                })
            }
            elseif ($matchedSlot.name -eq "run_command" -and $null -ne $matchedSlot.ref) {
                $cmdObj = $matchedSlot.ref
                $cmdObj.result_step = $stepIdx
                $cmdText = $contentStr
                if ($hasTrunc -and -not $hasJsonExitCode -and $cmdText -notmatch 'Command exited with code (-?\d+)') {
                    $fullEntry = Get-FullTranscriptEntry $i
                    if ($null -ne $fullEntry -and -not [string]::IsNullOrEmpty([string]$fullEntry.content)) {
                        $cmdText = [string]$fullEntry.content
                    }
                }
                if ($cmdText -match '(?s)Command output:\s*(.+)$') {
                    $rawOut = $Matches[1].Trim()
                    if ($rawOut.Length -gt 0) {
                        $cmdObj.output_snippet = Clip-PreviewWithLineRef $rawOut 700 $lineNum -KeepTail
                    }
                }
                if ($hasJsonExitCode) {
                    $cmdObj.exit_code = $jsonExitCode
                    $cmdObj.exit_info = "exit code $jsonExitCode"
                    if ($jsonExitCode -ne 0) {
                        $recordedNonZeroCmd = $true
                        $problemSteps.Add([pscustomobject]@{
                            line = $lineNum
                            step_index = $stepIdx
                            type = "RUN_COMMAND_NONZERO"
                            status = "EXIT_$jsonExitCode"
                            detail = "$($cmdObj.summary) — $(Truncate-Text $cmdText 350)"
                        })
                    }
                }
                elseif ($cmdText -match 'Command exited with code (-?\d+)') {
                    $code = [int]$Matches[1]
                    $cmdObj.exit_code = $code
                    $cmdObj.exit_info = "exit code $code"
                    if ($code -ne 0) {
                        $recordedNonZeroCmd = $true
                        $problemSteps.Add([pscustomobject]@{
                            line = $lineNum
                            step_index = $stepIdx
                            type = "RUN_COMMAND_NONZERO"
                            status = "EXIT_$code"
                            detail = "$($cmdObj.summary) — $(Truncate-Text $cmdText 350)"
                        })
                    }
                }
                elseif ($cmdText -match 'No output from the command') {
                    $cmdObj.exit_code = 0
                    $cmdObj.exit_info = "exit code 0 (no output)"
                }
                elseif ($cmdText -match 'running as a background task') {
                    $cmdObj.exit_info = "backgrounded"
                    if ($cmdText -match 'task id:\s*(\S+)') { $cmdObj.task_id = $Matches[1].TrimEnd('.', ',', ';') }
                }
                elseif ($status -ne "DONE") {
                    $cmdObj.exit_info = "status: $status"
                }
                else {
                    $cmdObj.exit_info = "completed"
                }
            }
            elseif ($matchedSlot.name -in @("write_file", "edit_file") -and $null -ne $matchedSlot.ref) {
                $wfObj = $matchedSlot.ref
                $isKnownSuccess = ($contentStr -match '(?m)^(Created file\.|Overwrote file\.|Appended to file\.|Made \d+ replacement|Applied \d+ edit)')
                if ($status -ne "DONE" -or (-not $isKnownSuccess -and $contentStr -match '(?im)(^|\b)(error:|failed|permission denied|target not found|could not|denied|already exists)')) {
                    $wfObj.outcome = "CHECK_ERROR ($status)"
                    $recordedFileIssue = $true
                    if ($status -eq "DONE") {
                        $problemSteps.Add([pscustomobject]@{
                            line = $lineNum
                            step_index = $stepIdx
                            type = "$($matchedSlot.name.ToUpper())_ISSUE"
                            status = "CHECK"
                            detail = "$($wfObj.path) — $(Truncate-Text $contentStr 300)"
                        })
                    }
                } else {
                    $wfObj.outcome = "OK"
                }
            }
            elseif ($matchedSlot.name -eq "search_web" -and $null -ne $matchedSlot.ref) {
                $matchedSlot.ref.result_preview = Clip-PreviewWithLineRef $contentStr 600 $lineNum
            }
            elseif ($matchedSlot.name -in @("invoke_subagent", "run_workflow", "schedule") -and $null -ne $matchedSlot.ref) {
                $swObj = $matchedSlot.ref
                if ($status -eq "RUNNING" -or $contentStr -match 'running as a background task|Timer scheduled|Cron scheduled|launched in the background') {
                    $swObj.outcome = "backgrounded"
                    if ($contentStr -match 'task id:\s*(\S+)') { $swObj.task_id = $Matches[1].TrimEnd('.', ',', ';') }
                    elseif ($contentStr -match '\b(task-[A-Za-z0-9_-]+)\b') { $swObj.task_id = $Matches[1] }
                } elseif ($status -ne "DONE") {
                    $swObj.outcome = "status: $status"
                } else {
                    $swObj.outcome = "completed"
                }
                $swObj.result_preview = Clip-PreviewWithLineRef $contentStr 600 $lineNum
            }
            elseif ($matchedSlot.name -eq "manage_task" -and $null -ne $matchedSlot.ref) {
                $mtRef = $matchedSlot.ref
                if ($mtRef.action -eq "kill" -and -not [string]::IsNullOrWhiteSpace($mtRef.task_id) -and $status -eq "DONE") {
                    Register-TaskResolution $mtRef.task_id "stopped" "killed via manage_task" $lineNum $stepIdx
                } elseif ($mtRef.action -eq "status" -and -not [string]::IsNullOrWhiteSpace($mtRef.task_id)) {
                    if ($contentStr -match '(?i)\b(?:DONE|COMPLETED|FINISHED)\b' -and -not (Test-TaskFailureText $contentStr)) {
                        Register-TaskResolution $mtRef.task_id "succeeded" (Clean-SingleLinePreview $contentStr 240) $lineNum $StepIdx
                    } elseif ($contentStr -match '(?i)\b(?:KILLED|CANCELLED|CANCELED|STOPPED)\b') {
                        Register-TaskResolution $mtRef.task_id "stopped" (Clean-SingleLinePreview $contentStr 240) $lineNum $StepIdx
                    } elseif (Test-TaskFailureText $contentStr) {
                        Register-TaskResolution $mtRef.task_id "failed" (Clean-SingleLinePreview $contentStr 300) $lineNum $StepIdx
                    }
                }
            }
            elseif ($null -ne $matchedSlot.ref -and $matchedSlot.name -notin @("read_file", "update_focus", "update_steps")) {
                $otObj = $matchedSlot.ref
                $otObj.outcome = if ($status -and $status -ne "DONE") { "status: $status" } else { "completed" }
                $otObj.preview = Clip-PreviewWithLineRef $contentStr 500 $lineNum
                if ($status -ne "DONE" -or $otObj.tool -like "mcp_*" -or $otObj.tool -in @("send_message", "swarm", "search_marketplace", "list_plugin_accounts", "manage_subagents", "define_subagent")) {
                    $otherToolEvents.Add($otObj)
                }
            }
        }
        if ($hasJsonExitCode -and $jsonExitCode -ne 0 -and -not $recordedNonZeroCmd) {
            # Safety net: never drop a non-zero exit code even if parallel tool results arrived out of order.
            $problemSteps.Add([pscustomobject]@{
                line = $lineNum
                step_index = $stepIdx
                type = "UNMATCHED_NONZERO_COMMAND"
                status = "EXIT_$jsonExitCode"
                detail = Clean-SingleLinePreview $contentStr 350
            })
        }
        if (-not $recordedFileIssue -and $status -eq "DONE" -and ($null -eq $matchedSlot -or $matchedSlot.name -notin @("run_command", "read_file", "search_web")) -and
            $contentStr -match '(?im)(?:^|\b)(?:target not found|error editing file|failed to (?:edit|write) file|cannot overwrite existing file)') {
            # Safety net: never drop a file edit/write failure even if parallel tool results arrived out of order.
            $problemSteps.Add([pscustomobject]@{
                line = $lineNum
                step_index = $stepIdx
                type = "UNMATCHED_FILE_EDIT_ISSUE"
                status = "CHECK"
                detail = Clean-SingleLinePreview $contentStr 350
            })
        }
    }
}

# Resolve background tasks that finished later (their original step stays RUNNING forever
# in the transcript, which would otherwise look like unfinished work—while preserving failures!).
# Only inspect system/tool/non-explicit-user steps so chat prose mentioning "task-XX" cannot spoof resolutions.
for ($k = 0; $k -lt $lines.Count; $k++) {
    $raw = $lines[$k]
    if ($raw -match 'Task id \\"([^\\"]+)\\"' -or $raw -match '\btask-[A-Za-z0-9_-]+\b' -or $raw -match 'sender=') {
        try {
            $tmpObj = $raw | ConvertFrom-Json -Depth 10
            $tmpType = [string]$tmpObj.type
            $tmpSource = [string]$tmpObj.source
            $isEventStep = ($tmpType -in @("SYSTEM_MESSAGE", "GENERIC")) -or ($tmpSource -and $tmpSource -notin @("USER_EXPLICIT", "MODEL"))
            if ($isEventStep -and $tmpObj.content) {
                $tmpStep = if ($null -ne $tmpObj.step_index) { [int]$tmpObj.step_index } else { $k }
                Inspect-TaskNotifications ([string]$tmpObj.content) ($k + 1) $tmpStep
            }
        } catch {
            # Ignore malformed lines here (already flagged in main loop)
        }
    }
}

foreach ($c in $commandsRun) {
    if ($c.exit_info -eq "in-progress/unknown" -and $c.command -match 'extract_session\.ps1') {
        $c.exit_info = "self-extraction (current step)"
    }
}

$reportedFailedTaskIds = @{}
foreach ($c in $commandsRun) {
    if ($c.task_id -and $taskResolutions.ContainsKey($c.task_id)) {
        $res = $taskResolutions[$c.task_id]
        if ($res.state -eq "failed") {
            $c.exit_info = "backgrounded, FAILED later"
            $reportedFailedTaskIds[$c.task_id] = $true
            $problemSteps.Add([pscustomobject]@{
                line = $res.line
                step_index = $res.step_index
                type = "BACKGROUND_COMMAND_FAILED"
                status = "FAILED"
                detail = "$($c.summary) ($($c.task_id)) — $($res.detail)"
            })
        } elseif ($res.state -eq "stopped") {
            $c.exit_info = "backgrounded, stopped/killed later"
        } else {
            $c.exit_info = "backgrounded, finished later"
        }
    }
}
foreach ($sw in $subagentsAndWorkflows) {
    if ($sw.task_id -and $taskResolutions.ContainsKey($sw.task_id)) {
        $res = $taskResolutions[$sw.task_id]
        if ($res.state -eq "failed") {
            $sw.outcome = "backgrounded, FAILED later"
            $reportedFailedTaskIds[$sw.task_id] = $true
            $problemSteps.Add([pscustomobject]@{
                line = $res.line
                step_index = $res.step_index
                type = "BACKGROUND_TASK_FAILED"
                status = "FAILED"
                detail = "$($sw.tool): $($sw.detail) ($($sw.task_id)) — $($res.detail)"
            })
        } elseif ($res.state -eq "stopped") {
            $sw.outcome = "backgrounded, stopped/killed later"
        } elseif ($res.state -eq "fired") {
            $sw.outcome = if ($sw.is_cron) { "cron triggered (still active unless cancelled)" } else { "timer fired later" }
        } else {
            $sw.outcome = "backgrounded, finished later"
        }
    }
}
# Safety net: preserve any failed background task even if its launch slot was unmatched
foreach ($tid in $taskResolutions.Keys) {
    $res = $taskResolutions[$tid]
    if ($res.state -eq "failed" -and -not $reportedFailedTaskIds.ContainsKey($tid)) {
        $problemSteps.Add([pscustomobject]@{
            line = $res.line
            step_index = $res.step_index
            type = "BACKGROUND_TASK_FAILED"
            status = "FAILED"
            detail = "($tid) — $($res.detail)"
        })
    }
}
$resolvedProblems = @($problemSteps | Where-Object {
    $isCronProblem = ($_.detail -match 'Cron scheduled|Task Description:\s*Cron:')
    $okStates = if ($isCronProblem) { @("succeeded", "stopped") } else { @("succeeded", "stopped", "fired") }
    $_.status -eq "RUNNING" -and (
        ($_.detail -match 'task id:\s*(\S+)' -and $taskResolutions.ContainsKey($Matches[1].TrimEnd('.', ',', ';')) -and $taskResolutions[$Matches[1].TrimEnd('.', ',', ';')].state -in $okStates) -or
        ($_.detail -match '\b(task-[A-Za-z0-9_-]+)\b' -and $taskResolutions.ContainsKey($Matches[1]) -and $taskResolutions[$Matches[1]].state -in $okStates)
    )
})
foreach ($rp in $resolvedProblems) { [void]$problemSteps.Remove($rp) }

# Format-drift canaries: fail loudly if transcript structure stops matching expected patterns
$nonSelfCompletedCmds = 0
$recognizedCmdOutcomes = 0
foreach ($c in $commandsRun) {
    if ($c.command -match 'extract_session\.ps1') { continue }
    if ($c.result_step -ge 0 -and $c.exit_info -notmatch '^backgrounded' -and $c.exit_info -notmatch '^status:') {
        $nonSelfCompletedCmds++
        if ($null -ne $c.exit_code) { $recognizedCmdOutcomes++ }
    }
}
if ($parseErrorCount -gt 0) {
    $canaryWarnings.Add("$parseErrorCount malformed JSON line(s) encountered in transcript.jsonl; transcript integrity cannot be guaranteed.")
}
if ($totalTranscriptLines -gt 0 -and $userTurns.Count -eq 0 -and $assistantReplies.Count -eq 0) {
    $canaryWarnings.Add("Transcript has $totalTranscriptLines line(s) but 0 recognized USER_INPUT/PLANNER_RESPONSE entries — Antigravity transcript schema may have changed.")
}
if ($userTurns.Count -gt 0 -and $nonEmptyUserTurns -eq 0) {
    $canaryWarnings.Add("All $($userTurns.Count) USER_INPUT step(s) produced empty content after parsing — user turn schema may have changed.")
}
if ($nonSelfToolCalls -ge 2 -and $genericStepCount -eq 0) {
    $canaryWarnings.Add("$nonSelfToolCalls tool call(s) found in PLANNER_RESPONSE but 0 GENERIC result steps — tool result schema may have changed.")
}
if ($nonSelfCompletedCmds -ge 1 -and $recognizedCmdOutcomes -eq 0) {
    $canaryWarnings.Add("$nonSelfCompletedCmds completed shell command(s) ran, but 0 command exit statuses matched — exit-code format may have changed.")
}

# Linked storage: genuine child (and depth-2 grandchild) conversations (subagents/workflow agents)
# keep their own storage folders, separate @[Side question] / @[conversation] / rootConversationId
# peer chats are noted separately, internal /finalize Stage 3 auditors are skipped, and user-uploaded
# temp media lives in tempmediaStorage.
$brainRoot = Split-Path -Parent $brainDirFull
$ownId = (Split-Path -Leaf $brainDirFull).ToLowerInvariant()
$parentCreated = $null
try {
    $parentCreated = (Get-Item -LiteralPath $brainDirFull -ErrorAction Stop).CreationTimeUtc.AddSeconds(-60)
} catch {
    $canaryWarnings.Add("Could not read creation time of conversation directory ($brainDirFull); disabling age-based linked-chat filtering to fail closed.")
}
$linkedChildren = New-Object System.Collections.Generic.List[object]
$linkedGrandchildCount = 0
$linkedPeers = New-Object System.Collections.Generic.List[object]
$rawAll = if ($hasFullTranscript) { [System.IO.File]::ReadAllText($transcriptFullPath) } else { [System.IO.File]::ReadAllText($transcriptPath) }
$rawAllLower = $rawAll.ToLowerInvariant()
$guidPattern = '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
$guidSet = @{}
foreach ($m in [regex]::Matches($rawAllLower, $guidPattern)) {
    if ($m.Value -ne $ownId) { $guidSet[$m.Value] = $true }
}
$sideQuestionIds = @{}
foreach ($m in [regex]::Matches($rawAllLower, "@\[side question \(conversation ($guidPattern)\)")) {
    $sideQuestionIds[$m.Groups[1].Value] = $true
}
foreach ($m in [regex]::Matches($rawAllLower, "is a \[conversation\]:(?:\\n|\s)+conversation id:\s*($guidPattern)")) {
    $sideQuestionIds[$m.Groups[1].Value] = $true
}
foreach ($m in [regex]::Matches($rawAllLower, '\\?"rootconversationid\\?"\s*:\s*\\?"(' + $guidPattern + ')\\?"')) {
    $sideQuestionIds[$m.Groups[1].Value] = $true
}
$launchedPatterns = @(
    "\[agent:[^\]]+\][^\r\n]{0,200}\(($guidPattern)\)",
    "(?<![a-z0-9_])conversationid[`"\\\s:=]+($guidPattern)",
    "failed to run agent [\\`"]*($guidPattern)",
    "agent [\\`"]*($guidPattern)[\\`"]*:"
)
$launchedChildIds = @{}
foreach ($pat in $launchedPatterns) {
    foreach ($m in [regex]::Matches($rawAllLower, $pat)) {
        $launchedChildIds[$m.Groups[1].Value] = $true
    }
}
$finalizeAuditorIds = @{}
foreach ($m in [regex]::Matches($rawAllLower, "(?:transcript fidelity auditor|cold-reader & reality auditor)[^\r\n]{0,120}\(($guidPattern)\)")) {
    $finalizeAuditorIds[$m.Groups[1].Value] = $true
}

$seenLinkedIds = @{ $ownId = $true }
$linkedQueue = New-Object System.Collections.Generic.Queue[object]
foreach ($gid in ($guidSet.Keys | Sort-Object)) {
    $linkedQueue.Enqueue([pscustomobject]@{ id = $gid; depth = 1 })
}
$linkedScanned = 0
while ($linkedQueue.Count -gt 0) {
    $item = $linkedQueue.Dequeue()
    $gid = $item.id
    $depth = $item.depth
    if ($seenLinkedIds.ContainsKey($gid)) { continue }
    $seenLinkedIds[$gid] = $true
    if ($finalizeAuditorIds.ContainsKey($gid)) { continue }
    $cdir = Join-Path $brainRoot $gid
    if (-not (Test-Path -LiteralPath $cdir -PathType Container)) { continue }

    $created = $null
    try {
        $created = (Get-Item -LiteralPath $cdir -ErrorAction Stop).CreationTimeUtc
    } catch {
        $canaryWarnings.Add("Could not read creation time of candidate linked conversation $gid ($cdir); inspecting rather than skipping.")
    }
    if ($null -ne $parentCreated -and $null -ne $created -and $created -lt $parentCreated) { continue }

    $isFinalizeChild = $false
    $isIndependentUserChat = $false
    try {
        $ct = Join-Path $cdir ".system_generated\logs\transcript.jsonl"
        if (Test-Path -LiteralPath $ct) {
            $firstLine = Get-Content -LiteralPath $ct -TotalCount 1 -ErrorAction Stop
            if ($firstLine -match 'Transcript Fidelity & Omission Auditor|Cold-Reader, Reality & Asset Auditor|FINALIZE_INTERNAL_AUDITOR') {
                $isFinalizeChild = $true
            } elseif ($firstLine -match '"source"\s*:\s*"USER_EXPLICIT"' -and $firstLine -match '"type"\s*:\s*"USER_INPUT"') {
                $isIndependentUserChat = $true
            }
        }
    } catch { }
    if ($isFinalizeChild) { continue }
    if ($depth -eq 1 -and ($sideQuestionIds.ContainsKey($gid) -or $isIndependentUserChat) -and -not $launchedChildIds.ContainsKey($gid)) {
        $linkedPeers.Add([pscustomobject]@{ id = $gid; path = $cdir })
        continue
    }

    $linkedScanned++
    if ($linkedScanned -gt 60) {
        $canaryWarnings.Add("Linked-storage scan capped at 60 child conversations; deeper children could not be verified.")
        break
    }

    $listing = "not inspectable from sandbox (Stage 3 host checks it)"
    try {
        $cf = @(Get-ChildItem -LiteralPath $cdir -Recurse -File -Force -ErrorAction Stop |
            Where-Object { $_.FullName.Substring($cdir.Length).TrimStart('\', '/') -notmatch '^(?:\.system_generated|\.tempmediaStorage)(?:[/\\]|$)' })
        $listing = if ($cf.Count -eq 0) { "no user files" } else { "$($cf.Count) file(s): " + (($cf | Select-Object -First 10 | ForEach-Object { $_.FullName }) -join '; ') }
    } catch { }
    $linkedChildren.Add([pscustomobject]@{ id = $gid; depth = $depth; path = $cdir; listing = $listing })
    if ($depth -gt 1) { $linkedGrandchildCount++ }

    # Bounded depth-2 traversal matching audit_workflow.py
    if ($depth -lt 2) {
        $childT = Join-Path $cdir ".system_generated\logs\transcript_full.jsonl"
        if (-not (Test-Path -LiteralPath $childT -PathType Leaf)) {
            $childT = Join-Path $cdir ".system_generated\logs\transcript.jsonl"
        }
        if (Test-Path -LiteralPath $childT -PathType Leaf) {
            try {
                $fs = [System.IO.File]::OpenRead($childT)
                try {
                    $maxBytes = [Math]::Min($fs.Length, 5 * 1024 * 1024)
                    $buf = New-Object byte[] $maxBytes
                    $readN = $fs.Read($buf, 0, $maxBytes)
                    $childRaw = [System.Text.Encoding]::UTF8.GetString($buf, 0, $readN).ToLowerInvariant()
                } finally {
                    $fs.Dispose()
                }
                $gcSet = @{}
                foreach ($pat in $launchedPatterns) {
                    foreach ($m in [regex]::Matches($childRaw, $pat)) {
                        $gcid = $m.Groups[1].Value
                        if (-not $seenLinkedIds.ContainsKey($gcid)) { $gcSet[$gcid] = $true }
                    }
                }
                foreach ($gcid in ($gcSet.Keys | Sort-Object)) {
                    $linkedQueue.Enqueue([pscustomobject]@{ id = $gcid; depth = ($depth + 1) })
                }
            } catch { }
        }
    }
}
$tempMediaSet = @{}
$tempMediaDir = Join-Path $brainRoot "tempmediaStorage"
$tempDirReadable = $false
try {
    if (Test-Path -LiteralPath $tempMediaDir -PathType Container -ErrorAction Stop) {
        $tmFiles = @(Get-ChildItem -LiteralPath $tempMediaDir -Recurse -File -Force -ErrorAction Stop | Select-Object -First 2000)
        $tempDirReadable = $true
        foreach ($tmf in $tmFiles) {
            $tmRel = $tmf.FullName.Substring($tempMediaDir.Length).TrimStart('\', '/')
            $tmRelPosix = $tmRel -replace '\\', '/'
            if ($rawAll.Contains("tempmediaStorage/$tmRelPosix") -or
                $rawAll.Contains("tempmediaStorage\/$tmRelPosix") -or
                $rawAll.Contains("tempmediaStorage\\$($tmRel -replace '\\', '\\')") -or
                $rawAll.Contains("tempmediaStorage\$tmRel")) {
                $tempMediaSet[$tmRelPosix] = $true
            }
        }
    }
} catch { }
# Regex fallback when tempmediaStorage is unreadable in sandbox (or doesn't exist locally);
# when tempMediaDir IS readable, only keep regex hits that actually exist on disk to prevent synthetic prose noise.
foreach ($m in [regex]::Matches($rawAll, '(?<![.\w])tempmediaStorage(?:\\/|\\\\|/)(?![nrt](?:\s|$|["'',;\\]))([A-Za-z0-9._()\[\]\-\u0080-\uFFFF]{2,}\.[A-Za-z0-9]{1,8})')) {
    $candName = $m.Groups[1].Value
    if (-not $tempDirReadable) {
        $tempMediaSet[$candName] = $true
    } elseif (Test-Path -LiteralPath (Join-Path $tempMediaDir $candName) -PathType Leaf -ErrorAction SilentlyContinue) {
        $tempMediaSet[$candName] = $true
    }
}
$tempMediaRefs = @($tempMediaSet.Keys | Sort-Object -Unique)

# Scan ephemeral brain directory (excluding .system_generated/, .tempmediaStorage/, and _finalize_* temp files)
$brainArtifacts = New-Object System.Collections.Generic.List[object]
$brainUploads = New-Object System.Collections.Generic.List[object]
$brainScratch = New-Object System.Collections.Generic.List[object]

$brainScanErr = @()
$allBrainFiles = Get-ChildItem -LiteralPath $brainDirFull -Recurse -File -Force -ErrorAction SilentlyContinue -ErrorVariable brainScanErr
if ($brainScanErr.Count -gt 0) {
    $canaryWarnings.Add("Brain directory inventory encountered $($brainScanErr.Count) read/access error(s); ephemeral storage listing may be incomplete.")
}
foreach ($f in $allBrainFiles) {
    $rel = $f.FullName.Substring($brainDirFull.Length).TrimStart('\', '/')
    if ($rel -match '^(?:\.system_generated|\.tempmediaStorage)(?:[/\\]|$)' -or $f.Name -like "_finalize_*") { continue }
    $item = [pscustomobject]@{
        relative_path = $rel
        full_path = $f.FullName
        size_bytes = $f.Length
        last_write = $f.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")
    }
    if ($rel -match '^scratch(?:[/\\]|$)') {
        $brainScratch.Add($item)
    } elseif ($rel -match '^\.user_uploaded(?:[/\\]|$)') {
        $brainUploads.Add($item)
    } else {
        $brainArtifacts.Add($item)
    }
}

# Resolve Desktop cleanly (Shell API -> Windows User Shell Folders registry -> local Desktop -> OneDrive fallback).
# Note: [Environment]::GetFolderPath('Desktop') can return "" inside Windows terminal sandboxes, so preserve
# the local Desktop default unless OneDrive is explicitly configured or local Desktop does not exist.
$desktopDir = ""
try {
    $shellDesktop = [Environment]::GetFolderPath('Desktop')
    if (-not [string]::IsNullOrWhiteSpace($shellDesktop)) {
        $desktopDir = $shellDesktop
    }
} catch { }
if ([string]::IsNullOrWhiteSpace($desktopDir)) {
    try {
        $regDesktop = (Get-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders' -Name Desktop -ErrorAction Stop).Desktop
        if (-not [string]::IsNullOrWhiteSpace($regDesktop)) {
            $desktopDir = [Environment]::ExpandEnvironmentVariables($regDesktop)
        }
    } catch { }
}
if ([string]::IsNullOrWhiteSpace($desktopDir)) {
    $homeBase = if (-not [string]::IsNullOrWhiteSpace($env:USERPROFILE)) { $env:USERPROFILE } else { $HOME }
    $localDesktop = Join-Path $homeBase "Desktop"
    $desktopExists = $false
    try { $desktopExists = Test-Path -LiteralPath $localDesktop -PathType Container -ErrorAction Stop } catch { $desktopExists = $true }
    if ($desktopExists) {
        $desktopDir = $localDesktop
    } else {
        $oneDriveDesktop = Join-Path $homeBase "OneDrive\Desktop"
        $hasOneDrive = $false
        try { $hasOneDrive = Test-Path -LiteralPath $oneDriveDesktop -PathType Container -ErrorAction Stop } catch { }
        $desktopDir = if ($hasOneDrive) { $oneDriveDesktop } else { $localDesktop }
    }
}

$suggestedSaveDir = $desktopDir
$workspaceInfo = New-Object System.Collections.Generic.List[string]
$workspaceInputs = @($WorkspacePath -split ';' | ForEach-Object { $_.Trim() } | Where-Object { -not [string]::IsNullOrWhiteSpace($_) -and (Test-Path -LiteralPath $_) })

# Deterministic read_file scope audit: summarize outside-workspace or non-upload media reads
$finalizeSkillDir = [System.IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot)).TrimEnd('\', '/')
$ownUploadsDir = Join-Path $brainDirFull ".user_uploaded"
$ownTempCacheDir = Join-Path $brainDirFull ".tempmediaStorage"
$workspaceFullDirs = @($workspaceInputs | ForEach-Object { [System.IO.Path]::GetFullPath($_).TrimEnd('\', '/') })
$auditMediaExts = @(".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".heic", ".heif", ".pdf", ".mp4", ".webm", ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".flac")
$scopedReadMap = [ordered]@{}
foreach ($rf in $readFileCalls) {
    $rfRaw = $rf.path.Trim()
    $rfResolved = $rfRaw
    if (-not [System.IO.Path]::IsPathRooted($rfRaw)) {
        if ($workspaceFullDirs.Count -gt 0) {
            try { $rfResolved = [System.IO.Path]::GetFullPath((Join-Path $workspaceFullDirs[0] $rfRaw)) } catch { $rfResolved = $rfRaw }
        }
    } else {
        try { $rfResolved = [System.IO.Path]::GetFullPath($rfRaw) } catch { $rfResolved = $rfRaw }
    }
    if ((Test-PathInsideDir $rfResolved $finalizeSkillDir) -or (Test-PathInsideDir $rfResolved $ownTempCacheDir)) { continue }
    $inOwnBrain = Test-PathInsideDir $rfResolved $brainDirFull
    $inOwnUploads = Test-PathInsideDir $rfResolved $ownUploadsDir
    $inAnyWs = $false
    foreach ($wsDir in $workspaceFullDirs) {
        if (Test-PathInsideDir $rfResolved $wsDir) { $inAnyWs = $true; break }
    }
    $rfExt = try { ([System.IO.Path]::GetExtension($rfResolved)).ToLowerInvariant() } catch { "" }
    $isMedia = ($rfExt -in $auditMediaExts)
    $reasons = New-Object System.Collections.Generic.List[string]
    if ($workspaceFullDirs.Count -gt 0 -and -not $inAnyWs -and -not $inOwnBrain) { $reasons.Add("outside-workspace") }
    if ($isMedia -and -not $inOwnUploads) { $reasons.Add("non-upload-media") }
    if ($reasons.Count -gt 0) {
        $normKey = $rfResolved.ToLowerInvariant()
        if (-not $scopedReadMap.Contains($normKey)) {
            $scopedReadMap[$normKey] = [pscustomobject]@{ path = $rfResolved; reasons = ($reasons -join ", "); first_step = $rf.step_index; count = 1 }
        } else {
            $scopedReadMap[$normKey].count++
        }
    }
}
$scopedReadAudit = @($scopedReadMap.Values)

if ($workspaceInputs.Count -gt 0) {
    $gitExe = (Get-Command git -ErrorAction SilentlyContinue | Select-Object -First 1).Source
    if (-not $gitExe) {
        foreach ($cand in @("C:\Program Files\Git\cmd\git.exe", "C:\Program Files (x86)\Git\cmd\git.exe")) {
            if (Test-Path -LiteralPath $cand) { $gitExe = $cand; break }
        }
    }
    $wsIndex = 0
    foreach ($wsRaw in $workspaceInputs) {
        $wsIndex++
        $wsFull = [System.IO.Path]::GetFullPath($wsRaw).TrimEnd('\', '/')
        $wsLabel = if ($workspaceInputs.Count -gt 1) { "Workspace Path #$wsIndex" } else { "Workspace Path" }
        $workspaceInfo.Add("- **${wsLabel}:** ``$wsFull``")
        if ($wsIndex -eq 1) {
            $candidateDirs = @("docs\sessions", "docs", "sessions", "notes")
            $foundDir = $null
            foreach ($cand in $candidateDirs) {
                $fullCand = Join-Path $wsFull $cand
                if (Test-Path -LiteralPath $fullCand -PathType Container) {
                    $foundDir = $fullCand
                    break
                }
            }
            if ($foundDir) {
                $suggestedSaveDir = $foundDir
                $workspaceInfo.Add("- **Existing docs/notes folder found:** ``$foundDir``")
            } else {
                $suggestedSaveDir = $wsFull
                $workspaceInfo.Add("- **Existing docs/notes folder:** None (save cleanly at workspace root without creating new directories)")
            }
        }

        if ($gitExe) {
            try {
                $inGit = (& $gitExe -C $wsFull rev-parse --is-inside-work-tree 2>$null | Out-String).Trim()
                if ($LASTEXITCODE -eq 0 -and $inGit -eq "true") {
                    $branch = (& $gitExe -C $wsFull branch --show-current 2>$null | Out-String).Trim()
                    $gitStatus = @(& $gitExe -C $wsFull status --short --untracked-files=all 2>$null)
                    $workspaceInfo.Add("- **Git Branch:** ``$branch``")
                    if ($gitStatus.Count -gt 0) {
                        $workspaceInfo.Add("- **Git Status (dirty/untracked):**")
                        foreach ($gs in ($gitStatus | Select-Object -First 40)) {
                            $workspaceInfo.Add("  - ``$gs``")
                        }
                        if ($gitStatus.Count -gt 40) {
                            $workspaceInfo.Add("  - ... ($($gitStatus.Count - 40) more entries)")
                        }
                    } else {
                        $workspaceInfo.Add("- **Git Status:** Clean")
                    }
                } else {
                    $workspaceInfo.Add("- **Git Repository:** No")
                }
            } catch {
                $workspaceInfo.Add("- **Git Check:** Unavailable")
            }
        } else {
            $workspaceInfo.Add("- **Git Check:** git not found")
        }
    }
} else {
    $workspaceInfo.Add("- **Workspace Path:** None (non-workspace conversation)")
    $workspaceInfo.Add("- **Suggested Save Directory:** ``$desktopDir`` (directly onto Desktop, no subfolder)")
}

function Compact-Stage1UserTurn {
    param([string]$Text, [string]$UploadSlash, [string]$UploadBack)
    if ([string]::IsNullOrEmpty($Text)) { return "" }
    $t = $Text.Replace($UploadSlash, '.user_uploaded/').Replace($UploadBack, '.user_uploaded\')
    if ($t.Contains('[Attachments / Metadata]')) {
        $parts = [regex]::Split($t, '(?m)^\[Attachments / Metadata\]\r?\n?')
        $rebuilt = New-Object System.Collections.Generic.List[string]
        $rebuilt.Add($parts[0].TrimEnd())
        for ($pIdx = 1; $pIdx -lt $parts.Count; $pIdx++) {
            $imgCount = 0
            $kept = New-Object System.Collections.Generic.List[string]
            foreach ($ln in ($parts[$pIdx] -split "\r?\n")) {
                if ($ln -match '(?i)\.user_uploaded[/\\][^\r\n]+\.(?:png|jpe?g|webp|gif|bmp|heic|heif)\b') {
                    $imgCount++
                } elseif ($ln -match '(?i)^\s*(?:The user (?:has )?attached the following images|The user attached images|Attached images)[^\r\n]*:?\s*$') {
                    continue
                } elseif (-not [string]::IsNullOrWhiteSpace($ln)) {
                    $kept.Add($ln)
                }
            }
            if ($kept.Count -eq 0 -and $imgCount -gt 0) {
                $rebuilt.Add("[$imgCount image(s) attached]")
            } elseif ($kept.Count -gt 0) {
                $rebuilt.Add('[Attachments / Metadata]')
                if ($imgCount -gt 0) { $rebuilt.Add("[$imgCount image(s) attached]") }
                foreach ($k in $kept) { $rebuilt.Add($k) }
            }
        }
        $t = ($rebuilt -join "`n").Trim()
    }
    $t = [regex]::Replace($t, "(\r?\n[ \t]*){3,}", "`n`n")
    return (Truncate-Text $t 1000)
}

# Build Markdown extraction outputs (full for Stage 3 audit + compact index for Stage 1)
function Build-ExtractMarkdown {
    param([bool]$CompactReplies = $false)

    $sb = New-Object System.Text.StringBuilder
    if ($CompactReplies) {
        [void]$sb.AppendLine("# Stage 1 Compact Session Index (Full Assistant Replies in _finalize_extract.md)")
    } else {
        [void]$sb.AppendLine("# Extracted Session Record (Deterministic Pre-Finalization Index)")
    }
    [void]$sb.AppendLine("")
    [void]$sb.AppendLine("- **Brain Directory:** ``$brainDirFull``")
    [void]$sb.AppendLine("- **Transcript (compact):** ``$transcriptPath``")
    [void]$sb.AppendLine("- **Transcript (full):** ``$transcriptFullPath`` (exists: $hasFullTranscript)")
    [void]$sb.AppendLine("- **Transcript Snapshot:** $totalTranscriptLines lines (last step_index: $lastStepIndex, extracted_utc: $extractedAtUtc)")
    [void]$sb.AppendLine("- **Suggested Save Directory:** ``$suggestedSaveDir``")
    [void]$sb.AppendLine("- **Stats:** $totalSteps total steps | $($userTurns.Count) user turns | $($qaExchanges.Count) Q&A exchanges | $($assistantReplies.Count) assistant replies | $($writtenFiles.Count) file write/edit calls | $($commandsRun.Count) shell commands | $($webSearches.Count) web searches | $($systemEvents.Count) system events | $($problemSteps.Count) errors/non-zero/non-DONE steps | $($truncatedSteps.Count) truncated lines | $($canaryWarnings.Count) format canaries")
    [void]$sb.AppendLine("")

    if ($canaryWarnings.Count -gt 0) {
        [void]$sb.AppendLine("## 0. Format-Drift / Parser Canaries")
        foreach ($cw in $canaryWarnings) {
            [void]$sb.AppendLine("- **WARNING:** $cw")
        }
        [void]$sb.AppendLine("")
    }

    [void]$sb.AppendLine("## 1. Workspace & Save Target")
    foreach ($wi in $workspaceInfo) { [void]$sb.AppendLine($wi) }
    [void]$sb.AppendLine("")

    [void]$sb.AppendLine("## 2. Ephemeral Files Inside Conversation Brain Directory")
    [void]$sb.AppendLine("*(Base directory: ``$brainDirFull``. Anything valuable here is at risk if the conversation is deleted unless copied/saved outside it. Internal ``.system_generated`` and ``.tempmediaStorage`` read-caches are excluded.)*")
    if ($brainArtifacts.Count -eq 0 -and $brainUploads.Count -eq 0 -and $brainScratch.Count -eq 0) {
        [void]$sb.AppendLine('- None (no user artifacts, uploads, or scratch files found).')
    } else {
        if ($brainArtifacts.Count -gt 0) {
            [void]$sb.AppendLine("### Artifacts / Top-Level Brain Files ($($brainArtifacts.Count))")
            foreach ($a in $brainArtifacts) {
                [void]$sb.AppendLine("- ``$($a.relative_path)`` ($($a.size_bytes) B, $($a.last_write))")
            }
        }
        if ($brainUploads.Count -gt 0) {
            [void]$sb.AppendLine("### User-Uploaded Attachments (``.user_uploaded`` — $($brainUploads.Count) file(s))")
            if ($CompactReplies -and $brainUploads.Count -gt 12) {
                $imgExts = @(".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".heic", ".heif")
                $nonImgUploads = @($brainUploads | Where-Object { ([System.IO.Path]::GetExtension($_.relative_path).ToLowerInvariant()) -notin $imgExts })
                $imgUploads = @($brainUploads | Where-Object { ([System.IO.Path]::GetExtension($_.relative_path).ToLowerInvariant()) -in $imgExts })
                foreach ($up in $nonImgUploads) {
                    [void]$sb.AppendLine("- ``$($up.relative_path)`` ($($up.size_bytes) B, $($up.last_write))")
                }
                if ($imgUploads.Count -gt 0) {
                    $imgBytes = ($imgUploads | Measure-Object -Property size_bytes -Sum).Sum
                    [void]$sb.AppendLine("- **Uploaded images/screenshots:** $($imgUploads.Count) file(s) ($imgBytes B total in ``.user_uploaded\`` — full filenames in ``_finalize_extract.md``)")
                }
            } else {
                foreach ($up in $brainUploads) {
                    [void]$sb.AppendLine("- ``$($up.relative_path)`` ($($up.size_bytes) B, $($up.last_write))")
                }
            }
        }
        if ($brainScratch.Count -gt 0) {
            [void]$sb.AppendLine("### Scratch Files (``scratch`` — $($brainScratch.Count) file(s))")
            foreach ($s in $brainScratch) {
                [void]$sb.AppendLine("- ``$($s.relative_path)`` ($($s.size_bytes) B, $($s.last_write))")
            }
        }
    }
    [void]$sb.AppendLine("")

    [void]$sb.AppendLine("### Linked Storage (subagent children, peer side-question chats & temp media)")
    if ($linkedChildren.Count -eq 0 -and $linkedPeers.Count -eq 0 -and $tempMediaRefs.Count -eq 0) {
        [void]$sb.AppendLine("- None detected.")
    } else {
        foreach ($lc in $linkedChildren) {
            $lcRole = if ($lc.depth -gt 1) { "Subagent/workflow grandchild" } else { "Subagent/workflow child" }
            [void]$sb.AppendLine("- $lcRole ``$($lc.id)`` (``$($lc.path)``): $($lc.listing)")
        }
        foreach ($lp in $linkedPeers) {
            [void]$sb.AppendLine("- Referenced peer ``@[Side question]`` chat ``$($lp.id)`` (separate conversation, not a subagent child of this chat)")
        }
        foreach ($tm in $tempMediaRefs) {
            [void]$sb.AppendLine("- Uploaded/temp media referenced: ``$(Join-Path (Join-Path $brainRoot 'tempmediaStorage') $tm)``")
        }
    }
    [void]$sb.AppendLine("")

    [void]$sb.AppendLine('### Read Scope Audit (outside-workspace & non-upload media `read_file` calls)')
    if ($scopedReadAudit.Count -eq 0) {
        [void]$sb.AppendLine("- None")
    } else {
        foreach ($sr in ($scopedReadAudit | Select-Object -First 30)) {
            $cntNote = if ($sr.count -gt 1) { ", $($sr.count) reads, first step $($sr.first_step)" } else { ", step $($sr.first_step)" }
            [void]$sb.AppendLine("- ``$($sr.path)`` ($($sr.reasons)$cntNote)")
        }
        if ($scopedReadAudit.Count -gt 30) {
            [void]$sb.AppendLine("- ... ($($scopedReadAudit.Count - 30) more)")
        }
    }
    [void]$sb.AppendLine("")

    [void]$sb.AppendLine("## 3. All User Turns (Complete Chronological Index)")
    $ownBrainUploadSlash = ($brainDirFull -replace '\\', '/') + '/.user_uploaded/'
    $ownBrainUploadBack = $brainDirFull + '\.user_uploaded\'
    foreach ($u in $userTurns) {
        $tNote = if ($u.truncated) { " **[TRUNCATED in compact transcript — check line $($u.line) of transcript_full.jsonl]**" } else { "" }
        [void]$sb.AppendLine("### Step $($u.step_index) (line $($u.line), $($u.created_at))$tNote")
        if ($CompactReplies) {
            [void]$sb.AppendLine((Compact-Stage1UserTurn $u.text $ownBrainUploadSlash $ownBrainUploadBack))
        } else {
            [void]$sb.AppendLine($u.text)
        }
        [void]$sb.AppendLine("")
    }

    if ($qaExchanges.Count -gt 0) {
        [void]$sb.AppendLine('## 4. Interactive Q&A Exchanges (`ask_question`)')
        foreach ($qa in $qaExchanges) {
            $tNote = if ($qa.truncated) { " **[TRUNCATED — check line $($qa.line) of transcript_full.jsonl]**" } else { "" }
            [void]$sb.AppendLine("### Q Step $($qa.question_step) -> A Step $($qa.answer_step) (line $($qa.line))$tNote")
            if ($null -ne $qa.questions_raw) {
                try {
                    $qParsed = if ($qa.questions_raw -is [string]) {
                        if (-not [string]::IsNullOrWhiteSpace($qa.questions_raw)) { $qa.questions_raw | ConvertFrom-Json -Depth 10 } else { $null }
                    } else {
                        $qa.questions_raw
                    }
                    if ($null -ne $qParsed) {
                        $qIdx = 1
                        [void]$sb.AppendLine("**Questions Asked:**")
                        foreach ($qObj in @($qParsed)) {
                            [void]$sb.AppendLine("- **Q${qIdx}:** $($qObj.question)")
                            $qIdx++
                        }
                    }
                } catch {
                    # Fallback if questions_raw was malformed
                }
            }
            [void]$sb.AppendLine("**User Answers:**")
            [void]$sb.AppendLine($qa.answers)
            [void]$sb.AppendLine("")
        }
    }

    if ($CompactReplies) {
        [void]$sb.AppendLine("## 5. Assistant Replies (Compact Previews — Full Excerpts in _finalize_extract.md)")
    } else {
        [void]$sb.AppendLine("## 5. Assistant Replies (Chronological Excerpts)")
    }
    foreach ($r in $assistantReplies) {
        $tNote = if ($r.truncated) { " **[TRUNCATED — check line $($r.line) of transcript_full.jsonl]**" } else { "" }
        [void]$sb.AppendLine("### Step $($r.step_index) (line $($r.line), $($r.created_at), model: $($r.model))$tNote")
        if ($CompactReplies) {
            [void]$sb.AppendLine($r.compact_text)
        } else {
            [void]$sb.AppendLine($r.text)
        }
        [void]$sb.AppendLine("")
    }

    [void]$sb.AppendLine("## 6. Files Written or Edited During Session")
    if ($writtenFiles.Count -eq 0) {
        [void]$sb.AppendLine("- None")
    } else {
        foreach ($wf in $writtenFiles) {
            $existsNow = "False"
            if (-not [string]::IsNullOrWhiteSpace($wf.path)) {
                try {
                    $existsNow = if (Test-Path -LiteralPath $wf.path -ErrorAction Stop) { "True" } else { "False" }
                } catch {
                    $existsNow = "unreadable_in_sandbox (checked by Stage 3 host)"
                }
            }
            $inBrain = Test-PathInsideDir $wf.path $brainDirFull
            $locTag = if ($inBrain) { "EPHEMERAL_BRAIN" } else { "DURABLE_DISK" }
            [void]$sb.AppendLine("- Step $($wf.step_index) ($($wf.tool), $($wf.outcome)): ``$($wf.path)`` [exists: $existsNow, location: $locTag]")
        }
    }
    [void]$sb.AppendLine("")

    [void]$sb.AppendLine("## 7. Commands Executed During Session")
    if ($commandsRun.Count -eq 0) {
        [void]$sb.AppendLine("- None")
    } else {
        foreach ($c in $commandsRun) {
            $isNonZeroOrFail = ($null -ne $c.exit_code -and $c.exit_code -ne 0) -or ($c.exit_info -match 'FAILED|status:')
            $cmdDisp = if ($CompactReplies) { Truncate-Text $c.command 180 } else { $c.command }
            [void]$sb.AppendLine("- Step $($c.step_index) ($($c.exit_info)): **$($c.summary)** — ``$cmdDisp``")
            if (-not [string]::IsNullOrWhiteSpace($c.output_snippet) -and (-not $CompactReplies -or $isNonZeroOrFail)) {
                [void]$sb.AppendLine("  - Output tail: ``$($c.output_snippet)``")
            }
        }
    }
    [void]$sb.AppendLine("")

    if ($webSearches.Count -gt 0 -or $subagentsAndWorkflows.Count -gt 0 -or $systemEvents.Count -gt 0 -or $otherToolEvents.Count -gt 0) {
        [void]$sb.AppendLine("## 8. Web Searches, Subagents, Workflows & System Events")
        foreach ($ws in $webSearches) {
            $domNote = if (-not [string]::IsNullOrWhiteSpace($ws.domain)) { " (domain: $($ws.domain))" } else { "" }
            [void]$sb.AppendLine("- Step $($ws.step_index) (search_web): ``$($ws.query)``$domNote")
            if (-not [string]::IsNullOrWhiteSpace($ws.result_preview)) {
                [void]$sb.AppendLine("  - Result preview: ``$($ws.result_preview)``")
            }
        }
        foreach ($sw in $subagentsAndWorkflows) {
            [void]$sb.AppendLine("- Step $($sw.step_index) ($($sw.tool), $($sw.outcome)): $($sw.detail)")
            if (-not [string]::IsNullOrWhiteSpace($sw.result_preview)) {
                [void]$sb.AppendLine("  - Result preview: ``$($sw.result_preview)``")
            }
        }
        foreach ($ot in $otherToolEvents) {
            $argsPart = if (-not [string]::IsNullOrWhiteSpace($ot.args_preview)) { " args: ``$($ot.args_preview)``" } else { "" }
            [void]$sb.AppendLine("- Step $($ot.step_index) ($($ot.tool), $($ot.outcome)):$argsPart -> ``$($ot.preview)``")
        }
        foreach ($se in $systemEvents) {
            $failTag = if ($se.is_failure) { " **[FAILURE/ERROR SIGNAL]**" } else { "" }
            [void]$sb.AppendLine("- Step $($se.step_index) (SYSTEM_MESSAGE, line $($se.line))${failTag}: ``$($se.preview)``")
        }
        [void]$sb.AppendLine("")
    }

    [void]$sb.AppendLine("## 9. Errors, Non-Zero Commands & Non-DONE Steps")
    if ($problemSteps.Count -eq 0) {
        [void]$sb.AppendLine("- None")
    } else {
        foreach ($p in $problemSteps) {
            [void]$sb.AppendLine("- Step $($p.step_index) (line $($p.line), $($p.type), status: **$($p.status)**): $($p.detail)")
        }
    }
    [void]$sb.AppendLine("")

    [void]$sb.AppendLine('## 10. Truncated Lines Pointer (for `transcript_full.jsonl` Spot-Checks)')
    if ($truncatedSteps.Count -eq 0) {
        [void]$sb.AppendLine("- None")
    } else {
        foreach ($tr in $truncatedSteps) {
            [void]$sb.AppendLine("- Line $($tr.line) (step $($tr.step_index), $($tr.type)): truncated ``$($tr.fields)``")
        }
    }

    $outStr = $sb.ToString()
    if ($CompactReplies) {
        $outStr = [regex]::Replace($outStr, "(\r?\n[ \t]*){3,}", "`n`n")
    }
    return $outStr
}

$fullText = Build-ExtractMarkdown -CompactReplies $false
$stage1Text = Build-ExtractMarkdown -CompactReplies $true

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($OutPath, $fullText, $utf8NoBom)
[System.IO.File]::WriteAllText($Stage1OutPath, $stage1Text, $utf8NoBom)

$summaryObj = [pscustomobject]@{
    outPath = $OutPath
    stage1IndexPath = $Stage1OutPath
    fullExtractBytes = $utf8NoBom.GetByteCount($fullText)
    stage1IndexBytes = $utf8NoBom.GetByteCount($stage1Text)
    transcriptPath = $transcriptPath
    transcriptFullPath = $transcriptFullPath
    suggestedSaveDir = $suggestedSaveDir
    transcriptLines = $totalTranscriptLines
    lastStepIndex = $lastStepIndex
    extractedAtUtc = $extractedAtUtc
    totalSteps = $totalSteps
    userTurns = $userTurns.Count
    qaExchanges = $qaExchanges.Count
    assistantReplies = $assistantReplies.Count
    writtenFiles = $writtenFiles.Count
    commandsRun = $commandsRun.Count
    webSearches = $webSearches.Count
    systemEvents = $systemEvents.Count
    problemSteps = $problemSteps.Count
    truncatedLines = $truncatedSteps.Count
    brainArtifactsCount = $brainArtifacts.Count
    brainUploadsCount = $brainUploads.Count
    brainScratchCount = $brainScratch.Count
    linkedChildConversations = $linkedChildren.Count
    linkedGrandchildConversations = $linkedGrandchildCount
    linkedPeerSideQuestions = $linkedPeers.Count
    tempMediaReferences = $tempMediaRefs.Count
    scopedReadAuditCount = $scopedReadAudit.Count
    formatCanaryCount = $canaryWarnings.Count
    formatCanaryWarnings = @($canaryWarnings)
}

ConvertTo-Json -InputObject $summaryObj -Depth 4
