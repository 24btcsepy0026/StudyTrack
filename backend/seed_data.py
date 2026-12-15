import json
from sqlalchemy.orm import Session

from models import Student, Course, Note

SEED_STUDENTS = [
    {"name": "Aditi Rao", "email": "aditi.rao@example.com", "age": 22},
    {"name": "Rohan Mehta", "email": "rohan.mehta@example.com", "age": 19},
    {"name": "Kavya Nair", "email": "kavya.nair@example.com", "age": 25},
    {"name": "Farhan Sheikh", "email": "farhan.sheikh@example.com", "age": 18},
    {"name": "Priya Iyer", "email": "priya.iyer@example.com", "age": 21},
    {"name": "Devansh Gupta", "email": "devansh.gupta@example.com", "age": 23},
    {"name": "Meera Joshi", "email": "meera.joshi@example.com", "age": 20},
    {"name": "Sameer Khan", "email": "sameer.khan@example.com", "age": 24},
]

SEED_COURSES = [
    {"course_name": "Data Structures & Algorithms", "credits": 4, "student_id": 1},
    {"course_name": "FastAPI & Modern Web APIs", "credits": 3, "student_id": 1},
    {"course_name": "Relational Databases & SQL", "credits": 4, "student_id": 2},
    {"course_name": "Frontend Engineering with JS", "credits": 3, "student_id": 3},
    {"course_name": "Applied Machine Learning", "credits": 5, "student_id": 3},
    {"course_name": "Cloud Computing & DevOps", "credits": 3, "student_id": 4},
    {"course_name": "System Design Principles", "credits": 4, "student_id": 5},
    {"course_name": "Artificial Intelligence Basics", "credits": 4, "student_id": 6},
]


SEED_NOTES = [
    {
        "topic": "Binary Search Algorithm",
        "raw_text": "Binary search requires a sorted array and repeatedly halves the search range using a midpoint comparison.",
        "key_points": [
            "Requires a sorted array.",
            "Repeatedly halves the search range using midpoint comparison.",
        ],
        "difficulty": "easy",
    },
    {
        "topic": "Insertion Sort Basics",
        "raw_text": "Insertion sort builds a sorted list one element at a time by shifting larger elements to the right.",
        "key_points": [
            "Builds a sorted list one element at a time.",
            "Shifts larger elements to the right in place.",
        ],
        "difficulty": "easy",
    },
    {
        "topic": "FastAPI & Pydantic",
        "raw_text": "FastAPI uses Pydantic models to validate request bodies and automatically generates Swagger documentation.",
        "key_points": [
            "Uses Pydantic models for request validation.",
            "Automatically generates Swagger OpenAPI docs.",
        ],
        "difficulty": "easy",
    },
    {
        "topic": "SQL Joins Overview",
        "raw_text": "SQL joins combine rows from two tables using a matching column, such as inner join, left join, and full join.",
        "key_points": [
            "Combines rows from two tables via matching columns.",
            "Includes inner join, left join, and full join.",
        ],
        "difficulty": "easy",
    },
    {
        "topic": "Prompt Engineering",
        "raw_text": "Prompt engineering structures a task, context, constraints, and desired output format to guide an LLM's response.",
        "key_points": [
            "Structures task, context, constraints, and output format.",
            "Guides LLM responses toward predictable outputs.",
        ],
        "difficulty": "easy",
    },
]


def seed_if_empty(db: Session):
    if db.query(Student).count() == 0:
        for student_data in SEED_STUDENTS:
            db.add(Student(**student_data))
        db.commit()

    if db.query(Course).count() == 0:
        for course_data in SEED_COURSES:
            db.add(Course(**course_data))
        db.commit()

    if db.query(Note).count() == 0:
        for note_data in SEED_NOTES:
            db.add(
                Note(
                    topic=note_data["topic"],
                    raw_text=note_data["raw_text"],
                    key_points=json.dumps(note_data["key_points"]),
                    difficulty=note_data["difficulty"],
                )
            )
        db.commit()
