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

    def test_health_phase2_and_debug_routes_removed(self):
        res = self.client.get("/api/v1/health")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["phase"], 2)
        self.assertEqual(body["version"], "0.2.0")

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
        self.assertIn(".pdf", data["categories"]["documents"])
        self.assertIn(".docx", data["categories"]["documents"])

    def test_extract_facts_conversation_prompt_and_parsing(self):
        import asyncio
        from app.llm import fact_extractor

        mock_resp = '[{"fact_type":"decision","key":"Cache","value":"Use Upstash Redis","confidence":0.95}]'
        with patch("app.llm.fact_extractor.generate_fast_response", new=AsyncMock(return_value=mock_resp)):
            facts = asyncio.run(fact_extractor.extract_facts("Use Upstash Redis for cache.", "Noted!"))

        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["key"], "Cache")
        self.assertEqual(facts[0]["value"], "Use Upstash Redis")


if __name__ == "__main__":
    unittest.main()
