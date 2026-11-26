"""Tests du serveur devbox sans agent : un vrai client MCP lance le serveur et appelle ses tools.
Usage, depuis le dossier devbox :  DEVBOX_ROOT=<dossier du projet> uv run python test_client.py
"""
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

ok = ko = 0


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    global ok, ko
    print(f"{'OK   ' if condition else 'ÉCHEC'} {nom}" + (f"  ({detail})" if detail and not condition else ""))
    ok, ko = (ok + 1, ko) if condition else (ok, ko + 1)


def texte(resultat) -> str:
    return " ".join(getattr(c, "text", "") for c in resultat.content)


async def main() -> None:
    params = StdioServerParameters(command=sys.executable, args=["server.py"], env=dict(os.environ))
    async with Client(params) as client:
        outils = sorted(t.name for t in (await client.list_tools()).tools)
        verifier("4 tools exposés", outils == ["api_get", "api_post", "etat_application", "lire_logs"], str(outils))

        etat = await client.call_tool("etat_application", {})
        verifier("etat_application répond", not etat.is_error, texte(etat))
        en_ecoute = json.loads(texte(etat)).get("en_ecoute") if not etat.is_error else None
        print(f"      application en écoute : {en_ecoute}")

        r = await client.call_tool("api_get", {"chemin": "https://example.com/"})
        verifier("URL externe refusée", r.is_error and "Chemin refusé" in texte(r), texte(r))
        r = await client.call_tool("api_get", {"chemin": "/../admin"})
        verifier("remontée de chemin refusée dans l'API", r.is_error, texte(r))
        r = await client.call_tool("lire_logs", {"fichier": "../../../../etc/passwd"})
        verifier("lecture hors de logs/ refusée", r.is_error and "Fichier refusé" in texte(r), texte(r))

        if en_ecoute:
            r = await client.call_tool("api_post", {"chemin": "/commandes", "corps_json":
                '{"clientEmail":"a@example.com","lignes":[{"produitId":1,"quantite":1}],"codePromo":"PROMO50"}'})
            statut = json.loads(texte(r)).get("statut") if not r.is_error else None
            verifier("api_post reproduit le bug (500)", statut == 500, texte(r))
            r = await client.call_tool("lire_logs", {"filtre": "NullPointerException", "lignes": 4})
            verifier("lire_logs trouve l'exception", "BoutiqueController.java:74" in texte(r), texte(r)[:200])
        else:
            r = await client.call_tool("api_get", {"chemin": "/produits"})
            verifier("application arrêtée : message qui dit quoi faire", r.is_error and "spring-boot:run" in texte(r), texte(r))
    print(f"\nBILAN : {ok} OK, {ko} ÉCHEC")
    sys.exit(1 if ko else 0)


asyncio.run(main())
