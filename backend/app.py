import logging
from typing import Any

from flask import Flask, jsonify, make_response, request

try:
    from .helpers import (
        DEFAULT_MODEL,
        error_response,
        get_env,
        call_ollama,
        fetch_available_models,
    )
except ImportError:
    from helpers import (
        DEFAULT_MODEL,
        error_response,
        get_env,
        call_ollama,
        fetch_available_models,
    )
app = Flask(__name__)
logger = logging.getLogger(__name__)

@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response


@app.route("/api/health", methods=["GET", "OPTIONS"])
def health():
    if request.method == "OPTIONS":
        return make_response("", 204)

    return jsonify({"status": "ok"})


@app.route("/api/models", methods=["GET", "OPTIONS"])
def models():
    if request.method == "OPTIONS":
        return make_response("", 204)

    try:
        model_names = fetch_available_models()
    except RuntimeError as exc:
        return error_response(502, str(exc))

    return jsonify({"models": model_names})


@app.route("/api/chat", methods=["POST", "OPTIONS"])
def chat():
    if request.method == "OPTIONS":
        return make_response("", 204)

    payload: dict[str, Any] = request.get_json(silent=True) or {}
    model = str(payload.get("model") or "").strip() or DEFAULT_MODEL
    messages = payload.get("messages")

    if not isinstance(messages, list) or len(messages) == 0:
        return error_response(400, "messages are required")

    try:
        reply = call_ollama(model, messages)
    except RuntimeError as exc:
        return error_response(502, str(exc))

    return jsonify({"reply": reply})




if __name__ == "__main__":
    port = int(get_env("PORT", "8080"))
    app.run(host="0.0.0.0", port=port)
