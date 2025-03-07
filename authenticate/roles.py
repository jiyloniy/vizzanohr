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
            'GET': ['hr', 'superhr'],
            'POST': ['hr', 'superhr'],
            'PUT': ['hr', 'superhr'],
            'PATCH': ['hr', 'superhr', 'ceo'],
        }

        # Check if user's role is in allowed roles for the current HTTP method
        return request.user.role.name.lower() in allowed_roles.get(request.method, [])


class IsHr2(BasePermission):

    def has_permission(self, request, view):
        # Check if user has appropriate role
        # if not request.user or not request.user.is_authenticated:
        #     return request.method == 'POST'

        if not request.user or not request.user.role:
            return False

        # Define allowed roles for different actions
        allowed_roles = {
            'GET': ['superhr'],
            'POST': ['superhr'],
            'PUT': ['superhr'],
            'PATCH': ['superhr', 'ceo'],
        }

        # Check if user's role is in allowed roles for the current HTTP method
        return request.user.role.name.lower() in allowed_roles.get(request.method, [])


class IshHrGroup(IsHr):
    def has_permission(self, request, view):
        allowed_roles = {
            'GET': ['hr'],
        }
        # print(request.user.role.name.lower())
        return request.user.role.name.lower() in allowed_roles.get(request.method, [])


class IsHrOrAnonim(BasePermission):

    def has_permission(self, request, view):
        return True


class TransportRole(BasePermission):

    def has_permission(self, request, view):
        # Check if user has appropriate role
        # if not request.user or not request.user.is_authenticated:
        #     return request.method == 'POST'

        if not request.user or not request.user.role:
            return False

        # Define allowed roles for different actions
        allowed_roles = {
            'GET': ['hr', 'superhr', 'simple', 'supplier'],
            'POST': ['hr', 'superhr', 'simple', 'supplier'],
            'PUT': ['hr', 'superhr', 'simple', 'supplier'],
            'PATCH': ['hr', 'superhr', 'simple', 'supplier'],
        }

        # Check if user's role is in allowed roles for the current HTTP method
        return request.user.role.name.lower() in allowed_roles.get(request.method, [])


class TransportRole2(BasePermission):

    def has_permission(self, request, view):
        # Check if user has appropriate role
        # if not request.user or not request.user.is_authenticated:
        #     return request.method == 'POST'

        if not request.user or not request.user.role:
            return False

        # Define allowed roles for different actions
        allowed_roles = {
            'GET': ['hr', 'superhr', 'simple', 'supplier', 'accountant_simple'],
            'POST': ['hr', 'superhr', 'simple', 'supplier', 'accountant_simple'],
            'PUT': ['hr', 'superhr', 'simple', 'supplier', 'accountant_simple'],
            'PATCH': ['hr', 'superhr', 'simple', 'supplier', 'accountant_simple'],
        }

        # Check if user's role is in allowed roles for the current HTTP method
        return request.user.role.name.lower() in allowed_roles.get(request.method, [])


class KitchenRole(BasePermission):

    def has_permission(self, request, view):
        # Check if user has appropriate role
        # if not request.user or not request.user.is_authenticated:
        #     return request.method == 'POST'

        if not request.user or not request.user.role:
            return False

        # Define allowed roles for different actions
        allowed_roles = {
            'GET': ['cooker', 'supplier'],
            'POST': ['cooker', 'supplier'],
            'PUT': ['cooker', 'supplier'],
            'PATCH': ['cooker', 'supplier'],
            'DELETE': ['cooker', 'supplier'],
        }

        # Check if user's role is in allowed roles for the current HTTP method
        return request.user.role.name.lower() in allowed_roles.get(request.method, [])


class Xujalik(BasePermission):

    def has_permission(self, request, view):
        # Check if user has appropriate role
        # if not request.user or not request.user.is_authenticated:
        #     return request.method == 'POST'

        if not request.user or not request.user.role:
            return False

        # Define allowed roles for different actions
        allowed_roles = {
            'GET': ['supplier', 'inspector', 'accountant_simple'],
            'POST': ['supplier', 'inspector', 'accountant_simple'],
            'PUT': ['supplier', 'inspector', 'accountant_simple'],
            'PATCH': ['supplier', 'inspector', 'accountant_simple'],
        }

        # Check if user's role is in allowed roles for the current HTTP method
        return request.user.role.name.lower() in allowed_roles.get(request.method, [])
