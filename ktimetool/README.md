# ktimetool

A CLI tool for processing KTimeTracker exports into timesheets and invoices.

## Installation

```bash
pip install -e .
```

## Usage

```bash
# Show timesheet
ktimetool report show -f history.csv -n "Customer Name"

# Generate Excel timesheet
ktimetool report gen -f history.csv -n "Customer Name"

# Round times to quarters
ktimetool report gen -f history.csv -n "Customer Name" --round

# Custom output directory
ktimetool report gen -f history.csv -n "Customer Name" -o /path/to/output
```
