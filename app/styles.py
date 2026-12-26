"""Custom CSS styling for the light-mode Zippto Night Owl dashboard."""
from __future__ import annotations

import streamlit as st

DASHBOARD_CSS = """
<style>
  :root {
    --ink:#0B1B33; --ink-soft:#24364F; --muted:#42526B; --line:#D8E1EC;
    --surface:#FFFFFF; --surface-alt:#F6F8FC;
    --accent:#1D4ED8; --accent-strong:#1A46C2; --accent-soft:#E8EFFF;
    --pos:#0B8064; --neg:#C0364E; --amber:#C2710C; --violet:#6D4AD8;
    --kpi-blue:#1D4ED8; --kpi-blue-soft:#E8EFFF; --kpi-blue-label:#1846B5;
    --kpi-amber:#C2710C; --kpi-amber-soft:#FFF2E0; --kpi-amber-label:#8A5206;
    --kpi-teal:#0B8064; --kpi-teal-soft:#E4F5F0; --kpi-teal-label:#086B55;
    --kpi-violet:#6D4AD8; --kpi-violet-soft:#F0EBFF; --kpi-violet-label:#5534B8;
  }
  .stApp { background: linear-gradient(180deg,#F9FBFF 0%,#F4F7FC 48%,#F6F8FC 100%);
           color:var(--ink); }
  .block-container { max-width: 1460px; padding-top: 1.9rem; padding-bottom: 3rem;
      padding-left: clamp(1.1rem, 3vw, 2.4rem); padding-right: clamp(1.1rem, 3vw, 2.4rem); }
  div[data-testid="stMainBlockContainer"] > div[data-testid="stVerticalBlock"] { gap: 1.25rem; }
  div[data-testid="stTabs"] [role="tabpanel"] > div[data-testid="stVerticalBlock"] { gap: 1.15rem; }
  [data-testid="stSidebar"] { background:var(--surface); border-right:1px solid var(--line);
      box-shadow: 6px 0 24px rgba(15,23,42,.035); }
  [data-testid="stSidebar"] div[data-testid="stVerticalBlock"] { gap: 1.15rem; }
  [data-testid="stSidebar"] label p { font-weight:600; color:var(--ink-soft); }
  [data-testid="stSidebar"] [data-testid="stCaptionContainer"] { margin-top:-.35rem; }
  [data-testid="stSidebar"] [data-testid="stButton"] { margin-top:.1rem; }
  [data-testid="stSidebar"] h1 { font-size: 1.4rem !important; font-weight: 700 !important;
      letter-spacing:-.02em; margin-bottom:.1rem; color:var(--ink); }
  [data-testid="stSidebar"] hr { margin: 1.1rem 0; border-color:var(--line); }
  [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] strong { color:var(--accent-strong); }
  h1 { font-size: 1.95rem !important; font-weight: 700 !important; letter-spacing: -.025em;
       color: var(--ink); margin-bottom:.15rem; line-height: 1.25; }
  h2, h3 { color: var(--ink) !important; letter-spacing: -.015em; }
  h3 { font-size: 1.22rem !important; font-weight: 650 !important; margin-top: .9rem !important;
       margin-bottom: .2rem !important; padding-left:.62rem; border-left:4px solid var(--accent);
       line-height:1.3; }
  div[data-testid="stTabs"] [role="tabpanel"] h3:first-child { margin-top:.1rem !important; }
  p, li { line-height: 1.55; }
  [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {
      color: var(--muted); font-size: .875rem; line-height: 1.5;
  }
  .inline-hint { color: var(--muted); font-size: .85rem; line-height: 1.5; }

  /* KPI cards: color-coded accents by position, with clear hover/focus feedback */
  div[class*="st-key-kpi_row_"] { margin: .05rem 0 .25rem; }
  div[class*="st-key-kpi_row_"] div[data-testid="stHorizontalBlock"] { gap: 1rem !important; }
  div[data-testid="stMetric"] {
      --metric-accent: var(--accent); --metric-soft: var(--accent-soft);
      --metric-label: var(--accent-strong);
      display:flex; flex-direction:column; justify-content:center; gap:.3rem;
      min-height: 7rem; box-sizing:border-box;
      background: linear-gradient(180deg,var(--metric-soft) 0%,#FFFFFF 42%);
      border:1px solid var(--line); border-top:3px solid var(--metric-accent);
      border-radius:14px; padding:.95rem 1.05rem .9rem;
      box-shadow:0 2px 10px rgba(15,23,42,.045);
      transition: border-color .18s ease, box-shadow .18s ease, transform .18s ease;
  }
  div[data-testid="stMetric"]:hover {
      border-color:#B7C8EA; border-top-color:var(--metric-accent);
      box-shadow:0 8px 22px rgba(29,78,216,.12); transform: translateY(-1px);
  }
  div[class*="st-key-kpi_row_"] div[data-testid="stHorizontalBlock"] > div:nth-child(4n+1) div[data-testid="stMetric"] {
      --metric-accent:var(--kpi-blue); --metric-soft:var(--kpi-blue-soft);
      --metric-label:var(--kpi-blue-label);
  }
  div[class*="st-key-kpi_row_"] div[data-testid="stHorizontalBlock"] > div:nth-child(4n+2) div[data-testid="stMetric"] {
      --metric-accent:var(--kpi-amber); --metric-soft:var(--kpi-amber-soft);
      --metric-label:var(--kpi-amber-label);
  }
  div[class*="st-key-kpi_row_"] div[data-testid="stHorizontalBlock"] > div:nth-child(4n+3) div[data-testid="stMetric"] {
      --metric-accent:var(--kpi-teal); --metric-soft:var(--kpi-teal-soft);
      --metric-label:var(--kpi-teal-label);
  }
  div[class*="st-key-kpi_row_"] div[data-testid="stHorizontalBlock"] > div:nth-child(4n+4) div[data-testid="stMetric"] {
      --metric-accent:var(--kpi-violet); --metric-soft:var(--kpi-violet-soft);
      --metric-label:var(--kpi-violet-label);
  }
  div[data-testid="stMetricLabel"] p { color: var(--metric-label) !important;
      font-size:.82rem !important; font-weight:700 !important; letter-spacing:.01em;
      line-height:1.35 !important; }
  div[data-testid="stMetricValue"] { color: var(--ink) !important; font-size:1.5rem !important;
      font-weight:700 !important; letter-spacing:-.02em; font-variant-numeric:tabular-nums;
      white-space:normal; overflow-wrap:anywhere; line-height:1.25; }
  div[data-testid="stMetricDelta"] { font-size:.82rem !important; font-weight:600 !important;
      line-height:1.35; }

  /* Cards, navigation, expanders and controls */
  div[class*="st-key-card_"] { background:var(--surface); border:1px solid var(--line);
      border-radius:16px; padding:1.25rem 1.35rem 1.2rem;
      box-shadow:0 4px 16px rgba(15,23,42,.045);
      transition: border-color .18s ease, box-shadow .18s ease; }
  div[class*="st-key-card_"] div[data-testid="stVerticalBlock"] { gap: .95rem; }
  div[class*="st-key-card_"]:hover { border-color:#C3D1EC;
      box-shadow:0 7px 22px rgba(29,78,216,.075); }
  /* Top navigation: plain, generously spaced tabs with a clear active underline */
  div[data-testid="stTabs"] [role="tablist"] {
      display: flex; flex-wrap: wrap; align-items: center; gap: 2.25rem;
      width: 100%; max-width: 100%; background: transparent;
      border: 0; border-bottom: 1px solid var(--line); border-radius: 0;
      padding: 0; margin: .25rem 0 1.25rem; box-shadow: none;
  }
  div[data-testid="stTabs"] [data-baseweb="tab-highlight"],
  div[data-testid="stTabs"] [data-baseweb="tab-border"] { display:none !important; }
  div[data-testid="stTabs"] button[role="tab"] {
      padding: .58rem .1rem .62rem; margin: 0; min-height: 2.35rem; box-sizing: border-box;
      font-weight: 600; font-size: .96rem; color: var(--muted);
      background: transparent; border: 0; border-radius: 0;
      box-shadow: inset 0 -3px 0 transparent;
      transition: color .15s ease, box-shadow .15s ease;
  }
  div[data-testid="stTabs"] button[role="tab"] p,
  div[data-testid="stTabs"] button[role="tab"] span { color: inherit; }
  div[data-testid="stTabs"] button[role="tab"]:hover {
      color: var(--accent); background: transparent;
      box-shadow: inset 0 -3px 0 #BFD0F5;
  }
  div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
      color: var(--accent); background: transparent;
      box-shadow: inset 0 -3px 0 var(--accent);
  }
  div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] p,
  div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] span {
      color: var(--accent) !important;
  }
  div[data-testid="stTabs"] [role="tabpanel"] { padding-top: .1rem; }
  div[data-testid="stExpander"] { border:1px solid var(--line); border-radius:12px;
      background:#FFFFFF; overflow:hidden;
      transition: border-color .15s ease, box-shadow .15s ease; }
  div[data-testid="stExpander"]:hover { border-color:#B7C8EA;
      box-shadow:0 2px 10px rgba(29,78,216,.06); }
  div[data-testid="stExpander"] summary { font-weight:600; color:var(--ink-soft);
      font-size:.92rem; }
  div[data-testid="stExpander"] summary:hover { color: var(--accent); }
  div[data-testid="stSidebar"] div[data-testid="stExpander"] { background:#F8FAFF; }
  div[data-testid="stPills"] button, div[data-testid="stSegmentedControl"] button {
      transition: border-color .15s ease, background .15s ease, box-shadow .15s ease;
  }
  div[data-testid="stPills"] button { border-radius:999px !important; }
  div[data-testid="stPills"] button:hover, div[data-testid="stSegmentedControl"] button:hover {
      border-color:#8FAEEA !important; box-shadow:0 1px 6px rgba(29,78,216,.10);
  }
  div[data-testid="stButton"] button, div[data-testid="stDownloadButton"] button {
      border-radius:10px; font-weight:600;
      transition: background .15s ease, border-color .15s ease, color .15s ease, box-shadow .15s ease;
  }
  button[data-testid^="stBaseButton-secondary"]:hover {
      border-color: var(--accent) !important; color: var(--accent) !important;
      background: var(--accent-soft) !important; box-shadow:0 2px 8px rgba(29,78,216,.12);
  }
  div[data-baseweb="select"] > div, div[data-baseweb="input"] {
      transition: border-color .15s ease, box-shadow .15s ease;
  }
  div[data-baseweb="select"] > div:hover, div[data-baseweb="input"]:hover {
      border-color:#8FAEEA !important;
  }
  div[data-baseweb="select"] > div:focus-within, div[data-baseweb="input"]:focus-within {
      border-color: var(--accent) !important; box-shadow:0 0 0 3px rgba(29,78,216,.15) !important;
  }
  div[data-testid="stForm"] { border:1px solid var(--line); border-radius:14px;
      padding:1rem 1rem .85rem; background:#F8FAFF; }
  div[data-testid="stDataFrame"] { border:1px solid var(--line); border-radius:12px;
      overflow:hidden; background:#FFFFFF; box-shadow:0 1px 3px rgba(15,23,42,.04); }
  a, button, summary, [role="tab"] { -webkit-tap-highlight-color: transparent; }
  a:focus-visible, button:focus-visible, summary:focus-visible, [role="tab"]:focus-visible {
      outline:2px solid var(--accent) !important; outline-offset:2px;
  }
  .question-hero { display:flex; gap:.65rem; align-items:flex-start; margin:.15rem 0 .5rem; }
  .question-badge { background:linear-gradient(135deg,#1D4ED8 0%,#2563EB 100%); color:#FFFFFF;
      border:1px solid #1A46C2; border-radius:9px; font-weight:700; font-size:.82rem;
      padding:.22rem .58rem; letter-spacing:.02em; white-space:nowrap; margin-top:.12rem;
      box-shadow:0 1px 4px rgba(29,78,216,.24); }
  .question-title { font-size:1.12rem; font-weight:700; color:var(--ink); line-height:1.4;
      letter-spacing:-.015em; }
  .question-text { color:var(--muted); font-size:.92rem; line-height:1.55; margin:0 0 .7rem; }
  .scope-strip { display:flex; flex-wrap:wrap; gap:.65rem; align-items:center;
      background:linear-gradient(90deg,#FFFFFF 0%,#EEF4FF 100%);
      border:1px solid var(--line); border-left:4px solid var(--accent); border-radius:11px;
      padding:.55rem .8rem; margin:.15rem 0 .8rem; color:var(--muted); font-size:.86rem;
      box-shadow:0 2px 8px rgba(15,23,42,.035); }
  .scope-strip b { color:var(--ink); font-weight:600; }
  hr { border-color:var(--line); }
  @media (max-width: 900px) {
    div[data-testid="stTabs"] [role="tablist"] { gap: 1.25rem; }
    div[data-testid="stTabs"] button[role="tab"] { padding: .55rem .05rem .6rem; }
    div[class*="st-key-kpi_row_"] div[data-testid="stHorizontalBlock"] { gap:.75rem !important; }
    div[data-testid="stMetric"] { min-height: 6.2rem; }
  }
</style>
"""


def inject_styles() -> None:
    """Inject the dashboard's custom light-theme CSS."""
    st.markdown(DASHBOARD_CSS, unsafe_allow_html=True)
