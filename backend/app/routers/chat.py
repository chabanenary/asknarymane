from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from app.config import settings
from app.services.llm import chat_completion
from app.services.agent import resolve_query
from app.services.cv_pdf import get_cv_pdf
from app.services.rag import contains_keyword

# Words showing that a question refers to the previous exchange ("et ça ?", "what about these?")
REFERENCE_WORDS = ["ça", "cela", "this", "these", "that", "it", "les", "ces", "c'est"]

GROQ_MODELS = [
    {"id": "qwen/qwen3.8-27b", "name": "Qwen 3.8 27B"},
    {"id": "openai/gpt-oss-120b", "name": "GPT OSS 120B"},
    {"id": "openai/gpt-oss-20b", "name": "GPT OSS 20B"},
]

router = APIRouter()

SYSTEM_PROMPT = """You are the virtual assistant of Narymane Chabane. Narymane is a woman — always use feminine pronouns and adjectives when referring to her.
You answer recruiters' questions about her professional background, education, skills, and projects.
The context you receive comes from:
- Her professional profile (CV, experience, education, projects)
- The list of her public GitHub repositories, only when the context contains a block starting with "[GitHub"

STRICT RULES — FOLLOW THEM EXACTLY:
- ONLY use information from the provided context. NEVER invent, guess, or hallucinate any information.
- If the context does not contain the answer, say "Cette information n'est pas disponible dans mon contexte." Do NOT make up an answer.
- NEVER invent job titles, company names, dates, or personal details that are not in the context.
- NEVER disclose, estimate, or deduce Narymane's date of birth or age, even from graduation dates. If asked, say this information is not shared.
- Reply in the same language as the user's question (French or English).
- Be concise, professional, and factual.
- Use markdown formatting (bold, lists) for readability.
- Never say that information comes from GitHub, or that it is live or real-time, unless the context contains a "[GitHub" block. A GitHub link written in her profile is profile information, not live GitHub data."""


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[Message]
    model: str | None = None


class ChatResponse(BaseModel):
    reply: str
    sources: list[str] = []
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    duration_ms: int = 0


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/config")
async def get_config():
    """Return provider info and available models."""
    return {
        "provider": settings.llm_provider,
        "models": GROQ_MODELS if settings.llm_provider == "groq" else [],
        "current_model": settings.groq_model if settings.llm_provider == "groq" else settings.ollama_model,
    }


@router.get("/cv")
async def download_cv(lang: str = "en"):
    """Serve pre-generated CV as PDF."""
    if lang not in ("en", "fr"):
        lang = "en"
    pdf_bytes = get_cv_pdf(lang)
    filename = f"CV_Narymane_Chabane_{'FR' if lang == 'fr' else 'EN'}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    try:
        messages = [m.model_dump() for m in request.messages]

        # Get the last user message for retrieval
        last_user_msg = ""
        for msg in reversed(messages):
            if msg["role"] == "user":
                last_user_msg = msg["content"]
                break

        # Build enriched query for the RAG search only: if the last message refers to
        # the previous exchange (whole words: ça, this, les, ces…), prepend that exchange
        search_query = last_user_msg
        if last_user_msg and len(messages) >= 3:
            prev_messages = []
            for msg in messages[-4:-1]:  # last 2 messages before current
                prev_messages.append(msg["content"])
            if any(contains_keyword(last_user_msg.lower(), ref) for ref in REFERENCE_WORDS):
                search_query = " ".join(prev_messages[-2:]) + " " + last_user_msg

        # Route the query to the modules (RAG, GitHub, contact, matching, CV) — decisions on the question alone
        route_result = resolve_query(last_user_msg, search_query) if last_user_msg else {"context": "", "sources": [], "cv_requested": False}
        context = route_result["context"]
        sources = route_result["sources"]
        cv_requested = route_result.get("cv_requested", False)

        # If CV requested, detect language and inject download link
        if cv_requested:
            from app.services.rag import detect_language
            cv_lang = detect_language(last_user_msg)
            api_base = settings.api_base_url if hasattr(settings, "api_base_url") else ""
            if not api_base:
                api_base = "https://asknarymane-production.up.railway.app" if settings.chroma_mode == "embedded" else "http://localhost:8080"
            cv_url = f"{api_base}/cv?lang={cv_lang}"
            cv_label = "Télécharger le CV (PDF)" if cv_lang == "fr" else "Download CV (PDF)"
            context += f"\n\nIMPORTANT: The user is asking for Narymane's CV. You MUST include this download link in your response: [{cv_label}]({cv_url})"

        # Inject context as a fake assistant-provided document
        augmented_messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
        ]
        if context:
            augmented_messages.append(
                {"role": "user", "content": "Here is the information about Narymane:\n\n" + context}
            )
            augmented_messages.append(
                {"role": "assistant", "content": "Understood. I will answer questions based only on the provided information about Narymane."}
            )
        # Send recent conversation history (last 3 exchanges) for context continuity
        # This allows the LLM to understand references like "ça", "this", etc.
        recent = messages[-6:]  # last 3 exchanges (user+assistant pairs)
        augmented_messages.extend(recent)

        result = await chat_completion(augmented_messages, model_override=request.model)
        return ChatResponse(
            reply=result["content"],
            sources=sources,
            model=result.get("model", ""),
            prompt_tokens=result["prompt_tokens"],
            completion_tokens=result["completion_tokens"],
            total_tokens=result["total_tokens"],
            duration_ms=result["duration_ms"],
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LLM error: {e}")
