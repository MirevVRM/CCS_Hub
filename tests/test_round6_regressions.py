from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout

from models import Plant, SystemParameters
from optimizer import OptimizationStatus, prepare_model_data, solve_optimization


def _plant(plant_id: int, name: str, flow: float, cost: float, life: int) -> Plant:
    return Plant(plant_id, name, flow, cost, life, flow * life)


def _legacy_console() -> io.TextIOWrapper:
    """A redirected Windows stdout using a code page without CO₂ subscripts."""
    return io.TextIOWrapper(io.BytesIO(), encoding="cp1251", errors="strict")


class ConsoleEncodingTests(unittest.TestCase):
    def test_unicode_progress_messages_do_not_crash_on_legacy_console(self):
        model = prepare_model_data(
            [_plant(1, "Завод 北京 CO₂", 5.0, 10.0, 20)],
            SystemParameters(10, 2025, 1.0, 100.0, 1, 1.0),
        )
        received: list[str] = []
        console = _legacy_console()
        with redirect_stdout(console):
            outcome = solve_optimization(model, log_callback=received.append)

        self.assertEqual(outcome.status, OptimizationStatus.NO_ALLOWED_STARTS)
        # The callback keeps the original Unicode text.
        self.assertTrue(any("CO₂" in message and "北京" in message for message in received))
        console.flush()
        written = console.buffer.getvalue().decode("cp1251")
        self.assertIn("Завод", written)
        self.assertIn("\\u2082", written)

    def test_feasible_solve_on_legacy_console(self):
        model = prepare_model_data(
            [_plant(1, "A", 1.0, 10.0, 5)],
            SystemParameters(5, 2025, 10.0, 100.0, 1, 1.0),
        )
        with redirect_stdout(_legacy_console()):
            outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)


if __name__ == "__main__":
    unittest.main()
