"""The Claude stages: topic -> research (a sourced fact sheet) -> script -> fact-check.

The script is written only from the fact sheet, and every factual beat names the facts it
uses, so the fact-check can trace each claim back to a source. Each stage saves its JSON
in the episode folder; a stage that already has its file is skipped.
"""
import json
import re

from . import channel_stats, competition, coverage, fingerprint, humanize, imagegen, llm, variety
from .config import CHAPTER_GAP, CHAPTER_HOLD, MUSIC_MOODS, NICHE, STATE, TARGET_MINUTES, WORDS_PER_MINUTE
from .episode import Episode, beat_id, ensure_ids, no_line, num, spoken

VISUALS = """Every beat has a "shot": a low-poly 3D scene where characters act it out, a moment on
the investigation board (photos, handwriting, stamps, numbers), or one of the full-screen graphics,
which sit on the same board: a money-flow diagram, a map, a timeline, a chart, a red-string web,
cash stacks, a typed document, your receipt split, the maths on a spreadsheet, a wall of headlines,
the fine print under a magnifying glass, two sides, a cash scale ladder or a blueprint. The board and the graphics carry the video; scenes are the
highlights: use a scene for a moment the viewer should watch happen (a meeting, a decision, a
confrontation, a pitch, a reaction to news, people at work in the place it happened), in the set
that fits it, and only when the people in it are doing what the line says. A line about a place, a
building, an attraction or a business (opening, closing, torn down, gone, sold) is a board beat with
a photo of it, never two people standing in a street; a scene must make sense with the sound off, and a different set from scene to scene. Put evidence on the board (real photos of real people and places, numbers, quotes), and use a
graphic where the story has that shape: a flow for how the money moves (who pays whom, who takes a
cut), a map for where things are or go, a timeline for what happened when (several dates in a row),
a chart for a number changing over time (a rise, a crash), a web for who is connected to whom, stacks
for how big one amount is next to another, a document for what a memo, contract, email or
receipt said, a split for where the viewer's own money goes (a receipt of everyday things, then each
dollar divided up), a sheet to show how a number is worked out step by step, headlines for how widely
something was reported, fineprint for the one clause in terms, a filing or a policy that matters, versus
for a claim against the record, scale for how big one huge dollar amount really is, and a blueprint
for how a place is laid out (a shelf, a store floor, a warehouse, a factory line). Give the viewer a
job: the split, the sheet and the scale turn a statistic into something they can picture. Aim for about 15% scenes (never more than one beat in five; extra scene beats are
turned into plain notes on the board, which look worse than anything you would have chosen), 45%
board and 40% graphics (each where the story has that shape; vary the kinds), mostly in runs of 2-5
beats of the same kind (consecutive beats of one kind become one continuous segment; the graphics
share one).

Variety matters: a whole episode of the same look gets dull. Vary the rhythm (a short run of graphics,
then a long run of board evidence, a scene where people act; never a strict alternating pattern),
mix the board's item types (not always a note beside a number; never two beats in a row with nothing but one note) and the graphic kinds, and give each
scene a different set and camera (many different sets across the episode). Real photos make it feel like a documentary: about half the
board beats should carry one, around """ + f"{round(TARGET_MINUTES * .86)}-{round(TARGET_MINUTES * 1.4)}" + """ in an episode, every one a different picture (never
the same photo twice). Named people, buildings, products and documents first; for everyday
things (a warehouse, a toy aisle, a factory floor, a 1950s street) a photo is good too. After a
long stretch of evidence, a board beat can add "recap": true to pull back over the whole board
(once or twice an episode, on a line that sums up).

Keep the screen moving: in every scene beat give the people something to do: 1-3 pose changes
on the words that carry the meaning, a walk in or out, a turn to face someone, a laugh. Walks
around furniture are routed automatically. The editing is automatic too: a scene beat cuts to a new
angle at each sentence or clause (every 2-3.5 s, or 3.2-5 s with one person on screen; "one_angle": true keeps one angle) and cuts to a
close insert of a prop when the narrator names it (a line saying "paid in cash" with a cash prop in
the scene). So put the props the line talks about in the scene. Background life (passers-by, shoppers,
traders, traffic) is added by the set.

Timing: anything with "on": "word" happens as the narrator says that word (use a distinctive
word from that beat's "say"); "at": 0.5 is half way through the beat.

SCENE: {"kind": "scene", "set": SET, "opts": {...}, "camera": {"preset": P, "subject": "id", "other": "id", "move": M},
        "cast": [{"id": "castId", "mark": MARK, "pose": POSE, "face": "camera" | "otherId",
                  "then": [{"on": "word", "pose": POSE}], "walk": {"to": MARK, "on": "word", "seconds": 2},
                  "laugh": {"on": "word"}}],
        "paper": [OVERLAY], "continue": true (optional: same shot continues from the previous beat, no cut),
        "detail": {"on": "word", "prop": TYPE} (optional: the insert on that word, of that prop; false: no insert)}
  SET and its MARKs (every set also has left, center, right, back_left, back_right):
    office (desk, window), boardroom (head, screen, seat_l, seat_r, near_l, near_r), store (counter, aisle),
    aisle (far), street, storefront (door), warehouse (forklift), factory (line), trading_floor (desk),
    home (sofa, sofa_l, sofa_r, tv), city (a downtown seen from the air, no people: only for a beat about a whole city or town, never as filler), map_room (corner; a floor of tiny stores, opts.lit),
    courtroom (judge, stand, table_l, table_r), vault (table; cash stacks, opts.stacks), keynote (stage, stage_l, stage_r),
    restaurant (table, counter, booth), airport (gate, window; planes take off), bank (teller, vault), car_lot (cars, office),
    data_center (aisle, far; blinking server racks), port (dock; containers and a moving crane),
    garage (bench, table, door; where a startup begins), newsroom (anchor, anchor_2, wall; a TV studio, opts.screen
    is the headline on the video wall, opts.ticker the crawl), press_conference (podium, podium_l, podium_r; reporters,
    flashing cameras, opts.sign on the backdrop; whoever is speaking or giving the statement stands at podium, never out front), interrogation (suspect, detective, door, mirror; a police room),
    lab (bench, bench_r, hood; a biotech or research lab), mansion (sofa, sofa_2, piano, window, fireplace; the founder's
    wealth), jet (seat_l, seat_r, aisle, sofa; a private jet cabin, clouds going past; people on a seat mark sit),
    concept (idea, left, right; a dark void over a glowing grid with one glowing idea in it, opts.motif: lock
    (encryption, security, a breach), chip (hardware, AI, computing), network (the internet, a platform, users),
    money (money moving, profit, a fortune), data (data, metrics, growth); opts.accent its colour. For an idea
    with no place of its own: people can stand in it and point at it, or leave it empty)
  Seats: someone at office desk, boardroom seat_l/seat_r, home sofa/sofa_l/sofa_r, restaurant table/booth,
    courtroom judge, interrogation suspect/detective, mansion sofa/sofa_2 or any jet mark with POSE sit or sit_slump sits on the seat
    (on the seat-only marks they always sit); anyone told to sit elsewhere gets a chair.
  Use the place the story is in, and move between places: a scene that stays in one set for minutes is dull.
  opts: time (day|dusk|night), accent (hex: another company's colour, see BRAND), sign (store sign text), signColor, screen (text on the
    wall screen: boardroom, keynote, trading_floor, office, newsroom), ticker (trading_floor, newsroom), products (list of hex colours),
    goods (store: what it sells, clothing (a department or fashion store) | grocery | general),
    lit / stacks (0-1, or keyframes [[seconds from the beat start, value], ...]: e.g. stores going dark)
  POSE: stand, walk, point, pitch (explaining, hands chopping the air), crossed, laugh, slump, arms_up (victory),
    head_in_hands, shrug, hands_hips, sit, sit_slump, phone (on a call), type, present (an open hand toward something),
    wave, think (hand to chin), shocked, handshake, clasp (hands folded in front: listening, waiting), behind_back,
    pockets, cheer (fist pump), count (ticking points off on a hand), facepalm, clap, nod, lean (hands on a table,
    leaning in), read. Most move by themselves (a wave waves, a clap claps, a nod nods). Change a person's pose
    on the words that call for it, and vary it: the same pose for everyone, or held all scene, looks stiff
  A cast member can hold something: "holds": "phone" | "briefcase" | "newspaper" | "coffee" | "cash" | "folder".
  "props": [{"type": TYPE, "at": MARK, "dx": 0, "dz": 0.5, "y": 0.8 (on a table), "rot": 0, "scale": 1, "color": "#hex",
    "label": "text (newspaper headline, sign)"}] puts things in the scene that the story is about. TYPE: laptop, phone,
    phone_old, briefcase, cash, money_bag, gold_bars, piggy_bank, cart, boxes, crate, newspaper, coffee, burger, dvd_stack,
    tv, trophy, easel (label "up" or "down": a chart arrow), servers, car, plane, sign
  camera preset: wide, medium (subject), close (subject), two_shot (subject + other), over_shoulder (subject seen over
    other's shoulder), low (subject), high; move: push (default), pull, pan_left, pan_right, orbit, crane_up, crane_down, still
  OVERLAY (paper over the 3D): {"type": "label", "text": "Dallas, Texas — 2000", "place": "bottom_left"}
    | {"type": "tag", "value": 50000000, "prefix": "$", "text": "The asking price", "place": "top"}
    | {"type": "counter", "from": 9094, "value": 1, "text": "stores left"} | {"type": "stamp", "text": "REJECTED"}
    | {"type": "sticky", "text": "a real quote, word for word", "by": "who said it"}
    | {"type": "checklist", "text": "optional title", "items": [{"text": "...", "on": "word", "mark": "tick" | "cross"}]}
    each with "on"/"at", "place" (top, top_left, top_right, bottom, bottom_left, bottom_right, left, right; never center: the people are there)
    and "until": "beat" (default) | "next" | "segment" | a number of beats

BOARD: {"kind": "board", "items": [ITEM, ...]}  1-3 items per beat
  ITEM: {"type": "photo", "query": "photo search (Wikimedia Commons, Flickr, Library of Congress, stock): a real named person, building, product or place, or an everyday thing",
          "alt_queries": ["broader"], "caption": "handwritten under it"}
    | {"type": "note", "text": "handwriting", "color": "red" | "blue"}
    | {"type": "stamp", "text": "BANKRUPT"} | {"type": "sticky", "text": "quote", "by": "who"}
    | {"type": "number", "value": 6.1, "prefix": "$", "suffix": "B", "decimals": 1, "label": "revenue in 2004"}
    | {"type": "dots", "count": 9094, "to": 1, "label": "9,094 stores", "close_on": "word", "final_note": "1 left. Bend, Oregon."}
    | {"type": "chart", "title": "...", "points": [["1985", 1], ["2004", 9094]], "prefix": "", "suffix": ""}
    | {"type": "timeline", "events": [["1985", "first store"], ["2010", "bankrupt"]], "focus": 1}
    | {"type": "list", "title": "...", "items": [{"text": "...", "on": "word", "mark": "tick" | "cross" | "none"}]}
    | {"type": "compare", "left": {"label": "1994", "value": "$8.4B"}, "right": {"label": "2011", "value": "$320M"}}
    | {"type": "strike", "text": "not quite."} (crosses out the previous note in the same beat)
    | {"type": "article", "source": "The Wall Street Journal", "date": "March 2019", "headline": "the real headline",
       "text": "1-3 real sentences from that article, word for word", "highlight": "the words in text that matter"}
       (a news clipping: a marker sweeps across the highlight and the camera pushes in to read it. Only real reporting
       from the fact sheet, its exact wording; the strongest evidence moments, 2-5 per episode)
    | {"type": "chapter", "number": 2, "title": "..."} | {"type": "title", "kicker": "A business documentary", "title": "..."}
  Numbers, charts, quotes and dates must come from the fact sheet.

FLOW (money-flow diagram, full screen; boxes appear and arrows draw between them with money moving along):
  {"kind": "flow", "title": "Where a $100 ticket goes",
   "nodes": [{"id": "fan", "label": "You", "icon": ICON, "value": "$100", "on": "word"}],   2-6 boxes, labels of 1-4 words
   "links": [{"from": "fan", "to": "tm", "label": "$27 in fees", "amount": 27, "on": "word"}],   1-7 arrows
   "highlight": "tm" (optional: the box the money ends up with glows at the end)}
  Boxes go left to right in the order the money moves. "amount" (a plain number) makes arrows as thick as their
  share when every arrow has one. ICON: person, people, store, factory, bank, building, government, phone, plane,
  ship, truck, card, cash, box, ticket, globe, chart, tv, cart, investor, oil, ad, app. Amounts from the fact sheet.
  Several flow beats in a row can build the picture up (the same boxes, one more arrow each beat). In a build a
  box keeps exactly the same id and label in every beat (a new figure goes in its "value"): a box renamed or
  reworded ("Smith and Jones" then "Smith, Jones") vanishes and comes back. Keep the same title too.
MAP (animated world map, full screen; the camera flies to what the beat names, pins drop, routes draw as arcs):
  {"kind": "map", "title": "optional caption",
   "places": [{"name": "Portland", "in": "Oregon", "label": "the first factory", "value": "$1.1B a year", "on": "word"}],
   "routes": [{"from": "Portland", "to": "Paris", "label": "the plan", "on": "word"}],
   "countries": [{"name": "France", "label": "optional", "on": "word"}]}
  1-6 places: real cities and towns, or a US state as a whole ("in": their country or state when the name is common;
  "Georgia" is the country unless "in" is "USA"); a site that isn't a
  town (a park, a factory, a strait, a small place) as its own "name" with "near": "the nearest city" (a place that
  can't be found is left off the map, and its routes with it). Routes (up to 4) join two of its places.
  Countries (up to 6) light up. Consecutive map beats fly from one view to the next. With no places or countries it shows the
  whole world (for "around the world" lines).

TIMELINE (index cards pinned along a strip of tape; the camera tracks along it as each date lands):
  {"kind": "timeline", "title": "optional caption",
   "events": [{"date": "1985", "text": "First store opens in Dallas", "value": "optional, e.g. $6B", "on": "word"}],
   "focus": 3 (optional: the index of the event that matters most, circled in marker)}
  2-8 events in date order, text of 2-8 words. Dates and events from the fact sheet. Consecutive timeline beats can
  add the next cards to the same strip.
CHART (a line or bar chart drawn in marker on graph paper):
  {"kind": "chart", "title": "Stores open", "style": "line" | "bars", "prefix": "$", "suffix": "B",
   "points": [{"label": "1985", "value": 1, "on": "word"}, {"label": "2004", "value": 9094}],
   "notes": [{"point": "2004", "text": "the peak", "on": "word"}], "highlight": "2004"}
  2-16 points for a line (2-8 bars), plain numbers in one unit (prefix/suffix say what it is). Every number from the
  fact sheet; no made-up in-between values. Up to 3 notes, each pinned to one of the points. A note that compares
  says with what ("2.8x 2024's", "half of 2019's"), never a bare "2.8x more".
WEB (people and companies pinned up and joined by red string, the classic investigation board):
  {"kind": "web", "title": "optional caption", "center": "madoff",
   "nodes": [{"id": "madoff", "label": "Bernie Madoff", "role": "founder", "photo": "Bernie Madoff", "on": "word"},
             {"id": "sec", "label": "SEC", "role": "regulator", "icon": ICON}],
   "links": [{"from": "sec", "to": "madoff", "label": "investigated", "on": "word"}]}
  2-7 cards (labels 1-3 words, roles 1-4 words), 1-9 strings with a 1-3 word label each, only between real
  documented connections. "photo" is a photo search for a real named person or company (as for board photos);
  without one (or when none is found) the card shows the label and an icon.
STACK (piles of cash side by side, each as tall as its amount, so the scale is felt):
  {"kind": "stack", "title": "What Marvel got vs. what it made",
   "stacks": [{"label": "Sold the rights for", "value": 225000, "text": "$225K", "on": "word"},
              {"label": "Box office since", "value": 10000000000, "text": "$10B"}]}
  2-4 stacks, "value" a plain number in US dollars, "text" how it is written on screen. Use it for a striking
  contrast between amounts (the ratio is written beside it). Amounts from the fact sheet.
DOCUMENT (a typed page that types itself in; lines can be highlighted or blacked out; a stamp can land):
  {"kind": "document", "style": "memo" | "letter" | "email" | "receipt" | "contract", "heading": "MEMORANDUM",
   "meta": [["From", "..."], ["Date", "March 2019"]],
   "lines": [{"text": "...", "mark": "highlight" | "redact", "amount": "$27", "on": "word"}],   ("amount" on receipts only)
   "total": {"label": "TOTAL", "amount": "$4.9 million", "on": "word"} (optional: the items add up to it; it lands
     last, big, counting up, and the camera pushes in on it. Use it when a list of costs or losses adds up to the
     shocking number. The total must be the real figure from the fact sheet, and the lines must add up to it),
   "stamp": "CONFIDENTIAL" (optional)}
  Up to 14 lines of at most 110 characters, amounts at most 18. It is shown as a reconstruction: every word must be quoted from, or plainly stated in, the
  fact sheet (what the memo, filing, email or terms actually said); never invent a signature, a letterhead or words
  someone didn't write. A receipt lists items with amounts (a fee breakdown, what something cost).
SPLIT (your receipt: a till receipt of everyday things prints, then each dollar of it is divided up):
  {"kind": "split", "heading": "YOUR WEEKLY SHOP", "items": [{"text": "Cereal", "amount": "$4.99", "on": "word"},
             {"text": "Everything else", "amount": "$145.01"}],
   "total": {"label": "TOTAL", "amount": "$150.00"},
   "split": {"title": "Where each dollar goes", "parts": [{"label": "The farmer", "value": 15, "text": "15¢", "on": "word"},
             {"label": "The store keeps", "value": 1.6, "text": "1.6¢"}]}}
  Amounts at most 12 characters ("$12.5B", not "$12.5 billion"), labels at most 30.
  1-8 items (typical prices, labelled as an example in the narration: "a typical weekly shop"), 2-6 parts that add up
  to the whole (cents of a dollar or percents; every share from the fact sheet). The items must add up to the total
  exactly as printed (use a last line such as "Everything else"); so must a receipt document's. Make it the viewer's money.
SHEET (the maths on a spreadsheet: rows fill in, each formula is typed in the bar and the cells it uses light up):
  {"kind": "sheet", "title": "What the store keeps",
   "rows": [{"label": "Your weekly shop", "value": "$150", "on": "word"},
            {"label": "Store's profit margin", "value": "1.6%"},
            {"label": "Store keeps", "value": "$2.40", "formula": "=B1*B2", "mark": "answer", "on": "word"}]}
  2-8 rows; labels at most 45 characters, values at most 18; column B holds the values, row 1 is the first row; a formula only uses rows above it, and its value
  must be right (work it out). Every input from the fact sheet or a clearly hypothetical example the narration names.
HEADLINES (real headlines from the sources pinned up one over another):
  {"kind": "headlines", "title": "optional caption", "items": [{"outlet": "Reuters", "text": "...", "date": "2019", "on": "word"}]}
  2-6 items; only headlines that really ran (from the fact sheet's sources), word for word, with the real outlet, at most
  110 characters each (a longer one is cut short).
FINEPRINT (a page of small print; a magnifying glass finds the one clause that matters and the camera goes in on it):
  {"kind": "fineprint", "heading": "FreshMart Plus Card Terms", "source": "FreshMart privacy policy, 2024",
   "lines": [{"text": "the sentence before it, optional"}, {"text": "the clause, word for word", "clause": true, "on": "word"}]}
  1-8 lines of at most 220 characters, quoted word for word from the real document in the fact sheet (the rest of the page is shown as
  unreadable grey). Exactly one line is the clause.
VERSUS (two sides: the claim against the record, points landing in turn, a verdict stamped between them):
  {"kind": "versus", "title": "optional", "left": "What FreshMart says", "right": "What the filings show",
   "points": [{"side": "left", "text": "3-10 words", "on": "word"}, {"side": "right", "text": "..."}],
   "verdict": {"text": "BOTH TRUE", "on": "word"}}
  2-4 points a side; both sides from the fact sheet; the verdict 1-3 words and fair.
SCALE (how big a huge dollar amount is in cash: a ladder from one $100 bill to bundles, briefcases, pallets,
  truckloads and football fields of pallets, ending on how many of the biggest it makes):
  {"kind": "scale", "amounts": [{"value": 282800000000, "text": "$282.8B", "label": "US store brands, one year", "on": "word"}]}
  One amount of at least $10,000, a plain number in US dollars, from the fact sheet. The ladder is worked out for you.
BLUEPRINT (a plan drawn in white on blueprint paper: zones, arrows between them, notes in marker):
  {"kind": "blueprint", "title": "Where the money sits on a shelf",
   "zones": [{"id": "eye", "label": "Eye level", "x": 10, "y": 18, "w": 80, "h": 10, "on": "word"}],
   "arrows": [{"from": "door", "to": "eye", "label": "your path", "on": "word"}],
   "notes": [{"zone": "eye", "text": "brands pay most here"}], "highlight": "eye"}
  2-8 zones on a 100 wide x 60 high grid (x, y the top-left corner), not overlapping; up to 6 arrows, 3 notes.
  Only layouts the fact sheet supports (how stores really place things), drawn simply.

LOOK: optionally "look" at the top of the script: midnight, sunset, noir, teal_orange, retro, clean, neon or newsroom
  (a colour grade, wall and floor palette and board surface for the whole episode). Leave it out to get one picked.
  Sets are dressed differently every episode automatically; still vary which sets you use from story to story.

BRAND: "brand" at the top of the script is the company the episode is most about and its real colours, as on its logo and
  signs: {"company": "Example Co", "colors": ["#0B6E4F", "#FFFFFF"]}, 1-3 of them, the main one first (black and white count when
  the logo has them). The marker, the highlighter, the signs and the 3D shots all take them. null when no one company
  leads the story, or you don't know its colours. In a scene, leave opts.accent out in that company's own places (they get its
  colours) and in places that belong to nobody; give it only for another company's place, in that company's real colour.

CAST: the episode's recurring people, as faceless low-poly figures recognised by colours and silhouette:
  "cast": {"id": {"name": "Real Name", "role": "...", "look": {"skin": "#hex", "shirt": "#hex", "pants": "#hex",
    "hair": "#hex", "hairStyle": "short|curly|bald|side|long|bun", "glasses": bool, "beard": bool, "tie": "#hex",
    "jacket": "#hex", "skirt": bool, "height": 0.95-1.08}}}
  Give each main person one signature colour and keep it. Unnamed people (an investor, a clerk, a judge, a news anchor) are fine too,
  listed here like the others: anyone a shot names who isn't in this cast is left out of the picture."""


def _done() -> list:
    return variety.history()   # (a history file that can't be read is no history: the same answer the rotation gets)


def _done_topics() -> list:
    return [e["topic"] for e in _done() if e.get("topic")]


# Money in another currency (a viewer can't picture 800 million kroner): the US dollar figure
# always goes with it, and titles and thumbnails show dollars only.
FOREIGN_MONEY = re.compile(
    r"[€£¥₹₩₽₺₪]|\b(?:DKK|SEK|NOK|EUR|GBP|JPY|CNY|RMB|CHF|INR|KRW|BRL|MXN|AUD|CAD|HKD|RUB|ZAR)\b|"
    r"\b\d[\d.,]*\s*(?:[MBK]|million|billion|thousand)?\s*(?:kr|DKr|SKr|NKr)\b\.?|\b(?:kroner|kronor|krone|krona|euros?|yen|yuan|renminbi|rupees?|pesos?|"
    r"francs?|marks?|deutschmarks?|lira|lire|rubles?|roubles?|reais|guilders?|pounds sterling|pesetas?)\b", re.I)


_AMOUNT_BEFORE = re.compile(r"(?:\d[\d.,]*|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|forty|fifty|sixty|seventy|"
                            r"eighty|ninety|hundred|thousand|million|billion))[\s-]*(?:million|billion|thousand)?[\s-]*$", re.I)


def foreign_money(text: str) -> bool:
    """Whether a text mentions an amount in a currency other than US dollars. ("Marks" and "Euro" alone are
    ambiguous (Marks & Spencer, the Euro Tunnel): they only count after an amount. One "mark" never does: a man's
    name, "the 2 million mark".)"""
    t = str(text or "")
    for m in FOREIGN_MONEY.finditer(t):
        w = m.group(0).lower()
        if w == "mark":
            continue
        if w in ("marks", "euro") and (not _AMOUNT_BEFORE.search(t[:m.start()]) or re.match(r"\s*(?:&|and\s+spencer)", t[m.end():], re.I)):
            continue
        return True
    return False


def needs_usd(text: str) -> bool:
    """Foreign money said without its US dollar figure alongside."""
    return foreign_money(text) and not re.search(r"\$|\bdollars?\b|\bUSD\b", str(text), re.I)


# Every title is a famous name plus one number the viewer understands at a glance.
TITLE_RULES = (
    "- Titles: the famous name (brand, company or person) plus ONE number a viewer understands at a glance, "
    "true to the fact sheet. Use money in millions or billions ('$5 Billion'), a count of things people can "
    "picture ('9,000 Stores', '3 Brothers'), or a time in the unit people think in ('in One Night', 'in 48 Hours', "
    "'in 3 Years'). Never a number the viewer has to convert or work out: no '1,000 days' (say '3 years'), no "
    "'40 months', no percentages, ratios, rates or per-unit figures, no long exact figures ('$6.3 Billion', not "
    "'$6,317,000,000'). Digits for numbers above ten. One number only. Under 60 characters. The title options "
    "follow the same rule, each with a different number or angle. Money only ever in US dollars ($): convert "
    "any other currency (no kroner, euros, pounds or yen in a title or thumbnail). Put the famous name in the first 40 characters "
    "(a phone's home feed cuts there). At most two words in capitals.\n"
    "- Thumbnail: the title and thumbnail are read together, so the thumbnail's words say what the title doesn't "
    "(the stakes, the twist, a reaction: 'OWNERS PAID', 'TOO POPULAR'), at most 3 words and none of the "
    "title's words. Its big number is the title's number, or another figure from the fact sheet, and money in it "
    "is in US dollars only ('$120M', never '800M kr' or '€50M').\n")
# Good titles are stolen: a title format that already got millions of views (a breakout's, or
# this channel's own best) is reused with our story in it, and kept while it keeps working.
STEAL = ("How to write a good title: steal it. Before writing, look at the breakout titles and this channel's own "
         "results above and pick out the title FORMATS that are proven (the frame, like 'How I Accidentally ___', "
         "'The ___ That Destroyed ___', 'Why ___ Is Secretly ___'). Most of the titles (in a list of ten, at least 7) must fill one of those "
         "proven formats with this story (a famous name and our number in the blanks, the rules above still apply); "
         "the rest may try new formats. If one of our own formats got far more views than the others, use it again. "
         "Copy the frame, never another video's topic or wording.\n")
# Title and thumbnail rules partly after yt-package in github.com/Jakeschincariol/youtube-agent-skill (MIT).

# Story structures for the outline; an episode never reuses the last two episodes' structures.
STRUCTURES = {
    "chronological": "rise, peak, the turn, and where it ended up, told in time order",
    "flashback": "open on the moment it all went wrong (or right), go back to the start, and arrive at that moment "
                 "again in the last chapters with the viewer now knowing why",
    "rivalry": "two companies or people side by side: chapters are rounds of the fight, each won by one side, "
               "ending on who won and why",
    "breakdown": "how the money really works: each chapter opens one part of the machine (where the money comes "
                 "from, what it costs, the trick nobody notices), each told through a real story, building to the "
                 "most surprising part",
    "one_decision": "built around one decision: the pressure that led to it, the room where it was made, the road "
                    "not taken, and what it cost or won",
    "investigation": "open on a number or fact that doesn't add up, then chapters follow the evidence on the board "
                     "like an investigation, until the explanation lands",
}


def _structures_allowed() -> dict:
    recent = {_word(e.get("structure")) for e in _done()[-2:]}
    return {k: v for k, v in STRUCTURES.items() if k not in recent}


_SPELLED = r"(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|hundred|thousand|million|billion|trillion)"


_FILLER = {"the", "a", "an", "of", "for", "to", "in", "on", "and", "or", "is", "are", "with", "your", "you", "my",
           "i", "this", "that", "it", "how", "what", "why"}


def thumb_problem(title: str, text: str) -> str:
    """Why the thumbnail's words don't pair with the title ('' if they do)."""
    def norm(x):   # "Subway's" counts as "subway"
        return {re.sub(r"'s$|'", "", w) for w in re.findall(r"[a-z0-9']+", x.lower())} - _FILLER
    tw, hw = norm(title), norm(str(text))
    if not hw:
        return "it has no words"
    if len(re.findall(r"[a-z0-9']+", str(text).lower())) > 3:
        return "it has more than 3 words"
    if tw & hw:
        return f"it repeats the title's words ({', '.join(sorted(tw & hw))})"
    return ""


def title_problem(title: str) -> str:
    """Why a title breaks TITLE_RULES, or '' if it doesn't (the checks code can make)."""
    title = str(title or "")
    t = title.lower()
    nums = re.findall(r"\d[\d,.]*", t)
    if not nums and not re.search(rf"\b{_SPELLED}\b", t):
        return "it has no number"
    if len(title) > 60:
        return "it is over 60 characters"
    if foreign_money(title):
        return "it gives money in another currency (titles use US dollars only)"
    if "%" in t or re.search(r"\bper(cent)?\b", t):
        return "it uses a percentage or a per-unit figure"
    if any(len(n.replace(",", "").split(".")[0]) > 6 for n in nums):
        return "it spells out a long exact figure instead of millions or billions"
    if sum(1 for w in title.split() if len(w) > 2 and w.isupper()) > 2:
        return "it has more than two words in capitals"
    if not [w for w in re.findall(r"[a-z0-9']+", t)[:3] if w not in _FILLER]:
        return "its first three words are filler: move the subject forward"
    for n, unit in re.findall(r"(\d[\d,]*)[\s-]*(minute|hour|day|week|month)s?\b", t):   # ("40 months", "a 40-Month War")
        limit = {"minute": 120, "hour": 72, "day": 14, "week": 8, "month": 24}[unit]
        if int(n.replace(",", "")) > limit:
            return f"'{n} {unit}s' makes the viewer convert; use a bigger unit"
    return ""


def _part(ans, key: str) -> list:
    """The list Claude was asked for under a key: also when it sent the list alone; [] for null or anything else."""
    v = ans.get(key) if isinstance(ans, dict) else ans
    return v if isinstance(v, list) else []


def review_coverage(result: dict, topic: str, angle: str = "") -> dict:
    """Keep only the strong videos that really tell this story (a search also returns product
    reviews, challenges, reactions and other stories) and redo the verdict (coverage.same_story)."""
    if result["verdict"] == "open" or not result["best"]:
        return result
    vids = [f"{i}. {b['title']} ({b['channel']}, {b['views']:,} views, {b['date'][:4]})" for i, b in enumerate(result["best"])]
    ans = llm.ask_json("You judge whether YouTube videos cover a documentary topic.",
                       f"Story: {topic}\n{angle}\n\nVideos from a YouTube search for it:\n" + "\n".join(vids) +
                       "\n\nWhich of these tell this same story, so a viewer who watched it wouldn't need ours? A video "
                       "on the same company or event counts even from another angle; a product review, an eating "
                       "challenge, a reaction, a news clip about something else, or a different story doesn't.\n"
                       'Reply with JSON: {"same":[indexes]}', light=True)
    return coverage.same_story(result, [i for i in _part(ans, "same") if isinstance(i, int)])


def _best(candidates: list) -> dict:
    """The best-scored candidate, as a pick (when Claude's reply names none)."""
    if not candidates:
        raise RuntimeError("No topic candidates came back to choose from")
    best = max(candidates, key=lambda c: num(c.get("score")))
    return {k: best.get(k, "") for k in ("topic", "angle", "working_title", "news_hook", "why")}


def pick_topic(ep: Episode, hint: str = "") -> dict:
    """Claude proposes candidates; each is searched on YouTube (coverage.py) and a topic a strong
    video already owns is never picked. Without a YouTube key, Claude picks on its own as before."""
    llm.STAGE["name"] = "pick_topic"
    if ep.has("topic.json"):
        return ep.load("topic.json")
    done = _done_topics()
    system = ("You are the head of development for a faceless YouTube documentary channel. Niche: " + NICHE +
              ". You pick topics that get clicked by a broad audience and keep them watching to the end.")
    brief = (f"{'The owner asked for: ' + hint + chr(10) if hint else ''}"
             f"Already made (don't repeat or closely overlap): {json.dumps(done)}\n\n"
             "Favour: something the viewer already knows and uses (a brand, an industry, a league), a surprising 'how "
             "it really makes money' or 'why only three companies control...', a big number, a clear villain or mistake, "
             "a fresh angle on a famous story (a comeback, the part nobody tells), enough documented facts and "
             "free-licensed photos to fill the episode. Avoid: obscure companies or scandals few people have heard of, "
             "narrow industries with no everyday link, and straight retellings of collapses that have been covered many "
             "times (Kodak, Enron, WeWork). Avoid: giving financial, legal or medical advice; living private "
             "individuals; anything that is mainly about violence or death.\n"
             "Favour stories with one big, easy-to-picture number (money, stores, people, a short time span); the "
             "title will be built around it.\n"
             "Every automated channel asks for this week's trending story, so those are flooded with copies. Look for "
             "stories with lasting demand that no strong long-form video has told yet: a less obvious story about a "
             "famous brand, the part of a famous story nobody covers, a story that needs real digging (court filings, "
             "annual reports, old newspapers). A news hook is a bonus, not the reason.\n"
             + channel_stats.brief())
    cand = ('{"topic":"...","angle":"the one-sentence story","why":"...","score":1-10,'
            '"search":"what a viewer would type into YouTube to find this story","working_title":"...","news_hook":"or empty"}')
    if not coverage.available():
        ans = llm.ask_json(system, brief + "Search the web, then propose 6 topics and choose the best.\n"
                           'Reply with JSON: {"candidates":[' + cand + '],"pick":{"topic":"...","angle":"...",'
                           '"working_title":"...","news_hook":"or empty"}}', web=True)
        cands = [c for c in _part(ans, "candidates") if isinstance(c, dict) and str(c.get("topic") or "").strip()]
        pick = ans.get("pick") if isinstance(ans, dict) else None
        if not isinstance(pick, dict) or not str(pick.get("topic") or "").strip():
            pick = _best(cands)
        topic = pick | {"candidates": cands}
        ep.save("topic.json", topic)
        return topic
    checked, taken, unchecked = [], [], []
    for attempt in range(2):
        avoid = (f"These were checked on YouTube and are already owned by a strong video; don't propose them or close "
                 f"variants: {json.dumps(taken)}\n" if taken else "")
        ans = llm.ask_json(system, brief + avoid + "Search the web, then propose 8 topics.\n"
                           'Reply with JSON: {"candidates":[' + cand + ']}', web=True)
        for c in _part(ans, "candidates"):
            if not isinstance(c, dict) or not str(c.get("topic") or "").strip():
                continue   # a malformed candidate (no topic): nothing to check or choose
            try:
                c["coverage"] = review_coverage(coverage.check(c.get("search") or c["topic"]), c["topic"], c.get("angle", ""))
            except Exception as e:  # a failed lookup (e.g. the daily search quota) shouldn't stop the episode
                print(f"  coverage check failed for {c['topic']!r}: {str(e)[:160]}", flush=True)
                unchecked.append(c)
                continue
            print(f"  {coverage.line(c['coverage'])}  <- {c['topic']}", flush=True)
            (taken if c["coverage"]["verdict"] == "taken" else checked).append(
                c if c["coverage"]["verdict"] != "taken" else c["topic"])
        if checked or (unchecked and not taken):
            break   # good candidates, or YouTube can't be reached: no point asking again
    if not checked and unchecked:
        # YouTube couldn't be checked (quota or outage): choose among the unchecked candidates,
        # avoiding any that were found to be taken.
        print("  WARNING: the YouTube check failed; choosing without it", flush=True)
        checked = [c | {"coverage": {"verdict": "unchecked", "demand": 0, "pile": 0, "best": []}} for c in unchecked]
    if not checked and not hint:
        raise RuntimeError("Every proposed topic is already owned by a strong YouTube video: " + json.dumps(taken))
    if not checked:  # the owner asked for this topic: go ahead, but say so
        print("  WARNING: every angle on the requested topic is already owned by a strong video", flush=True)
        checked = [c for c in _part(ans, "candidates") if isinstance(c, dict) and "coverage" in c]
    if not checked:
        raise RuntimeError("No topic candidates came back to choose from")
    ans = llm.ask_json(system, brief + "These candidates were searched on YouTube. 'coverage' says how well each is "
                       "already told: open (nothing strong in 5 years), contested (a good video exists: only choose it "
                       "with an angle clearly different from the best one listed), demand (the most views any video on "
                       "that search got), pile (recent low-view copies). Prefer open topics with high demand.\n"
                       + json.dumps(checked, ensure_ascii=False) +
                       '\nReply with JSON: {"pick":{"topic":"...","angle":"...","working_title":"...","news_hook":"or empty",'
                       '"why":"why this one, against its coverage"}}')
    pick = ans.get("pick") if isinstance(ans, dict) else None
    if not isinstance(pick, dict) or not str(pick.get("topic") or "").strip():   # no usable pick: the best-scored candidate
        pick = _best(checked)
    chosen = next((c for c in checked if c["topic"] == pick.get("topic")), None)
    if chosen is None:  # Claude reworded it: fall back to its closest candidate by name
        chosen = max(checked, key=lambda c: len(set(str(c["topic"]).lower().split()) & set(str(pick["topic"]).lower().split())))
    topic = pick | {"coverage": chosen["coverage"], "candidates": checked, "rejected_taken": taken}
    ep.save("topic.json", topic)
    return topic


def research(ep: Episode) -> dict:
    llm.STAGE["name"] = "research"
    if ep.has("research.json"):
        sheet = ep.load("research.json")
        if clean_sources(sheet):   # one written before the clean-up
            ep.save("research.json", sheet)
        return sheet
    topic = ep.load("topic.json")
    system = ("You are a documentary researcher. You only record facts you found in a source during this "
              "research, with that source's URL. Prefer primary sources (company filings, court records, "
              "official statistics) and major outlets. Never estimate or round in a way the source doesn't.")
    user = (f"Topic: {topic['topic']}\nAngle: {topic.get('angle', '')}\n\n"
            f"Research it thoroughly on the web and build the fact sheet a {TARGET_MINUTES:.0f}-minute documentary needs: the full story "
            "in order, the key numbers (revenue, stores, prices, dates), at least one numeric series that can be charted "
            "(5-12 points), real quotes with who said them, and the turning points. For every amount in a currency "
            "other than US dollars, record its US dollar value too (converted at that time's rate, rounded, saying so "
            "in the claim: 'about $120 million at the time'), so the script never has a figure viewers can't picture.\n"
            'Reply with JSON: {"summary":"...","facts":[{"id":"f1","claim":"one checkable statement",'
            '"source":"outlet or document","url":"...","date":"of the source"}],'
            '"series":[{"name":"...","unit":"...","points":[["label",number]],"source":"...","url":"..."}],'
            '"quotes":[{"text":"word for word","who":"...","year":"...","source":"...","url":"..."}],'
            '"timeline":[["year","event"]],"photo_ideas":["one subject each, a few words: a person\'s name, a building, a place, a product (no posters, logos, cover art or film stills, which are copyrighted; no \'X or Y\')"],'
            '"open_questions":["what you could not confirm"]}  Aim for 40-70 facts.\n'
            'Every "source" is only the outlet or document\'s name (with its form, period or date): it is published in the '
            'video\'s description. A note about how you read it ("secondary", "via search summary", "page returned 403") '
            'goes in that entry\'s own "source_note", never in "source".\n'
            + competition.brief(ep, for_research=True))
    sheet = llm.ask_json(system, user, max_tokens=32000, web=True)
    if not any(isinstance(f, dict) for f in _part(sheet, "facts")) or not isinstance(sheet, dict):
        print("  research: the reply had no facts; asking again", flush=True)
        sheet = llm.ask_json(system, user, max_tokens=32000, web=True)
        if not any(isinstance(f, dict) for f in _part(sheet, "facts")) or not isinstance(sheet, dict):
            raise RuntimeError("the research came back without facts")   # (kept, it would be read again by every later try)
    clean_sources(sheet)
    ep.save("research.json", sheet)
    return sheet


# A researcher's note about how a source was read, not part of its name.
_SOURCE_NOTE = re.compile(r"\bsecondary\b(?! (?:market|offering|school))|\bsearch (?:summar|result|snippet|engine)|\bvia (?:web )?search\b|\bfetched\b|"
                          r"\bnot (?:\w+ )?opened\b|\breturned (?:an? )?(?:error|[45]\d\d)\b|\b(?:http|error) ?[45]\d\d\b|\b(?:excerpt|fragment|snippet|paywall(?:ed)?)\b|"
                          r"\bas (?:extracted|summari[sz]ed)\b|\b(?:un|not )(?:verified|confirmed)\b|\bcould ?n[o'’]t\b|\bon page$", re.I)


_SEARCHED = re.compile(r"(?:\b(?:read )?via (?:web )?search(?:[- ]results?)?(?: summar(?:y|ies))?(?: of the \w+)?|"
                       r"\bsearch(?:[- ]results?)? summary of(?: coverage (?:of|around))?)(?=\W|$)", re.I)


def clean_source(name: str) -> tuple:
    """(the source's name as published, the working notes taken out of it): "10-K (FY2023; via search summary)" is
    "10-K (FY2023)" and "via search summary"."""
    notes = []

    def keep(text):
        parts = [p.strip() for p in text.split(";")]
        notes.extend(p for p in parts if _SOURCE_NOTE.search(p))
        return "; ".join(p for p in parts if p and not _SOURCE_NOTE.search(p))

    def bracket(m):
        inner = keep(m.group(2))
        return f"{m.group(1)}{inner}{m.group(3)}" if inner else ""
    name = _SEARCHED.sub(lambda m: notes.append(m.group(0)) or "", str(name))   # (what it is a summary of stays)
    out = re.sub(r"([(\[])([^()\[\]]*)([)\]])", bracket, name)
    first, *rest = re.split(r"(\s*;\s+|\s+[-–—]\s+)", out)   # "The Paper; via search summary": the name itself always stays
    for sep, part in zip(rest[::2], rest[1::2]):
        if _SOURCE_NOTE.search(part):
            notes.append(part.strip())
        else:
            first += sep + part
    return re.sub(r"\s+([,;.)])", r"\1", " ".join(first.split())).strip(" ,;"), "; ".join(notes)


def clean_sources(sheet) -> bool:
    """The fact sheet's source names without working notes (kept beside them as "source_note"). Whether any changed."""
    changed = False
    for key in ("facts", "quotes", "series"):
        for x in _part(sheet, key):
            if isinstance(x, dict) and isinstance(x.get("source"), str):
                name, note = clean_source(x["source"])
                if note and name:
                    x["source"], x["source_note"], changed = name, "; ".join(n for n in (x.get("source_note"), note) if n), True
    return changed


SCRIPT_SYSTEM = ("You are an expert faceless YouTube scriptwriter. You write complete scripts for a faceless documentary "
                 "channel about business and money: a powerful hook in the first five seconds, engaging storytelling, "
                 "scene-by-scene visual directions, on-screen text, editing instructions, and a compelling ending. The voice is "
                 "a calm, sharp storyteller: concrete, specific, a little wry, never hype. You tell what happened and why; "
                 "you never give financial advice. Every episode must feel written for its own story: no stock phrases "
                 "('in today's video', 'let's dive in', 'buckle up', 'but here's the thing', 'little did they know'), "
                 "no recap filler, no fake suspense. You only state facts that are in the fact sheet.")
# Plain words: the viewer is anyone, not an analyst (episode 7's script read like an earnings call).
PLAIN = ("- Plain words, for a viewer with no business background: say it the way you'd explain it to a smart "
         "friend over dinner. Everyday words over business words: 'sales' not 'revenue', 'profit' or 'what it "
         "kept' not 'net earnings' or 'the bottom line', 'what the goods cost the store' not 'merchandise costs' or "
         "'gross margin', 'the year' not 'fiscal 2024', 'brands' not 'manufacturers or producers'. When the story "
         "needs a real term (slotting fees), name it once and explain it in the same breath with a picture anyone "
         "gets ('a fee just to get onto the shelf, like rent for shelf space'), then use that one term only. Never "
         "two new terms in one beat.\n"
         "- Few numbers, and only ones that hit: at most one number in a sentence and two in a beat, rounded the way "
         "people talk ('about twenty seven hundred stores', 'under two cents of every dollar', not 'two thousand six "
         "hundred and ninety seven' or 'one point eight percent'; the exact figure can go on screen). Turn a number into something people can feel (cents of a "
         "dollar, how many stadiums, how many years of salary). Never read out a run of figures year by year: show "
         "them on a chart and say the one thing they show ('profits barely moved for a decade'). Exact dates only "
         "when the date matters ('in two thousand one', not 'on February twentieth, two thousand one').\n"
         "- No talk about the sources in the narration ('according to trade press reports of a study', 'our own "
         "calculation', 'from a secondary source', 'our sources skip two years'): say what happened; who said or "
         "found it only when that is part of the story ('the government looked into it').\n")
# Editing instructions per beat, which the renderer follows (segments.py / render.py).
EDIT = ('- Editing instructions: give a beat an "edit" when the cut matters: {"transition": "whip" (a fast whip pan '
        'into this beat: a change of place or a big turn) | "rewind" (a tape rewinding back to the year this beat '
        'is about, with a date counter: when the story jumps back in time; add "to": "1995") | "cut" (a hard cut, the default), "music": "drop" (the music '
        'cuts out under this beat: a shock or a sober fact) | "swell" (the music lifts: a triumph or a reveal), '
        '"pause": 0.6 (seconds of silence after this beat, to let a line land; use rarely)}.\n')
EAR = ("- Write for the ear, for a narrator who sounds engaged: vary sentence length, land key facts in short "
       "sentences ('The bank said no.'), use contrast and the occasional real question, and put commas and "
       "full stops where a narrator would breathe or pause for effect. No dashes, no parentheses, no abbreviations.\n"
       "- Spell numbers the way a narrator says them ('five point nine billion dollars').\n"
       + PLAIN +
       "- Money in any other currency always comes with its US dollar value in the same sentence ('eight hundred "
       "million kroner, about a hundred and twenty million dollars'), from the fact sheet's conversion. On screen "
       "the dollar figure leads ('$120M', prefix '$') with the original currency in the label if it matters.\n")


def chapter_range(minutes: float) -> tuple:
    """(fewest, most) chapters after the cold open for an episode this long: each runs about two to three minutes, long
    enough to get into (an 8-minute episode had six, and was on its third by the third minute)."""
    few = max(3, round(minutes / 2.8))
    return few, max(few, round(minutes / 2))


def words_for(minutes: float, chapters: int) -> int:
    """The spoken words that make a video this long: its cards (title, one per chapter, the closing one) are silent, and
    left out of the sum they put an 8-minute episode over nine. Ten seconds over, never just under (8 minutes is what
    mid-roll ads need)."""
    from .shots import END_PAUSE, OUTRO_SECONDS
    silent = 3.5 + chapters * (CHAPTER_HOLD + CHAPTER_GAP) + END_PAUSE + OUTRO_SECONDS
    return int(max(.6 * minutes, minutes + (10 - silent) / 60) * WORDS_PER_MINUTE)


def merge_chapters(out: dict, most: int) -> None:
    """At most `most` chapters after the cold open: the two neighbours with the fewest words become one, as often as it
    takes. The corner device's readings follow their chapters."""
    chs = out["chapters"]
    while len(chs) - 1 > most:
        w = [num(c.get("words"), 250) for c in chs]
        k = min(range(1, len(chs) - 1), key=lambda i: w[i] + w[i + 1])
        a, b = chs[k], chs.pop(k + 1)
        a["summary"] = " Then, in the same chapter: ".join(str(c["summary"]) for c in (a, b) if c.get("summary"))
        a["words"] = w[k] + w[k + 1]
        for key in ("facts", "sets"):
            a[key] = list(dict.fromkeys(str(x) for c in (a, b) for x in (c.get(key) if isinstance(c.get(key), list) else [])))
        if b.get("medium") and not a.get("medium"):
            a["medium"] = b["medium"]
        dev = out.get("device")
        stops = [s for s in _part(dev, "stops") if isinstance(s, dict)] if isinstance(dev, dict) else []
        for s in stops:
            n = int(num(s.get("chapter"), -1))
            s["chapter"] = n - 1 if n > k else n
        if stops:   # (one reading a chapter: where two chapters met, the later one)
            dev["stops"] = list({s["chapter"]: s for s in stops}.values())


def script(ep: Episode, theme: str = "", outline_only: bool = False) -> dict:
    """Written in two steps so long episodes stay coherent: an outline (cast,
    chapters, which facts go where, how long each runs), then each chapter on its own, with the
    end of the previous chapter for continuity. Saved after every chapter, so a failed run resumes."""
    llm.STAGE["name"] = "script"
    if ep.has("script.json") and not ep.load("script.json").get("_writing"):
        return ep.load("script.json")
    topic, sheet = ep.load("topic.json"), ep.load("research.json")
    few, most = chapter_range(TARGET_MINUTES)
    words = words_for(TARGET_MINUTES, most)
    facts = json.dumps(sheet, ensure_ascii=False)
    if ep.has("script.json"):
        out = ep.load("script.json")
    else:
        allowed = _structures_allowed()
        recent_titles = [e["title"] for e in _done()[-5:]]
        user = (f"Topic: {topic['topic']}\nAngle: {topic.get('angle', '')}\n\nFact sheet:\n{facts}\n\n"
                f"Plan an episode of about {words} spoken words (about {TARGET_MINUTES:.0f} minutes).\n"
                "- The hook: the very first line (about five seconds, at most 16 words) says the title and thumbnail's "
                "claim straight out, in plain words, and promises the explanation: the viewer clicked 'Tether is a scam', so "
                "the video opens 'Tether is a scam, and I'm going to show you why.' Never open on something else (a "
                "scene-setting moment, a side fact, background), even something interesting: until the click is confirmed "
                "the viewer is deciding whether to leave. No greeting, no channel name, no 'in this video'.\n"
                "- Chapter 0 is the cold open (title 'Intro'), about 20-25 seconds and three spoken lines, no more: the hook "
                "(the expectation met), then at once a line that exceeds it, a specific extra the story really delivers "
                "later that they didn't click for ('But the scam isn't the strangest part: ...'), then the central "
                "question, and straight to the title. No background, no scene-setting and no framing device ('so we will "
                "read the file the way an investigator would', 'let's open the case') before or between those three: "
                "a fourth line makes the story feel already started before the title.\n"
                "- The structure: choose the one of these that tells this story best, and shape the chapters to it "
                "(the recent episodes used the others, so every episode feels different; it starts after the cold open, which "
                "always keeps the shape above):\n"
                + "".join(f"  {k}: {v}\n" for k, v in allowed.items())
                + f"- Then {few}-{most} chapters (no more) of engaging storytelling in that structure, each two to three minutes "
                "long: real people, stakes and turns, building to the decisive moment. A chapter is a whole part of the story with "
                "several scenes and turns inside it, not one point: join small ones. Each chapter ends on an open question or a turn that pulls into the next.\n"
                "- A compelling ending that winds down over the last chapter's final 3-4 beats rather than stopping on one "
                "line: pay off the hook's question, step back to what it all meant (for the people in it, and for the "
                "viewer), then close on one striking final image or line that stays with the viewer. No 'thanks for "
                "watching', no request to subscribe.\n"
                "- Give each chapter its share of the words, the facts it uses, and the one or two moments in it worth "
                "a 3D scene and the places they happen in (its \"sets\", from the SETs below; varied across the episode; most of "
                "every chapter is board evidence and graphics).\n"
                + TITLE_RULES
                + (f"  Recent titles (don't reuse their wording): {json.dumps(recent_titles, ensure_ascii=False)}\n" if recent_titles else "")
                + _worn_words()
                + competition.brief(ep)
                + channel_stats.brief()
                + STEAL
                + variety.outline_brief(ep.slug)
                + f"\n{VISUALS}\n\n"
                'Reply with JSON: {"structure":"' + "|".join(allowed) + '",'
                '"title":"final YouTube title","title_options":["3 alternatives"],'
                '"thumbnail":{"text":"1-3 punchy words","number":"the title\'s number, short, like $5B","photo_query":"...",'
                '"color":"optional #hex accent for the number","side":"optional left|right: where the words go"},'
                '"description_hook":"2 sentences for the top of the description","tags":["10-15 tags"],'
                '"hashtags":["2 hashtags without #, in CamelCase: the brand or person, then the kind of story, e.g. Subway, BusinessDocumentary"],'
                '"music_mood":"' + "|".join(MUSIC_MOODS) + '","look":"optional","brand":{"company":"...","colors":["#main","#second"]} or null,"cast":{...},"hook":"the five-second first line",'
                '"ending":"how the last chapter pays off the hook and the final image",'
                '"chapters":[{"title":"...","summary":"what happens and the turn at the end","words":' + str(round(words / most / 10) * 10) + ','
                '"music_mood":"the music under this chapter, one of: ' + "; ".join(f"{k} ({v})" for k, v in MUSIC_MOODS.items()) + '. Chapters that share a mood share one track, so change it only when the story\'s feeling really changes",'
                '"facts":["f1"],"sets":["office","street"]}]}')
        plan = lambda: _tidy_plan(llm.ask_json(SCRIPT_SYSTEM, user, max_tokens=24000, plan=True), least=MIN_CHAPTERS)
        try:
            out = plan()
        except RuntimeError as e:
            if "outline" not in str(e):   # (Claude can't be reached)
                raise
            print(f"  {e}; asking again", flush=True)
            out = plan()
        others = [e for e in _done() if e.get("slug") != ep.slug]   # a redo of this episode is not a repeat
        why = fingerprint.too_close_plan(out, others)
        if why:   # a plan that repeats the last episode's choices is sent back once
            print(f"  plan too close to a recent episode: {why}; planning again", flush=True)
            try:
                again = _tidy_plan(llm.ask_json(SCRIPT_SYSTEM, user + f"\n\nYour plan was sent back: {why}. Plan the episode again and "
                                     "choose differently there (format, delivery, hook type, intro and ending types), "
                                     "everything else as before. Same JSON shape.", max_tokens=24000, plan=True))
                if len(again["chapters"]) >= MIN_CHAPTERS and not fingerprint.too_close_plan(again, others):
                    out = again
                else:
                    print("  the second plan was no better; keeping the first", flush=True)
            except Exception as e:
                print(f"  planning again failed ({str(e)[:120]}); keeping the first plan", flush=True)
        if len(out["chapters"]) - 1 > most:
            print(f"  plan: {len(out['chapters']) - 1} chapters, more than the {most} that suit {TARGET_MINUTES:g} minutes; joining the shortest", flush=True)
            merge_chapters(out, most)
        choose_variety(out, ep.slug)
        if _word(out.get("structure")) not in allowed:
            print(f"  structure {out.get('structure')!r} is not one of {list(allowed)}", flush=True)
            out["structure"] = _word(out.get("structure")) or ""   # (the history keeps it, and the next plan reads it)
        packaging(ep, out, facts)
        fix_titles(out, facts)
        choose_hook(out, facts, ep.slug)
        advice = (ep.load("competition.json") if ep.has("competition.json") else {}).get("thumbnail") or {}
        th = out.setdefault("thumbnail", {})
        for k in ("color", "side"):   # the thumbnail designer's pick, unless the outline chose
            if advice.get(k) and not th.get(k):
                th[k] = advice[k]
        share_words(out["chapters"], words)
        variety.compensate(out)   # a brisk chapter gets more words, a slow one fewer: the length stays
        for ch in out["chapters"]:
            ch["beats"] = []
        out["_writing"] = True
        if theme:
            out["theme_name"] = theme
        out["_words"] = sum(ch["words"] for ch in out["chapters"])
        ep.save("script.json", out)
    if outline_only:   # the first night stops here (the outline and packaging are saved)
        return out
    # What the chapter writer needs: the story plan. Not the packaging round (ten titles, ten
    # thumbnail ideas with their 3D shots and image prompts, the rejected titles), the tags or the
    # other titles: thousands of tokens that would be sent again with every chapter.
    scouted = _scout_photos(ep, out, sheet)
    skip = ("chapters", "packaging", "title_options", "tags", "hashtags", "_writing", "_words", "hook_options")
    outline = {k: v for k, v in out.items() if k not in skip} | {
        "chapters": [{k: v for k, v in ch.items() if k != "beats"} for ch in out["chapters"]]}
    for ci, ch in enumerate(out["chapters"]):
        if ch.get("beats"):
            continue
        if ci and out.get("_words"):   # what the chapters before ran over or under is shared out over the ones left
            left = out["_words"] - sum(_spoken_words(c["beats"]) for c in out["chapters"][:ci])
            planned = sum(num(c.get("words"), 250) for c in out["chapters"][ci:])
            ch["words"] = max(60, round(num(ch.get("words"), 250) * min(1.2, max(.8, left / max(1, planned)))))
        before = out["chapters"][ci - 1]["beats"][-3:] if ci else []
        last = ci == len(out["chapters"]) - 1
        first = ("Start with the chapter card beat (\"say\": \"\", \"hold\": 3.2, a board 'chapter' item with "
                 f"number {ci}). " if ci else
                 f"The first beat is the hook, word for word: \"{out.get('hook', '')}\", with the strongest visual of the "
                 "episode, showing what the thumbnail shows (its number slamming onto the board, its scene, its photo), "
                 "so what they clicked on is on screen as it's said. Straight after it, the line that exceeds the "
                 "expectation (a specific extra the story delivers later), then the central question: three spoken beats "
                 "in all, nothing between them. After the hook everything stays on one board (the extra and the question "
                 "land on it as cards: no new 3D scene, no new place), so the intro reads as one thought, not a tour. "
                 "End with the title beat (\"say\": \"\", \"hold\": 3.5, a board 'title' item). ")
        if last:
            first += (f"This is the last chapter: write the ending as planned ({out.get('ending', '')}). The very last spoken line "
                      "must sound finished: one short, complete, settled sentence that lands the story (a closing image or "
                      "a plain statement of what it all meant). Not a question, not a teaser, no 'but' or 'and yet', "
                      "nothing that hints there is more to come. Lead into it over the chapter's last 3-4 beats, slowing down: "
                      "the payoff of the hook's question, then what it meant, then the closing image, then the last line "
                      "sits down. Never jump from the story's action straight to one closing sentence. ")
        # The outline, the fact sheet and the rules are the same for every chapter: sent as a cached
        # first part, so chapters after the first read them from the prompt cache.
        shared = (f"The episode's outline:\n{json.dumps(outline, ensure_ascii=False)}\n\nFact sheet:\n{facts}\n\n"
                  "How to write a chapter: beats are 1-3 sentences (4-12 seconds spoken), each with the shot that fits "
                  "that line. Put the evidence on the board and in graphics, and keep 3D scenes for the few moments where "
                  "people act (at most one beat in five, unless the format below says otherwise; poses changing on the words that matter). Use only the cast in the outline.\n" + EAR + EDIT + f"\n{VISUALS}\n\n" + variety.chapter_brief(out) + scouted
                  + 'Reply with JSON: {"beats":[{"say":"narration","shot":{...},"edit":{...},"facts":["f1"]}]}\n\n')
        if ci == 0 and out.get("intro_type") in variety.INTRO_EXTRAS:
            first += (f"The second line (the extra) is about: {variety.INTRO_EXTRAS[out['intro_type']]}. ")
        if ch.get("medium") in variety.MEDIA and ci:
            first += (f"This chapter has one {ch['medium']} moment: {variety.MEDIA[ch['medium']]}. Give the one or two lines in a "
                      f"row where it fits best (never more) a {{\"kind\": \"{ch['medium']}\"}} shot as described in MEDIA above; "
                      "every other beat has the usual shots. The narration is unchanged in style. ")
        if ci and ch.get("pace") in ("slow", "brisk"):
            first += ("Read " + ("slowly: fewer, weightier sentences. " if ch["pace"] == "slow" else "briskly: short, quick sentences. "))
        task = ((f"The previous chapter ended with:\n{json.dumps(before, ensure_ascii=False)}\n\n" if before else "")
                + (f"Write chapter {ci} (\"{ch.get('title', '')}\") in full: about {ch.get('words', 250)} spoken words, no "
                  f"fewer than {int(num(ch.get('words'), 250) * 0.95)} and no more than {int(num(ch.get('words'), 250) * 1.05)} (count them). {first}" if ci else
                  # the cold open has a ceiling, not a floor (a floor above it asked for more words than its own check allows)
                  f"Write chapter 0 (\"{ch.get('title', '')}\") in full: at most {INTRO_WORDS} spoken words. {first}"))
        user = llm.cached(shared, task)
        ch["beats"] = _clean_beats(_part(llm.ask_json(SCRIPT_SYSTEM, user, max_tokens=32000), "beats"))
        want, got = int(num(ch.get("words"), 250)), _spoken_words(ch["beats"])
        if got < SHORT_CHAPTER * want and (ci or not got):   # (a short cold open is a good one)
            # Chapters tend to come back short of their share, and the episode then runs minutes under
            # its length: one more pass, with more of the story (not padding).
            print(f"  chapter {ci}: {got} of about {want} words; writing it out more fully", flush=True)
            longer = _clean_beats(_part(llm.ask_json(SCRIPT_SYSTEM, llm.cached(shared, task + f"\n\nYour draft had only {got} spoken words:\n"
                                  + json.dumps(ch["beats"], ensure_ascii=False)
                                  + f"\n\nWrite the chapter again at no fewer than {want} spoken words (count them). Add story, not padding: more "
                                  "of what happened from the fact sheet (who, the numbers, what it led to), more board "
                                  "evidence and graphics. Same JSON shape."), max_tokens=32000), "beats"))
            if got < _spoken_words(longer) <= max(1.2 * want, 2 * want - got):   # (nearer its length than the short one)
                ch["beats"] = longer
        elif ci and got > LONG_CHAPTER * want:
            # Every word is paid for, and the episode runs over by as much: one more pass, to its length.
            print(f"  chapter {ci}: {got} of about {want} words; writing it to length", flush=True)
            shorter = _clean_beats(_part(llm.ask_json(SCRIPT_SYSTEM, llm.cached(shared, task + f"\n\nYour draft ran to {got} spoken words:\n"
                                   + json.dumps(ch["beats"], ensure_ascii=False)
                                   + f"\n\nWrite the chapter again at about {want} spoken words (count them): keep the strongest facts and the "
                                   "turn at the end, and leave the rest out. Same JSON shape."), max_tokens=32000), "beats"))
            if .85 * want <= _spoken_words(shorter) < got:
                ch["beats"] = shorter
        if not _spoken_words(ch["beats"]):   # a cut-off or unreadable reply, twice: stop here (the next run writes it),
            raise RuntimeError(f"chapter {ci} came back with no narration")   # never an episode with a chapter missing
        if ci == 0:
            # The intro's shape is what keeps a viewer past the first seconds, and the writer doesn't always keep
            # to it (one intro grew a fourth, framing line): checked here, rewritten once if broken.
            faults = intro_faults(ch["beats"])
            if faults:
                print(f"  intro: {'; '.join(faults)}; writing it again", flush=True)
                again = _clean_beats(_part(llm.ask_json(SCRIPT_SYSTEM, llm.cached(shared, task + "\n\nYour draft of the intro:\n"
                                     + json.dumps(ch["beats"], ensure_ascii=False) + "\n\nIt breaks the intro's rules: "
                                     + "; ".join(faults) + ". Write it again in exactly the shape asked. Same JSON shape."),
                                     max_tokens=32000), "beats"))
                if again and len(intro_faults(again)) < len(faults):
                    ch["beats"] = again
                ch["beats"] = trim_intro(ch["beats"])
                left = intro_faults(ch["beats"])
                print(f"  intro: {'; '.join(left) if left else 'now in shape'}", flush=True)
        said = [b for b in ch["beats"] if b.get("say", "").strip()]
        if ci == 0 and said and len(said[0]["say"].split()) > 16:
            # the hook must be speakable in about five seconds
            short = llm.ask(SCRIPT_SYSTEM, "Rewrite this opening line of a YouTube documentary as a hook spoken in about five "
                            f"seconds, at most 16 words, keeping its most surprising fact:\n{said[0]['say']}\n"
                            "Reply with the line only.", max_tokens=2000)
            short = _one_line(short)
            about = lambda t: {x for x in humanize._words(t) if len(x) > 3}
            if short and len(short.split()) <= 16 and about(short) & about(said[0]["say"]):   # (a refusal is short too)
                said[0]["say"] = short
        print(f"  chapter {ci}: {len(ch['beats'])} beats, {sum(len(b.get('say', '').split()) for b in ch['beats'])} words", flush=True)
        ep.save("script.json", out)
    out.pop("_writing", None)
    out.pop("_words", None)
    ensure_ids(out)
    total = sum(_spoken_words(ch["beats"]) for ch in out["chapters"])
    print(f"  script: {total} words of {words} planned, about {total / WORDS_PER_MINUTE:.1f} minutes spoken, "
          f"{TARGET_MINUTES + (total - words) / WORDS_PER_MINUTE:.1f} with the cards", flush=True)
    try:
        out["fingerprint"] = fp = fingerprint.of(out)
        near = fingerprint.report(fp, _done(), ep.slug)
        for title, d in near:
            print(f"  fingerprint: {d:.2f} from {title[:50]!r}" + ("  (too close)" if d < fingerprint.TOO_CLOSE else ""), flush=True)
    except Exception as e:   # a measurement, never a reason to lose the script
        print(f"  fingerprint skipped ({str(e)[:120]})", flush=True)
    ep.save("script.json", out)
    return out


def _worn_words() -> str:
    """The words the last titles have in common, for a prompt that writes titles ('' if none)."""
    worn = variety.overused_title_words([e.get("title", "") for e in _done()[-5:]])
    return (f"  Words the last titles have worn out (use none of them in the title or the options, unless one belongs to "
            f"a format above that clearly beat our others): {', '.join(worn)}\n") if worn else ""


MIN_CHAPTERS = 3   # the intro and two more: anything less is no episode, whatever its word counts say


def _one_line(text) -> str:
    """A one-line answer without what is sometimes put round it ("Here is a better title:", bold, quotes)."""
    lines = [x for x in (spoken(x) for x in str(text or "").splitlines()) if x]
    line = lines[-1] if lines else ""
    return line[1:-1].strip() if len(line) > 2 and line[0] in '"“' and line[-1] in '"”' else line


def _tidy_plan(out, least: int = 1) -> dict:
    """The outline in the shape the rest of the pipeline reads: the cast by id (a list of people is put in that form),
    the thumbnail an object, the titles plain text, the chapters objects."""
    if not isinstance(out, dict) or not isinstance(out.get("chapters"), list) or not any(isinstance(c, dict) for c in out["chapters"]):
        raise RuntimeError("the outline came back without chapters")
    out["chapters"] = [c for c in out["chapters"] if isinstance(c, dict)]
    if len(out["chapters"]) < least:
        raise RuntimeError(f"the outline came back with only {len(out['chapters'])} chapter(s)")
    first = out["chapters"][0]
    if least > 1 and num(first.get("words")) > 2 * INTRO_WORDS and not re.search(r"intro|open|hook|prologue|teaser", str(first.get("title")), re.I):
        out["chapters"].insert(0, {"title": "Intro", "summary": str(out.get("hook") or ""), "words": INTRO_WORDS})   # (left out: the first chapter's story would be cut to 70 words)
    cast = out.get("cast")
    if isinstance(cast, list):
        cast = {str(c.get("id") or re.sub(r"\W+", "_", str(c.get("name") or "").lower()).strip("_") or f"p{i}"): c
                for i, c in enumerate(cast) if isinstance(c, dict)}
    out["cast"] = {k: v for k, v in cast.items() if isinstance(v, dict)} if isinstance(cast, dict) else {}
    th = out.get("thumbnail")
    out["thumbnail"] = th if isinstance(th, dict) else {"text": th} if isinstance(th, str) else {}
    text = lambda t: str((t.get("title") if isinstance(t, dict) else t) or "").strip()
    out["title"] = text(out.get("title"))
    opts = out.get("title_options")
    out["title_options"] = [text(t) for t in (opts if isinstance(opts, list) else [opts]) if text(t)]
    return out


def share_words(chapters: list, words: int) -> None:
    """The chapters' word counts, adding up to the episode's length. The cold open keeps its own short length (scaling
    it up with the others asked for more words than its check allows); the rest share what is left."""
    if not chapters:
        return
    intro, rest = chapters[0], chapters[1:]
    intro["words"] = min(INTRO_WORDS, int(num(intro.get("words"))) or INTRO_WORDS)
    left = words - intro["words"]
    given = [num(c.get("words")) for c in rest]
    usual = sum(x for x in given if x > 0) / max(1, sum(x > 0 for x in given)) or 1
    given = [x if x > 0 else usual for x in given]   # a chapter with no count gets an average share
    planned = sum(given)
    k = left / max(1, planned)   # (a plan 15% over its length used to pass as it was, and the episode ran over by as much)
    for c, x in zip(rest, given):
        c["words"] = max(60, round(x * k))


def _badge_text(text, most: int) -> str:
    """Text for the corner badge, never cut mid-word: "$12.5 billion" -> "$12.5B", and anything still too long ends at
    its last whole word."""
    t = " ".join(str(text or "").split())
    if len(t) > most:
        for long, short in ((r"\s*billions?\b", "B"), (r"\s*millions?\b", "M"), (r"\s*thousands?\b", "K"), (r"\s*percent\b", "%")):
            t = re.sub(long, short, t, flags=re.I)
    if len(t) > most:
        cut = t[:most + 1].rsplit(" ", 1)[0] if " " in t[:most + 1] else ""
        t = cut.rstrip(" ,;:-")
    return t


def _word(v):
    """A choice as a dict key: a list or object the writer put there is no choice (and `in` on it raised TypeError)."""
    return v if isinstance(v, str) else None


def choose_variety(out: dict, slug: str) -> None:
    """The outline's variety choices made valid: a format, delivery and device the writer didn't pick (or picked from the
    ones just used) are chosen here, the device's stops and each chapter's medium, pace and year tidied."""
    for key, options in (("format", variety.FORMATS), ("delivery", variety.DELIVERY), ("hook_type", variety.HOOKS),
                         ("intro_type", variety.INTRO_EXTRAS), ("ending_type", variety.ENDINGS)):
        free = variety.allowed(options, key, slug)
        if _word(out.get(key)) not in free:   # invalid, or one of the last episodes' picks: choose a fresh one
            names = sorted(free)
            out[key] = names[variety._h(slug, key) % len(names)]
    chs = out.get("chapters") or []
    dev = out.get("device")
    if isinstance(dev, dict) and _word(dev.get("kind")) in variety.DEVICES:
        stops = []
        for st in _part(dev, "stops"):
            if isinstance(st, dict) and 0 < int(num(st.get("chapter"), -1)) < len(chs):
                stops.append({"chapter": int(num(st["chapter"])), "level": min(1.0, max(0.0, num(st.get("level"), .5))),
                              "text": _badge_text(st.get("text"), 14)})
        if stops:
            kinds = sorted(variety.allowed_devices(out["format"], slug))   # one this format uses, and not the last episodes'
            kind = _word(dev.get("kind"))
            if kind not in kinds:
                kind = kinds[variety._h(slug, "device") % len(kinds)]
            out["device"] = {"kind": kind, "label": _badge_text(dev.get("label"), 22).upper(), "stops": sorted(stops, key=lambda x: x["chapter"])}
        else:
            out.pop("device", None)
    else:
        out.pop("device", None)
    media, fresh = 0, variety.allowed_media(slug)   # not a medium the last episode used
    for ci, ch in enumerate(chs):
        if _word(ch.get("medium")) not in fresh or ci == 0 or media >= 2:
            ch.pop("medium", None)
        else:
            media += 1
        if _word(ch.get("pace")) not in variety.PACE_STEP:
            ch.pop("pace", None)
        if ch.get("year") is not None and not variety.era_for_year(ch["year"]) and not re.match(r"^\d{4}", str(ch["year"])):
            ch.pop("year", None)
    out["media"] = [ch["medium"] for ch in chs if ch.get("medium")]


INTRO_LINES = 3      # the hook, the extra, the question
INTRO_WORDS = 70     # about 25 seconds spoken
FRAMING = re.compile(r"\b(let['’]s|we['’]ll|we will|we're going to|we are going to|in this video|join me|follow along|"
                     r"the way an? \w+ would|open the (case|file|books))\b", re.I)


def _is_title(beat: dict) -> bool:
    return any(isinstance(it, dict) and it.get("type") == "title" for it in (beat.get("shot") or {}).get("items") or [])


def intro_faults(beats: list) -> list:
    """How chapter 0 breaks the cold open's shape (three spoken lines on one board, then the title): [] if it doesn't."""
    out = []
    beats = [b for b in beats if b.get("id") != "intro"]   # (the channel's opening sting, added later by shots.py)
    spoken = [b for b in beats if str(b.get("say") or "").strip()]
    if not spoken:
        return ["no spoken lines"]
    if beats and not str(beats[0].get("say") or "").strip():
        out.append("a silent beat before the hook (the hook must be the very first beat)")
    if len(spoken) > INTRO_LINES:
        out.append(f"{len(spoken)} spoken lines (exactly three: the hook, the extra, the question)")
    words = sum(len(b["say"].split()) for b in spoken)
    if words > INTRO_WORDS:
        out.append(f"{words} spoken words (at most {INTRO_WORDS}: about 20-25 seconds)")
    for b in spoken[1:]:
        m = FRAMING.search(b["say"])
        if m:
            out.append(f"a framing line ({m.group(0)!r} in {b['say'][:60]!r})")
        if (b.get("shot") or {}).get("kind") == "scene":
            out.append(f"a new 3D scene after the hook ({b['say'][:40]!r}): the extra and the question stay on the board")
    if not beats or not _is_title(beats[-1]):
        out.append("no title beat at the end")
    return out


def trim_intro(beats: list) -> list:
    """Last resort when the rewrite is still out of shape: silent beats before the hook, and framing lines after it, are dropped."""
    out = list(beats)
    while len(out) > 1 and not str(out[0].get("say") or "").strip() and any(str(b.get("say") or "").strip() for b in out):
        out.pop(0)   # a silent beat before the hook: the click is not answered while nobody speaks
    for b in list(out[1:]):
        if sum(1 for x in out if str(x.get("say") or "").strip()) <= INTRO_LINES:
            break
        if str(b.get("say") or "").strip() and FRAMING.search(b["say"]):
            out.remove(b)
    return out


def _scout_photos(ep: Episode, out: dict, sheet: dict) -> str:
    """The photo subjects that really have free photos (searched before the chapters are written),
    as an instruction for the chapter writer: '' if none could be checked."""
    from . import media
    if ep.has("media/scout.json"):
        found = [(x["query"], x["photos"]) for x in ep.load("media/scout.json")]
    else:
        ideas = [x for x in sheet.get("photo_ideas") or [] if isinstance(x, str)]
        people = [str(c.get("name")) for c in (out.get("cast") or {}).values() if isinstance(c, dict) and c.get("name")]
        try:
            found = media.scout(ep, people + ideas)
        except Exception as e:
            print(f"  photo scouting failed ({str(e)[:120]})", flush=True)
            return ""
    if not found:
        return ""
    return ("PHOTOS ON HAND: these subjects have free photos (searched just now), with how many different ones:\n"
            + "".join(f"- {q!r}: {n}\n" for q, n in found)
            + "Use photo items only for these subjects, with the query as written, and never ask for one subject more "
              "often than its number (the episode never shows a photo twice: a repeat becomes a plain note). Anything "
              "else goes on the board another way (a number, a quote, a note, a document) or in a scene.\n\n")


def _clean_beats(beats) -> list:
    """The beats Claude wrote, keeping only objects, with the narration always a string."""
    out = [b for b in (beats if isinstance(beats, list) else []) if isinstance(b, dict)]
    for b in out:
        b["say"] = spoken(b.get("say"))
        b.pop("id", None)   # ids are given once the script is whole (ensure_ids): two chapters' "b1" would be one beat
    return out


LONG_CHAPTER = 1.1     # one with more than this is written again to its length, once (at 1.35 nothing ever was, and an episode ran 7% over)
SHORT_CHAPTER = 0.9   # a chapter with fewer than this share of its planned words is written again, once


def _spoken_words(beats: list) -> int:
    return sum(len(str(b.get("say", "")).split()) for b in beats)


def _thumb_kinds(out: dict) -> str:
    """How the packaging prompt should picture thumbnails: generated images when an image model is
    set up (what breaks out in this niche, research/thumbnails in the private repo), else 3D scenes."""
    photo = ("Use a PHOTO only when a real photo is stronger (a famous building, product or document), described "
             "in photo_query.")
    if imagegen.available():
        return ("Most thumbnails should be an IMAGE made by an image model: one polished poster picture of ONE visual "
                "metaphor for the story, the kind that breaks out in this niche (a bank tower whose red base is "
                "cracking, a mascot crying in front of a crashing red chart, a glossy storefront with money pouring "
                "out, a giant price tag crushing a shop, a sandwich chained to a sinking anchor). One huge subject, "
                "clean background, saturated, dramatic light. Describe it in image_prompt: the subject, what is "
                "happening to it, the colours, the mood. Image models draw garbled writing, so describe nothing "
                "that carries writing (no price tags, signs, labels, screens or documents): show the idea with "
                "shapes, objects and colour. Generic people only (no real person's likeness), and no "
                "words, letters or logos in the picture: name the brand in the thumbnail words if it matters. Make "
                "the ideas different metaphors, not variations of one. " + photo)
    return ("Most thumbnails should be a SCENE: one still frame rendered in the episode's own low-poly 3D style (the "
            "sets, poses, props and cast below), composed like a poster: one or two figures, big in frame, in a pose "
            "that reads clearly in a still (slump, shocked, shrug, point, arms_up, sit_slump, crossed), with the prop "
            "that tells the story, the camera medium or low, and the words on the other side. " + photo + "\n\n"
            + VISUALS + "\n\nCast (use these ids): " + json.dumps(out.get("cast", {}), ensure_ascii=False))


def _thumb_desc(t: dict) -> str:
    if t.get("kind") == "image" and t.get("image_prompt"):
        return f"generated image: {t['image_prompt'][:160]}"
    if t.get("kind") == "scene" and t.get("shot"):
        sh = t["shot"]
        who = ", ".join(f"{a.get('id')} {a.get('pose', '')}" for a in sh.get("cast", []))
        return f"3D scene: {sh.get('set', '')}, {(sh.get('camera') or {}).get('preset', '')} shot, {who}"
    return f"photo: {t.get('photo_query', '')}"


PACKAGING_SYSTEM = ("You package documentaries for YouTube: the title and thumbnail a viewer sees in search and in their "
                    "feed. You write for curiosity (a gap the viewer has to close), emotion (stakes, a villain, a twist, "
                    "disbelief) and click-through, in the channel's voice: concrete and sharp, never hype, never a "
                    "promise the video doesn't keep. Only facts from the fact sheet.")


def packaging(ep: Episode, out: dict, facts: str, n: int = 10):
    """Ten titles and ten thumbnails, checked by code, then Claude picks the best pairing. The
    runners-up are kept (out["packaging"]) and listed in the release notes."""
    outline = {k: out.get(k) for k in ("title", "title_options", "hook", "ending", "structure", "thumbnail")}
    outline["chapters"] = [{"title": c.get("title"), "summary": c.get("summary")} for c in out.get("chapters", [])]
    rivals = competition.brief(ep)
    scenes = not imagegen.available()   # (offered only with the list of sets, poses and cast that _thumb_kinds then gives:
                                        # without it the ideas had invented poses and people)
    try:
        cands = llm.ask_json(PACKAGING_SYSTEM, f"The episode's outline:\n{json.dumps(outline, ensure_ascii=False)}\n\n"
                             f"Fact sheet:\n{facts}\n\n{rivals}\n{channel_stats.brief()}{TITLE_RULES}\n"
                             + STEAL + _worn_words() +
                             f"Write {n} different titles and {n} different thumbnails. Vary the angle: the money, the "
                             "villain or the mistake, the twist, the human cost, the open question. A thumbnail is a picture "
                             "with one big number and up to 3 huge bold words on a coloured block on one side. "
                             + _thumb_kinds(out) + "\n\n"
                             "Reply with JSON: {\"titles\":[{\"title\":\"...\",\"format\":\"the proven frame it fills, like "
                             "'How ___ Accidentally ___', or 'new'\",\"from\":\"the breakout or our own video the format "
                             "is stolen from, or ''\"}],\"thumbnails\":[{\"kind\":\""
                             + ("scene|photo\"," if scenes else "image|photo\",\"image_prompt\":\"for an image: the picture, described for an image model\",") +
                             "\"text\":\"up to 3 words\",\"number\":\"short, like $5B\",\"side\":\"left|right: where the "
                             "words go\"," + ("\"shot\":{\"set\":\"...\",\"opts\":{},\"camera\":{\"preset\":\"close|medium|low|"
                             "two_shot|wide\",\"subject\":\"cast id\",\"other\":\"cast id\"},\"cast\":[{\"id\":\"...\","
                             "\"mark\":\"...\",\"pose\":\"...\",\"holds\":\"optional\"}],\"props\":[]}," if scenes else "") +
                             "\"photo_query\":\"for a photo: what it shows, findable on Wikimedia Commons\","
                             "\"idea\":\"why it makes people click\"}]}", max_tokens=24000, plan=True)
    except Exception as e:
        print(f"  packaging skipped ({str(e)[:120]})", flush=True)
        return
    cands = cands if isinstance(cands, dict) else {}
    fmt = {}
    for t in _part(cands, "titles"):
        if isinstance(t, dict) and str(t.get("title", "")).strip():
            fmt[str(t["title"]).strip()] = (str(t.get("format") or "new").strip(), str(t.get("from") or "").strip())
        elif isinstance(t, str) and t.strip():
            fmt[t.strip()] = ("new", "")
    titles = list(fmt)
    thumbs = [t | {"text": str(t["text"])} for t in _part(cands, "thumbnails") if isinstance(t, dict) and t.get("text")
              and not foreign_money(f"{t.get('number', '')} {t['text']}")]   # thumbnails show US dollars only
    good = [t for t in titles if not title_problem(t)]
    if not good or not thumbs:
        print(f"  packaging: {len(good)} usable titles, {len(thumbs)} thumbnails; keeping the outline's", flush=True)
        return
    try:
        pick = llm.ask_json(PACKAGING_SYSTEM, f"{rivals}\n{channel_stats.brief()}\nTitles:\n" + "\n".join(
                            f"{i}. {t} (format: {fmt[t][0]}" + (f", stolen from \"{fmt[t][1]}\"" if fmt[t][1] else "") + ")"
                            for i, t in enumerate(good)) +
                            "\n\nThumbnails:\n" + "\n".join(f"{i}. {t.get('number', '')} {t['text']} (photo: "
                                                           f"{_thumb_desc(t)}; {t.get('idea', '')})" for i, t in enumerate(thumbs)) +
                            "\n\nRank them for click-through next to the competing videos above: which title and thumbnail, "
                            "seen together, make a viewer most need to click? A title in a format that is proven to work "
                            "(a breakout's, or our own best video's) beats an untested one unless the untested one is clearly "
                            "stronger. "
                            "The thumbnail must say what the title doesn't. "
                            'Reply with JSON: {"titles":[indexes, best first],"thumbnails":[indexes, best first],"why":"one sentence"}',
                            max_tokens=8000, plan=True)
    except Exception as e:
        print(f"  packaging: ranking failed ({str(e)[:120]}); keeping candidate order", flush=True)
        pick = {}
    def order(idx, items):
        seen = [i for i in idx if isinstance(i, int) and 0 <= i < len(items)]
        return [items[i] for i in dict.fromkeys(seen)] + [x for i, x in enumerate(items) if i not in seen]
    pick = pick if isinstance(pick, dict) else {}
    ranked_titles, ranked_thumbs = order(_part(pick, "titles"), good), order(_part(pick, "thumbnails"), thumbs)
    title = ranked_titles[0]
    paired = [t for t in ranked_thumbs if not thumb_problem(title, t["text"])] or ranked_thumbs
    keep = {k: v for k, v in (out.get("thumbnail") or {}).items() if k in ("color", "side")}
    if paired[0].get("side"):
        keep.pop("side", None)
    out["title"], out["title_options"] = title, ranked_titles[1:4]
    out["title_format"], out["title_format_from"] = fmt.get(title, ("new", ""))
    out["thumbnail"] = {k: paired[0][k] for k in ("kind", "text", "number", "photo_query", "shot", "image_prompt", "side") if paired[0].get(k)} | keep
    out["packaging"] = {"titles": ranked_titles, "thumbnails": paired, "rejected_titles":
                        [[t, title_problem(t)] for t in titles if title_problem(t)], "why": pick.get("why", "")}
    out["packaging"]["formats"] = {t: list(fmt[t]) for t in ranked_titles}
    print(f"  packaging: {len(good)}/{len(titles)} titles and {len(thumbs)} thumbnails; chose {title!r} "
          f"(format {out['title_format']!r}) with "
          f"{paired[0].get('number', '')} {paired[0]['text']!r}", flush=True)



def choose_hook(out: dict, facts: str, slug: str = ""):
    """The first five seconds decide whether anyone stays. The outline wrote one hook; the
    planning model writes one per style, then picks the strongest for this title and thumbnail.
    The outline's own hook stays in the running, and stays if the round fails."""
    th = out.get("thumbnail") or {}
    styles = variety.allowed(variety.HOOKS, "hook_type", slug)   # not the last episodes' shapes
    try:
        ans = llm.ask_json(SCRIPT_SYSTEM, (
            f"Title: {out.get('title')}\nThumbnail: {th.get('number', '')} {th.get('text', '')}\n"
            f"The story: {out.get('ending', '')}\nChapter 0 (the cold open): "
            f"{(out.get('chapters') or [{}])[0].get('summary', '')}\nThe outline's hook: {out.get('hook', '')}\n\n"
            f"Fact sheet:\n{facts}\n\n{channel_stats.brief()}"
            "Write the episode's first line, the hook, in each of these styles:\n"
            + "".join(f"- {k}: {v}\n" for k, v in styles.items()) +
            "Each: at most 16 words, spoken in about five seconds, true to the fact sheet. Its first words say what "
            "the title and thumbnail promised, plainly (a viewer who clicked 'Tether is a scam' hears 'Tether is a "
            "scam, and I'm going to show you why'), so nobody wonders whether they clicked the right video. Never "
            "a scene-setting moment or side fact first. No greeting, no channel name, no 'in this video'.\n"
            "Then judge all of them, the outline's hook included, as a viewer who just clicked that title and "
            "thumbnail: which one confirms most clearly and quickly that this is what they clicked for, and makes "
            "them want the explanation? A hook that doesn't state the title's claim loses. Reply with JSON: "
            '{"hooks":[{"style":"...","line":"..."}],"best":"the winning line, word for word","why":"one sentence"}'),
            max_tokens=8000, plan=True)
    except Exception as e:
        print(f"  hook round skipped ({str(e)[:120]}); keeping the outline's hook", flush=True)
        return
    ans = ans if isinstance(ans, dict) else {}
    lines = {str(h.get("style")): _one_line(h.get("line")) for h in _part(ans, "hooks") if isinstance(h, dict)}
    best = _one_line(spoken(ans.get("best")))
    best = lines.get(best, best)   # (the winning style's name instead of its line)
    if len(best.split()) > 1 and len(best.split()) <= 16:
        out["hook_options"] = [h for h in _part(ans, "hooks") if isinstance(h, dict)]
        if best != out.get("hook"):
            print(f"  hook: {out.get('hook')!r} -> {best!r} ({ans.get('why', '')})", flush=True)
        out["hook"] = best
        won = next((h.get("style") for h in out["hook_options"] if _one_line(h.get("line")) == best), None)
        if _word(won) in variety.HOOKS:
            out["hook_type"] = won
    else:
        print(f"  hook round gave no usable line; keeping {out.get('hook')!r}", flush=True)


def fix_titles(out: dict, facts: str):
    """Rewrite the title (and drop options) that break the title rules: one rewrite try each."""
    for i, t in enumerate([out.get("title", "")] + list(out.get("title_options", []))):
        why = title_problem(t)
        if not why:
            continue
        new = _one_line(llm.ask(SCRIPT_SYSTEM, f"This YouTube title breaks the channel's rules because {why}:\n{t}\n\n{TITLE_RULES}\n"
                      f"Fact sheet:\n{facts}\n\nReply with the rewritten title only.", max_tokens=2000))
        ok = not title_problem(new)
        print(f"  title {'rewritten' if ok else 'still breaks the rules'}: {t!r} -> {new!r}", flush=True)
        if i == 0:
            out["title"] = new if ok or not t else t
        elif ok:
            out["title_options"][i - 1] = new
    opts = [t for t in out.get("title_options", []) if not title_problem(t) and t != out.get("title")]
    out["title_options"] = list(dict.fromkeys(opts))
    th = out.setdefault("thumbnail", {})
    if foreign_money(th.get("number", "")):
        new = _one_line(llm.ask(SCRIPT_SYSTEM, f"Thumbnail number: {th['number']}\nThumbnails show money in US dollars only. "
                      f"Fact sheet:\n{facts}\n\nReply with the same amount in US dollars, short like $120M, only.",
                      max_tokens=500))
        th["number"] = new if new.startswith("$") and not foreign_money(new) and len(new) <= 10 else ""
        print(f"  thumbnail number in US dollars: {th['number']!r}", flush=True)
    why = thumb_problem(out.get("title", ""), th.get("text", ""))
    if why:
        new = _one_line(llm.ask(SCRIPT_SYSTEM, f"Title: {out.get('title')}\nThumbnail words: {th.get('text', '')}\nThe thumbnail's words "
                      f"don't work because {why}.\n{TITLE_RULES}\nFact sheet:\n{facts}\n\nReply with the new thumbnail "
                      "words only (at most 3).", max_tokens=2000))
        ok = not thumb_problem(out.get("title", ""), new)
        print(f"  thumbnail words {'rewritten' if ok else 'still repeat the title; kept'}: {th.get('text')!r} -> {new!r}", flush=True)
        if ok:
            th["text"] = new


def factcheck(ep: Episode) -> dict:
    """Checks every factual beat against the sources and applies the fixes. Saves the report."""
    llm.STAGE["name"] = "factcheck"
    if ep.has("factcheck.json"):
        return ep.load("factcheck.json")
    ep.beats()   # gives every beat its id (saved) before the script is loaded and edited here
    sc, sheet = ep.load("script.json"), ep.load("research.json")
    # Only the parts of a shot that can state a fact (board items and paper overlays: numbers, dates,
    # quotes, labels, and the words on a set's screens and signs); the 3D staging (set, camera, cast and
    # poses, props) has none and is most of a shot's size. A correction to items or paper is merged back into the full shot.
    def checkable(shot):
        shot = shot or {}
        return ({"kind": shot["kind"]} if shot.get("kind") else {}) | screen_part(shot)
    beats = [{"id": beat_id(ci, bi, b), "say": b.get("say", ""), "shot": checkable(b.get("shot")), "facts": b.get("facts", [])}
             for ci, ch in enumerate(sc["chapters"]) for bi, b in enumerate(ch["beats"])]
    system = ("You are a strict fact-checker for a documentary. Check claims against the cited sources and the web. "
              "A claim that is unsupported, exaggerated, or wrong in a number, date or name must be fixed. Opinions and "
              "framing are fine if fair. Quotes must be word for word. The narration is for a general audience: a fairly "
              "rounded number ('about twenty seven hundred stores', 'under two cents of every dollar') is correct, so "
              "never swap it for the exact figure, and keep corrections in the same plain words, with no source "
              "talk ('according to', 'reports say') unless the claim is disputed. Corrected narration is read aloud as you write "
              "it: numbers spelled out ('five point nine billion dollars'), no dashes, parentheses or notes.")
    user = (f"Fact sheet:\n{json.dumps(sheet, ensure_ascii=False)}\n\nScript beats:\n{json.dumps(beats, ensure_ascii=False)}\n\n"
            f"Shown with the script (packaging):\n{json.dumps(_packaging_facts(sc), ensure_ascii=False)}\n\n"
            "Check every beat (narration, and the numbers, dates and quotes in its shot). An article item's headline and "
            "text must be that outlet's real published wording (search for it): fix them to the exact words, or replace "
            "the item with a quote or note if they can't be found. Any amount in a currency other "
            "than US dollars must also be given in US dollars, in the narration and on screen (on screen the dollar "
            "figure leads): add the conversion where it is missing. "
            "When you correct a figure, a name or a date, correct it everywhere it is said or shown: in that beat's narration and "
            "its shot, in every other beat that repeats it, and in the packaging (the title, the thumbnail's number and words, "
            "the description's opening, the device's readings, the chapter titles). Change the packaging only where a fact in it is wrong or no "
            "longer agrees with the script (a fair rounding agrees); a corrected title stays under 60 characters with one number. "
            "One entry per beat, with all its corrections. Reply with JSON: "
            '{"issues":[{"id":"beat id","problem":"...","say":"corrected narration or null","shot":{only the keys you '
            'correct (' + ", ".join(SCREEN_KEYS) + ', opts), each in full} or null}],'
            '"packaging":{only the keys you correct, in the shape given} or null,'
            '"verdict":"pass|fixed"}')
    checked = lambda r: isinstance(r, list) or (isinstance(r, dict) and ("issues" in r or "verdict" in r))
    report = llm.ask_json(system, user, max_tokens=32000, web=True)
    if not checked(report):   # JSON, but no fact-check: saved, it would pass every line unread
        print("  fact-check: the reply was no fact-check; asking again", flush=True)
        report = llm.ask_json(system, user, max_tokens=32000, web=True)
        if not checked(report):
            raise RuntimeError("the fact-check came back without a verdict")
    report = report if isinstance(report, dict) else {"issues": _part(report, "issues")}
    if isinstance(report.get("issues"), dict):   # (the corrections by beat id)
        report["issues"] = [{"id": k} | v for k, v in report["issues"].items() if isinstance(v, dict)]
    fixes = {}
    for i in _part(report, "issues"):
        if isinstance(i, dict) and i.get("id"):
            fixes.setdefault(str(i["id"]), []).append(i)
    for ci, ch in enumerate(sc["chapters"]):
        for bi, b in enumerate(ch["beats"]):
            card = _card_title(b)
            for fix in fixes.pop(beat_id(ci, bi, b), []):   # (two problems with one beat may come as two entries)
                if isinstance(fix.get("shot"), dict) and fix["shot"]:
                    # merged, so a correction that only restates what changed keeps the shot's kind and layout
                    b["shot"] = merge_screen(b.get("shot"), fix["shot"])
                reword(b, fix.get("say"))
            if card and card == ch.get("title") and _card_title(b):   # the chapter's name in the description is the one on its card
                ch["title"] = _card_title(b)
    if fixes:
        print(f"  fact-check: corrections for beats that don't exist: {', '.join(fixes)}", flush=True)
    _fix_packaging(sc, report.get("packaging"))
    usd_pass(ep, sc, sheet)
    ep.save("script.json", sc)
    ep.save("factcheck.json", report)
    return report


def _card_title(beat: dict) -> str:
    """The name on a chapter card beat ('' on any other)."""
    items = (beat.get("shot") if isinstance(beat.get("shot"), dict) else {}).get("items")
    return next((str(it.get("title") or "") for it in (items if isinstance(items, list) else [])
                 if isinstance(it, dict) and it.get("type") == "chapter"), "")


def _packaging_facts(sc: dict) -> dict:
    """What states facts outside the beats: the title, the thumbnail, the description's opening, the corner device's
    readings and the chapters' names. Written with the outline, before any line was checked."""
    th = sc.get("thumbnail") if isinstance(sc.get("thumbnail"), dict) else {}
    dev = sc.get("device") if isinstance(sc.get("device"), dict) else {}
    out = {"title": sc.get("title"), "thumbnail": {k: th[k] for k in ("number", "text") if th.get(k)},
           "description_hook": sc.get("description_hook"),
           "device": {"label": dev.get("label"), "stops": [{"chapter": s.get("chapter"), "text": s.get("text")}
                                                           for s in dev.get("stops") or [] if isinstance(s, dict)]} if dev else None,
           "chapter_titles": [{"chapter": i, "title": c.get("title")} for i, c in enumerate(sc.get("chapters") or []) if i]}
    return {k: v for k, v in out.items() if v}


def _fix_packaging(sc: dict, fix) -> None:
    """The fact-check's corrections to _packaging_facts put in, each only if it keeps the rules its first version had to."""
    fix = fix if isinstance(fix, dict) else {}
    text = lambda v: _one_line(v) if isinstance(v, (str, int, float)) and not no_line(v) else ""

    def say(what, old, new):
        print(f"  fact-check: {what} {old!r} -> {new!r}", flush=True)
    old, new = sc.get("title"), text(fix.get("title"))
    pack = sc.get("packaging") if isinstance(sc.get("packaging"), dict) else {}
    if new and new != old and not title_problem(new):
        sc["title"] = new
        pack["titles"] = [new if t == old else t for t in _part(pack, "titles")]
        for b in (b for c in sc["chapters"] for b in c["beats"]):   # the title card says it too
            shot = b.get("shot") if isinstance(b.get("shot"), dict) else {}
            for it in shot["items"] if isinstance(shot.get("items"), list) else []:
                if isinstance(it, dict) and it.get("type") == "title" and it.get("title") == old:
                    it["title"] = new
        say("title", old, new)
    th, tf = sc.get("thumbnail"), fix.get("thumbnail")
    if isinstance(th, dict) and isinstance(tf, dict):
        for key, new in (("number", text(tf.get("number"))), ("text", text(tf.get("text")))):
            old = th.get(key)
            good = (re.search(r"\d", new) and len(new) <= 10 and not foreign_money(new)) if key == "number" else not thumb_problem(str(sc.get("title") or ""), new)
            if old and new and new != old and good:
                th[key] = new
                for t in _part(pack, "thumbnails"):   # the runners-up that say the same
                    if isinstance(t, dict) and t.get(key) == old:
                        t[key] = new
                say(f"thumbnail {key}", old, new)
    new = text(" ".join(str(fix.get("description_hook") or "").split()))
    if new and len(new.split()) > 5 and new != sc.get("description_hook"):
        say("description", sc.get("description_hook"), new)
        sc["description_hook"] = new
    dev, df = sc.get("device"), fix.get("device")
    if isinstance(dev, dict) and isinstance(df, dict):
        for f in (f for f in _part(df, "stops") if isinstance(f, dict)):
            new = _badge_text(text(f.get("text")), 14)
            for st in dev.get("stops") or []:
                if new and st.get("chapter") == int(num(f.get("chapter"), -1)) and st.get("text") != new:
                    say(f"device, chapter {st['chapter']}", st.get("text"), new)
                    st["text"] = new
    for f in (f for f in _part(fix, "chapter_titles") if isinstance(f, dict)):
        ci, new = int(num(f.get("chapter"), -1)), text(f.get("title"))
        if new and 0 < ci < len(sc["chapters"]) and new != sc["chapters"][ci].get("title"):
            old = sc["chapters"][ci].get("title")
            for b in sc["chapters"][ci]["beats"]:
                if old and _card_title(b) == old:
                    next(it for it in b["shot"]["items"] if isinstance(it, dict) and it.get("type") == "chapter")["title"] = new
            sc["chapters"][ci]["title"] = new
            say(f"chapter {ci}'s title", old, new)


# The parts of a shot that put words and numbers on screen (board items, 3D overlays, a flow's boxes
# and arrows, a map's pins, routes and countries): what the fact-check and the dollar check read.
SCREEN_KEYS = ("items", "paper", "title", "nodes", "links", "places", "routes", "countries",
               "events", "points", "notes", "stacks", "lines", "meta", "heading", "stamp", "total", "prefix", "suffix",
               "rows", "split", "left", "right", "verdict", "amounts", "zones", "arrows", "source", "contact", "messages",
               "headline", "ticker", "windows", "panels", "caption")


SCREEN_OPTS = ("screen", "ticker", "sign")   # the words a 3D set shows (opts): a wall screen, a crawl, a sign


def screen_part(shot) -> dict:
    shot = shot if isinstance(shot, dict) else {}
    opts = shot.get("opts") if isinstance(shot.get("opts"), dict) else {}
    opts = {k: opts[k] for k in SCREEN_OPTS if isinstance(opts.get(k), str) and opts[k].strip()}
    return {k: shot[k] for k in SCREEN_KEYS if shot.get(k)} | ({"opts": opts} if opts else {})


def merge_screen(shot, part: dict) -> dict:
    """A shot with corrected parts put in. A null is "nothing to correct" there, never "take it away", and the
    set's other options (its time of day, its colours) stay when a sign or screen is corrected."""
    shot = dict(shot) if isinstance(shot, dict) else {}
    for k, v in part.items():
        if k == "opts":
            old = shot.get("opts") if isinstance(shot.get("opts"), dict) else {}
            shot["opts"] = old | {x: y for x, y in (v if isinstance(v, dict) else {}).items() if x in SCREEN_OPTS and isinstance(y, str)}
        elif v is not None:
            shot[k] = v
    return shot


def reword(beat: dict, say) -> None:
    """New narration for a beat, its pictures still landing where they did: a piece timed to a word the new line
    no longer says is timed to where that word was in the old one instead (else it fell back to a guess)."""
    say = spoken(say)
    if not say or no_line(say):
        return
    old = humanize._words(beat.get("say", ""))
    beat["say"] = say
    new = humanize._words(say)

    def spot(words, cue):
        t = humanize._words(cue)
        return next((i for i in range(len(words)) if t and (words[i:i + len(t)] == t or (len(t) == 1 and words[i].startswith(t[0])))), None)

    def walk(x):
        if isinstance(x, dict):
            on = x.get("on")
            if isinstance(on, str) and "at" not in x and spot(new, on) is None and spot(old, on) is not None:
                x["at"] = round(spot(old, on) / len(old), 2)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(beat.get("shot"))


def usd_pass(ep: Episode, sc: dict, sheet: dict):
    """Code's check after the fact-check: any beat still naming foreign money without its US
    dollar value (narration or on screen) goes back to Claude once with just that to fix. Works on
    sc as given (the fact-checked script, not yet saved), never the copy on disk."""
    todo = []
    for ci, bi, b in ((ci, bi, b) for ci, ch in enumerate(sc["chapters"]) for bi, b in enumerate(ch["beats"])):
        part = screen_part(b.get("shot"))
        screen = json.dumps(part, ensure_ascii=False)
        if needs_usd(b.get("say", "")) or (foreign_money(screen) and not re.search(r"\$", screen)):
            todo.append({"id": beat_id(ci, bi, b), "say": b.get("say", ""), "screen": part})
    if not todo:
        return
    print(f"  {len(todo)} beats name foreign money without US dollars; adding the conversion", flush=True)
    try:
        ans = llm.ask_json(SCRIPT_SYSTEM, (
            f"Fact sheet:\n{json.dumps(sheet, ensure_ascii=False)}\n\nThese beats give money in another currency without "
            f"its US dollar value:\n{json.dumps(todo, ensure_ascii=False)}\n\n{EAR}\nAdd the US dollar value to each "
            "(the fact sheet's conversion, else that time's rate, rounded, with 'about'), changing nothing else. Reply "
            'with JSON: {"beats":[{"id":"...","say":"...","screen":{the same keys as given, corrected} or null}]}'), max_tokens=16000)
    except Exception as e:
        print(f"  USD conversion pass failed ({str(e)[:120]})", flush=True)
        return
    fixes = {str(f.get("id")): f for f in _part(ans, "beats") if isinstance(f, dict)}
    for ci, ch in enumerate(sc["chapters"]):
        for bi, b in enumerate(ch["beats"]):
            f = fixes.get(beat_id(ci, bi, b))
            if f and isinstance(f.get("screen"), dict) and isinstance(b.get("shot"), dict):
                b["shot"] = merge_screen(b["shot"], {k: v for k, v in f["screen"].items()
                                                     if k in SCREEN_KEYS + ("opts",) and isinstance(v, (list, str, dict))})
            if f:
                reword(b, f.get("say"))
