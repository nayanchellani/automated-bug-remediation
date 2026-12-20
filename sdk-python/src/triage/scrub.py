import re

_RULES = [
    (re.compile(r"(?<![a-zA-Z0-9_.+-])[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+"), "[EMAIL]"),
    (re.compile(r"Bearer\s+[a-zA-Z0-9_.~+/-]+=*", re.I), "Bearer [REDACTED]"),
    (re.compile(r"ey[\w-]{10,}\.[\w-]{10,}\.[\w-]{10,}"), "[JWT]"),
    (re.compile(r"([?&](?:token|access_token|secret|password|api_key|apiKey|key)=)[^&\s]+", re.I),
     r"\1[REDACTED]"),
    (re.compile(r"""(["']?(?:token|access_token|secret|password|api_key|apiKey)["']?\s*[:=]\s*["'])[^"']+(["'])""", re.I),
     r"\1[REDACTED]\2"),
]


def scrub(text):
    if not text:
        return text
    # Avoid running the email pattern on large token-only strings.
    if "@" in text:
        text = _RULES[0][0].sub(_RULES[0][1], text)
    for pattern, replacement in _RULES[1:]:
        text = pattern.sub(replacement, text)
    return text
