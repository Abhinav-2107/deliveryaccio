"""HTTP adapter for Vercel's request-based Python runtime."""
import os
import time

from flask import Flask, jsonify, request, send_file
from rescue.tms import Client, TmsError
from rescue.service import masked


def create_app(core):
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
