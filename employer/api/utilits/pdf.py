import logging
import os
from io import BytesIO
from typing import List, Union

from django.conf import settings
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph,
    Spacer, KeepTogether
)

from employer.models.models import Employees

logger = logging.getLogger(__name__)

# Register Fonts
try:
    pdfmetrics.registerFont(TTFont("DejaVuSans", os.path.join(settings.BASE_DIR, 'fonts', 'DejaVuSans.ttf')))
    pdfmetrics.registerFont(TTFont("DejaVuSansBold", os.path.join(settings.BASE_DIR, 'fonts', 'DejaVuSans-Bold.ttf')))
except Exception as e:
    logger.error(f"Font registration failed: {e}")


def generate_employee_qr(employee_id: str, size: int = 100) -> Drawing:
    """
    Generate QR code for employee
    """
    try:
        qr = QrCodeWidget(str(employee_id))
        qr.barWidth = 200
        qr.barHeight = 200

        d = Drawing(80, 80)
        d.add(qr)
        qr.x = -30  # Adjust position

        return d
    except Exception as e:
        logger.error(f"Employee QR generation failed: {e}")
        return None


def create_employee_qrcodes_pdf(
        employee_ids: List[int],
        output_path: Union[str, None] = None
) -> Union[bytes, None]:
    """
    Generate PDF with employee QR codes
    """
    try:
        # Page setup
        page_width, page_height = 100 * mm, 500 * mm

        # Setup document
        if output_path:
            doc = SimpleDocTemplate(output_path, pagesize=(page_width, page_height))
            buffer = None
        else:
            buffer = BytesIO()
            doc = SimpleDocTemplate(buffer, pagesize=(page_width, page_height))

        # Styles
        styles = getSampleStyleSheet()

        # Name style - adjusted for single line
        name_style = ParagraphStyle(
            'NameStyle',
            parent=styles['Normal'],
            fontName='DejaVuSansBold',
            fontSize=14,
            alignment=1,
            textColor=colors.black,
            spaceAfter=3,
            spaceBefore=3,
            leading=16,  # Reduced leading
            wordWrap='LTR'  # Changed to LTR for better single line handling
        )

        # Username style
        username_style = ParagraphStyle(
            'UsernameStyle',
            parent=styles['Normal'],
            fontName='DejaVuSans',
            fontSize=12,
            alignment=1,
            textColor=colors.black,
            spaceAfter=40,
            spaceBefore=3,
            leading=14,
            wordWrap='LTR'
        )

        elements = []

        # Process each employee
        for index, employee_id in enumerate(employee_ids):
            try:
                # Get employee
                employee = Employees.objects.select_related('user').get(id=employee_id)

                # Elements for this employee
                employee_elements = []
                employee_elements.append(Spacer(1, 40))

                # Generate and add QR code
                qr_code = generate_employee_qr(employee.id)
                if qr_code:
                    employee_elements.append(qr_code)

                employee_elements.append(Spacer(1, 10))

                # Employee full name in one line
                full_name = f"{employee.name}"
                employee_elements.append(Paragraph(full_name, name_style))

                # Employee username
                if employee.user and employee.user.username:
                    employee_elements.append(Paragraph(str(employee.user.username), username_style))

                # Keep elements together
                employee_block = KeepTogether(employee_elements)
                elements.append(employee_block)

                # Add page break except for last employee
                if index < len(employee_ids) - 1:
                    elements.append(KeepTogether([
                        Paragraph("", name_style),
                        KeepTogether([])
                    ]))

            except Employees.DoesNotExist:
                logger.warning(f"Employee with ID {employee_id} not found")
                continue

        # Build PDF
        doc.build(elements)

        if buffer:
            pdf_content = buffer.getvalue()
            buffer.close()
            return pdf_content

        return True

    except Exception as e:
        logger.error(f"Employee PDF generation failed: {e}")
        return None


def generate_employee_qrcodes(employee_ids: List[int]):
    """Helper function to generate employee QR codes"""
    return create_employee_qrcodes_pdf(employee_ids)

