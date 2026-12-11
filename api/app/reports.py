"""Management reports from uploaded Excel/CSV/PDF files, one division per file (or file pair).

Numbers are computed with pandas, never by the language model. The model writes only the text
around them, and a number check flags every number in that text that is not in the source data.
"""
import base64
import io
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import PurePath

import matplotlib

matplotlib.use("Agg")
import matplotlib.ticker  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from .documents import pdf_pages  # noqa: E402
from .images import ImageReader  # noqa: E402

TABLE_SUFFIXES = {".xlsx", ".csv"}
REPORT_SUFFIXES = TABLE_SUFFIXES | {".pdf"}
MAX_FILES = 12
PDF_PIECE_CHARS = 6000

PERIOD_RE = re.compile(r"monat|month|datum|date|quartal|quarter|periode|period|woche|week|\bkw\b|jahr|year|zeitraum|bulan|tanggal|minggu|tahun", re.I)
TARGET_RE = re.compile(r"\b(ziel|target|plan|soll|budget|rencana)\b", re.I)
ACTUAL_RE = re.compile(r"\b(ist|actual|real|realisasi|aktual)\b", re.I)
# columns where a total makes no sense (rates, averages, durations)
RATE_RE = re.compile(r"\(%\)|%\s*$|quote|rate|anteil|verfügbar|pünktlich|ratio|durchschnitt|average|\bø|tage|days|dauer|zeit\b|time\b|score|note|persen|rata|\bhari\b|harga|price|preis", re.I)
HEADLINE_RE = re.compile(r"total|umsatz|revenue|sales|penjualan|pendapatan|keuntungan|laba|gewinn|profit", re.I)
# percentages: changes are reported in percentage points, not as a relative change
PERCENT_RE = re.compile(r"\(%\)|%\s*$|quote|rate|anteil|pünktlich|verfügbar|persen", re.I)
NOISE_WORDS = {"bericht", "report", "kpi", "kpis", "kennzahlen", "daten", "data", "monatsbericht", "quartalsbericht", "scan", "laporan", "bulanan"}

TEXT = {
    "de": {
        "created": "Erstellt am",
        "sources": "Quellen",
        "check": "automatisch erzeugt, bitte vor Weitergabe prüfen",
        "kpis": "Kennzahlen (automatisch berechnet)",
        "metric": "Kennzahl",
        "total": "Summe",
        "mean": "Ø",
        "min": "Minimum",
        "max": "Maximum",
        "change": "Veränderung",
        "pp": " Pp.",
        "by": "nach",
        "share": "Anteil",
        "target": "Zielerreichung",
        "default_title": "Bereichsbericht",
        "unknown_numbers": "Zahlen im Text, die nicht in den Quelldaten stehen",
        "progress": {
            "read": "Lese {file}",
            "summarize": "Fasse Dokumente zu {division} zusammen",
            "write": "Schreibe den Bericht",
            "check": "Prüfe die Zahlen",
        },
        "headings": ["Management Summary", "{divisions}", "Vergleich der Bereiche", "Risiken und Auffälligkeiten", "Empfehlungen"],
        "system": (
            "Du bist Business-Analyst und schreibst sachliche Management-Berichte auf Deutsch. "
            "Verwende ausschließlich die gelieferten Fakten. Übernimm Zahlen exakt so, wie sie angegeben sind, "
            "und berechne keine neuen Zahlen. Fehlt eine Information, schreibe das, statt zu raten."
        ),
        "summarize": (
            "Fasse den folgenden Auszug aus einem Dokument des Bereichs {division} in 5 bis 10 Stichpunkten zusammen. "
            "Übernimm alle Zahlen exakt und nenne die Seite in Klammern, z. B. (S. 2).\n\n{text}"
        ),
        "merge": "Fasse diese Stichpunkte zum Bereich {division} ohne Wiederholungen in höchstens 10 Stichpunkten zusammen. Zahlen und Seitenangaben exakt übernehmen.\n\n{text}",
        "write": (
            "Schreibe einen Management-Bericht mit dem Titel \"{title}\" auf Basis dieser Fakten.\n\n"
            "FAKTEN (JSON, Zahlen bereits berechnet):\n{facts}\n\n"
            "Gliederung, genau diese Markdown-Überschriften verwenden:\n{headings}\n\n"
            "Pro Bereich 3 bis 6 Stichpunkte mit den wichtigsten Entwicklungen. "
            "Im Vergleich die Bereiche gegenüberstellen, ohne neue Zahlen zu berechnen. "
            "Schreibe auf Deutsch und gib nur den Bericht aus."
        ),
    },
    "id": {
        "created": "Dibuat pada",
        "sources": "Sumber",
        "check": "dibuat otomatis, harap diperiksa sebelum dibagikan",
        "kpis": "Angka kunci (dihitung otomatis)",
        "metric": "Indikator",
        "total": "Total",
        "mean": "Rata-rata",
        "min": "Minimum",
        "max": "Maksimum",
        "change": "Perubahan",
        "pp": " poin",
        "by": "per",
        "share": "Porsi",
        "target": "Pencapaian target",
        "headings": ["Ringkasan manajemen", "{divisions}", "Perbandingan antar divisi", "Risiko dan temuan", "Rekomendasi"],
        "system": (
            "Kamu adalah analis bisnis yang menulis laporan manajemen yang faktual dalam Bahasa Indonesia. "
            "Gunakan hanya fakta yang diberikan. Salin angka persis seperti yang tertulis dan jangan menghitung angka baru. "
            "Jika ada informasi yang tidak tersedia, katakan begitu, jangan menebak."
        ),
        "summarize": (
            "Ringkas kutipan dokumen dari divisi {division} berikut dalam 5 sampai 10 poin. "
            "Salin semua angka dengan tepat dan sebutkan halamannya dalam kurung, misalnya (hlm. 2).\n\n{text}"
        ),
        "merge": "Gabungkan poin-poin tentang divisi {division} ini menjadi paling banyak 10 poin tanpa pengulangan. Salin angka dan halaman dengan tepat.\n\n{text}",
        "write": (
            "Tulis laporan manajemen berjudul \"{title}\" berdasarkan fakta berikut.\n\n"
            "FAKTA (JSON, angka sudah dihitung):\n{facts}\n\n"
            "Struktur, gunakan persis judul Markdown berikut:\n{headings}\n\n"
            "3 sampai 6 poin per divisi tentang perkembangan terpenting. "
            "Di bagian perbandingan, bandingkan divisi tanpa menghitung angka baru. "
            "Tulis dalam Bahasa Indonesia dan keluarkan hanya laporannya."
        ),
        "default_title": "Laporan divisi",
        "unknown_numbers": "Angka di teks yang tidak ada di data sumber",
        "progress": {
            "read": "Membaca {file}",
            "summarize": "Meringkas dokumen {division}",
            "write": "Menulis laporan",
            "check": "Memeriksa angka",
        },
    },
    "en": {
        "created": "Created on",
        "sources": "Sources",
        "check": "generated automatically, please review before sharing",
        "kpis": "Key figures (calculated automatically)",
        "metric": "Metric",
        "total": "Total",
        "mean": "Avg",
        "min": "Minimum",
        "max": "Maximum",
        "change": "Change",
        "pp": " pp",
        "by": "by",
        "share": "Share",
        "target": "Target achievement",
        "default_title": "Division report",
        "unknown_numbers": "Numbers in the text that are not in the source data",
        "progress": {
            "read": "Reading {file}",
            "summarize": "Summarizing documents for {division}",
            "write": "Writing the report",
            "check": "Checking the numbers",
        },
        "headings": ["Management summary", "{divisions}", "Comparison of divisions", "Risks and anomalies", "Recommendations"],
        "system": (
            "You are a business analyst writing factual management reports in English. "
            "Use only the facts provided. Copy numbers exactly as given and never calculate new ones. "
            "If information is missing, say so instead of guessing."
        ),
        "summarize": (
            "Summarize this excerpt from a document of the {division} division in 5 to 10 bullet points. "
            "Keep every number exactly and give the page in brackets, e.g. (p. 2).\n\n{text}"
        ),
        "merge": "Merge these bullet points about the {division} division into at most 10 bullet points without repetition. Keep numbers and pages exactly.\n\n{text}",
        "write": (
            "Write a management report titled \"{title}\" based on these facts.\n\n"
            "FACTS (JSON, numbers already calculated):\n{facts}\n\n"
            "Structure, use exactly these Markdown headings:\n{headings}\n\n"
            "3 to 6 bullet points per division with the most important developments. "
            "In the comparison, contrast the divisions without calculating new numbers. "
            "Write in English and output only the report."
        ),
    },
}


@dataclass
class Division:
    name: str
    files: list[str] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)
    frames: list[tuple[str, pd.DataFrame, str | None]] = field(default_factory=list)
    pdf_text: str = ""
    summary: str = ""


@dataclass
class Report:
    title: str
    markdown: str
    charts: list[dict]
    warnings: list[str]
    divisions: list[str]


class ReportService:
    def __init__(self, client, image_reader: ImageReader | None = None):
        self.client = client
        self.image_reader = image_reader or ImageReader(ocr_enabled=False)

    def build(
        self, files: list[tuple[str, bytes]], title: str = "", language: str = "de", progress=None
    ) -> Report:
        """progress: optional callback receiving {'step', 'total', 'message'} dicts."""
        lang = language if language in TEXT else "de"
        t = TEXT[lang]
        if not files:
            raise ValueError("Please upload at least one .xlsx, .csv or .pdf file")
        if len(files) > MAX_FILES:
            raise ValueError(f"At most {MAX_FILES} files per report")
        unsupported = [name for name, _ in files if PurePath(name).suffix.lower() not in REPORT_SUFFIXES]
        if unsupported:
            raise ValueError(f"Unsupported file type: {', '.join(unsupported)} (allowed: .xlsx, .csv, .pdf)")

        pdf_divisions = {division_key(n)[0] for n, _ in files if PurePath(n).suffix.lower() == ".pdf"}
        total = len(files) + len(pdf_divisions) + 2
        done = 0

        def report_progress(kind: str, **values):
            nonlocal done
            done += 1
            if progress:
                progress({"step": done, "total": total, "message": t["progress"][kind].format(**values)})

        divisions = self._read(files, lambda name: report_progress("read", file=name))
        for division in divisions:
            if division.pdf_text:
                report_progress("summarize", division=division.name)
                division.summary = self._summarize(division, lang)

        title = title.strip() or t["default_title"]
        facts = [_facts(d, lang) for d in divisions]
        headings = "\n".join(
            "\n".join(f"## {d.name}" for d in divisions) if h == "{divisions}" else f"## {h}" for h in t["headings"]
        )
        report_progress("write")
        narrative = self.client.chat(
            [
                {"role": "system", "content": t["system"]},
                {
                    "role": "user",
                    "content": t["write"].format(
                        title=title, facts=json.dumps(facts, ensure_ascii=False, indent=1), headings=headings
                    ),
                },
            ]
        ).strip()
        narrative = re.sub(r"^#\s+.*\n+", "", narrative)  # we add our own title

        report_progress("check")
        known = known_numbers([json.dumps(facts, ensure_ascii=False), title, *(d.pdf_text for d in divisions)])
        unknown = check_numbers(narrative, known)
        warnings = []
        if unknown:
            warnings.append(f"{t['unknown_numbers']}: {', '.join(unknown)}")

        sources = ", ".join(name for d in divisions for name in d.files)
        markdown = "\n\n".join(
            [
                f"# {title}",
                f"*{t['created']} {date.today():%d.%m.%Y} · {t['sources']}: {sources} · {t['check']}*",
                narrative,
                kpi_tables(divisions, lang),
            ]
        )
        charts = [c for d in divisions if (c := chart(d, lang))]
        return Report(title, markdown.strip() + "\n", charts, warnings, [d.name for d in divisions])

    def _read(self, files: list[tuple[str, bytes]], on_file=None) -> list[Division]:
        divisions: dict[str, Division] = {}
        for name, data in files:
            if on_file:
                on_file(name)
            key, label = division_key(name)
            division = divisions.setdefault(key, Division(label))
            division.files.append(name)
            suffix = PurePath(name).suffix.lower()
            if suffix == ".pdf":
                pages = pdf_pages(data, name, self.image_reader)
                division.pdf_text += "\n".join(f"[{p.page}] {p.text}" for p in pages) + "\n"
            else:
                for sheet, df in read_tables(name, data).items():
                    analysis = analyze_table(df, sheet)
                    if analysis["metrics"]:
                        division.tables.append(analysis)
                        division.frames.append((sheet, analysis.pop("_frame"), analysis["period_column"]))
        return list(divisions.values())

    def _summarize(self, division: Division, lang: str) -> str:
        t = TEXT[lang]
        pieces = _split(division.pdf_text, PDF_PIECE_CHARS)
        notes = [
            self.client.chat([{"role": "user", "content": t["summarize"].format(division=division.name, text=p)}]).strip()
            for p in pieces
        ]
        if len(notes) == 1:
            return notes[0]
        return self.client.chat(
            [{"role": "user", "content": t["merge"].format(division=division.name, text="\n".join(notes))}]
        ).strip()


# ---------- reading and analysing tables ----------


def division_key(filename: str) -> tuple[str, str]:
    """'vertrieb.xlsx' and 'Vertrieb_Bericht.pdf' belong to the same division 'Vertrieb'."""
    stem = PurePath(filename).stem
    words = [w for w in re.split(r"[\s_\-]+", stem) if w]
    kept = [w for w in words if w.lower() not in NOISE_WORDS and not re.fullmatch(r"(q[1-4]|\d{4}|\d{1,2})", w.lower())]
    kept = kept or words
    def label(word: str) -> str:
        return word.upper() if len(word) <= 3 and word.isalpha() else word[:1].upper() + word[1:]

    return " ".join(kept).lower(), " ".join(label(w) for w in kept)


def read_tables(name: str, data: bytes) -> dict[str, pd.DataFrame]:
    if PurePath(name).suffix.lower() == ".csv":
        frames = {"CSV": pd.read_csv(io.BytesIO(data), sep=None, engine="python")}
    else:
        frames = pd.read_excel(io.BytesIO(data), sheet_name=None)
        frames = {sheet: _fix_header(df, data, sheet) for sheet, df in frames.items()}
    return {sheet: coerce_numbers(df) for sheet, df in frames.items()}


def _fix_header(df: pd.DataFrame, data: bytes, sheet: str) -> pd.DataFrame:
    """Sheets often start with a title row; use the first fully filled row as header instead."""
    unnamed = sum(str(c).startswith("Unnamed") for c in df.columns)
    if not len(df.columns) or unnamed / len(df.columns) <= 0.5:
        return df
    raw = pd.read_excel(io.BytesIO(data), sheet_name=sheet, header=None)
    widest = raw.notna().sum(axis=1)
    header_row = int(widest[widest == widest.max()].index[0])
    return pd.read_excel(io.BytesIO(data), sheet_name=sheet, header=header_row)


def coerce_numbers(df: pd.DataFrame) -> pd.DataFrame:
    """Turn text columns like '1.234,5' or '12,5 %' into numbers when every value parses."""
    df = df.dropna(how="all").dropna(axis=1, how="all").reset_index(drop=True)
    for column in df.columns:
        if pd.api.types.is_numeric_dtype(df[column]) or pd.api.types.is_datetime64_any_dtype(df[column]):
            continue
        values = df[column].dropna().astype(str)
        if values.empty:
            continue
        german = values.str.contains(",").any()

        def parse(series: pd.Series) -> pd.Series:
            text = series.astype(str).str.replace(r"[%€\s]", "", regex=True)
            if german:
                text = text.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
            return pd.to_numeric(text, errors="coerce")

        if parse(values).notna().all():
            df[column] = parse(df[column])
    return df


def analyze_table(df: pd.DataFrame, sheet: str) -> dict:
    period_col = next(
        (c for c in df.columns if PERIOD_RE.search(str(c)) or pd.api.types.is_datetime64_any_dtype(df[c])), None
    )
    numeric = [c for c in df.select_dtypes("number").columns if c != period_col]
    # a text column such as customer or product marks a list of records, not a time series:
    # first-to-last changes are meaningless there, totals per customer are useful
    dimensions = [c for c in df.columns if c != period_col and c not in numeric and df[c].notna().any()]
    labels = df[period_col].map(_label) if period_col is not None else pd.Series([str(i + 1) for i in range(len(df))])

    metrics = []
    for column in numeric:
        values = df[column].dropna()
        if values.empty:
            continue
        name = str(column)
        metric = {
            "column": name,
            "is_rate": bool(RATE_RE.search(name)),
            "total": float(values.sum()),
            "mean": float(values.mean()),
            "min": float(values.min()),
            "min_at": labels[values.idxmin()],
            "max": float(values.max()),
            "max_at": labels[values.idxmax()],
        }
        if period_col is not None and len(values) >= 2 and not dimensions:
            first, last = float(values.iloc[0]), float(values.iloc[-1])
            metric.update(
                first=first,
                first_at=labels[values.index[0]],
                last=last,
                last_at=labels[values.index[-1]],
                change_pct=(last - first) / abs(first) * 100 if first else None,
            )
            if PERCENT_RE.search(name):
                metric["change_pp"] = last - first
        metrics.append(metric)

    targets = []
    for target in numeric:
        if not TARGET_RE.search(str(target)):
            continue
        base = _norm(TARGET_RE.sub("", str(target)))
        for actual in numeric:
            if ACTUAL_RE.search(str(actual)) and _norm(ACTUAL_RE.sub("", str(actual))) == base:
                planned = float(df[target].sum())
                if planned:
                    targets.append(
                        {"target": str(target), "actual": str(actual), "achievement_pct": float(df[actual].sum()) / planned * 100}
                    )

    return {
        "sheet": str(sheet),
        "rows": int(len(df)),
        "period_column": str(period_col) if period_col is not None else None,
        "period": f"{labels.iloc[0]} – {labels.iloc[-1]}" if period_col is not None and len(df) else None,
        "metrics": metrics,
        "targets": targets,
        "breakdowns": [_breakdown(df, dim, numeric[0]) for dim in dimensions[:2]] if numeric else [],
        "_frame": df.assign(_label=labels.values),
    }


def _breakdown(df: pd.DataFrame, dimension, metric, top: int = 8) -> dict:
    totals = df.groupby(df[dimension].astype(str).str.strip(), sort=False)[metric].sum().sort_values(ascending=False)
    grand = float(totals.sum()) or 1.0
    rows = [{"name": str(k), "total": float(v), "share_pct": float(v) / grand * 100} for k, v in totals.head(top).items()]
    return {"by": str(dimension), "metric": str(metric), "rows": rows, "others": max(0, len(totals) - top)}


def _label(value) -> str:
    if isinstance(value, pd.Timestamp) or hasattr(value, "strftime"):
        return value.strftime("%m/%Y") if getattr(value, "day", 1) == 1 else value.strftime("%d.%m.%Y")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9äöüß€%]", "", text.lower())


def _split(text: str, size: int) -> list[str]:
    pieces, current = [], ""
    for line in text.splitlines(keepends=True):
        if len(current) + len(line) > size and current:
            pieces.append(current)
            current = ""
        current += line
    return [p for p in pieces + [current] if p.strip()]


# ---------- formatting ----------


def fmt(value: float | None, lang: str, signed: bool = False, suffix: str = "") -> str:
    if value is None:
        return "–"
    decimals = 0 if float(value).is_integer() and abs(value) >= 1 else (1 if abs(value) >= 100 else 2)
    text = f"{value:+,.{decimals}f}" if signed else f"{value:,.{decimals}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")  # 97.50 -> 97.5
    if lang in ("de", "id"):  # both use 1.234,5
        text = text.replace(",", "§").replace(".", ",").replace("§", ".")
    return text + suffix


def _change(metric: dict, lang: str) -> str:
    if "change_pp" in metric:
        return fmt(metric["change_pp"], lang, signed=True, suffix=TEXT[lang]["pp"])
    return fmt(metric.get("change_pct"), lang, signed=True, suffix=" %")


def _facts(division: Division, lang: str) -> dict:
    tables = []
    for table in division.tables:
        metrics = []
        for m in table["metrics"]:
            item = {"metric": m["column"]}
            if not m["is_rate"]:
                item["total"] = fmt(m["total"], lang)
            item["average"] = fmt(m["mean"], lang)
            item["minimum"] = f"{fmt(m['min'], lang)} ({m['min_at']})"
            item["maximum"] = f"{fmt(m['max'], lang)} ({m['max_at']})"
            if "first" in m:
                item["first_value"] = f"{fmt(m['first'], lang)} ({m['first_at']})"
                item["last_value"] = f"{fmt(m['last'], lang)} ({m['last_at']})"
                item["change_first_to_last"] = _change(m, lang)
            metrics.append(item)
        tables.append(
            {
                "sheet": table["sheet"],
                "period": table["period"],
                "metrics": metrics,
                "totals_by": [
                    {
                        "by": b["by"],
                        "metric": b["metric"],
                        "rows": [
                            {"name": r["name"], "total": fmt(r["total"], lang), "share": fmt(r["share_pct"], lang, suffix=" %")}
                            for r in b["rows"]
                        ],
                    }
                    for b in table.get("breakdowns", [])
                ],
                "target_achievement": [
                    {"target": x["target"], "actual": x["actual"], "achievement": fmt(x["achievement_pct"], lang, suffix=" %")}
                    for x in table["targets"]
                ],
            }
        )
    facts: dict = {"division": division.name, "files": division.files}
    if tables:
        facts["tables"] = tables
    if division.summary:
        facts["document_summary"] = division.summary
    return facts


def kpi_tables(divisions: list[Division], lang: str) -> str:
    t = TEXT[lang]
    blocks = [f"## {t['kpis']}"]
    for division in divisions:
        for table in division.tables:
            period = f" ({table['period']})" if table["period"] else ""
            sheet = f" – {table['sheet']}" if len(division.tables) > 1 else ""
            rows = [
                f"### {division.name}{sheet}{period}",
                "",
                f"| {t['metric']} | {t['total']} | {t['mean']} | {t['min']} | {t['max']} | {t['change']} |",
                "|---|---:|---:|---:|---:|---:|",
            ]
            for m in table["metrics"]:
                rows.append(
                    "| {} | {} | {} | {} ({}) | {} ({}) | {} |".format(
                        m["column"],
                        "–" if m["is_rate"] else fmt(m["total"], lang),
                        fmt(m["mean"], lang),
                        fmt(m["min"], lang),
                        m["min_at"],
                        fmt(m["max"], lang),
                        m["max_at"],
                        _change(m, lang),
                    )
                )
            for x in table["targets"]:
                rows.append(f"\n**{t['target']}** {x['actual']} / {x['target']}: {fmt(x['achievement_pct'], lang, suffix=' %')}")
            for b in table.get("breakdowns", []):
                rows += [
                    "",
                    f"**{b['metric']} {t['by']} {b['by']}**",
                    "",
                    f"| {b['by']} | {t['total']} | {t['share']} |",
                    "|---|---:|---:|",
                    *(f"| {r['name']} | {fmt(r['total'], lang)} | {fmt(r['share_pct'], lang, suffix=' %')} |" for r in b["rows"]),
                ]
            blocks.append("\n".join(rows))
    return "\n\n".join(blocks) if len(blocks) > 1 else ""


def chart(division: Division, lang: str) -> dict | None:
    """Small multiples for the first table with a time column: target vs actual pairs first."""
    frame = next(((s, df, p) for s, df, p in division.frames if p), None)
    if frame is None:
        return None
    sheet, df, _ = frame
    table = next(t for t in division.tables if t["sheet"] == sheet)
    panels: list[list[str]] = [[x["target"], x["actual"]] for x in table["targets"]]
    used = {c for pair in panels for c in pair}
    rest = [m["column"] for m in table["metrics"] if m["column"] not in used]
    rest.sort(key=lambda c: 0 if HEADLINE_RE.search(c) else 1)  # revenue and profit first
    panels += [[c] for c in rest]
    panels = panels[:4]

    cols = 2 if len(panels) > 1 else 1
    rows = (len(panels) + 1) // 2
    fig, axes = plt.subplots(rows, cols, figsize=(9, 2.8 * rows), squeeze=False)
    x = list(range(len(df)))
    few = len(df) <= 4  # two or three periods read better as bars
    for ax, columns in zip(axes.flat, panels):
        width = 0.8 / len(columns)
        for i, column in enumerate(columns):
            original = next(c for c in df.columns if str(c) == column)
            if few:
                ax.bar([v + (i - (len(columns) - 1) / 2) * width for v in x], df[original], width=width, label=column)
            else:
                ax.plot(x, df[original], marker="o", linewidth=2, label=column)
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: fmt(v, lang)))
        ax.set_title(columns[-1] if len(columns) == 1 else " vs. ".join(columns), fontsize=10)
        ax.set_xticks(x, df["_label"], rotation=45, fontsize=8)
        ax.grid(alpha=0.3)
        ax.spines[["top", "right"]].set_visible(False)
        if len(columns) > 1:
            ax.legend(fontsize=8, frameon=False)
    for ax in list(axes.flat)[len(panels):]:
        ax.axis("off")
    fig.suptitle(division.name, fontsize=12, fontweight="bold")
    fig.tight_layout()
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=110)
    plt.close(fig)
    return {"title": division.name, "png": base64.b64encode(buffer.getvalue()).decode()}


# ---------- number check ----------

NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")


def _candidates(token: str) -> set[float]:
    found = set()
    for variant in (token.replace(".", "").replace(",", "."), token.replace(",", "")):
        try:
            found.add(float(variant))
        except ValueError:
            pass
    return found


def known_numbers(texts: list[str]) -> list[float]:
    numbers: set[float] = set()
    for text in texts:
        for token in NUMBER_RE.findall(text or ""):
            numbers |= _candidates(token)
    return sorted(numbers)


def check_numbers(narrative: str, known: list[float]) -> list[str]:
    """Numbers the model wrote that do not appear (allowing for rounding) in the source data."""
    unknown = []
    for match in NUMBER_RE.finditer(narrative):
        token = match.group()
        candidates = _candidates(token)
        if not candidates or ("," not in token and "." not in token and max(candidates) < 10):
            continue  # list numbers, "Q2", small counts
        if any(abs(c - k) <= max(0.051, abs(k) * 0.001) for c in candidates for k in known):
            continue
        if token not in unknown:
            unknown.append(token)
    return unknown
