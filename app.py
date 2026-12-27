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
BUILD_REVISION = "demo-initialization-v3"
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


def sync_hosted_feed():
    if not KEY or not os.environ.get("DATABASE_URL"):
        return
    with store.db() as db:
        db.execute("CREATE TABLE IF NOT EXISTS poll_state (id TEXT PRIMARY KEY, page INTEGER, last_run DOUBLE PRECISION)")
        db.execute("INSERT INTO poll_state VALUES ('feed',1,0) ON CONFLICT DO NOTHING")
        row = db.execute("SELECT page,last_run FROM poll_state WHERE id='feed' FOR UPDATE").fetchone()
        now = time.time()
        if now - row["last_run"] < 60:
            return
        page = row["page"]
        db.execute("UPDATE poll_state SET last_run=? WHERE id='feed'", (now,))
    result = Client(KEY).request("/v1/ndr?status=open&page=%s&per_page=50" % page)
    for event in result["data"]:
        store.create(event, KEY)
    with store.db() as db:
        db.execute("UPDATE poll_state SET page=? WHERE id='feed'", (result.get("next_page") or 1,))
    service.tick(int(os.environ.get("REMINDER_SECONDS", "1800")))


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
        self.send_header("X-Dellivery-Revision", BUILD_REVISION)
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
        if path == "/api/cron/tick":
            try:
                sync_hosted_feed()
                return self.send(200, {"ok": True})
            except TmsError:
                return self.send(503, {"error": "TMS temporarily unavailable"})
        if path == "/api/shipments":
            if not KEY:
                seed_demo()
            elif os.environ.get("DATABASE_URL"):
                try:
                    sync_hosted_feed()
                except TmsError:
                    return self.send(503, {"error": "TMS temporarily unavailable"})
            query = parse_qs(urlparse(self.path).query)
            rows = [public_row(r) for r in store.list()]
            for field in ("status", "brand"):
                if query.get(field):
                    rows = [r for r in rows if r[field] == query[field][0]]
            return self.send(200, {"shipments": rows, "pilot_cost_inr": os.environ.get("PILOT_COST_INR"),
                                   "mode": "tms" if KEY else "demo"})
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


def create_app(core):
    from flask import Flask, jsonify, request, send_file
    from rescue.service import masked
    app = Flask(__name__)
    store, service = core.store, core.service

    @app.after_request
    def revision(response):
        response.headers["X-Dellivery-Revision"] = core.BUILD_REVISION
        return response

    def maintenance():
        # A hosted instance without a TMS key is a synthetic demo. Seed it
        # before the polling cooldown so a fresh deployment has usable rows.
        if not core.KEY:
            with store.db() as db:
                seeded = db.execute("SELECT id FROM sessions WHERE tenant='demo' LIMIT 1").fetchone()
            if not seeded:
                core.seed_demo()
            service.tick(int(os.environ.get("REMINDER_SECONDS", "1800")))
            return
        # Work is bounded per invocation. A later request resumes the feed.
        if not os.environ.get("DATABASE_URL"):
            return
        with store.db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS poll_state (id TEXT PRIMARY KEY, page INTEGER, last_run DOUBLE PRECISION)")
            db.execute("INSERT INTO poll_state VALUES ('feed',1,0) ON CONFLICT DO NOTHING")
            row = db.execute("SELECT page,last_run FROM poll_state WHERE id='feed' FOR UPDATE").fetchone()
            now = time.time()
            if now - row["last_run"] < 60:
                return
            page = row["page"]
            db.execute("UPDATE poll_state SET last_run=? WHERE id='feed'", (now,))
        if core.KEY:
            result = Client(core.KEY).request("/v1/ndr?status=open&page=%s&per_page=50" % page)
            for event in result["data"]:
                store.create(event, core.KEY)
            with store.db() as db:
                db.execute("UPDATE poll_state SET page=? WHERE id='feed'", (result.get("next_page") or 1,))
        elif os.environ.get("DEMO_MODE", "true").lower() == "true":
            core.seed_demo()
        service.tick(int(os.environ.get("REMINDER_SECONDS", "1800")))

    @app.get("/")
    def home():
        return send_file(core.ROOT / "web" / "index.html")

    @app.get("/chat/<sid>")
    def chat(sid):
        store.get(sid)
        return send_file(core.ROOT / "web" / "chat.html")

    @app.get("/health")
    def health():
        return jsonify(ok=True)

    @app.get("/api/cron/tick")
    def cron():
        maintenance()
        return jsonify(ok=True)

    @app.get("/api/shipments")
    def shipments():
        maintenance()
        rows = [core.public_row(r) for r in store.list()]
        for field in ("status", "brand"):
            if request.args.get(field):
                rows = [r for r in rows if r[field] == request.args[field]]
        return jsonify(shipments=rows, pilot_cost_inr=os.environ.get("PILOT_COST_INR"),
                       mode="tms" if core.KEY else "demo")

    @app.get("/api/shipments/<sid>")
    def detail(sid):
        row = store.get(sid)
        return jsonify(shipment=core.public_row(row), timeline=store.timeline(sid))

    @app.post("/api/eval/conversations")
    def eval_start():
        if not core.EVAL:
            return jsonify(error="Not found"), 404
        body = request.get_json()
        sid, texts = service.start(body["awb"], body["tms_api_key"])
        return jsonify(conversation_id=sid, messages=[{"text": t} for t in texts])

    @app.post("/api/eval/conversations/<sid>/messages")
    def eval_message(sid):
        if not core.EVAL:
            return jsonify(error="Not found"), 404
        return jsonify(messages=[{"text": t} for t in service.message(sid, request.get_json()["text"])])

    @app.post("/api/shipments/<sid>/<action>")
    def modify(sid, action):
        body = request.get_json()
        if action == "messages":
            return jsonify(messages=[{"text": t} for t in service.message(sid, body["text"])])
        if action == "resolve":
            service.manual(sid, body["action"], body.get("payload", {}))
        elif action == "takeover":
            with service.lock(sid):
                row = store.get(sid)
                row["state"]["human"] = bool(body["enabled"])
                if body["enabled"] and row["state"]["status"] == "handoff":
                    row["state"]["status"] = "active"
                store.save(row)
                store.log(sid, "takeover", {"enabled": bool(body["enabled"])})
        elif action == "reply":
            with service.lock(sid):
                row = store.get(sid)
                if not row["state"].get("human") or row["state"]["status"] != "active":
                    return jsonify(error="Take over an active conversation first"), 409
                store.log(sid, "human", {"text": masked(body["text"])})
        else:
            return jsonify(error="Not found"), 404
        return jsonify(ok=True)

    @app.errorhandler(KeyError)
    def missing(exc):
        return jsonify(error="Missing conversation or field"), 404

    @app.errorhandler(ValueError)
    @app.errorhandler(TypeError)
    def invalid(exc):
        return jsonify(error="Invalid request"), 400

    @app.errorhandler(TmsError)
    def unavailable(exc):
        return jsonify(error="TMS unavailable"), 503

    return app


if os.environ.get("VERCEL"):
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
