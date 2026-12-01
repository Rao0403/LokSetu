from __future__ import annotations

import re

from app.core.text import normalize_text


# Names follow the Maharashtra Planning Department's district list.
DISTRICTS = (
    "Ahilyanagar", "Akola", "Amravati", "Beed", "Bhandara", "Buldhana", "Chandrapur", "Chhatrapati Sambhajinagar",
    "Dharashiv", "Dhule", "Gadchiroli", "Gondia", "Hingoli", "Jalgaon", "Jalna", "Kolhapur", "Latur", "Mumbai City",
    "Mumbai Suburban", "Nagpur", "Nanded", "Nandurbar", "Nashik", "Palghar", "Parbhani", "Pune", "Raigad", "Ratnagiri",
    "Sangli", "Satara", "Sindhudurg", "Solapur", "Thane", "Wardha", "Washim", "Yavatmal",
)
KARNATAKA_DISTRICTS = (
    "Bagalkote", "Ballari", "Belagavi", "Bengaluru Rural", "Bengaluru South", "Bengaluru Urban", "Bidar", "Chamarajanagar",
    "Chikkaballapura", "Chikkamagaluru", "Chitradurga", "Dakshina Kannada", "Davanagere", "Dharwad", "Gadag", "Hassan",
    "Haveri", "Kalaburagi", "Kodagu", "Kolar", "Koppal", "Mandya", "Mysuru", "Raichur", "Shivamogga", "Tumakuru", "Udupi",
    "Uttara Kannada", "Vijayanagara", "Vijayapura", "Yadgir",
)
DISTRICT_NAMES = {normalize_text(name): name for name in DISTRICTS + KARNATAKA_DISTRICTS}
DISTRICT_NAMES.update({"sataara": "Satara", "सातारा": "Satara", "पुणे": "Pune", "मुंबई शहर": "Mumbai City",
                       "मुंबई उपनगर": "Mumbai Suburban", "mumbai": None, "मुंबई": None})
DISTRICT_NAMES.update({"tumkur": "Tumakuru", "ತುಮಕೂರು": "Tumakuru", "mysore": "Mysuru", "ramanagara": "Bengaluru South",
                       "bengaluru": None, "bangalore": None})
DOCUMENT_SOURCES = {"Satara": "satara-income-checklist", "Mumbai City": "mumbai-income"}
KARNATAKA_DOCUMENT_SOURCES = {"ka-income-certificate": "tumakuru-income", "ka-caste-certificate": "tumakuru-caste"}
CHECKLIST_SOURCES = {"mh-income-certificate": DOCUMENT_SOURCES,
                     **{service: {"Tumakuru": source} for service, source in KARNATAKA_DOCUMENT_SOURCES.items()}}
DISTRICT_DOCUMENT_SECTIONS = {("satara-income-checklist", "Satara document alternatives"),
                              ("satara-income-checklist", "Conditional documents"),
                              ("mumbai-income", "Mumbai City document guidance"),
                              *((source, "Tumakuru document examples") for source in KARNATAKA_DOCUMENT_SOURCES.values())}
NAMES = "|".join(re.escape(name) for name in sorted(DISTRICT_NAMES, key=len, reverse=True))
MENTION = re.compile(rf"(?<!\w)({NAMES})(?!\w)")
APPLICANT_LOCATION = re.compile(rf"\b(?:i live in|i am in|i m in|i am from|i m from|my district is|i (?:am|m) applying in|i will apply in) ({NAMES})(?!\w)")


def district_name(value: str | None) -> str | None:
    normalized = normalize_text(value)
    return DISTRICT_NAMES.get(normalized)


def question_district(message: str, confirmed_district: str | None) -> str | None:
    normalized = normalize_text(message)
    explicit = APPLICANT_LOCATION.findall(normalized)
    if explicit:
        districts = {DISTRICT_NAMES[name] for name in explicit}
        return next(iter(districts)) if len(districts) == 1 else None
    districts = {DISTRICT_NAMES[name] for name in MENTION.findall(normalized)}
    saved = district_name(confirmed_district)
    if saved:
        districts.add(saved)
    return next(iter(districts)) if len(districts) == 1 else None
