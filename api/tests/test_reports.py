"""Reports: numbers come from pandas, the model only writes text, and invented numbers are flagged."""
import io

import pandas as pd
import pytest

from app.reports import (
    ReportService,
    analyze_table,
    check_numbers,
    coerce_numbers,
    division_key,
    fmt,
    known_numbers,
)
from tests.conftest import FakeClient
from tests.helpers import excel, text_pdf

SALES = pd.DataFrame(
    {
        "Monat": ["01/2026", "02/2026", "03/2026"],
        "Umsatz Soll (T€)": [100, 100, 120],
        "Umsatz Ist (T€)": [90, 110, 132],
        "Neukunden": [4, 6, 5],
        "Pünktlichkeit (%)": [90.0, 95.0, 97.5],
    }
)


class ScriptedClient(FakeClient):
    def __init__(self, narrative):
        super().__init__()
        self.narrative = narrative
        self.prompts = []

    def chat(self, messages, model=None):
        self.prompts.append(messages[-1]["content"])
        if "Stichpunkten" in messages[-1]["content"] and "Management-Bericht" not in messages[-1]["content"]:
            return "- Maschine 3 fiel im April 5 Tage aus (S. 1)"
        return self.narrative


# ---------- pure functions ----------


def test_analyze_table_computes_totals_changes_and_target_achievement():
    result = analyze_table(SALES, "Tabelle1")
    metrics = {m["column"]: m for m in result["metrics"]}

    assert result["period"] == "01/2026 – 03/2026"
    assert metrics["Umsatz Ist (T€)"]["total"] == 332
    assert metrics["Umsatz Ist (T€)"]["change_pct"] == pytest.approx(46.67, abs=0.01)
    assert metrics["Umsatz Ist (T€)"]["max_at"] == "03/2026"
    assert result["targets"] == [
        {"target": "Umsatz Soll (T€)", "actual": "Umsatz Ist (T€)", "achievement_pct": pytest.approx(103.75)}
    ]


def test_rate_columns_are_marked_so_they_are_not_summed():
    metrics = {m["column"]: m for m in analyze_table(SALES, "x")["metrics"]}
    assert metrics["Pünktlichkeit (%)"]["is_rate"] is True
    assert metrics["Neukunden"]["is_rate"] is False


def test_percentages_change_in_points():
    metrics = {m["column"]: m for m in analyze_table(SALES, "x")["metrics"]}
    assert metrics["Pünktlichkeit (%)"]["change_pp"] == 7.5
    assert "change_pp" not in metrics["Neukunden"]


def test_kpi_table_shows_points_for_percentages():
    report = ReportService(ScriptedClient("## Management Summary\n- ok")).build([("vertrieb.xlsx", excel({"S": SALES}))])
    assert "| Pünktlichkeit (%) | – | 94,17 | 90 (01/2026) | 97,5 (03/2026) | +7,5 Pp. |" in report.markdown


def test_german_number_text_is_converted():
    df = coerce_numbers(pd.DataFrame({"Monat": ["Jan", "Feb"], "Umsatz": ["1.234,5", "2.000,0"], "Quote": ["12,5 %", "7 %"]}))
    assert df["Umsatz"].tolist() == [1234.5, 2000.0]
    assert df["Quote"].tolist() == [12.5, 7.0]
    assert df["Monat"].tolist() == ["Jan", "Feb"]


@pytest.mark.parametrize(
    ("name", "key", "label"),
    [
        ("vertrieb.xlsx", "vertrieb", "Vertrieb"),
        ("Vertrieb_Bericht_Q2_2026.pdf", "vertrieb", "Vertrieb"),
        ("qualitaet-kpi.csv", "qualitaet", "Qualitaet"),
        ("report.pdf", "report", "Report"),
    ],
)
def test_files_of_one_division_are_grouped(name, key, label):
    assert division_key(name) == (key, label)


def test_fmt_uses_german_or_english_separators():
    assert fmt(1234.5, "de") == "1.234,5"
    assert fmt(1234.5, "en") == "1,234.5"
    assert fmt(12.345, "de", signed=True, suffix=" %") == "+12,35 %"
    assert fmt(None, "de") == "–"


def test_number_check_accepts_source_numbers_and_rounding():
    known = known_numbers(['{"total": "1.234,56", "change": "+46,67 %"}'])
    assert check_numbers("Umsatz 1.234,56 T€, Plus von 46,7 % im Q2, 3 Punkte", known) == []


def test_number_check_flags_invented_numbers():
    known = known_numbers(['{"total": "332"}'])
    assert check_numbers("Der Umsatz lag bei 332 T€ und stieg um 18,4 %.", known) == ["18,4"]


# ---------- service ----------


def test_report_combines_excel_numbers_pdf_summary_and_narrative():
    client = ScriptedClient("## Management Summary\n- Umsatz Ist: 332 T€, Zielerreichung 103,75 %.")
    files = [
        ("vertrieb.xlsx", excel({"Tabelle1": SALES})),
        ("produktion_bericht.pdf", text_pdf("Produktion April: Maschine 3 fiel 5 Tage aus.")),
    ]

    report = ReportService(client).build(files, title="Halbjahr 2026", language="de")

    assert report.divisions == ["Vertrieb", "Produktion"]
    assert report.warnings == []
    md = report.markdown
    assert md.startswith("# Halbjahr 2026")
    assert "## Management Summary" in md
    assert "## Kennzahlen (automatisch berechnet)" in md
    assert "| Umsatz Ist (T€) | 332 |" in md  # table numbers come from pandas, not the model
    assert "**Zielerreichung** Umsatz Ist (T€) / Umsatz Soll (T€): 103,8 %" in md
    # the PDF was summarized and the summary reached the final prompt
    assert "Maschine 3 fiel im April 5 Tage aus" in client.prompts[-1]
    assert "## Vertrieb\n## Produktion" in client.prompts[-1]
    assert [c["title"] for c in report.charts] == ["Vertrieb"]


def test_report_warns_about_numbers_the_model_made_up():
    client = ScriptedClient("## Management Summary\n- Der Umsatz wuchs um 27,9 %.")

    report = ReportService(client).build([("vertrieb.xlsx", excel({"S": SALES}))])

    assert report.warnings == ["Zahlen im Text, die nicht in den Quelldaten stehen: 27,9"]


def test_report_in_english():
    client = ScriptedClient("## Management summary\n- Revenue 332.")

    report = ReportService(client).build([("sales.csv", SALES.to_csv(index=False).encode())], language="en")

    assert "## Key figures (calculated automatically)" in report.markdown
    assert "Write in English" in client.prompts[-1]


def test_report_rejects_unsupported_files():
    with pytest.raises(ValueError, match="Unsupported file type: notes.docx"):
        ReportService(FakeClient()).build([("notes.docx", b"x")])


def test_report_needs_files():
    with pytest.raises(ValueError, match="at least one"):
        ReportService(FakeClient()).build([])


def test_title_row_above_the_header_is_skipped():
    raw = pd.DataFrame([["Vertriebszahlen 2026", None, None], ["Monat", "Aufträge", "Retouren"], ["01/2026", 10, 1], ["02/2026", 12, 2]])
    out = io.BytesIO()
    raw.to_excel(out, index=False, header=False)  # row 1 is a title, row 2 the real header

    report = ReportService(ScriptedClient("## Management Summary\n- ok")).build([("vertrieb.xlsx", out.getvalue())])

    assert "| Aufträge | 22 |" in report.markdown


# ---------- API ----------


def test_report_endpoint(client, report_service):
    report_service.client = ScriptedClient("## Management Summary\n- Umsatz 332 T€.")

    response = client.post(
        "/reports",
        files=[("files", ("vertrieb.xlsx", excel({"S": SALES}), "application/octet-stream"))],
        data={"title": "Test", "language": "de"},
    )

    body = response.json()
    assert response.status_code == 200
    assert body["title"] == "Test"
    assert body["divisions"] == ["Vertrieb"]
    assert body["charts"][0]["png"].startswith("iVBOR")  # base64 PNG
    assert body["warnings"] == []


def test_report_endpoint_rejects_bad_files(client):
    response = client.post("/reports", files=[("files", ("a.docx", b"x", "application/octet-stream"))])
    assert response.status_code == 400


def test_report_in_indonesian_with_indonesian_columns():
    farm = pd.DataFrame(
        {
            "Bulan": ["Jan 2026", "Feb 2026", "Mar 2026"],
            "Penjualan Target (ekor)": [20, 20, 25],
            "Penjualan Realisasi (ekor)": [18, 22, 24],
            "Daya Tetas (%)": [78.2, 80.1, 79.5],
            "Harga Rata-rata (Rp)": [7200, 7200, 7300],
        }
    )
    client = ScriptedClient("## Ringkasan manajemen\n- Penjualan 64 ekor.")

    report = ReportService(client).build([("lovebird.xlsx", excel({"Data": farm}))], language="id")

    md = report.markdown
    assert "## Angka kunci (dihitung otomatis)" in md
    assert "| Penjualan Realisasi (ekor) | 64 |" in md
    assert "| Daya Tetas (%) | – | 79,27 |" in md  # rates are not summed, decimal comma
    assert "| Harga Rata-rata (Rp) | – |" in md
    assert "**Pencapaian target** Penjualan Realisasi (ekor) / Penjualan Target (ekor): 98,46 %" in md
    assert "+1,3 poin" in md
    assert "Tulis dalam Bahasa Indonesia" in client.prompts[-1]
    assert report.title == "Laporan divisi"


def test_progress_callback():
    seen = []
    ReportService(ScriptedClient("## Management Summary\n- ok")).build(
        [("vertrieb.xlsx", excel({"S": SALES})), ("produktion_bericht.pdf", text_pdf("Maschine 3 fiel aus."))],
        language="en",
        progress=seen.append,
    )
    assert [s["message"] for s in seen] == [
        "Reading vertrieb.xlsx",
        "Reading produktion_bericht.pdf",
        "Summarizing documents for Produktion",
        "Writing the report",
        "Checking the numbers",
    ]
    assert seen[-1]["step"] == seen[-1]["total"] == 5


def test_currency_columns_with_a_percent_in_the_name_are_money():
    df = pd.DataFrame({"Bulan": ["April", "Juni"], "Bagian Investor 40% (Rp)": [100800, 1051600], "Daya Tetas (%)": [70.0, 80.0]})
    metrics = {m["column"]: m for m in analyze_table(df, "x")["metrics"]}

    assert metrics["Bagian Investor 40% (Rp)"]["is_rate"] is False
    assert "change_pp" not in metrics["Bagian Investor 40% (Rp)"]
    assert metrics["Daya Tetas (%)"]["change_pp"] == 10.0


def test_transaction_lists_get_totals_per_customer_instead_of_a_trend():
    sales = pd.DataFrame(
        {
            "Tanggal": ["1 Apr", "6 Apr", "10 Apr", "1 Jun"],
            "Pembeli": ["mb tyas", "mb alik", "mb tyas", "mas andik"],
            "Penjualan DOD (Rp)": [184000, 480000, 680000, 150000],
        }
    )
    result = analyze_table(sales, "Penjualan")

    assert "change_pct" not in result["metrics"][0]
    [by_buyer] = result["breakdowns"]
    assert by_buyer["by"] == "Pembeli"
    assert [(r["name"], r["total"]) for r in by_buyer["rows"]] == [("mb tyas", 864000), ("mb alik", 480000), ("mas andik", 150000)]

    report = ReportService(ScriptedClient("## Ringkasan manajemen\n- ok")).build([("bebek_dod.xlsx", excel({"Penjualan": sales}))], language="id")
    assert "| mb tyas | 864.000 | 57,83 % |" in report.markdown
    assert "**Penjualan DOD (Rp) per Pembeli**" in report.markdown
    assert report.divisions == ["Bebek DOD"]
