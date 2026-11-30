"""RAG quality evaluation tests.

These tests verify that the retrieval pipeline returns relevant chunks
for typical recruiter questions. They require a running ChromaDB with
ingested documents — run against the live container.
"""

from unittest.mock import patch, MagicMock

import pytest

from app.services.rag import (
    contains_keyword,
    detect_language,
    detect_categories,
    rerank_score,
    compress_chunk,
    deduplicate,
    get_sections,
    retrieve_context,
)


# --- Unit tests (no container needed) ---


class TestDetectLanguage:
    def test_french_question(self):
        assert detect_language("Quelle est son expérience ?") == "fr"

    def test_english_question(self):
        assert detect_language("What is her experience?") == "en"

    def test_french_projects(self):
        assert detect_language("Quels sont ses projets ?") == "fr"

    def test_english_projects(self):
        assert detect_language("What are her projects?") == "en"

    def test_french_education(self):
        assert detect_language("Où a-t-elle étudié ?") == "fr"

    def test_mixed_defaults_english(self):
        assert detect_language("Narymane?") == "en"


class TestDetectCategories:
    def test_experience_fr(self):
        cats = detect_categories("quelle est son expérience professionnelle ?")
        assert "experience" in cats

    def test_experience_en(self):
        cats = detect_categories("what is her work experience?")
        assert "experience" in cats

    def test_education(self):
        cats = detect_categories("where did she study?")
        assert "education" in cats

    def test_projects(self):
        cats = detect_categories("quels sont ses projets ?")
        assert "projects" in cats

    def test_skills(self):
        cats = detect_categories("what are her skills?")
        assert "cv" in cats

    def test_no_category(self):
        cats = detect_categories("who is narymane?")
        assert cats == []

    def test_multiple_categories(self):
        cats = detect_categories("her experience and education")
        assert "experience" in cats
        assert "education" in cats

    def test_short_keyword_inside_word_ignored(self):
        # "fait" contains "ai" but is not about AI projects
        assert "projects" not in detect_categories("où a-t-elle fait son stage ?")

    def test_short_keyword_as_word(self):
        assert "projects" in detect_categories("quels projets d'IA ?")
        assert "projects" in detect_categories("has she built AI-powered apps?")

    def test_general_question_points_to_profile_and_experience(self):
        assert detect_categories("peux-tu décrire son parcours ?") == ["cv", "experience"]
        assert detect_categories("can you describe her background?") == ["cv", "experience"]

    def test_specific_category_wins_over_general_words(self):
        assert detect_categories("quel est son parcours académique ?") == ["education"]
        assert detect_categories("what is her academic background?") == ["education"]


class TestContainsKeyword:
    def test_matches_word_start(self):
        assert contains_keyword("ses projets", "projet") is True

    def test_ignores_middle_of_word(self):
        assert contains_keyword("peux-tu décrire son parcours", "écrire") is False

    def test_short_keyword_whole_word_only(self):
        assert contains_keyword("son cv", "cv") is True
        assert contains_keyword("elle a fait", "ai") is False

    def test_three_letter_keyword_whole_word_only(self):
        assert contains_keyword("bac+5", "bac") is True
        assert contains_keyword("her background", "bac") is False


class TestRerankScore:
    def test_high_overlap(self):
        score = rerank_score(
            "experience embedded linux",
            "She has 13 years of experience in embedded Linux systems",
        )
        assert score > 0.5

    def test_no_overlap(self):
        score = rerank_score("cooking recipes", "Some random text about weather")
        assert score == 0.0

    def test_partial_overlap(self):
        score = rerank_score(
            "projects machine learning",
            "GalleryKeeper is a machine learning Android app",
        )
        assert 0.0 < score < 1.0


class TestCompressChunk:
    def test_keeps_headers(self):
        chunk = "## Experience\nLine 1\nLine 2\nLine 3"
        result = compress_chunk("experience", chunk)
        assert "## Experience" in result

    def test_keeps_relevant_lines(self):
        chunk = "## Profile\n- Expert in Python\n- Likes hiking\n- Knows Docker"
        result = compress_chunk("Python Docker", chunk)
        assert "Python" in result
        assert "Docker" in result

    def test_limits_lines(self):
        lines = "\n".join([f"Line {i} about topic" for i in range(20)])
        result = compress_chunk("topic", lines, max_lines=5)
        assert len(result.split("\n")) <= 5


class TestDeduplicate:
    def test_translated_titles_deduplicated_by_document_and_position(self):
        docs = [
            {"text": "Role", "meta": {"source": "experience/ekinops_oneaccess.md", "section": "Role",
                                      "doc_key": "experience/ekinops_oneaccess.md", "section_index": 2, "lang": "en"}, "dist": 0.4},
            {"text": "Poste", "meta": {"source": "experience/ekinops_oneaccess.md", "section": "Poste",
                                       "doc_key": "experience/ekinops_oneaccess.md", "section_index": 2, "lang": "fr"}, "dist": 0.5},
        ]
        result = deduplicate(docs, preferred_lang="fr")
        assert [d["meta"]["lang"] for d in result] == ["fr"]

    def test_keeps_preferred_language(self):
        docs = [
            {"text": "English version", "meta": {"source": "cv/profile.md", "section": "Info", "lang": "en"}, "dist": 0.5},
            {"text": "Version française", "meta": {"source": "cv/profile.md", "section": "Info", "lang": "fr"}, "dist": 0.6},
        ]
        result = deduplicate(docs, preferred_lang="fr")
        assert len(result) == 1
        assert result[0]["meta"]["lang"] == "fr"

    def test_keeps_only_available(self):
        docs = [
            {"text": "Only English", "meta": {"source": "blog/post.md", "section": "Intro", "lang": "en"}, "dist": 0.5},
        ]
        result = deduplicate(docs, preferred_lang="fr")
        assert len(result) == 1

    def test_different_sections_kept(self):
        docs = [
            {"text": "Section A", "meta": {"source": "cv/profile.md", "section": "Skills", "lang": "fr"}, "dist": 0.5},
            {"text": "Section B", "meta": {"source": "cv/profile.md", "section": "Contact", "lang": "fr"}, "dist": 0.6},
        ]
        result = deduplicate(docs, preferred_lang="fr")
        assert len(result) == 2


class TestRetrieveFallback:
    @patch("app.services.rag.get_collection")
    def test_retries_without_category_when_nothing_close_enough(self, mock_get_collection):
        too_far = {
            "documents": [["unrelated project chunk"]],
            "metadatas": [[{"source": "projects/other.md", "section": "Other", "lang": "fr"}]],
            "distances": [[9.0]],
        }
        close = {
            "documents": [["[experience] Stage — STMicroelectronics"]],
            "metadatas": [[{"source": "experience/ekinops_oneaccess.md", "section": "Stage", "lang": "fr"}]],
            "distances": [[0.5]],
        }
        collection = MagicMock()
        collection.query.side_effect = [too_far, close]
        mock_get_collection.return_value = collection

        result = retrieve_context("test repli : ses projets et son stage")

        assert result["sources"] == ["experience/ekinops_oneaccess.md"]
        assert collection.query.call_args_list[0].kwargs["where"] == {"category": "projects"}
        assert collection.query.call_args_list[1].kwargs["where"] is None

    @patch("app.services.rag.get_collection")
    def test_language_filter_kept_in_fallback(self, mock_get_collection):
        empty = {"documents": [[]], "metadatas": [[]], "distances": [[]]}
        close = {
            "documents": [["[cv] Profil > Langages"]],
            "metadatas": [[{"source": "cv/profile.md", "section": "Langages", "lang": "fr"}]],
            "distances": [[0.5]],
        }
        collection = MagicMock()
        collection.query.side_effect = [empty, close]
        mock_get_collection.return_value = collection

        retrieve_context("second essai : ses projets", lang="fr")

        assert collection.query.call_args_list[0].kwargs["where"] == {
            "$and": [{"category": "projects"}, {"lang": "fr"}]
        }
        assert collection.query.call_args_list[1].kwargs["where"] == {"lang": "fr"}


class TestGetSections:
    @patch("app.services.rag.get_collection")
    def test_fetches_sections_by_title_in_requested_order(self, mock_get_collection):
        collection = MagicMock()
        collection.get.side_effect = [
            {"documents": ["[cv] Profil > Statut\n\n## Statut\n- Full remote"]},
            {"documents": ["[cv] Aspirations > Disponibilité\n\n## Disponibilité\nOuverte aux CDI"]},
        ]
        mock_get_collection.return_value = collection

        result = get_sections([("cv/profile.md", "Statut"), ("cv/career_aspirations.md", "Disponibilité")], "fr")

        assert [r["source"] for r in result] == ["cv/profile.md", "cv/career_aspirations.md"]
        # Same line format as retrieve_context: no blank lines inside a chunk
        assert result[0]["text"] == "[cv] Profil > Statut\n## Statut\n- Full remote"
        assert collection.get.call_args_list[0].kwargs["where"] == {
            "$and": [{"source": "cv/profile.md"}, {"section": "Statut"}, {"lang": "fr"}]
        }


class TestKnowledgeBaseParity:
    """Deduplication pairs FR and EN sections by position: both versions of a file must have the same sections."""

    def test_fr_and_en_files_have_the_same_number_of_sections(self):
        from pathlib import Path

        from app.scripts.ingest import chunk_by_sections, doc_key, read_markdown_files

        root = Path(__file__).resolve().parents[2]
        en_docs = {d["source"]: d for d in read_markdown_files(str(root / "documents"))}
        for fr in read_markdown_files(str(root / "documents_fr")):
            en = en_docs.get(doc_key(fr["source"]))
            assert en is not None, f"no English version of {fr['source']}"
            fr_sections = chunk_by_sections(fr["content"], fr["source"], fr["category"])
            en_sections = chunk_by_sections(en["content"], en["source"], en["category"])
            assert len(fr_sections) == len(en_sections), f"{fr['source']}: {len(fr_sections)} FR vs {len(en_sections)} EN sections"

