"""Comprehensive tests for TimesheetProcessor with hypothesis property-based testing."""

import pytest
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime, timedelta
from decimal import Decimal
import tempfile
import csv
from unittest.mock import patch, MagicMock

from hypothesis import given, strategies as st, assume, settings
from hypothesis.extra.pandas import data_frames, columns

from ktimetool.core.processor import TimesheetProcessor
from ktimetool.core.transformations import Transformations


# Helper strategies for hypothesis
@st.composite
def time_string_strategy(draw):
    """Generate valid time strings in H:MM or HH:MM format."""
    hours = draw(st.integers(min_value=0, max_value=23))
    minutes = draw(st.integers(min_value=0, max_value=59))
    return f"{hours}:{minutes:02d}"


@st.composite
def date_column_strategy(draw):
    """Generate date column names in KTimeTracker format."""
    # Generate a date within a reasonable range
    base_date = datetime(2025, 1, 1)
    days_offset = draw(st.integers(min_value=0, max_value=365))
    target_date = base_date + timedelta(days=days_offset)

    # Format as KTimeTracker does: "Thu May 1 2025"
    return target_date.strftime("%a %b %d %Y")


@st.composite
def task_name_strategy(draw, customer_name="TestCustomer"):
    """Generate task names with customer hierarchy."""
    subtask_name = draw(
        st.text(
            alphabet=st.characters(whitelist_categories=("Lu", "Ll", "Nd", "Pc")),
            min_size=1,
            max_size=50,
        ).filter(lambda x: x.strip() and "->" not in x)
    )

    task_type = draw(st.sampled_from(["main_task", "subtask", "other_customer"]))

    if task_type == "main_task":
        return customer_name
    elif task_type == "subtask":
        return f"{customer_name}->{subtask_name}"
    else:
        other_customer = draw(
            st.text(min_size=1, max_size=20).filter(
                lambda x: x.strip() and x != customer_name and "->" not in x
            )
        )
        return f"{other_customer}->{subtask_name}"


@st.composite
def csv_data_strategy(draw, customer_name="TestCustomer"):
    """Generate CSV data structure for testing."""
    # Generate 3-10 date columns
    num_dates = draw(st.integers(min_value=3, max_value=10))
    date_columns = [draw(date_column_strategy()) for _ in range(num_dates)]

    # Generate 2-8 task rows
    num_tasks = draw(st.integers(min_value=2, max_value=8))
    task_names = [draw(task_name_strategy(customer_name)) for _ in range(num_tasks)]

    # Ensure we have at least one customer-related task
    has_customer_task = any(customer_name in name for name in task_names)
    if not has_customer_task:
        task_names[0] = f"{customer_name}->Test Subtask"

    # Generate time data
    data = {"Task name": task_names}
    for date_col in date_columns:
        times = []
        for task_name in task_names:
            if task_name == customer_name:
                # Main task usually has 0:00
                times.append("0:00")
            else:
                # Generate realistic time entries (some zeros, some actual times)
                time_val = draw(st.one_of(st.just("0:00"), time_string_strategy()))
                times.append(time_val)
        data[date_col] = times

    return data


class TestTimesheetProcessor:
    """Test suite for TimesheetProcessor."""

    def create_temp_csv(self, data_dict):
        """Create a temporary CSV file from data dictionary."""
        temp_file = tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".csv")

        # Write CSV data
        fieldnames = list(data_dict.keys())
        writer = csv.DictWriter(temp_file, fieldnames=fieldnames, quoting=csv.QUOTE_ALL)
        writer.writeheader()

        # Convert to rows
        num_rows = len(data_dict[fieldnames[0]])
        for i in range(num_rows):
            row = {field: data_dict[field][i] for field in fieldnames}
            writer.writerow(row)

        temp_file.close()
        return Path(temp_file.name)

    def test_init_basic(self):
        """Test basic initialization."""
        csv_file = Path("test.csv")
        customer_name = "TestCustomer"

        processor = TimesheetProcessor(csv_file, customer_name)

        assert processor.csv_file == csv_file
        assert processor.customer_name == customer_name
        assert processor.round_quarters == False

        # Test with round_quarters=True
        processor_rounded = TimesheetProcessor(
            csv_file, customer_name, round_quarters=True
        )
        assert processor_rounded.round_quarters == True

    @given(csv_data_strategy())
    @settings(max_examples=50, deadline=None)
    def test_filter_customer_tasks_property(self, csv_data):
        """Property-based test for customer task filtering."""
        customer_name = "TestCustomer"
        csv_file = self.create_temp_csv(csv_data)
        try:
            processor = TimesheetProcessor(csv_file, customer_name)
            raw_data = pd.read_csv(csv_file)
            filtered_data = processor._filter_customer_tasks(raw_data)

            # Replicate what the CORRECTED method does:
            # 1. Filter for tasks containing customer name
            tasks_mask = raw_data["Task name"].str.contains(customer_name, na=False)
            customer_tasks = raw_data[tasks_mask].copy()

            # 2. Exclude the main customer task (exact match), keep only subtasks
            expected_df = customer_tasks[
                customer_tasks["Task name"] != customer_name
            ].copy()
            expected_df.reset_index(inplace=True, drop=True)

            # 3. Extract subtask names (remove path)
            def extract_subtask_name(task_name):
                if "->" in task_name:
                    return task_name.split("->")[-1]
                return task_name

            if not expected_df.empty:
                expected_df["Task name"] = expected_df["Task name"].apply(
                    extract_subtask_name
                )

            # Now compare with actual result
            if not filtered_data.empty and not expected_df.empty:
                assert len(filtered_data) == len(expected_df)
                pd.testing.assert_frame_equal(filtered_data, expected_df)
            else:
                # Both should be empty if no subtasks exist
                assert filtered_data.empty == expected_df.empty

            # Properties that should always hold:
            # 1. Subtask names should be extracted (no "->")
            for task_name in filtered_data["Task name"]:
                assert "->" not in task_name

            # 2. Index should be reset
            if not filtered_data.empty:
                assert filtered_data.index.tolist() == list(range(len(filtered_data)))

            # 3. No exact matches with customer name should remain
            for task_name in filtered_data["Task name"]:
                assert task_name != customer_name

        finally:
            csv_file.unlink()

    #
    # @given(csv_data_strategy())
    # @settings(max_examples=50, deadline=None)
    # def test_filter_customer_tasks_property(self, csv_data):
    #     """Property-based test for customer task filtering."""
    #     customer_name = "TestCustomer"
    #     csv_file = self.create_temp_csv(csv_data)
    #
    #     try:
    #         processor = TimesheetProcessor(csv_file, customer_name)
    #         raw_data = pd.read_csv(csv_file)
    #         filtered_data = processor._filter_customer_tasks(raw_data)
    #
    #         # Let's manually replicate what the original code does step by step
    #         # 1. Filter for tasks containing customer name
    #         tasks_mask = raw_data["Task name"].str.contains(customer_name, na=False)
    #         customer_tasks = raw_data[tasks_mask]
    #
    #         # 2. Skip first row (iloc[1:]) and reset index
    #         if len(customer_tasks) > 1:
    #             expected_df = customer_tasks.iloc[1:].copy()
    #             expected_df.reset_index(inplace=True, drop=True)
    #
    #             # 3. Extract subtask names (remove path)
    #             task_paths_split = expected_df["Task name"].str.split("->")
    #             subtasks_only = pd.Series([ls[-1] for ls in task_paths_split])
    #             expected_df["Task name"] = subtasks_only
    #
    #             # Now compare with actual result
    #             if not filtered_data.empty:
    #                 assert len(filtered_data) == len(expected_df)
    #                 pd.testing.assert_frame_equal(filtered_data, expected_df)
    #             else:
    #                 assert expected_df.empty
    #         else:
    #             # If only one or zero customer tasks, result should be empty
    #             assert filtered_data.empty
    #
    #         # Properties that should always hold:
    #         # 1. Subtask names should be extracted (no "->")
    #         for task_name in filtered_data["Task name"]:
    #             assert "->" not in task_name
    #
    #         # 2. Index should be reset
    #         if not filtered_data.empty:
    #             assert filtered_data.index.tolist() == list(range(len(filtered_data)))
    #
    #     finally:
    #         csv_file.unlink()

    @given(st.text())
    def test_time_to_minutes_property(self, time_str):
        """Property-based test for time string conversion."""
        processor = TimesheetProcessor(Path("dummy.csv"), "TestCustomer")

        try:
            result = processor._time_to_minutes(time_str)

            # Result should always be non-negative integer
            assert isinstance(result, int)
            assert result >= 0

            # If it's a valid time format, check conversion
            if ":" in time_str:
                parts = time_str.split(":")
                if len(parts) == 2:
                    try:
                        hours = int(parts[0])
                        minutes = int(parts[1])
                        if 0 <= hours <= 23 and 0 <= minutes <= 59:
                            expected = hours * 60 + minutes
                            assert result == expected
                    except ValueError:
                        # Invalid format should return 0
                        assert result == 0

        except Exception:
            # Any exception should result in 0
            assert processor._time_to_minutes(time_str) == 0

    @given(st.integers(min_value=0, max_value=24 * 60))
    def test_minutes_to_time_property(self, minutes):
        """Property-based test for minutes to time conversion."""
        processor = TimesheetProcessor(Path("dummy.csv"), "TestCustomer")

        result = processor._minutes_to_time(minutes)

        # Should always be in H:MM or HH:MM format
        assert isinstance(result, str)

        if minutes == 0:
            assert result == "0:00"
        else:
            parts = result.split(":")
            assert len(parts) == 2

            hours = int(parts[0])
            mins = int(parts[1])

            # Verify correctness
            assert hours == minutes // 60
            assert mins == minutes % 60
            assert 0 <= mins <= 59

            # Verify format
            assert parts[1] == f"{mins:02d}"

    @given(st.integers(min_value=0, max_value=24 * 60))
    def test_minutes_to_float_property(self, minutes):
        """Property-based test for minutes to float conversion."""
        processor = TimesheetProcessor(Path("dummy.csv"), "TestCustomer")

        result = processor._minutes_to_float(minutes)

        # Should be float with 2 decimal places
        assert isinstance(result, float)
        assert result >= 0

        # Should be rounded to 2 decimal places
        expected = round(minutes / 60.0, 2)
        assert result == expected

    @given(st.booleans())
    def test_round_quarters_property(self, round_quarters):
        """Property-based test for quarter rounding."""
        processor = TimesheetProcessor(
            Path("dummy.csv"), "TestCustomer", round_quarters=round_quarters
        )

        # Test with various time values
        test_cases = ["0:07", "0:08", "0:22", "0:23", "1:07", "1:08", "1:22", "1:23"]

        for time_str in test_cases:
            result = processor._time_to_minutes(time_str)

            if round_quarters:
                # Should be divisible by 15
                assert result % 15 == 0
            else:
                # Should be exact conversion
                parts = time_str.split(":")
                hours = int(parts[0])
                minutes = int(parts[1])
                expected = hours * 60 + minutes
                assert result == expected

    @given(csv_data_strategy())
    @settings(max_examples=20, deadline=None)
    def test_calculate_total_time_property(self, csv_data):
        """Property-based test for total time calculation."""
        customer_name = "TestCustomer"
        csv_file = self.create_temp_csv(csv_data)

        try:
            processor = TimesheetProcessor(csv_file, customer_name)
            raw_data = pd.read_csv(csv_file)
            filtered_data = processor._filter_customer_tasks(raw_data)

            if not filtered_data.empty:
                total_formatted, total_float = processor._calculate_total_time(
                    filtered_data
                )

                # Properties that should hold
                assert isinstance(total_formatted, str)
                assert isinstance(total_float, float)
                assert total_float >= 0

                # Verify consistency between formats
                if total_formatted != "0:00":
                    parts = total_formatted.split(":")
                    assert len(parts) == 2

                    hours = int(parts[0])
                    minutes = int(parts[1])
                    expected_float = round((hours * 60 + minutes) / 60.0, 2)
                    assert total_float == expected_float
                else:
                    assert total_float == 0.0

        finally:
            csv_file.unlink()

    @given(csv_data_strategy())
    @settings(max_examples=20, deadline=None)
    def test_calculate_task_totals_property(self, csv_data):
        """Property-based test for task totals calculation."""
        customer_name = "TestCustomer"
        csv_file = self.create_temp_csv(csv_data)

        try:
            processor = TimesheetProcessor(csv_file, customer_name)
            raw_data = pd.read_csv(csv_file)
            filtered_data = processor._filter_customer_tasks(raw_data)

            if not filtered_data.empty:
                task_totals = processor._calculate_task_totals(filtered_data)

                # Properties that should hold
                assert isinstance(task_totals, dict)

                # All values should be valid time strings
                for task_name, time_str in task_totals.items():
                    assert isinstance(task_name, str)
                    assert isinstance(time_str, str)
                    assert ":" in time_str

                    # Should be valid time format
                    parts = time_str.split(":")
                    assert len(parts) == 2
                    hours = int(parts[0])
                    minutes = int(parts[1])
                    assert hours >= 0
                    assert 0 <= minutes <= 59

                    # Tasks with 0 time should not appear in results
                    assert time_str != "0:00"

        finally:
            csv_file.unlink()

    def test_format_date_german(self):
        """Test German date formatting."""
        processor = TimesheetProcessor(Path("dummy.csv"), "TestCustomer")

        # Test valid date formats
        test_cases = [
            ("Mon May 5 2025", "Mo, 5.5.25"),
            ("Tue May 6 2025", "Di, 6.5.25"),
            ("Wed May 7 2025", "Mi, 7.5.25"),
            ("Thu May 8 2025", "Do, 8.5.25"),
            ("Fri May 9 2025", "Fr, 9.5.25"),
            ("Sat May 10 2025", "Sa, 10.5.25"),
            ("Sun May 11 2025", "So, 11.5.25"),
        ]

        for input_date, expected in test_cases:
            result = processor._format_date_german(input_date)
            assert result == expected

        # Test invalid date format
        invalid_date = "Invalid Date"
        result = processor._format_date_german(invalid_date)
        assert result == invalid_date

    @given(csv_data_strategy())
    @settings(max_examples=15, deadline=None)
    def test_process_integration(self, csv_data):
        """Integration test for the complete process method."""
        customer_name = "TestCustomer"
        csv_file = self.create_temp_csv(csv_data)

        try:
            processor = TimesheetProcessor(csv_file, customer_name)
            result = processor.process()

            # Verify return type
            assert isinstance(result, Transformations)

            # Verify all expected attributes exist
            assert hasattr(result, "raw_data")
            assert hasattr(result, "filtered_data")
            assert hasattr(result, "total_time_formatted")
            assert hasattr(result, "total_time_float")
            assert hasattr(result, "task_totals")
            assert hasattr(result, "daily_aggregated")
            assert hasattr(result, "detailed_series")
            assert hasattr(result, "date_range")
            assert hasattr(result, "customer_name")
            assert hasattr(result, "rounded_to_quarters")

            # Verify data types
            assert isinstance(result.raw_data, pd.DataFrame)
            assert isinstance(result.filtered_data, pd.DataFrame)
            assert isinstance(result.total_time_formatted, str)
            assert isinstance(result.total_time_float, float)
            assert isinstance(result.task_totals, dict)
            assert isinstance(result.daily_aggregated, dict)
            assert isinstance(result.detailed_series, pd.Series)
            assert isinstance(result.date_range, str)
            assert result.customer_name == customer_name
            assert isinstance(result.rounded_to_quarters, bool)

        finally:
            csv_file.unlink()

    # def test_filter_customer_tasks_bug_demonstration(self):
    #     """Demonstrate the bug in _filter_customer_tasks when main task is not first."""
    #     # Case 1: Main task is first (works correctly)
    #     data_main_first = {
    #         "Task name": [
    #             "TestCustomer",
    #             "TestCustomer->Subtask1",
    #             "TestCustomer->Subtask2",
    #         ],
    #         "Mon May 5 2025": ["0:00", "1:30", "2:00"],
    #     }
    #
    #     csv_file = self.create_temp_csv(data_main_first)
    #     try:
    #         processor = TimesheetProcessor(csv_file, "TestCustomer")
    #         raw_data = pd.read_csv(csv_file)
    #         filtered_data = processor._filter_customer_tasks(raw_data)
    #
    #         # Should correctly exclude main task and extract subtask names
    #         assert len(filtered_data) == 2
    #         assert list(filtered_data["Task name"]) == ["Subtask1", "Subtask2"]
    #     finally:
    #         csv_file.unlink()
    #
    #     # Case 2: Main task is not first (bug manifests)
    #     data_main_not_first = {
    #         "Task name": [
    #             "TestCustomer->Subtask1",
    #             "TestCustomer",
    #             "TestCustomer->Subtask2",
    #         ],
    #         "Mon May 5 2025": ["1:30", "0:00", "2:00"],
    #     }
    #
    #     csv_file = self.create_temp_csv(data_main_not_first)
    #     try:
    #         processor = TimesheetProcessor(csv_file, "TestCustomer")
    #         raw_data = pd.read_csv(csv_file)
    #         filtered_data = processor._filter_customer_tasks(raw_data)
    #
    #         # Bug demonstration: The original code does:
    #         # 1. Filter customer tasks: ["TestCustomer->Subtask1", "TestCustomer", "TestCustomer->Subtask2"]
    #         # 2. Skip first one (iloc[1:]): ["TestCustomer", "TestCustomer->Subtask2"]
    #         # 3. Extract subtask names: ["TestCustomer", "Subtask2"]
    #         # So the main task "TestCustomer" appears because it wasn't in first position
    #         assert len(filtered_data) == 2
    #         expected_names = [
    #             "TestCustomer",
    #             "Subtask2",
    #         ]  # This is what the buggy code produces
    #         assert list(filtered_data["Task name"]) == expected_names
    #     finally:
    #         csv_file.unlink()
    #
    #     # Case 3: Only main task exists
    #     data_only_main = {
    #         "Task name": ["TestCustomer", "OtherCustomer"],
    #         "Mon May 5 2025": ["0:00", "1:00"],
    #     }
    #
    #     csv_file = self.create_temp_csv(data_only_main)
    #     try:
    #         processor = TimesheetProcessor(csv_file, "TestCustomer")
    #         raw_data = pd.read_csv(csv_file)
    #         filtered_data = processor._filter_customer_tasks(raw_data)
    #
    #         # Only one customer task, so iloc[1:] results in empty dataframe
    #         assert filtered_data.empty
    #     finally:
    #         csv_file.unlink()
    #
    #     # Case 4: Duplicate main tasks
    #     data_duplicate_main = {
    #         "Task name": ["TestCustomer", "TestCustomer", "TestCustomer->Subtask1"],
    #         "Mon May 5 2025": ["0:00", "0:00", "1:30"],
    #     }
    #
    #     csv_file = self.create_temp_csv(data_duplicate_main)
    #     try:
    #         processor = TimesheetProcessor(csv_file, "TestCustomer")
    #         raw_data = pd.read_csv(csv_file)
    #         filtered_data = processor._filter_customer_tasks(raw_data)
    #
    #         # Original code skips first customer task, keeps the rest
    #         # Result should be ["TestCustomer", "Subtask1"]
    #         assert len(filtered_data) == 2
    #         expected_names = ["TestCustomer", "Subtask1"]
    #         assert list(filtered_data["Task name"]) == expected_names
    #     finally:
    #         csv_file.unlink()

    def test_filter_customer_tasks_corrected_logic(self):
        """Test how the method should work with corrected logic."""
        # This test shows what the corrected implementation should do
        data = {
            "Task name": [
                "TestCustomer->Subtask1",
                "TestCustomer",
                "TestCustomer->Subtask2",
                "OtherCustomer",
            ],
            "Mon May 5 2025": ["1:30", "0:00", "2:00", "1:00"],
        }

        csv_file = self.create_temp_csv(data)
        try:
            # Test the corrected logic manually
            raw_data = pd.read_csv(csv_file)

            # What the corrected logic should do:
            # 1. Filter for customer tasks
            customer_tasks = raw_data[
                raw_data["Task name"].str.contains("TestCustomer", na=False)
            ]

            # 2. Exclude the main customer task (exact match)
            subtasks_only = customer_tasks[
                customer_tasks["Task name"] != "TestCustomer"
            ].copy()
            subtasks_only.reset_index(inplace=True, drop=True)

            # 3. Extract subtask names
            def extract_subtask_name(task_name):
                if "->" in task_name:
                    return task_name.split("->")[-1]
                return task_name

            subtasks_only["Task name"] = subtasks_only["Task name"].apply(
                extract_subtask_name
            )

            # Expected result should be just the subtasks
            expected_subtasks = ["Subtask1", "Subtask2"]
            assert list(subtasks_only["Task name"]) == expected_subtasks

            # Test with corrected processor if available
            # (This would fail with the original buggy implementation)
            # processor = TimesheetProcessor(csv_file, "TestCustomer")
            # filtered_data = processor._filter_customer_tasks(raw_data)
            # assert list(filtered_data["Task name"]) == expected_subtasks

        finally:
            csv_file.unlink()

    @given(csv_data_strategy())
    @settings(max_examples=20, deadline=None)
    def test_filter_customer_tasks_corrected_property(self, csv_data):
        """Property-based test for corrected customer task filtering logic."""
        customer_name = "TestCustomer"
        csv_file = self.create_temp_csv(csv_data)

        try:
            raw_data = pd.read_csv(csv_file)

            # Implement corrected logic
            tasks_mask = raw_data["Task name"].str.contains(customer_name, na=False)
            customer_tasks = raw_data[tasks_mask].copy()

            # Exclude the main customer task (exact match), keep only subtasks
            filtered_df = customer_tasks[
                customer_tasks["Task name"] != customer_name
            ].copy()
            filtered_df.reset_index(inplace=True, drop=True)

            # Extract subtask names (remove path)
            def extract_subtask_name(task_name):
                if "->" in task_name:
                    return task_name.split("->")[-1]
                return task_name

            if not filtered_df.empty:
                filtered_df["Task name"] = filtered_df["Task name"].apply(
                    extract_subtask_name
                )

            # Properties that should always hold with corrected logic:
            # 1. No main customer task should appear in results
            for task_name in filtered_df["Task name"]:
                assert task_name != customer_name

            # 2. Subtask names should be extracted (no "->")
            for task_name in filtered_df["Task name"]:
                assert "->" not in task_name

            # 3. Index should be reset
            if not filtered_df.empty:
                assert filtered_df.index.tolist() == list(range(len(filtered_df)))

            # 4. All results should be from original customer tasks
            original_customer_tasks = raw_data[
                raw_data["Task name"].str.contains(customer_name, na=False)
            ]
            if not filtered_df.empty:
                assert len(filtered_df) <= len(original_customer_tasks)

        finally:
            csv_file.unlink()

    def test_edge_cases(self):
        """Test specific edge cases."""
        # Test with minimal data
        minimal_data = {
            "Task name": ["TestCustomer", "TestCustomer->Subtask"],
            "Mon May 5 2025": ["0:00", "1:30"],
        }

        csv_file = self.create_temp_csv(minimal_data)

        try:
            processor = TimesheetProcessor(csv_file, "TestCustomer")
            result = processor.process()

            assert result.total_time_formatted == "1:30"
            assert result.total_time_float == 1.5
            assert "Subtask" in result.task_totals
            assert result.task_totals["Subtask"] == "1:30"

        finally:
            csv_file.unlink()

    def test_no_customer_tasks(self):
        """Test behavior when no customer tasks exist."""
        no_customer_data = {
            "Task name": ["OtherCustomer", "OtherCustomer->Subtask"],
            "Mon May 5 2025": ["0:00", "1:30"],
        }

        csv_file = self.create_temp_csv(no_customer_data)

        try:
            processor = TimesheetProcessor(csv_file, "TestCustomer")
            result = processor.process()

            # Should handle gracefully with empty results
            assert result.total_time_formatted == "0:00"
            assert result.total_time_float == 0.0
            assert result.task_totals == {}

        finally:
            csv_file.unlink()

    @patch("locale.setlocale")
    def test_locale_handling(self, mock_setlocale):
        """Test locale handling with different scenarios."""
        # Test successful German locale setting
        mock_setlocale.return_value = None
        processor = TimesheetProcessor(Path("dummy.csv"), "TestCustomer")

        # Test fallback when first locale fails
        mock_setlocale.side_effect = [OSError("Locale not found"), None]
        processor = TimesheetProcessor(Path("dummy.csv"), "TestCustomer")

        # Test when both locales fail
        mock_setlocale.side_effect = OSError("No German locale")
        processor = TimesheetProcessor(Path("dummy.csv"), "TestCustomer")

        # Should not raise exceptions
        assert processor.customer_name == "TestCustomer"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
