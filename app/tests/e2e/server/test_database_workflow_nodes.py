from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text


###############################################################################
def _poll_run_until_terminal(
    client: TestClient, run_id: str, timeout_s: float = 3.0
) -> dict[str, object]:
    deadline = time.monotonic() + timeout_s
    last_payload: dict[str, object] | None = None
    while time.monotonic() < deadline:
        response = client.get(f"/executions/{run_id}")
        assert response.status_code == 200
        last_payload = response.json()
        if last_payload["status"] not in {"queued", "running"}:
            return last_payload
        time.sleep(0.01)
    raise AssertionError(f"Run {run_id} did not finish. Last payload: {last_payload}")


###############################################################################
def _database_workflow_definition(
    connection_node: dict[str, object],
) -> dict[str, object]:
    return {
        "schema_version": 2,
        "nodes": [
            {"node_id": "n00_db", "node_version": 1, **connection_node},
            {
                "node_id": "n01_setup",
                "node_type": "CUSTOM_SQL_QUERY",
                "node_version": 1,
                "parameters": {
                    "sql": "create table qa_crud_nodes (id integer primary key, label text, status text, amount integer)"
                },
            },
            {
                "node_id": "n02_create",
                "node_type": "CRUD_CREATE",
                "node_version": 1,
                "parameters": {
                    "table": "qa_crud_nodes",
                    "values": {
                        "id": 1,
                        "label": "alpha",
                        "status": "new",
                        "amount": 10,
                    },
                },
            },
            {
                "node_id": "n03_read_created",
                "node_type": "CRUD_READ",
                "node_version": 1,
                "parameters": {
                    "table": "qa_crud_nodes",
                    "columns": "id,label,status,amount",
                    "filters": {"id": 1, "status": "new"},
                    "limit": 10,
                    "order_by": "id",
                },
            },
            {
                "node_id": "n04_update",
                "node_type": "CRUD_UPDATE",
                "node_version": 1,
                "parameters": {
                    "table": "qa_crud_nodes",
                    "values": {"status": "updated", "amount": 25},
                    "filters": {"id": 1, "status": "new"},
                },
            },
            {
                "node_id": "n05_custom_query",
                "node_type": "CUSTOM_SQL_QUERY",
                "node_version": 1,
                "parameters": {
                    "sql": "select status, count(*) as row_count, sum(amount) as total_amount, case when sum(amount) = 25 then 'pass' else 'fail' end as condition_result from qa_crud_nodes group by status"
                },
            },
            {
                "node_id": "n06_delete",
                "node_type": "CRUD_DELETE",
                "node_version": 1,
                "parameters": {"table": "qa_crud_nodes", "filters": {"id": 1}},
            },
            {
                "node_id": "n07_read_deleted",
                "node_type": "CRUD_READ",
                "node_version": 1,
                "parameters": {
                    "table": "qa_crud_nodes",
                    "columns": "id,label,status,amount",
                    "filters": {"id": 1},
                    "limit": 10,
                    "order_by": "id",
                },
            },
        ],
        "connections": [
            {
                "from_node": "n00_db",
                "connection_type": "controller",
                "from_controller": "connection",
                "to_node": node_id,
                "to_controller": "connection",
            }
            for node_id in [
                "n01_setup",
                "n02_create",
                "n03_read_created",
                "n04_update",
                "n05_custom_query",
                "n06_delete",
                "n07_read_deleted",
            ]
        ],
        "metadata": {},
    }


###############################################################################
def _step_ports(run_payload: dict[str, object], node_id: str) -> dict[str, object]:
    steps = run_payload["steps"]
    assert isinstance(steps, list)
    for step in steps:
        assert isinstance(step, dict)
        if step["node_id"] == node_id:
            output = step["output"]
            assert isinstance(output, dict)
            ports = output["ports"]
            assert isinstance(ports, dict)
            return ports
    raise AssertionError(f"Missing step for node {node_id}")


###############################################################################
def test_database_crud_nodes_execute_together_through_compiled_workflow(
    client: TestClient, tmp_path: Path
) -> None:
    database_path = tmp_path / "workflow-crud.sqlite"
    sqlite3.connect(database_path).close()
    definition = _database_workflow_definition(
        {
            "node_type": "SQL_FILE_DATABASE",
            "parameters": {"db_path": str(database_path), "db_connect_timeout": 30},
        }
    )

    try:
        compile_response = client.post(
            "/executions/compile", json={"definition": definition}
        )
        assert compile_response.status_code == 200
        compiled = compile_response.json()
        assert compiled["valid"] is True

        start_response = client.post(
            "/executions",
            headers={"X-Request-ID": "qa-crud-workflow"},
            json={
                "workflow_id": "wf-crud",
                "execution_session_id": "session-crud",
                "plan": compiled["plan"],
            },
        )
        assert start_response.status_code == 202

        final_run = _poll_run_until_terminal(client, start_response.json()["run_id"])
        assert final_run["status"] == "completed", final_run
        assert final_run["request_id"] == "qa-crud-workflow"

        created = _step_ports(final_run, "n02_create")["dataset"]
        assert isinstance(created, dict)
        assert created["affected_rows"] == 1

        read_created = _step_ports(final_run, "n03_read_created")["dataset"]
        assert isinstance(read_created, dict)
        assert read_created["rows"] == [
            {"id": 1, "label": "alpha", "status": "new", "amount": 10}
        ]

        custom_query = _step_ports(final_run, "n05_custom_query")["dataset"]
        assert isinstance(custom_query, dict)
        assert custom_query["rows"] == [
            {
                "status": "updated",
                "row_count": 1,
                "total_amount": 25,
                "condition_result": "pass",
            }
        ]

        read_deleted = _step_ports(final_run, "n07_read_deleted")["dataset"]
        assert isinstance(read_deleted, dict)
        assert read_deleted["rows"] == []
    finally:
        if database_path.exists():
            with sqlite3.connect(database_path) as connection:
                connection.execute("drop table if exists qa_crud_nodes")
                connection.commit()


###############################################################################
SERVER_DATABASE_URLS = {
    "postgres": ("PARAGRAPH_QA_POSTGRES_URL", "postgresql+psycopg"),
    "mysql": ("PARAGRAPH_QA_MYSQL_URL", "mysql+pymysql"),
}


###############################################################################
@pytest.mark.parametrize("engine", sorted(SERVER_DATABASE_URLS))
def test_server_database_crud_nodes_execute_through_compiled_workflow(
    engine: str, client: TestClient, monkeypatch
) -> None:
    env_name, driver = SERVER_DATABASE_URLS[engine]
    database_url = os.environ.get(env_name, "").strip()
    if not database_url:
        pytest.skip(f"{env_name} is not set")
    parsed = urlsplit(database_url)
    from server.services.workflow.node_handlers.ingestion import (
        database_connections,
    )

    # Profile storage has its own coverage; here the saved profile's secret is
    # the password from the QA URL.
    monkeypatch.setattr(
        database_connections.configuration_service,
        "resolve_provider_configuration",
        lambda **_: SimpleNamespace(api_key=parsed.password or ""),
    )
    database_name = parsed.path.lstrip("/")
    cleanup_engine = create_engine(
        f"{driver}://{parsed.username}:{parsed.password}@{parsed.hostname}:{parsed.port}/{database_name}"
    )

    def drop_table() -> None:
        with cleanup_engine.begin() as connection:
            connection.execute(text("drop table if exists qa_crud_nodes"))

    drop_table()
    definition = _database_workflow_definition(
        {
            "node_type": "SQL_DATABASE",
            "parameters": {
                "db_engine": engine,
                "db_host": parsed.hostname,
                "db_port": parsed.port,
                "db_name": database_name,
                "db_user": parsed.username,
                "credential_profile": "qa-server-database",
            },
        }
    )
    try:
        compile_response = client.post(
            "/executions/compile", json={"definition": definition}
        )
        assert compile_response.status_code == 200, compile_response.text
        compiled = compile_response.json()
        assert compiled["valid"] is True, compiled

        start_response = client.post(
            "/executions",
            json={
                "workflow_id": f"wf-crud-{engine}",
                "execution_session_id": f"session-crud-{engine}",
                "plan": compiled["plan"],
            },
        )
        assert start_response.status_code == 202, start_response.text

        final_run = _poll_run_until_terminal(
            client, start_response.json()["run_id"], timeout_s=30.0
        )
        assert final_run["status"] == "completed", final_run

        assert _step_ports(final_run, "n02_create")["dataset"]["affected_rows"] == 1
        assert _step_ports(final_run, "n03_read_created")["dataset"]["rows"] == [
            {"id": 1, "label": "alpha", "status": "new", "amount": 10}
        ]
        custom_rows = _step_ports(final_run, "n05_custom_query")["dataset"]["rows"]
        assert len(custom_rows) == 1
        assert custom_rows[0]["status"] == "updated"
        assert custom_rows[0]["row_count"] == 1
        assert float(custom_rows[0]["total_amount"]) == 25
        assert custom_rows[0]["condition_result"] == "pass"
        assert _step_ports(final_run, "n07_read_deleted")["dataset"]["rows"] == []
    finally:
        drop_table()
        cleanup_engine.dispose()
