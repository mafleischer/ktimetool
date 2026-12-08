import datetime
from pathlib import Path

from facturx import generate_cii_xml


def generate_xml(invoice_data: dict) -> bytes:
    """Creates EN-16931-compliant ZUGFeRD XML."""
    xml_data = {
        # Invoice
        "BT-3": "380",  # Commercial invoice
        "BT-5": "EUR",  # Currency
        # Payment
        "BT-81": "58",  # Payment means: SEPA credit transfer
        # Invoice totals
        "BT-107": "0.00",  # Allowances
        "BT-108": "0.00",  # Charges
    }

    xml_data["BG-4"] = invoice_data["seller_data_bg_4"]
    xml_data["BG-7"] = invoice_data["buyer_data_bg_7"]

    xml_data["BG-13"] = {  # Delivery information
        "name": invoice_data["buyer_data_bg_7"]["name"],
        "addr_l1": invoice_data["buyer_data_bg_7"]["addr_l1"],
        "postcode": invoice_data["buyer_data_bg_7"]["postcode"],
        "city": invoice_data["buyer_data_bg_7"]["city"],
        "country_code": invoice_data["buyer_data_bg_7"]["country_code"],
    }

    # VAT breakdown
    xml_data["BG-23"] = [
        {
            "BT-116": invoice_data["subtotal"].replace(",", "."),  # Taxable amount
            "BT-117": invoice_data["vat_amount"].replace(",", "."),  # VAT amount
            "BT-118": "S",  # Standard rate
            "BT-119": invoice_data["vat_rate"],  # VAT rate
        }
    ]

    xml_data["BT-1"] = invoice_data["invoice_number"]
    d = datetime.date.strptime(
        invoice_data["invoice_date"], invoice_data["invoice_date_fmt"]
    )
    xml_data["BT-2"] = d.strftime("%Y-%m-%d")
    xml_data["BT-84"] = invoice_data["seller_data"]["iban"]

    # Invoice totals
    xml_data["BT-106"] = invoice_data["subtotal"].replace(",", ".")
    xml_data["BT-109"] = invoice_data["subtotal"].replace(",", ".")
    xml_data["BT-110"] = invoice_data["vat_amount"].replace(",", ".")
    xml_data["BT-112"] = invoice_data["total"].replace(",", ".")
    xml_data["BT-115"] = invoice_data["total"].replace(",", ".")

    # Invoice lines
    xml_data["BG-25"] = []
    for ix, item in enumerate(invoice_data["invoice_items"], 1):
        line = {
            "BT-126": str(ix),  # Line ID
            "BT-129": item["quantity"],  # Quantity
            "BT-153": item["description"],
            "BT-146": item["unit_price"],  # Net unit price
            "BT-149": "1",  # Base quantity
            "BT-130": "HUR",  # Unit: hours
            "BT-131": item["total"],  # Line net amount
            "BT-151": "S",  # VAT category
            "BT-152": item["tax"],  # VAT rate
        }

        xml_data["BG-25"].append(line)

    xml = generate_cii_xml(
        xml_data,
        level="en16931",
    )

    return xml
