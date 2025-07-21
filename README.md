# ktimetool

A simple CLI tool for processing KTimeTracker exports into timesheets and invoices.

## Installation

```bash
pip install -e .
```

## Usage

```bash
# Show timesheet
ktimetool report show -f history.csv -n "Customer Name"

# Generate Excel and PDF timesheet
ktimetool report gen -f history.csv -n "Customer Name" -o /path/to/output

# Show invoice data:
ktimetool invoice show -f history.csv -n "Customer Name" --round

# Generate PDF invoice
ktimetool report gen -f history.csv -n "Customer Name" -o /path/to/output
```
