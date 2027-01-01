"""Documents, presentations, spreadsheets, web pages and text files."""

from __future__ import annotations

import base64
import csv
import io
import json
import re
from html import escape

from creation import pictures
from creation.writer import CreationProblem, Job, ask, ask_json, unfence

_BLUE = "1F4E79"
MAX_PICTURES = 4

_PICTURES = re.compile(r"\b(?:pictures?|images?|photos?|illustrat\w+|visuals?|drawings?|diagrams?)\b", re.I)

# ------------------------------------------------------------
# Markdown, the form in which the AI writes documents
# ------------------------------------------------------------

_INLINE = re.compile(
    r"(?P<code>`[^`]+`)|(?P<both>\*\*\*.+?\*\*\*)|(?P<bold>\*\*.+?\*\*|__.+?__)|"
    r"(?P<italic>\*[^\s*][^*]*?\*|(?<!\w)_[^\s_][^_]*?_(?!\w))|\[(?P<name>[^\]]+)\]\((?P<link>[^)\s]+)\)"
)


def runs(text: str) -> list[tuple[str, str]]:
    """Pieces of a line with their style: "", "bold", "italic", "both" or "code"."""

    result, position = [], 0
    for found in _INLINE.finditer(text):
        if found.start() > position:
            result.append((text[position:found.start()], ""))
        if found["link"]:
            name, link = found["name"], found["link"]
            result.append((name if name == link or link.startswith("#") else f"{name} ({link})", ""))
        else:
            style = found.lastgroup
            cut = {"code": 1, "both": 3, "bold": 2, "italic": 1}[style]
            result.append((found[0][cut:-cut], style))
        position = found.end()
    if text[position:]:
        result.append((text[position:], ""))
    return [(re.sub(r"\\([\\`*_{}\[\]()#+.!|-])", r"\1", piece), style) for piece, style in result]


def plain(text: str) -> str:
    return "".join(piece for piece, _ in runs(text))


def parse(markdown: str) -> list[tuple]:
    """Blocks: ("heading", level, text), ("text", text), ("item", level, number, text),
    ("table", rows), ("quote", text), ("code", text), ("chart", data), ("picture", words), ("line",)."""

    blocks: list[tuple] = []
    lines = markdown.replace("\r\n", "\n").split("\n")
    words: list[str] = []

    def flush() -> None:
        if words:
            blocks.append(("text", " ".join(words)))
            words.clear()

    position = 0
    while position < len(lines):
        line = lines[position]
        bare = line.strip()
        position += 1
        fence = re.match(r"(```+|~~~+)\s*(\w*)", bare)
        if fence:
            flush()
            inside = []
            while position < len(lines) and not lines[position].strip().startswith(fence[1]):
                inside.append(lines[position])
                position += 1
            position += 1
            text = "\n".join(inside)
            if fence[2] == "chart":
                try:
                    blocks.append(("chart", pictures.check_chart(json.loads(text))))
                except (ValueError, KeyError, TypeError, AttributeError):
                    print("[CREATE] Left out a chart without usable numbers.")
            elif fence[2] == "picture":
                blocks.append(("picture", text.strip()))
            else:
                blocks.append(("code", text))
            continue
        if not bare:
            flush()
            continue
        heading = re.match(r"(#{1,6})\s+(.*?)\s*#*$", bare)
        item = re.match(r"^(\s*)(?:([-*+•])|(\d{1,3})[.)])\s+(.*)", line)
        if heading:
            flush()
            blocks.append(("heading", len(heading[1]), heading[2]))
        elif re.fullmatch(r"([-*_])(?:\s*\1){2,}", bare):
            flush()
            blocks.append(("line",))
        elif item:
            flush()
            depth = min(2, len(item[1].expandtabs(4)) // 2)
            blocks.append(("item", depth, int(item[3]) if item[3] else None,
                           re.sub(r"^\[([ xX])\]", lambda m: "☐" if m[1] == " " else "☑", item[4])))
        elif bare.startswith("|") and position < len(lines) and re.fullmatch(r"\|?[\s:|-]*-[\s:|-]*\|?", lines[position].strip()):
            flush()
            rows = [_cells(bare)]
            position += 1
            while position < len(lines) and lines[position].strip().startswith("|"):
                rows.append(_cells(lines[position].strip()))
                position += 1
            wide = len(rows[0])
            blocks.append(("table", [(row + [""] * wide)[:wide] for row in rows]))
        elif bare.startswith(">"):
            flush()
            quoted = [bare.lstrip("> ")]
            while position < len(lines) and lines[position].strip().startswith(">"):
                quoted.append(lines[position].strip().lstrip("> "))
                position += 1
            blocks.append(("quote", " ".join(quoted).strip()))
        elif blocks and blocks[-1][0] == "item" and not words and line.startswith("  "):
            blocks[-1] = blocks[-1][:3] + (blocks[-1][3] + " " + bare,)
        else:
            words.append(bare)
            if line.endswith("  "):
                flush()
    flush()
    return blocks


def _cells(line: str) -> list[str]:
    return [cell.strip().replace("\\|", "|").replace("<br>", " ") for cell in re.split(r"(?<!\\)\|", line.strip("|"))]


def title_of(blocks: list[tuple]) -> str:
    return next((plain(block[2]) for block in blocks if block[0] == "heading"), "")


def _images(job: Job, blocks: list[tuple]) -> list[tuple]:
    """Charts and described pictures, drawn."""

    result, drawn = [], 0
    for block in blocks:
        job.check()
        if block[0] == "chart":
            result.append(("image", pictures.chart_png(block[1]), block[1]["title"]))
        elif block[0] == "picture":
            drawn += 1
            if drawn > MAX_PICTURES:
                continue
            try:
                result.append(("image", pictures.picture(job, block[1], 1280, 720), ""))
            except CreationProblem as problem:
                print(f"[CREATE] Left out a picture: {problem}")
                job.note("One picture couldn't be drawn, so I left it out.")
        else:
            result.append(block)
    return result


def to_html(blocks: list[tuple], title: str) -> str:
    def inline(text):
        tags = {"bold": ("<b>", "</b>"), "italic": ("<i>", "</i>"), "both": ("<b><i>", "</i></b>"),
                "code": ("<code>", "</code>"), "": ("", "")}
        return "".join(tags[style][0] + escape(piece) + tags[style][1] for piece, style in runs(text))

    body, open_lists = [], []

    def close(depth=0):
        while len(open_lists) > depth:
            body.append(f"</li></{open_lists.pop()}>")

    for block in blocks:
        kind = block[0]
        if kind == "item":
            _, depth, number, text = block
            depth = min(depth, len(open_lists))
            tag = "ol" if number is not None else "ul"
            close(depth + 1)
            if len(open_lists) == depth + 1 and open_lists[-1] == tag:
                body.append("</li>")
            else:
                close(depth)
                body.append(f'<ol start="{number}">' if tag == "ol" else "<ul>")
                open_lists.append(tag)
            body.append(f"<li>{inline(text)}")
            continue
        close()
        if kind == "heading":
            body.append(f"<h{block[1]}>{inline(block[2])}</h{block[1]}>")
        elif kind == "text":
            body.append(f"<p>{inline(block[1])}</p>")
        elif kind == "quote":
            body.append(f"<blockquote>{inline(block[1])}</blockquote>")
        elif kind == "code":
            body.append(f"<pre>{escape(block[1])}</pre>")
        elif kind == "line":
            body.append("<hr>")
        elif kind == "image":
            shown = base64.b64encode(block[1]).decode()
            sort = "png" if block[1].startswith(b"\x89PNG") else "jpeg"
            body.append(f'<img src="data:image/{sort};base64,{shown}" alt="{escape(block[2])}">')
        elif kind == "table":
            head, *rows = block[1]
            body.append("<table><thead><tr>" + "".join(f"<th>{inline(cell)}</th>" for cell in head) + "</tr></thead><tbody>")
            body += ["<tr>" + "".join(f"<td>{inline(cell)}</td>" for cell in row) + "</tr>" for row in rows]
            body.append("</tbody></table>")
    close()
    return (
        f"<!DOCTYPE html>\n<html><head><meta charset='utf-8'><title>{escape(title)}</title><style>"
        f"body{{font:11pt/1.55 {pictures.browser.FONTS};color:#222;max-width:800px;margin:0 auto;padding:0 12px}}"
        f"h1{{font-size:24pt;line-height:1.2;color:#{_BLUE};margin:0 0 14pt}}"
        f"h2{{font-size:16pt;color:#{_BLUE};margin:20pt 0 6pt}}h3{{font-size:13pt;margin:14pt 0 4pt}}"
        "h1,h2,h3,h4{break-after:avoid}p{margin:0 0 8pt}li{margin:2pt 0}table{border-collapse:collapse;width:100%;margin:10pt 0}"
        f"th{{background:#{_BLUE};color:#fff;text-align:left}}th,td{{border:1px solid #cdd5de;padding:5pt 8pt;vertical-align:top}}"
        "tr{break-inside:avoid}tbody tr:nth-child(even){background:#f5f8fb}blockquote{border-left:3px solid #9fb6cd;margin:10pt 0;"
        "padding:2pt 12pt;color:#555}pre{background:#f4f4f4;padding:8pt;white-space:pre-wrap;font:9.5pt Consolas,monospace}"
        "code{font-family:Consolas,monospace;background:#f4f4f4}img{max-width:100%;display:block;margin:12pt auto;break-inside:avoid}"
        "hr{border:0;border-top:1px solid #ccc;margin:14pt 0}</style></head><body>" + "\n".join(body) + "</body></html>"
    )


def to_docx(blocks: list[tuple], title: str) -> bytes:
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    document = Document()
    document.core_properties.title = title[:250]
    document.core_properties.author = ""
    normal = document.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    normal.paragraph_format.space_after = Pt(8)
    for level in range(1, 5):
        style = document.styles[f"Heading {level}"]
        style.font.name = "Calibri"
        style.font.color.rgb = RGBColor.from_string(_BLUE)
        style.element.rPr.rFonts.set(qn("w:asciiTheme"), "minorHAnsi")
    document.styles["Heading 1"].font.size = Pt(22)

    def write(paragraph, text, bold=False, color=None):
        for piece, style in runs(text):
            run = paragraph.add_run(piece)
            run.bold = True if bold or style in ("bold", "both") else None
            run.italic = True if style in ("italic", "both") else None
            if style == "code":
                run.font.name = "Consolas"
            if color:
                run.font.color.rgb = RGBColor.from_string(color)
        return paragraph

    numbering, before = None, None
    for block in blocks:
        kind = block[0]
        if kind == "heading":
            write(document.add_heading(level=min(block[1], 4)), block[2])
        elif kind == "text":
            write(document.add_paragraph(), block[1])
        elif kind == "item":
            _, depth, number, text = block
            style = ("List Bullet" if number is None else "List Number") + ("" if not depth else f" {depth + 1}")
            paragraph = write(document.add_paragraph(style=style), text)
            paragraph.paragraph_format.space_after = Pt(3)
            if number is not None:
                # Each list starts again at its own first number.
                if numbering is None or depth not in numbering or before != "item":
                    numbering = {**(numbering if before == "item" and numbering else {}),
                                 depth: _new_list(document, style, number)}
                properties = paragraph._p.get_or_add_pPr().get_or_add_numPr()
                properties.get_or_add_numId().val = numbering[depth]
                properties.get_or_add_ilvl().val = 0
        elif kind == "quote":
            write(document.add_paragraph(style="Intense Quote"), block[1])
        elif kind == "code":
            run = document.add_paragraph().add_run(block[1])
            run.font.name, run.font.size = "Consolas", Pt(9.5)
        elif kind == "image":
            document.add_picture(io.BytesIO(block[1]), width=Inches(6))
        elif kind == "table":
            rows = block[1]
            table = document.add_table(rows=len(rows), cols=len(rows[0]), style="Table Grid")
            for row_number, row in enumerate(rows):
                for cell, text in zip(table.rows[row_number].cells, row):
                    first = row_number == 0
                    write(cell.paragraphs[0], text, bold=first, color="FFFFFF" if first else None)
                    cell.paragraphs[0].paragraph_format.space_after = Pt(2)
                    if first:
                        shade = OxmlElement("w:shd")
                        for name, value in (("val", "clear"), ("color", "auto"), ("fill", _BLUE)):
                            shade.set(qn(f"w:{name}"), value)
                        cell._tc.get_or_add_tcPr().append(shade)
            repeat = OxmlElement("w:tblHeader")
            table.rows[0]._tr.get_or_add_trPr().append(repeat)
            document.add_paragraph()
        before = kind
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def _new_list(document, style: str, start: int) -> int:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    numbering = document.part.numbering_part.element
    used = document.styles[style].element.pPr.numPr.numId.val
    abstract = next(num for num in numbering.num_lst if num.numId == used).abstractNumId.val
    num = numbering.add_num(abstract)
    override = OxmlElement("w:lvlOverride")
    override.set(qn("w:ilvl"), "0")
    first = OxmlElement("w:startOverride")
    first.set(qn("w:val"), str(start))
    override.append(first)
    num.append(override)
    return num.numId


_WRITE_DOCUMENT = (
    "Write the complete document in Markdown: one # title, then ## and ### headings, paragraphs, lists and tables "
    "where they help. No HTML. {extra} If the user asks to save or convert something that already exists, keep its words "
    "and order, and only give it a fitting title and layout."
)
_CHARTS = (
    "Where real numbers are worth showing, you may add a chart as a block that starts with ```chart, holds "
    + pictures.CHART_SHAPE + " and ends with ```."
)
_ILLUSTRATED = (
    f"Add up to {MAX_PICTURES} pictures as blocks that start with ```picture, hold a full visual description without any "
    "words to be shown in it, and end with ```."
)


def make_document(job: Job, ending: str) -> tuple[bytes, str]:
    # Plain Markdown can't hold a picture.
    extra = "" if ending == "md" else _CHARTS + (" " + _ILLUSTRATED if _PICTURES.search(job.request) else "")
    markdown = unfence(ask(job, _WRITE_DOCUMENT.format(extra=extra)))
    blocks = parse(markdown)
    if not blocks:
        raise CreationProblem("The AI came back with an empty document. Please try again.")
    title = title_of(blocks)
    if ending == "md":
        return (markdown + "\n").encode("utf-8"), title
    blocks = _images(job, blocks)
    if ending == "docx":
        return to_docx(blocks, title), title
    html = to_html(blocks, title)
    return (html.encode("utf-8") if ending == "html" else pictures.browser.html_to_pdf(html)), title


def make_text(job: Job, ending: str) -> tuple[bytes, str]:
    text = unfence(ask(job, f"Write the complete content of the .{ending} file the user wants, in plain text without Markdown."))
    if ending == "json":
        try:
            json.loads(text)
        except ValueError:
            raise CreationProblem("The AI's JSON had a mistake in it. Please try again.") from None
    return (text + "\n").encode("utf-8"), ""


def make_web(job: Job, ending: str) -> tuple[bytes, str]:
    html = unfence(ask(
        job, "Write one complete, modern, responsive web page as a single HTML file, with its CSS and any JavaScript inside. "
        "It can't load anything: no external links to fonts, scripts, styles or pictures. Draw what is needed with inline SVG "
        "and CSS. Everything on it must work.",
    ))
    start = re.search(r"<!doctype html|<html", html, re.I)
    if not start:
        raise CreationProblem("The AI didn't come back with a web page. Please try again.")
    html = html[start.start():]
    # The page may not send anything anywhere, whatever the AI wrote into it.
    rule = ("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; "
            "script-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; form-action 'none'\">")
    html, changed = re.subn(r"(<head[^>]*>)", lambda m: m[1] + '<meta charset="utf-8">' + rule, html, count=1, flags=re.I)
    if not changed:
        raise CreationProblem("The AI came back with a broken web page. Please try again.")
    title = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    return html.encode("utf-8"), " ".join(title[1].split()) if title else ""


# ------------------------------------------------------------
# Presentations
# ------------------------------------------------------------

def _check_slides(data: dict) -> dict:
    slides = []
    for slide in data["slides"][:60]:
        bullets = [str(line) for line in slide.get("bullets") or [] if str(line).strip()][:8]
        table = [[str(cell) for cell in row] for row in slide.get("table") or [] if row][:10]
        chart = None
        if slide.get("chart"):
            try:
                chart = pictures.check_chart(slide["chart"])
            except (ValueError, KeyError, TypeError, AttributeError):
                print("[CREATE] Left out a chart without usable numbers.")
        slides.append({"title": str(slide["title"]), "bullets": bullets, "table": table, "chart": chart,
                       "picture": str(slide.get("picture") or ""), "notes": str(slide.get("notes") or "")})
    if not slides:
        raise ValueError("no slides")
    return {"title": str(data["title"]), "subtitle": str(data.get("subtitle") or ""), "slides": slides}


def make_slides(job: Job, ending: str) -> tuple[bytes, str]:
    illustrated = bool(_PICTURES.search(job.request))
    deck = ask_json(
        job, 'Write a presentation as {"title": "...", "subtitle": "...", "slides": [{"title": "...", "bullets": ["..."], '
        '"chart": null, "table": null, ' + ('"picture": "", ' if illustrated else "") + '"notes": "what the speaker says"}]}. '
        "The title slide is made from title and subtitle, so don't repeat it. Use 6 to 10 slides unless the user says "
        "otherwise. Each slide makes one point, which is its title, with 3 to 5 bullets of at most 15 words. "
        "A table is rows of cells, the first being its header, of at most 5 columns and 7 rows. A chart is "
        + pictures.CHART_SHAPE + " Use at most one chart or table on a slide, and only for real content."
        + (f" For up to {MAX_PICTURES} slides, picture is a full visual description without words in it; else empty."
           if illustrated else ""), _check_slides,
    )
    return to_pptx(job, deck), deck["title"]


def to_pptx(job: Job, deck: dict) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR
    from pptx.util import Inches, Pt

    blue, ink, white = (RGBColor.from_string(color) for color in (_BLUE, "222222", "FFFFFF"))
    deck_file = Presentation()
    deck_file.slide_width, deck_file.slide_height = Inches(13.333), Inches(7.5)
    deck_file.core_properties.title = deck["title"][:250]
    deck_file.core_properties.author = ""
    title_layout, content_layout, title_only = (deck_file.slide_layouts[number] for number in (0, 1, 5))

    def place(shape, x, y, w, h):
        shape.left, shape.top, shape.width, shape.height = Inches(x), Inches(y), Inches(w), Inches(h)

    def style(paragraph, size, color, bold=False):
        paragraph.font.size, paragraph.font.color.rgb, paragraph.font.bold = Pt(size), color, bold

    def band(slide, x, y, w, h):
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        shape.fill.solid()
        shape.fill.fore_color.rgb = blue
        shape.line.fill.background()
        # Behind the text.
        slide.shapes._spTree.remove(shape._element)
        slide.shapes._spTree.insert(2, shape._element)

    first = deck_file.slides.add_slide(title_layout)
    band(first, 0, 0, 13.333, 7.5)
    first.shapes.title.text, first.placeholders[1].text = deck["title"], deck["subtitle"]
    place(first.shapes.title, 1, 2.1, 11.3, 1.9)
    place(first.placeholders[1], 1, 4.2, 11.3, 1.2)
    style(first.shapes.title.text_frame.paragraphs[0], 44 if len(deck["title"]) < 50 else 34, white, True)
    style(first.placeholders[1].text_frame.paragraphs[0], 22, white)

    drawn = 0
    for slide_data in deck["slides"]:
        job.check()
        image = pictures.chart_png(slide_data["chart"]) if slide_data["chart"] else None
        if image is None and slide_data["picture"] and drawn < MAX_PICTURES:
            drawn += 1
            try:
                image = pictures.picture(job, slide_data["picture"], 1280, 720)
            except CreationProblem:
                job.note("One picture couldn't be drawn, so I left it out.")
        bullets, table = slide_data["bullets"], slide_data["table"]
        slide = deck_file.slides.add_slide(content_layout if bullets else title_only)
        band(slide, 0, 0, 0.25, 7.5)
        place(slide.shapes.title, 0.8, 0.4, 11.8, 1.1)
        slide.shapes.title.text = plain(slide_data["title"])
        slide.shapes.title.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        heading = slide.shapes.title.text_frame.paragraphs[0]
        style(heading, 32 if len(slide_data["title"]) < 50 else 26, blue, True)
        heading.alignment = 1
        beside = bool(bullets) and (image is not None or bool(table))
        if bullets:
            body = slide.placeholders[1]
            place(body, 0.8, 1.7, 4.9 if beside else 11.8, 5.2)
            frame = body.text_frame
            frame.word_wrap = True
            size = (18 if sum(map(len, bullets)) < 330 else 15) if beside else (24 if sum(map(len, bullets)) < 420 else 20)
            for number, text in enumerate(bullets):
                paragraph = frame.paragraphs[0] if number == 0 else frame.add_paragraph()
                for piece, look in runs(text):
                    run = paragraph.add_run()
                    run.text, run.font.size, run.font.color.rgb = piece, Pt(size), ink
                    run.font.bold = look in ("bold", "both") or None
                paragraph.space_after = Pt(10)
        x, wide = (6.0, 6.8) if beside else (1.6, 10.1)
        if image is not None:
            slide.shapes.add_picture(io.BytesIO(image), Inches(x), Inches(1.9 if beside else 1.55), width=Inches(wide if beside else 9.9))
        elif table:
            columns = min(6, len(table[0]))
            grid = slide.shapes.add_table(len(table), columns, Inches(x), Inches(1.8), Inches(wide), Inches(0.5 * len(table))).table
            for row_number, row in enumerate(table):
                for column in range(columns):
                    cell = grid.cell(row_number, column)
                    cell.text = plain(row[column]) if column < len(row) else ""
                    style(cell.text_frame.paragraphs[0], 14, white if row_number == 0 else ink, row_number == 0)
                    if row_number == 0:
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = blue
        if slide_data["notes"]:
            slide.notes_slide.notes_text_frame.text = slide_data["notes"]
    out = io.BytesIO()
    deck_file.save(out)
    return out.getvalue()


# ------------------------------------------------------------
# Spreadsheets
# ------------------------------------------------------------

# A formula may only calculate: nothing that opens links, files or programs.
_UNSAFE = re.compile(r"[|\[]|https?:|\b(?:WEBSERVICE|HYPERLINK|IMAGE|FILTERXML|CALL|REGISTER|RTD|DDE|EXEC|CUBE\w*|STOCKHISTORY|IMPORT\w*)\b", re.I)


def _value(cell, formulas: bool):
    if cell is None or isinstance(cell, (int, float, bool)):
        return cell
    text = str(cell)
    if text.startswith("=") and formulas and not _UNSAFE.search(text):
        return text
    # In a CSV file, Excel would also run a text that starts like a formula.
    return "'" + text if text[:1] in "=@" or text[:1] in "+-" and re.search(r"[|(!]", text) else text


def _check_sheets(data: dict) -> dict:
    sheets = []
    for sheet in data["sheets"][:20]:
        rows = [list(row) for row in sheet["rows"] if isinstance(row, list)][:20_000]
        if rows:
            sheets.append({"name": str(sheet.get("name") or "Sheet"), "rows": rows, "formats": sheet.get("formats") or [],
                           "chart": sheet.get("chart") if isinstance(sheet.get("chart"), dict) else None})
    if not sheets:
        raise ValueError("no rows")
    return {"title": str(data.get("title") or sheets[0]["name"]), "sheets": sheets}


def make_sheet(job: Job, ending: str) -> tuple[bytes, str]:
    only = " There can be only one sheet, and values instead of formulas." if ending == "csv" else ""
    book = ask_json(
        job, 'Write a spreadsheet as {"title": "...", "sheets": [{"name": "...", "rows": [["Header", "Header"], ["text", 12.5]], '
        '"formats": ["text", "number", "money", "percent", "date"], "chart": {"type": "bar" | "line" | "pie", "title": "...", '
        '"label_column": 1, "value_columns": [2], "last_row": 9} or null}]}. The first row is the header. Numbers are numbers, '
        "not text; dates are text like 2027-01-31; percentages are fractions. Use Excel formulas such as \"=SUM(B2:B9)\" for "
        "everything that can be calculated, with correct cell addresses. formats has one entry per column. Add a chart only "
        "when it helps." + only, _check_sheets,
    )
    if ending == "csv":
        out = io.StringIO()
        csv.writer(out, lineterminator="\r\n").writerows(
            ["" if cell is None else _value(cell, False) for cell in row] for row in book["sheets"][0]["rows"]
        )
        return out.getvalue().encode("utf-8-sig"), book["title"]
    return to_xlsx(book), book["title"]


def to_xlsx(book: dict) -> bytes:
    from datetime import date

    from openpyxl import Workbook
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    workbook.remove(workbook.active)
    formats = {"number": "#,##0.##", "money": "#,##0.00", "percent": "0.0%", "date": "yyyy-mm-dd"}
    for data in book["sheets"]:
        sheet = workbook.create_sheet(re.sub(r"[\[\]:*?/\\']", " ", data["name"])[:31].strip() or "Sheet")
        wide = max(map(len, data["rows"]))
        for row_number, row in enumerate(data["rows"], 1):
            for column, raw in enumerate(row, 1):
                value = raw if raw is None or isinstance(raw, (int, float)) else str(raw)
                wanted = data["formats"][column - 1] if column <= len(data["formats"]) else ""
                if isinstance(value, str):
                    if value.startswith("=") and not _UNSAFE.search(value):
                        pass
                    elif wanted == "date" and re.fullmatch(r"\d{4}-\d\d-\d\d", value):
                        try:
                            value = date.fromisoformat(value)
                        except ValueError:
                            pass
                cell = sheet.cell(row_number, column)
                cell.value = value
                if isinstance(value, str) and value.startswith("=") and _UNSAFE.search(value):
                    cell.data_type = "s"
                if row_number == 1:
                    cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor=_BLUE)
                    cell.alignment = Alignment(vertical="center", wrap_text=True)
                else:
                    if wanted in formats and not (isinstance(value, str) and not value.startswith("=")):
                        cell.number_format = formats[wanted] if not (wanted == "number" and isinstance(value, int)) else "#,##0"
                    if isinstance(value, str) and len(value) > 50:
                        cell.alignment = Alignment(wrap_text=True, vertical="top")
        for column in range(1, wide + 1):
            longest = max((len(str(row[column - 1])) for row in data["rows"]
                           if len(row) >= column and row[column - 1] is not None and not str(row[column - 1]).startswith("=")), default=8)
            sheet.column_dimensions[get_column_letter(column)].width = max(11, min(55, longest + 4))
        sheet.freeze_panes = "A2"
        chart = data["chart"]
        if chart:
            try:
                made = {"line": LineChart, "pie": PieChart}.get(chart.get("type"), BarChart)()
                last = min(int(chart.get("last_row") or len(data["rows"])), len(data["rows"]))
                made.title = str(chart.get("title") or "")
                for column in chart["value_columns"]:
                    made.add_data(Reference(sheet, min_col=int(column), min_row=1, max_row=last), titles_from_data=True)
                made.set_categories(Reference(sheet, min_col=int(chart["label_column"]), min_row=2, max_row=last))
                made.width, made.height = 20, 11
                for number, one in enumerate(made.series):
                    color = pictures.COLORS[number % 8][1:]
                    if chart.get("type") == "line":
                        one.graphicalProperties.line.solidFill = color
                        one.smooth = False
                    elif chart.get("type") != "pie":
                        one.graphicalProperties.solidFill = color
                if chart.get("type") != "pie":
                    made.x_axis.delete = made.y_axis.delete = False
                    if len(made.series) == 1:
                        made.legend = None
                sheet.add_chart(made, f"{get_column_letter(wide + 2)}2")
            except (ValueError, KeyError, TypeError) as error:
                print(f"[CREATE] Left out a chart: {type(error).__name__}")
    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue()
