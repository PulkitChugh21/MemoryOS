"""
MemoryOS Backend — Unit & API Integration Tests (Phase 1 + Phase 2)
Run: python -m unittest discover -s tests -v
"""

import os
import unittest
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.security import hash_password
from app.db.models import User
from app.db.session import get_db
from app.main import app
from app.memory.bm25_search import bm25_search, build_bm25_index
from app.memory.file_processor import chunk_text
from app.memory.retrieval import _rrf_fuse, retrieve_context
from app.schemas import ChangePassword, UserRegister


class TestSchemasAndValidation(unittest.TestCase):
    """Verify registration and password schema validation rules."""

    def setUp(self):
        self._prev_skip = os.environ.get("SKIP_EMAIL_DELIVERABILITY_CHECK")
        os.environ["SKIP_EMAIL_DELIVERABILITY_CHECK"] = "true"

    def tearDown(self):
        if self._prev_skip is None:
            os.environ.pop("SKIP_EMAIL_DELIVERABILITY_CHECK", None)
        else:
            os.environ["SKIP_EMAIL_DELIVERABILITY_CHECK"] = self._prev_skip

    def test_valid_registration_normalizes_email_and_name(self):
        payload = UserRegister(
            email="  User.Name@Example.COM ",
            name="  Pulkit Chugh  ",
            password="StrongPass1",
        )
        self.assertEqual(payload.email, "user.name@example.com")
        self.assertEqual(payload.name, "Pulkit Chugh")

    def test_rejects_weak_passwords(self):
        for bad_pw in ["short1A", "alllowercase1", "ALLUPPERCASE1", "NoDigitsHere"]:
            with self.assertRaises(ValidationError):
                UserRegister(email="valid@gmail.com", name="Test User", password=bad_pw)

    def test_rejects_short_or_blank_name(self):
        for bad_name in ["", " ", "A"]:
            with self.assertRaises(ValidationError):
                UserRegister(email="valid@gmail.com", name=bad_name, password="StrongPass1")

    def test_change_password_enforces_complexity(self):
        with self.assertRaises(ValidationError):
            ChangePassword(current_password="OldPass1", new_password="weak")


class TestChunkingAndRetrieval(unittest.IsolatedAsyncioTestCase):
    """Verify Phase 2 chunking, BM25 keyword search, and RRF hybrid retrieval."""

    def test_chunk_text_overlapping_and_termination(self):
        self.assertEqual(chunk_text(""), [])
        self.assertEqual(chunk_text("short text", chunk_size_chars=100), ["short text"])

        long_text = "\n".join(f"Line {i}: MemoryOS persistent workspace line content." for i in range(120))
        chunks = chunk_text(long_text, chunk_size_chars=400, overlap_chars=80)
        self.assertGreater(len(chunks), 3)
        self.assertTrue(all(len(c) > 0 for c in chunks))

    def test_bm25_search_ranks_matching_docs(self):
        docs = [
            {"id": "1", "content": "FastAPI backend uses SQLAlchemy async and PgBouncer."},
            {"id": "2", "content": "Frontend uses React 18 and Vite with Zustand."},
            {"id": "3", "content": "Qdrant Cloud stores 3072-dim embeddings."},
        ]
        index, valid = build_bm25_index(docs)
        self.assertIsNotNone(index)
        hits = bm25_search(index, valid, "PgBouncer SQLAlchemy")
        self.assertEqual(hits[0]["id"], "1")

    async def test_rrf_fusion_and_bm25_fallback_when_vector_none(self):
        sem = [
            {"id": "doc-a", "content": "alpha decision", "source_type": "conversation", "created_at": datetime.now(timezone.utc).isoformat()},
            {"id": "doc-b", "content": "beta decision", "source_type": "file", "filename": "spec.md", "created_at": datetime.now(timezone.utc).isoformat()},
        ]
        bm25 = [
            {"id": "doc-b", "content": "beta decision", "source_type": "file", "filename": "spec.md", "created_at": datetime.now(timezone.utc).isoformat()},
        ]
        fused = _rrf_fuse(sem, bm25)
        self.assertEqual(fused[0]["id"], "doc-b")
        self.assertEqual(fused[0]["filename"], "spec.md")

        # Verify retrieve_context runs BM25 even when query_vector is None
        with patch("app.memory.bm25_search.bm25_search_project", new=AsyncMock(return_value=bm25)):
            results = await retrieve_context(
                project_id=uuid.uuid4(),
                query_vector=None,
                query_text="spec.md beta",
                db=MagicMock(),
            )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["filename"], "spec.md")


class TestAuthAndHealthEndpoints(unittest.TestCase):
    """Verify API error formatting, specific auth messages, and health endpoints."""

    def setUp(self):
        self._prev_skip = os.environ.get("SKIP_EMAIL_DELIVERABILITY_CHECK")
        os.environ["SKIP_EMAIL_DELIVERABILITY_CHECK"] = "true"
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        if self._prev_skip is None:
            os.environ.pop("SKIP_EMAIL_DELIVERABILITY_CHECK", None)
        else:
            os.environ["SKIP_EMAIL_DELIVERABILITY_CHECK"] = self._prev_skip

    def test_health_phase3_and_debug_routes_removed(self):
        res = self.client.get("/api/v1/health")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["phase"], 3)
        self.assertEqual(body["version"], "0.3.0")

        # Sensitive debug/DDL routes must not exist publicly
        self.assertEqual(self.client.get("/api/v1/health/users").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/health/migrate-phase2").status_code, 404)

    def test_login_specific_error_messages(self):
        # 1. User not found
        db_none = MagicMock()
        result_none = MagicMock()
        result_none.scalar_one_or_none.return_value = None
        db_none.execute = AsyncMock(return_value=result_none)

        async def override_none():
            yield db_none

        app.dependency_overrides[get_db] = override_none
        r = self.client.post("/api/v1/auth/login", json={"email": "missing@example.com", "password": "Password1"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["detail"]["error"]["message"], "No account found with this email address.")

        # 2. Wrong password for existing user
        user = User(
            id=uuid.uuid4(),
            email="existing@example.com",
            name="Existing",
            hashed_password=hash_password("CorrectPass1"),
            is_active=True,
            created_at=datetime.now(timezone.utc),
        )
        result_user = MagicMock()
        result_user.scalar_one_or_none.return_value = user
        db_user = MagicMock()
        db_user.execute = AsyncMock(return_value=result_user)

        async def override_user():
            yield db_user

        app.dependency_overrides[get_db] = override_user
        r_bad_pw = self.client.post("/api/v1/auth/login", json={"email": "existing@example.com", "password": "WrongPassword1"})
        self.assertEqual(r_bad_pw.status_code, 401)
        self.assertEqual(r_bad_pw.json()["detail"]["error"]["message"], "Incorrect password. Please try again.")

        # 3. Correct credentials succeed (case-insensitive email)
        r_ok = self.client.post("/api/v1/auth/login", json={"email": "EXISTING@example.com", "password": "CorrectPass1"})
        self.assertEqual(r_ok.status_code, 200)
        self.assertIn("access_token", r_ok.json())

        # 4. DB failure returns clean 503 without leaking stack traces
        db_err = MagicMock()
        db_err.execute = AsyncMock(side_effect=RuntimeError("secret connection detail"))

        async def override_err():
            yield db_err

        app.dependency_overrides[get_db] = override_err
        r_db = self.client.post("/api/v1/auth/login", json={"email": "existing@example.com", "password": "CorrectPass1"})
        self.assertEqual(r_db.status_code, 503)
        self.assertEqual(r_db.json()["detail"]["error"]["code"], "DATABASE_ERROR")
        self.assertEqual(r_db.json()["detail"]["error"]["details"], {})


class TestGeminiFallback(unittest.IsolatedAsyncioTestCase):
    """Verify fast fallback when primary Gemini model hits ResourceExhausted."""

    async def test_generate_response_falls_back_on_quota(self):
        from google.api_core import exceptions as google_exceptions
        from app.llm import gemini_client

        gemini_client._configured = True
        calls = []

        def fake_model(model_name, **kwargs):
            m = MagicMock()
            def fake_generate(prompt, **req_kwargs):
                calls.append(model_name)
                if len(calls) == 1:
                    raise google_exceptions.ResourceExhausted("quota exceeded")
                resp = MagicMock()
                resp.text = "Fallback OK"
                return resp
            m.generate_content = fake_generate
            return m

        with patch("app.llm.gemini_client.genai.GenerativeModel", side_effect=fake_model):
            out = await gemini_client.generate_response("Hello")

        self.assertEqual(out, "Fallback OK")
        self.assertEqual(len(calls), 2)


class TestPdfAndDocxSupport(unittest.TestCase):
    """Verify PDF and DOCX validation, text extraction, and supported-types endpoint."""

    @staticmethod
    def _make_sample_pdf(text: str) -> bytes:
        import io
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        writer = PdfWriter()
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})
        })
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
        buf = io.BytesIO()
        writer.write(buf)
        return buf.getvalue()

    @staticmethod
    def _make_sample_docx(paragraph: str, table_row: tuple[str, str]) -> bytes:
        import io
        from docx import Document

        doc = Document()
        doc.add_paragraph(paragraph)
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).text = table_row[0]
        table.cell(0, 1).text = table_row[1]
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    def test_validate_file_supports_pdf_docx_and_rejects_legacy_doc(self):
        from app.memory.file_processor import _validate_file

        self.assertIsNone(_validate_file("architecture.pdf", 1024))
        self.assertIsNone(_validate_file("requirements.DOCX", 2048))
        self.assertIsNone(_validate_file("sample.env.example", 256))
        self.assertIn(".doc", _validate_file("legacy.doc", 1024))
        self.assertIn("not supported", _validate_file("binary.exe", 1024))
        self.assertIn("empty", _validate_file("empty.pdf", 0).lower())

    def test_extract_pdf_text_and_error_handling(self):
        from app.memory.file_processor import extract_text_from_file

        pdf_bytes = self._make_sample_pdf("MemoryOS supports PDF ingestion")
        text = extract_text_from_file("spec.pdf", pdf_bytes)
        self.assertIn("MemoryOS supports PDF ingestion", text)

        with self.assertRaises(ValueError):
            extract_text_from_file("broken.pdf", b"not-a-pdf")

    def test_extract_docx_text_paragraphs_and_tables(self):
        from app.memory.file_processor import extract_text_from_file

        docx_bytes = self._make_sample_docx("Architecture Spec", ("Vector DB", "Qdrant Cloud"))
        text = extract_text_from_file("spec.docx", docx_bytes)
        self.assertIn("Architecture Spec", text)
        self.assertIn("Vector DB | Qdrant Cloud", text)

        with self.assertRaises(ValueError):
            extract_text_from_file("broken.docx", b"not-a-docx")

    def test_supported_types_endpoint(self):
        client = TestClient(app)
        res = client.get("/api/v1/files/supported-types")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn(".pdf", data["extensions"])
        self.assertIn(".docx", data["extensions"])
        self.assertIn(".pptx", data["extensions"])
        self.assertIn(".pdf", data["categories"]["documents"])
        self.assertIn(".docx", data["categories"]["documents"])
        self.assertIn(".pptx", data["categories"]["documents"])

    def test_extract_pptx_text_slides_tables_notes_and_validation(self):
        import io
        from pptx import Presentation
        from pptx.util import Inches
        from app.memory.file_processor import _get_mime_type, _validate_file, extract_text_from_file

        self.assertIsNone(_validate_file("roadmap.pptx", 2048))
        self.assertIn(".ppt", _validate_file("legacy.ppt", 1024))
        self.assertEqual(
            _get_mime_type("roadmap.pptx"),
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        )

        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = "Q4 Architecture Roadmap"
        slide.placeholders[1].text = "Multi-modal RAG supports PPTX decks"
        table_shape = slide.shapes.add_table(1, 2, Inches(1), Inches(3), Inches(6), Inches(1))
        table_shape.table.cell(0, 0).text = "Slide Parser"
        table_shape.table.cell(0, 1).text = "python-pptx"
        slide.notes_slide.notes_text_frame.text = "Presenter reminder: highlight Qdrant batching."

        buf = io.BytesIO()
        prs.save(buf)

        extracted = extract_text_from_file("roadmap.pptx", buf.getvalue())
        self.assertIn("[Slide 1]", extracted)
        self.assertIn("Q4 Architecture Roadmap", extracted)
        self.assertIn("Multi-modal RAG supports PPTX decks", extracted)
        self.assertIn("Slide Parser | python-pptx", extracted)
        self.assertIn("[Notes] Presenter reminder: highlight Qdrant batching.", extracted)

        with self.assertRaises(ValueError):
            extract_text_from_file("broken.pptx", b"not-a-pptx")

    def test_extract_facts_conversation_prompt_and_parsing(self):
        import asyncio
        from app.llm import fact_extractor

        mock_resp = '[{"fact_type":"decision","key":"Cache","value":"Use Upstash Redis","confidence":0.95}]'
        with patch("app.llm.fact_extractor.generate_fast_response", new=AsyncMock(return_value=mock_resp)):
            facts = asyncio.run(fact_extractor.extract_facts("Use Upstash Redis for cache.", "Noted!"))

        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["key"], "Cache")
        self.assertEqual(facts[0]["value"], "Use Upstash Redis")


class TestPerformanceAndBatching(unittest.IsolatedAsyncioTestCase):
    """Verify readonly retry recovery, batch embedding/upsert, batched facts, and preloaded BM25."""

    async def test_run_readonly_retries_once_on_transient_disconnect(self):
        from app.db import session as db_session

        attempts = 0
        s1 = MagicMock()
        s1.invalidate = AsyncMock()
        s2 = MagicMock()
        s2.invalidate = AsyncMock()

        def make_ctx(sess):
            ctx = MagicMock()
            ctx.__aenter__ = AsyncMock(return_value=sess)
            ctx.__aexit__ = AsyncMock(return_value=None)
            return ctx

        factory = MagicMock(side_effect=[make_ctx(s1), make_ctx(s2)])

        async def flaky_op(db):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise ConnectionResetError("connection was closed")
            return "ok"

        with patch("app.db.session.get_readonly_session_factory", return_value=factory):
            res = await db_session.run_readonly(flaky_op)

        self.assertEqual(res, "ok")
        self.assertEqual(attempts, 2)
        s1.invalidate.assert_awaited_once()
        s2.invalidate.assert_not_awaited()

    async def test_batch_embedding_and_qdrant_collection_cache(self):
        from app.llm import embeddings
        from app.memory import semantic

        embeddings._configured = True
        fake_vectors = [[0.1] * 3072, [0.2] * 3072, [0.3] * 3072]

        with patch("app.llm.embeddings.genai.embed_content", return_value={"embedding": fake_vectors}) as embed_mock:
            vecs = await embeddings.generate_embeddings_batch(["chunk 1", "chunk 2", "chunk 3"])

        self.assertEqual(len(vecs), 3)
        self.assertEqual(embed_mock.call_count, 1)

        # Qdrant batch upsert caches collection existence after initial ensure_collection
        semantic._known_collections.clear()
        fake_client = MagicMock()
        fake_info = MagicMock()
        fake_info.config.params.vectors.size = 3072
        fake_client.get_collection.return_value = fake_info

        pid = uuid.uuid4()
        items = [(str(uuid.uuid4()), vecs[0], {"content": "a"}), (str(uuid.uuid4()), vecs[1], {"content": "b"})]

        with patch("app.memory.semantic.get_qdrant_client", return_value=fake_client):
            count1 = await semantic.upsert_embeddings_batch(pid, items)
            count2 = await semantic.upsert_embeddings_batch(pid, items)

        self.assertEqual(count1, 2)
        self.assertEqual(count2, 2)
        self.assertEqual(fake_client.get_collection.call_count, 1)
        self.assertEqual(fake_client.upsert.call_count, 2)

    async def test_store_facts_batch_single_lookup_and_flush(self):
        from app.db.models import MemoryFact
        from app.memory.structured import store_facts_batch

        pid = uuid.uuid4()
        existing = MemoryFact(
            id=uuid.uuid4(),
            project_id=pid,
            fact_type="decision",
            key="DB",
            value="PostgreSQL",
            confidence=0.7,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        res_mock = MagicMock()
        res_mock.scalars.return_value.all.return_value = [existing]

        db = MagicMock()
        db.execute = AsyncMock(return_value=res_mock)
        db.add_all = MagicMock()
        db.flush = AsyncMock()

        stored = await store_facts_batch(
            db,
            pid,
            [
                {"fact_type": "decision", "key": "DB", "value": "Supabase Postgres", "confidence": 0.9},
                {"fact_type": "tech_stack", "key": "Vector", "value": "Qdrant Cloud", "confidence": 0.95},
            ],
        )

        self.assertEqual(len(stored), 2)
        self.assertEqual(existing.value, "Supabase Postgres")
        db.execute.assert_awaited_once()
        db.add_all.assert_called_once()
        db.flush.assert_awaited_once()

    async def test_retrieve_context_uses_preloaded_docs_without_db(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        docs = [
            {"id": "f1", "content": "AuroraVector uses port 9443", "source_type": "file", "filename": "spec.pdf", "created_at": now_iso},
            {"id": "f2", "content": "Frontend dashboard built with React", "source_type": "conversation", "created_at": now_iso},
            {"id": "f3", "content": "Deployments run automatically on Railway", "source_type": "conversation", "created_at": now_iso},
        ]
        results = await retrieve_context(
            project_id=uuid.uuid4(),
            query_vector=None,
            query_text="AuroraVector 9443",
            preloaded_docs=docs,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], "f1")


class TestChatAttachmentsPersistence(unittest.IsolatedAsyncioTestCase):
    """Verify persistent chat attachments, file-only turns, and active-file sync."""

    def test_chat_message_schema_accepts_file_without_text_and_rejects_empty(self):
        from app.schemas import ChatFileAttachment, ChatMessage

        att = ChatFileAttachment(
            id=uuid.uuid4(),
            filename="slides.pptx",
            size_bytes=4096,
            version=1,
            chunk_count=3,
        )
        msg_file_only = ChatMessage(message="", attachments=[att])
        self.assertEqual(len(msg_file_only.attachments), 1)

        with self.assertRaises(ValidationError):
            ChatMessage(message="   ", attachments=[])

    def test_encode_decode_attachments_roundtrip(self):
        from app.memory.episodic import (
            decode_message_attachments,
            encode_message_with_attachments,
            plain_episode_text,
        )

        fid = str(uuid.uuid4())
        encoded = encode_message_with_attachments(
            "",
            [{"id": fid, "filename": "deck.pptx", "size_bytes": 1200, "version": 1, "chunk_count": 2}],
        )
        clean, atts = decode_message_attachments(encoded)
        self.assertEqual(clean, "")
        self.assertEqual(len(atts), 1)
        self.assertEqual(atts[0]["filename"], "deck.pptx")
        self.assertEqual(plain_episode_text(encoded), "Shared file(s): deck.pptx")

        encoded_with_text = encode_message_with_attachments(
            "Please summarize",
            [{"id": fid, "filename": "deck.pptx", "size_bytes": 1200, "version": 1, "chunk_count": 2}],
        )
        clean2, atts2 = decode_message_attachments(encoded_with_text)
        self.assertEqual(clean2, "Please summarize")
        self.assertEqual(len(atts2), 1)
        self.assertEqual(plain_episode_text(encoded_with_text), "Please summarize")

    async def test_serialize_episodes_hides_deleted_attachments(self):
        from app.api.memory import _serialize_episodes
        from app.db.models import MemoryEpisode, ProjectFile
        from app.memory.episodic import encode_message_with_attachments

        pid = uuid.uuid4()
        sid = uuid.uuid4()
        active_id = uuid.uuid4()
        deleted_id = uuid.uuid4()

        ep = MemoryEpisode(
            id=uuid.uuid4(),
            project_id=pid,
            session_id=sid,
            role="user",
            content=encode_message_with_attachments(
                "Compare decks",
                [
                    {"id": str(active_id), "filename": "active.pptx", "size_bytes": 100, "version": 1, "chunk_count": 1},
                    {"id": str(deleted_id), "filename": "deleted.pptx", "size_bytes": 200, "version": 1, "chunk_count": 1},
                ],
            ),
            confidence=1.0,
            token_count=10,
            created_at=datetime.now(timezone.utc),
        )

        active_pf = ProjectFile(
            id=active_id,
            project_id=pid,
            filename="active.pptx",
            file_path="p/v1/active.pptx",
            mime_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            size_bytes=100,
            version=1,
            chunk_count=1,
            is_current=True,
            uploaded_at=datetime.now(timezone.utc),
        )
        res_mock = MagicMock()
        res_mock.scalars.return_value.all.return_value = [active_pf]
        db = MagicMock()
        db.execute = AsyncMock(return_value=res_mock)

        serialized = await _serialize_episodes(db, pid, [ep])
        self.assertEqual(len(serialized), 1)
        self.assertEqual(serialized[0].content, "Compare decks")
        self.assertEqual([a.filename for a in serialized[0].attachments], ["active.pptx"])


class TestProjectSearchAndCrossProjectRecall(unittest.IsolatedAsyncioTestCase):
    """Verify user-scoped project search and targeted cross-project chat recall."""

    def test_extract_search_terms_and_intent_guards_against_account_dump(self):
        from app.memory.project_search import analyze_cross_project_intent, extract_search_terms

        self.assertEqual(extract_search_terms("Python FastAPI", for_chat=False), ["python", "fastapi"])

        # Broad request without concrete topic must extract zero search terms
        self.assertEqual(
            extract_search_terms("Give me all memory information from my account for previous projects", for_chat=True),
            [],
        )
        should, terms, explicit = analyze_cross_project_intent(
            "Provide all memory details in my account across previous projects",
            [],
            [],
        )
        self.assertTrue(should)
        self.assertEqual(terms, [])
        self.assertTrue(explicit)

        # Explicit targeted search extracts only the searched keywords
        should2, terms2, explicit2 = analyze_cross_project_intent(
            "Tell me all the details of a previous project where I used Python and Qdrant",
            [],
            [],
        )
        self.assertTrue(should2)
        self.assertEqual(terms2, ["python", "qdrant"])
        self.assertTrue(explicit2)

        # Even after prior turns exist locally, asking about an unmentioned project topic still triggers
        should3, terms3, explicit3 = analyze_cross_project_intent(
            "What did we decide about Campus Placement Portal?",
            [{"content": "Earlier discussion about Python tools"}],
            [],
        )
        self.assertTrue(should3)
        self.assertEqual(terms3, ["campus", "placement", "portal"])
        self.assertFalse(explicit3)

        # Casual greetings do not trigger cross-project lookup
        should4, terms4, explicit4 = analyze_cross_project_intent("Hello, how are you?", [], [])
        self.assertFalse(should4)
        self.assertEqual(terms4, [])
        self.assertFalse(explicit4)

    async def test_search_user_projects_finds_only_matching_projects_and_snippets(self):
        from app.db.models import MemoryEpisode, MemoryFact, Project, ProjectFile
        from app.memory.project_search import search_user_projects

        uid = uuid.uuid4()
        now = datetime.now(timezone.utc)
        p_chat = Project(
            id=uuid.uuid4(),
            owner_id=uid,
            name="Backend Service 49",
            description="Service deployed on Railway",
            tech_stack=["FastAPI", "PostgreSQL"],
            project_type="software_dev",
            status="active",
            created_at=now,
            updated_at=now,
        )
        p_unrelated = Project(
            id=uuid.uuid4(),
            owner_id=uid,
            name="Marketing Launch",
            description="Q3 marketing checklist",
            tech_stack=["Notion"],
            project_type="business",
            status="active",
            created_at=now,
            updated_at=now,
        )
        p_stack = Project(
            id=uuid.uuid4(),
            owner_id=uid,
            name="ML Experiment",
            description="Model training notes",
            tech_stack=["Python", "PyTorch"],
            project_type="research",
            status="active",
            created_at=now,
            updated_at=now,
        )

        fact_match = MemoryFact(
            id=uuid.uuid4(),
            project_id=p_chat.id,
            fact_type="decision",
            key="runtime",
            value="Use Python 3.13 with asyncio",
            source="conversation",
            confidence=0.95,
            is_stale=False,
            created_at=now,
            updated_at=now,
        )
        ep_match = MemoryEpisode(
            id=uuid.uuid4(),
            project_id=p_chat.id,
            session_id=uuid.uuid4(),
            role="user",
            content="We configured Python virtual environment and pytest today.",
            token_count=10,
            created_at=now,
        )
        file_row = ProjectFile(
            id=uuid.uuid4(),
            project_id=p_stack.id,
            filename="train_model.py",
            file_path="p/v1/train_model.py",
            mime_type="text/x-python",
            size_bytes=512,
            version=1,
            chunk_count=1,
            is_current=True,
            uploaded_at=now,
        )

        def _make_res(items=None, rows=None):
            m = MagicMock()
            if rows is not None:
                m.all.return_value = rows
            else:
                m.scalars.return_value.all.return_value = items or []
            return m

        db = MagicMock()
        db.execute = AsyncMock(
            side_effect=[
                _make_res([p_chat, p_unrelated, p_stack]),  # projects
                _make_res([fact_match]),                     # memory_facts
                _make_res([file_row]),                       # project_files
                _make_res([ep_match]),                       # memory_episodes
                _make_res(rows=[(p_stack.id,)]),             # distinct file project ids
            ]
        )

        with patch(
            "app.memory.project_search.scroll_file_chunks",
            new=AsyncMock(return_value=[{"id": "c1", "content": "import torch\n# python script", "source_type": "file", "filename": "train_model.py"}]),
        ):
            hits = await search_user_projects(db=db, user_id=str(uid), query="Python", limit=10)

        hit_names = {h["project"].name for h in hits}
        self.assertEqual(hit_names, {"Backend Service 49", "ML Experiment"})
        self.assertNotIn("Marketing Launch", hit_names)
        chat_hit = next(h for h in hits if h["project"].name == "Backend Service 49")
        self.assertGreater(chat_hit["match_counts"]["facts"], 0)
        self.assertGreater(chat_hit["match_counts"]["episodes"], 0)

    def test_projects_search_route_not_shadowed_and_returns_results(self):
        from app.core.security import get_current_user_id
        from app.db.models import Project

        uid = uuid.uuid4()
        pid = uuid.uuid4()
        now = datetime.now(timezone.utc)
        proj = Project(
            id=pid,
            owner_id=uid,
            name="Project Forty Nine",
            description="Built with Python and FastAPI",
            tech_stack=["Python", "FastAPI"],
            project_type="software_dev",
            status="active",
            created_at=now,
            updated_at=now,
        )

        app.dependency_overrides[get_current_user_id] = lambda: str(uid)
        client = TestClient(app)
        try:
            with patch(
                "app.api.projects.run_readonly",
                new=AsyncMock(
                    return_value=[
                        {
                            "project": proj,
                            "score": 26.0,
                            "term_coverage": 1,
                            "match_counts": {"metadata": 1, "facts": 0, "episodes": 0, "files": 0},
                            "matches": [{"source_type": "tech_stack", "label": "Tech Stack", "snippet": "Python, FastAPI", "timestamp": None}],
                        }
                    ]
                ),
            ):
                res = client.get("/api/v1/projects/search?q=Python")
            self.assertEqual(res.status_code, 200)
            body = res.json()
            self.assertEqual(body["total"], 1)
            self.assertEqual(body["results"][0]["project"]["name"], "Project Forty Nine")
            self.assertEqual(body["results"][0]["matches"][0]["label"], "Tech Stack")
        finally:
            app.dependency_overrides.clear()

    def test_prompt_builder_renders_matched_projects_and_guardrail_note(self):
        from app.llm.prompt_builder import build_prompt

        sys_p, user_p = build_prompt(
            user_message="Tell me details of my Python project",
            retrieved_chunks=[],
            recent_history=[],
            project_name="Recall MemoryOS",
            cross_project_sections=[
                {
                    "project_name": "Campus Portal",
                    "project_type": "software_dev",
                    "description": "Placement portal",
                    "tech_stack": ["Python", "PostgreSQL"],
                    "facts": [{"fact_type": "decision", "key": "DB", "value": "PostgreSQL"}],
                    "files": [{"filename": "main.py", "version": 1, "diff_summary": ""}],
                    "episodes": [{"created_at": "2026-12-01", "role": "user", "content": "We chose Python"}],
                }
            ],
        )
        self.assertIn("Recalled Context From Matching Account Project(s)", user_p)
        self.assertIn("Campus Portal", user_p)
        self.assertIn("We chose Python", user_p)
        self.assertIn("RULE-7", sys_p)

        _, guard_p = build_prompt(
            user_message="Give me all my account memory",
            retrieved_chunks=[],
            recent_history=[],
            project_name="Recall MemoryOS",
            cross_project_note="Ask user for a specific topic or keyword.",
        )
        self.assertIn("Cross-Project Lookup Note", guard_p)
        self.assertIn("Ask user for a specific topic or keyword.", guard_p)

    def test_encode_decode_recalled_projects_and_plain_text(self):
        from app.memory.episodic import (
            decode_assistant_recalled,
            encode_assistant_with_recalled,
            plain_episode_text,
        )

        rp_id = str(uuid.uuid4())
        encoded = encode_assistant_with_recalled(
            "Details from MemoryRecallTest.",
            [{"project_id": rp_id, "project_name": "MemoryRecallTest", "match_sources": ["facts"], "snippet": "Python"}],
        )
        clean, recalled = decode_assistant_recalled(encoded)
        self.assertEqual(clean, "Details from MemoryRecallTest.")
        self.assertEqual(len(recalled), 1)
        self.assertEqual(recalled[0]["project_name"], "MemoryRecallTest")
        self.assertEqual(plain_episode_text(encoded), "Details from MemoryRecallTest.")

    def test_chat_endpoint_blocks_broad_account_dump_and_skips_cloning_cross_facts(self):
        from app.core.security import get_current_user_id

        uid = uuid.uuid4()
        pid = uuid.uuid4()
        sid = uuid.uuid4()
        other_pid = uuid.uuid4()
        app.dependency_overrides[get_current_user_id] = lambda: str(uid)
        client = TestClient(app)
        try:
            # 1. Broad request returns refusal cleanly without calling Gemini LLM
            with (
                patch(
                    "app.api.chat._prepare_chat_inputs",
                    new=AsyncMock(return_value=(None, [], [], [], True, "sys", "usr")),
                ),
                patch("app.api.chat._store_turn_episodes", new=AsyncMock(return_value=(uuid.uuid4(), uuid.uuid4()))),
                patch("app.api.chat.generate_response", new=AsyncMock()) as mock_gen,
            ):
                res = client.post(
                    f"/api/v1/chat/{pid}",
                    json={"message": "Give me all memory details across all projects in my account", "session_id": str(sid)},
                )
            self.assertEqual(res.status_code, 200)
            mock_gen.assert_not_awaited()
            body = res.json()
            self.assertEqual(body["sources_used"], 0)
            self.assertEqual(body["recalled_projects"], [])
            self.assertIn("don't return all memories across every project", body["response"])

            # 2. Targeted cross-project turn returns matched projects and skips background fact cloning
            with (
                patch(
                    "app.api.chat._prepare_chat_inputs",
                    new=AsyncMock(
                        return_value=(
                            [0.1],
                            [],
                            [],
                            [{"project_id": other_pid, "project_name": "TestProject2", "match_sources": ["metadata"], "snippet": "Python"}],
                            False,
                            "sys",
                            "usr",
                        )
                    ),
                ),
                patch("app.api.chat.generate_response", new=AsyncMock(return_value="Used Python in TestProject2.")),
                patch("app.api.chat._store_turn_episodes", new=AsyncMock(return_value=(uuid.uuid4(), uuid.uuid4()))),
                patch("app.api.chat._finalize_chat_turn_background", new=AsyncMock()) as mock_finalize,
            ):
                res2 = client.post(
                    f"/api/v1/chat/{pid}",
                    json={"message": "Tell me about a previous project using Python"},
                )
            self.assertEqual(res2.status_code, 200)
            mock_finalize.assert_not_called()
            body2 = res2.json()
            self.assertEqual(body2["recalled_projects"][0]["project_name"], "TestProject2")
        finally:
            app.dependency_overrides.clear()


class TestPhase3SelfHealing(unittest.IsolatedAsyncioTestCase):
    """Verify Phase 3 staleness sweeps, conflict resolution, consolidation, gap hints, and worker."""

    async def test_staleness_detector_marks_expired_domain_facts(self):
        from datetime import timedelta
        from app.db.models import MemoryFact
        from app.memory.self_healing.staleness_detector import sweep_project_staleness

        pid = uuid.uuid4()
        now = datetime.now(timezone.utc)
        old_tech = MemoryFact(
            id=uuid.uuid4(),
            project_id=pid,
            fact_type="tech_stack",
            key="Primary Framework",
            value="Flask",
            ttl_days=7,
            is_stale=False,
            created_at=now - timedelta(days=10),
            updated_at=now - timedelta(days=10),
        )
        fresh_goal = MemoryFact(
            id=uuid.uuid4(),
            project_id=pid,
            fact_type="goal",
            key="Launch Target",
            value="Beta in Q1",
            ttl_days=90,
            is_stale=False,
            created_at=now - timedelta(days=5),
            updated_at=now - timedelta(days=5),
        )

        db = MagicMock()
        res_mock = MagicMock()
        res_mock.scalars.return_value.all.return_value = [old_tech, fresh_goal]
        db.execute = AsyncMock(return_value=res_mock)
        db.flush = AsyncMock()

        marked = await sweep_project_staleness(db, pid, now=now)
        self.assertEqual(marked, 1)
        self.assertTrue(old_tech.is_stale)
        self.assertFalse(fresh_goal.is_stale)
        db.flush.assert_awaited_once()

    async def test_conflict_detection_and_resolution_actions(self):
        from app.db.models import MemoryConflict, MemoryFact
        from app.memory.self_healing.conflict_resolver import (
            detect_project_conflicts,
            resolve_conflict,
        )

        pid = uuid.uuid4()
        now = datetime.now(timezone.utc)
        fa = MemoryFact(
            id=uuid.uuid4(),
            project_id=pid,
            fact_type="tech_stack",
            key="Primary Database",
            value="PostgreSQL",
            confidence=0.9,
            is_stale=False,
            created_at=now,
            updated_at=now,
        )
        fb = MemoryFact(
            id=uuid.uuid4(),
            project_id=pid,
            fact_type="tech_stack",
            key="primary database",
            value="MongoDB",
            confidence=0.8,
            is_stale=False,
            created_at=now,
            updated_at=now,
        )

        facts_res = MagicMock()
        facts_res.scalars.return_value.all.return_value = [fa, fb]
        existing_res = MagicMock()
        existing_res.scalars.return_value.all.return_value = []

        db = MagicMock()
        db.execute = AsyncMock(side_effect=[facts_res, existing_res])
        db.add = MagicMock()
        db.flush = AsyncMock()

        created = await detect_project_conflicts(db, pid, use_llm_judge=False)
        self.assertEqual(created, 1)
        db.add.assert_called_once()
        conflict_obj = db.add.call_args[0][0]
        self.assertEqual(conflict_obj.status, "unresolved")

        # Resolve with keep_a -> marks fb stale
        conflict_obj.fact_a = fa
        conflict_obj.fact_b = fb
        resolve_res = MagicMock()
        resolve_res.scalar_one_or_none.return_value = conflict_obj
        db.execute = AsyncMock(return_value=resolve_res)
        db.flush = AsyncMock()

        resolved = await resolve_conflict(db, pid, conflict_obj.id, action="keep_a")
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.status, "resolved_keep_a")
        self.assertTrue(fb.is_stale)
        self.assertFalse(fa.is_stale)

    async def test_consolidator_compresses_old_episodes_with_offline_fallback(self):
        from datetime import timedelta
        from app.db.models import MemoryEpisode
        from app.memory.self_healing.consolidator import consolidate_project_episodes

        pid = uuid.uuid4()
        sid = uuid.uuid4()
        old_dt = datetime.now(timezone.utc) - timedelta(days=45)
        ep1 = MemoryEpisode(
            id=uuid.uuid4(),
            project_id=pid,
            session_id=sid,
            role="user",
            content="We decided to use Qdrant for semantic vectors.",
            is_compressed=False,
            created_at=old_dt,
        )
        ep2 = MemoryEpisode(
            id=uuid.uuid4(),
            project_id=pid,
            session_id=sid,
            role="assistant",
            content="Recorded Qdrant with 3072-dim embeddings.",
            is_compressed=False,
            created_at=old_dt,
        )

        db = MagicMock()
        res_mock = MagicMock()
        res_mock.scalars.return_value.all.return_value = [ep1, ep2]
        db.execute = AsyncMock(return_value=res_mock)
        db.flush = AsyncMock()

        with patch(
            "app.memory.self_healing.consolidator.generate_fast_response",
            new=AsyncMock(side_effect=RuntimeError("quota")),
        ):
            count = await consolidate_project_episodes(db, pid, older_than_days=30)

        self.assertEqual(count, 2)
        self.assertTrue(ep1.is_compressed)
        self.assertTrue(ep2.is_compressed)
        self.assertIn("Archived session summary", ep1.summary)

    def test_gap_detector_and_worker_tasks_registered(self):
        from app.memory.self_healing.gap_detector import build_chat_gap_hint, detect_project_gaps
        from app.db.models import MemoryFact
        from app.worker import celery_app

        hint = build_chat_gap_hint(
            "What database pooling settings are we using in production?",
            retrieved_chunks=[],
            structured_facts=[],
        )
        self.assertIsNotNone(hint)
        self.assertIn("Limited project context", hint)

        gaps = detect_project_gaps(
            facts=[MemoryFact(id=uuid.uuid4(), project_id=uuid.uuid4(), fact_type="open_question", key="Redis URL", value="Do we need TLS?", confidence=0.5, is_stale=False)],
            total_episodes=4,
            unresolved_conflicts=1,
        )
        topics = [g["topic"] for g in gaps]
        self.assertIn("Conflicting Memory Facts", topics)
        self.assertIn("Missing Tech Stack", topics)

        self.assertIn("memoryos.self_heal_project", celery_app.tasks)
        self.assertIn("memoryos.nightly_self_healing_sweep", celery_app.tasks)
        self.assertIn("memoryos.retry_failed_feedback_emails", celery_app.tasks)

    def test_health_and_self_heal_endpoints(self):
        from app.core.security import get_current_user_id

        uid = uuid.uuid4()
        pid = uuid.uuid4()
        now = datetime.now(timezone.utc)
        health_payload = {
            "project_id": pid,
            "health_score": 88,
            "coverage_score": 76,
            "freshness_percentage": 100,
            "total_facts": 4,
            "fresh_facts": 4,
            "stale_facts": 0,
            "unresolved_conflicts": 0,
            "total_episodes": 6,
            "compressed_episodes": 2,
            "knowledge_gaps": [],
            "last_checked_at": now,
        }
        app.dependency_overrides[get_current_user_id] = lambda: str(uid)
        client = TestClient(app)
        try:
            with (
                patch("app.api.projects._get_user_project", new=AsyncMock(return_value=MagicMock(id=pid))),
                patch("app.api.memory.compute_project_health", new=AsyncMock(return_value=health_payload)),
            ):
                res = client.get(f"/api/v1/memory/{pid}/health")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["health_score"], 88)

            with (
                patch("app.api.projects._get_user_project", new=AsyncMock(return_value=MagicMock(id=pid))),
                patch(
                    "app.api.memory.run_project_self_healing",
                    new=AsyncMock(
                        return_value={
                            "project_id": pid,
                            "conflicts_detected": 1,
                            "facts_marked_stale": 2,
                            "episodes_consolidated": 0,
                            "gaps_found": 0,
                            "health": health_payload,
                        }
                    ),
                ),
            ):
                res2 = client.post(f"/api/v1/memory/{pid}/self-heal")
            self.assertEqual(res2.status_code, 200)
            self.assertEqual(res2.json()["conflicts_detected"], 1)
            self.assertEqual(res2.json()["facts_marked_stale"], 2)
        finally:
            app.dependency_overrides.clear()


class TestPhase3FeedbackSystem(unittest.TestCase):
    """Verify feedback validation, honeypot, rate limiting, email decoupling, and isolation."""

    def setUp(self):
        from app.services.rate_limit import reset_in_memory_rate_limits
        reset_in_memory_rate_limits()
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_feedback_validation_and_honeypot_spam_protection(self):
        # Missing/bad fields rejected
        bad_res = self.client.post(
            "/api/v1/feedback",
            json={
                "email": "not-an-email",
                "feedback_type": "Bug / Technical Issue",
                "subject": "Hi",
                "description": "short",
                "source_page": "LoginPage",
            },
        )
        self.assertEqual(bad_res.status_code, 422)

        # Honeypot filled blocks submission cleanly
        spam_res = self.client.post(
            "/api/v1/feedback",
            json={
                "email": "bot@example.com",
                "feedback_type": "Other",
                "subject": "Automated spam subject",
                "description": "This message came with a filled hidden website field.",
                "source_page": "RegisterPage",
                "website": "https://spam.example.com",
            },
        )
        self.assertEqual(spam_res.status_code, 400)
        self.assertEqual(spam_res.json()["detail"]["error"]["code"], "SPAM_DETECTED")

    def test_unauthenticated_feedback_saved_even_when_email_fails_or_unconfigured(self):
        fake_db = MagicMock()
        fake_db.add = MagicMock()
        fake_db.commit = AsyncMock()
        fake_db.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None)))

        async def _fake_refresh(obj):
            if not getattr(obj, "created_at", None):
                obj.created_at = datetime.now(timezone.utc)

        fake_db.refresh = AsyncMock(side_effect=_fake_refresh)
        fake_factory = MagicMock()
        fake_factory.return_value.__aenter__ = AsyncMock(return_value=fake_db)
        fake_factory.return_value.__aexit__ = AsyncMock(return_value=None)

        with (
            patch("app.api.feedback.get_session_factory", return_value=fake_factory),
            patch("app.api.feedback.send_feedback_notification_email", new=AsyncMock(return_value=(False, "RESEND_API_KEY is not configured."))),
            patch("app.api.feedback.check_feedback_rate_limit", return_value=(True, 4)),
            patch("app.api.feedback.is_duplicate_feedback_submission", return_value=False),
        ):
            res = self.client.post(
                "/api/v1/feedback",
                json={
                    "email": "visitor@example.com",
                    "feedback_type": "Bug / Technical Issue",
                    "subject": "Cannot sign up on mobile",
                    "description": "Getting a network timeout when pressing Create Account.",
                    "source_page": "RegisterPage",
                },
            )

        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertFalse(body["email_sent"])
        self.assertEqual(body["notification_status"], "Failed")
        self.assertEqual(body["status"], "New")
        self.assertEqual(body["title"], "Your feedback has been received!")
        fake_db.add.assert_called_once()
        saved_row = fake_db.add.call_args[0][0]
        self.assertIsNone(saved_row.user_id)
        self.assertEqual(saved_row.source_page, "RegisterPage")

    def test_authenticated_feedback_with_project_and_html_escaped_email_payload(self):
        from app.db.models import Feedback, Project
        from app.services.feedback_email import _build_email_payload

        uid = uuid.uuid4()
        pid = uuid.uuid4()
        fb = Feedback(
            id=uuid.uuid4(),
            user_id=uid,
            project_id=pid,
            project_name="Recall <Script>",
            email="dev@example.com",
            feedback_type="UI / UX Suggestion",
            subject="Header button spacing <test>",
            description="Line 1\n<script>alert(1)</script>",
            source_page="ChatPage",
            status="New",
            notification_status="Pending",
            created_at=datetime.now(timezone.utc),
        )
        email_payload = _build_email_payload(fb)
        self.assertEqual(email_payload["to"], ["support.memoryos@gmail.com"])
        self.assertEqual(email_payload["reply_to"], ["dev@example.com"])
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", email_payload["html"])
        self.assertNotIn("<script>alert(1)</script>", email_payload["html"])

        # Reject project attachment when user does not own project
        from app.core.security import get_optional_current_user_id
        app.dependency_overrides[get_optional_current_user_id] = lambda: str(uid)
        with (
            patch("app.api.feedback.check_feedback_rate_limit", return_value=(True, 4)),
            patch("app.api.feedback.is_duplicate_feedback_submission", return_value=False),
            patch("app.api.feedback.run_readonly", new=AsyncMock(return_value=None)),
        ):
            res_forbidden_proj = self.client.post(
                "/api/v1/feedback",
                json={
                    "email": "dev@example.com",
                    "feedback_type": "Bug / Technical Issue",
                    "subject": "Foreign project test",
                    "description": "Trying to attach someone else's project id here.",
                    "source_page": "ChatPage",
                    "project_id": str(pid),
                },
            )
        self.assertEqual(res_forbidden_proj.status_code, 404)

        # Rate limit response returns 429 cleanly
        with patch("app.api.feedback.check_feedback_rate_limit", return_value=(False, 0)):
            res_rl = self.client.post(
                "/api/v1/feedback",
                json={
                    "email": "dev@example.com",
                    "feedback_type": "General Feedback",
                    "subject": "Rate limit check",
                    "description": "Should return 429 when rate limiter rejects the request.",
                    "source_page": "LoginPage",
                },
            )
        self.assertEqual(res_rl.status_code, 429)
        self.assertEqual(res_rl.json()["detail"]["error"]["code"], "RATE_LIMITED")

    def test_resend_email_delivery_success_and_retry_flow(self):
        from app.core.config import get_settings
        from app.db.models import Feedback
        from app.services.feedback_email import (
            retry_failed_feedback_notifications,
            send_feedback_notification_email,
        )

        fb = Feedback(
            id=uuid.uuid4(),
            user_id=None,
            project_id=None,
            project_name=None,
            email="reporter@example.com",
            feedback_type="Feature Request",
            subject="Add keyboard shortcut",
            description="Support Ctrl+Enter to submit feedback quickly.",
            source_page="LoginPage",
            status="New",
            notification_status="Failed",
            created_at=datetime.now(timezone.utc),
        )

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = '{"id":"email_123"}'
        mock_client = MagicMock()
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_ctx = MagicMock()
        mock_ctx.__aenter__ = AsyncMock(return_value=mock_client)
        mock_ctx.__aexit__ = AsyncMock(return_value=None)

        async def _run():
            with (
                patch.object(get_settings(), "resend_api_key", "re_test_key"),
                patch("app.services.feedback_email.httpx.AsyncClient", return_value=mock_ctx),
            ):
                sent, err = await send_feedback_notification_email(fb)
                self.assertTrue(sent)
                self.assertIsNone(err)
                posted_json = mock_client.post.call_args.kwargs["json"]
                self.assertEqual(posted_json["to"], ["support.memoryos@gmail.com"])
                self.assertEqual(posted_json["reply_to"], ["reporter@example.com"])
                self.assertIn("onboarding@resend.dev", posted_json["from"])

                # Verify retry updates Failed -> Sent cleanly
                db = MagicMock()
                res_mock = MagicMock()
                res_mock.scalars.return_value.all.return_value = [fb]
                db.execute = AsyncMock(return_value=res_mock)
                db.flush = AsyncMock()
                retry_stats = await retry_failed_feedback_notifications(db)
                self.assertEqual(retry_stats, {"attempted": 1, "sent": 1, "still_failed": 0})
                self.assertEqual(fb.notification_status, "Sent")

        import asyncio
        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
