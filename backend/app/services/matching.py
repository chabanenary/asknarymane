"""Job matching service — compares Narymane's profile against a job description."""

import re

from app.services.rag import contains_keyword, detect_language, get_sections, retrieve_context

# Phrases that point to a job ad in the message ("Does she match this job: …")
JOB_REFERENCE_PHRASES = [
    "fiche de poste", "offre d'emploi", "ce poste", "cette offre", "cette annonce",
    "job description", "job offer", "job ad", "this job", "this position", "this role", "this offer",
]

# Phrases written in job ads, almost never in questions about Narymane
JOB_AD_PHRASES = [
    # French
    "profil recherché", "compétences requises", "expérience souhaitée", "nous recrutons",
    "nous recherchons", "nous cherchons", "on recrute", "notre client", "rejoignez",
    "vous rejoindrez", "tu rejoindras", "vous serez", "tu seras", "vous travaillerez",
    "tu travailleras", "vos missions", "vous maîtrisez", "vous disposez", "vous justifiez",
    "est un plus", "serait un plus", "h/f", "f/h",
    # English
    "we are looking for", "we're looking for", "looking for a", "we are hiring", "we're hiring",
    "our client", "you will", "you'll", "about the role", "must have", "must-have",
    "nice to have", "nice-to-have", "is a plus", "experience required", "m/f",
]

# Section titles of a job ad, alone on their line or followed by ":" ("Missions :", "Requirements:")
JOB_AD_HEADERS = re.compile(
    r"^[\s\-•*#]*(?:missions?|profil|compétences|responsabilités|qualifications|"
    r"type de contrat|contrat|lieu|localisation|rémunération|salaire|avantages|"
    r"requirements|responsibilities|what you'll do|location|contract|salary|benefits|"
    r"stack(?: technique)?|tech stack)\s*(?::|$)",
    re.IGNORECASE | re.MULTILINE,
)

# Salary range of a job ad: "45-55k€", "45 - 55 k€", "€70-90k"
SALARY_RANGE = re.compile(r"\d+\s*-\s*\d+\s*k\s*€|€\s*\d+\s*-\s*\d+\s*k", re.IGNORECASE)

# Words found in job ads but also in ordinary questions ("Is she open to freelance missions?")
JOB_KEYWORDS = [
    # French
    "mission", "correspond", "poste", "candidature", "recrutement", "cdi", "cdd",
    "freelance", "responsabilités", "qualifications", "rémunération", "salaire",
    "télétravail", "remote", "hybride", "sur site", "ans d'expérience",
    # English
    "requirements", "responsibilities", "match", "fit", "position", "role", "hiring",
    "full-time", "part-time", "contract", "hybrid", "on-site", "salary", "years of experience",
]

# Words showing that a message is about Narymane herself ("Explain her role at OneAccess")
ABOUT_HER_WORDS = ["she", "her", "elle", "narymane"]

# Below this length, a message ending with "?" or talking about her is a question,
# unless it points to a job ad ("Does she match this job: …")
MAX_QUESTION_LENGTH = 200

# A pasted text at least this long needs no typical phrase: two job keywords are enough
MIN_JOB_DESC_LENGTH = 300

# Sections always sent for matching, in each language: her location, work arrangement and
# availability decide many requirements (on-site, contract, start date) and must never be guessed
ALWAYS_INCLUDED_SECTIONS = {
    "fr": [("cv/profile.md", "Statut et mode de travail"), ("cv/career_aspirations.md", "Disponibilité")],
    "en": [("cv/profile.md", "Status and Work Arrangement"), ("cv/career_aspirations.md", "Availability")],
}

# Size of the passages found by the searches (about 3,000 tokens; the always-included
# sections add about 250): keeps the whole request well under the Groq free-tier limit
# of 8,000 tokens per minute
MAX_PROFILE_CHARS = 12000

# Non-technical acronyms to ignore during keyword extraction
_NOISE_TERMS = {
    "cdi", "cdd", "rtt", "mba", "pdf", "ceo", "cto", "bac", "get", "post",
    "type", "lieu", "requis", "par", "des", "les",
}


def is_job_matching_query(query: str) -> bool:
    """Detect if the message contains a job description, rather than a question about Narymane."""
    text = query.strip()
    text_lower = text.lower()
    is_short = len(text) < MAX_QUESTION_LENGTH
    if is_short and text.endswith("?"):
        return False

    references = [p for p in JOB_REFERENCE_PHRASES if contains_keyword(text_lower, p)]
    if is_short and not references and any(contains_keyword(text_lower, w) for w in ABOUT_HER_WORDS):
        return False

    phrases = references + [p for p in JOB_AD_PHRASES if contains_keyword(text_lower, p)]
    # Each phrase counts once: "fiche de poste" must not also count as the keyword "poste"
    for phrase in phrases:
        text_lower = re.sub(rf"\b{re.escape(phrase)}", " ", text_lower)
    keyword_count = sum(1 for kw in JOB_KEYWORDS if contains_keyword(text_lower, kw))
    lists_technologies = len(extract_job_terms(text)) >= 3
    ad_signals = len(phrases) + len(JOB_AD_HEADERS.findall(text)) + bool(SALARY_RANGE.search(text))

    if ad_signals >= 2:
        return True
    # One ad signal is enough in a long text; a short one also needs a job keyword or a list of technologies
    if ad_signals == 1 and (not is_short or keyword_count >= 1 or lists_technologies):
        return True
    # A short ad without typical phrases: job keywords plus a list of technologies
    if keyword_count >= 2 and lists_technologies:
        return True
    return len(text) >= MIN_JOB_DESC_LENGTH and keyword_count >= 2


def extract_job_terms(job_description: str) -> list[str]:
    """Extract technical keywords from a job description, in order of appearance."""
    found: list[tuple[int, str]] = []

    # Acronyms and uppercase terms (2+ chars): CUDA, GNSS, CNN, TCP/IP
    for m in re.finditer(r"\b[A-Z][A-Z0-9/+#.]{1,}\b", job_description):
        found.append((m.start(), m.group()))

    # Mixed-case / branded terms: TensorRT, OpenCV, PyTorch, GStreamer, MLOps
    for m in re.finditer(r"\b[A-Za-z][A-Za-z0-9]*\b", job_description):
        word = m.group()
        if any(c.isupper() for c in word[1:]) and any(c.islower() for c in word):
            found.append((m.start(), word))

    # Languages written with symbols: C++, C#
    for m in re.finditer(r"(?<!\w)C(?:\+\+|#)(?!\w)", job_description):
        found.append((m.start(), m.group()))

    # Known tech terms that may appear lowercase or as plain capitalized words
    tech_re = (
        r"\b(?:python|linux|docker|git|bash|pytorch|tensorflow|opencv|"
        r"yolo\w*|onnx|ros2?|deepstream|tensorrt|cuda|lidar|radar|"
        r"gstreamer|kubernetes|k8s|openshift|jetson|mlops|fastapi|"
        r"tflite|litert|yocto|android|java)\b"
    )
    for m in re.finditer(tech_re, job_description, re.IGNORECASE):
        found.append((m.start(), m.group()))

    # Keep the first spelling of each term, in order of appearance, without noise
    terms: list[str] = []
    seen: set[str] = set()
    for _, term in sorted(found):
        key = term.lower()
        if key in seen or key in _NOISE_TERMS or len(term) < 2:
            continue
        seen.add(key)
        terms.append(term)
    return terms


def build_job_queries(job_description: str) -> list[str]:
    """Build targeted RAG queries from job description keywords."""
    terms = extract_job_terms(job_description)
    if not terms:
        return []

    # Group terms into queries of ~5 terms each
    queries = []
    batch: list[str] = []
    for term in terms:
        batch.append(term)
        if len(batch) >= 5:
            queries.append(" ".join(batch))
            batch = []
    if batch:
        queries.append(" ".join(batch))

    return queries[:4]


def get_matching_context(job_description: str) -> dict:
    """Retrieve Narymane's full profile and format for job matching."""

    # Generic profile queries
    profile_queries = [
        "compétences techniques skills programming languages",
        "expérience professionnelle experience work",
        "formation éducation education degree",
        "projets projects réalisations",
    ]

    # Targeted queries extracted from the job description
    job_queries = build_job_queries(job_description)

    # Search only in the job description's language (FR and EN documents say the same thing)
    lang = detect_language(job_description)

    kept_chunks: list[str] = []
    all_sources = set()
    total_chars = 0

    # Location, work arrangement and availability always come first, whatever the job description says,
    # outside the search budget so they never push out a search result
    for section in get_sections(ALWAYS_INCLUDED_SECTIONS[lang], lang):
        kept_chunks.append(section["text"])
        all_sources.add(section["source"])

    # Then targeted queries, so the generic ones are the ones cut when the profile is full
    for q in job_queries + profile_queries:
        result = retrieve_context(q, lang=lang)
        added = False
        for chunk in result["context"].split("\n\n"):
            if not chunk or chunk in kept_chunks or total_chars + len(chunk) > MAX_PROFILE_CHARS:
                continue
            kept_chunks.append(chunk)
            total_chars += len(chunk)
            added = True
        if added:
            all_sources.update(result["sources"])

    profile_context = "\n\n".join(kept_chunks)

    context = f"""[Job Matching — Profile vs Job Description Analysis]

INSTRUCTIONS FOR THE LLM:
You must analyze the job description provided by the recruiter and compare it against Narymane's profile below.
Generate a structured matching report with:
1. **Score de compatibilité** — a percentage (e.g., 75%) based on how well the profile matches
2. **Points forts** — skills and experience that directly match the requirements
3. **Compétences transférables** — skills that are not exact matches but relevant
4. **Écarts identifiés** — requirements not covered by the profile
5. **Recommandation** — a brief conclusion for the recruiter

Be honest and factual. Do not inflate the match.
Her location, work arrangement and availability are in the profile: compare them with the job's location, on-site or remote policy and contract type. Never assume a location or availability that the profile does not state.

---

NARYMANE'S PROFILE:
{profile_context}

---

JOB DESCRIPTION TO ANALYZE:
{job_description}"""

    return {
        "context": context,
        "sources": list(all_sources),
    }
