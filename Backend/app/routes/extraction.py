"""PDF extraction, OCR detection, and document structure analysis route."""

from __future__ import annotations

import logging
import time

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Response, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db, get_session_factory
from app.models.job import Job, JobStatus, WorkflowStage, job_event_bus
from app.routes.jobs import get_job_or_404
from app.schemas.upload import ExtractionRequest, ExtractionResponse
from app.services.document_analyzer import DocumentAnalyzer
from app.services.pdf_processor import PdfProcessor
from app.utils.file_handler import get_job_generated_dir, read_json_file, write_json_atomic

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["extraction"])


def _build_extraction_response(
    *,
    job: Job,
    extraction: dict,
    analysis: dict,
    resumed: bool,
) -> ExtractionResponse:
    timings = job.stage_timings or {}
    extract_sec = float((timings.get("extraction") or {}).get("duration_seconds", 0.0))
    ocr_sec = float((timings.get("ocr") or {}).get("duration_seconds", 0.0))
    analysis_sec = float((timings.get("document_analysis") or {}).get("duration_seconds", 0.0))

    chapters = analysis.get("chapters", [])
    return ExtractionResponse(
        job_id=job.job_id,
        status=job.status,
        current_stage=job.current_stage,
        progress=round(float(job.progress), 2),
        total_pages=int(extraction.get("total_pages", 0)),
        scanned_pages_detected=int(extraction.get("scanned_pages_detected", 0)),
        ocr_pages_processed=int(extraction.get("ocr_pages_processed", 0)),
        ocr_warnings=list(extraction.get("ocr_warnings", [])),
        images_extracted=int(extraction.get("images_extracted", 0)),
        chapters_detected=len(chapters),
        word_count=int(extraction.get("word_count", 0)),
        verified_pdf_metadata=dict(extraction.get("verified_pdf_metadata", {})),
        headings=list(analysis.get("headings", [])),
        chapters_summary=[
            {
                "chapter_index": ch["chapter_index"],
                "title": ch["title"],
                "start_page": ch["start_page"],
                "end_page": ch["end_page"],
                "word_count": ch["word_count"],
                "image_count": len(ch.get("images", [])),
            }
            for ch in chapters
        ],
        extraction_time_seconds=extract_sec,
        ocr_time_seconds=ocr_sec,
        analysis_time_seconds=analysis_sec,
        resumed_from_checkpoint=resumed,
    )


def execute_extraction_stage(job_id: str, ocr_mode: str = "auto", force: bool = False) -> ExtractionResponse:
    """Run extraction, OCR, and document analysis with persistent checkpoints."""
    SessionFactory = get_session_factory()
    with SessionFactory() as db:
        job = get_job_or_404(db, job_id)

        if (
            not force
            and job.has_checkpoint("extraction")
            and job.has_checkpoint("document_analysis")
            and job.extraction_path
            and job.analysis_path
        ):
            try:
                extraction = read_json_file(job.extraction_path)
                analysis = read_json_file(job.analysis_path)
                return _build_extraction_response(
                    job=job, extraction=extraction, analysis=analysis, resumed=True
                )
            except FileNotFoundError:
                pass  # Re-run if JSON artifacts were manually removed

        job.status = JobStatus.RUNNING.value
        job.current_stage = WorkflowStage.EXTRACTING.value
        job.progress = 15.0
        job.error_message = None
        db.commit()
        job_event_bus.publish(
            job_id,
            "stage_started",
            {
                "status": job.status,
                "current_stage": job.current_stage,
                "progress": job.progress,
                "stage": "extraction",
            },
        )

        pdf_path = job.stored_pdf_path

    processor = PdfProcessor()
    analyzer = DocumentAnalyzer()
    job_gen_dir = get_job_generated_dir(job_id)
    extraction_path = job_gen_dir / "extraction.json"
    analysis_path = job_gen_dir / "analysis.json"

    def _on_page_progress(current_page: int, total_pages: int) -> None:
        pct = 15.0 + (20.0 * (current_page / max(1, total_pages)))
        with SessionFactory() as prog_db:
            j = prog_db.query(Job).filter(Job.job_id == job_id).first()
            if j:
                j.progress = round(pct, 2)
                prog_db.commit()
        job_event_bus.publish(
            job_id,
            "stage_progress",
            {
                "status": JobStatus.RUNNING.value,
                "current_stage": WorkflowStage.EXTRACTING.value,
                "progress": round(pct, 2),
                "page": current_page,
                "total_pages": total_pages,
            },
        )

    try:
        t0 = time.perf_counter()
        extraction = processor.extract_pdf(
            pdf_path=pdf_path,
            job_id=job_id,
            ocr_mode=ocr_mode,
            progress_callback=_on_page_progress,
        )
        total_extract_elapsed = max(0.0, time.perf_counter() - t0)
        ocr_sec = float(extraction.get("ocr_duration_seconds", 0.0))
        pure_extract_sec = round(max(0.0, total_extract_elapsed - ocr_sec), 4)

        write_json_atomic(extraction_path, extraction)

        with SessionFactory() as db:
            job = get_job_or_404(db, job_id)
            job.extraction_path = str(extraction_path)
            job.current_stage = WorkflowStage.ANALYZING.value
            job.progress = 38.0
            job.mark_checkpoint(
                "extraction",
                details={
                    "total_pages": extraction["total_pages"],
                    "scanned_pages_detected": extraction["scanned_pages_detected"],
                    "ocr_pages_processed": extraction["ocr_pages_processed"],
                    "images_extracted": extraction["images_extracted"],
                },
            )
            job.record_stage_timing("extraction", pure_extract_sec)
            if ocr_sec > 0.0 or extraction.get("ocr_pages_processed", 0) > 0:
                job.record_stage_timing(
                    "ocr",
                    ocr_sec,
                    meta={"ocr_pages_processed": extraction.get("ocr_pages_processed", 0)},
                )
            db.commit()

        t_an = time.perf_counter()
        analysis = analyzer.analyze(extraction)
        analysis_sec = round(max(0.0, time.perf_counter() - t_an), 4)
        write_json_atomic(analysis_path, analysis)

        with SessionFactory() as db:
            job = get_job_or_404(db, job_id)
            job.analysis_path = str(analysis_path)
            job.status = JobStatus.PENDING.value
            job.current_stage = WorkflowStage.EXTRACTED.value
            job.progress = 45.0
            job.mark_checkpoint(
                "document_analysis",
                details={
                    "chapters_detected": len(analysis.get("chapters", [])),
                    "headings_detected": len(analysis.get("headings", [])),
                    "detected_language": analysis.get("detected_language", "en"),
                },
            )
            job.record_stage_timing("document_analysis", analysis_sec)
            db.commit()
            db.refresh(job)

            logger.info(
                "PDF extraction and structure analysis completed",
                extra={"job_id": job_id, "stage": job.current_stage},
            )
            job_event_bus.publish(
                job_id,
                "stage_completed",
                {
                    "status": job.status,
                    "current_stage": job.current_stage,
                    "progress": job.progress,
                    "stage": "extraction",
                },
            )
            return _build_extraction_response(
                job=job, extraction=extraction, analysis=analysis, resumed=False
            )
    except Exception as exc:
        logger.exception("Extraction failed", extra={"job_id": job_id})
        with SessionFactory() as db:
            job = db.query(Job).filter(Job.job_id == job_id).first()
            if job:
                job.status = JobStatus.FAILED.value
                job.current_stage = WorkflowStage.FAILED.value
                job.error_message = f"Extraction failed: {exc}"
                db.commit()
        job_event_bus.publish(
            job_id,
            "job_failed",
            {
                "status": JobStatus.FAILED.value,
                "current_stage": WorkflowStage.FAILED.value,
                "error_message": str(exc),
            },
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"PDF extraction failed: {exc}",
        ) from exc


@router.post("/extract/{job_id}", response_model=ExtractionResponse)
async def extract_pdf_endpoint(
    job_id: str,
    response: Response,
    background_tasks: BackgroundTasks,
    payload: ExtractionRequest | None = Body(default=None),
    db: Session = Depends(get_db),
) -> ExtractionResponse | dict:
    """Extract text, images, headings, OCR pages, and chapter structure for an uploaded PDF."""
    get_job_or_404(db, job_id)
    req = payload or ExtractionRequest()

    if req.background:
        background_tasks.add_task(execute_extraction_stage, job_id, req.ocr_mode, req.force)
        response.status_code = status.HTTP_202_ACCEPTED
        job = get_job_or_404(db, job_id)
        return ExtractionResponse(
            job_id=job.job_id,
            status=JobStatus.RUNNING.value,
            current_stage=WorkflowStage.EXTRACTING.value,
            progress=job.progress,
            total_pages=0,
            scanned_pages_detected=0,
            ocr_pages_processed=0,
            images_extracted=0,
            chapters_detected=0,
            word_count=0,
            extraction_time_seconds=0.0,
            ocr_time_seconds=0.0,
            analysis_time_seconds=0.0,
        )

    return await run_in_threadpool(execute_extraction_stage, job_id, req.ocr_mode, req.force)
