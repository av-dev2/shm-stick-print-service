"""
Flask application — main entry point for the SHM Sticker Print Service.

Provides a web-based dashboard and REST API for configuring the service,
managing the background service, and printing stickers.
"""

import logging
import os
import time
import threading
from functools import wraps
from flask import Flask, jsonify, render_template, request
from flask_cors import CORS

import config
import printer
import service_manager

# --------------------------------------------------------------------------- #
#  Background mode detection
# --------------------------------------------------------------------------- #
IS_BACKGROUND = os.environ.get("PICK_NOTE_SERVICE_MODE") == "background"

# --------------------------------------------------------------------------- #
#  Logging
# --------------------------------------------------------------------------- #
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

if IS_BACKGROUND:
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

# --------------------------------------------------------------------------- #
#  Flask app & CORS
# --------------------------------------------------------------------------- #
app = Flask(
    __name__,
    template_folder=os.path.join(os.path.dirname(__file__), "templates"),
    static_folder=os.path.join(os.path.dirname(__file__), "static"),
)

# Apply CORS based on config during first request or lazily
# For simplicity, we just allow all for the API or dynamically check it.
CORS(app) # Allow all origins, or we could restrict it. We'll check origin manually if needed.

# Storage for logs to show in UI
_logs = []
_lock = threading.Lock()

def add_log(status: str, message: str, detail: str = ""):
    global _logs
    with _lock:
        _logs.append({
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "status": status,
            "message": message,
            "detail": detail
        })
        if len(_logs) > 50:
            _logs.pop(0)

def require_api_token(func):
    """Decorator to require valid API token from Frappe."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        if request.method == "OPTIONS":
            return func(*args, **kwargs)
        
        cfg = config.get_config()
        token = cfg.get("api_token")
        auth_header = request.headers.get("Authorization")
        if not auth_header or auth_header != f"Bearer {token}":
            return jsonify({"error": "Unauthorized"}), 401
        return func(*args, **kwargs)
    return wrapper

# --------------------------------------------------------------------------- #
#  Routes — Dashboard
# --------------------------------------------------------------------------- #
@app.route("/")
def index():
    return render_template("index.html")

# --------------------------------------------------------------------------- #
#  Routes — Configuration
# --------------------------------------------------------------------------- #
@app.route("/api/config", methods=["GET"])
def api_get_config():
    cfg = config.get_config()
    return jsonify(cfg)

@app.route("/api/config", methods=["POST"])
def api_save_config():
    try:
        data = request.get_json(force=True)
        if not data:
            return jsonify({"error": "No JSON body provided."}), 400
        saved = config.save_config(data)
        return jsonify({"status": "ok", "config": saved})
    except Exception as exc:
        logger.exception("Failed to save config.")
        return jsonify({"error": str(exc)}), 500

# --------------------------------------------------------------------------- #
#  Routes — Printers & Uploads
# --------------------------------------------------------------------------- #
@app.route("/api/printers", methods=["GET"])
def api_list_printers():
    try:
        printers = printer.list_printers()
        return jsonify({"printers": printers})
    except Exception as exc:
        logger.exception("Failed to list printers.")
        return jsonify({"error": str(exc)}), 500

@app.route("/api/upload_logo", methods=["POST"])
def api_upload_logo():
    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400
    if file:
        static_dir = os.path.join(app.root_path, 'static')
        if not os.path.exists(static_dir):
            os.makedirs(static_dir)
        filepath = os.path.join(static_dir, "shm_logo.png")
        file.save(filepath)
        
        cfg = config.get_config()
        cfg["logo_path"] = filepath
        config.save_config(cfg)
        
        return jsonify({"status": "ok", "logo_path": filepath})

# --------------------------------------------------------------------------- #
#  Routes — Service control
# --------------------------------------------------------------------------- #
@app.route("/api/service/start", methods=["POST"])
def api_service_start():
    try:
        cfg = config.get_config()
        if not config.is_configured():
            return jsonify({
                "error": "Service is not fully configured. Please set the printer."
            }), 400

        config.save_config({**cfg, "auto_start_worker": True})

        svc_installed = False
        svc_msg = ""
        try:
            result = service_manager.install_service()
            svc_installed = True
            svc_msg = result.get("message", "")
        except Exception as svc_exc:
            logger.warning("Background service install failed: %s", svc_exc)
            svc_msg = "Could not install auto-start service."

        if svc_installed and not IS_BACKGROUND:
            def _handoff():
                time.sleep(3)
                logger.info("Handing off to background service...")
                service_manager.start_background_service()
                time.sleep(1)
                os._exit(0)
            threading.Thread(target=_handoff, daemon=True).start()
            return jsonify({
                "status": "ok",
                "message": f"Background service installed. {svc_msg} This setup window will close in a few seconds.",
            })

        return jsonify({"status": "ok", "message": f"Service is active. {svc_msg}"})
    except Exception as exc:
        logger.exception("Failed to start service.")
        return jsonify({"error": str(exc)}), 500

@app.route("/api/service/stop", methods=["POST"])
def api_service_stop():
    try:
        cfg = config.get_config()
        config.save_config({**cfg, "auto_start_worker": False})
        svc_msg = ""
        try:
            result = service_manager.uninstall_service()
            svc_msg = f" {result.get('message', '')}"
        except Exception as svc_exc:
            logger.warning("Background service uninstall failed: %s", svc_exc)
        return jsonify({"status": "ok", "message": f"Service stopped.{svc_msg}"})
    except Exception as exc:
        logger.exception("Failed to stop service.")
        return jsonify({"error": str(exc)}), 500

@app.route("/api/service/info", methods=["GET"])
def api_service_info():
    return jsonify(service_manager.get_service_status())

@app.route("/api/status", methods=["GET"])
def api_get_status():
    return jsonify({
        "running": IS_BACKGROUND or config.get_config().get("auto_start_worker", False)
    })

@app.route("/api/logs", methods=["GET"])
def api_get_logs():
    return jsonify({"logs": _logs})

# --------------------------------------------------------------------------- #
#  Routes — Printing API
# --------------------------------------------------------------------------- #
@app.route("/api/test-print", methods=["POST"])
def api_test_print():
    try:
        cfg = config.get_config()
        pname = cfg.get("printer_name", "")
        ptype = cfg.get("printer_type", "windows")
        paddr = cfg.get("printer_address", "")
        pdata = cfg.get("print_data_type", "raw")
        if not pname and ptype not in ("network", "serial"):
            return jsonify({"error": "No printer selected."}), 400
        printer.send_test_print(pname, ptype, paddr, pdata)
        return jsonify({"status": "ok", "message": "Test print sent successfully."})
    except Exception as exc:
        logger.exception("Test print failed.")
        return jsonify({"error": str(exc)}), 500

@app.route("/api/print_sticker", methods=["POST"])
@require_api_token
def api_print_sticker():
    try:
        data = request.get_json(force=True)
        if not data:
            return jsonify({"error": "No payload provided."}), 400
            
        cfg = config.get_config()
        pname = cfg.get("printer_name", "")
        ptype = cfg.get("printer_type", "windows")
        paddr = cfg.get("printer_address", "")
        pdata = cfg.get("print_data_type", "raw")
        
        raw_bytes = printer.build_sticker(data, cfg)
        printer.send_to_printer(pname, ptype, paddr, raw_bytes, pdata)
        
        add_log("success", f"Printed sticker for {data.get('patient_name')}")
        return jsonify({"status": "ok", "message": "Sticker printed successfully."})
    except Exception as exc:
        logger.exception("Print sticker failed.")
        add_log("error", f"Print failed: {exc}")
        return jsonify({"error": str(exc)}), 500

if __name__ == "__main__":
    config.load_config()
    logger.info("SHM Sticker Print Service starting on http://0.0.0.0:5556")
    app.run(host="0.0.0.0", port=5556, debug=False)
