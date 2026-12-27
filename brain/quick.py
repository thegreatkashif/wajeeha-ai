"""Narrow, deterministic answers that do not need model inference."""
from datetime import datetime
import re


def quick_answer(goal: str, agents: set[str], now: datetime | None = None) -> str | None:
    text = " ".join(goal.lower().replace("’", "'").split()).rstrip("?.!")
    now = now or datetime.now().astimezone()
    if text in {"who are you", "what's your name", "what is your name", "whats your name"}:
        return "I'm Wajeeha, your personal AI assistant."
    if text in {"what can you do", "what can you help me with"}:
        skills = ["answer questions"]
        for agent, skill in (("memory", "remember facts"), ("coding", "help with code"),
                             ("home", "control your smart home")):
            if agent in agents:
                skills.append(skill)
        return "I can " + " and ".join(filter(None, [", ".join(skills[:-1]), skills[-1]])) + "."
    if re.fullmatch(r"(what time is it|what(?:'s| is|s) the (?:current )?time)(?: right now)?", text):
        hour = now.hour % 12 or 12
        minute = f":{now.minute:02}" if now.minute else ""
        return f"It's {hour}{minute} {'AM' if now.hour < 12 else 'PM'}."
    if text in {"what day is it", "what day is it today", "what's today's date",
                "what is today's date", "what is the date", "what is the date today",
                "what is todays date", "what's the date", "what date is it"}:
        return f"Today is {now:%A, %B} {now.day}, {now.year}."
    return None


def conversational(goal: str) -> bool:
    """Only route clear chat and knowledge questions to the tool-free path."""
    text = " ".join(goal.lower().split()).rstrip("?.!")
    if text in {"hi", "hello", "hey", "how are you", "thanks", "thank you"}:
        return True
    if re.search(r"\b(my|mine|our|remember|recall|forget|save|store|file|folder|"
                 r"workspace|project|run|execute|search|latest|today|currently|stored|saved|memory|password|calendar|"
                 r"weather|lights?|switch|turn|open|delete|write|update)\b", text):
        return False
    # Stream clear Urdu knowledge questions through the same conversational path.
    if re.search(r"میر[اےی]|آج|ابھی|موسم|وقت|فائل|پاس ورڈ|یاد رکھ|کھول|تلاش|کمپیوٹر|انٹرنیٹ|خبر|قیمت|روشنی|لائٹ", text):
        return False
    if re.search(r" (?:کیا (?:ہے|ہیں)|کیسے کام (?:کرتا|کرتی|کرتے) (?:ہے|ہیں)|کی وضاحت کریں)[؟۔]?$", text):
        return True
    return bool(re.match(r"^(explain|why|how (?:does|do|did|is|are)|what (?:is|are|causes)|"
                         r"what's|who (?:is|was)|tell me (?:about|a joke)|define|compare) ", text))


# Only these fixed replies can be rendered ahead of time for a voice profile.
GREETINGS = (
    (("hi", "hey", "hello", "hello wajeeha"), "Hi! What can I help you with?"),
    (("سلام", "السلام علیکم", "اسلام علیکم", "assalamualaikum", "salam"), "وعلیکم السلام، آپ کیسے ہیں؟"),
    (("thanks", "thank you"), "You're welcome."),
    (("شکریہ", "بہت شکریہ", "shukriya"), "خوشی ہوئی کہ میں آپ کی مدد کر سکی۔"),
    (("are you there", "can you hear me", "are you listening"), "I'm here. What's on your mind?"),
    (("سن رہی ہو", "آپ سن رہی ہیں", "کیا آپ سن رہی ہیں"), "جی، میں سن رہی ہوں۔"),
    (("how are you",), "I'm doing well. How are you?"),
    (("کیسی ہو", "آپ کیسی ہیں", "کیسے ہو", "آپ کیسے ہیں"), "میں ٹھیک ہوں، آپ سنائیں؟"),
    (("good morning",), "Good morning!"),
    (("صبح بخیر",), "صبح بخیر!"),
    (("good night",), "Good night. Sleep well."),
    (("شب بخیر",), "شب بخیر، آرام سے سوئیں۔"),
)


def greeting_answer(goal):
    key = " ".join(goal.casefold().split()).rstrip("!.?؟۔")
    return next((answer for phrases, answer in GREETINGS if key in phrases), None)
