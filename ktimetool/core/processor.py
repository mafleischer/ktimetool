"""Main timesheet processing logic."""

import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import re
import locale

from .transformations import Transformations


class TimesheetProcessor:
    """Process KTimeTracker CSV exports into timesheet data."""

    def __init__(
        self, csv_file: Path, customer_name: str, round_quarters: bool = False
    ):
        self.csv_file = csv_file
        self.customer_name = customer_name
        self.round_quarters = round_quarters

        # Set German locale for date formatting
        try:
            locale.setlocale(locale.LC_TIME, "de_DE.UTF-8")
        except (locale.Error, OSError):
            try:
                locale.setlocale(locale.LC_TIME, "de_DE")
            except (locale.Error, OSError):
                # Fallback if German locale is not available
                pass

    def process(self) -> Transformations:
        """Process the CSV file and return transformation results."""
        # Load and filter data
        raw_data = pd.read_csv(self.csv_file)
        filtered_data = self._filter_customer_tasks(raw_data)

        # Calculate total time
        total_time_formatted, total_time_float = self._calculate_total_time(
            filtered_data
        )

        # Calculate per-task totals
        task_totals = self._calculate_task_totals(filtered_data)

        # Calculate daily aggregations
        daily_aggregated = self._calculate_daily_aggregated(filtered_data)

        # Create detailed series
        detailed_series = self._create_detailed_series(filtered_data)

        # Calculate date range
        date_range = self._calculate_date_range(filtered_data)

        return Transformations(
            raw_data=raw_data,
            filtered_data=filtered_data,
            total_time_formatted=total_time_formatted,
            total_time_float=total_time_float,
            task_totals=task_totals,
            daily_aggregated=daily_aggregated,
            detailed_series=detailed_series,
            date_range=date_range,
            customer_name=self.customer_name,
            rounded_to_quarters=self.round_quarters,
        )

    def _filter_customer_tasks(self, df: pd.DataFrame) -> pd.DataFrame:
        """Filter tasks containing the customer name - CORRECTED VERSION."""
        # Filter for tasks that contain the customer name
        tasks_mask = df["Task name"].str.contains(self.customer_name, na=False)
        customer_tasks = df[tasks_mask].copy()

        # Exclude the main customer task (exact match), keep only subtasks
        # This is the bug fix - we explicitly exclude the main task rather than assuming position
        filtered_df = customer_tasks[
            customer_tasks["Task name"] != self.customer_name
        ].copy()
        filtered_df.reset_index(inplace=True, drop=True)

        # Extract subtask names (remove path)
        def extract_subtask_name(task_name):
            if "->" in task_name:
                return task_name.split("->")[-1]
            return task_name

        filtered_df["Task name"] = filtered_df["Task name"].apply(extract_subtask_name)

        return filtered_df

    def _time_to_minutes(self, time_str: str) -> int:
        """Convert HH:MM format to total minutes."""
        if pd.isna(time_str) or time_str == "0:00":
            return 0

        parts = time_str.split(":")
        if len(parts) != 2:
            return 0

        try:
            hours = int(parts[0])
            minutes = int(parts[1])
            total_minutes = hours * 60 + minutes

            if self.round_quarters:
                # Round to nearest quarter hour (15 minutes)
                total_minutes = ((total_minutes + 7) // 15) * 15

            return total_minutes
        except (ValueError, IndexError):
            return 0

    def _minutes_to_time(self, minutes: int) -> str:
        """Convert total minutes to HH:MM format."""
        if minutes == 0:
            return "0:00"

        hours = minutes // 60
        mins = minutes % 60
        return f"{hours}:{mins:02d}"

    def _minutes_to_float(self, minutes: int) -> float:
        """Convert minutes to decimal hours."""
        return round(minutes / 60.0, 2)

    def _calculate_total_time(self, df: pd.DataFrame) -> tuple[str, float]:
        """Calculate total time worked."""
        total_minutes = 0

        # Sum all time columns (skip Task name column)
        for col in df.columns:
            if col != "Task name":
                for time_str in df[col]:
                    total_minutes += self._time_to_minutes(time_str)

        total_formatted = self._minutes_to_time(total_minutes)
        total_float = self._minutes_to_float(total_minutes)

        return total_formatted, total_float

    def _calculate_task_totals(self, df: pd.DataFrame) -> dict[str, str]:
        """Calculate total time per task."""
        task_totals = {}

        for idx, row in df.iterrows():
            task_name = row["Task name"]
            task_minutes = 0

            # Sum across all date columns for this task
            for col in df.columns:
                if col != "Task name":
                    task_minutes += self._time_to_minutes(row[col])

            if task_minutes > 0:
                task_totals[task_name] = self._minutes_to_time(task_minutes)

        return task_totals

    def _calculate_daily_aggregated(self, df: pd.DataFrame) -> dict[tuple, str]:
        """Calculate daily aggregated times with task names."""
        daily_aggregated = {}

        # Process each date column
        for col in df.columns:
            if col == "Task name":
                continue

            daily_minutes = 0
            worked_tasks = []

            # Check each task for this date
            for idx, time_str in enumerate(df[col]):
                task_minutes = self._time_to_minutes(time_str)
                if task_minutes > 0:
                    daily_minutes += task_minutes
                    worked_tasks.append(df.iloc[idx]["Task name"])

            if daily_minutes > 0:
                tasks_joined = ", ".join(worked_tasks)
                # Format date to German
                formatted_date = self._format_date_german(col)
                daily_aggregated[(formatted_date, tasks_joined)] = (
                    self._minutes_to_time(daily_minutes)
                )

        return daily_aggregated

    def _format_date_german(self, date_str: str) -> str:
        """Format date string to German format."""
        try:
            # Parse date format like "Mon May 5 2025"
            # Set locale to C/POSIX to ensure English month names are parsed correctly
            original_locale = locale.getlocale(locale.LC_TIME)
            try:
                locale.setlocale(locale.LC_TIME, "C")
                date_obj = datetime.strptime(date_str, "%a %b %d %Y")
            finally:
                # Restore original locale
                if original_locale[0] is not None:
                    locale.setlocale(locale.LC_TIME, original_locale)

            # German day abbreviations
            german_days = {
                0: "Mo",  # Monday
                1: "Di",  # Tuesday
                2: "Mi",  # Wednesday
                3: "Do",  # Thursday
                4: "Fr",  # Friday
                5: "Sa",  # Saturday
                6: "So",  # Sunday
            }

            german_day = german_days.get(date_obj.weekday())

            # Format as "Di, 3.6.25"
            return f"{german_day}, {date_obj.day}.{date_obj.month}.{date_obj.strftime('%y')}"
        except (ValueError, locale.Error):
            return date_str

    def _create_detailed_series(self, df: pd.DataFrame) -> pd.Series:
        """Create detailed MultiIndex series."""
        # Convert to long format
        df_melted = df.melt(id_vars=["Task name"], var_name="Date", value_name="Time")

        # Filter out zero times
        df_melted = df_melted[df_melted["Time"] != "0:00"]
        df_melted = df_melted.dropna(subset=["Time"])

        # Format dates to German
        df_melted["Date"] = df_melted["Date"].apply(self._format_date_german)

        # Create MultiIndex
        df_melted.set_index(["Date", "Task name"], inplace=True)

        return df_melted["Time"]

    def _calculate_date_range(self, df: pd.DataFrame) -> str:
        """Calculate date range from CSV columns."""
        date_columns = [col for col in df.columns if col != "Task name"]

        if not date_columns:
            return ""

        # Parse dates and find range
        dates = []
        for col in date_columns:
            try:
                # Parse date format like "Sun Jun 1 2025"
                # Use locale-independent parsing (C locale) since CSV has English dates
                import locale as loc
                old_locale = loc.getlocale(loc.LC_TIME)
                try:
                    loc.setlocale(loc.LC_TIME, "C")
                    date_obj = datetime.strptime(col, "%a %b %d %Y")
                    dates.append(date_obj)
                finally:
                    loc.setlocale(loc.LC_TIME, old_locale)
            except ValueError:
                continue

        if not dates:
            return ""

        dates.sort()
        start_date = dates[0]
        end_date = dates[-1]

        if start_date.year == end_date.year:
            return f"{start_date.strftime('%d-%m')} to {end_date.strftime('%d-%m %Y')}"
        else:
            return (
                f"{start_date.strftime('%d-%m-%Y')} to {end_date.strftime('%d-%m-%Y')}"
            )
