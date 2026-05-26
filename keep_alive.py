"""
keep_alive.py — Flask server for UptimeRobot / Render / Railway
Botni 24/7 tirik tutish uchun ishlatiladi.
"""

import os
import threading
import logging
from datetime import datetime
from flask import Flask, jsonify

logger = logging.getLogger(__name__)

flask_app = Flask(__name__)
_start_time = datetime.now()

# ── Endpointlar ──────────────────────────────────────────────────────────────

@flask_app.route("/")
def home():
    uptime = str(datetime.now() - _start_time).split(".")[0]
    return f"✅ VoiseBot v2.0 ishlamoqda | Uptime: {uptime}", 200


@flask_app.route("/health")
def health():
    """UptimeRobot va Render healthcheck uchun."""
    uptime_sec = int((datetime.now() - _start_time).total_seconds())
    return jsonify({
        "status": "ok",
        "uptime_seconds": uptime_sec,
        "started_at": _start_time.isoformat(),
        "version": "2.0.0",
    }), 200


@flask_app.route("/ping")
def ping():
    """UptimeRobot oddiy ping uchun."""
    return "pong", 200


# ── Server ishga tushirish ────────────────────────────────────────────────────

def keep_alive():
    """Flask serverni background thread'da ishga tushiradi."""
    port = int(os.environ.get("PORT", 8000))

    t = threading.Thread(
        target=lambda: flask_app.run(
            host="0.0.0.0",
            port=port,
            use_reloader=False,
            threaded=True,
        ),
        daemon=True,
    )
    t.start()
    logger.info(f"🌐 Keep-alive server port {port} da ishga tushdi")
    logger.info(f"📡 UptimeRobot uchun: http://YOUR_RENDER_URL/health")
