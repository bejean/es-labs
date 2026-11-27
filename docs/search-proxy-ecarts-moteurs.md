# Écarts entre Elasticsearch, OpenSearch et Solr (`search_proxy`)

> Base de connaissances des écarts de comportement rencontrés en faisant
> tourner les mêmes scénarios de recherche sur Elasticsearch 9.4.1,
> OpenSearch 3.10.0 et Solr 10.1.0, avec leurs fonctions natives. Pour chaque
> écart : constat, cause, solutions essayées, résultat, et ce qui reste
> impossible. Ce document fait autorité sur les écarts ; il sert de matière à
> la synthèse finale et à un article de blog. Il est complété à chaque lot.
>
> Contexte, architecture et résultats chiffrés par lot :
> [`specs-search-multi-backend.md`](specs-search-multi-backend.md).
> Dernière mise à jour : 2026-11-27 (lots 1 à 3, mesure HNSW et segments, file kNN Solr alignée).

## Conditions de comparaison

- **Corpus** : blog Elastic en français, 490 articles
  (`data/output-clean/elastic-blog-fr`), même index logique
  `crawl-semantic-m3-fr-elastic-blog-fr` dans les trois moteurs.
- **Modèles communs** (règle d'équité) : les trois moteurs appellent les
  mêmes serveurs TEI, `BAAI/bge-m3` (embeddings, 1024 dims) et
  `BAAI/bge-reranker-v2-m3` (cross-encoder). Exception : le rerank de l'ES
  passe par un import Eland du même modèle dans le cluster (endpoint
  `rerank-fr`), pas par TEI.
- **Mêmes réglages applicatifs** : requête lexicale, fenêtres RRF et rerank,
  `rank_constant` repris du prototype `themes/semantic_search`.
- **Mesure** : recouvrement du top 5 avec l'ES et latence côté client, sur la
  requête « comment améliorer la pertinence de la recherche sémantique ».
  Une seule requête : les chiffres sont indicatifs (pas d'évaluation nDCG,
  lot 5 hors périmètre).
- **Contrôle** : à modèle égal, la similarité cosinus d'un même document vaut
  0,81 dans OpenSearch et dans Solr (POC, lot 1). Les écarts ci-dessous
  viennent donc des moteurs, pas des modèles.

## Synthèse

| # | Domaine | Écart | Alignable ? | État |
|---|---|---|---|---|
| 1 | BM25 | Requête multi-champs centrée termes (Solr) vs centrée champs (ES/OS) | oui | **aligné** (5/5) |
| 2 | BM25 | Formule ES « legacy » : scores ×2,2 | sans objet (constante) | accepté |
| 3 | BM25 | Documents supprimés comptés dans l'IDF de l'ES | oui | **aligné** par purge |
| 4 | Analyse | Analyseurs français | déjà identiques | vérifié |
| 5 | Sémantique | Découpage en chunks différent (ou absent dans Solr) | partiellement | 0,44 sans découpage, 0,72 avec (10 requêtes) |
| 6 | Sémantique | Quantification `bbq_hnsw` dans l'ES seulement | non testé | ouvert |
| 7 | Sémantique | HNSW approximatif : résultats qui bougent avec la segmentation | en partie (file de candidats, segments figés) | file Solr alignée sur l'ES |
| 8 | Hybride | Fenêtre RRF exprimée différemment ; pas de fenêtre dans Solr | oui | aligné par `limit` |
| 9 | Hybride | Score RRF faux dans Solr avec `fields: ["id","score"]` | oui | contourné |
| 10 | Rerank | Pas de cross-encoder natif dans Solr | non | fallback applicatif, même ordre |
| 11 | Rerank | Texte soumis au reranker assemblé par OpenSearch | oui | aligné (`rerank_text`) |
| 12 | Rerank | Latences de rerank ES très variables | — | à vérifier |
| 13 | Ingestion | Coût et limites des appels d'inférence à l'indexation | oui | contourné |
| 14 | Ingestion | OpenSearch : création implicite d'index impossible avec `semantic` | oui | contourné |
| 15 | Configuration | Particularités des connecteurs OpenSearch | oui | contourné |
| 16 | Configuration | Particularités du module language-models de Solr | oui | contourné |
| 17 | Fonctions | Sparse, highlight sémantique, GPU : absents dans Solr | non | hors axe commun |
| 18 | Licence | Fonctions ES utilisées soumises à licence | non | constat |

## 1. BM25 : requête centrée sur les termes ou sur les champs

- **Constat** : avec les mêmes champs (`title^3 meta_description^2
  headings^2 body`), Solr ne recoupait l'ES que sur 3/5 en `bm25`, alors
  qu'OpenSearch était à 4/5.
- **Cause** : le prototype utilise `multi_match` de type `best_fields`.
  Cette requête est **centrée sur les champs** : chaque champ score tous les
  termes, puis on garde le meilleur champ. L'`edismax` de Solr sur plusieurs
  champs est **centré sur les termes** : pour chaque terme on garde le
  meilleur champ, puis on additionne les termes. Un article qui a un terme
  dans le titre et un autre dans le corps est donc favorisé par Solr.
  Requêtes parsées :
  - ES : `max( 2×meta(t1…t5), 2×headings(t1…t5), body(t1…t5), 3×title(t1…t5) )` ;
  - Solr `edismax` : `Σ sur ti de max( 2×meta:ti, 2×headings:ti, 3×title:ti, body:ti )`.
- **Solutions essayées** :
  - `edismax` avec `tie=0` : reste centré sur les termes. Avec `sow=false`
    (défaut) et des champs de même analyseur, `edismax` ne sait pas faire
    autrement ;
  - `{!maxscore}` en préfixe d'une requête `lucene` dans le JSON DSL : ignoré,
    on obtient une somme et non un maximum ;
  - **retenue** : la clé `maxscore` du JSON DSL, avec une sous-requête
    `edismax` par champ et `tie: 0`. Solr produit alors une disjonction
    (`|`), soit exactement la structure de `best_fields`. La requête
    utilisateur passe par un paramètre (`v=$sp_q`), jamais dans la chaîne.
- **Résultat** : Solr renvoie les mêmes scores qu'OpenSearch au dix-millième
  (15,4542 ; 8,3380 ; 7,2453…) et, après la purge du §3, les trois moteurs
  ont le même top 5 (5/5).

## 2. BM25 : scores de l'ES multipliés par 2,2

- **Constat** : pour le même document, l'ES donne 33,99 et
  OpenSearch / Solr 15,45.
- **Cause** : l'ES calcule le BM25 avec l'ancienne formule de Lucene, qui
  multiplie par `k1 + 1` (= 2,2). L'explication du score le montre : le poids
  du champ `title` vaut `6,6 × idf × tf` dans l'ES contre `3 × idf × tf` dans
  OpenSearch (boost 3 × 2,2).
- **Impact** : aucun sur le classement d'une requête BM25 seule (facteur
  constant). Les scores bruts ne sont simplement pas comparables d'un moteur
  à l'autre. Aucun impact non plus sur le RRF, qui ne regarde que les rangs.

## 3. BM25 : documents supprimés dans les statistiques de l'ES

- **Constat** : même après l'alignement du §1, l'ES gardait un 4ᵉ résultat
  différent ; ses IDF différaient légèrement (`title:pertinenc` : 5,873
  contre 5,791).
- **Cause** : l'index ES contenait 381 documents supprimés, restes des
  réingestions. Lucene les compte dans `N` et `n` de l'IDF tant que les
  segments ne sont pas fusionnés. OpenSearch et Solr n'en avaient aucun.
- **Solution testée** : `POST <index>/_forcemerge?only_expunge_deletes=true`
  (sans perte de données). Résultat : 0 document supprimé, top 5 identique
  dans les trois moteurs (5/5), scores ES = scores OpenSearch × 2,2.
- **À retenir** : pour comparer des moteurs, partir d'index fraîchement créés
  ou purger les suppressions avant de mesurer. Dans un index vivant, ce biais
  existe dans les trois moteurs.
- **Effet de bord** : la fusion a changé les segments, donc les graphes HNSW
  de l'ES (§7).

## 4. Analyse du texte : identique

- **Vérifié** à l'indexation et à la recherche, avec l'API d'analyse de chaque
  moteur, sur un texte qui teste l'élision, les accents, les pluriels et les
  mots vides. Les trois moteurs rendent les mêmes 11 tokens.

| Étape | Elasticsearch 9.4 | OpenSearch 3.10 | Solr 10.1 |
|---|---|---|---|
| Déclaration | analyseur intégré `french` | analyseur intégré `french` (mapping dérivé des composants ES) | `text_fr` du configset, choisi par `text_${search.proxy.lang}` |
| Tokenizer | `standard` | `standard` | `StandardTokenizer` |
| Élision | articles `l m t qu n s j d c jusqu quoiqu lorsqu puisqu`, casse ignorée | idem | `ElisionFilter`, `lang/contractions_fr.txt` (mêmes 13 articles) |
| Minuscules | `lowercase` | `lowercase` | `LowerCaseFilter` |
| Mots vides | `_french_` (liste Snowball de Lucene) | idem | `lang/stopwords_fr.txt` (même liste, format Snowball) |
| Mots protégés | `keyword_marker` vide | idem | — |
| Racinisation | `light_french` | `light_french` | `FrenchLightStemFilter` |
| À la recherche | même analyseur | même analyseur | même analyseur |
| Similarité | BM25 k1 1,2, b 0,75 (formule legacy, §2) | BM25 k1 1,2, b 0,75 | BM25 k1 1,2, b 0,75 |

- **Piège évité** : le schéma Solr d'origine utilisait `text_general` (sans
  racinisation française). Le champ doit être typé selon la langue de
  l'index ; Solr accepte une propriété de core dans l'attribut `type`.

## 5. Sémantique : découpage en chunks

- **Constat** : même modèle, mêmes données, mais le top 5 sémantique ne
  recoupe l'ES qu'à 1/5 (OpenSearch) et 1/5 à 3/5 (Solr).
- **Cause** : chaque moteur découpe différemment, et les scores cosinus sont
  très serrés (0,79 à 0,81) : un léger changement de découpage suffit à
  réordonner.

| | Elasticsearch | OpenSearch | Solr |
|---|---|---|---|
| Découpage natif | `semantic_text` : `sentence`, 250 mots, 1 phrase de recouvrement | champ `semantic` : `fixed_token_length`, 250 tokens, recouvrement 10 % | **aucun** : un vecteur par champ et par document |
| Équivalent par phrase | — | **impossible** (pas de découpage par phrase) | — |
| Contournement | — | — | variante `solr-chunks` : découpage par l'application (phrases, 250 mots, 1 phrase de recouvrement), vecteurs calculés via TEI, chunks indexés en documents enfants, requête native `knn_text_to_vector` + `childrenOf` (meilleur chunk) |

- **Solutions essayées** :
  - OpenSearch : `fixed_token_length` 250 / 10 %, le plus proche disponible ;
  - Solr natif (`solr`) : un vecteur par article, TEI tronque au-delà de
    8 192 tokens (articles de 1 300 mots en médiane, 6 100 au plus) ;
  - Solr fallback (`solr-chunks`) : découpage calqué sur l'ES. La chaîne
    native `TextToVectorUpdateProcessorFactory` ne vectorise ni les
    documents enfants ni un champ multivalué : le calcul des vecteurs doit
    sortir du moteur.
- **Résultat sur une requête** : peu concluant (2/5 puis 1/5 selon l'état
  des segments ES, contre 2/5 puis 3/5 pour un vecteur par article).
- **Résultat sur 10 requêtes** (recouvrement moyen du top 5 avec l'ES, après
  l'alignement de la file de candidats du §7) :

  | | `semantic` | `hybrid` |
  |---|---|---|
  | OpenSearch (découpage natif `fixed_token_length`) | 0,72 | 0,80 |
  | `solr` (un vecteur par article) | 0,44 | 0,64 |
  | `solr-chunks` (découpage applicatif calqué sur l'ES) | 0,72 | 0,88 |

  Le découpage est donc le premier facteur d'écart en sémantique : sans lui,
  Solr ne retrouve qu'un peu moins de la moitié des documents de l'ES ; avec
  un découpage proche, il rejoint OpenSearch. Le reste de l'écart tient au
  découpage pas tout à fait identique, à la quantification (§6) et à la
  recherche approchée (§7). Une seule requête ne suffit pas à conclure.
- **Impossible** : découpage par phrase dans OpenSearch ; découpage et
  vectorisation de chunks dans Solr sans code applicatif.

## 6. Sémantique : quantification des vecteurs

- **Constat** : l'ES indexe les vecteurs `semantic_text` en `bbq_hnsw`
  (quantification binaire, `crawler-mappings-semantic-m3-fr.json`).
  OpenSearch et Solr gardent des vecteurs float.
- **Impact supposé** : un rappel et un ordre légèrement différents à scores
  serrés. **Non isolé** : il faudrait un index ES en `hnsw` float (ou une
  quantification équivalente ailleurs) et une mesure sur plusieurs requêtes.
  Candidat pour le lot 5 (évaluation).

## 7. Sémantique : HNSW approximatif et segmentation de l'index Lucene

### Constat

- Après la fusion des segments de l'index ES (§3), sans aucun autre
  changement, les recouvrements sémantiques avec l'ES ont bougé : `solr`
  2/5 → 3/5, `solr-chunks` 2/5 → 1/5.
- Mesure dédiée sur Solr (ci-dessous) : fusionner l'index en un seul segment
  fait chuter le rappel de la recherche par chunks de 0,90 à 0,76, avec un
  0/5 sur une requête.

### Le phénomène

L'ES et Solr utilisent le HNSW de Lucene. OpenSearch, dans cette
configuration, utilise le moteur **faiss** (le champ `semantic` crée un
`knn_vector` `engine: faiss`, `hnsw`), mais garde le même principe d'un index
vectoriel par segment Lucene. Trois propriétés en découlent :

1. **Un graphe HNSW par segment.** Un index Lucene est une suite de
   segments immuables. Le format vectoriel HNSW (`Lucene99HnswVectorsFormat`
   et ses variantes quantifiées) construit un graphe **dans chaque segment**.
   La documentation ES le montre indirectement : changer le type d'index d'un
   `dense_vector` ne s'applique qu'aux nouveaux segments, et il faut
   réindexer ou fusionner pour tout convertir [ES-dense-vector].
2. **Une recherche par segment, puis une fusion.** Une requête kNN
   (`KnnFloatVectorQuery`) parcourt le graphe de chaque segment avec une
   file de `k` candidats, puis garde les `k` meilleurs de l'ensemble.
   L'ES ajoute un niveau : `k` et `num_candidates` s'entendent **par shard**,
   et le shard parcourt chacun de ses segments [ES-knn].
3. **Une recherche gloutonne.** HNSW part d'un point d'entrée et se déplace
   vers les voisins les plus proches de la requête, en gardant une file de
   candidats de taille `ef` [HNSW]. Plus la file est petite, plus la
   recherche risque de s'arrêter dans un minimum local : une zone du graphe
   où aucun voisin n'est meilleur, alors que de meilleurs vecteurs existent
   ailleurs. La taille de cette file est réglée différemment dans chaque
   moteur (relevé du 2026-11-27 sur l'index du blog) :

   | | Elasticsearch 9.4 | OpenSearch 3.10 | Solr 10.1 |
   |---|---|---|---|
   | Implémentation | HNSW Lucene, `bbq_hnsw` (bfloat16 + quantification binaire) | faiss HNSW, vecteurs float | HNSW Lucene, vecteurs float |
   | Construction | `m: 16`, `ef_construction: 100` | défauts faiss (non relevés) | défauts Solr : 16 connexions, largeur 100 |
   | File à la recherche | `num_candidates` = 1,5 × `k`, porté à `k × oversample` = **3 × `k`** par le rescoring `bbq` [ES-knn] | `index.knn.algo_param.ef_search` = **100**, quel que soit `k` | **`topK`** : la file vaut le nombre de résultats demandés |

Conséquence : **le nombre de segments change la quantité d'exploration.**
Avec N segments, la requête lance N recherches indépendantes, chacune avec
sa propre file et son propre point d'entrée, sur un graphe plus petit. Le
total des candidats examinés approche N × `k`. Fusionner en un segment
remplace ces N recherches par une seule, sur un graphe plus grand, avec une
seule file de `k`. Le rappel peut alors **baisser**, contrairement à
l'intuition, et le résultat change.

La segmentation, elle, n'est pas maîtrisée :

- elle dépend du rythme d'ingestion (flush du tampon mémoire, lots `_bulk`,
  commits), des réingestions, des suppressions et de la politique de fusion
  de chaque moteur ;
- deux moteurs qui reçoivent les mêmes documents n'ont donc pas les mêmes
  segments (au moment de la mesure : 5 dans l'ES, 9 dans OpenSearch, 7 puis 1
  dans Solr), ni les mêmes graphes ;
- un même index change de comportement au fil des fusions automatiques, sans
  rien changer aux données.

Lucene a depuis optimisé la recherche multi-segments : les segments
partagent le score minimal compétitif global pour arrêter plus tôt la
recherche dans les segments peu prometteurs (GITHUB#12962, étendu aux
requêtes kNN sur des enfants par GITHUB#13121) [Lucene-changes]. Ce
mécanisme accélère la recherche, mais elle reste approximative et
dépendante des segments.

### Mesure

Variante `solr` : un vecteur float par article, sans quantification. On peut
donc calculer la vérité exacte (cosinus exhaustif en Python sur tous les
vecteurs stockés) et la comparer au kNN de Solr. 10 requêtes françaises,
rappel@5 moyen par rapport au top 5 exact :

| Requête Solr | 7 segments | 1 segment (après `optimize`) |
|---|---|---|
| vecteur de l'article, `topK=5` (490 vecteurs) | 1,00 | 1,00 |
| vecteur de l'article, `topK=50` | 1,00 | 1,00 |
| meilleur chunk, `topK=5` (3 645 vecteurs) | **0,90** | **0,76** |
| meilleur chunk, `topK=15` (file de l'ES pour `k=5`) | — | 0,88 |
| meilleur chunk, `topK=50` | 1,00 | 1,00 |

Détail de la requête « recherche vectorielle et embeddings », un seul
segment, recherche par chunks :

| `topK` | Meilleur score trouvé | Documents du top 5 exact retrouvés |
|---|---|---|
| exact | 0,7894 | 5/5 |
| 5 | 0,7525 | 0/5 |
| 10 | 0,7590 | 1/5 |
| 20 | 0,7615 | 2/5 |
| 50 | 0,7894 | 5/5 |

Avec une file de 5, la recherche s'arrête dans une zone du graphe dont le
meilleur chunk vaut 0,7525, alors que le vrai meilleur vaut 0,7894. La même
requête sans regroupement par article (`childrenOf` retiré) tombe dans la
même zone : c'est la recherche dans le graphe qui échoue, pas le
regroupement.

Pourquoi les vecteurs d'article ne sont pas touchés : 490 vecteurs forment
un petit graphe, facile à parcourir même avec une file de 5. Les 3 645
chunks forment un graphe sept fois plus grand.

### Ce qui est alignable, et comment

- **Élargir la file de candidats**, indépendamment du nombre de résultats :
  - ES : `num_candidates` (par défaut 1,5 × `k`). Pour les vecteurs
    quantifiés `bbq_hnsw`, la relecture des vecteurs complets
    (`rescore_vector`) porte `num_candidates` à au moins `k × oversample`
    [ES-knn] ;
  - Solr : seul `topK` a été utilisé ici. Demander `topK` plus grand que le
    nombre de résultats voulus et ne garder que les premiers revient au même
    (`topK=50` : rappel 1,00) ;
  - OpenSearch : `ef_search` (100 par défaut) donne déjà une file bien plus
    large que celle de l'ES pour un top 5 ou un top 10. Non modifié.
- **Solution appliquée à l'adaptateur Solr** (2026-11-27) : il demandait
  `topK = k`. Il demande maintenant `topK = 3 × k`, la file effective de l'ES
  avec `bbq_hnsw`, et ne garde que les `k` premiers (constante
  `KNN_CANDIDATES_FACTOR`, en `semantic` comme dans la jambe vectorielle de
  l'hybride). Résultats :
  - rappel@5 de la recherche par chunks, index en un segment : 0,76 → 0,88
    (`topK=15`) ;
  - recouvrement moyen de `solr-chunks` avec l'ES sur 10 requêtes : 0,66 →
    0,72 en `semantic`, 0,86 → 0,88 en `hybrid` ;
  - variante `solr` (vecteur par article) : inchangée (0,44 et 0,64), son
    graphe de 490 vecteurs était déjà parcouru exactement.
- **Pour mesurer** : figer la segmentation (même nombre de segments, ou
  fusion en un segment partout) avant de comparer, et vérifier l'état des
  segments (`_cat/segments`, `/admin/segments`) avec chaque série de mesures.

### Ce qui reste impossible

- Obtenir des graphes HNSW identiques dans deux moteurs : la construction
  dépend de l'ordre d'insertion, du découpage en segments et de l'historique
  des fusions, propres à chaque moteur.
- Garantir un résultat stable dans le temps sur un index vivant : les
  fusions automatiques changent les graphes. Seule une recherche exacte
  (exhaustive) donne un résultat indépendant des segments, au prix de la
  latence.

Mesure en attente : le rappel de l'ES et d'OpenSearch face à leur propre
recherche exhaustive, pour séparer l'effet du découpage de celui de
l'approximation. Objectif et méthode : [`OUT_OF_SCOPE.md`](../OUT_OF_SCOPE.md)
(« Rappel kNN des trois moteurs face à une recherche exhaustive »).

### Références

- [HNSW] Yu. A. Malkov, D. A. Yashunin, *Efficient and robust approximate
  nearest neighbor search using Hierarchical Navigable Small World graphs*,
  [arXiv:1603.09320](https://arxiv.org/abs/1603.09320) : recherche
  gloutonne, file de candidats `ef`, minima locaux.
- [ES-knn] Elasticsearch, *knn query* : `k` et `num_candidates` par shard,
  `num_candidates` par défaut à 1,5 × `k`, effet de `rescore_vector`
  ([doc](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-knn-query),
  source `docs/reference/query-languages/query-dsl/query-dsl-knn-query.md`
  du dépôt `elastic/elasticsearch`).
- [ES-dense-vector] Elasticsearch, *dense_vector*, section « Updatable field
  type » : le type d'index vectoriel s'applique par segment, réindexer ou
  fusionner pour convertir l'existant
  ([doc](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/dense-vector)).
- [Lucene-changes] Apache Lucene, `lucene/CHANGES.txt` : GITHUB#12962
  (recherche HNSW multi-segments), GITHUB#13121 (même optimisation pour les
  requêtes kNN sur des enfants), GITHUB#12434 (`KnnCollector`,
  `ToParentBlockJoinFloatKnnVectorQuery`, base du `childrenOf` de Solr).
- Solr, *Dense Vector Search* : paramètre `topK` des requêtes kNN
  ([doc](https://solr.apache.org/guide/solr/latest/query-guide/dense-vector-search.html)).
- Mesures : script `themes/search_proxy/poc/knn-recall-solr.py` (rappel kNN Solr face au calcul exact,
  10 requêtes), exécuté le 2026-11-27 avant et après
  `/update?optimize=true&maxSegments=1` sur `crawl-semantic-m3-fr-elastic-blog-fr`.

## 8. Hybride : fenêtre de fusion RRF

| | Elasticsearch | OpenSearch | Solr |
|---|---|---|---|
| Mécanisme | retriever `rrf` | requête `hybrid` + `score-ranker-processor` (technique `rrf`) | `/hybrid` (`CombinedQuerySearchHandler`), `combiner.algorithm=rrf` |
| Constante | `rank_constant` | `rank_constant` | `combiner.rrf.k` |
| Fenêtre | `rank_window_size` | `pagination_depth` | **aucun paramètre** : chaque sous-requête rend `limit` documents |

- **Solution** : côté Solr, `limit` sert de fenêtre RRF
  (`max(RRF_RANK_WINDOW, size)`), et l'adaptateur tronque à `size`.
- **Résultat** : la fusion se comporte de façon comparable. Les écarts en
  `hybrid` (2/5 à 4/5) viennent surtout de la jambe sémantique (§5 à §7).

## 9. Hybride : score RRF faux dans Solr

- **Constat** (POC) : avec `fields: ["id","score"]` seuls, Solr renvoie le
  score d'une des sous-requêtes et non le score RRF (le `maxScore` est juste).
- **Contournement** : demander au moins un champ stocké en plus de `id` et
  `score`. Avec cela, le score vaut bien `1/(k+r1) + 1/(k+r2)` (2/61 attendu,
  vérifié).

## 10. Rerank : pas de cross-encoder dans Solr

| | Elasticsearch | OpenSearch | Solr |
|---|---|---|---|
| Natif | retriever `text_similarity_reranker` (endpoint `rerank-fr`, import Eland, entrée limitée à 512 tokens) | processeur de réponse `rerank` (`ml_opensearch`) + connecteur TEI `/rerank` | **absent** : seulement LTR ou late-interaction (modèle de type ColBERT, autre modèle) |
| Retenu | natif | natif (pré/post-traitement Painless pour le format TEI) | **fallback applicatif** : l'adaptateur appelle TEI `/rerank` sur les `rerank_window(size)` premiers documents |

- **Résultat** : en `bm25_rerank`, le top 5 est identique dans les quatre
  configurations (5/5 après l'alignement BM25) : le fallback reproduit le
  rerank natif. En `hybrid_rerank`, l'écart restant vient du pool de
  candidats de la fusion, pas du reranker.
- **Impossible** : rerank cross-encoder exécuté par Solr lui-même.

## 11. Rerank : texte soumis au reranker

- **Constat** (POC) : le processeur `rerank` d'OpenSearch assemble lui-même
  les `document_fields` (par exemple `title` + `body`). L'ordre obtenu est
  bon, mais les scores diffèrent d'un appel TEI direct.
- **Solution** : reranker sur un champ unique `rerank_text`
  (titre + `. ` + meta description), calculé à l'ingestion par le même script
  que l'ES (`elasticsearch/pipelines/rerank-text.json`), et en Python pour
  Solr. Les trois moteurs soumettent alors exactement le même texte.

## 12. Rerank : latence de l'ES

- **Constat** : `bm25_rerank` ES à 7,9 s puis 30 ms sur la même requête
  rejouée ; OpenSearch et Solr restent vers 4,5 à 5 s (rerank TEI sur CPU).
- **Cause probable, non vérifiée** : un cache côté ES (résultats ou
  inférence). Au premier appel, l'ES peut aussi répondre 408 à froid ; un
  nouvel essai passe.
- **À faire** : mesurer à froid et à chaud, sur plusieurs requêtes, avant
  toute conclusion sur les latences de rerank.

## 13. Ingestion : coût des appels d'inférence

| | Elasticsearch | OpenSearch | Solr natif | Solr fallback |
|---|---|---|---|---|
| Qui appelle TEI | endpoint `_inference` (service `openai`) | connecteur ml-commons | `TextToVectorUpdateProcessorFactory` (LangChain4j) | l'application |
| Regroupement | par lot `_bulk` | `input_docs_processed_step_size` (32 au plus, TEI refuse plus de 64) | **un document par appel** | lots de 16 chunks |
| Délai | — | `client_config.read_timeout` à 300 s (30 s par défaut, insuffisant sur CPU) | `timeout` du modèle (60 s) | 300 s |

- **Constat commun** : sur CPU, TEI met plusieurs minutes pour 10 articles ;
  l'ingestion des 490 articles n'est réaliste qu'avec TEI sur GPU (mode
  indexation, génération LLM arrêtée).
- **Constat GPU** : avec `TEI_MAX_BATCH_TOKENS=262144`, TEI sature une carte
  de 8 Go (CUDA OOM) dès que les lots sont gros. Contournement : petits lots
  (`--batch-size 2` OpenSearch, `1` ES, 10 Solr). Correctif durable non
  appliqué : baisser la valeur (choix de l'utilisateur).

## 14. Ingestion : création d'index OpenSearch

- **Constat** : la création implicite d'un index par `_bulk` échoue avec un
  champ `semantic` (« Failed to find model »).
- **Solution** : créer l'index explicitement (`PUT`, le template s'applique),
  et attendre l'état `DEPLOYED` des modèles avant d'ingérer.

## 15. Configuration : connecteurs OpenSearch

- Un connecteur exige un champ `credential` non vide, même sans
  authentification : valeur factice.
- La `description` d'un connecteur refuse `[ ] { }`.
- Painless n'accepte que `\\` et `\'` comme échappements : les caractères de
  contrôle passent par `Character.toString((char) N)`.
- Les réglages ml-commons à ouvrir : `only_run_on_ml_node: false`,
  `connector.private_ip_enabled: true`, `trusted_connector_endpoints_regex`.

## 16. Configuration : Solr et le module language-models

- **Configset partagé** : le `configSetBaseDir` est
  `/var/solr/data/configsets`, pas `server/solr/configsets` (utilisé par
  `solr-precreate`). Un core par index est créé par CoreAdmin
  `CREATE configSet=search-proxy`.
- **Model store en mémoire** : avec un configset partagé en lecture seule,
  Solr bascule le model store en mémoire (« switching to use InMemory
  storage ») ; le modèle est perdu à chaque redémarrage. Un fichier
  `_schema_text-to-vector-model-store.json` statique dans le configset n'est
  **pas** relu dans ce mode (essayé). Contournement : l'adaptateur vérifie et
  réenregistre le modèle avant chaque usage.
- **Langue par core** : propriété de core `search.proxy.lang`, substituée dans
  l'attribut `type` du schéma (`text_${search.proxy.lang:fr}`).
- **CombinedQuery** fait toujours une recherche distribuée, même en
  standalone : chaque URL d'accès au nœud doit être dans
  `-Dsolr.security.allow.urls` (sinon 403).
- **Champs inconnus** : la chaîne `textToVector` ne crée pas de champs ;
  l'adaptateur filtre les champs envoyés.
- **Dates** : `pdate` exige le format ISO complet (`2023-03-08T00:00:00Z`).
- Un core créé par `solr-precreate` garde une copie du configset : le
  modifier ensuite n'a pas d'effet sur ce core.

## 17. Fonctions sans équivalent dans Solr

| Fonction | Elasticsearch | OpenSearch | Solr 10.1 |
|---|---|---|---|
| Sparse (type ELSER) | ELSER | neural sparse | **absent** |
| Highlight sémantique | highlighter `semantic` | semantic highlighting (modèle dédié, non testé) | **absent** (highlighters lexicaux seulement) |
| Indexation vectorielle GPU | — | — | cuVS **inopérant en 10.1** (pas de build compatible Lucene 10.4) ; rester en 10.0.x |

- **Conséquence** : l'axe de comparaison commun se limite à dense `bge-m3` +
  BM25 + RRF (+ rerank, fallback dans Solr).

## 18. Licence Elasticsearch

- **Constat** : le laboratoire fonctionne avec une licence d'essai ES. À son
  expiration, la stack a dû être renouvelée par sauvegarde → réinitialisation
  → restauration (2026-11-27), et Kibana était indisponible entre-temps.
  OpenSearch et Solr n'ont pas de licence à gérer.
- **À préciser avant publication** : quelles fonctions utilisées ici
  (retriever `rrf`, `text_similarity_reranker`, service `openai` de
  l'inférence) exigent un abonnement payant, selon la grille d'abonnements
  Elastic en vigueur.

## Pistes pour la synthèse

- Le **lexical est entièrement alignable** : même analyse, même similarité ;
  il faut seulement reproduire la logique de combinaison des champs et
  partir d'index sans suppressions.
- Le **rerank est alignable** dès que le texte soumis est le même, y compris
  quand il sort du moteur (Solr).
- Le **sémantique ne l'est qu'en partie** : découpage propre à chaque moteur,
  quantification, nature approximative de HNSW. C'est là que se jouent les
  vraies différences « produit ».
- **Ce que l'on paie en contournements** : Solr exige du code applicatif
  pour le découpage et le rerank ; OpenSearch demande des connecteurs et du
  Painless ; l'ES demande une licence.
