# taminot/utils/response.py
from datetime import datetime

import requests
from rest_framework.response import Response

from authenticate.middleware import send_telegram_error2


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
        print(data)
        requests.post(url, data=data)
    except Exception as e:
        print(f"Error sending telegram message: {str(e)}")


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
        send_telegram_error2(error_message=str(message))

        print('EROR', message)

        return Response({
            'success': False,
            'message': str(message),
            'data': None
        }, status=status)
    