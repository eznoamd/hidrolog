"""Versões de plugin: o que acontece quando uma versão nova chega com
problema (migração que falha, revisão renomeada ou editada, pacote errado do
GitHub, ordem de versões, ficha, módulos que colidem, recarga no mesmo processo)."""

import sqlite3
from pathlib import Path

import pytest

from app import servico
from app.nucleo.erros import ErroServico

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


# ------------------------------------------------------------------ tarefa 2

def test_revisao_renomeada_e_recusada_no_preparar(app_dados, tmp_path):
    """Uma versão nova que troca o revision da 0001 é recusada antes de instalar."""
    _pasta, master = app_dados
    _instalar(master, TERMOMETRO)
    v2 = _copia_termometro(tmp_path / "v2", versao="0.2.0")
    migracao = v2 / "hidrolog_termometro" / "migracoes" / "termometro_0001_inicial.py"
    migracao.write_text(migracao.read_text().replace('revision = "termometro_0001"', 'revision = "t0001"'))
    with pytest.raises(ErroServico, match="termometro_0001") as erro:
        servico.preparar_plugin(master, "pasta", v2)
    assert "voltar versão" in str(erro.value)
    assert ("importar", "recusado") in _auditoria(master)


def test_versao_sem_as_migracoes_da_ativa_e_recusada(app_dados, tmp_path):
    """Importar como atualização uma versão que não conhece a 0002 da ativa (ex.:
    uma mais antiga) é recusado: as revisões do banco sumiriam."""
    _pasta, master = app_dados
    v2 = _copia_termometro(tmp_path / "v2", versao="0.2.0")
    _migracao(v2, "termometro_0002", "termometro_0002", "termometro_0001",
              '    op.add_column("termometro_leitura", sa.Column("umidade", sa.Float(), nullable=True))')
    _instalar(master, v2)
    antiga = _copia_termometro(tmp_path / "antiga", versao="0.1.5")
    with pytest.raises(ErroServico, match="termometro_0002"):
        servico.preparar_plugin(master, "pasta", antiga)


# ------------------------------------------------------------------ tarefa 3

def test_migracao_publicada_editada_e_recusada(app_dados, tmp_path):
    """Uma coluna nova dentro da 0001 já publicada é recusada; a mesma 0001 só
    com fins de linha do Windows (e espaços no fim) é aceita."""
    _pasta, master = app_dados
    _instalar(master, TERMOMETRO)
    editada = _copia_termometro(tmp_path / "editada", versao="0.2.0")
    migracao = editada / "hidrolog_termometro" / "migracoes" / "termometro_0001_inicial.py"
    migracao.write_text(migracao.read_text().replace(
        'sa.Column("temperatura"', 'sa.Column("umidade", sa.Float(), nullable=True),\n        sa.Column("temperatura"'))
    with pytest.raises(ErroServico, match="termometro_0001") as erro:
        servico.preparar_plugin(master, "pasta", editada)
    assert "migração nova" in str(erro.value)

    windows = _copia_termometro(tmp_path / "windows", versao="0.2.0")
    migracao = windows / "hidrolog_termometro" / "migracoes" / "termometro_0001_inicial.py"
    migracao.write_bytes(b"".join(l.rstrip(b"\n") + b"  \r\n" for l in migracao.read_bytes().splitlines(True)))
    pacote = servico.preparar_plugin(master, "pasta", windows)
    assert pacote.atualizacao and pacote.versao_atual == "0.1.0"
    servico.cancelar_plugin(master, pacote.token)
