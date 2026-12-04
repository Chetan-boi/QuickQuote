<p align="center">
  <h1 align="center">QuickQuote</h1>
  <p align="center">
    A fast, offline-first desktop app for generating professional GST-compliant quotation PDFs.
    <br />
    Built with Python · CustomTkinter · ReportLab · SQLite
  </p>
</p>

---

> **Note:** This project was built mostly with AI and hasn't been independently reviewed. Check the prices and GST on a quotation before you send it.

## ✨ What It Does

QuickQuote lets you manage clients, products, and branches — then generate polished, print-ready quotation PDFs in one click. Everything runs locally on your machine with zero cloud dependency.

### Key Features

| Feature | Details |
|---|---|
| **PDF Generation** | Branded quotation documents with your logo, company identity, itemised pricing, GST breakdowns, bank details, terms & conditions, and an authorised signatory block. |
| **GST-Aware** | Automatically determines Intrastate (CGST + SGST) vs Interstate (IGST) based on buyer and seller state codes. Configurable tax rate. |
| **Multi-Branch Support** | Maintain multiple issuing branches, each with its own GSTIN, address, and contact details. Set a default branch or pick one per quotation. |
| **Pincode Auto-Fill** | Type a 6-digit PIN and the app resolves State, District, City, and Locality via the India Post API — then caches it locally for instant offline lookups. |
| **GSTIN Validation** | Real-time format + check-digit validation with state cross-referencing against the filled pincode. |
| **Client & Product Catalog** | Full CRUD for buyer companies and product line items. Searchable client dropdown with type-to-filter. |
| **Inline-Editable Cart** | Add items from your catalog, then tweak descriptions, quantities, and prices directly in the cart before generating. |
| **Configurable Everything** | Quotation number format, PDF font sizes, terms & conditions text with placeholder variables, date format, rounding — all driven by a single `config.json`. |
| **Offline-First** | SQLite database, no internet required (pincode lookups fall back to prefix-based state estimation). |

---

## 🖥️ Screenshots

### Main Menu :-
<img width="1582" height="1035" alt="Main" src="https://github.com/user-attachments/assets/cd9c4312-b0c1-417d-bb37-fc01d27efab9" />


### Adding/Updating Clients :-
<img width="800" height="631" alt="Screenshot 2026-08-08 at 7 05 40 PM" src="https://github.com/user-attachments/assets/fc5fd5bf-5c4f-48d9-aa2b-a621e350daef" />


### Adding/Updating Products :-
<img width="799" height="631" alt="SCR-20260808-qqvq" src="https://github.com/user-attachments/assets/de8279f2-8338-4f13-b95d-bbacc1e311c4" />


---

## 🚀 Getting Started

### Prerequisites

- **Python 3.8+ with Tk 8.6 or newer.** On macOS, don't use Apple's `/usr/bin/python3`: its Tk 8.5 opens a blank window. Use Python from [python.org](https://www.python.org/downloads/) or `brew install python-tk`.
- **pip**

### 1. Clone the repository

```bash
git clone https://github.com/Chetan-boi/QuickQuote.git
cd QuickQuote
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Set up your config (optional)

The app runs out of the box — if no config file exists it falls back to sensible built-in
defaults, and the database is created automatically on first launch. Copy the example only
if you want to customise anything:

```bash
cp resource/config.example.json resource/config.json
```

> **Optional:** Drop your company logo as `resource/logo.jpg` (or `.png`) — it will appear in the top-right corner of every quotation PDF.

> **Note:** `resource/quickquote.example.db` is a reference copy of an empty, correctly-shaped
> database. You don't need to copy it anywhere — the app creates `quickquote.db` in the project
> root by itself.

### 4. Run the app

```bash
python src/GUI.py
```

On first launch, open **Catalog & Settings** to fill in:
- Your company name, PAN, and CIN (shared identity)
- At least one **Branch** with address, GSTIN, phone, and email
- Your **Bank Details** for the payment section on the PDF
- **Client companies** and **Products** in the catalog

### 5. Build a standalone executable (optional)

```bash
python -m pip install pyinstaller
python -m PyInstaller QuickQuote.spec
```

The result lands in `dist/`: `QuickQuote.exe` on Windows, `QuickQuote.app` on macOS. It is a **portable** build: it reads
`resource/config.json` and writes `quickquote.db` and `generated_quotations/`
**next to the executable** (on macOS, next to `QuickQuote.app`), not in the project folder. Keep it somewhere writable
such as your Desktop or a USB drive — placing it under `Program Files` will stop
it creating its database.

> PyInstaller does not cross-compile. Building a macOS or Linux binary means
> running the same command on that platform.

---

## 📁 Project Structure

```
QuickQuote/
├── src/
│   ├── GUI.py               # Main application window (CustomTkinter)
│   ├── database.py           # SQLite schema, migrations, CRUD, config loader
│   ├── pdf_generator.py      # ReportLab-based PDF quotation builder
│   ├── pincode_lookup.py     # India Post API + offline fallback + GST helpers
│   └── widgets.py            # Reusable UI components (FormBuilder, SearchableDropdown)
│
├── resource/
│   ├── config.example.json    # tracked - copy to config.json to customise
│   ├── quickquote.example.db  # tracked - empty reference schema
│   ├── config.json            # ⛔ your settings (git-ignored)
│   └── logo.jpg               # ⛔ your logo (git-ignored)
│
├── quickquote.db             # ⛔ your data - auto-created in the project root
├── generated_quotations/     # auto-created
├── QuickQuote.spec           # PyInstaller build recipe
├── requirements.txt
├── .gitignore
└── README.md
```

---

## ⚙️ Configuration

All settings live in `resource/config.json`. Edit it in any text editor.

### Core Settings

| Key | Default | Description |
|---|---|---|
| `quotation_number_format` | `"QT-{year}{month}{day}{hour}{minute}"` | Auto-generated quotation number template. Supports the `{year}`, `{month}`, `{day}`, `{hour}`, `{minute}` and `{second}` placeholders — each zero-padded, with a 4-digit year. Text outside the braces is kept verbatim, so a literal like `"QT-yyyymmdd"` produces that exact string on every quotation rather than a date. |
| `gst_percentage` | `18.0` | GST rate applied to the taxable total. |
| `valid_until_days` | `30` | Number of days the quotation remains valid. |
| `date_display_format` | `"%d-%m-%Y"` | How dates appear on the PDF, as a [strftime](https://strftime.org) pattern. With no config file at all the built-in fallback is `"%d-%b-%Y"`; an invalid pattern falls back to it too. |
| `round_off_total` | `true` | Round the grand total to the nearest rupee. Set `false` to keep the exact paise figure. |
| `output_directory` | `"generated_quotations"` | Where PDFs are written. Relative paths resolve against the project folder; absolute paths are used as-is. |
| `subject_line_format` | `"Sub: Quotation for supply of {item_type} …"` | Subject line on the PDF. Supports `{item_type}`. |
| `ui_font_size` | `13` | Font size for catalog lists and dropdowns in the UI. |

> Amounts are always rendered in Indian rupees, with lakh/crore grouping in the
> amount-in-words line. There is no currency setting.

### PDF Styling

Under `"pdf_style"`, you can tune font sizes and bold flags for each section of the document:

```json
"pdf_style": {
  "font_scale": 1.0,
  "company_name": { "size": 13, "bold": true },
  "sender":       { "size": 7.5, "bold": false },
  "section_header": { "size": 9, "bold": true },
  "details":      { "size": 8, "bold": false },
  "table_header": { "size": 8, "bold": true },
  "items":        { "size": 8, "bold": false },
  "terms":        { "size": 8, "bold": false },
  "totals":       { "size": 8, "bold": false }
}
```

> **Tip:** Use `"font_scale"` to uniformly scale every section at once (e.g., `1.1` = 10% bigger across the board).

### Terms & Conditions

The `"terms"` array holds title/text pairs printed at the bottom of the PDF. You can use placeholder variables that are resolved at generation time:

| Placeholder | Resolves To |
|---|---|
| `{branch_name}` | Issuing branch name |
| `{branch_city}`, `{branch_state}` | Branch location |
| `{branch_gstin}` | Branch GSTIN |
| `{branch_pincode}` | Branch pincode |
| `{branch_location}` | `"City, State"` combined |
| `{jurisdiction}` | Branch city, falling back to branch state |
| `{buyer_name}`, `{buyer_city}`, `{buyer_state}` | Buyer details |
| `{buyer_gstin}` | Buyer GSTIN |
| `{tax_type}` | `"CGST + SGST"` (intrastate) or `"IGST"` (interstate) |
| `{supply_direction}` | `"intrastate supply"` or `"interstate supply"` |
| `{gst_percentage}` | The configured GST rate |
| `{our_company_name}`, `{our_company_gstin}` | Your company identity |
| `{quotation_number}`, `{quotation_date}`, `{valid_until_str}` | Quotation metadata |

---

## 🏗️ Tech Stack

| Layer | Technology |
|---|---|
| **GUI** | [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) — modern, dark-mode-ready Tkinter wrapper |
| **PDF Engine** | [ReportLab](https://www.reportlab.com/) — programmatic PDF generation with tables, images, and styled paragraphs |
| **Database** | SQLite 3 — zero-config, file-based, embedded |
| **Pincode API** | [India Post API](https://api.postalpincode.in) — free, public, no API key required |

---

## 🤝 Contributing

1. Fork the repo
2. Create a feature branch (`git checkout -b feature/my-feature`)
3. Commit your changes (`git commit -m 'Add my feature'`)
4. Push to the branch (`git push origin feature/my-feature`)
5. Open a Pull Request

> **Important:** Never commit real company data. All resource files containing actual business information are gitignored. Use the `.example` files as your starting point.

---

## 📄 License

MIT License

---

<p align="center">
  <sub>Built with ❤️ in Python</sub>
</p>
