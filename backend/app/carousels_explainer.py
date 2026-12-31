"""Explainers: the second kind of carousel the Carousel Engine makes. Shashank, 2026-12-30, after seeing how Figuring Out turns "a good thought, something interesting"
into one: "we should have an option where we can turn carousels into this format, or when it suggests topics, it suggests ... "Explainer Recommended" with a mockup of how
it would look but only for the topics where this would really work not everywhere". They approved the look of the sample ("perfect") the same day.
A story counts too, when it teaches something: "we don't have to be storytellers, we have to be value givers ... if you see a story that can be built into an explainer which gives a good
lesson, a moral lesson, maybe something, a spiritual lesson, anything, it can be used".

Here: what Claude is asked, and the drawing. The checking and the jobs are in carousels.py.
An explainer says it in the page's own words, in short full sentences over a framed picture from the podcast. No quote stands on it, so every slide between the first and the last
carries its proof: the real words it comes from, shown beside it on the page."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from . import carousels_draw as cd
from . import clip_covers as cc

FIT = """You decide which topics of {host}'s podcast would really work as an EXPLAINER carousel. Most don't. The editor's words: "only for the topics where this would really work, not everywhere".

An explainer takes something people live through and explains it: slide 1 promises a reason ("You earn more every year. Here's why you're still not wealthy."), and every slide answers the one before it: what happens to you, why it happens, what it costs you,
what to do instead. It is in the page's own words, one short thought on a slide, with no quotes.

Read topics.json in this folder, then transcript.txt around the times of each topic (what is said, with times, written down by a machine that garbles some words).
We are value givers. We teach, and we stand strongly on human values: whatever adds to those is worth making. So look at every topic in layers before you judge it, and look at it from all of these sides:
- human: what did life teach them here, about love, parents, faith, respect, patience, honesty, being content, growing up? Something from a childhood can carry a sweet moral lesson.
- factual: is there a fact here that people don't know, with what is behind it?
- calculating: what does it cost or bring somebody, in money, time or years?
Lessons are our priority: when a topic works as more than one kind, take the lesson.

There are three kinds. A topic fits when everything under ONE of them is true.

"how": something is explained.
1. In the video somebody really explains WHY or HOW something happens, or a fact with what is behind it and what it means for you, in at least 3 steps where each one leads to the next. An opinion or a push to act is not an explanation.
2. It ends in something the viewer can do, also said in the video.
3. A stranger has asked themselves this question, and would understand it better after 7 slides.
4. There is enough of it: the explanation itself goes on for more than a minute or comes back later in the video, and it doesn't hang on one example, a "maybe" or a "sometimes".

"lesson": a story teaches something. We are not storytellers, we give value: behind a story there is often a reason, a learning, something people can take away for their own life, moral, spiritual or practical. Look for it in every topic that is a story, and ask what
the story itself can teach somebody who doesn't know the person.
1. The story is really told: at least 3 moments that lead to each other (what it was like, what happened or what was done, what came of it). One short moment with a real turn counts too: what anybody would have expected, what the person did or said instead, and the reason that is heard for it. Then these three are its steps. A wish or a sweet memory of a few sentences, where nobody hears what came of it or why it matters, is too little.
2. It carries a lesson for a stranger's own life, that can be said in one plain sentence, and the story really shows it. The guest says it, or it plainly follows from what happened. Never a lesson that is glued on, that the story contradicts, or that everybody has heard
   a hundred times without the story making it felt ("work hard", "never give up").
3. The viewer would take it away even if the guest's name were left out. News or praise about the guest is no lesson.
4. It can be used: there is something to do, stop doing or see differently.

For a topic that was found as a list, don't judge its items first. Read in the transcript how it came up: what was asked or shown, and what did the person do with it that one wouldn't expect? That moment can be a "lesson" that teaches more than the items do.

"lessons": several lessons in one ("5 lessons from a man who started with nothing", "5 money mindset lessons"). Only for a topic that has items.
1. At least 3 of its items are lessons a stranger can use in their own life, each with its reason, or the experience it comes from, said in the video. A row of bare tips, words or names is better as a normal list carousel.
2. They belong together: one thought connects them.

When in doubt it doesn't fit. None of them fitting is a good answer.

Give every topic in topics.json, by its id. For one that doesn't fit, only "fits": false and "why": in one short plain sentence, what is missing. For one that fits:
- kind: "how", "lesson" or "lessons".
- why: in one short plain sentence, why it works better explained.
- who: for a "lesson", whose story it is: "host" when {host} tells it about themselves, else "guest". Work it out from the talk: the transcript doesn't say who speaks, and the host tells stories too.
- lesson: for a "lesson", what the viewer takes away, in one plain sentence about their own life; for "lessons", the one thought that connects them. Else "".
- steps: 3 to 6, in the order they lead to each other (for a "lesson": the moments of the story; for "lessons": each lesson with its reason, all of the items that hold up, up to 7). text: the step in plain English. from: one unbroken piece of transcript.txt, copied letter for letter without the times, where that step is said.
- turn: null for everything with weight of its own: facts, numbers, a list, a method. Those are stated straight and in a curious way ("5 ways to ...", "Do this, and this changes"). Only for a truth that is right but light, that everybody nods at, and only when the video really has a turn. Then the punchline runs backwards: slide 1 says something that goes against what everybody assumes, as far from the topic as it can be while still connected, and the last slide shows why it is true. "surprise"
  is that line, "ending" the last one, which gives the first a new meaning. Example, from a story of a home close to a famous temple that was hardly visited until the person moved away: surprise "Want to see your parents more? Move away.", ending "Don't move away. Act like you did." What the
  story shows has to make the surprise true. If it only sounds good, or the ending has to take it back, that is clickbait: null. The ending never argues with the surprise ("It's close. That's why you never go." can't end on "It was never about being close."). It is one short line, and a whole thought: somebody who knows nothing about the story knows what it is about ("10 minutes away. That's why you never go." leaves them asking what is 10 minutes away). And it is news to them: "The places closest to you are the ones you never visit" is clear but obvious. "Want to see your parents more? Move away." is clear, new, and about a pain nearly everybody has. With a turn, cover is the surprise.
- do: what the viewer can do, in the same shape. For a "lesson" or "lessons" it may be our own advice: from is then the moment of the story it rests on.
- cover: about the viewer's own life, never about the guest. It hits a MASS PAIN: something nearly everybody carries (too little time for their parents, money that goes, being hard on themselves), never the special thing the video tells of. A story about a famous temple nobody visited while living beside it is, for the viewer, about the people close to them: the temple comes on a later slide, as the proof. It opens a question they have to swipe to answer. For "lessons" it says how many there are, as a digit, the number of steps you give. slide 1, 1 to 3 lines of at most 24 letters each, broken where one pauses, with the promise of a reason. Which part of life it touches may be our own choice when what is said is just as true there; it adds no fact, and never promises everybody what one person felt. yellow for the part that carries it. Not the first line that comes to mind: say it so that nobody has heard it before, and still clear at once to somebody who has not seen the video: it names what it is about, with no "it" or number left hanging (a flip, a contrast, a number against a number, a small picture from daily life).
- inside: the slide with the strongest step: lines (its heading, 1 or 2 lines of at most 24 letters) and body (one short sentence of at most 12 words, with the few words that matter most between *stars*).

Answer with one JSON block and nothing after it:
```json
{{"topics": [{{"id": "t1", "fits": false, "why": "..."}},
 {{"id": "t2", "fits": true, "kind": "how", "who": "guest", "lesson": "", "why": "...", "turn": null, "steps": [{{"text": "...", "from": "..."}}], "do": {{"text": "...", "from": "..."}},
   "cover": [{{"text": "You earn more every year.", "yellow": false}}, {{"text": "Here's why you're", "yellow": false}}, {{"text": "still not wealthy.", "yellow": true}}],
   "inside": {{"lines": [{{"text": "So you buy the watch.", "yellow": false}}, {{"text": "Then the car.", "yellow": false}}], "body": ["You upgrade your life and *spend everything you earn*."]}}}}]}}
```"""

SHAPE = """{{"visual": "the chain in one sentence: what leads to what", "plain": "the truth everybody knows", "tries": ["about 10 other ways to say it"],
 "slides": [{{"lines": [{{"text": "So you buy the watch.", "yellow": false}}, {{"text": "Then the car.", "yellow": false}}],
   "body": ["Money you spend *can't grow*."],
   "block": null, "show": "guest", "stills": {{"host": null, "guest": "g1a2b3c"}}, "pieces": [],
   "proof": [{{"who": "guest", "from": "copied letter for letter from transcript.txt", "english": "what it means, or empty when it is English"}}],
   "others": [{{"name": "Fear", "lines": [{{"text": "...", "yellow": false}}]}}]}}],
 "directions": [{{"name": "Self-worth", "hook": "...", "why": "a few words"}}], "note": ""}}"""

WRITE = """You write one EXPLAINER carousel for {host}'s podcast. The guest: {guest}.

Read rules.md in this folder first: how the show writes carousels. An explainer differs from what it says in two things: it explains in plain words, and no quote stands on the slides. Everything else holds. Then read transcript.txt: what is said, with
times, written down by a machine that garbles names and some words. The topic is at {start} to {end}: read that part closely, and look through the rest for what else is said about it.

The topic: {topic}
What is said about it: {point}
{chain}Slide 1 to start from (you may make it better): {angle}
{direction}
An explainer takes something the viewer lives through and makes them understand it. You are the friend who watched the whole episode and explains it over tea: simple, exact, on their side.
- Crisp and direct. The editor: "These lines are very long, the carousel will look cluttered." One thought on a slide, heading and body together about 12 words, never more than 18. Write it, then cut every word that can go: "Home was only 10 minutes away from the temple, but a
  whole year could pass without a visit" becomes "The temple was 10 minutes away. He didn't go for a year."
- Crisp is PRECISE, not the fewest words. The editor, about the cover "10 minutes away. That's why you never go.": "making it crisp does not mean you make it ununderstandable. Not less words, precision. It should still land." Nobody could tell what was 10 minutes away. Never cut the word that says who or what.
  "The best advice you can give yourself: no advice." landed: a whole thought, clear at once, and still a surprise. Every slide is understood at once by a stranger who has read only the slides before it. When short and clear pull apart, clear wins.
- Clear is only half: slide 1 also has to be news. The editor, about "The places closest to you are the ones you never visit": "it's very obvious." Everybody nods and scrolls on. Clear at once AND a reason to stop: both, or it isn't the line yet.
- And it makes them curious. The editor: "Saying an obvious thing in a way that drives curiosity is something we really need to do." The plain truth, turned so that they need the next slide to see how it can be so. If slide 1 already answers itself, there is no reason to swipe.
- First ask: does what is said have WEIGHT OF ITS OWN? It decides how slide 1 speaks. The editor: "It should depend on what is being talked about. If there are facts, just state the damn facts in a way that is curious, like 5 ways, or do this and it will change this. If something does not have a weight of its own, you can use this tactic to add weight to it."
  * It has: facts, numbers, lists, methods, steps. State them straight, so that one wants the rest: "5 ways to ...", "Do this, and this changes". No paradox, no trick: the thing itself is strong. Only what the video really gives, and no bigger promise than it keeps. The reader thinks "I want to know those".
  * It has not: a truth everybody nods at ("spend time with your parents"). Then the surprise gives it weight: "Want to see your parents more? Move away." The editor: "if you were a person reading this, you would feel what? What are you talking about? How can that be possible? A sense of surprise, a sense of curiosity." Two more the editor called perfect: "eat 3 meals a day" became "Want to stop overeating? Never skip a meal."; "drink water" became "Always tired by 3 PM? It's not your sleep." (only when the video gives the reason). Slide 2 doesn't answer that yet, it gives the first hint that it may be true.
  Be that reader at each of your tries. "Yes, I know", "I don't get it" and "not my problem" are thrown out.
- Slide 1 hits a MASS PAIN. The editor, about a cover on the Golden Temple: "very specific. Can mention it, but the core pain point should be mass related. Not personal." Ask who in a full train compartment feels slide 1: nearly all of them, or it is too narrow. The special place, job or story of the guest or host comes later, as the proof. The last slide comes back to the mass pain.
- Talk straight to the viewer (rule 17 in rules.md): a contradiction, a question or a dare. Story slides too: pull the viewer in, then the moment in a few words.
- 6 to 8 slides. Slide 1 promises a reason. Then every slide answers the question the one before it leaves open: what happens to you, why it happens, what it costs you, what to do instead. The last one says why to save it, tied to a moment.
  The heading of that last one may rhyme when a rhyme comes by itself, in everyday words, and says exactly what it should ("They're only ten minutes away. So go today."): it stays in the head. A tool, not a rule: most carousels end without one. Never bend the meaning or a word for it, never on two slides.
  (A closing slide with the logo and the usernames is added after it by itself: never write one.)
{turn}{lesson}- lines: the heading, 1 to 3 lines of at most 24 letters, never one word alone on a line. A thought that pulls you on, not a label: "So you buy the watch." and not "Spending". yellow only where a part carries it: on slide 1 always, elsewhere on at most a third of the slides.
- body: empty when the heading says it all, which is best on two or three slides. Else one short sentence, at most 12 words, that a class 8 student understands and that adds something the heading doesn't say. Empty when there is a block. Speak to "you". A hard word only when it is the thing being explained, and then say what it means. Put *stars* around the few words that matter
  most: once on a slide at most, 1 to 5 words, never the full stop. On slide 1 body is empty.
- proof: for every slide between the first and the last, the real words it comes from: one or more unbroken pieces of transcript.txt, letter for letter, without the times. The slide says it in simpler words and claims nothing more than its proof does.
  Never a number, a study, a cause or a promise nobody says. When the guest says something about "a lot of people", don't write "everybody". An opinion or an estimate of the guest is written as theirs: "{guest_says} says ...". Do that only where it is needed, and not in the same
  words twice. What somebody says about some people ("in your 20s", "a lot of people") stays about them. Each item of a list needs its own proof too. An example is told as the guest's example, never made bigger.
- block: null on most slides. On at most two or three: {{"kind": "list", "items": ["..."]}} (2 to 4 things to do or signs, at most 34 letters each), {{"kind": "compare", "left": {{"big": "5 years", "small": "of working hard"}}, "right": {{"big": "60 years",
  "small": "of a fulfilled life"}}}} (big at most 10 letters), or {{"kind": "ask", "text": "one question to ask yourself"}} (at most 45 letters, good on the last slide).
- show: who is in the picture: "both" on slide 1, and "host" or "guest" on nearly every other one. {host} is on at least one more slide after the first. On the slides that tell a story, show the one who lived it. stills: look at host.jpg and guest.jpg in this folder (each picture has its id above it) and take the
  expression that fits. Never closed eyes or a hand anywhere on the face or forehead, and a different one on every slide when there are enough.
- pieces: a drawing INSTEAD of a picture ("show": "none"), on one or two slides, only where it explains something better than words: how something grows, shrinks, or differs before and after. 1 to 3 of the same thing with rising or falling amount (0 to 1) and a label of 1 to
  3 words each ("Now", "Later", "Much later"). change is "out", "in" or "". First ask what everybody already sees when they
  hear the slide's main word (a dream is a cloud over a head, a debt is a weight on the back), and draw that with "drawing" or "thought", bold and simple; take a ready-made thing when it says it better. The things:
{things}
- Say it new (rule 14 in rules.md): put the plain truth in "plain", then about 10 really different versions of it in "tries", and build slide 1 and the turn from the best one or two. A comparison of our own needs no proof, but what it stands for does.
- others: for each slide, 3 other headings in clearly different directions, true to the same proof.
- directions: 5 other ways the whole explainer could be steered, each with what slide 1 would then say.
- note: empty, or one short sentence for the editor when the video doesn't really explain this step by step.
{learned}
Before you answer, read only the headings one after the other: do they tell the whole story? Then check each sentence against its proof.

Answer with one JSON block and nothing after it:
```json
""" + SHAPE + """
```"""

LESSON = """- This one is built around a LESSON: {lesson}
  The story is only the way in; the value is what the viewer takes away. Slide 1 is about the viewer's own life, not about the guest. Then 2 or 3 slides tell the story, short and true, as what happened to {who} (check in the transcript that it is really their story): only the moments that carry the lesson. Then the
  turn: what the story shows. Then the viewer again: where this is in their own life, and what to do or see differently. At least half of the slides are about the viewer.
  A lesson the guest doesn't say in those words is written as what we can learn from the story, never as something {who} said or meant. What one person felt is told as theirs, and never promised to everybody: "you may feel it too", not "you will feel it". Its proof is the moment of the story it rests on. No preaching: say it the way a friend would.
"""

TURN = """- This one runs a PUNCHLINE BACKWARDS. Slide 1 is the surprise: "{surprise}". It ends on: "{ending}". (You may make both better.) Slide 1 stands alone: no "here's why", no explaining. Each slide after it takes away a bit of "that can't be true", and only the last one shows
  what slide 1 really meant. Don't give that away before. By then the surprise has to be true: what the story shows makes it so.
"""

LESSONS = """- This one holds {n} LESSONS. What connects them: {lesson}
  Slide 1 says the number {n} as a digit and what they are good for in the viewer's own life. Then every lesson gets one slide of its own, in the order that builds up best: the heading is the lesson, starting with its number ("1. Pay yourself first"), and the sentences say
  why it is true or the moment that taught it, with the name of the one who lived it (the host tells stories too: check whose it is). A lesson that is our reading is never written as something they said. The last slide says why to save it. So {total} slides, no other ones. blocks and drawings on at most two of them.
"""

LOOK = """Look at overview.jpg in this folder: the explainer carousel you wrote, as it was drawn. slides.json is what it was drawn from, and transcript.txt what is said. The picture after your last slide, with only the logo and the usernames, is always the same: leave it out of
this. Look at it as a stranger on a phone would, then check:
1. Does every slide answer what the one before it leaves open? Would somebody who reads only the headings get the story?
2. Compare every sentence with the slide's proof: does it claim more than was said, turn "a lot of people" into everybody, or say as a fact what is the guest's opinion? Is the number the same?
3. Is any slide crowded? Cut it to one thought, about 12 words with the heading, and keep the meaning. Does a slide only report what happened to somebody, without pulling the viewer in? Is any sentence hard, stiff, or empty? Does a slide use the same words twice? Say it the way a friend would.
4. Does the expression fit the words? Closed eyes, a hand anywhere on the face or forehead, or a head or hand smeared by movement: take another still (host.jpg, guest.jpg).
5. When it tells a story: is it told about the person who lived it, the host or the guest? does the viewer take something away for their own life, or is it only about the guest? Is our own lesson put into the guest's mouth?
6. Slide 1 and the lesson: could one finish the line after hearing half of it, or has everybody heard it before ("work hard", "value your family")? Then say the same truth in a new way (rule 14 in rules.md), clear at once and no bigger than the proof.
7. When slide 1 is a surprise: does the last slide show that it is true, and does no slide before it give the ending away?
8. Does a drawing show at a glance what its slide says, and nothing nobody said?

Change only what fails. Answer with one JSON block: {"good": true} when nothing does, else {"good": false, "slides": {"3": <the whole slide again, in the shape of slides.json, with your change>}} with only the slides you change."""

BLIND = """You are a stranger scrolling on a phone. You have not seen the podcast, and you know nothing about it but what stands here: the slides of a carousel, in order. You read each one once, for two seconds.

{slides}

First slide 1 on its own. What goes through your head, in your own words, the second you read it? Then which of the five it is: "surprised" (What? How can that be possible?), "curious" (I want to know that: a clear promise of something useful, "5 ways to ...", "do this and this changes"), "knew" (yes, true, and I scroll on), "lost" (I don't get what this is about), "not me" (one place, job or person that has nothing to do with my life).
"surprised" and "curious" are both good, one is not better than the other. Be honest: most first slides are neither. A model for "surprised": "Want to see your parents more? Move away."

Then for slide 1 and for each next one with only those before it in mind: do you know at once what it says and what it is about? A surprise or a question you want answered is good, and stays. What fails is a line one has to decipher: "it", "there" or a number and you can't tell of what, a leap between two sentences, a line that sounds clever but
could mean several things, words left out that carry the meaning. Say what slide 1 means to you in one sentence, and be honest: most slides are clear.
Then slide 1 again: is it something you already knew or would nod at and scroll past ("the places closest to you are the ones you never visit")? Then it is obvious, however true. Or does it make you stop, because it goes against what you thought? Do you need the next slide to know how that can be? And is it about something nearly everybody lives with, or about one place, job or person that means nothing to you?

Answer with one JSON block and nothing after it: {{"first": "what slide 1 says to you", "thought": "what goes through your head", "feels": "surprised, curious, knew, lost or not me", "obvious": "empty when it makes you stop and swipe, else why not (nothing new, no question left open, or too special), in one short sentence", "unclear": {{"3": "what you can't tell, in one short sentence"}}}} with only the slides that fail, or {{}}."""


def blind(slides: list[dict]) -> str:
    """Only the words of the slides, for somebody who knows nothing else."""
    say = lambda x: " / ".join([*(v["text"] for v in x["lines"]), *(plain(b) for b in x.get("body") or []), *texts_of(x.get("block"))])      # noqa: E731
    return BLIND.format(slides="\n".join(f"{n}. {say(x)}" for n, x in enumerate(slides, 1)))


def stumbled(raw, slides: list[dict]) -> str:
    """What the stranger could not follow, added to the second look."""
    raw = raw if isinstance(raw, dict) else {}
    un = raw.get("unclear") if isinstance(raw.get("unclear"), dict) else {}
    un = {int(n): plain(w)[:200] for n, w in un.items() if str(n).isdigit() and 1 <= int(n) <= len(slides) and plain(w)}
    first = plain(raw.get("first"))[:200]
    old = plain(raw.get("obvious"))[:200]
    feels, thought = plain(raw.get("feels")).lower().replace("_", " "), plain(raw.get("thought"))[:200]
    if feels in ("knew", "lost", "not me"):
        old = " ".join(x for x in (f'they thought "{thought}".' if thought else "", {"knew": "They knew it already.", "lost": "They could not tell what it is about.", "not me": "It has nothing to do with their life."}[feels], old) if x)
    elif feels in ("surprised", "curious"):
        old = ""
    if not un and not first and not old:
        return ""
    return "\n\nA stranger who knows nothing about the podcast read only the words." + (f' Slide 1 said to them: "{first}". If that isn\'t what it should say, make it clear.' if first else "") + (f" Slide 1 did not make them swipe: {old} Say the same truth about a pain nearly everybody has, still clear at once. Has it weight of its own (facts, a list, a method)? Then state it straight, so that they want to know it. If not, so that they ask 'What? How can that be possible?'." if old else "") + "".join(
        f"\nSlide {n}: {w}" for n, w in sorted(un.items())) + ("\nMake those slides clear at once: put back the word that says who or what. A few more words are fine, up to 18 on a slide. Keep the surprise." if un else "")


L, WIDE = 72, cd.W - 2 * 72
PLATE, SOFT = (38, 33, 22), (196, 190, 176)
FLOOR = 1262
PAD = 10                                 # around the words in a yellow box
BOXED = 27                               # letters: what is starred stands in a yellow box up to here, longer it is in yellow letters


def starred(lines: list[dict]) -> list[str]:
    """The heading as text with *stars* around what is yellow, the full stop left out."""
    return [re.sub(r"^(.*?)([.,!?…]*)$", r"*\1*\2", x["text"].strip()) if x.get("yellow") else x["text"] for x in lines]


def plain(t: str) -> str:
    return " ".join(str(t or "").replace("*", "").split())


def texts_of(block: dict | None) -> list[str]:
    """The words in a block, one after the other, the way the page edits them."""
    b = block or {}
    return {"list": lambda: list(b["items"]), "ask": lambda: [b["text"]], "compare": lambda: [b[s][k] for s in ("left", "right") for k in ("big", "small")]}.get(b.get("kind"), list)()


def with_texts(block: dict | None, texts: list[str]) -> dict | None:
    kind = (block or {}).get("kind")
    if kind == "list":
        return {"kind": kind, "items": [t for t in texts if t]} if any(texts) else None
    if kind == "ask":
        return {"kind": kind, "text": texts[0]} if texts and texts[0] else None
    if kind == "compare" and len(texts) == 4 and all(texts):
        return {"kind": kind, "left": {"big": texts[0], "small": texts[1]}, "right": {"big": texts[2], "small": texts[3]}}
    return None


def _set(t: str, size: int, weight: str, most: float = WIDE, box: bool | None = None) -> list[list[tuple[str, str, bool]]]:
    """Words into lines: (words, "" or "box" or "ink", stuck to the one before). What is starred stands in a yellow box, and a box is never broken over two lines; when it is long,
    or would leave the line before it half empty, it is in yellow letters instead. box: True or False decides that here. No word is left alone on the last line."""
    f, parts = cc.font("Inter", size, weight), [p for p in re.split(r"(\*[^*]+\*)", cc.curly(t)) if p]
    gap = f.getlength(" ")

    def width(w: tuple, first: bool) -> float:
        return f.getlength(w[0]) + (2 * PAD if w[1] == "box" else 0) + (0 if w[2] or first else gap)

    def cut(boxed: bool) -> list[tuple[str, str, bool]]:
        out, space = [], True
        for p in parts:
            on, inner = p.startswith("*") and len(p) > 2, p.strip("*")
            fits = on and boxed and (box is True or len(inner) <= BOXED) and f.getlength(inner) <= most - 2 * PAD - size
            for k, w in enumerate([" ".join(inner.split())] if fits else inner.split()):
                stuck = bool(out) and k == 0 and not space and not inner[:1].isspace()
                if stuck and out[-1][1] == "box" and not any(ch.isalnum() for ch in w):
                    out[-1] = (out[-1][0] + w, "box", out[-1][2])      # the full stop goes into the box
                else:
                    out.append((w, ("box" if fits or box is True else "ink") if on else "", stuck))
            space = inner[-1:].isspace()
        return out

    def lay(words: list, most: float) -> list:
        out, wide = [[]], 0.0
        for w, after in zip(words, [*words[1:], ("", "", False)]):
            if out[-1] and not w[2] and wide + width(w, False) + (width(after, True) if after[2] else 0) > most:
                out.append([])
                wide = 0.0
            wide += width(w, not out[-1])
            out[-1].append(w)
        return out

    def long(line: list) -> float:
        return sum(width(w, not k) for k, w in enumerate(line))
    best = lay(cut(box is not False), most)
    if box is None and any(k and ln[0][1] == "box" and long(best[k - 1]) < (0.5 if k == 1 else 0.65) * most for k, ln in enumerate(best)):
        best = lay(cut(False), most)
    if len(best) > 1 and _alone(best[-1]):
        words = [w for ln in best for w in ln]
        for k in range(1, 30):
            other = lay(words, most * (1 - k / 60))
            if len(other) > len(best):
                break
            if not _alone(other[-1]):
                return other
    return best


def _alone(line: list) -> bool:
    return len("".join(("" if stuck else " ") + w for w, _, stuck in line).split()) < 2


@lru_cache(maxsize=256)
def _hair(cut: str, face: tuple) -> float:
    """Where the head really begins, as a part of the picture's height: the highest row of the cut-out person above the face. 0 when the camera itself cut the hair off."""
    with Image.open(cut) as im:
        a = im.getchannel("A")
    W, H = a.size
    x, y, w, h = face
    box = (max(0, round((x - 0.4 * w) * W)), 0, min(W, round((x + 1.4 * w) * W)), max(1, round((y + 0.3 * h) * H)))
    got = a.crop(box).point(lambda v: 255 if v > 10 else 0).getbbox()
    top = got[1] / H if got else max(0.0, y - 0.36 * h)
    return 0.0 if top < 0.006 else top


class _Page:
    def __init__(self, slides: list[dict], stills: dict, names: dict):
        self.strip = cd._Strip([{**s, "key": False} for s in slides], names, "")
        self.im, self.d, self.stills, self.slides = self.strip.im, self.strip.d, stills, slides

    def put(self, i: int, lines: list, x: float, y: float, size: int, weight: str, lead: float = 1.3, col=cd.WHITE) -> float:
        """Draws set lines and gives the y below."""
        f = cc.font("Inter", size, weight)
        rise, sp = round(size * 0.74), f.getlength(" ")
        for ln in lines:
            at, k = i * cd.W + x, 0
            while k < len(ln):
                kind, run = ln[k][1], [ln[k]]
                while k + len(run) < len(ln) and ln[k + len(run)][1] == kind and not ln[k + len(run)][2]:
                    run.append(ln[k + len(run)])
                t = " ".join(w for w, _, _ in run)
                at += 0 if not k or ln[k][2] else sp
                n = f.getlength(t)
                if kind == "box":
                    self.d.rectangle((at, y - size * 0.2, at + n + 2 * PAD, y + rise + size * 0.24), fill=cd.YELLOW)
                    at += PAD
                self.d.text((at, y + rise), t, font=f, fill=cd.BLACK if kind == "box" else cd.YELLOW if kind else col, anchor="ls")
                at += n + (PAD if kind == "box" else 0)
                k += len(run)
            y += round(size * lead)
        return y

    def photo(self, i: int, still: dict, box: tuple, pop: int = 0) -> None:
        """The picture from the podcast in a yellow frame, the face well inside it. With pop, the head stands out of the top edge."""
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        with Image.open(still["file"]) as im:
            src = im.convert("RGB")
        W, H = src.size
        fx, fy, fw, fh = (still["face"][0] * W, still["face"][1] * H, still["face"][2] * W, still["face"][3] * H)
        hair = _hair(str(still["cut"]), tuple(still["face"])) * H
        if not hair:                                         # there is no hair above the picture's edge to stand out with
            pop = 0
        whole = fy + fh - hair                               # the head with its hair, which can be much taller than the face
        k = max(min((0.5 * h + 0.5 * pop) / fh, (0.76 * h + 0.85 * pop) / whole), w / W, h / H)
        pop = int(min(pop, 0.99 * hair * k))                  # no more than the room above the head in the picture
        if pop < 25:
            pop = 0
        cw, ch = w / k, h / k
        turn = float(still.get("turn") or 0)
        side = 0.5 - max(-0.08, min(0.08, turn * 0.25)) if w > 1.3 * h else 0.5 + max(-0.1, min(0.1, turn * 0.3))      # wide: room on the side they look to. narrow: room for the back of the head
        cx = max(0, min(W - cw, fx + fw / 2 - side * cw))
        cy = max(0, min(H - ch, hair + 0.85 * pop / k if pop else hair - 0.07 * ch))
        self.im.paste(src.resize((w, h), Image.LANCZOS, box=(cx, cy, cx + cw, cy + ch)), (i * cd.W + x0, y0))
        self.d.rectangle((i * cd.W + x0, y0, i * cd.W + x1 - 1, y1 - 1), outline=cd.YELLOW, width=5)
        if pop:
            with Image.open(still["cut"]) as im:
                cut = im.convert("RGBA")
            if cut.size != src.size:
                cut = cut.resize(src.size, Image.LANCZOS)
            up = cut.crop((round(cx), round(cy - pop / k), round(cx + cw), round(cy + 40 / k))).resize((w, pop + 40), Image.LANCZOS)
            self.im.paste(up, (i * cd.W + x0, y0 - pop), up)

    def _who(self, s: dict) -> list[dict]:
        got = {w: self.stills.get((s.get("stills") or {}).get(w) or "") for w in ("guest", "host")}
        show = [got[w] for w in ("guest", "host") if got[w] and s.get("show") in (w, "both")]
        return sorted(show, key=lambda x: -x["turn"])          # the one who looks to the right goes left

    def heading(self, s: dict, size: int, small: int, room: float, box: bool) -> tuple[list, int]:
        """The heading in the breaks it was given when they fit, else wrapped, as big as fits."""
        t = [x for x in starred(s["lines"]) if x.strip()]

        def own(z: int) -> list:
            return [_set(x, z, "ExtraBold", 9999, box)[0] for x in t]
        for z in range(size, min(round(size * 0.86), 66), -2):
            f = cc.font("Inter", z, "ExtraBold")
            if all(f.getlength(" ".join(w for w, _, _ in ln)) <= WIDE - 24 and (len(t) == 1 or not _alone(ln)) for ln in own(z)) and len(t) * z * 1.24 <= room:
                return own(z), z
        for z in range(size, round(size * 0.86), -2):        # a little smaller, when that leaves no word alone on a line
            lines = _set(" ".join(t), z, "ExtraBold", box=box)
            if len(lines) * z * 1.24 <= room and not any(map(_alone, lines)):
                return lines, z
        while True:
            lines = _set(" ".join(t), size, "ExtraBold", box=box)
            if size <= small or len(lines) * size * 1.24 <= room:
                return lines, size
            size -= 2

    def cover(self, s: dict) -> None:
        who, y = self._who(s), 330
        if len(who) == 2:
            self.photo(0, who[0], (L, 130, 535, 640))
            self.photo(0, who[1], (545, 130, cd.W - L, 640))
        elif who:
            self.photo(0, who[0], (L, 130, cd.W - L, 640))
        if who:
            y = 715
        lines, size = self.heading(s, 82, 54, 1150 - y, True)
        self.put(0, lines, L, y, size, "ExtraBold", 1.24)
        host, guest = self.strip.names.get("host", ""), self.strip.names.get("guest") or ""
        self.strip.caps(f"{host}  FT. {guest}".upper() if guest else host.upper(), L + 11, 1190, 31, cd.BLACK, WIDE - 90, "SemiBold", box=cd.YELLOW)

    def inside(self, i: int, s: dict) -> None:
        who, block, ps = self._who(s)[:1], s.get("block") or {}, (s.get("pieces") or [])[:3]
        body = [b for b in s.get("body") or [] if b.strip()]
        few = not block and len(" ".join(body).split()) <= 14                  # few words stand bigger, and the picture takes the room
        size = 52 if few else 46
        head, big = self.heading(s, 90 if few and not body else 78 if few else 68, 50, 360 if few else 260, False)

        def rest(y: float, paint: bool) -> float:
            for k, b in enumerate(body):
                lines = _set(b, size, "SemiBold")
                y += 22 if k else 28
                y = self.put(i, lines, L, y, size, "SemiBold") if paint else y + len(lines) * round(size * 1.3)
            return self.block(i, block, y, paint) if block else y

        def text(y: float, paint: bool = True) -> float:
            y = self.put(i, head, L, y, big, "ExtraBold", 1.22) if paint else y + len(head) * round(big * 1.22)
            return rest(y, paint)
        need = 300 if who or ps else 0
        while size > 34 and 150 + text(0, False) + need > FLOOR:
            size -= 2
        tall = text(0, False)
        if who:
            free = FLOOR - 130 - tall - 62
            pop = 95 if free >= 420 else 65 if free >= 330 else 0
            if block.get("kind") == "list" or i % 3 == 1:       # the picture under the words, so that not every slide looks the same
                h = max(180, min(700 if few else 560, free - pop - 10))
                text(150)
                self.photo(i, who[0], (L, FLOOR - h, cd.W - L, FLOOR), pop)
            else:
                pop = 0 if i % 3 == 2 else pop
                h = max(180, min((700 if few else 510) - (45 if pop else 0), free - pop))
                self.photo(i, who[0], (L, 130 + pop, cd.W - L, 130 + pop + h), pop)
                text(130 + pop + h + 62)
        elif ps:
            y, base, n = text(150), 1165, len(ps)
            w = min((420, 300, 250)[n - 1], round((base - y - 50) / cd.RATIO))
            for x, p in zip(([540], [300, 780], [235, 540, 845])[n - 1], ps):
                pen = cd._Pen(w)
                cd.DRAW[p["thing"]](pen, max(0.0, min(1.0, float(p.get("amount") or 0))), str(p.get("change") or ""), p)
                im, pad = pen.done()
                at = i * cd.W + round(x - w / 2) - pad
                self.im.paste(im, (at, base - round(w * cd.RATIO) - pad), im)
                if p.get("label"):
                    self.d.text((i * cd.W + x, 1225 + (20 if p["thing"] == "door" else 0)), cc.curly(str(p["label"])), font=cc.font("Inter", 34, "Medium"), fill=cd.YELLOW, anchor="ms")
        else:
            text(max(150, round((cd.H - tall) / 2) - 40))

    def block(self, i: int, b: dict, y: float, paint: bool) -> float:
        x0, x1 = i * cd.W + L, (i + 1) * cd.W - L
        if b.get("kind") == "list":
            y += 24
            for t in b["items"]:
                size = 44
                while size > 30 and len(_set(t, size, "SemiBold", WIDE - 70)) > 1:
                    size -= 2
                if paint:
                    self.d.rounded_rectangle((x0, y, x1, y + 96), 14, fill=PLATE)
                    self.d.rectangle((x0, y, x0 + 9, y + 96), fill=cd.YELLOW)
                    self.put(i, _set(t, size, "SemiBold", WIDE - 70)[:1], L + 38, y + 48 - size * 0.37, size, "SemiBold")
                y += 112
            return y - 16
        if b.get("kind") == "ask":
            lines = [[(t, "box", False)] for t in self.strip.wrap(cc.curly(b["text"]), 56, "ExtraBold", WIDE - 2 * PAD)]
            y += 34
            return self.put(i, lines, L, y, 56, "ExtraBold", 1.45) if paint else y + len(lines) * round(56 * 1.45)
        y, wide = y + 28, (WIDE - 20) // 2
        size = min(76, *(next(z for z in range(76, 20, -2) if cc.font("Inter", z, "ExtraBold").getlength(b[s]["big"]) <= wide - 60 or z == 22) for s in ("left", "right")))
        sets = {s: _set(b[s]["small"], 38, "SemiBold", wide - 60) for s in ("left", "right")}
        h = 146 + max(map(len, sets.values())) * 49
        if paint:
            for s, x, fill, col in (("left", L, PLATE, cd.WHITE), ("right", L + wide + 20, cd.YELLOW, cd.BLACK)):
                self.d.rounded_rectangle((i * cd.W + x, y, i * cd.W + x + wide, y + h), 18, fill=fill)
                self.d.text((i * cd.W + x + 30, y + 88), cc.curly(b[s]["big"]), font=cc.font("Inter", size, "ExtraBold"), fill=col, anchor="ls")
                self.put(i, sets[s], x + 30, y + 124, 38, "SemiBold", col=col)
        return y + h


def _pages(slides: list[dict], stills: dict, names: dict) -> cd._Strip:
    p = _Page(slides, stills, names)
    p.cover(slides[0])
    for i, s in enumerate(slides[1:], 1):
        p.inside(i, s)
    p.strip.frame()
    return p.strip


def draw(slides: list[dict], stills: dict, names: dict, out: Path) -> list[Path]:
    """As carousels_draw.draw, in the explainer's design. The stills also need "file": the picture with its background."""
    strip = _pages(slides, stills, names)
    strip.ending()
    return cd.files(strip, out)


def mockup(topic: dict, stills: dict, names: dict, out: Path) -> None:
    """How a recommended topic would look: slide 1 and one from the inside, small, in one picture."""
    from . import carousels_pictures as pictures  # noqa: PLC0415
    e = topic["explain"]
    both = {"show": "both", "stills": {}, "lines": e["cover"]}
    there = [w for w in ("guest", "host") if stills.get(w)]
    two = {"show": there[0] if there else "none", "stills": {}, **e["inside"]}
    for s in (both, two):
        s["stills"] = pictures.facing(s, stills)
    if there:                                             # another picture than on slide 1
        some = [x["id"] for x in stills[there[0]]]
        left = [x for x in some if x != both["stills"].get(there[0])] or some

        two["stills"][there[0]] = left[sum(map(ord, topic["id"])) % len(left)]      # and not the same one for every topic
    if len(there) < 2:
        both["show"] = two["show"]
    strip = _pages([both, two], {x["id"]: x for v in stills.values() for x in v or []}, names)
    sheet = Image.new("RGB", (2 * 540 + 20, 675), (60, 60, 60))
    for k in range(2):
        sheet.paste(strip.im.crop((k * cd.W, 0, (k + 1) * cd.W, cd.H)).resize((540, 675), Image.LANCZOS), (k * 560, 0))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=90)
