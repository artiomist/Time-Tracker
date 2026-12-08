"""Invoice rendering: Excel (.xlsx) and PDF from a self-contained snapshot dict.

Nothing about the issuer or the client is hardcoded here. Everything printed comes from the snapshot
(built in main.py from the invoice settings, the company/project and the entries). Only the fixed
labels (INVOICE, DATE, HOURS ...) live here, in English and French.

snapshot = {
  "number": "1599", "language": "en"|"fr", "invoice_date": "YYYY-MM-DD", "currency": "CAD",
  "from": {"name", "tagline", "address", "website", "email", "phone"},
  "to":   {"person", "company", "address"},
  "texts": {"comments", "payment", "contact", "thanks"},
  "lines": [{"date", "description", "hours", "rate", "total"}],
  "total_hours": 2.0, "total_amount": 60.0,
  # optional (invoices made with "Add TPS/TVQ for Quebec" on; absent = no tax lines):
  "taxes": [{"label": "TPS", "rate": 5.0, "amount": 3.0, "number": "123456789"}, {"label": "TVQ", "rate": 9.975, "amount": 5.99}],
  # ("number" is the issuer's tax number, optional: with it the line reads "TPS 5% (123456789)")
  "grand_total": 68.99,
}
"""
import math
import re
from datetime import date as date_cls
from pathlib import Path
from xml.sax.saxutils import escape

LABELS = {
    "en": {"invoice": "INVOICE", "date": "DATE:", "number": "INVOICE #", "bill_to": "Bill to:",
           "comments": "Comments:", "c_date": "DATE", "c_desc": "DESCRIPTION", "c_hours": "HOURS",
           "c_rate": "RATE / HOUR", "c_amount": "AMOUNT", "total": "TOTAL", "subtotal": "SUB-TOTAL", "grand": "TOTAL", "page": "Page"},
    "fr": {"invoice": "FACTURE", "date": "DATE :", "number": "FACTURE n°", "bill_to": "Facturer à :",
           "comments": "Commentaires :", "c_date": "DATE", "c_desc": "DESCRIPTION", "c_hours": "HEURES",
           "c_rate": "PRIX / HEURE", "c_amount": "PRIX", "total": "TOTAL", "subtotal": "SOUS-TOTAL", "grand": "TOTAL", "page": "Page"},
}
LANGUAGES = tuple(LABELS)


def labels(lang):
    return LABELS.get(lang, LABELS["en"])


def num(v, lang, digits=2):
    """1234.5 -> '1,234.50' (en) or '1 234,50' (fr, non-breaking space)."""
    s = f"{v:,.{digits}f}"
    if lang == "fr":
        s = s.replace(",", "\u00a0").replace(".", ",")
    return s


def lines_of(text):
    return [ln.strip() for ln in (text or "").replace("\r", "").split("\n") if ln.strip()]


# The only formulas this file writes. Any other text starting with "=" (a comment, a company name...) is user
# data and must stay text, or Excel would run it as a formula (formula injection).
_OWN_FORMULA = re.compile(r"^=(SUM\([CE]\d+:[CE]\d+\)|ROUND\(E\d+\*(D\d+|\d+(\.\d+)?),2\)|E\d+(\+E\d+)*)$")


def lock_text_cells(ws):
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.value.startswith("=") and not _OWN_FORMULA.match(c.value):
                c.data_type = "s"


def total_label(snap):
    """The row under the lines: SUB-TOTAL / SOUS-TOTAL when taxes follow it, plain TOTAL otherwise."""
    lb = labels(snap["language"])
    return lb["subtotal"] if snap.get("taxes") else lb["total"]


def amount_label(snap):
    lb = labels(snap["language"])
    return lb["c_amount"] + (f" ({snap['currency']})" if snap.get("currency") else "")


def issuer_lines(snap):
    f = snap["from"]
    return [f["name"]] + lines_of(f.get("tagline")) + lines_of(f.get("address")) + \
        lines_of(f.get("website")) + lines_of(f.get("email")) + lines_of(f.get("phone"))


def client_lines(snap):
    t = snap["to"]
    return lines_of(t.get("person")) + lines_of(t.get("company")) + lines_of(t.get("address"))


def pct(rate, lang):
    """5.0 -> '5 %' / '5%', 9.975 -> '9,975 %' (fr) / '9.975%' (en)."""
    s = f"{rate:.3f}".rstrip("0").rstrip(".")
    if lang == "fr":
        return s.replace(".", ",") + "\u00a0%"
    return s + "%"


def tax_label(t, lang):
    """'TPS 5% (123456789)' when the tax has a number, else None (the plain label and rate column are used)."""
    num = (t.get("number") or "").strip()
    return f"{t['label']} {pct(t['rate'], lang)} ({num})" if num else None


def footer_blocks(snap):
    t = snap.get("texts", {})
    return [t[k].strip() for k in ("payment", "contact", "thanks") if (t.get(k) or "").strip()]


# ------------------------------------------------------------------ Excel
def build_xlsx(snap, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.properties import PageSetupProperties

    lang = snap["language"]
    lb = labels(lang)
    wb = Workbook()
    ws = wb.active
    ws.title = lb["invoice"].capitalize()
    FONT = "Arial"
    f_norm = Font(name=FONT, size=10)
    f_bold = Font(name=FONT, size=10, bold=True)
    f_big = Font(name=FONT, size=16, bold=True)
    f_title = Font(name=FONT, size=20, bold=True, color="2F6FED")
    f_head = Font(name=FONT, size=10, bold=True, color="FFFFFF")
    fill_head = PatternFill("solid", start_color="2F6FED")
    fill_total = PatternFill("solid", start_color="EEF2FB")
    thin = Side(style="thin", color="BBBBBB")
    wrap_top = Alignment(wrap_text=True, vertical="top")

    for col, w in zip("ABCDE", (16, 54, 10, 14, 16)):
        ws.column_dimensions[col].width = w

    # Issuer block (left) and invoice title / date / number (right)
    issuer = issuer_lines(snap)
    for i, text in enumerate(issuer):
        c = ws.cell(row=1 + i, column=1, value=text)
        c.font = f_big if i == 0 else f_norm
    ws.row_dimensions[1].height = 24
    t = ws.cell(row=1, column=5, value=lb["invoice"])
    t.font, t.alignment = f_title, Alignment(horizontal="right", vertical="center")
    for r, (k, v) in enumerate([(lb["date"], None), (lb["number"], snap["number"])], start=3):
        ws.cell(row=r, column=4, value=k).font = f_bold
        ws.cell(row=r, column=4).alignment = Alignment(horizontal="right")
        cell = ws.cell(row=r, column=5)
        if v is None:
            cell.value = date_cls.fromisoformat(snap["invoice_date"])
            cell.number_format = "yyyy-mm-dd"
        else:
            cell.value = v
        cell.font, cell.alignment = f_norm, Alignment(horizontal="right")

    row = max(len(issuer), 4) + 2

    # Bill to
    ws.cell(row=row, column=1, value=lb["bill_to"]).font = f_bold
    for i, text in enumerate(client_lines(snap)):
        ws.cell(row=row + i, column=2, value=text).font = f_bold if i == 0 else f_norm
    row += max(len(client_lines(snap)), 1) + 1

    # Comments
    comment_lines = lines_of(snap.get("texts", {}).get("comments"))
    if comment_lines:
        ws.cell(row=row, column=1, value=lb["comments"]).font = f_bold
        for i, text in enumerate(comment_lines):
            ws.cell(row=row + i, column=2, value=text).font = f_norm
        row += len(comment_lines) + 1

    # Table
    head = [lb["c_date"], lb["c_desc"], lb["c_hours"], lb["c_rate"], amount_label(snap)]
    for col, text in enumerate(head, start=1):
        c = ws.cell(row=row, column=col, value=text)
        c.font, c.fill = f_head, fill_head
        c.alignment = Alignment(horizontal="left" if col <= 2 else "right", vertical="center")
    ws.row_dimensions[row].height = 20
    first = row + 1
    for i, ln in enumerate(snap["lines"]):
        r = first + i
        ws.cell(row=r, column=1, value=date_cls.fromisoformat(ln["date"])).number_format = "yyyy-mm-dd"
        ws.cell(row=r, column=2, value=ln["description"]).alignment = wrap_top
        ws.cell(row=r, column=3, value=ln["hours"]).number_format = "0.00"
        ws.cell(row=r, column=4, value=ln["rate"]).number_format = "#,##0.00"
        ws.cell(row=r, column=5, value=f"=ROUND(C{r}*D{r},2)").number_format = "#,##0.00"
        for col in range(1, 6):
            c = ws.cell(row=r, column=col)
            c.font = f_norm
            c.border = Border(bottom=thin)
            if col != 2:
                c.alignment = Alignment(vertical="top", horizontal="left" if col == 1 else "right")
        ws.row_dimensions[r].height = max(15, 13 * math.ceil(max(1, len(ln["description"])) / 58))
    last = first + max(len(snap["lines"]), 1) - 1
    tr = last + 1
    ws.cell(row=tr, column=2, value=total_label(snap)).alignment = Alignment(horizontal="right")
    ws.cell(row=tr, column=3, value=f"=SUM(C{first}:C{last})").number_format = "0.00"
    ws.cell(row=tr, column=5, value=f"=SUM(E{first}:E{last})").number_format = "#,##0.00"
    for col in range(1, 6):
        c = ws.cell(row=tr, column=col)
        c.font, c.fill = f_bold, fill_total
        c.border = Border(top=Side(style="medium", color="2F6FED"))
        if col >= 3:
            c.alignment = Alignment(horizontal="right")
    row = tr + 2

    # Optional taxes (Quebec TPS / TVQ), straight under the total: rate in column D, amount = ROUND(total * rate, 2)
    taxes = snap.get("taxes") or []
    if taxes:
        tax_rows = []
        for i, t in enumerate(taxes):
            r = tr + 1 + i
            tax_rows.append(r)
            tl = tax_label(t, lang)
            if tl:  # with a tax number the rate is part of the label, so the formula carries it
                ws.cell(row=r, column=2, value=tl).alignment = Alignment(horizontal="right")
                ws.cell(row=r, column=5, value=f"=ROUND(E{tr}*{round(t['rate'] / 100, 6)},2)").number_format = "#,##0.00"
            else:
                ws.cell(row=r, column=2, value=t["label"]).alignment = Alignment(horizontal="right")
                rate = ws.cell(row=r, column=4, value=round(t["rate"] / 100, 6))
                rate.number_format = "0%" if abs(t["rate"] - round(t["rate"])) < 1e-9 else "0.000%"
                ws.cell(row=r, column=5, value=f"=ROUND(E{tr}*D{r},2)").number_format = "#,##0.00"
            for col in range(1, 6):
                c = ws.cell(row=r, column=col)
                c.font = f_norm
                if col >= 3:
                    c.alignment = Alignment(horizontal="right")
        gr = tr + 1 + len(taxes)
        ws.cell(row=gr, column=2, value=lb["grand"]).alignment = Alignment(horizontal="right")
        ws.cell(row=gr, column=5, value=f"=E{tr}+" + "+".join(f"E{r}" for r in tax_rows)).number_format = "#,##0.00"
        for col in range(1, 6):
            c = ws.cell(row=gr, column=col)
            c.font, c.fill = f_bold, fill_total
            c.border = Border(top=Side(style="medium", color="2F6FED"))
            if col >= 3:
                c.alignment = Alignment(horizontal="right")
        row = gr + 2

    # Footer texts
    for block in footer_blocks(snap):
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
        c = ws.cell(row=row, column=1, value=block)
        c.font, c.alignment = f_norm, Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[row].height = 14 * max(1, sum(math.ceil(max(1, len(x)) / 105) for x in block.split("\n")))
        row += 2

    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_margins.left = ws.page_margins.right = 0.6
    ws.sheet_view.showGridLines = False
    lock_text_cells(ws)
    wb.calculation.fullCalcOnLoad = True  # totals are formulas: Excel computes them when the file opens
    wb.save(path)


# ------------------------------------------------------------------ PDF
_FONT_CACHE = {}


def _pdf_fonts():
    """(regular, bold) font names. Prefer a system Unicode TrueType font (Cyrillic, Polish ... names),
    fall back to the built-in Helvetica, which covers French and other Western European text."""
    if "v" in _FONT_CACHE:
        return _FONT_CACHE["v"]
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pairs = [
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
        ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ]
    result = ("Helvetica", "Helvetica-Bold")
    for reg, bold in pairs:
        if Path(reg).is_file() and Path(bold).is_file():
            try:
                pdfmetrics.registerFont(TTFont("TT-Regular", reg))
                pdfmetrics.registerFont(TTFont("TT-Bold", bold))
                result = ("TT-Regular", "TT-Bold")
                break
            except Exception:
                continue
    _FONT_CACHE["v"] = result
    return result


def pdf_font_info():
    return "Unicode system font" if _pdf_fonts()[0] != "Helvetica" else "built-in Helvetica (Western European text only)"


def build_pdf(snap, path):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    lang = snap["language"]
    lb = labels(lang)
    reg, bold = _pdf_fonts()
    accent = colors.HexColor("#2F6FED")
    st = ParagraphStyle("n", fontName=reg, fontSize=9.5, leading=13)
    st_b = ParagraphStyle("b", parent=st, fontName=bold)
    st_big = ParagraphStyle("big", parent=st, fontName=bold, fontSize=16, leading=20)
    st_title = ParagraphStyle("t", parent=st, fontName=bold, fontSize=22, leading=26, textColor=accent, alignment=2)
    st_r = ParagraphStyle("r", parent=st, alignment=2)
    st_rb = ParagraphStyle("rb", parent=st_r, fontName=bold)
    st_h = ParagraphStyle("h", parent=st_b, textColor=colors.white, fontSize=8.5)
    st_hr = ParagraphStyle("hr", parent=st_h, alignment=2)

    def para(text, style=st):
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    story = []
    issuer = issuer_lines(snap)
    left = [Paragraph(escape(issuer[0]), st_big)] + [para(x) for x in issuer[1:]]
    right = [Paragraph(lb["invoice"], st_title), Spacer(1, 8),
             Paragraph(f"<b>{escape(lb['date'])}</b> {snap['invoice_date']}", st_r),
             Paragraph(f"<b>{escape(lb['number'])}</b> {escape(snap['number'])}", st_r)]
    head = Table([[left, right]], colWidths=[3.6 * inch, 3.4 * inch])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story += [head, Spacer(1, 18)]

    cl = client_lines(snap)
    blocks = [[Paragraph(escape(lb["bill_to"]), st_b),
               [Paragraph(escape(cl[0]), st_b)] + [para(x) for x in cl[1:]] if cl else ""]]
    comment_lines = lines_of(snap.get("texts", {}).get("comments"))
    if comment_lines:
        blocks.append([Paragraph(escape(lb["comments"]), st_b), [para(x) for x in comment_lines]])
    info = Table(blocks, colWidths=[1.45 * inch, 5.55 * inch])
    info.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    story += [info, Spacer(1, 6)]

    data = [[Paragraph(lb["c_date"], st_h), Paragraph(lb["c_desc"], st_h), Paragraph(lb["c_hours"], st_hr),
             Paragraph(lb["c_rate"], st_hr), Paragraph(escape(amount_label(snap)), st_hr)]]
    for ln in snap["lines"]:
        data.append([Paragraph(ln["date"], st), para(ln["description"]), Paragraph(num(ln["hours"], lang), st_r),
                     Paragraph(num(ln["rate"], lang), st_r), Paragraph(num(ln["total"], lang), st_r)])
    data.append([Paragraph("", st), Paragraph(total_label(snap), st_rb), Paragraph(num(snap["total_hours"], lang), st_rb),
                 Paragraph("", st), Paragraph(num(snap["total_amount"], lang), st_rb)])
    total_idx = len(data) - 1  # the TOTAL row
    taxes = snap.get("taxes") or []
    for t in taxes:  # Quebec TPS / TVQ, straight under the total
        tl = tax_label(t, lang)
        data.append([Paragraph("", st), Paragraph(escape(tl or t["label"]), st_r), Paragraph("", st),
                     Paragraph("" if tl else escape(pct(t["rate"], lang)), st_r), Paragraph(num(t["amount"], lang), st_r)])
    if taxes:
        data.append([Paragraph("", st), Paragraph(escape(lb["grand"]), st_rb), Paragraph("", st),
                     Paragraph("", st), Paragraph(num(snap["grand_total"], lang), st_rb)])
    n = len(data)
    last = n - 1
    table = Table(data, colWidths=[0.95 * inch, 2.6 * inch, 0.95 * inch, 1.3 * inch, 1.2 * inch], repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), accent),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 1), (-1, total_idx - 2), 0.4, colors.HexColor("#BBBBBB")),
        ("LINEABOVE", (0, total_idx), (-1, total_idx), 1.2, accent),
        ("BACKGROUND", (0, total_idx), (-1, total_idx), colors.HexColor("#EEF2FB")),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if taxes:
        style += [("LINEABOVE", (0, last), (-1, last), 1.2, accent),
                  ("BACKGROUND", (0, last), (-1, last), colors.HexColor("#EEF2FB"))]
    table.setStyle(TableStyle(style))
    story += [table, Spacer(1, 18)]
    for block in footer_blocks(snap):
        story += [para(block), Spacer(1, 8)]

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(reg, 8)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawRightString(letter[0] - 0.75 * inch, 0.5 * inch,
                               f"{snap['from']['name']} · {lb['invoice']} {snap['number']} · {lb['page']} {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(str(path), pagesize=letter, leftMargin=0.75 * inch, rightMargin=0.75 * inch,
                      topMargin=0.75 * inch, bottomMargin=0.8 * inch,
                      title=f"{lb['invoice']} {snap['number']}", author=snap["from"]["name"]).build(
        story, onFirstPage=footer, onLaterPages=footer)


def safe_name(s):
    s = re.sub(r"[^\w\-]+", "_", s, flags=re.UNICODE).strip("_")
    return s or "invoice"
