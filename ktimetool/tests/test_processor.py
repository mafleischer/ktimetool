"""Tests for the timesheet processor."""

import pytest
import pandas as pd
from pathlib import Path
from ktimetool.core.processor import TimesheetProcessor

def test_time_to_float():
    """Test time string to float conversion."""
    processor = TimesheetProcessor(Path("dummy.csv"), "Test", False)
    
    assert processor._time_to_float("1:30") == 1.5
    assert processor._time_to_float("0:00") == 0.0
    assert processor._time_to_float("2:15") == 2.25

def test_float_to_time():
    """Test float to time string conversion."""
    processor = TimesheetProcessor(Path("dummy.csv"), "Test", False)
    
    assert processor._float_to_time(1.5) == "1:30"
    assert processor._float_to_time(0.0) == "0:00"
    assert processor._float_to_time(2.25) == "2:15"
