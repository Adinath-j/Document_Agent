from tempfile import TemporaryDirectory

from app.infrastructure.vector_store.chroma import (
    ChromaVectorStore
)

from app.infrastructure.vector_store.fallback import (
    LocalJSONVectorStore
)

from app.infrastructure.vector_store.qdrant import (
    QdrantVectorStore
)

passed = 0
failed = 0


def check(name, condition):
    global passed, failed

    if condition:
        passed += 1
        print(f"[PASS] {name}")
    else:
        failed += 1
        print(f"[FAIL] {name}")


def rejected(function, error=ValueError):
    try:
        function()
    except error:
        return True

    return False


def run_tests(store):

    name = type(store).__name__

    print(f"\n--- {name} ---")

    chunks = [
        {
            "chunk_id": "doc-a-1",
            "document_id": "doc-a",
            "user_id": "user-a",
            "workspace_id": "workspace-a",
            "text": "Account A revenue",
            "is_table": False
        },
        {
            "chunk_id": "doc-b-1",
            "document_id": "doc-b",
            "user_id": "user-b",
            "workspace_id": "workspace-b",
            "text": "Account B revenue",
            "is_table": True
        }
    ]

    embeddings = [
        [1.0, 0.0, 0.0],
        [1.0, 0.0, 0.0]
    ]

    store.upsert_chunks(chunks, embeddings)

    query = [1.0, 0.0, 0.0]

    scope_a = {
        "user_id": "user-a",
        "workspace_id": "workspace-a",
        "document_id": "doc-a"
    }

    scope_b = {
        "user_id": "user-b",
        "workspace_id": "workspace-b",
        "document_id": "doc-b"
    }

    results = store.search_chunks(
        query, filters=scope_a
    )

    check(
        "Account A retrieves only its chunk",
        [r["chunk_id"] for r in results] == ["doc-a-1"]
    )

    results = store.search_chunks(
        query, filters=scope_b
    )

    check(
        "Account B retrieves only its chunk",
        [r["chunk_id"] for r in results] == ["doc-b-1"]
    )

    check(
        "Cross-user search blocked",
        not store.search_chunks(
            query,
            filters={**scope_b, "user_id": "user-a"}
        )
    )

    check(
        "Wrong workspace blocked",
        not store.search_chunks(
            query,
            filters={**scope_a, "workspace_id": "workspace-b"}
        )
    )

    check(
        "Unscoped search rejected",
        rejected(lambda: store.search_chunks(query))
    )

    check(
        "Missing user ID rejected",
        rejected(lambda: store.search_chunks(
            query,
            filters={"document_id": "doc-a"}
        ))
    )

    check(
        "Empty user ID rejected",
        rejected(lambda: store.search_chunks(
            query,
            filters={**scope_a, "user_id": ""}
        ))
    )

    check(
        "Missing workspace rejected",
        rejected(lambda: store.search_chunks(
            query,
            filters={
                "user_id": "user-a",
                "document_id": "doc-a"
            }
        ))
    )

    check(
        "Missing document ID rejected",
        rejected(lambda: store.search_chunks(
            query,
            filters={
                "user_id": "user-a",
                "workspace_id": "workspace-a"
            }
        ))
    )

    results = store.get_chunks_by_document(
        "doc-a",
        user_id="user-a",
        workspace_id="workspace-a"
    )

    check(
        "Owned direct retrieval works",
        [r["chunk_id"] for r in results] == ["doc-a-1"]
    )

    check(
        "Cross-user direct retrieval blocked",
        not store.get_chunks_by_document(
            "doc-b",
            user_id="user-a",
            workspace_id="workspace-b"
        )
    )

    check(
        "Direct retrieval requires ownership",
        rejected(
            lambda: store.get_chunks_by_document("doc-a"),
            TypeError
        )
    )

    check(
        "Table filtering works",
        not store.search_chunks(
            query,
            filters={**scope_a, "is_table": True}
        )
    )

    invalid = chunks[0].copy()
    invalid.pop("user_id")

    check(
        "Indexing without owner rejected",
        rejected(lambda: store.upsert_chunks(
            [invalid], [query]
        ))
    )

    legacy_metadata = {
        "document_id": "doc-a",
        "workspace_id": "workspace-a"
    }

    if isinstance(store, ChromaVectorStore):
        store.collection.upsert(
            ids=["doc-a-legacy"],
            documents=["Legacy financial data"],
            embeddings=[query],
            metadatas=[legacy_metadata]
        )
    else:
        store._records["doc-a-legacy"] = {
            "text": "Legacy financial data",
            "embedding": query,
            "metadata": legacy_metadata
        }

    results = store.search_chunks(
        query, filters=scope_a
    )

    check(
        "Legacy chunks excluded from search",
        [r["chunk_id"] for r in results] == ["doc-a-1"]
    )

    results = store.get_chunks_by_document(
        "doc-a",
        user_id="user-a",
        workspace_id="workspace-a"
    )

    check(
        "Legacy chunks excluded from direct retrieval",
        [r["chunk_id"] for r in results] == ["doc-a-1"]
    )


with TemporaryDirectory(ignore_cleanup_errors=True) as directory:
    chroma = ChromaVectorStore(
        persist_dir=directory,
        collection_name="security_test"
    )

    if chroma.backend != "ChromaDB":
        raise RuntimeError("Native ChromaDB is not active.")

    run_tests(chroma)


with TemporaryDirectory(ignore_cleanup_errors=True) as directory:
    fallback = LocalJSONVectorStore(
        persist_dir=directory,
        collection_name="security_test"
    )

    run_tests(fallback)


print("\n--- QdrantVectorStore (Ownership Isolated) ---")

from unittest.mock import MagicMock, patch

with patch.object(QdrantVectorStore, "_ensure_collection", return_value=True):
    qdrant = QdrantVectorStore(url="http://mock-qdrant:6333", collection_name="security_test", vector_size=3)

qdrant_points = {}


def _qdrant_matches_filter(payload, flt):
    for clause in (flt or {}).get("must", []):
        key = clause.get("key")
        val = (clause.get("match") or {}).get("value")
        if payload.get(key) != val:
            return False
    return True


def _mock_qdrant_put(url, headers=None, json=None):
    resp = MagicMock()
    resp.status_code = 200
    for pt in (json or {}).get("points", []):
        qdrant_points[pt["id"]] = pt
    return resp


def _mock_qdrant_post(url, headers=None, json=None):
    resp = MagicMock()
    resp.status_code = 200
    body = json or {}
    flt = body.get("filter")
    if url.endswith("/points/search"):
        hits = []
        for pt_id, pt in qdrant_points.items():
            if _qdrant_matches_filter(pt["payload"], flt):
                hits.append({"id": pt_id, "score": 0.98, "payload": pt["payload"]})
        resp.json.return_value = {"result": hits[: body.get("limit", 5)]}
    elif url.endswith("/points/scroll"):
        pts = [
            {"id": pt_id, "payload": pt["payload"]}
            for pt_id, pt in qdrant_points.items()
            if _qdrant_matches_filter(pt["payload"], flt)
        ]
        resp.json.return_value = {"result": {"points": pts, "next_page_offset": None}}
    elif "/points/delete" in url:
        to_delete = [
            pt_id for pt_id, pt in qdrant_points.items()
            if _qdrant_matches_filter(pt["payload"], flt)
        ]
        for pt_id in to_delete:
            qdrant_points.pop(pt_id, None)
        resp.json.return_value = {"result": {"status": "completed"}}
    elif url.endswith("/points/count"):
        resp.json.return_value = {"result": {"count": len(qdrant_points)}}
    else:
        resp.status_code = 404
    return resp


with patch("httpx.Client.put", side_effect=_mock_qdrant_put), patch("httpx.Client.post", side_effect=_mock_qdrant_post):
    q_chunks = [
        {
            "chunk_id": "doc-a-1",
            "document_id": "doc-a",
            "user_id": "user-a",
            "workspace_id": "workspace-a",
            "text": "Account A Qdrant revenue",
            "is_table": False,
        },
        {
            "chunk_id": "doc-b-1",
            "document_id": "doc-b",
            "user_id": "user-b",
            "workspace_id": "workspace-b",
            "text": "Account B Qdrant revenue",
            "is_table": True,
        },
    ]
    qdrant.upsert_chunks(q_chunks, [[1.0, 0.0, 0.0], [1.0, 0.0, 0.0]])

    # Inject a legacy unowned point directly to verify defense-in-depth exclusion
    qdrant_points["legacy-point-1"] = {
        "id": "legacy-point-1",
        "payload": {
            "chunk_id": "doc-a-legacy",
            "document_id": "doc-a",
            "workspace_id": "workspace-a",
            "text": "Legacy unowned Qdrant chunk",
        },
    }

    q_scope_a = {"user_id": "user-a", "workspace_id": "workspace-a", "document_id": "doc-a"}
    q_scope_b = {"user_id": "user-b", "workspace_id": "workspace-b", "document_id": "doc-b"}

    res_a = qdrant.search_chunks([1.0, 0.0, 0.0], filters=q_scope_a)
    check("Qdrant owner search retrieves only own chunk", [r["chunk_id"] for r in res_a] == ["doc-a-1"])
    check("Qdrant preserves user_id & workspace_id in metadata", res_a[0]["metadata"].get("user_id") == "user-a" and res_a[0]["metadata"].get("workspace_id") == "workspace-a")
    check("Qdrant cross-user search blocked", not qdrant.search_chunks([1.0, 0.0, 0.0], filters={**q_scope_b, "user_id": "user-a"}))
    check("Qdrant wrong workspace blocked", not qdrant.search_chunks([1.0, 0.0, 0.0], filters={**q_scope_a, "workspace_id": "workspace-b"}))
    check("Qdrant unscoped search rejected", rejected(lambda: qdrant.search_chunks([1.0, 0.0, 0.0])))
    check("Qdrant missing user_id rejected", rejected(lambda: qdrant.search_chunks([1.0, 0.0, 0.0], filters={"document_id": "doc-a", "workspace_id": "workspace-a"})))
    check("Qdrant empty user_id rejected", rejected(lambda: qdrant.search_chunks([1.0, 0.0, 0.0], filters={**q_scope_a, "user_id": ""})))

    scroll_a = qdrant.get_chunks_by_document("doc-a", user_id="user-a", workspace_id="workspace-a")
    check("Qdrant owned direct retrieval works & excludes legacy", [r["chunk_id"] for r in scroll_a] == ["doc-a-1"])
    check("Qdrant cross-user direct retrieval blocked", not qdrant.get_chunks_by_document("doc-b", user_id="user-a", workspace_id="workspace-b"))
    check("Qdrant direct retrieval requires ownership args", rejected(lambda: qdrant.get_chunks_by_document("doc-a"), TypeError))
    check("Qdrant table filter works", not qdrant.search_chunks([1.0, 0.0, 0.0], filters={**q_scope_a, "is_table": True}))

    # Defense-in-depth even if an external mock returns an unowned payload ignoring filter
    bad_payload_resp = MagicMock()
    bad_payload_resp.status_code = 200
    bad_payload_resp.json.return_value = {"result": [{"id": "x", "score": 0.99, "payload": {"chunk_id": "doc-b-1", "document_id": "doc-b", "user_id": "user-b", "workspace_id": "workspace-b", "text": "leak"}}]}
    with patch("httpx.Client.post", return_value=bad_payload_resp):
        check("Qdrant defense-in-depth filters leaked search payload", not qdrant.search_chunks([1.0, 0.0, 0.0], filters=q_scope_a))

    deleted = qdrant.delete_owned_chunks("doc-a", user_id="user-a", workspace_id="workspace-a")
    check("Qdrant delete_owned_chunks removes only owned points", deleted and not qdrant.get_chunks_by_document("doc-a", user_id="user-a", workspace_id="workspace-a") and len(qdrant.get_chunks_by_document("doc-b", user_id="user-b", workspace_id="workspace-b")) == 1)

    invalid_q = q_chunks[0].copy()
    invalid_q.pop("user_id")
    check("Qdrant indexing without owner rejected", rejected(lambda: qdrant.upsert_chunks([invalid_q], [[1.0, 0.0, 0.0]])))

print("\n==============================")
print(f"Total tests : {passed + failed}")
print(f"Passed      : {passed}")
print(f"Failed      : {failed}")
print("==============================")

if failed:
    raise SystemExit(1)

print("ALL VECTOR ISOLATION TESTS PASSED!")