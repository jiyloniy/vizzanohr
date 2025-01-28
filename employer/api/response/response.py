# taminot/utils/response.py
from rest_framework.response import Response


class ApiResponse:
    @staticmethod
    def success(data=None, message="Success", status=200):
        return Response({
            'success': True,
            'message': message,
            'data': data
        }, status=status)

    @staticmethod
    def error(message, status=400):
        print('EROR', message)

        return Response({
            'success': False,
            'message': str(message),
            'data': None
        }, status=status)
