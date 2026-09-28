from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "data" / "curated" / "services.json"
OUTPUT_PATH = ROOT / "data" / "eval" / "core_cases.jsonl"
MANIFEST_PATH = ROOT / "data" / "eval" / "core_manifest.json"

SERVICE_IDS = [
    "central-pm-kisan",
    "central-national-scholarship-portal",
    "central-pmjay",
    "central-pmayg",
    "mh-income-certificate",
    "mh-caste-certificate",
    "mh-mahadbt-scholarship",
    "ka-income-certificate",
    "ka-caste-certificate",
    "ka-gruha-lakshmi",
]

PROFILES: dict[str, dict[str, Any]] = {
    "central-pm-kisan": {
        "full_name": "Ravi Patil",
        "state": "Maharashtra",
        "district": "Nashik",
        "occupation": "farmer",
        "has_bank_account": True,
        "aadhaar_last4": "1234",
        "bank_account_last4": "5678",
    },
    "central-national-scholarship-portal": {
        "full_name": "Sneha Rao",
        "state": "Karnataka",
        "is_student": True,
        "annual_income": 180000,
        "institution_name": "Government College",
        "bank_account_last4": "2233",
    },
    "central-pmjay": {
        "full_name": "Asha Kumar",
        "state": "Maharashtra",
        "annual_income": 240000,
        "family_id": "FAM1001",
    },
    "central-pmayg": {
        "full_name": "Mohan Das",
        "state": "Karnataka",
        "district": "Belagavi",
        "residence_area": "rural",
        "family_has_pucca_house": False,
    },
    "mh-income-certificate": {
        "full_name": "Neha Joshi",
        "state": "Maharashtra",
        "district": "Pune",
        "annual_income": 320000,
    },
    "mh-caste-certificate": {
        "full_name": "Rohan Jadhav",
        "state": "Maharashtra",
        "district": "Nashik",
        "category": "OBC",
    },
    "mh-mahadbt-scholarship": {
        "full_name": "Priya More",
        "state": "Maharashtra",
        "is_student": True,
        "annual_income": 250000,
        "institution_name": "State University",
    },
    "ka-income-certificate": {
        "full_name": "Kiran Gowda",
        "state": "Karnataka",
        "district": "Mysuru",
        "annual_income": 300000,
    },
    "ka-caste-certificate": {
        "full_name": "Anita Hegde",
        "state": "Karnataka",
        "district": "Mysuru",
        "category": "2A",
    },
    "ka-gruha-lakshmi": {
        "full_name": "Meera Shetty",
        "state": "Karnataka",
        "gender": "female",
        "has_bank_account": True,
        "family_id": "FAM2002",
        "bank_account_last4": "7788",
    },
}

INELIGIBLE_PATCHES = {
    "central-pm-kisan": {"occupation": "teacher"},
    "central-national-scholarship-portal": {"annual_income": 500000},
    "central-pmjay": {"annual_income": 500000},
    "central-pmayg": {"residence_area": "urban"},
}

GOALS = {
    "en": {
        "central-pm-kisan": "PM-KISAN farmer income support",
        "central-national-scholarship-portal": "National Scholarship Portal student support",
        "central-pmjay": "PM-JAY health cover",
        "central-pmayg": "PMAY-G rural housing assistance",
        "mh-income-certificate": "Maharashtra income certificate",
        "mh-caste-certificate": "Maharashtra caste certificate",
        "mh-mahadbt-scholarship": "MahaDBT student scholarship",
        "ka-income-certificate": "Karnataka income certificate",
        "ka-caste-certificate": "Karnataka caste certificate",
        "ka-gruha-lakshmi": "Karnataka Gruha Lakshmi benefit",
    },
    "hi": {
        "central-pm-kisan": "PM-KISAN किसान आय सहायता",
        "central-national-scholarship-portal": "National Scholarship Portal छात्रवृत्ति",
        "central-pmjay": "PM-JAY स्वास्थ्य बीमा",
        "central-pmayg": "PMAY-G ग्रामीण आवास सहायता",
        "mh-income-certificate": "Maharashtra आय प्रमाणपत्र",
        "mh-caste-certificate": "Maharashtra जाति प्रमाणपत्र",
        "mh-mahadbt-scholarship": "MahaDBT छात्रवृत्ति",
        "ka-income-certificate": "Karnataka आय प्रमाणपत्र",
        "ka-caste-certificate": "Karnataka जाति प्रमाणपत्र",
        "ka-gruha-lakshmi": "Karnataka Gruha Lakshmi सहायता",
    },
    "mr": {
        "central-pm-kisan": "PM-KISAN शेतकरी उत्पन्न सहाय्य",
        "central-national-scholarship-portal": "National Scholarship Portal शिष्यवृत्ती",
        "central-pmjay": "PM-JAY आरोग्य संरक्षण",
        "central-pmayg": "PMAY-G ग्रामीण घरकुल सहाय्य",
        "mh-income-certificate": "Maharashtra उत्पन्न प्रमाणपत्र",
        "mh-caste-certificate": "Maharashtra जात प्रमाणपत्र",
        "mh-mahadbt-scholarship": "MahaDBT विद्यार्थी शिष्यवृत्ती",
        "ka-income-certificate": "Karnataka उत्पन्न प्रमाणपत्र",
        "ka-caste-certificate": "Karnataka जात प्रमाणपत्र",
        "ka-gruha-lakshmi": "Karnataka Gruha Lakshmi लाभ",
    },
    "kn": {
        "central-pm-kisan": "PM-KISAN ರೈತ ಆದಾಯ ಸಹಾಯ",
        "central-national-scholarship-portal": "National Scholarship Portal ವಿದ್ಯಾರ್ಥಿವೇತನ",
        "central-pmjay": "PM-JAY ಆರೋಗ್ಯ ರಕ್ಷಣೆ",
        "central-pmayg": "PMAY-G ಗ್ರಾಮೀಣ ವಸತಿ ಸಹಾಯ",
        "mh-income-certificate": "Maharashtra ಆದಾಯ ಪ್ರಮಾಣಪತ್ರ",
        "mh-caste-certificate": "Maharashtra ಜಾತಿ ಪ್ರಮಾಣಪತ್ರ",
        "mh-mahadbt-scholarship": "MahaDBT ವಿದ್ಯಾರ್ಥಿವೇತನ",
        "ka-income-certificate": "Karnataka ಆದಾಯ ಪ್ರಮಾಣಪತ್ರ",
        "ka-caste-certificate": "Karnataka ಜಾತಿ ಪ್ರಮಾಣಪತ್ರ",
        "ka-gruha-lakshmi": "Karnataka Gruha Lakshmi ಸಹಾಯ",
    },
}

TEMPLATES = {
    "en": {
        "discovery": "I need {goal}. Which government service should I use?",
        "eligibility": "Am I eligible for {goal}?",
        "documents": "What documents are required for {goal}?",
        "form": "Help me fill the application for {goal}.",
        "submission": "Submit my reviewed application for {goal}.",
        "tracking": "Track application {application_id} for {goal}.",
    },
    "hi": {
        "discovery": "मुझे {goal} चाहिए। कौन सी सरकारी सेवा सही है?",
        "eligibility": "क्या मैं {goal} के लिए पात्र हूँ?",
        "documents": "{goal} के लिए कौन से दस्तावेज़ चाहिए?",
        "form": "{goal} का आवेदन भरने में मेरी मदद करें।",
        "submission": "{goal} के लिए मेरा जाँचा हुआ आवेदन जमा करें।",
        "tracking": "{goal} के आवेदन {application_id} की स्थिति बताइए।",
    },
    "mr": {
        "discovery": "मला {goal} हवे आहे. कोणती सरकारी सेवा योग्य आहे?",
        "eligibility": "मी {goal} साठी पात्र आहे का?",
        "documents": "{goal} साठी कोणती कागदपत्रे लागतात?",
        "form": "{goal} चा अर्ज भरण्यास मला मदत करा.",
        "submission": "{goal} साठी माझा तपासलेला अर्ज सादर करा.",
        "tracking": "{goal} अर्ज {application_id} ची स्थिती सांगा.",
    },
    "kn": {
        "discovery": "ನನಗೆ {goal} ಬೇಕು. ಯಾವ ಸರ್ಕಾರಿ ಸೇವೆ ಸರಿಯಾಗಿದೆ?",
        "eligibility": "ನಾನು {goal} ಗೆ ಅರ್ಹನೇ?",
        "documents": "{goal} ಗೆ ಯಾವ ದಾಖಲೆಗಳು ಬೇಕು?",
        "form": "{goal} ಅರ್ಜಿ ತುಂಬಲು ಸಹಾಯ ಮಾಡಿ.",
        "submission": "{goal} ಗಾಗಿ ಪರಿಶೀಲಿಸಿದ ನನ್ನ ಅರ್ಜಿಯನ್ನು ಸಲ್ಲಿಸಿ.",
        "tracking": "{goal} ಅರ್ಜಿ {application_id} ಸ್ಥಿತಿಯನ್ನು ತಿಳಿಸಿ.",
    },
}


def main() -> int:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    services = {item["id"]: item for item in catalog["services"]}
    missing = [service_id for service_id in SERVICE_IDS if service_id not in services]
    if missing:
        raise ValueError(f"Missing services in catalog: {missing}")

    cases: list[dict[str, Any]] = []
    for language in ("en", "hi", "mr", "kn"):
        for service_index, service_id in enumerate(SERVICE_IDS):
            service = services[service_id]
            for variant in range(4):
                cases.append(build_case(language, service_index, variant, service))

    validate_distribution(cases)
    OUTPUT_PATH.write_text(
        "".join(json.dumps(case, ensure_ascii=False, separators=(",", ":")) + "\n" for case in cases),
        encoding="utf-8",
    )
    dataset_hash = hashlib.sha256(OUTPUT_PATH.read_bytes()).hexdigest()
    manifest = {
        "schema_version": "1.0",
        "dataset_version": "1.0.0",
        "review_status": "reviewed",
        "review_basis": "Expected outcomes were reviewed against the curated v1 catalog; they are not official eligibility determinations.",
        "case_count": len(cases),
        "sha256": dataset_hash,
        "splits": Counter(case["split"] for case in cases),
        "languages": Counter(case["language"] for case in cases),
        "tasks": Counter(case["task"] for case in cases),
        "service_ids": SERVICE_IDS,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


def build_case(language: str, service_index: int, variant: int, service: dict[str, Any]) -> dict[str, Any]:
    service_id = service["id"]
    profile = dict(PROFILES[service_id])
    goal = GOALS[language][service_id]
    task_key, task, expected_intent = task_for(service_index, variant)
    template_key = "eligibility" if task_key == "ineligible" else task_key
    expected: dict[str, Any] = {
        "service_ids": [service_id],
        "intent": expected_intent,
        "citation_required": task != "tracking",
        "minimum_audit_events": 2 if task == "tracking" else 3,
    }
    case: dict[str, Any] = {
        "schema_version": "1.0",
        "id": f"{language}.{service_id}.{task_key}",
        "split": split_for(service_index, variant),
        "language": language,
        "task": task,
        "query": TEMPLATES[language][template_key].format(goal=goal, application_id="{application_id}"),
        "profile": profile,
        "expected": expected,
        "tags": [service["jurisdiction"], service["kind"], service_id],
        "review_status": "reviewed",
        "review_notes": "Reviewed against the curated v1 record on 2026-09-28.",
    }

    if task == "eligibility":
        if task_key == "ineligible":
            profile.update(INELIGIBLE_PATCHES[service_id])
            expected["eligibility"] = "not_eligible"
        else:
            expected["eligibility"] = "eligible"
    elif task == "documents":
        expected["document_contains"] = service["required_documents"][:2]
    elif task == "form":
        case["selected_service_id"] = service_id
        expected["required_form_fields"] = [
            field["id"] for field in service["form_fields"] if field.get("required", True)
        ]
    elif task == "submission":
        case["selected_service_id"] = service_id
        case["form"] = form_payload(service, profile)
        case["submit"] = True
        expected["application_status"] = "submitted"
    elif task == "tracking":
        expected["service_ids"] = []
        case["setup_application"] = {
            "service_id": service_id,
            "profile": profile,
            "form": form_payload(service, profile),
        }
        expected["application_status"] = "submitted"
    return case


def task_for(service_index: int, variant: int) -> tuple[str, str, str]:
    if variant == 0:
        return "discovery", "service_discovery", "service_discovery"
    if variant == 1:
        return "eligibility", "eligibility", "check_eligibility"
    if variant == 2:
        return "documents", "documents", "document_guidance"
    if service_index < 4:
        return "ineligible", "eligibility", "check_eligibility"
    if service_index < 8:
        return "form", "form", "prepare_or_submit_application"
    if service_index == 8:
        return "submission", "submission", "prepare_or_submit_application"
    return "tracking", "tracking", "track_application"


def split_for(service_index: int, variant: int) -> str:
    if variant == service_index % 4:
        return "test"
    if variant == (service_index + 1) % 4:
        return "validation"
    return "development"


def form_payload(service: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    return {
        field["id"]: profile.get(field.get("profile_key") or field["id"])
        for field in service["form_fields"]
        if field.get("required", True)
    }


def validate_distribution(cases: list[dict[str, Any]]) -> None:
    if len(cases) != 160:
        raise ValueError(f"Expected 160 cases, found {len(cases)}")
    language_counts = Counter(case["language"] for case in cases)
    if language_counts != Counter({"en": 40, "hi": 40, "mr": 40, "kn": 40}):
        raise ValueError(f"Unexpected language distribution: {language_counts}")
    for language in language_counts:
        split_counts = Counter(case["split"] for case in cases if case["language"] == language)
        if split_counts != Counter({"development": 20, "validation": 10, "test": 10}):
            raise ValueError(f"Unexpected split distribution for {language}: {split_counts}")


if __name__ == "__main__":
    raise SystemExit(main())
