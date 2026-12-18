"""Local company registry. Freight records live in a separate database per company."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from ..db.models import utcnow_iso
from secrets import compare_digest, token_hex, token_urlsafe
from tempfile import NamedTemporaryFile
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..domain.exceptions import NotFoundError, ValidationFailureError

EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


class CompanyProfile(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    administrator: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=254)
    country: str = Field(min_length=2, max_length=80)
    timezone: str = Field(max_length=80)
    language: str = Field(pattern="^(en|az|ru)$")
    currency: str = Field(pattern="^[A-Z]{3}$")
    business_type: str = Field(pattern="^(procurement|forwarding|both)$")
    contact: str = Field(default="", max_length=300)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return normal_email(value)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError("Use an IANA time zone such as Asia/Baku") from None
        return value


def normal_email(value: str) -> str:
    address = value.strip().casefold()
    if len(address) > 254 or not EMAIL.fullmatch(address):
        raise ValueError("Enter a valid email address")
    return address


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password: str, salt: str) -> str:
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


class CompanyRegistry:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.path = self.root / "registry.sqlite3"
        with self.transaction() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS companies (
                    id TEXT PRIMARY KEY, name_key TEXT NOT NULL UNIQUE, profile TEXT NOT NULL,
                    strictness TEXT NOT NULL DEFAULT 'standard', step INTEGER NOT NULL DEFAULT 2
                );
                CREATE TABLE IF NOT EXISTS commercial (
                    company_id TEXT NOT NULL REFERENCES companies(id), id TEXT NOT NULL,
                    payload TEXT NOT NULL, PRIMARY KEY (company_id,id)
                );
                CREATE TABLE IF NOT EXISTS company_weights (
                    company_id TEXT PRIMARY KEY REFERENCES companies(id), weights TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit (
                    company_id TEXT NOT NULL REFERENCES companies(id), actor TEXT NOT NULL,
                    action TEXT NOT NULL, subject TEXT NOT NULL, time REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS imports (
                    id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id), actor TEXT NOT NULL,
                    kind TEXT NOT NULL, filename TEXT NOT NULL, records TEXT NOT NULL, time REAL NOT NULL
                );
            """)
        self.path.chmod(0o600)
        self._migrate_accounts()
        with self.transaction(write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS password_resets (
                user_id TEXT PRIMARY KEY REFERENCES user_accounts(id) ON DELETE CASCADE,
                salt TEXT NOT NULL, verifier TEXT NOT NULL, requested REAL NOT NULL,
                attempts INTEGER NOT NULL, window_start REAL NOT NULL, requests INTEGER NOT NULL
            )""")
        # Older registries retain their historical account links for audit attribution.
        with self.transaction(write=True) as db:
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS sole_workspace_owner "
                       "ON company_memberships(company_id) WHERE role='owner'")
            db.execute("DELETE FROM member_sessions WHERE member_id IN "
                       "(SELECT id FROM company_memberships WHERE role!='owner')")

    def _migrate_accounts(self) -> None:
        with self.transaction(write=True) as db:
            tables = {row["name"] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "user_accounts" in tables:
                return
            if "members" in tables:
                # A separate read connection can back up the committed state while this
                # transaction holds the writer lock. NamedTemporaryFile creates it at 0600.
                with NamedTemporaryFile(dir=self.root, prefix="registry-before-memberships-",
                                        suffix=".sqlite3", delete=False) as file:
                    backup = Path(file.name)
                source = sqlite3.connect(self.path)
                target = sqlite3.connect(backup)
                try:
                    source.backup(target)
                finally:
                    target.close()
                    source.close()
            db.execute("""
                CREATE TABLE user_accounts (
                    id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
                    salt TEXT NOT NULL, password TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE company_memberships (
                    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES user_accounts(id),
                    company_id TEXT NOT NULL REFERENCES companies(id), role TEXT NOT NULL,
                    permissions TEXT NOT NULL, UNIQUE(user_id, company_id)
                )
            """)
            db.execute("CREATE INDEX memberships_by_company ON company_memberships(company_id)")
            db.execute("""
                CREATE TABLE member_sessions (
                    digest TEXT PRIMARY KEY,
                    member_id TEXT NOT NULL REFERENCES company_memberships(id) ON DELETE CASCADE,
                    expires REAL NOT NULL
                )
            """)
            if "members" in tables:
                db.execute("INSERT INTO user_accounts SELECT id,email,name,salt,password FROM members")
                db.execute("INSERT INTO company_memberships SELECT id,id,company_id,role,permissions FROM members")
                if "sessions" in tables:
                    db.execute("INSERT INTO member_sessions SELECT * FROM sessions WHERE expires>?", (time.time(),))

    @contextmanager
    def transaction(self, *, write: bool = False):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        finally:
            db.close()

    @staticmethod
    def _audit(db, company: str, actor: str, action: str, subject: str) -> None:
        db.execute("INSERT INTO audit VALUES (?,?,?,?,?)", (company, actor, action, subject, utcnow_iso()))

    @staticmethod
    def _create_account(db, email: str, name: str, password: str) -> str:
        if not 12 <= len(password) <= 128:
            raise ValidationFailureError("Use a password between 12 and 128 characters.")
        if db.execute("SELECT 1 FROM user_accounts WHERE email=?", (email,)).fetchone():
            raise ValidationFailureError("This account already exists. Sign in with your existing account.")
        user, salt = uuid4().hex, token_hex(16)
        db.execute("INSERT INTO user_accounts VALUES (?,?,?,?,?)",
                   (user, email, name, salt, password_hash(password, salt)))
        return user

    def register(self, profile: CompanyProfile, password: str) -> str:
        company = uuid4().hex
        with self.transaction(write=True) as db:
            key = " ".join(profile.name.casefold().split())
            if db.execute("SELECT 1 FROM companies WHERE name_key=?", (key,)).fetchone():
                raise ValidationFailureError("A workspace with this name exists. Please choose another name.")
            db.execute("INSERT INTO companies(id,name_key,profile) VALUES (?,?,?)",
                       (company, key, profile.model_dump_json()))
            user = self._create_account(db, profile.email, profile.administrator, password)
            member = uuid4().hex
            db.execute("INSERT INTO company_memberships VALUES (?,?,?,'owner','[]')",
                       (member, user, company))
            self._audit(db, company, member, "company_registered", company)
        return member

    @staticmethod
    def _authenticate(row: sqlite3.Row | None, password: str) -> bool:
        hashed = password_hash(password, row["salt"] if row else "0" * 32)
        return row is not None and compare_digest(hashed, row["password"])

    def login(self, email: str, password: str) -> list[dict]:
        if len(password) > 128:
            return []
        with self.transaction() as db:
            row = db.execute("SELECT id,salt,password FROM user_accounts WHERE email=?",
                             (email.strip().casefold(),)).fetchone()
            if not self._authenticate(row, password):
                return []
            memberships = db.execute("""
                SELECT m.id AS membership_id, c.id, c.profile
                FROM company_memberships m JOIN companies c ON c.id=m.company_id
                WHERE m.user_id=? AND m.role='owner' ORDER BY c.name_key
            """, (row["id"],)).fetchall()
        return [{"membership_id": row["membership_id"], "id": row["id"],
                 "name": json.loads(row["profile"])["name"]} for row in memberships]

    def issue_session(self, member: str) -> str:
        token = token_urlsafe(32)
        with self.transaction(write=True) as db:
            db.execute("DELETE FROM member_sessions WHERE expires <= ?", (time.time(),))
            result = db.execute("""
                INSERT INTO member_sessions
                SELECT ?, id, ? FROM company_memberships WHERE id=? AND role='owner'
            """, (digest(token), time.time()+8*3600, member))
            if not result.rowcount:
                raise NotFoundError("Company membership unavailable.")
        return token

    def revoke_session(self, token: str) -> None:
        with self.transaction(write=True) as db:
            db.execute("DELETE FROM member_sessions WHERE digest=?", (digest(token),))

    def identity(self, token: str | None) -> dict | None:
        if not token:
            return None
        with self.transaction() as db:
            row = db.execute("""
                SELECT m.id,u.email,u.name,m.company_id,m.role,c.profile,c.step,c.strictness
                FROM member_sessions s JOIN company_memberships m ON m.id=s.member_id
                JOIN user_accounts u ON u.id=m.user_id
                JOIN companies c ON c.id=m.company_id WHERE m.role='owner' AND s.digest=? AND s.expires>?
            """, (digest(token), time.time())).fetchone()
        if not row:
            return None
        return {**dict(row), "profile": json.loads(row["profile"])}

    def save_language(self, owner: dict, language: str) -> None:
        with self.transaction(write=True) as db:
            db.execute("UPDATE companies SET profile=json_set(profile, '$.language', ?) WHERE id=?",
                       (language, owner["company_id"]))
            self._audit(db, owner["company_id"], owner["id"], "language_changed", language)

    def save_setup(self, owner: dict, strictness: str, complete: bool) -> None:
        if strictness not in {"flexible", "standard", "strict"}:
            raise ValidationFailureError("Select an available strictness preset.")
        with self.transaction(write=True) as db:
            db.execute("UPDATE companies SET strictness=?,step=max(step,?) WHERE id=?",
                       (strictness, 4 if complete else 3, owner["company_id"]))
            self._audit(db, owner["company_id"], owner["id"], "setup_saved", strictness)

    def weights(self, identity: dict, update: list[int] | None = None) -> list[int]:
        from .performance import DEFAULT
        company = identity["company_id"]
        with self.transaction(write=update is not None) as db:
            if update is not None:
                db.execute("INSERT OR REPLACE INTO company_weights VALUES (?,?)", (company, json.dumps(update)))
                self._audit(db, company, identity["id"], "ranking_weights", json.dumps(update))
            row = db.execute("SELECT weights FROM company_weights WHERE company_id=?", (company,)).fetchone()
            return json.loads(row[0]) if row else DEFAULT

    def import_history(self, company: str) -> list[dict]:
        with self.transaction() as db:
            return [dict(row) for row in db.execute(
                "SELECT id,kind,filename,time FROM imports WHERE company_id=? ORDER BY rowid DESC", (company,))]

    def companies(self) -> list[dict]:
        with self.transaction() as db:
            return [dict(row) for row in db.execute("SELECT id,profile FROM companies")]
