"""Small local Naive Bayes model for clarification of unrecognized messages."""
from collections import Counter
import math

TRAINING = {
    "slot": [
        "I will be home in the evening", "come in the morning please", "change delivery time",
        "kal subah ghar par milunga", "shaam ko ghar pe rahunga", "doosra din aana",
        "सुबह घर पर रहूंगा", "डिलीवरी का समय बदलना है", "शाम को घर पर मिलूंगा",
        "காலையில் வீட்டில் இருப்பேன்", "டெலிவரி நேரத்தை மாற்ற வேண்டும்",
    ],
    "address": [
        "my address has changed", "the house number is missing", "I moved to another street",
        "mera address badal gaya", "ghar ka number galat hai", "landmark alag hai",
        "मेरा पता बदल गया है", "मकान नंबर गलत है", "लैंडमार्क बदलना है",
        "என் முகவரி மாறிவிட்டது", "வீட்டு எண் தவறாக உள்ளது",
    ],
    "prepaid": [
        "can I pay digitally", "I have no cash available", "please change payment method",
        "cash nahi hai", "digital payment karna hai", "payment method badlo",
        "मेरे पास नकद नहीं है", "भुगतान का तरीका बदलें",
        "என்னிடம் பணம் இல்லை", "கட்டண முறையை மாற்றவும்",
    ],
    "rto": [
        "please send the parcel back", "I do not need the parcel", "take the shipment back",
        "parcel wapas bhejna hai", "ab nahi chahiye", "return karna hai",
        "पार्सल वापस भेजना है", "अब नहीं चाहिए", "वापस भेजें",
        "பார்சல் திரும்ப வேண்டும்", "எனக்கு தேவையில்லை",
    ],
    "other": [
        "who won the match", "tell me a movie", "what is the weather",
        "cricket score batao", "koi song sunao", "aaj mausam kaisa hai",
        "आज मौसम कैसा है", "कौन जीता", "कोई गाना बताओ",
        "இன்று வானிலை எப்படி", "ஒரு படம் சொல்லுங்கள்",
    ],
}


def features(text):
    words = ["".join(c for c in word.lower() if c.isalnum() or ord(c) > 127)
             for word in text.split()]
    words = [w for w in words if w]
    return words + ["#" + w[i:i+3] for w in words for i in range(max(0, len(w)-2))]


COUNTS = {label: Counter(f for text in examples for f in features(text))
          for label, examples in TRAINING.items()}
VOCAB = set().union(*(set(c) for c in COUNTS.values()))


def predict(text):
    fs = [f for f in features(text) if f in VOCAB]
    if len(fs) < 3:
        return None
    scores = {}
    for label, counts in COUNTS.items():
        denominator = sum(counts.values()) + len(VOCAB)
        scores[label] = sum(math.log((counts[f] + 1) / denominator) for f in fs)
    ranked = sorted(scores, key=scores.get, reverse=True)
    # The model only chooses a question. It cannot authorize a TMS write.
    if scores[ranked[0]] - scores[ranked[1]] < 2:
        return None
    return ranked[0]
