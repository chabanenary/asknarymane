# [Ask Narymane](https://asknarymane.com)

**Un chatbot pour les recruteurs : posez vos questions sur le parcours de Narymane Chabane, il répond à partir de son profil.**

👉 **https://asknarymane.com**

## Ce que fait le chatbot

- Répond aux questions sur son **parcours, ses compétences, sa formation et ses projets**, en français ou en anglais (dans la langue de la question)
- Affiche ses **dépôts GitHub en temps réel**
- Aide à la **contacter** : lien email avec un brouillon pré-rempli, lien LinkedIn
- Donne son **CV en PDF** (français ou anglais)
- **Compare son profil à une fiche de poste** collée par le recruteur : score, points forts, écarts, recommandation

Le chatbot ne répond qu'à partir de son profil et de ses dépôts GitHub. S'il ne sait pas, il le dit au lieu d'inventer.

## Comment ça marche (en 30 secondes)

```
Recruteur
   │ pose une question
   ▼
Site web (Next.js) ──────▶ Serveur (FastAPI)
                                 │
   1. Le ROUTEUR lit la dernière question (règles à mots-clés, sans IA)
                                 │
        ┌───────────────┬────────┴────┬────────────────┬──────────────┐
 Fiche de poste     Question      Question          Demande      Demande de
   prioritaire       profil        GitHub            de CV         contact
        ▼               ▼             ▼                ▼              ▼
┌────────────────┐   ┌─────┐   ┌─────┬────────┐   ┌─────┬────┐   ┌─────────┐
│ Matching       │   │ RAG │   │ RAG │ GitHub │   │ RAG │ CV │   │ Contact │
│  ┌─────┐       │   └─────┘   └─────┴────────┘   └─────┴────┘   └─────────┘
│  │ RAG │ ×8    │                                                pas de RAG
│  └─────┘       │                                                sauf si GitHub
└────────────────┘

   Puis, quelle que soit la demande :
   2. Les infos des modules appelés sont regroupées en un « contexte »
                                 ▼
   3. UN SEUL appel au LLM : règles + contexte + derniers messages
                                 ▼
   Réponse + sources + modèle + tokens + durée
```

- Dans chaque cadre, le module de gauche est appelé en premier.
- Fiche de poste : quand elle est détectée, aucun autre module n'est appelé. Le matching prépare les recherches, appelle le RAG jusqu'à 8 fois, puis assemble le contexte.
- Contact : le RAG n'est pas appelé, sauf si la question parle aussi de GitHub.
- Une question peut combiner plusieurs demandes (GitHub + CV, par exemple) : les modules s'additionnent.

AskNarymane est un **workflow de routage** : un **routeur déterministe à mots-clés** oriente chaque question vers **5 modules spécialisés** (RAG, GitHub, contact, matching, CV). Ce n'est pas un système d'agents : aucun LLM ne décide des étapes.

Le point clé : **le LLM n'est appelé qu'une seule fois par question, à la toute fin**. Avant lui, aucun LLM n'intervient : le routeur et les modules sont du code classique, et seul le RAG utilise un modèle d'embeddings pour comparer le sens des textes. C'est rapide, peu coûteux et prévisible.

## Le routeur et les 5 modules

**Le routeur** cherche des mots-clés dans la question, en français et en anglais (« github », « contact », « cv »…), reconnaît les fiches de poste collées par le recruteur, et décide quels modules solliciter. Ce n'est pas une IA qui décide, c'est une liste de règles. Il ne regarde que la dernière question, jamais les réponses précédentes. Les mots-clés sont reconnus en début de mot : « projet » reconnaît « projets », mais « écrire » ne reconnaît pas « décrire ».

| Module | Ce qu'il fait | Appelle un modèle ? |
|---|---|---|
| **Module 1 — RAG** (profil) | Retrouve dans le profil les 5 passages les plus pertinents pour la question. Il est aussi appelé par le module matching, jusqu'à 8 fois par fiche de poste | Oui, le **modèle d'embeddings** (pas le LLM) |
| **Module 2 — GitHub** | Liste les dépôts publics de [chabanenary](https://github.com/chabanenary) via l'API GitHub (cache de 10 min) | Non |
| **Module 3 — Contact** | Fournit un lien email avec un brouillon pré-rempli et le lien LinkedIn | Non |
| **Module 4 — Matching** | Détecte une fiche de poste (voir plus bas), en extrait les termes techniques et lance jusqu'à 8 recherches dans le profil **via le module RAG**, dans la langue de l'offre. Le profil envoyé commence toujours par sa localisation, son mode de travail et sa disponibilité ; les passages trouvés par les recherches sont ensuite limités à environ 3 000 tokens. Le LLM rédige ensuite le rapport. | Oui, le **modèle d'embeddings** pour les recherches |
| **Module 5 — CV** | Ajoute un lien de téléchargement du CV en PDF, dans la langue de la question | Non |

Quand une fiche de poste est détectée, le module matching passe en priorité : le routeur ne sollicite aucun autre module, mais le matching appelle lui-même le module RAG pour faire ses recherches dans le profil.

### Comment le module matching reconnaît une fiche de poste

Il distingue une annonce d'une question sur Narymane, avec des règles simples :

- **Ce qui est une question** : un message de moins de 200 caractères qui :
  - se termine par « ? » ;
  - ou parle d'elle (« elle », « she », « her », « Narymane ») sans désigner d'annonce (« ce poste », « this job », « fiche de poste »…).

  Ainsi, « Would she be a good fit for a remote role? » reste une question.
- **Les signes d'une annonce** :
  - des tournures d'offre (« nous recrutons », « vous maîtrisez », « H/F », « we are looking for », « you will », « nice to have »…) ;
  - des titres de rubrique en début de ligne (« Missions : », « Profil : », « Requirements: »…) ;
  - une fourchette de salaire (« 45-55k€ »).
- **Les indices** : des mots qu'on trouve aussi dans les questions (« CDI », « freelance », « remote », « poste »…), et une liste d'au moins 3 technologies.
- **Les règles de décision** :
  - deux signes suffisent ;
  - un seul signe suffit dans un texte long (200 caractères et plus), ou avec un indice ;
  - sans signe, il faut deux mots-clés plus une liste de technologies, ou deux mots-clés dans un texte de 300 caractères et plus.

**Limite connue** : une annonce d'une ligne en style télégraphique, sans aucune tournure d'offre (« Mission freelance 6 mois – Développeur Python / FastAPI – démarrage janvier »), n'est pas reconnue. Elle part alors au module RAG, qui répond quand même, mais sans rapport structuré. Ce choix est délibéré : une règle plus large prendrait des questions pour des annonces.

### Comment travaille le module RAG

1. Si la question renvoie à l'échange précédent (« ça », « les », « this »… en mots entiers), la **recherche** porte sur la question complétée par les 2 messages précédents. Le routage, lui, ne regarde que la question.
2. Le serveur détecte la **langue** de la question (FR/EN) et son **thème** (expérience, formation, projets, CV, blog). Une question générale (« parcours », « profil », « background ») sans thème précis est orientée vers le profil et l'expérience.
3. Le **modèle d'embeddings** transforme la question en vecteur.
4. **ChromaDB** renvoie les 12 passages les plus proches, filtrés par thème. Si rien d'assez proche n'est trouvé, il cherche à nouveau sans filtre.
5. Le serveur écarte les passages trop éloignés et, quand une même section existe en FR et en EN (reconnue par son document et sa position), ne garde que la langue de la question.
6. Il **reclasse** le reste selon les mots en commun, la présence de noms connus (entreprises, écoles, projets) et la distance.
7. Il garde les **5 meilleurs** et raccourcit les plus longs.

### L'appel final au LLM

Le serveur envoie au LLM, en un seul appel :
- **des règles strictes** : n'utiliser que le contexte fourni, ne rien inventer, répondre dans la langue de la question, ne jamais donner ni deviner l'âge ;
- **le contexte** rassemblé par les modules ;
- **les 6 derniers messages** de la conversation.

## Technologies

| Partie | Technologies |
|---|---|
| Site web | Next.js 16, React 19, TypeScript, Tailwind CSS 4, react-markdown |
| Serveur | Python, FastAPI, Uvicorn, pydantic-settings, httpx |
| Base vectorielle | ChromaDB |
| Embeddings | all-MiniLM-L6-v2 intégré à ChromaDB (prod), nomic-embed-text via Ollama (local) |
| LLM | API Groq (prod), Ollama (local) |
| CV PDF | fpdf2 (polices DejaVu), PDF générés au démarrage du serveur |
| Tests | pytest, avec un LLM simulé |
| Hébergement | Docker, Podman Compose (local), Railway (prod), domaine chez Namecheap |

## Deux modes, un seul code

Le même code tourne en local et en production. Seules les variables d'environnement changent :

| | Local (Podman / Docker Compose) | Production (Railway) |
|---|---|---|
| LLM | Ollama, `qwen2:1.5b` | Groq, `qwen/qwen3.8-27b` par défaut (sélecteur : GPT OSS 120B, GPT OSS 20B) |
| Embeddings | `nomic-embed-text` via Ollama | all-MiniLM-L6-v2 intégré à ChromaDB |
| ChromaDB | Conteneur séparé | Intégré au serveur |
| Conteneurs / services | 4 : site, serveur, ChromaDB, Ollama | 2 : site, serveur |
| `LLM_PROVIDER` | `ollama` | `groq` |
| `EMBEDDING_PROVIDER` | `ollama` | `default` |
| `CHROMA_MODE` | `http` | `embedded` |

## Lancer le projet en local

### Prérequis

- [Podman](https://podman.io/) avec podman-compose, ou [Docker](https://www.docker.com/) avec Docker Compose
- Au moins 8 Go de RAM pour la VM Podman (`podman machine set --memory 8192`), à cause d'Ollama

### Installation et démarrage

```bash
git clone https://github.com/chabanenary/asknarymane.git
cd asknarymane
cp .env.example .env              # les valeurs par défaut sont celles du mode local

podman compose up --build -d      # avec Docker : make dev

# Première fois uniquement : télécharger les modèles dans Ollama
podman compose exec ollama ollama pull nomic-embed-text
podman compose exec ollama ollama pull qwen2:1.5b
```

Au premier démarrage, le serveur charge automatiquement les documents du profil dans ChromaDB si la base est vide.

| Service | Adresse |
|---|---|
| Site web | http://localhost:3000 |
| API | http://localhost:8080 |
| CV PDF | http://localhost:8080/cv?lang=fr (ou `lang=en`) |

Arrêt : `podman compose down` (avec Docker : `make down`).

### Variables d'environnement (`.env`)

| Variable | Rôle | Local | Prod |
|---|---|---|---|
| `LLM_PROVIDER` | Fournisseur du LLM | `ollama` | `groq` |
| `OLLAMA_MODEL` | Modèle Ollama | `qwen2:1.5b` | — |
| `GROQ_API_KEY` | Clé API Groq ([console.groq.com](https://console.groq.com)), à garder secrète | — | votre clé |
| `GROQ_MODEL` | Modèle Groq par défaut | — | `qwen/qwen3.8-27b` |
| `EMBEDDING_PROVIDER` | Modèle d'embeddings | `ollama` | `default` |
| `CHROMA_MODE` | ChromaDB séparé ou intégré | `http` | `embedded` |

Le fichier `.env` n'est jamais commité. Le modèle de fichier est `.env.example`.

## Déploiement en production (Railway)

- Le repo GitHub est connecté à [Railway](https://railway.app) avec **2 services** :
  - **serveur** : construit avec le `Dockerfile` à la racine (voir `railway.json`) ;
  - **site web** : construit avec `frontend/Dockerfile`.
- **Chaque push sur `main` redéploie automatiquement** les deux services. Les tests ne sont pas lancés pendant ce déploiement : lancez-les avant de pousser (voir [Tests](#tests)).
- Variables à définir dans le dashboard Railway, pour le serveur : `LLM_PROVIDER=groq`, `EMBEDDING_PROVIDER=default`, `CHROMA_MODE=embedded`, `GROQ_API_KEY`, `GROQ_MODEL`.
- À chaque démarrage, le serveur recharge tous les documents du profil et régénère les deux CV PDF.
- Le domaine **asknarymane.com** (Namecheap) pointe vers Railway via un CNAME. Le HTTPS est géré par Railway.

## Mettre à jour le contenu du chatbot

Tout ce que le chatbot sait vient des fichiers Markdown de `documents/` (anglais) et `documents_fr/` (français).

- Modifiez **les deux langues** à chaque fois.
- Découpez chaque fichier en sections `## ` courtes, de 13 lignes maximum : le serveur découpe sur ces titres et raccourcit les sections trop longues.
- Le nom du dossier (`cv`, `experience`, `education`, `projects`, `blog`) sert de thème pour la recherche.
- Le CV PDF est généré à partir de `cv/CV_Narymane_Chabane.md`.

Pour appliquer les changements :

```bash
# En local : recharger les documents, puis redémarrer le serveur pour régénérer les CV PDF
podman compose exec backend python -m app.scripts.ingest
podman compose restart backend

# En production : il suffit de pousser sur main
```

## Tests

```bash
# Dans le conteneur
podman compose exec backend pip install pytest pytest-asyncio -q
podman compose exec backend pytest tests/ -v

# Ou sans conteneur
cd backend
python -m venv .venv
.venv/bin/pip install ".[dev]"
.venv/bin/python -m pytest -v
```

Les tests couvrent les endpoints, le routeur et les fonctions de recherche RAG, avec un LLM simulé. Il n'y a pas encore de tests pour le site web.

## Structure du projet

```
asknarymane/
├── backend/                  # Serveur FastAPI
│   ├── app/
│   │   ├── main.py           # Démarrage : chargement des documents + génération des CV PDF
│   │   ├── config.py         # Variables d'environnement (mode local / prod)
│   │   ├── routers/chat.py   # Endpoints /chat, /health, /config, /cv + règles envoyées au LLM
│   │   ├── services/
│   │   │   ├── agent.py      # Le routeur : choisit les modules selon les mots-clés
│   │   │   ├── rag.py        # Module RAG : recherche dans le profil (ChromaDB)
│   │   │   ├── embeddings.py # Choix du modèle d'embeddings
│   │   │   ├── llm.py        # Appel au LLM (Groq ou Ollama)
│   │   │   ├── github.py     # Module GitHub
│   │   │   ├── contact.py    # Module contact
│   │   │   ├── matching.py   # Module matching avec une fiche de poste
│   │   │   └── cv_pdf.py     # Module CV : génération des CV PDF
│   │   └── scripts/ingest.py # Chargement des documents dans ChromaDB
│   ├── tests/                # Tests pytest
│   └── Dockerfile            # Image du serveur en local
├── frontend/                 # Site web Next.js (src/components/ChatWidget.tsx = l'interface de chat)
│   └── Dockerfile
├── documents/                # Profil de Narymane en anglais
├── documents_fr/             # Profil de Narymane en français
├── Dockerfile                # Image du serveur en production (inclut les documents)
├── railway.json              # Configuration Railway du serveur
├── docker-compose.yml        # Les 4 conteneurs du mode local
├── .env.example              # Modèle de configuration
└── Makefile                  # Raccourcis Docker (make dev, make down, make ingest)
```

## Limites connues

- Les réponses arrivent en une seule fois, sans affichage progressif.
- L'API n'a ni authentification ni limitation de débit.
- Le free tier de Groq limite le nombre d'appels : il faut parfois patienter quelques secondes entre deux questions.
- La conversation n'est pas conservée après un rechargement de la page.
