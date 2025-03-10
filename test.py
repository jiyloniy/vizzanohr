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


def generate_employee_qr(employee_id: str, size: int = 60) -> Drawing:
    """
    Generate QR code for employee with optimized size
    """
    try:
        qr = QrCodeWidget(str(employee_id))
        qr.barWidth = size
        qr.barHeight = size

        d = Drawing(size, size)
        d.add(qr)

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

        # Styles for badge elements
        name_style = ParagraphStyle(
            'NameStyle',
            parent=styles['Normal'],
            fontName='DejaVuSansBold',
            fontSize=16,
            alignment=1,
            textColor=colors.black,
            spaceAfter=2,
            spaceBefore=2,
            leading=18
        )

        username_style = ParagraphStyle(
            'UsernameStyle',
            parent=styles['Normal'],
            fontName='DejaVuSans',
            fontSize=12,
            alignment=1,
            textColor=colors.black,
            spaceAfter=2,
            spaceBefore=2,
            leading=14
        )

        position_style = ParagraphStyle(
            'PositionStyle',
            parent=styles['Normal'],
            fontName='DejaVuSansBold',
            fontSize=14,
            alignment=1,
            textColor=colors.white,
            spaceAfter=2,
            spaceBefore=2,
            leading=16
        )

        elements = []

        # Process each employee
        for index, employee_id in enumerate(employee_ids):
            try:
                # Get employee
                employee = Employees.objects.select_related('user').get(id=employee_id)

                # Get position color
                position = getattr(employee, 'position', 'default')
                position_color = POSITION_COLORS.get(position, POSITION_COLORS['default'])

                # Elements for this employee
                employee_elements = []

                # Add colored header rectangle
                header = Drawing(page_width, 25*mm)
                header.add(Rect(0, 0, page_width, 25*mm, fillColor=position_color, strokeColor=None))
                employee_elements.append(header)

                # Position title
                employee_elements.append(Paragraph(position.upper(), position_style))
                employee_elements.append(Spacer(1, 5*mm))

                # Employee full name
                employee_elements.append(Paragraph(employee.name, name_style))
                
                # Employee username
                if employee.user and employee.user.username:
                    employee_elements.append(Paragraph(str(employee.user.username), username_style))

                employee_elements.append(Spacer(1, 5*mm))

                # Generate and add QR code
                qr_code = generate_employee_qr(employee.id)
                if qr_code:
                    employee_elements.append(qr_code)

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

