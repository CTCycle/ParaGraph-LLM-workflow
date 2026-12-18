from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient


###############################################################################
def _vector_point(
    point_id: str, document_id: str, vector: list[float]
) -> dict[str, object]:
    return {
        "id": point_id,
        "chunk_id": f"chunk-{point_id}",
        "document_id": document_id,
        "text": point_id,
        "source_uri": "local-test",
        "vector": vector,
        "embedding_provider": "fixture",
        "embedding_model": "fixture-v1",
        "embedding_revision": "r1",
        "normalized": False,
        "metadata": {"kind": "validation"},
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
@pytest.mark.parametrize("provider", ["faiss", "lancedb", "chroma"])
def test_local_vector_store_lifecycle_runs_through_compiled_workflow(
    provider: str,
    client: TestClient,
    tmp_path: Path,
    wait_for_job,
) -> None:
    document_id = f"{provider}-document"
    point_ids = [f"{provider}-point-{index}" for index in range(2)]
    storage_path = tmp_path / provider
    definition = {
        "schema_version": 2,
        "nodes": [
            {
                "node_id": "point_batch",
                "node_type": "STRUCTURED_INPUT",
                "node_version": 1,
                "parameters": {
                    "value": [
                        _vector_point(
                            point_ids[0],
                            document_id,
                            [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
                        ),
                        _vector_point(
                            point_ids[1],
                            document_id,
                            [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
                        ),
                    ]
                },
            },
            {
                "node_id": "store_1",
                "node_type": "VECTOR_STORE",
                "node_version": 2,
                "parameters": {
                    "provider": provider,
                    "index_name": "pg-t3-local-vector",
                    "collection_name": "pg-t3-local-vector",
                    "distance_metric": "cosine",
                    "write_mode": "overwrite",
                    "id_conflict_policy": "upsert",
                    "storage_path": str(storage_path),
                },
            },
            {
                "node_id": "inspect_before_reload",
                "node_type": "VECTOR_STORE_LIFECYCLE",
                "node_version": 1,
                "parameters": {"operation": "inspect"},
            },
            {
                "node_id": "reload_1",
                "node_type": "VECTOR_STORE_LIFECYCLE",
                "node_version": 1,
                "parameters": {"operation": "reload"},
            },
            {
                "node_id": "inspect_after_reload",
                "node_type": "VECTOR_STORE_LIFECYCLE",
                "node_version": 1,
                "parameters": {"operation": "inspect"},
            },
            {
                "node_id": "delete_document",
                "node_type": "VECTOR_STORE_LIFECYCLE",
                "node_version": 1,
                "parameters": {
                    "operation": "delete_document",
                    "document_id": document_id,
                },
            },
            {
                "node_id": "inspect_after_delete",
                "node_type": "VECTOR_STORE_LIFECYCLE",
                "node_version": 1,
                "parameters": {"operation": "inspect"},
            },
        ],
        "connections": [
            {
                "from_node": "point_batch",
                "from_output": "result",
                "to_node": "store_1",
                "to_input": "vectors",
            },
            {
                "from_node": "store_1",
                "connection_type": "controller",
                "from_controller": "store",
                "to_node": "inspect_before_reload",
                "to_controller": "store",
            },
            {
                "from_node": "inspect_before_reload",
                "connection_type": "controller",
                "from_controller": "store",
                "to_node": "reload_1",
                "to_controller": "store",
            },
            {
                "from_node": "reload_1",
                "connection_type": "controller",
                "from_controller": "store",
                "to_node": "inspect_after_reload",
                "to_controller": "store",
            },
            {
                "from_node": "inspect_after_reload",
                "connection_type": "controller",
                "from_controller": "store",
                "to_node": "delete_document",
                "to_controller": "store",
            },
            {
                "from_node": "delete_document",
                "connection_type": "controller",
                "from_controller": "store",
                "to_node": "inspect_after_delete",
                "to_controller": "store",
            },
        ],
        "metadata": {},
    }

    compile_response = client.post(
        "/executions/compile", json={"definition": definition}
    )
    assert compile_response.status_code == 200, compile_response.text
    compiled = compile_response.json()
    assert compiled["valid"] is True, compiled

    start_response = client.post(
        "/executions",
        json={
            "workflow_id": f"pg-t3-{provider}-vector-store",
            "execution_session_id": f"pg-t3-{provider}-vector-store-session",
            "plan": compiled["plan"],
        },
    )
    assert start_response.status_code == 202, start_response.text
    run_id = start_response.json()["run_id"]

    status = wait_for_job(str(run_id), 10.0)
    run_response = client.get(f"/executions/{run_id}")
    assert run_response.status_code == 200
    run = run_response.json()
    assert status["status"] == "completed", run
    assert run["status"] == "completed", run

    stored = _step_ports(run, "store_1")["summary"]
    assert stored["upserted_count"] == 2
    assert stored["stored_ids"] == point_ids
    if provider == "faiss":
        assert _step_ports(run, "store_1")["store"]["metadata"]["index_type"] == "flat"
    if provider == "lancedb":
        metadata = _step_ports(run, "store_1")["store"]["metadata"]
        assert metadata["vector_index_status"] == "created"
        assert metadata["vector_index_type"] == "IVF_FLAT"
        assert metadata["num_partitions"] == 1

    before_reload = _step_ports(run, "inspect_before_reload")["result"]
    assert before_reload["exists"] is True
    assert before_reload["count"] == 2

    reloaded = _step_ports(run, "reload_1")["result"]
    assert reloaded["metadata"]["count"] == 2
    after_reload = _step_ports(run, "inspect_after_reload")["result"]
    assert after_reload["exists"] is True
    assert after_reload["count"] == 2

    deleted = _step_ports(run, "delete_document")["result"]
    assert deleted["affected_count"] == 2
    assert set(deleted["affected_ids"]) == set(point_ids)

    after_delete = _step_ports(run, "inspect_after_delete")["result"]
    assert after_delete["count"] == 0
    assert after_delete["exists"] is (provider == "chroma")


###############################################################################
REMOTE_VECTOR_ENDPOINTS = {
    "qdrant": "PARAGRAPH_QA_QDRANT_URL",
    "weaviate": "PARAGRAPH_QA_WEAVIATE_URL",
    "milvus": "PARAGRAPH_QA_MILVUS_URL",
    "chroma": "PARAGRAPH_QA_CHROMA_URL",
}


###############################################################################
@pytest.mark.parametrize("provider", sorted(REMOTE_VECTOR_ENDPOINTS))
def test_remote_vector_store_write_and_search_run_through_compiled_workflow(
    provider: str,
    client: TestClient,
    tmp_path: Path,
    wait_for_job,
    monkeypatch,
) -> None:
    endpoint_url = os.environ.get(REMOTE_VECTOR_ENDPOINTS[provider], "").strip()
    if not endpoint_url:
        pytest.skip(f"{REMOTE_VECTOR_ENDPOINTS[provider]} is not set")
    from server.services.workflow.node_handlers.core import (
        embeddings as embeddings_module,
    )

    monkeypatch.setattr(
        embeddings_module,
        "_embed_text_for_text_embedding_node",
        lambda **_: [1.0, 0.0],
    )
    run_suffix = uuid4().hex[:8]
    points = [
        {
            **_vector_point(f"{provider}-near", "remote-document", [1.0, 0.0]),
            "embedding_provider": "openai",
            "embedding_model": "text-embedding-3-small",
        },
        {
            **_vector_point(f"{provider}-far", "remote-document", [0.0, 1.0]),
            "embedding_provider": "openai",
            "embedding_model": "text-embedding-3-small",
        },
    ]
    definition = {
        "schema_version": 2,
        "nodes": [
            {
                "node_id": "point_batch",
                "node_type": "STRUCTURED_INPUT",
                "node_version": 1,
                "parameters": {"value": points},
            },
            {
                "node_id": "store_1",
                "node_type": "VECTOR_STORE",
                "node_version": 2,
                "parameters": {
                    "provider": provider,
                    "index_name": f"pgqa_remote_{run_suffix}",
                    "collection_name": f"pgqa_remote_{run_suffix}",
                    "distance_metric": "cosine",
                    "write_mode": "overwrite",
                    "id_conflict_policy": "upsert",
                    "endpoint_url": endpoint_url,
                    "storage_path": str(tmp_path / provider),
                },
            },
            {
                "node_id": "query",
                "node_type": "PROMPT",
                "node_version": 1,
                "parameters": {"prompt_text": "near"},
            },
            {
                "node_id": "embedding",
                "node_type": "TEXT_EMBEDDING",
                "node_version": 1,
                "parameters": {
                    "provider": "openai",
                    "model_name": "text-embedding-3-small",
                },
            },
            {
                "node_id": "similarity",
                "node_type": "SIMILARITY_SEARCH",
                "node_version": 1,
                "parameters": {
                    "search_mode": "vector",
                    "search_engine": "native",
                    "similarity_strategy": "cosine",
                    "top_k": 2,
                    "include_metadata": True,
                },
            },
        ],
        "connections": [
            {
                "from_node": "point_batch",
                "from_output": "result",
                "to_node": "store_1",
                "to_input": "vectors",
            },
            {
                "from_node": "query",
                "from_output": "text",
                "to_node": "embedding",
                "to_input": "text",
            },
            {
                "from_node": "query",
                "from_output": "text",
                "to_node": "similarity",
                "to_input": "query",
            },
            {
                "from_node": "embedding",
                "from_controller": "embedding",
                "to_node": "similarity",
                "to_controller": "embedding",
                "connection_type": "controller",
            },
            {
                "from_node": "store_1",
                "from_controller": "store",
                "to_node": "similarity",
                "to_controller": "store",
                "connection_type": "controller",
            },
        ],
        "metadata": {},
    }
    compile_response = client.post(
        "/executions/compile", json={"definition": definition}
    )
    assert compile_response.status_code == 200, compile_response.text
    compiled = compile_response.json()
    assert compiled["valid"] is True, compiled

    start_response = client.post(
        "/executions",
        json={
            "workflow_id": f"pg-t3-remote-{provider}",
            "execution_session_id": f"pg-t3-remote-{provider}-{run_suffix}",
            "plan": compiled["plan"],
        },
    )
    assert start_response.status_code == 202, start_response.text
    run_id = start_response.json()["run_id"]

    status = wait_for_job(str(run_id), 60.0)
    run = client.get(f"/executions/{run_id}").json()
    assert status["status"] == "completed", run
    assert run["status"] == "completed", run

    stored = _step_ports(run, "store_1")["summary"]
    assert stored["upserted_count"] == 2
    hits = _step_ports(run, "similarity")["results"]["hits"]
    assert [hit["id"] for hit in hits] == [f"{provider}-near", f"{provider}-far"]
    assert hits[0]["text"] == f"{provider}-near"
    assert hits[0]["score_semantics"] == "normalized_similarity"
