from __future__ import annotations

import re
import unicodedata
from typing import Literal

from app.core.text import normalize_text


Locale = Literal["en", "hi", "mr", "kn"]
LANGUAGES = {"en": "English", "hi": "Hindi", "mr": "Marathi", "kn": "Kannada"}

# These terms augment search only. Citizen wording and source passages remain intact.
ALIASES = {
    "caste validity certificate": ("जात वैधता प्रमाणपत्र", "जात वैधता", "जाति वैधता", "ಜಾತಿ ಸಿಂಧುತ್ವ ಪ್ರಮಾಣಪತ್ರ"),
    "caste and income certificate": ("जात आणि उत्पन्न प्रमाणपत्र", "जाति और आय प्रमाणपत्र", "ಜಾತಿ ಮತ್ತು ಆದಾಯ ಪ್ರಮಾಣಪತ್ರ"),
    "income certificate": ("आय प्रमाण पत्र", "आय प्रमाणपत्र", "उत्पन्न प्रमाणपत्र", "उत्पन्नाचा दाखला", "ಆದಾಯ ಪ್ರಮಾಣಪತ್ರ", "ಆದಾಯ ದೃಢೀಕರಣ"),
    "caste certificate": ("जाति प्रमाण पत्र", "जाति प्रमाणपत्र", "जात प्रमाणपत्र", "जातीचा दाखला", "ಜಾತಿ ಪ್ರಮಾಣಪತ್ರ"),
    "scholarship": ("शिष्यवृत्ती", "छात्रवृत्ति", "ವಿದ್ಯಾರ್ಥಿವೇತನ", "ವಿದ್ಯಾರ್ಥಿ ವೇತನ"),
    "college fees": ("कॉलेजची फी", "महाविद्यालयाची फी", "कॉलेज की फीस", "कॉलेज फीस", "ಕಾಲೇಜು ಶುಲ್ಕ"),
    "pm kisan": ("पीएम किसान", "पी एम किसान", "पंतप्रधान किसान", "ಪಿಎಂ ಕಿಸಾನ್", "ಪ್ರಧಾನಮಂತ್ರಿ ಕಿಸಾನ್"),
    "maharashtra": ("महाराष्ट्रासाठी", "महाराष्ट्रात", "महाराष्ट्र", "ಮಹಾರಾಷ್ಟ್ರದಲ್ಲಿ", "ಮಹಾರಾಷ್ಟ್ರ"),
    "karnataka": ("कर्नाटकात", "कर्नाटक", "ಕರ್ನಾಟಕದಲ್ಲಿ", "ಕರ್ನಾಟಕದ", "ಕರ್ನಾಟಕ"),
    "delhi": ("दिल्ली", "ದೆಹಲಿಯಲ್ಲಿ", "ದೆಹಲಿ"),
    "gujarat": ("गुजरातमध्ये", "गुजरात", "ಗುಜರಾತ್"),
    "tamil nadu": ("तमिलनाडु", "तामिळनाडू", "ತಮಿಳುನಾಡು", "ತಮಿಳುನಾಡಿನಲ್ಲಿ"),
    "telangana": ("तेलंगाना", "तेलंगणा", "ತೆಲಂಗಾಣ"),
    "andhra pradesh": ("आंध्र प्रदेश", "आंध्रप्रदेश", "ಆಂಧ್ರ ಪ್ರದೇಶ", "ಆಂಧ್ರಪ್ರದೇಶ"),
    "kerala": ("केरल", "केरळ", "ಕೇರಳ", "ಕೇರಳದಲ್ಲಿ"),
    "goa": ("गोवा", "ಗೋವಾ"),
    "madhya pradesh": ("मध्य प्रदेश", "मध्यप्रदेश", "ಮಧ್ಯಪ್ರದೇಶ"),
    "uttar pradesh": ("उत्तर प्रदेश", "उत्तरप्रदेश", "ಉತ್ತರ ಪ್ರದೇಶ", "ಉತ್ತರಪ್ರದೇಶ"),
    "rajasthan": ("राजस्थान", "ರಾಜಸ್ಥಾನ"),
    "bihar": ("बिहार", "ಬಿಹಾರ"),
    "odisha": ("ओडिशा", "ओडिसा", "ಒಡಿಶಾ"),
    "punjab": ("पंजाब", "ಪಂಜಾಬ್"),
    "haryana": ("हरियाणा", "ಹರಿಯಾಣ"),
    "west bengal": ("पश्चिम बंगाल", "ಪಶ್ಚಿಮ ಬಂಗಾಳ"),
    "tumakuru": ("तुमकूर", "तुमकुरू", "ತುಮಕೂರಿನಲ್ಲಿ", "ತುಮಕೂರಿನ", "ತುಮಕೂರು", "ತುಮಕೂರ"),
    "mumbai": ("मुंबईत", "मुंबई", "ಮುಂಬೈನಲ್ಲಿ", "ಮುಂಬೈ"),
    "documents": ("कागदपत्रांची", "कागदपत्रे", "दस्तावेज़", "दस्तावेज", "दस्तावेजों", "ದಾಖಲೆಗಳು", "ದಾಖಲೆಗಳ"),
    "deadline": ("अंतिम तारीख", "अंतिम तिथि", "शेवटची तारीख", "ಕೊನೆಯ ದಿನಾಂಕ", "ಗಡುವು"),
}

PHRASES = {normalize_text(source): target for target, aliases in ALIASES.items() for source in aliases}
PATTERN = re.compile(r"(?<!\S)(?:" + "|".join(re.escape(phrase) for phrase in sorted(PHRASES, key=len, reverse=True)) + r")(?!\S)")


STRINGS = {
    "Which academic year are you asking about?": ("आप किस शैक्षणिक वर्ष के बारे में पूछ रहे हैं?", "तुम्ही कोणत्या शैक्षणिक वर्षाबद्दल विचारत आहात?", "ನೀವು ಯಾವ ಶೈಕ್ಷಣಿಕ ವರ್ಷದ ಬಗ್ಗೆ ಕೇಳುತ್ತಿದ್ದೀರಿ?"),
    "Which district are you applying in?": ("आप किस ज़िले में आवेदन कर रहे हैं?", "तुम्ही कोणत्या जिल्ह्यात अर्ज करत आहात?", "ನೀವು ಯಾವ ಜಿಲ್ಲೆಯಲ್ಲಿ ಅರ್ಜಿ ಸಲ್ಲಿಸುತ್ತಿದ್ದೀರಿ?"),
    "Which state should the service cover? Try your goal again with one state.": ("यह सेवा किस राज्य के लिए चाहिए? किसी एक राज्य का नाम लिखें।", "ही सेवा कोणत्या राज्यासाठी हवी आहे? एका राज्याचे नाव लिहा.", "ಈ ಸೇವೆ ಯಾವ ರಾಜ್ಯಕ್ಕೆ ಬೇಕು? ಒಂದು ರಾಜ್ಯದ ಹೆಸರನ್ನು ನಮೂದಿಸಿ."),
    "No supported service matched this goal. Use the official portal for the state in your goal.": ("इस लक्ष्य से मेल खाने वाली सेवा नहीं मिली। संबंधित राज्य का आधिकारिक पोर्टल देखें।", "या उद्दिष्टाशी जुळणारी सेवा सापडली नाही. संबंधित राज्याचे अधिकृत पोर्टल पाहा.", "ಈ ಗುರಿಗೆ ಹೊಂದುವ ಸೇವೆ ಸಿಗಲಿಲ್ಲ. ಸಂಬಂಧಿತ ರಾಜ್ಯದ ಅಧಿಕೃತ ಪೋರ್ಟಲ್ ನೋಡಿ."),
    "No supported service matched this goal. Try including the scheme name or the service you need.": ("कोई समर्थित सेवा नहीं मिली। योजना या सेवा का नाम लिखें।", "जुळणारी सेवा सापडली नाही. योजनेचे किंवा सेवेचे नाव लिहा.", "ಬೆಂಬಲಿತ ಸೇವೆ ಸಿಗಲಿಲ್ಲ. ಯೋಜನೆ ಅಥವಾ ಸೇವೆಯ ಹೆಸರನ್ನು ನಮೂದಿಸಿ."),
    "Check the original official source.": ("मूल आधिकारिक स्रोत देखें।", "मूळ अधिकृत स्रोत पाहा.", "ಮೂಲ ಅಧಿಕೃತ ಮೂಲವನ್ನು ನೋಡಿ."),
    "The available reviewed evidence is insufficient to answer this question.": ("इस प्रश्न का उत्तर देने के लिए समीक्षा किए गए स्रोत पर्याप्त नहीं हैं।", "या प्रश्नाचे उत्तर देण्यासाठी पडताळलेले पुरावे पुरेसे नाहीत.", "ಈ ಪ್ರಶ್ನೆಗೆ ಉತ್ತರಿಸಲು ಪರಿಶೀಲಿಸಿದ ಮೂಲಗಳು ಸಾಕಾಗುವುದಿಲ್ಲ."),
    "Remove personal identifiers or links, then ask a general question about the service.": ("व्यक्तिगत पहचान या लिंक हटाकर सेवा के बारे में सामान्य प्रश्न पूछें।", "वैयक्तिक ओळख किंवा दुवे काढून सेवेबद्दल सामान्य प्रश्न विचारा.", "ವೈಯಕ್ತಿಕ ಗುರುತು ಅಥವಾ ಲಿಂಕ್‌ಗಳನ್ನು ತೆಗೆದು ಸೇವೆಯ ಕುರಿತು ಸಾಮಾನ್ಯ ಪ್ರಶ್ನೆ ಕೇಳಿ."),
}


def localize(text: str, locale: Locale) -> str:
    return STRINGS[text][("hi", "mr", "kn").index(locale)] if locale != "en" and text in STRINGS else text


def search_text(value: str) -> str:
    return PATTERN.sub(lambda match: PHRASES[match[0]], normalize_text(value))


def retrieval_query(value: str) -> str:
    aliases = dict.fromkeys(PHRASES[match[0]] for match in PATTERN.finditer(normalize_text(value)))
    return f"{value}\n{' '.join(aliases)}"[:1500] if aliases else value


def ascii_digits(value: str) -> str:
    return "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in value)
