from django.db import models


class Role(models.Model):
    name = models.CharField(max_length=255)
    description = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'roles'


class User(models.Model):
    password = models.CharField(max_length=255)
    role = models.ForeignKey(Role, on_delete=models.CASCADE)
    username = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    # branch = models.ForeignKey('attandance.Branch', on_delete=models.CASCADE, null=True, blank=True,
    #                            related_name='users')
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.username

    class Meta:
        db_table = 'users'
        managed = True
        verbose_name = 'User'
        verbose_name_plural = 'Users'


class Lid(models.Model):
    name = models.CharField(max_length=255)  # Max uzunlik 255
    phone = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    status = models.CharField(max_length=255, null=True, blank=True, default='active')
    # user = models.OneToOneField(
    #     User,
    #     on_delete=models.CASCADE,
    #     null=True,
    #     blank=True,
    #     related_name='lid'
    # )
    comment = models.TextField(blank=True, null=True)  # Optional field
    created_at = models.DateTimeField(auto_now_add=True)  # Avtomatik yaratilgan vaqt
    updated_at = models.DateTimeField(auto_now=True)  # Avtomatik o'zgartirilgan vaqt

    class Meta:
        db_table = 'lids'  # SQL jadval nomini o'zgartirish
        managed = True  # True bo'lsa, Django migrationlar ishlaydi
        verbose_name = 'Lid'
        verbose_name_plural = 'Lids'

    def __str__(self):
        return f"{self.name} ({self.phone})"
