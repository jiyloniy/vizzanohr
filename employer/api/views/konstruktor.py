from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.models.mdoels2 import OrderPrintingTimes


class BaseApiview(APIView):
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]


class KostruktorView(BaseApiview):
    def get(self, request):
        try:
            tasks = OrderPrintingTimes.objects.filter(order__branch_id=request.branch_id).all()
            date_list = []
            for task in tasks:
                data = {
                    'order_id': task.order_id,
                    'order_name': task.order.name if task.order else None,
                    'quantity': task.order.quantity if task.order else None,
                    'planned_time': task.planned_time if task.planned_time else None,
                    'actual_time': task.actual_time if task.actual_time else None,
                    'status': task.status if task.status else None,
                    'comment': task.comment if task.comment else None,
                    'user': task.user.employee.name if task.user.employee else None,
                    'created_at': task.created_at,
                    'updated_at': task.updated_at,
                }
                date_list.append(data)
            return ApiResponse.success(data=date_list)
        except Exception as e:
            return ApiResponse.error(e)


class KostruktorTrendView(BaseApiview):
    def get(self, request):
        try:
            tasks = OrderPrintingTimes.objects.filter(order__branch_id=request.branch_id).all()
            
            # Initialize statistics containers
            total_tasks = tasks.count()
            completed_tasks = 0
            total_time_diff = 0
            status_distribution = {}
            user_performance = {}
            
            for task in tasks:
                # Status distribution
                status = task.status if task.status else 'unknown'
                status_distribution[status] = status_distribution.get(status, 0) + 1
                
                # Time efficiency analysis
                if task.planned_time and task.actual_time:
                    time_diff = (task.actual_time - task.planned_time).total_seconds() / 3600  # Convert to hours
                    total_time_diff += time_diff
                    completed_tasks += 1

                    # Worker performance tracking
                    if task.user_id not in user_performance:
                        user_performance[task.user_id] = {
                            'name': task.user.employee.name if task.user else 'Unknown',
                            'total_tasks': 0,
                            'completed_tasks': 0,
                            'total_time_diff': 0,
                            'avg_completion_time': 0
                        }
                    
                    user_perf = user_performance[task.user_id]
                    user_perf['total_tasks'] += 1
                    user_perf['completed_tasks'] += 1
                    user_perf['total_time_diff'] += time_diff
                    user_perf['avg_completion_time'] = user_perf['total_time_diff'] / user_perf['completed_tasks']
            
            # Calculate overall statistics
            avg_completion_time = total_time_diff / completed_tasks if completed_tasks > 0 else 0
            completion_rate = (completed_tasks / total_tasks * 100) if total_tasks > 0 else 0
            
            # Prepare response data
            trend_data = {
                'overall_statistics': {
                    'total_tasks': total_tasks,
                    'completed_tasks': completed_tasks,
                    'completion_rate': round(completion_rate, 2),
                    'avg_completion_time': round(avg_completion_time, 2),
                },
                'status_distribution': status_distribution,
                'worker_performance': list(user_performance.values())
            }
            
            return ApiResponse.success(data=trend_data)
        except Exception as e:
            return ApiResponse.error(str(e))