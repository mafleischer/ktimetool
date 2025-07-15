"""Invoice generation commands."""

import importlib.util
from pathlib import Path

import typer
from rich.console import Console
from typing_extensions import Annotated

from ktimetool.core.processor import TimesheetProcessor

app = typer.Typer()
console = Console()


@app.command()
def run(
    file: Annotated[Path, typer.Option("-f", "--file", help="Path to CSV file")],
    name: Annotated[str, typer.Option("-n", "--name", help="Task name to filter")],
):
    """Run plugin script in ~/ktimetool/plugin/ named <name>.py against the file."""
    plugin_path = Path.home() / f"ktimetool/plugin/{name}.py"

    # if not Path(Path.home() / plugin_path).exists():
    if not plugin_path.exists():
        console.print(
            f"[red]No plugin {name}.py in plugin directory ~/ktimetool/plugin/[/red]"
        )
        raise typer.Exit(1)

    if not file.exists():
        console.print(f"[red]Error: File {file} not found[/red]")
        raise typer.Exit(1)

    # Dynamically import the module
    spec = importlib.util.spec_from_file_location(name, plugin_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    if hasattr(module, "plugin"):
        console.print(f"[white]Running plugin function in {name}.py[/white]")

        processor = TimesheetProcessor(file, name, round_quarters=False)
        transformations = processor.process()

        module.plugin(transformations)
    else:
        console.print(f"[red]No 'plugin' function found in {name}.py[/red]")
        raise typer.Exit(1)

    console.print(f"[green]Finished running plugin function in {name}.py[/green]")
