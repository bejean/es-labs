# Apports de search-vector-lab à l'étude comparative

> Découvertes faites le 2026-12-02 dans search-vector-lab (laboratoire public des articles du blog d'Eolya,
> `bejean/search-vector-lab`, parcours `parcours/02-recherche-hybride.md`) en préparant l'article sur la
> recherche hybride. Elles concernent l'étude comparative d'es-labs. Document d'attente, à fusionner par
> l'utilisateur dans [`etude-comparative-ecarts-moteurs.md`](etude-comparative-ecarts-moteurs.md) (écarts
> entre moteurs) et [`etude-comparative-journal.md`](etude-comparative-journal.md) (chronologie, problèmes
> hors moteurs), selon la règle « Journal de l'étude comparative » de `CLAUDE.md`. La destination proposée
> est indiquée pour chaque point ; une fois fusionné, le point est retiré d'ici.

## Conditions

- Solr 10.1.0, OpenSearch 3.10.0, Elasticsearch 9.4.1 puis 9.5.7 (licence d'essai), un nœud chacun, sans
  sécurité ; copie du laboratoire sous le projet compose `svl-agent`.
- Modèles servis par TEI, hors des moteurs : `BAAI/bge-m3` et `BAAI/bge-reranker-v2-m3` sur la stack
  d'inférence GPU d'es-labs (TEI 1.9.3, float16), `intfloat/multilingual-e5-small` sur TEI 1.9.4 CPU.
- Corpus : introductions de 909, puis 3 700 articles de Wikipédia en français (six thèmes, CC BY-SA).
  Index en analyse standard ou française (`text_fr` pour Solr, `french` ailleurs), un champ `rerank_texte`
  (« titre. texte ») soumis au cross-encoder dans les trois moteurs, comme `rerank_text` d'es-labs (§11).
- Évaluation : 50 requêtes jugées (voir le dernier point).

## Écarts entre moteurs

### Solr : `shards.rows` fixe bien la fenêtre de fusion (→ §8)

- **Constat** (Solr 10.1.0, 909 documents, « fromage à pâte molle ») : sans `shards.rows`, chaque
  sous-requête de `/hybrid` ne rend que `start + rows` documents (10) malgré un `topK` de 50 ; plusieurs
  documents ont alors un score de 1/61 = 0,0164, comme s'ils n'étaient que dans une liste. Avec
  `"shards.rows": "50"` dans `params`, le classement rejoint celui d'une fenêtre de 50 dans les deux autres
  moteurs.
- **Apport** : le §8 dit que `shards.rows` « n'a pas été essayé » et que `limit` reste la solution en place.
  Il fonctionne en 10.1 sur un seul cœur ; il pourrait remplacer l'élargissement de `limit` suivi d'une
  troncature dans l'adaptateur Solr (non essayé dans es-labs).
- **Sources** : [SOLR-18290](https://issues.apache.org/jira/browse/SOLR-18290) (fermé, 10.1 et 9.11) et le
  [guide de Solr 10.1](https://solr.apache.org/guide/solr/10_1/query-guide/json-combined-query-dsl.html),
  déjà cités au §8.

### Solr 10.1 : pas de combinaison linéaire (→ §8)

- **Constat** : `combiner.algorithm=linear` est refusé (`Unknown Combining algorithm: linear`) ; seul `rrf`
  existe en 10.1. La [page du guide de Solr 10.1](https://solr.apache.org/guide/solr/10_1/query-guide/json-combined-query-dsl.html)
  ne documente que `rrf` (défaut).
- **Mesure** (dernier point) : sur 50 requêtes, la combinaison linéaire min-max à poids égaux fait mieux que
  le RRF dans Elasticsearch et OpenSearch (nDCG@10 0,816 contre 0,797 à 0,805) ; Solr ne peut pas en
  profiter sans fusion applicative.

### Elasticsearch `linear` et OpenSearch fusion `min_max` : mêmes scores (→ §8)

- **Constat** : le retriever `linear` d'Elasticsearch (`normalizer: minmax`, poids 0,3 / 0,7) et la requête
  `hybrid` d'OpenSearch 3.10 en mode fusion (`normalization: min_max`, `combination: arithmetic_mean`,
  `weights`) donnent exactement les mêmes scores (0,94263 pour Époisses, 909 documents) et les mêmes
  nDCG@10 sur les 50 requêtes, quels que soient les poids.
- **OpenSearch, mode fusion et pipeline** : la search pipeline (`score-ranker-processor`, `pagination_depth`
  50) donne exactement les scores RRF d'Elasticsearch ; le mode fusion de la 3.10 donne le même classement,
  avec deux scores différents dus à un ex æquo BM25 (Coulommiers et Langres, 5,0032) ordonné autrement dans
  sa jambe lexicale. La page [Fusion mode](https://docs.opensearch.org/latest/vector-search/ai-search/hybrid-search/fusion-mode/)
  porte la mention « Introduced 3.10 », sans mention expérimentale (relevé le 2026-12-02).
- **Vérification du 2026-12-03** (3 700 documents, « fromage à pâte molle ») :
  - **Syntaxe RRF du mode fusion** : la documentation demande `rrf` à la fois dans `normalization` (avec
    `parameters.rank_constant`) et dans `combination`. La forme courte, `combination: { technique: rrf,
    rank_constant: 60 }` seule (normalisation `min_max` par défaut), donne exactement les mêmes scores sur
    les 15 premiers documents, et les mêmes nDCG@10 sur les 50 requêtes : les deux formes sont équivalentes.
  - **Écart RRF Elasticsearch / OpenSearch** (nDCG@10 0,797 contre 0,805) : les jambes lexicale et kNN,
    lancées seules, rendent les 50 mêmes documents dans le même ordre dans les deux moteurs. Seul un
    ex æquo BM25 (documents 33208 et 32893, rangs 25 et 26) est rangé autrement dans la jambe lexicale de
    la requête `hybrid` : score RRF 0,022864 (rangs 26 et 29) au lieu de 0,023001 (rangs 25 et 29). Des
    ex æquo de ce type suffisent à expliquer 0,008 de nDCG@10 sur 50 requêtes. **Impact pour es-labs** :
    un écart de RRF entre ces deux moteurs n'indique pas une différence de jambe ; vérifier les ex æquo
    avant de l'attribuer à l'analyse ou au kNN.
  - **Reproductibilité** : sur quatre mesures successives, le RRF d'Elasticsearch varie de 0,797 à 0,799
    et celui d'OpenSearch de 0,804 à 0,805 ; le linéaire reste à 0,816. Une mesure lancée juste après
    l'indexation a donné 0,810 en linéaire dans les deux moteurs, puis 0,816 aux mesures suivantes (cause
    non établie : segments non fusionnés, ou vecteurs de requête calculés à nouveau sur GPU). **Impact pour
    es-labs** : ne pas conclure sur un écart inférieur à 0,01 d'une seule mesure ; répéter la mesure, et ne
    pas la lancer juste après l'indexation.
  - **Mode fusion, limites documentées** (3.10, page « Fusion mode ») : activé par défaut, désactivable par
    le réglage de cluster `plugins.neural_search.hybrid.fusion.enabled` ; tous les nœuds en 3.10 ou plus ;
    `window_size` 100 par défaut ; pas de `lower_bounds`/`upper_bounds`, de `scroll`, de `terminate_after`,
    d'`indices_boost`, ni de recherche inter-clusters ; tri autre que `_score`, agrégations, surlignage et
    `collapse` avec `inner_hits` relancent les sous-requêtes (coût). Nouveautés utilisables par l'adaptateur
    OpenSearch : requête `hybrid` imbriquée dans un `bool` ou un `dis_max`, paramètre `filter` propre,
    `rescore` sur la fenêtre fusionnée, `"fusion": "pipeline"` pour reprendre la configuration d'une
    pipeline existante.

### Elasticsearch : fenêtre par défaut du `rrf` (→ §8, confirmation)

- **Constat** (9.4.1 et 9.5.7) : sans `rank_window_size`, la fenêtre vaut 10, quelle que soit la `size`.
  Avec une `size` de 20 sans `rank_window_size`, la requête est refusée :
  `Validation Failed: 1: [rrf] requires [rank_window_size: 10] be greater than or equal to [size: 20];`.
  Avec la `size` par défaut, rien ne prévient que chaque jambe ne fournit que 10 documents.
- Confirme le §8 (« défaut 10, ≥ `size` »).

### Elasticsearch : score rendu par `text_similarity_reranker` (→ §10 ou §12, nouveau)

- **Constat** (9.5.7) : le score rendu n'est pas celui du modèle. Pour « petit gâteau en forme de
  coquillage », TEI `/rerank` donne 0,9934 à Madeleine (pâtisserie), 0,3184 à Croquignole ; Elasticsearch
  rend 1,9934 et 1,3181. OpenSearch (processeur `rerank`) rend le score du modèle, 0,9934.
- **Cause** : transformation documentée `score = max(score, 0) + min(exp(score), 1)`, pour éviter les scores
  négatifs : un score positif est augmenté de 1, un score négatif est projeté dans (0, 1)
  ([`text_similarity_reranker`](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/retrievers/text-similarity-reranker-retriever),
  qui donne aussi la transformation inverse). Introduite par la PR
  [elastic/elasticsearch#120930](https://github.com/elastic/elasticsearch/pull/120930) « Normalize negative
  scores for text_similarity_reranker retriever » (fusionnée), rétroportée en 8.16 et 8.17
  ([#121056](https://github.com/elastic/elasticsearch/pull/121056), [#121057](https://github.com/elastic/elasticsearch/pull/121057)) :
  elle concerne donc aussi la 9.4.1 d'es-labs (non vérifié dans es-labs).
- **Impact pour es-labs** : les scores de rerank d'Elasticsearch ne se comparent pas directement à ceux
  d'OpenSearch et du fallback Solr (score brut de TEI) ; un seuil (`min_score`) se pose sur l'échelle
  transformée. À vérifier dans l'affichage des scores de `/compare` et dans tout seuil commun.
- **Autre point** : `rank_window_size` du reranker doit être au moins égal à la `size`, sinon 400
  (`[text_similarity_reranker] requires [rank_window_size: 10] be greater than or equal to [size: 20]`) ;
  défaut 10 (documentation).

### OpenSearch : `_source` et processeur `rerank` (→ §11, nouveau)

- **Constat** (3.10.0) : le processeur `rerank` lit les `document_fields` dans le `_source` des résultats.
  Si le champ soumis au modèle (`rerank_texte`) est exclu du `_source` de la requête (`"_source": false`,
  ou une liste qui ne le contient pas, par exemple `["titre"]`), le processeur envoie des textes vides au
  modèle : tous les scores sont égaux (0,0179 sur le corpus de 909 documents), l'ordre reste celui de la
  fusion, et aucune erreur n'est levée. Avec `"_source": ["titre", "rerank_texte"]`, le rerank fonctionne.
- **Impact pour es-labs** : toute requête de l'adaptateur OpenSearch qui restreint `_source` (pour alléger la
  réponse) doit garder `rerank_text`, sans quoi le rerank devient silencieusement inopérant.
- **Littérature** (recherche du 2026-12-02 dans les issues et PR de `opensearch-project/neural-search`) :
  rien sur ce cas. Voisins : [#657](https://github.com/opensearch-project/neural-search/issues/657)
  (« reranking does not work for nested fields », fermé) et la PR
  [#1805](https://github.com/opensearch-project/neural-search/pull/1805) (extraction des champs imbriqués,
  fusionnée). La [documentation du processeur](https://docs.opensearch.org/latest/search-plugins/search-pipelines/rerank-processor/)
  ne dit pas que les champs doivent figurer dans le `_source` renvoyé. Le code lu au §11
  (`DocumentContextSourceFetcher`) lit le `_source` de chaque hit.

### Elasticsearch : licence en 9.5.7 (→ §18)

- **Constat** (Elasticsearch 9.5.7 jetable, licence `basic`) : kNN accepté ; `rrf`, `linear` et l'API
  d'inférence refusés en 403 (`current license is non-compliant for [Reciprocal Rank Fusion (RRF)]`,
  `[linear retriever]`, `[inference]`). Même comportement qu'en 9.4.1 ; le retriever `linear` est confirmé
  par test, en plus de la grille des souscriptions citée au §18.

### Reproductions sans changement (→ §9, §20, §22)

- **§9** (Solr 10.1.0) : avec `fields` à `id` et `score`, scores bruts d'une jambe (≈ 0,94 ou ≈ 5),
  `maxScore` juste (0,0317) ; [SOLR-18676](https://issues.apache.org/jira/browse/SOLR-18676) au statut
  « Patch Available », sans résolution ni version cible au 2026-12-02 (API Jira ; dernière mise à jour le 2026-11-20).
- **§20** : reproduit en 9.4.1 et en 9.5.7 (index `semantic_text` de 300 documents,
  `.multilingual-e5-small-elasticsearch`) : sous un `rrf` de fenêtre 50, la requête `semantic` fournit
  10 candidats, la requête `knn` avec `k` 50 en fournit 50.
- **§22** : avec une fenêtre de 50, Elasticsearch et OpenSearch rendent 0 document à `from` 50 ; Solr en rend
  encore 10 à `offset` 50.

### Elasticsearch 9.5.7 (→ conditions de comparaison)

- 9.5.7 est la dernière version publiée au 2026-12-02 (release GitHub du 2026-11-23 ; une 9.6.0 apparaît
  dans `artifacts-api.elastic.co`, sans release GitHub). Mise à jour en place depuis la 9.4.1 : l'essai de
  licence est conservé. Sur les 19 configurations évaluées (dernier point), les mesures sont identiques à
  la 9.4.1 à 0,002 près (graphe HNSW reconstruit), et tous les constats ci-dessus se reproduisent. Utile si
  es-labs passe en 9.5.

## Hors moteurs (→ journal)

- **TEI `/embed` : 32 textes au plus par appel** (1.9.4 CPU, défaut de `--max-client-batch-size`) : au-delà,
  422 Unprocessable Entity. search-vector-lab découpe les envois par lots de 32 (`outils/modeles.py`).
- **Solr : `config: "_default"` partagé** : des collections créées par l'API Collections avec
  `"config": "_default"` partagent le même configset ; la deuxième échoue si la première a modifié le schéma
  (type de champ déjà déclaré). Sans `config`, Solr crée une copie `<collection>.AUTOCREATED` par
  collection. Concerne es-labs s'il crée plusieurs collections depuis `_default`.

## Évaluation quantitative (→ specs, lot 5 « évaluation quantitative »)

search-vector-lab dispose maintenant d'une évaluation par jugements, réutilisable pour le lot 5 d'es-labs :

- **Outil** : `outils/evaluer.py` (`make evaluer`, `make pool-jugements`) : nDCG@10, rappel@10 et rappel@50
  de 19 configurations sur les trois moteurs (BM25 standard ou français, kNN par défaut ou sans perte, E5 ou
  bge-m3, RRF avec plusieurs fenêtres et constantes, linéaire avec plusieurs poids, rerank sur 20 ou 50
  documents ; rerank applicatif pour Solr).
- **Jugements** : `donnees/jugements-wikipedia.jsonl`, 50 requêtes (15 noms propres ou codes,
  21 reformulations, 14 mixtes), environ 4 000 documents notés 0, 1 ou 2 par pooling des top 20 de toutes
  les configurations ; notes proposées par un modèle de langage, en cours de relecture par l'utilisateur.
- **Résultats** (3 700 documents, nDCG@10, Solr / Elasticsearch / OpenSearch ; tableau complet dans
  `parcours/02-recherche-hybride.md` de search-vector-lab) :
  - BM25 standard 0,732 / 0,745 / 0,745 ; BM25 français 0,764 / 0,774 / 0,774 ; `titre^3` 0,533 / 0,535 / 0,535 ;
  - kNN E5 par défaut 0,621 / 0,667 / 0,658, sans perte 0,658 / 0,667 / 0,668 ; kNN bge-m3 0,724 partout ;
  - RRF français bge-m3 0,791 / 0,797 / 0,805 ; linéaire 0,5 / 0,5 : — / 0,816 / 0,816 ;
  - RRF + rerank de 50 documents : 0,867 dans les trois moteurs ; linéaire + rerank 0,868 / 0,869.
- **Constats utiles à l'étude** :
  - le rerank par cross-encoder efface les écarts entre moteurs (0,867 partout) : les différences de jambe
    lexicale et de fusion ne comptent plus qu'à travers le rappel@50 ;
  - le kNN de Solr aux réglages par défaut perd de la qualité sur le corpus de 3 700 documents (0,621 contre
    0,658 avec `efSearchScaleFactor` 4), alors que l'écart était de 0,004 sur 909 documents : rejoint §6
    et §7 (rappel du HNSW, dépendance à la taille et aux segments) ;
  - latence médiane (TEI sur GPU) : 2 à 14 ms sans rerank, 177 à 200 ms avec rerank de 50 documents.
