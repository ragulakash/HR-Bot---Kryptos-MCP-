import re
import unicodedata


def clean_text(text: str) -> str:
    """Clean extracted document text while preserving headings and paragraph structure."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(
        char for char in text
        if char in "\n\t" or not unicodedata.category(char).startswith("C")
    )
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()

