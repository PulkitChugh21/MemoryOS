"""
MemoryOS Backend — Files API Routes
Phase 2: File upload, download, list, version history, and diff.
Architecture.md §2.2: File Upload Flow.
"""

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import get_current_user_id
from app.db.models import ProjectFile
from app.db.session import get_db, get_session_factory
from app.llm.fact_extractor import extract_facts_from_file
from app.memory.file_processor import (
    _get_mime_type,
    _validate_file,
    check_existing_file,
    chunk_text,
    embed_and_store_chunks,
    extract_text_from_file,
    generate_diff_summary,
)
from app.memory.structured import store_fact
from app.schemas import (
    ErrorResponse,
    FileListResponse,
    FileResponse,
    FileUploadResponse,
    FileVersionResponse,
)

logger = get_logger("api.files")
router = APIRouter(prefix="/files", tags=["Files"])


@router.get("/supported-types")
async def get_supported_file_types():
    """Return all supported file extensions and upload size limits."""
    settings = get_settings()
    return {
        "extensions": settings.allowed_extensions_list,
        "max_size_bytes": settings.max_file_size_bytes,
        "max_size_mb": settings.max_file_size_bytes // (1024 * 1024),
        "categories": {
            "documents": [".pdf", ".docx", ".md", ".txt", ".csv"],
            "code": [".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".java", ".rs", ".c", ".cpp", ".h", ".r", ".rb", ".php", ".swift", ".kt", ".sql", ".sh"],
            "web_and_data": [".html", ".css", ".json", ".xml", ".yaml", ".yml", ".toml"],
            "config_and_logs": [".cfg", ".ini", ".log", ".env.example", ".gitignore", ".dockerfile", ".makefile"],
        },
    }


@router.post(
    "/{project_id}/upload",
    response_model=FileUploadResponse,
    status_code=status.HTTP_201_CREATED,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def upload_file(
    project_id: uuid.UUID,
    file: UploadFile = File(...),
    user_id: str = Depends(get_current_user_id),
):
    """
    Upload a file to a project's memory (.pdf, .docx, text, or code).
    Uses short-lived DB sessions so Supabase PgBouncer connections are never held
    open across slow Storage, Qdrant, or Gemini API calls.
    """
    from app.api.projects import _get_user_project

    # Read & validate file content before touching DB
    file_content = await file.read()
    filename = file.filename or "unnamed_file"
    size_bytes = len(file_content)

    validation_error = _validate_file(filename, size_bytes)
    if validation_error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": {
                    "code": "INVALID_FILE",
                    "message": validation_error,
                    "details": {},
                }
            },
        )

    # Extract readable text up front (supports .pdf, .docx, and UTF-8 text/code)
    try:
        content_text = extract_text_from_file(filename, file_content)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": {
                    "code": "INVALID_FILE",
                    "message": str(e),
                    "details": {},
                }
            },
        )

    # Short DB Session 1: verify project ownership and look up existing current version
    factory = get_session_factory()
    existing_id: Optional[uuid.UUID] = None
    existing_version: int = 0
    existing_path: Optional[str] = None
    existing_filename: Optional[str] = None

    async with factory() as db:
        await _get_user_project(db, project_id, user_id)
        existing = await check_existing_file(db, project_id, filename)
        if existing:
            existing_id = existing.id
            existing_version = existing.version
            existing_path = existing.file_path
            existing_filename = existing.filename

    is_new_version = existing_id is not None
    next_version = (existing_version + 1) if is_new_version else 1
    file_id = uuid.uuid4()
    file_path = f"{project_id}/v{next_version}/{filename}"
    detected_mime = _get_mime_type(filename)
    previous_content: Optional[str] = None

    # External I/O phase (ZERO DB connection held open): Storage + Qdrant + Gemini
    settings = get_settings()
    try:
        from supabase import create_client
        supabase_client = create_client(settings.supabase_url, settings.supabase_service_key)
        bucket = supabase_client.storage.from_(settings.supabase_storage_bucket)

        if is_new_version and existing_path and not existing_path.startswith("local/"):
            try:
                old_bytes = bucket.download(existing_path)
                previous_content = extract_text_from_file(existing_filename or filename, old_bytes)
            except Exception as prev_err:
                logger.warning("previous_version_download_failed", error=str(prev_err)[:150])

        upload_opts = {"content-type": file.content_type or detected_mime, "upsert": "true"}
        try:
            bucket.upload(path=file_path, file=file_content, file_options=upload_opts)
        except Exception as upload_err:
            if "not found" in str(upload_err).lower():
                try:
                    supabase_client.storage.create_bucket(
                        settings.supabase_storage_bucket,
                        options={"public": False},
                    )
                except Exception:
                    pass
                bucket.upload(path=file_path, file=file_content, file_options=upload_opts)
            else:
                raise
    except Exception as e:
        logger.warning("supabase_storage_error", error=str(e)[:200])
        file_path = f"local/{project_id}/v{next_version}/{filename}"

    # Chunk and embed into Qdrant
    chunks = chunk_text(
        content_text,
        settings.file_chunk_size_tokens * 4,
        settings.file_chunk_overlap_tokens * 4,
    )
    embedded_count = await embed_and_store_chunks(
        project_id=project_id,
        file_id=file_id,
        filename=filename,
        chunks=chunks,
    )

    # AI diff summary for re-uploads
    diff_summary: Optional[str] = None
    if is_new_version:
        if previous_content is not None:
            diff_summary = await generate_diff_summary(previous_content, content_text, filename)
        if not diff_summary:
            diff_summary = (
                f"Updated from version {existing_version} to {next_version}. "
                f"File size: {size_bytes} bytes, {embedded_count} chunks embedded."
            )

    # Extract structured facts (non-blocking)
    extracted_facts = await extract_facts_from_file(filename, content_text)

    # Short DB Session 2: write ProjectFile + MemoryFact rows and commit immediately
    facts_extracted = 0
    async with factory() as db:
        if existing_id is not None:
            prev_res = await db.execute(
                select(ProjectFile).where(ProjectFile.id == existing_id)
            )
            prev_row = prev_res.scalar_one_or_none()
            if prev_row:
                prev_row.is_current = False

        file_record = ProjectFile(
            id=file_id,
            project_id=project_id,
            filename=filename,
            file_path=file_path,
            mime_type=detected_mime,
            size_bytes=size_bytes,
            version=next_version,
            parent_version_id=existing_id,
            diff_summary=diff_summary,
            chunk_count=embedded_count,
            is_current=True,
        )
        db.add(file_record)

        for fact_data in extracted_facts:
            try:
                await store_fact(
                    db=db,
                    project_id=project_id,
                    fact_type=fact_data["fact_type"],
                    key=fact_data["key"],
                    value=fact_data["value"],
                    source="file_upload",
                    confidence=fact_data["confidence"],
                )
                facts_extracted += 1
            except Exception as fact_err:
                logger.warning("file_fact_store_error", error=str(fact_err)[:150])

        await db.commit()
        await db.refresh(file_record)

    logger.info(
        "file_uploaded",
        project_id=str(project_id),
        filename=filename,
        version=file_record.version,
        chunks=file_record.chunk_count,
        facts=facts_extracted,
    )

    return FileUploadResponse(
        file=FileResponse.model_validate(file_record),
        facts_extracted=facts_extracted,
        chunks_embedded=file_record.chunk_count,
        is_new_version=is_new_version,
        diff_summary=diff_summary,
    )


@router.get(
    "/{project_id}",
    response_model=FileListResponse,
)
async def list_files(
    project_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """List all current files for a project."""
    from app.api.projects import _get_user_project
    await _get_user_project(db, project_id, user_id)

    result = await db.execute(
        select(ProjectFile)
        .where(
            ProjectFile.project_id == project_id,
            ProjectFile.is_current == True,  # noqa: E712
        )
        .order_by(ProjectFile.uploaded_at.desc())
    )
    files = list(result.scalars().all())

    return FileListResponse(
        files=[FileResponse.model_validate(f) for f in files],
        total=len(files),
    )


@router.get(
    "/{project_id}/{file_id}",
    response_model=FileResponse,
    responses={404: {"model": ErrorResponse}},
)
async def get_file(
    project_id: uuid.UUID,
    file_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Get file metadata by ID."""
    from app.api.projects import _get_user_project
    await _get_user_project(db, project_id, user_id)

    result = await db.execute(
        select(ProjectFile).where(
            ProjectFile.id == file_id,
            ProjectFile.project_id == project_id,
        )
    )
    file_record = result.scalar_one_or_none()

    if not file_record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": {
                    "code": "FILE_NOT_FOUND",
                    "message": "File not found.",
                    "details": {},
                }
            },
        )

    return FileResponse.model_validate(file_record)


@router.get(
    "/{project_id}/{file_id}/versions",
    response_model=list[FileVersionResponse],
)
async def get_file_versions(
    project_id: uuid.UUID,
    file_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Get version history for a file."""
    from app.api.projects import _get_user_project
    await _get_user_project(db, project_id, user_id)

    # Get the file to find its filename
    result = await db.execute(
        select(ProjectFile).where(
            ProjectFile.id == file_id,
            ProjectFile.project_id == project_id,
        )
    )
    file_record = result.scalar_one_or_none()
    if not file_record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "FILE_NOT_FOUND", "message": "File not found.", "details": {}}},
        )

    # Get all versions of this filename
    result = await db.execute(
        select(ProjectFile)
        .where(
            ProjectFile.project_id == project_id,
            ProjectFile.filename == file_record.filename,
        )
        .order_by(ProjectFile.version.desc())
    )
    versions = list(result.scalars().all())

    return [FileVersionResponse.model_validate(v) for v in versions]


@router.delete(
    "/{project_id}/{file_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": ErrorResponse}},
)
async def delete_file(
    project_id: uuid.UUID,
    file_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """
    Delete a file (mark as non-current).
    Qdrant embeddings for this file's chunks remain for historical context.
    """
    from app.api.projects import _get_user_project
    await _get_user_project(db, project_id, user_id)

    result = await db.execute(
        select(ProjectFile).where(
            ProjectFile.id == file_id,
            ProjectFile.project_id == project_id,
        )
    )
    file_record = result.scalar_one_or_none()

    if not file_record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "FILE_NOT_FOUND", "message": "File not found.", "details": {}}},
        )

    file_record.is_current = False
    await db.flush()

    # Try to delete from Supabase Storage
    try:
        settings = get_settings()
        from supabase import create_client
        supabase_client = create_client(settings.supabase_url, settings.supabase_service_key)
        supabase_client.storage.from_(settings.supabase_storage_bucket).remove([file_record.file_path])
    except Exception as e:
        logger.warning("storage_delete_error", error=str(e)[:150])

    logger.info("file_deleted", file_id=str(file_id), project_id=str(project_id))


@router.get(
    "/{project_id}/{file_id}/download",
)
async def download_file(
    project_id: uuid.UUID,
    file_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Download file content from Supabase Storage."""
    from app.api.projects import _get_user_project
    await _get_user_project(db, project_id, user_id)

    result = await db.execute(
        select(ProjectFile).where(
            ProjectFile.id == file_id,
            ProjectFile.project_id == project_id,
        )
    )
    file_record = result.scalar_one_or_none()

    if not file_record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "FILE_NOT_FOUND", "message": "File not found.", "details": {}}},
        )

    try:
        settings = get_settings()
        from supabase import create_client
        supabase_client = create_client(settings.supabase_url, settings.supabase_service_key)
        content = supabase_client.storage.from_(settings.supabase_storage_bucket).download(
            file_record.file_path
        )

        from fastapi.responses import Response
        return Response(
            content=content,
            media_type=file_record.mime_type,
            headers={"Content-Disposition": f'attachment; filename="{file_record.filename}"'},
        )
    except Exception as e:
        logger.error("file_download_error", error=str(e)[:200])
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "error": {
                    "code": "STORAGE_ERROR",
                    "message": "Failed to download file from storage.",
                    "details": {},
                }
            },
        )
