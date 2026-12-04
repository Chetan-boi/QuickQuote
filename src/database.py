import sqlite3
import os
import json
import re

import sys

def get_base_dir():
    if getattr(sys, 'frozen', False):
        # Built app: config, logo, database and PDFs live next to the executable
        exe_dir = os.path.dirname(sys.executable)
        if exe_dir.endswith(".app/Contents/MacOS"):
            # macOS: next to QuickQuote.app, not hidden inside it
            return os.path.abspath(os.path.join(exe_dir, "..", "..", ".."))
        return exe_dir
    else:
        # Running as normal script
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DB_NAME = os.path.join(get_base_dir(), "quickquote.db")

def get_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    
    # 1. Companies Table
    # `address` is kept as the composed, printable one-block address so older
    # readers (and the PDF) keep working; the structured columns are the source
    # of truth and are added by migrate_companies_table() for existing DBs.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS companies (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        address TEXT NOT NULL,
        contact_person TEXT NOT NULL,
        contact_number TEXT NOT NULL
    );
    """)
    migrate_companies_table(cursor)

    # 2. Products Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        item_type TEXT NOT NULL,
        sub_item TEXT NOT NULL,
        default_price REAL NOT NULL,
        UNIQUE(item_type, sub_item)
    );
    """)
    
    # 2b. Branches Table (issuer branches - one GSTIN registration each)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS branches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        address_line1 TEXT NOT NULL DEFAULT '',
        address_line2 TEXT NOT NULL DEFAULT '',
        city TEXT NOT NULL DEFAULT '',
        district TEXT NOT NULL DEFAULT '',
        state TEXT NOT NULL DEFAULT '',
        state_code TEXT NOT NULL DEFAULT '',
        pincode TEXT NOT NULL DEFAULT '',
        gstin TEXT NOT NULL DEFAULT '',
        phone TEXT NOT NULL DEFAULT '',
        email TEXT NOT NULL DEFAULT '',
        web TEXT NOT NULL DEFAULT '',
        is_active INTEGER NOT NULL DEFAULT 1,
        is_default INTEGER NOT NULL DEFAULT 0
    );
    """)

    # 3. Quotations Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS quotations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        quotation_number TEXT NOT NULL UNIQUE,
        date_created TEXT NOT NULL,
        company_id INTEGER NOT NULL,
        total_amount REAL NOT NULL,
        FOREIGN KEY (company_id) REFERENCES companies(id) ON DELETE CASCADE
    );
    """)
    migrate_quotations_table(cursor)
    
    # 4. Quotation Items Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS quotation_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        quotation_id INTEGER NOT NULL,
        product_id INTEGER,
        item_type TEXT NOT NULL,
        sub_item TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        price REAL NOT NULL,
        total REAL NOT NULL,
        FOREIGN KEY (quotation_id) REFERENCES quotations(id) ON DELETE CASCADE,
        FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE SET NULL
    );
    """)

    # 5. Bank Details Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS bank_details (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bank_name TEXT NOT NULL,
        account_number TEXT NOT NULL,
        ifsc_code TEXT NOT NULL,
        branch_name TEXT NOT NULL
    );
    """)

    # 5b. Pincode Lookup Cache (keeps resolved pincodes working offline)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS pincode_cache (
        pincode TEXT PRIMARY KEY,
        state TEXT NOT NULL,
        district TEXT NOT NULL,
        city TEXT NOT NULL,
        localities TEXT NOT NULL
    );
    """)

    # 6. Company Settings Table (Our Own Company Details)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS company_settings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        address TEXT NOT NULL,
        gstin TEXT NOT NULL,
        pan TEXT NOT NULL,
        cin TEXT NOT NULL,
        phone TEXT NOT NULL,
        email TEXT NOT NULL,
        web TEXT NOT NULL
    );
    """)
    
    # Insert some initial demo data if tables are empty
    cursor.execute("SELECT COUNT(*) FROM companies")
    if cursor.fetchone()[0] == 0:
        demo_companies = [
            {
                "name": "Demo Client A Pvt. Ltd.",
                "address_line1": "Plot 00, Phase X",
                "address_line2": "Sample Industrial Estate",
                "locality": "Demo Area",
                "city": "Demo City",
                "district": "Demo District",
                "state": "Demo State",
                "state_code": "00",
                "pincode": "000000",
                "gstin": "",
                "place_of_supply": "Demo State (00)",
                "contact_person": "Contact Person A",
                "contact_number": "+91 00000 00000",
            },
            {
                "name": "Demo Client B Ltd.",
                "address_line1": "Unit 0, Sample Square",
                "address_line2": "Example Road",
                "locality": "Example Locality",
                "city": "Example City",
                "district": "Example District",
                "state": "Example State",
                "state_code": "00",
                "pincode": "000000",
                "gstin": "",
                "place_of_supply": "Example State (00)",
                "contact_person": "Contact Person B",
                "contact_number": "+91 00000 00000",
            },
        ]
        for demo in demo_companies:
            demo["address"] = format_company_address(demo)
            cursor.execute("""
                INSERT INTO companies (
                    name, address, contact_person, contact_number,
                    address_line1, address_line2, locality, city,
                    district, state, state_code, pincode, gstin, place_of_supply
                ) VALUES (
                    :name, :address, :contact_person, :contact_number,
                    :address_line1, :address_line2, :locality, :city,
                    :district, :state, :state_code, :pincode, :gstin, :place_of_supply
                )
            """, demo)

    cursor.execute("SELECT COUNT(*) FROM products")
    if cursor.fetchone()[0] == 0:
        demo_products = [
            ("Electronics", "Laptop Power Adapter", 3735.00),
            ("Electronics", "Mechanical Keyboard", 7469.00),
            ("Electronics", "USB-C Hub 8-in-1", 2946.50),
            ("Office Supplies", "Ergonomic Mesh Chair", 16599.00),
            ("Office Supplies", "Whiteboard 4x3 ft", 4108.50),
            ("Cables", "HDMI 2.1 Cable 6ft", 1078.00),
            ("Cables", "Cat6 Ethernet Cable 50ft", 1535.50)
        ]
        cursor.executemany("""
            INSERT INTO products (item_type, sub_item, default_price)
            VALUES (?, ?, ?)
        """, demo_products)

    # Initialize default Bank Details
    cursor.execute("SELECT COUNT(*) FROM bank_details")
    if cursor.fetchone()[0] == 0:
        cursor.execute("""
            INSERT INTO bank_details (bank_name, account_number, ifsc_code, branch_name)
            VALUES (?, ?, ?, ?)
        """, ("", "", "", ""))

    # Initialize default Company Settings (Our Details)
    cursor.execute("SELECT COUNT(*) FROM company_settings")
    if cursor.fetchone()[0] == 0:
        cursor.execute("""
            INSERT INTO company_settings (name, address, gstin, pan, cin, phone, email, web)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            "MY COMPANY NAME",
            "123 Business Street, Suite 100, City, State, Country - 000000",
            "22AAAAA0000A1Z5",
            "AAAAA0000A",
            "L00000XX0000XXX000000",
            "+91 9999999999",
            "contact@mycompany.com",
            "www.mycompany.com"
        ))

    # Branches carry the issuer address / GSTIN now. Seeding runs after
    # company_settings is guaranteed to hold a row, so a fresh install and an
    # upgrade from the single-company schema both end up with one default branch
    # instead of an empty Branches tab and an empty issuer dropdown.
    seed_branches_from_settings(cursor)

    # Convert old USD demo prices to INR (Rupees) if they exist
    usd_to_inr_mapping = {
        1: (45.0, 3735.0),
        2: (89.99, 7469.0),
        3: (35.5, 2946.5),
        4: (199.99, 16599.0),
        5: (49.5, 4108.5),
        6: (12.99, 1078.0),
        7: (18.5, 1535.5)
    }
    for pid, (old_price, new_price) in usd_to_inr_mapping.items():
        cursor.execute("SELECT default_price FROM products WHERE id = ?", (pid,))
        row = cursor.fetchone()
        if row and abs(row[0] - old_price) < 0.001:
            cursor.execute("UPDATE products SET default_price = ? WHERE id = ?", (new_price, pid))
            # Also update existing quotation items for this product that were priced at the old USD price
            cursor.execute("""
                UPDATE quotation_items 
                SET price = ?, total = quantity * ? 
                WHERE product_id = ? AND abs(price - ?) < 0.001
            """, (new_price, new_price, pid, old_price))

    # Recalculate quotation totals for any quotations that had their items converted
    cursor.execute("""
        UPDATE quotations 
        SET total_amount = (
            SELECT SUM(total) FROM quotation_items WHERE quotation_items.quotation_id = quotations.id
        )
        WHERE id IN (
            SELECT DISTINCT quotation_id FROM quotation_items WHERE product_id BETWEEN 1 AND 7
        )
    """)

    conn.commit()
    conn.close()

# --- Companies: structured address migration ---------------------------------
# Columns added on top of the original (name, address, contact_person,
# contact_number) schema. Every one defaults to '' so existing rows stay valid.
COMPANY_EXTRA_COLUMNS = [
    ("address_line1", "TEXT NOT NULL DEFAULT ''"),
    ("address_line2", "TEXT NOT NULL DEFAULT ''"),
    ("locality", "TEXT NOT NULL DEFAULT ''"),
    ("city", "TEXT NOT NULL DEFAULT ''"),
    ("district", "TEXT NOT NULL DEFAULT ''"),
    ("state", "TEXT NOT NULL DEFAULT ''"),
    ("state_code", "TEXT NOT NULL DEFAULT ''"),
    ("pincode", "TEXT NOT NULL DEFAULT ''"),
    ("gstin", "TEXT NOT NULL DEFAULT ''"),
    ("place_of_supply", "TEXT NOT NULL DEFAULT ''"),
]

COMPANY_FIELDS = [
    "name", "contact_person", "contact_number", "address_line1", "address_line2",
    "locality", "city", "district", "state", "state_code", "pincode", "gstin",
    "place_of_supply",
]

_PINCODE_IN_TEXT_RE = re.compile(r"\b([1-9][0-9]{5})\b")


def migrate_companies_table(cursor):
    """Add the structured address columns and backfill them from legacy text."""
    existing = {row[1] for row in cursor.execute("PRAGMA table_info(companies)")}
    added = []
    for column, definition in COMPANY_EXTRA_COLUMNS:
        if column not in existing:
            cursor.execute(f"ALTER TABLE companies ADD COLUMN {column} {definition}")
            added.append(column)

    if not added:
        return

    # Legacy rows only had one free-text address block. Keep the text verbatim in
    # Address Line 1 (nothing is lost) and lift out a pincode if one is embedded.
    rows = cursor.execute(
        "SELECT id, address FROM companies WHERE TRIM(address_line1) = ''"
    ).fetchall()
    for row in rows:
        legacy = (row["address"] or "").strip()
        if not legacy:
            continue
        match = _PINCODE_IN_TEXT_RE.search(legacy)
        pincode = match.group(1) if match else ""
        cursor.execute(
            "UPDATE companies SET address_line1 = ?, pincode = ? WHERE id = ?",
            (legacy.replace("\n", ", "), pincode, row["id"]),
        )


def format_company_address(company):
    """Compose the structured parts into a printable multi-line address.

    Falls back to the legacy free-text `address` when nothing structured is set.
    """
    def value(key):
        return (company.get(key) or "").strip()

    lines = []
    for key in ("address_line1", "address_line2"):
        if value(key):
            lines.append(value(key))

    # Locality and city are sometimes the same name - print it once.
    area_parts = [value("locality"), value("city")]
    if value("locality").lower() == value("city").lower():
        area_parts = [value("city")]
    area = ", ".join(part for part in area_parts if part)
    if area:
        lines.append(area)

    region_parts = [part for part in (value("district"), value("state")) if part]
    # District and city are frequently identical - don't print it twice.
    if value("district") and value("district").lower() == value("city").lower():
        region_parts = [part for part in (value("state"),) if part]
    region = ", ".join(region_parts)
    if value("pincode"):
        region = f"{region} - {value('pincode')}" if region else value("pincode")
    if region:
        lines.append(region)

    composed = "\n".join(lines).strip()
    return composed or (company.get("address") or "").strip()


# --- Branches -----------------------------------------------------------------
BRANCH_FIELDS = [
    "name", "address_line1", "address_line2", "city", "district", "state",
    "state_code", "pincode", "gstin", "phone", "email", "web",
]


def migrate_quotations_table(cursor):
    """Record which branch issued each quotation."""
    existing = {row[1] for row in cursor.execute("PRAGMA table_info(quotations)")}
    if "branch_id" not in existing:
        cursor.execute(
            "ALTER TABLE quotations ADD COLUMN branch_id INTEGER "
            "REFERENCES branches(id) ON DELETE SET NULL"
        )


def seed_branches_from_settings(cursor):
    """Import the single company_settings record as the default "Main Branch".

    Runs only while `branches` is empty, so the one-company setup that existed
    before branches were introduced carries over instead of being lost.
    """
    if cursor.execute("SELECT COUNT(*) FROM branches").fetchone()[0] > 0:
        return
    row = cursor.execute("SELECT * FROM company_settings ORDER BY id ASC LIMIT 1").fetchone()
    if not row:
        return

    settings = dict(row)
    gstin = (settings.get("gstin") or "").strip()
    # The GSTIN's first two digits are the authoritative state code. `state`,
    # `city`, `district` and `pincode` are deliberately left blank: the legacy
    # address is one free-text blob that already spells all of that out, and
    # filling them here would print those parts twice. The user splits the blob
    # when they first edit the branch; nothing is lost in the meantime.
    state_code = gstin[:2] if gstin[:2].isdigit() else ""

    cursor.execute("""
        INSERT INTO branches (
            name, address_line1, state_code, gstin, phone, email, web,
            is_active, is_default
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, 1)
    """, (
        "Main Branch",
        (settings.get("address") or "").strip().replace("\n", ", "),
        state_code,
        gstin,
        (settings.get("phone") or "").strip(),
        (settings.get("email") or "").strip(),
        (settings.get("web") or "").strip(),
    ))


def format_branch_address(branch):
    """Compose a branch's structured parts into a printable multi-line address."""
    return format_company_address(branch)


def _branch_params(data):
    params = {field: (data.get(field) or "").strip() for field in BRANCH_FIELDS}
    params["is_active"] = 1 if data.get("is_active", 1) else 0
    return params


def get_all_branches(active_only=False):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        query = "SELECT * FROM branches"
        if active_only:
            query += " WHERE is_active = 1"
        query += " ORDER BY is_default DESC, name ASC"
        return [dict(row) for row in cursor.execute(query)]
    finally:
        conn.close()


def get_branch(branch_id):
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM branches WHERE id = ?", (branch_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_default_branch():
    """The branch marked default, else the first active one, else any branch."""
    conn = get_connection()
    try:
        for query in ("SELECT * FROM branches WHERE is_default = 1 AND is_active = 1",
                      "SELECT * FROM branches WHERE is_active = 1 ORDER BY name ASC",
                      "SELECT * FROM branches ORDER BY name ASC"):
            row = conn.execute(query + " LIMIT 1").fetchone()
            if row:
                return dict(row)
        return None
    finally:
        conn.close()


def add_branch(data):
    params = _branch_params(data)
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO branches (
                name, address_line1, address_line2, city, district, state,
                state_code, pincode, gstin, phone, email, web, is_active
            ) VALUES (
                :name, :address_line1, :address_line2, :city, :district, :state,
                :state_code, :pincode, :gstin, :phone, :email, :web, :is_active
            )
        """, params)
        branch_id = cursor.lastrowid
        # The very first branch is the default, so there is always one to fall back on.
        if cursor.execute("SELECT COUNT(*) FROM branches WHERE is_default = 1").fetchone()[0] == 0:
            cursor.execute("UPDATE branches SET is_default = 1 WHERE id = ?", (branch_id,))
        conn.commit()
        return branch_id
    finally:
        conn.close()


def edit_branch(branch_id, data):
    params = _branch_params(data)
    params["id"] = branch_id
    conn = get_connection()
    try:
        conn.execute("""
            UPDATE branches SET
                name = :name,
                address_line1 = :address_line1,
                address_line2 = :address_line2,
                city = :city,
                district = :district,
                state = :state,
                state_code = :state_code,
                pincode = :pincode,
                gstin = :gstin,
                phone = :phone,
                email = :email,
                web = :web,
                is_active = :is_active
            WHERE id = :id
        """, params)
        conn.commit()
    finally:
        conn.close()


def delete_branch(branch_id):
    """Delete a branch. Refuses to remove the last one - quotations need an issuer."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        if cursor.execute("SELECT COUNT(*) FROM branches").fetchone()[0] <= 1:
            raise ValueError("At least one branch must exist.")
        was_default = cursor.execute(
            "SELECT is_default FROM branches WHERE id = ?", (branch_id,)
        ).fetchone()
        cursor.execute("DELETE FROM branches WHERE id = ?", (branch_id,))
        if was_default and was_default["is_default"]:
            fallback = cursor.execute("SELECT id FROM branches ORDER BY name ASC LIMIT 1").fetchone()
            if fallback:
                cursor.execute("UPDATE branches SET is_default = 1 WHERE id = ?", (fallback["id"],))
        conn.commit()
    finally:
        conn.close()


def set_default_branch(branch_id):
    conn = get_connection()
    try:
        conn.execute("UPDATE branches SET is_default = 0")
        conn.execute("UPDATE branches SET is_default = 1 WHERE id = ?", (branch_id,))
        conn.commit()
    finally:
        conn.close()


# --- Pincode cache ------------------------------------------------------------
def get_cached_pincode(pincode):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM pincode_cache WHERE pincode = ?", (pincode,))
        row = cursor.fetchone()
        if not row:
            return None
        try:
            localities = json.loads(row["localities"])
        except (ValueError, TypeError):
            localities = []
        return {
            "state": row["state"],
            "district": row["district"],
            "city": row["city"],
            "localities": localities,
        }
    finally:
        conn.close()


def cache_pincode(pincode, state, district, city, localities):
    conn = get_connection()
    try:
        conn.execute("""
            INSERT INTO pincode_cache (pincode, state, district, city, localities)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(pincode) DO UPDATE SET
                state = excluded.state,
                district = excluded.district,
                city = excluded.city,
                localities = excluded.localities
        """, (pincode, state, district, city, json.dumps(localities)))
        conn.commit()
    finally:
        conn.close()


# Company Settings CRUD
def get_company_settings():
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM company_settings ORDER BY id ASC LIMIT 1")
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()

def save_company_settings(name, address, gstin, pan, cin, phone, email, web):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM company_settings LIMIT 1")
        row = cursor.fetchone()
        if row:
            cursor.execute("""
                UPDATE company_settings
                SET name = ?, address = ?, gstin = ?, pan = ?, cin = ?, phone = ?, email = ?, web = ?
                WHERE id = ?
            """, (name, address, gstin, pan, cin, phone, email, web, row['id']))
        else:
            cursor.execute("""
                INSERT INTO company_settings (name, address, gstin, pan, cin, phone, email, web)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (name, address, gstin, pan, cin, phone, email, web))
        conn.commit()
    finally:
        conn.close()

# Bank Details CRUD
def get_bank_details():
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM bank_details ORDER BY id ASC LIMIT 1")
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()

def save_bank_details(bank_name, account_number, ifsc_code, branch_name):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM bank_details LIMIT 1")
        row = cursor.fetchone()
        if row:
            cursor.execute("""
                UPDATE bank_details
                SET bank_name = ?, account_number = ?, ifsc_code = ?, branch_name = ?
                WHERE id = ?
            """, (bank_name, account_number, ifsc_code, branch_name, row['id']))
        else:
            cursor.execute("""
                INSERT INTO bank_details (bank_name, account_number, ifsc_code, branch_name)
                VALUES (?, ?, ?, ?)
            """, (bank_name, account_number, ifsc_code, branch_name))
        conn.commit()
    finally:
        conn.close()

# Client CRUD
def _company_params(data):
    """Normalise a client dict into insert/update parameters."""
    params = {field: (data.get(field) or "").strip() for field in COMPANY_FIELDS}
    params["address"] = format_company_address(params)
    return params


def add_company(data):
    """Insert a client company. `data` uses the COMPANY_FIELDS keys."""
    params = _company_params(data)
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO companies (
                name, address, contact_person, contact_number,
                address_line1, address_line2, locality, city,
                district, state, state_code, pincode, gstin, place_of_supply
            ) VALUES (
                :name, :address, :contact_person, :contact_number,
                :address_line1, :address_line2, :locality, :city,
                :district, :state, :state_code, :pincode, :gstin, :place_of_supply
            )
        """, params)
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def edit_company(company_id, data):
    """Update a client company. `data` uses the COMPANY_FIELDS keys."""
    params = _company_params(data)
    params["id"] = company_id
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE companies SET
                name = :name,
                address = :address,
                contact_person = :contact_person,
                contact_number = :contact_number,
                address_line1 = :address_line1,
                address_line2 = :address_line2,
                locality = :locality,
                city = :city,
                district = :district,
                state = :state,
                state_code = :state_code,
                pincode = :pincode,
                gstin = :gstin,
                place_of_supply = :place_of_supply
            WHERE id = :id
        """, params)
        conn.commit()
    finally:
        conn.close()

def delete_company(company_id):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM companies WHERE id = ?", (company_id,))
        conn.commit()
    finally:
        conn.close()

def get_all_companies():
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM companies ORDER BY name ASC")
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()

# Product CRUD
def add_product(item_type, sub_item, default_price):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO products (item_type, sub_item, default_price)
            VALUES (?, ?, ?)
        """, (item_type, sub_item, default_price))
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()

def delete_product(product_id):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM products WHERE id = ?", (product_id,))
        conn.commit()
    finally:
        conn.close()

def get_all_products():
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM products ORDER BY item_type ASC, sub_item ASC")
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()

def get_unique_item_types():
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT item_type FROM products ORDER BY item_type ASC")
        return [row['item_type'] for row in cursor.fetchall()]
    finally:
        conn.close()

def get_sub_items_for_type(item_type):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM products WHERE item_type = ? ORDER BY sub_item ASC", (item_type,))
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()

# Quotation creation
def create_quotation(company_id, quotation_number, date_created, total_amount, items, branch_id=None):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO quotations (quotation_number, date_created, company_id, total_amount, branch_id)
            VALUES (?, ?, ?, ?, ?)
        """, (quotation_number, date_created, company_id, total_amount, branch_id))
        quotation_id = cursor.lastrowid
        
        for item in items:
            cursor.execute("""
                INSERT INTO quotation_items (quotation_id, product_id, item_type, sub_item, quantity, price, total)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                quotation_id,
                item.get('product_id'),
                item['item_type'],
                item['sub_item'],
                item['quantity'],
                item['price'],
                item['total']
            ))
        conn.commit()
        return quotation_id
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

# Terms & Conditions now live in config.json under "terms" (they used to sit in a
# pipe-delimited Terms.txt). These defaults apply when the key is missing.
DEFAULT_TERMS = [
    {"title": "Prices",
     "text": "Prices quoted are Ex-Works {branch_location} and are exclusive of GST, "
             "which is charged extra as shown above."},
    {"title": "Taxes & Duties",
     "text": "{tax_type} as applicable at the time of dispatch ({supply_direction}). "
             "Any statutory change in taxes/duties shall be to the buyer's account."},
    {"title": "Payment Terms",
     "text": "100% advance along with Purchase Order."},
    {"title": "Delivery Period",
     "text": "1-2 weeks from the date of receipt of a technically & commercially clear "
             "Purchase Order and advance."},
    {"title": "Warranty",
     "text": "12 months from the date of installation or 12 months from the date of "
             "dispatch, whichever is earlier, against manufacturing defects. Consumables, "
             "wear-and-tear parts and damage from misuse are excluded."},
    {"title": "Validity of Offer",
     "text": "This quotation is valid up to the date shown in quotation details "
             "({valid_until_str}). Prices are subject to revision thereafter."},
    {"title": "Jurisdiction",
     "text": "All disputes are subject to {jurisdiction} jurisdiction only."},
]

def get_terms(config=None):
    """Terms & Conditions as (title, text) pairs, in the order they should print.

    Reads config["terms"]. Entries that are neither a {"title", "text"} mapping
    nor a (title, text) pair are skipped rather than aborting the PDF - the list
    is hand-edited in config.json, so a malformed entry should cost one row, not
    the whole quotation. An empty or missing list falls back to DEFAULT_TERMS.
    """
    if config is None:
        config = load_config()

    pairs = []
    for entry in config.get("terms") or []:
        if isinstance(entry, dict):
            title = (entry.get("title") or "").strip()
            text = (entry.get("text") or "").strip()
        elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
            title, text = str(entry[0]).strip(), str(entry[1]).strip()
        else:
            continue
        if title or text:
            pairs.append((title, text))

    if pairs:
        return pairs
    return [(t["title"], t["text"]) for t in DEFAULT_TERMS]


DEFAULT_ORDER_PLACEMENT = {
    "title": "ORDER PLACEMENT",
    "text": "Purchase Order to be raised in favour of {our_company_name} "
            "(GSTIN {branch_gstin}), quoting this quotation number "
            "({quotation_number}) and date.",
}


def get_order_placement(config=None):
    """The Order Placement block as (title, text), or None to omit the section.

    Setting "order_placement" to null / false / {} in config.json drops the block
    from the PDF - some issuers state this in their own terms instead.
    """
    if config is None:
        config = load_config()

    if "order_placement" not in config:
        entry = DEFAULT_ORDER_PLACEMENT
    else:
        entry = config.get("order_placement")

    if not isinstance(entry, dict):
        return None
    title = (entry.get("title") or "").strip()
    text = (entry.get("text") or "").strip()
    if not text:
        return None
    return (title or DEFAULT_ORDER_PLACEMENT["title"], text)


# Quotation dates are entered and displayed as dd-mm-yyyy. The other patterns are
# accepted on read so rows saved before that change still parse.
DATE_INPUT_FORMAT = "%d-%m-%Y"
DATE_PARSE_FORMATS = ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%b-%Y", "%d.%m.%Y")


def parse_date(text, default=None):
    """Parse a quotation date, trying dd-mm-yyyy first. Returns `default` if none match."""
    from datetime import datetime

    text = (text or "").strip()
    for fmt in DATE_PARSE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return default if default is not None else datetime.now()


class SafeFormatDict(dict):
    """Leaves unknown placeholders as-is instead of raising.

    Terms text is user-editable in config.json; a typo there should show up in
    the PDF as `{typo}`, not abort quotation generation.
    """

    def __missing__(self, key):
        return "{" + key + "}"


def load_config():
    import json
    config_path = os.path.join(get_base_dir(), "resource", "config.json")
    default_config = {
        # Placeholder names, not strftime codes - see generate_next_quotation_number().
        # A literal like "yyyymmdd" would survive .format() untouched and every
        # quotation would come out with the same number.
        "quotation_number_format": "QT-{year}{month}{day}{hour}{minute}",
        "output_directory": "generated_quotations",
        "gst_percentage": 18.0,
        "valid_until_days": 30,
        "subject_line_format": "Sub: Quotation for supply of {item_type} - as per your enquiry",
        "terms": DEFAULT_TERMS,
        "order_placement": DEFAULT_ORDER_PLACEMENT,
    }
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                user_config = json.load(f)
                default_config.update(user_config)
        except Exception:
            pass
    return default_config

def quotation_number_exists(quotation_number):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT 1 FROM quotations WHERE quotation_number = ?", (quotation_number,))
        return cursor.fetchone() is not None
    finally:
        conn.close()

