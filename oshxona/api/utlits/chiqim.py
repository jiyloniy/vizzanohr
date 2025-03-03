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
from reportlab.platypus import (
    SimpleDocTemplate, Table, TableStyle,
    Paragraph, Spacer, Image
)

# Шрифтларни рeгистрация қилиш
pdfmetrics.registerFont(TTFont("DejaVuSans", settings.FONT_PATH))
pdfmetrics.registerFont(TTFont("DejaVuSans-Bold", f"{settings.BASE_DIR}/fonts/DejaVuSans-Bold.ttf"))


class OutcomePDFGenerator:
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

        # Rang схемаси - замонавий яшил рангдаги оттенки
        self.colors = {
            'primary': colors.HexColor('#2E7D32'),  # Тумроқ яшил
            'secondary': colors.HexColor('#388E3C'),  # Ўрта яшил
            'accent': colors.HexColor('#66BB6A'),  # Очиқ яшил
            'light': colors.HexColor('#E8F5E9'),  # Жуда очиқ яшил
            'border': colors.HexColor('#C8E6C9'),  # Чегаралар учун
            'success': colors.HexColor('#43A047'),  # Яшил
            'warning': colors.HexColor('#FF9800'),  # Тумроқ сариқ
            'danger': colors.HexColor('#E53935'),  # Қизил
            'text': colors.HexColor('#212121'),  # Матн ранги
            'lightText': colors.HexColor('#757575'),  # Очиқ матн
        }

        # Рангларни аниқлагандан сўнг стильларни ўрнатиш
        self._setup_styles()

    def _setup_styles(self):
        """PDF учун стильларни созлаш"""
        self.styles = getSampleStyleSheet()

        # Асосий сарлавҳа стили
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

        # Кичик сарлавҳа стили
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

        # Оддий матн стили
        self.normal_style = ParagraphStyle(
            'CustomNormal',
            parent=self.styles['Normal'],
            fontName='DejaVuSans',
            fontSize=10,
            leading=12,
            textColor=self.colors['text']
        )

        # Жадвал сарлавҳаси стили
        self.table_header = ParagraphStyle(
            'TableHeader',
            parent=self.styles['Normal'],
            fontName='DejaVuSans-Bold',
            fontSize=10,
            leading=12,
            textColor=colors.white
        )

    def _create_header(self, outcome):
        """Асосий сарлавҳани яратиш"""
        # Компания маълумотлари ва ҳужжат рақами билан сарлавҳа
        data = [[
            Paragraph(f"ОШХОНА ЧИҚИМ №{outcome.id}", self.section_header),
        ]]

        t = Table(data, colWidths=[170 * mm])
        t.setStyle(TableStyle([
            ('ALIGN', (0, 0), (0, 0), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        return t

    def _create_info_table(self, outcome):
        """Асосий маълумотлар жадвалини яратиш"""
        # Статусни ўзбек тилида олиш
        outcome_status = {
            'DRAFT': 'Қоралама',
            'COMPLETED': 'Якунланган',
            'CANCELLED': 'Бекор қилинган'
        }.get(outcome.status, outcome.status)

        # Асосий маълумотлар
        basic_info = [
            ['Филиал:', outcome.branch.name],
            ['Статус:', outcome_status],
            ['Сана:', outcome.date.strftime('%d.%m.%Y %H:%M')],
            ['Яратган ходим:', outcome.created_by.name],
            ['Ҳужжат санаси:', outcome.created_at.strftime('%d.%m.%Y %H:%M')],
        ]

        if outcome.description:
            basic_info.append(['Тавсиф:', outcome.description])

        # Жадвал яратиш ва стиллаш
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

    def _create_items_section(self, outcome):
        """Чиқим элементлари жадвали"""
        elements = []

        # Махсулотлар жадвали
        headers = [
            Paragraph('№', self.table_header),
            Paragraph('Махсулот', self.table_header),
            Paragraph('Миқдор', self.table_header),
            Paragraph('Бирлик', self.table_header),
            Paragraph('Нарх', self.table_header),
            Paragraph('Жами', self.table_header)
        ]

        items_data = [headers]
        total_amount = 0
        total_quantity = 0

        # Гуруҳлар учун маълумотлар
        product_groups = {}
        taom_groups = {}

        for i, item in enumerate(outcome.items.select_related('product').all(), 1):
            price = item.get_last_price()
            total_price = item.quantity * price
            total_amount += total_price
            total_quantity += item.quantity

            # Гуруҳлаш учун қўшиш
            if item.product.name not in product_groups:
                product_groups[item.product.name] = {
                    'total_quantity': 0,
                    'total_cost': 0
                }

            product_groups[item.product.name]['total_quantity'] += item.quantity
            product_groups[item.product.name]['total_cost'] += total_price

            # Таом гуруҳлаш
            if item.notes:
                if item.notes not in taom_groups:
                    taom_groups[item.notes] = {
                        'products': [],
                        'total_quantity': 0
                    }
                taom_groups[item.notes]['products'].append(item.product.name)
                taom_groups[item.notes]['total_quantity'] += item.quantity

            # Format рақамларни
            quantity_str = f"{item.quantity:,.1f}" if item.quantity % 1 else f"{int(item.quantity):,}"
            price_str = f"{price:,.0f}"
            total_str = f"{total_price:,.0f}"

            items_data.append([
                str(i),
                Paragraph(f"{item.product.name}", self.normal_style),
                quantity_str,
                item.product.unit,
                f"{price_str}",
                f"{total_str}"
            ])

        # Жами суммани қўшиш
        items_data.append([
            "",
            Paragraph("<b>ЖАМИ:</b>", self.normal_style),
            f"{total_quantity:,.1f}",
            "",
            "",
            f"{total_amount:,.0f}"
        ])

        # Кенгликларни оптималлаштириш
        t = Table(items_data, colWidths=[10 * mm, 65 * mm, 20 * mm, 15 * mm, 30 * mm, 30 * mm])
        t.setStyle(TableStyle([
            ('FONT', (0, 0), (-1, -1), 'DejaVuSans', 9),
            ('GRID', (0, 0), (-1, -2), 0.5, self.colors['border']),
            ('LINEABOVE', (0, -1), (-1, -1), 1, self.colors['primary']),
            ('LINEBELOW', (0, -1), (-1, -1), 1, self.colors['primary']),
            ('BACKGROUND', (0, 0), (-1, 0), self.colors['primary']),
            ('BACKGROUND', (-1, -1), (-1, -1), self.colors['light']),
            ('PADDING', (0, 0), (-1, -1), 4),
            ('ALIGN', (0, 0), (0, -1), 'CENTER'),
            ('ALIGN', (2, 1), (5, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('FONTNAME', (0, -1), (-1, -1), 'DejaVuSans-Bold'),
        ]))
        elements.append(t)

        # Махсулот гуруҳлари
        if len(product_groups) > 1:
            elements.append(Spacer(1, 10 * mm))
            elements.append(Paragraph("Махсулот гуруҳлари", self.section_header))

            group_headers = [
                Paragraph('Махсулот', self.table_header),
                Paragraph('Умумий миқдор', self.table_header),
                Paragraph('Умумий қиймат', self.table_header)
            ]

            group_data = [group_headers]
            for name, details in product_groups.items():
                group_data.append([
                    Paragraph(name, self.normal_style),
                    f"{details['total_quantity']:,.1f}",
                    f"{details['total_cost']:,.0f}"
                ])

            group_table = Table(group_data, colWidths=[100 * mm, 35 * mm, 35 * mm])
            group_table.setStyle(TableStyle([
                ('FONT', (0, 0), (-1, -1), 'DejaVuSans', 9),
                ('GRID', (0, 0), (-1, -1), 0.5, self.colors['border']),
                ('BACKGROUND', (0, 0), (-1, 0), self.colors['primary']),
                ('ALIGN', (1, 1), (-1, -1), 'RIGHT'),
                ('PADDING', (0, 0), (-1, -1), 4),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ]))
            elements.append(group_table)

        # Таомлар ва чиқимлар
        if taom_groups:
            elements.append(Spacer(1, 10 * mm))
            elements.append(Paragraph("Таомлар ва чиқимлар", self.section_header))

            meal_headers = [
                Paragraph('Таом/Мақсад', self.table_header),
                Paragraph('Махсулотлар', self.table_header),
                Paragraph('Миқдор', self.table_header)
            ]

            meal_data = [meal_headers]
            for meal_name, details in taom_groups.items():
                meal_data.append([
                    Paragraph(meal_name, self.normal_style),
                    ", ".join(details['products']),
                    f"{details['total_quantity']:,.1f}"
                ])

            meal_table = Table(meal_data, colWidths=[70 * mm, 60 * mm, 40 * mm])
            meal_table.setStyle(TableStyle([
                ('FONT', (0, 0), (-1, -1), 'DejaVuSans', 9),
                ('GRID', (0, 0), (-1, -1), 0.5, self.colors['border']),
                ('BACKGROUND', (0, 0), (-1, 0), self.colors['primary']),
                ('PADDING', (0, 0), (-1, -1), 4),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ]))
            elements.append(meal_table)

        return elements

    def _add_footer(self):
        """Саҳифа рақами ва яратилган сана билан оёқ қисмини қўшиш"""

        def add_page_number(canvas, doc):
            page_num = canvas.getPageNumber()
            text = f"Саҳифа {page_num}"
            canvas.saveState()
            canvas.setFont("DejaVuSans", 8)
            canvas.setFillColor(self.colors['lightText'])
            canvas.drawRightString(doc.width + doc.rightMargin - 5 * mm, doc.bottomMargin - 10 * mm, text)
            canvas.drawString(doc.leftMargin, doc.bottomMargin - 10 * mm, f"Яратилган: {datetime.now().strftime('%d.%m.%Y %H:%M')}")
            canvas.restoreState()

        return add_page_number

    def generate(self, outcome):
        """Тўлиқ PDF ҳужжатини яратиш"""
        elements = []

        # Сарлавҳа
        elements.append(self._create_header(outcome))
        elements.append(Spacer(1, 10 * mm))

        # Асосий маълумотлар бўлими
        elements.append(Paragraph("Асосий маълумотлар", self.section_header))
        elements.append(self._create_info_table(outcome))
        elements.append(Spacer(1, 10 * mm))

        # Махсулотлар бўлими
        elements.append(Paragraph("Махсулотлар рўйхати", self.section_header))
        elements.extend(self._create_items_section(outcome))

        # Имзолар бўлими
        elements.append(Spacer(1, 20 * mm))
        signature_data = [
            ['Қабул қилди:', 'Топширди:'],
            ['_______________________', '_______________________'],
            ['', ''],
            [f"Сана: {outcome.date.strftime('%d.%m.%Y')}", f"Сана: {outcome.date.strftime('%d.%m.%Y')}"],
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

        # PDF яратиш
        self.doc.build(elements, onFirstPage=self._add_footer(), onLaterPages=self._add_footer())

        pdf = self.buffer.getvalue()
        self.buffer.close()
        return pdf

def generate_outcome_pdf(outcome):
    """
    Чиқим учун PDF ҳужжатини яратиш

    Параметрлар:
        outcome: Outcome модели объекти

    Қайтаради:
        BytesIO: PDF файли
    """
    generator = OutcomePDFGenerator()
    return generator.generate(outcome)

def generate_multiple_outcomes_pdf(outcomes):
    """
    Бир нечта чиқимлар учун PDF яратиш

    Параметрлар:
        outcomes: Outcome модели объектлар тўплами

    Қайтаради:
        BytesIO: PDF файли
    """
    generator = OutcomePDFGenerator()

    # Агар бир нечта чиқимлар бўлса, generate_multiple методини ишлатамиз
    # Агар бўлмаса, биринчи чиқимни генерация қиламиз
    if len(outcomes) > 1:
        # TODO: Бир нечта чиқимлар учун PDF яратиш методини қўшиш
        return generator.generate(outcomes[0])
    elif len(outcomes) == 1:
        return generator.generate(outcomes[0])
    else:
        raise ValueError("Чиқимлар рўйхати бўш")