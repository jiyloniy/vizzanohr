import requests
from django.http import HttpResponse
from rest_framework.response import Response
from rest_framework.views import APIView

from authenticate.roles import IsHr
from authenticate.utils import PHPJWTAuthentication


class ExportEmployeesExcel(APIView):
    permission_classes = [IsHr]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        try:
            # Get the target API URL from environment variables
            target_url = f"http://176.124.208.61:2005/api/export-employees"

            # Forward the request to the target API
            response = requests.get(
                target_url,
                headers={
                    'Authorization': request.headers.get('Authorization'),
                },
                stream=True  # Important for handling large files
            )

            # Check if the request was successful
            if response.status_code == 200:
                # Create the response with the Excel file
                django_response = HttpResponse(
                    response.content,
                    content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                )
                django_response['Content-Disposition'] = 'attachment; filename="employees.xlsx"'
                return django_response
            else:
                return Response(
                    {"error": "Failed to fetch Excel file from external service"},
                    status=response.status_code
                )

        except requests.RequestException as e:
            return Response(
                {"error": f"Error occurred while fetching Excel file: {str(e)}"},
                status=500
            )
