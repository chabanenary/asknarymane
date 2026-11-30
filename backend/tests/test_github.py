"""Tests for GitHub service, contact service, and agent router."""

from unittest.mock import patch, MagicMock

import pytest

from app.services.github import format_repos_context
from app.services.contact import get_contact_context
from app.services.matching import (
    ALWAYS_INCLUDED_SECTIONS,
    MAX_PROFILE_CHARS,
    extract_job_terms,
    get_matching_context,
    is_job_matching_query,
)
from app.services.agent import is_github_query, is_contact_query, resolve_query


# --- Intent detection ---


class TestIsGithubQuery:
    def test_github_fr(self):
        assert is_github_query("montre-moi ses repos GitHub") is True

    def test_github_en(self):
        assert is_github_query("show me her GitHub repositories") is True

    def test_code_source(self):
        assert is_github_query("où est son code source ?") is True

    def test_latest_projects(self):
        assert is_github_query("quels sont ses derniers projets ?") is True

    def test_readme(self):
        assert is_github_query("show me the readme of asknarymane") is True

    def test_not_github(self):
        assert is_github_query("quelle est son expérience ?") is False

    def test_not_github_education(self):
        assert is_github_query("where did she study?") is False

    def test_open_source(self):
        assert is_github_query("does she contribute to open source?") is True


# --- Format repos ---


class TestFormatReposContext:
    def test_empty_repos(self):
        result = format_repos_context([])
        assert "No public repositories" in result

    def test_format_single_repo(self):
        repos = [{
            "name": "asknarymane",
            "description": "RAG chatbot",
            "url": "https://github.com/chabanenary/asknarymane",
            "language": "Python",
            "stars": 3,
            "updated_at": "2026-04-17T10:00:00Z",
            "topics": ["rag", "chatbot"],
        }]
        result = format_repos_context(repos)
        assert "asknarymane" in result
        assert "RAG chatbot" in result
        assert "Python" in result
        assert "2026-04-17" in result
        assert "rag" in result

    def test_format_multiple_repos(self):
        repos = [
            {"name": "repo1", "description": "", "url": "https://github.com/chabanenary/repo1", "language": "Python", "stars": 0, "updated_at": "", "topics": []},
            {"name": "repo2", "description": "Test", "url": "https://github.com/chabanenary/repo2", "language": "Java", "stars": 1, "updated_at": "2026-01-01T00:00:00Z", "topics": []},
        ]
        result = format_repos_context(repos)
        assert "1." in result
        assert "2." in result


# --- Agent resolve ---


class TestResolveQuery:
    @patch("app.services.agent.get_matching_context")
    @patch("app.services.agent.retrieve_context")
    def test_follow_up_routes_on_question_not_enriched_query(self, mock_rag, mock_matching):
        # The previous answer mentions "freelance" and "remote": routing on it used to trigger job matching
        mock_rag.return_value = {"context": "RAG context", "sources": []}
        question = "Quelles sont les technologies utilisées ?"
        enriched = (
            "Quelle est sa mission actuelle ? Narymane est consultante freelance depuis juin 2026, "
            "responsable du logiciel embarqué d'un produit multimodal, en full remote, pour une start-up. " + question
        )
        result = resolve_query(question, enriched)
        mock_matching.assert_not_called()
        mock_rag.assert_called_once_with(enriched)
        assert "RAG context" in result["context"]

    @patch("app.services.agent.get_github_context")
    @patch("app.services.agent.retrieve_context")
    def test_rag_only(self, mock_rag, mock_gh):
        mock_rag.return_value = {"context": "RAG context", "sources": ["cv/profile.md"]}
        result = resolve_query("quelle est son expérience ?")
        assert "RAG context" in result["context"]
        assert "cv/profile.md" in result["sources"]
        mock_gh.assert_not_called()

    @patch("app.services.agent.get_github_context")
    @patch("app.services.agent.retrieve_context")
    def test_github_and_rag(self, mock_rag, mock_gh):
        mock_rag.return_value = {"context": "RAG context", "sources": ["projects/asknarymane.md"]}
        mock_gh.return_value = {"context": "GitHub repos list", "sources": ["github:chabanenary/asknarymane"]}
        result = resolve_query("montre-moi ses repos GitHub")
        assert "RAG context" in result["context"]
        assert "GitHub repos list" in result["context"]
        assert "github:chabanenary/asknarymane" in result["sources"]
        mock_gh.assert_called_once()

    @patch("app.services.agent.get_github_context")
    @patch("app.services.agent.retrieve_context")
    def test_empty_results(self, mock_rag, mock_gh):
        mock_rag.return_value = {"context": "", "sources": []}
        result = resolve_query("something random")
        assert result["context"] == ""
        assert result["sources"] == []

    @patch("app.services.agent.get_contact_context")
    @patch("app.services.agent.retrieve_context")
    def test_contact_query(self, mock_rag, mock_contact):
        mock_contact.return_value = {"context": "Contact info", "sources": ["contact:email"]}
        result = resolve_query("comment contacter narymane ?")
        assert "Contact info" in result["context"]
        assert "contact:email" in result["sources"]
        mock_rag.assert_not_called()


# --- Contact detection ---


class TestIsContactQuery:
    def test_contact_fr(self):
        assert is_contact_query("comment contacter narymane ?") is True

    def test_contact_en(self):
        assert is_contact_query("how can I reach narymane?") is True

    def test_email_fr(self):
        assert is_contact_query("je voudrais lui envoyer un email") is True

    def test_hire(self):
        assert is_contact_query("I want to hire her") is True

    def test_linkedin(self):
        assert is_contact_query("quel est son linkedin ?") is True

    def test_not_contact(self):
        assert is_contact_query("quelle est son expérience ?") is False

    def test_describe_is_not_contact(self):
        # "décrire" contains "écrire", a contact keyword
        assert is_contact_query("peux-tu décrire son parcours ?") is False


# --- Contact context ---


class TestContactContext:
    def test_has_email(self):
        result = get_contact_context()
        assert "chabanenarymane@gmail.com" in result["context"]

    def test_has_linkedin(self):
        result = get_contact_context()
        assert "linkedin" in result["context"].lower()

    def test_has_mailto(self):
        result = get_contact_context()
        assert "mailto:" in result["context"]

    def test_sources(self):
        result = get_contact_context()
        assert "contact:email" in result["sources"]
        assert "contact:linkedin" in result["sources"]


# --- Job matching detection ---


class TestIsJobMatchingQuery:
    def test_short_question_not_matching(self):
        assert is_job_matching_query("est-ce qu'elle correspond ?") is False

    def test_job_description_fr(self):
        jd = """Nous recherchons un ingénieur systèmes embarqués Linux pour un poste en CDI.
        Missions : développement de drivers, intégration BSP, gestion de projet.
        Compétences requises : C, Linux, Yocto, Git.
        Expérience souhaitée : 5 ans minimum. Télétravail possible."""
        assert is_job_matching_query(jd) is True

    def test_job_description_en(self):
        jd = """We are looking for a Senior Embedded Linux Engineer. Full-time position.
        Requirements: 5+ years experience, C programming, Linux kernel, device drivers.
        Nice to have: Python, Docker, CI/CD.
        Responsibilities: BSP development, board bring-up, code review."""
        assert is_job_matching_query(jd) is True

    def test_normal_question(self):
        assert is_job_matching_query("quelle est son expérience en embarqué ?") is False

    def test_few_keywords_short(self):
        assert is_job_matching_query("poste CDI") is False

    def test_ad_without_usual_keywords(self):
        jd = """Nous recrutons ! Au sein de notre équipe R&D, vous concevrez des pipelines de vision.
        Vous maîtrisez Python et C++, vous connaissez TensorRT."""
        assert is_job_matching_query(jd) is True

    def test_short_ads(self):
        assert is_job_matching_query("Ingénieur Vision embarquée H/F — Toulon. C++, Python, TensorRT, Jetson.") is True
        assert is_job_matching_query("We are looking for a full-time ML engineer with Python, PyTorch and Docker. Remote OK.") is True

    def test_question_with_job_words_is_not_an_ad(self):
        # "fit", "remote" and "role" used to count as three job keywords
        assert is_job_matching_query("Would she be a good fit for a remote role?") is False
        assert is_job_matching_query("Explain her role and responsibilities at OneAccess, with Linux, Python and Docker") is False

    def test_question_pointing_to_an_ad_is_matching(self):
        assert is_job_matching_query("Does she match this job: ML Engineer, contract, LLM, RAG, Python, AWS") is True

    def test_phrase_is_counted_once(self):
        # "fiche de poste" must not also count as the keyword "poste"
        assert is_job_matching_query("Je vais t'envoyer une fiche de poste") is False


class TestExtractJobTerms:
    def test_mixed_case_and_symbol_terms(self):
        terms = extract_job_terms("Pipelines GStreamer, culture MLOps, Python et C++, déploiement Kubernetes")
        for expected in ("GStreamer", "MLOps", "Python", "C++", "Kubernetes"):
            assert expected in terms

    def test_order_of_appearance_without_duplicates(self):
        terms = extract_job_terms("CUDA puis Docker, encore docker et CUDA, en CDI")
        assert terms == ["CUDA", "Docker"]


# --- Job matching in agent ---


class TestResolveJobMatching:
    @patch("app.services.matching.get_sections", return_value=[])
    @patch("app.services.matching.retrieve_context")
    def test_matching_returns_structured_context(self, mock_rag, mock_sections):
        mock_rag.return_value = {"context": "Narymane has 13 years experience", "sources": ["experience/ekinops_oneaccess.md"]}
        jd = """Nous recherchons un ingénieur Linux embarqué en CDI.
        Compétences requises : C, Linux, Yocto, drivers.
        Missions : développement firmware, intégration BSP.
        Expérience souhaitée : 5 ans. Télétravail hybride."""
        result = resolve_query(jd)
        assert "Job Matching" in result["context"]
        assert "JOB DESCRIPTION TO ANALYZE" in result["context"]
        assert "NARYMANE'S PROFILE" in result["context"]

    @patch("app.services.matching.get_sections", return_value=[])
    @patch("app.services.matching.retrieve_context")
    def test_matching_dedupes_chunks_in_job_language(self, mock_rag, mock_sections):
        mock_rag.return_value = {
            "context": "[cv] Profil > Langages\n- C, Python\n\n[experience] OneAccess\n- 13 ans",
            "sources": ["cv/profile.md"],
        }
        jd = """Nous recherchons un ingénieur Linux embarqué en CDI.
        Compétences requises : C, Linux, Yocto, drivers.
        Missions : développement firmware, intégration BSP."""
        result = get_matching_context(jd)
        profile = result["context"].split("NARYMANE'S PROFILE:")[1].split("JOB DESCRIPTION TO ANALYZE")[0]
        assert profile.count("[cv] Profil > Langages") == 1
        assert all(call.kwargs["lang"] == "fr" for call in mock_rag.call_args_list)

    @patch("app.services.matching.get_sections", return_value=[])
    @patch("app.services.matching.retrieve_context")
    def test_matching_profile_is_capped(self, mock_rag, mock_sections):
        mock_rag.side_effect = lambda q, lang=None: {"context": f"[cv] {q}\n" + "x" * 3000, "sources": []}
        jd = """We are looking for an Edge AI engineer. Requirements: Python, CUDA, TensorRT, Docker.
        Responsibilities: deploy YOLO models on Jetson. Nice to have: Kubernetes."""
        result = get_matching_context(jd)
        profile = result["context"].split("NARYMANE'S PROFILE:")[1].split("JOB DESCRIPTION TO ANALYZE")[0]
        chunks = [c for c in profile.split("\n\n") if c.startswith("[cv]")]
        assert sum(len(c) for c in chunks) <= MAX_PROFILE_CHARS

    @patch("app.services.matching.get_sections")
    @patch("app.services.matching.retrieve_context")
    def test_location_and_availability_always_come_first(self, mock_rag, mock_sections):
        status = "[cv] Profil > Statut et mode de travail\n- Full remote depuis Sanary-sur-Mer"
        mock_sections.return_value = [{"text": status, "source": "cv/profile.md"}]
        # The RAG may return the same section: it must not appear twice
        mock_rag.return_value = {"context": status + "\n\n[cv] Profil > Langages\n- Python", "sources": ["cv/profile.md"]}
        jd = """Nous recherchons un ingénieur Edge AI en CDI, sur site à Paris.
        Compétences requises : Python, CUDA, TensorRT."""
        result = get_matching_context(jd)
        mock_sections.assert_called_once_with(ALWAYS_INCLUDED_SECTIONS["fr"], "fr")
        profile = result["context"].split("NARYMANE'S PROFILE:")[1].split("JOB DESCRIPTION TO ANALYZE")[0]
        assert profile.strip().startswith(status)
        assert profile.count("Statut et mode de travail") == 1


    @patch("app.services.matching.get_sections")
    @patch("app.services.matching.retrieve_context")
    def test_always_included_sections_do_not_push_out_search_results(self, mock_rag, mock_sections):
        mock_rag.side_effect = lambda q, lang=None: {"context": f"[cv] {q}\n" + "x" * 3000, "sources": []}
        jd = """We are looking for an Edge AI engineer. Requirements: Python, CUDA, TensorRT, Docker.
        Responsibilities: deploy YOLO models on Jetson. Nice to have: Kubernetes."""

        def searched_chunks():
            profile = get_matching_context(jd)["context"].split("NARYMANE'S PROFILE:")[1]
            return [c for c in profile.split("\n\n") if c.startswith("[cv] ")]

        mock_sections.return_value = []
        without_fixed = searched_chunks()
        mock_sections.return_value = [{"text": "[cv] Profile > Status and Work Arrangement\n" + "y" * 1000, "source": "cv/profile.md"}]
        with_fixed = searched_chunks()
        assert with_fixed[1:] == without_fixed

class TestAlwaysIncludedSections:
    def test_sections_exist_in_both_languages(self):
        from pathlib import Path

        from app.scripts.ingest import chunk_by_sections, read_markdown_files

        root = Path(__file__).resolve().parents[2]
        for lang, folder in (("fr", "documents_fr"), ("en", "documents")):
            docs = {d["source"]: d for d in read_markdown_files(str(root / folder))}
            for source, title in ALWAYS_INCLUDED_SECTIONS[lang]:
                doc = docs[source]
                sections = [c["metadata"]["section"] for c in chunk_by_sections(doc["content"], source, doc["category"])]
                assert title in sections, f"{lang}: section '{title}' not found in {source}"
