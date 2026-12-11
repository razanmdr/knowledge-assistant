"""Retrieval-augmented generation: ingest documents, then answer questions from them."""
import re
from collections.abc import Iterator
from dataclasses import dataclass

from .documents import chunk_text, load_pages
from .images import ImageReader
from .store import Chunk, Hit

EMBED_BATCH = 32
NO_ANSWER = "NO_ANSWER"
SYSTEM_PROMPT = f"""You are an internal knowledge assistant.
Answer ONLY with information from the numbered context passages and cite them like [1] or [2].
If the context does not contain the answer, reply with exactly {NO_ANSWER} and nothing else."""

NOT_FOUND = {
    "de": "Dazu habe ich in den Dokumenten keine Informationen gefunden.",
    "en": "I couldn't find any information about that in the documents.",
    "id": "Saya tidak menemukan informasi tentang itu di dokumen.",
}
NOT_INDEXED = {
    "de": "Es sind noch keine Dokumente indexiert. Bitte zuerst 'Neu indexieren' klicken.",
    "en": "No documents are indexed yet. Click 'Re-index' first.",
    "id": "Belum ada dokumen yang diindeks. Klik 'Indeks ulang' dulu.",
}
LANGUAGE_INSTRUCTION = {
    "de": "Antworte auf Deutsch.",
    "en": "Answer in English.",
    "id": "Jawab dalam Bahasa Indonesia.",
}
LANGUAGE_WORDS = {
    "de": {
        "wie", "was", "wer", "wo", "wann", "warum", "welche", "welcher", "ist", "sind", "der", "die",
        "das", "und", "ich", "nicht", "kann", "gibt", "es", "ein", "eine", "für", "mit", "muss", "viele",
    },
    "id": {
        "apa", "apakah", "bagaimana", "berapa", "siapa", "kapan", "mengapa", "kenapa", "di", "yang",
        "dan", "untuk", "dengan", "ini", "itu", "ada", "tidak", "bisa", "saya", "kami", "mana", "dari",
        "ke", "adalah", "cara", "harga", "sudah", "belum", "berapa", "per", "hari", "bulan", "jual", "beli",
    },
    "en": {
        "what", "how", "who", "when", "why", "which", "is", "are", "the", "of", "to", "for", "do",
        "does", "can", "many", "much", "price", "with",
    },
}


def detect_language(text: str) -> str:
    """Tiny heuristic: German with umlauts/ß, otherwise the language with most common words (ties: English)."""
    lowered = text.lower()
    if re.search(r"[äöüß]", lowered):
        return "de"
    words = re.findall(r"\w+", lowered)
    scores = {lang: sum(w in vocab for w in words) for lang, vocab in LANGUAGE_WORDS.items()}
    best = max(scores, key=lambda lang: (scores[lang], lang == "en"))
    return best if scores[best] > 0 else "en"


def embedding_prefixes(model: str) -> tuple[str, str]:
    """nomic-embed-text expects task prefixes; multilingual models like bge-m3 do not."""
    if "nomic" in model:
        return "search_document: ", "search_query: "
    return "", ""


@dataclass
class Answer:
    text: str
    hits: list[Hit]
    language: str = "en"


@dataclass
class Prepared:
    language: str
    hits: list[Hit]
    messages: list[dict]


class RagService:
    def __init__(
        self,
        store,
        client,
        top_k: int = 4,
        min_score: float = 0.0,
        image_reader: ImageReader | None = None,
        embed_model: str = "",
    ):
        self.store = store
        self.client = client
        self.top_k = top_k
        self.min_score = min_score
        self.image_reader = image_reader or ImageReader(ocr_enabled=False)
        self.doc_prefix, self.query_prefix = embedding_prefixes(embed_model)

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
            embeddings += self.client.embed([self.doc_prefix + c.content for c in batch])

        self.store.replace_all(chunks, embeddings)
        return self.store.stats()

    def retrieve(self, question: str, groups: list[str] | None = None, k: int | None = None) -> list[Hit]:
        [query_embedding] = self.client.embed([self.query_prefix + question])
        hits = self.store.search(query_embedding, k or self.top_k, groups)
        return [h for h in hits if h.score >= self.min_score]

    def prepare(self, question: str, groups: list[str] | None = None) -> Prepared | Answer:
        """Everything before the model call. Returns an Answer when no model call is needed."""
        language = detect_language(question)
        if self.store.stats()["chunks"] == 0:
            return Answer(NOT_INDEXED[language], [], language)
        hits = self.retrieve(question, groups)
        if not hits:
            return Answer(NOT_FOUND[language], [], language)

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
        return Prepared(language, hits, messages)

    def ask(self, question: str, groups: list[str] | None = None) -> Answer:
        prepared = self.prepare(question, groups)
        if isinstance(prepared, Answer):
            return prepared
        answer = self.client.chat(prepared.messages).strip()
        if NO_ANSWER in answer:
            return Answer(NOT_FOUND[prepared.language], [], prepared.language)
        return Answer(answer, prepared.hits, prepared.language)

    def ask_stream(self, question: str, groups: list[str] | None = None) -> Iterator[dict]:
        """Events: {'type': 'token', 'text'}… then {'type': 'done', 'answer', 'hits'}.

        The first characters are held back until it is clear the model is not answering NO_ANSWER,
        so the user never sees that marker; sources are sent only with the final event.
        """
        prepared = self.prepare(question, groups)
        if isinstance(prepared, Answer):
            yield {"type": "done", "answer": prepared.text, "hits": []}
            return

        held, released, text = "", False, ""
        tokens = self.client.chat_stream(prepared.messages)
        try:
            for token in tokens:
                text += token
                if released:
                    yield {"type": "token", "text": token}
                    continue
                held += token
                stripped = held.lstrip()
                if NO_ANSWER.startswith(stripped) or stripped.startswith(NO_ANSWER):
                    if len(stripped) < len(NO_ANSWER) or not stripped.startswith(NO_ANSWER):
                        continue  # still ambiguous, keep holding
                    break  # the model said NO_ANSWER
                released = True
                yield {"type": "token", "text": held}
        finally:
            close = getattr(tokens, "close", None)
            if close:
                close()  # stop the model stream early when it said NO_ANSWER

        answer = text.strip()
        if NO_ANSWER in answer:
            yield {"type": "done", "answer": NOT_FOUND[prepared.language], "hits": []}
        else:
            if not released and answer:
                yield {"type": "token", "text": held}
            yield {"type": "done", "answer": answer, "hits": prepared.hits}
