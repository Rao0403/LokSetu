from __future__ import annotations

from datetime import datetime, timedelta

from app.evidence.fetch import current_fetch_policy
from app.evidence.models import AccessMode, ReviewStatus, SourceRegistry
from app.evidence.pipeline import EvidencePipeline
from app.evidence.store import EvidenceStore


def schedule_due(store: EvidenceStore, registry: SourceRegistry) -> dict:
    now = store.clock()
    automated, tasks = [], []
    for source in registry.sources:
        state = store.state(source.id)
        latest = state.get("latest_document_id")
        if latest and latest != state.get("active_document_id"):
            document = store.document(latest)
            if document.review_status == ReviewStatus.PENDING:
                task = store.ensure_document_task(document)
                if task:
                    tasks.append(task.id)
        last_success = state.get("last_success_at")
        due = not last_success or now >= datetime.fromisoformat(last_success) + timedelta(hours=source.refresh_hours)
        if source.access_mode == AccessMode.MANUAL and source.factual_notes_allowed and due:
            task = store.queue_review_task(source.id, "source_recheck", due_before=now - timedelta(hours=source.refresh_hours))
            if task:
                tasks.append(task.id)
        elif source.access_mode == AccessMode.FETCH:
            if not current_fetch_policy(source, now.date()):
                tasks.append(store.queue_review_task(source.id, "access_review").id)
                continue
            store.close_access_task(source.id)
            # Immediate retries belong to the existing job; terminal failures follow the normal schedule.
            last_attempt = state.get("last_checked_at")
            retry_not_before = state.get("retry_not_before")
            retry_due = not last_attempt or now >= datetime.fromisoformat(last_attempt) + timedelta(hours=source.refresh_hours)
            if due and retry_due and (not retry_not_before or now >= datetime.fromisoformat(retry_not_before)):
                automated.append(source.id)
    job_id = None
    if automated and not store.active_job_id():
        try:
            job_id = store.create_job(automated[:20]).id
        except ValueError:
            # Another scheduler or administrator queued the active job.
            if not store.active_job_id():
                raise
    return {"queued_job_id": job_id, "review_task_ids": list(dict.fromkeys(tasks))}


def tick(pipeline: EvidencePipeline, registry: SourceRegistry, *, schedule_only: bool = False) -> dict:
    report = schedule_due(pipeline.store, registry)
    job_id = pipeline.store.active_job_id()
    if not schedule_only and job_id and pipeline.run_job(job_id, registry):
        report["processed_job"] = pipeline.store.job(job_id).model_dump(mode="json")
    return report
