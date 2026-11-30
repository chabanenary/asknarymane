"""Ingest markdown documents into ChromaDB."""

import re
from pathlib import Path

import chromadb

from app.config import settings
from app.services.embeddings import get_embedding_function
from app.services.rag import get_chroma_client

COLLECTION_NAME = "narymane_profile"

# French files whose English version has a different name; every other file has the same path in both languages
FR_TO_EN_SOURCE = {
    "experience/ia_embarquee_multimodale.md": "experience/embedded_multimodal_ai.md",
    "experience/reconversion_projets_ia.md": "experience/career_break_ai_projects.md",
}


def doc_key(source: str) -> str:
    """Identify a document across languages, so FR and EN versions of a section can be deduplicated."""
    return FR_TO_EN_SOURCE.get(source, source)


def read_markdown_files(base_dir: str) -> list[dict]:
    """Read all markdown files and return docs with metadata."""
    docs = []
    base = Path(base_dir)
    for md_file in sorted(base.rglob("*.md")):
        content = md_file.read_text(encoding="utf-8")
        category = md_file.parent.name if md_file.parent != base else "general"
        docs.append(
            {
                "content": content,
                "source": str(md_file.relative_to(base)),
                "category": category,
            }
        )
    return docs


def chunk_by_sections(text: str, source: str, category: str) -> list[dict]:
    """Split markdown by H1/H2 sections, keeping headers as context."""
    chunks = []
    # Extract document title (first H1)
    doc_title = ""
    title_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    if title_match:
        doc_title = title_match.group(1).strip()

    # Split on H2 (##) headers
    sections = re.split(r"(?=^##\s)", text, flags=re.MULTILINE)

    for section in sections:
        section = section.strip()
        if not section:
            continue

        # Extract section header if present
        section_header = ""
        header_match = re.match(r"^##\s+(.+)$", section, re.MULTILINE)
        if header_match:
            section_header = header_match.group(1).strip()

        # Build a context-enriched chunk
        prefix = f"[{category}] {doc_title}"
        if section_header:
            prefix += f" > {section_header}"

        chunk_text = f"{prefix}\n\n{section}"

        chunks.append(
            {
                "text": chunk_text,
                "metadata": {
                    "source": source,
                    "category": category,
                    "doc_title": doc_title,
                    "section": section_header or doc_title,
                },
            }
        )

    return chunks


def ingest():
    """Main ingestion pipeline."""
    client = get_chroma_client()

    # Reset collection if it exists
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass

    ef = get_embedding_function()
    kwargs = {"name": COLLECTION_NAME}
    if ef is not None:
        kwargs["embedding_function"] = ef
    collection = client.create_collection(**kwargs)

    # Ingest both English and French documents
    sources = [
        (settings.documents_dir, "en"),
        (settings.documents_fr_dir, "fr"),
    ]

    all_chunks = []
    all_metadatas = []
    all_ids = []

    for docs_dir, lang in sources:
        docs = read_markdown_files(docs_dir)
        print(f"Found {len(docs)} documents ({lang})")
        for doc in docs:
            sections = chunk_by_sections(doc["content"], doc["source"], doc["category"])
            for i, section in enumerate(sections):
                all_chunks.append(section["text"])
                meta = section["metadata"]
                meta["lang"] = lang
                # FR and EN files have the same sections in the same order: (doc_key, section_index) pairs them
                meta["doc_key"] = doc_key(doc["source"])
                meta["section_index"] = i
                all_metadatas.append(meta)
                all_ids.append(f"{lang}_{doc['source']}_{i}")

    print(f"Ingesting {len(all_chunks)} chunks into ChromaDB...")

    batch_size = 50
    for i in range(0, len(all_chunks), batch_size):
        end = min(i + batch_size, len(all_chunks))
        collection.add(
            documents=all_chunks[i:end],
            metadatas=all_metadatas[i:end],
            ids=all_ids[i:end],
        )

    print(f"Done! {collection.count()} chunks stored in collection '{COLLECTION_NAME}'")


if __name__ == "__main__":
    ingest()
