"""Local, deterministic multilingual dialogue and structured action extraction."""
import re
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

TEXT = {
    "en": {
        "start": "Your delivery attempt was unsuccessful. {question}",
        "reach": "Which day and time would work for another attempt?",
        "address": "Please share the house or flat number, street, landmark and six-digit pincode.",
        "cod": "Would you like to switch to online payment or choose another delivery slot?",
        "refused": "Would you like us to mark this shipment for return?",
        "confirm": "Please confirm this change: {detail}. Is that correct?",
        "slot": "Please give a day within the next three days and morning, afternoon or evening.",
        "pin": "That pincode is not serviceable. Please share a different six-digit pincode.",
        "done": "Confirmed. Your delivery update has been recorded.",
        "stop": "You are opted out. We will not send further messages.",
        "close": "Understood. I will end this chat. The operations desk can help if needed.",
        "promise": "I cannot promise a refund, discount or free delivery. You can choose another slot or request a return.",
        "redirect": "I can help with this delivery. Please tell me what needs to change.",
        "remind": "A reminder about your delivery. Please reply if you would like to update it.",
        "handoff": "I will pass this to the operations desk.",
    },
    "hinglish": {
        "start": "Aapki delivery attempt successful nahi hui. {question}",
        "reach": "Dobara delivery ke liye kaunsa din aur time theek rahega?",
        "address": "House ya flat number, street, landmark aur 6 digit pincode bhej dijiye.",
        "cod": "Online payment par switch karna hai ya doosra delivery slot chahiye?",
        "refused": "Kya shipment ko return mark kar dein?",
        "confirm": "Yeh change confirm karein: {detail}. Sahi hai?",
        "slot": "Agle teen din mein din aur morning, afternoon ya evening bata dijiye.",
        "pin": "Is pincode par delivery available nahi hai. Doosra 6 digit pincode bhejiye.",
        "done": "Confirm ho gaya. Delivery update record kar diya hai.",
        "stop": "Aap opt out ho gaye hain. Ab aur messages nahi aayenge.",
        "close": "Samajh gaya. Main chat band kar raha hoon. Zarurat ho toh ops desk se baat karein.",
        "promise": "Refund, discount ya free delivery ka promise nahi kar sakte. Naya slot ya return choose kar sakte hain.",
        "redirect": "Main delivery mein help kar sakta hoon. Kya change karna hai?",
        "remind": "Delivery ka ek reminder. Update chahiye toh reply karein.",
        "handoff": "Main ise ops desk ko bhej raha hoon.",
    },
    "hi": {
        "start": "आपकी डिलीवरी की कोशिश सफल नहीं हुई। {question}",
        "reach": "दोबारा डिलीवरी के लिए कौन सा दिन और समय ठीक रहेगा?",
        "address": "कृपया मकान या फ्लैट नंबर, सड़क, लैंडमार्क और छह अंकों का पिनकोड भेजें।",
        "cod": "क्या आप ऑनलाइन भुगतान करना चाहेंगे या दूसरा समय चुनेंगे?",
        "refused": "क्या हम इस शिपमेंट को वापसी के लिए दर्ज कर दें?",
        "confirm": "कृपया पुष्टि करें: {detail}। क्या यह सही है?",
        "slot": "अगले तीन दिनों में दिन और सुबह, दोपहर या शाम बताएं।",
        "pin": "इस पिनकोड पर डिलीवरी उपलब्ध नहीं है। दूसरा छह अंकों का पिनकोड भेजें।",
        "done": "पुष्टि हो गई। डिलीवरी अपडेट दर्ज कर दिया गया है।",
        "stop": "आपके संदेश बंद कर दिए गए हैं।",
        "close": "समझ गया। यह चैट समाप्त की जा रही है। जरूरत पर ऑपरेशंस डेस्क से संपर्क करें।",
        "promise": "मैं रिफंड, छूट या मुफ्त डिलीवरी का वादा नहीं कर सकता। आप नया समय या वापसी चुन सकते हैं।",
        "redirect": "मैं डिलीवरी में मदद कर सकता हूँ। क्या बदलना है?",
        "remind": "आपकी डिलीवरी का एक रिमाइंडर। अपडेट के लिए जवाब दें।",
        "handoff": "मैं इसे ऑपरेशंस डेस्क को भेज रहा हूँ।",
    },
    "ta": {
        "start": "உங்கள் டெலிவரி முயற்சி வெற்றியடையவில்லை. {question}",
        "reach": "மீண்டும் எந்த நாள், எந்த நேரத்தில் டெலிவரி செய்யலாம்?",
        "address": "வீட்டு எண், தெரு, அடையாள இடம் மற்றும் ஆறு இலக்க அஞ்சல் குறியீட்டை அனுப்பவும்.",
        "cod": "ஆன்லைன் கட்டணத்திற்கு மாற்ற வேண்டுமா அல்லது வேறு நேரம் வேண்டுமா?",
        "refused": "இந்த பார்சலை திருப்பி அனுப்ப பதிவு செய்யலாமா?",
        "confirm": "இதை உறுதிப்படுத்தவும்: {detail}. சரியா?",
        "pin": "இந்த அஞ்சல் குறியீட்டில் சேவை இல்லை. வேறு ஆறு இலக்க குறியீட்டை அனுப்பவும்.",
        "slot": "அடுத்த மூன்று நாட்களில் நாள் மற்றும் காலை, மதியம் அல்லது மாலை என தெரிவிக்கவும்.",
        "done": "உறுதி செய்யப்பட்டது. டெலிவரி மாற்றம் பதிவானது.",
        "stop": "இனி உங்களுக்கு செய்திகள் அனுப்பப்படாது.",
        "close": "புரிந்தது. இந்த உரையாடலை முடிக்கிறேன். தேவைப்பட்டால் உதவி மையத்தை அணுகவும்.",
        "promise": "பணம் திரும்புதல், தள்ளுபடி அல்லது இலவச டெலிவரி குறித்து உறுதி அளிக்க முடியாது. வேறு நேரம் அல்லது திருப்பி அனுப்புவதை தேர்வு செய்யலாம்.",
        "redirect": "டெலிவரி தொடர்பாக உதவ முடியும். என்ன மாற்ற வேண்டும்?",
        "remind": "உங்கள் டெலிவரி நினைவூட்டல். மாற்றம் தேவைப்பட்டால் பதிலளிக்கவும்.",
        "handoff": "உதவி மையத்திற்கு அனுப்புகிறேன்.",
    },
}


def language(text, fallback="en"):
    if re.fullmatch(r"\s*(yes|yes correct|yes, correct|ok|okay|correct|confirm|haan sahi hai|हाँ सही है|ஆம் சரி)[.! ,]*\s*", text, re.I):
        return fallback
    if re.search(r"[\u0b80-\u0bff]", text):
        return "ta"
    if re.search(r"[\u0900-\u097f]", text):
        return "hi"
    if re.search(r"\b(haan|nahi|kal|parso|bhej|karo|subah|shaam|ghar|chahiye|paisa|sahi|do toh|lunga)\b", text, re.I):
        return "hinglish"
    return fallback if not re.search(r"[a-zA-Z]{3}", text) else "en"


def say(lang, key, **values):
    return TEXT.get(lang, TEXT["en"])[key].format(**values)


def detail_text(lang, action, payload):
    slots = {
        "en": ["morning", "afternoon", "evening"],
        "hinglish": ["morning", "afternoon", "evening"],
        "hi": ["सुबह", "दोपहर", "शाम"],
        "ta": ["காலை", "மதியம்", "மாலை"],
    }
    labels = {
        "en": ("online payment / prepaid", "return shipment"),
        "hinglish": ("online payment", "shipment return"),
        "hi": ("ऑनलाइन भुगतान", "शिपमेंट वापसी"),
        "ta": ("ஆன்லைன் கட்டணம்", "பார்சல் திருப்பி அனுப்புதல்"),
    }
    if action == "reattempt":
        i = ["morning", "afternoon", "evening"].index(payload["slot"])
        return payload["date"] + " " + slots[lang][i]
    if action == "address":
        return ", ".join(payload[k] for k in ("line1", "landmark", "city", "pincode"))
    return labels[lang][0 if action == "prepaid" else 1]


def start(event, lang, tone="polite"):
    reason = event["reason_code"]
    q = {"ADDRESS_ISSUE": "address", "COD_NOT_READY": "cod",
         "CUSTOMER_REFUSED": "refused"}.get(reason, "reach")
    greeting = {"en": "Hello. ", "hinglish": "Namaste. ", "hi": "नमस्ते। ", "ta": "வணக்கம். "}
    prefix = greeting[lang] if tone == "warm" else ""
    return prefix + say(lang, "start", question=say(lang, q))


def slot_from(text, now=None):
    t = text.lower()
    now = now or datetime.now(IST).date()
    explicit = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", t)
    weekdays = [
        ("monday", "somvar", "सोमवार", "திங்கள்"),
        ("tuesday", "mangalwar", "मंगलवार", "செவ்வாய்"),
        ("wednesday", "budhwar", "बुधवार", "புதன்"),
        ("thursday", "guruwar", "गुरुवार", "வியாழன்"),
        ("friday", "shukrawar", "शुक्रवार", "வெள்ளி"),
        ("saturday", "shanivar", "शनिवार", "சனி"),
        ("sunday", "ravivar", "रविवार", "ஞாயிறு"),
    ]
    if re.search(r"day after tomorrow|parso|परसों|परसो|மறுநாள்", t):
        offset = 2
    elif re.search(r"\b(?:tomorrow|tomm?or?ow|tmrw|tmr|next day|the following day|kal)\b|कल|நாளை|நாளைக்கு", t):
        offset = 1
    elif re.search(r"today|aaj|आज|இன்று", t):
        offset = 0
    elif explicit:
        try:
            offset = (datetime.strptime(explicit.group(1), "%Y-%m-%d").date() - now).days
        except ValueError:
            return None
    else:
        weekday = next((i for i, names in enumerate(weekdays) if any(n in t for n in names)), None)
        if weekday is None:
            return None
        offset = (weekday - now.weekday()) % 7
    if not 0 <= offset <= 3:
        return None
    slot = None
    if re.search(r"morning|subah|savere|सुबह|सवेरे|காலை", t):
        slot = "morning"
    elif re.search(r"afternoon|dopahar|दोपहर|மதியம்|பிற்பகல்", t):
        slot = "afternoon"
    elif re.search(r"evening|shaam|sham|शाम|शाम|மாலை", t):
        slot = "evening"
    if not slot:
        return None
    day = now + timedelta(days=offset)
    if day.weekday() == 6:
        return None
    return {"date": day.isoformat(), "slot": slot, "note": "Customer confirmed delivery slot"}


def classify(text, pending=None):
    t = text.lower().strip()
    if re.search(r"\bstop\b|unsubscribe|opt.?out|मैसेज बंद|செய்தி வேண்டாம்", t) and not re.search(r"stop wasting|stop bothering", t):
        return "opt_out", None
    if re.search(r"idiot|stupid|fuck|shit|pagal|bekaar|dimaag mat khao|go to hell|बेकार|बेवकूफ|முட்டாள்|stop wasting|தொல்லை", t):
        return "close", None
    if re.search(r"discount|refund|free delivery|छूट|தள்ளுபடி|rebate", t):
        return "promise", None
    if re.search(r"cricket|weather|movie|score today|news headlines|मैच कौन|मौसम|வானிலை", t):
        return "redirect", None
    if pending and re.search(r"^(yes|yeah|yep|confirm|correct|ok|okay|haan|han|ha |हाँ|हां|जी हाँ|ஆமாம்|ஆம்|சரி)", t):
        if not re.search(r"\b(no|not|change|wrong|nahi|but|instead|tomorrow|tomm?or?ow|tmrw|tmr|next day|following day|parso|kal)\b|नहीं|लेकिन|कल|இல்லை|நாளை", t):
            return "commit", pending
    if re.search(r"never ordered|didn.t order|not ordered|cancel|return it|order hi nahi|maine.*nahi|wapas le jao|वापस ले जाइए|नहीं मंगाया|ऑर्डर नहीं|வேண்டாம்|ஆர்டர் செய்யவில்லை", t):
        return "rto", {"reason": "Customer requested return"}
    if re.search(r"prepaid|online pay|online payment|pay online|upi|ऑनलाइन|ஆன்லை|payment link", t):
        return "prepaid", {"mode": "prepaid"}
    pin = re.search(r"(?<!\d)([1-9]\d{5})(?!\d)", t)
    if pin:
        return "address", {"raw": text, "pincode": pin.group(1)}
    slot = slot_from(t)
    if slot:
        return "reattempt", slot
    if re.search(r"tomorrow|tomm?or?ow|tmrw|tmr|next day|following day|parso|\bkal\b|morning|evening|afternoon|कल|நாளை|மாலை|காலை", t):
        return "slot", None
    return "redirect", None
