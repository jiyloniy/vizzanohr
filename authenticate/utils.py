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



class PHPJWTAuthentication(BaseAuthentication):
    """
    Custom authentication class for validating JWT tokens from PHP backend
    """

    def authenticate(self, request):

        auth_header = request.META.get('HTTP_AUTHORIZATION', '')
        if not auth_header.startswith('Bearer '):
            return None

        token = auth_header.split(' ')[1]

        try:
            # Validate token with PHP backend
            url = "http://176.124.208.61:2005/api/validate"
            headers = {
                "Authorization": f"Bearer {token}"
            }
            response = requests.get(url, headers=headers)
            # print('xatolik mi yoki birnima', response.json().get('message', {}))
            print('PHPJWTAuthentication ->', response.status_code)

            if response.status_code != 200 and response.json().get('message', {}) == 'None':
                return AuthenticationFailed({'error': 'Invalid token'})

            # Extract user information from token validation response
            user_data = response.json().get('message', {})

            # Find or create user based on PHP backend data

            user = User.objects.get(
                username=user_data.get('username', '')  # To‘g‘ri yozuv
            )

            return user, token

        except requests.RequestException:
            raise AuthenticationFailed('Authentication service unavailable')
        except Exception as e:
            raise AuthenticationFailed(str(e))

#
# import requests
# from rest_framework.authentication import BaseAuthentication
# from rest_framework.exceptions import AuthenticationFailed
# from django.core.cache import cache
# from user.models import User
#
#
# class PHPJWTAuthentication(BaseAuthentication):
#     def authenticate(self, request):
#         # Token olish
#         auth_header = request.META.get('HTTP_AUTHORIZATION', '')
#         if not auth_header.startswith('Bearer '):
#             return None
#
#         token = auth_header.split(' ')[1]
#
#         # Cache key yaratish
#         cache_key = f'token_validation_{token}'
#
#         # Cached tokenni tekshirish
#         cached_user_data = cache.get(cache_key)
#         if cached_user_data:
#             try:
#                 user = User.objects.get(username=cached_user_data['username'])
#                 return user, token
#             except User.DoesNotExist:
#                 pass
#
#         try:
#             # Token validatsiyasi
#             url = "http://192.116.0.107/api/validate"
#
#             headers = {"Authorization": f"Bearer {token}"}
#
#             response = requests.get(url, headers=headers, timeout=5)
#
#             # Successful validation
#             if response.status_code == 200:
#                 user_data = response.json().get('message', {})
#
#                 # User topish yoki yaratish
#                 user = User.objects.get(
#                     username=user_data.get('username')
#
#                 )
#
#                 # Token ma'lumotlarini 1 soatga cashga saqlash
#                 cache.set(cache_key, user_data, 3600)
#
#                 return user, token
#
#             # Token yaroqsiz
#             raise AuthenticationFailed('Invalid token')
#
#         except requests.RequestException:
#             # Backend bilan bog'lanishda muammo
#             raise AuthenticationFailed('Authentication service unavailable')
#         except Exception as e:
#             # Boshqa xatoliklar
#             raise AuthenticationFailed(str(e))
