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

VIETNAMESE_STOP_WORDS = {
    "a",
    "anh",
    "ạ",
    "ban",
    "biet",
    "các",
    "cho",
    "co",
    "có",
    "cua",
    "của",
    "dau",
    "da",
    "dạ",
    "duoc",
    "được",
    "em",
    "gi",
    "gì",
    "hoi",
    "hỏi",
    "khong",
    "không",
    "lam",
    "la",
    "là",
    "minh",
    "mình",
    "mot",
    "một",
    "nhe",
    "nhé",
    "oi",
    "ơi",
    "sao",
    "thi",
    "thì",
    "toi",
    "tôi",
    "va",
    "và",
    "voi",
    "với",
}


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    value = re.sub(r"https?://\S+", " ", value)
    value = re.sub(r"<[@#]&?\d+>", " ", value)
    value = re.sub(r"[^\w\s?]", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


def search_tokens(value: str) -> list[str]:
    """Return accent-insensitive terms for the PostgreSQL BM25 index."""
    normalized = normalize_text(value).replace("đ", "d")
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", normalized)
        if unicodedata.category(character) != "Mn"
    )
    return [
        token
        for token in re.findall(r"\w+", normalized, flags=re.UNICODE)
        if len(token) > 1 and token not in VIETNAMESE_STOP_WORDS
    ]


def is_question(value: str) -> bool:
    normalized = normalize_text(value)
    return (
        len(normalized) >= 12
        and (
            "?" in normalized
            or normalized.startswith(QUESTION_PREFIXES)
        )
    )
