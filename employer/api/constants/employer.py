class EmployerType:
    AUP = 'aup'
    SIMPLE = 'simple'

    CHOICES = (
        (AUP, 'Boshqaruv hodimlari'),
        (SIMPLE, 'Oddiy ishchilar'),

    )


class EmployerStatus:
    ACTIVE = 'working'
    INACTIVE = 'kicked'
    RESERVE = 'reserv'
    CHOICES = (
        (ACTIVE, "Faol ishchilar uchun"),
        (INACTIVE, "Ishni to'xtatilgan ishchilar"),
        (RESERVE, "Sinov davrida ishlaydigan odamlar uchun")
    )


class PymentType:
    HOURLY = 'hourly'
    PIECE_WORK = 'piece_work'

    CHOICES = (
        (HOURLY, 'Soatbay'),
        (PIECE_WORK, 'Ishbay'),
    )
class ReserveStatus:
    TRAINING = 'training'
    COMPLETED = 'completed'

    CHOICES = (
        (TRAINING, 'Sinove jarayonida'),
        (COMPLETED, 'Sinov tugatilgan'),
    )
