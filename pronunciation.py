"""Small offline lexicon for typing Hindi in Roman script."""

from functools import lru_cache
from pathlib import Path
import re


_FILES = Path(__file__).resolve().parent / "data"
_OVERRIDES = {
    "aaj":"आज", "ab":"अब", "abhi":"अभी", "aage":"आगे", "aakhir":"आख़िर",
    "aap":"आप", "aapke":"आपके", "aapko":"आपको", "aate":"आते", "accha":"अच्छा",
    "achha":"अच्छा", "acha":"अच्छा", "achhi":"अच्छी", "aise":"ऐसे", "akela":"अकेला",
    "alag":"अलग", "andar":"अंदर", "apna":"अपना", "apne":"अपने", "apni":"अपनी",
    "aur":"और", "aya":"आया", "baad":"बाद", "baare":"बारे", "baat":"बात",
    "bahar":"बाहर", "bahut":"बहुत", "baki":"बाकी", "bara":"बड़ा", "bata":"बता",
    "batata":"बताता", "batati":"बताती", "beech":"बीच", "bhi":"भी", "bilkul":"बिल्कुल",
    "bola":"बोला", "bolta":"बोलता", "chahiye":"चाहिए", "chal":"चल", "chalo":"चलो",
    "chalte":"चलते", "chota":"छोटा", "chunauti":"चुनौती", "dekha":"देखा", "dekh":"देख",
    "dekhte":"देखते", "dekhta":"देखता", "deta":"देता", "dete":"देते", "diya":"दिया",
    "dheere":"धीरे", "dono":"दोनों", "doosra":"दूसरा", "dusri":"दूसरी", "duniya":"दुनिया",
    "ek":"एक", "gaya":"गया", "gayi":"गई", "hai":"है", "h":"है", "hain":"हैं",
    "halanki":"हालाँकि", "har":"हर", "ho":"हो", "hoga":"होगा", "hona":"होना",
    "hota":"होता", "hoti":"होती", "hote":"होते", "hue":"हुए", "hua":"हुआ",
    "hui":"हुई", "hum":"हम", "hume":"हमें", "hun":"हूँ", "idhar":"इधर",
    "inhe":"इन्हें", "iska":"इसका", "iske":"इसके", "isko":"इसको", "isliye":"इसलिए",
    "ispar":"इस पर", "itna":"इतना", "itne":"इतने", "itni":"इतनी", "jab":"जब",
    "jaisa":"जैसा", "jaise":"जैसे", "jaisehi":"जैसे ही", "jata":"जाता", "jati":"जाती",
    "jahan":"जहाँ", "jaata":"जाता", "jane":"जाने", "jao":"जाओ", "jo":"जो",
    "ka":"का", "kadamb":"कदम", "kahani":"कहानी", "kaise":"कैसे", "kar":"कर",
    "karega":"करेगा", "karein":"करें", "karte":"करते", "karta":"करता", "karti":"करती",
    "karna":"करना", "karne":"करने", "karu":"करूँ", "karo":"करो", "kaun":"कौन",
    "ke":"के", "keh":"कह", "kehta":"कहता", "kehti":"कहती", "kehte":"कहते",
    "ki":"कि", "kisi":"किसी", "ko":"को", "koi":"कोई", "kuch":"कुछ",
    "khud":"खुद", "khush":"खुश", "kya":"क्या", "kyu":"क्यों", "kyun":"क्यों",
    "kyuki":"क्योंकि", "kyunki":"क्योंकि", "lagta":"लगता", "lagte":"लगते", "le":"ले",
    "lekin":"लेकिन", "leta":"लेता", "lene":"लेने", "liye":"लिए", "loud":"लाउड",
    "main":"मैं", "mai":"मैं", "mein":"में", "me":"में", "mere":"मेरे", "meri":"मेरी",
    "mera":"मेरा", "mujhe":"मुझे", "mila":"मिला", "mil":"मिल", "mod":"मोड़",
    "nahi":"नहीं", "nahin":"नहीं", "nai":"नई", "nhi":"नहीं", "naya":"नया",
    "naye":"नए", "nayi":"नई", "ne":"ने", "pal":"पल", "par":"पर", "paas":"पास",
    "parta":"पड़ता", "pe":"पे", "peeche":"पीछे", "pehla":"पहला", "pehle":"पहले",
    "pehli":"पहली", "phir":"फिर", "poora":"पूरा", "poori":"पूरी", "purana":"पुराना",
    "raha":"रहा", "rahi":"रही", "rahe":"रहे", "rakhna":"रखना", "reh":"रह",
    "sab":"सब", "sabhi":"सभी", "saath":"साथ", "sahi":"सही", "sakta":"सकता",
    "sakte":"सकते", "sakti":"सकती", "saamne":"सामने", "samne":"सामने", "samay":"समय",
    "samajh":"समझ", "se":"से", "shayad":"शायद", "shuru":"शुरू", "sirf":"सिर्फ़",
    "soch":"सोच", "spasht":"स्पष्ट", "tab":"तब", "tabhi":"तभी", "tak":"तक",
    "taaki":"ताकि", "tha":"था", "thi":"थी", "the":"थे", "tho":"तो", "to":"तो",
    "toh":"तो", "tum":"तुम", "tumhe":"तुम्हें", "tumhara":"तुम्हारा", "udhar":"उधर",
    "unhe":"उन्हें", "unke":"उनके", "us":"उस", "use":"उसे", "uska":"उसका",
    "uske":"उसके", "usne":"उसने", "upar":"ऊपर", "vaise":"वैसे", "wala":"वाला",
    "wali":"वाली", "wale":"वाले", "vo":"वो", "woh":"वो", "wo":"वो", "wah":"वह",
    "wahan":"वहाँ", "waise":"वैसे", "ya":"या", "yahan":"यहाँ", "yaha":"यहाँ",
    "yahi":"यही", "yahin":"यहीं", "ye":"ये", "yeh":"ये", "yani":"यानी",
    "zyada":"ज़्यादा", "jada":"ज़्यादा", "jyada":"ज़्यादा", "zaroor":"ज़रूर",
    "episode":"एपिसोड", "scene":"सीन", "fight":"फ़ाइट", "battle":"बैटल", "attack":"अटैक",
    "technqiue":"टेक्नीक", "technique":"टेक्नीक", "power":"पावर", "powerful":"पावरफ़ुल",
    "universe":"यूनिवर्स", "galaxy":"गैलेक्सी", "warriors":"वॉरियर्स", "warrior":"वॉरियर",
    "lord":"लॉर्ड", "lords":"लॉर्ड्स", "beast":"बीस्ट", "ancestors":"ऐन्सेस्टर्स",
    "ancestor":"ऐन्सेस्टर", "master":"मास्टर", "clan":"क्लैन", "body":"बॉडी",
    "bodies":"बॉडीज़", "divine":"डिवाइन", "strongest":"स्ट्रॉन्गेस्ट", "demon":"डीमन",
    "soul":"सोल", "guard":"गार्ड", "planet":"प्लैनेट", "space":"स्पेस",
    "voice":"वॉइस", "audio":"ऑडियो", "studio":"स्टूडियो", "script":"स्क्रिप्ट",
    "recording":"रिकॉर्डिंग", "story":"स्टोरी", "video":"वीडियो", "ending":"एंडिंग",
    "comment":"कमेंट", "like":"लाइक", "subscribe":"सब्सक्राइब", "channel":"चैनल",
}
_PHRASES = {
    "luo feng":"लुओ फेंग", "star tower":"स्टार टावर", "human clan":"ह्यूमन क्लैन",
    "duan dong river":"दुआन डोंग रिवर", "hu yan bo":"हू यान बो",
    "purple moon":"पर्पल मून", "golden horned beast":"गोल्डन हॉर्न्ड बीस्ट",
    "space beast ancestor":"स्पेस बीस्ट ऐन्सेस्टर", "babata":"बाबाता",
}


@lru_cache(maxsize=1)
def lexicon():
    result = {}
    file = _FILES/"hindi-roman.tsv"
    if file.exists():
        for line in file.read_text(encoding="utf-8").splitlines():
            cols = line.split("\t")
            if len(cols)!=3:
                continue
            native,roman,votes=cols
            if not roman.isascii() or not roman.isalpha() or not votes.isdecimal():
                continue
            total = int(votes)
            if roman not in result or total>result[roman][0]:
                result[roman] = (total,native)
    return {k:v[1] for k,v in result.items()} | _OVERRIDES


_WORD = re.compile(r"\b[A-Za-z]+(?:['’][A-Za-z]+)?\b")
_PHRASE = re.compile(r"\b(?:"+"|".join(re.escape(key) for key in sorted(_PHRASES,key=len,reverse=True))+r")\b",re.I)


def normalize(text, mode):
    text = text.replace("\r\n","\n").strip()
    if mode != "hinglish":
        return text
    text = _PHRASE.sub(lambda hit:_PHRASES[hit.group().lower()],text)
    words = lexicon()
    return _WORD.sub(lambda hit:words.get(hit.group().casefold(),hit.group()),text)
