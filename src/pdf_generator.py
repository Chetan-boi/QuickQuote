import math
import os
import sys
from reportlab.lib.utils import ImageReader
from datetime import datetime, timedelta
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
import database
import pincode_lookup

# Color Scheme matching User Customization
PRIMARY_COLOR = colors.HexColor("#EC1C35")  # Bright Red
BORDER_COLOR = colors.HexColor("#7F7F7F")  # Slate Grey Border
LIGHT_BG = colors.HexColor("#F2F2F2")  # Light Grey
ALERT_RED = colors.HexColor("#EC1C35")  # Highlight Red
TEXT_DARK = colors.HexColor("#1A1A1A")

# Font size (points) and bold flag per document section. Overridable from
# config.json under "pdf_style", e.g. {"items": {"size": 9, "bold": true},
# "font_scale": 1.1} - font_scale multiplies every size at once.
STYLE_DEFAULTS = {
    "company_name":   {"size": 13.0, "bold": True},
    "sender":         {"size": 7.5, "bold": False},
    "section_header": {"size": 9.0, "bold": True},
    "details":        {"size": 8.0, "bold": False},
    "table_header":   {"size": 8.0, "bold": True},
    "items":          {"size": 8.0, "bold": False},
    "terms":          {"size": 8.0, "bold": False},
    "totals":         {"size": 8.0, "bold": False},
}


def _style_spec(config, section):
    """(font size, bold) for a section, after config overrides and font_scale."""
    defaults = STYLE_DEFAULTS[section]
    style_cfg = config.get("pdf_style") or {}
    override = style_cfg.get(section) or {}
    try:
        scale = float(style_cfg.get("font_scale", 1.0) or 1.0)
    except (TypeError, ValueError):
        scale = 1.0
    try:
        size = float(override.get("size", defaults["size"])) * scale
    except (TypeError, ValueError):
        size = defaults["size"] * scale
    return max(4.0, size), bool(override.get("bold", defaults["bold"]))


def _font(bold):
    return "Helvetica-Bold" if bold else "Helvetica"


def _leading(size):
    return round(size * 1.25, 2)


def num_to_words(number):
    """Simple number to English words converter for totals."""
    units = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
             "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    number = int(round(number))
    if number == 0:
        return "Zero"

    def helper(n):
        if n < 20:
            return units[n]
        elif n < 100:
            return tens[n // 10] + (" " + units[n % 10] if n % 10 != 0 else "")
        elif n < 1000:
            return units[n // 100] + " Hundred" + (" and " + helper(n % 100) if n % 100 != 0 else "")
        elif n < 100000:
            return helper(n // 1000) + " Thousand" + (" " + helper(n % 1000) if n % 1000 != 0 else "")
        elif n < 10000000:
            return helper(n // 100000) + " Lakh" + (" " + helper(n % 100000) if n % 100000 != 0 else "")
        else:
            return helper(n // 10000000) + " Crore" + (" " + helper(n % 10000000) if n % 10000000 != 0 else "")

    return helper(number) + " Only"

class NumberedCanvas(canvas.Canvas):
    """Canvas for adding page numbers dynamically."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_number(num_pages)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)

    def draw_page_number(self, page_count):
        self.saveState()
        self.setFont("Helvetica", 9)
        self.setFillColor(TEXT_DARK)
        page_text = f"{self._pageNumber}"
        self.drawCentredString(288, 20, page_text)
        self.restoreState()

def generate_quotation_pdf(company, quotation_number, date_created, items, total_amount, branch=None):
    """
    Generates a Quotation PDF mirroring the sample layout with bank details and logo in the top right.

    `branch` is the issuing branch record: its address, GSTIN, phone, email and
    website are printed in the sender header, and its GSTIN decides whether the
    supply is intrastate (CGST + SGST) or interstate (IGST). It falls back to the
    default branch, then to the legacy company_settings record.
    """
    config = database.load_config()
    if getattr(sys,'frozen',False):
        project_dir=os.path.dirname(sys.executable)
    else:
        project_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # "output_directory" may be relative to the project (the default) or an
    # absolute path, so quotations can be written straight to a shared drive.
    configured_dir = (config.get("output_directory") or "generated_quotations").strip()
    output_dir = (configured_dir if os.path.isabs(configured_dir)
                  else os.path.join(project_dir, configured_dir))
    os.makedirs(output_dir, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    pdf_filename = f"Quote_{quotation_number}_{timestamp}.pdf"
    pdf_path = os.path.join(output_dir, pdf_filename)

    # Page setup
    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )

    styles = getSampleStyleSheet()

    # Custom Typography styles, sized from config.json's "pdf_style" section.
    size, bold = _style_spec(config, 'company_name')
    style_sender_title = ParagraphStyle(
        'SenderTitle',
        parent=styles['Normal'],
        fontName=_font(bold),
        fontSize=size,
        leading=_leading(size),
        textColor=PRIMARY_COLOR
    )

    size, bold = _style_spec(config, 'sender')
    style_sender_text = ParagraphStyle(
        'SenderText',
        parent=styles['Normal'],
        fontName=_font(bold),
        fontSize=size,
        leading=_leading(size),
        textColor=TEXT_DARK
    )

    size, bold = _style_spec(config, 'section_header')
    style_sec_header = ParagraphStyle(
        'SectionHeader',
        parent=styles['Normal'],
        fontName=_font(bold),
        fontSize=size,
        leading=_leading(size),
        textColor=TEXT_DARK,
        alignment=1
    )

    size, bold = _style_spec(config, 'details')
    style_cell_label = ParagraphStyle(
        'CellLabel',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',   # labels are always bold
        fontSize=size,
        leading=_leading(size),
        textColor=TEXT_DARK
    )

    style_cell_val = ParagraphStyle(
        'CellVal',
        parent=styles['Normal'],
        fontName=_font(bold),
        fontSize=size,
        leading=_leading(size),
        textColor=TEXT_DARK
    )

    size, bold = _style_spec(config, 'table_header')
    style_th = ParagraphStyle(
        'TableHeader',
        parent=styles['Normal'],
        fontName=_font(bold),
        fontSize=size,
        leading=_leading(size),
        textColor=colors.white,
        alignment=1
    )

    size, bold = _style_spec(config, 'items')
    style_td = ParagraphStyle(
        'TableCell',
        parent=styles['Normal'],
        fontName=_font(bold),
        fontSize=size,
        leading=_leading(size),
        textColor=TEXT_DARK
    )

    size, bold = _style_spec(config, 'terms')
    style_terms = ParagraphStyle(
        'TermsCell',
        parent=style_td,
        fontName=_font(bold),
        fontSize=size,
        leading=_leading(size)
    )

    # Numeric columns of the items table follow the 'items' size.
    style_td_right = ParagraphStyle(
        'TableCellRight',
        parent=style_td,
        alignment=2
    )

    # The totals block is sized independently of the line items.
    size, bold = _style_spec(config, 'totals')
    style_totals_right = ParagraphStyle(
        'TotalsRight',
        parent=style_td,
        fontName=_font(bold),
        fontSize=size,
        leading=_leading(size),
        alignment=2
    )

    style_td_bold_right = ParagraphStyle(
        'TotalsBoldRight',
        parent=style_totals_right,
        fontName='Helvetica-Bold',   # summary rows are always bold
    )

    story = []

    # Fetch Our Company details from DB
    our_company = database.get_company_settings()
    if not our_company:
        our_company = {
            "name": "MY COMPANY NAME",
            "address": "123 Business Street, Suite 100, City, State, Country - 000000",
            "gstin": "22AAAAA0000A1Z5",
            "pan": "AAAAA0000A",
            "cin": "L00000XX0000XXX000000",
            "phone": "+91 9999999999",
            "email": "contact@mycompany.com",
            "web": "www.mycompany.com"
        }

    # Branch-specific issuer details. PAN and CIN stay company-level - a company
    # has one of each - while address, GSTIN, phone, email and web are per branch.
    if branch is None:
        branch = database.get_default_branch()

    if branch:
        issuer_address = database.format_branch_address(branch)
        issuer_gstin = branch.get('gstin', '')
        issuer_phone = branch.get('phone', '')
        issuer_email = branch.get('email', '')
        issuer_web = branch.get('web', '')
        issuer_label = branch.get('name') or "Regd. Office"
    else:
        issuer_address = our_company['address']
        issuer_gstin = our_company['gstin']
        issuer_phone = our_company['phone']
        issuer_email = our_company['email']
        issuer_web = our_company['web']
        issuer_label = "Regd. Office"

    # --- 1. SENDER HEADER & LOGO (LOGO ON TOP RIGHT) ---
    logo_img = None
    logo_path = os.path.join(project_dir, "resource", "logo.jpg")
    if os.path.exists(logo_path):
        try:
            # Read original image dimensions
            img_reader = ImageReader(logo_path)
            orig_width, orig_height = img_reader.getSize()

            # Define maximum bounds
            max_width = 1.5 * inch
            max_height = 2 * inch

        # Calculate aspect ratio scaling
            aspect = orig_height / orig_width
            if orig_width / max_width > orig_height / max_height:
             width = max_width
             height = width * aspect
            else:
             height = max_height
             width = height / aspect

            logo_img = Image(logo_path, width=width, height=height)
        except Exception:
            logo_img = None


    identity_bits = " | ".join(
        f"{label}: {value}" for label, value in (
            ("GSTIN", issuer_gstin), ("PAN", our_company['pan']), ("CIN", our_company['cin'])
        ) if value
    )
    contact_bits = " | ".join(
        f"{label}: {value}" for label, value in (
            ("Sales", issuer_phone), ("Email", issuer_email), ("Web", issuer_web)
        ) if value
    )

    sender_html = f"""
    {issuer_label}: {issuer_address.replace(chr(10), '<br/>')}<br/>
    {identity_bits}<br/>
    {contact_bits}
    """

    header_title_p = Paragraph(f"<b>{our_company['name']}</b>", style_sender_title)
    header_text_p = Paragraph(sender_html, style_sender_text)

    if logo_img:
        # Col 0: Text Details (width 5.7 * inch), Col 1: Logo Image (width 1.8 * inch)
        header_table = Table(
            [[header_title_p, logo_img],
             [header_text_p, ""]],
            colWidths=[5.7 * inch, 1.8 * inch]
        )
        header_table.setStyle(TableStyle([
            ('SPAN', (1,0), (1,1)),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('ALIGN', (1,0), (1,1), 'RIGHT'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 1),
            ('TOPPADDING', (0,0), (-1,-1), 1),
        ]))
    else:
        header_table = Table(
            [[header_title_p],
             [header_text_p]],
            colWidths=[7.5 * inch]
        )
        header_table.setStyle(TableStyle([
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 1),
            ('TOPPADDING', (0,0), (-1,-1), 1),
        ]))

    story.append(header_table)
    story.append(Spacer(1, 5))

    # --- 2. "QUOTATION" BANNER ---
    banner_table = Table([[Paragraph("<b>Q U O T A T I O N</b>", ParagraphStyle('Banner', parent=style_th, fontSize=11, leading=13))]], colWidths=[7.5 * inch])
    banner_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), PRIMARY_COLOR),
        ('ALIGN', (0,0), (-1,-1), 'CENTER'),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
    ]))
    story.append(banner_table)
    story.append(Spacer(1, 5))

    # --- 3. TO (BUYER DETAILS) & QUOTATION DETAILS SIDE-BY-SIDE ---
    try:
        dt = datetime.strptime(date_created, "%Y-%m-%d")
    except:
        dt = datetime.now()
    valid_until_days = int(config.get("valid_until_days", 30))
    valid_dt = dt + timedelta(days=valid_until_days)
    # "date_display_format" is a strftime pattern. A bad pattern must not cost the
    # user their quotation, so fall back to the previous hardcoded format.
    date_fmt = config.get("date_display_format") or "%d-%b-%Y"
    try:
        valid_until_str = valid_dt.strftime(date_fmt)
        formatted_date = dt.strftime(date_fmt)
    except (ValueError, TypeError):
        valid_until_str = valid_dt.strftime("%d-%b-%Y")
        formatted_date = dt.strftime("%d-%b-%Y")

    # Buyer block. The structured address columns are the source of truth;
    # format_company_address() falls back to the legacy free-text `address` for
    # rows that predate them, so both old and new client records print.
    buyer_address = database.format_company_address(company).replace("\n", "<br/>")
    buyer_state = (company.get('state') or "").strip()
    buyer_state_code = (company.get('state_code') or "").strip()
    if buyer_state and buyer_state_code:
        state_line = f"{buyer_state} ({buyer_state_code})"
    else:
        state_line = buyer_state or buyer_state_code
    # Place of supply drives the GST treatment, so fall back to the buyer's own
    # state rather than leaving the cell blank.
    place_of_supply = (company.get('place_of_supply') or "").strip() or state_line

    # --- GST treatment: decided once here, used by both the totals table and the
    # terms text so the two can never contradict each other on the same page.
    # Same state as the issuing branch -> CGST + SGST; different state -> IGST.
    # The buyer's GSTIN outranks the typed state name (it is the legal record),
    # and Place of Supply outranks the buyer's own address, which is what the GST
    # rules say decides the treatment.
    seller_state_code = (pincode_lookup.state_code_from_gstin(issuer_gstin)
                         or (branch.get('state_code') if branch else "") or "")
    buyer_state_code_effective = (
        pincode_lookup.state_code_from_place_of_supply(place_of_supply)
        or pincode_lookup.state_code_from_gstin(company.get('gstin', ''))
        or buyer_state_code
    )
    supply = pincode_lookup.supply_type(buyer_state_code_effective, seller_state_code)
    # An unknown state on either side must not silently become a 50/50 CGST+SGST
    # split - IGST is the safe default, and it is what the pre-branch behaviour did.
    is_intrastate = (supply == "Intrastate")

    buyer_table_data = [
        [Paragraph("M/s. (Company Name)", style_cell_label), Paragraph(company['name'], style_cell_val)],
        [Paragraph("Address", style_cell_label), Paragraph(buyer_address, style_cell_val)],
        [Paragraph("Buyer GSTIN", style_cell_label), Paragraph(company.get('gstin', ''), style_cell_val)],
        [Paragraph("State / Code", style_cell_label), Paragraph(state_line, style_cell_val)],
        [Paragraph("Kind Attn.", style_cell_label), Paragraph(company['contact_person'], style_cell_val)],
        [Paragraph("Phone / Email", style_cell_label), Paragraph(company['contact_number'], style_cell_val)],
        [Paragraph("Place of Supply", style_cell_label), Paragraph(place_of_supply, style_cell_val)]
    ]
    buyer_table = Table(buyer_table_data, colWidths=[1.3 * inch, 2.4 * inch])
    buyer_table.setStyle(TableStyle([
        ('GRID', (0,0), (-1,-1), 0.5, BORDER_COLOR),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 3),
    ]))

    details_table_data = [
        [Paragraph("Quotation No.", style_cell_label), Paragraph(quotation_number, style_cell_val)],
        [Paragraph("Quotation Date", style_cell_label), Paragraph(formatted_date, style_cell_val)],
        [Paragraph("Valid Until", style_cell_label), Paragraph(valid_until_str, style_cell_val)],
        [Paragraph("Enquiry Date", style_cell_label), Paragraph(formatted_date, style_cell_val)],
        [Paragraph("Quotation Prepared By", style_cell_label), Paragraph("SALES TEAM", style_cell_val)]
    ]
    details_table = Table(details_table_data, colWidths=[1.4 * inch, 2.25 * inch])
    details_table.setStyle(TableStyle([
        ('GRID', (0,0), (-1,-1), 0.5, BORDER_COLOR),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
    ]))

    master_details_data = [
        [Paragraph("<b>TO (BUYER DETAILS)</b>", style_sec_header), Paragraph("<b>QUOTATION DETAILS</b>", style_sec_header)],
        [buyer_table, details_table]
    ]

    master_details_table = Table(master_details_data, colWidths=[3.72 * inch, 3.78 * inch])
    master_details_table.setStyle(TableStyle([
        ('GRID', (0,0), (-1,-1), 1, BORDER_COLOR),
        ('BACKGROUND', (0,0), (-1,0), LIGHT_BG),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('TOPPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 0),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
    ]))
    story.append(master_details_table)
    story.append(Spacer(1, 5))

    # --- 4. SUBJECT & SALUTATION ---
    item_type = items[0]['item_type'] if items else "Goods"
    subject_fmt = config.get("subject_line_format", "Sub: Quotation for supply of {item_type} - as per your enquiry")
    try:
        sub_desc = subject_fmt.format(item_type=item_type)
    except Exception:
        sub_desc = f"Sub: Quotation for supply of {item_type} - as per your enquiry"
    salutation_text = f"Dear Mr. Gupta Sir, With reference to your enquiry, we thank you for your interest in {our_company['name']} and are pleased to submit our most competitive offer as detailed below:"

    sub_table = Table([
        [Paragraph(f"<b>{sub_desc}</b>", style_cell_label)],
        [Paragraph(salutation_text, ParagraphStyle('Sal', parent=style_cell_val, fontName='Helvetica-Oblique'))]
    ], colWidths=[7.5 * inch])
    sub_table.setStyle(TableStyle([
        ('BOX', (0,0), (-1,-1), 1, BORDER_COLOR),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
    ]))
    story.append(sub_table)
    story.append(Spacer(1, 5))

    # --- 5. PRODUCTS / ITEMS TABLE ---
    items_header = [
        Paragraph("Sr.<br/>No.", style_th),
        Paragraph("Description of Goods / Services", style_th),
        Paragraph("Qty", style_th),
        Paragraph("UOM", style_th),
        Paragraph("Rate<br/>(Rs.)", style_th),
        Paragraph("Total Amount<br/>(Rs.)", style_th)
    ]

    item_rows = [items_header]
    for idx, item in enumerate(items, start=1):
        desc = item.get('description', f"<b>{item['item_type']}</b> - {item['sub_item']}")
        item_rows.append([
            Paragraph(str(idx), style_td),
            Paragraph(desc, style_td),
            Paragraph(f"{item['quantity']:.2f}", style_td_right),
            Paragraph("Pcs.", style_td),
            Paragraph(f"{item['price']:,.2f}", style_td_right),
            Paragraph(f"{item['total']:,.2f}", style_td_right)
        ])

    # Append empty buffer rows to match sample look
    for extra in range(len(items) + 1, 6):
        item_rows.append(["", "", "", "", "", ""])

    # Bank Details sub-table
    bank = database.get_bank_details()
    if not bank:
        bank = {}
    
    bank_name = bank.get('bank_name') or "YOUR BANK NAME"
    account_number = bank.get('account_number') or "YOUR ACCOUNT NUMBER"
    ifsc_code = bank.get('ifsc_code') or "YOUR IFSC CODE"
    branch_name = bank.get('branch_name') or "YOUR BRANCH NAME"

    bank_html = f"""
    <b>Bank Name:</b> {bank_name}<br/>
    <b>A/c No:</b> {account_number}<br/>
    <b>IFSC Code:</b> {ifsc_code}<br/>
    <b>Branch:</b> {branch_name}
    """
    bank_nested_table = Table([
        [Paragraph("<b>BANK DETAILS:</b>", style_cell_label)],
        [Paragraph(bank_html, style_sender_text)]
    ], colWidths=[4.3 * inch])
    bank_nested_table.setStyle(TableStyle([
        ('BOX', (0,0), (-1,-1), 0.5, BORDER_COLOR),
        ('BACKGROUND', (0,0), (-1,-1), colors.white),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
    ]))

    # Totals block calculations
    gst_percentage = float(config.get("gst_percentage", 18.0))
    total_gst_val = total_amount * (gst_percentage / 100.0)

    # An intrastate supply splits the same total rate into equal CGST and SGST
    # halves; an interstate one carries it all as IGST. Splitting the *money*
    # rather than charging half the rate twice keeps the halves summing exactly
    # to the total even when the amount does not divide evenly.
    if is_intrastate:
        cgst_val = round(total_gst_val / 2.0, 2)
        sgst_val = round(total_gst_val - cgst_val, 2)
        igst_val = 0.0
    else:
        cgst_val = sgst_val = 0.0
        igst_val = total_gst_val

    half_rate = gst_percentage / 2.0
    grand_total_val = total_amount + total_gst_val

    # Standard rounding off conventions (rounding half up to the nearest integer)
    def normal_round(val):
        return int(math.floor(val + 0.5))

    # "round_off_total": false keeps the exact paise figure and leaves the Round
    # Off line showing nil, rather than silently adjusting the amount payable.
    if config.get("round_off_total", True):
        rounded_grand_total = normal_round(grand_total_val)
    else:
        rounded_grand_total = grand_total_val
    round_off_val = rounded_grand_total - grand_total_val

    def amount_str(val):
        """Blank cells print as "-" so an unused tax line reads as nil, not 0.00."""
        return f"{val:,.2f}" if val >= 0.005 else "-"

    total_gst_str = amount_str(total_gst_val)
    round_off_str = f"{round_off_val:+,.2f}" if abs(round_off_val) >= 0.005 else "-"

    cgst_label = f"Add: CGST ({half_rate:g}%)" if is_intrastate else "Add: CGST"
    sgst_label = f"Add: SGST / UTGST ({half_rate:g}%)" if is_intrastate else "Add: SGST / UTGST"
    igst_label = "Add: IGST" if is_intrastate else f"Add: IGST ({gst_percentage:g}%)"

    totals_data = [
        [bank_nested_table, "", "", "", Paragraph("<b>Total Taxable Value (Rs.)</b>", style_td_bold_right), Paragraph(f"<b>{total_amount:,.2f}</b>", style_td_bold_right)],
        ["", "", "", "", Paragraph(cgst_label, style_td_right), Paragraph(amount_str(cgst_val), style_td_right)],
        ["", "", "", "", Paragraph(sgst_label, style_td_right), Paragraph(amount_str(sgst_val), style_td_right)],
        ["", "", "", "", Paragraph(igst_label, style_td_right), Paragraph(amount_str(igst_val), style_td_right)],
        ["", "", "", "", Paragraph("<b>Total GST (Rs.)</b>", style_td_bold_right), Paragraph(f"<b>{total_gst_str}</b>", style_td_bold_right)],
        ["", "", "", "", Paragraph("Total Before Round Off (Rs.)", style_td_right), Paragraph(f"{grand_total_val:,.2f}", style_td_right)],
        ["", "", "", "", Paragraph("Round Off (Rs.)", style_td_right), Paragraph(round_off_str, style_td_right)],
        ["", "", "", "", Paragraph("<font color='white'><b>GRAND TOTAL (Rs.)</b></font>", style_td_bold_right), Paragraph(f"<font color='white'><b>{rounded_grand_total:,.2f}</b></font>", style_td_bold_right)]
    ]

    item_rows.extend(totals_data)

    # Columns total width = 7.5 inches (540 points)
    p_table = Table(
        item_rows,
        colWidths=[0.4 * inch, 3.2 * inch, 0.6 * inch, 0.5 * inch, 1.2 * inch, 1.6 * inch]
    )

    t_style = [
        ('BACKGROUND', (0,0), (-1,0), PRIMARY_COLOR),
        ('GRID', (0,0), (-1,-9), 0.5, BORDER_COLOR),
        ('BOX', (0,0), (-1,-9), 1, BORDER_COLOR),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 2),
        ('BOTTOMPADDING', (0,0), (-1,-1), 2),
        ('SPAN', (0, -8), (3, -1)),
        ('VALIGN', (0, -8), (3, -1), 'TOP'),
        ('BACKGROUND', (4, -1), (5, -1), ALERT_RED),
        ('GRID', (4, -8), (5, -1), 0.5, BORDER_COLOR),
    ]
    p_table.setStyle(TableStyle(t_style))
    story.append(p_table)
    story.append(Spacer(1, 4))

    # --- 6. AMOUNT IN WORDS ---
    words_lbl = f"<b>Amount in Words:</b> <b>Rupees {num_to_words(rounded_grand_total)}</b>"
    style_amount_words = ParagraphStyle(
        'AmountWords',
        parent=style_cell_val,
        fontSize=9,
        leading=11
    )
    words_table = Table([[Paragraph(words_lbl, style_amount_words)]], colWidths=[7.5 * inch])
    words_table.setStyle(TableStyle([
        ('BOX', (0,0), (-1,-1), 1, BORDER_COLOR),
        ('BACKGROUND', (0,0), (-1,-1), LIGHT_BG),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
    ]))
    story.append(words_table)
    story.append(Spacer(1, 5))

    # --- 7. SIGNATORY (page 1, directly under the amount in words / grand total) ---
    sig_data = [
        [
            Paragraph("", style_td),
            Paragraph(f"<b>For {our_company['name']}</b><br/><br/><br/><br/>_______________________________<br/><b>Authorised Signatory</b>", ParagraphStyle('Sig', parent=style_td_right, alignment=2))
        ]
    ]
    sig_table = Table(sig_data, colWidths=[4.0 * inch, 3.5 * inch])
    sig_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 0),
    ]))
    story.append(sig_table)
    story.append(Spacer(1, 5))

    # --- 8. TERMS & CONDITIONS (text and order come from config.json) ---
    # Placeholders the terms text may reference. SafeFormatDict leaves an unknown
    # one visible as "{typo}" instead of aborting the quotation. `supply` and
    # `is_intrastate` come from the single determination made above, so the terms
    # wording always matches the tax actually charged in the totals table.
    branch_city = (branch.get('city') if branch else "") or ""
    branch_state = (branch.get('state') if branch else "") or ""
    branch_location = ", ".join(p for p in (branch_city, branch_state) if p)

    term_values = database.SafeFormatDict(
        branch_name=(branch.get('name') if branch else "") or "",
        branch_city=branch_city,
        branch_state=branch_state,
        branch_gstin=issuer_gstin,
        branch_pincode=(branch.get('pincode') if branch else "") or "",
        branch_location=branch_location or branch_state or "",
        jurisdiction=branch_city or branch_state or "",
        buyer_name=company.get('name', ''),
        buyer_city=(company.get('city') or ""),
        buyer_state=buyer_state,
        buyer_gstin=company.get('gstin', ''),
        tax_type="CGST + SGST" if is_intrastate else "IGST",
        supply_direction=(f"{supply.lower()} supply" if supply else "as applicable"),
        gst_percentage=f"{gst_percentage:g}",
        our_company_name=our_company['name'],
        our_company_gstin=issuer_gstin or our_company.get('gstin', ''),
        quotation_number=quotation_number,
        quotation_date=formatted_date,
        valid_until_str=valid_until_str,
    )

    t_rows = [[Paragraph("<b>Sr.</b>", style_th), Paragraph("<b>TERMS & CONDITIONS</b>", style_th), ""]]
    for s_no, (title, detail) in enumerate(database.get_terms(config), start=1):
        t_rows.append([
            Paragraph(str(s_no), style_terms),
            Paragraph(f"<b>{title}</b>", style_terms),
            Paragraph(detail.format_map(term_values), style_terms)
        ])

    terms_table = Table(t_rows, colWidths=[0.3 * inch, 1.2 * inch, 6.0 * inch])
    terms_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), PRIMARY_COLOR),
        ('SPAN', (1,0), (2,0)),
        ('GRID', (0,0), (-1,-1), 0.5, BORDER_COLOR),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('TOPPADDING', (0,0), (-1,-1), 2),
        ('BOTTOMPADDING', (0,0), (-1,-1), 2),
    ]))

    # --- 8b. ORDER PLACEMENT (omitted when config.json sets it to null) ---
    order_placement = database.get_order_placement(config)
    order_block = []
    if order_placement:
        op_title, op_text = order_placement
        op_table = Table(
            [[Paragraph(f"<b>{op_title}</b>", style_th)],
             [Paragraph(op_text.format_map(term_values), style_terms)]],
            colWidths=[7.5 * inch],
        )
        op_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), PRIMARY_COLOR),
            ('GRID', (0,0), (-1,-1), 0.5, BORDER_COLOR),
            ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('TOPPADDING', (0,0), (-1,-1), 2),
            ('BOTTOMPADDING', (0,0), (-1,-1), 2),
        ]))
        order_block = [Spacer(1, 4), op_table]

    # --- 9. COMPUTER GENERATED NOTICE ---
    notice_table = Table([[Paragraph("<font size=7><i>This is a computer-generated quotation. E&OE. Figures in Indian Rupees unless stated otherwise.</i></font>", ParagraphStyle('Not', parent=style_cell_val, alignment=1))]], colWidths=[7.5 * inch])
    notice_table.setStyle(TableStyle([
        ('ALIGN', (0,0), (-1,-1), 'CENTER'),
        ('TOPPADDING', (0,0), (-1,-1), 4),
    ]))

    # Pack bottom blocks together (the signatory now sits on page 1, above)
    bottom_block = KeepTogether([
        terms_table,
        *order_block,
        notice_table
    ])
    story.append(bottom_block)

    # Build Document
    doc.build(story, canvasmaker=NumberedCanvas)
    return pdf_path
