"""Creates the fake "government" database: 30 citizens, offices, slots, a few booked appointments."""
import os
import random
from datetime import date, timedelta

from .db import DB_PATH, get_conn, init_db
from .services import DOC_TYPES, build_wallet, new_number

TODAY = date.today


def off(days):
    return (TODAY() + timedelta(days=days)).isoformat()


MALE = ["Ahmed", "Mohamed", "Omar", "Ali", "Hassan", "Khalid", "Ibrahim", "Yousif", "Osman", "Mustafa",
        "Tarig", "Hatim", "Abdelrahman", "Majid", "Salih", "Adil", "Faisal", "Nasr", "Badr", "Kamal"]
FEMALE = ["Fatima", "Sara", "Amna", "Mariam", "Hiba", "Rania", "Nada", "Samah", "Zainab", "Asma",
          "Sulafa", "Duaa", "Eman", "Reem", "Salma", "Layla", "Huda", "Nahla"]
FAMILY = ["Eltayeb", "Abdalla", "Idris", "Babiker", "Hamid", "Suliman", "Eltahir", "Gaffar", "Musa", "Adam",
          "Saeed", "Bashir", "Eldood", "Karar", "Mahgoub", "Nour", "Ismail", "Zaki"]

# The first five are fixed so there are clear cases to try.
FIXED = [
    ("Ahmed Mohamed Ali", "1995-03-14", dict(
        national_id=(-1000, 2600), passport=(-800, 2850), birth_certificate=("1995-03-20", None), driver_license=(-500, 1300))),
    ("Fatima Osman Ibrahim", "1998-08-02", dict(
        national_id=(-700, 2900), passport=(-3150, 45), birth_certificate=("1998-08-10", None))),
    ("Omar Ibrahim Hassan", "1990-11-23", dict(
        national_id=(-1500, 2100), passport=(-1000, 2650), birth_certificate=("1990-12-01", None), driver_license=(-1900, -30))),
    ("Sara Khalid Ahmed", "2001-05-19", dict(national_id=(-200, 3400))),
    ("Mohamed Eltayeb Yousif", "1988-01-07", dict(
        national_id=(-3700, -20), birth_certificate=("1988-01-15", None), driver_license=(-1200, 100))),
]

# A few generated citizens get a passport that ends within a month (handy for reminder demos).
FORCE_PASSPORT = {1006: 11, 1007: 19, 1008: 26, 1009: 28}


def _state_days(rng, state):
    if state == "valid":
        return rng.randint(200, 2500)
    if state == "soon":
        return rng.randint(5, 170)
    return -rng.randint(3, 400)


def _random_docs(rng, birth):
    docs = {}
    plan = [("national_id", .93, [65, 15, 20]), ("passport", .70, [60, 20, 20]),
            ("driver_license", .50, [55, 20, 25])]
    for dtype, presence, weights in plan:
        if rng.random() < presence:
            exp = _state_days(rng, rng.choices(["valid", "soon", "expired"], weights=weights)[0])
            docs[dtype] = (exp - rng.randint(1500, 3650), exp)
    if rng.random() < .80:
        b = date.fromisoformat(birth) + timedelta(days=rng.randint(5, 90))
        docs["birth_certificate"] = (b.isoformat(), None)
    return docs


def seed(reset=True):
    if reset and os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    init_db()
    rng = random.Random(42)
    people, used = [], set()
    for name, birth, docs in FIXED:
        people.append((name, birth, docs)); used.add(name)
    while len(people) < 30:
        female = rng.random() < .45
        name = f"{rng.choice(FEMALE if female else MALE)} {rng.choice(MALE)} {rng.choice(FAMILY)}"
        if name in used:
            continue
        used.add(name)
        birth = date(rng.randint(1958, 2005), rng.randint(1, 12), rng.randint(1, 28)).isoformat()
        people.append((name, birth, _random_docs(rng, birth)))

    c = get_conn()
    try:
        wallets = {}
        for i, (name, birth, docs) in enumerate(people):
            no = str(1001 + i)
            cid = c.execute("INSERT INTO citizens(national_no,pin,name,birth_date) VALUES(?,?,?,?)",
                            (no, "1234", name, birth)).lastrowid
            if int(no) in FORCE_PASSPORT:
                docs = dict(docs)
                docs["passport"] = (-1500, FORCE_PASSPORT[int(no)])
            rows = {}
            for dtype, (a, b) in docs.items():
                if dtype == "birth_certificate":
                    issue, expiry = a, None
                else:
                    issue, expiry = off(a), (off(b) if b is not None else None)
                num = new_number(dtype, cid, rng)
                c.execute("INSERT INTO documents(citizen_id,type,number,issue_date,expiry_date) VALUES(?,?,?,?,?)",
                          (cid, dtype, num, issue, expiry))
                rows[dtype] = dict(number=num, issue_date=issue, expiry_date=expiry)
            wallets[cid] = build_wallet(rows)

        offices = [
            ("Passports & Immigration", "Khartoum", "passport_issue,passport_renew"),
            ("Civil Registry", "Omdurman", "id_issue,id_renew,birth_cert_issue"),
            ("Traffic Department", "Port Sudan", "license_issue,license_renew"),
            ("Civil Registry & Passports", "Port Sudan", "id_issue,id_renew,passport_issue,passport_renew,birth_cert_issue"),
            ("Traffic Department", "Khartoum", "license_issue,license_renew"),
            ("Civil Registry & Passports", "Kassala", "id_issue,id_renew,passport_issue,passport_renew,birth_cert_issue"),
        ]
        for name, city, services in offices:
            oid = c.execute("INSERT INTO offices(name,city,services) VALUES(?,?,?)", (name, city, services)).lastrowid
            for day in range(1, 22):
                dt = TODAY() + timedelta(days=day)
                if dt.weekday() in (4, 5):  # Friday, Saturday
                    continue
                for hhmm in ("09:00", "10:00", "11:00", "12:00", "13:00", "14:00"):
                    taken = -1 if rng.random() < .3 else None  # -1 = booked by someone else
                    c.execute("INSERT INTO slots(office_id,starts_at,booked_by) VALUES(?,?,?)",
                              (oid, f"{dt.isoformat()} {hhmm}", taken))

        # Some citizens already booked an appointment for a document that needs attention.
        candidates = [(cid, it["action"]["service"]) for cid, items in wallets.items() for it in items
                      if it["action"] and it["type"] != "driver_license" and cid > 5]
        rng.shuffle(candidates)
        booked = set()
        for cid, service in candidates:
            if len(booked) >= 8 or cid in booked:
                continue
            slot = c.execute("""SELECT s.id FROM slots s JOIN offices o ON o.id=s.office_id
                                WHERE s.booked_by IS NULL AND (',' || o.services || ',') LIKE ?
                                ORDER BY RANDOM() LIMIT 1""", (f"%,{service},%",)).fetchone()
            if not slot:
                continue
            c.execute("UPDATE slots SET booked_by=? WHERE id=?", (cid, slot["id"]))
            c.execute("INSERT INTO appointments(citizen_id,service,slot_id,created_at) VALUES(?,?,?,?)",
                      (cid, service, slot["id"], TODAY().isoformat() + "T09:00:00"))
            booked.add(cid)
        c.commit()
    finally:
        c.close()


if __name__ == "__main__":
    seed()
    print("Database created at", DB_PATH)
    print("Citizens 1001 to 1030, PIN 1234")
