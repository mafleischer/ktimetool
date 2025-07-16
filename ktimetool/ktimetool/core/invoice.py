"""
Invoice generation module for ktimetool.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import jinja2
from weasyprint import HTML


class InvoiceGenerator:
    """Handles invoice generation from timesheet data."""

    def __init__(self, name: str, transformations, out_dir: Path):
        self.name = name
        self.transformations = transformations
        self.out_dir = out_dir
        self.invoice_templates_dir = Path.home() / "ktimetool" / "invoice_templates"
        self.invoice_data_dir = Path.home() / "ktimetool" / "invoice_data"
        self.conf_dir = Path.home() / "ktimetool" / "conf"

        # Ensure directories exist
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.invoice_templates_dir.mkdir(parents=True, exist_ok=True)
        self.invoice_data_dir.mkdir(parents=True, exist_ok=True)
        self.conf_dir.mkdir(parents=True, exist_ok=True)

    def _get_next_invoice_number(self) -> str:
        """Get and increment the invoice counter."""
        counter_file = self.conf_dir / "invoice_counter.txt"

        if not counter_file.exists():
            counter = 1
        else:
            with open(counter_file, "r") as f:
                counter = int(f.read().strip())

        # Generate invoice number with today's date
        today = datetime.now()
        invoice_number = f"{today.strftime('%Y%m%d')}-{counter:03d}"

        # Increment counter
        with open(counter_file, "w") as f:
            f.write(str(counter + 1))

        return invoice_number

    def _load_invoice_data(self) -> Dict:
        """Load invoice data from JSON file."""
        data_file = self.invoice_data_dir / f"{self.name}.json"

        if not data_file.exists():
            raise FileNotFoundError(f"Invoice data file not found: {data_file}")

        with open(data_file, "r") as f:
            return json.load(f)

    def _create_invoice_items(self, processor, task_total: bool) -> List[Dict]:
        """Create invoice items from task data."""
        items = []

        # Load base invoice data to get rate and tax
        base_data = self._load_invoice_data()
        rate = base_data["invoice"]["rate"]
        tax = base_data["invoice"]["vat"] * 100  # Convert to percentage

        if task_total:
            # Combine all tasks into one position
            total_hours = self.transformations.total_time_float
            # Chain task names together
            task_names = list(self.transformations.task_totals.keys())
            description = ", ".join(task_names)

            item = {
                "description": description,
                "quantity": total_hours,
                "unit_price": rate,
                "tax": tax,
                "total": total_hours * rate,
            }
            items.append(item)
        else:
            # Create separate positions for each task
            for task_name, time_str in self.transformations.task_totals.items():
                minutes = processor._time_to_minutes(time_str)
                hours = processor._minutes_to_float(minutes)

                item = {
                    "description": task_name,
                    "quantity": hours,
                    "unit_price": rate,
                    "tax": tax,
                    "total": hours * rate,
                }
                items.append(item)

        return items

    def _prepare_invoice_data(self, processor, task_total: bool) -> Dict:
        """Prepare complete invoice data for template rendering."""
        base_data = self._load_invoice_data()

        # Add invoice number and date
        invoice_number = self._get_next_invoice_number()
        today = datetime.now()

        base_data["invoice"]["invoice_number"] = invoice_number
        base_data["invoice"]["invoice_date"] = today.strftime("%d.%m.%y")

        # Add computed items
        base_data["invoice"]["items"] = self._create_invoice_items(
            processor, task_total
        )

        # Calculate totals
        subtotal = sum(item["total"] for item in base_data["invoice"]["items"])
        vat_amount = subtotal * base_data["invoice"]["vat"]
        total = subtotal + vat_amount

        # Format with German number formatting (comma as decimal separator)
        base_data["invoice"]["subtotal"] = f"{subtotal:.2f}".replace(".", ",")
        base_data["invoice"]["vat_amount"] = f"{vat_amount:.2f}".replace(".", ",")
        base_data["invoice"]["total"] = f"{total:.2f}".replace(".", ",")
        base_data["invoice"]["vat_rate"] = f"{base_data['invoice']['vat'] * 100:.0f}"

        # Add transformation data
        base_data["invoice"]["customer_name"] = self.transformations.customer_name
        base_data["invoice"]["date_range"] = self.transformations.date_range

        return base_data

    def _render_html(self, invoice_data: Dict) -> str:
        """Render HTML template with invoice data."""
        template_file = self.invoice_templates_dir / f"{self.name}.html"

        if not template_file.exists():
            raise FileNotFoundError(f"Invoice template not found: {template_file}")

        # Load and render template
        with open(template_file, "r", encoding="utf-8") as f:
            template_content = f.read()

        # Set up Jinja2 environment with template directory for proper file loading
        template_env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(self.invoice_templates_dir)
        )
        template = template_env.get_template(f"{self.name}.html")

        return template.render(**invoice_data)

    def generate_files(self, processor, task_total: bool = True) -> Dict[str, Path]:
        """Generate invoice files (PDF only)."""
        invoice_data = self._prepare_invoice_data(processor, task_total)
        html_content = self._render_html(invoice_data)

        # Generate PDF with correct filename format
        customer_id = invoice_data["invoice"]["customer_id"]
        invoice_number = invoice_data["invoice"]["invoice_number"]
        pdf_path = self.out_dir / f"R{customer_id}-{invoice_number}.pdf"

        HTML(string=html_content, base_url=str(self.invoice_templates_dir)).write_pdf(
            pdf_path
        )

        return {"pdf": pdf_path}

    def generate_docx(self, processor, task_total: bool = True) -> Path:
        """Generate DOCX invoice."""
        invoice_data = self._prepare_invoice_data(processor, task_total)

        # Create DOCX document
        doc = Document()

        # Add header
        header = doc.add_heading(
            f"Invoice R{invoice_data['invoice']['customer_id']}-{invoice_data['invoice']['invoice_number']}",
            0,
        )

        # Add customer info
        doc.add_paragraph(f"Customer: {invoice_data['invoice']['customer_name']}")
        doc.add_paragraph(f"Date: {invoice_data['invoice']['invoice_date']}")
        doc.add_paragraph(f"Period: {invoice_data['invoice']['date_range']}")
        doc.add_paragraph("")

        # Add table with items
        table = doc.add_table(rows=1, cols=5)
        table.style = "Table Grid"

        # Header row
        hdr_cells = table.rows[0].cells
        hdr_cells[0].text = "Description"
        hdr_cells[1].text = "Quantity"
        hdr_cells[2].text = "Unit Price"
        hdr_cells[3].text = "Tax %"
        hdr_cells[4].text = "Total"

        # Data rows
        for item in invoice_data["invoice"]["items"]:
            row_cells = table.add_row().cells
            row_cells[0].text = item["description"]
            row_cells[1].text = f"{item['quantity']:.1f}h"
            row_cells[2].text = f"€{item['unit_price']:.2f}"
            row_cells[3].text = f"{item['tax']:.0f}%"
            row_cells[4].text = f"€{item['total']:.2f}"

        # Add totals
        doc.add_paragraph("")
        doc.add_paragraph(f"Subtotal: €{invoice_data['invoice']['subtotal']}")

        vat_rate = invoice_data["invoice"]["vat"]
        if isinstance(vat_rate, str):
            vat_amount = float(vat_rate)
        else:
            vat_amount = vat_rate

        doc.add_paragraph(f"VAT (19%): €{vat_amount:.2f}")
        doc.add_paragraph(f"Total: €{invoice_data['invoice']['total']}")

        # Save document with correct filename format
        customer_id = invoice_data["invoice"]["customer_id"]
        invoice_number = invoice_data["invoice"]["invoice_number"]
        docx_path = self.out_dir / f"R{customer_id}-{invoice_number}.docx"
        doc.save(docx_path)

        return docx_path

    def get_invoice_summary(self, processor, task_total: bool = True) -> Dict:
        """Get invoice summary for display purposes."""
        base_data = self._load_invoice_data()
        items = self._create_invoice_items(processor, task_total)

        subtotal = sum(item["total"] for item in items)
        vat_amount = subtotal * base_data["invoice"]["vat"]
        total = subtotal + vat_amount

        return {
            "items": items,
            "subtotal": subtotal,
            "vat_rate": base_data["invoice"]["vat"],
            "vat_amount": vat_amount,
            "total": total,
            "customer_name": self.transformations.customer_name,
            "date_range": self.transformations.date_range,
        }
