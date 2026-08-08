"""Pincode -> State / District / Locality resolution plus GST state helpers.

Primary data source is the India Post public API (api.postalpincode.in). Every
successful response is cached in the local SQLite DB, so a pincode that has been
resolved once keeps resolving instantly and without a network connection.

When the network is unavailable and the pincode has never been cached, an
approximate state is derived from the PIN prefix. That result is flagged with
source="offline" so the UI can ask the user to verify it - the prefix ranges are
close but not exact on district borders, and a wrong state on a GST document is
worse than a blank one, so district / locality are never guessed offline.
"""

import json
import re
import urllib.error
import urllib.request

import database

API_URL = "https://api.postalpincode.in/pincode/{pincode}"
API_TIMEOUT = 6  # seconds

PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z]$")

# --- Official GST state codes -------------------------------------------------
GST_STATE_CODES = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
    "97": "Other Territory",
}

# Alternative / historic spellings that the India Post API or users may supply.
_STATE_ALIASES = {
    "orissa": "21",
    "pondicherry": "34",
    "uttaranchal": "05",
    "newdelhi": "07",
    "nctofdelhi": "07",
    "delhinct": "07",
    "jammukashmir": "01",
    "andamannicobarislands": "35",
    "andamannicobar": "35",
    "dadranagarhaveli": "26",
    "damandiu": "26",
    "dadranagarhavelidamandiu": "26",
    "telengana": "36",
    "chattisgarh": "22",
    "pondichery": "34",
}


def _normalise(name):
    """Lowercase, drop '&'/'and' and every non-letter, so name matching is loose."""
    if not name:
        return ""
    text = name.lower().replace("&", " and ")
    return re.sub(r"[^a-z]", "", text)


_STATE_LOOKUP = {_normalise(name): code for code, name in GST_STATE_CODES.items()}
_STATE_LOOKUP.update(_STATE_ALIASES)
# "damananddiu" / "dadraandnagarhaveli" normalise with the glued "and"
_STATE_LOOKUP.setdefault("damananddiu", "26")
_STATE_LOOKUP.setdefault("dadraandnagarhaveli", "26")
_STATE_LOOKUP.setdefault("jammuandkashmir", "01")
_STATE_LOOKUP.setdefault("andamanandnicobarislands", "35")


def gst_state_code(state_name):
    """Return the 2-digit GST state code for a state name, or "" if unknown."""
    return _STATE_LOOKUP.get(_normalise(state_name), "")


def state_name_for_code(code):
    """Return the canonical state name for a 2-digit GST state code, or ""."""
    return GST_STATE_CODES.get(str(code).zfill(2), "")


def canonical_state_name(state_name):
    """Map a loosely spelled state to its canonical GST name (or echo the input)."""
    code = gst_state_code(state_name)
    return GST_STATE_CODES[code] if code else (state_name or "").strip()


# --- Offline PIN-prefix fallback ---------------------------------------------
# (low, high) inclusive ranges over the first three PIN digits. Approximate:
# a handful of districts straddle these boundaries, hence source="offline".
_PIN_PREFIX_RANGES = [
    (110, 110, "Delhi"),
    (121, 136, "Haryana"),
    (140, 159, "Punjab"),
    (160, 160, "Chandigarh"),
    (161, 166, "Punjab"),
    (171, 177, "Himachal Pradesh"),
    (180, 193, "Jammu and Kashmir"),
    (194, 194, "Ladakh"),
    (201, 245, "Uttar Pradesh"),
    (246, 246, "Uttarakhand"),
    (247, 247, "Uttar Pradesh"),
    (248, 249, "Uttarakhand"),
    (250, 262, "Uttar Pradesh"),
    (263, 263, "Uttarakhand"),
    (264, 285, "Uttar Pradesh"),
    (301, 345, "Rajasthan"),
    (360, 396, "Gujarat"),
    (400, 445, "Maharashtra"),
    (450, 488, "Madhya Pradesh"),
    (490, 497, "Chhattisgarh"),
    (500, 509, "Telangana"),
    (515, 535, "Andhra Pradesh"),
    (560, 591, "Karnataka"),
    (600, 643, "Tamil Nadu"),
    (670, 695, "Kerala"),
    (700, 736, "West Bengal"),
    (737, 737, "Sikkim"),
    (738, 743, "West Bengal"),
    (744, 744, "Andaman and Nicobar Islands"),
    (751, 770, "Odisha"),
    (781, 788, "Assam"),
    (790, 792, "Arunachal Pradesh"),
    (793, 794, "Meghalaya"),
    (795, 795, "Manipur"),
    (796, 796, "Mizoram"),
    (797, 798, "Nagaland"),
    (799, 799, "Tripura"),
    (800, 813, "Bihar"),
    (814, 816, "Jharkhand"),
    (817, 824, "Bihar"),
    (825, 835, "Jharkhand"),
    (836, 855, "Bihar"),
]


def _state_from_prefix(pincode):
    prefix = int(pincode[:3])
    for low, high, state in _PIN_PREFIX_RANGES:
        if low <= prefix <= high:
            return state
    return ""


# --- Validation ---------------------------------------------------------------
def is_valid_pincode(pincode):
    return bool(PINCODE_RE.match((pincode or "").strip()))


_GSTIN_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def is_valid_gstin(gstin):
    """Validate GSTIN structure, state code and the mod-36 check digit."""
    gstin = (gstin or "").strip().upper()
    if not GSTIN_RE.match(gstin):
        return False
    if gstin[:2] not in GST_STATE_CODES:
        return False
    total = 0
    for index, char in enumerate(gstin[:14]):
        value = _GSTIN_ALPHABET.index(char) * (1 if index % 2 == 0 else 2)
        total += value // 36 + value % 36
    return _GSTIN_ALPHABET[(36 - total % 36) % 36] == gstin[14]


def state_code_from_gstin(gstin):
    """The 2-digit GST state code carried by a GSTIN, or ""."""
    gstin = (gstin or "").strip().upper()
    return gstin[:2] if gstin[:2] in GST_STATE_CODES else ""


def state_from_gstin(gstin):
    """State name encoded in the first two digits of a GSTIN, or ""."""
    gstin = (gstin or "").strip().upper()
    if len(gstin) < 2:
        return ""
    return GST_STATE_CODES.get(gstin[:2], "")


# --- Place of supply ----------------------------------------------------------
def format_place_of_supply(state_name):
    """GST-style place of supply, e.g. "Maharashtra (27)"."""
    state = canonical_state_name(state_name)
    if not state:
        return ""
    code = gst_state_code(state)
    return f"{state} ({code})" if code else state


def state_code_from_place_of_supply(place_of_supply):
    """Pull the state code back out of a "State (NN)" string, else match by name."""
    text = (place_of_supply or "").strip()
    if not text:
        return ""
    match = re.search(r"\((\d{2})\)", text)
    if match and match.group(1) in GST_STATE_CODES:
        return match.group(1)
    return gst_state_code(re.sub(r"\(.*?\)", "", text).strip())


def supply_type(buyer_state_code, seller_state_code):
    """"Intrastate", "Interstate", or "" when either side is unknown."""
    if not buyer_state_code or not seller_state_code:
        return ""
    return "Intrastate" if buyer_state_code == seller_state_code else "Interstate"


# --- Locality ranking ---------------------------------------------------------
# A Sub / Branch office name is usually the actual neighbourhood, while a Head
# office name tends to be the whole city - so specific offices rank first.
_BRANCH_RANK = {
    "Sub Post Office": 0,
    "Branch Post Office": 1,
    "Head Post Office": 2,
}


def _rank_offices(offices, district="", city=""):
    """Order post office names best-sub-locality-first.

    A name that just repeats the city or district ("Surat" for a Surat pincode)
    is not a sub-locality, so it sinks to the bottom; otherwise the more specific
    office types win.
    """
    generic = {name.strip().lower() for name in (district, city) if name}

    def key(office):
        name = (office.get("Name") or "").strip()
        is_generic = 1 if name.lower() in generic else 0
        branch = _BRANCH_RANK.get(office.get("BranchType") or "", 3)
        delivery = 0 if (office.get("DeliveryStatus") or "").lower() == "delivery" else 1
        return (is_generic, branch, delivery, name)

    seen = set()
    names = []
    for office in sorted(offices, key=key):
        name = (office.get("Name") or "").strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
    return names


# --- Lookup -------------------------------------------------------------------
def _clean_block(block):
    """Turn an India Post "Block" value into a usable city/town name.

    The field carries administrative noise - "NA", a trailing "Block", and
    parenthesised circle names - none of which belong on an address line.
    """
    text = (block or "").strip()
    if not text or text.upper() == "NA":
        return ""
    text = re.sub(r"\(.*?\)", " ", text)
    text = re.sub(r"\bblock\b", " ", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip(" ,-")


def _fetch_from_api(pincode):
    request = urllib.request.Request(
        API_URL.format(pincode=pincode),
        headers={"User-Agent": "QuickQuote/1.0", "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=API_TIMEOUT) as response:
        payload = json.loads(response.read().decode("utf-8"))

    if not isinstance(payload, list) or not payload:
        return None
    record = payload[0]
    if record.get("Status") != "Success" or not record.get("PostOffice"):
        return None

    offices = record["PostOffice"]
    first = offices[0]
    district = (first.get("District") or "").strip()
    city = _clean_block(first.get("Block")) or district
    return {
        "state": canonical_state_name((first.get("State") or "").strip()),
        "district": district,
        "city": city,
        "localities": _rank_offices(offices, district, city),
    }


def lookup_pincode(pincode, use_cache=True, allow_network=True):
    """Resolve a pincode.

    Returns None for a malformed pincode or a lookup that found nothing, else a
    dict with pincode / state / state_code / district / city / locality /
    localities / source, where source is "cache", "api" or "offline".
    """
    pincode = (pincode or "").strip()
    if not is_valid_pincode(pincode):
        return None

    if use_cache:
        cached = database.get_cached_pincode(pincode)
        if cached:
            return _build_result(pincode, cached, "cache")

    if allow_network:
        try:
            fetched = _fetch_from_api(pincode)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError,
                ValueError, json.JSONDecodeError):
            fetched = None
        if fetched:
            database.cache_pincode(
                pincode,
                fetched["state"],
                fetched["district"],
                fetched["city"],
                fetched["localities"],
            )
            return _build_result(pincode, fetched, "api")

    state = _state_from_prefix(pincode)
    if not state:
        return None
    return _build_result(
        pincode,
        {"state": state, "district": "", "city": "", "localities": []},
        "offline",
    )


def _build_result(pincode, data, source):
    state = canonical_state_name(data.get("state", ""))
    localities = data.get("localities") or []
    return {
        "pincode": pincode,
        "state": state,
        "state_code": gst_state_code(state),
        "district": data.get("district", ""),
        "city": data.get("city", ""),
        "localities": localities,
        "locality": localities[0] if localities else "",
        "place_of_supply": format_place_of_supply(state),
        "source": source,
    }
