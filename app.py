import gradio as gr

import tutor_core as core



LATEX = [
    {"left": "$$", "right": "$$", "display": True},
    {"left": "$", "right": "$", "display": False},
]


def _clean(value) -> str:
    """Gradio passes None for empty dropdowns and textboxes on page load. Treat it as an empty string."""
    return (value or "").strip()


def _subject_choices():
    return list(core.list_subjects().keys())


def _syllabus_choices(subject) -> list:
    subject = _clean(subject)
    if not subject:
        return []
    return core.list_subjects().get(core._slug(subject), [])


def _status(subject) -> str:
    return core.get_status(_clean(subject))


def _lesson_markdown(lesson: dict) -> str:
    if "error" in lesson:
        return lesson["error"]
    if lesson.get("finished"):
        return "All lessons in this syllabus are done."
    parts = [f"## {lesson['id']} {lesson['title']}", lesson["text"]]
    if lesson["quiz"]:
        parts.append("### Quiz and tasks")
        parts += [f"{i}. {q}" for i, q in enumerate(lesson["quiz"], 1)]
    if lesson.get("quiz_error"):
        parts.append(f"*{lesson['quiz_error']}*")
    return "\n\n".join(parts)


def refresh(subject):
    subject = _clean(subject)
    return (
        gr.update(choices=_subject_choices(), value=subject or None),
        gr.update(choices=_syllabus_choices(subject), value=None),
        _status(subject),
    )


def on_subject_change(subject):
    return (
        gr.update(choices=_syllabus_choices(subject), value=None),
        _status(subject),
    )


def on_create(new_subject, new_syllabus, topic):
    subject = _clean(new_subject)
    syllabus = _clean(new_syllabus)
    message = core.create_syllabus(subject, syllabus, _clean(topic))

    if not subject:
        return message, gr.update(), gr.update(), ""

    subject_slug = core._slug(subject)
    syllabus_value = core._slug(syllabus) if syllabus else None
    return (
        message,
        gr.update(choices=_subject_choices(), value=subject_slug),
        gr.update(choices=_syllabus_choices(subject_slug), value=syllabus_value),
        _status(subject_slug),
    )


def on_next(subject, syllabus):
    subject, syllabus = _clean(subject), _clean(syllabus)
    if not (subject and syllabus):
        return "Choose a subject and syllabus first.", _status(subject)
    lesson = core.next_lesson(subject, syllabus)
    return _lesson_markdown(lesson), _status(subject)


def on_done(subject, syllabus):
    subject, syllabus = _clean(subject), _clean(syllabus)
    if not (subject and syllabus):
        return "Choose a subject and syllabus first.", _status(subject)
    message = core.finish_lesson(subject, syllabus)
    return message, _status(subject)


MOVE_ON_WORDS = ("end the lesson", "finish", "done", "next lesson", "move on", "end this lesson", "i understood", "i got it")


def on_ask(question, history, subject, syllabus):
    question = _clean(question)
    subject, syllabus = _clean(subject), _clean(syllabus)

    if not question:
        return "", history or []
    if not (subject and syllabus):
        answer = "Choose a subject and syllabus first."
    elif any(w in question.lower() for w in MOVE_ON_WORDS):
        # Progress changes only through the buttons, so the chat never claims a lesson is finished.
        answer = (
            "I can't change your progress from the chat. Press **Mark lesson done** to save this lesson as finished, "
            "then **Next lesson** to open the next one. Progress is saved to disk only when you press those buttons."
        )
    else:
        answer = core.ask_about_lesson(subject, syllabus, question)

    history = (history or []) + [
        {"role": "user", "content": question},
        {"role": "assistant", "content": answer},
    ]
    return "", history


with gr.Blocks(title="AI Tutor") as demo:
    gr.Markdown("# AI Tutor\nPick a subject and syllabus, then open the next lesson. Your progress is saved to disk.")

    with gr.Row():
        with gr.Column(scale=1):
            subject = gr.Dropdown(label="Subject", choices=_subject_choices(), allow_custom_value=True)
            syllabus = gr.Dropdown(label="Syllabus", choices=[], allow_custom_value=True)
            status = gr.Markdown()
            refresh_btn = gr.Button("Refresh")

            with gr.Accordion("New subject and syllabus", open=False):
                new_subject = gr.Textbox(label="Subject name", placeholder="e.g. Machine Learning")
                new_syllabus = gr.Textbox(label="Syllabus name", placeholder="e.g. algorithms")
                topic = gr.Textbox(
                    label="What do you want to learn?",
                    placeholder="e.g. linear regression, logistic regression and decision trees, including the math",
                    lines=3,
                )
                create_btn = gr.Button("Create syllabus", variant="primary")
                create_msg = gr.Markdown()

        with gr.Column(scale=2):
            with gr.Row():
                next_btn = gr.Button("Next lesson", variant="primary")
                done_btn = gr.Button("Mark lesson done")
            done_msg = gr.Markdown()
            lesson_view = gr.Markdown(latex_delimiters=LATEX)

            gr.Markdown("### Ask about this lesson")
            chat = gr.Chatbot(height=300)
            question = gr.Textbox(label="Your question", placeholder="Ask anything about the open lesson")
            ask_btn = gr.Button("Ask")

    demo.load(refresh, inputs=[subject], outputs=[subject, syllabus, status])
    refresh_btn.click(refresh, inputs=[subject], outputs=[subject, syllabus, status])
    subject.change(on_subject_change, inputs=[subject], outputs=[syllabus, status])

    create_btn.click(
        on_create,
        inputs=[new_subject, new_syllabus, topic],
        outputs=[create_msg, subject, syllabus, status],
    )

    next_btn.click(on_next, inputs=[subject, syllabus], outputs=[lesson_view, status])
    done_btn.click(on_done, inputs=[subject, syllabus], outputs=[done_msg, status])

    ask_btn.click(on_ask, inputs=[question, chat, subject, syllabus], outputs=[question, chat])
    question.submit(on_ask, inputs=[question, chat, subject, syllabus], outputs=[question, chat])


if __name__ == "__main__":
    demo.launch()
