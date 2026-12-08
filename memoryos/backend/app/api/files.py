"""
MemoryOS Backend — Files API Routes
Phase 2: File upload, download, list, version history, and diff.
Architecture.md §2.2: File Upload Flow.
"""

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import get_current_user_id
from app.db.models import Project, ProjectFile
from app.db.session import get_db, get_session_factory, run_readonly
from app.llm.fact_extractor import extract_facts_from_file
from app.memory.file_processor import (
    _get_mime_type,
    _validate_file,
    check_existing_file,
    chunk_text,
    embed_and_store_chunks,
    extract_text_from_file,
    generate_diff_summary,
    get_supabase_client,
)
from app.memory.structured import store_facts_batch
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
            "documents": [".pdf", ".docx", ".pptx", ".md", ".txt", ".csv"],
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
    Parallelizes Storage upload, batch Qdrant embedding, diff generation, and fact extraction
    with zero DB connections held open during external I/O.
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

    # Fast read-only lookup: verify project ownership and existing current version
    async def _lookup_existing(db: AsyncSession):
        await _get_user_project(db, project_id, user_id)
        existing = await check_existing_file(db, project_id, filename)
        if not existing:
            return None
        return (existing.id, existing.version, existing.file_path, existing.filename)

    existing_info = await run_readonly(_lookup_existing)
    if existing_info:
        existing_id, existing_version, existing_path, existing_filename = existing_info
        is_new_version = True
        next_version = existing_version + 1
    else:
        existing_id = None
        existing_version = 0
        existing_path = None
        existing_filename = None
        is_new_version = False
        next_version = 1

    file_id = uuid.uuid4()
    target_path = f"{project_id}/v{next_version}/{filename}"
    detected_mime = _get_mime_type(filename)
    settings = get_settings()

    chunks = chunk_text(
        content_text,
        settings.file_chunk_size_tokens * 4,
        settings.file_chunk_overlap_tokens * 4,
    )

    async def _upload_to_storage() -> str:
        def _sync_upload():
            supabase_client = get_supabase_client()
            bucket = supabase_client.storage.from_(settings.supabase_storage_bucket)
            upload_opts = {"content-type": file.content_type or detected_mime, "upsert": "true"}
            try:
                bucket.upload(path=target_path, file=file_content, file_options=upload_opts)
            except Exception as upload_err:
                if "not found" in str(upload_err).lower():
                    try:
                        supabase_client.storage.create_bucket(
                            settings.supabase_storage_bucket,
                            options={"public": False},
                        )
                    except Exception:
                        pass
                    bucket.upload(path=target_path, file=file_content, file_options=upload_opts)
                else:
                    raise

        try:
            await asyncio.to_thread(_sync_upload)
            return target_path
        except Exception as e:
            logger.warning("supabase_storage_error", error=str(e)[:200])
            return f"local/{project_id}/v{next_version}/{filename}"

    async def _download_and_diff() -> Optional[str]:
        if not is_new_version or not existing_path or existing_path.startswith("local/"):
            return None
        try:
            def _sync_download():
                bucket = get_supabase_client().storage.from_(settings.supabase_storage_bucket)
                return bucket.download(existing_path)

            old_bytes = await asyncio.to_thread(_sync_download)
            prev_text = extract_text_from_file(existing_filename or filename, old_bytes)
            return await generate_diff_summary(prev_text, content_text, filename)
        except Exception as prev_err:
            logger.warning("previous_version_diff_failed", error=str(prev_err)[:150])
            return None

    # Execute Storage upload, Qdrant batch embed+upsert, fact extraction, and version diff concurrently
    file_path, embedded_count, extracted_facts, diff_summary = await asyncio.gather(
        _upload_to_storage(),
        embed_and_store_chunks(
            project_id=project_id,
            file_id=file_id,
            filename=filename,
            chunks=chunks,
        ),
        extract_facts_from_file(filename, content_text),
        _download_and_diff(),
    )

    if is_new_version and not diff_summary:
        diff_summary = (
            f"Updated from version {existing_version} to {next_version}. "
            f"File size: {size_bytes} bytes, {embedded_count} chunks embedded."
        )

    # Short transactional DB Session 2: update previous flag, insert file row, batch-store facts
    factory = get_session_factory()
    uploaded_at = datetime.now(timezone.utc)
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
        uploaded_at=uploaded_at,
    )

    facts_extracted = 0
    async with factory() as db:
        if existing_id is not None:
            await db.execute(
                update(ProjectFile)
                .where(ProjectFile.id == existing_id)
                .values(is_current=False)
            )
        db.add(file_record)

        if extracted_facts:
            try:
                stored_facts = await store_facts_batch(
                    db=db,
                    project_id=project_id,
                    facts_data=extracted_facts,
                    source="file_upload",
                )
                facts_extracted = len(stored_facts)
            except Exception as fact_err:
                logger.warning("file_fact_store_error", error=str(fact_err)[:150])

        await db.commit()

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
):
    """List all current files for a project in a single SQL query."""
    uid = uuid.UUID(user_id)

    async def _fetch(db: AsyncSession):
        stmt = (
            select(Project.id, ProjectFile)
            .select_from(Project)
            .outerjoin(
                ProjectFile,
                and_(
                    ProjectFile.project_id == Project.id,
                    ProjectFile.is_current == True,  # noqa: E712
                ),
            )
            .where(
                Project.id == project_id,
                Project.owner_id == uid,
                Project.status != "deleted",
            )
            .order_by(ProjectFile.uploaded_at.desc())
        )
        res = await db.execute(stmt)
        rows = res.all()
        if not rows:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "error": {
                        "code": "PROJECT_NOT_FOUND",
                        "message": "Project not found or access denied.",
                        "details": {},
                    }
                },
            )
        return [row[1] for row in rows if row[1] is not None]

    files = await run_readonly(_fetch)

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
):
    """Get file metadata by ID."""
    from app.api.projects import _get_user_project

    async def _fetch(db: AsyncSession):
        await _get_user_project(db, project_id, user_id)
        result = await db.execute(
            select(ProjectFile).where(
                ProjectFile.id == file_id,
                ProjectFile.project_id == project_id,
            )
        )
        return result.scalar_one_or_none()

    file_record = await run_readonly(_fetch)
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
):
    """Get version history for a file."""
    from app.api.projects import _get_user_project

    async def _fetch(db: AsyncSession):
        await _get_user_project(db, project_id, user_id)
        result = await db.execute(
            select(ProjectFile.filename).where(
                ProjectFile.id == file_id,
                ProjectFile.project_id == project_id,
            )
        )
        filename = result.scalar_one_or_none()
        if not filename:
            return None

        ver_res = await db.execute(
            select(ProjectFile)
            .where(
                ProjectFile.project_id == project_id,
                ProjectFile.filename == filename,
            )
            .order_by(ProjectFile.version.desc())
        )
        return list(ver_res.scalars().all())

    versions = await run_readonly(_fetch)
    if versions is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "FILE_NOT_FOUND", "message": "File not found.", "details": {}}},
        )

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
    storage_path = file_record.file_path
    await db.flush()

    # Delete from Supabase Storage off the event loop
    if storage_path and not storage_path.startswith("local/"):
        try:
            settings = get_settings()
            await asyncio.to_thread(
                lambda: get_supabase_client().storage.from_(settings.supabase_storage_bucket).remove([storage_path])
            )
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
):
    """Download file content from Supabase Storage."""
    from app.api.projects import _get_user_project

    async def _fetch(db: AsyncSession):
        await _get_user_project(db, project_id, user_id)
        result = await db.execute(
            select(ProjectFile).where(
                ProjectFile.id == file_id,
                ProjectFile.project_id == project_id,
            )
        )
        return result.scalar_one_or_none()

    file_record = await run_readonly(_fetch)
    if not file_record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "FILE_NOT_FOUND", "message": "File not found.", "details": {}}},
        )

    try:
        settings = get_settings()
        content = await asyncio.to_thread(
            lambda: get_supabase_client().storage.from_(settings.supabase_storage_bucket).download(
                file_record.file_path
            )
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
