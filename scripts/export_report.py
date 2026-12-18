"""Export report FODT to DOCX (stdlib) and PDF (system Pango/Cairo)."""
from pathlib import Path
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

import cairo
import gi
gi.require_version('Pango', '1.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import Pango, PangoCairo

root = Path(__file__).resolve().parents[1]
ns = {'t': 'urn:oasis:names:tc:opendocument:xmlns:text:1.0',
      'table': 'urn:oasis:names:tc:opendocument:xmlns:table:1.0'}
document = ET.parse(root / 'docs/RelayLab-report.fodt')
body = document.find('.//t:p/..', ns)
# The first paragraph can also live in a master-page footer: choose body explicitly.
body = document.find('.//{urn:oasis:names:tc:opendocument:xmlns:office:1.0}body/{urn:oasis:names:tc:opendocument:xmlns:office:1.0}text')


def text(element):
    return ''.join(element.itertext())


def word_p(value, style='Body'):
    size = 36 if style in ('Title', 'PageTitle') else 24 if style == 'Heading' else 19
    bold = '<w:b/>' if style in ('Title', 'PageTitle', 'Heading', 'Bold') else ''
    pagebreak = '<w:pageBreakBefore/>' if style == 'PageTitle' else ''
    return (f'<w:p><w:pPr>{pagebreak}<w:spacing w:after="80"/></w:pPr>'
            f'<w:r><w:rPr><w:rFonts w:ascii="Carlito" w:hAnsi="Carlito"/>'
            f'<w:sz w:val="{size}"/>{bold}</w:rPr><w:t xml:space="preserve">{escape(value)}</w:t></w:r></w:p>')


word = []
pdf = cairo.PDFSurface(str(root / 'docs/RelayLab-report.pdf'), 595.28, 841.89)
ctx = cairo.Context(pdf)
width, margin, y, page_number = 499.0, 48.0, 48.0, 1


def layout(value, available, size, bold=False):
    item = PangoCairo.create_layout(ctx)
    font = Pango.FontDescription('Carlito')
    font.set_absolute_size(size * Pango.SCALE)
    font.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.NORMAL)
    item.set_font_description(font)
    item.set_width(int(available * Pango.SCALE))
    item.set_wrap(Pango.WrapMode.WORD_CHAR)
    item.set_text(value, -1)
    return item, item.get_pixel_size()[1]


def draw(item, x, at_y):
    ctx.set_source_rgb(.08, .10, .13)
    ctx.move_to(x, at_y)
    PangoCairo.show_layout(ctx, item)


def footer():
    item, _ = layout(f'RelayLab · 18.12.2026 · {page_number}', width, 8)
    draw(item, margin, 807)


for element in body:
    if element.tag.endswith('}p'):
        value = text(element)
        style = element.get('{' + ns['t'] + '}style-name', 'Body')
        word.append(word_p(value, style))
        if style == 'PageTitle':
            footer()
            pdf.show_page()
            page_number += 1
            y = margin
        size = 18 if style in ('Title', 'PageTitle') else 12 if style == 'Heading' else 9.5 if style == 'Small' else 10
        item, height = layout(value, width, size, style in ('Title', 'PageTitle', 'Heading', 'Bold'))
        if style == 'Heading':
            y += 6
        draw(item, margin, y)
        y += height + (8 if style in ('Title', 'PageTitle') else 5)
    elif element.tag.endswith('}table'):
        rows = element.findall('table:table-row', ns)
        count = len(rows[0])
        cell_width = width / count
        word.append('<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/>'
                    '<w:tblBorders>' + ''.join(f'<w:{side} w:val="single" w:sz="4" w:color="BBBBBB"/>' for side in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV')) + '</w:tblBorders></w:tblPr>')
        word.append('<w:tblGrid>' + '<w:gridCol w:w="3325"/>' * count + '</w:tblGrid>')
        for row_index, row in enumerate(rows):
            cells = [text(cell) for cell in row]
            layouts = [layout(value, cell_width - 10, 9.2, row_index == 0) for value in cells]
            height = max(item[1] for item in layouts) + 10
            if row_index == 0:
                ctx.set_source_rgb(.92, .95, .97)
                ctx.rectangle(margin, y, width, height)
                ctx.fill()
            word.append('<w:tr>')
            for col, ((item, _), value) in enumerate(zip(layouts, cells)):
                ctx.set_source_rgb(.7, .73, .76)
                ctx.set_line_width(.4)
                ctx.rectangle(margin + col * cell_width, y, cell_width, height)
                ctx.stroke()
                draw(item, margin + col * cell_width + 5, y + 5)
                word.append('<w:tc><w:tcPr><w:tcW w:w="3325" w:type="dxa"/></w:tcPr>' + word_p(value, 'Bold' if row_index == 0 else 'Small') + '</w:tc>')
            word.append('</w:tr>')
            y += height
        word.append('</w:tbl>')
        y += 7
    if y > 790:
        raise RuntimeError(f'Page {page_number} overflows: y={y}')
footer()
pdf.finish()

word.append('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="907" w:right="964" w:bottom="850" w:left="964"/></w:sectPr>')
xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + ''.join(word) + '</w:body></w:document>'
with zipfile.ZipFile(root / 'docs/RelayLab-report.docx', 'w', compression=zipfile.ZIP_DEFLATED) as output:
    output.writestr('[Content_Types].xml', '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    output.writestr('_rels/.rels', '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    output.writestr('word/document.xml', xml)
print(f'Exported PDF ({page_number} pages) and DOCX')
