from .models import Employees


def create_employer(
        name: str, phone: str,
        group: int = None,
        user: int = None,
        payment_type: str = 'monthly',
        salary: int = 0,
        status: str = 'pending',
        img: str = None,
        address: str = 'hechqayer',
        passport_number: str = 'kerak',
) -> Employees:
    try:
        employer = Employees.objects.create(
            name=name,
            phone=phone,
            group_id=group,
            user_id=user,
            payment_type=payment_type,
            salary=salary,
            status=status,
            img=img,
            address=address,
            passport_number=passport_number
        )
        return employer
    except Exception as e:
        print(e)
        return None
