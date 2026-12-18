"""Persistence adapters for company registry transactions."""
import json
import sqlite3


def store(db: sqlite3.Connection, company: str, draft: dict) -> None:
    db.execute("INSERT INTO commercial (company_id,id,payload) VALUES (?,?,?) "
               "ON CONFLICT(company_id,id) DO UPDATE SET payload=excluded.payload",
               (company, draft["id"], json.dumps(draft)))


def drafts(db: sqlite3.Connection, company: str) -> list[dict]:
    rows = db.execute("SELECT payload FROM commercial WHERE company_id=? ORDER BY rowid DESC", (company,))
    return [json.loads(row[0]) for row in rows]


def find(db: sqlite3.Connection, company: str, identifier: str) -> dict | None:
    result = db.execute("SELECT payload FROM commercial WHERE company_id=? AND id=?",
                        (company, identifier)).fetchone()
    return json.loads(result[0]) if result else None


def suppliers(db: sqlite3.Connection, company: str) -> list[dict]:
    directory = {}
    for row in db.execute("SELECT records FROM imports WHERE company_id=? AND kind='suppliers' ORDER BY rowid",
                          (company,)):
        for supplier in json.loads(row[0]):
            directory[supplier["supplier_id"].casefold()] = supplier
    return list(directory.values())
