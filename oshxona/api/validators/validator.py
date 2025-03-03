class ProductValidator:
    @staticmethod
    def validate_product_creation(data):
        """Mahsulot yaratish validatsiyasi"""
        errors = {}

        # Nomi bo'sh bo'lmasligi kerak
        if not data.get('name'):
            errors['name'] = "Mahsulot nomi ko'rsatilmagan"

        # O'lchov birligi ko'rsatilgan bo'lishi kerak
        if not data.get('unit'):
            errors['unit'] = "O'lchov birligi ko'rsatilmagan"

        # Minimal miqdor musbat son bo'lishi kerak
        min_quantity = data.get('min_quantity')
        if min_quantity is not None and float(min_quantity) < 0:
            errors['min_quantity'] = "Minimal miqdor manfiy bo'lishi mumkin emas"

        return errors


class IncomeValidator:
    @staticmethod
    def validate_income_creation(data):
        """Kirim yaratish validatsiyasi"""
        errors = {}

        # Filial ko'rsatilgan bo'lishi kerak
        if not data.get('branch'):
            errors['branch'] = "Filial ko'rsatilmagan"

        # Taminotchi ko'rsatilgan bo'lishi kerak
        if not data.get('supplier'):
            errors['supplier'] = "Taminotchi ko'rsatilmagan"

        # Kirim elementlari bo'lishi kerak
        if 'items' not in data or not isinstance(data['items'], list) or len(data['items']) == 0:
            errors['items'] = "Kirim elementlari ko'rsatilmagan"
        if errors:
            errors = errors.copy()
        else:
            errors = None
        return errors

    @staticmethod
    def validate_income_item(data):
        """Kirim elementi validatsiyasi"""
        errors = {}

        # Mahsulot ko'rsatilgan bo'lishi kerak
        if not data.get('product'):
            errors['product'] = "Mahsulot ko'rsatilmagan"

        # Miqdor ko'rsatilgan va musbat bo'lishi kerak
        quantity = data.get('quantity')
        if quantity is None:
            errors['quantity'] = "Miqdor ko'rsatilmagan"
        elif float(quantity) <= 0:
            errors['quantity'] = "Miqdor musbat son bo'lishi kerak"

        # Narx ko'rsatilgan va musbat bo'lishi kerak
        price = data.get('price')
        if price is None:
            errors['price'] = "Narx ko'rsatilmagan"
        elif float(price) <= 0:
            errors['price'] = "Narx musbat son bo'lishi kerak"
        if errors:
            errors = errors.copy()
        else:
            errors = None
        return errors


class TransferValidator:
    @staticmethod
    def validate_transfer_creation(data):
        """O'tkazma yaratish validatsiyasi"""
        errors = {}

        # Jo'natuvchi filial ko'rsatilgan bo'lishi kerak
        if not data.get('from_branch'):
            errors['from_branch'] = "Jo'natuvchi filial ko'rsatilmagan"

        # Qabul qiluvchi filial ko'rsatilgan bo'lishi kerak
        if not data.get('to_branch'):
            errors['to_branch'] = "Qabul qiluvchi filial ko'rsatilmagan"

        # Jo'natuvchi va qabul qiluvchi filiallar bir xil bo'lmasligi kerak
        if data.get('from_branch') == data.get('to_branch'):
            errors['to_branch'] = "Jo'natuvchi va qabul qiluvchi filiallar bir xil bo'lishi mumkin emas"

        # O'tkazma elementlari bo'lishi kerak
        if 'items' not in data or not isinstance(data['items'], list) or len(data['items']) == 0:
            errors['items'] = "O'tkazma elementlari ko'rsatilmagan"

        return errors

    @staticmethod
    def validate_transfer_item(data):
        """O'tkazma elementi validatsiyasi"""
        errors = {}

        # Mahsulot ko'rsatilgan bo'lishi kerak
        if not data.get('product'):
            errors['product'] = "Mahsulot ko'rsatilmagan"

        # Miqdor ko'rsatilgan va musbat bo'lishi kerak
        quantity = data.get('quantity')
        if quantity is None:
            errors['quantity'] = "Miqdor ko'rsatilmagan"
        elif float(quantity) <= 0:
            errors['quantity'] = "Miqdor musbat son bo'lishi kerak"

        return errors


class RecipeValidator:
    @staticmethod
    def validate_recipe_creation(data):
        """Retsept yaratish validatsiyasi"""
        errors = {}

        # Nomi bo'sh bo'lmasligi kerak
        if not data.get('name'):
            errors['name'] = "Retsept nomi ko'rsatilmagan"

        # Porsiyalar soni musbat son bo'lishi kerak
        servings = data.get('servings')
        if servings is None:
            errors['servings'] = "Porsiyalar soni ko'rsatilmagan"
        elif int(servings) <= 0:
            errors['servings'] = "Porsiyalar soni musbat son bo'lishi kerak"

        # Retsept ingredientlari bo'lishi kerak
        if 'ingredients' not in data or not isinstance(data['ingredients'], list) or len(data['ingredients']) == 0:
            errors['ingredients'] = "Retsept ingredientlari ko'rsatilmagan"

        return errors

    @staticmethod
    def validate_recipe_ingredient(data):
        """Retsept ingredienti validatsiyasi"""
        errors = {}

        # Mahsulot ko'rsatilgan bo'lishi kerak
        if not data.get('product'):
            errors['product'] = "Mahsulot ko'rsatilmagan"

        # Miqdor ko'rsatilgan va musbat bo'lishi kerak
        quantity = data.get('quantity')
        if quantity is None:
            errors['quantity'] = "Miqdor ko'rsatilmagan"
        elif float(quantity) <= 0:
            errors['quantity'] = "Miqdor musbat son bo'lishi kerak"

        return errors


class CookedMealValidator:
    @staticmethod
    def validate_meal_creation(data):
        """Taom yaratish validatsiyasi"""
        errors = {}

        # Filial ko'rsatilgan bo'lishi kerak
        if not data.get('branch'):
            errors['branch'] = "Filial ko'rsatilmagan"

        # Sana ko'rsatilgan bo'lishi kerak
        if not data.get('date'):
            errors['date'] = "Sana ko'rsatilmagan"

        # Taom turi ko'rsatilgan bo'lishi kerak
        if not data.get('meal_type'):
            errors['meal_type'] = "Taom turi ko'rsatilmagan"

        # Retsept ko'rsatilgan bo'lishi kerak
        if not data.get('recipe'):
            errors['recipe'] = "Retsept ko'rsatilmagan"

        # Porsiyalar soni musbat son bo'lishi kerak
        servings = data.get('servings')
        if servings is None:
            errors['servings'] = "Porsiyalar soni ko'rsatilmagan"
        elif int(servings) <= 0:
            errors['servings'] = "Porsiyalar soni musbat son bo'lishi kerak"

        # Pishiruvchi ko'rsatilgan bo'lishi kerak
        if not data.get('cooked_by'):
            errors['cooked_by'] = "Pishiruvchi ko'rsatilmagan"

        return errors


class OutcomeValidator:
    @staticmethod
    def validate_outcome_creation(data):
        """Chiqim yaratish validatsiyasi"""
        errors = {}

        # Filial ko'rsatilgan bo'lishi kerak
        if not data.get('branch'):
            errors['branch'] = "Filial ko'rsatilmagan"

        # Tavsif bo'sh bo'lmasligi kerak
        if not data.get('description'):
            errors['description'] = "Tavsif ko'rsatilmagan"

        # Chiqim elementlari bo'lishi kerak
        if 'items' not in data or not isinstance(data['items'], list) or len(data['items']) == 0:
            errors['items'] = "Chiqim elementlari ko'rsatilmagan"

        return errors

    @staticmethod
    def validate_outcome_item(data):
        """Chiqim elementi validatsiyasi"""
        errors = {}

        # Mahsulot ko'rsatilgan bo'lishi kerak
        if not data.get('product'):
            errors['product'] = "Mahsulot ko'rsatilmagan"

        # Miqdor ko'rsatilgan va musbat bo'lishi kerak
        quantity = data.get('quantity')
        if quantity is None:
            errors['quantity'] = "Miqdor ko'rsatilmagan"
        elif float(quantity) <= 0:
            errors['quantity'] = "Miqdor musbat son bo'lishi kerak"

        return errors
