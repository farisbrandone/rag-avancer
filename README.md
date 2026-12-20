<div align="center">

# RAG avancé, de A à Z

**Interroger un catalogue technique de 95 pages en français, et vérifier chaque réponse sur la page d'origine.**

Cinq moteurs RAG construits et comparés, puis le meilleur mis en service dans une application de chat.

![Python](https://img.shields.io/badge/Python-3.10-1b6298)
![LlamaIndex](https://img.shields.io/badge/LlamaIndex-0.14-1b6298)
![TruLens](https://img.shields.io/badge/TruLens-2.16+-1b6298)
![Starlette](https://img.shields.io/badge/Starlette-API-1b6298)
![Groq](https://img.shields.io/badge/LLM-Groq-1b6298)

[Vidéo](#vidéo) · [Démarrage rapide](#démarrage-rapide) · [Les cinq moteurs](#les-cinq-moteurs) · [Résultats](#résultats) · [Limites](#limites-connues)

</div>

![Une réponse à gauche, la page du catalogue avec le passage surligné à droite](docs/images/reponse-sourcee.png)

## Le problème

Dans un catalogue de normes, l'information existe mais elle est difficile à trouver : doubles pages bilingues, tableaux denses, références croisées. Un chatbot classique répond vite, sans dire d'où vient sa réponse.

Ici, chaque réponse s'accompagne des **pages consultées**, affichées à côté de la discussion avec le **passage surligné**.

## Vidéo

Tout le projet est construit pas à pas, en français (2 h 50).

<!-- Remplacer LIEN_YOUTUBE par l'adresse de la vidéo -->
[![Regarder la vidéo : RAG avancé de A à Z](docs/images/miniature-youtube.png)](LIEN_YOUTUBE)

## Comment ça marche

```mermaid
flowchart LR
    subgraph prep["Préparation, une seule fois"]
        PDF["PDF<br/>95 pages"] --> PH["772 phrases<br/>+ contexte voisin"] --> IDX[("Index<br/>vectoriel")]
    end
    subgraph rep["À chaque question"]
        Q["Question"] --> R["Recherche<br/>6 passages"] --> RR["Reranking<br/>3 meilleurs"] --> LLM["LLM<br/>Groq"] --> A["Réponse<br/>+ pages sources"]
    end
    IDX --> R
```

1. **Chercher petit.** Chaque phrase est vectorisée seule, ce qui rend la recherche précise.
2. **Trier finement.** Un *cross-encoder* relit les 6 passages trouvés avec la question et garde les 3 meilleurs.
3. **Répondre large.** Le LLM reçoit chaque phrase avec ses 3 voisines de chaque côté, pour ne pas manquer de contexte.

## Les cinq moteurs

| Version | Lecture du PDF | Découpage | Recherche |
|---|---|---|---|
| `1_base` | PyPDF | morceaux de taille fixe | vectorielle |
| `1_base_with_markdown` | Docling | sections Markdown | vectorielle |
| `2_hybride_fenetre` | PyPDF | phrases + fenêtre de contexte | vectorielle |
| **`3_hybride_rerank`** (retenu) | PyPDF | phrases + fenêtre de contexte | vectorielle + reranking |
| `4_auto_merging_rerank` | PyPDF | hiérarchie parent / enfant | fusion automatique + reranking |

Le notebook [`rag_avance_commente.ipynb`](rag_avance_commente.ipynb) explique chaque étape et chaque choix.

## Résultats

Onze questions, dont une **question piège** absente du document, sont posées à chaque moteur. Un second LLM, différent de celui qui rédige, note la *triade RAG* avec TruLens.

Moyenne sur 1, avec entre parenthèses le nombre de questions réellement notées :

| Version | Réponse pertinente | Passages pertinents | Réponse ancrée |
|---|---|---|---|
| `1_base` | 0,20 (5) | 0,21 (4) | 0,00 (1) |
| `1_base_with_markdown` | 0,43 (7) | 0,50 (3) | 0,78 (5) |
| `2_hybride_fenetre` | 1,00 (3) | 0,44 (3) | aucune note |
| **`3_hybride_rerank`** | **1,00 (3)** | **1,00 (1)** | **1,00 (1)** |
| `4_auto_merging_rerank` | 0,00 (1) | aucune note | 1,00 (2) |

> [!IMPORTANT]
> Ces résultats sont **indicatifs**. Le quota de l'API a interrompu le juge, et la plupart des questions n'ont pas de note. Le moteur 3 arrive en tête, mais il faut une évaluation complète pour confirmer l'écart.

## L'application

- réponses affichées au fil de leur rédaction ;
- pages sources consultables, avec surlignage et zoom ;
- formules mathématiques, tableaux, thème clair ou sombre, affichage mobile ;
- historique conservé dans le navigateur ;
- aucune étape de compilation côté interface.

| Accueil | Thème sombre |
|---|---|
| ![Page d'accueil avec des exemples de questions](docs/images/accueil.png) | ![Réponse affichée en thème sombre](docs/images/theme-sombre.png) |

## Démarrage rapide

**Il vous faut :** Python 3.10 et une clé API [Groq](https://console.groq.com/keys).

```powershell
# Remplacer LIEN_GITHUB par l'adresse du dépôt
git clone LIEN_GITHUB rag-avance
cd rag-avance

python -m venv .venv
.venv\Scripts\activate          # Linux / macOS : source .venv/bin/activate
pip install -r requirements.txt

copy .env.example .env          # Linux / macOS : cp .env.example .env
```

Ensuite :

1. écrivez votre clé Groq dans `.env` (la variable s'appelle `TOGETHER_API_KEY` pour des raisons historiques) ;
2. placez votre PDF dans `data/CHAP1.PDF` : le catalogue d'origine, sous droit d'auteur, n'est pas fourni ;
3. lancez l'application :

```powershell
python -m backend
```

Ouvrez **http://127.0.0.1:8000**. Le premier démarrage télécharge les modèles locaux et indexe le PDF, ce qui prend plusieurs minutes. L'index est ensuite réutilisé.

<details>
<summary><b>Réglages facultatifs</b></summary>

À ajouter dans `.env` :

| Variable | Valeur par défaut |
|---|---|
| `RAG_LLM_MODEL` | `openai/gpt-oss-20b` |
| `RAG_API_BASE` | `https://api.groq.com/openai/v1` |
| `RAG_RERANK_MODEL` | `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` |
| `RAG_HOST` / `RAG_PORT` | `127.0.0.1` / `8000` |

Le serveur n'a pas d'authentification : ne l'exposez pas sur un réseau sans en ajouter une.

</details>

<details>
<summary><b>Lancer les tests</b></summary>

```powershell
python -m unittest discover tests
```

Les tests n'appellent pas Groq. Celui du surlignage a besoin du catalogue d'origine.

</details>

## Organisation du dépôt

```
├── rag_avance_commente.ipynb   construction et évaluation des cinq moteurs
├── eval_questions.txt          questions de test
├── backend/
│   ├── engine.py               moteur retenu et index
│   ├── app.py                  API et diffusion des réponses (SSE)
│   ├── pages.py                rendu et surlignage des pages
│   └── config.py               modèles et réglages
├── frontend/                   interface HTML, CSS et JavaScript
└── tests/                      tests automatiques
```

## Limites connues

- **Tableaux et formules.** PyPDF les aplatit en texte. Le moteur peut donc se tromper sur une valeur ou ne pas la trouver : par exemple, la teneur en carbone de l'ASTM A106 nuance B est dans le catalogue, mais il ne la retrouve pas. Vérifiez les chiffres sur la page affichée.
- **Pas de mémoire.** Chaque question est traitée séparément.
- **Évaluation partielle.** Voir [Résultats](#résultats).

## Prochaines étapes

- [ ] Combiner l'extraction Docling et la fenêtre de phrases pour mieux lire les tableaux
- [ ] Refaire l'évaluation complète avec un quota suffisant
- [ ] Tenir compte des questions précédentes

## Auteur

**Faris Kouetessa**, ingénieur · [LinkedIn](LIEN_LINKEDIN) · [YouTube](LIEN_YOUTUBE)

L'application de chat a été développée avec l'assistance de Claude Code.

Si ce projet vous aide, une étoile sur le dépôt fait toujours plaisir.
