"""PDF and DOCX exports. One column, real text, standard headings, and the same order as the plain text."""
import io
from pathlib import Path
import re
from xml.sax.saxutils import escape

from app.services.resume_structure import blocks, clean

# font, size, heading color, centered contact, space between lines
TEMPLATES = dict(classic=dict(label="Classic",note="Serif, centered name and ruled headings.",pdf="Times",docx="Times New Roman",size=10.5,color="#111111",center=True,rule=True,gap=1.28,margin=54),
    modern=dict(label="Modern",note="Sans serif with dark blue headings.",pdf="Helvetica",docx="Calibri",size=10,color="#1F3A5F",center=False,rule=True,gap=1.32,margin=54),
    compact=dict(label="Compact",note="Smaller text and margins, for a one page resume.",pdf="Helvetica",docx="Arial",size=9,color="#111111",center=False,rule=False,gap=1.18,margin=40))
SYSTEM_FONTS = [("C:/Windows/Fonts/arial.ttf","C:/Windows/Fonts/arialbd.ttf"),("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf","/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
                ("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf","/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),("/Library/Fonts/Arial.ttf","/Library/Fonts/Arial Bold.ttf")]


class Unsupported(ValueError):
    """The PDF fonts cannot show some characters. The DOCX export can."""


def filename(name, kind):
    return (re.sub(r"[^A-Za-z0-9]+","-",name).strip("-")[:80] or "resume")+"."+kind


def fonts(text, base):
    """Built-in fonts where they suffice, else a font on this computer that has every character."""
    try:
        text.encode("cp1252")
        return dict(Times=("Times-Roman","Times-Bold"),Helvetica=("Helvetica","Helvetica-Bold"))[base]
    except UnicodeEncodeError:
        pass
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    needed = {ord(c) for c in text if not c.isspace()}
    missing = needed
    # Scripts that need letter shaping would be drawn wrongly even when the glyphs exist.
    if not any(0x0590<=c<=0x0DFF or 0x0E00<=c<=0x0EFF for c in needed):
        for regular,bold in SYSTEM_FONTS:
            if Path(regular).is_file() and Path(bold).is_file():
                names = Path(regular).stem,Path(bold).stem
                for name,file in zip(names,(regular,bold)):
                    if name not in pdfmetrics.getRegisteredFontNames():
                        pdfmetrics.registerFont(TTFont(name,file))
                missing = {c for c in needed if any(c not in pdfmetrics.getFont(n).face.charToGlyph for n in names)}
                if not missing:
                    return names
    shown = " ".join(chr(c) for c in sorted(missing or needed) if c>255)[:40]
    raise Unsupported(f"The PDF export cannot show these characters: {shown}. Use the DOCX export, or change the text.")


def split_head(text):
    """The entry title in bold and the rest in normal weight, still one line of text."""
    first,mark,rest = text.partition(" | ")
    return first,mark+rest


def pdf(content, template, title="Resume"):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer
    t, rows = TEMPLATES[template], blocks(content)
    regular,bold = fonts("".join(x for _,x in rows)+title,t["pdf"])
    size, color = t["size"], HexColor(t["color"])
    def style(name, font=regular, points=size, **kw):
        return ParagraphStyle(name,fontName=font,fontSize=points,leading=points*t["gap"],**kw)
    middle = dict(alignment=TA_CENTER) if t["center"] else {}
    styles = dict(name=style("name",bold,size+8,textColor=color,spaceAfter=2,**middle),headline=style("headline",points=size+1,**middle),contact=style("contact",**middle),
        section=style("section",bold,size+1.5,textColor=color,spaceBefore=size*.9,spaceAfter=2,keepWithNext=1),entry=style("entry",spaceBefore=size*.35,keepWithNext=1),
        line=style("line"),bullet=style("bullet",leftIndent=11,firstLineIndent=-9))
    flow = []
    for kind,text in rows:
        body = escape(text)
        if kind=="entry":
            first,rest = split_head(text)
            body = f'<font name="{bold}">{escape(first)}</font>{escape(rest)}'
        # ReportLab writes the round bullet as a control code that some parsers drop, so a dash is used.
        flow.append(Paragraph("– "*(kind=="bullet")+body,styles[kind]))
        if kind=="section" and t["rule"]:
            flow.append(HRFlowable(width="100%",thickness=.6,color=color,spaceBefore=0,spaceAfter=3))
    out = io.BytesIO()
    doc = SimpleDocTemplate(out,pagesize=A4,leftMargin=t["margin"],rightMargin=t["margin"],topMargin=t["margin"]-8,bottomMargin=t["margin"]-8,
                            title=clean(title),author=clean(content["contact"]["name"]),invariant=1,lang="en")
    doc.build(flow or [Spacer(1,1)])
    return out.getvalue()


def docx(content, template, title="Resume"):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
    t = TEMPLATES[template]
    doc = Document()
    doc.core_properties.author = clean(content["contact"]["name"])
    doc.core_properties.title = clean(title)
    doc.core_properties.comments = ""
    for s in doc.sections:
        s.left_margin = s.right_margin = Pt(t["margin"])
        s.top_margin = s.bottom_margin = Pt(t["margin"]-8)
    color = RGBColor.from_string(t["color"][1:])
    def font(style, points, bold=None, tint=None):
        style.font.name,style.font.size = t["docx"],Pt(points)
        fonts_ = style.element.get_or_add_rPr().get_or_add_rFonts()
        for a in list(fonts_.attrib):       # Theme fonts would override the chosen one.
            if a.endswith("Theme"):
                del fonts_.attrib[a]
        for a in ("w:ascii","w:hAnsi","w:cs","w:eastAsia"):
            fonts_.set(qn(a),t["docx"])
        if bold is not None:
            style.font.bold = bold
        if tint is not None:
            style.font.color.rgb = tint
        style.paragraph_format.space_after = Pt(1)
        style.paragraph_format.space_before = Pt(0)
        style.paragraph_format.line_spacing = 1.05 if template=="compact" else 1.12
    font(doc.styles["Normal"],t["size"])
    font(doc.styles["List Bullet"],t["size"])
    font(doc.styles["Title"],t["size"]+8,True,color)
    font(doc.styles["Heading 1"],t["size"]+1.5,True,color)
    doc.styles["Heading 1"].paragraph_format.space_before = Pt(t["size"]*.9)
    border = doc.styles["Title"].element.find(qn("w:pPr")+"/"+qn("w:pBdr"))
    if border is not None:
        border.getparent().remove(border)
    for kind,text in blocks(content):
        if kind=="entry":
            p = doc.add_paragraph()
            first,rest = split_head(text)
            p.add_run(first).bold = True
            p.add_run(rest)
            p.paragraph_format.space_before = Pt(t["size"]*.35)
            p.paragraph_format.keep_with_next = True
            continue
        p = doc.add_paragraph(text,style=dict(name="Title",section="Heading 1",bullet="List Bullet").get(kind,"Normal"))
        if kind in ("name","headline","contact") and t["center"]:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if kind=="section" and t["rule"]:
            edge = OxmlElement("w:pBdr")
            line = OxmlElement("w:bottom")
            for a,v in (("w:val","single"),("w:sz","6"),("w:space","1"),("w:color",t["color"][1:])):
                line.set(qn(a),v)
            edge.append(line)
            props = p._p.get_or_add_pPr()
            style_tag = props.find(qn("w:pStyle"))
            style_tag.addnext(edge) if style_tag is not None else props.insert(0,edge)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


MEDIA = dict(pdf="application/pdf",docx="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def render(content, kind, template, title="Resume"):
    return dict(pdf=pdf,docx=docx)[kind](content,template,title)
