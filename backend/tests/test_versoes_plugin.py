"""Versões de plugin: o que acontece quando uma versão nova chega com
problema (migração que falha, revisão renomeada ou editada, pacote errado do
GitHub, ordem de versões, ficha, módulos que colidem, recarga no mesmo processo)."""

import sqlite3
from pathlib import Path

from app import servico

from .conftest import SENHA
from .test_gerenciador import TERMOMETRO, _auditoria, _copia_termometro, _instalar, _reabrir, app_dados  # noqa: F401


def _migracao(pasta: Path, nome: str, revisao: str, anterior: str, corpo: str) -> Path:
    """Escreve uma migração do termômetro na cópia `pasta` do plugin."""
    arquivo = pasta / "hidrolog_termometro" / "migracoes" / f"{nome}.py"
    arquivo.write_text(
        f'import sqlalchemy as sa\nfrom alembic import op\n\nrevision = "{revisao}"\n'
        f'down_revision = "{anterior}"\nbranch_labels = None\ndepends_on = None\n\n\n'
        f'def upgrade():\n{corpo}\n\n\ndef downgrade():\n    pass\n')
    return arquivo


def _tabelas(pasta: Path) -> set[str]:
    with sqlite3.connect(pasta / "hidrolog.db") as con:
        return {t for (t,) in con.execute("select name from sqlite_master where type='table'")}


def _revisoes_no_banco(pasta: Path) -> set[str]:
    with sqlite3.connect(pasta / "hidrolog.db") as con:
        return {r for (r,) in con.execute("select version_num from alembic_version")}


# ------------------------------------------------------------------ tarefa 1

def test_migracao_que_falha_nao_impede_o_app_de_abrir(app_dados, tmp_path):
    """A 0.2.0 cria uma tabela e depois quebra: o app abre, o plugin fica com
    falha, a migração é desfeita por inteiro (nem a tabela nova fica) e voltar
    para a 0.1.0 reativa o plugin."""
    pasta, master = app_dados
    _instalar(master, TERMOMETRO)
    assert _reabrir(pasta)["estado"] == "ativo"
    v2 = _copia_termometro(tmp_path / "v2", versao="0.2.0")
    _migracao(v2, "termometro_0002", "termometro_0002", "termometro_0001",
              '    op.create_table("termometro_extra", sa.Column("id", sa.Integer(), primary_key=True))\n'
              '    op.execute("SELECT * FROM tabela_que_nao_existe")')
    _instalar(master, v2)

    reaberto = _reabrir(pasta)                       # não levanta: o app abre
    assert (reaberto["estado"], reaberto["versao"]) == ("com falha", "0.2.0")
    assert "desfeita" in reaberto["motivo"] and "voltar" in reaberto["motivo"]
    assert reaberto["leituras"] == 0                 # a tabela antiga está intacta
    assert "termometro_extra" not in _tabelas(pasta)
    assert "termometro_0001" in _revisoes_no_banco(pasta)
    assert "termometro_0002" not in _revisoes_no_banco(pasta)
    assert ("migrar", "erro") in _auditoria(master)

    servico.voltar_versao_plugin(master, "termometro", "0.1.0", SENHA)
    reaberto = _reabrir(pasta)
    assert (reaberto["estado"], reaberto["versao"]) == ("ativo", "0.1.0")
