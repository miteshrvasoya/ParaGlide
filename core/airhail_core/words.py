"""Splitting text into words in any script, plus the Hindi and Hinglish word lists.

Python's \\w leaves out combining marks, so it cuts Hindi words at every vowel sign
("बिक्री" -> "ब", "क", "र"). WORD keeps the marks with their letters.
"""

from __future__ import annotations

import re
import sys
import unicodedata


def _marks() -> str:
    """Every combining mark, as ranges for a regex character class."""
    out, start, prev = [], None, None
    for cp in range(0x300, sys.maxunicode + 1 if sys.maxunicode < 0x20000 else 0x20000):
        if unicodedata.category(chr(cp))[0] == "M":
            if start is None:
                start = cp
            prev = cp
        elif start is not None:
            out.append(f"\\U{start:08x}-\\U{prev:08x}")
            start = None
    return "".join(out) + "\u200c\u200d"       # joiners used inside Indic words


WORD_CHARS = r"\w" + _marks()
WORD = re.compile(f"[{WORD_CHARS}]+")


def words(text: str) -> list[str]:
    return WORD.findall(text or "")


def normalize(text: str) -> str:
    """One spelling per word: composed letters, 0-9 digits, straight apostrophes, and
    no commas inside numbers ("1,042" -> "1042")."""
    text = unicodedata.normalize("NFC", text or "").replace("\u2019", "'")
    text = "".join(str(unicodedata.decimal(c)) if not c.isascii() and c.isdecimal() else c
                   for c in text)
    return re.sub(r"(?<=\d),(?=\d)", "", text)


def _set(text: str) -> set[str]:
    return set(normalize(text).split())


def _map(text: str) -> dict[str, str]:
    return dict(pair.split("=") for pair in normalize(text).split())


# Small words after a noun: "Apex ke bills", "रवि को". The first group marks an owner.
POSSESSIVE = _set("ke ki ka के की का")
PARTICLES = POSSESSIVE | _set("ko mein se ne par को में से ने पर")

FILLERS = _set("""
    kholo kholiye kholna dikhao dikhaiye dikha dikhana do batao bata bataiye karo kar chahiye
    mujhe zara kripya sab saare mere
    खोलो खोलिए खोलिये खोलें खोल दिखाओ दिखाइए दिखाइये दिखाएं दिखाएँ दिखा दो दीजिए बताओ बताइए
    बताइये बताएं बता करो कर कीजिए चाहिए मुझे ज़रा जरा कृपया सभी सब सारे मेरे हमारे
""")
# Words that make a sentence a question wherever they stand.
ASKING = _set("kitna kitni kitne कितना कितनी कितने")
# "batao" (tell me) can ask for a number or a screen: try the screen first.
TELLING = _set("batao bataiye bata बताओ बताइए बताइये बताएं बता")
QUESTION = ASKING | TELLING | _set("""
    kya hui huyi hua hue hai hain tha thi ab tak abhi kul
    क्या हुई हुआ हुए है हैं था थी थे अब तक अभी कुल
""")
CHANGE = _set("""
    hatao hata hatana mitao mita bhejo bhej banao bana jodo badlo badal mat nahi nahin
    हटाओ हटा हटाइए मिटाओ मिटा मिटाइए भेजो भेज भेजिए बनाओ बना बनाइए जोड़ो जोड़ बदलो बदल रद्द मत नहीं
""")
# "<something> karo" = do <something>: the word before it is a verb.
DOING = _set("karo kar karna kardo करो कर करें कीजिए करना")
FIND = _set("dhundo dhoondo khojo khoj ढूंढो ढूँढो खोजो खोज खोजिए")

# Business words -> the English word used in most apps' screen names.
SYNONYMS = _map("""
    bikri=sales bil=invoice kharid=purchase kharidi=purchase grahak=customer bakaya=outstanding
    डैशबोर्ड=dashboard सेल्स=sales बिक्री=sales इनवॉइस=invoice इनवॉयस=invoice इन्वॉइस=invoice
    बिल=invoice चालान=invoice खरीद=purchase ख़रीद=purchase खरीदी=purchase परचेज=purchase
    सप्लायर=supplier विक्रेता=supplier ग्राहक=customer कस्टमर=customer स्टॉक=stock
    प्रोडक्ट=product उत्पाद=product रिपोर्ट=report जीएसटी=gst बकाया=outstanding ऑर्डर=order
    कंपनी=company यूज़र=user
""")
# "kal" / "कल" is left out: it means both yesterday and tomorrow.
DATES = _map("""
    aaj=today is=this pichle=last pichhle=last pichli=last mahine=month mahina=month hafte=week
    saal=year
    आज=today इस=this पिछले=last पिछली=last पिछला=last महीने=month महीना=month हफ्ते=week
    हफ़्ते=week सप्ताह=week तिमाही=quarter साल=year वर्ष=year
""")
YES = _set("haan han ha ji theek thik हाँ हां जी ठीक सही")
NO = _set("nahi nahin mat नहीं नही मत रुको रद्द")
