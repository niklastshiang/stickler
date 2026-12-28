# Screenshots of the Windows app for the owner's comparison with the design canvas (SPEC.md,
# module `win-shell`, scope 4): the built app is started against this checkout with its data in
# a folder of its own, its window is captured with PrintWindow, and buttons are pressed through
# UI Automation (the accessibility interface, as a screen reader would). Light and dark follow
# the user's app theme, which this script sets for its run and puts back.
#
#   powershell -File scripts/win_screens.ps1 -App <path to Stickler.exe> -Out <folder>
#
# The sheet music (module `win-sheet`, W6) comes from the stand-in models of
# scripts/bridge_stand_ins.py: a recent song is opened through UI Automation, the window is
# captured once the pages are there, and the PDF is saved through Export's menu into -Out
# (checked by scripts/check_pdf.py): the app's save dialog answers from STICKLER_SAVE_AS, as
# Windows' own dialog cannot be driven by a script (owner, 2026-11-26). W12, a sheet without
# notes, is the same song from a stand-in that hears no drums. W14 to W18 (module `piano-app`)
# are its piano: the consent, the steps, the drums meanwhile, the notice, the sheet, the empty pages.
# W19 (module `whats-new`) is What's New: its window over the empty page, the box saved at once, and
# the notice of a song handed over at launch.
param(
    [Parameter(Mandatory = $true)][string]$App,
    [Parameter(Mandatory = $true)][string]$Out,
    # on the owner's PC: "light" alone, so the desktop's theme is not switched under them
    [string[]]$Looks = @("light", "dark"),
    # the consent's "Not Now" in Windows' display language ("Nicht jetzt" in German)
    [string]$NotNow = "Not Now",
    # the words of Export's PDF entry and the save dialog's button, in Windows' display language
    # (its ellipsis written as a code: Windows PowerShell reads a file without a BOM in the ANSI code page)
    [string]$PdfEntry = "Sheet Music (PDF)" + [char]0x2026,
    [string]$Export = "Export",
    # the title of an empty sheet's page (W12) in Windows' display language
    [string]$NoDrums = "No Drums Found",
    # the words of the piano's screens in Windows' display language
    [string]$Drums = "Drums",
    [string]$Piano = "Piano",
    [string]$Show = "Show",
    [string]$WritePiano = "Write the Piano",
    [string]$NoPiano = "No Piano Found",
    # the words of What's New's window in Windows' display language (the core's: "Continue", the box)
    [string]$Continue = "Continue",
    [string]$NewsBox = "Show what" + [char]0x2019 + "s new after an update",
    # leave out the sheet's screens (they set up the stand-in models first)
    [switch]$NoSheet,
    # only the sheet's screens (on a PC whose models are there, no consent comes)
    [switch]$SheetOnly,
    # only the piano's screens
    [switch]$PianoOnly
)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing, UIAutomationClient, UIAutomationTypes
Add-Type @"
using System; using System.Runtime.InteropServices;
public static class Screens {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
}
"@
New-Item -ItemType Directory -Force $Out | Out-Null
$dataHome = Join-Path ([IO.Path]::GetTempPath()) ("stickler-screens-" + [Guid]::NewGuid().ToString("N"))
$env:XDG_DATA_HOME = "$dataHome\data"; $env:XDG_CACHE_HOME = "$dataHome\cache"; $env:XDG_CONFIG_HOME = "$dataHome\config"
$env:STICKLER_RESULTS_CACHE = "$dataHome\results"

function Save-Window($process, $name) {
    $process.Refresh()
    $h = $process.MainWindowHandle
    if ([Screens]::IsIconic($h)) { [Screens]::ShowWindow($h, 9) | Out-Null; Start-Sleep -Milliseconds 800 }
    $r = New-Object Screens+RECT
    [Screens]::GetWindowRect($h, [ref]$r) | Out-Null
    $bitmap = New-Object System.Drawing.Bitmap ($r.R - $r.L), ($r.B - $r.T)
    $g = [System.Drawing.Graphics]::FromImage($bitmap)
    $dc = $g.GetHdc()
    [Screens]::PrintWindow($h, $dc, 2) | Out-Null  # 2: the window's full content, DirectComposition included
    $g.ReleaseHdc($dc); $g.Dispose()
    $bitmap.Save((Join-Path $Out "$name.png"), [System.Drawing.Imaging.ImageFormat]::Png)
    $bitmap.Dispose()
    "saved $name.png"
}

function Invoke-Button($process, $name) {
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $mine = New-Object System.Windows.Automation.PropertyCondition ([System.Windows.Automation.AutomationElement]::ProcessIdProperty), $process.Id
    $window = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $mine)
    $named = New-Object System.Windows.Automation.PropertyCondition ([System.Windows.Automation.AutomationElement]::NameProperty), $name
    $button = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $named)
    if (-not $button) { throw "no button '$name'" }
    $button.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
}

# the first element named $name in the process's windows (a menu's flyout or the save dialog
# is a window of its own), waiting up to $seconds for it
function Find-Named($process, $name, $seconds = 20) {
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $mine = New-Object System.Windows.Automation.PropertyCondition ([System.Windows.Automation.AutomationElement]::ProcessIdProperty), $process.Id
    $named = New-Object System.Windows.Automation.PropertyCondition ([System.Windows.Automation.AutomationElement]::NameProperty), $name
    $until = (Get-Date).AddSeconds($seconds)
    do {
        foreach ($window in $root.FindAll([System.Windows.Automation.TreeScope]::Children, $mine)) {
            $found = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $named)
            if ($found) { return $found }
        }
        Start-Sleep -Milliseconds 500
    } while ((Get-Date) -lt $until)
    throw "nothing named '$name'"
}

# the control with the name it has in the XAML (x:Name), whatever its words are
function Find-Id($process, $id) {
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $mine = New-Object System.Windows.Automation.PropertyCondition ([System.Windows.Automation.AutomationElement]::ProcessIdProperty), $process.Id
    $called = New-Object System.Windows.Automation.PropertyCondition ([System.Windows.Automation.AutomationElement]::AutomationIdProperty), $id
    foreach ($window in $root.FindAll([System.Windows.Automation.TreeScope]::Children, $mine)) {
        $found = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $called)
        if ($found) { return $found }
    }
    throw "no control '$id'"
}

# presses $element, or the nearest element around it that can be pressed (a recent song's
# button holds its title as text), once it is enabled (up to $seconds: the core may still start)
function Invoke-Element($element, $seconds = 60) {
    $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
    $until = (Get-Date).AddSeconds($seconds)
    while ($element) {
        while (-not $element.Current.IsEnabled -and (Get-Date) -lt $until) { Start-Sleep -Milliseconds 500 }
        $pattern = $null
        if ($element.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pattern)) { $pattern.Invoke(); return }
        if ($element.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern, [ref]$pattern)) { $pattern.Expand(); return }
        if ($element.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$pattern)) { $pattern.Toggle(); return }
        $element = $walker.GetParent($element)
    }
    throw "nothing to press"
}

# every name the process's windows show now (a window's title, a note's words)
function Get-Names($process) {
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $mine = New-Object System.Windows.Automation.PropertyCondition ([System.Windows.Automation.AutomationElement]::ProcessIdProperty), $process.Id
    $names = @{}
    foreach ($window in $root.FindAll([System.Windows.Automation.TreeScope]::Children, $mine)) {
        $names["window: " + $window.Current.Name] = 1
        foreach ($element in $window.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)) {
            if ($element.Current.Name) { $names[$element.Current.Name] = 1 }
        }
    }
    $names
}

# Export's menu opened (again once if it was slow to come): its PDF entry
function Open-PdfEntry($process) {
    foreach ($try in 1, 2) {
        Invoke-Element (Find-Named $process $Export)
        try { return Find-Named $process $PdfEntry 10 } catch { if ($try -eq 2) { throw } }
    }
}

# waits until a text on the screen has the tempo $beats (the line under the song's title)
function Wait-Tempo($process, $beats) {
    $until = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $until) {
        # the sheet is being drawn anew: a text can go between being found and being read
        try { if ((Get-Names $process).Keys -match "= $beats(\D|$)") { "the sheet is at a tempo of $beats"; return } }
        catch [System.Windows.Automation.ElementNotAvailableException] { "a text went while it was read" }
        Start-Sleep -Milliseconds 500
    }
    throw "the sheet is not at a tempo of $beats"
}

# the stand-in models and their song, set up once (uv, offline)
function Get-StandIns {
    $folder = Join-Path ([IO.Path]::GetTempPath()) ("stickler-screens-models-" + [Guid]::NewGuid().ToString("N"))
    $line = & uv run python scripts/bridge_stand_ins.py $folder | Select-Object -Last 1
    $line | ConvertFrom-Json
}

# data of its own for the app, with the stand-ins' song as its one recent song
function New-Home($standIns) {
    Remove-Item -Recurse -Force $dataHome -ErrorAction SilentlyContinue
    $recent = "$dataHome\data\stickler"
    New-Item -ItemType Directory -Force $recent | Out-Null
    $today = (Get-Date).ToString("yyyy-MM-dd")
    $entry = @(@{ path = $standIns.song; title = "Groove"; artist = ""; opened = $today })
    [IO.File]::WriteAllText("$recent\recent.json", (ConvertTo-Json -InputObject $entry))  # UTF-8 without a BOM
}

# W6: a recent song opened, its sheet captured; in light also the View menu and the PDF
function Save-Sheet($look, $standIns) {
    New-Home $standIns
    # STICKLER_ADAPTERS: the app's core takes the stand-ins as they are (no consent, no download)
    $env:STICKLER_ADAPTERS = $standIns.models
    $pdf = Join-Path $Out "W6-sheet.pdf"
    if ($look -eq "light") { $env:STICKLER_SAVE_AS = $pdf }
    $process = Start-Process -FilePath $App -PassThru
    try {
        Invoke-Element (Find-Named $process "Groove" 60)
        # a result enables Export; then the engraving and WebView2's first start
        $exportButton = Find-Named $process $Export 60
        $until = (Get-Date).AddSeconds(180)
        while (-not $exportButton.Current.IsEnabled -and (Get-Date) -lt $until) { Start-Sleep -Seconds 1 }
        if (-not $exportButton.Current.IsEnabled) { Save-Window $process "W6-sheet-$look-no-result"; throw "no result" }
        Start-Sleep -Seconds 10
        Save-Window $process "W6-sheet-$look"
        if ($look -eq "light") {
            Invoke-Element (Open-PdfEntry $process)
            $before = Get-Names $process
            $until = (Get-Date).AddSeconds(90)  # WebView2's second view starts, prints, the file moves
            while (-not (Test-Path $pdf) -and (Get-Date) -lt $until) {
                Start-Sleep -Seconds 1
                $now = Get-Names $process
                foreach ($name in $now.Keys) {
                    if (-not $before.ContainsKey($name)) { "after saving: $name"; $before[$name] = 1 }
                }
            }
            Start-Sleep -Seconds 2
            Save-Window $process "W7-pdf-saved-$look"  # the note after saving, or why it failed
            "saved W6-sheet.pdf: $(Test-Path $pdf)"
        }
        # W11: the corrections pane opened by its button; the sheet is engraved again beside it
        Invoke-Element (Find-Named $process "Corrections")
        Start-Sleep -Seconds 8
        Save-Window $process "W11-corrections-$look"
        # W10: playing. A runner without a sound device shows the notice instead; the log says which
        $before = Get-Names $process
        try { $play = Find-Named $process "Play" }
        catch { "names now: " + (((Get-Names $process).Keys | Sort-Object) -join " | "); throw }
        Invoke-Element $play
        Start-Sleep -Seconds 3
        $now = Get-Names $process
        foreach ($name in $now.Keys) {
            if (-not $before.ContainsKey($name)) { "after Play: $name" }
        }
        "playing: $($now.ContainsKey('Pause'))"
        Save-Window $process "W10-playing-$look"
    }
    catch {
        Save-Window $process "W6-sheet-$look-failed"
        throw
    }
    finally {
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
        Remove-Item Env:STICKLER_ADAPTERS, Env:STICKLER_SAVE_AS -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
    }
}

# W12: the same song from a stand-in that hears no drums (STICKLER_TEST_NO_HITS): the page
# that says why stands in place of the sheet, and Export keeps only the drum track
function Save-EmptySheet($look, $standIns) {
    New-Home $standIns
    $env:STICKLER_ADAPTERS = $standIns.models
    $env:STICKLER_TEST_NO_HITS = "1"
    $process = Start-Process -FilePath $App -PassThru
    try {
        Invoke-Element (Find-Named $process "Groove" 60)
        # the result enables Export (its drum track); the page's title says why
        $exportButton = Find-Named $process $Export 60
        $until = (Get-Date).AddSeconds(180)
        while (-not $exportButton.Current.IsEnabled -and (Get-Date) -lt $until) { Start-Sleep -Seconds 1 }
        if (-not $exportButton.Current.IsEnabled) { Save-Window $process "W12-empty-sheet-$look-no-result"; throw "no result" }
        Find-Named $process $NoDrums 30 | Out-Null
        Start-Sleep -Seconds 3
        Save-Window $process "W12-empty-sheet-$look"
        if ($look -eq "light") {
            # Export's menu: the PDF entry is there but off
            $entry = Open-PdfEntry $process
            "empty sheet's PDF entry enabled: $($entry.Current.IsEnabled)"
            if ($entry.Current.IsEnabled) { throw "the PDF of an empty sheet is offered" }
        }
    }
    catch {
        Save-Window $process "W12-empty-sheet-$look-failed"
        throw
    }
    finally {
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
        Remove-Item Env:STICKLER_ADAPTERS, Env:STICKLER_TEST_NO_HITS -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
    }
}

# the stand-ins' song opened, until Export says that its drums are there
function Open-Groove($process) {
    Invoke-Element (Find-Named $process "Groove" 60)
    $exportButton = Find-Named $process $Export 60
    $until = (Get-Date).AddSeconds(180)
    while (-not $exportButton.Current.IsEnabled -and (Get-Date) -lt $until) { Start-Sleep -Seconds 1 }
    if (-not $exportButton.Current.IsEnabled) { throw "no result" }
    Start-Sleep -Seconds 3
}

# one start of the app on the stand-ins with $variables set, driven by $steps
function Use-App($name, $standIns, $variables, $steps) {
    New-Home $standIns
    $env:STICKLER_ADAPTERS = $standIns.models
    foreach ($key in $variables.Keys) { Set-Item "Env:$key" $variables[$key] }
    $process = Start-Process -FilePath $App -PassThru
    try {
        Open-Groove $process
        & $steps $process
    }
    catch {
        "names now: " + (((Get-Names $process).Keys | Sort-Object) -join " | ")
        Save-Window $process "$name-failed"
        throw
    }
    finally {
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
        Remove-Item Env:STICKLER_ADAPTERS -ErrorAction SilentlyContinue
        foreach ($key in $variables.Keys) { Remove-Item "Env:$key" -ErrorAction SilentlyContinue }
        Start-Sleep -Seconds 2
    }
}

# W14 to W18: the song's piano
function Save-Piano($look, $standIns) {
    # W15: without the environments of the piano's two models the switch asks for them
    $environments = "separators\roformer_piano", "transcribers\transkun" | ForEach-Object { Join-Path $standIns.models "$_\.venv" }
    foreach ($folder in $environments) { Rename-Item $folder "venv-away" }
    try {
        Use-App "W15-piano-consent-$look" $standIns @{} {
            param($process)
            Invoke-Element (Find-Named $process $Piano)
            Find-Named $process $NotNow 30 | Out-Null
            Start-Sleep -Seconds 2
            Save-Window $process "W15-piano-consent-$look"
        }
    }
    finally {
        foreach ($folder in $environments) { Rename-Item (Join-Path (Split-Path $folder) "venv-away") ".venv" }
    }
    # W16, W17 and W14: the steps, the drums meanwhile, the notice, the sheet
    Use-App "W16-piano-$look" $standIns @{ STICKLER_TEST_HOLD_PIANO = "40" } {
        param($process)
        Invoke-Element (Find-Named $process $Piano)
        Start-Sleep -Seconds 6
        Save-Window $process "W16-piano-writing-$look"
        Invoke-Element (Find-Named $process $Drums)
        Start-Sleep -Seconds 4
        Save-Window $process "W17-drums-meanwhile-$look"
        $show = Find-Named $process $Show 120
        Start-Sleep -Seconds 2  # found before it is drawn
        Save-Window $process "W17-piano-ready-$look"
        Invoke-Element $show
        Start-Sleep -Seconds 8
        Save-Window $process "W14-piano-sheet-$look"
    }
    # W18: no drums, then no piano either
    Use-App "W18-none-$look" $standIns @{ STICKLER_TEST_NO_HITS = "1"; STICKLER_TEST_NO_PIANO = "1" } {
        param($process)
        $write = Find-Named $process $WritePiano
        Save-Window $process "W18-no-drums-$look"
        Invoke-Element $write
        Find-Named $process $NoPiano 120 | Out-Null
        Start-Sleep -Seconds 3
        Save-Window $process "W18-no-piano-$look"
    }
}

# W19: What's New, at the first start after an update (the models agreed to, news_seen below the release)
function Save-News($look, $standIns) {
    foreach ($form in "window", "notice") {
        New-Home $standIns
        $config = "$dataHome\config\stickler"
        New-Item -ItemType Directory -Force $config | Out-Null
        [IO.File]::WriteAllText("$config\settings.json", '{"setup_agreed": true, "news_seen": 1}')  # UTF-8 without a BOM
        $env:STICKLER_ADAPTERS = $standIns.models
        # the notice form: a song handed over at launch, so the window waits for its result
        $given = if ($form -eq "notice") { @("`"$($standIns.song)`"") } else { $null }
        $process = if ($given) { Start-Process -FilePath $App -ArgumentList $given -PassThru } else { Start-Process -FilePath $App -PassThru }
        try {
            if ($form -eq "window") {
                $closer = Find-Named $process $Continue 120
                Start-Sleep -Seconds 2
                Save-Window $process "W19-news-window-$look"
                # the box is saved at once: unticked, the settings say so before the window is closed
                Invoke-Element (Find-Named $process $NewsBox)
                Start-Sleep -Seconds 2
                $saved = Get-Content -Raw "$config\settings.json" | ConvertFrom-Json
                "whats_new after unticking: $($saved.whats_new)"
                if ($saved.whats_new -ne $false) { throw "the box was not saved" }
                if ($look -eq "light") { Save-Window $process "W19-news-unticked-$look" }
                Invoke-Element $closer
                Start-Sleep -Seconds 2
                if ((Get-Names $process).ContainsKey($Continue)) { throw "Continue did not close the window" }
            }
            else {
                $show = Find-Named $process $Show 180
                Start-Sleep -Seconds 1
                if ((Get-Names $process).ContainsKey($Continue)) { throw "the window opened over the song" }
                Save-Window $process "W19-news-notice-$look"
                Invoke-Element $show
                Find-Named $process $Continue 20 | Out-Null
                Start-Sleep -Seconds 2
                Save-Window $process "W19-news-from-notice-$look"
            }
        }
        catch {
            "names now: " + (((Get-Names $process).Keys | Sort-Object) -join " | ")
            Save-Window $process "W19-news-$form-$look-failed"
            throw
        }
        finally {
            Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
            Remove-Item Env:STICKLER_ADAPTERS -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 2
        }
    }
}

# The whole way through the app (SPEC.md, module `journey`; Linux: tests/gtk/test_journey.py): a
# song opened, corrected and saved as a PDF, the app closed as a user closes it and started again
# on the same data, the correction still there and taken back
function Test-Journey($standIns) {
    New-Home $standIns
    $env:STICKLER_ADAPTERS = $standIns.models
    $env:STICKLER_SAVE_AS = $pdf = Join-Path $Out "journey.pdf"
    $process = Start-Process -FilePath $App -PassThru
    try {
        Open-Groove $process
        Wait-Tempo $process 120
        Invoke-Element (Find-Named $process "Corrections")
        Start-Sleep -Seconds 2
        Invoke-Element (Find-Id $process "HalfButton")
        Wait-Tempo $process 60
        Start-Sleep -Seconds 3  # the page is drawn anew
        Invoke-Element (Open-PdfEntry $process)
        $until = (Get-Date).AddSeconds(90)
        while (-not (Test-Path $pdf)) {
            if ((Get-Date) -gt $until) { throw "no PDF" }
            Start-Sleep -Seconds 1
        }
        Start-Sleep -Seconds 2
        Save-Window $process "journey-corrected"
        if (-not $process.CloseMainWindow()) { throw "the window does not close" }
        if (-not $process.WaitForExit(20000)) { throw "the app did not end" }

        $process = Start-Process -FilePath $App -PassThru
        Open-Groove $process
        Wait-Tempo $process 60
        Save-Window $process "journey-started-again"
        try { Find-Id $process "HalfButton" | Out-Null }
        catch { Invoke-Element (Find-Named $process "Corrections"); Start-Sleep -Seconds 2 }
        $half = (Find-Id $process "HalfButton").GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern)
        if ($half.Current.ToggleState -ne "On") { throw "Half is not pressed after the restart" }
        Invoke-Element (Find-Id $process "DetectedButton")
        Wait-Tempo $process 120
        "journey: passed"
    }
    catch {
        "names now: " + (((Get-Names $process).Keys | Sort-Object) -join " | ")
        if (-not $process.HasExited) { Save-Window $process "journey-failed" }
        throw
    }
    finally {
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
        Remove-Item Env:STICKLER_ADAPTERS, Env:STICKLER_SAVE_AS -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
    }
}

$theme = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
$before = (Get-ItemProperty $theme -Name AppsUseLightTheme -ErrorAction SilentlyContinue).AppsUseLightTheme
try {
    foreach ($look in @(@{ Name = "light"; Value = 1 }, @{ Name = "dark"; Value = 0 }) | Where-Object { $Looks -contains $_.Name -and -not $SheetOnly -and -not $PianoOnly }) {
        New-Item -Force $theme | Out-Null
        Set-ItemProperty $theme -Name AppsUseLightTheme -Value $look.Value -Type DWord
        Remove-Item -Recurse -Force $dataHome -ErrorAction SilentlyContinue
        $process = Start-Process -FilePath $App -PassThru
        Start-Sleep -Seconds 25  # the core starts through uv and asks for consent (no models here)
        Save-Window $process "W1-consent-$($look.Name)"
        Invoke-Button $process $NotNow
        Start-Sleep -Seconds 3
        Save-Window $process "W4-empty-$($look.Name)"
        Stop-Process -Id $process.Id -Force
        Start-Sleep -Seconds 2
    }
    if (-not $NoSheet) {
        $standIns = Get-StandIns
        foreach ($look in @(@{ Name = "light"; Value = 1 }, @{ Name = "dark"; Value = 0 }) | Where-Object { $Looks -contains $_.Name }) {
            Set-ItemProperty $theme -Name AppsUseLightTheme -Value $look.Value -Type DWord
            if ($look.Name -eq "light" -and -not $PianoOnly) { Test-Journey $standIns }
            if (-not $PianoOnly) {
                Save-Sheet $look.Name $standIns
                Save-EmptySheet $look.Name $standIns
            }
            Save-Piano $look.Name $standIns
            if (-not $PianoOnly -and -not $SheetOnly) { Save-News $look.Name $standIns }
        }
    }
}
finally {
    if ($null -ne $before) { Set-ItemProperty $theme -Name AppsUseLightTheme -Value $before -Type DWord }
    Remove-Item -Recurse -Force $dataHome -ErrorAction SilentlyContinue
}
