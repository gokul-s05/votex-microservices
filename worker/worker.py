import redis
import psycopg2
import os
import time
import logging
import uuid
import socket
import json

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger("worker")

# Redis configuration

redis_client = redis.Redis(
    host=os.getenv("REDIS_HOST", "localhost"),
    port=int(os.getenv("REDIS_PORT", "6379")),
    decode_responses=True,
    socket_connect_timeout=5,
    socket_timeout=10
)

# PostgreSQL configuration

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", "5432")),
    "database": os.getenv("DB_NAME", "votingdb"),
    "user": os.getenv("DB_USER", "votinguser"),
    "password": os.environ["DB_PASSWORD"],
    "connect_timeout": 5,
    "options": "-c statement_timeout=10000"
}

# Stream configuration

STREAM = "votes:stream"
GROUP = "voting-workers"
FAILED_STREAM = "votes:failed:stream"

CONSUMER = (
    f"{socket.gethostname()}-{uuid.uuid4().hex[:8]}"
)

CLAIM_IDLE_TIME = 60000


def create_consumer_group():

    try:

        redis_client.xgroup_create(
            STREAM,
            GROUP,
            id="0",
            mkstream=True
        )

        logger.info("Consumer group created")

    except redis.ResponseError as error:

        if "BUSYGROUP" not in str(error):
            raise


def validate_vote(data):

    uuid.UUID(data["id"])

    if data["vote"] not in ["python", "java"]:
        raise ValueError("Invalid voting option")


def save_vote(data):

    connection = psycopg2.connect(**DB_CONFIG)

    try:

        with connection:

            with connection.cursor() as cursor:

                cursor.execute(
                    """
                    INSERT INTO votes (id, vote)
                    VALUES (%s, %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (data["id"], data["vote"])
                )

                inserted = cursor.rowcount

        return inserted == 1

    finally:

        connection.close()


def process_message(message_id, data):

    try:

        validate_vote(data)

    except (ValueError, KeyError, TypeError):

        with redis_client.pipeline() as pipe:

            pipe.xadd(
                FAILED_STREAM,
                {
                    "message_id": message_id,
                    "data": json.dumps(data)
                }
            )

            pipe.xack(STREAM, GROUP, message_id)

            pipe.execute()

        logger.error("Invalid message: %s", message_id)

        return

    inserted = save_vote(data)

    # Acknowledge only after database commit

    redis_client.xack(
        STREAM,
        GROUP,
        message_id
    )

    if inserted:

        logger.info(
            "Vote stored: %s | Consumer: %s",
            data["vote"],
            CONSUMER
        )

    else:

        logger.info(
            "Duplicate ignored: %s",
            data["id"]
        )


def recover_pending_messages(cursor):

    result = redis_client.xautoclaim(
        STREAM,
        GROUP,
        CONSUMER,
        min_idle_time=CLAIM_IDLE_TIME,
        start_id=cursor,
        count=1
    )

    next_cursor = result[0]
    messages = result[1]

    for message_id, data in messages:

        logger.warning(
            "Recovering pending message: %s",
            message_id
        )

        process_message(message_id, data)

    return next_cursor


def start_worker():

    logger.info("Worker started: %s", CONSUMER)

    claim_cursor = "0-0"

    while True:

        try:

            create_consumer_group()

            # Recover abandoned messages

            claim_cursor = recover_pending_messages(
                claim_cursor
            )

            # Read new messages

            messages = redis_client.xreadgroup(
                groupname=GROUP,
                consumername=CONSUMER,
                streams={STREAM: ">"},
                count=1,
                block=5000
            )

            for stream_name, entries in messages:

                for message_id, data in entries:

                    process_message(message_id, data)

        except (redis.RedisError, psycopg2.Error) as error:

            logger.error("Service error: %s", error)

            logger.info("Retrying in 5 seconds")

            time.sleep(5)

        except KeyboardInterrupt:

            logger.info("Worker stopped")

            break


if __name__ == "__main__":
    start_worker()