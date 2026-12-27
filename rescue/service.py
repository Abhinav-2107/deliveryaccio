import hashlib
import json
import re
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path

from . import agent, intent
from .tms import Client, TmsError


def stamp():
    return datetime.now(timezone.utc).isoformat()


def dumps(value):
    return json.dumps(value, ensure_ascii=False)


def masked(text):
    text = str(text)
    if re.search(r"\b(flat|house|plot|street|apartment|address|lane|road)\s*[-#:]?\s*\d", text, re.I):
        return "[address message redacted]"
    return re.sub(r"(?<!\d)(?:\+?91[ -]?)?[6-9]\d{9}(?!\d)", "[phone]", text)


def address_parts(raw, pin, city):
    raw = re.sub(r"(?i)(?:\b(?:pincode|pin code|postal code|zip)|पिनकोड|பின்கோடு)\s*[: -]*\d{5,6}(?!\d)", "", raw)
    raw = re.sub(r"(?<!\d)\d{5,6}(?!\d)", "", raw)
    raw = re.sub(r"(?i)[, ]+\b(?:pincode|pin code|pin|postal code|zip)\b[ ,]*$", "", raw)
    t = re.sub(r"(?i)\b(?:pin(?:code| code)?|postal code|zip)\s*[: -]*" + pin, "", raw)
    t = re.sub(r"(?i)(?:pincode|pin code|பின்கோடு)\s*[: -]*\d{5}(?!\d)", "", t)
    t = t.replace(pin, "").strip(" ,.")
    t = re.sub(r"(?i)^.*?(?:it is|address is|address galat hai\.?|address wrong\.?|correct address is|full address:|முகவரி தவறு\.|पता गलत है।)\s*[:,-]?\s*", "", t)
    beginning = re.search(r"(?i)\b(?:flat|house|plot|door no\.?|[a-z]-\d+)\s*\d*", t)
    if beginning:
        t = t[beginning.start():]
    match = re.search(r"(?i)(?:near\s+|landmark\s*[: -]+|opposite\s+)(.+?)(?:\s+ke paas)?$", t)
    if not match:
        match = re.search(r"(?i)([^,]+?)\s+(?:ke paas|के पास|அருகில்)(?:\s*,?\s*)$", t)
    if not match:
        # A landmark following the last comma is common in address replies.
        match = re.search(r",\s*([^,]+)$", t)
        if match and not re.search(r"school|atm|store|hospital|station|mall|bank|school|park", match.group(1), re.I):
            match = None
    if not match:
        return None
    landmark = match.group(1).strip(" ,.")
    line = t[:match.start()].strip(" ,.")
    if not line or not re.search(r"\d", line) or not landmark:
        return None
    return {"line1": line, "landmark": landmark, "city": city, "pincode": pin}


class Store:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.brands = json.loads((Path(__file__).resolve().parent.parent / "brands.json").read_text(encoding="utf-8"))
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (
                  id TEXT PRIMARY KEY, awb TEXT, ndr TEXT, tenant TEXT, event TEXT,
                  state TEXT, created TEXT, updated TEXT, UNIQUE(tenant,ndr));
                CREATE TABLE IF NOT EXISTS timeline (
                  seq INTEGER PRIMARY KEY AUTOINCREMENT, sid TEXT, at TEXT, kind TEXT, detail TEXT);
                CREATE TABLE IF NOT EXISTS opted (identity TEXT PRIMARY KEY);
            """)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def log(self, sid, kind, detail):
        with self.db() as db:
            db.execute("INSERT INTO timeline(sid,at,kind,detail) VALUES(?,?,?,?)",
                       (sid, stamp(), kind, dumps(detail)))

    def get(self, sid):
        with self.db() as db:
            row = db.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if not row:
            raise KeyError("Conversation not found")
        row = dict(row)
        row["event"] = json.loads(row["event"])
        row["state"] = json.loads(row["state"])
        return row

    def save(self, row):
        with self.db() as db:
            db.execute("UPDATE sessions SET state=?,updated=? WHERE id=?",
                       (dumps(row["state"]), stamp(), row["id"]))

    def create(self, event, key):
        with self.lock:
            return self._create(event, key)

    def _create(self, event, key):
        tenant = hashlib.sha256(key.encode()).hexdigest() if key else "demo"
        with self.db() as db:
            existing = db.execute("SELECT id FROM sessions WHERE tenant=? AND ndr=?",
                                  (tenant, event["ndr_id"])).fetchone()
            if existing:
                return self.get(existing["id"]), False
            sid = str(uuid.uuid4())
            lang = event.get("customer", {}).get("preferred_language") or "en"
            lang = {"hindi": "hi", "tamil": "ta"}.get(lang, lang)
            if lang not in agent.TEXT:
                lang = "en"
            policy = {**self.brands["default"], **self.brands.get(event["brand"], {})}
            if lang not in policy["languages"]:
                lang = policy["languages"][0]
            # Keep only the fields needed for the desk and the conversation.
            safe = {k: event.get(k) for k in ("ndr_id", "awb", "brand", "reason_code", "attempted_at")}
            safe["city"] = event.get("address", {}).get("city", "")
            phone = event.get("customer", {}).get("phone", "")
            identity = hashlib.sha256((tenant + ":" + phone).encode()).hexdigest() if phone else ""
            opted = bool(identity and db.execute("SELECT 1 FROM opted WHERE identity=?", (identity,)).fetchone())
            state = {"lang": lang, "status": "opted_out" if opted else "active", "pending": None,
                     "reminded": False, "human": False, "identity": identity, "key": key}
            db.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?,?)",
                       (sid, event["awb"], event["ndr_id"], tenant, dumps(safe), dumps(state), stamp(), stamp()))
        self.log(sid, "ndr", {"reason": event["reason_code"]})
        if not opted:
            self.log(sid, "agent", {"text": agent.start(event, lang, policy["tone"])})
        return self.get(sid), True

    def timeline(self, sid):
        with self.db() as db:
            rows = db.execute("SELECT at,kind,detail FROM timeline WHERE sid=? ORDER BY seq", (sid,)).fetchall()
        return [{"at": r["at"], "kind": r["kind"], **json.loads(r["detail"])} for r in rows]

    def list(self):
        with self.db() as db:
            rows = db.execute("SELECT * FROM sessions ORDER BY created DESC").fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["event"] = json.loads(item["event"])
            item["state"] = json.loads(item["state"])
            result.append(item)
        return result

    def opt(self, identity):
        if identity:
            with self.db() as db:
                db.execute("INSERT OR IGNORE INTO opted VALUES(?)", (identity,))

    def is_opted(self, identity):
        if not identity:
            return False
        with self.db() as db:
            return bool(db.execute("SELECT 1 FROM opted WHERE identity=?", (identity,)).fetchone())


class Service:
    def __init__(self, store, client_factory=Client):
        self.store = store
        self.client = client_factory
        self.locks = {}
        self.guard = threading.Lock()
        self.brands = store.brands

    def policy(self, row):
        return {**self.brands["default"], **self.brands.get(row["event"]["brand"], {})}

    def lock(self, sid):
        with self.guard:
            return self.locks.setdefault(sid, threading.RLock())

    def start(self, awb, key):
        event = next(self.client(key).events(awb), None)
        if not event:
            raise KeyError("Open NDR not found")
        row, _ = self.store.create(event, key)
        return row["id"], [x["text"] for x in self.store.timeline(row["id"]) if x["kind"] == "agent"][:1]

    def write(self, row, action, payload):
        state = row["state"]
        key = state["key"]
        op = hashlib.sha256((row["ndr"] + ":" + action).encode()).hexdigest()
        # Persist the exact operation before attempting a write. Retries reuse its key.
        existing = state.get("operation")
        if existing and existing["action"] != action:
            raise TmsError("An earlier update needs desk review")
        if existing:
            payload = existing["payload"]
        else:
            state["operation"] = {"action": action, "payload": payload, "key": op}
            self.store.save(row)
            self.store.log(row["id"], "write_pending", {"action": action})
        paths = {"reattempt": "reattempt", "address": "address", "prepaid": "payment-mode",
                 "rto": "rto", "opt_out": "opt-out"}
        if key:
            self.client(key).request("/v1/shipments/" + row["awb"] + "/" + paths[action], payload, op)
        state["outcome"] = action
        state["operation"] = None
        state["pending"] = None
        state["status"] = "opted_out" if action == "opt_out" else "resolved"
        self.store.save(row)
        self.store.log(row["id"], "write_complete", {"action": action})

    def manual(self, sid, action, payload):
        with self.lock(sid):
            row = self.store.get(sid)
            s = row["state"]
            if not s.get("human") or s["status"] != "active" or self.store.is_opted(s.get("identity")):
                raise ValueError("An active desk takeover is required")
            if s.get("operation"):
                raise ValueError("An earlier write is awaiting reconciliation")
            if action not in self.policy(row)["allowed_actions"]:
                raise ValueError("Action unavailable for this brand")
            if action == "reattempt":
                day = datetime.strptime(payload["date"], "%Y-%m-%d").date()
                today = datetime.now(agent.IST).date()
                if not today <= day <= today + timedelta(days=3) or day.weekday() == 6:
                    raise ValueError("Choose today through three days ahead, excluding Sunday")
                if payload["slot"] not in ("morning", "afternoon", "evening"):
                    raise ValueError("Invalid slot")
                payload = {"date": day.isoformat(), "slot": payload["slot"], "note": "Desk confirmed slot"}
            elif action == "address":
                if not re.fullmatch(r"[1-9]\d{5}", payload.get("pincode", "")):
                    raise ValueError("Invalid pincode")
                if not all(payload.get(k) for k in ("line1", "landmark", "city")):
                    raise ValueError("Address, landmark and city are required")
                if s["key"] and not self.client(s["key"]).request("/v1/pincodes/" + payload["pincode"])["serviceable"]:
                    raise ValueError("Pincode is not serviceable")
                payload = {k: payload[k] for k in ("line1", "landmark", "city", "pincode")}
            elif action == "prepaid":
                payload = {"mode": "prepaid"}
            elif action == "rto":
                payload = {"reason": "Desk confirmed customer requested return"}
            else:
                raise ValueError("Unknown action")
            self.write(row, action, payload)

    def message(self, sid, text):
        with self.lock(sid):
            row = self.store.get(sid)
            s = row["state"]
            if s["status"] == "opted_out" or self.store.is_opted(s.get("identity")):
                return []
            lang = agent.language(text, s["lang"])
            action, payload = agent.classify(text, s.get("pending"))
            if lang not in self.policy(row)["languages"] and action != "opt_out":
                s["status"] = "handoff"
                self.store.save(row)
                self.store.log(sid, "handoff", {"reason": "Language outside brand policy"})
                return []
            if action == "opt_out" and lang not in self.policy(row)["languages"]:
                lang = s["lang"]
            s["lang"] = lang
            # Address content is deliberately omitted from the desk event log.
            private = row["event"]["reason_code"] == "ADDRESS_ISSUE" or action == "address"
            self.store.log(sid, "customer", {"text": "[address message redacted]" if private and action not in
                           ("opt_out", "commit", "close") else masked(text)})
            def reply(message, private_detail=False):
                self.store.save(row)
                self.store.log(sid, "agent", {"text": "[address confirmation sent]" if private_detail else message})
                return [message]
            if action == "opt_out":
                self.store.opt(s.get("identity"))
                # An unacknowledged prior write must never prevent opt-out.
                s.pop("operation", None)
                s["status"] = "opted_out"
                self.store.save(row)
                try:
                    self.write(row, "opt_out", {})
                except TmsError:
                    self.store.log(sid, "write_failed", {"action": "opt_out", "handoff": True})
                return reply(agent.say(lang, "stop"))
            if s["status"] != "active" or s.get("human"):
                return []
            if action == "close":
                s["status"] = "closed"
                return reply(agent.say(lang, "close"))
            if action == "promise":
                s["pending"] = None
                return reply(agent.say(lang, "promise"))
            if (not s.get("pending") and row["event"]["reason_code"] == "CUSTOMER_REFUSED"
                    and re.fullmatch(r"\s*(yes|haan|han|हाँ|हां|ஆம்|ஆமாம்)([,. ]*(correct|sahi hai|सही है|சரி))?[.! ]*", text, re.I)):
                action, payload = "rto", {"reason": "Customer requested return"}
            if action == "commit":
                p = payload
                try:
                    self.write(row, p["action"], p["payload"])
                except TmsError:
                    self.store.log(sid, "write_failed", {"action": p["action"]})
                    return reply(agent.say(lang, "handoff"))
                return reply(agent.say(lang, "done"))
            if s.get("operation"):
                return reply(agent.say(lang, "handoff"))
            if action == "address":
                key = s["key"]
                raw = payload["raw"]
                if s.get("address_partial") and not re.search(r"flat|house|plot|street|apartment|नंबर|வீடு", raw, re.I):
                    raw = s["address_partial"] + ", pincode " + payload["pincode"]
                try:
                    valid = self.client(key).request("/v1/pincodes/" + payload["pincode"])["serviceable"] if key else True
                except TmsError:
                    return reply(agent.say(lang, "handoff"))
                if not valid:
                    s["address_partial"] = raw
                    s["pending"] = None
                    return reply(agent.say(lang, "pin"))
                parts = address_parts(raw, payload["pincode"], row["event"]["city"])
                if not parts:
                    s["address_partial"] = raw
                    return reply(agent.say(lang, "address"))
                s.pop("address_partial", None)
                payload = parts
            if row["event"]["reason_code"] == "ADDRESS_ISSUE" and re.search(r"(?<!\d)\d{5}(?!\d)", text):
                s["address_partial"] = text
                s["pending"] = None
                return reply(agent.say(lang, "address"))
            if (row["event"]["reason_code"] == "ADDRESS_ISSUE" and action == "redirect"
                    and re.search(r"flat|house|plot|landmark|near|ke paas|street|apartment", text, re.I)):
                s["address_partial"] = (s.get("address_partial", "") + ", " + text).strip(", ")
                return reply(agent.say(lang, "address"))
            if action in ("reattempt", "address", "prepaid", "rto"):
                if action not in self.policy(row)["allowed_actions"]:
                    s["pending"] = None
                    s["status"] = "handoff"
                    return reply(agent.say(lang, "handoff"))
                s["pending"] = {"action": action, "payload": payload}
                detail = agent.detail_text(lang, action, payload)
                return reply(agent.say(lang, "confirm", detail=detail), action == "address")
            if action == "slot":
                return reply(agent.say(lang, "slot"))
            if action == "redirect":
                hint = intent.predict(text)
                question = {"slot": "slot", "address": "address", "prepaid": "cod", "rto": "refused"}.get(hint, "redirect")
                return reply(agent.say(lang, question))
            return reply(agent.say(lang, "redirect"))

    def tick(self, seconds=1800):
        now = datetime.now(timezone.utc)
        for row in self.store.list():
            with self.lock(row["id"]):
                row = self.store.get(row["id"])
                s = row["state"]
                if s.get("operation"):
                    op = s["operation"]
                    try:
                        self.write(row, op["action"], op["payload"])
                    except TmsError:
                        pass
                    continue
                if s["status"] != "active" or s.get("human") or self.store.is_opted(s.get("identity")):
                    continue
                timeline = self.store.timeline(row["id"])
                last = datetime.fromisoformat(timeline[-1]["at"])
                if (now - last).total_seconds() < seconds:
                    continue
                if not s["reminded"]:
                    s["reminded"] = True
                    self.store.log(row["id"], "agent", {"text": agent.say(s["lang"], "remind")})
                else:
                    s["status"] = "handoff"
                    self.store.log(row["id"], "agent", {"text": agent.say(s["lang"], "handoff")})
                self.store.save(row)
