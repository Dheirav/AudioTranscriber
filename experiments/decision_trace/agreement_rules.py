"""
Candidate replacements for query.agreement_from_code, using only what exists at run time on a
real meeting: text, speaker and timing. Compared on AMI's own agreement links by
agreement_eval.py. The rules follow the literature (LITERATURE.md section 8): backchannels are
not agreement, "no", "yeah but" and a leading "well" signal objection, and a reply answers the
nearest earlier substantive turn by someone else.
"""

import re

from query import AGREE_WINDOW, STRONG_AGREE, WEAK_AGREE

BACKCHANNEL = re.compile(r"^\W*(mm+|mm-hmm|uh-huh|hmm+|mhm|uh|um|oh|ah)\W*$", re.I)
OBJECTION = re.compile(r"^\W*(no\b|nah\b|nope\b|but\b|well\b|hmm\b|i don't|i dunno|not sure|"
                       r"(yeah|yes|okay|ok)\W+but\b)|\bbut\b|\bnot\b", re.I)
FILLER = re.compile(r"\b(yeah|yes|yep|okay|ok|mm+|hmm+|uh|um|right|sure|so|oh|alright|mm-hmm|uh-huh|"
                    r"fine|good|cool|great|exactly|definitely|true)\b", re.I)


def content_words(text):
    return re.findall(r"[a-z']+", FILLER.sub(" ", text.lower()))


def is_backchannel(reply, proposal_end):
    """A continuer said while the proposer still has the floor, or a bare "mm-hmm"."""
    return bool(BACKCHANNEL.match(reply.text)) or (reply.start < proposal_end and not content_words(reply.text)
                                                   and len(reply.text.split()) <= 2)


def agreement(meeting, cited, veto=True, backchannels=True, first_reply=True):
    pos = {a.id: k for k, a in enumerate(meeting.acts)}
    last = max(pos[a.id] for a in cited)
    proposers = {a.speaker for a in cited}
    end = max(a.end for a in cited)
    strong, weak = set(), set()
    for a in meeting.acts[last + 1:last + 1 + AGREE_WINDOW]:
        if a.speaker in proposers:
            continue
        if backchannels and is_backchannel(a, end):
            continue
        if veto and OBJECTION.search(a.text) and not STRONG_AGREE.search(a.text):
            break                      # an objection before agreement: not agreed
        if STRONG_AGREE.search(a.text):
            strong.add(a.speaker)
        elif WEAK_AGREE.search(a.text) and len(content_words(a.text)) <= 3:
            weak.add(a.speaker)
        elif first_reply:
            break                      # someone moved on with a substantive turn
    if strong or len(weak) >= 2:
        return "agreed", sorted(strong | weak)
    return "stated", []
