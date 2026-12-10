"""Run: python3 test_simplepod.py — parser check against a transcript shaped like a real episode."""
from simplepod import parse, speakable, split_phonemes

FIXTURE = """THE SHOW TITLE
Subtitle line

Hosts: Alex (engineer) and Jamie (learner)

Production note: Chapters are for navigation only.

CHAPTER 1 — WHAT IS IT?

JAMIE: First question?

ALEX: A long answer that was
hard-wrapped onto a second line.

CHAPTER 2 — NEXT

JAMIE: Second question: with a colon inside.

ALEX: Thanks for listening.

END OF EPISODE

References:
- Somebody et al. (2017), A Paper: Subtitle. https://example.org/1
Further reading:
"""

speakers, turns = parse(FIXTURE)
assert speakers == ["JAMIE", "ALEX"], speakers
assert [t["speaker"] for t in turns] == ["JAMIE", "ALEX", "JAMIE", "ALEX"], turns
assert turns[1]["text"] == "A long answer that was hard-wrapped onto a second line.", turns[1]
assert turns[2]["text"] == "Second question: with a colon inside.", turns[2]
assert [t["chapter"] for t in turns] == [False, False, True, False], turns
spoken = " ".join(t["text"] for t in turns)
for skipped in ("Hosts", "Production note", "CHAPTER", "END OF EPISODE", "References", "Somebody"):
    assert skipped not in spoken, skipped
assert parse("Just some prose.\n\nNo labels here.") == ([], [])
ph = list("ab cd, ef gh ij kl mn")
pieces = split_phonemes(ph, 8)
assert sum(pieces, []) == ph and all(len(x) <= 8 for x in pieces), pieces
assert pieces[0] == list("ab cd,"), pieces  # prefers punctuation over a word gap
assert split_phonemes(list("x" * 20), 8) == [list("x" * 8), list("x" * 8), list("x" * 4)]
assert speakable("That's $225,000. A $1 coin, $8.76 per hour, $2 million, $5.00, $0.002") == \
    "That's 225,000 dollars. A 1 dollar coin, 8 dollars and 76 cents per hour, 2 million dollars, 5 dollars, 0.002 dollars"
print("ok")
