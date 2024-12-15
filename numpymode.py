import numpy as np

# Diskda saqlanadigan massivni yaratish
a = np.memmap('large_array.dat', dtype='float64', mode='w+', shape=(1_000_000_000_000_000_000_000_000,))

# Massivga ma'lumotlarni yozish (bu misolda biz faqat massivga raqamlar yozmoqdamiz)
a[:] = np.arange(1_000_000_000_000_000_000_000_000, dtype=np.float64)

# Diskda saqlangan massiv bilan ishlash
result = np.sum(a)
print(result)
