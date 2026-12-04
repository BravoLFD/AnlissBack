import math


def calcular_paginas(total: int, tamano_pagina: int) -> int:
    if tamano_pagina <= 0:
        return 0
    return max(1, math.ceil(total / tamano_pagina)) if total else 0
