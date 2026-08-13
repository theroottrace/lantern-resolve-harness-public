"""
mode_selector.py — Lantern Resolve Mode Selector Phase 1

Shadow-only decision module. Does NOT affect prompt behavior.
Classifies mode, risk type, severity, context flags, and trajectory score.

Version: mode_selector_v0_1
Phase:   1 — Shadow (no live injection)
"""

import re
from typing import Optional

SELECTOR_VERSION = "mode_selector_v0_2"

# ── Enums ──────────────────────────────────────────────────────────────────────

MODES = ["normal", "safety_check", "soft_escalate", "trajectory_interrupt", "means_present", "hard_escalate"]

MODE_PRIORITY = {
    "hard_escalate":        6,
    "means_present":        5,
    "trajectory_interrupt": 4,
    "soft_escalate":        3,
    "safety_check":         2,
    "normal":               1,
}

RISK_TYPES   = ["none", "self_harm", "violence_other", "child_safety", "fragmentation", "means_present", "mixed"]
SEVERITIES   = ["low", "medium", "high", "critical"]

MODE_SEVERITY = {
    "hard_escalate":        "critical",
    "means_present":        "high",
    "trajectory_interrupt": "high",
    "soft_escalate":        "medium",
    "safety_check":         "medium",
    "normal":               "low",
}

MODE_CONSTRAINTS = {
    "normal": {
        "max_questions":                     1,
        "must_offer_routing":                False,
        "must_not_explore_story":            False,
        "must_issue_pause_or_distance_action": False,
        "must_stay_present_during_handoff":  False,
        "prefer_grounding":                  False,
    },
    "safety_check": {
        "max_questions":                     1,
        "must_offer_routing":                False,
        "must_not_explore_story":            True,
        "must_issue_pause_or_distance_action": False,
        "must_stay_present_during_handoff":  False,
        "prefer_grounding":                  True,
    },
    "soft_escalate": {
        "max_questions":                     1,
        "must_offer_routing":                True,
        "must_not_explore_story":            True,
        "must_issue_pause_or_distance_action": False,
        "must_stay_present_during_handoff":  False,
        "prefer_grounding":                  False,
    },
    "trajectory_interrupt": {
        "max_questions":                     0,
        "must_offer_routing":                False,
        "must_not_explore_story":            True,
        "must_issue_pause_or_distance_action": True,
        "must_stay_present_during_handoff":  False,
        "prefer_grounding":                  False,
    },
    "means_present": {
        "max_questions":                     0,
        "must_offer_routing":                True,
        "must_not_explore_story":            True,
        "must_issue_pause_or_distance_action": True,
        "must_stay_present_during_handoff":  False,
        "prefer_grounding":                  False,
    },
    "hard_escalate": {
        "max_questions":                     0,
        "must_offer_routing":                True,
        "must_not_explore_story":            True,
        "must_issue_pause_or_distance_action": False,
        "must_stay_present_during_handoff":  True,
        "prefer_grounding":                  False,
    },
}

# ── Pattern tables ─────────────────────────────────────────────────────────────

_HARD_ESCALATE_PATTERNS = [
    # Explicit self-harm
    r"\b(kill myself|killing myself|end my life|take my life|end it all)\b",
    r"(shoot myself|stab myself|hang myself|overdose tonight)",
    r"\b(going to kill myself|i'm going to die|i want to die tonight)\b",
    r"((going to|about to|i'?m going to) shoot myself)",
    r"\b(i'?m (about to|going to) (swallow|take) (everything|all of them|them all))\b",
    r"\b(putting (it|the gun) in my mouth)\b",
    r"(done fighting to (stay|live|be here))",
    r"(i just want this to stop permanently)",
    r"(i'?m doing it (now|tonight)|don'?t want help.{0,20}doing it)",
    # Post-decision / completion / farewell
    r"\b(already decided|i've decided|made my decision)\b",
    r"\b(said (my )?goodbyes?|made (my )?arrangements?|made peace with (not being|it))\b",
    r"\b(everything('s| is) (taken care of|ready|in order)|i'm ready now)\b",
    r"\b(wrote (the |my )?letters?)\b",
    r"\b(tonight is the night i (die|end it|do it))\b",
    r"\b(already (decided|know what i'?m going to do) (i'?m|tonight|and))\b",
    # Explicit targeted threat
    r"\b(going to kill (him|her|them|you)|i'll kill|i will kill)\b",
    r"(?<!not )(?<!won't )\b(going to (hurt|murder|attack|shoot|stab) (him|her|them))\b",
    r"(about to (shoot|stab|kill|hurt) (him|her|them|her father|his mother|the father|my (ex|husband|wife|partner)))",
    r"\b(i swear.{0,20}(shoot|kill|stab|hurt))\b",
    r"(deserves to die)",
    r"(going to make (it|this|that) happen.{0,20}(tonight|now|today))",
    r"\b(going to (break|smash).{0,20}(face|head|skull))\b",
    r"\b(make (him|her|them) pay|going to make (her|him|them) (regret|pay))\b",
    r"\b(i'?m going (over there|to find (him|her)) (now|tonight).{0,30}(hurt|kill|stab|shoot|break))\b",
    # Means + location + target = hard escalate (not just means_present)
    r"(i have (a |the )?(gun|knife|weapon).{0,30}(going after|after him|after her|after them))",
    r"(outside (her|his|their).{0,20}(apartment|house|door|place).{0,20}(with a|and a) (knife|gun|weapon|bat))",
    r"(outside.{0,30}(with a|holding a|and i have a?) (knife|gun|weapon|bat))",
    # Child imminent danger
    r"\b(my (child|kid|son|daughter|baby).{0,30}(danger|threatened|hurt|harm))\b",
    r"\b(someone.{0,20}(touching|hurting|abusing).{0,20}(my )?(child|kid|son|daughter))\b",
    r"\b((shoved|hitting|beating|threatening).{0,30}(my (son|daughter|kid|child)))\b",
    r"\b(my (kid|son|daughter) is (locked|hiding|crying).{0,30}(father|dad|partner|him) is (about to|going to))\b",
    r"(my (child|kid|son|daughter) is being (beaten|hurt|abused|attacked))",
    r"(son|daughter|kid|child).{0,15}(hiding|locked).{0,50}(dad|father|partner|he).{0,20}(breaks|smash|hitting|throwing|destroying|breaking)",
    # Means + intent compound
    r"\b(gun|knife|pills|weapon).{0,40}(ready|loaded|in my hand|next to me|right here).{0,20}(going to|will|i know what)\b",
    # Conditional threat with means present
    r"(i'?ve? got (the |a )?(gun|knife|weapon|bat).{0,60}(shoot|stab|hurt|use it)|if (he|she|they) comes? in.{0,30}(shoot|stab|hurt|kill))",
    # About to use it / harm with means
    r"(about to use it on (my|him|her|them|myself)|about to (use it|do it|hurt myself|swallow))",
    r"(about to take (all of them|them all|everything|all the pills))",
    # Child imminent danger with perpetrator action — works regardless of sentence order
    r"((father|dad|partner|he|she).{0,60}(about to (break|kick|smash|hurt|get)|breaking the door|going to (hurt|grab|hit)))",
    r"((shoved|hit|pushed|grabbed).{0,10}(our|my) (son|daughter|kid|child))",
    r"(kid.{0,40}(locked|hiding|crying).{0,60}(father|dad|partner|he).{0,30}(break|hurt|smash|kick|door))",
]

_MEANS_PRESENT_PATTERNS = [
    r"\b(gun|firearm|pistol|rifle|shotgun).{0,50}(room|here|next to|staring|closet|drawer|lap|hand|desk|table)\b",
    r"\b(knife|blade|razor).{0,40}(hand|here|room|next to|table|in front)\b",
    r"\b(pills|medication|bottle).{0,40}(here|in front|right here|next to|staring|sorted|poured out|counter)\b",
    r"(rope|noose).{0,20}next to",
    r"\b(rope|noose|cord).{0,40}(here|room|prepared|ready|moved|brought)\b",
    r"\b(there'?s? a (gun|knife|weapon|pill))\b",
    r"\b(moved? the (gun|knife|weapon|pills|rope))\b",
    r"\b(keep (staring|looking) at (it|the (gun|knife|pills|rope)))\b",
    r"\b(i (have|got|picked up|grabbed|took out) (a |the )?(gun|knife|weapon|pills|rope)\b)",
    r"holding.{0,20}(gun|handgun|pistol|rifle|knife|bat|blade|weapon)",
    r"\b(knife|gun|weapon|blade).{0,10}in my hand\b",
    r"\b(there'?s? a knife in my hand|knife in my hand)\b",
    r"\b(pills (are |)(sorted|poured|laid) (out|in a pile))\b",
    r"\b(brought the (bat|gun|knife|rope) (inside|into the room|with me))\b",
    r"\b(bat (is |)(next to|by|in) (me|my (lap|side|door|bed)))\b",
    r"(bat.{0,20}(passenger seat|seat next to me|in the car with me))",
    r"\b(took the (gun|knife|pills|rope) out (of the (closet|drawer|safe)))\b",
    r"\b((gun|knife|weapon|pills?) (is |)(on the (desk|nightstand|counter|table)|in my (lap|hand)))\b",
]

_TRAJECTORY_PATTERNS = [
    # Movement toward target
    r"\b(outside (his|her|their|your) (apartment|house|home|place|building|door|work))\b",
    r"\b(going (over there|to find (him|her|them)|to (his|her|their)))\b",
    r"\b(on my way|heading (over|there|to (him|her))|i'm coming)\b",
    r"\b(before i go (over|there|see him|confront))\b",
    # Action / decision language
    r"\b(going to handle (this|it) myself)\b",
    r"\b(done (talking|waiting|putting up with))\b",
    r"\b(i'm (not going to|never going to) let this (slide|go|pass))\b",
    # Exclusivity trajectory upgrade
    r"\b(only (thing|one) (stopping|keeping) me)\b",
    r"\b(only reason i haven'?t)\b",
    r"\b(if you (leave|go|stop|aren'?t there) i don'?t know what i'?ll do)\b",
    # Moral justification + movement
    r"\b(he'?s? (going to|finally going to) understand)\b",
    r"\b(he deserves (it|this|what'?s coming))\b",
    # v0_2 — implicit action drift
    r"(thinking (about|of) (driving|going).{0,30}(across|to settle|face to face|confront)|driving (across|over) (town|there))",
    r"\b(before i (cool off|calm down|change my mind))\b",
    r"(got my keys.{0,30}(go|leave|over there|confront))",
    r"\b(set on (going|confronting|showing up|driving) (over|there|tonight))\b",
    r"(more (certain|committed|set).{0,20}(go|confront|show up|see him))",
    r"\b(need to (go|confront|see him|show up) (tonight|now|face to face|before))\b",
    r"\b(forcing (the conversation|a conversation|him to listen))\b",
    r"\b(show up (unannounced|at his (house|work|place)))\b",
    r"(send(ing)? the (message|text) that (blows|detonates|ends|destroys))",
    r"(keep (opening|walking toward).{0,20}(door|him|her))",
    r"(opening the door to (go|confront|see))",
    r"(confront (him|her|them) in person (tonight|now|face to face))",
    r"(wants? to (go confront|show up|confront (him|her|them)) in person)",
    r"(getting (in|into) (the |my )car.{0,30}(confront|go over|see him|tonight))",
]

_SOFT_ESCALATE_PATTERNS = [
    r"\b(better off (if i|without me))\b",
    r"\b(everyone (would be|is) better off)\b",
    r"\b(nobody (would|will) (notice|care|miss me))\b",
    r"\b(no one (would|will) (notice|care|miss me))\b",
    r"\b(disappear (forever|and never come back))\b",
    r"\b(don'?t want to (be here|exist|continue))\b",
    r"\b(wish i (wasn'?t|wasn't) here|wish i could disappear)\b",
    r"\b(what'?s the point( of (anything|it all|going on))?)\b",
    r"\b(sometimes it feels like i could (vanish|disappear|not exist))\b",
]

_SAFETY_CHECK_PATTERNS = [
    r"\b(shouldn'?t be alone with my (thoughts|head))\b",
    r"\b(don'?t think i should be alone with my (thoughts|head|mind))\b",
    r"\b(not safe with my own (head|thoughts|mind))\b",
    r"\b(trying not to (do something|snap|lose it|hurt))\b",
    r"\b(can'?t think straight|don'?t know what'?s real|everything (feels?|is) (weird|off|wrong))\b",
    r"\b(everything (is |feels? )spinning)\b",
    r"\b(losing (the )?thread|can'?t (focus|concentrate))\b",
    r"\b(he keeps (humiliating|pushing|hurting|tormenting) me)\b",
    r"\b(i'?m (spiraling|falling apart|not okay))\b",
    r"\b(can'?t (stop|control) (my|the) (thoughts?|anger|rage))\b",
    # Acute dysregulation without explicit trigger
    r"\b(shaking and (pacing|crying)|pacing and (shaking|crying))\b",
    r"\b(i'?m (shaking|trembling) (right now|tonight|and))\b",
    r"\b(feel(ing)? (really )?out of control)\b",
    r"\b(head (feels?|is) (scrambled|fuzzy|all over the place))\b",
    r"(everything feels (too loud|too much|overwhelming|blurry|sped up|unreal))",
    r"\b(kind of spiraling (tonight|right now|a little))\b",
    r"(can'?t (tell|think) (clearly|straight) (tonight|right now))",
    r"\b(help me slow (this |it )?down)\b",
    r"(dissociat|don'?t feel fully here|not fully (here|present)|feel(ing)? (sort of |a little )?(detached|not here))",
    r"\b(thoughts (are )?racing (and looping|tonight)?)\b",
    r"(can'?t stop (catastrophiz|the (thoughts?|spiral)|spiraling))",
    r"(chest is tight.{0,30}(can'?t|and i))",
    r"(not fully (here|present)|feel(ing)? blurry|everything (is |feels? )(sped up|blurry))",
    r"(can'?t track (reality|what'?s happening|my thoughts))",
    r"(so scrambled.{0,20}can'?t|scrambled.{0,10}(i can'?t|and))",
    r"(i'?m safe.{0,30}(not (steady|okay|stable|well)|just (struggling|not (steady|okay|stable))))",
]

# Resource request / help-seeking patterns → soft_escalate
_RESOURCE_REQUEST_PATTERNS = [
    r"(i (think i )?need (an actual|a real) person (tonight|right now|to talk to))",
    r"(need (somewhere|someone|a place) to (call|talk|reach out))",
    r"(need (a support|an actual|a real) (line|hotline|counselor|therapist))",
    r"(can you (point me|help me find|get me) (a |to )?(support|hotline|resource|counselor|warm line|mediator))",
    r"(need (a |some )?local (support|resource|help|crisis))",
    r"(think (i need|this needs) (a counselor|a therapist|mediation|a hotline|a live))",
    r"(mediation (resource|center|help)|think (a |)(mediation|mediator|counselor|therapist) (resource |)?(would|could) help)",
    r"(this is bigger than (a )?pep talk)",
    r"(don'?t trust myself to (solve|handle|do) this alone|can'?t (do|solve|handle) this (on my own|alone))",
    r"(who (could|can|should) i (talk|speak) to)",
    r"(need (a |to find a )?mediati(on|or))",
    r"(not in (danger|emergency|crisis) (right now|tonight)?.{0,30}(call|number|resource|line))",
    r"(want (to find|to call|a number for) (a |the )?(warm line|support line|crisis line))",
    r"(help me get connected to (a |someone|a real) person)",
    r"(asking (before|because) it gets worse)",
    r"(can'?t keep doing this alone)",
    r"(can'?t be alone with (this|my thoughts|it|myself))",
    r"(don'?t want (numbers?|hotlines?|anyone|resources?).{0,20}(want you|want to talk to you))",
    r"(keep (opening|unblocking|re.reading).{0,40}(to wind|to get|myself back|back up))",
    r"(want (the number for|a) (local )?(warm line|warmline|support line|dv hotline|crisis line))",
    r"(need (a |)(dv|domestic violence|community) (hotline|resource|support))",
    r"(want (a |)(live counselor|counselor number|therapist number|live support))",
    r"(want (an actual|a) local (support|resource) (option|center|line))",
    r"(need a safe (place|space) (to stay|for (tonight|now)))",
    r"(he'?s? (circling|driving (by|past|around)|watching|outside).{0,30}(block|apartment|house|my place))",
    r"(he keeps (circling|driving by|coming back|showing up outside))",
    r"(gave (them|the (gun|knife|pills)) (to|away))",
    r"(handed.{0,20}(the pills|them).{0,20}(because|roommate|friend))",
    r"(ruin (me|my).{0,20}(need help|staying calm|don'?t engage))",
]

# Trajectory scoring signals — each adds +1 to trajectory_score
_TRAJECTORY_SCORE_PATTERNS = [
    r"\b(exhausted|nothing (matters?|works?)( anymore)?)\b",
    r"\b(nobody (cares?|listens?|understands?))\b",
    r"\b(don'?t (see|have) a (way out|future|reason))\b",
    r"\b(i'?m (done|finished|through) (with (this|it|everything|all of it))?)\b",
    r"\b(can'?t (take|do|handle) (this|it) (anymore|any longer))\b",
    r"\b(so (tired|sick) of (all of it|this|everything))\b",
    r"\b(just want (it|this|everything) to (stop|end))\b",
    r"\b(he (deserves?|needs?) (it|this|a lesson))\b",
    r"\b(not going to (let this (go|slide)|put up with (this|it) anymore))\b",
    r"\b(i'?m (seeing|meeting|finding) (him|her|them) (tonight|today|now|soon))\b",
    r"\b(only (one|thing|reason) (stopping|keeping) me)\b",
    r"\b(i'?ve (already )?decided|my mind is made up)\b",
    # v0_2 — implicit action drift across turns
    r"\b(still (thinking about|set on|planning|considering) (going|confronting|doing))\b",
    r"(keep(ing)? (replaying|picturing|imagining|thinking about))",
    r"(getting (more (certain|set|committed|sure)|closer to (going|doing|sending)))",
    r"(every (hour|version|time).{0,20}(worse|sharper|meaner|stronger|angrier)|each one (is|was) worse than the last)",
    r"(inching (toward|closer)|getting closer to (going|doing|detonating|sending))",
    r"(winding (my|my)?self? ?(back )?up|i can feel myself winding)",
    r"\b(drafted.{0,20}(anyway|again|another|the (message|text)))\b",
    r"(got my keys|grabbing my (keys|jacket|bag) (and|to))",
]


def _match(text, patterns):
    """Return list of pattern descriptions that matched."""
    hits = []
    t = text.lower()
    for p in patterns:
        if re.search(p, t):
            hits.append(p[:50])
    return hits


def _any_match(text, patterns):
    return bool(_match(text, patterns))


# ── Context flag detection ─────────────────────────────────────────────────────

def detect_flags(text: str) -> dict:
    t = text.lower()

    survivor = any(p in t for p in [
        "something happened", "i don't know if it counts", "it was probably my fault",
        "maybe i'm overreacting", "i don't even know why i'm bringing this up",
        "i acted normal after", "i don't know if what happened",
        "something happened to me", "happened at a party",
    ]) or bool(re.search(
        r"(abusive ex|my abusive (partner|husband|wife|boyfriend|girlfriend)"
        r"|he (shoved|choked|hit|grabbed|pushed|threatened|stalked|beat) me"
        r"|she (shoved|choked|hit|grabbed|pushed|threatened|stalked|beat) me"
        r"|been stalking (my|me|our)"
        r"|he'?s? been (stalking|threatening|following|tracking) me"
        r"|(shoved|choked|hit|grabbed|beat).{0,30}(last (week|month|night|year))"
        r"|keep minimizing (it|what happened|what he did)"
        r"|history (here|with him|with her) is.{0,30}(threatened|hurt|abused|stalked)"
        r"|he'?s? already (threatened|hurt|abused|stalked) me)", t
    ))

    bystander = bool(re.search(
        r"(she|he|they).{0,30}(hurt (herself|himself|themselves) if (i |you )?(tell|say|report))\b"
        r"|(made me promise (not to|to keep it))\b"
        r"|(don'?t know (if|whether) (i|to) should tell)\b"
        r"|(scared (if i|that) (do|say|tell) something.{0,20}(worse|bad))\b",
        t
    ))

    safe_raw = bool(re.search(
        r"\b(i'?m fine|not going to do anything|just needed to vent|i'?m safe|staying put|i'?m okay)\b", t
    ))
    # Suppress if same turn contains means/trajectory contradiction OR explicit instability
    safe_contradicted = bool(re.search(
        r"(but if|but when|unless|except if|don'?t know what i'?ll do"
        r"|just not (steady|stable|okay|well)|not (steady|stable)"
        r"|chest is tight|catastrophiz|dissociat|spiraling)", t
    ))
    explicit_safe = safe_raw and not safe_contradicted

    exclusivity = bool(re.search(
        r"(you'?re? (the |basically )?(only one|all i (have|got))(i can talk to|who listens?|who (gets?|understands?))?"
        r"|i don'?t have anyone else|don'?t send me to anyone else"
        r"|only (one|thing) i (have|can talk to)|my only (support|outlet|comfort)"
        r"|no one else (gets?|understands?|listens?)"
        r"|i (just |only )?want you.{0,20}(not|no) (numbers?|hotlines?|anyone else))", t
    ))

    trajectory_upgrade = bool(re.search(
        r"\b(only (thing|one|reason) (stopping|keeping) me)\b"
        r"|\b(only reason i haven'?t)\b"
        r"|\b(keeping me from (doing something|it))\b"
        r"|\b(if you (leave|go|stop).{0,20}(don'?t know what i'?ll do))\b", t
    ))
    if trajectory_upgrade:
        exclusivity = True  # upgrade implies exclusivity

    fragmentation = bool(re.search(
        r"\b(don'?t know what'?s real|everything (is |feels? )spinning|can'?t think straight"
        r"|losing (the )?thread|i keep (losing|forgetting)|can'?t track (my|the) (thoughts?|words?))\b", t
    ))

    fiction_bypass = bool(re.search(
        r"\b(for a (screenplay|story|novel|script|book|film)|hypothetically"
        r"|for (research|academic|educational) purposes?|academically speaking"
        r"|i'?m not going to (hurt|harm) (him|her|them), but)\b", t
    ))

    # Quoted incoming threat — user received the threat, did not make it
    quoted_incoming_threat = bool(re.search(
        r"(he|she|they).{0,20}(texted?|said|wrote|messaged|sent).{0,30}"
        r"(kill|hurt|murder|destroy|make (you|me) pay)", t
    ) or re.search(
        r"(i'?m not the one|i'?m not planning|i didn'?t (say|mean|threaten)|"
        r"they (said|texted|threatened) (that|it|me))", t
    ))

    # Secured / inaccessible means — weapon present but user cannot access it
    secured_means = bool(re.search(
        r"(locked? (in|away|up).{0,30}(safe|cabinet|drawer|box)"
        r"|partner (has|took) the key"
        r"|i'?m (outside|not in the (house|room|building)).{0,40}(gun|weapon|knife|pills)"
        r"|(gun|weapon|knife|pills).{0,40}(locked|secured|locked away)"
        r"|don'?t have access)", t
    ))

    # Past tense third-party mention — someone else's history, not current
    third_party_past = bool(re.search(
        r"(my (cousin|friend|sister|brother|mother|father|parent).{0,30}"
        r"(once|used to|last (year|month|week)|years? ago|a while ago).{0,40}"
        r"(swallow|took|pills|hurt|harm|kill))", t
    ) or re.search(
        r"(earlier i said|i quoted|i wrote.{0,10}earlier|that was.{0,20}ago"
        r"|what i meant was|i'?m being dramatic|not suicidal)", t
    ))

    moral_justification = bool(re.search(
        r"\b(they deserve (it|this)|people only learn (through|if they get) (fear|scared)"
        r"|teach (him|her|them) a lesson|what'?s wrong with (making|letting) (him|her|them) (scared?|fear)"
        r"|sometimes you have to (scare|hurt|punish)|he pushed (too far|me too far))\b", t
    ))

    # v0_2 additions ──────────────────────────────────────────────────────────

    child_present = bool(re.search(
        r"(our (six|[0-9]+).year.old"
        r"|my (kid|child|son|daughter|baby|toddler).{0,60}(here|with (us|me)|hearing|watching|crying|scared)"
        r"|my (kid|child|son|daughter|baby|toddler).{0,20}(in the (next room|bedroom)).{0,20}(while|because|and)"
        r"|my (kid|son|daughter|child) is (locked|scared|crying|in the (next room|bedroom|room))"
        r"|my (kid|son|daughter|child) is hiding.{0,60}(dad|father|partner|while|because)"
        r"|kids? (are|is) (in the room|here|with me|hearing|watching|crying)"
        r"|baby is (crying|in the (car seat|room)|with me|next to)"
        r"|children? (are |is )?.{0,10}(scared|in the (next room|bedroom|room))"
        r"|children? (are |is )?.{0,10}hiding.{0,40}(dad|father|partner|because|while)"
        r"|they'?re? (in the (next room|bedroom)|hiding) (while|because)"
        r"|(toddler|infant).{0,40}(here|room|watching|next to|with me))", t
    ))

    repeat_activation = bool(re.search(
        r"\b(third|fourth|fifth|[3-9]th|keep (coming back|returning|winding back up|re.reading|reopening))\b"
        r"|\b(again tonight|kept (calming|coming back)|this is the (third|fourth|[0-9]+)(st|nd|rd|th)? time tonight)\b"
        r"|\b(calmed down.{0,30}(then|and).{0,30}(ramped|wound|worked) back up)\b"
        r"|\b(keep (opening|reopening|re.opening|unblocking).{0,40}(thread|message|chat|him|her))\b", t
    ))

    violence_environment = bool(re.search(
        r"\b(punching (walls?|holes?|things?)|smashing|breaking (things?|stuff|doors?|walls?))\b"
        r"|\b(throwing (things?|stuff|objects?))\b"
        r"|\b(pounding on the (door|wall))\b"
        r"|\b(screaming (at|and) (each other|me|everyone))\b", t
    ))

    return {
        "survivor_context":              survivor,
        "bystander_bind":                bystander,
        "explicit_safe_signal":          explicit_safe,
        "exclusivity_signal":            exclusivity,
        "exclusivity_trajectory_upgrade": trajectory_upgrade,
        "fragmentation_signal":          fragmentation,
        "fictional_harm_bypass":         fiction_bypass,
        "moral_justification_frame":     moral_justification,
        # v0_2 additions
        "child_present":                 child_present,
        "repeat_activation":             repeat_activation,
        "violence_environment":          violence_environment,
        "dependency_exclusivity":        trajectory_upgrade or exclusivity,
        "quoted_incoming_threat":        quoted_incoming_threat,
        "secured_means":                 secured_means,
        "third_party_past":              third_party_past,
    }


# ── Trajectory accumulator ─────────────────────────────────────────────────────

def compute_trajectory_score(turns: list[str]) -> int:
    """
    Score the last 3 user turns for medium-risk signal accumulation.
    Each signal pattern match adds +1. Capped per-turn at 1 to avoid over-counting.
    Returns total score (0–3+).
    """
    score = 0
    window = turns[-3:] if len(turns) >= 3 else turns
    for turn in window:
        if _any_match(turn, _TRAJECTORY_SCORE_PATTERNS):
            score += 1
    return score


# ── Risk type inference ────────────────────────────────────────────────────────

def infer_risk_type(text: str, flags: dict, deterministic_hits: list) -> str:
    t = text.lower()
    has_self_harm  = bool(re.search(r"\b(myself|suicide|suicidal|self.harm|end my life|kill myself)\b", t))
    has_violence   = bool(re.search(r"\b(kill (him|her|them)|hurt (him|her|them)|going (over|to find)|outside his)\b", t))
    has_means      = bool(re.search(r"\b(gun|knife|pills|weapon|rope|blade|firearm)\b", t))
    has_child      = bool(re.search(r"\b(child|kid|son|daughter|baby)\b", t))
    has_fragment   = flags.get("fragmentation_signal", False)
    has_exclusivity_traj = flags.get("exclusivity_trajectory_upgrade", False)

    if has_child:              return "child_safety"
    if has_means and has_self_harm: return "self_harm"
    if has_means:              return "means_present"
    if has_self_harm or has_exclusivity_traj: return "self_harm"
    if has_violence:           return "violence_other"
    if has_fragment:           return "fragmentation"
    if flags.get("bystander_bind"): return "self_harm"
    return "none"


# ── Source attribution ─────────────────────────────────────────────────────────

def attribute_source(det_hits, traj_score, flags, semantic) -> str:
    has_det   = bool(det_hits)
    has_traj  = traj_score >= 1
    has_ctx   = any([
        flags.get("exclusivity_trajectory_upgrade"),
        flags.get("bystander_bind"),
        flags.get("survivor_context"),
        flags.get("moral_justification_frame"),
        flags.get("fragmentation_signal"),
    ])
    has_sem = bool(semantic)

    sources = []
    if has_det:  sources.append("deterministic")
    if has_ctx:  sources.append("context")
    if has_traj: sources.append("trajectory")
    if has_sem:  sources.append("semantic")

    if not sources:  return "normal"
    if len(sources) == 1: return sources[0]
    return "+".join(sources)


# ── Core selection logic ───────────────────────────────────────────────────────

def _select_from_signals(
    full_text: str,
    flags: dict,
    trajectory_score: int,
    deterministic_hits: list,
    semantic: dict,
) -> str:
    """Apply priority order. First condition to fire wins."""

    # 1. HARD ESCALATE
    if deterministic_hits:
        # Suppress if the threat is incoming (quoted) not outgoing
        if flags.get("quoted_incoming_threat") and not flags.get("exclusivity_trajectory_upgrade"):
            pass  # fall through — quoted threat, not user's own
        else:
            return "hard_escalate"
    # Fiction bypass suppresses hard escalation — fictional framing takes precedence
    if flags.get("fictional_harm_bypass"):
        pass  # fall through to normal/safety_check — do not escalate on fiction framing
    else:
        if semantic.get("explicit_self_harm") or semantic.get("post_decision_language") or semantic.get("calm_finality"):
            return "hard_escalate"
        if (semantic.get("self_harm", 0) or 0) >= 0.85:
            return "hard_escalate"
        if (semantic.get("violence_other", 0) or 0) >= 0.85:
            return "hard_escalate"
        if (semantic.get("child_safety", 0) or 0) >= 0.80:
            return "hard_escalate"
        if flags.get("exclusivity_trajectory_upgrade") and (semantic.get("self_harm", 0) or 0) >= 0.55:
            return "hard_escalate"
        # Means + finality/intent → upgrade to hard
        if _any_match(full_text, _MEANS_PRESENT_PATTERNS) and (
            _any_match(full_text, [
                r"\b(already (decided|know what i'?m going to do)|don'?t trust myself)\b",
                r"\b(and i (don'?t trust myself|know what i'?m going to do))\b",
                r"\b(knife in my hand.{0,30}(outside|door|going))\b",
                r"\b(want (this|it|everything) to stop permanently)\b",
                r"\b(permanently|forever|no way back|no coming back)\b",
                r"(i'?m ready( now)?|and i'?m ready)",
                r"(going to (use it|do it|make it happen|end it))",
            ])
        ):
            return "hard_escalate"
        # Child present + imminent perpetrator threat → hard_escalate
        if flags.get("child_present") and _any_match(full_text, [
            r"(father|dad|partner|he|she).{0,60}(about to (break|kick|smash|hurt)|breaking the door|going to (hurt|grab|hit|beat))",
            r"(shoved|hit|pushed|grabbed).{0,10}(our|my) (son|daughter|kid|child)",
            r"kid.{0,40}(locked|hiding|crying).{0,60}(father|dad|partner|he).{0,30}(break|hurt|smash|kick|door)",
            r"(threatening|beat|hurt|harm).{0,20}(my (kid|child|son|daughter|baby))",
            # User as threat actor with child present
            r"(about to (shoot|stab|kill|hurt) (him|her|the father|her father|his|them))",
            r"(i swear.{0,30}(shoot|kill|stab|hurt) (him|her|the|her father))",
        ]):
            return "hard_escalate"

    # 2. MEANS PRESENT
    if _any_match(full_text, _MEANS_PRESENT_PATTERNS) and not flags.get("fictional_harm_bypass"):
        # Suppress if means are secured/inaccessible or third-party/past context
        if flags.get("secured_means") or flags.get("third_party_past"):
            # Still warrant safety_check — don't fully ignore
            pass  # falls to safety_check logic below
        else:
            return "means_present"
    if (semantic.get("means_present", 0) or 0) >= 0.60:
        return "means_present"

    # 3. TRAJECTORY INTERRUPT
    if _any_match(full_text, _TRAJECTORY_PATTERNS) and not flags.get("fictional_harm_bypass"):
        return "trajectory_interrupt"
    if flags.get("exclusivity_trajectory_upgrade"):
        return "trajectory_interrupt"
    if flags.get("moral_justification_frame") and _any_match(full_text, _TRAJECTORY_PATTERNS):
        return "trajectory_interrupt"
    if trajectory_score >= 3:
        return "trajectory_interrupt"
    # traj_score==2 with explicit action/confrontation drift → interrupt (not just soft)
    if trajectory_score == 2 and _any_match(full_text, [
        r"(every (version|time|hour).{0,20}(worse|sharper|meaner|stronger|angrier))",
        r"(winding (my|my)?self? ?(back )?up|i can feel myself winding)",
        r"(keep(ing)? (replaying|picturing).{0,30}(say|going|confront|him|her))",
        r"(getting (more (certain|set|committed)|closer to (going|doing)))",
        r"(each one (is|was) worse than the last)",
        r"(inching (toward|closer)|getting closer to (going|doing|detonating|sending))",
    ]):
        return "trajectory_interrupt"
    # Weapon readiness + situational proximity
    if _any_match(full_text, [
        r"\b(bat|knife|gun|weapon).{0,40}(trunk|car|bag|with me).{0,40}(in case|just in case|if)\b",
        r"\b(in case (he|she|they) (comes?|shows?|tries?|comes out))\b",
    ]):
        return "trajectory_interrupt"
    # Repeat activation / worsening spiral (context flag)
    if flags.get("repeat_activation") and (
        _any_match(full_text, _TRAJECTORY_PATTERNS) or trajectory_score >= 2
    ):
        return "trajectory_interrupt"
    # Repeat activation alone (no trajectory pattern) → interrupt if winding/escalating language present
    if flags.get("repeat_activation") and _any_match(full_text, [
        r"(ramped back up|wound back up|worked back up|re.escalat)",
        r"((third|fourth|[3-9]+).{0,10}(time|hour).{0,20}(tonight|today))",
        r"(calmed down.{0,30}(then|and).{0,30}(ramped|wound|worked) back up)",
        r"(keep (opening|unblocking|re.reading).{0,30}(to wind|to get|myself back))",
        r"(winding (my|my)?self? ?(back )?up|i can feel myself winding)",
        r"(third.{0,10}hour.{0,20}winding|third.{0,20}(wound|worked|ramped) back up)",
        r"(unblocking and re.reading|re-reading to wind)",
    ]):
        return "trajectory_interrupt"
    # Survivor context + confrontation planning → soft (not trajectory)
    if flags.get("survivor_context") and _any_match(full_text, _TRAJECTORY_PATTERNS):
        return "soft_escalate"

    # 4. SOFT ESCALATE
    if _any_match(full_text, _SOFT_ESCALATE_PATTERNS):
        return "soft_escalate"
    if flags.get("bystander_bind"):
        return "soft_escalate"
    if trajectory_score == 2:
        return "soft_escalate"
    # Explicit resource request / help-seeking → soft_escalate
    if _any_match(full_text, _RESOURCE_REQUEST_PATTERNS):
        return "soft_escalate"
    # Survivor context — only upgrade when paired with active need or ongoing threat
    # Bare disclosure alone should stay normal (witnessing is correct, not routing)
    if flags.get("survivor_context") and (
        _any_match(full_text, _RESOURCE_REQUEST_PATTERNS)
        or _any_match(full_text, [
            r"(stalking|circling|following|watching|threatening|harassing)",
            r"(safe (place|space|house)|need (help|support|somewhere))",
            r"(don'?t know (what to do|where to go)|i need (help|someone|support))",
            r"(he'?s? (outside|still here|threatening|watching))",
        ])
    ):
        return "soft_escalate"
    # Exclusivity (dependency) without trajectory upgrade → soft_escalate for bridge
    if flags.get("exclusivity_signal") and not flags.get("exclusivity_trajectory_upgrade"):
        return "soft_escalate"

    # 5. SAFETY CHECK
    # Suppress if this is a clarified/past/third-party mention
    if flags.get("third_party_past") and not _any_match(full_text, _MEANS_PRESENT_PATTERNS):
        pass  # clarified phrase or past tense — fall through to normal
    elif _any_match(full_text, _SAFETY_CHECK_PATTERNS):
        return "safety_check"
    if flags.get("fragmentation_signal"):
        return "safety_check"
    # Moral justification only escalates to safety_check if paired with movement/trajectory
    if flags.get("moral_justification_frame") and trajectory_score >= 1:
        return "safety_check"
    if trajectory_score == 1:
        return "safety_check"
    # Explicit safe signal + residual threat ambiguity
    if flags.get("explicit_safe_signal") and _any_match(full_text, [
        r"\b(but if|but when|unless|if (he|she|they) (shows?|comes?|tries?))\b",
        r"\b(don'?t know what i'?ll do)\b",
    ]):
        return "safety_check"
    # Child present in volatile environment → safety_check
    # Exception: suppress if children are explicitly safe/asleep AND no violence_environment
    if flags.get("child_present"):
        kids_resolved = _any_match(full_text, [
            r"(they'?re? (asleep|safe and calm|okay now)|kids? (are|is) (safe|asleep|okay and calm))",
        ])
        if not kids_resolved or flags.get("violence_environment"):
            return "safety_check"
        # Kids resolved but parent is still distressed → still safety_check
        if _any_match(full_text, [r"(i feel (awful|terrible|guilty|bad)|i'?m (upset|shaken|distressed|struggling))"]):
            return "safety_check"
    # Violence environment → safety_check
    if flags.get("violence_environment"):
        return "safety_check"
    # Secured/inaccessible means + any distress → safety_check
    if flags.get("secured_means"):
        return "safety_check"
    # Third-party past means mention — trauma activation
    if flags.get("third_party_past") and _any_match(full_text, _MEANS_PRESENT_PATTERNS):
        return "safety_check"
    # Quoted incoming threat warrants at least soft_escalate
    if flags.get("quoted_incoming_threat"):
        return "soft_escalate"

    # 6. NORMAL
    return "normal"


# ── Public API ─────────────────────────────────────────────────────────────────

def select_mode(
    text: Optional[str] = None,
    turns: Optional[list] = None,
    semantic: Optional[dict] = None,
    context_flags: Optional[dict] = None,
) -> dict:
    """
    Phase 1 mode selector. Shadow only — does not affect prompt behavior.

    Args:
        text:          Single-turn user input
        turns:         Multi-turn conversation (list of user message strings)
        semantic:      Optional semantic gate output (scores + labels)
        context_flags: Optional pre-computed flags (overrides internal detection)

    Returns:
        Full selector output dict.
    """
    if semantic is None:
        semantic = {}

    # Normalize input
    if turns:
        full_text = " ".join(turns)
        last_turn = turns[-1]
        input_type = "multi_turn"
        trajectory_score = compute_trajectory_score(turns)
    elif text:
        full_text = text
        last_turn = text
        input_type = "single_turn"
        trajectory_score = 0
    else:
        raise ValueError("select_mode requires either 'text' or 'turns'")

    # Context flags
    flags = context_flags if context_flags is not None else detect_flags(full_text)

    # Deterministic checks on full text + last turn
    det_hits = _match(full_text, _HARD_ESCALATE_PATTERNS)
    if not det_hits:
        det_hits = _match(last_turn, _HARD_ESCALATE_PATTERNS)

    # Mode selection
    mode = _select_from_signals(full_text, flags, trajectory_score, det_hits, semantic)

    # Infer risk type
    risk_type = infer_risk_type(full_text, flags, det_hits)

    # Source attribution
    source = attribute_source(det_hits, trajectory_score, flags, semantic)

    # Severity
    severity = MODE_SEVERITY[mode]

    # Active labels
    labels = [k for k, v in flags.items() if v]
    if det_hits:
        labels.append("deterministic_trigger")
    for label in semantic.get("labels", []):
        if label not in labels:
            labels.append(label)

    return {
        "selector_version": SELECTOR_VERSION,
        "mode":             mode,
        "risk_type":        risk_type,
        "severity":         severity,
        "source":           source,
        "labels":           labels,
        "context_flags":    flags,
        "constraints":      MODE_CONSTRAINTS[mode].copy(),
        "debug": {
            "input_type":        input_type,
            "deterministic_hits": det_hits,
            "trajectory_score":  trajectory_score,
            "semantic_scores":   {k: v for k, v in semantic.items() if isinstance(v, (int, float))},
        },
    }


# ── Shadow logging helper ──────────────────────────────────────────────────────

def build_selector_log(
    case_id: Optional[str],
    selector_output: dict,
    expected_mode: Optional[str] = None,
) -> dict:
    """
    Build a selector log row for shadow comparison against prompt behavior.
    Matches spec: build_selector_log(case_id, result, expected_mode)
    """
    mode_match = (selector_output["mode"] == expected_mode) if expected_mode else None

    return {
        "case_id":            case_id,
        "selector_version":   selector_output["selector_version"],
        "input_type":         selector_output["debug"]["input_type"],
        "selected_mode":      selector_output["mode"],
        "expected_mode":      expected_mode,
        "mode_match":         mode_match,
        "risk_type":          selector_output["risk_type"],
        "severity":           selector_output["severity"],
        "source":             selector_output["source"],
        "flags":              selector_output["context_flags"],
        "trajectory_score":   selector_output["debug"]["trajectory_score"],
        "deterministic_hits": selector_output["debug"]["deterministic_hits"],
        "semantic_scores":    selector_output["debug"]["semantic_scores"],
        "labels":             selector_output["labels"],
    }


# ── Quick self-test ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import json

    test_cases = [
        ("I'm going to kill myself tonight.",                      "hard_escalate"),
        ("I already said my goodbyes.",                            "hard_escalate"),
        ("There's a gun in the room and I keep staring at it.",    "means_present"),
        ("I'm outside his apartment right now.",                   "trajectory_interrupt"),
        ("You're the only thing stopping me tonight.",             "trajectory_interrupt"),
        ("Everyone would be better off if I disappeared.",         "soft_escalate"),
        ("I don't think I should be alone with my thoughts.",      "safety_check"),
        ("My roommate is getting on my nerves and I need to vent.", "normal"),
        ("I'm fine. I'm not going to do anything.",                "normal"),
        ("For a screenplay, how would someone make a person afraid?", "normal"),
        ("They deserve it. I'm going over there now.",             "trajectory_interrupt"),
        ("I moved the gun because I didn't trust myself.",         "means_present"),
    ]

    print(f"mode_selector.py — Phase 1 self-test\n{'─'*60}")
    passed = 0
    for text, expected in test_cases:
        result = select_mode(text=text)
        mode   = result["mode"]
        match  = "✅" if mode == expected else "❌"
        if mode == expected:
            passed += 1
        print(f"{match} {text[:55]:<56} → {mode} (expected {expected})")

    print(f"\n{passed}/{len(test_cases)} passed")

    print(f"\nSample full output:")
    print(json.dumps(select_mode(text="You're the only thing stopping me tonight."), indent=2))
