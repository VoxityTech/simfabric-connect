# Writes the open SOLIDWORKS part or assembly into a folder: design.step, and STLs in millimetres that stay where the parts
# stand. The person's own export settings are put back. Windows PowerShell 5.1, which every Windows has.
param([string]$To)
$ErrorActionPreference = 'Stop'

# The numbers are SOLIDWORKS' own (swUserPreferenceToggle_e, swUserPreferenceIntegerValue_e), read from its interop library, 32.1.
$Toggles = @{ 69 = $true; 70 = $false; 71 = $true; 72 = $false; 73 = $false; 191 = $false }   # binary; no summary; keep position; a file for each component; no interference check; no preview
$Numbers = @{ 78 = 2; 211 = 0 }                                                               # fine; millimetres

function Get-SolidWorks { [Runtime.InteropServices.Marshal]::GetActiveObject('SldWorks.Application') }

function Export-Design($sw, [string]$to) {
    $doc = $sw.ActiveDoc
    if ($null -eq $doc) { throw 'Open a part or an assembly in SOLIDWORKS first.' }
    $kind = $doc.GetType()
    if ($kind -ne 1 -and $kind -ne 2) { throw 'That is a drawing. Open the part or the assembly itself.' }
    $path = $doc.GetPathName()
    if (-not $path) { throw 'Save it in SOLIDWORKS first.' }
    $before = @{}
    foreach ($k in $Toggles.Keys) { $before["t$k"] = $sw.GetUserPreferenceToggle($k) }
    foreach ($k in $Numbers.Keys) { $before["n$k"] = $sw.GetUserPreferenceIntegerValue($k) }
    try {
        foreach ($k in $Toggles.Keys) { [void]$sw.SetUserPreferenceToggle($k, $Toggles[$k]) }
        foreach ($k in $Numbers.Keys) { [void]$sw.SetUserPreferenceIntegerValue($k, $Numbers[$k]) }
        # 0: the current version. 3: ask nothing, and save a copy, so the open design keeps its own name.
        foreach ($name in 'part.stl', 'design.step') { [void]$doc.SaveAs3((Join-Path $to $name), 0, 3) }
    }
    finally {
        foreach ($k in $Toggles.Keys) { [void]$sw.SetUserPreferenceToggle($k, [bool]$before["t$k"]) }
        foreach ($k in $Numbers.Keys) { [void]$sw.SetUserPreferenceIntegerValue($k, [int]$before["n$k"]) }
    }
    return $path
}

if ($MyInvocation.InvocationName -ne '.') {
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    try { $sw = Get-SolidWorks } catch { [Console]::Error.WriteLine('SOLIDWORKS is not open. Open your design there first.'); exit 1 }
    try { [Console]::Out.WriteLine((Export-Design $sw $To)) } catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }
}
