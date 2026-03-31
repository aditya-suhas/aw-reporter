"""Streamlit Web Dashboard for AW Reporter.

Run: streamlit run dashboard.py
"""
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta
import json

from storage import AwReporterDB
from config import DB_PATH

st.set_page_config(page_title="AW Reporter Dashboard", page_icon="📊", layout="wide")


def get_db():
    return AwReporterDB(db_path=DB_PATH)


def main():
    st.title("📊 AW Reporter Dashboard")

    db = get_db()

    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
        "Score Trends", "Domain Analysis", "Focus & Flow", "Streaks", "Reports", "Health & Performance"
    ])

    with tab1:
        render_score_trends(db)
    with tab2:
        render_domain_analysis(db)
    with tab3:
        render_focus_flow(db)
    with tab4:
        render_streaks(db)
    with tab5:
        render_reports(db)
    with tab6:
        render_health(db)


def render_score_trends(db):
    st.header("Score Trends")

    all_metrics = db.get_all_metrics()
    if not all_metrics:
        st.info("No data yet. Run `python3 main.py` to generate your first report.")
        return

    df = pd.DataFrame(all_metrics)
    df["date"] = pd.to_datetime(df["date"])

    # Summary stats
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Average Score", f"{df['score'].mean():.1f}")
    with col2:
        st.metric("Median Score", f"{df['score'].median():.1f}")
    with col3:
        st.metric("Best Score", f"{df['score'].max()}")
    with col4:
        if len(df) >= 2:
            trend = df["score"].iloc[-1] - df["score"].iloc[-2]
            st.metric("Latest Score", f"{df['score'].iloc[-1]}", delta=f"{trend:+.0f}")
        else:
            st.metric("Latest Score", f"{df['score'].iloc[-1]}")

    # Score line chart
    fig = px.line(df, x="date", y="score", title="Daily Productivity Score",
                  markers=True, line_shape="spline")
    fig.update_layout(yaxis_range=[0, 100], yaxis_title="Score", xaxis_title="")
    fig.add_hline(y=70, line_dash="dash", line_color="green", annotation_text="Good (70)")
    fig.add_hline(y=50, line_dash="dash", line_color="orange", annotation_text="OK (50)")
    st.plotly_chart(fig, use_container_width=True)

    # Sub-score stacked area
    sub_cols = ["deep_work_quality", "goal_alignment", "focus_block_quality",
                "distraction_penalty", "context_switch_penalty"]
    if all(c in df.columns for c in sub_cols):
        fig2 = go.Figure()
        colors = ["#4361ee", "#f72585", "#7209b7", "#06d6a0", "#ffd166"]
        for col, color in zip(sub_cols, colors):
            fig2.add_trace(go.Scatter(
                x=df["date"], y=df[col], mode="lines", name=col.replace("_", " ").title(),
                stackgroup="one", line=dict(color=color)
            ))
        fig2.update_layout(title="Sub-Score Breakdown Over Time",
                          yaxis_title="Points", xaxis_title="")
        st.plotly_chart(fig2, use_container_width=True)

    # Calendar heatmap
    if len(df) >= 7:
        fig3 = px.density_heatmap(df, x=df["date"].dt.dayofweek, y=df["date"].dt.isocalendar().week.astype(int),
                                   z="score", color_continuous_scale="RdYlGn",
                                   title="Score Calendar Heatmap")
        fig3.update_layout(
            xaxis=dict(tickmode="array", tickvals=list(range(7)),
                       ticktext=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]),
            yaxis_title="Week",
            xaxis_title="Day"
        )
        st.plotly_chart(fig3, use_container_width=True)


def render_domain_analysis(db):
    st.header("Domain Analysis")

    domain_data = db.get_domain_data()
    if not domain_data:
        st.info("No domain data yet.")
        return

    df = pd.DataFrame(domain_data)
    df["date"] = pd.to_datetime(df["date"])

    # Date range selector
    col1, col2 = st.columns(2)
    with col1:
        start = st.date_input("Start date", value=df["date"].min().date())
    with col2:
        end = st.date_input("End date", value=df["date"].max().date())

    mask = (df["date"].dt.date >= start) & (df["date"].dt.date <= end)
    filtered = df[mask]

    if filtered.empty:
        st.warning("No data in selected range.")
        return

    # Stacked bar chart over time
    fig = px.bar(filtered, x="date", y="minutes", color="domain_name",
                 title="Domain Allocation Over Time",
                 color_discrete_map={
                     "Programming & AI Development": "#4361ee",
                     "JEE Preparation": "#f72585",
                     "School Academics": "#7209b7",
                     "Creative Output": "#3a0ca3",
                     "Intellectual Exploration": "#4cc9f0",
                     "Systems & Meta-Improvement": "#06d6a0",
                     "Maintenance & Admin": "#ffd166",
                     "Recreation": "#ef476f",
                     "Miscellaneous": "#adb5bd",
                 })
    fig.update_layout(yaxis_title="Minutes", xaxis_title="", barmode="stack")
    st.plotly_chart(fig, use_container_width=True)

    # Pie chart for selected range
    totals = filtered.groupby("domain_name")["minutes"].sum().reset_index()
    fig2 = px.pie(totals, values="minutes", names="domain_name",
                  title="Domain Distribution (Selected Range)",
                  color="domain_name",
                  color_discrete_map={
                      "Programming & AI Development": "#4361ee",
                      "JEE Preparation": "#f72585",
                      "School Academics": "#7209b7",
                      "Creative Output": "#3a0ca3",
                      "Intellectual Exploration": "#4cc9f0",
                      "Systems & Meta-Improvement": "#06d6a0",
                      "Maintenance & Admin": "#ffd166",
                      "Recreation": "#ef476f",
                      "Miscellaneous": "#adb5bd",
                  })
    st.plotly_chart(fig2, use_container_width=True)

    # Domain drill-down
    st.subheader("Domain Drill-Down")
    selected_domain = st.selectbox("Select domain", totals["domain_name"].tolist())
    domain_df = filtered[filtered["domain_name"] == selected_domain]
    fig3 = px.bar(domain_df, x="date", y="minutes",
                  title=f"{selected_domain} — Daily Minutes")
    st.plotly_chart(fig3, use_container_width=True)


def render_focus_flow(db):
    st.header("Focus & Flow")

    all_metrics = db.get_all_metrics()
    if not all_metrics:
        st.info("No data yet.")
        return

    df = pd.DataFrame(all_metrics)
    df["date"] = pd.to_datetime(df["date"])

    # Focus blocks per day
    fig = px.bar(df, x="date", y="focus_block_count",
                 title="Focus Blocks Per Day", color_discrete_sequence=["#4361ee"])
    fig.update_layout(yaxis_title="Number of Blocks", xaxis_title="")
    st.plotly_chart(fig, use_container_width=True)

    # Longest block trend
    fig2 = px.line(df, x="date", y="longest_block_min",
                   title="Longest Focus Block Duration", markers=True,
                   line_shape="spline")
    fig2.update_layout(yaxis_title="Minutes", xaxis_title="")
    st.plotly_chart(fig2, use_container_width=True)

    # Deep work trend
    fig3 = px.area(df, x="date", y="deep_work_min",
                   title="Deep Work Minutes Per Day",
                   color_discrete_sequence=["#06d6a0"])
    fig3.update_layout(yaxis_title="Minutes", xaxis_title="")
    st.plotly_chart(fig3, use_container_width=True)

    # Flow states
    flow_states = db.get_flow_states()
    if flow_states:
        flow_df = pd.DataFrame(flow_states)
        flow_df["date"] = pd.to_datetime(flow_df["date"])

        flow_per_day = flow_df.groupby("date").size().reset_index(name="count")
        fig4 = px.bar(flow_per_day, x="date", y="count",
                      title="Flow States Per Day", color_discrete_sequence=["#7209b7"])
        fig4.update_layout(yaxis_title="Count", xaxis_title="")
        st.plotly_chart(fig4, use_container_width=True)

        # Trigger/breaker analysis
        st.subheader("Flow Trigger & Breaker Analysis")
        col1, col2 = st.columns(2)
        with col1:
            triggers = flow_df["trigger_app"].value_counts().head(10)
            st.write("**Top Flow Triggers**")
            st.bar_chart(triggers)
        with col2:
            breakers = flow_df["breaker_app"].value_counts().head(10)
            st.write("**Top Flow Breakers**")
            st.bar_chart(breakers)
    else:
        st.info("No flow states detected yet.")


def render_streaks(db):
    st.header("Streaks & Records")

    personal_bests = db.get_personal_bests()
    if not personal_bests:
        st.info("No data yet.")
        return

    # Personal bests table
    st.subheader("Personal Bests")
    bests_data = []
    for key, val in personal_bests.items():
        if isinstance(val, dict):
            bests_data.append({"Record": key.replace("_", " ").title(),
                             "Value": val.get("value", val),
                             "Date": val.get("date", "")})
        else:
            bests_data.append({"Record": key.replace("_", " ").title(),
                             "Value": val, "Date": ""})
    st.table(pd.DataFrame(bests_data))

    # Streak history charts
    streak_types = ["above_50", "above_70", "deep_work_30m", "low_entertainment"]
    streak_labels = {
        "above_50": "Score Above 50",
        "above_70": "Score Above 70",
        "deep_work_30m": "30+ Min Deep Work",
        "low_entertainment": "Under 60 Min Entertainment",
    }

    for streak_type in streak_types:
        history = db.get_streak_history(streak_type)
        if history:
            sdf = pd.DataFrame(history)
            sdf["date"] = pd.to_datetime(sdf["date"])
            fig = px.line(sdf, x="date", y="current_streak",
                         title=f"Streak: {streak_labels.get(streak_type, streak_type)}",
                         markers=True)
            fig.update_layout(yaxis_title="Days", xaxis_title="")
            st.plotly_chart(fig, use_container_width=True)

    # Active streaks
    today = datetime.now().strftime("%Y-%m-%d")
    current_streaks = db.get_streaks(today)
    if current_streaks:
        st.subheader("Active Streaks")
        for stype, data in current_streaks.items():
            label = streak_labels.get(stype, stype)
            current = data["current"]
            best = data["best"]
            if current > 0:
                st.success(f"🔥 **{label}**: {current} day{'s' if current != 1 else ''} (best: {best})")
            else:
                st.warning(f"💤 **{label}**: Streak broken (best: {best})")


def render_reports(db):
    st.header("Report Archive")

    all_metrics = db.get_all_metrics()
    if not all_metrics:
        st.info("No reports yet.")
        return

    dates = [m["date"] for m in all_metrics]
    dates.reverse()

    col1, col2 = st.columns([1, 3])
    with col1:
        selected_date = st.selectbox("Select date", dates)
        report_type = st.radio("Report type", ["daily", "weekly"])

        # Score range filter
        st.subheader("Filter by Score")
        min_score = st.slider("Min score", 0, 100, 0)
        max_score = st.slider("Max score", 0, 100, 100)

        filtered_dates = [m["date"] for m in all_metrics
                         if min_score <= m["score"] <= max_score]
        if filtered_dates:
            st.write(f"**{len(filtered_dates)} days** in range {min_score}-{max_score}")
            for d in filtered_dates[:10]:
                score = next(m["score"] for m in all_metrics if m["date"] == d)
                st.write(f"  {d}: {score}/100")

    with col2:
        html = db.get_report(selected_date, report_type)
        if html:
            import streamlit.components.v1 as components
            components.html(html, height=800, scrolling=True)
        else:
            st.warning(f"No {report_type} report found for {selected_date}")


def render_health(db):
    st.header("Health & Performance")

    health_data = db.get_health_data()
    if not health_data:
        st.info("Configure Fitbit to see health data. Set FITBIT_CLIENT_ID and FITBIT_CLIENT_SECRET environment variables.")
        return

    df = pd.DataFrame(health_data)
    df["date"] = pd.to_datetime(df["date"])
    df["sleep_hours"] = df["sleep_minutes"] / 60

    # Join with productivity scores
    all_metrics = db.get_all_metrics()
    if all_metrics:
        metrics_df = pd.DataFrame(all_metrics)
        metrics_df["date"] = pd.to_datetime(metrics_df["date"])
        df = df.merge(metrics_df[["date", "score", "entertainment_min", "switches", "deep_work_min"]],
                      on="date", how="left")

    # Summary stats
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Avg Sleep", f"{df['sleep_hours'].mean():.1f}h")
    with col2:
        st.metric("Avg Steps", f"{df['steps'].mean():,.0f}")
    with col3:
        avg_rhr = df[df["resting_hr"] > 0]["resting_hr"].mean()
        st.metric("Avg Resting HR", f"{avg_rhr:.0f} bpm" if pd.notna(avg_rhr) else "N/A")
    with col4:
        st.metric("Avg Active Min", f"{df['active_minutes'].mean():.0f}")

    # Sleep duration trend
    fig = px.bar(df, x="date", y="sleep_hours", title="Sleep Duration (hours)",
                 color_discrete_sequence=["#7209b7"])
    fig.add_hline(y=7, line_dash="dash", line_color="green", annotation_text="7h target")
    fig.update_layout(yaxis_title="Hours", xaxis_title="")
    st.plotly_chart(fig, use_container_width=True)

    # Sleep vs Score scatter
    if "score" in df.columns and df["score"].notna().any():
        fig2 = px.scatter(df, x="sleep_hours", y="score",
                          title="Sleep Duration vs Productivity Score",
                          trendline="ols", color_discrete_sequence=["#4361ee"])
        fig2.update_layout(xaxis_title="Sleep (hours)", yaxis_title="Score")
        st.plotly_chart(fig2, use_container_width=True)

    # Daily steps bar
    fig3 = px.bar(df, x="date", y="steps", title="Daily Steps",
                  color_discrete_sequence=["#06d6a0"])
    fig3.add_hline(y=10000, line_dash="dash", line_color="green", annotation_text="10k target")
    fig3.update_layout(yaxis_title="Steps", xaxis_title="")
    st.plotly_chart(fig3, use_container_width=True)

    # Resting HR trend
    hr_df = df[df["resting_hr"] > 0]
    if not hr_df.empty:
        fig4 = px.line(hr_df, x="date", y="resting_hr", title="Resting Heart Rate Trend",
                       markers=True, line_shape="spline", color_discrete_sequence=["#e74c3c"])
        fig4.update_layout(yaxis_title="BPM", xaxis_title="")
        st.plotly_chart(fig4, use_container_width=True)

    # HRV trend
    hrv_df = df[df["hrv_daily_rmssd"] > 0] if "hrv_daily_rmssd" in df.columns else pd.DataFrame()
    if not hrv_df.empty:
        fig_hrv = px.line(hrv_df, x="date", y="hrv_daily_rmssd", title="HRV (Daily RMSSD) Trend",
                          markers=True, line_shape="spline", color_discrete_sequence=["#7209b7"])
        fig_hrv.update_layout(yaxis_title="RMSSD (ms)", xaxis_title="")
        st.plotly_chart(fig_hrv, use_container_width=True)

        # HRV vs Score scatter
        if "score" in hrv_df.columns and hrv_df["score"].notna().any():
            fig_hrv_score = px.scatter(hrv_df, x="hrv_daily_rmssd", y="score",
                                       title="HRV vs Productivity Score",
                                       trendline="ols", color_discrete_sequence=["#3a0ca3"])
            fig_hrv_score.update_layout(xaxis_title="HRV (RMSSD)", yaxis_title="Score")
            st.plotly_chart(fig_hrv_score, use_container_width=True)

    # SpO2 trend
    spo2_df = df[df["spo2_avg"] > 0] if "spo2_avg" in df.columns else pd.DataFrame()
    if not spo2_df.empty:
        fig_spo2 = px.line(spo2_df, x="date", y="spo2_avg", title="Blood Oxygen (SpO2) Trend",
                           markers=True, line_shape="spline", color_discrete_sequence=["#4cc9f0"])
        fig_spo2.update_layout(yaxis_title="SpO2 %", xaxis_title="", yaxis_range=[90, 100])
        st.plotly_chart(fig_spo2, use_container_width=True)

    # Activity vs Entertainment scatter
    if "entertainment_min" in df.columns and df["entertainment_min"].notna().any():
        fig5 = px.scatter(df, x="active_minutes", y="entertainment_min",
                          title="Active Minutes vs Entertainment Time",
                          trendline="ols", color_discrete_sequence=["#ef476f"])
        fig5.update_layout(xaxis_title="Active Minutes", yaxis_title="Entertainment (min)")
        st.plotly_chart(fig5, use_container_width=True)


if __name__ == "__main__":
    main()
