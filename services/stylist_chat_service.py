"""General local Fashion & Dress Voice Stylist brain (zero external API keys required).

Handles:
  - Live weather & outfit advice for ANY mentioned city (e.g. "weather in Delhi", "Goa rain")
  - Real closet-aware queries ("what should I wear today", "do I have a black shirt", "laundry")
  - General colour pairing & harmony ("what matches olive pants", "what goes with navy")
  - Men's & Women's Western + Indian ethnic styling (kurta, saree, lehenga, blazer, jeans, etc.)
  - Occasion dressing (wedding, sangeet, haldi, festive, party, date, office, interview, college, gym, travel, beach)
  - Fabric care, washing, ironing, stain removal, shrinkage, layering, fit & capsule tips
  - Quick navigation commands ("open my closet", "add clothes", "open planner", etc.)

Clean punctuation only (zero em-dashes).
"""

from __future__ import annotations

import re
from typing import Any

from services.recommendation_service import recommend_outfits
from services.weather_service import get_current_weather

# Navigation intents
_NAV_RULES: list[tuple[str, str, str]] = [
    (r"(add|upload|new)\s+(cloth|clothes|dress|shirt|item|photo)|\bopen camera\b|\btake photo\b", "/upload", "Opening Add Clothes. Tap Take photo or Choose photo."),
    (r"\b(open|show|go to|view)\b.*\b(closet|wardrobe)\b", "/wardrobe", "Opening My Closet."),
    (r"\b(open|show|go to|view)\b.*\b(saved|lookbook)\b", "/lookbooks", "Opening Saved Looks."),
    (r"\b(open|show|go to|view)\b.*\b(planner|calendar)\b", "/planner", "Opening Planner."),
    (r"\b(open|show|go to|view)\b.*\b(packing|trip)\b", "/packing", "Opening Trip Packing."),
    (r"\b(open|show|go to|view)\b.*\b(insight|analytics|history)\b", "/insights", "Opening Insights."),
    (r"\b(open|show|go to|view)\b.*\b(health|sustainability|audit)\b", "/closet-health", "Opening Closet Health."),
    (r"\b(open|show|go to|view)\b.*\b(setting)\b", "/settings", "Opening Settings."),
    (r"\b(open|show|go to|view)\b.*\b(profile)\b", "/profile", "Opening your Profile."),
    (r"\b(open|show|go to|view)\b.*\b(studio|outfits page)\b", "/studio", "Opening Outfit Studio."),
]

# General colour pairing guide
_COLOUR_PAIRINGS: dict[str, str] = {
    "black": "Black pairs effortlessly with white, grey, beige, camel, denim, olive, burgundy, red, and blush.",
    "white": "White matches everything. Try navy, denim, black, olive, beige, sage, burgundy, or pastels for a clean look.",
    "grey": "Grey works great with black, white, navy, blush, burgundy, forest green, and mustard.",
    "gray": "Grey works great with black, white, navy, blush, burgundy, forest green, and mustard.",
    "charcoal": "Charcoal shines with crisp white, ivory, sky blue, blush, olive, burgundy, or tan leather.",
    "navy": "Navy looks sharp with white, beige, camel, khaki, grey, sky blue, burgundy, and coral.",
    "blue": "Blue pairs well with white, grey, beige, khaki, camel, black, and soft mustard.",
    "sky blue": "Sky blue goes beautifully with white, navy, charcoal, beige, tan, and soft grey.",
    "denim": "Denim loves white, black, grey, olive, rust, camel, burgundy, and stripes.",
    "beige": "Beige looks refined with white, ivory, black, navy, olive, brown, denim, and burgundy.",
    "cream": "Cream pairs softly with camel, brown, sage, olive, navy, denim, and blush.",
    "ivory": "Ivory matches gold accents, burgundy, sage, navy, camel, emerald, and charcoal.",
    "brown": "Brown goes well with cream, beige, ivory, denim, olive, sky blue, rust, and white.",
    "camel": "Camel pairs beautifully with white, black, navy, charcoal, ivory, and dark denim.",
    "olive": "Olive pairs best with white, cream, black, beige, denim, mustard, burgundy, and brown.",
    "green": "Green balances nicely with white, cream, beige, black, denim, brown, and navy.",
    "sage": "Sage feels calm with white, ivory, beige, tan, denim, charcoal, and blush.",
    "red": "Red pops cleanly against black, white, navy, denim, grey, and warm camel.",
    "maroon": "Maroon pairs richly with cream, beige, ivory, gold, charcoal, navy, and black.",
    "burgundy": "Burgundy works wonderfully with cream, camel, charcoal, navy, black, blush, and denim.",
    "pink": "Pink matches white, grey, denim, navy, ivory, beige, and soft olive.",
    "blush": "Blush pairs softly with charcoal, ivory, cream, navy, white, grey, and camel.",
    "yellow": "Yellow looks fresh with navy, white, denim, grey, charcoal, and olive.",
    "mustard": "Mustard pairs well with navy, olive, dark denim, black, cream, and maroon.",
    "orange": "Orange balances nicely with white, denim, navy, cream, olive, and dark brown.",
    "coral": "Coral loves white, navy, denim, beige, soft teal, and warm gold.",
    "purple": "Purple matches black, white, grey, silver, cream, blush, and dark denim.",
    "plum": "Plum shines with ivory, beige, charcoal, blush, grey, silver, and black.",
    "teal": "Teal pairs well with white, cream, beige, navy, mustard, coral, and dark brown.",
}

# General fashion, occasion, garment & care knowledge base (care/fabric checked before garment styling!)
_STYLE_KNOWLEDGE: list[tuple[tuple[str, ...], str]] = [
    (("wash", "laundry", "stain", "iron", "steam", "shrink", "bleed", "dry clean", "care"), "Sort darks, whites, and bright colours before washing in cold water to prevent fading and shrinking. Blot stains gently instead of rubbing, air-dry delicates, and dry clean silk or wool."),
    (("cotton", "linen", "silk", "wool", "polyester", "fabric", "material"), "Cotton and linen breathe best in warm weather. Wool and fleece trap warmth in winter. Silk shines for festive wear and prefers gentle hand-wash or dry clean."),
    (("saree", "sari"), "For a saree, match a contrasting or metallic blouse for festive looks, or a crisp monochrome blouse for modern elegance. Balance heavy borders with minimal jewellery."),
    (("lehenga",), "Pair a heavily embroidered lehenga with a lighter, sheer dupatta and one statement accessory. Warm tones suit evening events, while pastels shine in daytime."),
    (("kurta", "kurti", "shalwar", "salwar", "ethnic"), "Style a kurta or kurti with straight trousers, palazzos, or dark jeans for smart Indo-western flair. Add a neutral stole or embroidered juttis to elevate it."),
    (("sherwani", "bandhgala", "nehru jacket"), "Balance a structured sherwani or Nehru jacket with crisp ivory or dark churidar bottoms, pocket square, and clean loafers or mojaris."),
    (("wedding", "reception", "marriage", "baraat"), "For weddings, opt for rich fabrics like silk, brocade, or tailored suiting in jewel tones or classic ivory. Avoid wearing plain white to Western weddings unless requested."),
    (("haldi", "mehndi", "sangeet", "festive", "diwali", "eid"), "Choose breathable bright yellow, marigold, green, or jewel hues for festive events. Pair embroidered pieces with comfortable footwear since you will be on your feet."),
    (("interview", "job interview"), "Wear well-fitted, wrinkle-free neutrals like navy, charcoal, white, or light blue. Closed-toe shoes, subtle jewellery, and crisp grooming make the strongest impression."),
    (("office", "workwear", "corporate", "business", "presentation", "formal"), "Stick to tailored trousers or structured dresses paired with crisp shirts, blouses, or a blazer. Keep palettes calm and polish shoes to tie the whole look together."),
    (("date", "dinner", "romantic"), "Go for one fitted hero piece (like a dark shirt, slip dress, or sharp blazer) with clean shoes and a subtle scent. Confidence and comfort beat over-dressing."),
    (("party", "club", "night out", "birthday", "cocktail"), "Dark monochrome, satin, metallic accents, or a sharp jacket over a fitted top work effortlessly after sunset. Keep at least one element sleek and understated."),
    (("college", "campus", "university", "class"), "Build effortless campus outfits from comfortable cotton tees, relaxed shirts, jeans, or chinos plus clean sneakers. Layer with an overshirt or denim jacket for AC rooms."),
    (("gym", "workout", "fitness", "running", "jogging", "yoga"), "Wear moisture-wicking polyester or nylon blends instead of cotton so sweat dries quickly, and choose supportive athletic shoes matched to your workout."),
    (("travel", "airport", "flight", "road trip"), "Pick stretchy, breathable layers like joggers or soft jeans, a cotton tee, a light jacket for cold cabins, and easy slip-on sneakers."),
    (("beach", "vacation", "resort", "holiday", "summer trip"), "Pack airy linen or cotton shirts, flowy dresses, shorts, sunglasses, and comfortable sandals. Light colours like white, beige, and sky blue reflect heat."),
    (("brunch", "coffee", "day outing", "casual"), "Smart-casual works best: relaxed trousers or jeans, a crisp tee or airy shirt, light neutral layers, and spotless everyday sneakers or loafers."),
    (("rain", "rainy", "monsoon", "umbrella"), "Choose quick-dry fabrics, darker bottoms that hide splashes, cropped hems, and water-resistant footwear. Skip suede, long trailing hems, and silk in heavy rain."),
    (("winter", "chilly", "freezing", "cold weather", "snow"), "Layer using the three-step rule: a breathable base tee, a warm knit or fleece mid-layer, and a windproof jacket or coat outside."),
    (("summer", "humid", "sweat", "heat", "hot weather"), "Stick to loose-fitting 100% cotton, linen, or rayon in lighter colours. Avoid heavy polyester and tight dark layers in peak afternoon heat."),
    (("blazer", "suit", "coat"), "A well-fitted blazer instantly upgrades a plain tee and jeans. Make sure the shoulder seam sits cleanly on your shoulder bone and the sleeves show a hint of cuff."),
    (("jeans", "denim"), "Dark indigo and black jeans look sharpest and work for smart-casual. Wash them inside out in cold water and air dry to keep their colour and fit."),
    (("trouser", "chino", "pant"), "Aim for a slight break above your shoes on tailored trousers. Neutrals like navy, charcoal, beige, and olive cover almost every weekly outfit."),
    (("dress", "maxi", "midi", "skirt"), "Balance flowy skirts or dresses with a fitted top or waist belt to define shape. Pair midi lengths with clean flats, loafers, or low heels."),
    (("shirt", "t-shirt", "tshirt", "tee", "polo"), "The best rule is shoulder fit first. A tucked crisp shirt looks polished for meetings, while a clean crewneck tee layered under an open overshirt feels modern."),
    (("shoe", "footwear", "sneaker", "loafer", "heel", "sandal", "boot"), "Match leather belt colour roughly to leather shoes. Clean white sneakers go with almost everything casual, while loafers or heels elevate smart outfits."),
    (("watch", "belt", "sunglass", "jewel", "accessory", "bag", "handbag", "scarf"), "Follow the rule of two or three subtle accessories so your outfit feels intentional, not busy. Try matching metal tones (gold with warm tones, silver with cool tones)."),
    (("layer", "layering"), "Build layers from thinnest to thickest: fitted base tee, mid-layer shirt or sweater, then structured jacket. Mix textures like cotton with denim or knitwear for depth."),
    (("taller", "slimmer", "proportion", "body type", "fit"), "Monochrome outfits and high-waisted bottoms create a clean elongated silhouette. Good shoulder and hem fit matters more than price or brand."),
    (("capsule", "essential", "must have", "wardrobe basic"), "A strong capsule starts with white and black tees, a crisp white or light blue shirt, dark jeans, tailored neutral trousers, a versatile jacket, and clean neutral shoes."),
    (("rule of 3", "three colour", "color rule", "colour rule", "match rule"), "A great shortcut is the three-colour rule: one dominant neutral (like black, navy, or beige), one supporting tone, and one subtle accent."),
]


def _extract_city_from_weather_query(raw: str) -> str | None:
    """Extract an explicitly requested city name from phrases like 'weather in Delhi' or 'Mumbai rain'."""
    text = raw.strip()
    patterns = [
        r"(?:weather|temperature|temp|forecast|climate|rain|raining|humidity|wind|hot|cold|wear)\s+(?:in|at|for|of)\s+([a-zA-Z][a-zA-Z\s.'-]{1,36})",
        r"(?:how(?:'s| is)\s+(?:the\s+)?(?:weather|temp|temperature|climate)\s+(?:in|at|for)\s+)([a-zA-Z][a-zA-Z\s.'-]{1,36})",
        r"^([a-zA-Z][a-zA-Z\s.'-]{1,28})\s+(?:weather|temperature|temp|forecast|rain)\s*[?.!]*$",
    ]
    stop_words = {
        "today", "tomorrow", "now", "here", "my city", "this week", "outside",
        "there", "evening", "morning", "night", "winter", "summer", "monsoon",
        "spring", "autumn", "the", "a", "an", "rain", "cold", "hot",
        "how", "how is", "how is the", "what", "what is", "what is the",
    }
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if not m:
            continue
        cand = re.sub(r"\b(today|tomorrow|right now|now|please|tonight|this week|outside)\b.*$", "", m.group(1), flags=re.IGNORECASE)
        cand = cand.strip(" ?.,!'\"").strip()
        if not cand or cand.lower() in stop_words or len(cand) < 2:
            continue
        # Reject outfit words mistakenly caught after "wear in ..."
        if cand.lower() in {"office", "college", "party", "wedding", "gym", "summer", "winter", "rain", "monsoon", "casual", "formal", "black", "white", "jeans", "shirt", "dress"}:
            continue
        return cand.title()
    return None


def _weather_clothing_advice(w: dict[str, Any]) -> str:
    temp_c = float(w.get("temp_c", 22.0))
    if w.get("is_rainy"):
        return "Rain is likely, so carry an umbrella and choose quick-dry fabrics with water-resistant shoes."
    if temp_c <= 14:
        return "It feels chilly, so layer up with a warm knit or jacket."
    if temp_c <= 22:
        return "Mild and comfortable weather. A light shirt, tee, or easy layer works nicely."
    if temp_c <= 29:
        return "Warm weather. Breathable cotton or linen keeps you comfortable."
    return "Hot out. Go with loose light-coloured cotton or linen fabrics."


def answer_stylist_query(
    message: str,
    user: dict[str, Any],
    items: list[dict[str, Any]] | None = None,
    feedback_docs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Answer any dress, styling, colour, fabric, closet, or live city weather question."""
    raw = (message or "").strip()
    q = raw.lower()
    if not raw:
        return {"ok": True, "reply": "Ask me about any outfit, colour pairing, fabric, occasion, or weather in any city.", "navigate": None, "outfit": None}

    items = items or []
    unit = user.get("temp_unit", "C")

    # 1. Navigation commands
    for pat, dest, msg in _NAV_RULES:
        if re.search(pat, q):
            return {"ok": True, "reply": msg, "navigate": dest, "outfit": None}

    # 2. Greetings / Help / Thanks
    if re.fullmatch(r"(hi|hello|hey|good morning|good afternoon|good evening|hola|namaste)[!.? ]*", q):
        name = (user.get("name") or "").split()[0] or "there"
        return {
            "ok": True,
            "reply": f"Hi {name}. Ask me what to wear today, weather in any city, colour pairings, fabric care, or styling ideas for any occasion.",
            "navigate": None,
            "outfit": None,
        }
    if any(p in q for p in ("thank you", "thanks", "thank u", "awesome", "great tip")):
        return {"ok": True, "reply": "You're welcome. Ask anytime you want outfit ideas or weather checks.", "navigate": None, "outfit": None}
    if re.search(r"\b(who are you|what can you do|help)\b", q):
        return {
            "ok": True,
            "reply": "I'm your StyleNest Voice Stylist. Ask about weather in any city like Delhi or London, colour matching, occasions like weddings or interviews, fabric care, or outfits from your own closet.",
            "navigate": None,
            "outfit": None,
        }

    # 3. Live weather for ANY explicitly named city (e.g. "weather in Delhi", "Goa weather")
    asked_city = _extract_city_from_weather_query(raw)
    if asked_city:
        w = get_current_weather(asked_city, unit=unit)
        if w.get("available"):
            advice = _weather_clothing_advice(w)
            reply = f"In {w['city']}, it's {w['temp']}°{w['unit']} and {w['condition'].lower()}. {advice}"
            return {"ok": True, "reply": reply, "navigate": None, "outfit": None}
        return {
            "ok": True,
            "reply": f"I couldn't find live weather for {asked_city}. Check the spelling and try again.",
            "navigate": None,
            "outfit": None,
        }

    # 4. General weather at the user's current/saved city
    if any(w in q for w in ("weather", "temperature", "forecast", "raining", "rain today", "is it cold", "is it hot")):
        city = user.get("city") or ""
        w = get_current_weather(city, unit=unit)
        if w.get("available"):
            advice = _weather_clothing_advice(w)
            reply = f"In {w['city']}, it's {w['temp']}°{w['unit']} and {w['condition'].lower()}. {advice}"
            return {"ok": True, "reply": reply, "navigate": None, "outfit": None}
        return {"ok": True, "reply": "Set or detect your city on Home or Settings so I can check live weather.", "navigate": None, "outfit": None}

    # 5. Closet counts & inventory checks ("do I have a black shirt?", "how many clothes", "laundry")
    if any(p in q for p in ("how many", "laundry", "closet summary", "wardrobe count", "in my closet")):
        total = len(items)
        clean = sum(1 for i in items if (i.get("status") or "clean") == "clean")
        laundry = sum(1 for i in items if i.get("status") == "laundry")
        return {
            "ok": True,
            "reply": f"You have {total} {'item' if total == 1 else 'items'} in your closet: {clean} clean and {laundry} in laundry.",
            "navigate": None,
            "outfit": None,
        }

    m_have = re.search(r"do i have (?:a |an |any )?([a-z\s-]+)", q)
    if m_have:
        needle = m_have.group(1).strip(" ?.,!")
        tokens = [t for t in needle.split() if len(t) > 2]
        hits = []
        for it in items:
            hay = f"{it.get('name', '')} {it.get('color_name', '')} {it.get('category', '')}".lower()
            if tokens and all(t in hay for t in tokens):
                hits.append(it)
        if hits:
            names = ", ".join(h.get("name") or h.get("category", "item") for h in hits[:4])
            return {"ok": True, "reply": f"Yes, you have {len(hits)} matching {'item' if len(hits) == 1 else 'items'}: {names}.", "navigate": None, "outfit": None}
        return {"ok": True, "reply": f"I didn't find any {needle} in your closet yet. You can add it in Add Clothes.", "navigate": None, "outfit": None}

    # 6. Personal closet outfit recommendation ("what should I wear today", "surprise outfit", "outfit for office")
    wants_personal = bool(
        re.search(r"\b(wear today|today'?s outfit|my outfit|suggest.*outfit|recommend.*outfit|surprise|random outfit|pick.*outfit|style me)\b", q)
    )
    if wants_personal:
        occasions = ["office", "casual", "party", "college", "travel", "wedding", "festive", "gym"]
        occ = next((o for o in occasions if o in q), "casual")
        is_surprise = "surprise" in q or "random" in q
        weather = get_current_weather(user.get("city"), unit=unit)
        recs = recommend_outfits(items, occasion=occ, weather=weather, user=user, feedback_docs=feedback_docs or [], surprise=is_surprise, limit=1)
        if recs:
            top = recs[0]
            names = " with ".join(i.get("name") or i.get("category", "piece") for i in top["items"])
            tip = f" {top['ai_tip']}" if top.get("ai_tip") else ""
            outfit_payload = {
                "score": top["score"],
                "occasion": occ,
                "items": [
                    {
                        "name": i.get("name", "Garment"),
                        "thumb_url": f"/media/{i['_id']}/thumb",
                        "detail_url": f"/wardrobe/{i['_id']}",
                    }
                    for i in top["items"]
                ],
            }
            return {
                "ok": True,
                "reply": f"Try {names} for {occ} ({top['score']}% match).{tip}",
                "navigate": None,
                "outfit": outfit_payload,
            }
        # If closet is empty, seamlessly fall through to helpful general advice instead of dead-ending!
        if occ in ("office", "wedding", "party", "festive", "college", "travel", "gym"):
            for kws, ans in _STYLE_KNOWLEDGE:
                if occ in kws:
                    return {"ok": True, "reply": f"{ans} Add clothes to your closet anytime for personal picks.", "navigate": None, "outfit": None}
        return {
            "ok": True,
            "reply": "For an easy everyday look, pair a clean neutral tee or shirt with well-fitted trousers or dark jeans. Add a couple of clothes in Add Clothes for personal picks.",
            "navigate": None,
            "outfit": None,
        }

    # 7. Colour pairing & matching questions ("what goes with olive", "match navy shirt")
    asks_colour = bool(re.search(r"\b(match|matches|matching|goes with|go with|pair|pairs|wear with|combine|colour|color)\b", q))
    matched_colours = [c for c in _COLOUR_PAIRINGS if re.search(rf"\b{re.escape(c)}\b", q)]
    if asks_colour and matched_colours:
        return {"ok": True, "reply": _COLOUR_PAIRINGS[matched_colours[0]], "navigate": None, "outfit": None}
    if asks_colour and not matched_colours:
        return {
            "ok": True,
            "reply": "Start with one neutral anchor like black, white, beige, navy, or grey, then add one accent colour. Ask about any specific colour like olive, maroon, or denim.",
            "navigate": None,
            "outfit": None,
        }

    # 8. General fashion, dress, occasion, garment & care knowledge base
    for keywords, answer in _STYLE_KNOWLEDGE:
        if any(kw in q for kw in keywords):
            return {"ok": True, "reply": answer, "navigate": None, "outfit": None}

    # 9. Standalone colour mention
    if matched_colours:
        return {"ok": True, "reply": _COLOUR_PAIRINGS[matched_colours[0]], "navigate": None, "outfit": None}

    # 10. Friendly general fallback (never dead-ends!)
    return {
        "ok": True,
        "reply": "I can help with dress styling, colour matching, fabric care, occasion outfits like weddings or interviews, your closet, and live weather in any city. Try asking: What matches black jeans? or Weather in Delhi.",
        "navigate": None,
        "outfit": None,
    }
