import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from rescue.service import Store, Service, dumps
from rescue.tms import Client, TmsError

ROOT = Path(__file__).resolve().parent
BUILD_REVISION = "demo-initialization-v2"
DB = os.environ.get("DB_PATH", "/tmp/pilot.sqlite3" if os.environ.get("VERCEL") else str(ROOT / "pilot.sqlite3"))
if os.environ.get("DATABASE_URL"):
    from rescue.postgres import PostgresStore
    store = PostgresStore(os.environ["DATABASE_URL"])
else:
    store = Store(DB)
service = Service(store)
KEY = os.environ.get("TMS_API_KEY", "")
EVAL = os.environ.get("EVAL_ENABLED", "").lower() == "true"


def seed_demo():
    reasons = ["CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "COD_NOT_READY",
               "CUSTOMER_REFUSED", "FUTURE_DELIVERY_REQUESTED"]
    for i, reason in enumerate(reasons * 2):
        store.create({"ndr_id": "DEMO-NDR-%s" % i, "awb": "DEMO-%s" % (1001+i),
                      "brand": ["Wakefit", "Plum", "boAt"][i % 3], "reason_code": reason,
                      "city": "Mumbai", "address": {"city": "Mumbai"},
                      "customer": {"preferred_language": ["en", "hi", "ta", "hinglish"][i % 4]}}, "")


def poll():
    while True:
        try:
            if KEY:
                for event in Client(KEY).events():
                    with store.lock:
                        store.create(event, KEY)
        except (TmsError, OSError, ValueError):
            pass
        time.sleep(60)


def maintain():
    while True:
        try:
            service.tick(int(os.environ.get("REMINDER_SECONDS", "1800")))
        except (TmsError, OSError, ValueError):
            pass
        time.sleep(15)


def public_row(row):
    s = row["state"]
    return {"id": row["id"], "awb": row["awb"], "brand": row["event"]["brand"],
            "reason": row["event"]["reason_code"], "status": s["status"],
            "language": s["lang"], "outcome": s.get("outcome"),
            "human": s.get("human", False), "created": row["created"], "updated": row["updated"]}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, obj, content_type="application/json; charset=utf-8"):
        data = obj if isinstance(obj, bytes) else dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            return self.send(200, (ROOT / "web" / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path.startswith("/chat/"):
            try:
                store.get(path.split("/")[2])
            except KeyError:
                return self.send(404, {"error": "Not found"})
            return self.send(200, (ROOT / "web" / "chat.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/health":
            return self.send(200, {"ok": True})
        if path == "/api/shipments":
            query = parse_qs(urlparse(self.path).query)
            rows = [public_row(r) for r in store.list()]
            for field in ("status", "brand"):
                if query.get(field):
                    rows = [r for r in rows if r[field] == query[field][0]]
            return self.send(200, {"shipments": rows, "pilot_cost_inr": os.environ.get("PILOT_COST_INR")})
        if path.startswith("/api/shipments/"):
            try:
                sid = path.split("/")[3]
                row = store.get(sid)
                return self.send(200, {"shipment": public_row(row), "timeline": store.timeline(sid)})
            except KeyError:
                return self.send(404, {"error": "Not found"})
        return self.send(404, {"error": "Not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 32768:
                return self.send(413, {"error": "Request too large"})
            body = json.loads(self.rfile.read(length) or b"{}")
            if path == "/api/eval/conversations" and EVAL:
                sid, texts = service.start(body["awb"], body["tms_api_key"])
                return self.send(200, {"conversation_id": sid, "messages": [{"text": t} for t in texts]})
            parts = path.strip("/").split("/")
            if len(parts) == 5 and parts[:3] == ["api", "eval", "conversations"] and parts[4] == "messages" and EVAL:
                texts = service.message(parts[3], body["text"])
                return self.send(200, {"messages": [{"text": t} for t in texts]})
            if len(parts) == 4 and parts[:2] == ["api", "shipments"]:
                sid, action = parts[2:]
                if action == "messages":
                    texts = service.message(sid, body["text"])
                    return self.send(200, {"messages": [{"text": t} for t in texts]})
                if action == "takeover":
                    with service.lock(sid):
                        row = store.get(sid)
                        row["state"]["human"] = bool(body["enabled"])
                        if body["enabled"] and row["state"]["status"] == "handoff":
                            row["state"]["status"] = "active"
                        store.save(row)
                        store.log(sid, "takeover", {"enabled": bool(body["enabled"])})
                    return self.send(200, {"ok": True})
                if action == "resolve":
                    service.manual(sid, body["action"], body.get("payload", {}))
                    return self.send(200, {"ok": True})
                if action == "reply":
                    with service.lock(sid):
                        row = store.get(sid)
                        if not row["state"].get("human") or row["state"]["status"] != "active":
                            return self.send(409, {"error": "Take over an active conversation first"})
                        from rescue.service import masked
                        store.log(sid, "human", {"text": masked(body["text"])})
                    return self.send(200, {"ok": True})
            return self.send(404, {"error": "Not found"})
        except KeyError:
            return self.send(404, {"error": "Missing conversation or field"})
        except (ValueError, TypeError, AttributeError):
            return self.send(400, {"error": "Invalid request"})
        except TmsError:
            return self.send(503, {"error": "TMS unavailable"})


if os.environ.get("VERCEL"):
    from vercel_web import create_app
    import sys
    app = create_app(sys.modules[__name__])


if __name__ == "__main__":
    if not KEY and os.environ.get("DEMO_MODE", "true").lower() == "true":
        seed_demo()
    threading.Thread(target=poll, daemon=True).start()
    threading.Thread(target=maintain, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8000"))), Handler)
    print("Dellivery pilot listening on port", server.server_port, flush=True)
    server.serve_forever()
