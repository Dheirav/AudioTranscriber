"""
Gold traces for the query-time experiment.

Each trace groups AMI's gold decisions for one series by topic, in meeting order.
A step is (meeting, index into that meeting's gold decisions, 1-based, as
ami.Meeting.gold lists them). Questions are phrased in the vocabulary of the
final decision, so finding the early steps is a real test of retrieval.

Limits, stated once: the gold comes from AMI's abstractive summaries, which are
incomplete, so a correct step the summary omitted will count against precision.
Where one gold sentence bundles several choices (for example ES2004c.G1), it is a
step in more than one trace, and matching it by cited lines is lenient.
Grouped by Claude (the assistant) on 2026-09-28, not by a human annotator.

kind: "trace" (two or more steps), "lookup" (one step), "not_found" (the topic is
never mentioned in the series; checked by keyword count over all four meetings).
"""

TRACES = {
    "dev": [
        ("dev01", "ES2011", "trace", "How did the team arrive at one uniform shape with changeable fruit-coloured covers?",
         [("ES2011c", 1), ("ES2011c", 2), ("ES2011c", 3), ("ES2011d", 1), ("ES2011d", 2)]),
        ("dev02", "ES2011", "trace", "How was the locator function decided, including how it signals where the remote is?",
         [("ES2011b", 1), ("ES2011b", 6)]),
        ("dev03", "IS1008", "trace", "How did the decision to include the LCD display come about?",
         [("IS1008c", 3), ("IS1008d", 1), ("IS1008d", 2)]),
        ("dev04", "IS1008", "trace", "How was the wooden casing chosen?",
         [("IS1008b", 2), ("IS1008c", 2)]),
        ("dev05", "IS1008", "trace", "Trace the decisions about voice recognition and where the microphone goes.",
         [("IS1008b", 2), ("IS1008c", 2), ("IS1008d", 1)]),
        ("dev06", "TS3004", "trace", "How did the team end up including speech recognition?",
         [("TS3004b", 1), ("TS3004c", 8), ("TS3004d", 3)]),
        ("dev07", "TS3004", "trace", "What happened with the LCD screen?",
         [("TS3004b", 1), ("TS3004c", 5)]),
        ("dev08", "TS3004", "trace", "How was the hard transparent plastic material decided?",
         [("TS3004c", 4), ("TS3004d", 1)]),
        ("dev09", "TS3006", "trace", "Why does the final remote have an LCD screen but no speech recognition?",
         [("TS3006b", 1), ("TS3006d", 2)]),
        ("dev10", "TS3006", "trace", "How did the team settle on a hand dynamo as the power source?",
         [("TS3006c", 1), ("TS3006d", 5)]),
        ("dev11", "TS3006", "trace", "How did the case end up single-curved and made of plastic?",
         [("TS3006c", 2), ("TS3006d", 1), ("TS3006d", 3)]),
        ("dev12", "TS3006", "trace", "How was it decided that the remote is for TV only?",
         [("TS3006a", 4), ("TS3006b", 5)]),
        ("dev13", "ES2011", "not_found", "What warranty period was decided for the remote?", []),
        ("dev14", "TS3006", "not_found", "How was Bluetooth connectivity decided?", []),
    ],
    "test": [
        ("t01", "ES2004", "trace", "How did the team end up with a kinetic battery?",
         [("ES2004b", 4), ("ES2004c", 1)]),
        ("t02", "ES2004", "trace", "What happened with speech recognition, and why was it removed?",
         [("ES2004c", 1), ("ES2004d", 1), ("ES2004d", 2)]),
        ("t03", "ES2004", "trace", "How was the neutral plastic case with changeable fruit-coloured rubber covers decided?",
         [("ES2004b", 4), ("ES2004c", 1), ("ES2004d", 3)]),
        ("t04", "ES2004", "trace", "How did the black and white LCD screen come about?",
         [("ES2004b", 3), ("ES2004c", 1), ("ES2004d", 4)]),
        ("t05", "ES2004", "lookup", "Who is the target market for the remote?",
         [("ES2004b", 2)]),
        ("t06", "ES2004", "lookup", "What was decided about the buttons?",
         [("ES2004c", 1)]),
        ("t07", "IS1009", "trace", "Why was voice recognition left out of the final costing?",
         [("IS1009c", 1), ("IS1009c", 3), ("IS1009d", 8)]),
        ("t08", "IS1009", "trace", "How was it decided that the remote should be compact?",
         [("IS1009a", 3), ("IS1009c", 1), ("IS1009d", 2)]),
        ("t09", "IS1009", "trace", "How did the scope of what the remote controls get narrowed down?",
         [("IS1009a", 3), ("IS1009b", 1)]),
        ("t10", "IS1009", "trace", "How did the team arrive at the snail shape in blue and yellow?",
         [("IS1009a", 3), ("IS1009b", 3), ("IS1009c", 1), ("IS1009d", 1)]),
        ("t11", "IS1009", "trace", "How were the soft rubber buttons and the final button layout decided?",
         [("IS1009c", 1), ("IS1009d", 4), ("IS1009d", 5)]),
        ("t12", "IS1009", "trace", "How did the price and production cost targets play out?",
         [("IS1009a", 1), ("IS1009d", 8), ("IS1009d", 9)]),
        ("t13", "IS1009", "lookup", "What was decided about teletext?",
         [("IS1009b", 2)]),
        ("t14", "IS1009", "lookup", "What was decided about helping people find a lost remote?",
         [("IS1009a", 4)]),
        ("t15", "IS1009", "lookup", "What power source was chosen?",
         [("IS1009c", 2)]),
        ("t16", "IS1009", "lookup", "Who is the target group?",
         [("IS1009b", 4)]),
        ("t17", "TS3003", "trace", "How did the remote end up controlling only the television?",
         [("TS3003a", 4), ("TS3003b", 1)]),
        ("t18", "TS3003", "trace", "How did the target group move towards younger people?",
         [("TS3003b", 2), ("TS3003d", 8)]),
        ("t19", "TS3003", "trace", "How was the rechargeable battery with a docking station decided?",
         [("TS3003b", 6), ("TS3003c", 1), ("TS3003c", 2), ("TS3003d", 1)]),
        ("t20", "TS3003", "trace", "What happened with teletext?",
         [("TS3003b", 4), ("TS3003d", 3), ("TS3003d", 6)]),
        ("t21", "TS3003", "trace", "How did the team settle on five rubber buttons?",
         [("TS3003b", 5), ("TS3003d", 3), ("TS3003d", 4)]),
        ("t22", "TS3003", "trace", "How was the single-curved plastic case decided?",
         [("TS3003c", 5), ("TS3003c", 6), ("TS3003d", 2)]),
        ("t23", "TS3003", "trace", "How did the LCD screen come to show functional information?",
         [("TS3003b", 8), ("TS3003d", 7)]),
        ("t24", "TS3003", "lookup", "What were the selling price and production cost targets?",
         [("TS3003a", 1), ("TS3003a", 3)]),
        ("t25", "TS3003", "lookup", "What was decided about the remote being robust?",
         [("TS3003a", 5), ("TS3003a", 6)]),
        ("t26", "TS3003", "lookup", "What was decided about the case covers?",
         [("TS3003c", 4)]),
        ("t27", "TS3007", "trace", "How did the team end up with a battery-powered remote and no kinetic energy?",
         [("TS3007c", 1), ("TS3007d", 3)]),
        ("t28", "TS3007", "trace", "How did the case become single-curved?",
         [("TS3007c", 2), ("TS3007d", 2)]),
        ("t29", "TS3007", "trace", "How were the fruity colours and exchangeable covers decided?",
         [("TS3007c", 2), ("TS3007d", 1)]),
        ("t30", "TS3007", "trace", "How did the team end up adding games and parental control?",
         [("TS3007a", 1), ("TS3007c", 4)]),
        ("t31", "TS3007", "lookup", "What was decided about the touch screen?",
         [("TS3007c", 3)]),
        ("t32", "TS3007", "lookup", "What was decided about speech recognition?",
         [("TS3007c", 5)]),
        ("t33", "ES2004", "not_found", "What warranty period was decided?", []),
        ("t34", "ES2004", "not_found", "How was Bluetooth support decided?", []),
        ("t35", "IS1009", "not_found", "How was GPS tracking for the remote decided?", []),
        ("t36", "IS1009", "not_found", "What was decided about Bluetooth?", []),
        ("t37", "TS3003", "not_found", "How was recycling of the remote decided?", []),
        ("t38", "TS3003", "not_found", "What games were decided for the remote?", []),
        ("t39", "TS3007", "not_found", "What warranty period was decided?", []),
        ("t40", "TS3007", "not_found", "How was Braille labelling of the buttons decided?", []),
    ],
}


# Extra never-discussed questions, added 2026-09-28 so abstention can actually be measured
# (8 test and 2 dev questions cannot show a difference). Each topic has zero matches for its
# pattern across all four meetings of that series; the counts are recorded in
# results/query/negative_topic_counts.json. Near-topic subjects come first in the preference
# order, because distractor research finds related-but-absent topics the hardest to reject.
# Cross-series questions were not used: every AMI team designs the same remote, so a topic from
# one team is usually discussed by the others too.
_NEGATIVE_QUESTIONS = {
    "touchscreen": "How did the team decide on the touchscreen?",
    "backlight": "How was the backlit keypad decided?",
    "wood": "How was the wooden casing decided?",
    "microphone": "Where was it decided to place the microphone?",
    "usb": "How was USB charging decided?",
    "vibration": "How was the vibration alert decided?",
    "keyring": "How was the keyring attachment decided?",
    "lanyard": "How was the wrist strap decided?",
    "leather": "How was the leather casing decided?",
    "games": "What games were decided for the remote?",
    "parental": "How were parental controls decided?",
    "subtitles": "What was decided about the subtitles button?",
    "sleep_timer": "How was the sleep timer decided?",
    "smartphone_app": "How was the companion smartphone app decided?",
    "glow_dark": "How was the glow-in-the-dark finish decided?",
    "fingerprint": "How was the fingerprint sensor decided?",
    "radio_freq": "How was the radio-frequency signal decided?",
    "gps": "How was GPS tracking decided?",
    "wifi": "How was Wi-Fi connectivity decided?",
    "bluetooth": "How was Bluetooth support decided?",
    "warranty": "What warranty period was decided?",
    "braille": "How was Braille labelling of the buttons decided?",
    "recycling": "How was recycling of the remote decided?",
    "accessibility_elderly": "How were features for elderly users decided?",
    "left_handed": "How was the left-handed version decided?",
}
_ALREADY = {"ES2011": {"warranty"}, "TS3006": {"bluetooth"}, "ES2004": {"warranty", "bluetooth"},
            "IS1009": {"gps", "bluetooth"}, "TS3003": {"recycling", "games"},
            "TS3007": {"warranty", "braille"}}


def _extra_negatives(split, series_list, prefix):
    import json
    from pathlib import Path
    counts = json.loads((Path(__file__).parent / "results/query/negative_topic_counts.json").read_text())["counts"]
    out, n = [], 0
    for s in series_list:
        picked = [t for t in _NEGATIVE_QUESTIONS if counts[s].get(t) == 0 and t not in _ALREADY.get(s, set())][:10]
        for t in picked:
            n += 1
            out.append((f"{prefix}n{n:02d}", s, "not_found", _NEGATIVE_QUESTIONS[t], []))
    return out


TRACES["dev"] += _extra_negatives("dev", ["ES2011", "IS1008", "TS3004", "TS3006"], "dev")
TRACES["test"] += _extra_negatives("test", ["ES2004", "IS1009", "TS3003", "TS3007"], "t")
