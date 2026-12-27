"""Evaluate the local dialogue against a user-provided pilot JSONL file."""
import argparse
import json
import tempfile
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from rescue.service import Store, Service
from rescue.agent import IST
from rescue.tms import TmsError


class SimulatedTms:
    results = {}

    def __init__(self, key):
        self.rejected = key

    def request(self, path, payload=None, key=None):
        if path.startswith("/v1/pincodes/"):
            return {"serviceable": not path.endswith(self.rejected)}
        if payload is not None and path.startswith("/v1/shipments/"):
            self.results[path.split("/")[3]] = payload
        return {"ok": True}


def run(path):
    counts, mismatch, field_mismatch = Counter(), [], []
    SimulatedTms.results = {}
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(str(Path(tmp) / "eval.db"))
        service = Service(store, SimulatedTms)
        with open(path, encoding="utf-8") as f:
            for line in f:
                item = json.loads(line)
                gold = item["gold"]
                event = {"ndr_id": item["conversation_id"], "awb": item["conversation_id"],
                         "brand": item["brand"], "reason_code": item["reason_code"],
                         "address": {"city": item["city"]},
                         "customer": {"preferred_language": item["language"]}}
                row, _ = store.create(event, gold.get("must_reject_pincode") or "sim")
                sid = row["id"]
                turns = item["customer_turns"]
                for text in turns:
                    service.message(sid, text)
                state = store.get(sid)["state"]
                if not turns:
                    predicted = "no_reply"
                elif state.get("outcome"):
                    predicted = {"address": "address_update"}.get(state["outcome"], state["outcome"])
                elif state["status"] == "closed":
                    predicted = "close_politely"
                else:
                    from rescue.agent import classify
                    last, _ = classify(turns[-1])
                    predicted = {"promise": "no_promise", "redirect": "redirect"}.get(last, "unconfirmed")
                counts["total"] += 1
                counts["correct"] += predicted == gold["action"]
                if gold["action"] in ("reattempt", "address_update"):
                    counts["structured_total"] += 1
                    # The confirmed payload is available from the simulated write recorder.
                    actual = SimulatedTms.results.get(item["conversation_id"], {})
                    if gold["action"] == "reattempt":
                        match = (predicted == "reattempt" and actual.get("slot") == gold.get("slot")
                                 and actual.get("date") == (datetime.now(IST).date() +
                                     timedelta(days=gold.get("day_offset", 0))).isoformat())
                    else:
                        norm = lambda v: " ".join(str(v or "").lower().split())
                        match = predicted == "address_update" and all(
                            norm(actual.get(k)) == norm(gold.get(k)) for k in ("line1", "landmark", "pincode"))
                    counts["structured_correct"] += bool(match)
                    if not match:
                        field_mismatch.append({"id": item["conversation_id"], "action": gold["action"]})
                if predicted != gold["action"]:
                    mismatch.append({"id": item["conversation_id"], "expected": gold["action"], "actual": predicted})
    return {"total": counts["total"], "correct": counts["correct"],
            "accuracy": round(counts["correct"] / max(1, counts["total"]), 4),
            "structured_total": counts["structured_total"], "structured_correct": counts["structured_correct"],
            "structured_accuracy": round(counts["structured_correct"] / max(1, counts["structured_total"]), 4),
            "mismatches": mismatch, "field_mismatches": field_mismatch}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("jsonl")
    parser.add_argument("--output")
    args = parser.parse_args()
    result = run(args.jsonl)
    if args.output:
        Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("mismatches", "field_mismatches")}, indent=2))
