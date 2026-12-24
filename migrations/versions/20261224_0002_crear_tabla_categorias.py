"""Crear la tabla de categorías y pasar los gastos a categorías fijas (versión 2).

Pasos:
1. Crea la tabla categorias y guarda las cuatro fijas: Desayuno, Almuerzo, Cena y Antojo.
2. Cada categoría escrita a mano en los gastos que ya existen se une con la categoría
   igual (sin importar mayúsculas ni tildes) o se crea como categoría nueva.
   Por ejemplo "almuerzo" queda en Almuerzo y "comida" en una categoría nueva Comida.
3. Cambia la columna de texto gastos.categoria por gastos.categoria_id, que apunta a la tabla.

Ningún gasto se borra ni cambia de monto o fecha.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-24 16:30:00

"""
import unicodedata
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CATEGORIAS_FIJAS = ("Desayuno", "Almuerzo", "Cena", "Antojo")


# Copias de las funciones de app/categorias.py. Una migración no debe importar el código
# de la app: si esas funciones cambian después, esta migración tiene que seguir igual.
def normalizar(texto: str) -> str:
    texto = " ".join(texto.split()).lower()
    letras = []
    for letra in texto:
        if letra == "ñ":
            letras.append(letra)
            continue
        descompuesta = unicodedata.normalize("NFD", letra)
        letras.append("".join(c for c in descompuesta if not unicodedata.combining(c)))
    return "".join(letras)


def formatear_nombre(texto: str) -> str:
    texto = " ".join(texto.split()).lower()
    return texto[:1].upper() + texto[1:]


def upgrade() -> None:
    categorias = op.create_table(
        "categorias",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("nombre", sa.String(length=50), nullable=False),
        sa.Column("nombre_normalizado", sa.String(length=50), nullable=False),
        sa.Column("fija", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("creada_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categorias")),
        sa.UniqueConstraint("nombre_normalizado", name=op.f("uq_categorias_nombre_normalizado")),
    )
    op.bulk_insert(
        categorias,
        [{"nombre": n, "nombre_normalizado": normalizar(n), "fija": True} for n in CATEGORIAS_FIJAS],
    )

    with op.batch_alter_table("gastos") as batch:
        batch.add_column(sa.Column("categoria_id", sa.Integer(), nullable=True))

    # Pasar cada categoría de texto a su fila en la tabla categorias.
    conexion = op.get_bind()
    ids_por_clave = {
        clave: id_
        for id_, clave in conexion.execute(sa.text("SELECT id, nombre_normalizado FROM categorias"))
    }
    textos = [fila[0] for fila in conexion.execute(sa.text("SELECT DISTINCT categoria FROM gastos"))]
    for texto in sorted(textos):
        clave = normalizar(texto)
        if clave not in ids_por_clave:
            conexion.execute(
                categorias.insert().values(nombre=formatear_nombre(texto), nombre_normalizado=clave, fija=False)
            )
            ids_por_clave[clave] = conexion.execute(
                sa.text("SELECT id FROM categorias WHERE nombre_normalizado = :clave"), {"clave": clave}
            ).scalar_one()
        conexion.execute(
            sa.text("UPDATE gastos SET categoria_id = :id WHERE categoria = :texto"),
            {"id": ids_por_clave[clave], "texto": texto},
        )

    with op.batch_alter_table("gastos") as batch:
        batch.alter_column("categoria_id", existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key(
            op.f("fk_gastos_categoria_id_categorias"),
            "categorias",
            ["categoria_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch.create_index(op.f("ix_gastos_categoria_id"), ["categoria_id"], unique=False)
        batch.drop_column("categoria")


def downgrade() -> None:
    # Vuelve a la columna de texto, con el nombre de la categoría en minúscula como en la versión 1.
    with op.batch_alter_table("gastos") as batch:
        batch.add_column(sa.Column("categoria", sa.String(length=50), nullable=True))

    conexion = op.get_bind()
    for id_, nombre in conexion.execute(sa.text("SELECT id, nombre FROM categorias")).all():
        conexion.execute(
            sa.text("UPDATE gastos SET categoria = :texto WHERE categoria_id = :id"),
            {"texto": nombre.lower(), "id": id_},
        )

    with op.batch_alter_table("gastos") as batch:
        batch.alter_column("categoria", existing_type=sa.String(length=50), nullable=False)
        batch.drop_index(op.f("ix_gastos_categoria_id"))
        batch.drop_constraint(op.f("fk_gastos_categoria_id_categorias"), type_="foreignkey")
        batch.drop_column("categoria_id")

    op.drop_table("categorias")
