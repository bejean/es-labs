# Extraction d'intention pour le RAG : transformer une question en requête, avant de générer

La plupart des tutoriels RAG s'arrêtent à la chaîne « question → recherche vectorielle → génération ». Ça fonctionne pour une FAQ ou une base de connaissances homogène. Ça échoue dès que les requêtes mélangent des contraintes exactes, des notions de tri ou de récence, et un corpus structuré en silos thématiques. L'extraction d'intention est la couche qui comble cet écart : un premier appel LLM qui traduit la demande de l'utilisateur en une requête exploitable par le moteur de recherche, avant toute génération.

Cet article décrit le principe, deux implémentations concrètes (un catalogue d'ouvrages et un corpus de presse généraliste), le choix des modèles, et se termine sur la question du runtime local (Ollama vs llama.cpp).

---

## 1. Définition et rôle

L'extraction d'intention est une étape préalable qui prend la requête en langage naturel et en produit une représentation structurée destinée au moteur de recherche. Elle ne répond pas à la question ; elle prépare le terrain pour que le retrieval ramène les bons documents.

Le point central est qu'une requête utilisateur mélange souvent trois natures d'information hétérogènes :

- des **contraintes structurées exactes** (auteur, éditeur, rubrique, site, date) qui vivent dans des champs typés, pas dans du texte libre ;
- une **intention sémantique floue** (thème, sujet, ambiance) qui relève de la recherche BM25 ou vectorielle ;
- des **signaux de tri, de récence ou de cardinalité** (« le dernier », « les nouveaux », « la liste ») qu'aucun embedding ne capture.

Envoyer la question brute à une recherche hybride traite ces trois natures comme du texte indifférencié. Résultat : « chez Viviane Hamy » devient un vecteur au lieu d'un filtre exact `publisher = "Viviane Hamy"`, et « le dernier » est simplement ignoré parce que la similarité sémantique n'a aucune notion de récence.

### Extraction d'intention ≠ workflow agentique

Ces deux niveaux sont souvent confondus. Ils ne le sont pas.

- **Extraction d'intention** : un appel LLM déterministe en amont qui transforme la requête en requête structurée. Léger, sans framework particulier.
- **Workflow agentique** (query rewrite itératif, multi-hop, self-correction, re-recherche sur rappel faible) : une orchestration où le système décide de relancer des recherches, décompose une question en sous-questions, boucle. Nettement plus lourd.

On peut mettre en place le premier sans le second. Le workflow agentique ne devient utile que pour des questions multi-hop (« compare la position de X et Y sur Z », qui exige plusieurs recherches distinctes puis agrégation) ou pour une boucle de rattrapage sur un retrieval défaillant.

### Quand l'extraction est utile — et quand elle ne l'est pas

L'extraction d'intention n'est pas un prérequis architectural universel. Trois signaux, indépendants, la rendent rentable :

1. **Contraintes structurées exactes dans la requête** (auteur, éditeur, rubrique précise).
2. **Notions de tri, récence ou cardinalité** (« le dernier », « les nouveaux », « la liste »).
3. **Corpus multi-domaines** où le filtrage par métadonnée modifie réellement le rappel.

Une base documentaire technique mono-thématique ne présente aucun de ces signaux : la question *est* la requête sémantique, et ajouter une extraction n'apporte que de la latence et une source d'erreur. À l'inverse, un catalogue commercial présente les trois.

La règle de fond : **la complexité de la pipeline doit être tirée par la nature des requêtes, pas ajoutée par défaut.** On instrumente, on mesure le rappel sur un jeu de questions réelles, et on ajoute l'extraction seulement là où le rappel plafonne à cause de contraintes non capturées par le sémantique.

Ce qui est réellement incontournable sur des silos de documents, ce n'est pas l'extraction d'intention — c'est la **séparation retrieval / génération** comme méthode de diagnostic, et l'évaluation systématique. L'extraction est un levier d'amélioration du retrieval, pas un fondement.

---

## 2. Architecture d'implémentation

La chaîne complète comporte quatre étapes, mais **seulement deux appels LLM**.

1. **Extraction d'intention** (appel LLM n°1) : question → JSON structuré (filtres + requête sémantique + tri + intention).
2. **Construction de la requête RAG** (transformation locale, gratuite) : réutilise la question d'origine et le champ `intent` extrait. Ce n'est pas un appel séparé.
3. **Interrogation Elasticsearch** : le JSON est traduit en requête Elasticsearch (filtres exacts en `bool/filter`, partie sémantique routée vers l'un des modes de recherche, tri et bornes de date appliqués).
4. **Génération RAG** (appel LLM n°2) : les top-N résultats sont fournis au modèle pour synthèse ou énumération.

L'erreur à éviter est de traiter l'étape 2 comme un troisième appel LLM : ce serait de la latence et du coût pour rien.

### Deux artefacts distincts à ne pas confondre

- **La requête Elasticsearch** : filtres + requête sémantique nettoyée + tri. Optimisée pour ramener les bons documents. Elle ne ressemble pas à une phrase.
- **La question au LLM de génération** : proche de la question d'origine, pour que le modèle présente, filtre et classe le corpus selon l'intention réelle.

Si l'on passe la requête Elasticsearch nettoyée au LLM de génération, on perd l'intention utilisateur. Les deux artefacts ont des rôles différents et coexistent.

### Garde-fous indépendants du modèle

Deux protections systématiques, quelle que soit la qualité du LLM d'extraction :

- **Forcer le mode JSON** du runtime (`format: "json"` sous Ollama) pour éliminer tout bavardage autour du JSON.
- **Valider la sortie** contre un schéma (Pydantic) et **résoudre les valeurs de champs fermés contre le référentiel réel** avant de bâtir le filtre Elasticsearch. Ne jamais faire confiance aveuglément à la sortie : un LLM produit volontiers `genre: "polar"` quand l'index attend `"policier"`, et le filtre échoue alors silencieusement.

Un bénéfice secondaire de cette sortie JSON structurée : elle devient un point de diagnostic net. Si le RAG rate, on voit immédiatement si c'est l'intention mal extraite (étape 1), le retrieval (étape 3) ou la génération (étape 4).

---

## 3. Cas d'usage 1 : catalogue d'ouvrages

Corpus : un catalogue de livres de tous types (romans, sciences, histoire, biographies…), avec des champs riches et majoritairement fermés : `author`, `publisher`, `genre`, `audience`, `language`, `publication_date`.

**Nature dominante : structurée.** L'essentiel de l'intention est composé de contraintes exactes. La part sémantique est parfois nulle.

### Exemples de décomposition

| Question | Filtres structurés | Requête sémantique | Tri / récence | Cardinalité |
|---|---|---|---|---|
| dernier livre de Fred Vargas chez Viviane Hamy | `author=Fred Vargas`, `publisher=Viviane Hamy` | — (aucune) | `sort date desc` | 1 |
| romans d'amour pendant la 2ᵈ GM | `genre=roman` | « histoire d'amour seconde guerre mondiale » | — | n |
| livre pour enfant sur les dinosaures | `audience=jeunesse` | « dinosaures » | — | n |
| nouveaux romans policiers scandinaves | `genre=policier`, `region=scandinave` | « polar nordique » | `sort date desc` + `date >= now-18M` | liste |

Deux observations structurantes :

- Le premier exemple **n'a aucune part sémantique**. Le passer à BM25 ou au vecteur serait une erreur : c'est une requête 100 % structurée + tri. Le LLM de génération n'a presque rien à produire, juste à restituer.
- « dernier » et « nouveaux » **ne peuvent pas** être satisfaits par similarité. Ils imposent un `sort` sur la date. C'est le piège classique du RAG catalogue.

### Schéma d'extraction

```json
{
  "filters": {
    "author": "Fred Vargas",
    "publisher": "Viviane Hamy"
  },
  "semantic_query": null,
  "sort": {"field": "publication_date", "order": "desc"},
  "recency": null,
  "size": 1,
  "intent": "single_latest"
}
```

Le champ `intent` (`single_latest`, `list`, `thematic`) doit remonter jusqu'au LLM de génération, parce qu'il détermine le comportement attendu : renvoyer un seul titre, énumérer, ou recommander selon un thème.

### Prompt d'extraction (catalogue)

Le point critique est d'injecter non seulement les champs filtrables, mais aussi **les valeurs autorisées** pour les champs à cardinalité fermée.

```
Tu es un analyseur de requêtes pour un moteur de recherche de catalogue de
livres. Tu transformes la demande de l'utilisateur en un objet JSON qui servira
à construire une requête Elasticsearch. Tu ne réponds PAS à la question.

CHAMPS FILTRABLES DISPONIBLES :
- author (texte libre)
- publisher (texte libre)
- genre (valeurs autorisées : roman, policier, science-fiction, fantasy,
  biographie, histoire, sciences, jeunesse, poésie, essai)
- audience (valeurs autorisées : adulte, jeunesse, adolescent)
- language (valeurs autorisées : français, anglais, autre)
- region (valeurs autorisées : scandinave, nord-américain, français,
  britannique, autre)
- publication_date (date)

RÈGLES :
- N'utilise QUE les champs et valeurs autorisés ci-dessus. Si une contrainte de
  l'utilisateur ne correspond à aucune valeur autorisée, ne crée pas de filtre :
  reporte-la dans "semantic_query".
- "filters" : contraintes exactes explicites. Omets un filtre non mentionné.
- "semantic_query" : thème, sujet ou ambiance à rechercher en texte libre.
  Null si la demande est purement structurée.
- "sort" : renseigne-le si récence exprimée ("dernier", "nouveau", "récent")
  → field "publication_date", order "desc". Null sinon.
- "recency" : borne temporelle si "nouveaux"/"récents" (ex. gte "now-18M").
- "size" : 1 si un seul ouvrage attendu, 20 pour une liste.
- "intent" : "single_latest", "list" ou "thematic".

Réponds UNIQUEMENT avec l'objet JSON, sans texte ni balises Markdown.

Exemple :
Question : "indique moi le dernier livre de fred vargas chez viviane hamy"
Réponse :
{"filters":{"author":"Fred Vargas","publisher":"Viviane Hamy"},"semantic_query":null,"sort":{"field":"publication_date","order":"desc"},"recency":null,"size":1,"intent":"single_latest"}
```

Un seul exemple few-shot suffit en général. On en ajoute un ou deux uniquement pour corriger une dérive précise (filtre inventé, tri oublié) — pas plus, l'excès rigidifie.

Sur ce corpus, un filtre faux renvoie **zéro résultat visible** : l'erreur est facile à détecter.

---

## 4. Cas d'usage 2 : presse généraliste

Corpus : articles de presse multi-sources, champs `site`, `date de parution`, `auteurs`, et `tag` (rubrique + sous-rubrique : sport → cyclisme, culture → cinéma, politique → élection présidentielle 2027…).

Le principe reste identique, mais le centre de gravité se déplace : **un catalogue répond à des requêtes de sélection, la presse répond à de vraies questions**. Quatre spécificités en découlent.

### 4.1 La part sémantique domine, les filtres sont secondaires

Beaucoup de questions de presse sont extractives et **sans filtre évident** (« quel président a reçu Messi et à quel endroit ? »). Aucun champ ne les contraint naturellement, et un tag mal posé (`tag=sport`) écarterait un article politique pertinent.

Règle à expliciter : n'appliquer un filtre de tag que si la question porte sur un **domaine**, pas sur un **fait ponctuel**. En cas de doute, privilégier la `semantic_query` et laisser le filtre vide.

### 4.2 Les tags sont une hiérarchie ouverte et évolutive

Contrairement aux 10 genres fermés du catalogue, les tags presse sont hiérarchiques (rubrique → sous-rubrique) et **à cardinalité croissante** : « élection présidentielle 2027 » est un tag événementiel qui n'existait pas l'an dernier. On ne peut pas injecter la liste exhaustive dans le prompt.

Approche recommandée : le LLM extrait un **tag candidat en texte libre**, résolu ensuite contre la liste réelle par un match exact/flou côté code. S'il matche → filtre ; sinon → bascule en `semantic_query`. C'est l'équivalent presse de la validation de référentiel, adapté à une cardinalité ouverte. Cet aiguillage est important car les tags événementiels sont souvent les plus discriminants pour le retrieval.

### 4.3 La date : distinguer parution et fait

La date porte trois rôles à séparer :

- **récence pure** (« les dernières infos sur… ») → `sort date desc`.
- **fenêtre événementielle** (« la préparation des Bleus au printemps 2026 ») → `range` borné.
- **date implicite dans le fait** — le piège majeur. Dans « dans quelle équipe Messi va jouer la Coupe du monde 2026 », le « 2026 » n'est **pas** une contrainte sur la date de parution : un article de mars 2026 répond parfaitement. Transformer ce « 2026 » en `range parution >= 2026` écarte des articles pertinents.

Règle à expliciter : distinguer la date **de parution** (champ filtrable) de la date **mentionnée dans le fait recherché** (qui appartient à `semantic_query`).

### 4.4 Le champ `site` sert au recoupement, pas au filtrage

Sauf mention explicite d'un média (« que dit franceinfo sur… »), on ne filtre pas par `site`. La diversité des sources est au contraire un atout pour le recoupement et la détection de contradictions. `site` est un filtre rare, activé seulement sur demande explicite.

### Exemple de décomposition (presse)

```json
{
  "filters": {
    "rubrique": "sport",
    "site": null,
    "author": null
  },
  "tag_candidates": ["cyclisme"],
  "semantic_query": "plus prestigieuse épreuve cyclisme sur route",
  "publication_range": null,
  "sort": null,
  "size": 20,
  "intent": "factual"
}
```

`tag_candidates` est délibérément séparé de `filters` : ces valeurs passent par l'étape de résolution contre les tags réels avant de devenir (ou non) des filtres. Les champs à cardinalité fermée (`rubrique`, `site`) vont directement dans `filters`.

Le champ `intent` est réoutillé pour la presse : `factual` (question extractive précise, peu ou pas de filtre, sémantique forte), `thematic` (panorama sur un sujet, filtre rubrique + tri date), `latest` (dernières infos, sort desc).

### Le risque propre à la presse : le sur-filtrage

Sur un catalogue, un filtre faux renvoie zéro résultat — visible. En presse, un filtre thématique ou temporel mal posé renvoie des **résultats plausibles mais faux**, bien plus difficiles à diagnostiquer. Le prompt d'extraction presse doit donc pencher, en cas de doute, vers la `semantic_query` plutôt que vers le filtre.

---

## 5. Choix des LLM

La chaîne comporte deux tâches de nature différente, qui n'appellent pas nécessairement le même modèle.

### Extraction d'intention (étape 1)

La tâche est de **respecter un schéma JSON strict et un référentiel de valeurs**, pas de synthétiser du texte. Critères : fidélité au format, respect des valeurs autorisées, latence faible (sur le chemin critique).

- **`qwen2.5:14b`** est un bon défaut : les modèles Qwen sont solides en extraction structurée et suivent bien les contraintes de valeurs.
- **`mistral-small:24b`** fonctionne, mais paie une latence inutile pour cette tâche.
- **Un modèle 3B** (type `llama3.2:3b`) ne doit pas être écarté par réflexe « tâche simple », ni adopté par réflexe « c'est léger ». Les petits modèles échouent souvent à rester dans un référentiel fermé et à produire du JSON propre. Mais c'est **mesurable** : si, sur les questions réelles, il produit du JSON valide et respecte les valeurs à 100 %, sa faible latence en fait le meilleur choix pour cette étape précise. C'est le seul endroit de la chaîne où un 3B a une vraie chance de suffire.

### Génération (étape 4)

Ici il faut de la synthèse multi-passages, éventuellement avec citations, en français long.

- Un modèle 3B est **insuffisant** : il ignore les contraintes (« only from context »), hallucine et gère mal le français long. À réserver à la mesure de latence, pas de qualité.
- Le plancher effectif est de l'ordre de **14B et au-delà** (`qwen2.5:14b`, `mistral-small:24b`).

### Deux causes de mauvaise génération à écarter avant de blâmer le modèle

Avant de remettre en cause le modèle de génération, deux causes plus fréquentes :

- **La troncature silencieuse du contexte.** Le paramètre `num_ctx` du runtime borne l'ensemble prompt système + question + passages + réponse. S'il est trop bas, une partie des passages est jetée sans erreur. À vérifier en premier (voir section 6).
- **Le type de question.** Une question de superlatif ou d'inférence (« la plus prestigieuse épreuve de cyclisme ») n'est pas extractive : aucun passage ne contient la réponse littérale. Avec un prompt « réponds uniquement à partir du contexte », le refus est le comportement correct, pas un bug. Il faut séparer les questions de test en extractives et inférentielles, et les évaluer distinctement.

La méthode de diagnostic reste constante : **isoler retrieval et génération**. Pour chaque question, vérifier que l'information est présente dans les top-N envoyés au modèle. Si non → problème de retrieval, qu'aucun prompt ne corrigera. Si oui mais réponse fausse → alors seulement le prompt, le modèle ou `num_ctx` sont en cause.

---

## 6. Runtime local : Ollama vs llama.cpp

Ollama est un **wrapper autour de llama.cpp** : ils partagent le même moteur d'inférence. Le choix ne porte donc pas sur la vitesse brute (l'écart est modeste et négligeable en usage interactif mono-utilisateur), mais sur le niveau de contrôle et la commodité.

### Le piège `num_ctx`, valable pour les deux

Le paramètre de fenêtre de contexte est la première cause de mauvaise génération RAG en local. Historiquement, Ollama utilisait un défaut très bas (2048 tokens dans le Modelfile de base). Le comportement récent dépend de la VRAM disponible (de l'ordre de 4k sous 24 Gio, 32k entre 24 et 48 Gio), mais le principe dangereux reste : **au-delà de la limite, Ollama tronque silencieusement le début du contexte, sans erreur ni avertissement**. Envoyer 20 passages de 2000 caractères (~11 000 tokens) à un contexte de 4096 signifie que le modèle ne voit qu'une fraction des passages.

Ordre de précédence à connaître : paramètre d'API > variable d'environnement `OLLAMA_CONTEXT_LENGTH` > `PARAMETER num_ctx` du Modelfile > défaut. Un réglage par requête l'emporte toujours.

```python
resp = client.chat.completions.create(
    model=model,
    messages=[...],
    temperature=0,                                   # factuel → déterministe
    extra_body={"options": {"num_ctx": 8192}},       # dimensionné sur le besoin réel
)
```

`num_ctx` plus grand = plus de VRAM et inférence plus lente ; si le KV cache déborde de la VRAM vers la RAM, la vitesse s'effondre (facteur 20 à 50). On dimensionne donc sur la taille réelle mesurée des prompts, pas au maximum. La commande `ollama ps` affiche le contexte réellement alloué au runtime — la vérification la plus fiable.

### Compter les tokens exactement

`num_ctx` compte des **tokens**, pas des mots ni des caractères. En français, l'ordre de grandeur est ~1 token pour 3–4 caractères. L'estimation `caractères / 3,5` suffit pour un ordre de grandeur.

Pour un compte exact, `/api/tokenize` **n'est pas un endpoint stable d'Ollama** (il renvoie 404 : c'est une demande de fonctionnalité récurrente, pas encore intégrée en release stable). Deux méthodes fiables :

- **`prompt_eval_count`** dans la réponse de `/api/generate` : le nombre exact de tokens d'entrée réellement traités. Avec `num_predict: 0`, on obtient le compte sans payer la génération. Limite : si le prompt dépasse la fenêtre, c'est la valeur de la fenêtre qui est renvoyée — mettre un `num_ctx` large pendant la mesure.
- **Le tokenizer du modèle via Hugging Face** (`AutoTokenizer`), hors ligne, exact et différent d'un modèle à l'autre.

### Quand rester sur Ollama, quand passer à llama.cpp

**Ollama** l'emporte pour la commodité : gestion des modèles (`pull`, `list`, `rm`), API OpenAI-compatible directe, Modelfiles, onboarding sans compilation ni connaissance du GGUF. C'est le choix par défaut raisonnable pour un stack RAG local, et il apparaît comme couche d'inférence dans la majorité des implémentations pratiques.

**llama.cpp** l'emporte pour le contrôle bas niveau : réglage fin du GPU offload, choix de la quantization, gestion du KV cache (`--cache-type-k`, `--cache-type-v`), extension de contexte via RoPE (`--rope-scaling`) — utile en recherche, mais dangereux en production car étendre au-delà du contexte d'entraînement dégrade la qualité. Ollama masque ces leviers.

En pratique : commencer sur Ollama, et ne migrer vers llama.cpp que si l'on se heurte à un mur précis (contrôle du KV cache, quantization spécifique, offload multi-GPU fin). Avant de migrer « pour la performance », mesurer le vrai goulot : c'est presque toujours la longueur de contexte, la qualité du modèle ou la latence au premier token — pas la vitesse d'inférence brute. Pour de la vraie concurrence multi-utilisateurs, ni l'un ni l'autre n'est adapté : on regarde alors vers des serveurs comme vLLM.

---

## Synthèse

L'extraction d'intention n'est pas un prérequis universel du RAG, mais un levier ciblé qui devient nécessaire dès que les requêtes portent des contraintes exactes, des notions de tri/récence, ou visent un corpus multi-domaines. Elle s'implémente avec un seul appel LLM supplémentaire produisant un JSON structuré et validé, distinct de la génération.

Les deux cas d'usage montrent le même squelette avec des centres de gravité opposés : le catalogue est dominé par le filtrage structuré (et un filtre faux se voit immédiatement) ; la presse est dominée par le sémantique, avec un risque de sur-filtrage silencieux qui impose de pencher vers la requête sémantique en cas de doute, de résoudre les tags ouverts contre le référentiel réel, et de ne jamais confondre date de parution et date du fait.

Côté modèles, l'extraction (JSON strict, référentiel fermé) et la génération (synthèse multi-passages) sont deux tâches distinctes : un 14B est un bon défaut pour les deux, un 3B mérite d'être testé sur l'extraction seule. Et quel que soit le runtime, la première chose à vérifier quand la génération déçoit n'est ni le prompt ni le modèle, mais la troncature silencieuse du contexte — le piège `num_ctx`.
