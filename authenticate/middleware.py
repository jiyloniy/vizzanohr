import requests
from django.http import JsonResponse
from user.models import User
import requests
from django.http import JsonResponse
from django.conf import settings
import traceback
from datetime import datetime
import requests
from datetime import datetime

import requests
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from user.models import User


def send_telegram_error(error_message, additional_info=""):
    """
    Telegram botga xato haqida xabar yuborish
    """
    bot_token = "6979196192:AAFWlb90gYFhmyfaCVjgdERVb0dIvjpF4UE"
    chat_id = "1702651852"  # Guruh yoki shaxsiy chat ID

    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    message = f"""
🔴 Error in PHPJWTAuthMiddleware
⏰ Time: {current_time}
❌ Error: {error_message}
📝 Details: {additional_info}
"""

    try:
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        data = {"chat_id": chat_id, "text": message, "parse_mode": "HTML"}
        requests.post(url, data=data)
    except Exception as e:
        print(f"Error sending telegram message: {str(e)}")


class PHPJWTAuthMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Skip authentication for certain paths if needed
        if request.path.startswith('/admin/') or request.path.startswith('/login/') or request.path.startswith(
                '/api/login/') or request.path.startswith('/swagger/') or request.path.startswith(
                '/media/') or request.path.startswith('/api/lids/') or request.path.startswith('/lids/'):
            return self.get_response(request)

        # Get token from Authorization header
        auth_header = request.META.get('HTTP_AUTHORIZATION', '')
        if not auth_header.startswith('Bearer '):
            return JsonResponse({'error': 'No token provided'}, status=401)

        token = auth_header.split(' ')[1]

        try:
            url = "http://176.124.208.61:2005/api/validate"
            headers = {
                "Authorization": f"Bearer {token}"
            }
            response = requests.get(url, headers=headers)

            print('PHPJWTAuthMiddleware', response.status_code)
            # print('PHPJWTAuthMiddleware,JSON',response.json())
            if response.status_code != 200 and response.json().get('message', {}) == 'None':
                return JsonResponse({'error': 'Invalid token'}, status=401)

            # Extract user information from token validation response

            user_data = response.json().get('message', {})

            if user_data is None:
                return JsonResponse({'error': 'Invalid token'}, status=401)

            user = User.objects.get(
                username=user_data.get('username', '')  # To‘g‘ri yozuv
            )
            branch_id = user.employee.branch_id

            # Attach user to request for view access
            request.user = user
            request.branch_id = branch_id
            request.token = token

        except requests.RequestException as e:
            error_detail = f"URL: {url}\nStatus: {getattr(e.response, 'status_code', 'N/A')}"
            send_telegram_error("Authentication service unavailable", error_detail)
            return JsonResponse(
                {"error": "Authentication service unavailable"}, status=503
            )
        except Exception as e:
            error_detail = f"Request Path: {request.path}\nStack Trace: {traceback.format_exc()}"
            send_telegram_error(str(e), error_detail)
            return JsonResponse({"error": str(e)}, status=401)

        return self.get_response(request)

#
# as
#
# import time
# from django.http import JsonResponse
# from django.core.cache import cache
# from rest_framework import status
#
#
# class PHPJWTAuthMiddleware:
#     def __init__(self, get_response):
#         self.get_response = get_response
#
#     def __call__(self, request):
#         # Public routelar uchun bypass
#         public_routes = [
#             '/login/',
#             '/register/',
#             '/swagger/',
#             '/admin/'
#         ]
#
#         if any(route in request.path for route in public_routes):
#             return self.get_response(request)
#
#         # Rate Limiting
#         client_ip = self.get_client_ip(request)
#         rate_limit_key = f'rate_limit_{client_ip}'
#         current_time = time.time()
#
#         # 1 minutda 50 ta requestni cheklash
#         request_times = cache.get(rate_limit_key, [])
#         request_times = [t for t in request_times if current_time - t < 60]
#
#         if len(request_times) >= 50:
#             return JsonResponse({
#                 'error': 'Too many requests. Please try again later.'
#             }, status=status.HTTP_429_TOO_MANY_REQUESTS)
#
#         request_times.append(current_time)
#         cache.set(rate_limit_key, request_times, 61)
#
#         # Token validatsiyasi
#         auth_header = request.META.get('HTTP_AUTHORIZATION', '')
#         if not auth_header.startswith('Bearer '):
#             return JsonResponse({
#                 'error': 'Authentication token required'
#             }, status=status.HTTP_401_UNAUTHORIZED)
#
#         token = auth_header.split(' ')[1]
#
#         try:
#             # PHP Backend bilan token tekshiruvi
#             url = "http://192.116.0.107/api/validate"
#             headers = {"Authorization": f"Bearer {token}"}
#
#             response = requests.get(url, headers=headers, timeout=5)
#
#             if response.status_code != 200 or response.json().get('message', {}) is None:
#                 return JsonResponse({
#                     'error': 'Invalid or expired token'
#                 }, status=status.HTTP_401_UNAUTHORIZED)
#
#
#
#             return self.get_response(request)
#
#         except requests.RequestException:
#             return JsonResponse({
#                 'error': 'Authentication service unavailable'
#             }, status=status.HTTP_503_SERVICE_UNAVAILABLE)
#
#     def get_client_ip(self, request):
#         x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
#         if x_forwarded_for:
#             ip = x_forwarded_for.split(',')[0]
#         else:
#             ip = request.META.get('REMOTE_ADDR')
#         return ip
#
#     def check_route_permissions(self, path, user_roles):
#         # Rollar va route lar bo'yicha permission tekshiruvi
#         route_permissions = {
#             '/api/role/': ['admin', 'manager'],
#             '/api/employer/': ['admin', 'hr', 'manager'],
#             # Boshqa routelar uchun permissionlar
#         }
#
#         for route, allowed_roles in route_permissions.items():
#             if route in path:
#                 return any(role in user_roles for role in allowed_roles)
#
#         # Agar route aniq belgilanmagan bo'lsa, default ruxsat
#         return True
