from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from ..core.processor import TimesheetProcessor
from ..core.transformations import Transformations
from ..core.invoice import InvoiceGenerator

app = typer.Typer()
console = Console()


@app.command()
def show(
    file: Annotated[Path, typer.Option("-f", "--file", help="Path to CSV file")],
    name: Annotated[str, typer.Option("-n", "--name", help="Task name to filter")],
    task_total: Annotated[
        bool,
        typer.Option(
            "-t", "--task-total", help="Make one position containing all tasks"
        ),
    ] = True,
    round_quarters: Annotated[
        bool, typer.Option("--round", help="Round to quarter hours")
    ] = False,
):
    """Show invoice in terminal."""
    if not file.exists():
        console.print(f"[red]Error: File {file} not found[/red]")
        raise typer.Exit(1)

    processor = TimesheetProcessor(file, name, round_quarters)
    transformations = processor.process()

    # Create invoice generator for summary
    out_dir = Path.home() / "ktimetool" / "out"
    invoice_gen = InvoiceGenerator(name, transformations, out_dir)

    try:
        invoice_summary = invoice_gen.get_invoice_summary(processor, task_total)

        # Create table for tasks and prices
        table = Table(title=f"Invoice Preview - {transformations.customer_name}")
        table.add_column("Description", style="cyan")
        table.add_column("Hours", justify="right", style="magenta")
        table.add_column("Rate", justify="right", style="green")
        table.add_column("Total", justify="right", style="yellow")

        for item in invoice_summary["items"]:
            table.add_row(
                item["description"],
                f"{item['quantity']:.1f}h",
                f"€{item['unit_price']:.2f}",
                f"€{item['total']:.2f}",
            )

        console.print(table)

        # Summary table
        summary_table = Table(title="Summary")
        summary_table.add_column("Description", style="cyan")
        summary_table.add_column("Amount", justify="right", style="green")

        summary_table.add_row("Subtotal", f"€{invoice_summary['subtotal']:.2f}")
        summary_table.add_row(
            f"VAT ({invoice_summary['vat_rate'] * 100:.0f}%)",
            f"€{invoice_summary['vat_amount']:.2f}",
        )
        summary_table.add_row("Total", f"€{invoice_summary['total']:.2f}", style="bold")

        console.print(summary_table)
        console.print(f"\n[blue]Period: {transformations.date_range}[/blue]")

    except FileNotFoundError as e:
        console.print(f"[red]Error: {e}[/red]")
        raise typer.Exit(1)


@app.command()
def gen(
    file: Annotated[Path, typer.Option("-f", "--file", help="Path to CSV file")],
    name: Annotated[str, typer.Option("-n", "--name", help="Task name to filter")],
    task_total: Annotated[
        bool,
        typer.Option(
            "-t", "--task-total", help="Make one position containing all tasks"
        ),
    ] = True,
    round_quarters: Annotated[
        bool, typer.Option("--round", help="Round to quarter hours")
    ] = False,
    out_dir: Annotated[
        Path, typer.Option("-o", "--out-dir", help="Output directory")
    ] = None,
):
    """Generate invoice files."""
    if not file.exists():
        console.print(f"[red]Error: File {file} not found[/red]")
        raise typer.Exit(1)

    processor = TimesheetProcessor(file, name, round_quarters)
    transformations = processor.process()

    # Set default output directory if not provided
    if out_dir is None:
        out_dir = Path.home() / "ktimetool" / "out"

    # Create invoice generator
    invoice_gen = InvoiceGenerator(name, transformations, out_dir)

    try:
        # Generate PDF only
        console.print("[blue]Generating PDF invoice...[/blue]")
        files = invoice_gen.generate_files(processor, task_total)
        console.print(f"[green]PDF generated: {files['pdf']}[/green]")

        # Show summary
        invoice_summary = invoice_gen.get_invoice_summary(processor, task_total)
        console.print(f"\n[cyan]Invoice Summary:[/cyan]")
        console.print(f"Customer: {transformations.customer_name}")
        console.print(f"Period: {transformations.date_range}")
        console.print(f"Total: €{invoice_summary['total']:.2f}")

    except FileNotFoundError as e:
        console.print(f"[red]Error: {e}[/red]")
        console.print(f"[yellow]Make sure the following files exist:[/yellow]")
        console.print(f"- Invoice template: ~/ktimetool/invoice_templates/{name}.html")
        console.print(f"- Invoice data: ~/ktimetool/invoice_data/{name}.json")
        raise typer.Exit(1)
    except Exception as e:
        console.print(f"[red]Error generating invoice: {e}[/red]")
        raise typer.Exit(1)
