"""devbox — serveur MCP qui donne à l'agent des yeux sur l'application en cours de développement.

L'agent peut : savoir si l'application tourne, appeler son API locale, lire ses logs.
Il ne peut pas : sortir du projet, appeler une URL externe, lire un fichier hors de logs/.

Configuration (variables d'environnement) :
  DEVBOX_ROOT     dossier racine du projet surveillé (obligatoire)
  DEVBOX_API_URL  URL de l'API locale (défaut : http://localhost:8080) ; seuls localhost et 127.0.0.1 sont acceptés
"""
import logging
import os
import socket
import sys
from pathlib import Path
from urllib.parse import urlparse

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

# --- Journalisation sur stderr : stdout est réservé au protocole MCP (transport stdio) ---
logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="devbox %(levelname)s %(message)s")
log = logging.getLogger("devbox")

# --- Configuration lue au démarrage ; refus de démarrer si elle est dangereuse ---
ROOT = Path(os.environ.get("DEVBOX_ROOT", "")).expanduser().resolve()
API_URL = os.environ.get("DEVBOX_API_URL", "http://localhost:8080").rstrip("/")
if not os.environ.get("DEVBOX_ROOT") or not ROOT.is_dir():
    sys.exit("devbox : DEVBOX_ROOT doit désigner le dossier du projet (ex. DEVBOX_ROOT=$PWD)")
_api = urlparse(API_URL)
if _api.scheme != "http" or _api.hostname not in ("localhost", "127.0.0.1"):
    sys.exit(f"devbox : DEVBOX_API_URL doit être une URL locale http://localhost:PORT, reçu {API_URL}")
API_PORT = _api.port or 80
LOGS = (ROOT / "logs").resolve()
MAX_CORPS = 2000      # caractères renvoyés au modèle pour un corps HTTP
MAX_LIGNES = 200      # lignes de log renvoyées au plus

mcp = MCPServer("devbox")
LECTURE = ToolAnnotations(readOnlyHint=True, openWorldHint=False)


def _tronquer(texte: str, limite: int = MAX_CORPS) -> str:
    return texte if len(texte) <= limite else texte[:limite] + f"\n… [tronqué, {len(texte)} caractères au total]"


def _chemin_api(chemin: str) -> str:
    """N'accepte qu'un chemin relatif de l'API : l'hôte est fixé par la configuration."""
    if not chemin.startswith("/") or "://" in chemin or ".." in chemin or chemin.startswith("//"):
        raise ToolError(f"Chemin refusé : « {chemin} ». Donner un chemin de l'API qui commence par /, ex. /commandes.")
    return API_URL + chemin


def _appeler(methode: str, chemin: str, corps: str | None = None) -> dict:
    url = _chemin_api(chemin)
    try:
        r = httpx.request(methode, url, content=corps, timeout=10,
                          headers={"Content-Type": "application/json"} if corps is not None else None)
    except httpx.ConnectError:
        raise ToolError(f"Application injoignable sur {API_URL}. La démarrer : mvn -q spring-boot:run (dans {ROOT}).")
    log.info("%s %s -> %s", methode, chemin, r.status_code)
    return {"methode": methode, "chemin": chemin, "statut": r.status_code, "corps": _tronquer(r.text)}


@mcp.tool(annotations=LECTURE)
def etat_application() -> dict:
    """Indique si l'application locale répond. À appeler en premier, avant tout appel d'API."""
    with socket.socket() as s:
        s.settimeout(1)
        ouvert = s.connect_ex(("127.0.0.1", API_PORT)) == 0
    return {"api_url": API_URL, "port": API_PORT, "en_ecoute": ouvert, "projet": str(ROOT)}


@mcp.tool(annotations=LECTURE)
def api_get(chemin: str) -> dict:
    """Envoie un GET à l'API locale (chemin relatif, ex. /produits) et renvoie le statut HTTP et le corps.
    Pour observer le comportement réel de l'application, sans rien modifier."""
    return _appeler("GET", chemin)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False))
def api_post(chemin: str, corps_json: str) -> dict:
    """Envoie un POST avec un corps JSON à l'API locale (chemin relatif, ex. /commandes).
    Sert à reproduire un scénario. Modifie les données de l'application en mémoire."""
    return _appeler("POST", chemin, corps_json)


@mcp.tool(annotations=LECTURE)
def lire_logs(filtre: str = "", lignes: int = 50, fichier: str = "app.log") -> dict:
    """Renvoie les dernières lignes d'un fichier de logs du dossier logs/ du projet.
    filtre : ne garder que les lignes qui contiennent ce texte (ex. Exception) et la ligne suivante.
    À utiliser après une erreur HTTP 5xx pour trouver l'exception et la ligne de code en cause."""
    cible = (LOGS / fichier).resolve()
    if cible.parent != LOGS:
        raise ToolError(f"Fichier refusé : « {fichier} ». Seuls les fichiers du dossier logs/ du projet sont lisibles.")
    if not cible.is_file():
        raise ToolError(f"Pas de fichier logs/{fichier}. L'application a-t-elle démarré au moins une fois ?")
    toutes = cible.read_text(encoding="utf-8", errors="replace").splitlines()
    if filtre:
        gardees = []
        for i, ligne in enumerate(toutes):
            if filtre in ligne:
                gardees.append(ligne)
                if i + 1 < len(toutes):
                    gardees.append(toutes[i + 1])
        toutes = gardees
    n = max(1, min(lignes, MAX_LIGNES))
    return {"fichier": f"logs/{fichier}", "lignes": toutes[-n:], "total_correspondant": len(toutes)}


if __name__ == "__main__":
    log.info("démarrage : projet %s, API %s", ROOT, API_URL)
    mcp.run()
