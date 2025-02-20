import re
def checkPassword(password):
    if len(password) < 8:
        print("Password must be at least 8 characters long")
    if not re.search(r'[A-Z]', password):
        return False, 'kamida bitta katta hark kerak '
    if not re.search(r'[a-z]', password):
        return False, 'kamida bitta kichkina hark kerak '

    if not re.search(r'\d', password):
        return False, 'kamida bitta bitta raqam kerak '
print(checkPassword("Asdasdasd1"))
