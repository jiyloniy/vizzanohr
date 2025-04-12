import requests
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView


#
#
#
# def hash_password(password: str) -> str:
#     salt: bytes = bcrypt.gensalt(rounds=12)
#     hashed: bytes = bcrypt.hashpw(password.encode('utf-8'), salt)
#     return hashed.decode('utf-8')
#
#
# def check_user(username: str, password: str):
#     try:
#         print(username, password)
#         password = hash_password(password)
#         # Get user by username and check password
#         user = User.objects.get(username=username)
#         print(user)
#
#         # Check if the user is a warehouse manager
#         try:
#             check_warehouse = WarehouseManager.objects.get(user=user, is_active=True)
#             return {
#                 'branch_name': check_warehouse.branch.name,
#                 'name': user.employees.name,
#             }
#         except WarehouseManager.DoesNotExist:
#             print(
#                 'warehouse manager not found')
#             return None
#     except User.DoesNotExist:
#         print('user not found')
#         return None

#
# check_user('omborchi', 'omborchi')


def get_jwt(username, password):
    try:
        data = {
            "username": username,
            "password": password
        }
        response = requests.post("http://192.168.66.12:8000/api/login", data=data)

        if response.status_code == 200:
            return {
                'data': response.json(),
                'status': 200
            }
        else:
            return {
                'data': response.json(),
                'status': response.status_code
            }
    except requests.RequestException as e:
        return {
            'data': str(e),
            'status': 500
        }


class LoginView(APIView):
    def post(self, request):
        username = request.data.get('username', '')
        password = request.data.get('password', '')

        if not username or not password:
            return Response(
                {'data': 'username yoki password kiritilmagan'},
                status=status.HTTP_400_BAD_REQUEST
            )

        data = {
            "username": username,
            "password": password
        }
        response = requests.post("https://api.vizzano-apparel.uz/api/login/", data=data)
        return Response({
            'message': response.json(),
            'status': response.status_code
        },
            status=response.status_code)

