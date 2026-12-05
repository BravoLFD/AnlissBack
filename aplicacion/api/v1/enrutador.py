from fastapi import APIRouter, Depends

from aplicacion.api.v1.autenticacion import router as autenticacion_router
from aplicacion.api.v1.categorias import router as categorias_router
from aplicacion.api.v1.clientes import router as clientes_router
from aplicacion.api.v1.estadisticas import router as estadisticas_router
from aplicacion.api.v1.inventario import router as inventario_router
from aplicacion.api.v1.modelos import router as modelos_router
from aplicacion.api.v1.multimedia import router as multimedia_router
from aplicacion.api.v1.productos import router as productos_router
from aplicacion.api.v1.publicacion import router as publicacion_router
from aplicacion.api.v1.tienda import router as tienda_router
from aplicacion.api.v1.ventas import router as ventas_router
from aplicacion.nucleo.autenticacion import administrador_autenticado

api_router = APIRouter()

# Rutas públicas: la gestión de la sesión administrativa y el registro de
# pedidos «pendientes» de la tienda. El catálogo no sale de aquí: la tienda lee
# el archivo estático que genera «Publicar catálogo».
api_router.include_router(autenticacion_router)
api_router.include_router(tienda_router)

DEPENDENCIAS_PRIVADAS = [Depends(administrador_autenticado)]
for router_protegido in (
    modelos_router,
    productos_router,
    categorias_router,
    inventario_router,
    ventas_router,
    clientes_router,
    estadisticas_router,
    multimedia_router,
    publicacion_router,
):
    api_router.include_router(router_protegido, dependencies=DEPENDENCIAS_PRIVADAS)
