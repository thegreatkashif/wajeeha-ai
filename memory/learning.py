"""Online softmax classifiers for the owner's conversational response preferences."""

import hashlib
import math
import re
import sqlite3

# Each model has its own label space. Outputs are choices, never prompt text.
LABELS = {
    "language": ("English", "Urdu", "mixed"),
    "length": ("short", "detailed"),
    "delivery": ("Natural", "Caring", "Calm", "Playful", "Happy", "Excited", "Serious"),
}
FEEDBACK = {
    "Natural": ("say it naturally", "عام لہجے میں بولو"),
    "Calm": ("say it calmly", "سکون سے بولو"),
    "Caring": ("say it gently", "نرمی سے بولو"),
    "Happy": ("say it happily", "خوشی سے بولو"),
    "Playful": ("say it playfully", "شرارتی انداز میں بولو"),
    "Excited": ("say it excitedly", "جوش سے بولو"),
    "Serious": ("say it seriously", "سنجیدہ لہجے میں بولو"),
    "short": ("shorter", "make it shorter", "too long", "be brief", "مختصر بتاؤ", "مختصر جواب دو"),
    "detailed": (
        "tell me more",
        "explain more",
        "more detail",
        "too short",
        "مزید بتاؤ",
        "تفصیل سے بتاؤ",
    ),
    "English": ("in english", "english please", "انگریزی میں بتاؤ"),
    "Urdu": ("in urdu", "urdu please", "اردو میں بتاؤ", "اردو میں جواب دو"),
    "mixed": ("in both languages", "دونوں زبانوں میں"),
}
STOP = set(
    "a an the is are what why how do does explain define tell me about please can you in and of to it for briefly detail کیا ہیں ہے کیسے کیوں مجھے بتاؤ میں".split()
)


def correction(goal):
    text = " ".join(goal.casefold().split()).strip(" !?.؟۔")
    return next((label for label, forms in FEEDBACK.items() if text in forms), None)


def features(goal):
    words = re.findall(r"[^\W\d_]+", goal.casefold()[:512])
    topics = {word for word in words if word not in STOP and len(word) > 1}

    # Hashing bounds the parameter space. A small bias transfers repeated feedback.
    def bucket(word):
        return (
            int.from_bytes(hashlib.blake2s(word.encode(), digest_size=4).digest(), "little") % 16384
        )

    active = {bucket(word) for word in topics}
    scale = 1 / math.sqrt(max(1, len(active)))
    return {-1: 0.2, **{index: scale for index in active}}


def language(goal):
    ur = re.search("[ا-ی]", goal)
    en = re.search("[a-z]", goal, re.I)
    return "mixed" if ur and en else "Urdu" if ur else "English"


class Learner:
    """Train from completed local chat turns. Nothing here dispatches actions."""

    def __init__(self, db: sqlite3.Connection):
        self.db = db
        self.previous = None
        db.execute("""CREATE TABLE IF NOT EXISTS adaptation (
          head TEXT, feature INTEGER, label TEXT, weight REAL NOT NULL,
          PRIMARY KEY(head,feature,label))""")
        db.execute("""CREATE TABLE IF NOT EXISTS learning_state (
          id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER DEFAULT 1,
          turns INTEGER DEFAULT 0, feedback INTEGER DEFAULT 0)""")
        with db:
            db.execute("INSERT OR IGNORE INTO learning_state(id) VALUES(1)")

    def state(self):
        return self.db.execute(
            "SELECT enabled,turns,feedback FROM learning_state WHERE id=1"
        ).fetchone()

    def control(self, command):
        if command not in ("", "on", "off", "reset"):
            return "Use /learning, /learning on, /learning off or /learning reset."
        with self.db:
            if command:
                self.previous = None
            if command == "reset":
                self.db.execute("DELETE FROM adaptation")
                self.db.execute("UPDATE learning_state SET turns=0,feedback=0")
            elif command:
                self.db.execute("UPDATE learning_state SET enabled=?", (command == "on",))
        enabled, turns, feedback = self.state()
        return f"Local learning {'on' if enabled else 'off'} · {turns} chat turns · {feedback} corrections"

    def probabilities(self, head, x):
        scores = dict.fromkeys(LABELS[head], 0.0)
        slots = ",".join("?" for _ in x)
        for i, label, w in self.db.execute(
            f"SELECT feature,label,weight FROM adaptation WHERE head=? AND feature IN ({slots})",
            (head, *x),
        ):
            scores[label] += w * x[i]
        peak = max(scores.values())
        exp = {label: math.exp(s - peak) for label, s in scores.items()}
        total = sum(exp.values())
        return {label: v / total for label, v in exp.items()}

    def predict(self, goal):
        if not self.state()[0]:
            return {}
        x = features(goal)
        result = {}
        for head in LABELS:
            probs = self.probabilities(head, x)
            label = max(probs, key=lambda k: probs[k])
            if probs[label] >= 0.72:
                result[head] = label
        return result

    def observe(self, goal):
        feedback = correction(goal)
        x = self.previous if feedback else features(goal)
        if not x:
            return
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if not self.state()[0]:
                self.previous = None
                return
            labels = [feedback] if feedback else [language(goal)]
            if not feedback:
                if re.search(r"\b(briefly|in short|in one sentence)\b|مختصر", goal, re.I):
                    labels.append("short")
                elif re.search(r"\b(in detail|step by step)\b|تفصیل سے", goal, re.I):
                    labels.append("detailed")
            for target in labels:
                head = next(name for name, labels in LABELS.items() if target in labels)
                rate = 4.5 if feedback else 1.5 if head == "length" else 0.35
                probs = self.probabilities(head, x)
                # Stochastic gradient descent on cross-entropy with weight decay.
                self.db.executemany(
                    """INSERT INTO adaptation VALUES(?,?,?,?)
                    ON CONFLICT(head,feature,label) DO UPDATE SET
                    weight=0.99*weight+excluded.weight""",
                    [
                        (head, i, label, rate * ((label == target) - prob) * v)
                        for label, prob in probs.items()
                        for i, v in x.items()
                    ],
                )
            self.db.execute(
                "UPDATE learning_state SET turns=turns+1,feedback=feedback+?",
                (int(bool(feedback)),),
            )
        self.previous = x
