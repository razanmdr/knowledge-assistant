"""Measure answer quality on a dataset's question set (datasets/<name>/eval.yaml).

Usage (inside the api container or with a local Ollama):
    python -m app.evaluate                                # active dataset, retrieval + answers
    python -m app.evaluate --retrieval-only               # fast: no LLM calls
    python -m app.evaluate --embed-model nomic-embed-text   # compare embedding models
    python -m app.evaluate --out eval-report.md --min-hit-rate 0.8          # write a report, fail below 80 %

The documents are indexed into a fresh in-memory store, so the result does not depend on the
database and two embedding models can be compared side by side.

Per question:
  hit        an expected source is among the retrieved passages (for questions that have an answer)
  rank       position of the first expected source (MRR = mean of 1/rank)
  answer ok  the answer contains one of the expected phrases, or says "not found" when it should
  leak       a passage the user may not read was retrieved (must always be 0)
"""
import argparse
import re
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .config import settings
from .images import ImageReader
from .rag import NOT_FOUND, RagService
from .store import InMemoryStore
from .users import load_users


@dataclass
class Case:
    question: str
    user: str = "admin"
    sources: list[str] = field(default_factory=list)
    expect: list[str] = field(default_factory=list)
    no_answer: bool = False


@dataclass
class Result:
    case: Case
    retrieved: list[str]
    rank: int | None
    answer: str | None
    answer_ok: bool | None
    leak: bool
    seconds: float


def load_cases(path: str | Path) -> list[Case]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return [Case(**item) for item in data.get("questions", [])]


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"\s+", " ", text.replace(" ", " ")).strip()


def answer_matches(case: Case, answer: str) -> bool:
    said_not_found = any(normalize(msg) in normalize(answer) for msg in NOT_FOUND.values())
    if case.no_answer:
        return said_not_found
    if said_not_found:
        return False
    return not case.expect or any(normalize(e) in normalize(answer) for e in case.expect)


def evaluate(service: RagService, cases: list[Case], users: dict, retrieval_only: bool = False, log=print) -> list[Result]:
    results = []
    for i, case in enumerate(cases, start=1):
        user = users.get(case.user)
        if user is None:
            raise ValueError(f"Unknown user '{case.user}' in question {i}")
        groups = user.allowed_groups()
        started = time.perf_counter()
        hits = service.retrieve(case.question, groups)
        rank = next((n for n, h in enumerate(hits, start=1) if h.source in case.sources), None)
        leak = groups is not None and any(h.access not in groups for h in hits)
        answer = answer_ok = None
        if not retrieval_only:
            answer = service.ask(case.question, groups).text
            answer_ok = answer_matches(case, answer)
        results.append(Result(case, [h.source for h in hits], rank, answer, answer_ok, leak, time.perf_counter() - started))
        log(f"[{i}/{len(cases)}] {'✓' if (rank or case.no_answer) else '✗'} {case.question}")
    return results


def summary(results: list[Result]) -> dict:
    answerable = [r for r in results if not r.case.no_answer and r.case.sources]
    answered = [r for r in results if r.answer_ok is not None]
    return {
        "questions": len(results),
        "hit_rate": sum(r.rank is not None for r in answerable) / len(answerable) if answerable else None,
        "mrr": sum(1 / r.rank for r in answerable if r.rank) / len(answerable) if answerable else None,
        "answer_accuracy": sum(r.answer_ok for r in answered) / len(answered) if answered else None,
        "leaks": sum(r.leak for r in results),
        "avg_seconds": sum(r.seconds for r in results) / len(results) if results else 0,
    }


def markdown(results: list[Result], stats: dict, title: str) -> str:
    pct = lambda v: "–" if v is None else f"{v * 100:.0f} %"  # noqa: E731
    mrr = "–" if stats["mrr"] is None else f"{stats['mrr']:.2f}"
    lines = [
        f"# Evaluation: {title}",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Questions | {stats['questions']} |",
        f"| Retrieval hit rate | {pct(stats['hit_rate'])} |",
        f"| MRR | {mrr} |",
        f"| Answer accuracy | {pct(stats['answer_accuracy'])} |",
        f"| Access leaks | {stats['leaks']} |",
        f"| Avg. seconds per question | {stats['avg_seconds']:.1f} |",
        "",
        "| # | User | Question | Expected source | Rank | Answer ok | Leak |",
        "|---|---|---|---|---:|:---:|:---:|",
    ]
    for i, r in enumerate(results, start=1):
        expected = "(no answer)" if r.case.no_answer else ", ".join(r.case.sources)
        ok = "–" if r.answer_ok is None else ("✓" if r.answer_ok else "✗")
        lines.append(
            f"| {i} | {r.case.user} | {r.case.question} | {expected} | {r.rank or '–'} | {ok} | {'⚠' if r.leak else ''} |"
        )
    failed = [r for r in results if r.answer_ok is False]
    if failed:
        lines += ["", "## Wrong answers", ""]
        for r in failed:
            lines += [f"**{r.case.question}**", f"- expected: {', '.join(r.case.expect) or 'not found'}", f"- answer: {r.answer}", ""]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    from .ollama import OllamaClient

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", default=settings.data_dir)
    parser.add_argument("--embed-model", default=settings.embed_model)
    parser.add_argument("--llm-model", default=settings.llm_model)
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument("--no-ocr", action="store_true", help="skip OCR of scanned pages")
    parser.add_argument("--out", help="write a Markdown report to this file")
    parser.add_argument("--min-hit-rate", type=float, default=0.0)
    args = parser.parse_args(argv)

    data_dir = Path(args.data_dir)
    client = OllamaClient(settings.ollama_url, args.llm_model, args.embed_model, settings.vision_model)
    reader = ImageReader(not args.no_ocr, settings.ocr_languages, client if settings.vision_model else None)
    service = RagService(InMemoryStore(), client, settings.top_k, settings.min_score, reader, args.embed_model)

    print(f"Indexing {data_dir / 'docs'} with {args.embed_model} …")
    service.ingest(str(data_dir / "docs"))
    results = evaluate(service, load_cases(data_dir / "eval.yaml"), load_users(data_dir / "users.json"), args.retrieval_only)
    stats = summary(results)
    report = markdown(results, stats, f"{data_dir.name} · {args.embed_model}" + ("" if args.retrieval_only else f" · {args.llm_model}"))
    print("\n" + report)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
    if stats["leaks"]:
        print("FAILED: a user received passages they may not read", file=sys.stderr)
        return 1
    if stats["hit_rate"] is not None and stats["hit_rate"] < args.min_hit_rate:
        print(f"FAILED: hit rate {stats['hit_rate']:.2f} < {args.min_hit_rate}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
