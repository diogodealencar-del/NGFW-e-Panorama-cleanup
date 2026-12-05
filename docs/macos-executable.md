# Panorama Cleanup para macOS

O `.dmg` traz o app **Panorama Cleanup** (interface gráfica) e o executável `panorama-cleanup`
(linha de comando). Os dois são universais: rodam em Macs com chip Apple (M1 ou mais novo) e com
processador Intel, a partir do **macOS 10.13** nos Macs Intel e do **macOS 11** nos Macs com chip
Apple (versões mínimas por arquitetura em `build-info.json`, `binaries.minimum_macos`).
Python e bibliotecas estão incluídos. A análise é local e não usa IA nem chave de API.

## Instalar

1. Abra o `.dmg` e arraste **Panorama Cleanup** para a pasta **Aplicativos**.
2. O app **não é assinado com Developer ID nem notarizado pela Apple**. Na primeira abertura o
   macOS o bloqueia. Para liberar:
   - abra o app uma vez (ele será bloqueado);
   - vá em **Ajustes do Sistema > Privacidade e Segurança**, role até a mensagem sobre o
     Panorama Cleanup e clique em **Abrir Mesmo Assim**; confirme com a senha.

   Alternativa pelo Terminal, depois de copiar o app para Aplicativos:

   ```sh
   xattr -dr com.apple.quarantine "/Applications/Panorama Cleanup.app"
   ```

3. Confira a integridade do download com o `SHA256SUMS.txt` publicado junto do `.dmg`:
   `shasum -a 256 PanoramaCleanup-v<versão>-macos-universal.dmg`.

## Interface

Crie um projeto com o backup completo do Panorama (**Novo projeto / selecionar XML**). O backup é
copiado para a pasta do projeto e o original nunca é alterado. Execute as etapas uma por vez e
revise os relatórios entre elas. **Tags são sempre preservadas** na limpeza.

A etapa **Gerar comandos** exige o guia oficial de CLI da versão PAN-OS do backup, importado pelo
botão **Importar guia CLI** (o guia é fornecido pelo usuário), e usa o `bash` do sistema para
conferir a sintaxe do script gerado.

O botão **Comparar XMLs** gera uma planilha com as diferenças entre dois XMLs e, opcionalmente,
cruza as regras de Security com um CSV de **Monitor > Logs > Traffic**. A ausência de registros
depende da cobertura e dos filtros da exportação e não comprova ausência de uso.

A coluna **Valores efetivos** aponta regras cujo IP, porta ou application mudou em algum Device
Group, mesmo com a regra "Igual" no XML. Referências sem valor no XML (EDL, região customizada, objeto ausente, ciclo), filtro alterado de
grupo dinâmico, precedência de ancestrais e hierarquia incompleta aparecem como **não verificado**
(nos dois últimos, a diferença é só aparente). Applications customizadas são comparadas pela definição:
a troca entre duas de definição idêntica não aparece. Ela não cobre profiles, tags,
schedules, categorias de URL nem a lista de firewalls. Vínculo de log só pelo nome aparece como **inferido**: serial, vsys e filtro de destino da regra são
conferidos com os Device Groups quando suficientes (só um vsys no formato `vsysN` exclui uma regra), mas uma regra local de mesmo nome não é distinguível.

Os testes não cobrem um fonte editado e revertido durante o empacotamento: não altere o clone
enquanto o build roda.

Com duas janelas no mesmo projeto, uma execução cuja aprovação ficou superada para antes de gerar
arquivos, e o resultado de uma execução é descartado se a outra reexecutou a
mesma etapa ou uma anterior. Duas limitações: se a outra janela agir com a etapa já em andamento, os
arquivos são gerados e o resultado é descartado; e duas comparações salvas no mesmo arquivo novo
sobrescrevem uma à outra, valendo a última.

**Implantação:** siga o roteiro gerado (`00-LEIA-ME.md` e `70-importacao-xml-final.md`). A
importação do XML final em produção é condicionada a ensaio aprovado no laboratório; a ferramenta
nunca faz commit nem push.

## Linha de comando

```sh
cp /Volumes/"Panorama Cleanup"*/panorama-cleanup ~/bin/      # ou outra pasta do PATH
xattr -d com.apple.quarantine ~/bin/panorama-cleanup          # executável não notarizado
panorama-cleanup --version
panorama-cleanup --workdir ~/panorama-trabalho/<cliente> inventory --input <backup>.xml
```

Sem `--workdir`, a pasta de trabalho é a pasta atual do terminal. Os demais argumentos são os do
README do projeto.

## Compilar

No macOS, com o Python **universal2** do python.org (3.10 ou mais novo) instalado:

```sh
PY=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12
$PY -m venv .build/macos/venv
.build/macos/venv/bin/pip install --upgrade pip
.build/macos/venv/bin/pip download --only-binary=:all: --platform macosx_11_0_universal2 \
    --python-version 3.12 --no-deps -d .build/macos/wheels "lxml>=5.0"
.build/macos/venv/bin/pip install .build/macos/wheels/lxml-*.whl "openpyxl>=3.1" "defusedxml>=0.7" \
    "pytest>=8.0" "pyinstaller>=6.16,<7"
.build/macos/venv/bin/python scripts/build_macos.py
```

O `lxml` precisa ser a wheel `universal2` (o `pip` escolheria a de arm64). O script roda a suíte de
testes, compila com `--target-architecture universal2`, confere que todo binário tem `arm64` e
`x86_64`, verifica a assinatura ad-hoc e executa o fluxo completo pelo pacote (abertura da
interface, etapas 2 a 8, comparação com CSV de tráfego e CLI), também na fatia `x86_64` pelo
Rosetta quando disponível. O resultado fica em `dist/macos/`: o `.dmg`, `build-info.json` (commit,
árvore com alterações não commitadas, versões, testes, arquiteturas e versão mínima do macOS) e
`SHA256SUMS.txt`. `--skip-tests` só vale se o relatório de testes for da mesma árvore de fontes,
mesmo Python e mesmos pacotes; caso contrário o build é recusado.
