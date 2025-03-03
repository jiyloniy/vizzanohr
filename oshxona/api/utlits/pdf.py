from io import BytesIO
from datetime import datetime

from django.conf import settings
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image

# Register DejaVu font for UTF-8 support
pdfmetrics.registerFont(TTFont("DejaVuSans", settings.FONT_PATH))
pdfmetrics.registerFont(TTFont("DejaVuSans-Bold", f"{settings.BASE_DIR}/fonts/DejaVuSans-Bold.ttf"))


class KitchenIncomePDFGenerator:
    def __init__(self):
        self.buffer = BytesIO()
        self.width, self.height = A4
        self.doc = SimpleDocTemplate(
            self.buffer,
            pagesize=A4,
            rightMargin=15 * mm,
            leftMargin=15 * mm,
            topMargin=20 * mm,
            bottomMargin=20 * mm
        )

        # Color scheme - zamonaviy yashil ranglar
        self.colors = {
            'primary': colors.HexColor('#2E7D32'),  # To'q yashil
            'secondary': colors.HexColor('#388E3C'),  # O'rta yashil
            'accent': colors.HexColor('#66BB6A'),  # Och yashil
            'light': colors.HexColor('#E8F5E9'),  # Juda och yashil
            'border': colors.HexColor('#C8E6C9'),  # Chegaralar uchun
            'success': colors.HexColor('#43A047'),  # Yashil
            'warning': colors.HexColor('#FF9800'),  # To'q sariq
            'danger': colors.HexColor('#E53935'),  # Qizil
            'text': colors.HexColor('#212121'),  # Matn rangi
            'lightText': colors.HexColor('#757575'),  # Och matn
        }

        # Ranglarni aniqlagandan so'ng stillarni o'rnatish
        self._setup_styles()

    def _setup_styles(self):
        """PDF uchun stillarni sozlash"""
        self.styles = getSampleStyleSheet()

        # Asosiy sarlavha stili
        self.section_header = ParagraphStyle(
            'SectionHeader',
            parent=self.styles['Heading1'],
            fontName='DejaVuSans-Bold',
            fontSize=16,
            leading=18,
            alignment=0,
            spaceAfter=6 * mm,
            textColor=self.colors['primary']
        )

        # Kichik sarlavha stili
        self.subsection_header = ParagraphStyle(
            'SubSectionHeader',
            parent=self.styles['Heading2'],
            fontName='DejaVuSans-Bold',
            fontSize=12,
            leading=14,
            alignment=0,
            spaceAfter=3 * mm,
            textColor=self.colors['secondary']
        )

        # Oddiy matn stili
        self.normal_style = ParagraphStyle(
            'CustomNormal',
            parent=self.styles['Normal'],
            fontName='DejaVuSans',
            fontSize=10,
            leading=12,
            textColor=self.colors['text']
        )

        # Jadval sarlavhasi stili
        self.table_header = ParagraphStyle(
            'TableHeader',
            parent=self.styles['Normal'],
            fontName='DejaVuSans-Bold',
            fontSize=10,
            leading=12,
            textColor=colors.white
        )

    def _create_header(self, income):
        """Asosiy sarlavhani yaratish"""
        # Kompaniya ma'lumotlari va hujjat raqami bilan sarlavha
        data = [[
            Paragraph(f"OSHXONA KIRIM №{income.number}", self.section_header),
        ]]

        t = Table(data, colWidths=[170 * mm])
        t.setStyle(TableStyle([
            ('ALIGN', (0, 0), (0, 0), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        return t

    def _create_info_table(self, income):
        """Asosiy ma'lumotlar jadvalini yaratish"""
        info_data = []

        # O'zbek tilida status olish
        income_status = {
            'DRAFT': 'Qoralama',
            'COMPLETED': 'Yakunlangan',
            'CANCELLED': 'Bekor qilingan'
        }.get(income.status, income.status)

        # Asosiy ma'lumotlar
        basic_info = [
            ['Filial:', income.branch.name],
            ['Status:', income_status],
            ['Sana:', income.date.strftime('%d.%m.%Y %H:%M')],
            ['Ta\'minotchi:', income.supplier.name],
            ['Hisob-faktura №:', income.invoice_number or '-'],
            ['Yaratilgan:', income.created_at.strftime('%d.%m.%Y %H:%M')],
        ]

        if income.notes:
            basic_info.append(['Izoh:', income.notes])

        # Jadval yaratish va stillash
        t = Table(basic_info, colWidths=[40 * mm, 130 * mm])
        t.setStyle(TableStyle([
            ('FONT', (0, 0), (-1, -1), 'DejaVuSans', 10),
            ('FONT', (0, 0), (0, -1), 'DejaVuSans-Bold', 10),
            ('GRID', (0, 0), (-1, -1), 0.5, self.colors['border']),
            ('BACKGROUND', (0, 0), (0, -1), self.colors['light']),
            ('BACKGROUND', (0, 0), (-1, 0), self.colors['light']),
            ('TEXTCOLOR', (0, 0), (-1, -1), self.colors['text']),
            ('PADDING', (0, 0), (-1, -1), 8),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        return t

    def _create_items_section(self, income):
        """Kirim elementlari jadvali va aloqador ma'lumotlar"""
        elements = []

        # Mahsulotlar jadvali
        headers = [
            Paragraph('№', self.table_header),
            Paragraph('Mahsulot', self.table_header),
            Paragraph('Miqdor', self.table_header),
            Paragraph('Birlik', self.table_header),
            Paragraph('Narx', self.table_header),
            Paragraph('Jami', self.table_header)
        ]

        items_data = [headers]
        total_amount = 0

        for i, item in enumerate(income.incomeitems.all(), 1):
            total_price = item.quantity * item.price
            total_amount += total_price

            # Format raqamlarni, lekin qisqaroq
            quantity_str = f"{item.quantity:,.1f}" if item.quantity % 1 else f"{int(item.quantity):,}"
            price_str = f"{item.price:,.0f}"
            total_str = f"{total_price:,.0f}"

            items_data.append([
                str(i),
                Paragraph(f"{item.product.name}", self.normal_style),
                quantity_str,
                item.product.unit,
                f"{price_str}",
                f"{total_str}"
            ])

        # Jami summani qo'shish
        items_data.append([
            "",
            Paragraph(f"<b>JAMI:</b>", self.normal_style),
            "",
            "",
            "",
            f"{total_amount:,.0f}"
        ])

        # Kengliklarni optimallashtirish
        t = Table(items_data, colWidths=[10 * mm, 65 * mm, 20 * mm, 15 * mm, 30 * mm, 30 * mm])
        t.setStyle(TableStyle([
            ('FONT', (0, 0), (-1, -1), 'DejaVuSans', 9),  # Shrift hajmini kichiklashtirish
            ('GRID', (0, 0), (-1, -2), 0.5, self.colors['border']),
            ('LINEABOVE', (0, -1), (-1, -1), 1, self.colors['primary']),
            ('LINEBELOW', (0, -1), (-1, -1), 1, self.colors['primary']),
            ('BACKGROUND', (0, 0), (-1, 0), self.colors['primary']),
            ('BACKGROUND', (-1, -1), (-1, -1), self.colors['light']),
            ('PADDING', (0, 0), (-1, -1), 4),  # Ichki padding kamaytirildi
            ('ALIGN', (0, 0), (0, -1), 'CENTER'),
            ('ALIGN', (2, 1), (5, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('FONTNAME', (0, -1), (-1, -1), 'DejaVuSans-Bold'),
        ]))
        elements.append(t)

        return elements

    def _add_footer(self):
        """Sahifa raqami va yaratilgan sana bilan oyoq qismini qo'shish"""

        def add_page_number(canvas, doc):
            page_num = canvas.getPageNumber()
            text = f"Sahifa {page_num}"
            canvas.saveState()
            canvas.setFont("DejaVuSans", 8)
            canvas.setFillColor(self.colors['lightText'])
            canvas.drawRightString(doc.width + doc.rightMargin - 5 * mm, doc.bottomMargin - 10 * mm, text)
            canvas.drawString(doc.leftMargin, doc.bottomMargin - 10 * mm,
                              f"Yaratilgan: {datetime.now().strftime('%d.%m.%Y %H:%M')}")
            canvas.restoreState()

        return add_page_number

    def generate(self, income):
        """To'liq PDF hujjatini yaratish"""
        elements = []

        # QR kod bilan sarlavhani qo'shish
        elements.append(self._create_header(income))
        elements.append(Spacer(1, 10 * mm))

        # Asosiy ma'lumotlar bo'limini qo'shish
        elements.append(Paragraph("Asosiy ma'lumotlar", self.section_header))
        elements.append(self._create_info_table(income))
        elements.append(Spacer(1, 10 * mm))

        # Mahsulotlar bo'limi
        elements.append(Paragraph("Mahsulotlar ro'yxati", self.section_header))
        elements.extend(self._create_items_section(income))

        # Imzolar bo'limi
        elements.append(Spacer(1, 20 * mm))
        signature_data = [
            ['Qabul qildi:', 'Topshirdi:'],
            ['_______________________', '_______________________'],
            ['', ''],
            [f"Sana: {income.date.strftime('%d.%m.%Y')}", f"Sana: {income.date.strftime('%d.%m.%Y')}"],
        ]
        signature_table = Table(signature_data, colWidths=[85 * mm, 85 * mm])
        signature_table.setStyle(TableStyle([
            ('FONT', (0, 0), (-1, -1), 'DejaVuSans', 10),
            ('FONT', (0, 0), (0, 0), 'DejaVuSans-Bold', 10),
            ('FONT', (1, 0), (1, 0), 'DejaVuSans-Bold', 10),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 1), (-1, 1), 20),
        ]))
        elements.append(signature_table)

        # PDF yaratish
        self.doc.build(elements)
        pdf = self.buffer.getvalue()
        self.buffer.close()
        return pdf


def generate_kitchen_income_pdf(income):
    """
    Kirim uchun PDF chiqarish

    Parametrlar:
        income: Income modeli obyekti

    Qaytaradi:
        BytesIO: PDF fayli
    """
    generator = KitchenIncomePDFGenerator()
    return generator.generate(income)