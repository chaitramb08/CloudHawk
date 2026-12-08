"""CloudHawk dashboard (Streamlit) - Grafana-style panel layout.   Run:  streamlit run dashboard/app.py"""
import html
import itertools
import os
import time
from datetime import datetime, timedelta

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

BACKEND = os.getenv("CLOUDHAWK_BACKEND", "http://127.0.0.1:8000")
ANOMALY_THRESHOLD = 0.98   # model flags readings above the 98th percentile of normal data (contamination=0.02)

st.set_page_config(page_title="CloudHawk", page_icon="ðŸ¦…", layout="wide", initial_sidebar_state="expanded")

SCENARIOS = {
    "cpu_overload": ("CPU overload", "CPU ~95% and slow responses"),
    "memory_pressure": ("Memory pressure", "RAM ~97% and slow responses"),
    "service_crash": ("Service crash", "CPU idle, requests time out"),
    "network_latency": ("Network latency", "Latency spike of 600-1500 ms"),
    "server_down": ("Server down", "Instance stops responding"),
    "disk_full": ("Disk full", "Disk ~99%. Alert only, no safe auto-fix"),
    "persistent_crash": ("Stubborn crash", "Restart fails, escalates to replace"),
}

C = {"green": "#73bf69", "yellow": "#f2cc0c", "orange": "#ff9830", "red": "#f2495c", "blue": "#5794f2",
     "purple": "#b877d9", "teal": "#6ccfe8", "salmon": "#e8a28f", "grey": "#8e949c", "text": "#e6ebf1"}
RISK_COLOR = {"Healthy": C["green"], "Warning": C["yellow"], "Critical": C["red"],
              "Unreachable": C["grey"], "Unknown": C["grey"], "No data": C["grey"]}
STATUS_COLOR = {"resolved": C["green"], "failed": C["red"], "verifying": C["blue"], "awaiting_approval": C["orange"],
                "blocked": C["yellow"], "alert_only": C["yellow"], "open": C["blue"]}
METRIC_KEY = {"cpu": "cpu_usage", "mem": "memory_usage", "disk": "disk_usage", "latency": "network_latency"}

# ------------------------------------------------------------------ styling
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
/* Fluid scaling: 1rem = 16px at 1920px wide, grows on bigger screens so nothing looks tiny */
html { font-size: clamp(15px, 0.84vw, 36px) !important; }
html, body, .stApp, [class*="css"] { font-family: 'Inter', sans-serif; }
.stApp { background:#0b0c0e; color:#d8dee6; }
.block-container, [data-testid="stMainBlockContainer"] { max-width:100% !important; width:100% !important;
  padding:1rem 1.6rem 2rem 1.6rem !important; }
header[data-testid="stHeader"] { background:transparent; height:1.6rem; }
[data-testid="stAppDeployButton"], footer, #MainMenu { display:none !important; }

/* sidebar */
section[data-testid="stSidebar"] { background:#0b0c0e; border-right:1px solid #1f2125; }
.brand { font-size:1.35rem; font-weight:700; color:#f2f4f7; letter-spacing:.2px; }
.brand-sub { font-size:.62rem; color:#6e7681; letter-spacing:.14rem; margin-top:2px; }
.side-h { font-size:.68rem; font-weight:600; color:#6e7681; letter-spacing:.12rem; text-transform:uppercase; margin:1.1rem 0 .4rem 0; }
section[data-testid="stSidebar"] div[role="radiogroup"] { gap:2px; }
section[data-testid="stSidebar"] div[role="radiogroup"] label { padding:.5rem .65rem; border-radius:6px; border-left:3px solid transparent; }
section[data-testid="stSidebar"] div[role="radiogroup"] label:hover { background:#16181c; }
section[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) { background:#16181c; border-left-color:#ff9830; }
section[data-testid="stSidebar"] .stCaption, section[data-testid="stSidebar"] small { color:#6e7681 !important; }

/* top bar */
.topbar { display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:.5rem; margin-bottom:.9rem; }
.crumbs { font-size:.9rem; color:#8e949c; } .crumbs b { color:#f2f4f7; font-weight:600; } .crumbs span { margin:0 .4rem; color:#4a4f57; }
.pill { display:inline-block; font-size:.74rem; color:#aab2bd; background:#111214; border:1px solid #23262b; border-radius:5px; padding:.25rem .65rem; margin-left:.4rem; }
.pill.ok { color:#73bf69; border-color:#27402a; } .pill.bad { color:#f2495c; border-color:#5c2630; }

/* panels */
div[class*="st-key-panel_"], div[data-testid="stVerticalBlockBorderWrapper"]:has(.gp-title) {
  background:#111214 !important; border:1px solid #1f2227 !important; border-radius:8px !important; padding:.4rem .6rem .3rem .6rem; }
.gpanel { background:#111214; border:1px solid #1f2227; border-radius:8px; padding:.75rem 1rem .6rem 1rem; height:9.6rem; margin-bottom:1rem;
  display:flex; flex-direction:column; justify-content:space-between; }
.gp-title { font-size:.98rem; font-weight:600; color:#f2f4f7; margin:.1rem 0 .35rem 0; }
.gp-desc { font-size:.74rem; color:#6e7681; margin:-.25rem 0 .5rem 0; }
.gp-stat { text-align:center; line-height:1.05; }
.gp-num { font-size:2.9rem; font-weight:500; letter-spacing:-1px; }
.gp-num.txt { font-size:1.6rem; font-weight:600; letter-spacing:0; }
.gp-unit { font-size:1.4rem; font-weight:400; color:#aab2bd; margin-left:.4rem; }
.gp-sub { text-align:center; font-size:.74rem; color:#6e7681; min-height:.9rem; }
.gp-legend { display:flex; justify-content:center; flex-wrap:wrap; gap:1.2rem; font-size:.8rem; color:#c4cad2; padding:.1rem 0 .4rem 0; }
.gp-legend i { display:inline-block; width:.7rem; height:.7rem; border:.16rem solid; border-radius:50%; margin-right:.45rem; vertical-align:-1px; }
.chip { display:inline-block; background:#2a1a1d; color:#f2495c; border:1px solid #5c2630; border-radius:5px; padding:.2rem .65rem; margin:0 .4rem .4rem 0; font-size:.78rem; }
.chip.ok { background:#142218; color:#73bf69; border-color:#27402a; }
.badge { display:inline-block; padding:.2rem .7rem; border-radius:5px; font-size:.78rem; font-weight:600; }
.row-note { font-size:.8rem; color:#6e7681; }

/* chart heights scale with the screen height (vh); the wrapper boxes must be resized too */
[class*="st-key-lg_"], [class*="st-key-lg_"] [data-testid="stFullScreenFrame"], [class*="st-key-lg_"] [data-testid="stPlotlyChart"] { height:36vh !important; min-height:260px !important; flex:0 0 auto !important; }
[class*="st-key-md_"], [class*="st-key-md_"] [data-testid="stFullScreenFrame"], [class*="st-key-md_"] [data-testid="stPlotlyChart"] { height:27vh !important; min-height:210px !important; flex:0 0 auto !important; }
[class*="st-key-sm_"], [class*="st-key-sm_"] [data-testid="stFullScreenFrame"], [class*="st-key-sm_"] [data-testid="stPlotlyChart"] { height:9vh !important; min-height:80px !important; flex:0 0 auto !important; }
/* axis text scales with the root font size */
.js-plotly-plot .xtick text, .js-plotly-plot .ytick text { font-size:.8rem !important; }

/* widgets */
.stButton > button { background:#1b1e23; color:#e6ebf1; border:1px solid #2c3037; border-radius:6px; font-weight:500; }
.stButton > button:hover { border-color:#5794f2; color:#fff; background:#20242a; }
.stButton > button[kind="primary"] { background:#3871dc; border-color:#3871dc; }
div[data-testid="stAlert"] { border-radius:8px; }
hr { border-color:#1f2227; }
</style>""", unsafe_allow_html=True)

_pc = itertools.count()   # reset on every script run -> stable keys
RANGES = {"Last 2 minutes": 120, "Last 5 minutes": 300, "Last 15 minutes": 900, "Last hour": 3600, "All stored data": None}
WINDOW = RANGES[st.session_state.get("range", "Last 5 minutes")]


# ------------------------------------------------------------------ helpers
def api(path, method="get", **kw):
    try:
        r = requests.request(method, f"{BACKEND}{path}", timeout=5, **kw)
        r.raise_for_status()
        return r.json()
    except requests.RequestException as e:
        st.session_state["api_error"] = str(e)
        return None


def panel(title, desc=None):
    c = st.container(border=True, key=f"panel_{next(_pc)}")
    with c:
        st.markdown(f'<div class="gp-title">{title}</div>' + (f'<div class="gp-desc">{desc}</div>' if desc else ""),
                    unsafe_allow_html=True)
    return c


def stat(title, value, unit="", color=C["text"], sub="", text=False):
    cls = "gp-num txt" if text else "gp-num"
    u = f'<span class="gp-unit">{unit}</span>' if unit else ""
    st.markdown(f'<div class="gpanel"><div class="gp-title">{title}</div><div class="gp-stat">'
                f'<span class="{cls}" style="color:{color}">{html.escape(str(value))}</span>{u}</div>'
                f'<div class="gp-sub">{html.escape(str(sub))}</div></div>', unsafe_allow_html=True)


def badge(status):
    c = RISK_COLOR.get(status, C["grey"])
    return f'<span class="badge" style="color:{c};background:{c}22;border:1px solid {c}55">{html.escape(str(status))}</span>'


def legend(items):
    st.markdown('<div class="gp-legend">' + "".join(
        f'<span><i style="border-color:{c}"></i>{n}</span>' for n, c in items) + "</div>", unsafe_allow_html=True)


def style_fig(fig, height=None, yrange=None, ytitle=None, ylog=False):
    fig.update_layout(
        autosize=True, template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, sans-serif", size=12, color="#9aa3ad"), margin=dict(l=4, r=8, t=6, b=4),
        showlegend=False, hovermode="x unified",
        hoverlabel=dict(bgcolor="#1b1e23", bordercolor="#2c3037", font=dict(color="#e6ebf1")))
    fig.update_xaxes(gridcolor="rgba(255,255,255,0.05)", zeroline=False, showline=False, tickformat="%H:%M:%S", nticks=7,
                     **({"range": [datetime.now() - timedelta(seconds=WINDOW), datetime.now()]} if WINDOW else {}))
    fig.update_yaxes(gridcolor="rgba(255,255,255,0.07)", zeroline=False, showline=False, title=ytitle,
                     type="log" if ylog else "linear", **({"range": yrange} if yrange else {}))
    return fig


def break_gaps(x, y, gap=15):
    """Insert a blank point wherever readings are > gap seconds apart, so lines do not bridge outages."""
    xs, ys, prev = [], [], None
    for xi, yi in zip(x, y):
        if prev is not None and (xi - prev).total_seconds() > gap:
            xs.append(prev + timedelta(seconds=1)); ys.append(None)
        xs.append(xi); ys.append(yi); prev = xi
    return xs, ys


def line(fig, x, y, name, color, smooth=True, width=2, fill=False):
    x, y = break_gaps(list(x), list(y))
    fig.add_trace(go.Scatter(
        x=x, y=y, name=name, mode="lines", line=dict(color=color, width=width, shape="spline" if smooth else "linear",
                                                    smoothing=0.5),
        fill="tozeroy" if fill else None, fillcolor=color + "1f" if fill else None))


def show(fig, size="md"):
    """size: lg / md / sm -> chart height is set in CSS as a share of the screen height."""
    st.plotly_chart(fig, key=f"{size}_{next(_pc)}", width="stretch", config={"displayModeBar": False})


def auto_h(n, max_h=320):
    return min(max_h, 38 + 35 * max(n, 1))


def table(df, height=None, progress=(), color_cols=(), fmt=None):
    cfg = {c: st.column_config.ProgressColumn(c, min_value=0, max_value=100, format="%.1f%%") for c in progress}
    formats = {c: "{:.1f}" for c in df.select_dtypes("float").columns}
    formats.update(fmt or {})
    shown = df.style.format(formats, na_rep="â€“")
    if color_cols:
        palette = {**RISK_COLOR, **STATUS_COLOR}

        def paint(v):
            return f"color:{palette[v]};font-weight:600" if v in palette else ""
        shown = shown.map(paint, subset=[c for c in color_cols if c in df.columns])
    st.dataframe(shown, width="stretch", hide_index=True, column_config=cfg, height=height or "auto")


def _window(df):
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    if not df.empty:
        if WINDOW:
            cutoff = pd.Timestamp.now(tz="UTC") - pd.Timedelta(seconds=WINDOW)
            df = df[df["ts"] >= cutoff]
    return df.reset_index(drop=True)


MCOLS = ["ts", "cpu", "mem", "disk", "latency", "sent_kbps", "recv_kbps", "source"]
PCOLS = ["ts", "is_anomaly", "score", "risk", "abnormal", "cause"]


def load_history(iid, limit=2500):
    return _window(pd.DataFrame(api(f"/instances/{iid}/metrics?limit={limit}") or [], columns=MCOLS))


def load_preds(iid, limit=2500):
    return _window(pd.DataFrame(api(f"/instances/{iid}/predictions?limit={limit}") or [], columns=PCOLS))


def no_data_note(iid):
    st.info(f"No readings from **{iid}** in the selected time range. Pick a longer range in the sidebar, "
            "or check that the collector is running.")


def risk_timeline(p, height=90):
    if p.empty:
        return style_fig(go.Figure())
    dt = p["ts"].diff().dt.total_seconds().quantile(0.9)
    width = dt * 1000 if pd.notna(dt) and dt > 0 else None      # bar width = typical reading interval -> no gaps
    fig = go.Figure(go.Bar(x=p["ts"], y=[1] * len(p), width=width, marker_color=[RISK_COLOR.get(r, C["grey"]) for r in p["risk"]],
                           customdata=p["risk"], hovertemplate="%{customdata}<extra></extra>", marker_line_width=0))
    style_fig(fig, height)
    fig.update_layout(bargap=0, barmode="overlay")
    fig.update_yaxes(visible=False)
    return fig


# ------------------------------------------------------------------ sidebar
summary = api("/summary")
if summary is None:
    st.error(f"Cannot connect to the backend at {BACKEND}. Start it with:  "
             "python -m uvicorn backend.main:app --port 8000")
    st.stop()
settings = api("/settings") or {}
instances = api("/instances") or []
ids = sorted((i["instance_id"] for i in instances), key=lambda x: (x != "local_server", x))   # real PC first

with st.sidebar:
    st.markdown('<div class="brand">ðŸ¦… CloudHawk</div><div class="brand-sub">AUTONOMOUS CLOUD RELIABILITY</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="side-h">Dashboards</div>', unsafe_allow_html=True)
    PAGES = ["Overview", "Monitoring", "AI Prediction", "Self-Healing", "Failure Simulation"]
    page = st.radio("Dashboards", PAGES, key="page", label_visibility="collapsed")
    st.markdown('<div class="side-h">Instance</div>', unsafe_allow_html=True)
    selected = st.selectbox("Instance", ids, key="inst", label_visibility="collapsed") if ids else None
    if not ids:
        st.caption("Waiting for instances...")
    st.markdown('<div class="side-h">Time range</div>', unsafe_allow_html=True)
    st.selectbox("Time range", list(RANGES), index=1, key="range", label_visibility="collapsed")
    auto = st.toggle("Live refresh (3 s)", value=not os.getenv("CLOUDHAWK_NO_REFRESH"), key="auto")
    st.markdown('<div class="side-h">System</div>', unsafe_allow_html=True)
    mode = settings.get("cloud_mode", "?") + (" (dry-run)" if settings.get("cloud_mode") == "aws"
                                              and settings.get("aws_dry_run") else "")
    st.caption(f"Cloud mode: **{mode}**")
    st.caption(f"Model trained on: **{settings.get('model_trained_on', '?')}**")
    st.caption("Source labels: **local** = real PC Â· **sample** = synthetic Â· **simulated** = injected fault")

# ------------------------------------------------------------------ top bar
st.markdown(
    f'<div class="topbar"><div class="crumbs">CloudHawk<span>â€º</span>Dashboards<span>â€º</span><b>{page}</b></div>'
    f'<div><span class="pill ok">â— Connected</span>'
    f'<span class="pill">Instance: {selected or "â€“"}</span>'
    f'<span class="pill">{st.session_state.get("range", "Last 5 minutes")}</span>'
    f'<span class="pill">Updated {datetime.now():%H:%M:%S}</span></div></div>', unsafe_allow_html=True)

pred_of = {i["instance_id"]: i.get("prediction") or {} for i in instances}
cur_of = {i["instance_id"]: i for i in instances}
if selected and cur_of[selected]["age_seconds"] > 20:
    st.warning(f"No new readings from **{selected}** for {cur_of[selected]['age_seconds']:.0f} s - "
               "its collector may have stopped. Charts below show the last data received.")


# ================================================================== OVERVIEW
if page == "Overview":
    cols = st.columns(6)
    with cols[0]:
        stat("Total instances", summary["total_instances"])
    with cols[1]:
        stat("Healthy", summary["healthy"], color=C["green"])
    with cols[2]:
        stat("Unhealthy", summary["unhealthy"], color=C["red"] if summary["unhealthy"] else C["text"],
             sub="critical or unreachable")
    with cols[3]:
        stat("Active incidents", summary["active_incidents"],
             color=C["orange"] if summary["active_incidents"] else C["text"])
    with cols[4]:
        av = summary.get("availability_pct")
        stat("Availability (est.)", f"{av:.2f}" if av is not None else "â€“", "%" if av is not None else "",
             color=C["green"] if av is not None and av >= 99 else C["yellow"], sub="share of readings not Critical")
    with cols[5]:
        r = summary.get("overall_risk", "Unknown")
        stat("Overall risk", r, color=RISK_COLOR.get(r, C["grey"]), text=True, sub="worst instance status")

    left, right = st.columns([2, 1])
    with left:
        with panel("CPU utilisation â€“ all instances"):
            fig = go.Figure()
            palette = [C["green"], C["blue"], C["yellow"], C["purple"], C["salmon"], C["teal"]]
            items = []
            for n, iid in enumerate(ids[:6]):
                h = load_history(iid)
                if not h.empty:
                    line(fig, h["ts"], h["cpu"], iid, palette[n % 6])
                    items.append((iid, palette[n % 6]))
            if items:
                show(style_fig(fig, None, [0, 100]), "md")
                legend(items)
            else:
                st.caption("No data yet.")
    with right:
        with panel("Resource usage by instance"):
            if instances:
                d = pd.DataFrame(instances)
                fig = go.Figure()
                for col, name, color in [("cpu", "CPU", C["green"]), ("mem", "RAM", C["blue"]),
                                         ("disk", "Disk", C["yellow"])]:
                    fig.add_trace(go.Bar(y=d["instance_id"], x=d[col], name=name, orientation="h", marker_color=color,
                                         text=d[col].round(0).astype(int).astype(str) + "%", textposition="outside",
                                         cliponaxis=False))
                style_fig(fig, 280)
                fig.update_layout(barmode="group", margin=dict(l=4, r=40, t=6, b=4))
                fig.update_xaxes(range=[0, 110], tickformat=None)
                fig.update_yaxes(type="category", autorange="reversed")
                show(fig)
                legend([("CPU", C["green"]), ("RAM", C["blue"]), ("Disk", C["yellow"])])

    with panel("Instances"):
        if instances:
            df = pd.DataFrame([{
                "Instance": i["instance_id"], "Status": i["status"], "CPU": round(i["cpu"], 1),
                "RAM": round(i["mem"], 1), "Disk": round(i["disk"], 1), "Latency (ms)": round(i["latency"], 1),
                "Probable cause": (i.get("prediction") or {}).get("cause", "â€“"),
                "Source": i.get("source", "â€“"), "Last seen (s)": i.get("age_seconds", 0),
                "Injected fault": (i.get("fault") or {}).get("scenario", ""),
            } for i in instances])
            table(df, progress=("CPU", "RAM", "Disk"), color_cols=("Status",))
        else:
            st.info("No instances yet. Start the collector:  python -m monitoring.collector")
    with panel("Latest incidents"):
        inc = api("/incidents?limit=6") or []
        if inc:
            d = pd.DataFrame(inc)[["id", "instance_id", "cause", "action", "status", "mttr_seconds", "opened_at"]]
            table(d, color_cols=("status",))
        else:
            st.caption("No incidents recorded.")


# ================================================================== MONITORING
elif page == "Monitoring":
    if not selected:
        st.info("No instances available.")
    else:
        h = load_history(selected)
        if False:
            pass
        else:
            last = pd.Series(cur_of[selected])
            abn = set(pred_of.get(selected, {}).get("abnormal", []))
            col = lambda k: C["red"] if METRIC_KEY.get(k) in abn else C["green"]
            nv = lambda v: "â€“" if pd.isna(v) else f"{v:,.0f}"
            cols = st.columns(6)
            with cols[0]:
                stat("CPU utilisation", f"{last.cpu:.1f}", "%", col("cpu"), f"source: {last.source}")
            with cols[1]:
                stat("Memory usage", f"{last.mem:.1f}", "%", col("mem"))
            with cols[2]:
                stat("Disk usage", f"{last.disk:.1f}", "%", col("disk"))
            with cols[3]:
                stat("Network latency", f"{last.latency:,.0f}", "ms", col("latency"))
            with cols[4]:
                stat("Network sent", nv(last.sent_kbps), "kbps", C["blue"])
            with cols[5]:
                stat("Network received", nv(last.recv_kbps), "kbps", C["teal"])
            st.caption("Stat colour: red = metric flagged abnormal by the ML model, green = normal.")
            if h.empty:
                no_data_note(selected)

            a, b = st.columns(2)
            with a:
                with panel("CPU utilisation"):
                    f = go.Figure(); line(f, h.ts, h.cpu, "CPU", C["salmon"], fill=True)
                    show(style_fig(f, None, [0, 100], "%"), "md"); legend([("CPU %", C["salmon"])])
            with b:
                with panel("Memory usage"):
                    f = go.Figure(); line(f, h.ts, h.mem, "RAM", C["green"], fill=True)
                    show(style_fig(f, None, [0, 100], "%"), "md"); legend([("RAM %", C["green"])])
            a, b = st.columns(2)
            with a:
                with panel("Used disk space"):
                    f = go.Figure(); line(f, h.ts, h.disk, "Disk", C["yellow"], fill=True)
                    show(style_fig(f, None, [0, 100], "%"), "md"); legend([("Disk %", C["yellow"])])
            with b:
                with panel("Network latency", "log scale"):
                    f = go.Figure(); line(f, h.ts, h.latency, "Latency", C["blue"])
                    show(style_fig(f, None, ytitle="ms", ylog=True), "md"); legend([("Latency (ms)", C["blue"])])
            with panel("Network traffic", "real values for 'local' instances only; sample instances have none"):
                if h["sent_kbps"].notna().any() and h["sent_kbps"].astype(float).sum() >= 0:
                    f = go.Figure()
                    line(f, h.ts, h.sent_kbps, "Sent", C["blue"]); line(f, h.ts, h.recv_kbps, "Received", C["teal"])
                    show(style_fig(f, None, ytitle="kbps"), "md"); legend([("Sent", C["blue"]), ("Received", C["teal"])])
                else:
                    st.caption("No traffic data for this instance.")


# ================================================================== AI PREDICTION
elif page == "AI Prediction":
    if not selected:
        st.info("Select an instance.")
    else:
        p = load_preds(selected)
        if not pred_of.get(selected):
            st.info("No predictions yet.")
        else:
            last = pd.Series(pred_of[selected])
            if p.empty:
                no_data_note(selected)
            cols = st.columns(4)
            with cols[0]:
                stat("Anomaly score", f"{last.score:.3f}", color=RISK_COLOR.get(last.risk), sub="percentile rank, not a probability")
            with cols[1]:
                stat("Risk level", last.risk, color=RISK_COLOR.get(last.risk), text=True)
            with cols[2]:
                stat("Anomaly detected", "YES" if last.is_anomaly else "NO",
                     color=C["red"] if last.is_anomaly else C["green"], text=True, sub="Isolation Forest verdict")
            with cols[3]:
                stat("Probable cause", last.cause if last.cause != "none" else "None", text=True,
                     color=C["orange"] if last.cause != "none" else C["text"], sub="heuristic on top of ML flag")

            a, b = st.columns([2, 1])
            with a:
                with panel("Anomaly score over time",
                           "Percentile rank vs. normal training data. NOT a calibrated failure probability."):
                    f = go.Figure()
                    line(f, p.ts, p.score, "Anomaly score", C["purple"], smooth=False)
                    f.add_trace(go.Scatter(x=p.ts, y=p.score, mode="markers", name="reading",
                                           marker=dict(size=6, color=[RISK_COLOR.get(r) for r in p.risk]),
                                           customdata=p.risk, hovertemplate="%{y:.3f} (%{customdata})<extra></extra>"))
                    f.add_hline(y=ANOMALY_THRESHOLD, line_dash="dash", line_color=C["red"], line_width=1,
                                annotation_text="anomaly threshold", annotation_font_color=C["red"],
                                annotation_position="top left")
                    show(style_fig(f, None, [0, 1.03]), "lg")
                    legend([("Anomaly score", C["purple"]), ("Healthy", C["green"]), ("Warning", C["yellow"]),
                            ("Critical", C["red"])])
            with b:
                with panel("Abnormal metrics", "metrics beyond their normal 99th percentile"):
                    ab = last["abnormal"] if isinstance(last["abnormal"], list) else []
                    if ab:
                        st.markdown("".join(f'<span class="chip">{html.escape(m)}</span>' for m in ab),
                                    unsafe_allow_html=True)
                    elif last.is_anomaly:
                        st.markdown('<span class="chip">no single metric out of range â€“ unusual combination</span>',
                                    unsafe_allow_html=True)
                    else:
                        st.markdown('<span class="chip ok">none â€“ all metrics normal</span>', unsafe_allow_html=True)
                    st.markdown(f'<div class="row-note">Latest cause: <b>{html.escape(str(last.cause))}</b></div>',
                                unsafe_allow_html=True)
                    n_anom = int(p.is_anomaly.sum())
                    st.markdown(f'<div class="row-note">Anomalous readings in window: <b>{n_anom}</b> of {len(p)}</div>',
                                unsafe_allow_html=True)
            with panel("Risk level timeline"):
                show(risk_timeline(p), "sm")
                legend([("Healthy", C["green"]), ("Warning", C["yellow"]), ("Critical", C["red"])])
            with panel("Detected anomalies", "most recent 15"):
                an = p[p.is_anomaly == 1].tail(15).sort_values("ts", ascending=False)
                if an.empty:
                    st.caption("No anomalies in the current window.")
                else:
                    d = an[["ts", "score", "risk", "cause", "abnormal"]].copy()
                    d["abnormal"] = d["abnormal"].apply(lambda x: ", ".join(x) if isinstance(x, list) else "")
                    d["score"] = d["score"].round(3)
                    table(d, color_cols=("risk",), fmt={"score": "{:.3f}"})


# ================================================================== SELF-HEALING
elif page == "Self-Healing":
    rs = summary.get("recovery") or {}
    fm = lambda v, u="": f"{v}" if v is not None else "â€“"
    cols = st.columns(5)
    with cols[0]:
        sr = rs.get("success_rate_pct")
        stat("Recovery success", fm(sr), "%" if sr is not None else "", C["green"] if sr == 100 else C["yellow"])
    with cols[1]:
        stat("Average MTTR", fm(rs.get("avg_mttr_seconds")), "s", sub="fault start â†’ verified recovery")
    with cols[2]:
        stat("Recovery time", fm(rs.get("avg_recovery_seconds")), "s", sub="action â†’ verified recovery")
    with cols[3]:
        stat("Detection time", fm(rs.get("avg_detection_seconds")), "s", sub="fault start â†’ incident")
    with cols[4]:
        stat("Completed recoveries", rs.get("completed", 0))

    incs = api("/incidents?limit=100") or []
    pending = [i for i in incs if i["status"] == "awaiting_approval"]
    with panel("Pending approvals", "destructive actions wait for a human"):
        if pending:
            for i in pending:
                st.warning(f"Incident #{i['id']} on **{i['instance_id']}** â€“ action **{i['action']}** "
                           f"({i['cause']}). {i.get('detail') or ''}")
                if st.button(f"Approve {i['action']} for incident #{i['id']}", key=f"ap{i['id']}", type="primary"):
                    api(f"/incidents/{i['id']}/approve", "post")
                    st.rerun()
        else:
            st.caption("Nothing waiting for approval.")
    with panel("Incident & recovery history"):
        if incs:
            d = pd.DataFrame(incs)
            keep = [c for c in ["id", "instance_id", "opened_at", "cause", "risk", "action", "status",
                                "detection_seconds", "recovery_seconds", "mttr_seconds", "detail"] if c in d.columns]
            table(d[keep], height=auto_h(len(d)), color_cols=("status", "risk"))
        else:
            st.caption("No incidents yet. Use the Failure Simulation dashboard.")
    a, b = st.columns(2)
    with a:
        with panel("Automated action log"):
            acts = api("/actions?limit=30") or []
            if acts:
                a_df = pd.DataFrame(acts)[["ts", "instance_id", "action", "ok", "detail"]]
                table(a_df, height=auto_h(len(a_df), 260))
            else:
                st.caption("No recovery actions yet.")
    with b:
        with panel("Safeguards in force"):
            sg = {k: settings.get(k) for k in ["allowed_actions", "cooldown_s", "max_actions_per_hour",
                                               "consecutive_critical_needed", "auto_approve_replace"]}
            sg = {k: (", ".join(v) if isinstance(v, list) else str(v)) for k, v in sg.items()}
            table(pd.DataFrame({"setting": list(sg), "value": list(sg.values())}))
            fleet = [i for i in instances if i.get("cloud")]
            if fleet:
                st.markdown('<div class="row-note">Mock cloud fleet state</div>', unsafe_allow_html=True)
                table(pd.DataFrame([{"instance": i["instance_id"], **i["cloud"]} for i in fleet]))


# ================================================================== FAILURE SIMULATION
elif page == "Failure Simulation":
    st.warning("Simulation mode: failures are overlays on incoming metrics. Nothing on your computer is actually broken.")
    if not selected:
        st.info("Select an instance first.")
    else:
        cols = st.columns(4)
        for n, (key, (label, desc)) in enumerate(SCENARIOS.items()):
            with cols[n % 4]:
                with panel(label, desc):
                    if st.button(f"Inject on {selected}", key=f"sim_{key}", width="stretch"):
                        if api(f"/simulate/{key}?instance_id={selected}", "post") is not None:
                            st.toast(f"Injected {label} on {selected}")
                            st.rerun()
        with cols[len(SCENARIOS) % 4]:
            with panel("Clear fault", "remove the injected failure"):
                if st.button(f"Clear on {selected}", key="sim_clear", width="stretch", type="primary"):
                    api(f"/simulate/clear?instance_id={selected}", "post")
                    st.toast("Fault cleared")
                    st.rerun()

        a, b = st.columns([2, 1])
        with a:
            with panel("Live response", f"anomaly score of {selected}"):
                p = load_preds(selected)
                if not p.empty:
                    f = go.Figure()
                    line(f, p.ts, p.score, "score", C["purple"], smooth=False)
                    f.add_trace(go.Scatter(x=p.ts, y=p.score, mode="markers",
                                           marker=dict(size=6, color=[RISK_COLOR.get(r) for r in p.risk]),
                                           customdata=p.risk, hovertemplate="%{y:.3f} (%{customdata})<extra></extra>"))
                    f.add_hline(y=ANOMALY_THRESHOLD, line_dash="dash", line_color=C["red"], line_width=1)
                    show(style_fig(f, None, [0, 1.03]), "md")
                    show(risk_timeline(p), "sm")
        with b:
            with panel("Latest incident"):
                mine = [i for i in (api("/incidents?limit=50") or []) if i["instance_id"] == selected]
                if mine:
                    i = mine[0]
                    st.markdown(f"**#{i['id']}** {badge(i['status'])}", unsafe_allow_html=True)
                    st.markdown(f'<div class="row-note">Cause: <b>{html.escape(str(i["cause"]))}</b><br>'
                                f'Action: <b>{html.escape(str(i["action"]))}</b></div>', unsafe_allow_html=True)
                    st.caption(i.get("detail") or "")
                else:
                    st.caption("No incidents for this instance yet.")
            with panel("Active injected faults"):
                faults = api("/faults") or {}
                if faults:
                    table(pd.DataFrame([{"instance": k, "scenario": v["scenario"], "since": v["started_at"]}
                                        for k, v in faults.items()]))
                else:
                    st.caption("None")

if auto and not os.getenv("CLOUDHAWK_NO_REFRESH"):
    time.sleep(3)
    st.rerun()

