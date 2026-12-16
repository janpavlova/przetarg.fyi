"""Rules that turn inflected Polish words back into their base form.

Usage:  from inflection import base_forms
        base_forms("Jagiellońskiej")  ->  ["Jagiellońskiej", "Jagiellońska", ...]

The rules come from the ending tables in inflections/inflections (nouns,
adjectives and stem changes). Verbs, numerals and pronouns are left out:
street and place names do not use them.

A suffix rule cannot tell which base form is right ("Kolskiej" could come
from "Kolska" or "Kolskia"), so base_forms returns every candidate, the word
itself first, and the caller keeps only candidates that exist in a closed
list such as the official street register. That keeps the result
deterministic: a name matches exactly one register entry or none.
Requires only Python 3.9+.
"""

# (inflected ending, base ending), longest endings first. Each group names
# the table in inflections/inflections it comes from.
RULES = [
    # 2. Adjectives, feminine: genitive, dative and locative -ej, accusative
    #    and instrumental -ą. After k, g and soft consonants -iej:
    #    "Jagiellońskiej" -> "Jagiellońska", "Drogiej" -> "Droga", "Taniej" -> "Tania"
    ("kiej", "ka"), ("giej", "ga"), ("iej", "ia"), ("ej", "a"),
    ("ką", "ka"), ("gą", "ga"), ("ą", "a"),
    # 2. Adjectives, masculine and neuter: -ego, -emu, -ym (-iego, -iemu, -im
    #    after k, g and soft consonants). Base -y / -i, neuter -e / -ie:
    #    "Nowego" -> "Nowy", "Nowe"; "Polskiego" -> "Polski"
    ("kiego", "ki"), ("giego", "gi"), ("iego", "i"), ("iego", "ie"),
    ("ego", "y"), ("ego", "e"),
    ("kiemu", "ki"), ("giemu", "gi"), ("iemu", "i"), ("emu", "y"),
    ("kim", "ki"), ("gim", "gi"), ("im", "i"), ("ym", "y"),
    # 2. Adjectives, plural: -ych / -ich, -ym / -im, -ymi / -imi; base -e / -ie:
    #    "Jerozolimskich" -> "Jerozolimskie"
    ("kich", "kie"), ("gich", "gie"), ("ich", "ie"), ("ych", "e"),
    ("kimi", "kie"), ("gimi", "gie"), ("imi", "ie"), ("ymi", "e"),
    # 1. Nouns, feminine singular: genitive -y / -i, dative and locative -e / -i / -y,
    #    accusative -ę, instrumental -ą. Base -a, -ia or no ending:
    #    "Kanonii" -> "Kanonia", "Nogi" -> "Noga", "Kobiety" -> "Kobieta", "Nocy" -> "Noc"
    #    nouns in -ja take -i: "Alei" -> "Aleja"
    ("ii", "ia"), ("ei", "eja"), ("ki", "ka"), ("gi", "ga"), ("i", "a"), ("i", ""),
    ("y", "a"), ("y", ""), ("ę", "a"), ("ią", "ia"),
    # 6. Stem changes before the locative / dative -e:
    #    "Ręce" -> "Ręka", "Nodze" -> "Noga", "Kobiecie" -> "Kobieta", "Bracie" -> "Brat"
    ("ce", "ka"), ("dze", "ga"), ("cie", "ta"), ("dzie", "da"), ("rze", "ra"),
    ("le", "la"), ("nie", "na"), ("sie", "sa"), ("zie", "za"), ("wie", "wa"),
    ("bie", "ba"), ("pie", "pa"), ("mie", "ma"), ("e", "a"),
    # 1. Nouns, masculine singular: genitive -a / -u, dative -owi / -u,
    #    instrumental -em, locative -e / -u with the stem changes of 6:
    #    "Świata", "Świecie" -> "Świat"; "Kocie" -> "Kot"; "Domu" -> "Dom"
    ("iecie", "iat"), ("cie", "t"), ("dzie", "d"), ("rze", "r"), ("owi", ""),
    ("iem", ""), ("em", ""), ("a", ""), ("u", ""),
    # 1. Nouns, neuter: genitive -a, dative -u, locative -e / -u; nouns in -ę
    #    extend the stem: "Okna" -> "Okno", "Mieście" -> "Miasto", "Imienia" -> "Imię"
    ("ieście", "iasto"), ("ienia", "ię"), ("ęcia", "ę"), ("a", "o"), ("u", "o"),
    # 1. Nouns, plural: genitive -ów, dative -om, instrumental -ami, locative -ach;
    #    base -y, -i, -e or -a: "Kotów" -> "Koty", "Alejach" -> "Aleje"
    ("ów", "y"), ("om", "y"), ("ami", "y"), ("ach", "y"),
    ("om", "e"), ("ami", "e"), ("ach", "e"), ("om", "a"), ("ami", "a"), ("ach", "a"),
]

# 6. Vowel changes in the last syllable of the stem, undone after the ending
#    is removed: "Stołu" -> "Stoł" -> "Stół", "Zęba" -> "Zęb" -> "Ząb"
VOWEL_CHANGES = [("o", "ó"), ("ę", "ą")]

CONSONANTS = set("bcćdfghjklłmnńprsśtwzźż")


def base_forms(word):
    """Every candidate base form of word, the word itself first, without
    duplicates. Keeps the capitalisation of the first letter."""
    lower = word.lower()
    candidates = [lower]
    for ending, base in RULES:
        if lower.endswith(ending) and len(lower) > len(ending):   # keep a stem
            candidates.append(lower[: -len(ending)] + base)
    for candidate in list(candidates):
        # a changed vowel sits before the final consonant: "stoł" -> "stół"
        if len(candidate) > 2 and candidate[-1] in CONSONANTS:
            for changed, original in VOWEL_CHANGES:
                if candidate[-2] == changed:
                    candidates.append(candidate[:-2] + original + candidate[-1])
    result = list(dict.fromkeys(candidates))
    if word[:1].isupper():
        result = [c[:1].upper() + c[1:] for c in result]
    return result
