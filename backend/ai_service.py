import json
import logging
import math
import os
import re
import time
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("studytrack.ai")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter('{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","message":%(message)s}')
    )
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

VOCABULARY = [
    "sort", "search", "binary", "insertion", "sql", "join",
    "fastapi", "pydantic", "prompt", "llm", "database", "validate",
]

NOTES = [
    {"id": 1, "text": "Binary search requires a sorted array and repeatedly halves the search range using a midpoint comparison."},
    {"id": 2, "text": "Insertion sort builds a sorted list one element at a time by shifting larger elements to the right."},
    {"id": 3, "text": "FastAPI uses Pydantic models to validate request bodies and automatically generates Swagger documentation."},
    {"id": 4, "text": "SQL joins combine rows from two tables using a matching column, such as inner join, left join, and full join."},
    {"id": 5, "text": "Prompt engineering structures a task, context, constraints, and desired output format to guide an LLM's response."},
]

# Difficulty thresholds: < 40 words = easy, 40-100 = medium, > 100 = hard
EASY_THRESHOLD = 40
HARD_THRESHOLD = 100


def _count_words(text: str) -> int:
    return len(text.split())


def _derive_topic(text: str) -> str:
    """Use the first line as the topic (longest word-run / title-like first line)."""
    first_line = text.strip().split("\n")[0].strip()
    if first_line:
        return first_line
    return "untitled"


def _extract_key_points(text: str) -> list[str]:
    sentences = re.split(r"[.!?]+", text)
    key_points = []
    for sentence in sentences:
        stripped = sentence.strip()
        if stripped and len(key_points) < 3:
            key_points.append(stripped)
    return key_points


def _derive_difficulty(text: str) -> str:
    word_count = _count_words(text)
    if word_count < EASY_THRESHOLD:
        return "easy"
    elif word_count <= HARD_THRESHOLD:
        return "medium"
    else:
        return "hard"


def summarize_notes(raw_text: str) -> dict:
    """Summarize study notes into a fixed-shape JSON object."""
    start = time.perf_counter()
    if not raw_text or not raw_text.strip():
        logger.info(json.dumps({"event": "summarize_empty_input", "mode": "mock"}))
        return {
            "topic": "untitled",
            "key_points": [],
            "difficulty": "easy",
        }

    ai_mode = os.environ.get("AI_MODE", "mock").lower()

    if ai_mode == "real":
        try:
            import groq
            client = groq.Groq(api_key=os.environ.get("GROQ_API_KEY"))
            prompt = f"""You are an expert study assistant. Your task is to summarize the user's raw study notes.
Context: We need to categorize study materials for a Trainee Enablement dashboard.
Constraints: 
1. Your response MUST be exactly a valid JSON object with no extra markdown or conversational text.
2. The JSON must contain exactly these three keys: "topic", "key_points", "difficulty".
Format Instructions:
- "topic": (string) A concise 2-4 word title for the notes.
- "key_points": (list of strings) Up to 3 important sentences summarizing the core concepts.
- "difficulty": (string) Choose either "easy", "medium", or "hard" based on how dense the notes are.

Notes to summarize:
{raw_text}
"""
            response = client.chat.completions.create(
                model="llama-3.1-8b-instant",
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
                temperature=0,
            )
            parsed = json.loads(response.choices[0].message.content)
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.info(json.dumps({"event": "summarize_success", "mode": "real", "model": "llama-3.1-8b-instant", "latency_ms": elapsed_ms}))
            return parsed
        except Exception as exc:
            logger.warning(json.dumps({"event": "summarize_fallback", "reason": type(exc).__name__}))

    # Fallback to mock behavior
    result = {
        "topic": _derive_topic(raw_text),
        "key_points": _extract_key_points(raw_text),
        "difficulty": _derive_difficulty(raw_text),
    }
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    logger.info(json.dumps({"event": "summarize_success", "mode": "mock", "latency_ms": elapsed_ms}))
    return result


def _tokenize(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-zA-Z0-9]+", text.lower()) if t]


def mock_embed(text: str, vocab: list[str] | None = None) -> list[float]:
    """Deterministic word-count vector over a vocabulary."""
    tokens = _tokenize(text)
    target_vocab = vocab if vocab is not None else VOCABULARY
    return [float(tokens.count(word)) for word in target_vocab]


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity from first principles."""
    dot_product = sum(a * b for a, b in zip(vec_a, vec_b))

    magnitude_a = math.sqrt(sum(a * a for a in vec_a))
    magnitude_b = math.sqrt(sum(b * b for b in vec_b))

    if magnitude_a == 0.0 or magnitude_b == 0.0:
        return 0.0

    return dot_product / (magnitude_a * magnitude_b)


def search_notes(query: str, notes: list[dict] | None = None) -> list[dict]:
    """Rank notes by cosine similarity to the query."""
    source_notes = notes if notes is not None else NOTES

    # Expand vocabulary dynamically so user-saved notes on any topic are searchable
    dynamic_vocab = list(VOCABULARY)
    seen = set(dynamic_vocab)
    for token in _tokenize(query):
        if token not in seen and len(token) > 1:
            dynamic_vocab.append(token)
            seen.add(token)
    for note in source_notes:
        for token in _tokenize(note["text"]):
            if token not in seen and len(token) > 1:
                dynamic_vocab.append(token)
                seen.add(token)

    query_vec = mock_embed(query, dynamic_vocab)
    query_is_zero = all(v == 0.0 for v in query_vec)

    results = []
    for note in source_notes:
        note_vec = mock_embed(note["text"], dynamic_vocab)
        score = cosine_similarity(query_vec, note_vec)
        results.append({
            "id": note["id"],
            "topic": note.get("topic", ""),
            "text": note["text"],
            "score": round(score, 6),
        })

    if query_is_zero:
        results.sort(key=lambda x: x["id"])
    else:
        results.sort(key=lambda x: x["score"], reverse=True)

    return results
