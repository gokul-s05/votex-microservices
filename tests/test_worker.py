
import os
import uuid
import json
from unittest.mock import MagicMock, patch

import pytest
import redis
import psycopg2


# Temporary test configuration.
# No real database credentials are required.
with patch.dict(os.environ, {"DB_PASSWORD": "test-password"}):
    from worker import worker


@pytest.fixture
def vote_data():
    return {
        "id": str(uuid.uuid4()),
        "vote": "python"
    }


@pytest.fixture
def mock_redis():
    with patch.object(worker, "redis_client") as mock:
        yield mock


@pytest.fixture
def mock_database():
    with patch.object(worker.psycopg2, "connect") as connect:
        connection = MagicMock()
        cursor = MagicMock()

        connect.return_value = connection

        connection.cursor.return_value.__enter__.return_value = cursor

        yield connect, connection, cursor


# W01 - Validate Python vote
def test_valid_python_vote(vote_data):
    worker.validate_vote(vote_data)


# W02 - Validate Java vote
def test_valid_java_vote(vote_data):
    vote_data["vote"] = "java"

    worker.validate_vote(vote_data)


# W03 - Reject invalid voting option
def test_invalid_vote_option(vote_data):
    vote_data["vote"] = "javascript"

    with pytest.raises(ValueError):
        worker.validate_vote(vote_data)


# W04 - Reject invalid UUID
def test_invalid_uuid(vote_data):
    vote_data["id"] = "invalid-uuid"

    with pytest.raises(ValueError):
        worker.validate_vote(vote_data)


# W05 - Reject missing vote ID
def test_missing_vote_id(vote_data):
    del vote_data["id"]

    with pytest.raises(KeyError):
        worker.validate_vote(vote_data)


# W06 - Reject missing voting option
def test_missing_vote_option(vote_data):
    del vote_data["vote"]

    with pytest.raises(KeyError):
        worker.validate_vote(vote_data)


# W07 - Successfully insert vote
def test_save_vote_success(vote_data, mock_database):
    connect, connection, cursor = mock_database

    cursor.rowcount = 1

    result = worker.save_vote(vote_data)

    assert result is True

    connect.assert_called_once()

    cursor.execute.assert_called_once()

    query, parameters = cursor.execute.call_args.args

    assert "INSERT INTO votes" in query
    assert "ON CONFLICT" in query

    assert parameters == (
        vote_data["id"],
        vote_data["vote"]
    )

    connection.close.assert_called_once()


# W08 - Handle duplicate vote
def test_save_duplicate_vote(vote_data, mock_database):
    connect, connection, cursor = mock_database

    cursor.rowcount = 0

    result = worker.save_vote(vote_data)

    assert result is False

    connection.close.assert_called_once()


# W09 - Handle database connection failure
def test_database_connection_failure(
    vote_data,
    mock_database
):
    connect, connection, cursor = mock_database

    connect.side_effect = psycopg2.OperationalError(
        "Database unavailable"
    )

    with pytest.raises(psycopg2.OperationalError):
        worker.save_vote(vote_data)

    cursor.execute.assert_not_called()


# W10 - Handle SQL execution failure
def test_sql_execution_failure(
    vote_data,
    mock_database
):
    connect, connection, cursor = mock_database

    cursor.execute.side_effect = psycopg2.DatabaseError(
        "SQL execution failed"
    )

    with pytest.raises(psycopg2.DatabaseError):
        worker.save_vote(vote_data)

    connection.close.assert_called_once()


# W11 - Acknowledge successfully stored vote
def test_process_successful_vote(vote_data, mock_redis):
    message_id = "1000-0"

    with patch.object(
        worker,
        "save_vote",
        return_value=True
    ) as save_vote:

        worker.process_message(message_id, vote_data)

        save_vote.assert_called_once_with(vote_data)

        mock_redis.xack.assert_called_once_with(
            worker.STREAM,
            worker.GROUP,
            message_id
        )


# W12 - Acknowledge duplicate vote
def test_process_duplicate_vote(vote_data, mock_redis):
    message_id = "1001-0"

    with patch.object(
        worker,
        "save_vote",
        return_value=False
    ) as save_vote:

        worker.process_message(message_id, vote_data)

        save_vote.assert_called_once_with(vote_data)

        mock_redis.xack.assert_called_once_with(
            worker.STREAM,
            worker.GROUP,
            message_id
        )


# W13 - Send invalid vote to dead-letter stream
def test_process_invalid_vote(vote_data, mock_redis):
    message_id = "1002-0"

    vote_data["vote"] = "invalid"

    pipeline = MagicMock()

    mock_redis.pipeline.return_value.__enter__.return_value = (
        pipeline
    )

    with patch.object(worker, "save_vote") as save_vote:

        worker.process_message(message_id, vote_data)

        save_vote.assert_not_called()

        pipeline.xadd.assert_called_once_with(
            worker.FAILED_STREAM,
            {
                "message_id": message_id,
                "data": json.dumps(vote_data)
            }
        )

        pipeline.xack.assert_called_once_with(
            worker.STREAM,
            worker.GROUP,
            message_id
        )

        pipeline.execute.assert_called_once()


# W14 - Do not acknowledge during database failure
def test_no_ack_on_database_failure(
    vote_data,
    mock_redis
):
    message_id = "1003-0"

    with patch.object(
        worker,
        "save_vote",
        side_effect=psycopg2.OperationalError(
            "Database unavailable"
        )
    ):

        with pytest.raises(psycopg2.OperationalError):
            worker.process_message(
                message_id,
                vote_data
            )

        mock_redis.xack.assert_not_called()


# W15 - Verify database operation before acknowledgement
def test_save_before_ack(vote_data, mock_redis):
    message_id = "1004-0"

    operations = []

    def fake_save(data):
        operations.append("save")
        return True

    def fake_ack(*args):
        operations.append("ack")
        return 1

    mock_redis.xack.side_effect = fake_ack

    with patch.object(
        worker,
        "save_vote",
        side_effect=fake_save
    ):

        worker.process_message(message_id, vote_data)

    assert operations == ["save", "ack"]


# W16 - Create Redis consumer group
def test_create_consumer_group(mock_redis):
    worker.create_consumer_group()

    mock_redis.xgroup_create.assert_called_once_with(
        worker.STREAM,
        worker.GROUP,
        id="0",
        mkstream=True
    )


# W17 - Handle existing consumer group
def test_existing_consumer_group(mock_redis):
    mock_redis.xgroup_create.side_effect = (
        redis.ResponseError(
            "BUSYGROUP Consumer Group name already exists"
        )
    )

    worker.create_consumer_group()


# W18 - Handle consumer group creation failure
def test_consumer_group_failure(mock_redis):
    mock_redis.xgroup_create.side_effect = (
        redis.ResponseError("Unexpected Redis error")
    )

    with pytest.raises(redis.ResponseError):
        worker.create_consumer_group()


# W19 - Recover pending messages
def test_recover_pending_message(
    vote_data,
    mock_redis
):
    message_id = "2000-0"

    mock_redis.xautoclaim.return_value = [
        "0-0",
        [(message_id, vote_data)],
        []
    ]

    with patch.object(
        worker,
        "process_message"
    ) as process_message:

        next_cursor = worker.recover_pending_messages(
            "0-0"
        )

        assert next_cursor == "0-0"

        process_message.assert_called_once_with(
            message_id,
            vote_data
        )

        mock_redis.xautoclaim.assert_called_once_with(
            worker.STREAM,
            worker.GROUP,
            worker.CONSUMER,
            min_idle_time=worker.CLAIM_IDLE_TIME,
            start_id="0-0",
            count=1
        )


# W20 - Handle empty pending messages
def test_no_pending_messages(mock_redis):
    mock_redis.xautoclaim.return_value = [
        "0-0",
        [],
        []
    ]

    with patch.object(
        worker,
        "process_message"
    ) as process_message:

        next_cursor = worker.recover_pending_messages(
            "0-0"
        )

        assert next_cursor == "0-0"

        process_message.assert_not_called()


# W21 - Process a newly received message
def test_worker_process_new_message(vote_data, mock_redis):
    message_id = "3000-0"

    mock_redis.xreadgroup.side_effect = [
        [
            (
                worker.STREAM,
                [(message_id, vote_data)]
            )
        ],
        KeyboardInterrupt()
    ]

    with patch.object(worker, "create_consumer_group"), \
         patch.object(
             worker,
             "recover_pending_messages",
             return_value="0-0"
         ), \
         patch.object(
             worker,
             "process_message"
         ) as process_message:

        worker.start_worker()

        process_message.assert_called_once_with(
            message_id,
            vote_data
        )

        assert mock_redis.xreadgroup.call_count == 2


# W22 - Continue listening when no messages arrive
def test_worker_no_new_messages(mock_redis):
    mock_redis.xreadgroup.side_effect = [
        [],
        KeyboardInterrupt()
    ]

    with patch.object(worker, "create_consumer_group"), \
         patch.object(
             worker,
             "recover_pending_messages",
             return_value="0-0"
         ), \
         patch.object(
             worker,
             "process_message"
         ) as process_message:

        worker.start_worker()

        process_message.assert_not_called()

        assert mock_redis.xreadgroup.call_count == 2


# W23 - Retry after Redis connection failure
def test_worker_redis_retry(mock_redis):
    mock_redis.xreadgroup.side_effect = [
        redis.ConnectionError("Redis unavailable"),
        KeyboardInterrupt()
    ]

    with patch.object(worker, "create_consumer_group"), \
         patch.object(
             worker,
             "recover_pending_messages",
             return_value="0-0"
         ), \
         patch.object(
             worker.time,
             "sleep"
         ) as sleep:

        worker.start_worker()

        sleep.assert_called_once_with(5)

        assert mock_redis.xreadgroup.call_count == 2


# W24 - Retry after PostgreSQL connection failure
def test_worker_database_retry(vote_data, mock_redis):
    message_id = "3001-0"

    mock_redis.xreadgroup.side_effect = [
        [
            (
                worker.STREAM,
                [(message_id, vote_data)]
            )
        ],
        KeyboardInterrupt()
    ]

    with patch.object(worker, "create_consumer_group"), \
         patch.object(
             worker,
             "recover_pending_messages",
             return_value="0-0"
         ), \
         patch.object(
             worker,
             "process_message",
             side_effect=psycopg2.OperationalError(
                 "Database unavailable"
             )
         ) as process_message, \
         patch.object(
             worker.time,
             "sleep"
         ) as sleep:

        worker.start_worker()

        process_message.assert_called_once_with(
            message_id,
            vote_data
        )

        sleep.assert_called_once_with(5)

        assert mock_redis.xreadgroup.call_count == 2


# W25 - Stop worker on keyboard interruption
def test_worker_keyboard_interrupt(mock_redis):
    mock_redis.xreadgroup.side_effect = (
        KeyboardInterrupt()
    )

    with patch.object(worker, "create_consumer_group"), \
         patch.object(
             worker,
             "recover_pending_messages",
             return_value="0-0"
         ), \
         patch.object(
             worker.time,
             "sleep"
         ) as sleep:

        worker.start_worker()

        mock_redis.xreadgroup.assert_called_once()

        sleep.assert_not_called()


# W26 - Preserve pending message recovery cursor
def test_worker_recovery_cursor(mock_redis):
    mock_redis.xreadgroup.side_effect = [
        [],
        KeyboardInterrupt()
    ]

    with patch.object(worker, "create_consumer_group"), \
         patch.object(
             worker,
             "recover_pending_messages",
             side_effect=["1000-0", "0-0"]
         ) as recover:

        worker.start_worker()

        assert recover.call_count == 2

        assert recover.call_args_list[0].args == (
            "0-0",
        )

        assert recover.call_args_list[1].args == (
            "1000-0",
        )
