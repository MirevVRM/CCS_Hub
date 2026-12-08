import streamlit as st
import pandas as pd
import json
import colorsys
import math
from dataclasses import asdict

import altair as alt
from chart_export import (
    PNG_EXPORT_DPI, chart_to_png, chart_to_svg,
    capture_cost_export_axis, hub_load_export_chart, storage_export_chart,
)

# Import existing models and optimization logic
from data_io import (
    create_excel_template,
    load_plants_from_csv,
    load_scenario_from_excel,
    parse_scenario_json_bytes,
    save_results_to_csv_zip,
    save_results_to_excel,
    scenario_fingerprint,
)
from analytics import build_hub_load_chart_data, build_result_analytics
from input_charts import source_input_charts
from optimizer import (
    OptimizationStatus,
    generate_results,
    prepare_model_data,
    solve_optimization,
)
from validation import (
    MAX_ANNUAL_CAPACITY_MTPY,
    MAX_PLANNING_HORIZON_Y,
    MAX_START_YEAR,
    MAX_STORAGE_CAPACITY_MT,
    MIN_MODEL_VALUE,
    MIN_START_YEAR,
    PLANT_REQUIRED_FIELDS,
    parse_plants,
    parse_system_parameters,
)

st.set_page_config(page_title="CCS Hub Optimization", layout="wide")

# ==============================================================================
# Helper Functions
# ==============================================================================

# Streamlit shows floats with 2 decimals by default, so 0.925 appeared as
# 0.93 while the model used 0.925. Six significant digits show inputs as
# entered (0.925, 16.8, 1e-09); the widget value itself is never rounded.
FLOAT_INPUT_FORMAT = "%.6g"
RESULT_CONTRACT_VERSION = 2
OPERATING_POLICY_LABELS = {
    "early_common_stop": "Early deployment with a common storage stop",
    "scheduled_starts": "Scheduled starts until retirement or horizon (legacy)",
}

DEFAULT_SYSTEM_PARAMETERS = {
    "planning_horizon_y": 25,
    "start_year": 2025,
    "annual_hub_capacity_mtpy": 20.0,
    "cumulative_storage_capacity_mt": 500.0,
    "minimum_connection_time_y": 10,
    "capture_efficiency": 0.9,
    "operating_policy": "early_common_stop",
}


def create_new_scenario():
    """Initializes empty state."""
    st.session_state.sys_params = DEFAULT_SYSTEM_PARAMETERS.copy()
    st.session_state.plants_df = pd.DataFrame(columns=list(PLANT_REQUIRED_FIELDS))


def plants_to_input_dataframe(plants) -> pd.DataFrame:
    """Keep only user-controlled plant inputs; derived fields stay internal."""
    return pd.DataFrame(
        [
            {field: getattr(plant, field) for field in PLANT_REQUIRED_FIELDS}
            for plant in plants
        ],
        columns=list(PLANT_REQUIRED_FIELDS),
    )


def clear_state_validation_error():
    st.session_state.state_validation_error = None


def generate_distinct_colors(count: int) -> list[str]:
    """Extend the manuscript's source palette for larger portfolios."""
    colors = [
        "#80b1d3", "#b3de69", "#fb8072", "#bebada", "#ffdf70",
        "#8dd3c7", "#fccde5", "#bc80bd", "#bdbdbd", "#fdb462",
    ][:max(0, count)]
    for index in range(len(colors), count):
        hue = (index * 0.618033988749895) % 1.0
        red, green, blue = colorsys.hsv_to_rgb(hue, 0.65, 0.78)
        colors.append(f"#{round(red * 255):02x}{round(green * 255):02x}{round(blue * 255):02x}")
    return colors


def format_share(percent: float) -> str:
    return "<0.01%" if 0 < percent < 0.01 else f"{percent:.2f}%"


def round_numeric_for_display(dataframe: pd.DataFrame, decimals: int = 6) -> pd.DataFrame:
    """Round only presentation copies; calculations and exported data stay untouched."""
    display = dataframe.copy()
    float_columns = display.select_dtypes(include=["float", "float32", "float64"]).columns
    display[float_columns] = display[float_columns].round(decimals)
    return display

# Export charts: the default sans-serif has no "₂", so titles such as
# "Total Captured CO₂ Share" fell back to another, non-bold typeface. Segoe UI
# (Windows) and DejaVu Sans (Linux) cover Latin, Cyrillic and subscripts.
EXPORT_CHART_FONT = "Segoe UI, DejaVu Sans, sans-serif"


def ui_text_color() -> str:
    """Explicit chart text color for the active Streamlit theme.

    ``currentColor`` is not resolved by the canvas renderer used for the
    chart menu's PNG/SVG export, so labels became black on the dark theme.
    """
    try:
        is_dark = st.context.theme.type == "dark"
    except Exception:
        is_dark = False
    return "#FAFAFA" if is_dark else "#31333F"


def apply_universal_chart_formatting(chart: alt.Chart, force_black: bool = False) -> alt.Chart:
    """
    Applies unified configuration to Altair charts to prevent text truncation, 
    improve readability across normal and Fullscreen modes, and maintain UI stability.
    """
    text_c = '#000000' if force_black else ui_text_color()
    label_fs = 14 if force_black else 13
    title_fs = 16 if force_black else 15
    title_main_fs = 18 if force_black else 16
    if force_black:
        # configure() replaces the config object, so it must come first.
        chart = chart.configure(font=EXPORT_CHART_FONT)
    
    # Exports keep full plant names. In the app a long name in a narrow
    # column squeezed the plot and was clipped at the left edge, so labels
    # are capped (with an ellipsis; tooltips show the full name).
    label_limit = 1000 if force_black else 220

    return chart.configure_axis(
        labelLimit=label_limit,
        labelOverlap=True if force_black else False, # Allow Altair to hide overlapping labels in export
        labelFontSize=label_fs,
        titleFontSize=title_fs,
        labelPadding=5,
        titlePadding=10,
        labelColor=text_c, # Theme text color in the UI, black for exports
        titleColor=text_c,
        tickColor=text_c,
        domainColor=text_c
    ).configure_legend(
        labelLimit=1000 if force_black else 260,
        labelFontSize=label_fs,
        titleFontSize=title_fs,
        symbolSize=150 if not force_black else 200,
        labelColor=text_c,
        titleColor=text_c
    ).configure_title(
        fontSize=title_main_fs,
        fontWeight='bold',
        anchor='start',
        offset=15,
        color=text_c       # Theme text color in the UI, black for exports
    ).configure_view(
        strokeOpacity=0    # Clean up default border
    )

@st.cache_data(show_spinner=False, max_entries=64)
def _chart_export_files(spec_json: str, _chart: alt.Chart) -> tuple[str, bytes]:
    """Render SVG and 300 dpi PNG once per chart spec (reruns reuse them)."""
    del spec_json  # cache key only
    return chart_to_svg(_chart), chart_to_png(_chart)


def render_download_button(chart_export: alt.Chart, filename: str, key: str):
    """Render the export chart on the server and offer SVG and 300 dpi PNG downloads."""
    try:
        svg_data, png_data = _chart_export_files(chart_export.to_json(), chart_export)
    except Exception as e:
        st.error(f"Chart export failed. Please ensure `vl-convert-python` is installed. Error: {e}")
        return
    stem = filename.rsplit(".", 1)[0]
    st.download_button(
        "📥 Download SVG for Word",
        data=svg_data,
        file_name=f"{stem}.svg",
        mime="image/svg+xml",
        key=key,
    )
    st.download_button(
        f"🖼️ Download PNG ({PNG_EXPORT_DPI} dpi)",
        data=png_data,
        file_name=f"{stem}.png",
        mime="image/png",
        key=f"{key}_png",
    )

# ==============================================================================
# State Initialization
# ==============================================================================

if 'sys_params' not in st.session_state:
    create_new_scenario()

if 'run_results' not in st.session_state:
    st.session_state.run_results = None

if 'results_stale' not in st.session_state:
    st.session_state.results_stale = False

if 'state_validation_error' not in st.session_state:
    st.session_state.state_validation_error = None

try:
    normalized_system = parse_system_parameters(st.session_state.sys_params)
    st.session_state.sys_params = asdict(normalized_system)
except (TypeError, ValueError) as exc:
    st.session_state.state_validation_error = str(exc)
    st.session_state.sys_params = DEFAULT_SYSTEM_PARAMETERS.copy()
    st.session_state.run_results = None
    st.session_state.results_stale = False

if st.session_state.state_validation_error:
    st.error(
        "Invalid system parameter state was rejected and defaults were restored: "
        f"{st.session_state.state_validation_error}"
    )

if st.session_state.state_validation_error is None:
    try:
        normalized_plants = parse_plants(
            st.session_state.plants_df.to_dict(orient="records"),
            "Plants table rows",
        )
        st.session_state.plants_df = plants_to_input_dataframe(normalized_plants)
    except (TypeError, ValueError) as exc:
        st.session_state.state_validation_error = str(exc)
        st.session_state.run_results = None
        st.session_state.results_stale = False
        st.error(f"Invalid plant state was rejected: {exc}")

# ==============================================================================
# UI Sidebar
# ==============================================================================

with st.sidebar:
    st.title("📂 Scenario Management")
    
    if st.button("🔄 Create New Scenario", width="stretch"):
        create_new_scenario()
        st.session_state.run_results = None
        st.session_state.results_stale = False
        st.session_state.state_validation_error = None
        st.success("Started a new empty scenario.")
        
    st.divider()
    
    st.subheader("Load Scenario")
    st.info("CSV updates only the Plants table. System parameters remain as currently set in the UI.")
    uploaded_file = st.file_uploader("Upload File", type=['json', 'xlsx', 'csv'])
    if uploaded_file is not None:
        if st.button("Load Uploaded File"):
            try:
                import dataclasses
                # The uploader accepts any letter case (Scenario.XLSX).
                file_extension = uploaded_file.name.lower().rsplit(".", 1)[-1]
                if file_extension == "json":
                    plants, sys_params = parse_scenario_json_bytes(uploaded_file.getvalue())
                    new_system = dataclasses.asdict(sys_params)
                    new_plants = plants_to_input_dataframe(plants)
                    st.session_state.sys_params = new_system
                    st.session_state.plants_df = new_plants
                    st.success(f"Loaded JSON: {uploaded_file.name}")
                    st.session_state.run_results = None
                elif file_extension == "xlsx":
                    plants, sys_params = load_scenario_from_excel(uploaded_file)
                    new_system = dataclasses.asdict(sys_params)
                    new_plants = plants_to_input_dataframe(plants)
                    st.session_state.sys_params = new_system
                    st.session_state.plants_df = new_plants
                    st.success(f"Loaded Excel: {uploaded_file.name}")
                    st.session_state.run_results = None
                elif file_extension == "csv":
                    plants = load_plants_from_csv(uploaded_file)
                    new_plants = plants_to_input_dataframe(plants)
                    st.session_state.plants_df = new_plants
                    st.success(f"Loaded CSV Plants: {uploaded_file.name}. System parameters remain unchanged.")
                    st.session_state.run_results = None
                else:
                    raise ValueError("supported formats are .json, .xlsx and .csv")
                st.session_state.results_stale = False
                st.session_state.state_validation_error = None
            except Exception as e:
                st.error(f"Error loading file: {e}")

    st.divider()
    
    st.subheader("Save Current Scenario")
    scenario_export = st.container()
    
    st.divider()
    
    st.subheader("Templates")
    template_bytes = create_excel_template()
    st.download_button("Download Excel Template", data=template_bytes, file_name="scenario_template.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    
# ==============================================================================
# Main Content Area
# ==============================================================================

st.title("🌍 CCS Hub Optimization Tool")
st.markdown("Configure your scenario, define your CO₂ sources, and run the optimization engine.")

tab_sys, tab_plants, tab_opt, tab_analytics, tab_explain = st.tabs([
    "⚙️ System Parameters", 
    "🏭 Plants Configuration", 
    "🚀 Optimization Summary",
    "📊 Detailed Analytics",
    "💡 Decision Explanations"
])

# ----------------- Tab 1: System Parameters -----------------
with tab_sys:
    st.header("System Settings")
    policies = list(OPERATING_POLICY_LABELS)
    policy = st.session_state.sys_params.get("operating_policy", "scheduled_starts")
    st.session_state.sys_params["operating_policy"] = st.selectbox(
        "Capture operating policy",
        policies,
        index=policies.index(policy),
        format_func=OPERATING_POLICY_LABELS.get,
        on_change=clear_state_validation_error,
    )
    if st.session_state.sys_params["operating_policy"] == "early_common_stop":
        st.caption(
            "Selected sources connect as early as hub throughput allows. Capture stops together "
            "when storage fills; the final capture year may be partial. Every selected source "
            "must still meet the minimum actual capture duration."
        )
    else:
        st.caption(
            "Legacy scenarios without an operating_policy field retain scheduled-start behaviour. "
            "Capture continues until source retirement or the planning-horizon boundary."
        )
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.session_state.sys_params["planning_horizon_y"] = st.number_input(
            "Planning Horizon (years) [T]",
            min_value=1,
            max_value=MAX_PLANNING_HORIZON_Y,
            value=int(st.session_state.sys_params["planning_horizon_y"]),
            on_change=clear_state_validation_error,
        )
            
        st.session_state.sys_params["start_year"] = st.number_input(
            "Start Year",
            min_value=MIN_START_YEAR,
            max_value=MAX_START_YEAR,
            value=int(st.session_state.sys_params["start_year"]),
            on_change=clear_state_validation_error,
        )
            
        st.session_state.sys_params["capture_efficiency"] = st.number_input(
            "Capture Efficiency [η] (fraction, 0–1)",
            format=FLOAT_INPUT_FORMAT,
            min_value=MIN_MODEL_VALUE,
            max_value=1.0,
            step=0.05,
            value=float(st.session_state.sys_params["capture_efficiency"]),
            on_change=clear_state_validation_error,
        )
            
    with col2:
        st.session_state.sys_params["annual_hub_capacity_mtpy"] = st.number_input(
            "Annual Hub Capacity (Mt/y) [A]",
            format=FLOAT_INPUT_FORMAT,
            min_value=MIN_MODEL_VALUE,
            max_value=MAX_ANNUAL_CAPACITY_MTPY,
            step=1.0,
            value=float(st.session_state.sys_params["annual_hub_capacity_mtpy"]),
            on_change=clear_state_validation_error,
        )
            
        st.session_state.sys_params["cumulative_storage_capacity_mt"] = st.number_input(
            "Cumulative Storage Capacity (Mt) [G]",
            format=FLOAT_INPUT_FORMAT,
            min_value=MIN_MODEL_VALUE,
            max_value=MAX_STORAGE_CAPACITY_MT,
            step=10.0,
            value=float(st.session_state.sys_params["cumulative_storage_capacity_mt"]),
            on_change=clear_state_validation_error,
        )
            
        st.session_state.sys_params["minimum_connection_time_y"] = st.number_input(
            "Minimum Connection Time (years) [m]",
            min_value=1,
            max_value=MAX_PLANNING_HORIZON_Y,
            value=int(st.session_state.sys_params["minimum_connection_time_y"]),
            on_change=clear_state_validation_error,
        )


with scenario_export:
    scenario_data = {
        "system_parameters": st.session_state.sys_params,
        "plants": st.session_state.plants_df.to_dict("records"),
    }
    try:
        scenario_json = json.dumps(scenario_data, indent=2, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        st.error(f"Current scenario cannot be exported until invalid values are corrected: {exc}")
    else:
        st.download_button("Download JSON Scenario", data=scenario_json, file_name="scenario.json", mime="application/json")

try:
    current_input_fingerprint = scenario_fingerprint(
        st.session_state.sys_params,
        st.session_state.plants_df,
    )
except (TypeError, ValueError) as exc:
    current_input_fingerprint = None
    st.session_state.run_results = None
    st.session_state.results_stale = False
    st.error(f"Current input state is invalid: {exc}")
if st.session_state.run_results is not None:
    result_fingerprint = st.session_state.run_results.get("input_fingerprint")
    if (
        result_fingerprint != current_input_fingerprint
        or st.session_state.run_results.get("result_contract_version") != RESULT_CONTRACT_VERSION
    ):
        st.session_state.run_results = None
        st.session_state.results_stale = True


# ----------------- Tab 2: Plants Configuration -----------------
with tab_plants:
    st.header("CO₂ Sources (Plants)")
    st.markdown("View loaded plants below. To modify the data, please edit your Excel/CSV file and re-upload it in the 'Configuration' tab.")

    # Configure columns for data display
    column_config = {
        "id": st.column_config.NumberColumn("Plant ID", format="%d"),
        "name": st.column_config.TextColumn("Plant Name"),
        "co2_flow_mtpy": st.column_config.NumberColumn("Gen. CO₂ Flow (Mt/y)", format="%.3f"),
        "capture_cost_euro_per_t": st.column_config.NumberColumn("Capture Cost (€/t)", format="%.2f"),
        "remaining_life_y": st.column_config.NumberColumn("Remaining Life (y)", format="%d"),
    }

    # Display dataframe (Read-Only)
    st.dataframe(
        st.session_state.plants_df,
        column_config=column_config,
        width="stretch",
        hide_index=True
    )

    inputs = st.session_state.plants_df
    if not inputs.empty and st.session_state.state_validation_error is None:
        if st.toggle("Show source input charts", key="show_source_input_charts"):
            flow_chart, cost_chart = source_input_charts(inputs, generate_distinct_colors(len(inputs)))
            for chart, title, stem in (
                (flow_chart, "Annual pre-capture CO₂ by source", "source_flows"),
                (cost_chart, "Unit capture cost by source", "unit_capture_costs"),
            ):
                export = apply_universal_chart_formatting(chart, force_black=True).properties(background="white")
                st.altair_chart(export.properties(title=title), width="content", theme=None)
                render_download_button(export, f"{stem}.svg", f"dl_{stem}")

# ----------------- Tab 3: Optimization & Results -----------------
with tab_opt:
    st.header("Optimization Engine")

    stale_warning = st.empty()
    if st.session_state.results_stale:
        stale_warning.warning("Inputs changed. Previous optimization results were invalidated; run the optimization again.")
    
    if st.button("🚀 Run Lexicographic Optimization", type="primary", width="stretch"):
        st.session_state.run_results = None
        st.session_state.results_stale = False
        stale_warning.empty()
        if st.session_state.state_validation_error:
            st.error(f"Data validation failed: {st.session_state.state_validation_error}")
            st.stop()
        try:
            sys_obj = parse_system_parameters(st.session_state.sys_params)
            plant_objs = parse_plants(
                st.session_state.plants_df.to_dict(orient="records"),
                "Plants table rows",
            )
            if not plant_objs:
                st.error("No valid plants found. Please add plants in the Configuration tab.")
                st.stop()

            model_data = prepare_model_data(plant_objs, sys_obj)

            with st.status("Running Optimization Engine...", expanded=True) as status:
                def ui_log(msg: str):
                    status.write(msg)
                    status.update(label=msg)

                outcome = solve_optimization(model_data, log_callback=ui_log)

                if outcome.status == OptimizationStatus.NO_ALLOWED_STARTS:
                    status.update(label="Calculation complete. No feasible connections.", state="complete", expanded=False)
                elif outcome.status == OptimizationStatus.OPTIMAL:
                    status.update(label="✅ Optimization Complete!", state="complete", expanded=False)
                elif (
                    outcome.status == OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
                    and outcome.solution is not None
                ):
                    status.update(
                        label="⚠️ Feasible solution — optimality not proven",
                        state="error",
                        expanded=True,
                    )
                else:
                    status.update(label="❌ Optimization Failed", state="error", expanded=True)

            if not outcome.has_feasible_solution:
                detail = outcome.diagnostics.get("message") or outcome.diagnostics.get("pulp_status")
                st.error(f"Optimization status: {outcome.status.value}. {detail or ''}".strip())
            else:
                if outcome.status == OptimizationStatus.NO_ALLOWED_STARTS:
                    st.info("No plants can connect. See Decision Explanations for the reasons.")
                elif outcome.status == OptimizationStatus.OPTIMAL:
                    st.success("Optimization completed successfully!")
                else:
                    st.warning(
                        "A feasible solution is shown, but full lexicographic "
                        "optimality was not proven."
                    )
                outcome_message = outcome.diagnostics.get("message")
                plant_res, yearly_res, summary = generate_results(
                    model_data,
                    outcome.solution,
                    optimization_status=outcome.status,
                    optimization_message=(
                        str(outcome_message) if outcome_message else None
                    ),
                )
                _, _, _, flat_df, y_df, explanations = build_result_analytics(
                    model_data,
                    plant_res,
                    yearly_res,
                    summary,
                )
                st.session_state.run_results = {
                    "plants": plant_res,
                    "yearly": yearly_res,
                    "summary": summary,
                    "yearly_expanded_df": y_df,
                    "plant_year_df": flat_df,
                    "explanations": explanations,
                    "input_fingerprint": current_input_fingerprint,
                    "optimization_diagnostics": outcome.diagnostics,
                    "optimization_status": outcome.status.value,
                    "result_contract_version": RESULT_CONTRACT_VERSION,
                }
        except ValueError as e:
            st.error(f"Data validation failed: {e}")
        except Exception as e:
            st.error(f"An error occurred during formulation/optimization: {e}")

    # Display Results if available
    if st.session_state.run_results is not None:
        st.divider()
        res = st.session_state.run_results
        smry = res["summary"]
        common_stop_policy = getattr(smry, "operating_policy", "scheduled_starts") == "early_common_stop"
        st.caption(f"Capture policy: {OPERATING_POLICY_LABELS.get(getattr(smry, 'operating_policy', 'scheduled_starts'))}")
        if common_stop_policy and smry.common_stop_time_y is not None and smry.total_captured_co2_mt > 0:
            st.info(
                f"Common capture stop: {smry.common_stop_time_y:.3f} years from the start of the horizon; "
                f"last capture year: {smry.common_stop_calendar_year}. "
                f"Storage filled: {'yes' if smry.storage_filled else 'no'}."
            )

        if smry.optimization_status == OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL.value:
            # The reason differs: time budget, a CBC error or a numerical
            # failure. Show the solver workflow's own explanation.
            reason = smry.optimization_message or "No further details were reported."
            st.warning(
                "Displayed results are feasible, but full lexicographic "
                f"optimality was not proven. Reason: {reason}"
            )
        
        # Top Metrics
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Total Captured CO₂", f"{smry.total_captured_co2_mt:.3f} Mt")
        m2.metric("Total Capture Cost", f"€ {smry.total_capture_cost_euro:,.0f}")
        average = smry.average_capture_cost_euro_per_t
        m3.metric("Avg Capture Cost", f"{average:.2f} €/t" if average is not None else "N/A")
        m4.metric("Storage Used", f"{smry.storage_used_mt:.3f} Mt")
        m5.metric("Storage Remaining", f"{smry.storage_remaining_mt:.3f} Mt")
        
        st.divider()
        
        st.subheader("Plant Contributions Overview")
        
        p_df = pd.DataFrame([asdict(p) for p in res["plants"]]).drop(
            columns=["yearly_captured_co2_mt"], errors="ignore",
        )
        p_df['plant_label'] = p_df.apply(
            lambda row: f"[{int(row['plant_id'])}] {row['plant_name']}", axis=1
        )
        selected_p_df = p_df.loc[p_df['selected']].sort_values('plant_id').copy()

        # Assign colors before filtering so a source keeps its color if selection changes.
        ranked_sources = p_df.sort_values(
            ['annual_generated_co2_mtpy', 'plant_id'], ascending=[False, True]
        )
        source_colors = dict(zip(ranked_sources['plant_id'], generate_distinct_colors(len(ranked_sources))))
        plant_color_scale = alt.Scale(
            domain=selected_p_df['plant_label'].tolist(),
            range=selected_p_df['plant_id'].map(source_colors).tolist(),
        )
        if len(selected_p_df) > 30:
            st.info("Large portfolio: charts use unique ID-prefixed labels; use the tables for exact identification.")
        
        if not selected_p_df.empty and smry.total_captured_co2_mt > 0:
            selected_p_df['co2_share_pct'] = selected_p_df['cumulative_captured_co2_mt'] / smry.total_captured_co2_mt * 100
            selected_p_df['cost_share_pct'] = selected_p_df['total_capture_cost_euro'] / smry.total_capture_cost_euro * 100
            
            selected_p_df['co2_label'] = selected_p_df.apply(
                lambda row: f"{row['cumulative_captured_co2_mt']:.3f} Mt ({format_share(row['co2_share_pct'])})",
                axis=1,
            )
            
            def fmt_cost(c):
                if c >= 1e9: return f"€{c/1e9:.2f}B"
                elif c >= 1e6: return f"€{c/1e6:.2f}M"
                return f"€{c:,.0f}"
                
            selected_p_df['cost_label'] = selected_p_df.apply(
                lambda row: f"{fmt_cost(row['total_capture_cost_euro'])} ({format_share(row['cost_share_pct'])})",
                axis=1,
            )

            hover = alt.selection_point(on='mouseover', empty=True, nearest=False, fields=['plant_label'])
            
            max_co2 = float(selected_p_df['cumulative_captured_co2_mt'].max())
            max_cost = float(selected_p_df['total_capture_cost_euro'].max())
            
            sorted_co2 = selected_p_df.sort_values(['cumulative_captured_co2_mt', 'plant_id'], ascending=[False, True])['plant_label'].tolist()
            sorted_cost = selected_p_df.sort_values(['total_capture_cost_euro', 'plant_id'], ascending=[False, True])['plant_label'].tolist()

            # --- CO2 Chart ---
            def get_bar_co2(interactive=True):
                op = alt.condition(hover, alt.value(1.0), alt.value(0.4)) if interactive else alt.value(1.0)
                return alt.Chart(selected_p_df).mark_bar(cornerRadiusEnd=3).encode(
                    x=alt.X('cumulative_captured_co2_mt:Q', title='Captured CO₂ (Mt)', scale=alt.Scale(domain=[0, max_co2 * 1.30]), axis=alt.Axis(tickCount=6)),
                    y=alt.Y('plant_label:N', sort=sorted_co2, title=None),
                    color=alt.Color('plant_label:N', legend=None, scale=plant_color_scale),
                    opacity=op,
                    tooltip=[
                        alt.Tooltip('plant_name:N', title='Plant'),
                        alt.Tooltip('plant_id:Q', title='Plant ID'),
                        alt.Tooltip('cumulative_captured_co2_mt:Q', title='CO2 Captured (Mt)', format='.3f'),
                        alt.Tooltip('co2_share_pct:Q', title='Share (%)', format='.2f')
                    ]
                )

            # Labels for CO2
            def get_text_co2(color_hex, interactive=True):
                op = alt.condition(hover, alt.value(1.0), alt.value(0.4)) if interactive else alt.value(1.0)
                return alt.Chart(selected_p_df).mark_text(
                    align='left', baseline='middle', dx=4, fontWeight='bold', clip=False,
                    size=alt.expr("max(13, min(width / 40, 18))"), color=color_hex
                ).encode(
                    x=alt.X('cumulative_captured_co2_mt:Q'), y=alt.Y('plant_label:N', sort=sorted_co2),
                    text='co2_label:N', opacity=op
                )

            export_h = min(1200, 10 * math.ceil(len(selected_p_df) * 42 / 10))
            ui_h = min(800, max(200, len(selected_p_df)*32))
            chart_co2_ui = apply_universal_chart_formatting((get_bar_co2(True) + get_text_co2(ui_text_color(), True)).properties(title="Total Captured CO₂ Share", height=ui_h).add_params(hover))
            chart_co2_export = apply_universal_chart_formatting((get_bar_co2(False) + get_text_co2('#000000', False)).properties(
                title="Total Captured CO₂ Share", width=700, height=export_h
            ), force_black=True)

            # --- Cost Chart ---
            def get_bar_cost(interactive=True):
                op = alt.condition(hover, alt.value(1.0), alt.value(0.4)) if interactive else alt.value(1.0)
                cost_x = alt.X('total_capture_cost_euro:Q',
                    title='Capture Cost (€)',
                    scale=alt.Scale(domain=[0, max_cost * 1.30]),
                    axis=alt.Axis(
                        labelExpr="datum.value >= 1e9 ? '€' + format(datum.value / 1e9, '.0f') + 'B' : datum.value >= 1e6 ? '€' + format(datum.value / 1e6, '.0f') + 'M' : '€' + format(datum.value, '.0f')",
                        tickCount=5,
                    ),
                ) if interactive else capture_cost_export_axis(max_cost)
                return alt.Chart(selected_p_df).mark_bar(cornerRadiusEnd=3).encode(
                    x=cost_x,
                    y=alt.Y('plant_label:N', sort=sorted_cost, title=None),
                    color=alt.Color('plant_label:N', legend=None, scale=plant_color_scale),
                    opacity=op,
                    tooltip=[
                        alt.Tooltip('plant_name:N', title='Plant'),
                        alt.Tooltip('plant_id:Q', title='Plant ID'),
                        alt.Tooltip('total_capture_cost_euro:Q', title='Capture Cost (€)', format=',.0f'),
                        alt.Tooltip('cost_share_pct:Q', title='Share (%)', format='.2f')
                    ]
                )

            # Labels for Cost
            def get_text_cost(color_hex, interactive=True):
                op = alt.condition(hover, alt.value(1.0), alt.value(0.4)) if interactive else alt.value(1.0)
                return alt.Chart(selected_p_df).mark_text(
                    align='left', baseline='middle', dx=4, fontWeight='bold', clip=False,
                    size=alt.expr("max(13, min(width / 40, 18))"), color=color_hex
                ).encode(
                    x=alt.X('total_capture_cost_euro:Q'), y=alt.Y('plant_label:N', sort=sorted_cost),
                    text='cost_label:N', opacity=op
                )

            chart_cost_ui = apply_universal_chart_formatting((get_bar_cost(True) + get_text_cost(ui_text_color(), True)).properties(title="Total Capture Cost Share", height=ui_h).add_params(hover))
            chart_cost_export = apply_universal_chart_formatting((get_bar_cost(False) + get_text_cost('#000000', False)).properties(
                title="Total Capture Cost Share", width=700, height=export_h
            ), force_black=True)

            col_c1, col_c2 = st.columns(2)
            with col_c1:
                st.altair_chart(chart_co2_ui, width="stretch")
                render_download_button(chart_co2_export, "co2_share.svg", "dl_co2")
            with col_c2:
                st.altair_chart(chart_cost_ui, width="stretch")
                render_download_button(chart_cost_export, "cost_share.svg", "dl_cost")
                
        st.divider()
        
        # Results Tables
        col_res1, col_res2 = st.columns([1.5, 1])
        
        with col_res1:
            st.subheader("Plant Outcomes")
            
            # Reformat slightly for better display
            outcome_columns = ['plant_id', 'plant_name', 'selected', 'start_calendar_year', 'active_years']
            if common_stop_policy:
                outcome_columns += ['capture_duration_y', 'capture_end_calendar_year']
            outcome_columns += ['cumulative_captured_co2_mt', 'total_capture_cost_euro']
            display_p_df = round_numeric_for_display(p_df[outcome_columns])
            if common_stop_policy:
                display_p_df = display_p_df.rename(columns={'active_years': 'calendar_years_with_capture'})
            st.dataframe(display_p_df, width="stretch")
            
        with col_res2:
            st.subheader("Hub Load by Year (Summary)")
            display_y_df = round_numeric_for_display(
                res["yearly_expanded_df"][['calendar_year', 'hub_load_mtpy', 'free_capacity_mtpy']]
            )
            if common_stop_policy:
                display_y_df['peak_hub_throughput_mtpy'] = res["yearly_expanded_df"]['peak_hub_throughput_mtpy']
            st.dataframe(display_y_df, width="stretch")
            
        st.divider()
        
        # Save Results Input
        st.subheader("💾 Export Solution")
        export_format = st.radio("Export Format", ["Excel (.xlsx)", "JSON", "CSV Archive (.zip)"], horizontal=True)
        
        if export_format == "JSON":
            output_data = {
                "system_summary": asdict(res["summary"]),
                "plant_results": [asdict(pr) for pr in res["plants"]],
                "yearly_hub_load": res["yearly_expanded_df"].to_dict(orient="records"),
                "plant_year_contributions": res["plant_year_df"].to_dict(orient="records"),
                "decision_explanations": [asdict(e) for e in res["explanations"]]
            }
            res_json = json.dumps(
                output_data,
                indent=2,
                ensure_ascii=False,
                allow_nan=False,
            )
            st.download_button("Download JSON Results", data=res_json, file_name="results.json", mime="application/json")
            
        elif export_format == "Excel (.xlsx)":
            import io
            b_io = io.BytesIO()
            save_results_to_excel(res["plants"], res["yearly"], res["summary"], res["plant_year_df"], res["yearly_expanded_df"], res["explanations"], b_io)
            st.download_button("Download Excel Results", data=b_io.getvalue(), file_name="results.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            
        elif export_format == "CSV Archive (.zip)":
            import io
            b_io = io.BytesIO()
            save_results_to_csv_zip(res["plants"], res["yearly"], res["summary"], res["plant_year_df"], res["yearly_expanded_df"], res["explanations"], b_io)
            st.download_button("Download CSV Archive", data=b_io.getvalue(), file_name="results.zip", mime="application/zip")

# ----------------- Tab 4: Detailed Analytics -----------------
with tab_analytics:
    st.header("Detailed System Analytics")
    
    if st.session_state.run_results is None:
        st.info("No results available. Please run the optimization first.")
    else:
        res = st.session_state.run_results
        py_df = res["plant_year_df"].copy()
        py_df['plant_label'] = py_df.apply(
            lambda row: f"[{int(row['plant_id'])}] {row['plant_name']}", axis=1
        )
        ye_df = res["yearly_expanded_df"]
        sys_params = st.session_state.sys_params
        
        # --- GRAPHICS SECTION ---
        st.subheader("Visualizations")
        if getattr(res["summary"], "operating_policy", "scheduled_starts") == "early_common_stop":
            st.caption(
                "Hub bars show annual captured mass divided by one year. A partial final year "
                "therefore has a lower average load; the yearly table separately reports peak "
                "instantaneous throughput. Source emissions continue after the common capture stop."
            )
        
        col_g1, col_g2 = st.columns(2)
        with col_g1:
            # Plant contributions remain sparse, while the scaffold below
            # preserves every year in the model horizon, including zero load.
            active_only_df = py_df.loc[py_df['active_in_year']]
            load_axis_title = (
                'Calendar-year average captured CO₂ (Mt/y)'
                if active_only_df['capture_fraction'].lt(1).any() else 'Hub Load (Mt/y)'
            )
            hub_timeline_df = build_hub_load_chart_data(
                ye_df,
                sys_params['annual_hub_capacity_mtpy'],
            )
            horizon_years = hub_timeline_df['calendar_year'].tolist()
            
            # Smart X-axis thinning for export
            total_years = len(horizon_years) or 1
            yr_step = 5 if total_years > 20 else (2 if total_years > 10 else 1)
            
            # Uniform Hover Logic for Plant Name
            hover_plant = alt.selection_point(on='mouseover', empty=True, nearest=False, fields=['plant_label'])
            
            # Create base stacked bar chart
            def get_hub_chart(interactive=True):
                op = alt.condition(hover_plant, alt.value(1.0), alt.value(0.4)) if interactive else alt.value(1.0)
                # Force X-axis thinning if not interactive (export mode)
                x_axis = alt.Axis(labelAngle=0) if interactive else alt.Axis(labelAngle=0, labelExpr=f"datum.value % {yr_step} == 0 ? datum.value : ''")
                scaffold = alt.Chart(hub_timeline_df).mark_bar(opacity=0).encode(
                    x=alt.X(
                        'calendar_year:O',
                        title='Calendar Year',
                        axis=x_axis,
                        scale=alt.Scale(domain=horizon_years),
                    ),
                    y=alt.Y('hub_load_mtpy:Q', title=load_axis_title),
                )
                contributions = alt.Chart(active_only_df).mark_bar(clip=False).encode(
                    x=alt.X(
                        'calendar_year:O',
                        title='Calendar Year',
                        axis=x_axis,
                        scale=alt.Scale(domain=horizon_years),
                    ),
                    y=alt.Y('contribution_to_hub_load_mtpy:Q', title=load_axis_title),
                    color=alt.Color('plant_label:N', title='Plant', scale=plant_color_scale),
                    order=alt.Order('plant_id:Q', sort='ascending'),
                    opacity=op,
                    tooltip=['plant_id', 'plant_name', 'calendar_year', 'contribution_to_hub_load_mtpy', 'capture_fraction', 'peak_capture_rate_mtpy']
                )
                return scaffold + contributions
            
            # Create rule for Annual Hub Capacity limit (Will remain fully opaque and clear)
            rule_chart = alt.Chart(hub_timeline_df).mark_line(color='red', strokeDash=[5, 5]).encode(
                x=alt.X('calendar_year:O', scale=alt.Scale(domain=horizon_years)),
                y='limit_mtpy:Q'
            )
            # Layer and display
            chart_hub_ui = apply_universal_chart_formatting((get_hub_chart(True).add_params(hover_plant) + rule_chart).properties(title="Hub Load Contributions by Plant (Stacked)"))
            chart_hub_export = apply_universal_chart_formatting(
                hub_load_export_chart(active_only_df, hub_timeline_df, plant_color_scale, load_axis_title=load_axis_title),
                force_black=True,
            )
            
            st.altair_chart(chart_hub_ui, width="stretch")
            render_download_button(chart_hub_export, "hub_load.svg", "dl_hub")
            
        with col_g2:
            # Interactive Selection for X-axis (Years)
            hover_year = alt.selection_point(on='mouseover', empty=False, nearest=True, fields=['calendar_year'])
            
            total_years = ye_df['calendar_year'].nunique() if not ye_df.empty else 1
            yr_step = 5 if total_years > 20 else (2 if total_years > 10 else 1)
            
            def get_area_chart(interactive=True):
                x_axis = alt.Axis(labelAngle=0) if interactive else alt.Axis(labelAngle=0, labelExpr=f"datum.value % {yr_step} == 0 ? datum.value : ''")
                base = alt.Chart(ye_df).encode(x=alt.X('calendar_year:O', title='Calendar Year', axis=x_axis))
                return base.mark_area(opacity=0.6, color='steelblue', clip=False).encode(
                    y=alt.Y('cumulative_storage_used_mt:Q', title='Cumulative Storage (Mt)'),
                    tooltip=['calendar_year', 'cumulative_storage_used_mt', 'storage_remaining_mt']
                ), base
            
            area_chart_ui, base_area_ui = get_area_chart(True)

            # Interactive elements for UI only
            selectors = alt.Chart(ye_df).mark_point().encode(
                x='calendar_year:O', opacity=alt.value(0),
            ).add_params(hover_year)
            
            rules = base_area_ui.mark_rule(strokeWidth=2).encode(
                opacity=alt.condition(hover_year, alt.value(1.0), alt.value(0.0))
            )
            
            points = base_area_ui.mark_circle(color='white', size=60, stroke='steelblue', strokeWidth=2).encode(
                y='cumulative_storage_used_mt:Q',
                opacity=alt.condition(hover_year, alt.value(1.0), alt.value(0.0))
            )
            
            storage_cap_df = pd.DataFrame({'limit': [sys_params['cumulative_storage_capacity_mt']]})
            storage_rule = alt.Chart(storage_cap_df).mark_rule(color='red', strokeDash=[5, 5]).encode(
                y='limit:Q'
            )
            
            # --- NUMERIC LABELS ---
            min_yr = int(ye_df['calendar_year'].min())
            limit_label_df = pd.DataFrame({'limit': [sys_params['cumulative_storage_capacity_mt']], 'text': [f"Limit: {sys_params['cumulative_storage_capacity_mt']:.1f} Mt"], 'x': [min_yr]})
            
            limit_text = alt.Chart(limit_label_df).mark_text(
                align='left', baseline='bottom', dy=-5, dx=5, fontWeight='bold', size=14, color='red'
            ).encode(x=alt.X('x:O'), y=alt.Y('limit:Q'), text='text:N')
            
            final_row = ye_df.iloc[[-1]].copy()
            final_row['text'] = final_row['cumulative_storage_used_mt'].apply(lambda v: f"Used: {v:.3f} Mt")
            
            def get_used_text(color_hex):
                return alt.Chart(final_row).mark_text(
                    align='right', baseline='bottom', dy=-15, dx=0, fontWeight='bold', size=14, color=color_hex
                ).encode(x=alt.X('calendar_year:O'), y=alt.Y('cumulative_storage_used_mt:Q'), text='text:N')
            
            chart_area_ui = apply_universal_chart_formatting((area_chart_ui + selectors + storage_rule + limit_text + rules + points + get_used_text(ui_text_color())).properties(title="Cumulative Storage Used vs. Capacity"))
            chart_area_export = apply_universal_chart_formatting(
                storage_export_chart(ye_df, sys_params['cumulative_storage_capacity_mt']),
                force_black=True,
            )
            
            st.altair_chart(chart_area_ui, width="stretch")
            render_download_button(chart_area_export, "cumulative_storage.svg", "dl_area")

        st.divider()

        # --- TABLES SECTION ---
        st.subheader("Yearly Pipeline Dynamics")
        st.dataframe(round_numeric_for_display(ye_df), width="stretch", hide_index=True)
        
        st.divider()
        
        st.subheader("Plant-Year Contributions Profiler")
        
        # Toolbar for table
        col_t1, col_t2, col_t3 = st.columns(3)
        with col_t1:
            plant_labels = (
                py_df[["plant_id", "plant_label"]]
                .drop_duplicates()
                .set_index("plant_id")["plant_label"]
                .to_dict()
            )
            plant_options = [None] + list(plant_labels)
            selected_plant = st.selectbox(
                "Filter by Plant:",
                plant_options,
                format_func=lambda plant_id: "All Plants" if plant_id is None else plant_labels[plant_id],
            )
        with col_t2:
            # Range slider for years
            min_y = int(py_df["calendar_year"].min())
            max_y = int(py_df["calendar_year"].max())
            if min_y == max_y:
                selected_years = (min_y, max_y)
                st.caption(f"Calendar year: {min_y}")
            else:
                selected_years = st.slider("Filter by Calendar Year Range:", min_value=min_y, max_value=max_y, value=(min_y, max_y))
        with col_t3:
            show_inactive = st.checkbox("Show inactive years", value=False)
            
        # Apply filters
        filtered_py_df = py_df.copy()
        if selected_plant is not None:
            filtered_py_df = filtered_py_df[filtered_py_df["plant_id"] == selected_plant]
            
        filtered_py_df = filtered_py_df[
            (filtered_py_df["calendar_year"] >= selected_years[0]) & 
            (filtered_py_df["calendar_year"] <= selected_years[1])
        ]
        
        if not show_inactive:
            filtered_py_df = filtered_py_df[filtered_py_df["active_in_year"] == True]
            
        st.dataframe(round_numeric_for_display(filtered_py_df), width="stretch", hide_index=True)

# ----------------- Tab 5: Decision Explanations -----------------
with tab_explain:
    st.header("💡 Why was this solution chosen?")
    st.markdown("Rule-based analysis explaining the fate of each plant based on system limits.")
    
    if st.session_state.run_results is None:
         st.info("No results available. Please run the optimization first.")
    else:
         explanations = st.session_state.run_results["explanations"]
         summary = st.session_state.run_results["summary"]
         if summary.optimization_status == OptimizationStatus.NO_ALLOWED_STARTS.value:
             st.info(summary.optimization_message)
         
         # Count summary
         num_selected = sum(1 for e in explanations if e.status == "Selected")
         num_not_selected = sum(1 for e in explanations if e.status == "Not Selected")
         num_filtered = sum(1 for e in explanations if e.status == "Filtered Out Early")
         st.markdown(f"**Total Plants:** {len(explanations)} | **Selected:** {num_selected} | **Not Selected:** {num_not_selected} | **Filtered:** {num_filtered}")
         st.divider()
         
         for exp in explanations:
             # Emoji Status
             emoji = "🟢" if exp.status == "Selected" else ("🔴" if exp.status == "Not Selected" else "⚪")
             expander_title = f"{emoji} [{exp.plant_id}] {exp.plant_name} — {exp.status}"
             
             with st.expander(expander_title, expanded=(exp.status == "Selected")):
                  col_a, col_b = st.columns(2)
                  
                  with col_a:
                       # 1. Core Explanation
                       st.markdown("### 📋 Core Explanation")
                       
                       if exp.reason_type == "exact":
                           badge = "🎯 **`Exact Reason`**"
                       elif exp.reason_type == "exact_in_current_schedule":
                           badge = "⏱️ **`Exact in Current Schedule`**"
                       else:
                           badge = "🧩 **`Inferred Reason`**"
                           
                       st.info(f"{badge}\n\n{exp.explanation_text}")
                       
                       # 2. Constraint Diagnostics
                       st.markdown("### 🩺 Constraint Diagnostics")
                       c_min = "✔️" if exp.passes_min_connection else "❌"
                       c_hub = "✔️" if exp.passes_hub_capacity_alone else "❌"
                       c_stor = "✔️" if exp.passes_storage_capacity_alone else "❌"
                       c_feas = "✔️" if exp.has_feasible_starts else "❌"
                       c_sel = "✔️" if exp.selected_in_final_optimum else "❌"
                       
                       st.markdown(f"{c_min} Passes minimum connection rule")
                       st.markdown(f"{c_hub} Passes annual hub capacity alone")
                       st.markdown(f"{c_stor} Passes global storage capacity alone")
                       st.markdown(f"{c_feas} Has feasible start years")
                       st.markdown(f"{c_sel} Selected in returned schedule")

                  with col_b:
                       # 3. Supporting Facts
                       st.markdown("### 📊 Supporting Facts")
                       
                       facts_md = "| Metric | Value |\n|---|---|\n"
                       facts_md += f"| Earliest feasible start | {exp.earliest_feasible_start if exp.earliest_feasible_start else 'N/A'} |\n"
                       facts_md += f"| Latest feasible start | {exp.latest_feasible_start if exp.latest_feasible_start else 'N/A'} |\n"
                       facts_md += f"| Actual selected start | {exp.actual_selected_start if exp.actual_selected_start else 'N/A'} |\n"
                       
                       rem_life = exp.remaining_life_at_selected if exp.remaining_life_at_selected else exp.remaining_life_at_earliest
                       facts_md += f"| Remaining life at start | {rem_life if rem_life else 'N/A'} years |\n"
                       
                       facts_md += f"| Minimum connection time | {st.session_state.sys_params['minimum_connection_time_y']} years |\n"
                       facts_md += f"| Calendar years with capture | {exp.active_years if exp.active_years else 'N/A'} |\n"
                       if exp.capture_duration_y is not None:
                           facts_md += f"| Actual capture duration | {exp.capture_duration_y:.3f} years |\n"
                           facts_md += f"| Last capture year | {exp.capture_end_calendar_year if exp.capture_end_calendar_year is not None else 'N/A'} |\n"
                       facts_md += f"| Nominal annual capture rate | {exp.annual_captured_co2_mtpy:.3f} Mt/y |\n"
                       
                       min_stor_req = exp.annual_captured_co2_mtpy * st.session_state.sys_params['minimum_connection_time_y'] if exp.annual_captured_co2_mtpy else 0.0
                       facts_md += f"| Min. storage requirement | {min_stor_req:.3f} Mt |\n"
                       
                       if exp.max_possible_cumulative_co2_mt is not None:
                           facts_md += f"| Max possible cumulative | {exp.max_possible_cumulative_co2_mt:.3f} Mt |\n"
                       else:
                           facts_md += f"| Max possible cumulative | N/A |\n"
                           
                       facts_md += f"| Actual cumulative cap. | {exp.cumulative_captured_co2_mt if exp.cumulative_captured_co2_mt else '0.000'} Mt |\n"
                       
                       cap_cost = exp.capture_cost_euro_per_t if exp.capture_cost_euro_per_t is not None else 0.0
                       facts_md += f"| Capture cost | {cap_cost:.2f} €/t |\n"
                       
                       tot_cost = exp.total_capture_cost_euro if exp.total_capture_cost_euro else (exp.max_possible_cumulative_co2_mt * cap_cost * 1e6 if exp.max_possible_cumulative_co2_mt else 0.0)
                       tot_cost_label = "Total capture cost (Selected)" if exp.status == "Selected" else "Total capture cost (Potential)"
                       facts_md += f"| {tot_cost_label} | {tot_cost:,.0f} € |\n"
                       
                       st.markdown(facts_md)
                       
                       # 4. Feasible Start Analysis
                       st.markdown("### 📅 Feasible Start Analysis")
                       if exp.has_feasible_starts:
                           st.markdown(f"- **Feasible window:** {exp.earliest_feasible_start}–{exp.latest_feasible_start} ({exp.feasible_start_count} options)")
                           
                           if exp.status == "Selected" and exp.actual_selected_start == exp.earliest_feasible_start:
                               st.markdown("- **Earlier years blocked:** N/A")
                               st.markdown(f"- **Selected start:** {exp.actual_selected_start} (Earliest feasible year)")
                           else:
                               if exp.blocked_earlier_years:
                                   if len(exp.blocked_earlier_years) >= 2:
                                       block_str = f"{exp.blocked_earlier_years[0]}–{exp.blocked_earlier_years[-1]}"
                                   else:
                                       block_str = str(exp.blocked_earlier_years[0])
                                   st.markdown(f"- **Blocked earlier years in current schedule:** {block_str}")
                               else:
                                   if exp.status == "Selected":
                                       if getattr(summary, "operating_policy", "scheduled_starts") == "early_common_stop":
                                           st.markdown("- **Capacity-blocked earlier years:** Not established by this check")
                                       else:
                                           st.markdown("- **Blocked earlier years in current schedule:** None (Likely equivalent optimum)")
                                   else:
                                       st.markdown("- **Blocked earlier years in current schedule:** None")
                                       
                               st.markdown(f"- **Selected start:** {exp.actual_selected_start if exp.status == 'Selected' else 'Not Selected'}")
                       else:
                           st.markdown("- **Feasible window:** None available")
