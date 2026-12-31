from __future__ import annotations

import csv
import io
import json
import random
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.api.deps import get_or_create_session
from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.models.entities import Dataset, TestCase, UserSession

router = APIRouter(prefix="/api/v1/datasets", tags=["datasets"])


class TestCaseInput(BaseModel):
    external_id: str = Field(..., max_length=64)
    input_variables: dict[str, Any] = Field(default_factory=dict)
    expected_output: str = ""
    reference_context: str = ""
    difficulty: str = "medium"
    split: str = "dev"
    evaluation_criteria: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)


class CreateDatasetRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    task_category: str = "general"
    tags: list[str] = Field(default_factory=list)
    cases: list[TestCaseInput] = Field(default_factory=list)


class SplitDatasetRequest(BaseModel):
    dev_ratio: float = Field(default=0.7, ge=0.1, le=0.95)
    seed: int = 42


class SyntheticCasesRequest(BaseModel):
    count: int = Field(default=5, ge=1, le=50)
    task_category: str = "classification"


def _slugify(name: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "-" for ch in name).strip("-")[:80] or "dataset"


@router.get("")
def list_datasets(
    category: str | None = Query(default=None),
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = db.query(Dataset).filter(or_(Dataset.session_id == sess.id, Dataset.is_builtin.is_(True)))
    if category:
        q = q.filter(Dataset.task_category == category)
    items = q.order_by(Dataset.is_builtin.desc(), Dataset.created_at.desc()).all()
    return {
        "datasets": [
            {
                "id": d.id,
                "name": d.name,
                "slug": d.slug,
                "description": d.description,
                "task_category": d.task_category,
                "version": d.version,
                "provenance": d.provenance,
                "license": d.license,
                "is_builtin": d.is_builtin,
                "case_count": d.case_count,
                "tags": d.tags,
                "created_at": d.created_at.isoformat(),
            }
            for d in items
        ],
        "count": len(items),
    }


@router.get("/{dataset_id}")
def get_dataset(
    dataset_id: str,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ds = db.query(Dataset).filter(
        Dataset.id == dataset_id,
        or_(Dataset.session_id == sess.id, Dataset.is_builtin.is_(True)),
    ).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    cases = db.query(TestCase).filter(TestCase.dataset_id == ds.id).all()
    return {
        "dataset": {
            "id": ds.id,
            "name": ds.name,
            "slug": ds.slug,
            "description": ds.description,
            "task_category": ds.task_category,
            "version": ds.version,
            "provenance": ds.provenance,
            "license": ds.license,
            "is_builtin": ds.is_builtin,
            "case_count": len(cases),
            "tags": ds.tags,
        },
        "cases": [
            {
                "id": tc.id,
                "external_id": tc.external_id,
                "input_variables": tc.input_variables,
                "expected_output": tc.expected_output,
                "reference_context": tc.reference_context,
                "difficulty": tc.difficulty,
                "split": tc.split,
                "evaluation_criteria": tc.evaluation_criteria,
                "tags": tc.tags,
                "has_recorded_responses": bool(tc.recorded_responses),
            }
            for tc in cases
        ],
    }


@router.post("", status_code=201)
def create_dataset(
    payload: CreateDatasetRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ds = Dataset(
        session_id=sess.id,
        name=payload.name,
        slug=_slugify(payload.name),
        description=payload.description,
        task_category=payload.task_category,
        version="1.0.0",
        provenance="User-created dataset (session scoped)",
        license="Custom",
        is_builtin=False,
        case_count=len(payload.cases),
        tags=payload.tags,
    )
    db.add(ds)
    db.flush()
    for c in payload.cases:
        db.add(
            TestCase(
                dataset_id=ds.id,
                external_id=c.external_id,
                input_variables=c.input_variables,
                expected_output=c.expected_output,
                reference_context=c.reference_context,
                task_category=payload.task_category,
                difficulty=c.difficulty,
                split=c.split if c.split in {"dev", "test"} else "dev",
                evaluation_criteria=c.evaluation_criteria,
                tags=c.tags,
            )
        )
    db.commit()
    return {"id": ds.id, "name": ds.name, "case_count": ds.case_count}


@router.post("/import", status_code=201)
async def import_dataset(
    file: UploadFile = File(...),
    name: str = Query(default="Imported Dataset"),
    task_category: str = Query(default="general"),
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    settings = get_settings()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    raw = await file.read()
    if len(raw) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File exceeds {settings.max_upload_size_mb} MB limit.")
    filename = (file.filename or "").lower()
    text = raw.decode("utf-8", errors="replace")

    parsed_rows: list[dict[str, Any]] = []
    try:
        if filename.endswith(".json"):
            data = json.loads(text)
            if isinstance(data, list):
                parsed_rows = data
            elif isinstance(data, dict) and "cases" in data:
                parsed_rows = list(data["cases"])
            else:
                raise ValueError("JSON must be a list of cases or an object with a 'cases' key.")
        elif filename.endswith(".jsonl"):
            for line in text.splitlines():
                if line.strip():
                    parsed_rows.append(json.loads(line))
        elif filename.endswith(".csv"):
            reader = csv.DictReader(io.StringIO(text))
            for row in reader:
                parsed_rows.append(dict(row))
        else:
            raise HTTPException(status_code=400, detail="Only .csv, .json, and .jsonl files are supported.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse dataset file: {exc}") from exc

    if not parsed_rows:
        raise HTTPException(status_code=400, detail="Uploaded dataset contains zero rows.")
    if len(parsed_rows) > 1000:
        raise HTTPException(status_code=400, detail="Maximum 1,000 rows allowed per import.")

    ds = Dataset(
        session_id=sess.id,
        name=name,
        slug=_slugify(name),
        description=f"Imported from {file.filename}",
        task_category=task_category,
        provenance=f"User upload: {file.filename}",
        license="User-provided",
        is_builtin=False,
        case_count=len(parsed_rows),
        tags=["imported", task_category],
    )
    db.add(ds)
    db.flush()
    for idx, row in enumerate(parsed_rows, start=1):
        input_vars = row.get("input_variables")
        if not isinstance(input_vars, dict):
            input_vars = {k: v for k, v in row.items() if k not in {"id", "external_id", "expected_output", "expected", "reference_context", "split", "difficulty"}}
        db.add(
            TestCase(
                dataset_id=ds.id,
                external_id=str(row.get("external_id") or row.get("id") or f"IMP-{idx:03d}"),
                input_variables=input_vars,
                expected_output=str(row.get("expected_output") or row.get("expected") or ""),
                reference_context=str(row.get("reference_context") or ""),
                task_category=task_category,
                difficulty=str(row.get("difficulty") or "medium"),
                split="test" if idx % 4 == 0 else "dev",
                evaluation_criteria=row.get("evaluation_criteria") if isinstance(row.get("evaluation_criteria"), dict) else {},
            )
        )
    db.commit()
    return {"id": ds.id, "name": ds.name, "case_count": ds.case_count}


@router.post("/{dataset_id}/split")
def split_dataset(
    dataset_id: str,
    payload: SplitDatasetRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ds = db.query(Dataset).filter(Dataset.id == dataset_id, Dataset.session_id == sess.id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found or read-only built-in.")
    cases = db.query(TestCase).filter(TestCase.dataset_id == ds.id).all()
    rng = random.Random(payload.seed)
    indices = list(range(len(cases)))
    rng.shuffle(indices)
    dev_n = max(1, int(len(cases) * payload.dev_ratio))
    for rank, i in enumerate(indices):
        cases[i].split = "dev" if rank < dev_n else "test"
    db.commit()
    return {"dataset_id": ds.id, "dev_count": dev_n, "test_count": len(cases) - dev_n}


@router.post("/{dataset_id}/synthetic")
def add_synthetic_cases(
    dataset_id: str,
    payload: SyntheticCasesRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ds = db.query(Dataset).filter(Dataset.id == dataset_id, Dataset.session_id == sess.id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found or read-only built-in.")
    start_idx = ds.case_count + 1
    templates = {
        "classification": [("Invoice overdue warning", "billing"), ("Password reset link broken", "technical_support"), ("Requesting API enterprise quote", "sales"), ("Suspicious login attempt alert", "security")],
        "sentiment": [("Fast and reliable API!", "positive"), ("Frequent timeouts ruined demo", "negative"), ("Update installed normally", "neutral")],
    }
    pool = templates.get(payload.task_category, [("Sample test input", "expected result")])
    for i in range(payload.count):
        inp, exp = pool[i % len(pool)]
        db.add(
            TestCase(
                dataset_id=ds.id,
                external_id=f"SYN-{start_idx + i:03d}",
                input_variables={"text": f"{inp} (variant #{i + 1})"},
                expected_output=exp,
                task_category=payload.task_category,
                difficulty="medium",
                split="test" if i % 3 == 0 else "dev",
                evaluation_criteria={"evaluators": ["case_insensitive_match", "semantic_similarity"]},
                tags=["synthetic"],
            )
        )
    ds.case_count += payload.count
    db.commit()
    return {"dataset_id": ds.id, "added": payload.count, "case_count": ds.case_count}


@router.get("/{dataset_id}/export")
def export_dataset(
    dataset_id: str,
    format: str = Query(default="json", pattern="^(json|jsonl|csv)$"),
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> Any:
    ds = db.query(Dataset).filter(
        Dataset.id == dataset_id,
        or_(Dataset.session_id == sess.id, Dataset.is_builtin.is_(True)),
    ).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    cases = db.query(TestCase).filter(TestCase.dataset_id == ds.id).all()
    if format == "json":
        return {
            "name": ds.name,
            "version": ds.version,
            "license": ds.license,
            "provenance": ds.provenance,
            "cases": [
                {
                    "external_id": c.external_id,
                    "input_variables": c.input_variables,
                    "expected_output": c.expected_output,
                    "reference_context": c.reference_context,
                    "split": c.split,
                    "difficulty": c.difficulty,
                    "evaluation_criteria": c.evaluation_criteria,
                }
                for c in cases
            ],
        }
    if format == "jsonl":
        lines = [
            json.dumps({
                "external_id": c.external_id,
                "input_variables": c.input_variables,
                "expected_output": c.expected_output,
                "split": c.split,
            })
            for c in cases
        ]
        return PlainTextResponse("\n".join(lines), media_type="application/jsonl")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["external_id", "input_variables", "expected_output", "reference_context", "split", "difficulty"])
    for c in cases:
        w.writerow([c.external_id, json.dumps(c.input_variables), c.expected_output, c.reference_context, c.split, c.difficulty])
    return PlainTextResponse(buf.getvalue(), media_type="text/csv")


@router.delete("/{dataset_id}")
def delete_dataset(
    dataset_id: str,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ds = db.query(Dataset).filter(
        Dataset.id == dataset_id,
        Dataset.session_id == sess.id,
        Dataset.is_builtin.is_(False),
    ).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found or read-only built-in.")
    db.delete(ds)
    db.commit()
    return {"status": "deleted", "id": dataset_id}
