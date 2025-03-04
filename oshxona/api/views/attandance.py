def get(self, request):
    """Davomat ma'lumotlarini olish"""
    try:
        # Filterlar - default qiymatlar bilan
        branch_id = request.branch_id
        date = request.GET.get('date', '')  # YYYY-MM-DD
        department_id = request.GET.get('department_id', '')
        status = request.GET.get('status', '')
        employee_id = request.GET.get('employee', '')

        if not branch_id:
            return ApiResponse.error(
                {"detail": "Branch ID topilmadi"},
                status=HTTP_400_BAD_REQUEST
            )

        # Asosiy queryset
        try:
            queryset = Attendance.objects.filter(
                employee__branch_id=branch_id
            ).select_related(
                'employee',
                'employee__user',
                'employee__department'
            )
        except Exception as query_error:
            return ApiResponse.error(
                {"detail": f"Ma'lumotlarni olishda xatolik: {str(query_error)}"},
                status=HTTP_500_INTERNAL_SERVER_ERROR
            )

        # Filtrlash
        if department_id:
            try:
                department_id = int(department_id)
                queryset = queryset.filter(employee__department_id=department_id)
            except ValueError:
                return ApiResponse.error(
                    {"detail": "Noto'g'ri department ID formati"},
                    status=HTTP_400_BAD_REQUEST
                )

        if date:
            try:
                search_date = datetime.strptime(date, '%Y-%m-%d').date()
                queryset = queryset.filter(date=search_date)
            except ValueError:
                return ApiResponse.error(
                    {"detail": "Noto'g'ri sana formati. Format: YYYY-MM-DD"},
                    status=HTTP_400_BAD_REQUEST
                )

        if status:
            allowed_statuses = dict(Attendance.ATTENDANCE_STATUS)
            if status not in allowed_statuses:
                return ApiResponse.error(
                    {
                        "detail": "Noto'g'ri status",
                        "allowed_statuses": allowed_statuses
                    },
                    status=HTTP_400_BAD_REQUEST
                )
            queryset = queryset.filter(status=status)

        if employee_id:
            try:
                employee_id = int(employee_id)
                queryset = queryset.filter(employee_id=employee_id)
            except ValueError:
                return ApiResponse.error(
                    {"detail": "Noto'g'ri employee ID formati"},
                    status=HTTP_400_BAD_REQUEST
                )

        # Serializatsiya
        try:
            serializer = AttendanceListSerializer(queryset, many=True)
        except Exception as ser_error:
            return ApiResponse.error(
                {"detail": f"Serializatsiya xatosi: {str(ser_error)}"},
                status=HTTP_500_INTERNAL_SERVER_ERROR
            )

        # Statistika - xavfsiz hisoblash
        try:
            total_work_hours = sum(
                float(a.work_hours or 0)
                for a in queryset
                if hasattr(a, 'work_hours')
            )
            total_overtime_hours = sum(
                float(a.overtime_hours or 0)
                for a in queryset
                if hasattr(a, 'overtime_hours')
            )

            stats = {
                'total': queryset.count() or 0,
                'present': queryset.filter(status='PRESENT').count() or 0,
                'absent': queryset.filter(status='ABSENT').count() or 0,
                'late': queryset.filter(status='LATE').count() or 0,
                'overtime': queryset.filter(status='OVERTIME').count() or 0,
                'total_work_hours': float(total_work_hours),
                'total_overtime_hours': float(total_overtime_hours)
            }
        except Exception as stats_error:
            stats = {
                'total': 0,
                'present': 0,
                'absent': 0,
                'late': 0,
                'overtime': 0,
                'total_work_hours': 0.0,
                'total_overtime_hours': 0.0
            }

        response_data = {
            'attendances': serializer.data,
            'statistics': stats,
            'filters': {
                'date': date or None,
                'department_id': department_id or None,
                'status': status or None,
                'employee_id': employee_id or None
            }
        }

        return ApiResponse.success(response_data)

    except Exception as e:
        return ApiResponse.error(
            {'detail': f"Tizim xatosi: {str(e)}"},
            status=HTTP_500_INTERNAL_SERVER_ERROR
        )