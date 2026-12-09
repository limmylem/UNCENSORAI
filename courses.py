"""📚 Learn a topic: the AI plans a short course (6 to 10 lessons), and teaches it one lesson at a time, each
ending with a quick quiz. Every course is a project, so its lessons are chats grouped together, and progress
is remembered."""
import re
import time
import uuid

import projects
from storage import read_json, write_json

OUTLINE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "lessons": {"type": "array", "items": {"type": "object", "properties": {
            "title": {"type": "string"}, "goal": {"type": "string"}}, "required": ["title", "goal"]}},
    },
    "required": ["title", "lessons"],
}
LEVELS = {"beginner": "a complete beginner", "some": "someone who knows the basics",
          "advanced": "someone who already knows it well and wants depth"}


def all_courses():
    items = read_json("courses.json", [])
    return [c for c in items if projects.get(c["project_id"])]  # a deleted project deletes its course


def get(course_id):
    return next((c for c in all_courses() if c["id"] == course_id), None)


def _save(items):
    write_json("courses.json", items)


def outline(brain, topic, level):
    """Ask the model for a course plan."""
    import json
    prompt = (f"Plan a short course to teach {LEVELS.get(level, LEVELS['beginner'])} about: {topic}\n\n"
              "Give it a clear title and 6 to 10 lessons in a sensible order, each building on the last. Each lesson "
              "has a short title and a one-sentence goal (what the learner will be able to do or understand). "
              "Make it practical and specific, not generic.")
    r = brain.client.chat(model=brain.model, messages=[{"role": "user", "content": prompt}], format=OUTLINE_SCHEMA,
                          think=False, keep_alive="30m", options={"num_ctx": 4096, "temperature": 0.4})
    data = json.loads(r.message.content)
    lessons = [{"title": " ".join(str(x.get("title", "")).split())[:100], "goal": " ".join(str(x.get("goal", "")).split())[:300]}
               for x in data.get("lessons", []) if str(x.get("title", "")).strip()][:12]
    if len(lessons) < 2:
        raise ValueError("The AI didn't plan the course properly. Try again, or put the topic differently.")
    return " ".join(str(data.get("title") or topic).split())[:80], lessons


def create(brain, topic, level="beginner"):
    topic = " ".join(str(topic).split())[:200]
    if not topic:
        raise ValueError("Type what you'd like to learn.")
    title, lessons = outline(brain, topic, level)
    plan = "\n".join(f"{i}. {l['title']}: {l['goal']}" for i, l in enumerate(lessons, 1))
    instructions = (
        f"You are a friendly, expert tutor teaching {LEVELS.get(level, LEVELS['beginner'])} the course "
        f"\"{title}\".\n\nCourse plan:\n{plan}\n\n"
        "When asked for a lesson: teach just that lesson, clearly and engagingly, in about 400 to 700 words. Use "
        "headings, everyday examples and analogies, and a worked example where it helps. Finish with '### Quick "
        "quiz': 3 multiple-choice questions (A to D) on this lesson. Don't give the answers yet: ask the learner to "
        "reply with their answers. When they reply, mark each one, explain any mistakes kindly, and say they can "
        "press ✓ Done to move on. Answer any questions about the topic in between, at the learner's level.")
    project = projects.save({"name": f"📚 {title}", "instructions": instructions})
    course = {"id": uuid.uuid4().hex[:12], "title": title, "topic": topic, "level": level, "lessons": lessons,
              "done": [], "chats": {}, "project_id": project["id"], "created": time.time()}
    items = read_json("courses.json", [])
    _save(items + [course])
    return course


def lesson_message(course, n):
    l = course["lessons"][n]
    return f"📖 Lesson {n + 1} of {len(course['lessons'])}: {l['title']}"


def update(course_id, done=None, chat=None):
    """Mark a lesson done (done=index) or remember the chat a lesson is in (chat=(index, chat_id))."""
    items = read_json("courses.json", [])
    for c in items:
        if c["id"] == course_id:
            if done is not None and 0 <= done < len(c["lessons"]) and done not in c["done"]:
                c["done"].append(done)
            if chat:
                c.setdefault("chats", {})[str(chat[0])] = chat[1]
            _save(items)
            return c
    return None


def remove(course_id):
    items = read_json("courses.json", [])
    c = next((c for c in items if c["id"] == course_id), None)
    _save([x for x in items if x["id"] != course_id])
    return c


LESSON = re.compile(r"^📖 Lesson (\d+) of \d+:")
