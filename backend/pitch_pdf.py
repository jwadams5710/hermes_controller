"""Local PDF export/extraction, with lazy use of this Mac's installed document runtime."""
import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

SUMMARY_KEYS=('concept','customer','economics','autonomy','pilot','decision')
HANDOFF_SECTIONS=('Business Overview','Financial Analysis','Automation Analysis','Implementation Plan','Legal and Compliance Review','Critical Analysis','Final Recommendation','Architecture and File Structure','Step-by-Step Build Instructions','Tools and Access Requests','Tests and Acceptance Criteria','Operations and Recovery')
SECTION_TITLES=HANDOFF_SECTIONS
BUNDLED_PYTHON=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3'


def canonical_sections(sections):
    """Normalize cosmetic headings and ordering only; never invent missing content."""
    if not isinstance(sections,list) or len(sections)!=len(SECTION_TITLES):
        raise ValueError('Pitch requires exactly twelve handoff sections; missing or custom headings need a corrected draft')
    def key(value):
        if not isinstance(value,str):return ''
        return re.sub(r'[^a-z0-9]+','',value.casefold())
    expected={key(title):title for title in SECTION_TITLES};found={}
    for section in sections:
        if not isinstance(section,dict):raise ValueError('Pitch handoff sections must be objects')
        title=expected.get(key(section.get('title')))
        if title is None or title in found:
            raise ValueError('Pitch requires all twelve canonical handoff sections exactly once; unknown or duplicate title: '+str(section.get('title'))[:160])
        found[title]={**section,'title':title}
    return [found[title] for title in SECTION_TITLES]


def _worker(operation,payload):
    python=Path(os.environ.get('HERMES_PDF_PYTHON',str(BUNDLED_PYTHON)))
    if not python.is_file():
        raise RuntimeError('PDF runtime unavailable. Restore the Codex document runtime, or set HERMES_PDF_PYTHON to a Python with reportlab and pypdf. The stage was not completed.')
    with tempfile.TemporaryDirectory(prefix='hermes-pdf-') as directory:
        request=Path(directory)/'request.json';response=Path(directory)/'response.json'
        request.write_text(json.dumps(payload,ensure_ascii=False))
        result=subprocess.run([str(python),str(Path(__file__).resolve()),operation,str(request),str(response)],capture_output=True,text=True,timeout=60)
        if result.returncode:
            raise RuntimeError('PDF operation failed; stage not completed: '+(result.stderr or result.stdout)[-1200:].strip())
        return json.loads(response.read_text())


def _validate(title,summary,sections):
    if not isinstance(title,str) or not title.strip() or len(title)>200:raise ValueError('PDF title must contain 1-200 characters')
    if not isinstance(summary,dict) or any(not isinstance(summary.get(key),str) or not summary[key].strip() or len(summary[key])>400 for key in SUMMARY_KEYS):
        raise ValueError('Single-page presentation requires all six summary fields, each 1-400 characters; shorten the cover instead of truncating it')
    if not isinstance(sections,list) or not sections or len(sections)>60:raise ValueError('Implementation handoff requires 1-60 sections')
    for section in sections:
        if not isinstance(section,dict) or not isinstance(section.get('title'),str) or not 1<=len(section['title'])<=200 or not isinstance(section.get('body'),str) or not section['body'].strip() or len(section['body'])>100000:
            raise ValueError('Every handoff section requires a title and nonempty detailed body')
    if sum(len(section['body']) for section in sections)>500000:raise ValueError('Implementation handoff exceeds export size limit')


def render_pitch(target,title,summary,sections):
    """Write a one-page presentation followed by detailed handoff pages, atomically."""
    _validate(title,summary,sections)
    target=Path(target).resolve()
    if importlib.util.find_spec('reportlab') is None:
        _worker('render',{'target':str(target),'title':title,'summary':summary,'sections':sections});return
    _render(target,title,summary,sections)


def _render(target,title,summary,sections):
    from html import escape
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,PageBreak
    font_path=Path('/System/Library/Fonts/Supplemental/Arial Unicode.ttf')
    font='Helvetica'
    if font_path.exists():
        font='HermesUnicode'
        if font not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont(font,str(font_path)))
    teal=colors.HexColor('#17675F');ink=colors.HexColor('#172D2A');muted=colors.HexColor('#526460')
    body=ParagraphStyle('body',fontName=font,fontSize=10,leading=14,textColor=ink,spaceAfter=8,splitLongWords=True)
    heading=ParagraphStyle('heading',parent=body,fontSize=15,leading=20,textColor=teal,spaceBefore=15,spaceAfter=8,keepWithNext=True)
    cover_title=ParagraphStyle('cover_title',parent=heading,fontSize=25,leading=31,spaceBefore=0,spaceAfter=17)
    label=ParagraphStyle('label',parent=body,fontSize=8,leading=11,textColor=teal,spaceBefore=8,spaceAfter=3,keepWithNext=True)
    small=ParagraphStyle('small',parent=body,fontSize=8,leading=11,textColor=muted)
    def text(value):return escape(value.replace('\u2011','-').replace('\u2013','-').replace('\u2014','-')).replace('\n','<br/>')
    cover=[Paragraph('OWNER-REVIEW PRESENTATION',label),Paragraph(text(title),cover_title),Paragraph('Pending owner approval. No launch, spending, or trading authority is granted.',small)]
    labels={'concept':'THE CONCEPT','customer':'WHO IT SERVES','economics':'ECONOMICS - ESTIMATES / EVIDENCE','autonomy':'AUTONOMY AND OWNER INVOLVEMENT','pilot':'SMALLEST VALIDATION PILOT','decision':'RECOMMENDATION / OPEN QUESTIONS'}
    for key in SUMMARY_KEYS:cover.extend([Paragraph(labels[key],label),Paragraph(text(summary[key]),body)])
    # Measure the entire cover; never silently spill the presentation onto page two.
    width=504;height=684
    measured=sum(flow.wrap(width,height)[1]+flow.getSpaceBefore()+flow.getSpaceAfter() for flow in cover)
    if measured>height-12:raise ValueError('Presentation exceeds one page; shorten the six summary fields')
    story=cover+[PageBreak(),Paragraph('Implementation handoff',cover_title),Paragraph('Implementation specification for another AI or a human operator. Follow approval gates; treat unverified assumptions as validation work, not facts.',small)]
    for section in sections:
        story.append(Paragraph(text(section['title']),heading))
        for block in section['body'].split('\n\n'):
            if block.strip():story.append(Paragraph(text(block.strip()),body))
    target.parent.mkdir(parents=True,exist_ok=True)
    fd,temporary=tempfile.mkstemp(prefix='.'+target.stem+'-',suffix='.pdf',dir=target.parent);os.close(fd)
    try:
        doc=SimpleDocTemplate(temporary,pagesize=letter,rightMargin=54,leftMargin=54,topMargin=54,bottomMargin=54,title=title,author='Hermes Control',pageCompression=1)
        def footer(canvas,document):
            canvas.saveState();canvas.setFillColor(muted);canvas.setFont(font,8)
            canvas.drawString(54,30,'Hermes Control | Owner approval required')
            canvas.drawRightString(558,30,str(document.page));canvas.restoreState()
        doc.build(story,onFirstPage=footer,onLaterPages=footer)
        content=Path(temporary).read_bytes()
        if not content.startswith(b'%PDF-') or b'%%EOF' not in content[-1024:]:raise RuntimeError('Incomplete PDF export')
        os.replace(temporary,target)
    finally:
        Path(temporary).unlink(missing_ok=True)


def extract_pdf(path):
    """Extract local text only. Scanned/image-only PDFs require a text alternative."""
    path=Path(path).resolve()
    if not path.is_file() or path.stat().st_size>25_000_000:raise ValueError('PDF attachment is missing or exceeds 25 MB')
    if importlib.util.find_spec('pypdf') is None:return _worker('extract',{'path':str(path)})['text']
    from pypdf import PdfReader
    reader=PdfReader(str(path))
    if reader.is_encrypted:raise ValueError('Unlock the PDF before adding it as an attachment')
    if len(reader.pages)>200:raise ValueError('PDF attachment exceeds 200 pages; supply a focused text handoff')
    result=[];size=0
    for i,page in enumerate(reader.pages,1):
        content=page.extract_text() or '';size+=len(content)
        if size>250000:raise ValueError('PDF attachment text exceeds 250,000 characters')
        result.append(f'\n[Page {i}]\n'+content)
    text='\n'.join(result)
    if not any((page.extract_text() or '').strip() for page in reader.pages):raise ValueError('PDF has no readable text. Add a .txt or .md version; image-only PDFs are unsupported')
    return text


def main():
    operation,request,response=sys.argv[1:]
    data=json.loads(Path(request).read_text())
    module='reportlab' if operation=='render' else 'pypdf'
    if importlib.util.find_spec(module) is None:raise RuntimeError('PDF runtime missing '+module+'; install it in HERMES_PDF_PYTHON')
    if operation=='render':
        _validate(data['title'],data['summary'],data['sections']);_render(Path(data['target']),data['title'],data['summary'],data['sections']);result={'ok':True}
    elif operation=='extract':result={'text':extract_pdf(data['path'])}
    else:raise ValueError('Unknown local PDF operation')
    Path(response).write_text(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
