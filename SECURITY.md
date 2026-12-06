# Política de segurança

Esta ferramenta lê backups XML do Panorama e gera um plano e comandos de alteração. Ela **não acessa o Panorama**, não faz commit nem push, e nunca altera o XML original. Mesmo assim, um defeito pode produzir um plano ou uma validação errados, e a implantação em produção é feita por quem usa a ferramenta.

## Como relatar uma vulnerabilidade

Não abra uma issue pública. Use o relato privado do GitHub:
<https://github.com/diogodealencar-del/NGFW-e-Panorama-cleanup/security/advisories/new>

Descreva o problema, a versão (`panorama-cleanup --version`) e como reproduzir **com dados fictícios**. Não anexe backups, relatórios nem logs de um ambiente real.

## O que consideramos vulnerabilidade

- Leitura de XML que aceite entidades externas, DTD ou outra construção insegura.
- Gravação fora das pastas de trabalho, ou sobre o arquivo de entrada ou sobre o backup original.
- Validação que **aprova** um XML que exclui objeto em uso, quebra referência, altera o valor efetivo visto por um firewall ou altera uma regra.
- Vazamento de chave de API, senha ou dado de configuração em relatório, log ou comando gerado.
- Script gerado que envie algo ao Panorama sem a aprovação documentada.

## Limites conhecidos (não são vulnerabilidades)

- A XML API foi homologada num Panorama de laboratório com PAN-OS 11.1. Os comandos CLI, a importação do XML final, ambientes multi-vsys e Windows e Linux **não foram homologados**; cada documento diz o que foi executado.
- Uso fora do backup (configuração local dos firewalls, scripts, integrações) não é visível para a ferramenta. A conferência das exclusões é do operador.

## Versões suportadas

Apenas a última versão publicada recebe correções.
