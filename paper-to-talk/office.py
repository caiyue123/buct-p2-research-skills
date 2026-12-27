"""Optional local PowerPoint exporter. Use only on generated presentations on Windows."""
import os, shutil,subprocess,tempfile
from pathlib import Path
from deck import load,save,ensure,sha

# Never insert a document path or paper text into a command. Open without a window, read-only.
SCRIPT=r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$dir=$env:PAPER_TALK_TEMP
$src=$env:PAPER_TALK_PPTX
$pdf=Join-Path $dir 'presentation.pdf'
$lock=[Threading.Mutex]::new($false,'Local\PaperToTalk-Export')
$held=$false
try {
    try {$held=$lock.WaitOne(60000)} catch [Threading.AbandonedMutexException] {$held=$true}
    if(-not $held){throw 'PowerPoint export busy'}
    $app=[Activator]::CreateInstance([Type]::GetTypeFromProgID('PowerPoint.Application'))
    $docs=$null
    try {
        if($PSVersionTable.PSVersion.Major -le 5) {
            $docs=$app.GetType().InvokeMember('Presentations',[Reflection.BindingFlags]::GetProperty,$null,$app,$null)
            $ver=$app.GetType().InvokeMember('Version',[Reflection.BindingFlags]::GetProperty,$null,$app,$null)
        } else {
            $docs=$app.Presentations
            $ver=$app.Version
        }
        $file=$docs.Open($src,-1,0,0)
        try {
            $count=$file.Slides.Count
            $fonts=@($file.Fonts | ForEach-Object {$_.Name} | Sort-Object -Unique)
            $file.SaveAs($pdf,32)
            $flags=@()
            foreach ($sl in $file.Slides) {
                foreach ($sh in $sl.Shapes) {
                    if(-not $sh.HasTextFrame -or -not $sh.TextFrame.HasText){continue}
                    $rg=$sh.TextFrame2.TextRange
                    $dx=$rg.BoundLeft+$rg.BoundWidth-$sh.Left-$sh.Width
                    $dy=$rg.BoundTop+$rg.BoundHeight-$sh.Top-$sh.Height
                    if($dx -gt 2 -or $dy -gt 3.5 -or $rg.BoundTop -lt -1 -or $rg.BoundLeft -lt -1) {
                        $flags+=@([ordered]@{page=$sl.SlideIndex;shape=$sh.Name;dx=[Math]::Round($dx,1);dy=[Math]::Round($dy,1)})
                    }
                }
            }
            [ordered]@{version=$ver;shell=$PSVersionTable.PSVersion.ToString();pages=$count;fonts=$fonts;review=$flags} |
              ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 -LiteralPath (Join-Path $dir 'bounds.json')
        } finally {
            $file.Close()
            [void][Runtime.InteropServices.Marshal]::ReleaseComObject($file)
        }
    } finally {
        if($null -ne $docs){[void][Runtime.InteropServices.Marshal]::ReleaseComObject($docs)}
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app)
    }
} finally {
    if($held){$lock.ReleaseMutex()}
    $lock.Dispose()
}
"""

def windows(folder):
    src=(folder/'presentation.pptx').resolve()
    audit=load(folder/'audit.json')
    old=sha(src)
    ensure(os.name=='nt' and old==audit['output_sha256'],'use the generated source on a Windows PowerPoint host')
    ensure(not any((folder/f).exists() for f in ('presentation.pdf','export-link.json','bounds.json')),'use a fresh run')
    shell=shutil.which('pwsh.exe') or shutil.which('powershell.exe')
    ensure(shell,'PowerShell not found for desktop Office export')
    with tempfile.TemporaryDirectory() as temp:
        d=Path(temp)
        env=dict(os.environ,PAPER_TALK_TEMP=temp,PAPER_TALK_PPTX=str(src))
        cmd=[shell,'-NoProfile','-NonInteractive','-Command',SCRIPT]
        p=subprocess.run(cmd,env=env,capture_output=True,timeout=180,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        ensure(p.returncode==0,'PowerPoint export failed: '+p.stderr.decode('utf-8','replace')[-650:])
        pdf=d/'presentation.pdf'
        b=load(d/'bounds.json')
        ensure(b.get('pages')==len(audit['slides']) and sha(src)==old,'recheck source and slide count')
        ensure(pdf.is_file() and pdf.stat().st_size>800 and pdf.read_bytes()[:5]==b'%PDF-','incomplete PowerPoint export')
        shutil.copyfile(pdf,folder/pdf.name)
        save(folder/'bounds.json',b)
        save(folder/'export-link.json',dict(pptx_sha256=old,pdf_sha256=sha(pdf),renderer='PowerPoint',renderer_version=b['version']))
