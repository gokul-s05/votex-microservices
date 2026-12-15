
import uuid
from unittest.mock import patch

import pytest
import redis

from vote.app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True

    with app.test_client() as test_client:
        yield test_client


@pytest.fixture
def mock_redis():
    with patch("vote.app.redis_client") as mock:
        yield mock


# V01 - Test voting webpage
def test_home_page(client):
    response = client.get("/")

    assert response.status_code == 200


# V02 - Test valid Python vote
def test_python_vote(client, mock_redis):
    response = client.post(
        "/vote",
        data={"vote": "python"}
    )

    assert response.status_code == 202
    assert response.get_json()["vote"] == "python"

    mock_redis.xadd.assert_called_once()

    stream, vote_data = mock_redis.xadd.call_args.args

    assert stream == "votes:stream"
    assert vote_data["vote"] == "python"

    uuid.UUID(vote_data["id"])


# V03 - Test valid Java vote
def test_java_vote(client, mock_redis):
    response = client.post(
        "/vote",
        data={"vote": "java"}
    )

    assert response.status_code == 202
    assert response.get_json()["vote"] == "java"

    mock_redis.xadd.assert_called_once()

    stream, vote_data = mock_redis.xadd.call_args.args

    assert stream == "votes:stream"
    assert vote_data["vote"] == "java"


# V04 - Test invalid voting option
def test_invalid_vote(client, mock_redis):
    response = client.post(
        "/vote",
        data={"vote": "javascript"}
    )

    assert response.status_code == 400
    assert response.get_json()["error"] == "Invalid vote"

    mock_redis.xadd.assert_not_called()


# V05 - Test empty vote
def test_empty_vote(client, mock_redis):
    response = client.post(
        "/vote",
        data={}
    )

    assert response.status_code == 400

    mock_redis.xadd.assert_not_called()


# V06 - Test Redis connection failure
def test_redis_unavailable(client, mock_redis):
    mock_redis.xadd.side_effect = redis.ConnectionError(
        "Redis unavailable"
    )

    response = client.post(
        "/vote",
        data={"vote": "python"}
    )

    assert response.status_code == 503
    assert "error" in response.get_json()


# V07 - Test health endpoint
def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json()["status"] == "healthy"


# V08 - Test readiness when Redis is available
def test_readiness_success(client, mock_redis):
    mock_redis.ping.return_value = True

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.get_json()["status"] == "ready"

    mock_redis.ping.assert_called_once()


# V09 - Test readiness when Redis is unavailable
def test_readiness_failure(client, mock_redis):
    mock_redis.ping.side_effect = redis.ConnectionError(
        "Redis unavailable"
    )

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.get_json()["status"] == "not ready"


# V10 - Verify every vote receives a unique ID
def test_unique_vote_ids(client, mock_redis):
    first_response = client.post(
        "/vote",
        data={"vote": "python"}
    )

    second_response = client.post(
        "/vote",
        data={"vote": "python"}
    )

    assert first_response.status_code == 202
    assert second_response.status_code == 202
    assert mock_redis.xadd.call_count == 2

    first_vote = mock_redis.xadd.call_args_list[0].args[1]
    second_vote = mock_redis.xadd.call_args_list[1].args[1]

    assert first_vote["id"] != second_vote["id"]
