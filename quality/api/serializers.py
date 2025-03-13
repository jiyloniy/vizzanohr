from rest_framework import serializers
from quality.models import QualityCheck, QualityDescription

class QualityDescriptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = QualityDescription
        fields = ['id', 'category', 'parameter', 'expected_value', 'actual_value', 'is_passed', 'notes']

class QualityCheckSerializer(serializers.ModelSerializer):
    descriptions = QualityDescriptionSerializer(many=True, read_only=True)
    inspector_name = serializers.CharField(source='inspector.full_name', read_only=True)
    product_name = serializers.CharField(source='product.name', read_only=True)
    pass_rate = serializers.SerializerMethodField()

    class Meta:
        model = QualityCheck
        fields = ['id', 'product', 'product_name', 'inspector', 'inspector_name', 
                 'inspection_date', 'passed', 'image_url', 'notes', 'descriptions', 'pass_rate']

    def get_pass_rate(self, obj):
        descriptions = obj.descriptions.all()
        if not descriptions:
            return 0
        passed_count = descriptions.filter(is_passed=True).count()
        return (passed_count / descriptions.count()) * 100