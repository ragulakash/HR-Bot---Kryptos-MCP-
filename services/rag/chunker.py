import re


HEADING_PATTERN = re.compile(
    r"^\s*(\d+(?:\.\d+)*[.)]?\s+[A-Z][A-Z0-9 &/'()\-]*)\s*$"
)


def split_into_sections(text: str) -> list[dict]:
    """Separate a document into heading-based sections."""
    sections = []
    current_heading = "Document Information"
    current_content = []

    for line in text.splitlines():
        match = HEADING_PATTERN.match(line)
        if match:
            if current_content:
                sections.append({
                    "heading": current_heading,
                    "content": "\n".join(current_content).strip()
                })
            current_heading = match.group(1).strip()
            current_content = []
        else:
            if line.strip():
                current_content.append(line.strip())

    if current_content:
        sections.append({
            "heading": current_heading,
            "content": "\n".join(current_content).strip()
        })

    return sections


def chunk_document(
    text: str,
    source: str,
    page: int | None = None,
    chunk_size: int = 150,
    overlap: int = 30
) -> list[dict]:
    """Split document text into semantic chunks respecting section headings."""
    if chunk_size <= 0:
        raise ValueError("Chunk size must be positive")

    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("Overlap must be smaller than chunk size")

    sections = split_into_sections(text)
    chunks = []
    current_sections = []
    current_word_count = 0

    def save_chunk():
        if not current_sections:
            return

        chunk_text = "\n\n".join(
            section["text"] for section in current_sections
        )

        chunks.append({
            "text": chunk_text,
            "source": source,
            "page": page,
            "sections": [
                section["heading"]
                for section in current_sections
            ],
            "word_count": len(chunk_text.split())
        })

    for section in sections:
        heading = section["heading"]
        content = section["content"]
        full_section = f"{heading}\n{content}".strip()
        section_words = full_section.split()

        if len(section_words) > chunk_size:
            save_chunk()
            current_sections = []
            current_word_count = 0

            heading_words = heading.split()
            body_words = content.split()
            available_words = chunk_size - len(heading_words)

            if available_words <= overlap:
                raise ValueError("Chunk size is too small for this heading and overlap")

            step = available_words - overlap
            for start in range(0, len(body_words), step):
                body_part = body_words[start:start + available_words]
                chunk_content = " ".join(heading_words + body_part)
                chunks.append({
                    "text": chunk_content,
                    "source": source,
                    "page": page,
                    "sections": [heading],
                    "word_count": len(chunk_content.split())
                })
            continue

        if current_sections and current_word_count + len(section_words) > chunk_size:
            save_chunk()
            current_sections = []
            current_word_count = 0

        current_sections.append({
            "heading": heading,
            "text": full_section
        })
        current_word_count += len(section_words)

    save_chunk()

    for index, chunk in enumerate(chunks, start=1):
        chunk["chunk_index"] = index

    return chunks

