# Future Improvements for CCS Hub Optimization Model

This document outlines potential features and enhancements that can elevate the current CCS Hub Optimization Tool from a mathematical MVP to a full-fledged, enterprise-grade investment planning tool.

## 1. Financial Discounting (Net Present Value - NPV)
**Concept:** 
Currently, 1 Euro spent in 2025 is treated equally to 1 Euro spent in 2045. In long-term infrastructure projects, the time value of money is critical.
**Implementation:** 
- Add a `discount_rate_pct` (e.g., 8%) to `SystemParameters`.
- Update the Stage 2 objective function so that `capture_cost_if_started_euro` applies a discount factor `1 / (1 + r)^t` for each year the plant is active.
**Business Value:** 
The solver will face a dynamic trade-off: capturing maximum CO₂ by starting early versus delaying investments to minimize the present value of capital and operational expenditures.

## 2. Dynamic (Phased) Hub Capacity
**Concept:** 
The current `annual_hub_capacity_mtpy` is a flat limit across the entire 25-year horizon. Real-world pipelines and storage hubs are built in expansion phases (e.g., 10 Mt in Phase 1, expanding to 20 Mt in Phase 2).
**Implementation:** 
- Replace the scalar capacity parameter with an array or a step-function mapped to the calendar years.
- The Stage 1 and Stage 2 constraints would dynamically check `hub_capacity_in_year[t]` instead of a global limit.
**Business Value:** 
Generates much more realistic connection schedules. The model will naturally group source connections around the years when new hub capacity comes online.

## 3. Carbon Tax (Penalty for Uncaptured CO₂)
**Concept:** 
Presently, Stage 2 minimizes the cost of *capture*. However, the emissions that are *not* captured (residual CO₂) incur financial penalties in the real world (e.g., EU ETS carbon prices).
**Implementation:** 
- Add a `carbon_tax_euro_per_t` parameter (potentially with an annual growth rate).
- Add the total cost of residual CO₂ to the Stage 2 objective function.
**Business Value:** 
Transforms the tool into a holistic decarbonization planner. The model can natively decide if it is cheaper to build an expensive capture facility or simply pay the regulatory fines for a specific emission source.

## 4. Full Scenario Serialization (Save/Load State)
**Concept:** 
Allow users to persist their exact session state (parameters, plant tables, and optionally results) directly via the web interface.
**Implementation:** 
- Expand the current JSON load/save functionality in Streamlit to cache multiple scenarios and enable A/B comparison of different parameters (e.g., comparing a "High Carbon Tax" scenario vs. "Base Case").
**Business Value:** 
Improves user experience for analysts who need to run dozens of sensitivity analyses without managing local files.

## 5. UI/UX Enhancements
**Concept:** 
Make the Streamlit interface more intuitive for non-technical stakeholders.
**Implementation:** 
- **Tooltips:** Add `help="..."` parameters to Streamlit `st.number_input` to explain variables like `minimum_connection_time_y`.
- **Dynamic KPIs:** Color-code metrics (e.g., red if the Hub is underutilized, green if it is operating at optimal capacity).
- **Interactive Timelines:** Create Gantt charts (using Altair or Plotly) to visualize the exact lifespan and connection window of each plant.
**Business Value:** 
Increases the presentability of the tool to executives and decision-makers.
