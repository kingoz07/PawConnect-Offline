"""Basic personal-detail screening, not a complete personal-data detector."""
import re

# Users must also follow the privacy notice: arbitrary names/addresses cannot
# reliably be identified with pattern matching alone.
PERSONAL_DETAIL_PATTERNS = (
    r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}",
    r"(?:\+?\d[\s().-]*){10,}",
    r"\b[1-4][a-z]{2}\d{2}[a-z]{2,3}\d{3}\b",  # Common university ID format.
    r"\bmy\s+(?:full\s+)?name\s*(?:is\b|:|=)",
    r"\b(?:i\s+am|i['’]m)\s+called\b",
    r"\bcall\s+me\b",
    r"\bmy\s+(?:home\s+|email\s+)?address\s*(?:is\b|:|=)",
    r"\bi\s+live\s+at\b",
    r"\bmy\s+(?:usn|student\s+id|phone\s+number|mobile\s+number)\s*(?:is|:)",
)

# Catch first-person name declarations, including single/lowercase names.
# This is intentionally conservative; free-form text can still evade screening.
NAME_INTRODUCTION = re.compile(
    r"\b(?:i\s+am|i['’]m)\s+([a-z][a-z'-]*)\b", re.IGNORECASE
)
ADOPTION_DESCRIPTIONS = {
    "ready", "looking", "interested", "considering", "planning", "thinking",
    "new", "not", "unsure", "worried", "happy", "excited", "concerned",
    "confused", "curious", "trying", "going", "asking", "sorry", "your",
    "a", "an", "the", "very", "really", "quite", "so", "still", "already",
    "just", "only", "also", "now", "here", "away", "working", "studying",
    "living", "moving", "adopting", "busy", "home", "at", "in", "on", "from",
    "with", "without", "able", "unable", "allergic", "afraid", "tired",
    "pawconnect", "pawli",
}


def contains_personal_details(text, allow_assistant_identity=False):
    if allow_assistant_identity:
        # Permit the bot to identify itself; keep checking the rest of its reply.
        text = re.sub(r"\b(?:my name is|i am called|i am|i['’]m)\s+Pawli\b", "", text, flags=re.I)
    if any(re.search(pattern, text, re.IGNORECASE) for pattern in PERSONAL_DETAIL_PATTERNS):
        return True
    return any(
        match.group(1).split()[0].lower() not in ADOPTION_DESCRIPTIONS
        for match in NAME_INTRODUCTION.finditer(text)
    )
