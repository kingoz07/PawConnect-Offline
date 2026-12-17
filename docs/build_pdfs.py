"""Build the two printable handouts. Optional tooling: reportlab and pypdf."""
from pathlib import Path
from html import escape
import re
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, Table, TableStyle, KeepTogether
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output' / 'pdf'
OUT.mkdir(parents=True, exist_ok=True)
fonts = Path('C:/Windows/Fonts')
pdfmetrics.registerFont(TTFont('Body', str(fonts/'arial.ttf')))
pdfmetrics.registerFont(TTFont('BodyBold', str(fonts/'arialbd.ttf')))
pdfmetrics.registerFontFamily('Body',normal='Body',bold='BodyBold',italic='Body',boldItalic='BodyBold')
GREEN = colors.HexColor('#295748')
DARK = colors.HexColor('#243c36')
GREY = colors.HexColor('#59685f')
WIDTH, HEIGHT = A4

def inline(text):
    text=escape(text)
    text=re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    text=re.sub(r'`([^`]+)`', r'<font name="Courier">\1</font>', text)
    return text

def styles(compact=False):
    size=10 if compact else 10.2
    leading=13 if compact else 14.1
    base=ParagraphStyle('body',fontName='Body',fontSize=size,leading=leading,textColor=DARK,spaceAfter=5 if compact else 8,allowWidows=0,allowOrphans=0)
    return {
      'body':base,
      'title':ParagraphStyle('title',parent=base,fontName='BodyBold',fontSize=22,leading=27,spaceAfter=14),
      'h2':ParagraphStyle('h2',parent=base,fontName='BodyBold',fontSize=11.1 if compact else 14.5,leading=14 if compact else 19,textColor=GREEN,spaceBefore=9 if compact else 14,spaceAfter=6,keepWithNext=True),
      'h3':ParagraphStyle('h3',parent=base,fontName='BodyBold',fontSize=9.6 if compact else 11.5,leading=12.4 if compact else 15,spaceBefore=5,spaceAfter=3,keepWithNext=True),
      'bullet':ParagraphStyle('bullet',parent=base,leftIndent=9,firstLineIndent=-9,spaceAfter=2 if compact else 5),
      'cell':ParagraphStyle('cell',parent=base,fontSize=9.2,leading=12,spaceAfter=0),
      'source':ParagraphStyle('source',parent=base,fontSize=8.5,leading=11,textColor=GREY,spaceAfter=7),
    }

def markdown(text, compact=False, table_width=511):
    ss=styles(compact); flow=[]; lines=text.splitlines(); i=0
    while i<len(lines):
        line=lines[i].strip()
        if not line: i+=1; continue
        if line.startswith('# '):
            if not compact: flow.append(Paragraph(inline(line[2:]),ss['title']))
            i+=1; continue
        if line.startswith('## '): flow.append(Paragraph(inline(line[3:]),ss['h2'])); i+=1; continue
        if compact and line.startswith('### PET-'):
            group=[Paragraph(inline(line[4:]),ss['h3'])]; i+=1
            if flow and isinstance(flow[-1],Paragraph) and flow[-1].getPlainText().startswith('Sample pet profiles'):
                group.insert(0,flow.pop())
            while i<len(lines) and not lines[i].startswith('#'):
                if lines[i].startswith('- '):
                    content=lines[i][2:]; i+=1
                    while i<len(lines) and lines[i].startswith('  ') and lines[i].strip():
                        content+=' '+lines[i].strip(); i+=1
                    group.append(Paragraph('• '+inline(content),ss['bullet']))
                else: i+=1
            flow.append(KeepTogether(group)); continue
        if line.startswith('### '): flow.append(Paragraph(inline(line[4:]),ss['h3'])); i+=1; continue
        if line.startswith('|'):
            rows=[]
            while i<len(lines) and lines[i].strip().startswith('|'):
                cells=[c.strip() for c in lines[i].strip().strip('|').split('|')]
                if not all(re.fullmatch(r'[-: ]+', c) for c in cells):
                    rows.append([Paragraph(inline(c),ss['cell']) for c in cells])
                i+=1
            count=len(rows[0]); ratios=[.25,.75] if count==2 else [.35,.325,.325] if count==3 else [1/count]*count
            table=Table(rows,colWidths=[table_width*r for r in ratios],repeatRows=1,hAlign='LEFT')
            table.setStyle(TableStyle([
                ('BACKGROUND',(0,0),(-1,0),colors.HexColor('#dce8d8')),
                ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.HexColor('#f5f6f1'),colors.white]),
                ('VALIGN',(0,0),(-1,-1),'TOP'),
                ('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),
                ('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7),
                ('LINEBELOW',(0,0),(-1,0),.6,GREEN),
            ]))
            flow.extend([table,Spacer(1,9)]);continue
        if line.startswith('- '):
            content=line[2:]; i+=1
            while i<len(lines) and lines[i].startswith('  ') and lines[i].strip():
                content+=' '+lines[i].strip();i+=1
            flow.append(Paragraph('• '+inline(content),ss['bullet']));continue
        block=[line]; i+=1
        while i<len(lines) and lines[i].strip() and not lines[i].startswith(('#','- ','|')):
            block.append(lines[i].strip());i+=1
        text=' '.join(block)
        style=ss['source'] if text.startswith('[') or text.startswith('https://') else ss['body']
        rendered=inline(text)
        if text.startswith('['):
            rendered=rendered.replace(' https://','<br/>https://')
        flow.append(Paragraph(rendered,style))
    return flow

def build(filename,text,compact=False):
    path=OUT/filename
    doc=BaseDocTemplate(str(path),pagesize=A4,title='PawConnect Knowledge Guide' if compact else 'PawConnect Project Report',author='PawConnect project',leftMargin=42,rightMargin=42,topMargin=79,bottomMargin=42)
    def page(canvas,doc):
        canvas.saveState()
        canvas.setFillColor(GREEN);canvas.setFont('BodyBold',16)
        canvas.drawString(42,HEIGHT-37,'PawConnect | '+('Knowledge guide' if compact else 'Project report'))
        canvas.setFont('Body',8.3);canvas.setFillColor(GREY)
        canvas.drawString(42,HEIGHT-53,'Pawli · Adoption and basic care · Fictional college demonstration')
        canvas.setStrokeColor(colors.HexColor('#ccd9c8'));canvas.line(42,HEIGHT-64,WIDTH-42,HEIGHT-64)
        canvas.setFont('Body',8);canvas.drawString(42,25,'BCS515B · Phase 1 · 25 October 2026')
        canvas.drawRightString(WIDTH-42,25,str(doc.page))
        canvas.restoreState()
    if compact:
        gap=20; col=(WIDTH-84-gap)/2
        frames=[Frame(42,42,col,HEIGHT-121,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0),Frame(42+col+gap,42,col,HEIGHT-121,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)]
    else:
        frames=[Frame(42,42,WIDTH-84,HEIGHT-121,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)]
    doc.addPageTemplates(PageTemplate(id='main',frames=frames,onPage=page))
    doc.build(markdown(text,compact,WIDTH-84))
    reader=PdfReader(path)
    print(filename, 'pages:',len(reader.pages), 'bytes:',path.stat().st_size)
    return reader

knowledge=build('PawConnect-knowledge-guide.pdf',(ROOT/'knowledge.md').read_text(encoding='utf-8-sig'),True)
report=build('PawConnect-project-report.pdf',(ROOT/'docs/project-report.md').read_text(encoding='utf-8'))
assert len(knowledge.pages)>=3
assert all(page.extract_text().strip() for page in list(knowledge.pages)+list(report.pages))
