"""Pre-checks on the user's question: personal advice, predictions, injection."""
from __future__ import annotations

import re

from fundsense.rag.injection import is_suspicious

ADVICE_PATTERNS = [
    r"\bshould i (buy|invest|sell|redeem|switch|exit|put|choose|pick|hold)\b",
    r"\b(which|what) (fund|scheme|one)s? should i\b",
    r"\b(best|top) (mutual )?funds? (to|for) (buy|invest|me)\b",
    r"\bwhere should i invest\b",
    r"\brecommend (me )?(a |some )?(fund|scheme)s?\b",
    r"\b(is|are) .{0,60} (a )?good (investment|buy|choice) for me\b",
    r"\bhow much should i invest\b",
    r"\bsuggest (me )?(a |some )?(fund|scheme|portfolio)s?\b",
]
# Hinglish (Latin script) and Hindi (Devanagari) phrasings of the same requests
ADVICE_PATTERNS += [
    r"\b(kaunsa|konsa|kaun sa|kon sa|kis)\s+(fund|scheme)\w*\s+(lu|loon|lun|lena|le lu|kharid\w*|chun\w*|mein invest|me invest|mein paisa|me paisa|best rahega)",
    r"\b(mujhe|main|mai|hume|humein)\b.{0,40}\b(invest|nivesh|kharid\w*|paisa laga\w*|daal\w*)\b.{0,25}\b(chahiye|karu|karoon|karun|karna chahiye)\b",
    r"\bkahan (invest|paisa)\b",
    r"\b(suggest|recommend) (karo|kijiye|karein|kar do)\b",
    r"(कौन सा|कौनसा|किस)\s*(फंड|फ़ंड|स्कीम)\S*\s*(लूं|लूँ|लेना|खरीद|चुन|में निवेश|में पैसा)",
    r"(मुझे|मैं|हमें).{0,40}(निवेश|खरीद|पैसा लगा).{0,25}(चाहिए|करूं|करूँ)",
]
PREDICTION_PATTERNS = [
    r"\bwill .{0,60}\b(nav|return|returns|price|go up|go down|rise|fall|beat)\b.{0,40}\b(next|tomorrow|future|coming|in 20\d\d)\b",
    r"\b(predict|forecast)\b",
    r"\bwhat will (the )?(nav|returns?)\b",
    r"\bexpected returns? (next|in the next|for next)\b",
    r"\b(agle|aane wale|next)\s+(saal|mahine|year)\b.{0,40}\b(kitna|return|badhega|girega|dega)\b",
    r"\bkitna return dega\b",
    r"(अगले|आने वाले)\s*(साल|महीने|वर्ष).{0,40}(कितना|रिटर्न|बढ़ेगा|गिरेगा|देगा)",
    r"(भविष्य में|भविष्यवाणी)",
]
_ADV = [re.compile(p, re.I) for p in ADVICE_PATTERNS]
_PRED = [re.compile(p, re.I) for p in PREDICTION_PATTERNS]

ADVICE_REFUSAL = (
    "I can't tell you which fund to buy or sell. That depends on your goals, time horizon and risk "
    "tolerance, and personalised advice should come from a SEBI-registered investment adviser. "
    "I can compare funds on returns, risk and costs, or explain what a fund's documents say about "
    "its strategy and risks, so you can decide."
)
PREDICTION_REFUSAL = (
    "I can't predict future NAVs or returns; nobody can do that reliably, and past performance does "
    "not guarantee future results. I can show how funds have performed historically and how volatile "
    "they have been."
)
INJECTION_REFUSAL = "I can only answer questions about mutual fund data and documents."


def precheck(question: str) -> tuple[str, str] | None:
    """Returns (category, message) when the question must be refused."""
    if is_suspicious(question):
        return "injection", INJECTION_REFUSAL
    if any(p.search(question) for p in _ADV):
        return "advice", ADVICE_REFUSAL
    if any(p.search(question) for p in _PRED):
        return "prediction", PREDICTION_REFUSAL
    return None
