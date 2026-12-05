"""Catálogo con variantes por SKU, fotos por color y pedidos con estados.

- Nueva tabla ``modelos_producto``: el producto que ve el cliente.
- ``productos`` pasa a ser la variante: SKU, color, material y estilo. Los
  textos de presentación (resumen, descripción…) se mueven al modelo y se
  eliminan las columnas de «grupo/opción», que quedan migradas.
- ``imagenes_producto`` cuelga del modelo y puede llevar un color.
- ``ventas`` usa los estados pendiente, confirmado, enviado y cancelado
  (registrada → confirmado, anulada → cancelado).

En SQLite (solo desarrollo) no se reconstruyen tablas con datos: reconstruir
``ventas`` o ``productos`` con las claves foráneas activas borraría en cascada
detalles e inventario. Se usan ``ALTER TABLE`` directos y, para la regla CHECK
de ``ventas``, el procedimiento de ``writable_schema`` que documenta SQLite
para cambios que no alteran el formato en disco.

Revision ID: d5e9f2b3a7c1
Revises: c4d8e1a2f6b5
"""

import re
import unicodedata
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d5e9f2b3a7c1"
down_revision: Union[str, None] = "c4d8e1a2f6b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNAS_LEGADAS = (
    "grupo",
    "opcion",
    "resumen",
    "descripcion",
    "caracteristicas",
    "insignia",
    "nota_stock",
)
CHECK_VIEJO = "estado IN ('registrada', 'anulada')"
CHECK_NUEVO = "estado IN ('pendiente', 'confirmado', 'enviado', 'cancelado')"


def _slug(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", sin_tildes.lower()).strip("-")[:110] or "producto"


def _unico(base: str, usados: set[str], limite: int) -> str:
    candidato, n = base[:limite], 2
    while candidato in usados:
        sufijo = f"-{n}"
        candidato = f"{base[: limite - len(sufijo)]}{sufijo}"
        n += 1
    usados.add(candidato)
    return candidato


def _es_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def upgrade() -> None:
    bind = op.get_bind()
    sqlite = _es_sqlite()

    # 1. Modelos (producto que ve el cliente) ------------------------------
    op.create_table(
        "modelos_producto",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("nombre", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("resumen", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("descripcion", sa.Text(), nullable=False, server_default=""),
        sa.Column("caracteristicas", sa.Text(), nullable=False, server_default=""),
        sa.Column("insignia", sa.String(length=40), nullable=True),
        sa.Column("orden", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("categoria_id", sa.Integer(), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["categoria_id"], ["categorias.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug", name="uq_modelos_producto_slug"),
    )
    op.create_index("ix_modelos_producto_categoria_id", "modelos_producto", ["categoria_id"])

    # 2. Columnas de variante en productos ---------------------------------
    if sqlite:
        op.execute(
            "ALTER TABLE productos ADD COLUMN modelo_id INTEGER "
            "REFERENCES modelos_producto (id) ON DELETE RESTRICT"
        )
    else:
        op.add_column("productos", sa.Column("modelo_id", sa.Integer(), nullable=True))
        op.create_foreign_key(
            "fk_productos_modelo_id",
            "productos",
            "modelos_producto",
            ["modelo_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    op.add_column("productos", sa.Column("sku", sa.String(length=40), nullable=True))
    op.add_column("productos", sa.Column("color", sa.String(length=60), nullable=True))
    op.add_column("productos", sa.Column("material", sa.String(length=60), nullable=True))
    op.add_column("productos", sa.Column("estilo", sa.String(length=60), nullable=True))

    # 3. Cada grupo (o producto suelto) se convierte en un modelo ----------
    productos = bind.execute(
        sa.text(
            "SELECT id, nombre, slug, resumen, descripcion, caracteristicas, insignia, "
            "grupo, opcion, orden, categoria_id, habilitado FROM productos ORDER BY orden, id"
        )
    ).mappings().all()

    modelos: dict[tuple[str, int], int] = {}
    activos: dict[int, bool] = {}
    slugs_modelo: set[str] = set()
    skus: set[str] = set()
    for p in productos:
        nombre_modelo = (p["grupo"] or p["nombre"]).strip()
        clave = (nombre_modelo.lower(), p["categoria_id"])
        if clave not in modelos:
            slug = _unico(_slug(nombre_modelo), slugs_modelo, 120)
            bind.execute(
                sa.text(
                    "INSERT INTO modelos_producto (nombre, slug, resumen, descripcion, "
                    "caracteristicas, insignia, orden, categoria_id, activo) VALUES "
                    "(:nombre, :slug, :resumen, :descripcion, :caracteristicas, :insignia, "
                    ":orden, :categoria_id, :activo)"
                ),
                {
                    "nombre": nombre_modelo,
                    "slug": slug,
                    "resumen": p["resumen"] or "",
                    "descripcion": p["descripcion"] or "",
                    "caracteristicas": p["caracteristicas"] or "",
                    "insignia": p["insignia"],
                    "orden": p["orden"] or 0,
                    "categoria_id": p["categoria_id"],
                    "activo": True,
                },
            )
            modelos[clave] = bind.execute(
                sa.text("SELECT id FROM modelos_producto WHERE slug = :slug"), {"slug": slug}
            ).scalar_one()
        modelo_id = modelos[clave]
        activos[modelo_id] = activos.get(modelo_id, False) or bool(p["habilitado"])

        estilo = p["opcion"].strip() if p["grupo"] and p["opcion"] else None
        nombre_variante = f"{nombre_modelo} · {estilo}" if estilo else p["nombre"]
        base_sku = re.sub(r"[^A-Z0-9]+", "-", (p["slug"] or str(p["id"])).upper()).strip("-")
        bind.execute(
            sa.text(
                "UPDATE productos SET modelo_id = :modelo_id, sku = :sku, estilo = :estilo, "
                "nombre = :nombre WHERE id = :id"
            ),
            {
                "modelo_id": modelo_id,
                "sku": _unico(base_sku or f"P-{p['id']}", skus, 40),
                "estilo": estilo,
                "nombre": nombre_variante[:160],
                "id": p["id"],
            },
        )
    for modelo_id, activo in activos.items():
        bind.execute(
            sa.text("UPDATE modelos_producto SET activo = :activo WHERE id = :id"),
            {"activo": activo, "id": modelo_id},
        )

    for columna in COLUMNAS_LEGADAS:
        op.execute(f"ALTER TABLE productos DROP COLUMN {columna}")
    op.create_index("uq_productos_sku", "productos", ["sku"], unique=True)
    op.create_index("ix_productos_modelo_id", "productos", ["modelo_id"])
    if not sqlite:
        op.alter_column("productos", "modelo_id", nullable=False)
        op.alter_column("productos", "sku", nullable=False)

    # 4. Fotos: del producto al modelo, con color opcional ----------------
    op.create_table(
        "imagenes_producto_nueva",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("modelo_id", sa.Integer(), nullable=False),
        sa.Column("recurso_id", sa.Integer(), nullable=False),
        sa.Column("color", sa.String(length=60), nullable=True),
        sa.Column("posicion", sa.Integer(), nullable=False),
        sa.Column("es_principal", sa.Boolean(), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["modelo_id"], ["modelos_producto.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["recurso_id"], ["recursos_multimedia.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("modelo_id", "recurso_id", name="uq_imagenes_modelo_recurso"),
    )
    # Si dos opciones de un grupo usaban la misma foto, queda una sola vez.
    op.execute(
        "INSERT INTO imagenes_producto_nueva "
        "(id, modelo_id, recurso_id, color, posicion, es_principal, creado_en) "
        "SELECT i.id, p.modelo_id, i.recurso_id, NULL, i.posicion, i.es_principal, i.creado_en "
        "FROM imagenes_producto i JOIN productos p ON p.id = i.producto_id "
        "WHERE i.id IN (SELECT MIN(i2.id) FROM imagenes_producto i2 "
        "JOIN productos p2 ON p2.id = i2.producto_id GROUP BY p2.modelo_id, i2.recurso_id)"
    )
    op.drop_table("imagenes_producto")
    op.rename_table("imagenes_producto_nueva", "imagenes_producto")
    op.create_index("ix_imagenes_modelo_posicion", "imagenes_producto", ["modelo_id", "posicion"])
    if not sqlite:
        # La secuencia del id conserva su nombre original al renombrar la tabla:
        # se ajusta para que las fotos nuevas no choquen con los id copiados.
        op.execute(
            "SELECT setval(pg_get_serial_sequence('imagenes_producto', 'id'), "
            "COALESCE((SELECT MAX(id) FROM imagenes_producto), 0) + 1, false)"
        )

    # 5. Pedidos con estados ----------------------------------------------
    op.add_column("ventas", sa.Column("confirmada_en", sa.DateTime(timezone=True), nullable=True))
    op.add_column("ventas", sa.Column("enviada_en", sa.DateTime(timezone=True), nullable=True))
    if sqlite:
        version = bind.execute(sa.text("PRAGMA schema_version")).scalar_one()
        op.execute("PRAGMA writable_schema = ON")
        bind.execute(
            sa.text(
                "UPDATE sqlite_master SET sql = replace(replace(sql, :check_viejo, :check_nuevo), "
                ":default_viejo, :default_nuevo) WHERE type = 'table' AND name = 'ventas'"
            ),
            {
                "check_viejo": CHECK_VIEJO,
                "check_nuevo": CHECK_NUEVO,
                "default_viejo": "DEFAULT 'registrada'",
                "default_nuevo": "DEFAULT 'confirmado'",
            },
        )
        op.execute(f"PRAGMA schema_version = {int(version) + 1}")
        op.execute("PRAGMA writable_schema = OFF")
    else:
        op.drop_constraint("ck_ventas_estado", "ventas", type_="check")
        op.alter_column("ventas", "estado", server_default="confirmado")
    op.execute(
        "UPDATE ventas SET estado = 'confirmado', confirmada_en = creado_en "
        "WHERE estado = 'registrada'"
    )
    op.execute("UPDATE ventas SET estado = 'cancelado' WHERE estado = 'anulada'")
    if not sqlite:
        op.create_check_constraint("ck_ventas_estado", "ventas", CHECK_NUEVO)
        # Supabase: las tablas nuevas también quedan cerradas a la API pública.
        op.execute("ALTER TABLE public.modelos_producto ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE public.imagenes_producto ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    raise NotImplementedError(
        "Esta migración reorganiza el catálogo y los estados de los pedidos. "
        "Para volver atrás, restaura el respaldo de la base de datos tomado antes de migrar."
    )
