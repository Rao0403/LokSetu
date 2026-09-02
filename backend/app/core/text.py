from __future__ import annotations

import re
from typing import Iterable


LANGUAGE_LABELS = {
    "en": "English",
    "hi": "Hindi",
    "mr": "Marathi",
    "kn": "Kannada",
}

QUERY_ALIASES = {
    "आय": "income",
    "उत्पन्न": "income",
    "आदाय": "income",
    "income": "income",
    "salary": "income",
    "earnings": "income",
    "\u0c86\u0ca6\u0cbe\u0caf": "income",
    "\u0c86\u0ca6\u0cbe\u0caf\u0ca6": "income",
    "प्रमाणपत्र": "certificate",
    "प्रमाण": "certificate",
    "ಪ್ರಮಾಣಪತ್ರ": "certificate",
    "certificate": "certificate",
    "जात": "caste",
    "जाती": "caste",
    "ಜಾತಿ": "caste",
    "caste": "caste",
    "sc": "caste",
    "st": "caste",
    "obc": "caste",
    "domicile": "domicile residence",
    "residence": "residence domicile",
    "resident": "residence domicile",
    "निवास": "residence domicile",
    "रहिवासी": "residence domicile",
    "ವಾಸಸ್ಥಳ": "residence domicile",
    "birth": "birth certificate",
    "जन्म": "birth certificate",
    "ಹುಟ್ಟು": "birth certificate",
    "death": "death certificate",
    "मृत्यू": "death certificate",
    "ಸಾವು": "death certificate",
    "scholarship": "scholarship education student",
    "छात्रवृत्ति": "scholarship education student",
    "शिष्यवृत्ती": "scholarship education student",
    "ವಿದ್ಯಾರ್ಥಿವೇತನ": "scholarship education student",
    "pension": "pension senior widow disability",
    "पेन्शन": "pension senior widow disability",
    "ಪಿಂಚಣಿ": "pension senior widow disability",
    "ration": "ration food pds nfsa",
    "राशन": "ration food pds nfsa",
    "रेशन": "ration food pds nfsa",
    "ರೇಷನ್": "ration food pds nfsa",
    "farmer": "farmer agriculture kisan",
    "किसान": "farmer agriculture kisan",
    "शेतकरी": "farmer agriculture kisan",
    "ರೈತ": "farmer agriculture kisan",
    "housing": "housing shelter home",
    "घर": "housing shelter home",
    "ಮನೆ": "housing shelter home",
    "women": "women female maternity",
    "महिला": "women female maternity",
    "ಮಹಿಳೆ": "women female maternity",
    "pregnant": "maternity pregnancy mother",
    "status": "status track application",
    "track": "status track application",
    "स्थिती": "status track application",
    "स्थितीचा": "status track application",
    "ಸ್ಥಿತಿ": "status track application",
    "महाराष्ट्र": "maharashtra",
    "महाराष्ट्रात": "maharashtra",
    "महाराष्ट्रासाठी": "maharashtra",
    "ಕರ್ನಾಟಕ": "karnataka",
    "ಮಹಾರಾಷ್ಟ್ರ": "maharashtra",
}


def normalize_text(value: object) -> str:
    text = "" if value is None else str(value)
    text = text.casefold()
    text = re.sub(r"[_\-\/]+", " ", text)
    text = re.sub(r"[^\w\s\u0900-\u097f\u0c80-\u0cff]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def tokenize(value: object) -> list[str]:
    return [token for token in normalize_text(value).split(" ") if token]


def expanded_terms(value: object) -> list[str]:
    terms = tokenize(value)
    expanded: list[str] = []
    for term in terms:
        expanded.append(term)
        alias = QUERY_ALIASES.get(term)
        if alias:
            expanded.extend(tokenize(alias))
    return dedupe(expanded)


def dedupe(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        if value and value not in seen:
            output.append(value)
            seen.add(value)
    return output


def detect_language(value: object) -> str:
    text = "" if value is None else str(value)
    kannada = sum(1 for char in text if "\u0c80" <= char <= "\u0cff")
    devanagari = sum(1 for char in text if "\u0900" <= char <= "\u097f")
    if kannada:
        return "kn"
    if devanagari:
        marathi_markers = ("माझ", "मला", "आहे", "नाही", "करायच", "शेतकरी", "रहिवासी")
        normalized = normalize_text(text)
        if any(marker in normalized for marker in marathi_markers):
            return "mr"
        return "hi"
    return "en"


def language_name(code: str) -> str:
    return LANGUAGE_LABELS.get(code, "English")
