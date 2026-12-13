import re
import random

# Exact-match phrases only — this avoids false positives like
# "hi, how do I reset my password" being treated as pure small talk.
GREETINGS = {
    "hi", "hii", "hiii", "hello", "hey", "hey there", "hi there",
    "hello there", "yo", "hiya", "good morning", "good afternoon",
    "good evening", "whats up", "wassup",
}

THANKS = {
    "thank you", "thanks", "thank you so much", "thanks a lot",
    "thank u", "thanku", "much appreciated", "thanks so much",
    "appreciate it",
}

GOODBYES = {
    "bye", "goodbye", "see you", "see ya", "bye bye", "take care",
    "later", "see you later",
}

HOW_ARE_YOU = {
    "how are you", "how are you doing", "how r u", "hows it going",
    "how is it going", "you good", "you okay",
}

GREETING_REPLIES = [
    "Hi there! What can I help you with?",
    "Hello! Ask me anything, or tap the mic when you're ready.",
    "Hey! I'm listening — go ahead.",
]

THANKS_REPLIES = [
    "You're welcome!",
    "Anytime!",
    "Happy to help.",
]

GOODBYE_REPLIES = [
    "Goodbye! Talk soon.",
    "See you later!",
    "Take care!",
]

HOW_ARE_YOU_REPLIES = [
    "I'm doing great, thanks for asking! How can I help?",
    "All good here! What do you need?",
]


def _normalize(text):
    t = text.lower().strip()
    t = re.sub(r"[^\w\s]", "", t)   # strip punctuation
    t = re.sub(r"\biris\b", "", t)  # drop the wake word if they said "hi iris"
    t = re.sub(r"\s+", " ", t).strip()
    return t


def try_smalltalk(text):
    """
    Checks if the transcribed text is basic small talk.
    Returns (handled: bool, response: str or None).
    Uses EXACT matching on purpose, so real questions that merely
    start with a greeting word are never swallowed by this shortcut.
    """
    t = _normalize(text)

    if t in GREETINGS:
        return True, random.choice(GREETING_REPLIES)

    if t in THANKS:
        return True, random.choice(THANKS_REPLIES)

    if t in GOODBYES:
        return True, random.choice(GOODBYE_REPLIES)

    if t in HOW_ARE_YOU:
        return True, random.choice(HOW_ARE_YOU_REPLIES)

    return False, None