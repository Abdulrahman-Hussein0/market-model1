import re
from flask import Flask, jsonify, request
from flask_cors import CORS

SP = {"grapes": 8, "onion": 3, "orange": 5, "potato": 4, "tomato": 10}

CR = {
    "grapes": ("العنب", 695.97, ["عنب", "grape"]),
    "onion":  ("البصل", 263.1, ["بصل", "onion"]),
    "orange": ("البرتقال", 321.23, ["برتقال", "orange"]),
    "potato": ("البطاطس", 390.6, ["بطاطس", "بطاطا", "potato"]),
    "tomato": ("الطماطم", 321.27, ["طماطم", "بندوره", "tomato"]),
}

MK = [
    ("ألمانيا", 160, 8, ["مانيا", "german"],
     {"grapes": 2309.47, "onion": 739.88, "orange": 978.49, "potato": 411.38, "tomato": 2250.74}),
    ("إيطاليا", 110, 8, ["طاليا", "ital"],
     {"grapes": 2458.34, "onion": 445.78, "orange": 787.15, "potato": 317.22, "tomato": 1292.96}),
    ("الأردن", 70, 10, ["اردن", "jordan"],
     {"orange": 764.76, "potato": 655.25}),
    ("الكويت", 120, 5, ["كويت", "kuwait"],
     {"grapes": 1175.1, "onion": 396.39, "orange": 571.57, "potato": 396.23, "tomato": 528.31}),
    ("هولندا", 160, 8, ["هولندا", "nether", "holland"],
     {"grapes": 2295.25, "onion": 566.9, "orange": 824.09, "potato": 206.57, "tomato": 1563.29}),
    ("روسيا", 180, 10, ["روسيا", "russia"],
     {"grapes": 1128.02, "onion": 347.22, "orange": 646.84, "potato": 418.79, "tomato": 1157.79}),
    ("السعودية", 80, 5, ["سعود", "saudi"],
     {"grapes": 1188.06, "onion": 275.74, "orange": 549.38, "potato": 489.71, "tomato": 432.96}),
]
NOISE = 12


def norm(s):
    s = s.lower()
    s = re.sub(r"[\u064B-\u065F]", "", s)
    s = re.sub(r"[أإآ]", "ا", s).replace("ة", "ه").replace("ى", "ي")
    return s.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))


def find_crop(t):
    return next((k for k, v in CR.items() if any(w in t for w in v[2])), None)


def find_market(t):
    return next((k for k in MK if any(w in t for w in k[3])), None)


def net(k, c, m):
    return k[4][c] * (1 - m / 100) * (1 - SP[c] / 100) * (1 - k[2] / 100) - k[1]


def exports(c, m):
    return sorted([(k[0], net(k, c, m)) for k in MK if c in k[4]], key=lambda x: -x[1])


def decide(c, m):
    ex = exports(c, m)
    loc = CR[c][1]
    best_name, best_v = ex[0]
    gap = (best_v / loc - 1) * 100
    g = round(abs(gap))
    if gap > NOISE:
        decision, text = "export", f"صدّر إلى {best_name}، أعلى {g}% من البيع في مصر."
    elif gap < -NOISE:
        decision, text = "local", f"بيع في مصر. أفضل سوق تصدير ({best_name}) أقل {g}%."
    else:
        decision, text = "close", f"الفرق صغير ({best_name} مقابل مصر، فرق {g}%). القرار حسب ظروفك."
    return ex, loc, best_name, gap, decision, text


def recommend_text(c, m):
    ex, loc, _, _, _, text = decide(c, m)
    lines = "\n".join(f"{n}: {round(v)}" for n, v in ex[:3])
    return (f"{CR[c][0]} (هامش المصدّر {m}%)\nالتوصية: {text}\n\n"
            f"السوق المحلي (مصر): {round(loc)}\n{lines}\n(دولار للطن، صافي للمزارع)")


def country_text(c, k, m):
    if c not in k[4]:
        return f"مفيش بيانات استيراد كافية لـ{CR[c][0]} في {k[0]}."
    v, loc = net(k, c, m), CR[c][1]
    gap = round(abs((v / loc - 1) * 100))
    return (f"{CR[c][0]} في {k[0]}: {round(v)} دولار للطن صافي، "
            f"مقابل {round(loc)} في مصر ({'أعلى' if v >= loc else 'أقل'} {gap}%).")


EXPLAIN = (
    "هامش المصدّر: لما المستورد يدفع سعر معين، جزء منه بيروح للتعبئة والمصدّر والوسيط، "
    "والمزارع بياخد الباقي. لو الهامش 40% يبقى المزارع بياخد 60% من السعر، "
    "وبعدها بنخصم التالف والجمارك والشحن.\n\n"
    "صافي الدولار للطن: اللي بيوصل للمزارع فعلاً بعد كل الخصومات، "
    "وده الرقم اللي بنقارنه بسعر البيع في مصر.\n\n"
    "\"التصدير أقل 31%\" معناها إن أحسن سوق تصدير بيدّيك أقل من السوق المحلي بنسبة 31%، "
    "فالأحسن تبيع في مصر.\n\n"
    "\"الفرق صغير\" معناها الفرق بين التصدير والمحلي أقل من 12%، يعني مش واضح."
)
HELP = ("اكتب اسم محصول وأقولك تبيعه فين: عنب، بصل، برتقال، بطاطس، طماطم.\n\n"
        "أمثلة:\n• أبيع الطماطم فين؟\n• برتقال هامش 30\n• عنب في السعودية\n"
        "• هامش 50 (على آخر محصول)\n• اشرح")


def bot(raw, last_crop=None, margin=40):
    t = norm(raw)
    nums = re.findall(r"\d+", t)
    if nums and 5 <= int(nums[0]) <= 90:
        margin = int(nums[0])
    crop, mk = find_crop(t), find_market(t)

    if re.search(r"(اشرح|يعني ايه|يعني اي|ايه هو|معني|هامش المصدر)", t) and not crop:
        return EXPLAIN, last_crop, margin
    if re.search(r"(مساعده|help|المحاصيل|تقدر)", t):
        return HELP, last_crop, margin
    if not crop and nums and last_crop and "هامش" in t:
        crop = last_crop
    if not crop:
        if re.search(r"(مرحبا|اهلا|السلام|هاي|hello|\bhi\b)", t):
            return "أهلاً! اسألني عن عنب أو بصل أو برتقال أو بطاطس أو طماطم، وأقولك تبيعه فين.", last_crop, margin
        if re.search(r"(شكرا|thanks)", t):
            return "العفو! لو عايز محصول تاني اكتب اسمه.", last_crop, margin
        return "مفهمتش المحصول.\n\n" + HELP, last_crop, margin

    text = country_text(crop, mk, margin) if mk else recommend_text(crop, margin)
    return text, crop, margin


app = Flask(__name__)
app.json.ensure_ascii = False
CORS(app)


@app.get("/")
def home():
    return jsonify({"status": "ok", "endpoints": ["/crops", "/recommend", "/chat"]})


@app.get("/crops")
def crops():
    return jsonify([{"key": k, "name": v[0]} for k, v in CR.items()])


@app.get("/recommend")
def recommend_api():
    crop = find_crop(norm(request.args.get("crop", "")))
    if crop is None:
        return jsonify({"error": "crop not found", "crops": list(CR.keys())}), 404
    try:
        m = min(90, max(5, int(request.args.get("margin", 40))))
    except ValueError:
        m = 40
    ex, loc, best, gap, decision, text = decide(crop, m)
    return jsonify({
        "crop": crop,
        "crop_ar": CR[crop][0],
        "margin": m,
        "decision": decision,
        "gap_pct": round(gap, 1),
        "message": text,
        "best_export_market": best,
        "local_price": round(loc),
        "markets": [{"country": n, "net_usd_ton": round(v)} for n, v in ex],
    })


@app.get("/chat")
def chat_api():
    msg = request.args.get("msg", "")
    last = request.args.get("crop") or None
    try:
        m = int(request.args.get("margin", 40))
    except ValueError:
        m = 40
    text, crop, m = bot(msg, last, m)
    return jsonify({"reply": text, "crop": crop, "margin": m})
