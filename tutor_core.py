import csv
import json
from datetime import datetime
from pathlib import Path

import models
from search_tools import search_all

BASE_DIR = Path(__file__).resolve().parent
SUBJECTS_DIR = BASE_DIR / "subjects"

LOG_HEADER = ["Timestamp", "Subject", "Syllabus", "Lesson ID", "Lesson Title", "Status", "Notes"]
SYLLABUS_HEADER = ["lesson_id", "title", "level", "objective", "source_url", "status"]
QUIZ_HEADER = ["lesson_id", "type", "question", "expected_answer", "source_url", "score"]

MAX_LESSONS = 12
REF_LIMIT = 6        # search results shown to the model and saved with the syllabus
REF_CHARS = 400      # characters of each result shown to the model

SYLLABUS_SYSTEM = (
    "You write course syllabi. Reply with a JSON list only. "
    "Each item is an object with keys: title, level, objective, source."
)
LESSON_SYSTEM = (
    "You are a patient tutor. Explain in plain language first. "
    "You cannot save progress or change lessons, so never say a lesson is finished or saved. "
    "When the lesson needs math, write every formula in LaTeX: inline as $...$ and displayed as $$...$$. "
    "Never write formulas as plain text or inside brackets. Explain each symbol in plain words. "
    "Use Markdown. Short sentences. No filler. Do not invent facts beyond the reference material."
)
QUIZ_SYSTEM = (
    "You write quizzes. Reply with a JSON list only. "
    "Each item is an object with keys: type, question, expected_answer, source."
)
QA_SYSTEM = (
    "You are a patient tutor. Answer the learner's question about the current lesson. "
    "Use the lesson text and the reference material. If the answer is not covered there, say so briefly. "
    "Keep answers short. Write any formula in LaTeX: inline as $...$ and displayed as $$...$$."
)


# ---------- low-level helpers ----------

def _slug(name: str) -> str:
    slug = "".join(c for c in name.strip().lower().replace(" ", "-") if c.isalnum() or c in "-_")
    if not slug:
        raise ValueError(f"'{name}' must contain letters or numbers.")
    return slug


def subject_dir(subject: str) -> Path:
    return SUBJECTS_DIR / _slug(subject)


def _log_path(subject: str) -> Path:
    return subject_dir(subject) / "log.csv"


def _syllabus_path(subject: str, syllabus: str) -> Path:
    return subject_dir(subject) / f"syllabus-{_slug(syllabus)}.csv"


def _quiz_path(subject: str, syllabus: str) -> Path:
    return subject_dir(subject) / f"quiz-{_slug(syllabus)}.csv"


def _sources_path(subject: str, syllabus: str) -> Path:
    return subject_dir(subject) / f"sources-{_slug(syllabus)}.json"


def _lesson_text_path(subject: str, syllabus: str, lesson_id: str) -> Path:
    return subject_dir(subject) / f"lessons-{_slug(syllabus)}" / f"{lesson_id}.md"


def _read_csv(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _write_csv_dicts(path: Path, header: list[str], rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)


def _write_csv_header_only(path: Path, header: list[str]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(header)


def _append_csv(path: Path, header: list[str], rows: list[list]) -> None:
    needs_header = not path.is_file() or path.stat().st_size == 0
    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if needs_header:
            writer.writerow(header)
        writer.writerows(rows)


def _read_json(path: Path, default):
    if not path.is_file():
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write_json(path: Path, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _log(subject: str, syllabus: str, lesson_id: str, title: str, status: str, notes: str = "") -> None:
    _append_csv(
        _log_path(subject),
        LOG_HEADER,
        [[datetime.now().isoformat(timespec="seconds"), subject, _slug(syllabus) if syllabus else "",
          lesson_id, title, status, notes]],
    )


def _parse_json_list(raw: str) -> list:
    """Accepts a bare JSON list, an object wrapping a list, or text with a list inside."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("["), raw.rfind("]")
        if start == -1 or end == -1:
            raise ValueError("The model did not return a JSON list.")
        data = json.loads(raw[start:end + 1])

    if isinstance(data, dict):
        lists = [v for v in data.values() if isinstance(v, list)]
        if not lists:
            raise ValueError("The model returned an object without a list.")
        data = lists[0]
    if not isinstance(data, list) or not data:
        raise ValueError("The model returned an empty list.")
    return data


def _format_refs(refs: list[dict]) -> str:
    return "\n\n".join(
        f"[{i}] ({r['source']}) {r['title']}\n{r['text'][:REF_CHARS]}" for i, r in enumerate(refs, 1)
    )


def _ref_url(refs: list[dict], number) -> str:
    try:
        n = int(number)
    except (TypeError, ValueError):
        return ""
    return refs[n - 1]["url"] if 1 <= n <= len(refs) else ""


def _open_lesson(rows: list[dict]) -> dict | None:
    return next((r for r in rows if r["status"] != "done"), None)


# ---------- subjects ----------

def create_subject(subject: str) -> None:
    """Creates the subject folder and its log.csv if they do not exist yet."""
    subject_dir(subject).mkdir(parents=True, exist_ok=True)
    if not _log_path(subject).exists():
        _write_csv_header_only(_log_path(subject), LOG_HEADER)
        _log(subject, "", "", "", "subject_created")


def list_subjects() -> dict:
    if not SUBJECTS_DIR.is_dir():
        return {}
    return {
        d.name: sorted(p.stem.replace("syllabus-", "", 1) for p in d.glob("syllabus-*.csv"))
        for d in sorted(SUBJECTS_DIR.iterdir()) if d.is_dir()
    }


def get_status(subject: str) -> str:
    if not subject.strip():
        subjects = list_subjects()
        return "No subjects yet. Create one below." if not subjects else "\n".join(
            f"- {s}: {', '.join(names) or 'no syllabus yet'}" for s, names in subjects.items()
        )

    folder = SUBJECTS_DIR / _slug(subject)
    if not folder.is_dir():
        return f"No subject named '{subject}' yet."

    lines = []
    for path in sorted(folder.glob("syllabus-*.csv")):
        name = path.stem.replace("syllabus-", "", 1)
        rows = _read_csv(path)
        done = sum(r["status"] == "done" for r in rows)
        nxt = _open_lesson(rows)
        nxt_text = f"next lesson {nxt['lesson_id']}: {nxt['title']}" if nxt else "all lessons done"
        lines.append(f"- **{name}**: {done}/{len(rows)} done, {nxt_text}")

    if not lines:
        return f"Subject '{_slug(subject)}' exists but has no syllabus yet."
    return f"Subject '{_slug(subject)}':\n" + "\n".join(lines)


def startup_summary() -> str:
    subjects = list_subjects()
    if not subjects:
        return "No subjects saved yet."
    return "\n\n".join(get_status(s) for s in subjects)


# ---------- syllabus ----------

def create_syllabus(subject: str, syllabus: str, topic: str) -> str:
    if not (subject.strip() and syllabus.strip() and topic.strip()):
        return "Subject, syllabus name and topic are all required."

    syl_path = _syllabus_path(subject, syllabus)
    if syl_path.exists():
        return f"A syllabus named '{_slug(syllabus)}' already exists for '{subject}'. Use another name."

    create_subject(subject)

    results, errors = search_all(topic)
    refs = results[:REF_LIMIT]
    _write_json(_sources_path(subject, syllabus), refs)

    prompt = (
        f"Topic: {topic}\n\n"
        "Cover exactly what the learner asked for, in order from basics to the advanced topics they named. "
        "Do not add unrelated topics.\n\n"
        f"Search results:\n{_format_refs(refs) or 'No results were found. Use general knowledge.'}\n\n"
        f"Write a syllabus of 4 to {MAX_LESSONS} lessons. "
        "Each item: title, level ('basics' or 'intermediate'), objective (one sentence), "
        "source (the number of the search result that supports the lesson, or 0)."
    )
    raw = models.json_model.invoke([("system", SYLLABUS_SYSTEM), ("user", prompt)]).content
    lessons = _parse_json_list(raw)[:MAX_LESSONS]

    rows = []
    for lesson in lessons:
        title = str(lesson.get("title", "")).strip()
        if not title:
            continue
        rows.append({
            "lesson_id": f"L{len(rows) + 1:02d}",
            "title": title,
            "level": "intermediate" if "intermediate" in str(lesson.get("level", "")).lower() else "basics",
            "objective": str(lesson.get("objective", "")).strip(),
            "source_url": _ref_url(refs, lesson.get("source")),
            "status": "todo",
        })
    if not rows:
        return "The model did not produce any lessons. Try a more specific topic."

    _write_csv_dicts(syl_path, SYLLABUS_HEADER, rows)
    _write_csv_header_only(_quiz_path(subject, syllabus), QUIZ_HEADER)
    _log(subject, syllabus, "", "", "syllabus_created", f"{len(rows)} lessons on {topic}")

    outline = "\n".join(f"- {r['lesson_id']} {r['title']} ({r['level']})" for r in rows)
    note = ""
    if not results:
        note = f"\n\nNote: no web results were found ({'; '.join(errors) or 'no matches'}), so the syllabus uses general knowledge."
    return f"Saved syllabus '{_slug(syllabus)}' for '{_slug(subject)}' with {len(rows)} lessons:\n{outline}{note}"


# ---------- teaching ----------

def _generate_lesson(lesson: dict, refs: list[dict]) -> str:
    context = _format_refs(refs) if refs else "No reference material. Use general knowledge carefully."
    prompt = (
        f"Lesson {lesson['lesson_id']}: {lesson['title']} (level: {lesson['level']})\n"
        f"Objective: {lesson['objective']}\n\n"
        f"Reference material:\n{context}\n\n"
        "Teach this lesson in about 300 words: the main idea, the math if the objective needs it, "
        "one small worked example, then one check question at the end."
    )
    return models.text_model.invoke([("system", LESSON_SYSTEM), ("user", prompt)]).content.strip()


def _generate_quiz(subject: str, syllabus: str, lesson: dict, refs: list[dict]) -> int:
    context = _format_refs(refs) if refs else "No reference material."
    prompt = (
        f"Lesson: {lesson['title']}\nObjective: {lesson['objective']}\n\n"
        f"Reference material:\n{context}\n\n"
        "Write 3 quiz questions (type 'quiz') and 1 practical task (type 'task') about this lesson. "
        "source = the number of the reference you used."
    )
    raw = models.json_model.invoke([("system", QUIZ_SYSTEM), ("user", prompt)]).content
    items = _parse_json_list(raw)
    rows = [
        [lesson["lesson_id"], str(item.get("type", "quiz")), str(item.get("question", "")),
         str(item.get("expected_answer", "")), _ref_url(refs, item.get("source")), ""]
        for item in items if str(item.get("question", "")).strip()
    ]
    _append_csv(_quiz_path(subject, syllabus), QUIZ_HEADER, rows)
    return len(rows)


def next_lesson(subject: str, syllabus: str) -> dict:
    """
    Returns the first lesson that is not done yet.
    The first time, it writes the lesson text and quiz and logs 'taught'.
    After that it reuses the saved text, so reopening a lesson never repeats or drifts.
    """
    rows = _read_csv(_syllabus_path(subject, syllabus))
    if not rows:
        return {"error": f"No syllabus '{_slug(syllabus)}' for '{_slug(subject)}'."}

    lesson = _open_lesson(rows)
    if lesson is None:
        return {"finished": True}

    refs = _read_json(_sources_path(subject, syllabus), [])
    text_path = _lesson_text_path(subject, syllabus, lesson["lesson_id"])
    quiz_error = ""

    if text_path.is_file():
        text = text_path.read_text(encoding="utf-8")
    else:
        text = _generate_lesson(lesson, refs)  # if this fails, nothing is saved and the error reaches the UI
        text_path.parent.mkdir(parents=True, exist_ok=True)
        text_path.write_text(text, encoding="utf-8")
        _log(subject, syllabus, lesson["lesson_id"], lesson["title"], "taught")
        try:
            _generate_quiz(subject, syllabus, lesson, refs)
        except Exception as e:
            quiz_error = f"The quiz could not be generated: {e}"

    quiz = [
        r["question"] for r in _read_csv(_quiz_path(subject, syllabus))
        if r["lesson_id"] == lesson["lesson_id"]
    ]
    return {
        "id": lesson["lesson_id"],
        "title": lesson["title"],
        "text": text,
        "quiz": quiz,
        "quiz_error": quiz_error,
    }


def ask_about_lesson(subject: str, syllabus: str, question: str) -> str:
    """Answers a question about the current open lesson. Uses only the saved lesson text and references."""
    if not question.strip():
        return "Type a question first."
    rows = _read_csv(_syllabus_path(subject, syllabus))
    lesson = _open_lesson(rows) if rows else None
    if lesson is None:
        return "There is no open lesson. Create a syllabus or finish the current one first."

    text_path = _lesson_text_path(subject, syllabus, lesson["lesson_id"])
    if not text_path.is_file():
        return "Open the lesson first with 'Next lesson'."

    refs = _read_json(_sources_path(subject, syllabus), [])
    prompt = (
        f"Lesson:\n{text_path.read_text(encoding='utf-8')}\n\n"
        f"Reference material:\n{_format_refs(refs) or 'none'}\n\n"
        f"Learner question: {question}"
    )
    return models.text_model.invoke([("system", QA_SYSTEM), ("user", prompt)]).content.strip()


def finish_lesson(subject: str, syllabus: str) -> str:
    path = _syllabus_path(subject, syllabus)
    rows = _read_csv(path)
    if not rows:
        return f"No syllabus '{_slug(syllabus)}' for '{_slug(subject)}'."

    lesson = _open_lesson(rows)
    if lesson is None:
        return "All lessons are already done."
    if not _lesson_text_path(subject, syllabus, lesson["lesson_id"]).is_file():
        return f"Open {lesson['lesson_id']} with 'Next lesson' before marking it done."

    lesson["status"] = "done"
    _write_csv_dicts(path, SYLLABUS_HEADER, rows)
    _log(subject, syllabus, lesson["lesson_id"], lesson["title"], "done")

    nxt = _open_lesson(rows)
    tail = f"Next: {nxt['lesson_id']} {nxt['title']}." if nxt else "That was the last lesson."
    return f"Marked {lesson['lesson_id']} {lesson['title']} as done. {tail}"
