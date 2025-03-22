from rest_framework import status
from rest_framework.views import APIView

from authenticate.roles import IsHr2
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.models.mdoels2 import DailyWork, OrderModels, OrderSubModels, TarificationCategories
from employer.models.models import Employees


class EmployerWorkedWorksView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [IsHr2]

    def get(self, request, pk):
        try:
            if not pk:
                return ApiResponse.error('pk required', status=status.HTTP_400_BAD_REQUEST)

            employer = Employees.objects.get(pk=pk)

            # Get all daily works for this employee with related data
            works = DailyWork.objects.filter(employee=employer)

            # Get the tarification categories for these works
            tarification_categories = works.values_list('tarification__tarification_category', flat=True)

            # Get order sub models that contain these tarification categories
            order_sub_models = OrderSubModels.objects.filter(
                tari_categories__id__in=tarification_categories
            ).distinct()

            # Get the order models for these sub models
            order_models = OrderModels.objects.filter(
                order_submmodel_order__in=order_sub_models
            ).select_related('order', 'model').distinct()

            data_list = []
            for order_model in order_models:
                # Get the sub models for this order model
                sub_models = order_model.order_submmodel_order.all()

                # Get the tarification categories for these sub models
                tari_categories = TarificationCategories.objects.filter(
                    submodel__in=sub_models
                )

                # Filter works for current order model more efficiently
                model_works = works.filter(
                    tarification__tarification_category__in=tari_categories
                )

                # Calculate total earnings for this model
                total_earnings = sum(
                    work.quantity * work.tarification.summa
                    for work in model_works
                )

                # Separate own and other tasks
                own_tasks = []
                other_tasks = []

                for work in model_works:
                    work_data = {
                        'id': work.id,
                        'tarification_name': work.tarification.name,
                        'tari_category': work.tarification.tarification_category.name,
                        'code': work.tarification.code,
                        'razryad': work.tarification.razryad.name,
                        'razryad_salary': float(work.tarification.razryad.salary),
                        'typewriter': work.tarification.typewriter.name,
                        'second': work.tarification.second,
                        'tarification_summa': work.tarification.summa,
                        'quantity': work.quantity,
                        'date': work.date,
                        'earnings': work.quantity * work.tarification.summa
                    }

                    if work.is_own_task:
                        own_tasks.append(work_data)
                    else:
                        other_tasks.append(work_data)

                # Prepare model data
                model_data = {
                    'order_id': order_model.order.id,
                    'order_name': order_model.order.name,
                    'model_name': order_model.model.name,
                    'total_earnings': total_earnings,
                    'own_tasks': own_tasks,
                    'other_tasks': other_tasks,
                    'own_tasks_count': len(own_tasks),
                    'other_tasks_count': len(other_tasks),
                    'total_tasks': len(own_tasks) + len(other_tasks)
                }

                data_list.append(model_data)

            return ApiResponse.success(data_list)

        except Employees.DoesNotExist:
            return ApiResponse.error('Employee not found', status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return ApiResponse.error(str(e), status=status.HTTP_500_INTERNAL_SERVER_ERROR)
