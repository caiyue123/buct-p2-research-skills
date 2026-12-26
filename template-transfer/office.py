"""Optional local PowerPoint rendering for the generated deck on Windows."""
from pathlib import Path
import os,shutil,subprocess

# Fixed, readable PowerShell command for the installed Office COM server.
# File paths are separate environment values, never interpreted as code.
EXPORT=r"""
$InputDeck=$env:PPT_SOURCE_DECK
$ExportDir=$env:PPT_OUTPUT_TEMP
$ErrorActionPreference='Stop'
$deck=(Get-Item -LiteralPath $InputDeck).FullName
$dest=(Get-Item -LiteralPath $ExportDir).FullName
if ([IO.Path]::GetExtension($deck) -ne '.pptx') {throw 'Expected generated .pptx'}
$pdf=Join-Path $dest 'presentation.pdf'
if (Test-Path -LiteralPath $pdf) {throw 'Expected empty export folder'}
$office=New-Object -ComObject PowerPoint.Application
try {
    $presentations=$office.Presentations
    $version=$office.Version
    if ($null -eq $presentations) {
        # Windows PowerShell can load an unusable primary interop assembly. Ask IDispatch for the same two properties.
        $presentations=$office.GetType().InvokeMember("Presentations",[System.Reflection.BindingFlags]::GetProperty,$null,$office,$null)
        $version=$office.GetType().InvokeMember("Version",[System.Reflection.BindingFlags]::GetProperty,$null,$office,$null)
    }
    if ($null -eq $presentations -or !$version) {throw 'PowerPoint automation is unavailable. Check PowerShell 7 or use LibreOffice.'}
    for($attempt=1; $attempt -le 3; $attempt++){
        try {
            $doc=$presentations.Open($deck,-1,0,0)
            if($null -eq $doc){ throw 'PowerPoint did not return the requested document' }
            break
        } catch {
            if($attempt -ge 3){throw}
            Write-Warning "PowerPoint could not open this generated file on attempt $attempt. Retrying."
            Start-Sleep -Milliseconds (650*$attempt)
        }
    }
    try {
        $pages=@()
        foreach($page in $doc.Slides){
            $rows=@()
            foreach($s in $page.Shapes){
                if ($s.HasTextFrame -eq -1 -and $s.TextFrame.HasText -eq -1) {
                    $range=$s.TextFrame.TextRange
                    $right=$range.BoundLeft+$range.BoundWidth-$s.Left-$s.Width
                    $bottom=$range.BoundTop+$range.BoundHeight-$s.Top-$s.Height
                    $rows+=[ordered]@{
                        id=$s.Id
                        lines=$range.Lines().Count
                        bounds=@([double]$range.BoundLeft,[double]$range.BoundTop,[double]$range.BoundWidth,[double]$range.BoundHeight)
                        overX=[math]::Round([math]::Max(0.0,[math]::Max([double]($s.Left-$range.BoundLeft),[double]$right)),2)
                        overY=[math]::Round([math]::Max(0.0,[math]::Max([double]($s.Top-$range.BoundTop),[double]$bottom)),2)
                    }
                }
            }
            $pages+=[ordered]@{page=$page.SlideIndex;layout=$page.CustomLayout.Name;text=$rows}
        }
        $doc.SaveAs($pdf,32)
        [ordered]@{renderer="PowerPoint "+$version;pages=$pages} | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $dest 'office.json') -Encoding UTF8
    } finally {
        $doc.Close()
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($doc)
    }
} finally {
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($office)
}
"""

def export(source,temporary):
    runner=shutil.which('pwsh') or shutil.which('powershell')
    if not runner:raise RuntimeError('PowerShell unavailable')
    src=Path(source).resolve(strict=True)
    if src.name!='presentation.pptx':raise ValueError('Expected generated presentation.pptx')
    env=dict(os.environ,PPT_SOURCE_DECK=str(src),PPT_OUTPUT_TEMP=str(Path(temporary).resolve(strict=True)))
    subprocess.run([runner,'-NoProfile','-NonInteractive','-Command',EXPORT],env=env,check=True,timeout=120)
