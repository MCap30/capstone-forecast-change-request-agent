"""submit_request: save a confirmed, valid request to the request log.

Only called after the requester clicks Submit in the UI (human control).
It re-runs validate_request, so an invalid or incomplete request can never be saved.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import duckdb

from fcr_agent.schema import RequestDraft
from fcr_agent.tools.validation import validate_request

DEFAULT_DB = Path(__file__).resolve().parents[3] / "data" / "requests" / "requests.duckdb"

_SCHEMA = """
CREATE SEQUENCE IF NOT EXISTS request_seq START 1;
CREATE TABLE IF NOT EXISTS requests (
    request_id     VARCHAR PRIMARY KEY,
    seq            INTEGER,
    created_at     TIMESTAMP,
    status         VARCHAR,
    requester_team VARCHAR,
    request_type   VARCHAR,
    product_upc    BIGINT,
    customer_id    VARCHAR,
    period_start   DATE,
    period_end     DATE,
    payload        JSON,
    evidence       JSON,
    warnings       JSON
);
"""


def _connect(db_path: Path) -> duckdb.DuckDBPyConnection:
    db_path = Path(db_path)
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    con.execute(_SCHEMA)
    return con


def submit_request(
    draft: RequestDraft | dict,
    confirmed_by_user: bool,
    evidence: dict | None = None,
    db_path: Path | str = DEFAULT_DB,
    today: date | None = None,
) -> dict:
    """Validate, then save. Returns the saved record or the reasons it was refused."""
    if not confirmed_by_user:
        return {
            "submitted": False,
            "reason": "not_confirmed",
            "message": "The requester has not confirmed the summary. Nothing was submitted.",
        }

    check = validate_request(draft, today=today)
    if not check["valid"]:
        return {
            "submitted": False,
            "reason": "invalid",
            "message": "The request is incomplete or invalid. Nothing was submitted.",
            "errors": check["errors"],
            "missing_fields": check["missing_fields"],
        }

    draft = draft if isinstance(draft, RequestDraft) else RequestDraft.model_validate(draft)
    payload = draft.model_dump(mode="json")
    created_at = datetime.now(timezone.utc).replace(tzinfo=None)

    con = _connect(Path(db_path))
    try:
        seq = con.execute("SELECT nextval('request_seq')").fetchone()[0]
        request_id = f"FCR-{seq:04d}"
        con.execute(
            "INSERT INTO requests VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                request_id,
                seq,
                created_at,
                "submitted",
                payload["requester_team"],
                payload["request_type"],
                payload["product_upc"],
                payload["customer_id"],
                draft.period_start,
                draft.period_end,
                json.dumps(payload),
                json.dumps(evidence or {}),
                json.dumps(check["warnings"]),
            ],
        )
    finally:
        con.close()

    return {
        "submitted": True,
        "request_id": request_id,
        "status": "submitted",
        "created_at": created_at.isoformat(timespec="seconds"),
        "warnings": check["warnings"],
        "request": payload,
        "evidence": evidence or {},
    }


def get_request(request_id: str, db_path: Path | str = DEFAULT_DB) -> dict | None:
    con = _connect(Path(db_path))
    try:
        row = con.execute(
            "SELECT request_id, created_at, status, payload, evidence, warnings FROM requests WHERE request_id = ?",
            [request_id],
        ).fetchone()
    finally:
        con.close()
    if row is None:
        return None
    return {
        "request_id": row[0],
        "created_at": row[1].isoformat(timespec="seconds"),
        "status": row[2],
        "request": json.loads(row[3]),
        "evidence": json.loads(row[4]),
        "warnings": json.loads(row[5]),
    }


def list_requests(db_path: Path | str = DEFAULT_DB) -> list[dict]:
    con = _connect(Path(db_path))
    try:
        rows = con.execute(
            "SELECT request_id, created_at, status, request_type, customer_id, product_upc, period_start "
            "FROM requests ORDER BY seq"
        ).fetchall()
    finally:
        con.close()
    cols = ["request_id", "created_at", "status", "request_type", "customer_id", "product_upc", "period_start"]
    return [dict(zip(cols, r)) for r in rows]
