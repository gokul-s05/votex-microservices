
import os
from unittest.mock import MagicMock, patch

import pytest
import psycopg2


# Temporary test configuration
with patch.dict(os.environ, {"DB_PASSWORD": "test-password"}):
    from result import app as result_service


@pytest.fixture
def client():
    result_service.app.config["TESTING"] = True

    with result_service.app.test_client() as test_client:
        yield test_client


@pytest.fixture
def mock_database():
    with patch.object(
        result_service.psycopg2,
        "connect"
    ) as connect:

        connection = MagicMock()
        cursor = MagicMock()

        connect.return_value = connection

        connection.cursor.return_value.__enter__.return_value = (
            cursor
        )

        cursor.fetchall.return_value = []

        yield connect, connection, cursor


# R01 - Open result dashboard
def test_home_page(client):
    response = client.get("/")

    assert response.status_code == 200


# R02 - Health endpoint
def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json()["status"] == "healthy"


# R03 - Database readiness success
def test_readiness_success(client, mock_database):
    connect, connection, cursor = mock_database

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.get_json()["status"] == "ready"

    cursor.execute.assert_called_once()
    connection.close.assert_called_once()


# R04 - Database readiness failure
def test_readiness_failure(client, mock_database):
    connect, connection, cursor = mock_database

    connect.side_effect = psycopg2.OperationalError(
        "Database unavailable"
    )

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.get_json()["status"] == "not ready"


# R05 - No votes available
def test_no_votes(client, mock_database):
    connect, connection, cursor = mock_database

    cursor.fetchall.return_value = []

    response = client.get("/api/results")
    data = response.get_json()

    assert response.status_code == 200
    assert data["python"] == 0
    assert data["java"] == 0
    assert data["total"] == 0
    assert data["python_percentage"] == 0
    assert data["java_percentage"] == 0
    assert data["leader"] == "No votes"


# R06 - Python leading
def test_python_leading(client, mock_database):
    connect, connection, cursor = mock_database

    cursor.fetchall.return_value = [
        ("python", 80),
        ("java", 20)
    ]

    response = client.get("/api/results")
    data = response.get_json()

    assert response.status_code == 200
    assert data["leader"] == "Python"


# R07 - Java leading
def test_java_leading(client, mock_database):
    connect, connection, cursor = mock_database

    cursor.fetchall.return_value = [
        ("python", 20),
        ("java", 80)
    ]

    response = client.get("/api/results")
    data = response.get_json()

    assert response.status_code == 200
    assert data["leader"] == "Java"


# R08 - Equal votes
def test_equal_votes(client, mock_database):
    connect, connection, cursor = mock_database

    cursor.fetchall.return_value = [
        ("python", 50),
        ("java", 50)
    ]

    response = client.get("/api/results")
    data = response.get_json()

    assert data["leader"] == "Tie"
    assert data["python_percentage"] == 50
    assert data["java_percentage"] == 50


# R09 - Only Python votes
def test_only_python_votes(client, mock_database):
    connect, connection, cursor = mock_database

    cursor.fetchall.return_value = [
        ("python", 100)
    ]

    response = client.get("/api/results")
    data = response.get_json()

    assert data["python"] == 100
    assert data["java"] == 0
    assert data["python_percentage"] == 100
    assert data["java_percentage"] == 0
    assert data["leader"] == "Python"


# R10 - Only Java votes
def test_only_java_votes(client, mock_database):
    connect, connection, cursor = mock_database

    cursor.fetchall.return_value = [
        ("java", 100)
    ]

    response = client.get("/api/results")
    data = response.get_json()

    assert data["python"] == 0
    assert data["java"] == 100
    assert data["python_percentage"] == 0
    assert data["java_percentage"] == 100
    assert data["leader"] == "Java"


# R11 - Calculate total votes
def test_total_votes(client, mock_database):
    connect, connection, cursor = mock_database

    cursor.fetchall.return_value = [
        ("python", 75),
        ("java", 25)
    ]

    response = client.get("/api/results")
    data = response.get_json()

    assert data["total"] == 100


# R12 - Calculate percentages
def test_vote_percentages(client, mock_database):
    connect, connection, cursor = mock_database

    cursor.fetchall.return_value = [
        ("python", 75),
        ("java", 25)
    ]

    response = client.get("/api/results")
    data = response.get_json()

    assert data["python_percentage"] == 75
    assert data["java_percentage"] == 25


# R13 - Verify percentage rounding
def test_percentage_rounding(client, mock_database):
    connect, connection, cursor = mock_database

    cursor.fetchall.return_value = [
        ("python", 1),
        ("java", 2)
    ]

    response = client.get("/api/results")
    data = response.get_json()

    assert data["python_percentage"] == 33.33
    assert data["java_percentage"] == 66.67


# R14 - Handle large vote counts
def test_large_vote_count(client, mock_database):
    connect, connection, cursor = mock_database

    cursor.fetchall.return_value = [
        ("python", 1000000),
        ("java", 2000000)
    ]

    response = client.get("/api/results")
    data = response.get_json()

    assert data["total"] == 3000000
    assert data["python_percentage"] == 33.33
    assert data["java_percentage"] == 66.67
    assert data["leader"] == "Java"


# R15 - Database connection failure
def test_database_connection_failure(
    client,
    mock_database
):
    connect, connection, cursor = mock_database

    connect.side_effect = psycopg2.OperationalError(
        "Database unavailable"
    )

    response = client.get("/api/results")

    assert response.status_code == 503
    assert "error" in response.get_json()

    cursor.execute.assert_not_called()


# R16 - SQL execution failure
def test_sql_execution_failure(client, mock_database):
    connect, connection, cursor = mock_database

    cursor.execute.side_effect = psycopg2.DatabaseError(
        "SQL execution failed"
    )

    response = client.get("/api/results")

    assert response.status_code == 503
    assert "error" in response.get_json()


# R17 - Close connection after success
def test_connection_closed_after_success(
    client,
    mock_database
):
    connect, connection, cursor = mock_database

    cursor.fetchall.return_value = [
        ("python", 10)
    ]

    response = client.get("/api/results")

    assert response.status_code == 200

    connection.close.assert_called_once()


# R18 - Close connection after failure
def test_connection_closed_after_failure(
    client,
    mock_database
):
    connect, connection, cursor = mock_database

    cursor.execute.side_effect = psycopg2.DatabaseError(
        "Query failed"
    )

    response = client.get("/api/results")

    assert response.status_code == 503

    connection.close.assert_called_once()


# R19 - Verify SQL aggregation query
def test_sql_query(client, mock_database):
    connect, connection, cursor = mock_database

    response = client.get("/api/results")

    assert response.status_code == 200

    cursor.execute.assert_called_once()

    query = cursor.execute.call_args.args[0]
    normalized_query = " ".join(query.upper().split())

    assert "SELECT" in normalized_query
    assert "COUNT(*)" in normalized_query
    assert "FROM VOTES" in normalized_query
    assert "GROUP BY VOTE" in normalized_query


# R20 - Verify JSON response structure
def test_json_response_structure(client, mock_database):
    connect, connection, cursor = mock_database

    cursor.fetchall.return_value = [
        ("python", 60),
        ("java", 40)
    ]

    response = client.get("/api/results")

    expected_fields = {
        "python",
        "java",
        "total",
        "python_percentage",
        "java_percentage",
        "leader"
    }

    assert response.status_code == 200
    assert response.is_json
    assert set(response.get_json().keys()) == expected_fields
