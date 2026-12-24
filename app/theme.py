"""Cornpedia HUD — dark ag-tech, phosphor data, satellite-lab energy."""

from __future__ import annotations

import html
from pathlib import Path

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

STATIC = Path(__file__).resolve().parent / "static"
LOGO_PATH = STATIC / "logo.png"
MARK_PATH = STATIC / "mark.png"
FAVICON_PATH = STATIC / "favicon.png"

PHOSPHOR = "#C6F54A"
AMBER = "#F5C14A"
CYAN = "#3EE0C5"
INK = "#05070A"
SURFACE = "#0C1116"
PAPER = "#080C10"
TEXT = "#E7F0E8"
# Dark to bright in one hue, so "more" always reads as brighter on this background.
SEQUENTIAL = [[0.0, "#10201A"], [0.35, "#24583A"], [0.7, "#7DB53C"], [1.0, "#E4FF8F"]]
POOL_COLORS = {"SS": "#C6F54A", "NSS": "#3EE0C5", "mixed": "#F5C14A", "unknown": "#8B978C"}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Space+Grotesk:wght@400;500;600;700&display=swap');

html, body, [data-testid="stAppViewContainer"], .stApp {
  background:
    radial-gradient(1100px 520px at 8% -8%, rgba(198,245,74,0.11), transparent 52%),
    radial-gradient(900px 480px at 108% 4%, rgba(62,224,197,0.09), transparent 48%),
    radial-gradient(700px 380px at 50% 118%, rgba(245,193,74,0.05), transparent 52%),
    linear-gradient(180deg, #040608 0%, #05070A 40%, #070B09 100%) !important;
  color: #E7F0E8;
  font-family: "Space Grotesk", "IBM Plex Sans", sans-serif;
}
.stApp::before {
  content: "";
  pointer-events: none;
  position: fixed; inset: 0; z-index: 0;
  background-image:
    linear-gradient(rgba(198,245,74,0.035) 1px, transparent 1px),
    linear-gradient(90deg, rgba(198,245,74,0.035) 1px, transparent 1px);
  background-size: 56px 56px;
  mask-image: radial-gradient(ellipse at 50% 20%, #000 30%, transparent 78%);
}
.stApp::after {
  content: "";
  pointer-events: none;
  position: fixed; inset: 0; z-index: 0;
  background: repeating-linear-gradient(
    0deg, transparent, transparent 2px, rgba(0,0,0,0.08) 3px
  );
  opacity: 0.35;
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stToolbar"] { visibility: hidden; }

[data-testid="stSidebar"] {
  background:
    linear-gradient(180deg, rgba(7,12,10,0.98) 0%, rgba(5,8,8,0.98) 100%);
  border-right: 1px solid rgba(198,245,74,0.16);
  box-shadow: 8px 0 40px rgba(0,0,0,0.35);
}
[data-testid="stSidebar"] * { color: #D5E0D6 !important; }
[data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 {
  font-family: "IBM Plex Mono", monospace !important;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  font-size: 0.76rem !important;
  color: #C6F54A !important;
}
[data-testid="stSidebarNav"] { display: none !important; }
.cp-side-nav a, .cp-side-tools a {
  display: block;
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.74rem;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #D5E0D6 !important;
  text-decoration: none;
  padding: 0.38rem 0.55rem;
  border-radius: 10px;
  border: 1px solid transparent;
  margin-bottom: 0.18rem;
}
.cp-side-nav a:hover, .cp-side-tools a:hover {
  border-color: rgba(198,245,74,0.22);
  background: rgba(198,245,74,0.06);
  color: #F8FFE6 !important;
}
.cp-side-nav a.here {
  border-color: rgba(198,245,74,0.32);
  background: rgba(198,245,74,0.10);
  color: #C6F54A !important;
}
.cp-lookup-hit {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.72rem;
  color: #8B978C;
  margin: 0.15rem 0 0.45rem;
}

h1, h2, h3 {
  font-family: "Space Grotesk", sans-serif;
  color: #F4F7F2;
  letter-spacing: -0.03em;
}
p, li, label, .stMarkdown { color: #C9D4CA; }

.block-container { padding-top: 1.05rem; max-width: 1680px; position: relative; z-index: 1; }

.cp-brand {
  text-align: center;
  padding: 0.35rem 0 0.85rem;
  border-bottom: 1px solid rgba(198,245,74,0.12);
  margin-bottom: 0.85rem;
}
.cp-brand-name {
  font-family: "Space Grotesk", sans-serif;
  font-weight: 700;
  letter-spacing: 0.18em;
  font-size: 0.92rem;
  color: #F4F7F2;
  margin-top: 0.35rem;
}
.cp-brand-name span { color: #C6F54A; }
.cp-brand-sub {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.62rem;
  letter-spacing: 0.22em;
  text-transform: uppercase;
  color: #3EE0C5;
  margin-top: 0.15rem;
}

.cp-nav {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.68rem;
  letter-spacing: 0.22em;
  text-transform: uppercase;
  color: #C6F54A;
  margin-bottom: 0.35rem;
}
.cp-homebar {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.78rem;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  margin: 0 0 0.75rem 0;
}
.cp-homebar a { color: #C6F54A; text-decoration: none; }
.cp-homebar a:hover { color: #E8FF8A; }
.cp-jump {
  display: flex; flex-wrap: wrap; gap: 0.45rem;
  margin: 0 0 0.95rem 0;
}
.cp-jump a {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.72rem;
  letter-spacing: 0.10em;
  text-transform: uppercase;
  color: #EAF6DC !important;
  text-decoration: none;
  padding: 0.42rem 0.72rem;
  border-radius: 999px;
  border: 1px solid rgba(198,245,74,0.28);
  background: linear-gradient(180deg, #24583A 0%, #1A3F2A 100%);
}
.cp-jump a:hover { border-color: #C6F54A; color: #F8FFE6 !important; }

.cp-hero {
  position: relative;
  overflow: hidden;
  border: 1px solid rgba(198,245,74,0.28);
  border-radius: 24px;
  padding: 1.6rem 1.8rem 1.5rem;
  background:
    linear-gradient(135deg, rgba(10,16,14,0.78), rgba(6,10,9,0.88));
  box-shadow:
    0 0 0 1px rgba(62,224,197,0.08),
    0 0 48px rgba(198,245,74,0.06),
    0 28px 70px rgba(0,0,0,0.5);
}
.cp-hero::before {
  content: "";
  position: absolute; inset: 0;
  background:
    linear-gradient(90deg, rgba(198,245,74,0.55), transparent 22%),
    linear-gradient(270deg, rgba(62,224,197,0.35), transparent 18%);
  opacity: 0.35;
  pointer-events: none;
}
.cp-hero::after {
  content: "";
  position: absolute; inset: auto -8% -48% auto;
  width: 460px; height: 460px;
  background: radial-gradient(circle, rgba(198,245,74,0.22), transparent 62%);
  pointer-events: none;
}
.cp-hero-inner { position: relative; z-index: 1; }
.cp-kicker {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.72rem;
  letter-spacing: 0.28em;
  text-transform: uppercase;
  color: #3EE0C5;
  margin-bottom: 0.55rem;
}
.cp-hero h1 {
  font-size: clamp(2.4rem, 6vw, 4.4rem);
  line-height: 0.92;
  margin: 0 0 0.7rem 0;
  color: #F7FFE8;
}
.cp-hero h1 span { color: #C6F54A; }
.cp-hero .lede {
  max-width: 46rem;
  font-size: 1.08rem;
  color: #B7C4B8;
  margin: 0;
}

.hud-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 0.75rem; margin: 1rem 0 0.4rem; }
@media (max-width: 900px) { .hud-grid { grid-template-columns: repeat(2, 1fr); } }

.hud {
  background: linear-gradient(180deg, rgba(14,22,18,0.92), rgba(8,12,10,0.9));
  border: 1px solid rgba(198,245,74,0.16);
  border-radius: 16px;
  padding: 0.95rem 1rem 0.85rem;
  position: relative;
  overflow: hidden;
  transition: border-color 0.18s, box-shadow 0.18s, transform 0.18s;
}
.hud::before {
  content: "";
  position: absolute; left: 12px; right: 12px; top: 0;
  height: 2px;
  background: linear-gradient(90deg, transparent, #C6F54A, #3EE0C5, transparent);
  opacity: 0.85;
}
.hud:hover {
  border-color: rgba(198,245,74,0.38);
  box-shadow: 0 0 24px rgba(198,245,74,0.08);
}
.hud .k {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.66rem;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: #7C8A7E;
}
.hud .v {
  font-family: "IBM Plex Mono", monospace;
  font-size: 1.85rem;
  color: #C6F54A;
  line-height: 1.1;
  margin-top: 0.25rem;
}
.hud .s { font-size: 0.78rem; color: #8B978C; margin-top: 0.2rem; }

.qcard {
  background: linear-gradient(180deg, rgba(14,22,18,0.95), rgba(8,12,10,0.95));
  border: 1px solid rgba(62,224,197,0.2);
  border-radius: 18px;
  padding: 1.15rem 1.2rem 1.05rem;
  min-height: 150px;
  position: relative;
  transition: border-color 0.18s, box-shadow 0.18s;
}
a.qcard, a.qcard:hover { display: block; text-decoration: none; }
span[data-tag], span[data-tag] *, span[data-baseweb="tag"], span[data-baseweb="tag"] * { color: #0B120D !important; }
.qcard:hover {
  border-color: rgba(198,245,74,0.35);
  box-shadow: 0 0 28px rgba(62,224,197,0.08);
}
.qcard .idx {
  font-family: "IBM Plex Mono", monospace;
  color: #C6F54A;
  font-size: 0.72rem;
  letter-spacing: 0.2em;
}
.qcard h3 { margin: 0.35rem 0 0.4rem; font-size: 1.25rem; color: #F4F7F2; }
.qcard p { margin: 0; color: #9AA89B; font-size: 0.92rem; }

.badge {
  display: inline-block; padding: 0.14rem 0.55rem; border-radius: 999px;
  font-family: "IBM Plex Mono", monospace; font-size: 0.68rem;
  letter-spacing: 0.06em; border: 1px solid transparent;
}
.badge-on-patent { color: #FFB199; border-color: #FF6B3D55; background: #2A120C; }
.badge-on-pvp { color: #F5C14A; border-color: #F5C14A55; background: #231A08; }
.badge-off-patent { color: #86EFAC; border-color: #22C55E44; background: #05210F; }
.badge-ex-pvp { color: #5EEAD4; border-color: #14B8A644; background: #04201C; }
.badge-never-protected { color: #A8B3A9; border-color: #64748B44; background: #141816; }
.badge-no-record { color: #D6C6A8; border-color: #8A7A5A66; background: #1B1710; border-style: dashed; }
.badge-pending-pvp { color: #C4B5FD; border-color: #8B5CF644; background: #160B2A; }
.badge-high { color: #C6F54A; border-color: #C6F54A55; background: #14200A; }
.badge-medium { color: #F5C14A; border-color: #F5C14A55; background: #231A08; }
.badge-low { color: #FCA5A5; border-color: #EF444455; background: #2A0C0C; }
.badge-SS { color: #C6F54A; border-color: #C6F54A55; background: #14200A; }
.badge-NSS { color: #3EE0C5; border-color: #3EE0C555; background: #04201C; }
.badge-mixed { color: #F5C14A; border-color: #F5C14A55; background: #231A08; }
.badge-g2f { color: #A78BFA; border-color: #A78BFA55; background: #1A1030; }

.card {
  background: rgba(10,16,14,0.9);
  border: 1px solid rgba(198,245,74,0.12);
  border-radius: 16px;
  padding: 1rem 1.1rem;
  margin-bottom: 0.8rem;
}
.card h3 { margin: 0 0 0.4rem; }
.muted { color: #8B978C; font-size: 0.9rem; }

.ft-wrap {
  overflow: auto;
  margin: 0.15rem 0 0.85rem;
  max-height: 82vh;
  min-height: 520px;
  border-radius: 18px;
  border: 1px solid rgba(198,245,74,0.22);
  background: linear-gradient(180deg, #0A100E 0%, #070B09 100%);
}
.ft-svg { width: auto; height: auto; max-width: none; min-height: 280px; display: block; }
.ft-fo { width: 100%; height: 100%; }
.ft-gen {
  font-family: "IBM Plex Mono", monospace;
  font-size: 10px; fill: #7C8A7E; letter-spacing: 0.08em;
  text-transform: uppercase;
}
.ft-crumb {
  display: flex; flex-wrap: wrap; gap: 0.35rem; align-items: center;
  margin: 0.15rem 0 0.7rem;
  font-family: "IBM Plex Mono", monospace; font-size: 0.72rem;
}
.ft-crumb a {
  color: #C6F54A; text-decoration: none;
  border: 1px solid rgba(198,245,74,0.22);
  border-radius: 999px; padding: 0.18rem 0.55rem;
  background: rgba(10,16,14,0.8);
}
.ft-crumb a:hover { border-color: #C6F54A; background: rgba(198,245,74,0.08); }
.ft-crumb .here { color: #F4F7F2; border-color: rgba(198,245,74,0.45); }
.ft-crumb .sep { color: #5A655C; }
a.ft-card, a.ft-hy {
  display: flex; flex-direction: column; justify-content: center;
  height: 100%; box-sizing: border-box;
  padding: 0.45rem 0.58rem 0.4rem;
  border-radius: 12px; text-decoration: none;
  background: rgba(10,16,14,0.96);
  border: 1px solid rgba(198,245,74,0.22);
  color: #E7F0E8;
  transition: border-color 0.15s, box-shadow 0.15s;
}
a.ft-card:hover, a.ft-hy:hover {
  border-color: #C6F54A;
  box-shadow: 0 0 0 1px rgba(198,245,74,0.25), 0 8px 24px rgba(0,0,0,0.35);
}
a.ft-ss { border-color: rgba(198,245,74,0.35); border-left: 4px solid #C6F54A; }
a.ft-nss { border-color: rgba(62,224,197,0.4); border-left: 4px solid #3EE0C5; }
a.ft-focus {
  border-color: #C6F54A;
  box-shadow: 0 0 0 2px rgba(198,245,74,0.35), 0 0 24px rgba(198,245,74,0.12);
  background: linear-gradient(180deg, rgba(28,40,16,0.96), rgba(10,16,14,0.96));
}
a.ft-hy {
  height: auto; min-height: 68px; padding: 0.55rem 0.7rem;
}
a.ft-picked { border-color: #3EE0C5; box-shadow: 0 0 0 1px rgba(62,224,197,0.4); }
.ft-name {
  font-family: "Space Grotesk", sans-serif;
  font-size: 0.98rem; font-weight: 600; color: #F4F7F2;
  line-height: 1.15; margin-bottom: 0.14rem;
}
.ft-meta {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.68rem; color: #8B978C; letter-spacing: 0.02em;
  display: flex; align-items: center; gap: 0.28rem;
}
.ft-meta i {
  width: 7px; height: 7px; border-radius: 99px; display: inline-block; flex: 0 0 7px;
}
.ft-role {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.6rem; color: #C6F54A; margin-top: 0.08rem;
}
.ft-partners {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(168px, 1fr));
  gap: 0.55rem;
  margin: 0.4rem 0 1rem;
}
div[data-testid="stHtml"] { margin-top: 0.15rem; margin-bottom: 0.85rem; }
div[data-testid="stHtml"] iframe { border: 0; background: #070B09; }

.cmp-wrap { overflow-x: auto; margin: 0.6rem 0 1.2rem; }
table.cmp { width: 100%; border-collapse: collapse; font-size: 0.92rem; }
table.cmp th, table.cmp td {
  text-align: left; padding: 0.5rem 0.8rem; border: 0;
  border-bottom: 1px solid rgba(198,245,74,0.10); vertical-align: top;
}
table.cmp thead th { font-size: 1.15rem; }
table.cmp tbody th { color: #9AA89B; font-weight: 400; white-space: nowrap; width: 11rem; }

.labnote {
  background: linear-gradient(180deg, rgba(14,22,18,0.96), rgba(8,12,10,0.96));
  border: 1px solid rgba(62,224,197,0.2);
  border-radius: 16px;
  padding: 1.05rem 1.15rem 0.95rem;
  margin-bottom: 0.85rem;
}
.labnote .cross {
  font-family: "Space Grotesk", sans-serif;
  font-size: 1.25rem;
  color: #F4F7F2;
  margin: 0 0 0.35rem;
}
.labnote .terms {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.72rem;
  color: #8B978C;
  display: flex; flex-wrap: wrap; gap: 0.35rem 0.7rem;
  margin: 0.45rem 0 0.35rem;
}
.labnote .terms b { color: #C6F54A; font-weight: 500; }

.founder-blood { margin: 0.85rem 0 0.35rem; }
.founder-blood .label {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.66rem;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: #7C8A7E;
  margin-bottom: 0.35rem;
}
.founder-blood .track {
  display: flex;
  height: 16px;
  border-radius: 999px;
  overflow: hidden;
  border: 1px solid rgba(198,245,74,0.16);
  background: #141816;
}
.founder-blood .seg { height: 100%; min-width: 2px; }
.founder-blood .legend {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem 0.85rem;
  margin-top: 0.45rem;
}
.founder-blood .leg {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.68rem;
  color: #B7C4B8;
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
}
.founder-blood .dot {
  width: 8px; height: 8px; border-radius: 99px; display: inline-block;
}

.disclaimer {
  border: 1px solid rgba(245,193,74,0.28);
  background: rgba(36,26,8,0.55);
  color: #E7D7A5;
  padding: 0.75rem 0.95rem;
  border-radius: 12px;
  font-size: 0.84rem;
}

div[data-testid="stMetric"] {
  background: rgba(10,16,14,0.9);
  border: 1px solid rgba(198,245,74,0.12);
  border-radius: 14px;
  padding: 0.6rem 0.8rem;
}
div[data-testid="stMetric"] label { color: #8B978C !important; }
div[data-testid="stMetric"] [data-testid="stMetricValue"] {
  font-family: "IBM Plex Mono", monospace; color: #C6F54A !important;
}

.stDataFrame, [data-testid="stDataFrame"] {
  border: 1px solid rgba(198,245,74,0.1);
  border-radius: 12px;
  overflow: hidden;
}

.stButton>button,
.stDownloadButton>button,
.stFormSubmitButton>button,
button[kind="primary"],
button[kind="secondary"],
[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-secondary"],
[data-testid="baseButton-primary"],
[data-testid="baseButton-secondary"],
[data-testid="stDownloadButton"] button,
[data-testid="stFormSubmitButton"] button {
  background: linear-gradient(180deg, #24583A 0%, #1A3F2A 100%) !important;
  color: #EAF6DC !important;
  border: 1px solid #3F7A55 !important;
  font-family: "IBM Plex Mono", monospace !important;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  font-weight: 600 !important;
  border-radius: 999px !important;
  padding: 0.5rem 1.15rem !important;
  box-shadow: 0 0 0 1px rgba(63,122,85,0.35), 0 8px 20px rgba(0,0,0,0.28);
}
.stButton>button p,
.stDownloadButton>button p,
button[kind="primary"] p,
button[kind="secondary"] p,
[data-testid="stBaseButton-primary"] p,
[data-testid="stBaseButton-secondary"] p {
  color: #EAF6DC !important;
}
.stButton>button:hover,
.stDownloadButton>button:hover,
.stFormSubmitButton>button:hover,
button[kind="primary"]:hover,
button[kind="secondary"]:hover,
[data-testid="stBaseButton-primary"]:hover,
[data-testid="stBaseButton-secondary"]:hover {
  background: linear-gradient(180deg, #2E6B46 0%, #1F4A32 100%) !important;
  color: #F4FFE8 !important;
  border-color: #5A9A6E !important;
  box-shadow: 0 0 0 1px rgba(90,154,110,0.45), 0 10px 24px rgba(0,0,0,0.32);
}
.stButton>button:hover p,
.stDownloadButton>button:hover p {
  color: #F4FFE8 !important;
}

.stButton>button:disabled,
.stButton>button:disabled:hover {
  background: #101513 !important;
  border-color: #26302A !important;
  box-shadow: none;
  cursor: not-allowed;
}
.stButton>button:disabled p { color: #66726A !important; }

button[data-baseweb="tab"] {
  font-family: "IBM Plex Mono", monospace !important;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  font-size: 0.74rem !important;
  color: #8B978C !important;
}
button[data-baseweb="tab"][aria-selected="true"] {
  color: #C6F54A !important;
}
div[data-baseweb="tab-highlight"] { background-color: #C6F54A !important; }
div[data-baseweb="tab-border"] { background-color: rgba(198,245,74,0.12) !important; }

div[data-testid="stSelectbox"] > div,
div[data-testid="stTextInput"] > div,
div[data-baseweb="select"] > div,
div[data-baseweb="input"] {
  background: rgba(8,12,10,0.92) !important;
  border-color: rgba(198,245,74,0.18) !important;
}

[data-testid="stTabs"] { margin-top: 0.4rem; }

hr { border: none; border-top: 1px solid rgba(198,245,74,0.12); }

a, .stMarkdown a { color: #C6F54A; }

[data-testid="stCaption"] { color: #9AA89B !important; }
[data-testid="stCaption"] p { color: #9AA89B !important; }

[data-testid="stExpander"] {
  background: rgba(10,16,14,0.72);
  border: 1px solid rgba(198,245,74,0.12);
  border-radius: 14px;
}
[data-testid="stExpander"] summary { color: #D5E0D6 !important; }

[data-testid="stAlert"] {
  background: rgba(12,20,16,0.92) !important;
  border: 1px solid rgba(62,224,197,0.22) !important;
  color: #D5E0D6 !important;
  border-radius: 12px !important;
}

[data-testid="stSlider"] [data-baseweb="slider"] div[role="slider"] {
  background-color: #1F4A32 !important;
  border: 2px solid #C6F54A !important;
}
[data-testid="stSlider"] [data-baseweb="slider"] > div > div {
  background-color: #3F7A55 !important;
}

[data-testid="stPageLink-NavLink"] {
  color: #EAF6DC !important;
  background: rgba(26,63,42,0.55);
  border: 1px solid #3F7A55;
  border-radius: 999px;
  padding: 0.28rem 0.75rem;
}
[data-testid="stPageLink-NavLink"]:hover {
  background: rgba(36,88,58,0.75);
  color: #F4FFE8 !important;
}

[data-testid="stDataFrame"] thead tr th,
[data-testid="stDataFrame"] [role="columnheader"] {
  background: #101610 !important;
  color: #C6F54A !important;
  font-family: "IBM Plex Mono", monospace !important;
  font-size: 0.72rem !important;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

div[data-testid="stMetric"] {
  box-shadow: inset 0 1px 0 rgba(198,245,74,0.08);
}

[data-testid="stSidebar"] .stButton>button,
[data-testid="stSidebar"] .stButton>button * {
  background: linear-gradient(180deg, #24583A 0%, #1A3F2A 100%) !important;
  color: #EAF6DC !important;
}

::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-track { background: #05070A; }
::-webkit-scrollbar-thumb {
  background: #1C2618;
  border-radius: 99px;
  border: 2px solid #05070A;
}
::-webkit-scrollbar-thumb:hover { background: #3F7A55; }
</style>
"""


def apply(page_title: str = "Cornpedia", home_link: bool = True) -> None:
    icon = str(FAVICON_PATH) if FAVICON_PATH.exists() else "🧬"
    st.set_page_config(
        page_title=page_title,
        page_icon=icon,
        layout="wide",
        initial_sidebar_state="auto",
    )
    st.markdown(CSS, unsafe_allow_html=True)
    _plotly_template()
    _sidebar_shell()
    top_nav(include_home=home_link)


def go_home() -> None:
    """Leave interior pages and land on Home without carrying ?slug=."""
    try:
        st.query_params.clear()
    except Exception:
        pass
    for path in ("Home.py", "./Home.py", "app/Home.py"):
        try:
            st.switch_page(path)
            return
        except Exception:
            continue
    st.markdown(
        '<script>window.location.href="/";</script>',
        unsafe_allow_html=True,
    )


_PRIMARY_NAV = (
    ("/", "Home"),
    ("/Dossier", "Dossier"),
    ("/Catalog", "Catalog"),
    ("/Recommend", "Recommend"),
    ("/Adaptation_Map", "Map"),
)
_TOOL_NAV = (
    ("/Pedigree_Explorer", "Family tree"),
    ("/Compare", "Compare"),
    ("/Founders", "Founders"),
    ("/Hybrids", "Hybrids"),
    ("/Hybrid", "Hybrid dossier"),
    ("/Genomic_Tools", "Founder blocks"),
    ("/Export", "Export"),
    ("/About", "About"),
)


def top_nav(*, include_home: bool = True) -> None:
    """Primary jump strip — one path: look up a line, then stay in the graph."""
    links = []
    for href, label in _PRIMARY_NAV:
        if href == "/" and not include_home:
            continue
        links.append('<a href="{}" target="_self">{}</a>'.format(href, label))
    st.markdown('<div class="cp-jump">' + "".join(links) + "</div>", unsafe_allow_html=True)


def _sidebar_shell() -> None:
    mark = MARK_PATH if MARK_PATH.exists() else LOGO_PATH
    with st.sidebar:
        st.markdown('<div class="cp-brand">', unsafe_allow_html=True)
        thumb = FAVICON_PATH if FAVICON_PATH.exists() else mark
        if thumb.exists():
            st.image(str(thumb), width=72)
        st.markdown(
            '<div class="cp-brand-name">CORN<span>PEDIA</span></div>'
            '<div class="cp-brand-sub">field corn  ·  pedigree graph</div></div>',
            unsafe_allow_html=True,
        )
        lookup_box()
        bits = ['<div class="cp-side-nav">']
        for href, label in _PRIMARY_NAV:
            bits.append('<a href="{}" target="_self">{}</a>'.format(href, label))
        bits.append("</div>")
        st.markdown("".join(bits), unsafe_allow_html=True)
        with st.expander("Tools", expanded=False):
            st.markdown(
                '<div class="cp-side-tools">'
                + "".join(
                    '<a href="{}" target="_self">{}</a>'.format(h, l) for h, l in _TOOL_NAV
                )
                + "</div>",
                unsafe_allow_html=True,
            )


def home_nav() -> None:
    """Single main-column Home control (interior pages)."""
    try:
        st.page_link("Home.py", label="← Home", icon="🏠")
    except Exception:
        st.markdown(
            '<div class="cp-homebar"><a href="/" target="_self">← Home</a></div>',
            unsafe_allow_html=True,
        )


def query_slug():
    raw = st.query_params.get("slug")
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    return raw or None


def open_inbred(slug: str) -> None:
    """Navigate to a line's dossier without fighting widget state."""
    if not slug:
        return
    st.query_params["slug"] = slug
    try:
        st.query_params.pop("hybrid", None)
    except Exception:
        pass
    try:
        st.switch_page("pages/0_Dossier.py")
    except Exception:
        st.rerun()


def open_hybrid(slug: str) -> None:
    if not slug:
        return
    st.query_params["hybrid"] = slug
    try:
        st.switch_page("pages/2_Hybrid.py")
    except Exception:
        st.rerun()


def query_hybrid():
    raw = st.query_params.get("hybrid")
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    return raw or None


def lookup_box() -> None:
    """Sidebar typeahead: inbred, alias, patent/PVP number, or hybrid."""
    q = st.text_input(
        "Look up",
        placeholder="PH1V5T, B73, hybrid, patent #",
        key="cp_lookup",
    )
    if len((q or "").strip()) < 2:
        return
    from app.dbconn import get_conn
    from cornpedia.queries import search_lookup

    conn = get_conn()
    if conn is None:
        return
    hits = search_lookup(conn, q, limit=10)
    if hits.empty:
        st.caption("No matches.")
        return
    labels = []
    for rec in hits.to_dict("records"):
        extra = " · {}".format(rec["detail"]) if rec.get("detail") else ""
        labels.append("{} · {}{}".format(rec["kind"], rec["name"], extra))
    pick = st.selectbox("Matches", labels, key="cp_lookup_pick", label_visibility="collapsed")
    if st.button("Open", key="cp_lookup_go", width="stretch"):
        rec = hits.iloc[labels.index(pick)]
        if rec["kind"] == "hybrid":
            open_hybrid(rec["slug"])
        else:
            open_inbred(rec["slug"])


def is_iodent(rec: dict) -> bool:
    blob = " ".join(
        str(rec.get(k) or "") for k in ("heterotic_primary", "heterotic_group", "display_name")
    ).lower()
    return "iodent" in blob


def coverage_help(conn) -> str:
    from cornpedia.queries import coverage_stats

    return coverage_stats(conn).get("note") or ""


def _plotly_template() -> None:
    tmpl = go.layout.Template()
    tmpl.layout.paper_bgcolor = PAPER
    tmpl.layout.plot_bgcolor = PAPER
    tmpl.layout.font = dict(family="IBM Plex Mono, monospace", color=TEXT, size=12)
    tmpl.layout.title = dict(font=dict(family="Space Grotesk, sans-serif", color="#F4F7F2", size=16))
    tmpl.layout.colorway = [PHOSPHOR, CYAN, AMBER, "#FF6B3D", "#A78BFA", "#38BDF8"]
    tmpl.layout.xaxis = dict(gridcolor="rgba(198,245,74,0.08)", zerolinecolor="rgba(198,245,74,0.12)", color="#9AA89B")
    tmpl.layout.yaxis = dict(gridcolor="rgba(198,245,74,0.08)", zerolinecolor="rgba(198,245,74,0.12)", color="#9AA89B")
    tmpl.layout.legend = dict(bgcolor="rgba(0,0,0,0)", font=dict(color="#C9D4CA"))
    tmpl.layout.margin = dict(l=40, r=20, t=50, b=40)
    tmpl.layout.xaxis.automargin = True
    tmpl.layout.yaxis.automargin = True
    tmpl.layout.colorscale = dict(sequential=SEQUENTIAL)
    pio.templates["cornpedia"] = tmpl
    pio.templates.default = "cornpedia"


def chart(fig, **kwargs):
    """Draw a Plotly figure with Cornpedia's own colours and fonts."""
    kwargs.setdefault("width", "stretch")
    return st.plotly_chart(fig, theme=None, **kwargs)


# One plain-language header per database column, shared by every table.
LABELS = {
    "display_name": "inbred",
    "name": "hybrid",
    "hybrid_name": "hybrid",
    "pedigree_raw": "pedigree",
    "protection_status": "status",
    "partner_status": "partner status",
    "heterotic_primary": "group",
    "partner_het": "partner group",
    "germplasm_origin": "origin",
    "maturity_raw": "maturity",
    "maturity_rm": "RM",
    "female_name": "female",
    "male_name": "male",
    "other_parent_name": "other parent",
    "patent_no": "patent",
    "application_no": "application",
    "accession_no": "accession",
    "application_date": "filed",
    "issue_date": "issued",
    "certification_date": "certified",
    "expiration_date": "expires",
    "term_expiration_date": "term ends",
    "n_commercial_hybrids": "hybrids",
    "n_hybrids": "hybrids",
    "n_patented_progeny": "patented progeny",
    "n_patented_hybrids": "patented hybrids",
    "n_descendants": "lines",
    "mean_contribution": "mean share",
    "frac_still_protected": "still protected",
    "contribution": "expected share",
    "n_children": "progeny",
    "n_unassigned_kids": "progeny with no founder path",
    "trait_name": "trait",
    "value_num": "value",
    "value_text": "text",
    "source_kind": "source",
    "source_ref": "reference",
    "female_group": "female group",
    "male_group": "male group",
    "female_pool": "female pool",
    "male_pool": "male pool",
    "yield_bu": "yield (bu/ac)",
    "founder_pool": "pool",
}
_PERCENT = {"contribution", "mean_contribution", "frac_still_protected"}
_HIDDEN = {"id", "inbred_id", "hybrid_id", "slug", "source_id", "source_row", "method"}


def table(df, *, columns=None, **kwargs):
    """Show a query result with readable headers, percentages and no internal ids."""
    keep = [c for c in (columns or df.columns) if c in df.columns]
    if columns is None:
        keep = [
            c for c in keep
            if c not in _HIDDEN and not c.endswith("_slug") and df[c].notna().any()
        ]
    config = {}
    for col in keep:
        label = LABELS.get(col, col.replace("_", " "))
        if col in _PERCENT:
            config[col] = st.column_config.NumberColumn(label, format="percent")
        else:
            config[col] = st.column_config.Column(label)
    kwargs.setdefault("width", "stretch")
    kwargs.setdefault("hide_index", True)
    return st.dataframe(df[keep], column_config=config, **kwargs)


def kicker(text: str) -> None:
    st.markdown('<div class="cp-nav">{}</div>'.format(text), unsafe_allow_html=True)


def hero(title_html: str, lede: str, kicker_text: str = "FIELD CORN  ·  PUBLIC IP  ·  PEDIGREE GRAPH") -> None:
    left, right = st.columns([0.22, 0.78], vertical_alignment="center", gap="large")
    with left:
        mark = LOGO_PATH if LOGO_PATH.exists() else MARK_PATH
        if mark.exists():
            st.image(str(mark), width=168)
    with right:
        st.markdown(
            '<div class="cp-hero"><div class="cp-hero-inner">'
            '<div class="cp-kicker">{}</div>'
            "<h1>{}</h1><p class=\"lede\">{}</p></div></div>".format(
                kicker_text, title_html, lede
            ),
            unsafe_allow_html=True,
        )


STATUS_HELP = {
    "on-patent": "At least one utility patent is in force on the clock date.",
    "on-pvp": "A Plant Variety Protection certificate is in force.",
    "pending-pvp": "A PVP application is on file with no certificate yet.",
    "off-patent": "Every patent on file has ended, by term or unpaid fees.",
    "ex-pvp": "The PVP certificate on file has ended.",
    "never-protected": "A public line with no patent or PVP.",
    "no-record": "No patent or PVP is on file here. That does not mean the line is free to use.",
}


def badge(status: str) -> str:
    cls = "badge badge-{}".format((status or "no-record").replace(" ", "-"))
    title = STATUS_HELP.get(status or "", "")
    return '<span class="{}" title="{}">{}</span>'.format(
        html.escape(cls, quote=True), html.escape(title, quote=True),
        html.escape(status or "unknown"),
    )


def conf_badge(level: str) -> str:
    return '<span class="badge badge-{}">conf · {}</span>'.format(level, level)


def hud(label: str, value, sub: str = "") -> str:
    return (
        '<div class="hud"><div class="k">{}</div><div class="v">{}</div>'
        '<div class="s">{}</div></div>'
    ).format(label, value, sub)


FOUNDER_COLORS = {
    "B73": "#FFD60A",
    "B14": "#FF3D00",
    "B37": "#FF9F1C",
    "B74": "#F4A261",
    "PHW52": "#C6F54A",
    "PHG39": "#39FF14",
    "PHJ40": "#A8FF60",
    "LH132": "#E6FF4D",
    "A632": "#FFE08A",
    "A634": "#FFC857",
    "PHG29": "#5CE1E6",
    "PHP02": "#00F0FF",
    "PH207": "#00B8A9",
    "PHG47": "#B388FF",
    "PHZ51": "#3D5AFE",
    "PHR03": "#FF2E93",
    "Mo17": "#4FC3F7",
    "C103": "#1565C0",
    "Oh43": "#CE93D8",
    "Oh7": "#8E24AA",
    "Oh07": "#8E24AA",
    "LH82": "#FF6E40",
    "LH195": "#F9E79F",
    "LH244": "#F5B041",
    "LH119": "#DC7633",
    "PB80": "#EDBB99",
    "207": "#00B8A9",
    "LH51": "#F1948A",
    "LH59": "#E74C3C",
    "LH123": "#AF7AC5",
    "LH123HT": "#9B59B6",
    "LH185": "#5DADE2",
    "LH38": "#48C9B0",
    "PHR25": "#F5B7B1",
    "PA2121": "#FF8A00",
    "M37AZ-25": "#FF6D00",
    "BA208": "#FFB300",
    "M3ZN-1": "#FF9100",
    "PZ7012": "#FFC400",
}


def admixture_chip(pool, admixture, ss_frac=None, nss_frac=None) -> str:
    """Opposite-pool parentage chip: NSS line with B14 blood → SS admixture."""
    if admixture is None:
        return ""
    try:
        val = float(admixture)
    except (TypeError, ValueError):
        return ""
    opp = "NSS" if pool == "SS" else "SS" if pool == "NSS" else "opp"
    # Badge colours: green for little opposite-pool ancestry, red for a lot.
    level = "low" if val >= 0.15 else "medium" if val >= 0.05 else "high"
    title = "Expected nuclear fraction from the opposing heterotic pool"
    extra = ""
    if ss_frac is not None and nss_frac is not None:
        extra = " (SS {:.0%} · NSS {:.0%})".format(float(ss_frac or 0), float(nss_frac or 0))
    return (
        '<span class="badge badge-{}" title="{}">admix · {:.0%} {}{}</span>'
    ).format(level, title, val, opp, extra)


def pair_card_html(card: dict) -> str:
    """Inspectable lab-note card for a scored hybrid pair."""
    conf = card.get("confidence") or 0
    level = "high" if conf >= 0.55 else "medium" if conf >= 0.35 else "low"
    terms = card.get("terms") or {}
    term_html = "".join(
        "<span>{} <b>{:.2f}</b></span>".format(k.replace("_", " "), terms[k])
        for k in ("pool_founder", "rm_nick", "relatives", "fto_role", "kinship_comp", "trait_fit")
        if k in terms
    )
    kind = ""
    if card.get("proven"):
        kind = '<span class="badge badge-off-patent">proven hybrid</span> '
    elif card.get("speculative"):
        kind = '<span class="badge badge-pending-pvp">speculative</span> '
    return (
        '<div class="labnote"><div class="cross">{}{}  ×  {}  {}'
        '<span class="muted">  ·  score {:.2f}</span></div>'
        '<p class="muted">{}</p><div class="terms">{}</div></div>'
    ).format(
        kind,
        html.escape(str(card.get("female") or card.get("focal"))),
        html.escape(str(card.get("male") or card.get("partner"))),
        conf_badge(level),
        float(card.get("score") or 0),
        html.escape(card.get("rationale") or ""),
        term_html,
    )


def founder_bar(shares, residual_label: str = "unassigned") -> str:
    """Stacked founder-blood bar. shares: iterable of {founder, contribution, pool?}."""
    rows = []
    for rec in shares:
        if hasattr(rec, "keys"):
            rec = dict(rec)
        name = rec.get("founder") or rec.get("display_name") or "?"
        val = float(rec.get("contribution") or 0)
        if val <= 0:
            continue
        rows.append((name, val, rec.get("pool") or ""))
    if not rows:
        return (
            '<div class="founder-blood"><div class="label">founder blood</div>'
            '<p class="muted" style="margin:0">No founder path reconstructed.</p></div>'
        )
    total = sum(v for _, v, _ in rows)
    residual = max(0.0, 1.0 - total)
    segs = []
    legs = []
    for name, val, pool in rows:
        color = FOUNDER_COLORS.get(name, "#3EE0C5" if pool == "NSS" else "#C6F54A")
        pct = 100.0 * val
        segs.append(
            '<div class="seg" style="width:{:.2f}%;background:{}" title="{} {:.1%}"></div>'.format(
                pct, color, html.escape(name, quote=True), val
            )
        )
        legs.append(
            '<span class="leg"><span class="dot" style="background:{}"></span>{} {:.0%}</span>'.format(
                color, html.escape(name), val
            )
        )
    if residual >= 0.02:
        segs.append(
            '<div class="seg" style="width:{:.2f}%;background:#2A312C" title="{} {:.1%}"></div>'.format(
                100.0 * residual, residual_label, residual
            )
        )
        legs.append(
            '<span class="leg"><span class="dot" style="background:#2A312C"></span>{} {:.0%}</span>'.format(
                residual_label, residual
            )
        )
    return (
        '<div class="founder-blood"><div class="label">founder blood</div>'
        '<div class="track">{}</div><div class="legend">{}</div></div>'
    ).format("".join(segs), "".join(legs))


def disclaimer() -> None:
    st.markdown(
        '<div class="disclaimer">SIGNAL DISCLAIMER — Predictions, haplotype complementarity, '
        "and adaptation surfaces are <b>illustrative public-data models</b>. They are not official "
        "variety recommendations. Every metric carries source + as-of provenance.</div>",
        unsafe_allow_html=True,
    )
