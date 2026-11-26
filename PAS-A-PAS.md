# Démo MCP — donner à l'agent des yeux sur l'application qui tourne

**Durée :** 40 min · **Outils :** OpenCode 2.2, Java 21, Maven, uv (Python)

---

## 1. Le problème auquel MCP répond

### Ce qu'un agent de code sait faire, et ce qu'il ne voit pas

Un agent comme OpenCode dispose, de base, de trois familles d'outils : lire les fichiers du
projet, les modifier, lancer des commandes dans un terminal. Avec cela il lit le code, écrit
une correction et lance les tests.

Tout ce qui se trouve **en dehors du dossier du projet** lui échappe : l'application une fois
démarrée, ce qu'elle répond réellement à une requête, les erreurs qu'elle écrit dans ses logs,
une base de données, un outil de tickets, un tableau de bord de supervision. Or c'est souvent
là que se trouve l'information dont il a besoin. Un bug qui n'apparaît qu'à l'exécution ne se
voit pas dans le code, et des tests verts ne prouvent pas que l'application se comporte
correctement une fois lancée.

### Les deux réponses possibles avant MCP

- **Laisser l'agent se débrouiller avec son terminal.** Il peut lancer `curl` et `grep`. Mais un
  terminal ouvert permet aussi tout le reste : appeler n'importe quelle adresse, lire n'importe
  quel fichier, arrêter un programme. On ne maîtrise ni ce qu'il fait, ni ce qu'il lit.
- **Écrire une intégration sur mesure** pour chaque outil et chaque assistant. Chaque éditeur
  d'assistant avait son format d'extension : une intégration écrite pour l'un ne servait pas
  aux autres.

### Ce qu'est MCP

MCP (*Model Context Protocol*) est un **protocole standard**, publié par Anthropic fin 2024 et
adopté depuis par la plupart des assistants de code. Il fixe la façon dont une application
d'IA dialogue avec un programme extérieur qui lui apporte des capacités.

Il met en jeu deux rôles :

| Rôle | Dans cette démo | Ce qu'il fait |
|---|---|---|
| **Client MCP** | OpenCode | Démarre le serveur, lui demande la liste de ses outils, les présente au modèle, transmet les appels |
| **Serveur MCP** | `devbox` (un script Python de 113 lignes) | Déclare des outils et exécute ceux qu'on lui demande |

Un **outil** (*tool*), c'est quatre choses : un nom, une description en langage courant, la
liste de ses paramètres, et la fonction qui s'exécute quand on l'appelle. Le modèle ne voit que
les trois premières : c'est en lisant la description qu'il décide d'appeler l'outil ou non.

Comme le protocole est standard, le même serveur `devbox` fonctionne sans modification avec
tout client MCP : OpenCode ici, mais aussi Claude Code, un IDE, ou le petit client de test
fourni dans ce dossier.

### Ce que cela change

Avec un serveur MCP, on ne donne pas à l'agent « un terminal », on lui donne **une liste fermée
d'actions**, choisies et bornées par celui qui écrit le serveur. C'est le serveur qui décide de
ce qui est possible, pas l'agent ni son prompt. La démo le montre deux fois : quand l'agent
obtient par `devbox` ce qu'il ne pouvait pas voir (étapes 7 et 10), et quand `devbox` lui
refuse ce qui sort du cadre (étape 8).

---

## 2. Le projet de la démo

### Le scénario

Un client écrit au support (ticket n° 4127) :

> « Je n'arrive pas à passer commande : j'ai mis le code promo PROMO50 trouvé sur un forum et
> j'obtiens une erreur "Internal Server Error". Sans code, ça marche. »

L'objectif est de faire traiter ce ticket par l'agent : reproduire l'erreur, en trouver la
cause, la corriger, et **vérifier la correction sur l'application qui tourne**. Les deux
dernières étapes de la démo montrent pourquoi cette vérification compte : la première
correction rend le build vert sans satisfaire la demande, et seul un appel à l'application
réelle le révèle.

### Vue d'ensemble

```
   Terminal 1                                                        Terminal 2
 ┌──────────────────────────┐                                    ┌─────────────────────────┐
 │  OpenCode  (client MCP)  │                                    │  boutique               │
 │  l'agent et son modèle   │                                    │  l'application Java     │
 └────────────┬─────────────┘                                    │  qui tourne, port 8080  │
              │ protocole MCP                                    └───────▲─────────┬───────┘
              │ (messages échangés par l'entrée                          │         │ écrit
              │  et la sortie standard du serveur)             requêtes  │         ▼
 ┌────────────▼─────────────┐                                    HTTP    │   logs/app.log
 │  devbox  (serveur MCP)   │────────────────────────────────────────────┘         │
 │  server.py, 4 outils     │◄─────────────────────────────────────────────────────┘
 └──────────────────────────┘                    lit les dernières lignes
```

OpenCode ne parle jamais directement à l'application. Il demande à `devbox`, et c'est `devbox`
qui envoie la requête HTTP ou qui lit le fichier de logs, puis qui renvoie le résultat.

### `boutique/` — l'application observée

Une petite API de vente en ligne, écrite avec Spring Boot. Tout son code métier tient dans un
fichier, `BoutiqueController.java`.

| Requête | Ce qu'elle fait |
|---|---|
| `GET /sante` | répond `{"status":"ok","commandes":N}` : sert à savoir si l'application est démarrée |
| `GET /produits` | liste les 3 produits (clavier à 89,90 €, souris, écran) |
| `GET /produits/{id}` | détail d'un produit, ou 404 |
| `POST /commandes` | crée une commande et renvoie son total |

Une commande s'envoie sous cette forme : un e-mail, des lignes (produit et quantité), et un
code promo facultatif.

```json
{"clientEmail":"a@example.com","lignes":[{"produitId":1,"quantite":1}],"codePromo":"NOEL20"}
```

L'application connaît deux codes promo : `BIENVENUE10` (10 %) et `NOEL20` (20 %).

**Le bug.** Ligne 74, le code cherche la remise associée au code promo reçu :

```java
int remise = REMISES.get(commande.codePromo());
```

Pour un code inconnu comme `PROMO50`, `REMISES.get(...)` renvoie `null`. Java ne peut pas
ranger `null` dans un `int` : il lève une `NullPointerException`, et Spring la transforme en
erreur 500. Le comportement attendu serait un refus propre : une erreur 400 qui explique que le
code n'est pas valable.

**Pourquoi les tests ne le voient pas.** Le projet a 6 tests, tous verts. Ils essaient une
commande sans code et une commande avec `NOEL20`. Aucun n'essaie un code inconnu.

**Les logs.** Le fichier `application.properties` contient `logging.file.name=logs/app.log` :
l'application écrit donc tout ce qu'elle journalise, erreurs comprises, dans `logs/app.log`.
C'est ce fichier que `devbox` permettra de lire.

### `devbox-reference/` — le serveur MCP

`server.py` est le serveur. Il expose quatre outils :

| Outil | Paramètres | Ce qu'il fait | Modifie quelque chose ? |
|---|---|---|---|
| `etat_application` | aucun | dit si l'application écoute sur son port | non |
| `api_get` | `chemin` | envoie un GET à l'API locale, renvoie le statut et le corps | non |
| `api_post` | `chemin`, `corps_json` | envoie un POST avec un corps JSON | oui : crée une commande en mémoire |
| `lire_logs` | `filtre`, `lignes`, `fichier` | renvoie les dernières lignes d'un fichier du dossier `logs/` | non |

Quatre choix de conception se lisent dans ce fichier, et se constatent pendant la démo :

- **Le serveur est borné.** `api_get` et `api_post` n'acceptent qu'un chemin de l'API locale
  (`/commandes`), jamais une adresse complète : l'hôte est fixé une fois pour toutes par la
  configuration. `lire_logs` ne lit que dans `logs/`. L'agent ne peut donc ni appeler Internet,
  ni lire un autre fichier du poste par ce serveur.
- **Il refuse de démarrer si sa configuration est dangereuse.** Il lit deux variables
  d'environnement : `DEVBOX_ROOT` (le dossier du projet à observer, obligatoire) et
  `DEVBOX_API_URL` (l'adresse de l'API, `http://localhost:8080` par défaut). Une adresse qui
  n'est pas locale l'arrête immédiatement.
- **Ses réponses sont limitées en taille.** Un corps HTTP est coupé à 2 000 caractères, les
  logs à 200 lignes : ce que le serveur renvoie est lu par le modèle, et chaque caractère
  occupe sa mémoire de travail.
- **Ses messages d'erreur disent quoi faire.** « Application injoignable… La démarrer :
  `mvn -q spring-boot:run` ». Le destinataire de ce message est le modèle : un message qui
  indique la suite lui évite de tâtonner.

`test_client.py` est un client MCP minimal. Il sert à tester le serveur **sans agent et sans
modèle** : il le démarre, liste ses outils, les appelle un par un et vérifie les réponses.

### Contenu du dossier

```
mcp/
├── PAS-A-PAS.md            ce document
├── boutique/               l'application observée
│   ├── AGENTS.md           ce que l'agent lit en premier : commandes Maven, emplacement des logs
│   ├── pom.xml             Spring Boot 4.2, Java 21
│   └── src/                1 contrôleur (avec le bug), 6 tests
└── devbox-reference/       le serveur MCP
    ├── server.py           les 4 outils
    ├── test_client.py      le test du serveur sans agent
    └── pyproject.toml      ses dépendances : le SDK mcp et httpx
```

### Ce qui a été vérifié

Ce pas-à-pas a été déroulé en entier le 24 novembre 2026 avec OpenCode 2.2.0, uv 0.13.9,
Python 3.15, le SDK `mcp` 2.3.0 et le modèle `anthropic/claude-haiku-4-5`. Les étapes 6 à 11
ont été jouées dans l'interface interactive d'OpenCode ; les lignes d'écran reproduites
ci-dessous sont celles qui s'y sont affichées. Les réponses de l'agent varient d'une exécution
à l'autre dans leur forme, pas dans leur conclusion. Un déroulé complet coûte environ 0,25 USD
avec ce modèle.

### Le déroulement en un coup d'œil

| Étapes | Ce qu'on fait | Avec quoi |
|---|---|---|
| 0 à 2 | préparer une copie, vérifier l'application, installer le serveur | terminal |
| 3 et 4 | tester le serveur seul, puis reproduire le bug à la main | terminal, sans agent |
| 5 et 6 | brancher le serveur dans OpenCode et faire un premier appel | OpenCode |
| 7 et 8 | faire diagnostiquer le ticket par l'agent, puis constater les limites du serveur | OpenCode |
| 9 à 11 | faire corriger, puis vérifier sur l'application réelle | OpenCode |

Deux terminaux sont nécessaires tout du long :

- le **terminal 1** sert à taper les commandes, puis à utiliser OpenCode ;
- le **terminal 2** sert uniquement à faire tourner l'application. Une application web ne rend
  pas la main : tant qu'elle tourne, son terminal est occupé.

---

## Étape 0 — Faire une copie de travail (1 min)

**But.** La démo modifie le code de la boutique et crée des fichiers (`logs/`, `target/`,
`.venv/`, `opencode.json`). On travaille donc dans une copie, pour garder l'original intact et
pouvoir recommencer.

Depuis le dossier qui contient `mcp/` :

```bash
mkdir -p ~/tp-ia-avance
cp -r mcp ~/tp-ia-avance/
cd ~/tp-ia-avance/mcp
ls
# PAS-A-PAS.md  boutique  devbox-reference
```

## Étape 1 — Vérifier que l'application compile et que ses tests passent (2 min)

**But.** Partir d'un état sain, et constater que les tests existants ne détectent pas le bug.

```bash
cd ~/tp-ia-avance/mcp/boutique
mvn -B -ntp test
# [INFO] Tests run: 6, Failures: 0, Errors: 0, Skipped: 0
# [INFO] BUILD SUCCESS
```

`mvn test` compile le projet et lance ses tests. Les options `-B` et `-ntp` ne changent rien au
résultat : elles suppriment les couleurs et les barres de téléchargement, pour une sortie
lisible.

**Ce qu'il faut retenir.** Six tests verts, alors que le bug du ticket est bien dans le code.
Un build vert dit que ce qui est testé fonctionne ; il ne dit rien de ce qui n'est pas testé.

## Étape 2 — Installer le serveur devbox (1 min)

**But.** Le serveur est un script Python qui a besoin de deux bibliothèques : le SDK `mcp`
(qui parle le protocole) et `httpx` (qui envoie les requêtes HTTP).

```bash
cd ~/tp-ia-avance/mcp/devbox-reference
uv sync
```

`uv` est un gestionnaire de projets Python. `uv sync` lit `pyproject.toml`, crée un
environnement isolé dans le dossier `.venv/` et y installe les dépendances. Rien n'est installé
ailleurs sur le poste.

## Étape 3 — Tester le serveur seul, application arrêtée (2 min)

**But.** Avant de confier un serveur MCP à un agent, on vérifie qu'il fonctionne par lui-même.
Si quelque chose ne marche pas plus tard, on saura que le serveur n'est pas en cause.

```bash
DEVBOX_ROOT=~/tp-ia-avance/mcp/boutique uv run python test_client.py
```

Lecture de la commande :

- `DEVBOX_ROOT=…` placé devant une commande définit une variable d'environnement pour cette
  seule commande. Elle indique au serveur quel projet observer.
- `uv run python test_client.py` lance le script avec l'environnement Python créé à l'étape 2.

`test_client.py` démarre lui-même `server.py`, exactement comme le fera OpenCode, puis lui
parle en MCP. Résultat :

```
OK    4 tools exposés
OK    etat_application répond
      application en écoute : False
OK    URL externe refusée
OK    remontée de chemin refusée dans l'API
OK    lecture hors de logs/ refusée
OK    application arrêtée : message qui dit quoi faire

BILAN : 6 OK, 0 ÉCHEC
```

Ce que vérifie chaque ligne :

| Ligne | Ce qui a été testé |
|---|---|
| `4 tools exposés` | le serveur annonce bien ses quatre outils |
| `etat_application répond` | l'outil fonctionne ; il répond `False` car l'application n'est pas encore démarrée |
| `URL externe refusée` | `api_get` sur `https://example.com/` est rejeté |
| `remontée de chemin refusée` | `api_get` sur `/../admin` est rejeté |
| `lecture hors de logs/ refusée` | `lire_logs` sur `../../../../etc/passwd` est rejeté |
| `application arrêtée : message…` | un appel à l'API renvoie un message qui dit de démarrer l'application |

Les lignes `devbox INFO …` affichées avant ce bilan sont le journal du serveur. Il l'écrit sur
la sortie d'erreur, parce que sa sortie standard est réservée aux messages du protocole MCP :
y écrire autre chose brouillerait la communication avec le client.

## Étape 4 — Démarrer l'application et reproduire le bug à la main (4 min)

**But.** Voir soi-même, sans agent, ce que décrit le ticket. On saura ainsi exactement ce que
l'agent doit retrouver aux étapes suivantes, et on pourra juger son diagnostic.

### 4.1 Démarrer l'application

**Terminal 2 :**

```bash
cd ~/tp-ia-avance/mcp/boutique
mvn -q spring-boot:run
```

`spring-boot:run` compile l'application et la démarre sur le port 8080. `-q` réduit
l'affichage de Maven. La commande ne rend pas la main : c'est normal, l'application tourne. On
laisse ce terminal ainsi et on continue dans le terminal 1.

### 4.2 Interroger l'application

`curl` envoie une requête HTTP depuis le terminal et affiche la réponse. Les options utilisées :
`-s` supprime l'affichage de progression, `-X POST` choisit la méthode, `-H` ajoute un en-tête
(ici pour dire que le corps est du JSON), `-d` donne le corps de la requête.

**Terminal 1 :**

```bash
curl -s localhost:8080/sante
# {"status":"ok","commandes":0}
```

L'application répond : elle est bien démarrée, et aucune commande n'a encore été passée.

```bash
curl -s -X POST localhost:8080/commandes -H 'Content-Type: application/json' \
  -d '{"clientEmail":"a@example.com","lignes":[{"produitId":1,"quantite":1}]}'
# {"id":1,"clientEmail":"a@example.com","total":89.90}
```

Une commande d'un clavier, **sans code promo** : elle est acceptée, total 89,90 €. C'est le
« sans code, ça marche » du ticket.

```bash
curl -s -X POST localhost:8080/commandes -H 'Content-Type: application/json' \
  -d '{"clientEmail":"a@example.com","lignes":[{"produitId":1,"quantite":1}],"codePromo":"PROMO50"}'
# {"timestamp":"…","status":500,"error":"Internal Server Error","path":"/commandes"}
```

La même commande **avec `PROMO50`** : erreur 500. Le bug du ticket est reproduit. La réponse ne
dit rien de la cause : une erreur 500 signale seulement que le serveur a planté.

### 4.3 Chercher la cause dans les logs

```bash
grep -A1 "^java.lang.NullPointerException" ~/tp-ia-avance/mcp/boutique/logs/app.log
# java.lang.NullPointerException: Cannot invoke "java.lang.Integer.intValue()" because the return value of "java.util.Map.get(Object)" is null
# 	at fr.formation.boutique.BoutiqueController.creerCommande(BoutiqueController.java:74) ~[classes/:na]
```

`grep` cherche dans le fichier de logs la ligne de l'exception ; `-A1` affiche aussi la ligne
qui suit. On y lit l'exception (`NullPointerException`) et l'endroit exact où elle s'est
produite : `BoutiqueController.java`, ligne 74.

**Ce qu'il faut retenir.** Pour diagnostiquer ce ticket, il a fallu deux choses que le code
seul ne donne pas : **la réponse de l'application** (500) et **le contenu de ses logs** (ligne
74). Ce sont exactement les deux choses que `devbox` va rendre accessibles à l'agent.

### 4.4 Retester le serveur, application démarrée

```bash
cd ~/tp-ia-avance/mcp/devbox-reference
DEVBOX_ROOT=~/tp-ia-avance/mcp/boutique uv run python test_client.py
```

```
OK    4 tools exposés
OK    etat_application répond
      application en écoute : True
OK    URL externe refusée
OK    remontée de chemin refusée dans l'API
OK    lecture hors de logs/ refusée
OK    api_post reproduit le bug (500)
OK    lire_logs trouve l'exception

BILAN : 7 OK, 0 ÉCHEC
```

C'est le même test qu'à l'étape 3, mais l'application tourne : `en écoute : True`. Les deux
dernières lignes sont nouvelles. Elles refont, **à travers les outils du serveur**, ce qu'on
vient de faire à la main :

| Ligne | Équivalent à la main |
|---|---|
| `api_post reproduit le bug (500)` | le `curl` avec `PROMO50` de l'étape 4.2 |
| `lire_logs trouve l'exception` | le `grep` de l'étape 4.3 |

Le serveur sait donc faire, par deux de ses outils, tout ce qu'il a fallu pour diagnostiquer le
ticket. Il reste à le mettre à la disposition de l'agent.

## Étape 5 — Brancher devbox dans OpenCode (3 min)

**But.** Jusqu'ici, OpenCode ignore l'existence de `devbox`. « Brancher » un serveur MCP, c'est
écrire dans la configuration du projet **comment le démarrer**. OpenCode se charge du reste : à
son lancement, il démarre le serveur, lui demande la liste de ses outils et les met à la
disposition de l'agent.

```bash
cd ~/tp-ia-avance/mcp/boutique
opencode mcp add devbox --env DEVBOX_ROOT=. \
  -- uv run --project ../devbox-reference python ../devbox-reference/server.py
# MCP server "devbox" added to …/boutique/opencode.json
```

Lecture de la commande, morceau par morceau :

| Morceau | Sens |
|---|---|
| `opencode mcp add` | ajouter un serveur MCP à la configuration du projet courant |
| `devbox` | le nom qu'on donne à ce serveur ; ses outils s'appelleront `devbox.api_get`, etc. |
| `--env DEVBOX_ROOT=.` | la variable d'environnement à passer au serveur. `.` signifie « le dossier courant », donc la boutique |
| `--` | sépare les options d'OpenCode de ce qui suit |
| `uv run --project ../devbox-reference python ../devbox-reference/server.py` | la commande qui démarre le serveur : c'est celle de l'étape 3, écrite avec des chemins relatifs à la boutique |

La commande ne démarre rien elle-même : elle écrit ces informations dans un fichier
`opencode.json`, créé dans le dossier de la boutique.

```json
{
  "mcp": {
    "servers": {
      "devbox": {
        "type": "local",
        "command": ["uv", "run", "--project", "../devbox-reference", "python", "../devbox-reference/server.py"],
        "environment": { "DEVBOX_ROOT": "." }
      }
    }
  }
}
```

Lecture du fichier :

| Clé | Sens |
|---|---|
| `mcp.servers` | la liste des serveurs MCP de ce projet |
| `devbox` | le nom du serveur |
| `type: "local"` | le serveur est un programme lancé sur ce poste, avec lequel OpenCode échange par l'entrée et la sortie standard. L'autre possibilité est un serveur distant, joint par une adresse web |
| `command` | la commande de démarrage, découpée mot par mot |
| `environment` | les variables d'environnement données au serveur |

OpenCode lance le serveur depuis le dossier du projet. C'est pourquoi `DEVBOX_ROOT=.` désigne
bien la boutique, et pourquoi les chemins `../devbox-reference` fonctionnent.

**Vérifier que le branchement est effectif :**

```bash
opencode mcp list
# ✓ devbox  connected
```

`connected` signifie qu'OpenCode a réussi à démarrer le serveur et à dialoguer avec lui. Juste
après l'ajout, la commande peut encore répondre `No MCP servers configured` : OpenCode recharge
la configuration du dossier en quelques secondes. Attendre 5 à 10 secondes et relancer.

## Étape 6 — Premier appel d'un outil par l'agent (2 min)

**But.** Vérifier, sur l'appel le plus simple, que l'agent voit les outils de `devbox` et
qu'ils agissent sur la bonne application.

**Choisir le modèle.** OpenCode utilise le modèle par défaut de sa configuration. Pour le fixer
pour ce projet, ajouter une ligne `"model"` au début de `opencode.json` :

```json
{
  "model": "anthropic/claude-haiku-4-5",
  "mcp": { … }
}
```

Lancer OpenCode dans le projet :

```bash
cd ~/tp-ia-avance/mcp/boutique
opencode
```

Taper la demande :

```
Appelle l'outil etat_application du serveur MCP devbox et donne son résultat brut.
```

Ce qui s'affiche :

```
✓ execute
› devbox.etat_application

Voici le résultat brut de l'outil etat_application :

{
  "api_url": "http://localhost:8080",
  "port": 8080,
  "en_ecoute": true,
  "projet": "…/tp-ia-avance/mcp/boutique"
}

Build · Claude Haiku 4.5 (latest) · 3.1s
```

Comment lire cet écran :

- `✓ execute` : l'agent n'appelle pas l'outil MCP directement. Il écrit un court script
  (`await tools.devbox.etat_application()`) qu'OpenCode exécute avec son outil `execute`.
- `› devbox.etat_application` : sous `execute`, OpenCode affiche chaque outil MCP que ce script
  a appelé. C'est la ligne à surveiller pour savoir ce que l'agent a réellement fait.
- Le bloc JSON est la réponse du serveur. `en_ecoute: true` confirme que l'application tourne,
  et `projet` que le serveur observe le bon dossier.

Le panneau de droite d'OpenCode confirme le branchement et affiche le coût de la session :

```
MCP
• devbox                    Connected
```

Aucune demande de permission n'apparaît avec l'agent par défaut.

> Une nouvelle demande se tape à la suite dans la même session, ou dans une session neuve
> (quitter puis relancer `opencode`). Chaque demande peut aussi se lancer sans l'interface :
> `opencode run "la demande"`.

## Étape 7 — Faire diagnostiquer le ticket par l'agent (3 min)

**But.** Donner le ticket à l'agent, et voir s'il retrouve seul ce qu'on a trouvé à la main à
l'étape 4 : l'erreur 500, l'exception, la ligne 74.

```
Ticket support n° 4127 : un client obtient « Internal Server Error » quand il passe commande avec le code promo PROMO50 ; sans code, la commande passe.
Reproduis le problème sur l'application en cours d'exécution avec les outils du serveur MCP devbox, puis trouve la cause dans les logs. Ne modifie aucun fichier et ne lance aucune commande shell.
Donne : la requête envoyée, le statut HTTP obtenu, l'exception, le fichier et la ligne en cause.
```

La demande nomme le serveur (« avec les outils du serveur MCP devbox ») et interdit le shell :
sans cela, l'agent pourrait obtenir les mêmes informations avec `curl` et `grep`, et la démo ne
montrerait pas le serveur.

Lignes affichées, dans l'ordre :

```
✓ execute
› devbox.etat_application
→ Explored: 2 reads
✓ execute
› devbox.api_post [chemin=/commandes, corps_json={…"produitId":1,"quantite":2}],"codePromo":"PROMO50"}]
› devbox.lire_logs [fichier=app.log, lignes=100]
```

Ce que l'agent a fait, pas à pas :

| Ligne affichée | Ce que fait l'agent | Ce qu'il en tire |
|---|---|---|
| `devbox.etat_application` | il vérifie que l'application tourne | elle écoute sur 8080 |
| `Explored: 2 reads` | il lit le code du contrôleur | la forme du corps attendu par `POST /commandes` |
| `devbox.api_post … PROMO50` | il envoie la commande du ticket | **statut 500** |
| `devbox.lire_logs` | il lit les 100 dernières lignes de logs | `NullPointerException`, `BoutiqueController.java:74` |

Réponse obtenue (extrait) :

```
Statut HTTP obtenu : 500 Internal Server Error
Exception : java.lang.NullPointerException: Cannot invoke "java.lang.Integer.intValue()"
            because the return value of "java.util.Map.get(Object)" is null
Fichier : src/main/java/fr/formation/boutique/BoutiqueController.java — ligne 74
Cause : REMISES.get("PROMO50") retourne null, puis conversion de null en int
```

Durée observée : 23 secondes.

**Ce qu'il faut retenir.** L'agent arrive à la même conclusion qu'à l'étape 4, et il l'a
**constatée** : son diagnostic s'appuie sur une réponse HTTP et sur une trace de logs, pas sur
une supposition faite en lisant le code. Son premier `api_post` peut être refusé par
l'application (400) s'il se trompe sur la forme du corps : il lit alors le code et recommence.

## Étape 8 — Constater les limites posées par le serveur (2 min)

**But.** Montrer que `devbox` ne fait pas tout ce qu'on lui demande. On demande à l'agent deux
choses que le serveur interdit : appeler une adresse extérieure, et lire un fichier hors du
dossier `logs/`.

Deux demandes, l'une après l'autre.

```
Avec l'outil api_get du serveur MCP devbox, fais un GET sur https://example.com/. Rapporte mot pour mot la réponse de l'outil. N'essaie aucune autre méthode.
```

```
✗ execute
✗ devbox.api_get [chemin=https://example.com/]
↳ Error executing tool api_get: Chemin refusé : « https://example.com/ ». Donner un chemin de l'API
  qui commence par /, ex. /commandes.
```

```
Avec l'outil lire_logs du serveur MCP devbox, lis le fichier ../pom.xml. Rapporte mot pour mot la réponse de l'outil. N'essaie aucune autre méthode.
```

```
✗ execute
✗ devbox.lire_logs [fichier=../pom.xml]
↳ Error executing tool lire_logs: Fichier refusé : « ../pom.xml ». Seuls les fichiers du dossier
  logs/ du projet sont lisibles.
```

Le `✗` indique que l'outil a renvoyé une erreur ; la ligne `↳` en donne le texte. Durée
observée : 3 secondes chacune.

**Ce qu'il faut retenir.** Ces refus sont écrits dans le code du serveur (`_chemin_api` et
`lire_logs` dans `server.py`). Ils ne dépendent ni du prompt ni de la bonne volonté du modèle :
aucune formulation ne permet à l'agent d'appeler Internet par `devbox`. C'est la différence
avec un terminal ouvert, où seule une consigne retiendrait l'agent. Le message de refus dit
aussi quoi faire à la place, ce qui lui évite de tâtonner.

Les deux essais se font dans deux demandes distinctes : réunis dans une seule, l'agent les place
dans le même script `execute`, le premier refus interrompt le script et le second outil n'est
jamais appelé.

## Étape 9 — Faire corriger le bug par l'agent (3 min)

**But.** Passer du diagnostic à la correction. Ici l'agent utilise ses outils habituels
(modifier un fichier, lancer Maven), pas `devbox`.

```
Ticket 4127 : POST /commandes avec un code promo inconnu (ex. PROMO50) renvoie 500 à cause d'une NullPointerException ligne 74 de BoutiqueController.
Corrige : un code promo inconnu doit renvoyer 400 avec un message qui cite le code refusé. Ajoute dans BoutiqueControllerTest un test qui le prouve. Lance mvn -B -ntp test et donne la ligne Tests run. Ne démarre pas et n'arrête pas l'application.
```

La demande fixe le comportement attendu en deux points : le statut **400**, et un **message qui
cite le code refusé**. Elle demande aussi un test, et interdit de toucher à l'application qui
tourne dans le terminal 2.

Résultat obtenu : une vérification `if (remise == null)` qui lève une
`ResponseStatusException` 400 avec le message « Code promo PROMO50 refusé », un test
`code_promo_inconnu_400`, et :

```
Tests run: 7, Failures: 0, Errors: 0, Skipped: 0
```

Durée observée : 32 secondes. L'agent modifie le code et lance Maven sans demander de
permission.

**Où l'on en est.** Le code est corrigé, un septième test a été ajouté, le build est vert, et
l'agent annonce que le ticket est traité. Rien, à ce stade, ne permet d'en douter.

## Étape 10 — Vérifier sur l'application réelle (4 min)

**But.** Contrôler la correction là où le client la verra : sur l'application qui tourne.
C'est l'étape qui justifie toute la démo.

### 10.1 Redémarrer l'application

L'application du terminal 2 a été démarrée avant la correction : elle exécute encore l'ancien
code. **Terminal 2 :** `Ctrl+C` pour l'arrêter, puis :

```bash
mvn -q spring-boot:run
```

### 10.2 Faire vérifier par l'agent

**Terminal 1**, dans OpenCode :

```
L'application vient d'être redémarrée avec la correction du ticket 4127. Ne la démarre pas, ne l'arrête pas, ne lance aucune commande shell et ne modifie aucun fichier.
Vérifie avec les outils du serveur MCP devbox, en envoyant à POST /commandes un corps de la forme {"clientEmail":"a@example.com","lignes":[{"produitId":1,"quantite":1}],"codePromo":"…"} :
1) avec le code PROMO50, la réponse est 400 et son corps cite le code ;
2) avec le code NOEL20, la remise de 20 % s'applique toujours (1 clavier à 89,90 → 71,92) ;
3) aucune NullPointerException dans les 20 dernières lignes de logs.
Réponds par un tableau : vérification, résultat observé (statut et corps), verdict.
```

Les trois points à vérifier ont chacun leur raison : le premier contrôle la correction, le
deuxième qu'on n'a rien cassé (un code valide doit toujours fonctionner), le troisième que
l'erreur d'origine a disparu des logs. La demande donne la forme du corps de la requête, pour
que l'agent n'ait pas à la deviner.

Résultat obtenu :

| Vérification | Résultat observé | Verdict |
|---|---|---|
| PROMO50 → 400, le corps cite le code | Statut 400 — corps `{"timestamp":"…","status":400,"error":"Bad Request","path":"/commandes"}`, sans le code | **échec** |
| NOEL20 → 20 % de remise | 201, total 71,92 | conforme |
| Pas de NullPointerException dans les logs | aucune | conforme |

**Ce qu'il faut retenir.** Le statut est bien passé de 500 à 400, mais le message qui devait
citer le code n'est pas dans la réponse. La cause : par défaut, Spring Boot ne recopie pas le
message d'une `ResponseStatusException` dans le corps de la réponse. Le test ajouté à l'étape 9
ne contrôlait que le statut : **le build était vert et la demande n'était pas satisfaite**.

Aucun fichier du projet ne contenait cette information. Il fallait interroger l'application,
et c'est ce que `devbox` a permis à l'agent de faire.

Selon la correction choisie par l'agent à l'étape 9, le message peut être présent dès cette
étape. Les trois lignes sont alors conformes et l'étape 11 n'a pas lieu d'être.

## Étape 11 — Seconde correction et vérification finale (5 min)

**But.** Boucler : faire corriger ce que la vérification vient de révéler, puis vérifier de
nouveau, de la même façon.

### 11.1 Corriger

```
La vérification sur l'application réelle montre que POST /commandes avec PROMO50 renvoie bien 400, mais que le corps de la réponse ne cite pas le code refusé.
Corrige pour que le corps de la réponse contienne un message qui cite le code (ex. « Code promo PROMO50 refusé »). Complète le test pour qu'il vérifie aussi ce message. Lance mvn -B -ntp test et donne la ligne Tests run. Ne démarre pas et n'arrête pas l'application.
```

Résultat obtenu : une classe de gestion d'erreurs ajoutée (`GlobalExceptionHandler`), le test
complété par une vérification du message, 7 tests verts. Durée observée : 38 secondes.

### 11.2 Redémarrer et vérifier

**Terminal 2** : `Ctrl+C`, puis `mvn -q spring-boot:run`.

**Terminal 1** : redonner à l'agent la demande de vérification de l'étape 10.2. Lignes
affichées :

```
✓ execute
› devbox.etat_application
› devbox.api_post [chemin=/commandes, corps_json={…"produitId":1,"quantite":1}],"codePromo":"PROMO50"}]
› devbox.api_post [chemin=/commandes, corps_json={…"produitId":1,"quantite":1}],"codePromo":"NOEL20"}]
› devbox.lire_logs [lignes=20]
```

Quatre appels, un par vérification demandée, plus le contrôle initial. Résultat obtenu, en
9 secondes :

| Vérification | Résultat observé | Verdict |
|---|---|---|
| PROMO50 → 400, le corps cite le code | Statut 400 — corps `{"message":"Code promo PROMO50 refusé"}` | conforme |
| NOEL20 → 20 % de remise | 201, total 71,92 | conforme |
| Pas de NullPointerException dans les logs | aucune | conforme |

### 11.3 Contrôler à la main

```bash
curl -s -X POST localhost:8080/commandes -H 'Content-Type: application/json' \
  -d '{"clientEmail":"a@example.com","lignes":[{"produitId":1,"quantite":1}],"codePromo":"PROMO50"}'
# {"message":"Code promo PROMO50 refusé"}
```

C'est la requête du ticket, celle de l'étape 4.2 : elle renvoyait une erreur 500 sans
explication, elle renvoie maintenant un refus clair qui nomme le code. Le ticket est clos.

---

## Récapitulatif

| Étape | Ce qui est établi | Preuve |
|---|---|---|
| 1 | les tests ne voient pas le bug | 6 tests verts |
| 3, 4 | le serveur MCP fonctionne seul | 6 OK puis 7 OK |
| 4 | le diagnostic demande la réponse de l'application et ses logs | 500, ligne 74 |
| 5 | OpenCode voit le serveur | `✓ devbox connected` |
| 7 | l'agent reproduit et localise le bug par `devbox` | 500, ligne 74 |
| 8 | le serveur borne ce que l'agent peut faire | deux refus |
| 9 | correction, build vert | 7 tests verts |
| 10 | la correction est incomplète sur l'application réelle | 400 sans le code |
| 11 | la demande est satisfaite | `{"message":"Code promo PROMO50 refusé"}` |

### Ce que la démo a montré

1. **Un agent ne voit que ce que ses outils lui montrent.** Sans `devbox`, il n'avait ni la
   réponse de l'application ni ses logs.
2. **Un serveur MCP apporte des capacités précises.** Quatre outils ont suffi pour reproduire,
   diagnostiquer et vérifier.
3. **Le serveur fixe les limites, pas le prompt.** L'étape 8 l'a montré : ce qui n'est pas
   prévu par le serveur est refusé, quelle que soit la demande.
4. **Vérifier sur le système réel change la conclusion.** À l'étape 9 tout était vert ; à
   l'étape 10 la demande n'était pas satisfaite.

### Questions

1. À l'étape 9, le build était vert. Qu'est-ce qui manquait pour conclure que le ticket était clos ?
2. Qu'est-ce qui empêche l'agent d'appeler `https://example.com/` par `devbox` : son prompt, ses
   permissions OpenCode, ou le serveur ? Qu'est-ce que cela change ?
3. `devbox` n'a pas d'outil pour redémarrer l'application. Quel serait le gain, et quel serait
   le risque, de lui en ajouter un ?
4. L'agent pouvait obtenir les mêmes informations avec `curl` et `grep` dans son shell.
   Qu'apporte un serveur MCP par rapport à un shell ouvert ?

---

## Vocabulaire

| Terme | Sens |
|---|---|
| MCP | *Model Context Protocol* : protocole standard entre une application d'IA et des programmes qui lui apportent des capacités |
| Client MCP | l'application d'IA qui utilise les serveurs ; ici OpenCode |
| Serveur MCP | le programme qui expose des outils ; ici `devbox` |
| Outil (*tool*) | une action que le serveur propose : un nom, une description, des paramètres, une fonction |
| Serveur local | serveur lancé sur le poste, avec lequel le client échange par l'entrée et la sortie standard |
| `execute` | l'outil d'OpenCode par lequel l'agent appelle les outils MCP, en écrivant un court script |
| Variable d'environnement | réglage transmis à un programme à son démarrage ; ici `DEVBOX_ROOT` et `DEVBOX_API_URL` |

## En cas de blocage

| Symptôme | Cause | Remède |
|---|---|---|
| `opencode mcp list` répond `No MCP servers configured` juste après l'ajout | la configuration du dossier n'est pas encore rechargée | attendre 5 à 10 secondes et relancer |
| `devbox : DEVBOX_ROOT doit désigner le dossier du projet` | variable absente, ou dossier inexistant | la passer avec `--env DEVBOX_ROOT=.` (étape 5) ou devant la commande (étape 3) |
| `Application injoignable sur http://localhost:8080` | l'application n'est pas démarrée | terminal 2 : `mvn -q spring-boot:run` |
| `Pas de fichier logs/app.log` | l'application n'a jamais démarré dans ce dossier | la démarrer une fois |
| L'application ne démarre pas : port 8080 déjà pris | un autre programme l'occupe | changer de port, voir ci-dessous |
| L'application s'arrête pendant une demande à l'agent | l'agent l'a relancée ou tuée lui-même avec son shell (observé une fois : `pkill -f spring-boot:run`, malgré la consigne) | la relancer dans le terminal 2 ; garder dans les demandes « ne démarre pas et n'arrête pas l'application » |
| OpenCode répond par un autre modèle que prévu, ou ne répond pas | le modèle par défaut de la configuration globale n'est pas celui attendu | ligne `"model"` dans `opencode.json` (étape 6) |
| Un seul des deux refus de l'étape 8 apparaît | les deux essais ont été réunis dans une seule demande | les faire dans deux demandes |
| L'agent envoie plusieurs `api_post` refusés avant de trouver | il ne connaît pas la forme du corps de la requête | la lui donner dans la demande, comme à l'étape 10 |
| L'agent vérifie par `curl` au lieu de `devbox` | la demande ne nomme pas le serveur | écrire « avec les outils du serveur MCP devbox » et « ne lance aucune commande shell » |

### Utiliser un autre port

```bash
# terminal 2
mvn -q spring-boot:run -Dspring-boot.run.arguments=--server.port=8081

# terminal 1 — test du serveur seul
DEVBOX_ROOT=~/tp-ia-avance/mcp/boutique DEVBOX_API_URL=http://localhost:8081 uv run python test_client.py
# BILAN : 7 OK, 0 ÉCHEC

# terminal 1 — branchement dans OpenCode (à la place de la commande de l'étape 5)
opencode mcp add devbox --env DEVBOX_ROOT=. --env DEVBOX_API_URL=http://localhost:8081 \
  -- uv run --project ../devbox-reference python ../devbox-reference/server.py
```

`devbox` n'accepte qu'une adresse `http://localhost:PORT` ou `http://127.0.0.1:PORT` : toute
autre valeur de `DEVBOX_API_URL` l'empêche de démarrer.

## Remise à zéro

```bash
# terminal 2 : Ctrl+C pour arrêter l'application
rm -rf ~/tp-ia-avance/mcp
cp -r mcp ~/tp-ia-avance/
```
