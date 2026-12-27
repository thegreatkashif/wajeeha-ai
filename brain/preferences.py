"""Local owner preferences. No transcript storage or background model training."""

import re

FIELDS = {
    "name": ("name", "نام"),
    "favorite_color": ("favou?rite colou?r", "پسندیدہ رنگ"),
    "favorite_food": ("favou?rite food", "پسندیدہ کھانا"),
    "language": ("preferred language", "پسندیدہ زبان"),
    "length": ("reply length", "جواب کی لمبائی"),
}
CHOICES = {
    "length": {
        "short": "Use one short sentence unless asked for detail.",
        "detailed": "Prefer detailed explanations unless asked for brevity.",
    },
    "language": {
        "English": "Prefer English unless asked otherwise.",
        "Urdu": "Reply in Urdu unless asked otherwise. صرف اردو میں جواب دیں۔ انگریزی ترجمہ شامل نہ کریں۔",
        "mixed": "Prefer a natural blend of Urdu and English unless asked otherwise.",
        "auto": "Match the language of this request.",
    },
}


def action(goal):
    """Recognize whole utterances only. Return an ordinary memory tool request."""
    text = " ".join(goal.split()).rstrip("!.?۔؟")
    if text.casefold() in ("/memory", "show my preferences", "میری ترجیحات دکھاؤ"):
        return "list_facts", "user"
    for key, (en, ur) in FIELDS.items():
        if re.fullmatch(
            rf"(?:what is|what's) my {en}|میرا {ur} کیا ہے|میری {ur} کیا ہے", text, re.I
        ):
            return "recall_fact", f"user | {key}"
        if re.fullmatch(rf"forget my {en}|میر[ای] {ur} بھول جاؤ|/forget {key}", text, re.I):
            return "forget_fact", f"user | {key}"
    text = re.sub(r"^(?:remember (?:that )?|actually,? |یاد رکھو (?:کہ )?)", "", text, flags=re.I)
    choices = {
        "length": {
            "short": r"i prefer (?:short|brief) (?:answers|replies)|keep (?:your )?(?:answers|replies) short|مختصر جواب دیا کرو",
            "detailed": r"i prefer detailed (?:answers|replies)|تفصیل سے جواب دیا کرو",
        },
        "language": {
            "English": r"i prefer english|always (?:reply|answer) in english|انگریزی میں جواب دیا کرو",
            "Urdu": r"i prefer urdu|always (?:reply|answer) in urdu|اردو میں جواب دیا کرو",
            "mixed": r"i prefer (?:english and urdu|urdu and english)|اردو اور انگریزی میں جواب دیا کرو",
            "auto": r"match my language|میری زبان میں جواب دیا کرو",
        },
    }
    for key, options in choices.items():
        for value, pattern in options.items():
            if re.fullmatch(pattern, text, re.I):
                return "remember_fact", f"user | {key} | {value}"
    for key in ("name", "favorite_color", "favorite_food"):
        en, ur = FIELDS[key]
        pattern = rf"my {en} is |میرا {ur} "
        if key == "name" and not re.match(
            r"call me (a |an |the |when |in |at |on |back|later|tomorrow|please)", text, re.I
        ):
            pattern += r"|call me "
        match = re.fullmatch(rf"(?:{pattern})([^\W\d_]+(?:[ '-][^\W\d_]+){{0,5}})", text, re.I)
        if match:
            value = match[1].removesuffix(" ہے")
            if text.startswith("میرا") and not match[1].endswith(" ہے"):
                continue
            if not value or re.search(
                r"\b(and|then|or|tomorrow|later|back|when|at|on|اور|پھر)\b", value, re.I
            ):
                return None
            return "remember_fact", f"user | {key} | {value}"
    return None


def guidance(store, inferred=None, feedback=None):
    # Only app-defined sentences may enter the prompt. Never interpolate arbitrary facts.
    instructions = []
    has_language = False
    for key, options in CHOICES.items():
        fact = store.get("user", key)
        selected = fact.value if fact else (inferred or {}).get(key)
        if feedback in options:
            selected = feedback
        if selected in options:
            instructions.append(options[selected])
            has_language |= key == "language"
    if instructions and not has_language:
        instructions.append("Match the language of the request.")
    return " ".join(instructions)


def display(goal, result):
    """Speak a verified memory tool result in the language of the request."""
    request = action(goal)
    if not request:
        return result
    tool, instruction = request
    urdu = bool(re.search("[ا-ی]", goal))
    if tool == "remember_fact" and result.startswith("[memory.remember_fact] Remembered:"):
        return "میں نے یاد رکھ لیا۔" if urdu else "Got it. I'll remember that."
    if tool == "recall_fact":
        key = instruction.split(" | ")[1]
        prefix = f"[memory.recall_fact] user.{key} = "
        if result.startswith(prefix):
            value = result[len(prefix) :]
            if key == "name":
                return f"آپ کا نام {value} ہے۔" if urdu else f"Your name is {value}."
            return value
        if result == "[memory.recall_fact] No such fact stored.":
            return "مجھے ابھی معلوم نہیں۔" if urdu else "I don't know that yet."
    return result
