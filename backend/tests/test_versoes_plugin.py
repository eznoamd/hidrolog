"""Versões de plugin: o que acontece quando uma versão nova chega com
problema (migração que falha, revisão renomeada ou editada, pacote errado do
GitHub, ordem de versões, ficha, módulos que colidem, recarga no mesmo processo)."""

import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from app import servico
from app.nucleo import gerenciador, modelos, plugins
from app.nucleo.erros import ErroServico

from .conftest import SENHA, config_teste
from .test_gerenciador import (  # noqa: F401
    TERMOMETRO, _auditoria, _copia_termometro, _instalar, _reabrir, _zip_de, app_dados)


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


# ------------------------------------------------------------------ tarefa 4

REPO = "https://github.com/laboratorio/plugin-termometro"
API = "https://api.github.com/repos/laboratorio/plugin-termometro/releases/tags/v0.1.0"
DOWNLOAD = f"{REPO}/releases/download/v0.1.0/"
CODIGO_FONTE = f"{REPO}/archive/refs/tags/v0.1.0.zip"


def _github_falso(release, arquivos: dict):
    """Um downloader no lugar da rede: a API devolve `release` (None = 404) e
    cada URL de `arquivos` devolve os bytes dela."""
    pedidos = []

    def baixar(url):
        pedidos.append(url)
        if url == API:
            if release is None:
                raise ErroServico(f"nao foi possivel baixar {url} (HTTP Error 404: Not Found)")
            return json.dumps(release).encode()
        return arquivos[url]

    return baixar, pedidos


def test_github_instala_o_zip_da_release(app_dados, tmp_path):
    """Com o pacote anexado à release, é ele que entra (com a biblioteca
    embutida), não um .zip qualquer da release nem o código-fonte; a URL
    baixada fica no pacote, no plugins.json, no plugin_instalado e na auditoria."""
    pasta, master = app_dados
    com_lib = _copia_termometro(tmp_path / "pacote", embutidos=["leitor_termometro"])
    (com_lib / "leitor_termometro").mkdir()
    (com_lib / "leitor_termometro" / "__init__.py").write_text("")
    fonte = _copia_termometro(tmp_path / "fonte", embutidos=["leitor_termometro"])   # sem a biblioteca
    documentacao = tmp_path / "doc"
    documentacao.mkdir()
    (documentacao / "LEIA-ME.txt").write_text("manual")
    release = {"assets": [
        {"name": "manual.zip", "browser_download_url": DOWNLOAD + "manual.zip"},
        {"name": "outro.zip", "browser_download_url": "https://exemplo.com/outro.zip"},
        {"name": "plugin-termometro-0.1.0.zip", "browser_download_url": DOWNLOAD + "plugin-termometro-0.1.0.zip"},
    ]}
    baixar, pedidos = _github_falso(release, {
        DOWNLOAD + "manual.zip": _zip_de(documentacao),
        DOWNLOAD + "plugin-termometro-0.1.0.zip": _zip_de(com_lib, "plugin-termometro-0.1.0/"),
        CODIGO_FONTE: _zip_de(fonte, "plugin-termometro-0.1.0/")})

    pacote = servico.preparar_plugin(master, "github", url=REPO, tag="v0.1.0", baixar=baixar)
    assert pacote.url_pacote == DOWNLOAD + "plugin-termometro-0.1.0.zip"
    assert pacote.avisos == [] and pacote.embutidos == ["leitor_termometro"]
    assert "https://exemplo.com/outro.zip" not in pedidos and CODIGO_FONTE not in pedidos
    servico.instalar_plugin(master, pacote.token, SENHA)
    instalada = pasta / "plugins" / "termometro" / "0.1.0"
    assert (instalada / "leitor_termometro" / "__init__.py").is_file()
    assert json.loads((pasta / "plugins" / "plugins.json").read_text())["plugins"]["termometro"]["url_pacote"] \
        == pacote.url_pacote
    with sqlite3.connect(pasta / "hidrolog.db") as con:
        assert con.execute("select url_pacote from plugin_instalado where codigo='termometro'").fetchone()[0] \
            == pacote.url_pacote
    assert any(pacote.url_pacote in (a.detalhes or "") for a in servico.listar_auditoria_plugins(master))


@pytest.mark.parametrize("release", [None, {"assets": []},
                                     {"assets": [{"name": "notas.zip", "browser_download_url": DOWNLOAD + "notas.zip"}]}])
def test_github_sem_o_zip_usa_o_codigo_fonte_com_aviso(app_dados, tmp_path, release):
    """Sem release, sem anexo ou com um anexo que não é o pacote: o código-fonte
    da tag, com o aviso na confirmação."""
    _pasta, master = app_dados
    notas = tmp_path / "notas"
    notas.mkdir()
    (notas / "notas.txt").write_text("")
    baixar, _pedidos = _github_falso(release, {DOWNLOAD + "notas.zip": _zip_de(notas),
                                               CODIGO_FONTE: _zip_de(TERMOMETRO, "plugin-termometro-0.1.0/")})
    pacote = servico.preparar_plugin(master, "github", url=REPO, tag="v0.1.0", baixar=baixar)
    assert pacote.url_pacote == CODIGO_FONTE
    assert len(pacote.avisos) == 1 and "codigo-fonte da tag" in pacote.avisos[0]
    servico.cancelar_plugin(master, pacote.token)


def test_embutida_ausente_e_recusada(app_dados, tmp_path):
    """O manifesto declara uma biblioteca embutida que o pacote não traz (o
    código-fonte da tag no lugar do .zip da release): recusado no preparar."""
    _pasta, master = app_dados
    sem = _copia_termometro(tmp_path / "sem", embutidos=["parsivelreader"])
    with pytest.raises(ErroServico, match="parsivelreader") as erro:
        servico.preparar_plugin(master, "pasta", sem)
    assert ".zip" in str(erro.value)
    com = _copia_termometro(tmp_path / "com", embutidos=["parsivelreader"])
    (com / "parsivelreader.py").write_text("")          # um módulo de arquivo único também vale
    servico.cancelar_plugin(master, servico.preparar_plugin(master, "pasta", com).token)


def test_manifesto_sem_embutidos_continua_valido():
    """O campo é opcional: um manifesto sem ele lê como tupla vazia."""
    assert plugins.ler_manifesto(TERMOMETRO).embutidos == ()


# ------------------------------------------------------------------ versão nova do app

def test_versao_nova_do_app_faz_backup_antes_de_migrar_o_nucleo(app_dados):
    """Um banco de uma versão anterior do app (sem a nucleo_0005) é copiado
    antes de a migração do núcleo rodar, e a migração fica na auditoria."""
    pasta, master = app_dados
    servico.encerrar()
    with sqlite3.connect(pasta / "hidrolog.db") as con:          # o banco como a versão anterior deixou
        con.execute("ALTER TABLE plugin_instalado DROP COLUMN url_pacote")
        con.execute("UPDATE alembic_version SET version_num = 'nucleo_0004' WHERE version_num = 'nucleo_0005'")
    banco = servico.iniciar(config=config_teste(f"sqlite:///{pasta / 'hidrolog.db'}", diretorio_dados=pasta))
    assert len(banco.backups) == 1 and "nucleo_0005" in banco.backups[0].name
    with sqlite3.connect(banco.backups[0]) as copia:
        colunas = [c[1] for c in copia.execute("PRAGMA table_info(plugin_instalado)")]
    assert "url_pacote" not in colunas                            # a cópia é de antes da migração
    assert "nucleo_0005" in _revisoes_no_banco(pasta)
    assert ("migrar", "ok") in _auditoria(master)


# ------------------------------------------------------------------ tarefa 5

def test_ordem_das_versoes_guardadas(app_dados):
    """Pré-lançamento antes da final, .N extra depois, sem TypeError ao misturar
    os formatos; um nome fora do padrão vai para o fim."""
    pasta, _master = app_dados
    for versao in ("1.0.0", "1.0.0-rc1", "1.0.0.1", "0.9.0", "1.0.0-rc.2", "1.0.0+build5", "10.0.0", "velha"):
        (pasta / "plugins" / "termometro" / versao).mkdir(parents=True)
    assert gerenciador.versoes_guardadas("termometro") == [
        "0.9.0", "1.0.0-rc.2", "1.0.0-rc1", "1.0.0", "1.0.0+build5", "1.0.0.1", "10.0.0", "velha"]


def test_downgrade_gera_aviso(app_dados, tmp_path):
    """Importar uma versão mais antiga que a ativa (sem migração nova no meio)
    passa, mas com o aviso de preferir voltar versão."""
    _pasta, master = app_dados
    _instalar(master, _copia_termometro(tmp_path / "v5", versao="0.5.0"))
    pacote = servico.preparar_plugin(master, "pasta", _copia_termometro(tmp_path / "v4", versao="0.4.0"))
    assert any("mais antiga" in a and "voltar versao" in a for a in pacote.avisos)
    servico.cancelar_plugin(master, pacote.token)
    pacote = servico.preparar_plugin(master, "pasta", _copia_termometro(tmp_path / "v6", versao="0.6.0"))
    assert pacote.avisos == []
    servico.cancelar_plugin(master, pacote.token)


# ------------------------------------------------------------------ tarefa 6

def _equipamento_com_ficha(codigo: str, versao_ficha: int) -> None:
    from datetime import datetime

    with servico.banco().sessao() as sessao:
        if sessao.get(modelos.TipoSensor, codigo) is None:
            sessao.add(modelos.TipoSensor(codigo=codigo, nome=codigo))
            sessao.flush()
        sessao.add(modelos.Equipamento(tipo_sensor=codigo, nome=f"{codigo}-{versao_ficha}", criado_em=datetime.now(),
                                       atributos={}, versao_ficha=versao_ficha))


def test_voltar_versao_para_ficha_menor_e_recusado(app_dados, tmp_path):
    """A 0.2.0 está na ficha 2 (declarada no manifesto); os equipamentos já
    foram para ela. Voltar para a 0.1.0 (ficha 1) é recusado; para uma 0.1.5
    sem o campo no manifesto, mas com VERSAO_FICHA = 2 no código, é aceito."""
    _pasta, master = app_dados
    _instalar(master, TERMOMETRO)
    ficha2 = _copia_termometro(tmp_path / "v15", versao="0.1.5")
    with open(ficha2 / "hidrolog_termometro" / "__init__.py", "a") as f:
        f.write("\nVERSAO_FICHA = 2\n")
    _instalar(master, ficha2)
    _instalar(master, _copia_termometro(tmp_path / "v2", versao="0.2.0", versao_ficha=2))
    _equipamento_com_ficha("termometro", 2)
    with pytest.raises(ErroServico, match="ficha 2") as erro:
        servico.voltar_versao_plugin(master, "termometro", "0.1.0", SENHA)
    assert "restaure o backup" in str(erro.value)
    servico.voltar_versao_plugin(master, "termometro", "0.1.5", SENHA)


def test_excecao_na_ficha_nao_derruba_o_app(master, cadastro, monkeypatch):
    """migrar_atributos que levanta exceção: o app abre, há backup antes, o
    plugin fica com falha, a ficha dos equipamentos não muda e tudo é auditado."""
    for nome in ("_registro", "_situacoes", "_migracoes_inativas"):
        monkeypatch.setattr(plugins, nome, dict(getattr(plugins, nome)))
    falso = plugins.obter("falso")
    eq = servico.criar_equipamento(cadastro, "falso", "F1")
    assert eq.versao_ficha == falso.versao_ficha

    def quebrada(atributos, versao):
        raise ValueError("campo inesperado")

    plugins._registro["falso"] = replace(falso, versao_ficha=falso.versao_ficha + 1, migrar_atributos=quebrada)
    banco = servico.iniciar(config=servico.configuracao())            # reabrir não levanta
    assert plugins.talvez("falso") is None
    situacao = {s.codigo: s for s in plugins.situacoes()}["falso"]
    assert situacao.estado == "com falha" and "ficha" in situacao.motivo
    copias = list(Path(banco.url.removeprefix("sqlite:///")).parent.glob("*.backup-*-antes-ficha-falso*"))
    assert len(copias) == 1
    assert servico.obter_equipamento(cadastro, eq.id).versao_ficha == falso.versao_ficha
    auditoria = _auditoria(master)
    assert ("migrar", "ok") in auditoria and ("migrar", "erro") in auditoria


def test_ficha_mais_nova_que_a_do_plugin_vira_aviso(master, cadastro, monkeypatch):
    for nome in ("_registro", "_situacoes", "_migracoes_inativas"):
        monkeypatch.setattr(plugins, nome, dict(getattr(plugins, nome)))
    falso = plugins.obter("falso")
    servico.criar_equipamento(cadastro, "falso", "F1")
    plugins._registro["falso"] = replace(falso, versao_ficha=falso.versao_ficha - 1 or 0)
    servico.migrar_atributos()
    situacao = {s.codigo: s for s in plugins.situacoes()}["falso"]
    assert situacao.estado == "ativo" and "mais nova" in situacao.motivo


def test_manifesto_versao_ficha():
    from hidrolog_nucleo.plugin import ErroManifesto, Manifesto

    base = dict(codigo="x_1", nome="X", versao="1.0.0", contrato="1.x", modulo="x")
    assert Manifesto.de_dict(base).versao_ficha is None
    assert Manifesto.de_dict(dict(base, versao_ficha=3)).versao_ficha == 3
    for invalida in (0, "2", True):
        with pytest.raises(ErroManifesto, match="versao_ficha"):
            Manifesto.de_dict(dict(base, versao_ficha=invalida))


# ------------------------------------------------------------------ tarefa 7

def _com_biblioteca(pasta: Path, nome: str) -> Path:
    (pasta / nome).mkdir()
    (pasta / nome / "__init__.py").write_text("")
    return pasta


def _outro_plugin(destino: Path, codigo: str) -> Path:
    """Uma cópia do termômetro com outro código e outro módulo."""
    pasta = _copia_termometro(destino, codigo=codigo, nome="Outro sensor", modulo=f"hidrolog_{codigo}")
    (pasta / "hidrolog_termometro").rename(pasta / f"hidrolog_{codigo}")
    return pasta


def test_biblioteca_que_o_app_ja_tem_e_recusada(app_dados, tmp_path):
    _pasta, master = app_dados
    pacote = _com_biblioteca(_copia_termometro(tmp_path / "p"), "sqlalchemy")
    with pytest.raises(ErroServico, match="sqlalchemy") as erro:
        servico.preparar_plugin(master, "pasta", pacote)
    assert "_vendor" in str(erro.value)


def test_mesma_biblioteca_em_dois_plugins_e_recusada(app_dados, tmp_path, monkeypatch):
    """O segundo plugin com a mesma biblioteca de topo é recusado, com o nome do
    primeiro; uma versão nova do mesmo plugin com a mesma biblioteca passa,
    mesmo com a versão ativa no caminho de importação (como no app aberto)."""
    pasta, master = app_dados
    _instalar(master, _com_biblioteca(_copia_termometro(tmp_path / "t"), "leitor_comum"))
    outro = _com_biblioteca(_outro_plugin(tmp_path / "o", "pluviometro"), "leitor_comum")
    with pytest.raises(ErroServico, match="leitor_comum") as erro:
        servico.preparar_plugin(master, "pasta", outro)
    assert "Termômetro de exemplo (termometro)" in str(erro.value)

    monkeypatch.syspath_prepend(str(pasta / "plugins" / "termometro" / "0.1.0"))
    nova = _com_biblioteca(_copia_termometro(tmp_path / "t2", versao="0.2.0"), "leitor_comum")
    servico.cancelar_plugin(master, servico.preparar_plugin(master, "pasta", nova).token)


def test_pasta_solta_no_diretorio_atual_nao_conta(app_dados, tmp_path, monkeypatch):
    """Uma pasta sem __init__.py com o nome da biblioteca no diretório atual
    (namespace package) não é uma biblioteca do app."""
    _pasta, master = app_dados
    solta = tmp_path / "solta"
    (solta / "leitor_solto").mkdir(parents=True)
    monkeypatch.syspath_prepend(str(solta))
    pacote = _com_biblioteca(_copia_termometro(tmp_path / "p"), "leitor_solto")
    servico.cancelar_plugin(master, servico.preparar_plugin(master, "pasta", pacote).token)


# ------------------------------------------------------------------ tarefa 8

def test_recarga_no_mesmo_processo_usa_a_pasta_nova(app_dados, tmp_path):
    """Com a 0.1.0 carregada neste processo, instalar a 0.2.0 e recarregar
    importa o código da pasta da 0.2.0, não o que já estava no sys.modules."""
    import sys

    pasta, master = app_dados
    _instalar(master, TERMOMETRO)
    plugins.carregar(forcar=True)
    v1 = pasta / "plugins" / "termometro" / "0.1.0"
    assert Path(sys.modules["hidrolog_termometro"].__file__).is_relative_to(v1)
    _instalar(master, _copia_termometro(tmp_path / "v2", versao="0.2.0"))
    plugins.carregar(forcar=True)
    v2 = pasta / "plugins" / "termometro" / "0.2.0"
    assert Path(sys.modules["hidrolog_termometro"].__file__).is_relative_to(v2)
    assert plugins.obter("termometro").manifesto.versao == "0.2.0"
    assert str(v1) not in sys.path and str(v2) in sys.path
