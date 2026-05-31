#!/usr/bin/env python3
"""Construye el indice de contenido para el bot Contenido365."""
import json
import re
import time
from pathlib import Path

CONTENIDO_DIR = Path.home() / "Documents" / "misdocs" / "contenido_365"
INDEX_PATH = CONTENIDO_DIR / ".indice.json"

def main():
    inicio = time.time()
    indice = {"especialidades": {}, "por_dia": {}, "total_archivos": 0, "cache": {}}

    for esp_dir in sorted(CONTENIDO_DIR.iterdir()):
        if not esp_dir.is_dir():
            continue
        esp = esp_dir.name
        dias = []
        for f in sorted(esp_dir.glob("*.md")):
            m = re.match(r"(\d+)_(.+)\.md$", f.name)
            if m:
                dia = int(m.group(1))
                titulo = m.group(2).replace("_", " ")
                dias.append({"dia": dia, "titulo": titulo, "path": str(f)})
                indice["por_dia"].setdefault(dia, []).append(
                    {"esp": esp, "titulo": titulo, "path": str(f)}
                )
        indice["especialidades"][esp] = dias
        indice["total_archivos"] += len(dias)

    # Cache de contenidos recientes
    for dia_num, entries in indice["por_dia"].items():
        if dia_num <= 30:
            for entry in entries:
                try:
                    texto = Path(entry["path"]).read_text(encoding="utf-8")
                    texto = re.sub(r"^\*\*Especialidad:\*\*.*\n", "", texto, flags=re.MULTILINE)
                    texto = re.sub(r"^\*\*Dia:\*\*.*\n", "", texto, flags=re.MULTILINE)
                    texto = re.sub(r"^---\n", "", texto, flags=re.MULTILINE)
                    indice["cache"][f"{entry['esp']}:{dia_num}"] = texto.strip()
                except Exception:
                    pass

    INDEX_PATH.write_text(json.dumps(indice, ensure_ascii=False), encoding="utf-8")
    print(f"Indice creado: {indice['total_archivos']} archivos, "
          f"{len(indice['especialidades'])} especialidades, "
          f"{len(indice['cache'])} en cache "
          f"({time.time() - inicio:.2f}s)")

if __name__ == "__main__":
    main()
