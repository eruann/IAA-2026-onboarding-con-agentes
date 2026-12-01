# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Traer a la base el grafo que estaba en un JSON (el de antes de las tablas):

docker compose run --rm app python -m onboarding.knowledge.informal_network importar-json

Por defecto lee data/informal_network.json; se le puede pasar otra ruta. Solo importa
si la base todavía no tiene grafo.
"""

import sys
from pathlib import Path

from onboarding.knowledge.informal_network.store import import_json


def main(args: list[str]) -> int:
    if not args or args[0] != "importar-json" or len(args) > 2:
        print(__doc__)
        return 2
    print(import_json(Path(args[1]) if len(args) == 2 else None))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
