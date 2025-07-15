"""Export functionality for different formats."""

import pandas as pd
from pathlib import Path
from datetime import datetime
import locale
from openpyxl import load_workbook
from openpyxl.drawing.image import Image
from jinja2 import Template
import weasyprint

from .transformations import Transformations


class BaseExporter:
    """Base class for exporters."""

    def __init__(
        self, transformations: Transformations, name: str, out_dir: Path = None
    ):
        self.transformations = transformations
        self.name = name
        self.out_dir = out_dir or Path.home() / "ktimetool" / "out"

        # Create output directory with date and name
        today = datetime.now().strftime("%d_%m_%Y")
        self.output_path = self.out_dir / today / name
        self.output_path.mkdir(parents=True, exist_ok=True)

    def _get_filename_base(self) -> str:
        """Generate base filename."""
        return f"timesheet_{self.name}_{self.transformations.date_range.replace(' to ', '_').replace(' ', '_')}"

    def _get_header_text(self) -> str:
        """Get header text from file or fallback to default."""
        header_file = (
            Path.home()
            / "ktimetool"
            / "include"
            / "timesheet_headers"
            / f"{self.name}.txt"
        )

        if header_file.exists():
            try:
                with open(header_file, "r", encoding="utf-8") as f:
                    return f.read().strip()
            except Exception:
                pass  # Fall back to default

        return ""


class ExcelExporter(BaseExporter):
    """Export to Excel format."""

    def export(self) -> Path:
        """Export to Excel file."""
        filename = f"{self._get_filename_base()}.xlsx"
        output_file = self.output_path / filename

        # Create DataFrame from daily aggregated data
        data = []
        for (date, tasks), time_str in self.transformations.daily_aggregated.items():
            data.append({"Datum": date, "Arbeit": tasks, "Zeiten": time_str})

        df = pd.DataFrame(data)

        # Add summary row
        summary_row = pd.DataFrame(
            [
                {"Datum": "", "Arbeit": "", "Zeiten": ""},
                {
                    "Datum": "",
                    "Arbeit": "",
                    "Zeiten": f"Summe: {self.transformations.total_time_formatted}",
                },
            ]
        )
        df = pd.concat([df, summary_row], ignore_index=True)

        # Export to Excel
        df.to_excel(output_file, index=False, startrow=2)

        # Load workbook for formatting
        wb = load_workbook(output_file)
        sheet = wb.active

        # Add header
        header_text = self._get_header_text()
        sheet.cell(row=1, column=2, value=header_text)

        # Adjust column widths
        sheet.column_dimensions["A"].width = 20
        sheet.column_dimensions["B"].width = 50
        sheet.column_dimensions["C"].width = 15

        # Adjust row heights
        sheet.row_dimensions[1].height = 90

        # Add signature section
        signature_row = len(df) + 6
        current_date = datetime.now().strftime("%d.%m.%y")
        sheet.cell(row=signature_row, column=2, value=f"Unterschrift: {current_date}")
        sheet.cell(row=signature_row + 3, column=2, value="Abnahme SSE:")

        # Add signature image if it exists
        signature_path = Path.home() / "ktimetool" / "include" / "signature.png"
        if signature_path.exists():
            try:
                img = Image(str(signature_path))
                img.width = 200
                img.height = 100
                sheet.add_image(img, f"B{signature_row + 1}")
            except Exception:
                pass  # Continue without signature image

        wb.save(output_file)
        return output_file


class PDFExporter(BaseExporter):
    """Export to PDF format."""

    def _get_signature_path(self) -> Path:
        """Get signature image path if it exists."""
        signature_path = Path.home() / "ktimetool" / "include" / "signature.png"
        return signature_path if signature_path.exists() else None

    def export(self) -> Path:
        """Export to PDF file."""
        filename = f"{self._get_filename_base()}.pdf"
        output_file = self.output_path / filename

        # Get signature image path
        signature_path = self._get_signature_path()

        # Create HTML template
        html_template = """
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <style>
                body { font-family: Arial, sans-serif; margin: 20px; }
                .header { margin-bottom: 30px; white-space: pre-line; }
                .header h1 { margin: 0; }
                .header p { margin: 5px 0; }
                table { border-collapse: collapse; width: 100%; margin-bottom: 30px; }
                th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }
                th { background-color: #f2f2f2; }
                .signature { margin-top: 50px; }
                .signature p { margin: 20px 0; }
                .signature-container { display: flex; align-items: center; gap: 20px; }
                .signature-image { max-width: 200px; max-height: 100px; }
            </style>
        </head>
        <body>
            <h1>Timesheet</h1>
            <div class="header">
                {{ header_text }}
            </div>
            
            <table>
                <thead>
                    <tr>
                        <th>Datum</th>
                        <th>Arbeit</th>
                        <th>Zeiten</th>
                    </tr>
                </thead>
                <tbody>
                    {% for date, tasks in daily_data %}
                    <tr>
                        <td>{{ date }}</td>
                        <td>{{ tasks }}</td>
                        <td>{{ daily_aggregated[(date, tasks)] }}</td>
                    </tr>
                    {% endfor %}
                    <tr>
                        <td></td>
                        <td></td>
                        <td><strong>Summe: {{ total_time }}</strong></td>
                    </tr>
                </tbody>
            </table>
            
            <div class="signature">
                <p>Unterschrift:</p>
                <div class="signature-container">
                    <span>{{ current_date }}, </span>
                    {% if signature_path %}
                    <img src="file://{{ signature_path }}" alt="Signature" class="signature-image">
                    {% endif %}
                </div>
            </div>
        </body>
        </html>
        """

        # Render template
        template = Template(html_template)
        html_content = template.render(
            header_text=self._get_header_text(),
            daily_data=list(self.transformations.daily_aggregated.keys()),
            daily_aggregated=self.transformations.daily_aggregated,
            total_time=self.transformations.total_time_formatted,
            current_date=datetime.now().strftime("%d.%m.%y"),
            signature_path=signature_path,
        )

        # Convert to PDF
        weasyprint.HTML(string=html_content).write_pdf(output_file)

        return output_file
