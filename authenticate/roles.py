from rest_framework.permissions import BasePermission


class IsHr(BasePermission):

    def has_permission(self, request, view):
        # Check if user has appropriate role
        # if not request.user or not request.user.is_authenticated:
        #     return request.method == 'POST'

        if not request.user or not request.user.role:
            return False

        # Define allowed roles for different actions
        allowed_roles = {
            'GET': ['hr'],
            'POST': ['hr'],
            'PUT': ['hr'],
            'PATCH': ['hr']
        }
        # print(request.user.role.name.lower(),'111111111111111111111111111111111111111111')

        # Check if user's role is in allowed roles for the current HTTP method
        return request.user.role.name.lower() in allowed_roles.get(request.method, [])


class IshHrGroup(IsHr):
    def has_permission(self, request, view):
        allowed_roles = {
            'GET': ['hr'],
        }
        # print(request.user.role.name.lower())
        return request.user.role.name.lower() in allowed_roles.get(request.method, [])


class IsHrOrAnonim(IsHr):

    def has_permission(self, request, view):
        # Check if user has appropriate role
        if not request.user or not request.user.is_authenticated:
            return request.method == 'POST'
