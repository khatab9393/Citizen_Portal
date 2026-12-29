"""Service guides and document status logic. Plain code, not AI."""
from datetime import date

SOON_DAYS = 180
OPTIONAL_DOCS = {"driver_license"}  # not everyone drives, so "missing" is not a warning

DOC_TYPES = {
    "national_id": "National ID",
    "passport": "Passport",
    "birth_certificate": "Birth Certificate",
    "driver_license": "Driver's License",
}
VALIDITY_YEARS = {"national_id": 10, "passport": 5, "driver_license": 5, "birth_certificate": None}
NUMBER_PREFIX = {"national_id": "2", "passport": "3", "birth_certificate": "4", "driver_license": "5"}

SERVICES = {
    "passport_issue": dict(name="New passport", doc="passport",
        needs="National ID, birth certificate, two passport photos with a white background, and the applicant in person.",
        keywords=["passport", "new", "apply", "issue", "get"]),
    "passport_renew": dict(name="Passport renewal", doc="passport",
        needs="Old passport, national ID, and two passport photos with a white background. Renew at least 6 months before it expires.",
        keywords=["passport", "renew", "renewal", "expire", "expiry"]),
    "id_issue": dict(name="New national ID", doc="national_id",
        needs="Birth certificate, proof of address, and two photos.",
        keywords=["id", "identity", "national", "new", "apply", "issue", "get"]),
    "id_renew": dict(name="National ID renewal", doc="national_id",
        needs="Your old national ID and two photos.",
        keywords=["id", "identity", "national", "renew", "renewal", "expire"]),
    "birth_cert_issue": dict(name="Birth certificate", doc="birth_certificate",
        needs="Hospital birth notification or two witnesses, plus a parent's ID.",
        keywords=["birth", "certificate", "born", "get", "issue"]),
    "license_issue": dict(name="New driver's license", doc="driver_license",
        needs="National ID, medical check, driving test certificate, and two photos.",
        keywords=["license", "licence", "driving", "driver", "new", "apply", "issue", "get"]),
    "license_renew": dict(name="Driver's license renewal", doc="driver_license",
        needs="Old license, national ID, and a medical check.",
        keywords=["license", "licence", "driving", "driver", "renew", "renewal", "expire"]),
}

ISSUE_FOR = {"national_id": "id_issue", "passport": "passport_issue",
             "birth_certificate": "birth_cert_issue", "driver_license": "license_issue"}
RENEW_FOR = {"national_id": "id_renew", "passport": "passport_renew",
             "driver_license": "license_renew"}  # birth certificates don't expire

STATUS_TEXT = {"valid": "Valid", "expiring_soon": "Expiring soon", "expired": "Expired", "missing": "Missing"}


def new_number(dtype, cid, rng):
    return f"{NUMBER_PREFIX[dtype]}{cid:03d}{rng.randint(1000, 9999)}"


def doc_status(expiry_iso, today=None):
    today = today or date.today()
    if not expiry_iso:
        return "valid", None
    days = (date.fromisoformat(expiry_iso) - today).days
    if days < 0:
        return "expired", days
    if days <= SOON_DAYS:
        return "expiring_soon", days
    return "valid", days


def build_wallet(rows_by_type):
    items = []
    for t, label in DOC_TYPES.items():
        r = rows_by_type.get(t)
        if not r:
            svc = ISSUE_FOR[t]
            items.append(dict(type=t, label=label, status="missing", status_text=STATUS_TEXT["missing"],
                              number=None, issue_date=None, expiry_date=None, days_left=None,
                              action=dict(service=svc, label=SERVICES[svc]["name"])))
            continue
        st, days = doc_status(r["expiry_date"])
        action = None
        if st in ("expired", "expiring_soon") and t in RENEW_FOR:
            svc = RENEW_FOR[t]
            action = dict(service=svc, label=SERVICES[svc]["name"])
        items.append(dict(type=t, label=label, status=st, status_text=STATUS_TEXT[st],
                          number=r["number"], issue_date=r["issue_date"],
                          expiry_date=r["expiry_date"], days_left=days, action=action))
    return items


def wallet_summary(items):
    lines = []
    for i in items:
        if i["status"] == "missing":
            lines.append(f"- {i['label']}: the citizen does not have one")
        elif i["status"] == "expired":
            lines.append(f"- {i['label']}: expired {-i['days_left']} days ago")
        elif i["status"] == "expiring_soon":
            lines.append(f"- {i['label']}: expires in {i['days_left']} days")
        else:
            lines.append(f"- {i['label']}: valid")
    return "\n".join(lines)
