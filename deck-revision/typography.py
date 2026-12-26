"""Read actual document declarations and PDF fonts. Presence in one place does not prove glyph coverage."""
from zipfile import ZipFile
from lxml import etree
import re,shutil,subprocess

def declarations(path):
    direct=set()
    themes=set()
    with ZipFile(path) as z:
        for part in z.namelist():
            if not re.fullmatch(r'ppt/(?:theme/theme|slides/slide|charts/chart|slideLayouts/slideLayout|slideMasters/slideMaster)\d+\.xml',part):continue
            xml=etree.fromstring(z.read(part),etree.XMLParser(resolve_entities=False,no_network=True))
            for node in xml.iter():
                name=node.get('typeface','').strip()
                if not name or name.startswith('+'):continue
                if part.startswith('ppt/theme/'):
                    if node.get('script') in (None,'Hans','Hant','Jpan','Hang'):themes.add(name)
                elif part.startswith(('ppt/slides/','ppt/charts/')):direct.add(name)
    return dict(content_declarations=sorted(direct),theme_examples=sorted(themes))

def actual(path):
    if not shutil.which("pdffonts"):return []
    try:
        r=subprocess.run(["pdffonts",str(path)],check=True,capture_output=True,timeout=25)
    except (OSError,subprocess.SubprocessError):return []
    result=[]
    for row in r.stdout.decode('utf8','replace').splitlines()[2:]:
        vals=row.split()
        if len(vals)<8 or vals[-5] not in ('yes','no'):continue
        item=dict(name=re.sub(r'^[A-Z]{6}\+','',vals[0]),embedded=vals[-5]=='yes',subset=vals[-4]=='yes',unicode_map=vals[-3]=='yes')
        if item not in result:result.append(item)
    return sorted(result,key=lambda r:r['name'])

def inspect(native,pdf):
    report=declarations(native)
    observed=actual(pdf)
    report.update(rendered=observed,unembedded=sorted({r['name'] for r in observed if not r['embedded']}))
    key=lambda s:re.sub(r'[\s_-]+','',s).casefold()
    # Literal name hints only. PostScript aliases, translated names and fallback fonts require visual review.
    report['check_name_or_substitution']=[s for s in report['content_declarations'] if observed
        and not any(key(s) in key(t['name']) for t in observed)]
    return report

def summary(report):
    show=lambda vals:', '.join(vals) or '—'
    lines=['Fonts in PDF: '+show(sorted({r['name'] for r in report['rendered']})),
           'Theme candidates: '+show(report['theme_examples'])]
    if not report['rendered']:lines.append('Inspect typography manually. PDF font listing was inconclusive.')
    if report['unembedded']:lines.append('Fonts without embedding: '+show(report['unembedded']))
    if report['check_name_or_substitution']:
        lines.append('Compare declared names and actual glyphs: '+show(report['check_name_or_substitution']))
    return lines
