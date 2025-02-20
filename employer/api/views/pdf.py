from django.http import HttpResponse

from employer.api.utilits.pdf import  create_employee_qrcodes_pdf
from employer.api.views.views import BaseEmployeeView


class PdfForEmployees(BaseEmployeeView):
    def post(self, request):
        """Generate QR codes PDF for employees"""
        try:
            data = request.data
            employee_ids = data.get('employee_ids', [])

            if not employee_ids:
                return HttpResponse("Employee IDs not provided", status=400)

            pdf = create_employee_qrcodes_pdf(employee_ids)
            if not pdf:
                return HttpResponse("Failed to generate PDF", status=500)

            filename = "employee_qrcodes.pdf"
            response = HttpResponse(pdf, content_type='application/pdf',status=201)
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response

        except Exception as e:
            return HttpResponse(f"Error occurred: {str(e)}", status=500)
