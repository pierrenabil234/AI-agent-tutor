from langchain_core.tools import tool

import tutor_core as core


@tool
def get_status(subject: str) -> str:
    """
    Shows the saved progress for a subject. Pass an empty string to list all subjects.

    Args:
        subject (str): Subject name, or "" to list all subjects
    """
    try:
        return core.get_status(subject)
    except Exception as e:
        return f"Error: {e}"


@tool
def create_syllabus(subject: str, syllabus: str, topic: str) -> str:
    """
    Creates a new subject and syllabus for a topic the learner wants to learn.
    Searches the web and writes the lesson plan. Use it only after the learner gives a topic.

    Args:
        subject (str): Subject name, e.g. "Linear Algebra"
        syllabus (str): Syllabus name, e.g. "basics"
        topic (str): What the learner wants to learn
    """
    try:
        return core.create_syllabus(subject, syllabus, topic)
    except Exception as e:
        return f"Error: {e}"


@tool
def teach_next_lesson(subject: str, syllabus: str) -> str:
    """
    Teaches the next lesson that is not done yet, and saves a quiz for it.
    Show the lesson text to the learner as it is.

    Args:
        subject (str): Subject name
        syllabus (str): Syllabus name
    """
    try:
        return core.teach_next_lesson(subject, syllabus)
    except Exception as e:
        return f"Error: {e}"


@tool
def mark_lesson_done(subject: str, syllabus: str) -> str:
    """
    Marks the lesson that was just taught as done.
    Call this only after the learner says they understood the lesson.

    Args:
        subject (str): Subject name
        syllabus (str): Syllabus name
    """
    try:
        return core.mark_lesson_done(subject, syllabus)
    except Exception as e:
        return f"Error: {e}"


ALL_TOOLS = [get_status, create_syllabus, teach_next_lesson, mark_lesson_done]