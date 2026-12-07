import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
from io import BytesIO

st.set_page_config(page_title="DQ FPY Dashboard", page_icon="📊", layout="wide")

PROCESS_SHEETS = {
    "Cathode Coating": "Cathode Coating",
    "Anode Coating": "Anode Coating",
    "Cathode Pressing": "Cathode Pressing",
    "Anode Pressing": "Anode Pressing",
    "Cathode Slitting": "Cathode Slitting",
    "Anode Slitting": "Anode Slitting",
}

META_COLS = {
    "TestDate", "Week", "Production Date", "ProductCName", "MasterLotNo",
    "LotNo", "BatchNo", "ProcessName", "MachineName", "INQty", "OutQty",
    "ScrapQty", "FPY"
}

st.title("DQ FPY Dashboard")
st.caption("Automatic production and defect analysis from Electrode Defect List")

with st.sidebar:
    st.header("Upload Excel")
    uploaded = st.file_uploader(
        "Electrode Defect List and Output Production.xlsx",
        type=["xlsx"]
    )
    st.divider()
    st.header("Dashboard filters")
    st.caption("Upload the source Excel file to activate the filters.")

if uploaded is None:
    st.info("Please upload **Electrode Defect List and Output Production.xlsx** to start.")
    st.stop()

@st.cache_data(show_spinner=False)
def load_workbook(file_bytes):
    excel = pd.ExcelFile(BytesIO(file_bytes))
    data = {}
    for process, sheet in PROCESS_SHEETS.items():
        if sheet not in excel.sheet_names:
            continue
        df = pd.read_excel(excel, sheet_name=sheet)
        required = ["Production Date", "INQty", "OutQty"]
        if not all(c in df.columns for c in required):
            continue

        df["Production Date"] = pd.to_datetime(
            df["Production Date"], errors="coerce"
        ).dt.normalize()

        for col in ["INQty", "OutQty", "ScrapQty"]:
            if col not in df.columns:
                df[col] = 0
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

        df = df.dropna(subset=["Production Date"])
        df = df[df["ProductCName"].astype(str).str.contains("DQ", case=False, na=False)]

        defect_cols = [c for c in df.columns if c not in META_COLS]
        for col in defect_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

        df["Process"] = process
        data[process] = df
    return data

try:
    process_data = load_workbook(uploaded.getvalue())
except Exception as e:
    st.error(f"Unable to read Excel file: {e}")
    st.stop()

if not process_data:
    st.error("No valid process sheets found. Please check the source Excel workbook.")
    st.stop()

available_processes = list(process_data.keys())

with st.sidebar:
    selected_processes = st.multiselect(
        "Select process",
        available_processes,
        default=available_processes
    )

if not selected_processes:
    st.warning("Please select at least one process.")
    st.stop()

raw = pd.concat(
    [process_data[p] for p in selected_processes],
    ignore_index=True
)

min_date = raw["Production Date"].min().date()
max_date = raw["Production Date"].max().date()

with st.sidebar:
    date_range = st.date_input(
        "Production date range",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date
    )
    models = sorted(raw["ProductCName"].dropna().astype(str).unique())
    selected_models = st.multiselect("Product / Model", models, default=models)

if isinstance(date_range, tuple) and len(date_range) == 2:
    start_date, end_date = date_range
else:
    start_date, end_date = min_date, max_date

filtered = raw[
    raw["Production Date"].between(
        pd.Timestamp(start_date), pd.Timestamp(end_date)
    )
]
if selected_models:
    filtered = filtered[filtered["ProductCName"].astype(str).isin(selected_models)]

if filtered.empty:
    st.warning("No data available for the selected filters.")
    st.stop()

def safe_ratio(numerator, denominator):
    return numerator / denominator * 100 if denominator else 0

total_input = filtered["INQty"].sum()
total_output = filtered["OutQty"].sum()
total_scrap = filtered["ScrapQty"].sum()
overall_fpy = safe_ratio(total_output, total_input)
scrap_rate = safe_ratio(total_scrap, total_input)

k1, k2, k3, k4 = st.columns(4)
k1.metric("Overall DQ FPY", f"{overall_fpy:.2f}%")
k2.metric("Total Input", f"{total_input:,.0f}")
k3.metric("Total Output", f"{total_output:,.0f}")
k4.metric("Total Scrap", f"{total_scrap:,.0f}")

st.divider()

# Time aggregation
st.subheader("FPY Trend")
trend_option = st.radio(
    "Trend interval",
    ["Daily", "Weekly", "Monthly"],
    horizontal=True
)

trend_data = filtered.copy()
if trend_option == "Daily":
    trend_data["Period"] = trend_data["Production Date"]
elif trend_option == "Weekly":
    trend_data["Period"] = (
        trend_data["Production Date"].dt.to_period("W").dt.start_time
    )
else:
    trend_data["Period"] = (
        trend_data["Production Date"].dt.to_period("M").dt.start_time
    )

trend = (
    trend_data.groupby(["Period", "Process"], as_index=False)
    .agg(Input=("INQty", "sum"), Output=("OutQty", "sum"),
         Scrap=("ScrapQty", "sum"))
)
trend["FPY (%)"] = np.where(
    trend["Input"] > 0, trend["Output"] / trend["Input"] * 100, 0
)

fig = px.line(
    trend, x="Period", y="FPY (%)", color="Process",
    markers=True, title=f"{trend_option} FPY by Process"
)
fig.update_layout(yaxis_title="FPY (%)", xaxis_title="Production Date",
                  hovermode="x unified")
st.plotly_chart(fig, use_container_width=True)

# Process summary
st.subheader("Process FPY Summary")
summary = (
    filtered.groupby("Process", as_index=False)
    .agg(Input=("INQty", "sum"), Output=("OutQty", "sum"),
         Scrap=("ScrapQty", "sum"))
)
summary["FPY (%)"] = np.where(
    summary["Input"] > 0, summary["Output"] / summary["Input"] * 100, 0
)
summary["Scrap Rate (%)"] = np.where(
    summary["Input"] > 0, summary["Scrap"] / summary["Input"] * 100, 0
)
st.dataframe(
    summary.style.format({
        "Input": "{:,.0f}", "Output": "{:,.0f}", "Scrap": "{:,.0f}",
        "FPY (%)": "{:.2f}", "Scrap Rate (%)": "{:.2f}"
    }),
    use_container_width=True,
    hide_index=True
)

# Defect breakdown
st.divider()
st.subheader("Defect Analysis")

defect_cols = [c for c in filtered.columns if c not in META_COLS and c != "Process"]
if defect_cols:
    defect_summary = filtered[defect_cols].sum().sort_values(ascending=False)
    defect_summary = defect_summary[defect_summary > 0]
    if not defect_summary.empty:
        defect_df = defect_summary.rename("Defect Qty").reset_index()
        defect_df.columns = ["Defect Type", "Defect Qty"]
        defect_df["Contribution (%)"] = (
            defect_df["Defect Qty"] / defect_df["Defect Qty"].sum() * 100
        )
        left, right = st.columns([1.2, 1])
        with left:
            fig_defect = px.bar(
                defect_df.head(20), x="Defect Qty", y="Defect Type",
                orientation="h", title="Top 20 Defect Types"
            )
            fig_defect.update_layout(yaxis={"categoryorder": "total ascending"})
            st.plotly_chart(fig_defect, use_container_width=True)
        with right:
            fig_pie = px.pie(
                defect_df.head(10), names="Defect Type", values="Defect Qty",
                title="Top 10 Defect Contribution"
            )
            st.plotly_chart(fig_pie, use_container_width=True)
        st.dataframe(
            defect_df.style.format({
                "Defect Qty": "{:,.0f}", "Contribution (%)": "{:.2f}%"
            }),
            use_container_width=True, hide_index=True
        )
    else:
        st.info("No defect quantity found for the selected filters.")
else:
    st.info("No defect columns found in the selected process data.")

# Daily production detail
st.divider()
st.subheader("Daily Production Detail")
daily = (
    filtered.groupby(["Production Date", "Process"], as_index=False)
    .agg(Input=("INQty", "sum"), Output=("OutQty", "sum"),
         Scrap=("ScrapQty", "sum"))
)
daily["FPY (%)"] = np.where(
    daily["Input"] > 0, daily["Output"] / daily["Input"] * 100, 0
)
st.dataframe(
    daily.sort_values(["Production Date", "Process"], ascending=[False, True])
    .style.format({
        "Input": "{:,.0f}", "Output": "{:,.0f}",
        "Scrap": "{:,.0f}", "FPY (%)": "{:.2f}%"
    }),
    use_container_width=True, hide_index=True
)

# Download filtered data and summary in one Excel file
def create_excel_export(data, summary_df, trend_df, defect_df):
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        data.to_excel(writer, sheet_name="Filtered Raw Data", index=False)
        summary_df.to_excel(writer, sheet_name="Process Summary", index=False)
        trend_df.to_excel(writer, sheet_name="FPY Trend", index=False)
        if defect_df is not None:
            defect_df.to_excel(writer, sheet_name="Defect Summary", index=False)
    output.seek(0)
    return output.getvalue()

export_defect = None
if defect_cols:
    temp = filtered[defect_cols].sum().sort_values(ascending=False)
    temp = temp[temp > 0]
    if not temp.empty:
        export_defect = temp.rename("Defect Qty").reset_index()
        export_defect.columns = ["Defect Type", "Defect Qty"]
        export_defect["Contribution (%)"] = (
            export_defect["Defect Qty"] / export_defect["Defect Qty"].sum() * 100
        )

excel_bytes = create_excel_export(filtered, summary, trend, export_defect)
st.download_button(
    "Download DQ FPY Report (Excel)",
    data=excel_bytes,
    file_name="DQ_FPY_Dashboard_Report.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)

st.caption(
    "Calculation note: FPY = total OutQty / total INQty × 100. "
    "Defect contribution is calculated from the sum of the defect quantity columns."
)
