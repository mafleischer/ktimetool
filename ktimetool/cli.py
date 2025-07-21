"""Main CLI interface for ktimetool."""

import typer
from typing_extensions import Annotated
from pathlib import Path

from .commands import report, invoice, plugin

app = typer.Typer(help="Process KTimeTracker exports into timesheets and invoices")

app.add_typer(report.app, name="report", help="Generate timesheet reports")
app.add_typer(invoice.app, name="invoice", help="Generate invoices")
app.add_typer(plugin.app, name="plugin", help="Run custom plugins")

if __name__ == "__main__":
    app()
