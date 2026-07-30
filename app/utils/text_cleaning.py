import re
import unicodedata


QUESTION_PREFIXES = (
    "ai biết",
    "cho mình hỏi",
    "cho em hỏi",
    "làm sao",
    "tại sao",
    "khi nào",
    "ở đâu",
    "có ai",
)


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    value = re.sub(r"https?://\S+", " ", value)
    value = re.sub(r"<[@#]&?\d+>", " ", value)
    value = re.sub(r"[^\w\s?]", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


def is_question(value: str) -> bool:
    normalized = normalize_text(value)
    return (
        len(normalized) >= 12
        and (
            "?" in normalized
            or normalized.startswith(QUESTION_PREFIXES)
        )
    )
