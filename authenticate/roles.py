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
            'GET': ['hr', 'superhr', 'ceo'],
            'POST': ['hr', 'superhr', 'ceo'],
            'PUT': ['hr', 'superhr', 'ceo'],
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
            'GET': ['superhr', 'ceo'],
            'POST': ['superhr', 'ceo'],
            'PUT': ['superhr', 'ceo'],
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
            'GET': ['hr', 'superhr', 'simple', 'supplier', 'ceo', 'accountantsimple'],
            'POST': ['hr', 'superhr', 'simple', 'supplier', 'ceo', 'accountantsimple'],
            'PUT': ['hr', 'superhr', 'simple', 'supplier', 'ceo', 'accountantsimple'],
            'PATCH': ['hr', 'superhr', 'simple', 'supplier', 'ceo', 'accountantsimple'],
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
            'GET': ['hr', 'superhr', 'simple', 'supplier', 'accountantsimple', 'ceo'],
                'POST': ['hr', 'superhr', 'simple', 'supplier', 'accountantsimple', 'ceo'],
            'PUT': ['hr', 'superhr', 'simple', 'supplier', 'accountantsimple', 'ceo'],
            'PATCH': ['hr', 'superhr', 'simple', 'supplier', 'accountantsimple', 'ceo'],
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
            'GET': ['cooker', 'supplier', 'ceo'],
            'POST': ['cooker', 'supplier', 'ceo'],
            'PUT': ['cooker', 'supplier', 'ceo'],
            'PATCH': ['cooker', 'supplier', 'ceo'],
            'DELETE': ['cooker', 'supplier', 'ceo'],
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
            'GET': ['supplier', 'inspector', 'accountantsimple', 'ceo'],
            'POST': ['supplier', 'inspector', 'accountantsimple', 'ceo'],
            'PUT': ['supplier', 'inspector', 'accountantsimple', 'ceo'],
            'PATCH': ['supplier', 'inspector', 'accountantsimple', 'ceo'],
            'DELETE': ['supplier', 'inspector', 'accountantsimple', 'ceo'],
        }

        # Check if user's role is in allowed roles for the current HTTP method
        return request.user.role.name.lower() in allowed_roles.get(request.method, [])


class OnlyCeo(BasePermission):

    def has_permission(self, request, view):
        # Check if user has appropriate role
        # if not request.user or not request.user.is_authenticated:
        #     return request.method == 'POST'

        if not request.user or not request.user.role:
            return False

        # Define allowed roles for different actions
        allowed_roles = {
            'GET': ['ceo'],
            'POST': ['ceo'],
            'PUT': ['ceo'],
            'PATCH': ['ceo'],
            'DELETE': ['ceo'],
        }

        # Check if user's role is in allowed roles for the current HTTP method
        return request.user.role.name.lower() in allowed_roles.get(request.method, [])


class Xujalik2(BasePermission):

    def has_permission(self, request, view):
        # Check if user has appropriate role
        # if not request.user or not request.user.is_authenticated:
        #     return request.method == 'POST'

        if not request.user or not request.user.role:
            return False

        # Define allowed roles for different actions
        allowed_roles = {
            'GET': ['supplier',  'accountantsimple', 'ceo'],
            'POST': ['supplier', 'accountantsimple', 'ceo'],
            'PUT': ['supplier',  'accountantsimple', 'ceo'],
            'PATCH': ['supplier', 'accountantsimple', 'ceo'],
            'DELETE': ['supplier','accountantsimple', 'ceo'],
        }

        # Check if user's role is in allowed roles for the current HTTP method
        return request.user.role.name.lower() in allowed_roles.get(request.method, [])
