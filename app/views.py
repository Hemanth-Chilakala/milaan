import base64
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from time import perf_counter, sleep, time
from zoneinfo import ZoneInfo

import plotly.graph_objects as go
import streamlit as st

from app.presentation import (
    business_date,
    compact_money,
    display_evidence,
    ist_timestamp,
    label,
    percent,
)
from app.presentation import (
    html_text as esc,
)
from milaan import analytics, live
from milaan.analytics import showcase_id
from milaan.config import ROOT
from milaan.db import connect, current_scope, query, scope
from milaan.demo import is_running, reset_demo
from milaan.explain import generate_explanations, rupees
from milaan.pipeline import PASSES, recon

PAGES = {
    "Close overview": ":material/dashboard:",
    "Exceptions queue": ":material/format_list_bulleted:",
    "Accuracy & performance": ":material/monitoring:",
    "How it works": ":material/account_tree:",
}


@st.cache_data(ttl=5)
def cached_summary(scope_name="month"):
    with scope(scope_name):
        return analytics.summary()


@st.cache_data(ttl=5)
def cached_read(sql, params, scope_name):
    with scope(scope_name):
        return query(sql, params)


@st.cache_data(ttl=5)
def cached_queue_summary(scope_name):
    with scope(scope_name):
        return analytics.queue_summary()


@st.cache_data(ttl=5)
def cached_filter_counts(category, scope_name):
    with scope(scope_name):
        return analytics.filter_counts(category)


def read_queue_summary():
    return cached_queue_summary(current_scope())


def read_filter_counts(category):
    return cached_filter_counts(category, current_scope())


def read(sql, params=None):
    return cached_read(sql, params, current_scope())


def navigate(page, identifier=None):
    st.session_state["workspace"] = page
    if page == "Exceptions queue":
        st.session_state["queue_revision"] = st.session_state.get("queue_revision", 0) + 1
    if identifier is not None:
        st.session_state["exception_id"] = identifier
        st.session_state["detail_identifier"] = identifier


def markup(text):
    st.html(text)


def metrics(items):
    cards = []
    for title, value, note, tone, full in items:
        if title == "Loan":
            tone = tone + " identifier"
        cards.append(
            f'<div class="metric-card" title="{esc(full)}"><div class="metric-label">{esc(title)}</div><div class="metric-value {tone}">{esc(value)}</div><div class="metric-note">{esc(note)}</div></div>'
        )
    markup('<div class="metric-grid">' + "".join(cards) + "</div>")


def section(title, note=""):
    markup(
        f'<div class="section-head"><span class="section-title">{esc(title)}</span><span class="section-note">{esc(note)}</span></div>'
    )


def request_run():
    st.session_state["run_requested"] = True


def header(title, subtitle, data, action=None):
    date = business_date(data.get("AS_OF_DATE"))
    markup(
        f'<div class="workspace-bar"><div class="breadcrumb">Collections <span style="margin:0 9px;color:#b5c2b7">/</span> Reconciliation</div><div class="workspace-meta"><span>Business date · {date}</span><span class="chip green"><span class="online-dot"></span>Exasol connected</span><span class="chip">Synthetic data</span></div></div>'
    )
    if action:
        left, right = st.columns([3, 1.2], vertical_alignment="center")
        with left:
            st.title(title)
            markup(f'<p class="hero-sub">{esc(subtitle)}</p>')
        with right:
            clicked = st.button(
                action,
                type="primary",
                width="stretch",
                key="run_recon",
                icon=":material/play_arrow:",
                disabled=is_running() or st.session_state.get("run_requested", False),
                on_click=request_run,
            )
        return clicked
    st.title(title)
    markup(f'<p class="hero-sub">{esc(subtitle)}</p>')
    return False


def render():
    st.set_page_config(
        page_title="Milaan · Collections workspace",
        page_icon="₹",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.html(ROOT / "app/style.css")
    font = base64.b64encode((ROOT / "docs/brand/fonts/InterVariable.woff2").read_bytes()).decode()
    markup(
        f'<style>@font-face{{font-family:Inter;font-style:normal;font-weight:100 900;font-display:swap;src:url(data:font/woff2;base64,{font}) format("woff2");}}</style>'
    )
    if st.query_params.get("present") == "1" or os.getenv("MILAAN_PRESENT") == "1":
        markup(
            '<style>[data-testid="stHeader"], [data-testid="stDecoration"], [data-testid="stSidebarHeader"], [data-testid="stSidebarResizeHandle"], [data-testid="stSidebarCollapseButton"]{display:none!important;} html{font-size:17.6px;} [data-testid="stMainBlockContainer"]{padding-top:1.7rem;} .metric-value{font-size:34px;} .hero-sub{font-size:15.4px;} .metric-card{padding:24px 20px;}</style>'
        )
    page = st.session_state.setdefault("workspace", "Close overview")
    if page not in PAGES:
        page = "Close overview"
        st.session_state["workspace"] = page
    with st.sidebar:
        logo = (ROOT / "docs/brand/logo.svg").read_text().replace("#20352f", "#effff5")
        markup(
            '<div class="brand" style="display:block">'
            + '<img alt="Milaan" style="width:200px;height:55px" src="data:image/svg+xml;base64,'
            + base64.b64encode(logo.encode()).decode()
            + '">'
            + '<div class="brand-sub">Collections workspace</div></div><div class="nav-label">Workspace</div>'
        )
        for name, icon in PAGES.items():
            st.button(
                name,
                icon=icon,
                width="stretch",
                type="primary" if name == page else "secondary",
                on_click=navigate,
                args=(name,),
                key="nav_" + name,
            )
        st.divider()
        selected_mode = st.radio(
            "Reconciliation scope",
            ["Today's close", "Full month (10M)"],
            index=1,
            key="reconciliation_mode",
            on_change=scope_changed,
        )
        if selected_mode == "Today's close":
            selected_date = st.text_input("Close date", value="14 Oct 2026", key="close_date_text")
            try:
                st.session_state["close_date"] = datetime.strptime(selected_date, "%d %b %Y").date()
            except ValueError:
                st.error("Enter a date such as 27 Oct 2026.")
                st.stop()
        markup(
            '<div class="sidebar-account"><strong>Sahyog Finance Ltd</strong><br>Collections &amp; daily close<br><span style="color:#87a995">Demonstration workspace</span></div>'
        )
        now = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y · %H:%M IST")
        markup(
            f'<div class="sidebar-footer" style="margin-top:24px"><span class="online-dot"></span>Exasol Personal<br>Evidence-backed explanations<br><span style="color:#708f7e">{now}</span></div>'
        )
    try:
        scope_name = "day" if selected_mode == "Today's close" else "month"
        try:
            data = cached_summary(scope_name)
        except Exception:
            if scope_name != "day":
                raise
            from milaan.daily import initialise

            with scope("month"):
                initialise()
            data = cached_summary(scope_name)
        if not data:
            if scope_name == "day" and cached_summary("month"):
                with scope("day"):
                    triggered = header(
                        "Today's close",
                        "Prepare the prior close, then match today's arrivals against its open items.",
                        {"AS_OF_DATE": st.session_state["close_date"]},
                        "Run today's close",
                    )
                    triggered = st.session_state.pop("run_requested", False) or triggered
                    markup(
                        '<div class="empty-state"><strong>Your source files are ready</strong>The first daily run prepares prior-date open items. Later closes process new arrivals and carry the unresolved items forward.</div>'
                    )
                    if triggered:
                        run_reconciliation()
                return
            header(
                "Your collections workspace",
                "Connect your source files to begin a daily close.",
                {},
            )
            markup(
                '<div class="empty-state"><strong>No dataset loaded</strong>Set up the synthetic demonstration to see receipts, settlements and exceptions.</div>'
            )
            with st.expander("Setup instructions"):
                st.code("make setup data load recon explain")
            return
        views = {
            "Close overview": home,
            "Exceptions queue": queue,
            "Accuracy & performance": accuracy,
            "How it works": how,
        }
        with scope(scope_name):
            views[page](data)
    except Exception as error:
        markup(
            '<div class="empty-state"><strong>Let’s reconnect your workspace</strong>Exasol is not responding yet. Start the local database, then refresh to continue.</div>'
        )
        st.code("bash scripts/exasol-local.sh start")
        if st.button("Refresh workspace", icon=":material/refresh:"):
            st.cache_data.clear()
            st.rerun()
        with st.expander("Connection diagnostics"):
            st.code(str(error))


def live_panel(snapshot, elapsed):
    completed = {r["PASS_NAME"]: r for r in snapshot.get("PASSES", [])}
    rows = []
    for index, (name, _) in enumerate(PASSES, 1):
        record = completed.get(name)
        state = (
            "done" if record else "running" if snapshot.get("CURRENT_PASS") == name else "waiting"
        )
        note = f"{record['LINKS_ADDED']:,} links found" if record else state.capitalize()
        seconds = f"{record['SECONDS']:.2f}s" if record else ""
        rows.append(
            f'<div class="live-pass {state}"><span class="state">{"✓" if record else index}</span><div><strong>{esc(label(name))}</strong><small>{note}</small></div><span class="seconds">{seconds}</span></div>'
        )
    pct = snapshot.get("MEMBERS", 0) / max(snapshot.get("SOURCE_ROWS", 1), 1)
    matched_label = percent(pct) if snapshot else "—"
    amount = compact_money(snapshot.get("OPEN_PAISE", 0)) if snapshot else "—"
    return (
        '<div class="batch-comparison" style="grid-template-columns:1.4fr 1fr"><div class="live-panel" id="pass-list">'
        + "".join(rows)
        + f'</div><div class="live-panel"><div class="live-caption">Measured progress inside Exasol</div><div class="metric-label" style="margin-top:45px">Automatically grouped</div><div class="metric-value green" id="live-matched">{matched_label}</div><div class="metric-label" style="margin-top:45px">Unreconciled receipts</div><div class="metric-value amber" id="live-unreconciled">{amount}</div><p class="live-caption" style="margin-top:45px">Matching, scoring and validation run in the database.<br>Updates read the committed audit snapshots.</p></div></div>'
    )


def run_reconciliation():
    started = perf_counter()
    scope_name = current_scope()
    close_day = str(st.session_state.get("close_date", date(2026, 10, 14)))
    clock = st.empty()
    panel = st.empty()
    phase_note = st.empty()
    previous_id = live.snapshot().get("RUN_ID")
    previous_panel = None

    def work():
        with scope(scope_name):
            if scope_name == "day":
                from milaan.daily import recon_day

                result = recon_day(close_day)
            else:
                result = recon()
            generate_explanations()
            return result

    with connect() as reader, ThreadPoolExecutor(max_workers=1) as executor:
        task = executor.submit(work)
        while not task.done():
            snapshot = live.snapshot(reader)
            if snapshot.get("RUN_ID") == previous_id:
                snapshot = {}
            elapsed = (
                (time() * 1000 - snapshot["STARTED_EPOCH_MS"]) / 1000
                if snapshot
                else perf_counter() - started
            )
            if snapshot.get("STATUS") == "COMPLETE":
                elapsed = snapshot["ELAPSED_SECONDS"]
                phase_note.caption("Matching complete · preparing evidence-backed explanations")
            clock.html(
                f'<div class="live-timer" id="live-timer" style="font-size:48px;margin:4px 0 12px">{elapsed:.1f}<span style="font-size:20px;color:#6d7c75;letter-spacing:0;margin-left:8px;font-weight:400">s elapsed</span></div>'
            )
            panel_key = (
                snapshot.get("RUN_ID"),
                snapshot.get("CURRENT_PASS"),
                snapshot.get("MEMBERS"),
                snapshot.get("STATUS"),
                len(snapshot.get("PASSES", [])),
            )
            if panel_key != previous_panel:
                panel.html(live_panel(snapshot, elapsed))
                previous_panel = panel_key
            sleep(1.0 if st.query_params.get("capture") == "1" else 0.35)
        result = task.result()
    st.cache_data.clear()
    st.session_state["completed_run"] = result["run_id"]
    st.toast("Reconciliation complete. Your exceptions are ready.", icon=":material/check_circle:")
    st.rerun()


def pass_timings(run_id):
    return read(
        "SELECT pass_name,seconds,links_added,profile_json FROM MILAAN_AUDIT.PASS_TIMING WHERE run_id={id!s}",
        {"id": run_id},
    )


def bar_chart(rows, field="LINKS_ADDED", unit="Receipt links"):
    names = [name for name, _ in PASSES if name != "CLASSIFY"]
    by_name = {r["PASS_NAME"]: r for r in rows}
    values = [float(by_name[name][field]) for name in names if name in by_name]
    labels = [label(name) for name in names if name in by_name]
    chart = go.Figure(
        go.Bar(
            x=values,
            y=labels,
            orientation="h",
            marker_color=["#1c9671", "#50b38b", "#a2ccb3", "#acc6b0", "#c4d6bf", "#d6e1cc"][
                : len(values)
            ],
            text=[f"{v:,.0f}" if field == "LINKS_ADDED" else f"{v:.2f}s" for v in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>%{x:,.0f} " + unit + "<extra></extra>",
        )
    )
    chart.update_layout(
        height=260,
        margin=dict(l=0, r=75, t=5, b=24),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
        font=dict(family="Inter", size=12, color="#6b7c6f"),
        xaxis=dict(showgrid=True, gridcolor="#eff2ec", zeroline=False, title=None),
        yaxis=dict(autorange="reversed", showgrid=False),
        bargap=0.44,
    )
    st.plotly_chart(chart, width="stretch", config={"displayModeBar": False})


def home(data):
    triggered = header(
        "Today's close" if current_scope() == "day" else "Full month close",
        "A clear view of your collections. Match the receipts; investigate the differences.",
        data,
        "Run today's close" if current_scope() == "day" else "Run reconciliation (full month)",
    )
    triggered = st.session_state.pop("run_requested", False) or triggered
    body = st.empty()
    if triggered:
        body.empty()
        with body.container():
            run_reconciliation()
        return
    with body.container():
        with st.container(key="home_results"):
            home_content(data)


def home_content(data):
    run = data.get("RUN")
    if is_running():
        st.info("A reconciliation is running. The run button unlocks when it finishes.")
    elif run and run["STATUS"] == "FAILED":
        st.warning("The last run stopped before completion. Reset the demo and retry.")
    if run and st.session_state.get("completed_run") == run["RUN_ID"]:
        st.success("Results and evidence-backed explanations are ready.")
    auto = data["MEMBERS"] / data["SOURCE_ROWS"] if data["SOURCE_ROWS"] else 0
    live_data = data.get("LIVE", {})
    pending = live_data.get("OPEN_PAISE", data["OPEN_PAISE"])
    before = live_data.get("BEFORE_PAISE", pending)
    daily = data.get("DAILY", {})
    new_today = sum(daily.get("new_source_counts", {}).values())
    metrics(
        [
            (
                "New records today" if daily else "Source records",
                f"{new_today if daily else data['SOURCE_ROWS']:,}",
                f"{data['SOURCE_ROWS']:,} available through this close"
                if daily
                else "Across four source files",
                "",
                f"{data['SOURCE_ROWS']:,} records",
            ),
            (
                "Automatically grouped",
                percent(auto),
                "Records in validated match groups",
                "green",
                f"{data['MEMBERS']:,} grouped records",
            ),
            (
                "Unreconciled receipts",
                compact_money(pending),
                compact_money(before) + " → " + compact_money(pending),
                "amber",
                rupees(pending),
            ),
            (
                "Exceptions found",
                f"{data['EXCEPTIONS']:,}",
                "Prioritised by impact and age",
                "",
                f"{data['EXCEPTIONS']:,} current exceptions",
            ),
        ]
    )
    presentation = st.query_params.get("present") == "1" or os.getenv("MILAAN_PRESENT") == "1"
    status = (
        "Ready for reconciliation"
        if run and run["STATUS"] == "READY"
        else (
            "Reconciliation complete"
            if presentation and run and run["STATUS"] == "COMPLETED"
            else (
                f"Last run · {run['SECONDS']:.2f}s"
                if run and run["SECONDS"] is not None
                else "Awaiting first reconciliation"
            )
        )
    )
    st.caption(
        status
        + " · Receipts awaiting a match; bank-only differences appear in the exceptions queue."
    )
    daily_timing = data.get("DAILY_TIMING", {})
    if daily_timing:
        st.caption(
            f"Core matching · {daily_timing['CORE_SECONDS']:.2f} s · Scoring and validation · {daily_timing['SCORING_VALIDATION_SECONDS']:.2f} s · Total · {daily_timing['TOTAL_SECONDS']:.2f} s"
        )
    reset_available = current_scope() == "month" or str(data.get("AS_OF_DATE")) == str(
        st.session_state.get("close_date", date(2026, 10, 14))
    )
    if st.button(
        "Reset demo", icon=":material/restart_alt:", disabled=is_running() or not reset_available
    ):
        reset_demo(current_scope(), str(st.session_state.get("close_date", date(2026, 10, 14))))
        st.cache_data.clear()
        st.session_state.pop("completed_run", None)
        st.toast("Demo reset. Source data and review history are retained.")
        st.rerun()
    if data["EXCEPTIONS"] and current_scope() == "month":
        st.button(
            "Review the 37-payment batch",
            on_click=open_exception,
            args=(showcase_id(), "MISSING_IN_LEDGER"),
            icon=":material/compare_arrows:",
        )
    left, right = st.columns([1.5, 1], gap="medium")
    with left, st.container(border=True, key="panel_home_matching"):
        section("Receipt links by matching pass", "Measured in Exasol")
        rows = pass_timings(run["RUN_ID"]) if run else []
        if rows:
            bar_chart(rows)
        else:
            markup(
                '<div class="empty-state"><strong>Ready for reconciliation</strong>Run the matching passes to see how receipts reconcile.</div>'
            )
        st.caption(
            "One group may link several records. Receipt links and source records use different denominators."
        )
    categories = read(
        'SELECT category,COUNT(*) N FROM MILAAN_RES."EXCEPTION" GROUP BY category ORDER BY N DESC'
    )
    with right, st.container(border=True, key="panel_home_categories"):
        section("Exceptions at a glance", f"{data['EXCEPTIONS']:,} total")
        if categories:
            markup(
                "".join(
                    f'<div class="summary-line"><span class="summary-label">{esc(label(r["CATEGORY"]))}</span><span class="summary-number">{r["N"]:,}</span></div>'
                    for r in categories[:6]
                )
            )
        else:
            st.caption("No unresolved exceptions in this run.")
        st.button(
            "Open exceptions queue",
            icon=":material/arrow_forward:",
            width="stretch",
            on_click=navigate,
            args=("Exceptions queue",),
        )
    with st.container(border=True, key="panel_home_reviews"):
        section("Priority reviews", "Highest impact first")
        rows = analytics.exceptions()[:3]
        if rows:
            columns = st.columns(len(rows), gap="medium")
            for col, row in zip(columns, rows, strict=True):
                with col:
                    tone = "red" if row["RISK_WEIGHT"] >= 5 else "amber"
                    markup(
                        f'<span class="chip {tone}">{esc(label(row["CATEGORY"]))}</span><p style="font-size:23px;font-weight:600;margin:12px 0 4px">{esc(rupees(row["AMOUNT_PAISE"]))}</p><p class="muted">{esc(row["LOAN_ID"])} · {row["AGE_BUSINESS_DAYS"]} business days</p>'
                    )
                    st.button(
                        "Review exception",
                        key="review_" + row["EXCEPTION_ID"],
                        width="stretch",
                        on_click=open_exception,
                        args=(row["EXCEPTION_ID"], "All"),
                    )
        else:
            markup(
                '<div class="insight">There are no current exception records. Run reconciliation to refresh the daily close.</div>'
            )


REVIEW_LABELS = {"ACCEPT": "Accepted", "REJECT": "Rejected", "ASSIGN": "Assigned"}
QUEUE_FILTERS = {
    "filter_channel": "All",
    "filter_age": "All",
    "filter_amount": "All",
    "filter_review": "All",
    "filter_search": "",
}


def open_exception(identifier, category=None):
    """Open an exception in the queue's evidence panel (used by the overview page)."""
    st.session_state["workspace"] = "Exceptions queue"
    st.session_state["queue_selected"] = identifier
    st.session_state["queue_revision"] = st.session_state.get("queue_revision", 0) + 1
    if category is not None:
        st.session_state.update(QUEUE_FILTERS)
        st.session_state["filter_category"] = category
        st.session_state["queue_page"] = 1


def scope_changed():
    # Each scope has its own run and exceptions: show its close and drop a panel from the other scope.
    st.session_state["workspace"] = "Close overview"
    st.session_state.pop("queue_selected", None)


def close_panel():
    st.session_state.pop("queue_selected", None)
    st.session_state["queue_revision"] = st.session_state.get("queue_revision", 0) + 1


def select_exception(identifier):
    st.session_state["queue_selected"] = identifier
    st.session_state["queue_revision"] = st.session_state.get("queue_revision", 0) + 1


def clear_filters():
    st.session_state.update(QUEUE_FILTERS)
    st.session_state["filter_category"] = "All"
    st.session_state["queue_page"] = 1


def indian(number):
    digits = str(int(number))
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(groups + [tail]) if groups else tail


def counted(name, count):
    return f"{name}  ·  {indian(count)}" if count is not None else name


def queue(data):
    header(
        "Exceptions queue",
        "Start with the highest-impact breaks. Select a row: its evidence opens beside the queue.",
        data,
    )
    info = read_queue_summary()
    categories = info["CATEGORIES"]
    total = sum(r["N"] for r in categories)
    high = sum(r["N"] for r in categories if r["RISK_WEIGHT"] >= 5)
    unidentified = sum(
        int(r["AMOUNT_PAISE"]) for r in categories if r["CATEGORY"] == "UNIDENTIFIED_CREDIT"
    )
    pending = data.get("LIVE", {}).get("OPEN_PAISE", data["OPEN_PAISE"])
    markup(
        '<div class="queue-kpis">'
        + "".join(
            f'<div class="queue-kpi"><div class="l">{esc(t)}</div><div class="v {tone}">{esc(v)}</div><div class="n">{esc(n)}</div></div>'
            for t, v, tone, n in (
                ("Open exceptions", indian(total), "", "Left after automatic matching"),
                (
                    "High risk",
                    indian(high),
                    "red",
                    "NACH returns posted as paid + receipts missing from bank",
                ),
                (
                    "Receipts awaiting a match",
                    compact_money(pending),
                    "amber",
                    f"Plus {compact_money(unidentified)} of unidentified bank credits in suspense",
                ),
                (
                    "Reviewed this run",
                    indian(info["REVIEWED"]),
                    "green",
                    "Decisions saved to the Exasol audit trail",
                ),
            )
        )
        + "</div>"
    )
    with st.container(border=True, key="panel_queue"):
        names = {r["CATEGORY"]: r for r in categories}
        options = ["All"] + [r["CATEGORY"] for r in categories]
        if st.session_state.get("filter_category") not in options:
            st.session_state["filter_category"] = "All"
        st.pills(
            "Issue",
            options,
            format_func=lambda x: (
                f"All issues  {indian(total)}"
                if x == "All"
                else f"{label(x)}  {indian(names[x]['N'])}"
            ),
            key="filter_category",
            label_visibility="collapsed",
        )
        category = st.session_state.get("filter_category") or "All"
        counts = read_filter_counts(category)
        for key, value in QUEUE_FILTERS.items():
            st.session_state.setdefault(key, value)
        tools = st.columns(
            [1.7, 1.15, 1.15, 1.25, 1, 0.5], gap="small", vertical_alignment="bottom"
        )
        search = tools[0].text_input(
            "Search",
            key="filter_search",
            placeholder="Search loan, receipt or payment ID",
            label_visibility="collapsed",
        )
        channel_names = {
            "All": "All channels",
            "UPI": "UPI",
            "NACH": "NACH auto-debit",
            "PG": "Payment gateway",
            "NEFT": "NEFT",
        }
        channel = tools[1].selectbox(
            "Channel",
            list(channel_names),
            format_func=lambda x: counted(
                channel_names[x], None if x == "All" else counts.get("ch:" + x)
            ),
            key="filter_channel",
        )
        age = tools[2].selectbox(
            "Business-day age",
            ["All", "0–1", "2–3", "4–7", "8+"],
            format_func=lambda x: counted(
                "Any age" if x == "All" else x + " days",
                None if x == "All" else counts.get("age:" + x),
            ),
            key="filter_age",
        )
        amount = tools[3].selectbox(
            "Amount",
            ["All", "Below ₹10,000", "₹10,000–₹25,000", "Above ₹25,000"],
            format_func=lambda x: counted(
                "Any amount" if x == "All" else x, None if x == "All" else counts.get("amt:" + x)
            ),
            key="filter_amount",
        )
        review = tools[4].selectbox(
            "Review status",
            ["All", "Not reviewed", "Accepted", "Rejected", "Assigned"],
            format_func=lambda x: "Any status" if x == "All" else x,
            key="filter_review",
        )
        tools[5].button("Clear", on_click=clear_filters, width="stretch", key="queue_clear")
        signature = (category, channel, age, amount, review, search.strip())
        if st.session_state.get("filter_signature") != signature:
            st.session_state["queue_page"] = 1
            st.session_state["filter_signature"] = signature
        page = st.session_state.setdefault("queue_page", 1)
        rows = analytics.queue_rows(category, channel, age, amount, review, search, (page - 1) * 50)
        matching = int(rows[0]["TOTAL_ROWS"]) if rows else 0
        selected_id = st.session_state.get("queue_selected")
        if selected_id:
            left, right = st.columns([1.4, 1], gap="medium")
        else:
            left, right = st.container(), None
        with left:
            if not rows:
                markup(
                    '<div class="empty-state"><strong>No exceptions in this view</strong>Try a different issue, channel, age, amount or search.</div>'
                )
            else:
                queue_table(
                    rows, selected_id, compact=bool(selected_id), page=page, signature=signature
                )
            foot = st.columns([2.4, 1, 1], gap="small", vertical_alignment="center")
            last = min(page * 50, matching)
            foot[0].caption(
                f"Showing {indian((page - 1) * 50 + 1)}–{indian(last)} of {indian(matching)} · priority = amount × max(age, 1) × risk weight"
                if rows
                else "Priority = amount × max(business-day age, 1) × risk weight."
            )
            if foot[1].button(
                "Previous", width="stretch", disabled=page == 1, icon=":material/chevron_left:"
            ):
                st.session_state["queue_page"] = page - 1
                st.rerun()
            if foot[2].button(
                "Next", width="stretch", disabled=last >= matching, icon=":material/chevron_right:"
            ):
                st.session_state["queue_page"] = page + 1
                st.rerun()
        if right is not None:
            with right:
                exception_panel(selected_id, [r["EXCEPTION_ID"] for r in rows])
    markup(
        '<div class="insight">Returned NACH debits and receipts missing from the bank carry a higher risk weight. A review decision is recorded separately from an approved accounting posting.</div>'
    )


def queue_table(rows, selected_id, compact, page, signature):
    import pandas as pd

    frame = pd.DataFrame(
        [
            {
                "#": indian(r["PRIORITY_RANK"]),
                "Risk": "● High" if r["RISK_WEIGHT"] >= 5 else "● Review",
                "Issue": label(r["CATEGORY"]),
                "Loan": r["LOAN_ID"] or "Unidentified",
                "Channel": r["CHANNEL"],
                "Amount": rupees(r["AMOUNT_PAISE"]),
                "Age": f"{r['AGE_BUSINESS_DAYS']} d",
                "Review": REVIEW_LABELS.get(r.get("REVIEW_ACTION"), "Not reviewed"),
                "Exception ID": r["EXCEPTION_ID"],
            }
            for r in rows
        ]
    )
    if compact:
        frame = frame.drop(columns=["Channel", "Exception ID"])
    ids = [r["EXCEPTION_ID"] for r in rows]

    def shade(row):
        chosen = ids[row.name] == selected_id
        return ["background-color:#e3f2ea" if chosen else "" for _ in row]

    styled = (
        frame.style.apply(shade, axis=1)
        .map(
            lambda v: (
                "color:#a14634;font-weight:600"
                if v == "● High"
                else "color:#926119;font-weight:600"
            ),
            subset=["Risk"],
        )
        .map(
            lambda v: {
                "Accepted": "color:#24734d;font-weight:600",
                "Rejected": "color:#a14634;font-weight:600",
                "Assigned": "color:#926119;font-weight:600",
            }.get(v, "color:#7c8a7f"),
            subset=["Review"],
        )
    )
    widths = (
        {"#": 62, "Risk": 78, "Issue": 195, "Loan": 120, "Amount": 108, "Age": 48, "Review": 100}
        if compact
        else {
            "#": 55,
            "Risk": 85,
            "Issue": 250,
            "Loan": 135,
            "Channel": 80,
            "Amount": 120,
            "Age": 60,
            "Review": 110,
            "Exception ID": 190,
        }
    )
    chosen = st.dataframe(
        styled,
        width="stretch",
        height=min(640, 38 + 35 * len(rows)),
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        key=f"queue_table_{signature}_{page}_{compact}_{st.session_state.get('queue_revision', 0)}",
        column_config={
            name: st.column_config.Column(width=w)
            for name, w in widths.items()
            if name in frame.columns
        },
    )
    if chosen.selection.rows:
        select_exception(ids[chosen.selection.rows[0]])
        st.rerun()


def batch_block(row, batch):
    missing = [p for p in batch["PAYMENTS"] if p["RECEIPT_STATUS"] != "Matched"]
    equation = [
        (batch["GROSS_PAISE"], "Gross"),
        (batch["FEE_PAISE"], "Fees"),
        (batch["GST_PAISE"], "GST"),
    ]
    if batch["REFUND_PAISE"]:
        # Gross includes negative refund rows; add them back for the collection total.
        equation[0] = (batch["GROSS_PAISE"] + batch["REFUND_PAISE"], "Gross collections")
        equation.append((batch["REFUND_PAISE"], "Refunds"))
    pieces = []
    for index, (amount, title) in enumerate(equation):
        if index:
            pieces.append('<span class="op">−</span>')
        pieces.append(f"<div><strong>{rupees(amount)}</strong><small>{title}</small></div>")
    pieces.append(
        f'<span class="op">=</span><div><strong style="color:#158568">{rupees(batch["NET_PAISE"])}</strong><small>Bank credit</small></div>'
    )
    payments = sorted(batch["PAYMENTS"], key=lambda p: p["RECEIPT_STATUS"] == "Matched")
    table = "".join(
        f'<tr class="{"miss" if p["RECEIPT_STATUS"] != "Matched" else ""}"><td>{esc(p["PG_PAYMENT_ID"])}</td><td>{esc(p["LOAN_ID"])}</td><td class="num">{rupees(p["GROSS_PAISE"])}</td><td>{esc(p["RECEIPT_STATUS"])}</td></tr>'
        for p in payments
    )
    missing_note = (
        f"{len(missing)} missing: {esc(row['LOAN_ID'])}" if missing else "All receipts posted"
    )
    markup(
        f'<div class="panel-sh"><span>One settlement, every receipt</span><small>PayFast · {esc(batch["BATCH_ID"])}</small></div>'
        f'<div class="trio" id="batch-trio"><div><small>Bank credit</small><b>{rupees(batch["BANK_CREDIT_PAISE"])}</b><em>{business_date(batch["VALUE_DATE"])} · {esc(batch["BANK_REF"])}</em></div>'
        f"<div><small>Gateway batch</small><b>{batch['PAYMENT_COUNT']} payments</b><em>Gross {rupees(batch['GROSS_PAISE'])}</em></div>"
        f'<div class="warn"><small>Ledger receipts</small><b>{batch["MATCHED_RECEIPTS"]} matched</b><em>{missing_note}</em></div></div>'
        f'<div class="panel-eq" id="settlement-equation">{"".join(pieces)}</div>'
        f'<div class="panel-sh"><span>All {batch["PAYMENT_COUNT"]} gateway payments</span><small>Missing receipt first</small></div>'
        f'<div class="pays" id="batch-payments"><table><thead><tr><th>Payment</th><th>Loan</th><th class="num">Amount</th><th>Receipt</th></tr></thead><tbody>{table}</tbody></table></div>'
    )


def exception_panel(identifier, page_ids):
    row = analytics.detail(identifier)
    with st.container(border=True, key="panel_detail", height=900):
        if not row:
            markup(
                '<div class="empty-state"><strong>Not in the current run</strong>This exception was resolved or the run changed. Choose another row.</div>'
            )
            st.button("Close", on_click=close_panel, key="panel_close_missing")
            return
        position = page_ids.index(identifier) if identifier in page_ids else -1
        head = st.columns([3, 0.6, 0.6, 0.6], gap="small", vertical_alignment="center")
        head[0].caption(
            f"{position + 1} of {len(page_ids)} on this page"
            if position >= 0
            else "Not in the current view"
        )
        head[1].button(
            "",
            icon=":material/keyboard_arrow_up:",
            key="panel_prev",
            help="Previous exception",
            disabled=position <= 0,
            on_click=select_exception,
            args=(page_ids[position - 1] if position > 0 else identifier,),
            width="stretch",
        )
        head[2].button(
            "",
            icon=":material/keyboard_arrow_down:",
            key="panel_next",
            help="Next exception",
            disabled=position < 0 or position >= len(page_ids) - 1,
            on_click=select_exception,
            args=(page_ids[position + 1] if 0 <= position < len(page_ids) - 1 else identifier,),
            width="stretch",
        )
        head[3].button(
            "",
            icon=":material/close:",
            key="panel_close",
            help="Close",
            on_click=close_panel,
            width="stretch",
        )
        evidence = json.loads(row["EVIDENCE"])
        records = analytics.evidence_records(evidence)
        customer = next(
            (r.get("CUSTOMER_NAME") for r in records.get("Ledger", []) if r.get("CUSTOMER_NAME")),
            "",
        )
        high = row["RISK_WEIGHT"] >= 5
        markup(
            f'<div class="panel-title"><span class="chip {"red" if high else "amber"}">{"High risk" if high else "Needs review"}</span><span class="chip">{esc(label(row["CATEGORY"]))}</span><span class="chip">{esc(row["EXCEPTION_ID"])}</span></div>'
            f'<div class="panel-amount">{rupees(row["AMOUNT_PAISE"])}</div>'
            f'<div class="panel-meta"><div><small>Loan</small><span>{esc(row["LOAN_ID"] or "Unidentified")}</span></div><div><small>Customer</small><span>{esc(customer or "—")}</span></div>'
            f"<div><small>Channel · age</small><span>{esc(row['CHANNEL'])} · {row['AGE_BUSINESS_DAYS']} days</span></div><div><small>Risk weight</small><span>{row['RISK_WEIGHT']}</span></div></div>"
        )
        explanation = row["EXPLANATION"] or row["SUGGESTED_ACTION"]
        markup(
            f'<div class="explanation" id="explanation-callout"><div class="explanation-label">What the evidence tells us · written inside Exasol</div>{esc(explanation)}</div>'
        )
        difference = {
            "MISSING_IN_LEDGER": "The bank batch reconciles, but this gateway payment is missing from the ledger.",
            "PARTIAL_PAYMENT": f"The ledger shows {rupees(evidence['amount_paise'])}; the bank candidate contains {rupees(evidence.get('bank_paise'))}.",
            "NACH_BOUNCE_MISPOSTED": "The ledger status is PAID, while the NACH return reports a failed collection.",
            "DUPLICATE_POSTING": "Two ledger receipts share one reference, loan and amount, but there is only one bank credit.",
            "NAME_MISMATCH": "The candidate amount agrees, but payer or reference checks did not support an automatic match.",
        }.get(row["CATEGORY"])
        if difference:
            markup(f'<div class="difference">{esc(difference)}</div>')
        batch = analytics.batch_evidence(evidence) if row["CATEGORY"] == "MISSING_IN_LEDGER" else {}
        if batch:
            batch_block(row, batch)
        shown = [
            name
            for name in ("Ledger", "Bank", "Gateway", "NACH")
            if records.get(name)
            or name in ("Ledger", "Bank")
            or (name == "Gateway" and row["CHANNEL"] == "PG")
        ]
        markup(
            '<div class="panel-sh"><span>Source records</span><small>Amounts in rupees</small></div><div class="panel-cards">'
            + "".join(source_card(name, records.get(name, []), row["CATEGORY"]) for name in shown)
            + "</div>"
        )
        decision_form(identifier, row)
        with st.expander("Structured evidence & references"):
            st.json(display_evidence(evidence))


def decision_form(identifier, row):
    with st.container(key="panel_decision"):
        markup(
            '<div class="panel-sh"><span>Record a decision</span><small>Saved to the Exasol audit trail</small></div>'
        )
        with st.form("review_decision", clear_on_submit=False):
            left, right = st.columns(2)
            analyst = left.text_input("Analyst", value="Hemanth Chilakala")
            assignee = right.text_input("Assign to", placeholder="Collections owner")
            note = st.text_area(
                "Decision note",
                placeholder="Add the checks you performed or the next step.",
                height=80,
            )
            buttons = st.columns(3)
            accept = buttons[0].form_submit_button(
                "Accept", type="primary", width="stretch", icon=":material/check:"
            )
            reject = buttons[1].form_submit_button(
                "Reject", width="stretch", icon=":material/close:"
            )
            assign = buttons[2].form_submit_button(
                "Assign", width="stretch", icon=":material/person_add:"
            )
            action = "ACCEPT" if accept else "REJECT" if reject else "ASSIGN" if assign else None
            if action:
                if not analyst.strip():
                    st.warning("Enter the analyst name before saving a decision.")
                elif action == "ASSIGN" and not assignee.strip():
                    st.warning("Enter an assignee before assigning this exception.")
                else:
                    identifier_saved = analytics.decision(
                        identifier, action, analyst, assignee, note
                    )
                    st.cache_data.clear()
                    # Rerun so the queue row and the summary strip show the new review state.
                    st.session_state["decision_saved"] = (identifier, identifier_saved)
                    st.rerun()
        saved = st.session_state.get("decision_saved")
        if saved and saved[0] == identifier:
            st.session_state.pop("decision_saved")
            st.toast("Decision saved to Exasol · " + saved[1][:8], icon=":material/check_circle:")
            st.success("Decision saved to the Exasol audit trail.")
        st.caption(
            "Accepting records your review. Posting or reversing a real receipt still needs a separate accounting approval."
        )
        audit = query(
            "SELECT decision_action,analyst,assignee,note,CONVERT_TZ(created_at,DBTIMEZONE,'Asia/Kolkata') created_at FROM MILAAN_AUDIT.DECISION WHERE exception_id={id!s} AND run_id={run!s} ORDER BY created_at DESC LIMIT 10",
            {"id": identifier, "run": row["RUN_ID"]},
        )
        if audit:
            markup('<div class="panel-sh"><span>Recent review activity</span></div>')
            st.dataframe(
                [
                    {
                        "Decision": r["DECISION_ACTION"].capitalize(),
                        "Analyst": r["ANALYST"],
                        "Assigned to": r["ASSIGNEE"] or "—",
                        "Note": r["NOTE"] or "—",
                        "Time": ist_timestamp(r["CREATED_AT"]),
                    }
                    for r in audit
                ],
                hide_index=True,
                width="stretch",
            )


def source_card(title, records, category):
    key_missing = (
        title == "Ledger" and category in ("MISSING_IN_LEDGER", "UNIDENTIFIED_CREDIT")
    ) or (title == "Bank" and category in ("MISSING_IN_BANK", "NACH_BOUNCE_MISPOSTED"))
    if not records:
        text = {
            "Ledger": "No receipt in the ledger for this gateway payment. That is the break."
            if category == "MISSING_IN_LEDGER"
            else "No ledger receipt passed the matching rules for this credit."
            if category == "UNIDENTIFIED_CREDIT"
            else "No linked ledger record.",
            "Bank": "No bank credit satisfies the reference, amount and business-day checks. That is the break."
            if category == "MISSING_IN_BANK"
            else "No credit: the mandate debit was returned."
            if category == "NACH_BOUNCE_MISPOSTED"
            else "No linked bank record.",
            "Gateway": "Not a gateway payment.",
            "NACH": "No NACH return for this item.",
        }[title]
        return f'<div class="src-card {"missing" if key_missing else ""}"><div class="src-head">{esc(title)}<span class="chip {"amber" if key_missing else ""}">No record</span></div><div class="src-none">{esc(text)}</div></div>'
    field_names = {
        "LEDGER_ID": "Receipt ID",
        "LOAN_ID": "Loan",
        "CUSTOMER_NAME": "Customer",
        "EMI_DUE_DATE": "EMI due",
        "AMOUNT_PAISE": "Amount",
        "EXTERNAL_REF": "Reference",
        "POSTED_DATE": "Posted",
        "CREDIT_PAISE": "Bank credit",
        "DEBIT_PAISE": "Bank debit",
        "GROSS_PAISE": "Gross",
        "FEE_PAISE": "Gateway fee",
        "GST_ON_FEE_PAISE": "GST on fee",
        "NET_PAISE": "Net",
        "BANK_TXN_ID": "Transaction ID",
        "BANK_REF": "Bank reference",
        "PG_PAYMENT_ID": "Payment ID",
        "ORDER_REF": "Loan reference",
        "SETTLEMENT_BATCH_ID": "Batch",
        "SETTLEMENT_UTR": "Settlement ref",
        "NARRATION": "Narration",
        "UMRN": "Mandate (UMRN)",
    }
    body = ""
    for record in records:
        for key, value in record.items():
            if key == "DEBIT_PAISE" and not value:
                continue
            if key.endswith("PAISE"):
                value = rupees(value)
            elif key.endswith("DATE"):
                value = business_date(value)
            attention = (
                (key in ("STATUS", "RETURN_REASON") and category == "NACH_BOUNCE_MISPOSTED")
                or (key in ("AMOUNT_PAISE", "CREDIT_PAISE") and category == "PARTIAL_PAYMENT")
                or (key == "LEDGER_ID" and category == "DUPLICATE_POSTING")
            )
            name = field_names.get(key, key.replace("_", " ").capitalize())
            body += f'<div class="src-f {"att" if attention else ""}"><small>{esc(name)}</small><span>{esc(value)}</span></div>'
    return f'<div class="src-card"><div class="src-head">{esc(title)}<span class="chip green">Record found</span></div><div class="src-body">{body}</div></div>'


def accuracy(data):
    header(
        "Accuracy & performance",
        "Measured results with known answers. Inspect correctness alongside execution time.",
        data,
    )
    scores = read("SELECT * FROM MILAAN_RES.SCORE ORDER BY break_type")
    overall = next((r for r in scores if r["BREAK_TYPE"] == "OVERALL"), None)
    if not overall:
        markup(
            '<div class="empty-state"><strong>No completed measurements</strong>Run reconciliation from the daily close to score the matching results.</div>'
        )
        return
    rows = pass_timings(overall["RUN_ID"])
    run = data.get("RUN")
    metrics(
        [
            (
                "Link precision",
                percent(overall["PRECISION_VALUE"], 3),
                "Correct links / predicted links",
                "green",
                percent(overall["PRECISION_VALUE"], 3),
            ),
            (
                "Link recall",
                percent(overall["RECALL_VALUE"], 3),
                "Found links / expected links",
                "green",
                percent(overall["RECALL_VALUE"], 3),
            ),
            (
                "False matches",
                f"{overall['FALSE_POSITIVE']:,}",
                "Incorrect predicted links",
                "",
                overall["FALSE_POSITIVE"],
            ),
            (
                "Reconciliation time",
                f"{run['SECONDS']:.2f}s" if run and run["SECONDS"] is not None else "—",
                "Includes scoring and validation",
                "",
                run["SECONDS"] if run else "",
            ),
        ]
    )
    markup(
        '<div class="insight">Measured on synthetic data with known answers. Matching uses source evidence; separate ground truth scores the resulting links. Compare normal, reused blind, hard (tuned) and hard (blind) cases below.</div>'
    )
    with st.container(border=True, key="panel_accuracy"):
        validation_path = ROOT / "docs/validation_results.json"
        if validation_path.exists():
            from scripts.validate_holdout import comparison_rows

            section("Four accuracy sets", "Rules frozen before these runs · 1M records each")
            st.dataframe(
                comparison_rows(json.loads(validation_path.read_text())),
                hide_index=True,
                width="stretch",
            )
            st.caption(
                "Normal and seed 20261025 are regression checks. Hard seed 20261104 informed reversal handling; newly unseen hard seed 20261105 was measured after freezing the rules."
            )
        section("Accuracy by scenario", "— = no expected or predicted links")
        st.dataframe(
            [
                {
                    "Scenario": label(r["BREAK_TYPE"]),
                    "Correct links": r["TRUE_POSITIVE"],
                    "False links": r["FALSE_POSITIVE"],
                    "Missed links": r["FALSE_NEGATIVE"],
                    "Precision": percent(r["PRECISION_VALUE"], 3),
                    "Recall": percent(r["RECALL_VALUE"], 3),
                }
                for r in scores
                if r["BREAK_TYPE"] != "OVERALL"
            ],
            hide_index=True,
            width="stretch",
            height=430,
            column_config={"Scenario": st.column_config.TextColumn(width="large")},
        )
    with st.container(border=True, key="panel_performance"):
        section("Execution by pass", "Wall-clock time")
        order = {name: i for i, (name, _) in enumerate(PASSES)}
        rows = sorted(rows, key=lambda r: order.get(r["PASS_NAME"], 99))
        st.dataframe(
            [
                {
                    "Pass": label(r["PASS_NAME"]),
                    "Time": f"{r['SECONDS']:.2f}s",
                    "Receipt links": r["LINKS_ADDED"],
                }
                for r in rows
            ],
            hide_index=True,
            width="stretch",
        )
    with st.expander("Exasol's execution profiling"):
        selected = (
            st.selectbox("Inspect a pass", [r["PASS_NAME"] for r in rows], format_func=label)
            if rows
            else None
        )
        record = next((r for r in rows if r["PASS_NAME"] == selected), None)
        if record:
            st.dataframe(
                json.loads(record["PROFILE_JSON"] or "[]"), hide_index=True, width="stretch"
            )
    st.caption(
        "Source membership is validated against conflicting match groups. Batch and split relationships share one group. Explanation generation and profiling flush are timed separately."
    )


def how(data):
    header(
        "How Milaan works",
        "Four source files become one evidence-backed reconciliation workflow.",
        data,
    )
    markup(
        '<div class="process-grid"><div class="process-card"><div class="process-step">01 / Bring the sources together</div><strong>Ledger, bank, gateway & NACH</strong><p>Seeded synthetic files are bulk-imported into Exasol. References, names and dates are normalised with SQL.</p></div><div class="process-card"><div class="process-step">02 / Reconcile inside Exasol</div><strong>Seven explainable passes</strong><p>SQL joins, windows and database-side scripts identify unique matches. Unresolved records become prioritised exceptions.</p></div><div class="process-card"><div class="process-step">03 / Review with context</div><strong>Evidence, decision & audit</strong><p>The analyst sees linked source records and a deterministic explanation, then records a review or assigns an owner.</p></div></div>'
    )
    descriptions = {
        "EXACT": "A unique reference, amount and value date agree.",
        "PG_BATCH": "Gateway net amounts sum to a unique bank credit; gross payments agree with ledger receipts.",
        "FEE_AWARE": "The payment less fees and GST agrees with the net bank settlement.",
        "TOLERANT": "Loan, amount and reference suffix agree within three business days.",
        "FUZZY": "Blocked candidates pass name and reference similarity thresholds.",
        "SPLIT_MERGE": "One unique subset of two or three credits equals a receipt. Groups are capped at 12 candidates.",
        "CLASSIFY": "Remaining records receive a category, business-day age, risk weight and suggested action.",
    }
    with st.container(border=True, key="panel_sequence"):
        section("The matching sequence", "Only unmatched keys enter the next pass")
        markup(
            "".join(
                f'<div class="pass-row"><span class="pass-index">{i:02}</span><strong>{esc(label(name))}</strong><span>{esc(descriptions[name])}</span></div>'
                for i, (name, _) in enumerate(PASSES, 1)
            )
        )
    left, right = st.columns(2, gap="medium")
    with left, st.container(border=True, key="panel_trust"):
        section("Why the result is traceable")
        st.write(
            "Every match carries a rule and evidence. The final conflict check rejects source records assigned to different groups. Review decisions retain the reconciliation run, analyst, note and timestamp."
        )
    with right, st.container(border=True, key="panel_platform"):
        section("Where the work happens")
        st.write(
            "Exasol performs imports, normalisation, matching, explanations and scoring. Python orchestrates the workflow; the dashboard retrieves aggregates and small result pages."
        )
    markup(
        '<div class="insight">All data is synthetic, generated by generator/. No real customer, bank or employer data is used. Explanations are deterministic templates inside Exasol; no external inference API is required.</div>'
    )
