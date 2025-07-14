"""Data container for transformation results."""

from dataclasses import dataclass
from typing import Dict, Any
import pandas as pd

@dataclass
class Transformations:
    """Container for all transformation results."""
    
    # Raw data
    raw_data: pd.DataFrame
    filtered_data: pd.DataFrame
    
    # Time calculations
    total_time_formatted: str  # HH:MM format
    total_time_float: float    # decimal hours
    
    # Aggregations
    task_totals: Dict[str, str]  # task_name -> time_formatted
    daily_aggregated: Dict[tuple, str]  # (date, tasks_joined) -> time_formatted
    detailed_series: pd.Series  # MultiIndex series with date/task
    
    # Metadata
    date_range: str  # "DD-MM to DD-MM YYYY"
    customer_name: str
    rounded_to_quarters: bool
    
    def __post_init__(self):
        """Additional processing after initialization."""
        # Any additional computed properties can go here
        pass
