from flask import Flask, render_template, request, jsonify
import redis
import os
import uuid

app = Flask(__name__)

redis_client = redis.Redis(
    host=os.getenv("REDIS_HOST", "localhost"),
    port=int(os.getenv("REDIS_PORT", "6379")),
    decode_responses=True
)


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/vote", methods=["POST"])
def vote():
    choice = request.form.get("vote")

    if choice not in ["python", "java"]:
        return jsonify({"error": "Invalid vote"}), 400

    vote_data = {
        "id": str(uuid.uuid4()),
        "vote": choice
    }

    try:
        redis_client.xadd("votes:stream", vote_data)

        return jsonify({
            "message": "Vote submitted successfully",
            "vote": choice
        }), 202

    except redis.RedisError:
        return jsonify({
            "error": "Redis service unavailable"
        }), 503


@app.route("/health")
def health():
    return jsonify({"status": "healthy"}), 200


@app.route("/ready")
def ready():
    try:
        redis_client.ping()
        return jsonify({"status": "ready"}), 200

    except redis.RedisError:
        return jsonify({"status": "not ready"}), 503


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)