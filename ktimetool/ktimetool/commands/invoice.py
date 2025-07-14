"""Invoice generation commands."""

import typer
from rich.console import Console

app = typer.Typer()
console = Console()

@app.command()
def show():
    """Show invoice in terminal."""
    console.print("[yellow]Invoice show command - to be implemented[/yellow]")

@app.command()
def gen():
    """Generate invoice files."""
    console.print("[yellow]Invoice gen command - to be implemented[/yellow]")
