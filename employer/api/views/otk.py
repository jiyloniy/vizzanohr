import os
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.db import models
from django.db.models import Count
from django.db.models.functions import TruncDate, TruncWeek, TruncMonth
from rest_framework import status

from employer.api.response import ApiResponse
from employer.api.views.package import BaseApiview
from employer.models.mdoels2 import Orders, OtkOrderGroup, QualityCheck, QualityChecksDescriptions, \
    OrderSubModels


class OtkView(BaseApiview):
    def get(self, request, pk=None):
        try:
            if pk:
                order = Orders.objects.get(id=pk)
                order_quantity = order.quantity

                # Get all submodels for this order
                submodels = OrderSubModels.objects.filter(order_model__order=order)

                # Get all OTK groups for these submodels
                otk_groups = OtkOrderGroup.objects.filter(order_sub_model__in=submodels)

                # Get all quality checks for these submodels
                all_quality_checks = QualityCheck.objects.filter(order_sub_model__in=submodels)

                # Get most common quality issues
                common_issues = QualityChecksDescriptions.objects.filter(
                    quality_check__in=all_quality_checks,
                    quality_check__status=False  # Only consider failed checks
                ).values(
                    'quality_description__description'
                ).annotate(
                    count=Count('id')
                ).order_by('-count')[:5]  # Get top 5 most common issues

                # Prepare submodel data with quality check details
                submodels_data = []
                total_passed = 0
                total_failed = 0

                for submodel in submodels:
                    # Get quality checks for this submodel
                    submodel_checks = QualityCheck.objects.filter(order_sub_model=submodel)

                    # Get OTK groups for this submodel
                    submodel_groups = otk_groups.filter(order_sub_model=submodel)

                    # Get most common quality issues for this submodel
                    submodel_issues = QualityChecksDescriptions.objects.filter(
                        quality_check__in=submodel_checks,
                        quality_check__status=False  # Only consider failed checks
                    ).values(
                        'quality_description__description'
                    ).annotate(
                        count=Count('id')
                    ).order_by('-count')[:5]  # Get top 5 most common issues

                    # Calculate submodel statistics
                    passed_submodel_checks = submodel_checks.filter(status=True).count()
                    failed_submodel_checks = submodel_checks.filter(status=False).count()
                    total_submodel_checks = passed_submodel_checks + failed_submodel_checks

                    # Update total counts
                    total_passed += passed_submodel_checks
                    total_failed += failed_submodel_checks

                    # Calculate percentages against order quantity
                    submodel_completion_percentage = (
                            total_submodel_checks / order_quantity * 100) if order_quantity else 0
                    submodel_pass_percentage = (passed_submodel_checks / order_quantity * 100) if order_quantity else 0
                    submodel_fail_percentage = (failed_submodel_checks / order_quantity * 100) if order_quantity else 0

                    # Get daily trend for this submodel
                    daily_trend = submodel_checks.annotate(
                        date=TruncDate('created_at')
                    ).values('date', 'status').annotate(
                        count=Count('id')
                    ).order_by('date')

                    # Get weekly trend for this submodel
                    weekly_trend = submodel_checks.annotate(
                        week=TruncWeek('created_at')
                    ).values('week', 'status').annotate(
                        count=Count('id')
                    ).order_by('week')

                    # Get monthly trend for this submodel
                    monthly_trend = submodel_checks.annotate(
                        month=TruncMonth('created_at')
                    ).values('month', 'status').annotate(
                        count=Count('id')
                    ).order_by('month')

                    # Process image URLs
                    # Process image URLs
                    def process_image_url(image_path):
                        if not image_path:
                            return None
                        print(image_path)

                        # Handle PHP storage paths that don't have full URL
                        if image_path.startswith('/storage/images/'):
                            # Construct full URL with PHP server base
                            image_path = f'http://176.124.208.61:2005{image_path}'
                            print(image_path)
                        # Handle media storage paths that need to be converted to PHP server paths
                        elif image_path.startswith('/media/storage/images/'):
                            # Remove /media prefix and construct full URL with PHP server base
                            image_path = f'http://176.124.208.61:2005{image_path[6:]}'
                            print(image_path)
                        # If it's already a local path (starts with /media), just return the full URL
                        if not image_path.startswith('http'):
                            return request.build_absolute_uri(image_path)

                        # For external URLs, implement caching
                        try:
                            # Parse the URL and create a cache path
                            parsed_url = urlparse(image_path)
                            filename = os.path.basename(parsed_url.path)

                            # If filename is empty or has no extension, create a unique filename
                            if not filename or '.' not in filename:
                                import uuid
                                import time
                                filename = f"image_{uuid.uuid4()}_{int(time.time())}.jpg"

                            cache_dir = os.path.join(settings.MEDIA_ROOT, 'otk_cache')
                            cache_path = os.path.join(cache_dir, filename)

                            # Create cache directory if it doesn't exist
                            os.makedirs(cache_dir, exist_ok=True)

                            # If file doesn't exist in cache, download it
                            if not os.path.exists(cache_path):
                                # Add timeout to prevent hanging
                                response = requests.get(image_path, timeout=10, stream=True)
                                response.raise_for_status()

                                # Check if the content is an image
                                content_type = response.headers.get('Content-Type', '')
                                if not content_type.startswith('image/'):
                                    # If not an image, use a default image or return original URL
                                    return image_path

                                # Save the file with proper permissions
                                with open(cache_path, 'wb') as f:
                                    for chunk in response.iter_content(chunk_size=8192):
                                        if chunk:
                                            f.write(chunk)

                                # Verify file was created successfully
                                if not os.path.exists(cache_path) or os.path.getsize(cache_path) == 0:
                                    return image_path

                            # Return the URL for the cached file
                            relative_path = os.path.join('otk_cache', filename)

                            # Get the base URL first
                            base_url = request.build_absolute_uri(settings.MEDIA_URL + relative_path)

                            # Replace the port with 2028
                            if ':' in base_url.split('//')[1]:
                                # If URL already has a port, replace it
                                parts = base_url.split(':')
                                port_and_path = parts[2].split('/', 1)
                                if len(port_and_path) > 1:
                                    new_url = f"{parts[0]}:{parts[1]}:2028/{port_and_path[1]}"
                                else:
                                    new_url = f"{parts[0]}:{parts[1]}:2028"
                            else:
                                # If URL doesn't have a port, add it before the path
                                url_parts = base_url.split('/')
                                domain_part = url_parts[2]
                                new_url = base_url.replace(domain_part, f"{domain_part}:2028")

                            return new_url
                        except Exception as e:
                            print(f"Error caching image: {e}")
                            # In case of any error, return the original URL
                            return image_path

                        except requests.RequestException as e:
                            # Log the specific request error
                            print(f"Error downloading image {image_path}: {str(e)}")
                            return image_path
                        except Exception as e:
                            # If anything goes wrong, log the error and return the original URL
                            print(f"Error processing image {image_path}: {str(e)}")
                            return image_path

                    # Prepare quality check details
                    checks_data = []
                    print()
                    for check in submodel_checks:
                        check_descriptions = QualityChecksDescriptions.objects.filter(quality_check=check)
                        print(2)
                        checks_data.append({
                            'id': check.id,
                            'status': check.status,
                            'comment': check.comment,
                            'image_url': process_image_url(check.image.url if check.image else None),
                            'created_at': check.created_at,
                            'updated_at': check.updated_at,
                            'inspector': check.user.employee.name if check.user else None,
                            'descriptions': [
                                {
                                    'id': desc.quality_description.id,
                                    'description': desc.quality_description.description,
                                } for desc in check_descriptions
                            ]
                        })
                    print(1)
                    submodels_data.append({
                        'id': submodel.id,
                        'submodel_name': submodel.submodel.name,
                        'order_quantity': order_quantity,
                        'total_checked': total_submodel_checks,
                        'remaining_quantity': order_quantity - total_submodel_checks,
                        'passed_checks': passed_submodel_checks,
                        'failed_checks': failed_submodel_checks,
                        'completion_percentage': round(submodel_completion_percentage, 2),
                        'pass_percentage': round(submodel_pass_percentage, 2),
                        'fail_percentage': round(submodel_fail_percentage, 2),
                        'daily_trend': list(daily_trend),
                        'weekly_trend': list(weekly_trend),
                        'monthly_trend': list(monthly_trend),
                        'common_quality_issues': list(submodel_issues),
                        'groups': [
                            {
                                'id': group.id,
                                'group_name': group.group.name,
                            } for group in submodel_groups
                        ],
                        'quality_checks': checks_data
                    })
                print(1)
                print(total_passed,total_failed)
                # Calculate overall order statistics
                total_checks = total_passed + total_failed
                print(total_checks)
                print(2)
                completion_percentage = (
                        total_checks / (order_quantity * len(submodels)) * 100) if order_quantity else 0
                print(2)
                pass_percentage = (total_passed / (order_quantity * len(submodels)) * 100) if order_quantity else 0
                print(2)
                fail_percentage = (total_failed / (order_quantity * len(submodels)) * 100) if order_quantity else 0
                print(2)
                # Get overall trends
                all_checks = QualityCheck.objects.filter(order_sub_model__in=submodels)
                print(1)
                daily_trend = all_checks.annotate(
                    date=TruncDate('created_at')
                ).values('date', 'status').annotate(
                    count=Count('id')
                ).order_by('date')

                weekly_trend = all_checks.annotate(
                    week=TruncWeek('created_at')
                ).values('week', 'status').annotate(
                    count=Count('id')
                ).order_by('week')

                monthly_trend = all_checks.annotate(
                    month=TruncMonth('created_at')
                ).values('month', 'status').annotate(
                    count=Count('id')
                ).order_by('month')

                # Prepare response data
                data = {
                    'id': order.id,
                    'order_name': order.name,
                    'order_quantity': order_quantity,
                    'total_submodels': len(submodels),
                    'total_quantity_to_check': order_quantity * len(submodels),
                    'total_checked': total_checks,
                    'remaining_quantity': (order_quantity * len(submodels)) - total_checks,
                    'passed_checks': total_passed,
                    'failed_checks': total_failed,
                    'completion_percentage': round(completion_percentage, 2),
                    'pass_percentage': round(pass_percentage, 2),
                    'fail_percentage': round(fail_percentage, 2),
                    'daily_trend': list(daily_trend),
                    'weekly_trend': list(weekly_trend),
                    'monthly_trend': list(monthly_trend),
                    'most_common_quality_issues': list(common_issues),
                    'submodels': submodels_data
                }

                return ApiResponse.success(data=data)
            else:
                # Get all orders for the branch
                branch = request.branch_id
                orders = Orders.objects.filter(branch_id=branch)

                orders_data = []
                for order in orders:
                    # Get all submodels for this order
                    submodels = OrderSubModels.objects.filter(order_model__order=order)
                    order_quantity = order.quantity
                    total_quantity_to_check = order_quantity * len(submodels)

                    # Get all quality checks for these submodels
                    quality_checks = QualityCheck.objects.filter(order_sub_model__in=submodels)

                    # Calculate total checks, passed and failed
                    passed_checks = quality_checks.filter(status=True).count()
                    failed_checks = quality_checks.filter(status=False).count()
                    total_checks = passed_checks + failed_checks

                    # Get most common quality issues for this order
                    common_issues = QualityChecksDescriptions.objects.filter(
                        quality_check__in=quality_checks,
                        quality_check__status=False  # Only consider failed checks
                    ).values(
                        'quality_description__description'
                    ).annotate(
                        count=Count('id')
                    ).order_by('-count')[:5]  # Get top 5 most common issues

                    # Calculate percentages against total quantity to check
                    completion_percentage = (
                            total_checks / total_quantity_to_check * 100) if total_quantity_to_check else 0
                    pass_percentage = (passed_checks / total_quantity_to_check * 100) if total_quantity_to_check else 0
                    fail_percentage = (failed_checks / total_quantity_to_check * 100) if total_quantity_to_check else 0

                    # Get latest check date
                    latest_check = quality_checks.order_by('-created_at').first()
                    latest_check_date = latest_check.created_at if latest_check else None

                    orders_data.append({
                        'id': order.id,
                        'order_name': order.name,
                        'order_quantity': order_quantity,
                        'total_submodels': len(submodels),
                        'total_quantity_to_check': total_quantity_to_check,
                        'total_checked': total_checks,
                        'remaining_quantity': total_quantity_to_check - total_checks,
                        'passed_checks': passed_checks,
                        'failed_checks': failed_checks,
                        'completion_percentage': round(completion_percentage, 2),
                        'pass_percentage': round(pass_percentage, 2),
                        'fail_percentage': round(fail_percentage, 2),
                        'latest_check_date': latest_check_date,
                        'most_common_quality_issues': list(common_issues)
                    })

                return ApiResponse.success(data=orders_data)

        except Orders.DoesNotExist:
            return ApiResponse.error("Order not found", status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return ApiResponse.error(str(e), status=status.HTTP_400_BAD_REQUEST)


class OtkTrendView(BaseApiview):
    def get(self, request, pk=None):
        try:
            branch_id = request.branch_id
            start_date = request.GET.get('start_date')
            end_date = request.GET.get('end_date')
            interval = request.GET.get('interval', 'daily')  # Default to daily if not specified
            user_id = request.GET.get('user_id')  # Optional filter by inspector
            group_id = request.GET.get('group_id')  # Optional filter by group

            # Base filters
            filters = {}
            if start_date:
                filters['created_at__gte'] = start_date
            if end_date:
                filters['created_at__lte'] = end_date

            # Get all orders for the branch
            orders_filter = {'branch_id': branch_id}
            if pk:
                orders_filter['id'] = pk

            orders = Orders.objects.filter(**orders_filter)

            # Get all submodels for these orders
            submodels = OrderSubModels.objects.filter(order_model__order__in=orders)

            # Apply group filter if provided
            if group_id:
                group_submodels = OtkOrderGroup.objects.filter(group_id=group_id).values_list('order_sub_model_id',
                                                                                              flat=True)
                submodels = submodels.filter(id__in=group_submodels)

            # Get all quality checks for these submodels with filters
            quality_checks_filter = {'order_sub_model__in': submodels}
            if user_id:
                quality_checks_filter['user_id'] = user_id

            quality_checks = QualityCheck.objects.filter(**quality_checks_filter, **filters)

            # Calculate overall statistics
            total_checks = quality_checks.count()
            passed_checks = quality_checks.filter(status=True).count()
            failed_checks = quality_checks.filter(status=False).count()

            # Calculate pass/fail percentages
            pass_percentage = (passed_checks / total_checks * 100) if total_checks else 0
            fail_percentage = (failed_checks / total_checks * 100) if total_checks else 0

            # Get most common quality issues
            common_issues = QualityChecksDescriptions.objects.filter(
                quality_check__in=quality_checks,
                quality_check__status=False  # Only consider failed checks
            ).values(
                'quality_description__description'
            ).annotate(
                count=Count('id')
            ).order_by('-count')[:10]  # Get top 10 most common issues

            # Get trend data based on interval
            if interval == 'weekly':
                trunc_func = TruncWeek('created_at')
                date_field = 'week'
            elif interval == 'monthly':
                trunc_func = TruncMonth('created_at')
                date_field = 'month'
            else:  # daily
                trunc_func = TruncDate('created_at')
                date_field = 'date'

            # Get trend data for pass/fail over time
            trend_data = quality_checks.annotate(
                date=trunc_func
            ).values('date', 'status').annotate(
                count=Count('id')
            ).order_by('date')

            # Calculate trend for defect rate over time
            defect_rate_trend = []
            for date_group in set(item['date'] for item in trend_data):
                date_checks = [item for item in trend_data if item['date'] == date_group]
                total_for_date = sum(item['count'] for item in date_checks)
                failed_for_date = sum(item['count'] for item in date_checks if item['status'] is False)
                defect_rate = (failed_for_date / total_for_date * 100) if total_for_date else 0

                defect_rate_trend.append({
                    date_field: date_group,
                    'total_checks': total_for_date,
                    'failed_checks': failed_for_date,
                    'defect_rate': round(defect_rate, 2)
                })

            # Get inspector performance data
            inspector_performance = quality_checks.values(
                'user__employee__name'
            ).annotate(
                total_checks=Count('id'),
                passed_checks=Count('id', filter=models.Q(status=True)),
                failed_checks=Count('id', filter=models.Q(status=False))
            ).order_by('-total_checks')

            # Calculate pass rate for each inspector
            for inspector in inspector_performance:
                inspector['pass_rate'] = round(
                    (inspector['passed_checks'] / inspector['total_checks'] * 100) if inspector['total_checks'] else 0,
                    2
                )

            # Get group performance data
            group_performance = []
            groups = OtkOrderGroup.objects.filter(order_sub_model__in=submodels).select_related('group').distinct(
                'group')

            for group_obj in groups:
                group_submodels = OtkOrderGroup.objects.filter(group=group_obj.group).values_list('order_sub_model_id',
                                                                                                  flat=True)
                group_checks = quality_checks.filter(order_sub_model_id__in=group_submodels)

                total_group_checks = group_checks.count()
                passed_group_checks = group_checks.filter(status=True).count()
                failed_group_checks = group_checks.filter(status=False).count()

                group_performance.append({
                    'group_id': group_obj.group.id,
                    'group_name': group_obj.group.name,
                    'total_checks': total_group_checks,
                    'passed_checks': passed_group_checks,
                    'failed_checks': failed_group_checks,
                    'pass_rate': round((passed_group_checks / total_group_checks * 100) if total_group_checks else 0, 2)
                })

            # Get order-specific performance
            order_performance = []
            for order in orders:
                order_submodels = submodels.filter(order_model__order=order)
                order_checks = quality_checks.filter(order_sub_model__in=order_submodels)

                total_order_checks = order_checks.count()
                passed_order_checks = order_checks.filter(status=True).count()
                failed_order_checks = order_checks.filter(status=False).count()

                # Get order-specific quality issues
                order_issues = QualityChecksDescriptions.objects.filter(
                    quality_check__in=order_checks,
                    quality_check__status=False
                ).values(
                    'quality_description__description'
                ).annotate(
                    count=Count('id')
                ).order_by('-count')[:5]

                order_performance.append({
                    'order_id': order.id,
                    'order_name': order.name,
                    'total_checks': total_order_checks,
                    'passed_checks': passed_order_checks,
                    'failed_checks': failed_order_checks,
                    'pass_rate': round((passed_order_checks / total_order_checks * 100) if total_order_checks else 0,
                                       2),
                    'common_issues': list(order_issues)
                })

            # Calculate comparative analysis between time periods if both start and end dates are provided
            comparative_analysis = None
            if start_date and end_date:
                # Calculate the length of the current period
                from datetime import datetime
                current_start = datetime.strptime(start_date, '%Y-%m-%d')
                current_end = datetime.strptime(end_date, '%Y-%m-%d')
                period_length = (current_end - current_start).days

                # Calculate the previous period of the same length
                from datetime import timedelta
                prev_end = current_start - timedelta(days=1)
                prev_start = prev_end - timedelta(days=period_length)

                # Get quality checks for the previous period
                prev_filters = filters.copy()
                prev_filters['created_at__gte'] = prev_start.strftime('%Y-%m-%d')
                prev_filters['created_at__lte'] = prev_end.strftime('%Y-%m-%d')

                prev_quality_checks = QualityCheck.objects.filter(
                    order_sub_model__in=submodels, **prev_filters
                )

                # Calculate statistics for previous period
                prev_total = prev_quality_checks.count()
                prev_passed = prev_quality_checks.filter(status=True).count()
                prev_failed = prev_quality_checks.filter(status=False).count()

                # Calculate change percentages
                total_change_pct = ((total_checks - prev_total) / prev_total * 100) if prev_total else 0
                pass_change_pct = ((passed_checks - prev_passed) / prev_passed * 100) if prev_passed else 0
                fail_change_pct = ((failed_checks - prev_failed) / prev_failed * 100) if prev_failed else 0

                # Calculate defect rate change
                current_defect_rate = (failed_checks / total_checks * 100) if total_checks else 0
                prev_defect_rate = (prev_failed / prev_total * 100) if prev_total else 0
                defect_rate_change = current_defect_rate - prev_defect_rate

                comparative_analysis = {
                    'current_period': {
                        'start_date': start_date,
                        'end_date': end_date,
                        'total_checks': total_checks,
                        'passed_checks': passed_checks,
                        'failed_checks': failed_checks,
                        'defect_rate': round(current_defect_rate, 2)
                    },
                    'previous_period': {
                        'start_date': prev_start.strftime('%Y-%m-%d'),
                        'end_date': prev_end.strftime('%Y-%m-%d'),
                        'total_checks': prev_total,
                        'passed_checks': prev_passed,
                        'failed_checks': prev_failed,
                        'defect_rate': round(prev_defect_rate, 2)
                    },
                    'changes': {
                        'total_checks_change': round(total_change_pct, 2),
                        'passed_checks_change': round(pass_change_pct, 2),
                        'failed_checks_change': round(fail_change_pct, 2),
                        'defect_rate_change': round(defect_rate_change, 2)
                    }
                }

            # Prepare response data
            data = {
                'overall_statistics': {
                    'total_checks': total_checks,
                    'passed_checks': passed_checks,
                    'failed_checks': failed_checks,
                    'pass_percentage': round(pass_percentage, 2),
                    'fail_percentage': round(fail_percentage, 2),
                },
                'trend_data': list(trend_data),
                'defect_rate_trend': defect_rate_trend,
                'most_common_quality_issues': list(common_issues),
                'inspector_performance': list(inspector_performance),
                'group_performance': group_performance,
                'order_performance': order_performance,
            }

            # Add comparative analysis if available
            if comparative_analysis:
                data['comparative_analysis'] = comparative_analysis

            return ApiResponse.success(data=data)

        except Exception as e:
            return ApiResponse.error(str(e), status=status.HTTP_400_BAD_REQUEST)
