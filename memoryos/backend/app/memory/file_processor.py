"""
MemoryOS Backend — File Processor
Phase 2: Parse, chunk, embed, and version uploaded files.
Architecture.md §2.2 File Upload Flow.

Pipeline:
1. Parse — read file content based on MIME type
2. Chunk — split into ~500-token overlapping chunks
3. Embed — generate embeddings for each chunk via Gemini
4. Upsert — store chunk embeddings in Qdrant with source_type: "file"
5. Version check — if file exists, generate diff, mark old as non-current
"""

import io
import os
import uuid
import mimetypes
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import ProjectFile

logger = get_logger("memory.file_processor")

_supabase_client = None


def get_supabase_client():
    """Return a cached Supabase client singleton for Storage operations."""
    global _supabase_client
    if _supabase_client is None:
        settings = get_settings()
        from supabase import create_client
        _supabase_client = create_client(settings.supabase_url, settings.supabase_service_key)
    return _supabase_client


def _get_mime_type(filename: str) -> str:
    """Detect MIME type from filename."""
    lower = filename.lower()
    if lower.endswith(".docx"):
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if lower.endswith(".pptx"):
        return "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    if lower.endswith(".pdf"):
        return "application/pdf"
    if lower.endswith(".md"):
        return "text/markdown"
    mime_type, _ = mimetypes.guess_type(filename)
    return mime_type or "text/plain"


def _validate_file(filename: str, size_bytes: int) -> Optional[str]:
    """
    Validate file extension and size.
    Returns error message string if invalid, None if valid.
    """
    settings = get_settings()

    if size_bytes <= 0:
        return "Uploaded file is empty."

    # Check file size
    if size_bytes > settings.max_file_size_bytes:
        max_mb = settings.max_file_size_bytes / (1024 * 1024)
        return f"File too large. Maximum size is {max_mb:.0f}MB."

    lower_name = os.path.basename(filename.lower())
    _, ext = os.path.splitext(lower_name)
    allowed = settings.allowed_extensions_list

    # Special hints for legacy binary Office formats
    if ext == ".doc":
        return "Legacy '.doc' format is not supported. Please convert to '.docx' or '.pdf' and upload again."
    if ext == ".ppt":
        return "Legacy '.ppt' format is not supported. Please convert to '.pptx' or '.pdf' and upload again."

    # Support compound extensions (.env.example) and dotfiles (.gitignore)
    is_compound_allowed = any(lower_name.endswith(a) for a in allowed if a.count(".") > 1)
    is_special_dotfile = lower_name in {".gitignore", "dockerfile", "makefile"}

    if ext and ext not in allowed and not is_compound_allowed and not is_special_dotfile:
        return (
            f"File type '{ext}' is not supported. "
            "Supported formats: text/code files, .pdf, .docx, and .pptx."
        )

    return None


def _extract_pdf_text(file_content: bytes) -> str:
    """Extract readable text page-by-page from PDF bytes using pypdf."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(file_content))
    except Exception as e:
        raise ValueError(f"Could not read PDF file: {str(e)[:120]}") from e

    if reader.is_encrypted:
        try:
            decrypt_status = reader.decrypt("")
            if not decrypt_status:
                raise ValueError("This PDF is password-protected and cannot be read.")
        except ValueError:
            raise
        except Exception as e:
            raise ValueError("This PDF is password-protected and cannot be read.") from e

    pages_text: list[str] = []
    total_pages = len(reader.pages)
    for idx, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            if total_pages > 1:
                pages_text.append(f"[Page {idx}]\n{text}")
            else:
                pages_text.append(text)

    combined = "\n\n".join(pages_text).strip()
    if not combined:
        raise ValueError(
            "No readable text found in this PDF (it may contain only scanned images)."
        )
    return combined


def _extract_docx_text(file_content: bytes) -> str:
    """Extract paragraphs and tables from Word (.docx) bytes using python-docx."""
    from docx import Document

    try:
        doc = Document(io.BytesIO(file_content))
    except Exception as e:
        raise ValueError(f"Could not read Word (.docx) file: {str(e)[:120]}") from e

    sections: list[str] = []
    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            sections.append(text)

    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            row_line = " | ".join(c for c in cells if c)
            if row_line:
                sections.append(row_line)

    combined = "\n".join(sections).strip()
    if not combined:
        raise ValueError("No readable text found in this Word (.docx) document.")
    return combined


def _collect_pptx_shape_lines(shape, lines: list[str]) -> None:
    """Recursively collect text frames, tables, and grouped shapes from a PPTX shape."""
    if getattr(shape, "has_text_frame", False) and shape.text_frame:
        for para in shape.text_frame.paragraphs:
            text = para.text.strip()
            if text:
                lines.append(text)
    if getattr(shape, "has_table", False) and shape.table:
        for row in shape.table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            row_line = " | ".join(c for c in cells if c)
            if row_line:
                lines.append(row_line)
    if hasattr(shape, "shapes"):
        for child in shape.shapes:
            _collect_pptx_shape_lines(child, lines)


def _extract_pptx_text(file_content: bytes) -> str:
    """Extract slide text, tables, and speaker notes from PowerPoint (.pptx) bytes."""
    from pptx import Presentation

    try:
        prs = Presentation(io.BytesIO(file_content))
    except Exception as e:
        raise ValueError(f"Could not read PowerPoint (.pptx) file: {str(e)[:120]}") from e

    slides_text: list[str] = []
    for idx, slide in enumerate(prs.slides, start=1):
        lines: list[str] = []
        for shape in slide.shapes:
            _collect_pptx_shape_lines(shape, lines)

        if getattr(slide, "has_notes_slide", False) and slide.notes_slide:
            notes_tf = getattr(slide.notes_slide, "notes_text_frame", None)
            notes = (notes_tf.text or "").strip() if notes_tf else ""
            if notes:
                lines.append(f"[Notes] {notes}")

        if lines:
            slides_text.append(f"[Slide {idx}]\n" + "\n".join(lines))

    combined = "\n\n".join(slides_text).strip()
    if not combined:
        raise ValueError(
            "No readable text found in this PowerPoint (.pptx) presentation."
        )
    return combined


def extract_text_from_file(filename: str, file_content: bytes) -> str:
    """
    Extract plain text from uploaded bytes based on file extension.
    Supports .pdf, .docx, .pptx, and UTF-8 text/code formats.
    Raises ValueError with a human-readable message on unreadable/empty files.
    """
    _, ext = os.path.splitext(filename.lower())

    if ext == ".pdf":
        return _extract_pdf_text(file_content)
    if ext == ".docx":
        return _extract_docx_text(file_content)
    if ext == ".pptx":
        return _extract_pptx_text(file_content)

    # Plain text / source code
    decoded = file_content.decode("utf-8", errors="replace").replace("\x00", "")
    if not decoded.strip():
        raise ValueError("File contains no readable text content.")
    return decoded


def chunk_text(
    text: str,
    chunk_size_chars: int = 2000,
    overlap_chars: int = 400,
) -> list[str]:
    """
    Split text into overlapping chunks.
    Uses character-based splitting (~4 chars per token).

    Args:
        text: The full text to chunk.
        chunk_size_chars: Target chunk size in characters (~500 tokens).
        overlap_chars: Overlap between chunks (~100 tokens).

    Returns:
        List of text chunks.
    """
    if not text or not text.strip():
        return []

    if len(text) <= chunk_size_chars:
        return [text]

    chunks = []
    start = 0

    while start < len(text):
        end = start + chunk_size_chars

        # Try to break at a natural boundary (newline, sentence end)
        if end < len(text):
            # Look for newline near the end
            newline_pos = text.rfind("\n", start + chunk_size_chars // 2, end + 200)
            if newline_pos > start:
                end = newline_pos + 1
            else:
                # Look for sentence boundary
                for sep in [". ", ";\n", "}\n", "\n\n"]:
                    sep_pos = text.rfind(sep, start + chunk_size_chars // 2, end + 100)
                    if sep_pos > start:
                        end = sep_pos + len(sep)
                        break

        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)

        if end >= len(text):
            break

        # Move start forward, accounting for overlap
        prev_start = start
        next_start = end - overlap_chars
        start = next_start if next_start > prev_start else end

    return chunks


async def embed_and_store_chunks(
    project_id: uuid.UUID,
    file_id: uuid.UUID,
    filename: str,
    chunks: list[str],
) -> int:
    """
    Batch-embed chunks with Gemini and batch-upsert into Qdrant.
    Returns the number of successfully embedded chunks.
    """
    if not chunks:
        return 0

    from app.llm.embeddings import generate_embeddings_batch
    from app.memory.semantic import upsert_embeddings_batch

    embeddings = await generate_embeddings_batch(chunks, task_type="RETRIEVAL_DOCUMENT")
    now_iso = datetime.now(timezone.utc).isoformat()
    items = []
    for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
        if embedding:
            point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"file:{file_id}:{i}"))
            items.append((
                point_id,
                embedding,
                {
                    "content": chunk,
                    "source_type": "file",
                    "filename": filename,
                    "file_id": str(file_id),
                    "chunk_index": i,
                    "total_chunks": len(chunks),
                    "created_at": now_iso,
                },
            ))

    embedded_count = 0
    if items:
        try:
            embedded_count = await upsert_embeddings_batch(project_id=project_id, items=items)
        except Exception as e:
            logger.warning(
                "batch_chunk_upsert_failed",
                filename=filename,
                chunks=len(items),
                error=str(e)[:150],
            )

    logger.info(
        "file_chunks_embedded",
        filename=filename,
        total_chunks=len(chunks),
        embedded=embedded_count,
    )
    return embedded_count


async def generate_diff_summary(
    old_content: str,
    new_content: str,
    filename: str,
) -> Optional[str]:
    """
    Generate an LLM-powered diff summary between two file versions.
    Uses fast-tier Gemini with fallback. Returns None on failure so caller falls back cleanly.
    """
    from app.llm.gemini_client import generate_fast_response

    prompt = f"""Compare these two versions of the file "{filename}" and provide a brief summary of what changed.

## Previous Version (truncated):
{old_content[:3000]}

## New Version (truncated):
{new_content[:3000]}

Provide a concise 2-3 sentence summary of the key differences. Focus on what was added, removed, or modified."""

    try:
        text = await generate_fast_response(
            prompt=prompt,
            max_output_tokens=256,
            temperature=0.2,
        )
        return text.strip()
    except Exception as e:
        logger.warning("diff_summary_failed", filename=filename, error=str(e)[:150])
        return None


async def check_existing_file(
    db: AsyncSession,
    project_id: uuid.UUID,
    filename: str,
) -> Optional[ProjectFile]:
    """Check if a file with the same name already exists (current version)."""
    result = await db.execute(
        select(ProjectFile).where(
            ProjectFile.project_id == project_id,
            ProjectFile.filename == filename,
            ProjectFile.is_current == True,  # noqa: E712
        )
    )
    return result.scalar_one_or_none()


async def process_file_upload(
    db: AsyncSession,
    project_id: uuid.UUID,
    filename: str,
    file_content: bytes,
    file_path: str,
    previous_content: Optional[str] = None,
    existing: Optional[ProjectFile] = None,
    extracted_text: Optional[str] = None,
) -> tuple[ProjectFile, bool, Optional[str]]:
    """
    Full file processing pipeline.

    Returns:
        (file_record, is_new_version, diff_summary)
    """
    content_text = extracted_text if extracted_text is not None else extract_text_from_file(filename, file_content)
    mime_type = _get_mime_type(filename)
    size_bytes = len(file_content)
    is_new_version = False
    diff_summary = None

    # Check for existing version if not supplied by caller
    if existing is None:
        existing = await check_existing_file(db, project_id, filename)

    if existing:
        is_new_version = True
        # Mark old version as non-current
        existing.is_current = False
        await db.flush()

        new_version = existing.version + 1
        parent_id = existing.id
    else:
        new_version = 1
        parent_id = None

    # Create file record
    file_record = ProjectFile(
        id=uuid.uuid4(),
        project_id=project_id,
        filename=filename,
        file_path=file_path,
        mime_type=mime_type,
        size_bytes=size_bytes,
        version=new_version,
        parent_version_id=parent_id,
        is_current=True,
    )
    db.add(file_record)
    await db.flush()

    # Chunk the content
    settings = get_settings()
    chunk_size_chars = settings.file_chunk_size_tokens * 4  # ~4 chars per token
    overlap_chars = settings.file_chunk_overlap_tokens * 4
    chunks = chunk_text(content_text, chunk_size_chars, overlap_chars)

    # Embed and store chunks
    embedded_count = await embed_and_store_chunks(
        project_id=project_id,
        file_id=file_record.id,
        filename=filename,
        chunks=chunks,
    )
    file_record.chunk_count = embedded_count

    # Generate diff summary if this is a new version
    if is_new_version and existing:
        if previous_content is not None:
            diff_summary = await generate_diff_summary(previous_content, content_text, filename)
        if not diff_summary:
            diff_summary = (
                f"Updated from version {existing.version} to {new_version}. "
                f"File size: {size_bytes} bytes, {embedded_count} chunks embedded."
            )
        file_record.diff_summary = diff_summary

    await db.flush()

    logger.info(
        "file_processed",
        filename=filename,
        version=new_version,
        chunks=embedded_count,
        is_new_version=is_new_version,
    )

    return file_record, is_new_version, diff_summary
