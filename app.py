"""Streamlit interface for the Daily Plan Decider.

Run from the project folder:   streamlit run app.py
The planner, learner and Gemini code are reused unchanged from the `planner` package.
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import os

import altair as alt
import pandas as pd
import streamlit as st

from planner import llm
from planner import viewmodel as vm
from planner.config import fmt
from planner.learner import NEUTRAL, learned_peak, load_state, save_state, update_estimates
from planner.models import Profile, Task
from planner.replan import apply_operations

st.set_page_config(page_title="Daily Plan Decider", page_icon="🗓️", layout="wide")
ss = st.session_state

COLORS = vm.TYPE_COLORS
ACCENT = "#4F46E5"
DEFAULTS = {"tasks_rows": [], "blocks_rows": [], "editor_version": 0, "result": None,
            "explanation": None, "explain_error": None, "saved_msg": None,
            "pending_change": None, "change_msg": None, "replan_after": False, "change_text": "",
            "live_tasks": [], "live_blocks": [],
            "wake": dt.time(7, 0), "sleep": dt.time(23, 0),
            "peak_start": dt.time(9, 0), "peak_end": dt.time(12, 0)}
for _key, _value in DEFAULTS.items():
    ss.setdefault(_key, _value)

# ----------------------------------------------------------------------- style
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap');

:root {
  --indigo-50: #EEF2FF;  --indigo-100: #E0E7FF; --indigo-200: #C7D2FE; --indigo-300: #A5B4FC;
  --indigo-400: #818CF8; --indigo-500: #6366F1; --indigo-600: #4F46E5; --indigo-700: #4338CA;
  --indigo-900: #312E81; --ink: #1E1B4B; --muted: #64748B;
  --violet: #7C3AED;
  --grad: linear-gradient(135deg, #4F46E5 0%, #7C3AED 100%);
  --card-shadow: 0 1px 2px rgba(30,27,75,.05), 0 14px 34px -16px rgba(79,70,229,.28);
}

/* ---------- page ---------- */
html, body, .stApp, .stApp button, .stApp input, .stApp textarea, .stApp label {
  font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif; }
.stApp {
  background:
    radial-gradient(1100px 480px at 8% -8%, rgba(129,140,248,.30) 0%, transparent 62%),
    radial-gradient(900px 420px at 100% 0%, rgba(167,139,250,.22) 0%, transparent 58%),
    #F7F8FD;
}
header[data-testid="stHeader"] { background: transparent; }
.block-container { padding-top: 2.4rem; padding-bottom: 4rem; max-width: 1180px; }

/* ---------- hero ---------- */
.eyebrow { display: inline-flex; align-items: center; gap: .5rem; padding: .32rem .85rem; border-radius: 999px;
           background: rgba(255,255,255,.85); border: 1px solid var(--indigo-200); color: var(--indigo-700);
           font-size: .74rem; font-weight: 700; letter-spacing: .08em; text-transform: uppercase;
           box-shadow: 0 4px 14px -8px rgba(79,70,229,.5); }
.eyebrow .live { width: .5rem; height: .5rem; border-radius: 50%; background: #22C55E;
                 box-shadow: 0 0 0 0 rgba(34,197,94,.55); animation: pulse 2.2s infinite; }
@keyframes pulse { 70% { box-shadow: 0 0 0 7px rgba(34,197,94,0); } 100% { box-shadow: 0 0 0 0 rgba(34,197,94,0); } }
h1 { font-family: 'Plus Jakarta Sans', 'Inter', sans-serif !important; font-weight: 800 !important;
     font-size: 3rem !important; letter-spacing: -0.035em !important; line-height: 1.1 !important;
     padding: .5rem 0 0 0 !important;
     background: linear-gradient(90deg, #312E81 0%, #4F46E5 48%, #7C3AED 100%);
     -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; }
.subtitle { margin: .1rem 0 1.6rem 0; font-size: 1.08rem; color: var(--muted); max-width: 46rem; line-height: 1.55; }

/* ---------- cards ---------- */
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .step),
[data-testid="stVerticalBlockBorderWrapper"]:has(.step) {
  background: rgba(255,255,255,.88); border: 1px solid rgba(99,102,241,.16) !important; border-radius: 22px !important;
  box-shadow: var(--card-shadow); backdrop-filter: blur(10px); padding: 1.1rem 1.25rem 1.25rem 1.25rem;
  transition: box-shadow .25s ease, border-color .25s ease; animation: rise .5s ease both; }
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .step):hover,
[data-testid="stVerticalBlockBorderWrapper"]:has(.step):hover {
  border-color: rgba(99,102,241,.34) !important;
  box-shadow: 0 2px 4px rgba(30,27,75,.06), 0 22px 44px -18px rgba(79,70,229,.38); }
@keyframes rise { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: none; } }

.step { display: flex; align-items: center; gap: .7rem; font-family: 'Plus Jakarta Sans', 'Inter', sans-serif;
        font-weight: 700; font-size: 1.12rem; color: var(--ink); margin-bottom: .6rem; }
.step .badge { display: inline-flex; align-items: center; justify-content: center; width: 1.9rem; height: 1.9rem;
               border-radius: 50%; background: var(--grad); color: #fff; font-size: .88rem; font-weight: 800;
               box-shadow: 0 6px 14px -4px rgba(79,70,229,.6); }

/* ---------- buttons ---------- */
.stButton > button, .stFormSubmitButton > button {
  border-radius: 999px; padding: .5rem 1.25rem; font-weight: 600; letter-spacing: .005em;
  background: #fff; color: var(--indigo-700); border: 1px solid var(--indigo-200);
  box-shadow: 0 1px 2px rgba(30,27,75,.06);
  transition: transform .18s ease, box-shadow .18s ease, background .18s ease, border-color .18s ease; }
.stButton > button p, .stFormSubmitButton > button p { color: inherit; font-weight: 600; }
.stButton > button:hover:not(:disabled), .stFormSubmitButton > button:hover:not(:disabled) {
  transform: translateY(-2px); background: var(--indigo-50); border-color: var(--indigo-400); color: var(--indigo-700);
  box-shadow: 0 10px 22px -10px rgba(79,70,229,.55); }
.stButton > button:active:not(:disabled), .stFormSubmitButton > button:active:not(:disabled) {
  transform: translateY(0) scale(.97); box-shadow: 0 2px 6px -2px rgba(79,70,229,.4); }
.stButton > button:focus-visible { outline: 3px solid rgba(99,102,241,.35); outline-offset: 2px; }
.stButton > button:disabled { opacity: .45; }
[data-testid="stColumn"] .stButton button { padding-left: .5rem; padding-right: .5rem; }
.stButton button, .stButton button * { white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }
button[kind="primary"], button[data-testid="stBaseButton-primary"], .stFormSubmitButton > button[kind="primary"] {
  background: var(--grad) !important; color: #fff !important; border: none !important;
  box-shadow: 0 10px 24px -10px rgba(79,70,229,.75), inset 0 1px 0 rgba(255,255,255,.25); }
button[kind="primary"]:hover:not(:disabled), button[data-testid="stBaseButton-primary"]:hover:not(:disabled) {
  background: var(--grad) !important; color: #fff !important; filter: brightness(1.08) saturate(1.05);
  box-shadow: 0 16px 30px -12px rgba(79,70,229,.85); }
button[kind="primary"] p, button[data-testid="stBaseButton-primary"] p { color: #fff !important; }

/* ---------- tabs as a pill switch ---------- */
.stTabs [role="tablist"] { gap: .25rem; padding: .3rem; width: fit-content; border-radius: 999px; border-bottom: none;
                           background: rgba(99,102,241,.10); border: 1px solid rgba(99,102,241,.12); }
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"],
.stTabs [data-testid="stTab"] > div:not([data-testid]) { display: none !important; }
.stTabs [role="tab"] { border-radius: 999px; padding: .45rem 1.25rem; height: auto; color: var(--muted); cursor: pointer;
                       font-weight: 600; transition: all .2s ease; margin: 0; }
.stTabs [role="tab"] p { font-weight: 600; font-size: .95rem; color: inherit; }
.stTabs [role="tab"]:hover { color: var(--indigo-700); background: rgba(255,255,255,.55); }
.stTabs [role="tab"][aria-selected="true"] { background: #fff; color: var(--indigo-700);
                                             box-shadow: 0 4px 12px -4px rgba(79,70,229,.45); }
.stTabs [role="tabpanel"] { padding-top: 1.1rem; }

/* ---------- metrics ---------- */
[data-testid="stMetric"] { background: linear-gradient(160deg, #FFFFFF 0%, var(--indigo-50) 100%);
                           border: 1px solid rgba(99,102,241,.18); border-radius: 18px; padding: 16px 20px;
                           box-shadow: 0 8px 22px -14px rgba(79,70,229,.5); transition: transform .2s ease; }
[data-testid="stMetric"]:hover { transform: translateY(-3px); }
[data-testid="stMetricLabel"] p { text-transform: uppercase; letter-spacing: .07em; font-size: .72rem !important;
                                  font-weight: 700; color: var(--muted); }
[data-testid="stMetricValue"] { font-family: 'Plus Jakarta Sans', 'Inter', sans-serif; font-weight: 800;
                                color: var(--indigo-900); letter-spacing: -.02em; }

.ubar { height: .55rem; border-radius: 999px; background: rgba(99,102,241,.14); overflow: hidden; margin: .9rem 0 .25rem 0; }
.ubar > div { height: 100%; border-radius: 999px; background: linear-gradient(90deg, #818CF8, #4F46E5 60%, #7C3AED);
              animation: grow .9s cubic-bezier(.2,.8,.2,1) both; transform-origin: left; }
@keyframes grow { from { transform: scaleX(0); } to { transform: scaleX(1); } }
.ulabel { display: flex; justify-content: space-between; font-size: .82rem; color: var(--muted); margin-bottom: .8rem; }
.ulabel b { color: var(--indigo-700); }

/* ---------- agenda ---------- */
.agenda { display: flex; flex-direction: column; gap: .55rem; }
.agenda-row { display: flex; align-items: center; gap: .85rem; padding: .75rem 1.05rem; border-radius: 14px;
              background: #fff; border: 1px solid rgba(99,102,241,.14); border-left: 4px solid var(--c, var(--indigo-500));
              box-shadow: 0 2px 8px -4px rgba(30,27,75,.12);
              transition: transform .18s ease, box-shadow .18s ease; }
.agenda-row:hover { transform: translateX(5px); box-shadow: 0 12px 24px -12px rgba(79,70,229,.4); }
.agenda-time { font-variant-numeric: tabular-nums; font-weight: 700; min-width: 7.8rem; color: var(--ink); }
.agenda-dot { width: .6rem; height: .6rem; border-radius: 50%; flex: none; background: var(--c); }
.agenda-name { flex: 1; font-weight: 500; color: var(--ink); }
.agenda-dur { font-size: .8rem; color: var(--muted); font-variant-numeric: tabular-nums; }
.pill { padding: .2rem .75rem; border-radius: 999px; font-size: .75rem; font-weight: 700; letter-spacing: .03em; }

/* ---------- callouts ---------- */
.why { border-left: 4px solid var(--indigo-500); background: linear-gradient(90deg, rgba(99,102,241,.11), rgba(124,58,237,.05));
       padding: 1rem 1.25rem; border-radius: 0 14px 14px 0; line-height: 1.6; color: var(--ink); margin-top: .6rem; }
.chip { display: inline-block; padding: .28rem .85rem; border-radius: 999px; font-size: .85rem; font-weight: 600;
        background: rgba(251,191,36,.24); color: #92400E; border: 1px solid rgba(245,158,11,.35); }
.note { border: 1px solid rgba(99,102,241,.32); background: rgba(99,102,241,.08); border-radius: 14px;
        padding: .75rem .95rem; font-size: .9rem; margin: .5rem 0 .7rem 0; color: var(--ink); }
.empty { border: 2px dashed rgba(99,102,241,.35); background: rgba(99,102,241,.04); border-radius: 18px;
         padding: 2.4rem 1rem; text-align: center; color: var(--muted); line-height: 1.6; }
.empty b { color: var(--ink); font-size: 1.05rem; }
.empty .ico { font-size: 2.2rem; display: block; margin-bottom: .4rem; animation: float 3.2s ease-in-out infinite; }
@keyframes float { 50% { transform: translateY(-6px); } }
.quick-label { font-size: .75rem; font-weight: 700; letter-spacing: .08em; text-transform: uppercase;
               color: var(--muted); margin: .2rem 0 .35rem 0; }
.legend { display: flex; gap: 1rem; font-size: .85rem; opacity: .85; margin-top: .3rem; }
.legend span::before { content: ""; display: inline-block; width: .7rem; height: .7rem; border-radius: 50%;
                       margin-right: .35rem; vertical-align: -1px; background: var(--c); }

/* ---------- inputs ---------- */
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div { border-radius: 12px !important; }
[data-baseweb="input"]:focus-within, [data-baseweb="textarea"]:focus-within {
  border-color: var(--indigo-500) !important; box-shadow: 0 0 0 3px rgba(99,102,241,.22) !important; }
[data-testid="stDataFrame"], [data-testid="stDataEditor"] { border-radius: 14px; overflow: hidden;
                                                            border: 1px solid rgba(99,102,241,.16); }
[data-testid="stExpander"] { border-radius: 14px; border-color: rgba(99,102,241,.2); background: rgba(255,255,255,.6); }
[data-testid="stAlert"] { border-radius: 14px; }

/* ---------- rating radios as pills (new and old Streamlit DOM) ---------- */
[data-testid="stRadioGroup"], [data-testid="stRadio"] [role="radiogroup"] { gap: .45rem; }
[data-testid="stRadioOption"], [data-testid="stRadio"] label[data-baseweb="radio"] {
  padding: .3rem 1rem; border-radius: 999px; margin: 0; background: #fff; border: 1px solid var(--indigo-200);
  cursor: pointer; transition: all .15s ease; }
[data-testid="stRadioOption"] > div > div:not([data-testid]),
[data-testid="stRadio"] label[data-baseweb="radio"] > div:first-child { display: none; }
[data-testid="stRadioOption"] > div, [data-testid="stRadioOption"] p { margin: 0; }
[data-testid="stRadioOption"]:hover, [data-testid="stRadio"] label[data-baseweb="radio"]:hover {
  border-color: var(--indigo-400); background: var(--indigo-50); transform: translateY(-1px); }
[data-testid="stRadioOption"]:has(input:checked), [data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) {
  background: var(--grad); border-color: transparent; box-shadow: 0 8px 16px -8px rgba(79,70,229,.7); }
[data-testid="stRadioOption"]:has(input:checked) *, [data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) * {
  color: #fff !important; font-weight: 700; }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] {
  background: radial-gradient(420px 320px at 0% 0%, rgba(129,140,248,.45), transparent 70%),
              radial-gradient(380px 380px at 110% 75%, rgba(124,58,237,.45), transparent 70%),
              linear-gradient(175deg, #312E81 0%, #1E1B4B 100%);
  border-right: none; box-shadow: 12px 0 34px -22px rgba(30,27,75,.7); }
[data-testid="stSidebar"] :is(label, label p, [data-testid="stCaptionContainer"] p, button[data-testid="stBaseButton-headerNoPadding"], [data-testid="stIconMaterial"]) {
  color: #C7D2FE !important; }
.side-title { font-family: 'Plus Jakarta Sans', 'Inter', sans-serif; font-weight: 800; font-size: 1.5rem;
              color: #fff; letter-spacing: -.02em; }
.side-sec { font-weight: 700; font-size: .98rem; color: #fff; margin-top: .4rem; }
.dial { text-align: center; color: #C7D2FE; font-size: .82rem; }
.dial img { width: 100%; max-width: 230px; display: block; margin: 0 auto .4rem auto; }
.dial span::before { content: ""; display: inline-block; width: .6rem; height: .6rem; border-radius: 50%;
                     background: var(--c); margin: 0 .35rem 0 .7rem; }
[data-testid="stSidebar"] :is([data-baseweb="select"] > div, [data-testid="stTimeInput"] [data-baseweb="input"],
  [data-testid="stTextInput"] [data-baseweb="input"]) {
  background: rgba(255,255,255,.10) !important; border: 1px solid rgba(199,210,254,.25) !important; }
[data-testid="stSidebar"] :is([data-testid="stTimeInput"], [data-testid="stTextInput"]) :is(input, div, svg) {
  color: #fff; background-color: transparent; }
[data-testid="stSidebar"] [data-testid="stTimeInput"] :is(div:has(> input), div:has(> [role="group"]), [role="group"]) {
  background: rgba(255,255,255,.12) !important; border-color: rgba(199,210,254,.3) !important; border-radius: 12px; }
[data-testid="stSidebar"] [data-testid="stTimeInput"] :is(input, span, [role="spinbutton"]) {
  color: #fff !important; -webkit-text-fill-color: #fff; opacity: 1; }
[data-testid="stSidebar"] [data-baseweb="select"] > div:hover { border-color: #A5B4FC !important; }
[data-testid="stSidebar"] [data-testid="stExpander"] { background: rgba(255,255,255,.07); border-color: rgba(199,210,254,.2); }
[data-testid="stSidebar"] [data-testid="stExpander"] summary p { color: #E0E7FF; }
[data-testid="stSidebar"] .note { background: rgba(255,255,255,.09); border-color: rgba(199,210,254,.25); color: #E0E7FF; }
[data-testid="stSidebar"] .stButton > button { width: 100%; }

@media (prefers-reduced-motion: reduce) { * { animation: none !important; transition: none !important; } }
@media (max-width: 640px) { h1 { font-size: 2.2rem !important; } .agenda-dur { display: none; } }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


def step(number: int, text: str) -> None:
    st.markdown(f'<div class="step"><span class="badge">{number}</span>{html.escape(text)}</div>',
                unsafe_allow_html=True)


# ------------------------------------------------------------------ callbacks
def load_example() -> None:
    tasks, blocks = vm.example_day()
    ss.tasks_rows, ss.blocks_rows = vm.tasks_to_rows(tasks), vm.blocks_to_rows(blocks)
    ss.editor_version += 1          # a new editor key makes the tables show the new rows
    ss.result = None
    ss.pending_change, ss.change_msg = None, None


def clear_all() -> None:
    ss.tasks_rows, ss.blocks_rows = [], []
    ss.editor_version += 1
    ss.result = None
    ss.pending_change, ss.change_msg = None, None


def apply_change() -> None:
    """Apply the confirmed change request: update the tables and the day settings, then re-plan."""
    pend = ss.pending_change
    if not pend:
        return
    p = pend["profile"]
    ss.tasks_rows, ss.blocks_rows = vm.tasks_to_rows(pend["tasks"]), vm.blocks_to_rows(pend["blocks"])
    ss.wake, ss.sleep = vm.to_time(p.wake), vm.to_time(p.sleep % 1440)
    ss.peak_start, ss.peak_end = vm.to_time(p.peak_start), vm.to_time(p.peak_end % 1440)
    ss.editor_version += 1
    ss.change_msg = "Applied: " + "; ".join(m for m in pend["msgs"] if not m.startswith("(ignored)"))
    ss.pending_change = None
    ss.change_text = ""
    ss.replan_after = True


def cancel_change() -> None:
    ss.pending_change = None


QUICK_ADD = [("Study", 90, "hard", None, ":material/menu_book:"), ("Focus", 120, "hard", "morning", ":material/bolt:"),
             ("Emails", 30, "light", None, ":material/mail:"), ("Workout", 60, "light", "evening", ":material/fitness_center:"),
             ("Walk", 20, "light", None, ":material/directions_walk:")]


def quick_add(name: str, minutes: int, kind: str, prefers: str | None) -> None:
    """Append a ready-made task to the table, keeping whatever the person already typed there."""
    ss.tasks_rows = vm.tasks_to_rows(list(ss.live_tasks) + [Task(name, minutes, kind, None, prefers, 2)])
    ss.blocks_rows = vm.blocks_to_rows(list(ss.live_blocks))
    ss.editor_version += 1


def day_dial(wake: int, sleep: int, ps: int, pe: int) -> str:
    """A 24-hour clock face: the arc you are awake, with the peak focus hours in gold."""
    def arc(start: int, end: int, color: str, width: int) -> str:
        length = max(end - start, 0) / 1440 * 100
        return (f'<circle cx="100" cy="100" r="78" fill="none" stroke="{color}" stroke-width="{width}" '
                f'stroke-linecap="round" pathLength="100" stroke-dasharray="{length:.2f} 100" '
                f'transform="rotate({start / 4 - 90:.1f} 100 100)"/>')

    def label(x: int, y: int, text: str, size: int = 11, color: str = "#A5B4FC") -> str:
        return (f'<text x="{x}" y="{y}" text-anchor="middle" font-family="sans-serif" font-size="{size}" '
                f'fill="{color}">{text}</text>')

    awake = max(sleep - wake, 0)
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">'
           '<circle cx="100" cy="100" r="78" fill="none" stroke="#ffffff" stroke-opacity=".10" stroke-width="14"/>'
           + arc(wake, sleep, "#818CF8", 14) + arc(ps, pe, "#FBBF24", 14)
           + label(100, 40, "00") + label(162, 104, "06") + label(100, 168, "12") + label(38, 104, "18")
           + label(100, 101, f"{awake // 60}h {awake % 60:02d}m", 24, "#ffffff")
           + label(100, 119, "awake") + '</svg>')
    data = base64.b64encode(svg.encode()).decode()
    return (f'<div class="dial"><img alt="24-hour view of your day" src="data:image/svg+xml;base64,{data}">'
            '<span style="--c:#818CF8">Awake</span><span style="--c:#FBBF24">Peak focus</span></div>')


def use_suggestion(window: tuple[int, int]) -> None:
    ss.peak_start, ss.peak_end = vm.to_time(window[0]), vm.to_time(window[1] % 1440)


def show_chart(chart: alt.Chart) -> None:
    try:
        st.altair_chart(chart, width="stretch")
    except TypeError:                # older Streamlit versions
        st.altair_chart(chart, use_container_width=True)


# ---------------------------------------------------------------------- charts
def timeline_chart(result: dict) -> alt.Chart:
    """Horizontal timeline: one rounded bar per item, its time range at the end, peak hours shaded."""
    p = result["profile"]
    df = pd.DataFrame(result["rows"])
    df["Start"], df["End"] = df["start"] / 60, df["end"] / 60
    scale = alt.Scale(domain=[p.wake / 60, p.sleep / 60], nice=False)
    axis = alt.Axis(tickMinStep=1, grid=True, gridColor="#6366F11F", domain=False, ticks=False, labelColor="#64748B",
                    labelExpr="(datum.value < 10 ? '0' : '') + datum.value + ':00'")
    y = alt.Y("Item:N", sort=list(df["Item"]), title=None, axis=alt.Axis(domain=False, ticks=False, labelLimit=240, labelColor="#1E1B4B", labelFontWeight=500))
    bars = alt.Chart(df).mark_bar(cornerRadius=7, size=26).encode(
        x=alt.X("Start:Q", scale=scale, axis=axis, title=None), x2="End:Q", y=y,
        color=alt.Color("Type:N", legend=alt.Legend(title=None, orient="bottom", symbolType="circle"),
                        scale=alt.Scale(domain=list(COLORS), range=list(COLORS.values()))),
        tooltip=["Item", "Type", "Time"])
    labels = alt.Chart(df).mark_text(align="left", dx=7, fontSize=11, color="#64748B").encode(
        x=alt.X("End:Q", scale=scale, axis=axis, title=None), y=y, text="Time:N")
    peak = pd.DataFrame({"Start": [p.peak_start / 60], "End": [p.peak_end / 60], "Label": ["Peak hours"]})
    band = alt.Chart(peak).mark_rect(opacity=0.18, color="#FBBF24").encode(
        x=alt.X("Start:Q", scale=scale, axis=axis, title=None), x2="End:Q")
    band_label = alt.Chart(peak).mark_text(align="left", baseline="bottom", dx=2, dy=-4, fontSize=11,
                                           fontWeight="bold", color="#B45309").encode(
        x=alt.X("Start:Q", scale=scale, axis=axis, title=None), y=alt.value(0), text="Label:N")
    return (alt.layer(band, bars, labels, band_label)
            .properties(height=alt.Step(42), padding={"left": 5, "right": 70, "top": 22, "bottom": 5})
            .configure(font="Inter, sans-serif", background="rgba(0,0,0,0)", view={"stroke": None}))


def learned_chart(est: dict, cnt: dict) -> alt.Chart:
    hours = sorted(est, key=int)
    df = pd.DataFrame({"Hour": [f"{int(h):02d}:00" for h in hours],
                       "Estimate": [est[h] for h in hours],
                       "Ratings": [cnt.get(h, 1) for h in hours]})
    bars = alt.Chart(df).mark_bar(cornerRadiusTopLeft=8, cornerRadiusTopRight=8, color=ACCENT).encode(
        x=alt.X("Hour:N", sort=list(df["Hour"]), title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("Estimate:Q", scale=alt.Scale(domain=[0, 5]), title="Estimated productivity (1-5)"),
        tooltip=["Hour", "Estimate", "Ratings"])
    neutral = alt.Chart(pd.DataFrame({"y": [NEUTRAL]})).mark_rule(strokeDash=[5, 4], color="#A5B4FC").encode(y="y:Q")
    return alt.layer(bars, neutral).properties(height=240).configure(font="Inter, sans-serif", background="rgba(0,0,0,0)", view={"stroke": None})


# --------------------------------------------------------------------- sidebar
state = load_state()
with st.sidebar:
    st.markdown('<div class="side-title">Your day</div>', unsafe_allow_html=True)
    dial = st.empty()                # filled below, once the times are known
    a, b = st.columns(2)
    wake = a.time_input(":material/wb_sunny: Wake up", key="wake", step=900)
    sleep = b.time_input(":material/bedtime: Go to bed", key="sleep", step=900)
    st.markdown('<div class="side-sec">Peak focus</div>', unsafe_allow_html=True)
    c, d = st.columns(2)
    peak_start = c.time_input("Peak starts", key="peak_start", step=900)
    peak_end = d.time_input("Peak ends", key="peak_end", step=900)

    w, sl = vm.to_minutes(wake), vm.to_minutes(sleep) or 24 * 60        # 00:00 = midnight tonight
    ps, pe = vm.to_minutes(peak_start), vm.to_minutes(peak_end) or 24 * 60
    order_ok = w < sl and ps < pe
    profile_ok = order_ok and ps < sl and pe > w          # at least part of the peak is while awake
    profile = Profile(w, sl, ps, pe)
    dial.markdown(day_dial(w, sl, ps, pe), unsafe_allow_html=True)
    if not order_ok:
        st.error("Wake must be before sleep, and the peak must start before it ends.")
    else:
        if not profile_ok:
            st.error("Your peak hours are completely outside your awake time. Move them to plan your day.")
        elif ps < w or pe > sl:
            st.warning("Part of your peak is while you're asleep. Only the awake part will be used.")
        length = state.get("peak_len", 180)
        suggest = learned_peak(state, w, sl, length)
        best = learned_peak(state, w, sl, length, explore=False)
        if suggest:
            if best and best != suggest:
                msg = (f"<b>Suggested peak: {fmt(suggest[0])}-{fmt(suggest[1])}</b> (trying new hours to learn more). "
                       f"Best known: {fmt(best[0])}-{fmt(best[1])}.")
            else:
                msg = f"<b>Learned peak hours: {fmt(suggest[0])}-{fmt(suggest[1])}</b>, from your feedback."
            st.markdown(f'<div class="note">{msg}</div>', unsafe_allow_html=True)
            st.button("Use suggested peak hours", on_click=use_suggestion, args=(suggest,),
                      icon=":material/lightbulb:")

    with st.expander("🔑 Gemini API key (optional)"):
        api_key = st.text_input("API key", type="password", label_visibility="collapsed",
                                placeholder="Paste your key here",
                                help="Only kept in memory while this app runs. You can also set GEMINI_API_KEY.")
        if api_key:
            os.environ["GEMINI_API_KEY"] = api_key.strip()
    st.caption("✨ AI features are on" if llm.available() else "AI features are off. The forms still work.")

st.markdown(f'<span class="eyebrow"><span class="live"></span>{dt.date.today().strftime("%A, %d %B")}'
            ' &nbsp;·&nbsp; Smart planner</span>', unsafe_allow_html=True)
st.title("Daily Plan Decider")
st.markdown('<p class="subtitle">Tell it about your day. It plans around your best focus hours, '
            'then learns from your feedback.</p>', unsafe_allow_html=True)
tab_plan, tab_feedback = st.tabs(["📅 Plan", "⭐ Feedback"])

# ------------------------------------------------------------------- plan tab
with tab_plan:
    with st.container(border=True):
        step(1, "Describe your day (optional, uses AI)")
        text = st.text_area("Your day", key="day_text", label_visibility="collapsed", height=90,
                            placeholder="Lecture 9 to 10:30, study graph theory 2h before 6pm, gym in the evening")
        ai_col, hint_col = st.columns([1, 3])
        ask_ai = ai_col.button("Understand with AI", disabled=not llm.available(), icon=":material/auto_awesome:")
        if not llm.available():
            hint_col.caption("Paste a Gemini API key in the sidebar to use this box, or fill in the tables below.")
        if ask_ai:
            if not text.strip():
                st.warning("Type a description first.")
            else:
                with st.spinner("Asking Gemini..."):
                    try:
                        new_tasks, new_blocks = llm.parse_day(text)
                    except llm.LLMError as e:
                        st.error(f"The AI could not help: {e} Use the tables below instead.")
                    else:
                        if not new_tasks and not new_blocks:
                            st.warning("No tasks or commitments found. Try rephrasing, or use the tables below.")
                        else:
                            ss.tasks_rows = vm.tasks_to_rows(new_tasks)
                            ss.blocks_rows = vm.blocks_to_rows(new_blocks)
                            ss.editor_version += 1
                            ss.result = None
                            ss.pending_change, ss.change_msg = None, None
                            st.success(f"Understood {len(new_tasks)} task(s) and {len(new_blocks)} "
                                       "commitment(s). Check the tables below, then plan.")

    with st.container(border=True):
        step(2, "Review your tasks and fixed commitments")
        st.markdown('<div class="quick-label">Quick add</div>', unsafe_allow_html=True)
        for col, (q_name, q_min, q_kind, q_pref, q_icon) in zip(st.columns(len(QUICK_ADD) + 1), QUICK_ADD):
            col.button(f"{q_name} {q_min}m", key=f"quick_{q_name}", on_click=quick_add, icon=q_icon,
                       args=(q_name, q_min, q_kind, q_pref), help=f"Add '{q_name}' ({q_min} min, {q_kind})")
        left, right = st.columns([3, 2], gap="large")
        with left:
            st.caption("**Tasks** - things to do at a time the agent chooses")
            task_df = st.data_editor(
                pd.DataFrame(ss.tasks_rows, columns=vm.TASK_COLS), key=f"tasks_{ss.editor_version}",
                num_rows="dynamic", hide_index=True,
                column_config={
                    "Task": st.column_config.TextColumn("Task", required=True),
                    "Minutes": st.column_config.NumberColumn("Minutes", min_value=5, max_value=900, step=5, format="%d"),
                    "Type": st.column_config.SelectboxColumn("Type", options=["hard", "light"], default="light"),
                    "Deadline": st.column_config.TimeColumn("Done by", format="HH:mm", step=900),
                    "Prefers": st.column_config.SelectboxColumn("Prefers", options=["morning", "afternoon", "evening"]),
                    "Priority": st.column_config.SelectboxColumn("Priority", options=["low", "normal", "high"],
                                                                 default="normal"),
                })
        with right:
            st.caption("**Fixed commitments** - classes, appointments (the agent plans around them)")
            block_df = st.data_editor(
                pd.DataFrame(ss.blocks_rows, columns=vm.BLOCK_COLS), key=f"blocks_{ss.editor_version}",
                num_rows="dynamic", hide_index=True,
                column_config={
                    "Commitment": st.column_config.TextColumn("Commitment", required=True),
                    "Start": st.column_config.TimeColumn("Start", format="HH:mm", step=900, required=True),
                    "End": st.column_config.TimeColumn("End", format="HH:mm", step=900, required=True),
                })

        tasks, task_errors = vm.rows_to_tasks(task_df.to_dict("records"))
        blocks, block_errors = vm.rows_to_blocks(block_df.to_dict("records"))
        ss.live_tasks, ss.live_blocks = tasks, blocks
        for message in task_errors + block_errors:
            st.warning(message)

        if profile_ok:
            for blk in blocks:
                if blk.start < w or blk.end > sl:
                    st.warning(f"'{blk.name}' falls partly or fully outside your awake hours.")
            for t in tasks:
                if t.deadline is not None and t.deadline < w + t.duration:
                    st.warning(f"'{t.name}' can't be finished by {fmt(t.deadline)} if you wake at {fmt(w)}.")
        can_plan = bool(tasks) and profile_ok and not (task_errors or block_errors)
        b1, b2, b3, _ = st.columns([1.35, 1.6, 1.15, 2])
        plan_clicked = b1.button("Plan my day", type="primary", disabled=not can_plan,
                                 icon=":material/event_available:")
        b2.button("Load example day", on_click=load_example, icon=":material/playlist_add:")
        b3.button("Clear all", on_click=clear_all, icon=":material/delete_sweep:")

    def run_plan() -> None:
        with st.spinner("Planning..."):
            ss.result = vm.plan_day(tasks, blocks, profile)
        ss.explanation, ss.explain_error = None, None
        if llm.available():
            with st.spinner("Writing the explanation..."):
                r = ss.result
                try:
                    ss.explanation = llm.explain_plan(r["plan"], r["work"], r["blocks"], r["profile"], r["u"])
                except llm.LLMError as e:
                    ss.explain_error = str(e)

    replan = ss.replan_after
    ss.replan_after = False
    if plan_clicked:
        ss.change_msg = None
    if (plan_clicked or replan) and can_plan:
        run_plan()

    res = ss.result
    with st.container(border=True):
        step(3, "Your plan")
        if not res:
            st.markdown('<div class="empty"><span class="ico">🗓️</span><b>Your plan will appear here.</b><br>'
                        'Add tasks above (or press "Load example day"), then press "Plan my day".</div>',
                        unsafe_allow_html=True)
        else:
            c1, c2, c3 = st.columns(3)
            c1.metric("Utility U", f"{res['u']:.3f}", help="Score from 0 to 1. Higher is better.")
            c2.metric("Sessions placed", f"{len(res['plan'])}/{len(res['work'])}")
            share = res["peak_minutes"] / res["hard_minutes"] if res["hard_minutes"] else 1.0
            c3.metric("Hard work in peak hours", f"{share:.0%}")
            verdict = "Excellent fit" if res["u"] >= 0.8 else "Good fit" if res["u"] >= 0.6 else "A tight day"
            st.markdown(f'<div class="ubar"><div style="width:{max(res["u"], 0) * 100:.0f}%"></div></div>'
                        f'<div class="ulabel"><span>Plan quality</span><b>{verdict}</b></div>', unsafe_allow_html=True)

            if res["rows"]:
                tab_time, tab_agenda = st.tabs(["Timeline", "Agenda"])
                with tab_time:
                    show_chart(timeline_chart(res))
                    st.caption("The yellow band is your peak focus time. "
                               "Press 'Plan my day' again after changing anything above.")
                with tab_agenda:
                    st.markdown(vm.agenda_html(res["rows"]), unsafe_allow_html=True)
            for note in res["notes"]:
                st.caption(f"✂️ {note}")
            if res["left"]:
                st.warning("Could not fit: " + ", ".join(res["left"]))
            if ss.explanation:
                body = html.escape(ss.explanation).replace("\n", "<br>")
                st.markdown(f'<div class="why"><b>Why this plan</b><br>{body}</div>', unsafe_allow_html=True)
            elif ss.explain_error:
                st.caption(f"Explanation unavailable: {ss.explain_error}")

            st.divider()
            st.markdown("**Want to change something?**")
            if ss.change_msg:
                st.success(ss.change_msg)
            request = st.text_input("Change request", key="change_text", label_visibility="collapsed",
                                    placeholder="e.g. the lecture is cancelled, or make the gym 30 minutes",
                                    disabled=not llm.available())
            if st.button("Ask AI to change", disabled=not llm.available(), icon=":material/edit_note:"):
                ss.change_msg = None
                if not request.strip():
                    st.warning("Type what you want to change first.")
                else:
                    with st.spinner("Asking Gemini..."):
                        try:
                            ops = llm.interpret_change(request, tasks, blocks, profile)
                        except llm.LLMError as e:
                            ss.pending_change = None
                            st.error(f"The AI could not interpret that: {e}")
                        else:
                            new_tasks, new_blocks, new_p, msgs, changed = apply_operations(ops, tasks, blocks, profile)
                            if not msgs:
                                ss.pending_change = None
                                st.warning("No change understood. Try rephrasing, or edit the tables above.")
                            elif not changed:
                                ss.pending_change = None
                                st.warning("Nothing valid to apply:\n" + "\n".join(f"- {m}" for m in msgs))
                            else:
                                ss.pending_change = {"tasks": new_tasks, "blocks": new_blocks,
                                                     "profile": new_p, "msgs": msgs}
            if not llm.available():
                st.caption("Paste a Gemini API key in the sidebar to ask for changes in words. "
                           "You can always edit the tables above.")
            pend = ss.pending_change
            if pend:
                st.markdown("**I understood:**\n" + "\n".join(f"- {m}" for m in pend["msgs"]))
                ap, ca, _ = st.columns([1, 1, 4])
                ap.button("Apply change", type="primary", on_click=apply_change, icon=":material/check:")
                ca.button("Cancel", on_click=cancel_change)

            if st.button("Save this plan for feedback", icon=":material/save:"):
                current = load_state()
                current.update(vm.plan_state_update(res))
                save_state(current)
                st.success("Saved. Rate it in the Feedback tab after your day.")

# ---------------------------------------------------------------- feedback tab
with tab_feedback:
    if ss.saved_msg:
        st.success(ss.saved_msg)
        ss.saved_msg = None

    fstate = load_state()
    rows = fstate.get("last_plan") or []
    with st.container(border=True):
        step(1, "Rate your hard tasks")
        if not any(r["difficulty"] == "hard" for r in rows):
            st.markdown('<div class="empty"><span class="ico">⭐</span><b>Nothing to rate yet.</b><br>Plan a day, then press '
                        '"Save this plan for feedback".</div>', unsafe_allow_html=True)
        else:
            st.caption("How productive were you during each hard task? 1 = very low, 5 = excellent.")
            with st.form("feedback_form", border=False):
                choices = {}
                for i, r in enumerate(rows):
                    if r["difficulty"] == "hard":
                        label = f"{fmt(r['start'])}-{fmt(r['start'] + r['duration'])}  {r['name']}"
                        choices[i] = st.radio(label, ["skip", 1, 2, 3, 4, 5], horizontal=True, key=f"rate_{i}",
                                              format_func=lambda v: "Skip" if v == "skip" else str(v))
                submitted = st.form_submit_button("Save ratings", icon=":material/check_circle:")
            if submitted:
                ratings = [None if choices.get(i, "skip") == "skip" else choices[i] for i in range(len(rows))]
                update_estimates(fstate, rows, ratings)
                fstate["last_plan"] = []
                save_state(fstate)
                for k in [k for k in ss.keys() if str(k).startswith("rate_")]:
                    del ss[k]
                ss.saved_msg = "Ratings saved. The agent updated its estimate of your best hours."
                st.rerun()

    est, cnt = fstate.get("hour_est", {}), fstate.get("hour_n", {})
    if est:
        with st.container(border=True):
            step(2, "What the agent has learned about you")
            show_chart(learned_chart(est, cnt))
            st.caption("Bars show the estimated productivity of each hour. The dashed line is the neutral "
                       "starting value (3.0): hours above it are better than average for you.")
