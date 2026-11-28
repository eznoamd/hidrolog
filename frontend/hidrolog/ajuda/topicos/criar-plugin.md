# Criar um plugin (desenvolvedores)

Este tópico é um resumo para quem programa em Python. O guia completo, com código, está no
repositório do Hidrolog, junto do plugin de exemplo (`exemplos/plugin-termometro`, arquivo
`COMO-CRIAR-UM-PLUGIN.md`); o exemplo é um ponto de partida pronto para copiar.

## O que um plugin declara

| Parte | Para quê |
|---|---|
| `hidrolog-plugin.toml` | o manifesto: código, nome, versão, contrato, autor, tabelas e campos do cadastro. É lido **sem executar código**, para a tela de confirmação. |
| Tabela e migração | onde as leituras ficam no banco, com uma chave única que evita duplicatas. |
| Ingestão | `reconhecer` (olha só os nomes dos arquivos e decide se o envio é deste sensor) e `ler` (devolve uma leitura por vez). |
| Ficha | os campos do cadastro do equipamento e a validação deles. |
| Regras | as regras de qualidade e seus parâmetros ajustáveis. |
| Consultas e exportação | o que as abas leem e os formatos de arquivo. |
| Interface | as abas da página do equipamento (o único módulo que usa a interface gráfica). |

O plugin só usa o **contrato** do núcleo (`hidrolog_nucleo.plugin`). O resto do app é interno e
pode mudar entre versões.

## O que o núcleo faz por você

Abrir `.zip`, `.rar` e pastas; gravar em lotes numa transação; deduplicar; mostrar o progresso;
cancelar; rodar as regras; registrar o envio; aplicar as migrações com cópia de segurança; e
montar a página do equipamento com período e as abas comuns.

## Versões novas e migrações

Uma migração já publicada **nunca se edita nem se renomeia**: o banco reconhece cada migração
só pelo nome (`revision`) e não roda de novo uma que já aplicou. Mudanças nas tabelas vão
sempre numa migração nova, que vem depois da última. O gerenciador recusa uma versão que tire,
renomeie ou altere uma migração da versão ativa. Fins de linha do Windows não contam como
alteração.

Se uma migração falhar ao abrir o app, ela é desfeita, o banco fica como estava e o plugin
aparece **com falha**; o master pode voltar para a versão anterior na tela Plugins.

A **ficha** do equipamento também tem versão: ao mudar os campos, aumente `versao_ficha` no
`Plugin` e no manifesto (o mesmo número) e dê a função que converte os atributos antigos. A
conversão só tem ida: voltar para uma versão com ficha menor é recusado, e o caminho é restaurar
a cópia do banco feita antes da conversão.

## Testar

O **kit de conformidade** confere o plugin contra o contrato, usando a amostra de dados que vem
com ele. De dentro do repositório do plugin:

```
../hidrolog/frontend/venv/bin/python -m pytest --plugin=<codigo>
```

Quando o kit passa, empacote a pasta em `.zip` (ou publique uma tag no GitHub) e instale pelo
gerenciador (veja [Plugins de sensor](ajuda:plugins)).

## Bibliotecas embutidas e o `.zip` da release

Uma dependência em Python puro que o app não traz vai **dentro do pacote**, na raiz, ao lado do
módulo do plugin, e é declarada no manifesto em `embutidos` (ex.: `embutidos = ["leitor_x"]`).
Monte o `.zip` com essa cópia no momento da versão e **anexe-o à release** da tag no GitHub:
importando pelo GitHub, o app instala esse anexo, e não o "Source code", que não traz a
biblioteca. Um pacote sem uma biblioteca declarada em `embutidos` é recusado antes de instalar.

Uma biblioteca na raiz não pode ter o nome de um módulo que o app já tem nem de uma que outro
plugin instalado já traga: o pacote é recusado. Para não colidir com nada, prefira pôr a cópia
dentro do pacote do plugin (numa pasta `_vendor/` ao lado dos módulos dele) e importá-la com
import relativo.
