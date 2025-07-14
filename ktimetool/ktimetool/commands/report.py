"""Report generation commands."""

import typer
from typing_extensions import Annotated
from pathlib import Path
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from ..core.processor import TimesheetProcessor
from ..core.transformations import Transformations

app = typer.Typer()
console = Console()

@app.command()
def show(
    file: Annotated[Path, typer.Option("-f", "--file", help="Path to CSV file")] = Path("history.csv"),
    name: Annotated[str, typer.Option("-n", "--name", help="Task name to filter")] = "",
    round_quarters: Annotated[bool, typer.Option("--round", help="Round to quarter hours")] = False,
):
    """Show timesheet in terminal."""
    if not file.exists():
        console.print(f"[red]Error: File {file} not found[/red]")
        raise typer.Exit(1)
    
    if not name:
        console.print("[red]Error: Task name (-n/--name) is required[/red]")
        raise typer.Exit(1)
    
    processor = TimesheetProcessor(file, name, round_quarters)
    transformations = processor.process()
    
    # Display summary
    console.print(Panel(f"[bold]Timesheet Report for: {name}[/bold]"))
    console.print(f"[bold]Total Time:[/bold] {transformations.total_time_formatted} ({transformations.total_time_float:.1f}h)")
    console.print(f"[bold]Date Range:[/bold] {transformations.date_range}")
    console.print(f"[bold]Working Days:[/bold] {len(transformations.daily_aggregated)}")
    
    # Display per-task summary
    console.print("\n[bold]Time per Task:[/bold]")
    task_table = Table(show_header=True, header_style="bold blue")
    task_table.add_column("Task", style="dim")
    task_table.add_column("Time", justify="right")
    
    for task, time_str in transformations.task_totals.items():
        task_table.add_row(task, time_str)
    
    console.print(task_table)
    
    # Display daily summary
    console.print("\n[bold]Daily Summary:[/bold]")
    daily_table = Table(show_header=True, header_style="bold blue")
    daily_table.add_column("Date", style="dim")
    daily_table.add_column("Tasks", style="dim")
    daily_table.add_column("Time", justify="right")
    
    for (date, tasks), time_str in transformations.daily_aggregated.items():
        daily_table.add_row(date, tasks, time_str)
    
    console.print(daily_table)

@app.command()
def gen(
    file: Annotated[Path, typer.Option("-f", "--file", help="Path to CSV file")] = Path("history.csv"),
    name: Annotated[str, typer.Option("-n", "--name", help="Task name to filter")] = "",
    round_quarters: Annotated[bool, typer.Option("--round", help="Round to quarter hours")] = False,
    out_dir: Annotated[Path, typer.Option("-o", "--out-dir", help="Output directory")] = None,
):
    """Generate timesheet files."""
    if not file.exists():
        console.print(f"[red]Error: File {file} not found[/red]")
        raise typer.Exit(1)
    
    if not name:
        console.print("[red]Error: Task name (-n/--name) is required[/red]")
        raise typer.Exit(1)
    
    processor = TimesheetProcessor(file, name, round_quarters)
    transformations = processor.process()
    
    # Generate Excel file
    from ..core.exporters import ExcelExporter, PDFExporter
    excel_exporter = ExcelExporter(transformations, name, out_dir)
    excel_file = excel_exporter.export()
    
    # Generate PDF file
    pdf_exporter = PDFExporter(transformations, name, out_dir)
    pdf_file = pdf_exporter.export()
    
    console.print(f"[green]✓[/green] Generated Excel: {excel_file}")
    console.print(f"[green]✓[/green] Generated PDF: {pdf_file}")
