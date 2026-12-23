"""
Keep rude or hurtful comments off the website.

Every comment is still counted in the numbers (a rude comment is still an opinion),
but only comments that pass this check can be quoted or shown as a palette pan.

Three checks, in English and Hinglish:
  1. swear words and slurs
  2. personal remarks about the creator's looks ("you have pimples", "tum moti ho")
  3. sexual content
"""
import re

SWEARS = r"""
f+u+c+k\w* | sh[i1]t\w* | b[i1]tch\w* | bastard\w* | a+ss+hole\w* | \bass\b | dick\w* | puss(y|ies) | slut\w* | whore\w* | cunt\w*
| retard\w* | wtf | stfu | dumbass | jackass | moron\w*
| ch[uo]t[iy]+a\w* | bh?[ae]h?[ae]n ?ch?od\w* | madar ?ch?od\w* | \bgaa?ndu\w* | randi\w*
| haraa?mi\w* | kamine?\w* | kutt?[ia]\w* | bhosd\w* | lavd[ae]\w* | \blund\w* | \blaude\w* | jhaa?nt\w* | tatti | ullu ka pattha
| saa?l[ae] kutt\w*
"""
SEXUAL = r"\b(boobs?|tits|porn\w*|sexually|horny)\b"  # not "nude" or "naked": those are shade and palette names

# remarks aimed at a person ("you", "tum", "aap"...) about their looks, or insults aimed at them
YOU = r"\b(you|your|u|ur|youre|you're|tum|tumko|tumhe|tumhara|tumhari|tumne|tu|tera|teri|tere|aap|aapko|aapka|aapki|aapne)\b"
BODY_SHAME = r"\b(ugly|fat|fatty|chubby|moti|mota|motu|kaa?li|kaa?la|budhi|buddhi|double chin|skinny|patli|bald|ganji|hairy|mooch\w*)\b"
SKIN_AT_YOU = r"(?<!if )(?<!for )(?<!when )\b(you have|you got|u have|u got|your face|ur face|tumko|tumhe|tumhare|aapko|aapke|tere|teri)\W+(\w+\W+){0,4}?(pimples?|acne|zits?|scars?|dhabb?[ae]\w*|wrinkl\w*)"
# about a person rather than the product ("she looks 15", "your smile is so pretty"): fine to count, not to show
PERSON = r"\b(she|her|he|his|him|you|your|ur|u|tum|tumhari|aap|aapki|ye|yeh|wo|woh|didi)\b"
PERSON_TRAIT = r"\b(you look|u look|you'?re looking|she looks|he looks|look(s|ing)? (so |very )?(pretty|beautiful|gorgeous|cute|stunning) on (you|u|her)|smile|voice|eyes|hair|age|years? old|yrs old|pretty girl|gorgeous girl|(you|u|ur|you're|your|she) (are |is |r )?(so |very |super )?(pretty|beautiful|cute|gorgeous|sweet|adorable)|crush|husband|wife|marry|in love with (her|him|you))\b"
INSULT = r"\b(stupid|dumb|idiot|liar|jhooth?[ia]|chor|pagal|annoying|disgusting|gross|shameless|besharam)\b"

SWEAR_RE = re.compile(SWEARS.replace("\n", " "), re.I | re.X)
SEXUAL_RE = re.compile(SEXUAL, re.I)
YOU_RE = re.compile(YOU, re.I)
BODY_RE = re.compile(BODY_SHAME, re.I)
SKIN_AT_YOU_RE = re.compile(SKIN_AT_YOU, re.I)
INSULT_RE = re.compile(INSULT, re.I)
PERSON_RE = re.compile(PERSON, re.I)
PERSON_TRAIT_RE = re.compile(PERSON_TRAIT, re.I)


def is_about_a_person(text: str) -> bool:
    """Comments about the creator's looks, age or life, not the product."""
    t = str(text or "")
    return bool(PERSON_RE.search(t) and PERSON_TRAIT_RE.search(t))


def is_quotable(text: str) -> bool:
    """True if the comment is fine to show word for word on the website."""
    t = str(text or "")
    if SWEAR_RE.search(t) or SEXUAL_RE.search(t):
        return False
    if SKIN_AT_YOU_RE.search(t):
        return False  # "tumko pimple ho gaya": about the creator's skin, not the product
    if YOU_RE.search(t) and (BODY_RE.search(t) or INSULT_RE.search(t)):
        return False  # body-shaming or an insult aimed at someone
    if is_about_a_person(t):
        return False  # kind or not, it's about the creator, not the product
    return True


if __name__ == "__main__":  # quick self-check: python src/moderation.py
    bad = ["tumko pimple Ho Gaya pahle pimple theek karo uske bad ton", "you look so fat in this", "this is shit",
           "chutiya product", "aap kitni kaali ho", "you're such a liar lol"]
    good = ["The shades are so pretty and it lasts all day", "too expensive for what it is",
            "my lips feel soft after using it", "it broke me out, so many pimples on my chin",
            "you should try the cherry one, it's gorgeous", "the texture is a bit sticky",
            "If you have oily skin or acne prone just avoid it bcz it causes breakouts",
            "How to know whether your rhode lip tint is real or fake", "elf looks better bc it looks more blended",
            "It looks brown on camera, I ordered that and was disappointed"]
    good += ["Swatched in order: Cool Ivory, Warm Creme, Neutral Nude", "Make it work is mauve nudish, looks brown on camera",
             "the baby pink shade is so pretty", "It looks like the L'Oreal one doesn't dry your lips as much"]
    bad += ["She just looks like 15 years old girl ❤", "your smile is so pretty", "Your teeth and your smile is so beautiful"]
    for t in bad:
        assert not is_quotable(t), t
    for t in good:
        assert is_quotable(t), t
    print("moderation checks passed")
