"""Nome de objetos renomeados por conflito (CLAUDE.md §6, decisão do usuário de 03/12/2026).

Objeto com o mesmo nome de outro e definição diferente recebe NOME_DEVICEGROUP, com o
Device Group de origem, qualquer que seja o tipo (SVC-APP-UDP-1494_Filial_A). O valor
do objeto nunca muda. Cada Device Group ganha o próprio objeto, mesmo que outro DG tenha
uma cópia de mesmo valor. Cópias sem conflito (definição idêntica) não são renomeadas.

O nome é determinístico. Se o resultado tiver caractere fora do conjunto aceito
(letras, números, espaço, hífen, underscore e ponto) ou passar do limite de
caracteres, nada é truncado: o planejador marca o objeto como PENDING_DECISION
para nome manual.
"""

from __future__ import annotations

import re

VALID_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]*$")


def conflict_name(name: str, scope: str) -> str:
    return f"{name}_{scope}"


def valid_name(name: str) -> bool:
    return bool(VALID_NAME.fullmatch(name))
