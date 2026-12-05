from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy.orm import Session

from aplicacion.esquemas.comunes import Pagina
from aplicacion.esquemas.multimedia import (
    ImagenProductoActualizar,
    ImagenProductoCrear,
    ImagenProductoSalida,
    RecursoMultimediaSalida,
)
from aplicacion.modelos.enumeraciones import TipoRecurso
from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.servicios.servicio_multimedia import ServicioMultimedia

router = APIRouter(prefix="/multimedia", tags=["Recursos multimedia"])


@router.get("", response_model=Pagina[RecursoMultimediaSalida])
def listar_recursos(
    tipo_recurso: TipoRecurso | None = None,
    carpeta: str | None = Query(default=None, max_length=80),
    busqueda: str | None = Query(default=None, max_length=120),
    pagina: int = Query(default=1, ge=1),
    tamano_pagina: int = Query(default=24, ge=1, le=100),
    bd: Session = Depends(obtener_bd),
):
    return ServicioMultimedia(bd).listar(
        tipo_recurso=tipo_recurso.value if tipo_recurso else None,
        carpeta=carpeta,
        busqueda=busqueda,
        pagina=pagina,
        tamano_pagina=tamano_pagina,
    )


@router.post("/subir", response_model=RecursoMultimediaSalida, status_code=201)
def subir_recurso(
    archivo: UploadFile = File(...),
    tipo_recurso: TipoRecurso = Form(...),
    carpeta: str = Form(default="general"),
    texto_alternativo: str | None = Form(default=None),
    bd: Session = Depends(obtener_bd),
):
    """Sube una imagen o video a Cloudinary y guarda sus metadatos.

    Responde 503 si las credenciales de Cloudinary no están configuradas.
    """
    return ServicioMultimedia(bd).subir(
        archivo=archivo,
        tipo_recurso=tipo_recurso.value,
        carpeta=carpeta,
        texto_alternativo=texto_alternativo,
    )


@router.get(
    "/imagenes-producto", response_model=list[ImagenProductoSalida]
)
def listar_imagenes_producto(
    modelo_id: int | None = Query(default=None, gt=0),
    bd: Session = Depends(obtener_bd),
):
    return ServicioMultimedia(bd).listar_imagenes_producto(modelo_id)


@router.post(
    "/imagenes-producto", response_model=ImagenProductoSalida, status_code=201
)
def asociar_imagen_producto(
    datos: ImagenProductoCrear, bd: Session = Depends(obtener_bd)
):
    """Asigna una foto de la biblioteca a un producto y, opcionalmente, a un color."""
    return ServicioMultimedia(bd).agregar_imagen_producto(datos)


@router.patch(
    "/imagenes-producto/{imagen_id}", response_model=ImagenProductoSalida
)
def actualizar_imagen_producto(
    imagen_id: int, datos: ImagenProductoActualizar, bd: Session = Depends(obtener_bd)
):
    """Cambia el color, la posición o la foto principal."""
    return ServicioMultimedia(bd).actualizar_imagen_producto(imagen_id, datos)


@router.delete("/imagenes-producto/{imagen_id}", status_code=204)
def quitar_imagen_producto(imagen_id: int, bd: Session = Depends(obtener_bd)):
    ServicioMultimedia(bd).eliminar_imagen_producto(imagen_id)


@router.get("/{recurso_id}", response_model=RecursoMultimediaSalida)
def consultar_recurso(recurso_id: int, bd: Session = Depends(obtener_bd)):
    return RecursoMultimediaSalida.model_validate(
        ServicioMultimedia(bd).obtener(recurso_id)
    )


@router.delete("/{recurso_id}", status_code=204)
def eliminar_recurso(recurso_id: int, bd: Session = Depends(obtener_bd)):
    ServicioMultimedia(bd).eliminar(recurso_id)
