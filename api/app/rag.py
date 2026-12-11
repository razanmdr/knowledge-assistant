"""Retrieval-augmented generation: ingest documents, then answer questions from them."""
import re
from dataclasses import dataclass

from .documents import chunk_text, load_pages
from .images import ImageReader
from .store import Chunk, Hit

# nomic-embed-text expects these task prefixes; they noticeably improve retrieval.
DOC_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "
EMBED_BATCH = 32

NO_ANSWER = "NO_ANSWER"
SYSTEM_PROMPT = f"""You are an internal knowledge assistant.
Answer ONLY with information from the numbered context passages and cite them like [1] or [2].
If the context does not contain the answer, reply with exactly {NO_ANSWER} and nothing else."""

NOT_FOUND = {
    "de": "Dazu habe ich in den Dokumenten keine Informationen gefunden.",
    "en": "I couldn't find any information about that in the documents.",
}
LANGUAGE_INSTRUCTION = {
    "de": "Antworte auf Deutsch.",
    "en": "Answer in English.",
}
GERMAN_WORDS = {
    "wie", "was", "wer", "wo", "wann", "warum", "welche", "welcher", "ist", "sind", "der", "die",
    "das", "und", "ich", "nicht", "kann", "gibt", "es", "ein", "eine", "für", "mit", "muss",
}


def detect_language(text: str) -> str:
    """Tiny heuristic: German if it has umlauts/ß or at least two common German words."""
    lowered = text.lower()
    if re.search(r"[äöüß]", lowered):
        return "de"
    words = re.findall(r"\w+", lowered)
    return "de" if sum(w in GERMAN_WORDS for w in words) >= 2 else "en"


@dataclass
class Answer:
    text: str
    hits: list[Hit]


class RagService:
    def __init__(self, store, client, top_k: int = 4, min_score: float = 0.0, image_reader: ImageReader | None = None):
        self.store = store
        self.client = client
        self.top_k = top_k
        self.min_score = min_score
        self.image_reader = image_reader or ImageReader(ocr_enabled=False)

    def ingest(self, docs_dir: str) -> dict:
        chunks = [
            Chunk(page.source, page.page, piece, page.kind, page.access)
            for page in load_pages(docs_dir, self.image_reader)
            for piece in chunk_text(page.text)
        ]
        if not chunks:
            raise ValueError(f"No .pdf, .md, .txt or image documents found in {docs_dir}")

        embeddings: list[list[float]] = []
        for i in range(0, len(chunks), EMBED_BATCH):
            batch = chunks[i : i + EMBED_BATCH]
            embeddings += self.client.embed([DOC_PREFIX + c.content for c in batch])

        self.store.replace_all(chunks, embeddings)
        return self.store.stats()

    def ask(self, question: str, groups: list[str] | None = None) -> Answer:
        if self.store.stats()["chunks"] == 0:
            return Answer("No documents are indexed yet. Click 'Re-index' first.", [])

        language = detect_language(question)
        [query_embedding] = self.client.embed([QUERY_PREFIX + question])
        hits = [h for h in self.store.search(query_embedding, self.top_k, groups) if h.score >= self.min_score]
        if not hits:
            return Answer(NOT_FOUND[language], [])

        context = "\n\n".join(
            f"[{i}] {hit.source}{f', page {hit.page}' if hit.page else ''}\n{hit.content}"
            for i, hit in enumerate(hits, start=1)
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                # The language instruction goes last: small models follow the final line most reliably.
                "content": f"Context:\n{context}\n\nQuestion: {question}\n\n{LANGUAGE_INSTRUCTION[language]}",
            },
        ]
        answer = self.client.chat(messages).strip()
        if NO_ANSWER in answer:
            return Answer(NOT_FOUND[language], [])
        return Answer(answer, hits)
