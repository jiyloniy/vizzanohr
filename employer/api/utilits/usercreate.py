import bcrypt
from django.db.models import Max

from user.models import User

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def generate_username(branch_id: int) -> str:
    """
    Branch ID va ketma-ket raqamdan username generatsiya qilish

    Args:
        branch_id (int): Filial ID raqami

    Returns:
        str: Generatsiya qilingan username

    Examples:
        >>> generate_username(5)  # Birinchi foydalanuvchi uchun
        '5001'
        >>> generate_username(5)  # 999 ta foydalanuvchidan keyin
        '51000'
    """
    # Branch_id ning oxirgi foydalanuvchisini topish
    last_user = User.objects.filter(
        username__startswith=str(branch_id)
    ).aggregate(
        Max('username')
    )['username__max']

    if not last_user:
        # Agar branch uchun birinchi foydalanuvchi bo'lsa
        return f"{branch_id}001"

    # Branch_id qismini olib tashlash
    sequence_number = int(last_user[len(str(branch_id)):])

    # Yangi tartib raqamini hisoblash
    new_sequence = sequence_number + 1

    if new_sequence <= 999:
        # 3 xonali raqam uchun
        return f"{branch_id}{new_sequence:03d}"
    else:
        # 4 va undan ko'p xonali raqamlar uchun
        return f"{branch_id}{new_sequence}"


def create_user(password: str, role: int, branch_id: int) -> User:
    """
    Yangi foydalanuvchi yaratish

    Args:
        password (str): Foydalanuvchi paroli
        role (int): Role ID
        branch_id (int): Filial ID

    Returns:
        User: Yangi yaratilgan foydalanuvchi
    """
    username = generate_username(branch_id)
    hashed_password = hash_password(password)

    user: User = User.objects.create(
        username=username,
        password=hashed_password,
        role_id=role
    )
    return user
