"""
All file handling for the tutor lives here, in plain Python.
The model only writes text (lessons, quizzes, syllabus JSON). It never decides where files go.

Folder layout per subject:
    subjects/<subject>/log.csv                 one row per event (subject created, syllabus created, taught, done)
    subjects/<subject>/syllabus-<name>.csv     lessons and their status
    subjects/<subject>/quiz-<name>.csv         quiz questions and tasks
    subjects/<subject>/sources-<name>.json     search results the syllabus was built from
"""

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
TEACH_SYSTEM = (
    "You are a patient tutor. Explain in plain language first. "
    "Use formulas only when they help. Short sentences. No filler."
)
QUIZ_SYSTEM = (
    "You write quizzes. Reply with a JSON list only. "
    "Each item is an object with keys: type, question, expected_answer, source."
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


def _read_csv(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _write_csv(path: Path, header: list[str], rows: list[dict] | list[list]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        if rows and isinstance(rows[0], dict):
            writer = csv.DictWriter(f, fieldnames=header)
            writer.writeheader()
            writer.writerows(rows)
        else:
            csv.writer(f).writerow(header)
            csv.writer(f).writerows(rows)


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


# ---------- subjects ----------

def create_subject(subject: str) -> None:
    """Creates the subject folder and its log.csv if they do not exist yet."""
    subject_dir(subject).mkdir(parents=True, exist_ok=True)
    if not _log_path(subject).exists():
        _write_csv(_log_path(subject), LOG_HEADER, [])
        _log(subject, "", "", "", "subject_created")


def list_subjects() -> dict:
    if not SUBJECTS_DIR.is_dir():
        return {}
    return {
        d.name: sorted(p.stem.replace("syllabus-", "", 1) for p in d.glob("syllabus-*.csv"))
        for d in sorted(SUBJECTS_DIR.iterdir()) if d.is_dir()
    }


def get_status(subject: str) -> str:
    subject = subject.strip()
    if not subject:
        subjects = list_subjects()
        return "No subjects yet." if not subjects else json.dumps(subjects)

    folder = SUBJECTS_DIR / _slug(subject)
    if not folder.is_dir():
        return f"No subject named '{subject}' yet."

    lines = []
    for path in sorted(folder.glob("syllabus-*.csv")):
        name = path.stem.replace("syllabus-", "", 1)
        rows = _read_csv(path)
        done = sum(r["status"] == "done" for r in rows)
        nxt = next((r for r in rows if r["status"] != "done"), None)
        nxt_text = f"next lesson {nxt['lesson_id']}: {nxt['title']}" if nxt else "all lessons done"
        lines.append(f"- {name}: {done}/{len(rows)} done, {nxt_text}")

    if not lines:
        return f"Subject '{subject}' exists but has no syllabus yet."
    return f"Subject '{subject}':\n" + "\n".join(lines)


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
        f"Search results:\n{_format_refs(refs) or 'No results were found. Use general knowledge.'}\n\n"
        f"Write a syllabus of 6 to {MAX_LESSONS} lessons, ordered from basics to intermediate. "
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
        return "The model did not produce any lessons. Try again with a more specific topic."

    _write_csv(syl_path, SYLLABUS_HEADER, rows)
    _write_csv(_quiz_path(subject, syllabus), QUIZ_HEADER, [])
    _log(subject, syllabus, "", "", "syllabus_created", f"{len(rows)} lessons on {topic}")

    outline = "\n".join(f"{r['lesson_id']} {r['title']} ({r['level']})" for r in rows)
    note = "" if results else f"\nNote: no web results were found ({'; '.join(errors) or 'no matches'}), so the syllabus uses general knowledge."
    return f"Saved syllabus '{_slug(syllabus)}' for '{subject}' with {len(rows)} lessons:\n{outline}{note}"


# ---------- teaching ----------

def teach_next_lesson(subject: str, syllabus: str) -> str:
    rows = _read_csv(_syllabus_path(subject, syllabus))
    if not rows:
        return f"No syllabus '{_slug(syllabus)}' for '{subject}'."

    lesson = next((r for r in rows if r["status"] != "done"), None)
    if lesson is None:
        return "All lessons in this syllabus are done."

    refs = _read_json(_sources_path(subject, syllabus), [])
    context = _format_refs(refs) if refs else "No reference material. Use general knowledge carefully."

    teach_prompt = (
        f"Lesson {lesson['lesson_id']}: {lesson['title']} (level: {lesson['level']})\n"
        f"Objective: {lesson['objective']}\n\n"
        f"Reference material:\n{context}\n\n"
        "Teach this lesson in about 250 words: the main idea in plain language, one small example, "
        "then one check question at the end."
    )
    text = models.text_model.invoke([("system", TEACH_SYSTEM), ("user", teach_prompt)]).content.strip()

    quiz_saved = 0
    quiz_note = ""
    try:
        quiz_prompt = (
            f"Lesson: {lesson['title']}\nObjective: {lesson['objective']}\n\n"
            f"Reference material:\n{context}\n\n"
            "Write 3 quiz questions (type 'quiz') and 1 practical task (type 'task') about this lesson. "
            "Use only the reference material. source = the number of the reference you used."
        )
        raw = models.json_model.invoke([("system", QUIZ_SYSTEM), ("user", quiz_prompt)]).content
        items = _parse_json_list(raw)
        quiz_rows = [
            [lesson["lesson_id"], str(item.get("type", "quiz")), str(item.get("question", "")),
             str(item.get("expected_answer", "")), _ref_url(refs, item.get("source")), ""]
            for item in items if str(item.get("question", "")).strip()
        ]
        _append_csv(_quiz_path(subject, syllabus), QUIZ_HEADER, quiz_rows)
        quiz_saved = len(quiz_rows)
    except Exception as e:
        quiz_note = f"\n\n(Quiz could not be saved: {e})"

    _log(subject, syllabus, lesson["lesson_id"], lesson["title"], "taught")
    return f"{lesson['lesson_id']} {lesson['title']}\n\n{text}\n\n(Quiz items saved: {quiz_saved}){quiz_note}"


def mark_lesson_done(subject: str, syllabus: str) -> str:
    path = _syllabus_path(subject, syllabus)
    rows = _read_csv(path)
    if not rows:
        return f"No syllabus '{_slug(syllabus)}' for '{subject}'."

    lesson = next((r for r in rows if r["status"] != "done"), None)
    if lesson is None:
        return "All lessons are already done."

    taught = any(
        r["Lesson ID"] == lesson["lesson_id"] and r["Status"] == "taught"
        and r["Syllabus"] == _slug(syllabus)
        for r in _read_csv(_log_path(subject))
    )
    if not taught:
        return f"{lesson['lesson_id']} has not been taught yet. Teach it first."

    lesson["status"] = "done"
    _write_csv(path, SYLLABUS_HEADER, rows)
    _log(subject, syllabus, lesson["lesson_id"], lesson["title"], "done")

    nxt = next((r for r in rows if r["status"] != "done"), None)
    tail = f"Next: {nxt['lesson_id']} {nxt['title']}." if nxt else "That was the last lesson."
    return f"Marked {lesson['lesson_id']} {lesson['title']} as done. {tail}"