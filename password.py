import pandas as pd

# Xodimlarning ismlari va raqamlarni tayyorlash
names = big_batch_employees = [
    "Ahmadbayev Ilhom mexanik", "Abdullayev Ravshan", "Aziza opa ubortsa oya", "Boyxanov Muzaffar",
    "Burxanov Ravshan", "Dadaqo'ziyev Xusniddin", "Dadaxo'jayev Dilmurod", "G'ulomjon",
    "G'ulomov Qudrat", "Habibullayev Abdullo", "Iminjonova Zebiniso", "Jo'rayeva Gulnoza",
    "Mamadaliyev Osimxon", "Mamasharipova Rahbarxon", "Mansurov Sharifjon", "Nizomxon",
    "Nurmatova Malika", "Otamirzayeva Xusanboy", "Patxullayev Akbar Ali", "Qodirov Ikromjon",
    "Raxmatullayev Dovudxon", "Rustamov Muhammad Amin", "Sardor aka", "Sattarov Azam",
    "Saxodullayev Adxam", "Sobitxanov Adxam", "Soliyev Orifxon", "Urinbayev Nozimxon",
    "Usmonov Abdulbosit", "Xametov Rustamjon", "Xayitov Jamolxon", "Maxmudov Mirshoxid",
    "Sharofidinova Zarnigor", "Abdullayev Xasanboy", "Madiyeva Muyassar"
]

# Chiroyli raqam kombinatsiyalarini tayyorlash
phone_numbers = [f"+998{501100000 + i}" for i in range(len(names))]

# DataFrame yaratish
df = pd.DataFrame({"Ism Familiya": names, "Telefon Raqami": phone_numbers})

# Faylni saqlash
file_path = "xodimlar_telefonlari.xlsx"
df.to_excel(file_path, index=False)

#
# @not_bezdelnik
# +998949995327
# shahzodbek