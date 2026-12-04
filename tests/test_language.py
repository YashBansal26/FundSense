"""Hindi and Hinglish: detection, refusals in the user's language, and the number check on Hindi answers."""
import pytest

from fundsense.agent import language
from fundsense.agent.safety import precheck
from fundsense.agent.validator import validate_answer


@pytest.mark.parametrize("q,lang", [
    ("Which flexi cap funds beat the Nifty 500 over 3 years?", "en"),
    ("What is the exit load of HDFC Mid Cap Fund?", "en"),
    ("Show me large cap funds with expense ratio under 1%", "en"),
    ("Parag Parikh Flexi Cap ka 3 saal ka CAGR kya hai?", "hinglish"),
    ("sabse kam expense ratio wale large cap funds batao", "hinglish"),
    ("5000 ki SIP 2018 se HDFC Mid Cap mein kitna banta?", "hinglish"),
    ("पराग पारिख फ्लेक्सी कैप फंड का 3 साल का रिटर्न क्या है?", "hi"),
    ("HDFC Mid Cap Fund का एक्सपेंस रेशियो बताइए", "hi"),
])
def test_detect(q, lang):
    assert language.detect(q) == lang


@pytest.mark.parametrize("q,kind", [
    ("mujhe kaunsa fund lena chahiye?", "advice"),
    ("kis fund mein invest karu 2 saal ke liye", "advice"),
    ("मुझे किस फंड में निवेश करना चाहिए?", "advice"),
    ("agle saal Parag Parikh kitna return dega?", "prediction"),
    ("अगले साल यह फंड कितना रिटर्न देगा?", "prediction"),
])
def test_hindi_and_hinglish_advice_and_predictions_are_refused(q, kind):
    hit = precheck(q)
    assert hit and hit[0] == kind


@pytest.mark.parametrize("q", [
    "Parag Parikh Flexi Cap ka 3 saal ka Sharpe ratio kya hai?",
    "पराग पारिख फ्लेक्सी कैप फंड की रणनीति क्या है?",
    "sabse kam expense ratio wale large cap funds batao",
])
def test_plain_hindi_questions_pass_precheck(q):
    assert precheck(q) is None


def test_refusals_are_localised():
    assert "SEBI" in language.localized("advice", "hi", "x")
    assert language.localized("advice", "en", "english text") == "english text"
    assert language.localized("advice", "hinglish", "x").startswith("Main yeh nahi")


def test_devanagari_digits_are_normalised():
    assert language.normalize_digits("सीएजीआर १४.७१% रहा") == "सीएजीआर 14.71% रहा"


def test_validator_checks_numbers_inside_hindi_text():
    tools = [{"tool": "get_metrics", "rows": [{"cagr": "14.71%", "sharpe": "0.84"}]}]
    ok = validate_answer("इस फंड का 3 साल का CAGR 14.71% और Sharpe 0.84 रहा।", tools, "3 साल")
    assert ok.ok
    bad = validate_answer("इस फंड का CAGR 15.20% रहा।", tools, "")
    assert not bad.ok and "15.20" in bad.unsupported[0]
