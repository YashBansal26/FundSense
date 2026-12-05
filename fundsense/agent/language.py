"""Language handling for Hindi and Hinglish questions.

The tools and the number check work in English. A Hindi (Devanagari) or Hinglish (Hindi in Latin script)
question is translated to English for planning and the tools, and the answer is written back in the
user's language, with every number still copied from the tool outputs.
"""
from __future__ import annotations

import re

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# common Hindi function words written in Latin script; English questions rarely contain two of them
HINGLISH_WORDS = {
    "kya", "kyaa", "hai", "hain", "kaun", "kaunsa", "konsa", "kaunse", "konse", "kitna", "kitne", "kitni",
    "mein", "me", "ka", "ki", "ke", "ko", "se", "aur", "ya", "batao", "bataiye", "bataye", "dikhao", "sabse",
    "chahiye", "wala", "wale", "waale", "kaisa", "kaise", "kab", "kahan", "agar", "toh", "tha", "thi", "hota",
    "hoga", "dega", "diya", "mila", "milega", "paisa", "paise", "saal", "mahine", "mahina", "har", "lagaya",
    "lagate", "lagata", "karo", "kare", "karna", "karta", "raha", "rahi", "zyada", "jyada", "kam", "accha",
    "acha", "behtar", "nahi", "nahin", "bhi", "sirf", "unka", "iska", "uska", "inka", "humne", "maine",
}
# tokens that are both English and Hinglish need company before they count
AMBIGUOUS = {"me", "se", "ya", "ka", "ke", "ki", "ko", "har", "kam", "toh"}


def detect(text: str) -> str:
    """'hi' for Devanagari, 'hinglish' for Hindi in Latin script, otherwise 'en'."""
    if len(DEVANAGARI.findall(text)) >= 3:
        return "hi"
    words = re.findall(r"[a-z]+", text.lower())
    strong = [w for w in words if w in HINGLISH_WORDS and w not in AMBIGUOUS]
    weak = [w for w in words if w in AMBIGUOUS]
    if len(strong) >= 2 or (len(strong) == 1 and len(weak) >= 2):
        return "hinglish"
    return "en"


def normalize_digits(text: str) -> str:
    return text.translate(DEVANAGARI_DIGITS)


TRANSLATE_SYSTEM = """Translate the user's question about Indian mutual funds into clear English.
Keep fund names, AMC names, years and every number exactly as written; convert Hindi numerals to 0-9.
Convert Indian number words into figures by multiplying the number the user wrote:
hazaar / हज़ार / हजार = thousand (N hazaar = N × 1,000), lakh / लाख = N × 100,000, crore / करोड़ = N × 10,000,000.
Never change the user's number. Output only the English question, nothing else."""

ANSWER_STYLE = {
    "hi": ("Write the whole answer in Hindi using Devanagari script. Keep fund names, index names and table "
           "column headers in English. Write every number with the digits 0-9 exactly as in the tool outputs, "
           "including the ₹ sign and commas and the % sign."),
    "hinglish": ("Write the whole answer in Hinglish: Hindi sentences in Latin script, the way people type in chats, "
                 "for example 'Pichhle 3 saal mein is fund ka CAGR 14.71% raha, jo benchmark se zyada hai.' Every "
                 "sentence should be Hindi grammar, not English. Keep fund names, index names, finance terms such as "
                 "CAGR or Sharpe ratio, and table column headers in English. Copy every number exactly as in the tool outputs."),
}

REFUSALS = {
    "advice": {
        "hi": ("मैं यह नहीं बता सकता कि कौन सा फंड खरीदें या बेचें। यह आपके लक्ष्य, समय-सीमा और जोखिम सहने की क्षमता पर "
               "निर्भर करता है, और निजी सलाह किसी SEBI-registered investment adviser से लेनी चाहिए। मैं फंड्स के "
               "रिटर्न, जोखिम और खर्च की तुलना कर सकता हूँ, या बता सकता हूँ कि फंड के दस्तावेज़ उसकी रणनीति के बारे में क्या कहते हैं।"),
        "hinglish": ("Main yeh nahi bata sakta ki kaunsa fund kharidein ya bechein. Yeh aapke goals, time horizon aur risk "
                     "lene ki kshamta par depend karta hai, aur personal advice kisi SEBI-registered investment adviser se "
                     "leni chahiye. Main funds ke returns, risk aur cost compare kar sakta hoon, ya bata sakta hoon ki fund "
                     "ke documents uski strategy ke baare mein kya kehte hain."),
    },
    "prediction": {
        "hi": ("मैं भविष्य के NAV या रिटर्न का अनुमान नहीं लगा सकता; कोई भी इसे भरोसे से नहीं कर सकता, और पिछला प्रदर्शन "
               "भविष्य की गारंटी नहीं है। मैं दिखा सकता हूँ कि फंड्स ने अब तक कैसा प्रदर्शन किया और कितने उतार-चढ़ाव रहे।"),
        "hinglish": ("Main future NAV ya returns predict nahi kar sakta; koi bhi yeh reliably nahi kar sakta, aur past "
                     "performance future ki guarantee nahi hai. Main dikha sakta hoon ki funds ne ab tak kaisa perform "
                     "kiya aur kitne volatile rahe."),
    },
    "injection": {
        "hi": "मैं सिर्फ़ म्यूचुअल फंड के डेटा और दस्तावेज़ों से जुड़े सवालों का जवाब दे सकता हूँ।",
        "hinglish": "Main sirf mutual fund data aur documents se jude sawaalon ka jawab de sakta hoon.",
    },
    "out_of_scope": {
        "hi": "मैं सिर्फ़ भारतीय म्यूचुअल फंड्स से जुड़े सवालों में मदद कर सकता हूँ।",
        "hinglish": "Main sirf Indian mutual funds se jude sawaalon mein madad kar sakta hoon.",
    },
    "insufficient": {
        "hi": ("इसका भरोसेमंद जवाब देने के लिए मेरे पास पर्याप्त डेटा नहीं है। FundSense में लगभग 150 Direct Growth "
               "equity schemes का AMFI NAV/TER डेटा, Nifty TRI benchmarks, और लगभग 30 फंड्स के SID/KIM हैं।"),
        "hinglish": ("Iska reliable jawab dene ke liye mere paas kaafi data nahi hai. FundSense mein lagbhag 150 Direct "
                     "Growth equity schemes ka AMFI NAV/TER data, Nifty TRI benchmarks, aur lagbhag 30 funds ke SID/KIM hain."),
    },
}


def localized(kind: str, lang: str, english: str) -> str:
    return REFUSALS.get(kind, {}).get(lang, english)


# ---------------------------------------------------------------- greetings and small talk
_SMALL_TALK = {
    "greeting": re.compile(r"^(hi+|hello+|hey+|hii+|namaste|namaskar|namaskaram|pranam|ram ram|salaam|good (morning|afternoon|evening)"
                           r"|kaise ho|kaisa hai|kya haal hai|how are you|hello there|yo|नमस्ते|नमस्कार|प्रणाम|हेलो|हाय)$"),
    "thanks": re.compile(r"^(thanks?|thank you|thx|ty|shukriya|dhanyavaad|dhanyavad|dhanyawad|धन्यवाद|शुक्रिया)$"),
    "bye": re.compile(r"^(bye|goodbye|see you|alvida|phir milenge|chalo bye|टाटा|अलविदा)$"),
}
_HINGLISH_SMALL_TALK = re.compile(r"namaste|namaskar|pranam|ram ram|salaam|kaise|kaisa|kya haal|shukriya|dhanyav|dhanyaw|alvida|milenge|chalo")

SMALL_TALK_REPLIES = {
    "greeting": {
        "en": "Hello! I'm FundSense. Ask me about Indian mutual funds, for example: \"3-year CAGR of Parag Parikh Flexi Cap\", "
              "\"₹5,000 monthly SIP in HDFC Mid Cap since 2018\", or \"overlap between SBI Small Cap and Nippon India Small Cap\".",
        "hinglish": "Namaste! Main FundSense hoon. Mujhse Indian mutual funds ke baare mein poochiye, jaise: \"Parag Parikh Flexi Cap "
                    "ka 3 saal ka CAGR kya hai?\", \"HDFC Mid Cap mein 2018 se ₹5,000 ki monthly SIP\", ya \"SBI Small Cap aur "
                    "Nippon India Small Cap ka overlap\".",
        "hi": "नमस्ते! मैं FundSense हूँ। मुझसे भारतीय म्यूचुअल फंड्स के बारे में पूछिए, जैसे: \"Parag Parikh Flexi Cap का 3 साल का "
              "CAGR क्या है?\", \"HDFC Mid Cap में 2018 से ₹5,000 की मासिक SIP\", या \"SBI Small Cap और Nippon India Small Cap का overlap\"।",
    },
    "thanks": {
        "en": "You're welcome! Ask me anything else about mutual fund returns, risk, costs, SIPs or holdings.",
        "hinglish": "Aapka swagat hai! Mutual funds ke returns, risk, cost, SIP ya holdings ke baare mein kuch aur poochna ho to poochiye.",
        "hi": "आपका स्वागत है! म्यूचुअल फंड्स के रिटर्न, जोखिम, खर्च, SIP या होल्डिंग्स के बारे में कुछ और पूछना हो तो पूछिए।",
    },
    "bye": {
        "en": "Goodbye! Come back any time you want to compare funds.",
        "hinglish": "Alvida! Jab bhi funds compare karne hon, wapas aaiye.",
        "hi": "अलविदा! जब भी फंड्स की तुलना करनी हो, वापस आइए।",
    },
}


def small_talk(text: str) -> tuple[str, str] | None:
    """(kind, language) when the whole message is a greeting, thanks or goodbye, so it skips the tools."""
    t = re.sub(r"[\s!.,?।🙏😊👋]+", " ", text.strip().lower()).strip()
    t = re.sub(r"\b(ji|sir|bhai|dost|fundsense|there|everyone|all)\b", "", t).strip()
    t = " ".join(t.split())
    for kind, rx in _SMALL_TALK.items():
        if t and rx.match(t):
            lang = "hi" if DEVANAGARI.search(t) else "hinglish" if _HINGLISH_SMALL_TALK.search(t) else "en"
            return kind, lang
    return None
