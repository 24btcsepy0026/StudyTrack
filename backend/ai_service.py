import math
import re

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


import os
import json
from dotenv import load_dotenv

load_dotenv()

def summarize_notes(raw_text: str) -> dict:
    """Summarize study notes into a fixed-shape JSON object."""
    if not raw_text or not raw_text.strip():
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
            return json.loads(response.choices[0].message.content)
        except Exception:
            # Fallback to mock if API call or JSON parsing fails
            pass

    # Fallback to mock behavior
    return {
        "topic": _derive_topic(raw_text),
        "key_points": _extract_key_points(raw_text),
        "difficulty": _derive_difficulty(raw_text),
    }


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


def generate_quiz(raw_text: str) -> dict:
    """Generate up to 3 multiple-choice quiz questions from study notes."""
    if not raw_text or not raw_text.strip():
        return {
            "topic": "untitled",
            "questions": [],
        }

    ai_mode = os.environ.get("AI_MODE", "mock").lower()
    if ai_mode == "real":
        try:
            import groq

            client = groq.Groq(api_key=os.environ.get("GROQ_API_KEY"))
            prompt = f"""You are an expert study assistant. Create 3 multiple-choice quiz questions from the study notes below.
Constraints:
1. Respond ONLY with a valid JSON object (no markdown, no extra text).
2. Keys: "topic" (string) and "questions" (list of 3 objects with "question", "options" [4 strings], and "answer" [exact matching string from options]).

Study notes:
{raw_text}
"""
            response = client.chat.completions.create(
                model="llama-3.1-8b-instant",
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
                temperature=0,
            )
            parsed = json.loads(response.choices[0].message.content)
            if "topic" in parsed and isinstance(parsed.get("questions"), list):
                return parsed
        except Exception:
            pass

    # Deterministic offline mock quiz fallback
    topic = _derive_topic(raw_text)[:60]
    key_points = _extract_key_points(raw_text)
    difficulty = _derive_difficulty(raw_text)
    first_point = key_points[0] if key_points else raw_text.strip()[:100]

    questions = [
        {
            "question": f"What is the primary focus of these notes on '{topic}'?",
            "options": [
                first_point,
                "Unrelated UI styling guidelines",
                "Hardware assembly instructions",
                "Manual spreadsheet formatting",
            ],
            "answer": first_point,
        },
        {
            "question": f"Based on note length, what is the reading difficulty of '{topic}'?",
            "options": ["easy", "medium", "hard", "expert"],
            "answer": difficulty,
        },
        {
            "question": "How many key points were extracted from these study notes?",
            "options": ["0", "1", "2", "3"],
            "answer": str(len(key_points)),
        },
    ]
    return {"topic": topic, "questions": questions}
