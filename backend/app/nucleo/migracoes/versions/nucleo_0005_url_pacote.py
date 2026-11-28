"""nucleo: plugin_instalado.url_pacote (o que foi baixado do GitHub)

Revision ID: nucleo_0005
Revises: nucleo_0004
Create Date: 2026-11-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "nucleo_0005"
down_revision: Union[str, Sequence[str], None] = "nucleo_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("plugin_instalado") as tabela:
        tabela.add_column(sa.Column("url_pacote", sa.Text(), nullable=True,
                                    comment="github: o que foi baixado (anexo .zip da release ou codigo-fonte da tag)"))


def downgrade() -> None:
    with op.batch_alter_table("plugin_instalado") as tabela:
        tabela.drop_column("url_pacote")
