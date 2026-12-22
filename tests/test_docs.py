"""tests/test_docs.py — documentation contract: curated docs must match results/*.json.

Run from the repo root:  .venv\\Scripts\\python.exe -m pytest -q tests/test_docs.py
Requires results/*.json (committed) and data/processed/cleaning_audit.json + raw_profile.json
(run `python -m nightowl.run_pipeline` or at least profile + clean + questions first).
"""
from __future__ import annotations

import json
import re
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

MINUS = "\u2212"


# --------------------------------------------------------------------------- #
# Formatting helpers (match the style used in the documents)
# --------------------------------------------------------------------------- #
def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def results(name: str) -> dict:
    return json.loads((ROOT / "results" / name).read_text(encoding="utf-8"))


def processed(name: str) -> dict:
    return json.loads((ROOT / "data" / "processed" / name).read_text(encoding="utf-8"))


def _round(x: float, decimals: int) -> str:
    q = Decimal(1).scaleb(-decimals)
    return f"{Decimal(str(x)).quantize(q, rounding=ROUND_HALF_UP):,.{decimals}f}"


def num(x: float, decimals: int = 2) -> str:
    return _round(x, decimals)


def pct(x: float, decimals: int = 2) -> str:
    return f"{_round(x, decimals)}%"


def money(x: float, decimals: int = 2, signed: bool = False) -> str:
    sign = MINUS if x < 0 else ("+" if signed else "")
    return f"{sign}\u20b9{_round(abs(x), decimals)}"


def integer(x: float, decimals: int = 0) -> str:
    return _round(x, decimals)


@pytest.fixture(scope="module")
def facts() -> dict:
    ans = results("answers.json")
    econ = results("economics.json")
    exp = results("experiment.json")
    halo = results("halo.json")
    fc = results("forecast.json")
    audit = processed("cleaning_audit.json")
    profile = processed("raw_profile.json")

    q = {k: v["rows"] for k, v in ans["answers"].items()}

    def by_window(rows: list[dict], key: str) -> dict:
        return {r["order_window"]: r[key] for r in rows}

    fw_total = next(r for r in fc["four_week_summary"] if r["series"] == "Total")
    return {
        "ans": ans, "econ": econ, "exp": exp, "halo": halo, "fc": fc,
        "audit": audit, "profile": profile, "q": q,
        "q4": by_window(q["q04"], "aov_gmv"),
        "q5": by_window(q["q05"], "on_time_pct"),
        "q6": {r["order_window"]: r for r in q["q06"]},
        "q7": q["q07"],
        "q9": by_window(q["q09"], "refund_rate_pct"),
        "q12": {r["experiment_group"]: r["night_orders_per_assigned_user"] for r in q["q12"]},
        "fw_total": fw_total,
    }


# --------------------------------------------------------------------------- #
# 1. Numbers
# --------------------------------------------------------------------------- #
def test_headline_numbers_match_results(facts: dict) -> None:
    ans, econ, exp, halo, fc, audit, profile = (
        facts["ans"], facts["econ"], facts["exp"], facts["halo"], facts["fc"],
        facts["audit"], facts["profile"],
    )
    q, q4, q5, q6, q7, q9, q12 = (
        facts["q"], facts["q4"], facts["q5"], facts["q6"], facts["q7"], facts["q9"], facts["q12"],
    )
    wf_night, wf_day = econ["waterfall"]["night"], econ["waterfall"]["day"]
    be = econ["night_breakeven_overall"]
    spine = econ["store_night_spine"]
    freq = exp["itt"]["frequency"]
    conv = exp["itt"]["conversion"]
    aov = exp["itt"]["aov"]
    cm_order = exp["itt"]["contribution_margin_per_order"]
    cm_user = exp["itt"]["contribution_margin_per_user"]
    adj = exp["adjusted_itt"]
    weekly = exp["novelty"]["weekly"]
    ols = exp["novelty"]["ols_panel"]["coefs"]
    pois = exp["novelty"]["poisson_panel"]["coefs"]
    sub_tenure_mid = next(r for r in exp["subgroups"]["tenure"] if "6-12" in r["subgroup"])
    did = halo["did"]
    psm = halo["psm"]
    att = psm["att"]
    rob = halo["did_robustness"]
    overall4 = {r["model"]: r for r in fc["overall_4wk"]}
    total4 = {r["model"]: r for r in fc["total_series_4wk"]}
    conf = fc["conformal"]
    sel = fc["selected_model_per_series"]
    sel_text = ", ".join(
        f"{model} ({', '.join(c for c in ['Bengaluru', 'Mumbai', 'Gurugram', 'Hyderabad', 'Total'] if sel[c] == model)})"
        for model in dict.fromkeys(sel[c] for c in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad", "Total"])
    )
    _cities = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad", "Total"]
    sel_arrow = "; ".join(
        f"{model} \u2192 {', '.join(c for c in _cities if sel[c] == model)}"
        for model in dict.fromkeys(sel[c] for c in _cities)
    )

    # Sanity on facts used to build expectations
    assert ans["parity_all_pass"] is True
    assert audit["all_checks_pass"] is True
    assert profile["all_checks_pass"] is True

    checks: dict[str, list[str]] = {
        "README.md": [
            integer(q["q01"][0]["delivered_orders"]),
            pct(q["q03"][0]["night_order_share_pct"]),
            integer(q["q03"][0]["night_orders"]), integer(q["q03"][0]["delivered_orders_since_launch"]),
            money(q4["night"]), money(q4["day"]),
            pct(q5["night"]), pct(q5["day"]),
            money(q6["night"]["cm_per_order"]), money(q6["day"]["cm_per_order"], signed=True),
            f"{q7[0]['city']} {money(q7[0]['cm_per_night_order'])}",
            pct(q["q08"][0]["night_repeat_rate_pct"]),
            integer(q["q08"][0]["repeat_customers"]), integer(q["q08"][0]["night_customers"]),
            pct(q9["night"]), pct(q9["day"]),
            integer(q["q10"][0]["duplicate_order_rows_removed"]),
            integer(q["q11"][0]["utc_stamped_raw_rows"]),
            f"{q12['free_delivery']:.4f}", f"{q12['control']:.4f}",
            f"+{pct(ans['q12_lift_pct'])} lift",
            f"+{pct(freq['lift_pct'])}",
            f"{halo['verdict']['psm_att_orders']:.3f}",
            integer(fc["four_week_summary"][0]["yhat_4wk"]),
            f"{integer(round(facts['fw_total']['lo95_4wk']))}\u2013{integer(round(facts['fw_total']['hi95_4wk']))}",
            f"{integer(round(facts['fw_total']['lo80_4wk']))}\u2013{integer(round(facts['fw_total']['hi80_4wk']))}",
            f"{abs(facts['fw_total']['vs_last_4wk_pct']):.2f}%",
            sel_text,
            money(spine["store_night_cost_total"], decimals=0),
            money(spine["store_night_cost_total"] / 4, decimals=0),
            integer(spine["spine_rows"]),
            pct(conf["backtest_coverage_80"] * 100, 1), pct(conf["backtest_coverage_95"] * 100, 1),
            pct(overall4["LightGBM"]["WAPE_pct"]), pct(overall4["MA14"]["WAPE_pct"]),
            pct(overall4["Ridge"]["WAPE_pct"]), pct(overall4["HoltWinters"]["WAPE_pct"]),
            pct(overall4["SeasonalNaive"]["WAPE_pct"]), pct(total4["MA14"]["WAPE_pct"]),
        ],
        "reports/cfo_memo.md": [
            money(q6["night"]["cm_per_order"]), money(q6["day"]["cm_per_order"], signed=True),
            money(wf_night["contribution_margin"], decimals=0),
            num(be["night_breakeven_orders_per_store_night"]),
            num(be["night_current_orders_per_store_night"]),
            money(be["night_var_cm_per_order"]),
            f"\u20b9{be['night_breakeven_aov']:.0f}", f"\u20b9{be['night_breakeven_delivery_fee_per_order']:.2f}",
            f"+{pct(freq['lift_pct'])}", pct(conv["lift_pct"]), pct(aov["lift_pct"]),
            f"+{pct(weekly[0]['lift_pct'], 1)}", f"+{pct(weekly[-1]['lift_pct'])}",
            money(abs(cm_order["diff"])), money(abs(cm_user["diff"])),
            f"+{pct(adj['regression_adjusted']['treat_effect_lift_pct'])}",
            f"+{pct(adj['cuped']['lift_pct'])}",
            f"+{pct(halo['verdict']['did_day_orders_pp'])}",
            f"{halo['verdict']['psm_att_orders']:.3f}",
            integer(round(facts["fw_total"]["yhat_4wk"])),
            f"{integer(round(facts['fw_total']['lo95_4wk']))}\u2013{integer(round(facts['fw_total']['hi95_4wk']))}",
            pct(total4["MA14"]["WAPE_pct"]),
            f"{integer(round(facts['fw_total']['yhat_4wk'] / 4, 0))}",
        ],
        "docs/METHODOLOGY.md": [
            integer(q["q01"][0]["delivered_orders"]),
            pct(q["q03"][0]["night_order_share_pct"]),
            money(wf_night["contribution_margin"], decimals=0),
            money(wf_day["contribution_margin"], decimals=0, signed=True),
            money(wf_night["cm_per_order"]), money(wf_day["cm_per_order"], signed=True),
            money(be["night_var_cm_per_order"]),
            num(be["night_breakeven_orders_per_store_night"]), num(be["night_current_orders_per_store_night"]),
            money(be["night_breakeven_aov"]), money(q4["night"]),
            money(be["night_breakeven_delivery_fee_per_order"]),
            f"{integer(spine['spine_rows'])}", money(spine["store_night_cost_total"], decimals=0),
            money(spine["store_night_cost_total"] / 4, decimals=0),
            pct(freq["lift_pct"]),
            f"{freq['welch']['p']:.2e}",
            f"+{pct(freq['lift_ci95_bootstrap_pct'][0])}", f"+{pct(freq['lift_ci95_bootstrap_pct'][1])}",
            f"+{pct(conv['lift_pct'])}", f"{conv['p']:.3f}",
            f"+{pct(aov['lift_pct'])}", f"{aov['welch']['p']:.3f}",
            money(cm_order["diff"]), money(cm_user["diff"]),
            money(cm_user["treat_mean"]), money(cm_user["control_mean"]),
            f"+{pct(adj['regression_adjusted']['treat_effect_lift_pct'])}",
            f"{adj['regression_adjusted']['p']:.2e}",
            f"+{pct(adj['cuped']['lift_pct'])}", f"{adj['cuped']['p']:.2e}",
            pct(weekly[0]["lift_pct"]), pct(weekly[-1]["lift_pct"]), f"{weekly[-1]['p']:.3f}",
            f"{abs(ols['inter']['coef']):.4f}", f"{pois['inter']['rate_ratio']:.4f}",
            f"+{pct(sub_tenure_mid['lift_pct'])}",
            f"+{pct(halo['verdict']['did_day_orders_pp'])}", f"{did['day_orders']['did_p']:.3f}",
            money(did["day_gmv"]["did_coef"]), f"{did['day_gmv']['did_p']:.3f}",
            money(rob["winsorised_q99_did_gmv_inr"]), money(rob["drop_top100_users_did_gmv_inr"]),
            f"{abs(rob['log1p_did']):.3f}",
            f"{abs(did['any_day_order']['did_coef']) * 100:.2f}pp", f"{did['any_day_order']['did_p']:.3f}",
            f"{did['all_orders']['did_pp_relative']:.2f}%", "p < 0.001",
            f"+{att['att_post_day_orders']:.3f}", f"{att['p']:.3f}",
            f"{att['n_pairs']:,}", f"{psm['auc']:.3f}",
            f"{psm['n_population']:,}", f"{psm['n_adopters']:,}",
            pct(overall4["LightGBM"]["WAPE_pct"]), pct(overall4["MA14"]["WAPE_pct"]),
            pct(overall4["Ridge"]["WAPE_pct"]), pct(overall4["HoltWinters"]["WAPE_pct"]),
            pct(overall4["SeasonalNaive"]["WAPE_pct"]), pct(total4["MA14"]["WAPE_pct"]),
            pct(total4["LightGBM"]["WAPE_pct"]),
            integer(round(facts["fw_total"]["yhat_4wk"])),
            f"{integer(round(facts['fw_total']['lo80_4wk']))}\u2013{integer(round(facts['fw_total']['hi80_4wk']))}",
            f"{integer(round(facts['fw_total']['lo95_4wk']))}\u2013{integer(round(facts['fw_total']['hi95_4wk']))}",
            f"{abs(facts['fw_total']['vs_last_4wk_pct']):.2f}%",
            f"{facts['fw_total']['yhat_4wk'] / 4:,.1f}",
            pct(conf["backtest_coverage_80"] * 100, 1), pct(conf["backtest_coverage_95"] * 100, 1),
            "84,000",
            sel_arrow,
        ],
        "docs/MODEL_CARD.md": [
            f"+{pct(freq['lift_pct'])}", f"{freq['welch']['p']:.2e}",
            f"+{pct(freq['lift_ci95_bootstrap_pct'][0])}", f"+{pct(freq['lift_ci95_bootstrap_pct'][1])}",
            f"+{pct(conv['lift_pct'])}", f"{conv['p']:.3f}", f"+{pct(aov['lift_pct'])}", f"{aov['welch']['p']:.3f}",
            money(cm_order["diff"]), money(cm_user["diff"]),
            f"+{pct(adj['regression_adjusted']['treat_effect_lift_pct'])}",
            f"+{pct(adj['cuped']['lift_pct'])}",
            f"+{pct(weekly[0]['lift_pct'])}", f"+{pct(weekly[-1]['lift_pct'])}",
            f"{abs(ols['inter']['coef']):.4f}", f"{pois['inter']['rate_ratio']:.4f}",
            pct(overall4["LightGBM"]["WAPE_pct"], 3), pct(overall4["MA14"]["WAPE_pct"], 3),
            pct(overall4["Ridge"]["WAPE_pct"], 3), pct(overall4["HoltWinters"]["WAPE_pct"], 3),
            pct(overall4["SeasonalNaive"]["WAPE_pct"], 3),
            pct(total4["MA14"]["WAPE_pct"], 3), pct(total4["Ridge"]["WAPE_pct"], 3),
            pct(total4["LightGBM"]["WAPE_pct"], 3),
            integer(round(facts["fw_total"]["yhat_4wk"])),
            f"{integer(round(facts['fw_total']['lo80_4wk']))}\u2013{integer(round(facts['fw_total']['hi80_4wk']))}",
            f"{integer(round(facts['fw_total']['lo95_4wk']))}\u2013{integer(round(facts['fw_total']['hi95_4wk']))}",
            f"{abs(facts['fw_total']['vs_last_4wk_pct']):.2f}%", "3,552.5",
            pct(conf["backtest_coverage_80"] * 100, 1), pct(conf["backtest_coverage_95"] * 100, 1),
            "15/15",
        ],
        "docs/DATA_DICTIONARY.md": [
            integer(profile["checks"]["raw_rows"]["actual"]),
            integer(profile["checks"]["app_rows"]["actual"]),
            integer(profile["checks"]["legacy_pos_rows"]["actual"]),
            integer(profile["checks"]["status_DELIVERED"]["actual"]),
            integer(profile["checks"]["status_REFUNDED"]["actual"]),
            integer(profile["checks"]["status_CANCELLED"]["actual"]),
            integer(profile["checks"]["test_rows"]["actual"]),
            integer(profile["checks"]["unique_order_ids"]["actual"]),
            integer(profile["checks"]["duplicated_order_ids"]["actual"]),
            integer(profile["checks"]["exact_duplicate_rows"]["actual"]),
            f"{integer(spine['spine_rows'])}",
            money(spine["store_night_cost_total"], decimals=0),
            money(spine["store_night_cost_total"] / 4, decimals=0),
            integer(q["q01"][0]["delivered_orders"]),
            integer(audit["parity"]["n_rows_sql"]),
            integer(q["q03"][0]["night_orders"]),
            "335,647", "340,249",
        ],
        "docs/DECISIONS.md": [
            "3,702", "917", "900", "102,224", "335,647",
            integer(spine["spine_rows"]), money(spine["store_night_cost_total"], decimals=0),
            money(spine["store_night_cost_total"] / 4, decimals=0),
            num(be["night_breakeven_orders_per_store_night"]),
            num(be["night_current_orders_per_store_night"]),
            money(be["night_breakeven_aov"]), money(q4["night"]),
            money(be["night_breakeven_delivery_fee_per_order"]),
            money(q6["night"]["cm_per_order"]), money(q6["day"]["cm_per_order"], signed=True),
            f"+{pct(freq['lift_pct'])}", f"+{pct(adj['regression_adjusted']['treat_effect_lift_pct'])}",
            f"+{pct(adj['cuped']['lift_pct'])}",
            f"+{pct(halo['verdict']['did_day_orders_pp'])}", "0.002", "0.97",
            pct(overall4["LightGBM"]["WAPE_pct"]), pct(overall4["MA14"]["WAPE_pct"]),
            pct(overall4["Ridge"]["WAPE_pct"]), pct(overall4["HoltWinters"]["WAPE_pct"]),
            pct(overall4["SeasonalNaive"]["WAPE_pct"]),
            pct(total4["MA14"]["WAPE_pct"]), pct(total4["LightGBM"]["WAPE_pct"]),
            integer(round(facts["fw_total"]["yhat_4wk"])),
        ],
    }

    checks["reports/cfo_memo.md"].append(f"\u20b9{wf_night['night_store_cost'] / 1e5:.1f} L")

    missing: list[str] = []
    for doc, tokens in checks.items():
        text = read(doc)
        for tok in tokens:
            if tok not in text:
                missing.append(f"{doc}: {tok!r}")
    assert not missing, "Numbers in curated docs no longer match results/*.json:\n  " + "\n  ".join(missing)


# --------------------------------------------------------------------------- #
# 2. Links, commands, modules, index, stale tokens
# --------------------------------------------------------------------------- #
LINK_DOCS = (
    ["README.md", "CHANGELOG.md", "data/raw/README.md"]
    + sorted(str(p.relative_to(ROOT)).replace("\\", "/") for p in (ROOT / "docs").glob("*.md"))
    + sorted(str(p.relative_to(ROOT)).replace("\\", "/") for p in (ROOT / "reports").glob("*.md"))
)


def _relative_links(text: str) -> list[str]:
    targets = []
    for m in re.finditer(r"\[[^\]]*\]\(([^)]+)\)", text):
        raw = m.group(1).strip()
        if raw.startswith(("http://", "https://", "mailto:", "#")):
            continue
        target = raw.split("#")[0].split()[0].strip("<>")
        if target and not any(ch in target for ch in "*<>{}"):
            targets.append(target)
    return targets


def test_markdown_links_resolve() -> None:
    broken: list[str] = []
    for rel in LINK_DOCS:
        doc = ROOT / rel
        for target in _relative_links(doc.read_text(encoding="utf-8")):
            resolved = (doc.parent / target).resolve()
            if not resolved.exists():
                broken.append(f"{rel} -> {target}")
    assert not broken, "Broken relative links:\n  " + "\n  ".join(broken)


def test_commands_and_modules_exist() -> None:
    docs = ["README.md"] + sorted(f"docs/{p.name}" for p in (ROOT / "docs").glob("*.md"))
    missing: list[str] = []
    seen: set[str] = set()
    for rel in docs:
        text = read(rel)
        for mod in re.findall(r"-m nightowl\.([a-zA-Z_][a-zA-Z0-9_]*)", text):
            seen.add(mod)
            if not (ROOT / "nightowl" / f"{mod}.py").exists():
                missing.append(f"{rel}: python -m nightowl.{mod} (no nightowl/{mod}.py)")
        for path in re.findall(r"(app/dashboard\.py|tests/test_[a-z_]+\.py)", text):
            if not (ROOT / path).exists():
                missing.append(f"{rel}: {path} does not exist")
        # direct script invocation is not supported (package uses relative imports)
        for bad in re.findall(r"python(?:\.exe)?\s+(?:nightowl|tests|app)[/\\][\w./\\-]+", text):
            missing.append(f"{rel}: direct script invocation {bad!r} (use python -m nightowl.<module>)")
    assert {"profile", "clean", "questions", "economics", "experiment", "halo", "forecast",
            "report", "run_pipeline", "nl2sql"} <= seen, f"commands not documented: {seen}"
    assert not missing, "Documented commands reference missing modules/paths:\n  " + "\n  ".join(missing)


def test_docs_index_and_generated_reports() -> None:
    index = read("docs/README.md")
    pages = sorted(p.name for p in (ROOT / "docs").glob("*.md") if p.name != "README.md")
    missing = [name for name in pages if name not in index]
    assert not missing, f"docs/README.md index does not list: {missing}"

    generated = {
        "reports/answer_table.md": "nightowl/questions.py",
        "reports/economics.md": "nightowl/economics.py",
        "reports/experiment.md": "nightowl/experiment.py",
        "reports/halo.md": "nightowl/halo.py",
        "reports/forecast.md": "nightowl/forecast.py",
    }
    for rel, mod in generated.items():
        head = "\n".join(read(rel).splitlines()[:4])
        assert "Auto-generated by" in head and mod in head, f"{rel} header should cite {mod}"
    report = read("reports/report.md")
    assert "Generated from the repository artifacts" in report
    assert "CFO Decision Memo" in report and "Answers to the 12 business questions" in report

    # every results file referenced in GENERATED docs exists
    for name in ("answers.json", "economics.json", "experiment.json", "halo.json", "forecast.json", "forecast.csv"):
        assert (ROOT / "results" / name).exists(), f"missing results/{name}"


def test_no_stale_legacy_paths_in_curated_docs() -> None:
    curated = ["README.md", "data/raw/README.md", "reports/cfo_memo.md", "reports/ai_judgment.md"] + [
        f"docs/{p.name}" for p in (ROOT / "docs").glob("*.md")
    ]
    stale: list[str] = []
    for rel in curated:
        text = read(rel)
        for token in ("dataset/", "data_processed", "from common"):
            if token in text:
                stale.append(f"{rel}: contains legacy token {token!r}")
        for m in re.finditer(r"\b0[0-7]_[a-z_]+\.(?:py|sql)\b", text):
            stale.append(f"{rel}: contains legacy script name {m.group(0)!r}")
    assert not stale, "Legacy paths in current docs:\n  " + "\n  ".join(stale)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
