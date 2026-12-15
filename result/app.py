from flask import Flask, render_template, jsonify
import psycopg2
import os
import logging

app = Flask(__name__)

logging.basicConfig(level=logging.INFO)

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", "5432")),
    "database": os.getenv("DB_NAME", "votingdb"),
    "user": os.getenv("DB_USER", "votinguser"),
    "password": os.environ["DB_PASSWORD"],
    "connect_timeout": 5
}


def get_db_connection():
    return psycopg2.connect(**DB_CONFIG)


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/results")
def results():

    connection = None

    try:

        connection = get_db_connection()

        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT vote, COUNT(*)
                FROM votes
                GROUP BY vote
            """)

            rows = cursor.fetchall()

        votes = {
            "python": 0,
            "java": 0
        }

        for language, count in rows:
            votes[language] = count

        total = votes["python"] + votes["java"]

        python_percentage = (
            round(votes["python"] / total * 100, 2)
            if total else 0
        )

        java_percentage = (
            round(votes["java"] / total * 100, 2)
            if total else 0
        )

        if total == 0:
            leader = "No votes"

        elif votes["python"] > votes["java"]:
            leader = "Python"

        elif votes["java"] > votes["python"]:
            leader = "Java"

        else:
            leader = "Tie"

        return jsonify({
            "python": votes["python"],
            "java": votes["java"],
            "total": total,
            "python_percentage": python_percentage,
            "java_percentage": java_percentage,
            "leader": leader
        })

    except psycopg2.Error:

        app.logger.exception("Database query failed")

        return jsonify({
            "error": "Database unavailable"
        }), 503

    finally:

        if connection:
            connection.close()


@app.route("/health")
def health():
    return jsonify({"status": "healthy"}), 200


@app.route("/ready")
def ready():

    connection = None

    try:

        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM votes LIMIT 1")

        return jsonify({"status": "ready"}), 200

    except psycopg2.Error:

        return jsonify({"status": "not ready"}), 503

    finally:

        if connection:
            connection.close()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001)