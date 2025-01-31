from .attandance import AttendanceSerializer
from .departments import DepartmentSerializer, GroupSerializer
from .employee import  AUPEmployeeSerializer, EmlpyerSerializer, RoleSerializer, UserRoleSerializer, \
    EmployeeListSerializer2, EmployeeListSerializer, SimpleEmployeeSerializer, EmployeePartialUpdateSerializer, \
    ReserveEmpolyerSerializer, EmployeerSer

__all__ = [
    'AttendanceSerializer',
    'DepartmentSerializer',
    'GroupSerializer',
    'EmployeeListSerializer2',
    'EmployeeListSerializer',
    'SimpleEmployeeSerializer',
    'EmployeePartialUpdateSerializer',
    'AUPEmployeeSerializer','EmlpyerSerializer',
    'RoleSerializer',
    'UserRoleSerializer','ReserveEmpolyerSerializer','EmployeerSer'
]
