CHAPTER_MAPPING = {
    "1": "chemical reactions and equations",
    "2": "acids, bases and salts",
    "3": "metals and non-metals",
    "4": "carbon and its compounds",
    "5": "life processes",
    "6": "control and coordination",
    "7": "how do organisms reproduce",
    "8": "heredity",
    "9": "light – reflection and refraction",
    "10": "the human eye and the colourful world",
    "11": "electricity",
    "12": "magnetic effects of electric current",
    "13": "our environment"
}

UNIQUE_KEYWORDS = [
    # Check 12 before 11 because 12 contains "electric"
    ("12", ["magnetic", "magnet", "magnets"]),
    ("1", ["chemical", "reaction", "reactions", "equation", "equations"]),
    ("2", ["acid", "acids", "base", "bases", "salt", "salts"]),
    ("3", ["metal", "metals", "non-metal", "non-metals", "nonmetal", "nonmetals"]),
    ("4", ["carbon", "compound", "compounds"]),
    ("5", ["life", "process", "processes"]),
    ("6", ["control", "coordination"]),
    ("7", ["organism", "organisms", "reproduce", "reproduction"]),
    ("8", ["heredity"]),
    ("9", ["light", "reflection", "refraction"]),
    ("10", ["human", "eye", "colourful", "colorful"]),
    ("11", ["electricity", "electric"]),
    ("13", ["environment", "environmental"])
]

def normalize(text):
    return str(text).lower().strip().replace("&", "and")

def clean_text(t):
    for char in [",", ".", "-", "–", "?", "!"]:
        t = t.replace(char, " ")
    words = t.lower().split()
    words = [w.rstrip('s') for w in words]
    return " ".join(words)

def get_chapter_from_input(user_input):
    user_input_norm = normalize(user_input)
    if user_input_norm in CHAPTER_MAPPING:
        return CHAPTER_MAPPING[user_input_norm], user_input_norm
    
    word_to_num = {
        "one": "1", "first": "1",
        "two": "2", "second": "2",
        "three": "3", "third": "3",
        "four": "4", "fourth": "4",
        "five": "5", "fifth": "5",
        "six": "6", "sixth": "6",
        "seven": "7", "seventh": "7",
        "eight": "8", "eighth": "8",
        "nine": "9", "ninth": "9",
        "ten": "10", "tenth": "10",
        "eleven": "11", "eleventh": "11",
        "twelve": "12", "twelfth": "12",
        "thirteen": "13", "thirteenth": "13"
    }
    
    words = user_input_norm.split()
    for word in words:
        if word in CHAPTER_MAPPING:
            return CHAPTER_MAPPING[word], word
        if word in word_to_num:
            num = word_to_num[word]
            return CHAPTER_MAPPING[num], num
    
    cleaned_input = clean_text(user_input_norm)
    for num, name in CHAPTER_MAPPING.items():
        cleaned_name = clean_text(name)
        if cleaned_name in cleaned_input or cleaned_input in cleaned_name:
            return name, num
            
    # Unique Keyword fallback
    input_words = cleaned_input.split()
    for num, keywords in UNIQUE_KEYWORDS:
        for kw in keywords:
            # check if keyword is in the input words
            # (or if cleaned keyword matches any cleaned input word)
            cleaned_kw = clean_text(kw)
            if cleaned_kw in input_words:
                return CHAPTER_MAPPING[num], num

    return None, None

test_inputs = [
    "avar environment",
    "acid and bases",
    "electricity chapter",
    "magnetic field",
    "chemical reaction",
    "life process"
]

print("--- Testing Keyword fallback logic ---")
for inp in test_inputs:
    name, num = get_chapter_from_input(inp)
    print(f"Input: '{inp}' -> Match: Name='{name}', Num='{num}'")
