#!/usr/bin/env python3
"""
Orquestrador interativo para refatoração acadêmica com OpenCode Desktop.

Lê ocorrências Pylint (R0915, R0902, R0912), guia o fluxo Plan → Build no
OpenCode e gera automaticamente a Seção 3 do relatório final.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Configuração (ajuste conforme seu projeto)
# ---------------------------------------------------------------------------
REFACTOR_JSON = "pylint_refactor_antes.json"
RAW_JSON_FALLBACK = "pylint_raw_antes.json"
RAW_JSON_ALT_DIRS = ("metrics-before-pylint",)
STATE_FILE = "orquestrador_estado.json"
OUTPUT_MD = "relatorio_secao_3.md"
IMAGENS_DIR = "imagens"
TARGET_SYMBOLS = (
    "too-many-statements",
    "too-many-instance-attributes",
    "too-many-branches",
)
SMELL_SECTION_ORDER = TARGET_SYMBOLS

PROMPT_TEMPLATE = """Abaixo está um problema de código identificado pelo Pylint no projeto:
{occurrence_json}
Com base nessas informações, seu objetivo é analisar o problema identificado pelo Pylint, explicar de forma clara o que ele significa e propor uma refatoração adequada para corrigir o trecho de código afetado. Por enquanto, apenas essa ocorrência deve ser refatorada."""

PLACEHOLDER_SOLUCAO = "[PREENCHER: descrever solução aplicada]"
PLACEHOLDER_ANTES = "[PREENCHER: colar trecho antes da refatoração]"
PLACEHOLDER_DEPOIS = "[PREENCHER: colar trecho depois da refatoração]"


def clear_screen() -> None:
    os.system("cls" if os.name == "nt" else "clear")


def normalize_path(path: str) -> str:
    return path.replace("\\", "/")


def find_file(name: str) -> Path | None:
    """Procura arquivo no diretório atual ou em pastas alternativas."""
    cwd = Path.cwd()
    candidates = [cwd / name]
    for alt in RAW_JSON_ALT_DIRS:
        candidates.append(cwd / alt / name)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def load_json(path: Path) -> Any:
    with path.open(encoding="utf-8-sig") as fh:
        return json.load(fh)


def extract_occurrences_from_raw(raw_data: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_data, list):
        raise ValueError(
            f"{RAW_JSON_FALLBACK} deve ser uma lista de ocorrências Pylint."
        )
    return [
        item
        for item in raw_data
        if isinstance(item, dict) and item.get("symbol") in TARGET_SYMBOLS
    ]


def load_occurrences() -> list[dict[str, Any]]:
    refactor_path = find_file(REFACTOR_JSON)
    if refactor_path is None:
        print(
            f"Erro: não encontrei '{REFACTOR_JSON}' no diretório atual "
            f"nem em {', '.join(RAW_JSON_ALT_DIRS)}.",
            file=sys.stderr,
        )
        sys.exit(1)

    refactor_data = load_json(refactor_path)

    # Formato 1: lista direta de ocorrências
    if isinstance(refactor_data, list):
        return [
            item
            for item in refactor_data
            if isinstance(item, dict) and item.get("symbol") in TARGET_SYMBOLS
        ]

    # Formato 2: {"occurrences": [...]}
    if isinstance(refactor_data, dict) and "occurrences" in refactor_data:
        return [
            item
            for item in refactor_data["occurrences"]
            if isinstance(item, dict) and item.get("symbol") in TARGET_SYMBOLS
        ]

    # Formato 3: resumo por smell (gerado por processar_metricas_antes.py)
    if isinstance(refactor_data, dict) and all(
        key in refactor_data for key in TARGET_SYMBOLS
    ):
        raw_path = find_file(RAW_JSON_FALLBACK)
        if raw_path is None:
            print(
                f"'{refactor_path.name}' contém apenas contagens. "
                f"Coloque '{RAW_JSON_FALLBACK}' no mesmo diretório ou em "
                f"{', '.join(RAW_JSON_ALT_DIRS)}.",
                file=sys.stderr,
            )
            sys.exit(1)
        print(
            f"[info] '{refactor_path}' e um resumo - carregando ocorrencias de "
            f"'{raw_path}'."
        )
        return extract_occurrences_from_raw(load_json(raw_path))

    print(
        f"Erro: formato não reconhecido em '{refactor_path}'.",
        file=sys.stderr,
    )
    sys.exit(1)


def group_by_smell(occurrences: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {s: [] for s in SMELL_SECTION_ORDER}
    for occ in occurrences:
        symbol = occ.get("symbol")
        if symbol in grouped:
            grouped[symbol].append(occ)
    return grouped


def flatten_grouped(grouped: dict[str, list[dict[str, Any]]]) -> list[tuple[str, dict[str, Any]]]:
    flat: list[tuple[str, dict[str, Any]]] = []
    for smell in SMELL_SECTION_ORDER:
        for occ in grouped[smell]:
            flat.append((smell, occ))
    return flat


def read_multiline_solution() -> str:
    print(
        "\nQual foi a solução aplicada? "
        "(opcional — Enter vazio para placeholder; "
        "linha 'END' sozinha encerra a entrada multilinha)"
    )
    first = input("> ").strip()
    if not first:
        return PLACEHOLDER_SOLUCAO

    lines = [first]
    while True:
        line = input()
        if line.strip() == "END":
            break
        lines.append(line)
    return "\n".join(lines).strip() or PLACEHOLDER_SOLUCAO


def save_state(records: list[dict[str, Any]], next_index: int) -> None:
    Path(STATE_FILE).write_text(
        json.dumps({"next_index": next_index, "records": records}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def load_state() -> tuple[list[dict[str, Any]], int] | None:
    state_path = Path(STATE_FILE)
    if not state_path.is_file():
        return None
    data = load_json(state_path)
    if not isinstance(data, dict):
        return None
    records = data.get("records", [])
    next_index = data.get("next_index", 0)
    if not isinstance(records, list) or not isinstance(next_index, int):
        return None
    return records, next_index


def format_file_function(occ: dict[str, Any]) -> str:
    path = normalize_path(str(occ.get("path", occ.get("module", "?"))))
    obj = occ.get("obj", "?")
    return f"`{path}` / `{obj}`"


def build_prompt(occ: dict[str, Any]) -> str:
    occurrence_json = json.dumps(occ, indent=2, ensure_ascii=False)
    return PROMPT_TEMPLATE.format(occurrence_json=occurrence_json)


def generate_section_3(records: list[dict[str, Any]]) -> str:
    lines: list[str] = [
        "## 3. Processo de Refatoração",
        "",
        "Documentação gerada automaticamente pelo `orquestrador_opencode.py`.",
        "",
    ]

    smell_counters: dict[str, int] = {s: 0 for s in SMELL_SECTION_ORDER}
    section_numbers = {s: i + 1 for i, s in enumerate(SMELL_SECTION_ORDER)}

    current_smell: str | None = None
    for record in records:
        smell = record["smell"]
        occ = record["occurrence"]
        smell_counters[smell] += 1
        sec = section_numbers[smell]
        occ_num = smell_counters[smell]

        if smell != current_smell:
            current_smell = smell
            lines.extend(["", f"### 3.{sec} {smell}", ""])

        symbol = occ.get("symbol", smell)
        message = occ.get("message", "")
        image_name = record.get("image", "print_tokens.png")
        image_path = f"{IMAGENS_DIR}/{image_name}".replace("\\", "/")
        solucao = record.get("solucao", PLACEHOLDER_SOLUCAO)
        link = record.get("link", "[PREENCHER: link OpenCode]")

        lines.extend(
            [
                f"#### 3.{sec}.{occ_num} Ocorrência Número {occ_num}",
                "",
                f"- **Arquivo/Função:** {format_file_function(occ)}",
                f"- **Problema:** Ocorrência de `{symbol}` ({message})",
                f"- **Solução Aplicada:** {solucao}",
                f"- **Link OpenCode:** {link}",
                "- **Consumo de Tokens:**",
                f"  ![Consumo Tokens]({image_path})",
                "- **Trecho de Código Antes:**",
                "",
                "```python",
                PLACEHOLDER_ANTES,
                "```",
                "- **Trecho de Código Depois:**",
                "",
                "```python",
                PLACEHOLDER_DEPOIS,
                "```",
                "",
            ]
        )

    return "\n".join(lines).rstrip() + "\n"


def run_interactive_loop(flat: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    total = len(flat)
    records: list[dict[str, Any]] = []
    start_index = 0

    saved = load_state()
    if saved:
        prev_records, start_index = saved
        if start_index > 0 and start_index <= total:
            answer = input(
                f"Sessão anterior detectada ({start_index}/{total} concluídas). "
                "Retomar de onde parou? [S/n]: "
            ).strip().lower()
            if answer in ("", "s", "sim", "y", "yes"):
                records = prev_records
                print(f"Retomando na ocorrência {start_index + 1} de {total}.")
            else:
                start_index = 0
                records = []
                Path(STATE_FILE).unlink(missing_ok=True)

    Path(IMAGENS_DIR).mkdir(exist_ok=True)

    for idx in range(start_index, total):
        smell, occ = flat[idx]
        global_num = idx + 1

        clear_screen()
        print(f"Refatorando ocorrência {global_num} de {total} do tipo [{smell}]")
        print("=" * 72)
        print("\n--- PROMPT PARA COPIAR NO MODO PLAN DO OPENCODE ---\n")
        print(build_prompt(occ))
        print("\n--- FIM DO PROMPT ---\n")

        link = input(
            "Vá ao OpenCode, rode o modo Plan, valide, mude para Build e finalize. "
            "Quando terminar, cole aqui o LINK DE COMPARTILHAMENTO da sessão:\n> "
        ).strip()
        if not link:
            link = "[PREENCHER: link OpenCode]"

        image = input(
            "Tire o print do consumo de tokens e salve na pasta de imagens. "
            f"Digite aqui o nome do arquivo da imagem (ex: print_tokens_{global_num}.png):\n> "
        ).strip()
        if not image:
            image = f"print_tokens_{global_num}.png"

        solucao = read_multiline_solution()

        record = {
            "smell": smell,
            "occurrence": occ,
            "link": link,
            "image": image,
            "solucao": solucao,
        }
        records.append(record)
        save_state(records, idx + 1)

        if idx < total - 1:
            input("\nPressione Enter para a próxima ocorrência...")

    return records


def main() -> None:
    occurrences = load_occurrences()
    if not occurrences:
        print("Nenhuma ocorrência encontrada para os smells alvo.", file=sys.stderr)
        sys.exit(1)

    grouped = group_by_smell(occurrences)
    flat = flatten_grouped(grouped)

    print(f"Encontradas {len(flat)} ocorrências para refatorar:")
    for smell in SMELL_SECTION_ORDER:
        print(f"  - {smell}: {len(grouped[smell])}")

    confirm = input("\nIniciar orquestração interativa? [S/n]: ").strip().lower()
    if confirm not in ("", "s", "sim", "y", "yes"):
        print("Cancelado.")
        sys.exit(0)

    records = run_interactive_loop(flat)

    markdown = generate_section_3(records)
    Path(OUTPUT_MD).write_text(markdown, encoding="utf-8")

    if Path(STATE_FILE).is_file():
        Path(STATE_FILE).unlink()

    clear_screen()
    print(f"[ok] Secao 3 gerada em: {Path(OUTPUT_MD).resolve()}")
    print(f"[ok] {len(records)} ocorrencias documentadas.")
    print(f"[ok] Salve os prints de tokens em: {Path(IMAGENS_DIR).resolve()}/")


if __name__ == "__main__":
    main()
