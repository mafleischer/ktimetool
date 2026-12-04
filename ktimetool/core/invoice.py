"""
Invoice generation module for ktimetool.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import jinja2
from facturx import generate_from_file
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

            # Apply currency rounding to the total
            item_total = round(total_hours * rate, 2)

            item = {
                "description": description,
                "quantity": total_hours,
                "unit_price": rate,
                "tax": tax,
                "total": item_total,
            }
            items.append(item)
        else:
            # Create separate positions for each task
            for task_name, time_str in self.transformations.task_totals.items():
                minutes = processor._time_to_minutes(time_str)
                hours = processor._minutes_to_float(minutes)

                # Apply currency rounding to each item total
                item_total = round(hours * rate, 2)

                item = {
                    "description": task_name,
                    "quantity": hours,
                    "unit_price": rate,
                    "tax": tax,
                    "total": item_total,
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
        base_data["invoice"]["invoice_items"] = self._create_invoice_items(
            processor, task_total
        )

        # Calculate totals
        subtotal = sum(item["total"] for item in base_data["invoice"]["invoice_items"])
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
        base_data["invoice"]["for_months"] = self._calculate_for_months()

        return base_data

    def _calculate_for_months(self) -> str:
        """Calculate the for_months string from date_range.

        Returns format like "10/2025" or "10/2025, 11/2025".
        """
        date_range = self.transformations.date_range
        if not date_range:
            return ""

        # Parse start and end dates from date_range
        # Format is either "DD-MM to DD-MM YYYY" or "DD-MM-YYYY to DD-MM-YYYY"
        parts = date_range.split(" to ")
        if len(parts) != 2:
            return ""

        start_part = parts[0].strip()
        end_part = parts[1].strip()

        # Extract month and year from end part (always has year)
        end_split = end_part.replace(" ", "-").split("-")
        end_month = int(end_split[1])
        end_year = int(end_split[2])

        # Extract month from start part
        start_split = start_part.split("-")
        start_month = int(start_split[1])
        start_year = int(start_split[2]) if len(start_split) == 3 else end_year

        # Collect unique months
        months = []
        current_year, current_month = start_year, start_month
        while (current_year, current_month) <= (end_year, end_month):
            months.append(f"{current_month:02d}/{current_year}")
            current_month += 1
            if current_month > 12:
                current_month = 1
                current_year += 1

        return ", ".join(months)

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

    def _render_xml(self, invoice_data: Dict) -> str:
        """Render XML template with invoice data for facture-x."""
        template_file = self.invoice_templates_dir / f"{self.name}.factur-x.xml"

        if not template_file.exists():
            raise FileNotFoundError(f"XML template not found: {template_file}")

        # Load and render template
        with open(template_file, "r", encoding="utf-8") as f:
            template_content = f.read()

        # Set up Jinja2 environment with template directory for proper file loading
        template_env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(self.invoice_templates_dir)
        )
        template = template_env.get_template(f"{self.name}.factur-x.xml")

        return template.render(invoice=invoice_data["invoice"])

    def generate_files(self, processor, task_total: bool = True) -> Dict[str, Path]:
        """Generate invoice files (PDF and facture-x PDF)."""
        invoice_data = self._prepare_invoice_data(processor, task_total)
        html_content = self._render_html(invoice_data)

        # Generate PDF with correct filename format
        customer_id = invoice_data["invoice"]["customer_id"]
        invoice_number = invoice_data["invoice"]["invoice_number"]
        pdf_path = self.out_dir / f"R{customer_id}-{invoice_number}.pdf"

        HTML(string=html_content, base_url=str(self.invoice_templates_dir)).write_pdf(
            pdf_path
        )

        # Generate facture-x PDF
        try:
            # Render XML template with invoice data
            xml_content = self._render_xml(invoice_data)

            # Generate facture-x PDF from regular PDF and XML (overwrites the regular PDF)
            generate_from_file(
                str(pdf_path),
                xml_content,
                output_pdf_file=str(pdf_path),
                check_xsd=False,
            )

        except FileNotFoundError:
            # If XML template doesn't exist, skip facture-x generation
            print(
                f"Warning: XML template not found for {self.name}, skipping facture-x generation"
            )

        return {"pdf": pdf_path}

    def get_invoice_summary(self, processor, task_total: bool = True) -> Dict:
        """Get invoice summary for display purposes."""
        base_data = self._load_invoice_data()
        items = self._create_invoice_items(processor, task_total)

        subtotal = sum(item["total"] for item in items)
        vat_amount = subtotal * base_data["invoice"]["vat"]
        total = subtotal + vat_amount

        # Apply proper currency rounding to avoid floating point precision issues
        subtotal = round(subtotal, 2)
        vat_amount = round(vat_amount, 2)
        total = round(total, 2)

        return {
            "items": items,
            "subtotal": subtotal,
            "vat_rate": base_data["invoice"]["vat"],
            "vat_amount": vat_amount,
            "total": total,
            "customer_name": self.transformations.customer_name,
            "date_range": self.transformations.date_range,
        }
