from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from analytics import build_result_analytics
from data_io import (
    load_data_from_json,
    load_scenario_from_excel,
    print_results,
    save_results_to_json,
)
from optimizer import (
    OptimizationStatus,
    generate_results,
    prepare_model_data,
    solve_optimization,
)
from validation import validate_input_data


EXIT_INPUT_ERROR = 2
EXIT_VALIDATION_ERROR = 3
EXIT_OPTIMIZATION_ERROR = 4
EXIT_OUTPUT_ERROR = 5
EXIT_FEASIBLE_NOT_PROVEN = 6


def configure_cli_streams() -> None:
    """Keep valid Unicode data from crashing a limited-codepage console."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(errors="backslashreplace")
            except (OSError, ValueError):
                # Closed/replaced streams are left to their embedding host.
                continue


def build_argument_parser() -> argparse.ArgumentParser:
    project_root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Optimize a CCS Hub scenario.")
    parser.add_argument(
        "input",
        nargs="?",
        default=str(project_root / "cases" / "test_scenario.json"),
        help="Scenario file (.json or .xlsx).",
    )
    parser.add_argument(
        "--output",
        default="results.json",
        help="Destination JSON file (default: results.json).",
    )
    parser.add_argument(
        "--operating-policy",
        choices=("scheduled_starts", "early_common_stop"),
        help="Override the scenario's capture operating policy.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow replacing an existing output file.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_argument_parser().parse_args(argv)
    input_path = Path(args.input)
    output_path = Path(args.output)

    if output_path.exists() and not args.force:
        # Fail before a possibly long optimization; the atomic exclusive
        # write below still guards against a file created meanwhile.
        print(
            f"Output error: {output_path} already exists. Use --force or choose --output.",
            file=sys.stderr,
        )
        return EXIT_OUTPUT_ERROR

    print(f"Loading data from {input_path}...")
    try:
        if input_path.suffix.lower() == ".xlsx":
            plants, system = load_scenario_from_excel(input_path)
        elif input_path.suffix.lower() == ".json":
            plants, system = load_data_from_json(str(input_path))
        else:
            print("Input error: supported scenario formats are .json and .xlsx.", file=sys.stderr)
            return EXIT_INPUT_ERROR
    except (OSError, ValueError, KeyError) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return EXIT_INPUT_ERROR

    try:
        if args.operating_policy is not None:
            system = replace(system, operating_policy=args.operating_policy)
        validate_input_data(plants, system)
        model_data = prepare_model_data(plants, system)
    except ValueError as exc:
        print(f"Data validation failed: {exc}", file=sys.stderr)
        return EXIT_VALIDATION_ERROR

    print("Data validated successfully. Executing optimization stages...")
    outcome = solve_optimization(model_data)
    if not outcome.has_feasible_solution:
        detail = outcome.diagnostics.get("message") or outcome.diagnostics.get("pulp_status")
        print(
            f"Optimization failed with status '{outcome.status.value}': {detail or 'no solution'}",
            file=sys.stderr,
        )
        return EXIT_OPTIMIZATION_ERROR

    outcome_message = outcome.diagnostics.get("message")
    plant_results, yearly_results, summary = generate_results(
        model_data,
        outcome.solution,
        optimization_status=outcome.status,
        optimization_message=str(outcome_message) if outcome_message else None,
    )
    _, _, _, plant_year_df, yearly_df, explanations = build_result_analytics(
        model_data,
        plant_results,
        yearly_results,
        summary,
    )

    try:
        save_results_to_json(
            plant_results,
            yearly_results,
            summary,
            plant_year_df,
            yearly_df,
            explanations,
            str(output_path),
            overwrite=args.force,
        )
    except FileExistsError:
        print(
            f"Output error: {output_path} already exists. Use --force or choose --output.",
            file=sys.stderr,
        )
        return EXIT_OUTPUT_ERROR
    except (OSError, TypeError, ValueError) as exc:
        print(f"Output error: {exc}", file=sys.stderr)
        return EXIT_OUTPUT_ERROR

    print(f"Results saved atomically to {output_path}.")
    print_results(plant_results, yearly_results, summary)
    if outcome.status == OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL:
        print(
            "Optimization warning: a feasible solution was returned, but full "
            "lexicographic optimality was not proven.",
            file=sys.stderr,
        )
        return EXIT_FEASIBLE_NOT_PROVEN
    return 0


if __name__ == "__main__":
    configure_cli_streams()
    raise SystemExit(main())
