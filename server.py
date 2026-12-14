import hmac
import os
import threading
import time

from flask import Flask, jsonify, request

app = Flask(__name__)
TOKEN = os.environ.get("GRADLE_TOKEN", "")
lock = threading.Lock()
state = {}


def slot(sym):
    return state.setdefault(sym, {
        "version": 0,
        "cmd": "",
        "settings": {},
        "seen": 0.0,
        "applied": 0,
        "ea_state": "unknown",
        "status_text": "",
        "balance": None,
        "equity": None,
        "pnl": None,
        "open_count": 0,
        "closed_count": 0,
        "wins": 0,
        "losses": 0,
        "net_closed_pnl": None,
        "equity_curve": [],
        "open_positions": [],
        "closed_trades": [],
    })


@app.before_request
def guard():
    if request.endpoint == "health":
        return None
    got = request.headers.get("Authorization", "").removeprefix("Bearer ")
    if not TOKEN or not hmac.compare_digest(got, TOKEN):
        return jsonify(error="unauthorized"), 401
    return None


@app.get("/")
def health():
    return "ok"


@app.post("/command")
def command():
    d = request.get_json(silent=True) or {}
    cmd, sym = d.get("cmd"), str(d.get("symbol", "")).upper()
    if cmd not in ("start", "pause", "close") or not sym:
        return jsonify(error="bad request"), 400
    with lock:
        s = slot(sym)
        s["version"] = max(s["version"] + 1, int(time.time()))
        s["cmd"] = cmd
        s["settings"] = d.get("settings", {})
        return jsonify(version=s["version"])


@app.get("/poll")
def poll():
    sym = request.args.get("symbol", "").upper()
    if not sym:
        return jsonify(error="missing symbol"), 400
    with lock:
        s = slot(sym)
        s["seen"] = time.time()
        s["applied"] = int(request.args.get("applied", s["applied"]))
        s["ea_state"] = request.args.get("state", s["ea_state"])
        s["status_text"] = request.args.get("statusText", s["status_text"])
        s["balance"] = request.args.get("balance", type=float, default=s["balance"])
        s["pnl"] = request.args.get("pnl", type=float, default=s["pnl"])
        if s["balance"] is not None and s["pnl"] is not None and s["equity"] is None:
            s["equity"] = round(s["balance"] + s["pnl"], 2)
        return jsonify({"version": s["version"], "cmd": s["cmd"], **s["settings"]})


@app.post("/telemetry")
def telemetry():
    d = request.get_json(silent=True) or {}
    sym = str(d.get("symbol", "")).upper()
    if not sym:
        return jsonify(error="missing symbol"), 400
    with lock:
        s = slot(sym)
        s["seen"] = time.time()
        if "state" in d:
            s["ea_state"] = str(d["state"])
        if "statusText" in d:
            s["status_text"] = str(d["statusText"])
        if "balance" in d and d["balance"] is not None:
            s["balance"] = float(d["balance"])
        if "equity" in d and d["equity"] is not None:
            s["equity"] = float(d["equity"])
        if "pnl" in d and d["pnl"] is not None:
            s["pnl"] = float(d["pnl"])
        if "openCount" in d and d["openCount"] is not None:
            s["open_count"] = int(d["openCount"])
        if "closedCount" in d and d["closedCount"] is not None:
            s["closed_count"] = int(d["closedCount"])
        if "wins" in d and d["wins"] is not None:
            s["wins"] = int(d["wins"])
        if "losses" in d and d["losses"] is not None:
            s["losses"] = int(d["losses"])
        if "netClosedPnl" in d and d["netClosedPnl"] is not None:
            s["net_closed_pnl"] = float(d["netClosedPnl"])
        if isinstance(d.get("equityCurve"), list):
            s["equity_curve"] = [float(x) for x in d["equityCurve"] if isinstance(x, (int, float))]
        if isinstance(d.get("openPositions"), list):
            s["open_positions"] = d["openPositions"][:50]
        if isinstance(d.get("closedTrades"), list):
            s["closed_trades"] = d["closedTrades"][:100]
        return jsonify(ok=True)


@app.get("/status")
def status():
    sym = request.args.get("symbol", "").upper()
    with lock:
        s = slot(sym)
        out = {
            "version": s["version"],
            "applied": s["applied"],
            "eaOnline": (time.time() - s["seen"]) < 20,
            "state": s["ea_state"],
            "statusText": s["status_text"] or s["ea_state"],
            "openCount": s["open_count"],
            "closedCount": s["closed_count"],
            "wins": s["wins"],
            "losses": s["losses"],
            "equityCurve": s["equity_curve"],
            "openPositions": s["open_positions"],
            "closedTrades": s["closed_trades"],
        }
        if s["balance"] is not None:
            out["balance"] = s["balance"]
        if s["equity"] is not None:
            out["equity"] = s["equity"]
        if s["pnl"] is not None:
            out["pnl"] = s["pnl"]
        if s["net_closed_pnl"] is not None:
            out["netClosedPnl"] = s["net_closed_pnl"]
        return jsonify(out)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
