from django.db.models import Sum
from rest_framework import status

from employer.api.response import ApiResponse
from employer.api.views.package import BaseApiview
from employer.models.mdoels2 import Orders, OrderModels, OrderSizes, OrderSubModels, TarificationCategories, \
    Tarifications, SpecificationCategory, PartSpecifications


class TexnologView(BaseApiview):
    def get(self, request, pk=None):
        try:
            if pk:
                order = Orders.objects.get(pk=pk)
                if order.branch_id != request.branch_id:
                    return ApiResponse.error('damini ol boshqa safar kealsan bu boshqa filialga tegishli ',
                                             status=status.HTTP_403_FORBIDDEN)
                total_summa = Tarifications.objects.filter(
                    tarification_category__submodel__order_model__order=order).aggregate(
                    total=Sum('summa'),
                )['total'] or 0
                print(total_summa)
                model_rasxod = order.order_models.aggregate(total=Sum('rasxod'))['total'] or 0
                foiz = (float(total_summa) / float(model_rasxod)) * 100 if model_rasxod else 0
                data_list = {
                    'id': order.id,
                    'name': order.name if order.name else None,
                    'quantity': order.quantity if order.quantity else None,
                    'status': order.status if order.status else None,
                    'start_date': order.start_date if order.start_date else None,
                    'end_date': order.end_date if order.end_date else None,
                    'price': order.price if order.price else None,
                    'texnolog_spends_money_percentage': foiz,
                    'total_summa_office': model_rasxod,
                    'total_second': Tarifications.objects.filter(
                        tarification_category__submodel__order_model__order=order).aggregate(
                        total=Sum('second'),
                    )['total'] or 0,
                    'total_summa_texnolog': Tarifications.objects.filter(
                        tarification_category__submodel__order_model__order=order).aggregate(
                        total=Sum('summa'),
                    )['total'] or 0,
                    'models': [
                        {
                            'id': model.pk,

                            'model_name': model.model.name if model.model.name else None,
                            'rasxod': model.rasxod if model.rasxod else None,
                            'status': model.status if model.status else False,
                            'total_second': Tarifications.objects.filter(
                                tarification_category__submodel__order_model=model).aggregate(
                                total=Sum('second'),
                            )['total'] or 0,
                            'total_summa': Tarifications.objects.filter(
                                tarification_category__submodel__order_model=model).aggregate(
                                total=Sum('summa'),
                            )['total'] or 0,
                            'sizes': [
                                {
                                    'id': sizes.id,
                                    'size': sizes.size.name if sizes.size.name else None,
                                    'quantity': sizes.quantity if sizes.quantity else None,
                                } for sizes in OrderSizes.objects.filter(order_model__order_id=order.id).all()
                            ],
                            'submodels': [

                                {
                                    'id': submodel.id,
                                    'submodel_name': submodel.submodel.name if submodel.submodel.name else None,
                                    'total_second': Tarifications.objects.filter(
                                        tarification_category__submodel=submodel).aggregate(
                                        total=Sum('second'),
                                    )['total'] or 0,
                                    'total_summa': Tarifications.objects.filter(
                                        tarification_category__submodel=submodel).aggregate(
                                        total=Sum('summa'),
                                    )['total'] or 0,
                                    'tarifications': [
                                        {
                                            'tarification_name': tarificationcategory.name,
                                            'tarfications_category': [
                                                {
                                                    'employer_id': self._get_user_id(tarification),
                                                    'employer_name': self._get_user_name(tarification),
                                                    'name': tarification.name if tarification.name else None,
                                                    'razryad_name': tarification.razryad.name if tarification.razryad and tarification.razryad.salary else None,
                                                    'razyad_salary': tarification.razryad.salary if tarification.razryad and tarification.razryad.salary else None,
                                                    'typewriter_name': tarification.typewriter.name if tarification.typewriter else None,
                                                    'second': tarification.second if tarification.second else None,
                                                    'summa': tarification.summa if tarification.summa else None,
                                                    'code': tarification.code if tarification.code else None,

                                                } for tarification in Tarifications.objects.filter(
                                                    tarification_category=tarificationcategory).all()
                                            ],
                                        } for tarificationcategory in
                                        TarificationCategories.objects.filter(submodel=submodel).all()
                                    ],
                                    'specifications': [
                                        {
                                            'id': category.id,
                                            'name': category.name if category.name else None,
                                            "partspecifications": [
                                                {
                                                    'id': part.id,
                                                    'code': part.code if part.code else None,
                                                    'name': part.name if part.name else None,
                                                    'quantity': part.quantity if part.quantity else None,
                                                    'comment': part.comment if part.comment else None,

                                                } for part in
                                                PartSpecifications.objects.filter(specification_category=category).all()
                                            ]
                                        } for category in SpecificationCategory.objects.filter(submodel=submodel).all()
                                    ],
                                } for submodel in OrderSubModels.objects.filter(order_model__order=order).all()
                            ]

                        } for model in OrderModels.objects.filter(order=order).all()
                    ]
                }
                return ApiResponse.success(data_list, status=status.HTTP_200_OK)
            else:
                branch_id = request.branch_id
                oders = Orders.objects.filter(branch_id=branch_id).all()
                datas = []
                for order in oders:
                    total_summa = Tarifications.objects.filter(
                        tarification_category__submodel__order_model__order=order).aggregate(
                        total=Sum('summa'),
                    )['total'] or 0
                    print(total_summa)
                    model_rasxod = order.order_models.aggregate(total=Sum('rasxod'))['total'] or 0
                    foiz = (float(total_summa) / float(model_rasxod)) * 100 if model_rasxod else 0

                    # Fix aggregate query result handling for list view
                    total_second_result = Tarifications.objects.filter(
                        tarification_category__submodel__order_model__order=order).aggregate(
                        total=Sum('second'),
                    )
                    total_second = total_second_result[
                        'total'] if total_second_result and 'total' in total_second_result else 0

                    total_summa_result = Tarifications.objects.filter(
                        tarification_category__submodel__order_model__order=order).aggregate(
                        total=Sum('summa'),
                    )
                    total_summa_texnolog = total_summa_result[
                        'total'] if total_summa_result and 'total' in total_summa_result else 0

                    data_list = {
                        'id': order.id,
                        'name': order.name if order.name else None,
                        'quantity': order.quantity if order.quantity else None,
                        'status': order.status if order.status else None,
                        'price': order.price if order.price else None,
                        'texnolog_spends_money_percentage': foiz,
                        'total_summa_office': model_rasxod,
                        'total_second': total_second,
                        'total_summa_texnolog': total_summa_texnolog,
                        'models': [
                            {
                                'id': model.pk,
                                'model_name': model.model.name if model.model.name else None,
                                'rasxod': model.rasxod if model.rasxod else None,
                                'status': model.status if model.status else False,
                            } for model in OrderModels.objects.filter(order=order).all()
                        ]
                    }
                    datas.append(data_list)
                return ApiResponse.success(datas, status=status.HTTP_200_OK)
        except Orders.DoesNotExist:
            return ApiResponse.error(str('Order nnoooooot found'), status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return ApiResponse.error(str(e), status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def _get_user_id(self, tarification):
        """Tarification user id ni olish uchun yordamchi funksiya."""
        try:
            if hasattr(tarification, 'employees') and tarification.user is not None:
                return tarification.user.id
        except (AttributeError, TypeError):
            pass
        return None

    def _get_user_name(self, tarification):
        """Tarification user name ni olish uchun yordamchi funksiya."""
        try:
            if hasattr(tarification, 'employees') and tarification.user is not None:
                return tarification.user.name
        except (AttributeError, TypeError):
            pass
        return None
