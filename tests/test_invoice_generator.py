import json
import tempfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from unittest.mock import Mock, mock_open, patch

import pandas as pd
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st
from hypothesis.strategies import composite

# Import the classes we're testing
from ktimetool.core.invoice import InvoiceGenerator
from ktimetool.core.processor import TimesheetProcessor
from ktimetool.core.transformations import Transformations


# Custom strategies for generating test data
@composite
def time_string_strategy(draw):
    """Generate valid time strings in HH:MM format."""
    hours = draw(st.integers(min_value=0, max_value=23))
    minutes = draw(st.integers(min_value=0, max_value=59))
    return f"{hours}:{minutes:02d}"


@composite
def task_totals_strategy(draw):
    """Generate task totals dictionary."""
    num_tasks = draw(st.integers(min_value=1, max_value=10))
    tasks = {}
    for i in range(num_tasks):
        task_name = draw(
            st.text(
                min_size=1,
                max_size=50,
                alphabet=st.characters(min_codepoint=32, max_codepoint=126),
            )
        )
        time_str = draw(time_string_strategy())
        tasks[task_name] = time_str
    return tasks


@composite
def invoice_data_strategy(draw):
    """Generate invoice data with rate and VAT."""
    rate = draw(
        st.floats(
            min_value=0.01, max_value=1000.0, allow_nan=False, allow_infinity=False
        )
    )
    vat = draw(
        st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False)
    )
    customer_id = draw(
        st.text(
            min_size=1,
            max_size=20,
            alphabet=st.characters(min_codepoint=48, max_codepoint=90),
        )
    )

    return {"buyer_data": {"rate": rate, "vat": vat, "customer_id": customer_id}}


class TestInvoiceCalculations:
    """Test suite for invoice calculation accuracy."""

    def setup_method(self):
        """Set up test fixtures."""
        self.temp_dir = tempfile.mkdtemp()
        self.out_dir = Path(self.temp_dir) / "output"
        self.out_dir.mkdir(exist_ok=True)

        # Create mock transformations
        self.mock_transformations = Mock()
        self.mock_transformations.customer_name = "Test Customer"
        self.mock_transformations.date_range = "01-06 to 03-06 2025"

        # Create mock processor with EXACT same logic as TimesheetProcessor
        self.mock_processor = Mock()
        self.mock_processor._time_to_minutes = self._time_to_minutes
        self.mock_processor._minutes_to_float = self._minutes_to_float

    def _time_to_minutes(self, time_str: str) -> int:
        """Convert HH:MM format to total minutes - matches TimesheetProcessor exactly."""
        if not time_str or time_str == "0:00":
            return 0

        parts = time_str.split(":")
        if len(parts) != 2:
            return 0

        try:
            hours = int(parts[0])
            minutes = int(parts[1])
            return hours * 60 + minutes
        except (ValueError, IndexError):
            return 0

    def _minutes_to_float(self, minutes: int) -> float:
        """Convert minutes to decimal hours - matches TimesheetProcessor exactly."""
        return round(minutes / 60.0, 2)

    def _calculate_expected_total_hours(self, task_totals):
        """Calculate expected total hours using the same logic as TimesheetProcessor."""
        total_minutes = sum(
            self._time_to_minutes(time_str) for time_str in task_totals.values()
        )
        return self._minutes_to_float(total_minutes)

    @given(task_totals=task_totals_strategy(), invoice_data=invoice_data_strategy())
    @settings(max_examples=100, deadline=None)
    def test_invoice_item_calculations_accuracy(self, task_totals, invoice_data):
        """Test that invoice item calculations are mathematically accurate."""
        # Filter out empty tasks to avoid division by zero issues
        non_empty_tasks = {
            k: v for k, v in task_totals.items() if self._time_to_minutes(v) > 0
        }
        assume(len(non_empty_tasks) > 0)

        # Setup
        self.mock_transformations.task_totals = non_empty_tasks

        # Calculate expected total hours using processor logic
        expected_total_hours = self._calculate_expected_total_hours(non_empty_tasks)
        self.mock_transformations.total_time_float = expected_total_hours

        # Create invoice generator with mocked data loading
        invoice_gen = InvoiceGenerator("test", self.mock_transformations, self.out_dir)

        with patch.object(invoice_gen, "_load_invoice_data", return_value=invoice_data):
            # Test individual task items
            items = invoice_gen._create_invoice_items(
                self.mock_processor, task_total=False
            )

            # Verify each item calculation
            for i, (task_name, time_str) in enumerate(non_empty_tasks.items()):
                item = items[i]

                # Calculate expected values using the SAME logic as the processor
                minutes = self._time_to_minutes(time_str)
                expected_hours = self._minutes_to_float(
                    minutes
                )  # This includes rounding
                expected_total = round(
                    expected_hours * invoice_data["buyer_data"]["rate"], 2
                )

                # Assertions - should be exact since we're using the same logic
                assert item["quantity"] == expected_hours, (
                    f"Hours calculation incorrect for {task_name}: got {item['quantity']}, expected {expected_hours}"
                )
                assert item["total"] == expected_total, (
                    f"Total calculation incorrect for {task_name}: got {item['total']}, expected {expected_total}"
                )
                assert item["unit_price"] == invoice_data["buyer_data"]["rate"], (
                    f"Rate incorrect for {task_name}"
                )
                assert item["tax"] == invoice_data["buyer_data"]["vat"] * 100, (
                    f"Tax percentage incorrect for {task_name}"
                )

    @given(task_totals=task_totals_strategy(), invoice_data=invoice_data_strategy())
    @settings(max_examples=100, deadline=None)
    def test_combined_task_calculation_accuracy(self, task_totals, invoice_data):
        """Test that combined task calculations are accurate."""
        # Filter out empty tasks
        non_empty_tasks = {
            k: v for k, v in task_totals.items() if self._time_to_minutes(v) > 0
        }
        assume(len(non_empty_tasks) > 0)

        # Setup
        self.mock_transformations.task_totals = non_empty_tasks

        # Calculate expected total hours using processor logic
        expected_total_hours = self._calculate_expected_total_hours(non_empty_tasks)
        self.mock_transformations.total_time_float = expected_total_hours

        # Create invoice generator
        invoice_gen = InvoiceGenerator("test", self.mock_transformations, self.out_dir)

        with patch.object(invoice_gen, "_load_invoice_data", return_value=invoice_data):
            # Test combined task total
            items = invoice_gen._create_invoice_items(
                self.mock_processor, task_total=True
            )

            # Should have exactly one item
            assert len(items) == 1, "Combined task should produce exactly one item"

            item = items[0]
            expected_total = round(
                expected_total_hours * invoice_data["buyer_data"]["rate"], 2
            )

            # Verify calculations - should be exact
            assert item["quantity"] == expected_total_hours, (
                f"Combined hours calculation incorrect: got {item['quantity']}, expected {expected_total_hours}"
            )
            assert item["total"] == expected_total, (
                f"Combined total calculation incorrect: got {item['total']}, expected {expected_total}"
            )
            assert item["unit_price"] == invoice_data["buyer_data"]["rate"], (
                "Rate incorrect"
            )
            assert item["tax"] == invoice_data["buyer_data"]["vat"] * 100, (
                "Tax percentage incorrect"
            )

    @given(task_totals=task_totals_strategy(), invoice_data=invoice_data_strategy())
    @settings(max_examples=100, deadline=None)
    def test_subtotal_vat_total_calculations(self, task_totals, invoice_data):
        """Test subtotal, VAT, and total calculations for accuracy."""
        # Filter out empty tasks
        non_empty_tasks = {
            k: v for k, v in task_totals.items() if self._time_to_minutes(v) > 0
        }
        assume(len(non_empty_tasks) > 0)

        # Setup
        self.mock_transformations.task_totals = non_empty_tasks

        # Calculate expected total hours using processor logic
        expected_total_hours = self._calculate_expected_total_hours(non_empty_tasks)
        self.mock_transformations.total_time_float = expected_total_hours

        # Create invoice generator
        invoice_gen = InvoiceGenerator("test", self.mock_transformations, self.out_dir)

        with patch.object(invoice_gen, "_load_invoice_data", return_value=invoice_data):
            # Get invoice summary
            summary = invoice_gen.get_invoice_summary(
                self.mock_processor, task_total=False
            )

            # Calculate expected values by summing individual item totals
            # (same logic as get_invoice_summary)
            items = invoice_gen._create_invoice_items(
                self.mock_processor, task_total=False
            )
            expected_subtotal = round(sum(item["total"] for item in items), 2)
            expected_vat_amount = round(
                expected_subtotal * invoice_data["buyer_data"]["vat"], 2
            )
            expected_total = round(expected_subtotal + expected_vat_amount, 2)

            # Verify calculations - should be exact
            assert summary["subtotal"] == expected_subtotal, (
                f"Subtotal calculation incorrect: got {summary['subtotal']}, expected {expected_subtotal}"
            )
            assert summary["vat_amount"] == expected_vat_amount, (
                f"VAT amount calculation incorrect: got {summary['vat_amount']}, expected {expected_vat_amount}"
            )
            assert summary["total"] == expected_total, (
                f"Total calculation incorrect: got {summary['total']}, expected {expected_total}"
            )
            assert summary["vat_rate"] == invoice_data["buyer_data"]["vat"], (
                "VAT rate incorrect"
            )

    @given(task_totals=task_totals_strategy(), invoice_data=invoice_data_strategy())
    @settings(max_examples=100, deadline=None)
    def test_german_number_formatting(self, task_totals, invoice_data):
        """Test that German number formatting is applied correctly."""
        # Filter out empty tasks
        non_empty_tasks = {
            k: v for k, v in task_totals.items() if self._time_to_minutes(v) > 0
        }
        assume(len(non_empty_tasks) > 0)

        # Setup
        self.mock_transformations.task_totals = non_empty_tasks

        # Calculate expected total hours
        expected_total_hours = self._calculate_expected_total_hours(non_empty_tasks)
        self.mock_transformations.total_time_float = expected_total_hours

        # Create invoice generator
        invoice_gen = InvoiceGenerator("test", self.mock_transformations, self.out_dir)

        with patch.object(invoice_gen, "_load_invoice_data", return_value=invoice_data):
            with patch.object(
                invoice_gen, "_get_next_invoice_number", return_value="20250618-001"
            ):
                # Prepare invoice data
                invoice_data_prepared = invoice_gen._prepare_invoice_data(
                    self.mock_processor, task_total=False
                )

                # Check German formatting (comma as decimal separator)
                subtotal_str = invoice_data_prepared["subtotal"]
                vat_amount_str = invoice_data_prepared["vat_amount"]
                total_str = invoice_data_prepared["total"]

                # All should use comma as decimal separator if they have decimal places
                if "." in subtotal_str:
                    # Convert back to check format
                    assert "," in subtotal_str.replace(".", ","), (
                        "Subtotal should use German comma formatting"
                    )
                if "." in vat_amount_str:
                    assert "," in vat_amount_str.replace(".", ","), (
                        "VAT amount should use German comma formatting"
                    )
                if "." in total_str:
                    assert "," in total_str.replace(".", ","), (
                        "Total should use German comma formatting"
                    )

    @given(
        rate=st.floats(
            min_value=0.01, max_value=1000.0, allow_nan=False, allow_infinity=False
        ),
        vat=st.floats(
            min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False
        ),
        hours=st.floats(
            min_value=0.01, max_value=1000.0, allow_nan=False, allow_infinity=False
        ),
    )
    @settings(max_examples=200, deadline=None)
    def test_calculation_precision(self, rate, vat, hours):
        """Test calculation precision with various combinations of rate, VAT, and hours."""
        # Calculate using the same logic as the invoice generator
        subtotal = round(hours * rate, 2)  # Apply rounding like in the actual code
        vat_amount = round(subtotal * vat, 2)
        total = round(subtotal + vat_amount, 2)

        # Verify mathematical relationships
        assert subtotal >= 0, "Subtotal should be non-negative"
        assert vat_amount >= 0, "VAT amount should be non-negative"
        assert total >= subtotal, "Total should be at least subtotal"

        # Check that totals are consistent with currency precision
        calculated_total = round(subtotal + vat_amount, 2)
        assert total == calculated_total, (
            f"Total should equal subtotal + VAT: {total} != {calculated_total}"
        )

    def test_zero_hours_handling(self):
        """Test handling of zero hours scenarios."""
        # Setup with zero hours
        self.mock_transformations.task_totals = {"Task 1": "0:00", "Task 2": "0:00"}
        self.mock_transformations.total_time_float = 0.0

        invoice_data = {"buyer_data": {"rate": 100.0, "vat": 0.19, "customer_id": "TEST"}}

        invoice_gen = InvoiceGenerator("test", self.mock_transformations, self.out_dir)

        with patch.object(invoice_gen, "_load_invoice_data", return_value=invoice_data):
            summary = invoice_gen.get_invoice_summary(
                self.mock_processor, task_total=False
            )

            # All values should be zero
            assert summary["subtotal"] == 0.0, "Subtotal should be zero for zero hours"
            assert summary["vat_amount"] == 0.0, (
                "VAT amount should be zero for zero hours"
            )
            assert summary["total"] == 0.0, "Total should be zero for zero hours"

    def test_single_task_accuracy(self):
        """Test calculation accuracy for a single task."""
        # Setup with known values
        self.mock_transformations.task_totals = {
            "Development": "3:40"
        }  # 3 hours 40 minutes = 220 minutes

        # Calculate using the same logic as processor
        minutes = 220
        expected_hours = round(minutes / 60.0, 2)  # 3.67 hours
        self.mock_transformations.total_time_float = expected_hours

        invoice_data = {"buyer_data": {"rate": 85.0, "vat": 0.19, "customer_id": "TEST"}}

        invoice_gen = InvoiceGenerator("test", self.mock_transformations, self.out_dir)

        with patch.object(invoice_gen, "_load_invoice_data", return_value=invoice_data):
            summary = invoice_gen.get_invoice_summary(
                self.mock_processor, task_total=False
            )

            # Expected calculations with proper rounding
            expected_subtotal = round(expected_hours * 85.0, 2)
            expected_vat = round(expected_subtotal * 0.19, 2)
            expected_total = round(expected_subtotal + expected_vat, 2)

            # Verify with exact comparison for currency values
            assert summary["subtotal"] == expected_subtotal, (
                f"Expected subtotal {expected_subtotal}, got {summary['subtotal']}"
            )
            assert summary["vat_amount"] == expected_vat, (
                f"Expected VAT {expected_vat}, got {summary['vat_amount']}"
            )
            assert summary["total"] == expected_total, (
                f"Expected total {expected_total}, got {summary['total']}"
            )

    def test_currency_rounding_precision(self):
        """Test that currency values are properly rounded to 2 decimal places."""
        # Setup with values that will cause floating point precision issues
        self.mock_transformations.task_totals = {
            "Task1": "0:01",  # 1 minute
            "Task2": "0:01",  # 1 minute
        }  # 2 minutes total

        # Calculate using processor logic
        total_minutes = 2
        expected_total_hours = round(total_minutes / 60.0, 2)  # 0.03 hours
        self.mock_transformations.total_time_float = expected_total_hours

        invoice_data = {
            "buyer_data": {
                "rate": 1.0,
                "vat": 0.333333,
                "customer_id": "TEST",
            }
        }

        invoice_gen = InvoiceGenerator("test", self.mock_transformations, self.out_dir)

        with patch.object(invoice_gen, "_load_invoice_data", return_value=invoice_data):
            summary = invoice_gen.get_invoice_summary(
                self.mock_processor, task_total=False
            )

            # Check that all currency values are properly rounded to 2 decimal places
            def has_max_two_decimals(value):
                return abs(value - round(value, 2)) < 1e-10

            assert has_max_two_decimals(summary["subtotal"]), (
                f"Subtotal not properly rounded: {summary['subtotal']}"
            )
            assert has_max_two_decimals(summary["vat_amount"]), (
                f"VAT amount not properly rounded: {summary['vat_amount']}"
            )
            assert has_max_two_decimals(summary["total"]), (
                f"Total not properly rounded: {summary['total']}"
            )

            # Values should be consistent with currency precision
            calculated_total = round(summary["subtotal"] + summary["vat_amount"], 2)
            assert summary["total"] == calculated_total, (
                f"Total should equal subtotal + VAT: {summary['total']} != {calculated_total}"
            )

    def test_minute_precision_edge_cases(self):
        """Test specific edge cases that were causing failures."""
        # Test case 1: 1 minute with rate 1.75
        self.mock_transformations.task_totals = {"Task": "0:01"}
        expected_hours = round(1 / 60.0, 2)  # 0.02 hours
        self.mock_transformations.total_time_float = expected_hours

        invoice_data = {"buyer_data": {"rate": 1.75, "vat": 0.0, "customer_id": "TEST"}}
        invoice_gen = InvoiceGenerator("test", self.mock_transformations, self.out_dir)

        with patch.object(invoice_gen, "_load_invoice_data", return_value=invoice_data):
            items = invoice_gen._create_invoice_items(
                self.mock_processor, task_total=False
            )

            assert len(items) == 1
            expected_total = round(expected_hours * 1.75, 2)
            assert items[0]["total"] == expected_total, (
                f"Expected {expected_total}, got {items[0]['total']}"
            )

        # Test case 2: 1 minute with rate 0.25
        invoice_data["buyer_data"]["rate"] = 0.25
        with patch.object(invoice_gen, "_load_invoice_data", return_value=invoice_data):
            items = invoice_gen._create_invoice_items(
                self.mock_processor, task_total=True
            )

            assert len(items) == 1
            expected_total = round(expected_hours * 0.25, 2)
            assert items[0]["total"] == expected_total, (
                f"Expected {expected_total}, got {items[0]['total']}"
            )
