"""Conservative parsers for explicit value spans. Keep the citizen's original text."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from unicodedata import normalize

from app.core.locales import ascii_digits


EN = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
WORDS = {word: number for number, word in enumerate(EN)}
WORDS.update(dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10))))
for number, words in {
    0: "शून्य ಸೊನ್ನೆ", 1: "एक ಒಂದು", 2: "दो दोन ಎರಡು", 3: "तीन ಮೂರು", 4: "चार ನಾಲ್ಕು",
    5: "पाँच पांच पाच ಐದು", 6: "छह सहा ಆರು", 7: "सात ಏಳು", 8: "आठ ಎಂಟು", 9: "नौ नऊ ಒಂಬತ್ತು",
    10: "दस दहा ಹತ್ತು", 11: "ग्यारह अकरा ಹನ್ನೊಂದು", 12: "बारह बारा ಹನ್ನೆರಡು",
    13: "तेरह तेरा ಹದಿಮೂರು", 14: "चौदह चौदा ಹದಿನಾಲ್ಕು", 15: "पंद्रह पंधरा ಹದಿನೈದು",
    16: "सोलह सोळा ಹದಿನಾರು", 17: "सत्रह सतरा ಹದಿನೇಳು", 18: "अठारह अठरा ಹದಿನೆಂಟು",
    19: "उन्नीस एकोणीस ಹತ್ತೊಂಬತ್ತು", 20: "बीस वीस ಇಪ್ಪತ್ತು", 21: "इक्कीस एकवीस ಇಪ್ಪತ್ತೊಂದು",
    22: "बाईस बावीस ಇಪ್ಪತ್ತೆರಡು", 23: "तेईस तेवीस ಇಪ್ಪತ್ತಮೂರು", 24: "चौबीस चोवीस ಇಪ್ಪತ್ತನಾಲ್ಕು",
    25: "पच्चीस पंचवीस ಇಪ್ಪತ್ತೈದು", 26: "छब्बीस छब्बिस सव्वीस ಇಪ್ಪತ್ತಾರು",
    27: "सत्ताईस सत्ताइस सत्तावीस ಇಪ್ಪತ್ತೇಳು", 28: "अट्ठाईस अठ्ठावीस ಇಪ್ಪತ್ತೆಂಟು",
    29: "उनतीस एकोणतीस ಇಪ್ಪತ್ತೊಂಬತ್ತು", 30: "तीस ಮೂವತ್ತು", 40: "चालीस चाळीस ನಲವತ್ತು",
    50: "पचास पन्नास ಐವತ್ತು", 60: "साठ ಅರವತ್ತು", 70: "सत्तर ಎಪ್ಪತ್ತು",
    75: "पचहत्तर पंच्याहत्तर ಎಪ್ಪತ್ತೈದು", 80: "अस्सी ऐंशी ಎಂಬತ್ತು",
    90: "नब्बे नव्वद ತೊಂಬತ್ತು", 95: "पंचानवे पंच्याण्णव ತೊಂಬತ್ತೈದು",
}.items():
    WORDS.update({word: number for word in words.split()})
for start, rows in {
    31: ("इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस",
         "एकतीस बत्तीस तेहतीस चौतीस पस्तीस छत्तीस सदतीस अडतीस एकोणचाळीस"),
    41: ("इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास",
         "एकेचाळीस बेचाळीस त्रेचाळीस चव्वेचाळीस पंचेचाळीस सेहेचाळीस सत्तेचाळीस अठ्ठेचाळीस एकोणपन्नास"),
    51: ("इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ",
         "एकावन्न बावन्न त्रेपन्न चौपन्न पंचावन्न छप्पन्न सत्तावन्न अठ्ठावन्न एकोणसाठ"),
    61: ("इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर",
         "एकसष्ट बासष्ट त्रेसष्ट चौसष्ट पासष्ट सहासष्ट सदुसष्ट अडुसष्ट एकोणसत्तर"),
    71: ("इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी",
         "एकाहत्तर बहात्तर त्र्याहत्तर चौऱ्याहत्तर पंच्याहत्तर शहात्तर सत्याहत्तर अठ्ठ्याहत्तर एकोणऐंशी"),
    81: ("इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी",
         "एक्याऐंशी ब्याऐंशी त्र्याऐंशी चौऱ्याऐंशी पंच्याऐंशी शहाऐंशी सत्त्याऐंशी अठ्ठ्याऐंशी एकोणनव्वद"),
    91: ("इक्यानवे बानवे तिरानवे चौरानवे पंचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे",
         "एक्याण्णव ब्याण्णव त्र्याण्णव चौऱ्याण्णव पंच्याण्णव शहाण्णव सत्त्याण्णव अठ्ठ्याण्णव नव्याण्णव"),
}.items():
    for row in rows:
        WORDS.update({normalize("NFKC", word).replace("़", ""): number for number, word in enumerate(row.split(), start)})
WORDS.update({prefix + suffix: tens + digit for tens, prefix in {
    30: "ಮೂವತ್ತ", 40: "ನಲವತ್ತ", 50: "ಐವತ್ತ", 60: "ಅರವತ್ತ", 70: "ಎಪ್ಪತ್ತ", 80: "ಎಂಬತ್ತ", 90: "ತೊಂಬತ್ತ",
}.items() for digit, suffix in enumerate(("ೊಂದು", "ೆರಡು", "ಮೂರು", "ನಾಲ್ಕು", "ೈದು", "ಾರು", "ೇಳು", "ೆಂಟು", "ೊಂಬತ್ತು"), 1)})
SCALES = {word: value for value, names in {
    100: "hundred सौ शंभर ನೂರು", 1000: "thousand हजार ಸಾವಿರ",
    100000: "lakh lakhs lac लाख लाखों ಲಕ್ಷ", 1000000: "million millions",
    10000000: "crore crores करोड़ करोड कोटी ಕೋಟಿ",
}.items() for word in names.split()}
COMPOUND = {"एकशे": "एक शंभर", "दोनशे": "दोन शंभर", "दीड": "1.5",
            "डेढ़": "1.5", "सवा": "1.25", "सव्वा": "1.25", "ढाई": "2.5", "अडीच": "2.5",
            "ನೂರ": "ನೂರು", "ನೂರಾ": "ನೂರು"}
NUMBER = re.compile(r"(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.\d{1,2})?")
YEAR_RANGE = re.compile(r"(?<![\d/-])(20\d{2})\s*[-–—/]\s*(?:20)?(\d{2})(?![\d/-])")
DATE_NUMERIC = re.compile(r"(?:([0-9]{4})[-/]([0-9]{1,2})[-/]([0-9]{1,2})|([0-9]{1,2})[-/.]([0-9]{1,2})[-/.]([0-9]{4}))")


def clean(value):
    return ascii_digits(normalize("NFKC", value).casefold().replace("़", "")).strip()


def number(value):
    value = clean(value)
    if NUMBER.fullmatch(value):
        return Decimal(value.replace(",", ""))
    parts = " ".join(COMPOUND.get(word, word) for word in value.replace("-", " ").split()).split()
    total = group = 0
    previous = 10**12
    last = None
    if not parts:
        return None
    for word in parts:
        if word in {"and", "आणि", "और", "ಮತ್ತು"} and last == "scale":
            continue
        if word in SCALES:
            scale = SCALES[word]
            if scale == 100:
                if group >= 10 or last == "hundred":
                    return None
                group, last = (group or 1) * 100, "hundred"
            else:
                if scale >= previous or (not group and last is not None):
                    return None
                total, group = total + (group or 1) * scale, 0
                previous, last = scale, "scale"
            continue
        term = WORDS.get(word)
        if term is None and NUMBER.fullmatch(word):
            term = Decimal(word.replace(",", ""))
        if term is None or last == "ones" or (last == "tens" and not 0 < term < 10):
            return None
        group += term
        last = "tens" if term in range(20, 100, 10) else "ones"
    return Decimal(total + group)


def money(value):
    text = clean(value).strip(" ।.!?")
    text = re.sub(r"^(?:₹|inr\b|rs\.?\s|(?:annual |household |family )?income (?:is|:)|(?:राशि|रक्कम|ಮೊತ್ತ)\s*[:=-]?)\s*", "", text)
    text = text.removesuffix(" per year").strip()
    text = re.sub(r"\s*(?:rupees?|inr|रुपये|रुपए|रु\.|रूपये|ರೂಪಾಯಿ(?:ಗಳು)?)(?:\s+(?:है|आहे))?$", "", text).strip()
    parsed = number(text)
    if parsed is None or not 0 <= parsed <= 10**10 or parsed != parsed.quantize(Decimal(".01")):
        return None
    return int(parsed) if parsed == int(parsed) else float(parsed)


def period(value):
    text = clean(value).strip(" ।.!?")
    matches = YEAR_RANGE.findall(text)
    if matches:
        unique = {(int(first), int(second)) for first, second in matches}
        if len(unique) == 1:
            first, second = next(iter(unique))
            return f"{first}-{second:02}" if (first + 1) % 100 == second else None
        return None
    text = re.sub(r"^(?:(?:academic|financial) year(?: is)?|शैक्षणिक वर्ष|आर्थिक वर्ष|ಶೈಕ್ಷಣಿಕ ವರ್ಷ|ಹಣಕಾಸು ವರ್ಷ)\s*[:=-]?\s*", "", text)
    text = re.sub(r"\s+(?:है|आहे|ಆಗಿದೆ)$", "", text)
    words = text.replace("–", " ").replace("—", " ").split()
    resolved = set()
    for cut in range(1, len(words)):
        first = number(" ".join(words[:cut]))
        second = number(" ".join(words[cut:]).removeprefix("to ").removeprefix("से ").removeprefix("ते "))
        if first is not None and second is not None and 2000 <= first <= 2099 and first == int(first) and (
            second == first + 1 or second == (first + 1) % 100
        ):
            resolved.add(f"{int(first)}-{int(second) % 100:02}")
    return next(iter(resolved)) if len(resolved) == 1 else None


MONTHS = {
    word: month for month, labels in enumerate((
        "january jan जनवरी जानेवारी ಜನವರಿ", "february feb फरवरी फेब्रुवारी ಫೆಬ್ರವರಿ",
        "march mar मार्च ಮಾರ್ಚ್", "april apr अप्रैल एप्रिल ಏಪ್ರಿಲ್",
        "may मई मे ಮೇ", "june jun जून ಜೂನ್", "july jul जुलाई जुलै ಜುಲೈ",
        "august aug अगस्त ऑगस्ट ಆಗಸ್ಟ್", "september sep सितंबर सप्टेंबर ಸೆಪ್ಟೆಂಬರ್",
        "october oct अक्टूबर ऑक्टोबर ಅಕ್ಟೋಬರ್", "november nov नवंबर नोव्हेंबर ನವೆಂಬರ್",
        "december dec दिसंबर डिसेंबर ಡಿಸೆಂಬರ್",
    ), 1) for word in labels.split()
}


def date_value(value):
    text = clean(value).strip(" ।.")
    matched = DATE_NUMERIC.fullmatch(text)
    if matched:
        y, m, d, d2, m2, y2 = matched.groups()
        parts = int(y or y2), int(m or m2), int(d or d2)
    else:
        words = text.split()
        positions = [index for index, word in enumerate(words) if word in MONTHS]
        if len(positions) != 1:
            return None
        index = positions[0]
        day, year = number(" ".join(words[:index])), number(" ".join(words[index + 1:]))
        if day is None or year is None or day != int(day) or year != int(year) or not 1900 <= year <= 2099:
            return None
        parts = int(year), MONTHS[words[index]], int(day)
    try:
        return date(*parts).isoformat()
    except ValueError:
        return None


def critical_values(text):
    """Find labelled values in a transcript without rewriting or accepting them."""
    values = []
    for span in re.split(r"[;।!?\n]|\.(?!\d)", text):
        if re.search(r"year|वर्ष|ವರ್ಷ", span, re.I) or YEAR_RANGE.search(clean(span)):
            values.append({"field": "year", "original": span.strip(), "value": period(span)})
        if re.search(r"₹|\b(?:rupees?|inr)\b|रुपये|रुपए|रूपये|ರೂಪಾಯಿ", span, re.I):
            prefix = re.split(r"\b(?:amount|income)(?: is)?\s*:?|राशि|रक्कम|ಮೊತ್ತ", span, flags=re.I)[-1]
            amount = money(prefix)
            if amount is None and prefix.count("₹") == 1:
                amount = money(prefix[prefix.index("₹"):])
            values.append({"field": "amount", "original": span.strip(), "value": amount})
        if re.search(r"\b(?:issue date|document date|issued on)\b|दिनांक|ದಿನಾಂಕ", span, re.I):
            value = re.split(r"\b(?:issue date|document date|issued on)\b|दिनांक|ದಿನಾಂಕ", span, flags=re.I)[-1].strip(" :")
            if value:
                values.append({"field": "date", "original": span.strip(), "value": date_value(value)})
    return values[:8]
