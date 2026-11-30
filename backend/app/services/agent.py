"""Deterministic keyword router — picks the modules to query for a question (no LLM involved)."""

from app.services.rag import contains_keyword, retrieve_context
from app.services.github import get_github_context
from app.services.contact import get_contact_context
from app.services.matching import is_job_matching_query, get_matching_context

CV_KEYWORDS = [
    # French
    "cv", "curriculum", "télécharger le cv", "voir le cv", "son cv",
    "envoyer le cv", "pdf",
    # English
    "resume", "download cv", "get her cv", "curriculum vitae",
    "download resume", "her cv", "send cv",
]

GITHUB_KEYWORDS = [
    # French
    "github", "repo", "dépôt", "code source", "derniers projets",
    "commits", "contributions", "readme", "repositories",
    # English
    "repository", "source code", "latest projects", "codebase",
    "open source",
]

CONTACT_KEYWORDS = [
    # French
    "contacter", "contact", "joindre", "écrire", "email", "mail",
    "envoyer un message", "recruter", "candidature", "postuler",
    "coordonnées", "linkedin",
    # English
    "contact", "reach", "email", "hire", "write to", "get in touch",
    "send a message", "apply", "coordinates",
]


def is_cv_query(query: str) -> bool:
    """Detect if the user is asking for a downloadable CV."""
    query_lower = query.lower()
    return any(contains_keyword(query_lower, kw) for kw in CV_KEYWORDS)


def is_github_query(query: str) -> bool:
    """Detect if the query is about GitHub."""
    query_lower = query.lower()
    return any(contains_keyword(query_lower, kw) for kw in GITHUB_KEYWORDS)


def is_contact_query(query: str) -> bool:
    """Detect if the query is about contacting Narymane."""
    query_lower = query.lower()
    return any(contains_keyword(query_lower, kw) for kw in CONTACT_KEYWORDS)


def resolve_query(query: str, search_query: str | None = None) -> dict:
    """Route the query to the appropriate data source(s).

    query: the user's last message — every routing decision is made on it alone.
    search_query: the same message enriched with previous turns, used only for the RAG search.
        Routing on it would let words from earlier answers ("freelance", "remote"…) trigger job matching.

    Returns:
        {"context": str, "sources": list[str]}
    """
    contexts = []
    sources = []

    use_cv = is_cv_query(query)
    use_github = is_github_query(query)
    use_contact = is_contact_query(query)
    use_matching = is_job_matching_query(query)

    # Job matching takes priority — it builds its own full context
    if use_matching:
        match_result = get_matching_context(query)
        return match_result

    # Always query RAG for profile context (unless pure contact query)
    if not use_contact or use_github:
        rag_result = retrieve_context(search_query or query)
        if rag_result["context"]:
            contexts.append(rag_result["context"])
            sources.extend(rag_result["sources"])

    # Add GitHub data if relevant
    if use_github:
        gh_result = get_github_context()
        if gh_result["context"]:
            contexts.append(gh_result["context"])
            sources.extend(gh_result["sources"])

    # Add contact info if relevant
    if use_contact:
        contact_result = get_contact_context()
        contexts.append(contact_result["context"])
        sources.extend(contact_result["sources"])

    return {
        "context": "\n\n---\n\n".join(contexts),
        "sources": sources,
        "cv_requested": use_cv,
    }
