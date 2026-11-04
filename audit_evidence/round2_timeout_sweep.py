"""Real-CBC timeout sweep for the independent round-two audit."""

from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from models import Plant, SystemParameters
from optimizer import prepare_model_data, solve_optimization


def main() -> None:
    horizon = 50
    plants = [
        Plant(index, f"P{index}", 1.0, 1.0, horizon, float(horizon))
        for index in range(1, 201)
    ]
    parameters = SystemParameters(horizon, 2025, 10.0, 500.0, 5, 1.0)
    for seconds in (0.8, 1.5, 3.0):
        model = prepare_model_data(plants, parameters)
        with contextlib.redirect_stdout(io.StringIO()):
            outcome = solve_optimization(
                model,
                solver_time_limit_seconds=seconds,
            )
        print(
            "R2-INDEP-TIMEOUT",
            {
                "seconds": seconds,
                "decisions": len(model.allowed_starts),
                "status": outcome.status.value,
                "pulp_status": outcome.diagnostics.get("pulp_status"),
                "pulp_solution_status": outcome.diagnostics.get(
                    "pulp_solution_status"
                ),
                "has_incumbent": outcome.solution is not None,
            },
        )


if __name__ == "__main__":
    main()
