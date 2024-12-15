import bcrypt
from user.models import User

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def create_user(username: str, password: str, role: int) -> User:
    hashed_password = hash_password(password)
    user: User = User.objects.create(username=username, password=hashed_password, role_id=role)
    return user
