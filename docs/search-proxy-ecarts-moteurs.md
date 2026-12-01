# Écarts entre Elasticsearch, OpenSearch et Solr (`search_proxy`)

> Base de connaissances des écarts de comportement rencontrés en faisant
> tourner les mêmes scénarios de recherche sur Elasticsearch 9.4.1,
> OpenSearch 3.10.0 et Solr 10.1.0, avec leurs fonctions natives. Pour chaque
> écart : constat, cause, solutions essayées, résultat, et ce qui reste
> impossible. Ce document fait autorité sur les écarts ; il sert de matière à
> la synthèse finale et à un article de blog. Il est complété à chaque lot.
>
> Récit daté des problèmes et contournements, lot par lot :
> [`journal-etude-comparative.md`](journal-etude-comparative.md).
> Contexte, architecture et résultats chiffrés par lot :
> [`specs-search-multi-backend.md`](specs-search-multi-backend.md).
> Dernière mise à jour : 2026-11-30 (sources citées pour chaque section, et
> corrections qui en découlent : §4, §5, §7, §8, §12, §13, §15, §16, §18,
> §19, §21 ; lot 7 : facettes OpenSearch §19, fenêtre sémantique Elasticsearch §20, pré-filtrage vectoriel §21, pagination §22 ; avant : lots 1 à 4, HNSW et segments, rerank Elasticsearch sur TEI).

## Conditions de comparaison

- **Corpus** : blog Elastic en français, 490 articles
  (`data/output-clean/elastic-blog-fr`), même index logique
  `crawl-semantic-m3-fr-elastic-blog-fr` dans les trois moteurs.
- **Modèles communs** (règle d'équité) : les trois moteurs appellent les
  mêmes serveurs TEI, `BAAI/bge-m3` (embeddings, 1024 dims) et
  `BAAI/bge-reranker-v2-m3` (cross-encoder). Le rerank d'Elasticsearch passe lui aussi
  par TEI depuis le 2026-11-29 (endpoints `rerank-fr` / `rerank-en`, service
  `hugging_face`) ; il tournait avant sur le nœud ML d'Elasticsearch (voir §10).
  Aucun moteur n'exécute donc de modèle : motivations et nuances dans
  [`specs-search-multi-backend.md`](specs-search-multi-backend.md#21-où-tourne-linférence--jamais-dans-les-moteurs) §2.1.
- **Mêmes réglages applicatifs** : requête lexicale, fenêtres RRF et rerank,
  `rank_constant` repris du prototype `themes/semantic_search`.
- **Mesure** : recouvrement du top 5 avec Elasticsearch et latence côté client, sur la
  requête « comment améliorer la pertinence de la recherche sémantique ».
  Une seule requête : les chiffres sont indicatifs (pas encore d'évaluation
  nDCG ; lot 5 planifié, spec §4.6).
- **Contrôle** : à modèle égal, la similarité cosinus d'un même document vaut
  0,81 dans OpenSearch et dans Solr (POC, lot 1). Les écarts ci-dessous
  viennent donc des moteurs, pas des modèles.

## Synthèse

| # | Domaine | Écart | Alignable ? | État |
|---|---|---|---|---|
| 1 | BM25 | Requête multi-champs centrée termes (Solr) vs centrée champs (Elasticsearch/OS) | oui | **aligné** (5/5) |
| 2 | BM25 | Formule Elasticsearch « legacy » : scores ×2,2 | sans objet (constante) | accepté |
| 3 | BM25 | Documents supprimés comptés dans l'IDF d'Elasticsearch | oui | **aligné** par purge |
| 4 | Analyse | Analyseurs français | déjà identiques | vérifié |
| 5 | Sémantique | Découpage en chunks différent (ou absent dans Solr) | partiellement | 0,44 sans découpage, 0,72 avec (10 requêtes) |
| 6 | Sémantique | Quantification `bbq_hnsw` dans Elasticsearch seulement ; index 2,5 à 4 fois plus petit que dans OpenSearch et Solr | non testé | ouvert (stockage mesuré) |
| 7 | Sémantique | HNSW approximatif : résultats qui bougent avec le cycle de vie des segments Lucene (Elasticsearch, Solr) ; faiss (OS) à `ef_search` fixe | en partie (file de candidats, segments relevés) | file Solr alignée sur Elasticsearch ; Elasticsearch/OS non mesurés |
| 8 | Hybride | Fenêtre RRF exprimée différemment ; dans Solr, `shards.rows` (non essayé) ou `limit` | oui | aligné par `limit` |
| 9 | Hybride | Score RRF faux dans Solr avec `fields: ["id","score"]` | oui | contourné |
| 10 | Rerank | Pas de cross-encoder natif dans Solr | non | fallback applicatif, même ordre |
| 11 | Rerank | Texte soumis au reranker assemblé par OpenSearch ; MaxP natif dans Elasticsearch seul ; caractères altérés par le connecteur OpenSearch | oui | aligné (`rerank_text`, FirstP) ; MaxP en fallback ; échappement du connecteur corrigé |
| 12 | Rerank | Rerank Elasticsearch sur le CPU du nœud ML (≈100× plus lent) | oui | **aligné** : Elasticsearch appelle TEI |
| 13 | Ingestion | Coût et limites des appels d'inférence à l'indexation | oui | contourné |
| 14 | Ingestion | OpenSearch : création implicite d'index impossible avec `semantic` | oui | contourné |
| 15 | Configuration | Particularités des connecteurs OpenSearch | oui | contourné |
| 16 | Configuration | Particularités du module language-models de Solr | oui | contourné |
| 17 | Fonctions | Sparse, highlight sémantique, GPU : absents dans Solr | non | hors axe commun |
| 18 | Licence | Fonctions Elasticsearch utilisées soumises à licence | non | constat |
| 19 | Facettes | Comptes `terms` d'OpenSearch approximatifs sur un seul shard (recherche concurrente par slices) | oui | **aligné** (`shard_size` 1000) |
| 20 | Sémantique | Elasticsearch : la requête `semantic` limite le kNN au `size` de la requête, pas à la fenêtre du rerank ou du RRF | oui | **corrigé** (requête `knn`, `k` explicite) |
| 21 | Filtres | Pré-filtrage de la recherche vectorielle : syntaxe et pièges propres à chaque moteur | oui | **aligné** (pré-filtre dans les 4 moteurs) |
| 22 | Pagination | Paginer un classement kNN, hybride ou reranké : mécanisme différent dans chaque moteur | oui | **aligné** : liste figée une fois, paginée dans l'UI |
| 23 | Sémantique | Passage qui a motivé le match : surligneur natif (Elasticsearch), `inner_hits` (OpenSearch), aucun en Solr natif | oui | **aligné** sauf Solr natif (passage indicatif) |

## 1. BM25 : requête centrée sur les termes ou sur les champs

- **Constat** : avec les mêmes champs (`title^3 meta_description^2
  headings^2 body`), Solr ne recoupait Elasticsearch que sur 3/5 en `bm25`, alors
  qu'OpenSearch était à 4/5.
- **Cause** : le prototype utilise `multi_match` de type `best_fields`.
  Cette requête est **centrée sur les champs** : chaque champ score tous les
  termes, puis on garde le meilleur champ. L'`edismax` de Solr sur plusieurs
  champs est **centré sur les termes** : pour chaque terme on garde le
  meilleur champ, puis on additionne les termes. Un article qui a un terme
  dans le titre et un autre dans le corps est donc favorisé par Solr.
  Requêtes parsées :
  - Elasticsearch : `max( 2×meta(t1…t5), 2×headings(t1…t5), body(t1…t5), 3×title(t1…t5) )` ;
  - Solr `edismax` : `Σ sur ti de max( 2×meta:ti, 2×headings:ti, 3×title:ti, body:ti )`.
- **Solutions essayées** :
  - `edismax` avec `tie=0` : reste centré sur les termes. Avec `sow=false`
    (défaut) et des champs de même analyseur, `edismax` ne sait pas faire
    autrement ;
  - `{!maxscore}` en préfixe d'une requête `lucene` dans le JSON DSL : ignoré,
    on obtient une somme et non un maximum (constat expérimental, aucune
    source ne le décrit ; cause probable non vérifiée : placé dans le
    `query` d'un objet `lucene`, le préfixe est passé au parseur `lucene`
    et ne sélectionne plus de parseur) ;
  - **retenue** : la clé `maxscore` du JSON DSL, avec une sous-requête
    `edismax` par champ et `tie: 0`. Solr produit alors une disjonction
    (`|`), soit exactement la structure de `best_fields`. La requête
    utilisateur passe par un paramètre (`v=$sp_q`), jamais dans la chaîne.
- **Résultat** : Solr renvoie les mêmes scores qu'OpenSearch au dix-millième
  (15,4542 ; 8,3380 ; 7,2453…) et, après la purge du §3, les trois moteurs
  ont le même top 5 (5/5).
- **Documentation** (recherche du 2026-11-30) :
  - Elasticsearch, [multi_match](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-multi-match-query) :
    `best_fields` = un `match` par champ dans un `dis_max` ; `best_fields`
    et `most_fields` sont « field-centric », `cross_fields` et
    `combined_fields` « term-centric ». Blogs OpenSource Connections :
    [cross-field search](https://opensourceconnections.com/blog/2015/05/27/deep-dive-into-elasticsearch-cross-field-search/),
    [term-centric scoring et combined_fields](https://opensourceconnections.com/blog/2021/06/30/better-term-centric-scoring-in-elasticsearch-with-bm25f-and-the-combined_fields-query).
  - Solr, [Max Score Query Parser](https://solr.apache.org/guide/solr/latest/query-guide/other-parsers.html)
    (clauses SHOULD dans une `DisjunctionMaxQuery`) et
    [JSON Query DSL](https://solr.apache.org/guide/solr/latest/query-guide/json-query-dsl.html)
    (toute clé de parseur enregistré est acceptée ; `maxscore` n'y est pas
    citée nommément). **Écart doc / code** : la doc annonce `tie=1.0`
    (une somme), le code de `MaxScoreQParser` en 10.1 initialise
    `tie = 0.0f` (un maximum) ; aucun ticket trouvé. Le `tie: 0` explicite
    de la solution retenue protège des deux lectures.
- **Tickets en amont** : edismax n'a pas d'option pour forcer le mode
  centré sur les champs.
  [SOLR-12779](https://issues.apache.org/jira/browse/SOLR-12779) (« Force
  field/term centric matching mode… with sow=false », cite Doug Turnbull :
  `sow=false` ne passe en centré champs que si les analyseurs des champs
  diffèrent) est ouvert depuis 2018 ;
  [SOLR-16594](https://issues.apache.org/jira/browse/SOLR-16594)
  (stratégie term-centric d'edismax) est ouvert depuis 2022, sans version
  cible au 2026-11-30.

## 2. BM25 : scores d'Elasticsearch multipliés par 2,2

- **Constat** : pour le même document, Elasticsearch donne 33,99 et
  OpenSearch / Solr 15,45.
- **Cause** : Elasticsearch calcule le BM25 avec l'ancienne formule de Lucene, qui
  multiplie par `k1 + 1` (= 2,2). L'explication du score le montre : le poids
  du champ `title` vaut `6,6 × idf × tf` dans Elasticsearch contre `3 × idf × tf` dans
  OpenSearch (boost 3 × 2,2).
- **Impact** : aucun sur le classement d'une requête BM25 seule (facteur
  constant). Les scores bruts ne sont simplement pas comparables d'un moteur
  à l'autre. Aucun impact non plus sur le RRF, qui ne regarde que les rangs.
- **Historique en amont** (recherche du 2026-11-30, confirmé dans le code
  des trois moteurs) :
  - Lucene a retiré `k1 + 1` du numérateur en 8.0
    ([LUCENE-8563](https://issues.apache.org/jira/browse/LUCENE-8563),
    fermé, « doesn't modify ordering »). Solr suit depuis 8.0
    ([SOLR-13025](https://issues.apache.org/jira/browse/SOLR-13025) :
    `LegacyBM25Similarity` seulement si `luceneMatchVersion` < 8.0).
  - OpenSearch a basculé en 3.0
    ([opensearch-project/OpenSearch#17315](https://github.com/opensearch-project/OpenSearch/issues/17315),
    PR #17306). La [doc keyword search](https://docs.opensearch.org/latest/search-plugins/keyword-search/)
    le dit : « the default similarity algorithm changed from
    LegacyBM25Similarity to Lucene's native BM25Similarity », scores
    « lower… typically by a factor of about 2.2 » ; type `LegacyBM25`
    pour revenir en arrière.
  - Elasticsearch garde `LegacyBM25Similarity` (`SimilarityProviders`, v9.4.1). La
    PR de retour au BM25 de Lucene,
    [elastic/elasticsearch#36431](https://github.com/elastic/elasticsearch/pull/36431),
    a été fermée sans fusion le 2026-01-22 (rétrocompatibilité). La
    [doc de similarité](https://www.elastic.co/docs/reference/elasticsearch/index-settings/similarity)
    ne mentionne pas ce facteur.

## 3. BM25 : documents supprimés dans les statistiques d'Elasticsearch

- **Constat** : même après l'alignement du §1, Elasticsearch gardait un 4ᵉ résultat
  différent ; ses IDF différaient légèrement (`title:pertinenc` : 5,873
  contre 5,791).
- **Cause** : l'index Elasticsearch contenait 381 documents supprimés, restes des
  réingestions. Lucene les compte dans `N` et `n` de l'IDF tant que les
  segments ne sont pas fusionnés. OpenSearch et Solr n'en avaient aucun.
- **Solution testée** : `POST <index>/_forcemerge?only_expunge_deletes=true`
  (sans perte de données). Résultat : 0 document supprimé, top 5 identique
  dans les trois moteurs (5/5), scores Elasticsearch = scores OpenSearch × 2,2.
- **À retenir** : pour comparer des moteurs, partir d'index fraîchement créés
  ou purger les suppressions avant de mesurer. Dans un index vivant, ce biais
  existe dans les trois moteurs.
- **Effet de bord** : la fusion a changé les segments, donc les graphes HNSW
  d'Elasticsearch (§7).
- **Documentation** (2026-11-30) : javadoc Lucene
  [`CollectionStatistics`](https://lucene.apache.org/core/10_3_0/core/org/apache/lucene/search/CollectionStatistics.html)
  (« Values may include statistics on deleted documents that have not yet
  been merged away ») ; M. McCandless,
  [Lucene's Handling of Deleted Documents](https://www.elastic.co/blog/lucenes-handling-of-deleted-documents)
  (2015 : après une fusion, les statistiques « jump closer to their true
  values, changing hit scores ») ; Elasticsearch,
  [consistent scoring](https://www.elastic.co/docs/solutions/search/full-text/search-relevance/consistent-scoring)
  (« deleted documents are taken into account for index statistics » ;
  `dfs_query_then_fetch` agrège les statistiques des shards, suppressions
  comprises, donc n'y change rien). `only_expunge_deletes` ne traite que
  les segments au-delà de `index.merge.policy.expunge_deletes_allowed`
  (10 %), d'où des purges partielles
  ([forum](https://discuss.elastic.co/t/forcemerge-not-doing-anything/232310)) ;
  sans effet ici (0 supprimé après la purge).

## 4. Analyse du texte : identique

- **Vérifié** à l'indexation et à la recherche, avec l'API d'analyse de chaque
  moteur, sur un texte qui teste l'élision, les accents, les pluriels et les
  mots vides. Les trois moteurs rendent les mêmes 11 tokens.

| Étape | Elasticsearch 9.4 | OpenSearch 3.10 | Solr 10.1 |
|---|---|---|---|
| Déclaration | analyseur intégré `french` | analyseur intégré `french` (mapping dérivé des composants Elasticsearch) | `text_fr` du configset, choisi par `text_${search.proxy.lang}` |
| Tokenizer | `standard` | `standard` | `StandardTokenizer` |
| Élision | articles `l m t qu n s j d c jusqu quoiqu lorsqu puisqu`, casse ignorée | idem | `ElisionFilter`, `lang/contractions_fr.txt` (mêmes 13 articles) |
| Minuscules | `lowercase` | `lowercase` | `LowerCaseFilter` |
| Mots vides | `_french_` (liste Snowball de Lucene) | idem | `lang/stopwords_fr.txt` (même liste, format Snowball) |
| Mots protégés | aucun (`keyword_marker` ajouté seulement avec `stem_exclusion`) | idem | — |
| Racinisation | `light_french` | `light_french` | `FrenchLightStemFilter` |
| À la recherche | même analyseur | même analyseur | même analyseur |
| Similarité | BM25 k1 1,2, b 0,75 (formule legacy, §2) | BM25 k1 1,2, b 0,75 | BM25 k1 1,2, b 0,75 |

- **Piège évité** : le schéma Solr d'origine utilisait `text_general` (sans
  racinisation française). Le champ doit être typé selon la langue de
  l'index ; Solr accepte une propriété de core dans l'attribut `type`.
- **Documentation** (2026-11-30) : Elasticsearch,
  [analyseur `french`](https://www.elastic.co/docs/reference/text-analysis/analysis-lang-analyzer#french-analyzer) ;
  OpenSearch, [French analyzer](https://docs.opensearch.org/latest/analyzers/language-analyzers/french/).
  Dans le code (Elasticsearch v9.4.1, OpenSearch 3.10.0), `FrenchAnalyzerProvider`
  instancie le `FrenchAnalyzer` de Lucene. Solr 10.1 : `text_fr` du
  configset `_default`. Les listes `stopwords_fr.txt` (Solr) et
  `snowball/french_stop.txt` (Lucene 10.4) contiennent les mêmes 154 mots.
  Correction du 2026-11-30 : l'analyseur intégré n'ajoute pas de
  `keyword_marker` vide (c'est la version « reconstruite » de la doc qui
  le montre).

## 5. Sémantique : découpage en chunks

- **Constat** : même modèle, mêmes données, mais le top 5 sémantique ne
  recoupe Elasticsearch qu'à 1/5 (OpenSearch) et 1/5 à 3/5 (Solr).
- **Cause** : chaque moteur découpe différemment, et les scores cosinus sont
  très serrés (0,79 à 0,81) : un léger changement de découpage suffit à
  réordonner.

| | Elasticsearch | OpenSearch | Solr |
|---|---|---|---|
| Découpage natif | `semantic_text` : `sentence`, 250 mots, 1 phrase de recouvrement | champ `semantic` : `fixed_token_length`, 250 tokens, recouvrement 10 % | **aucun** : la vectorisation native produit un vecteur par champ et par document (un champ vectoriel multivalué existe en 10.1, mais ses vecteurs doivent être fournis) |
| Équivalent par phrase | — | **impossible** à l'identique : `delimiter` (`.`) coupe en phrases, mais ne regroupe pas des phrases jusqu'à N mots avec recouvrement | — |
| Contournement | — | — | variante `solr-chunks` : découpage par l'application (phrases, 250 mots, 1 phrase de recouvrement), vecteurs calculés via TEI, chunks indexés en documents enfants, requête native `knn_text_to_vector` + `childrenOf` (meilleur chunk) |

- **Solutions essayées** :
  - OpenSearch : `fixed_token_length` 250 / 10 %, le plus proche disponible ;
  - Solr natif (`solr`) : un vecteur par article, TEI tronque au-delà de
    8 192 tokens (articles de 1 300 mots en médiane, 6 100 au plus) ;
  - Solr fallback (`solr-chunks`) : découpage calqué sur Elasticsearch. La chaîne
    native `TextToVectorUpdateProcessorFactory` ne vectorise ni les
    documents enfants ni un champ multivalué : le calcul des vecteurs doit
    sortir du moteur.
- **Résultat sur une requête** : peu concluant (2/5 puis 1/5 selon l'état
  des segments Elasticsearch, contre 2/5 puis 3/5 pour un vecteur par article).
- **Résultat sur 10 requêtes** (recouvrement moyen du top 5 avec Elasticsearch, après
  l'alignement de la file de candidats du §7) :

  | | `semantic` | `hybrid` |
  |---|---|---|
  | OpenSearch (découpage natif `fixed_token_length`) | 0,72 | 0,80 |
  | `solr` (un vecteur par article) | 0,44 | 0,64 |
  | `solr-chunks` (découpage applicatif calqué sur Elasticsearch) | 0,72 | 0,88 |

  Le découpage est donc le premier facteur d'écart en sémantique : sans lui,
  Solr ne retrouve qu'un peu moins de la moitié des documents d'Elasticsearch ; avec
  un découpage proche, il rejoint OpenSearch. Le reste de l'écart tient au
  découpage pas tout à fait identique, à la quantification (§6) et à la
  recherche approchée (§7). Une seule requête ne suffit pas à conclure.
- **Impossible** : découpage en groupes de phrases avec recouvrement dans
  OpenSearch ; découpage et vectorisation de chunks dans Solr sans code
  applicatif.
- **Implémentation** : moteur `solr-chunks` de
  `themes/search_proxy/backends/solr.py` (`chunk_text`, vectorisation TEI par
  lots, chunks en documents enfants, requête `knn_text_to_vector` +
  `childrenOf`).
- **Sources** (recherche du 2026-11-30 ; deux nuances apportées au tableau
  ce jour-là) :
  - Elasticsearch : Search Labs, [chunking des endpoints d'inférence](https://www.elastic.co/search-labs/blog/elasticsearch-chunking-inference-api-endpoints)
    (`sentence` 250 / 1 par défaut pour les endpoints créés après 8.16) et
    [chunking au niveau du champ](https://www.elastic.co/search-labs/blog/semantic-text-chunking-index-options)
    (`chunking_settings` du `semantic_text`, GA 9.1, appliqué après
    réindexation ; stratégie `none` et pré-découpage possibles).
  - OpenSearch : [Text chunking processor](https://docs.opensearch.org/latest/ingest-pipelines/processors/text-chunking/)
    (`fixed_token_length` défaut 384 / recouvrement 0, `fixed_char_length`,
    `delimiter` défaut `\n\n`, « `.` (split text into sentences) ») ;
    [semantic field](https://docs.opensearch.org/latest/mappings/supported-field-types/semantic/)
    (accepte ces algorithmes ; `knn_vector` généré en `faiss` / `hnsw`).
    Proposition de découpage récursif
    ([neural-search#1261](https://github.com/opensearch-project/neural-search/issues/1261))
    fermée, PR #1312 non fusionnée au 2026-11-30.
  - Solr : [SOLR-18074](https://issues.apache.org/jira/browse/SOLR-18074)
    (champ vectoriel multivalué, rangé par Solr en documents imbriqués,
    fermé, 10.1 et 9.11) et [SOLR-17736](https://issues.apache.org/jira/browse/SOLR-17736)
    (kNN sur vecteurs imbriqués, `childrenOf`, `parents.preFilter`, 10.1) ;
    [Dense Vector Search 10.1](https://solr.apache.org/guide/solr/10_1/query-guide/dense-vector-search.html)
    (« a multivalued vector field is handled by Solr as nested
    documents »). `TextToVectorUpdateProcessor` (code 10.1) ne vectorise que
    la valeur du champ du document racine (`toString()`), sans parcourir les
    enfants. `solr-chunks` pourrait donc écrire les vecteurs de ses chunks
    dans un champ multivalué plutôt qu'en enfants explicites (non essayé) ;
    le calcul reste hors du moteur. Côté Lucene,
    [apache/lucene#12313](https://github.com/apache/lucene/issues/12313)
    (multi-valeurs natives) est ouvert.

## 6. Sémantique : quantification des vecteurs

- **Constat** : Elasticsearch indexe les vecteurs `semantic_text` en `bbq_hnsw`
  (quantification binaire, `crawler-mappings-semantic-m3-fr.json`).
  OpenSearch et Solr gardent des vecteurs float.
- **Impact supposé** : un rappel et un ordre légèrement différents à scores
  serrés. **Non isolé** : il faudrait un index Elasticsearch en `hnsw` float (ou une
  quantification équivalente ailleurs) et une mesure sur plusieurs requêtes.
  Candidat pour le lot 5 (évaluation).
- **Mesure de stockage** (lot 6, 2026-11-30, mêmes articles dans les trois
  moteurs, 1 shard, sans fusion forcée ; spec §5.6) : franceinfo (84 908
  articles) occupe **660 Mo** dans Elasticsearch, **1,6 Go** dans OpenSearch et
  **2,7 Go** dans Solr ; RFI (96 945 articles) 1 024 Mo, 2,8 Go et 4,1 Go.
  Le nombre de vecteurs de chunks est voisin (145 682 à 148 417 pour
  franceinfo, §5). Cause supposée, non isolée : vecteurs quantifiés `bbq`
  dans Elasticsearch (le float d'origine est en principe conservé pour le
  rescoring, à vérifier avec `_disk_usage`), float 32 bits dans faiss
  (OpenSearch) ; le core Solr porte deux jeux de vecteurs, un par article
  (`solr`) et un par chunk (`solr-chunks`). À ventiler par champ avant
  toute conclusion (`_disk_usage` Elasticsearch et OpenSearch, `/admin/segments`
  détaillé Solr).
- **Documentation** (recherche du 2026-11-30) : Elasticsearch,
  [semantic_text](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/semantic-text)
  (index créés avec un `semantic_text` dense « quantized to `bbq_hnsw`
  automatically » dès **64** dimensions, GA 9.1 ; `element_type` `bfloat16`
  par défaut en 9.4). Attention : un `dense_vector` **nu** suit d'autres
  défauts ([dense_vector](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/dense-vector) :
  `bbq_hnsw` dès 384 dimensions en 9.1+, `bbq_disk` en 9.4 « when
  available under the current license »). Sur-échantillonnage par défaut
  3× (page BBQ, `bbq.md` de la doc Elasticsearch : « if you request k:10,
  Elasticsearch retrieves 30 candidates » ; voir [Elasticsearch-knn] au §7).
  Seule mesure publiée trouvée : Search Labs,
  [BBQ et Jina v5](https://www.elastic.co/search-labs/en/blog/bbq-quantization-jina-embeddings-v5)
  (rappel@10 de 0,989 à 0,994, modèle entraîné pour la quantification,
  non transposable à BGE-M3). Aucune étude BBQ contre float sur BGE-M3 ni
  en français.

## 7. Sémantique : HNSW approximatif et segmentation de l'index Lucene

### Constat

- Après la fusion des segments de l'index Elasticsearch (§3), sans aucun autre
  changement, les recouvrements sémantiques avec Elasticsearch ont bougé : `solr`
  2/5 → 3/5, `solr-chunks` 2/5 → 1/5.
- Mesure dédiée sur Solr (ci-dessous) : fusionner l'index en un seul segment
  fait chuter le rappel de la recherche par chunks de 0,90 à 0,76, avec un
  0/5 sur une requête.

### Le phénomène

Elasticsearch et Solr utilisent le HNSW de Lucene. OpenSearch, dans cette
configuration, utilise le moteur **faiss** (le champ `semantic` crée un
`knn_vector` `engine: faiss`, `hnsw`), mais garde le même principe d'un index
vectoriel par segment Lucene. Trois propriétés en découlent :

1. **Un graphe HNSW par segment.** Un index Lucene est une suite de
   segments immuables. Le format vectoriel HNSW (`Lucene99HnswVectorsFormat`
   et ses variantes quantifiées) construit un graphe **dans chaque segment**.
   La documentation Elasticsearch le montre indirectement : changer le type d'index d'un
   `dense_vector` ne s'applique qu'aux nouveaux segments, et il faut
   réindexer ou fusionner pour tout convertir [Elasticsearch-dense-vector].
2. **Une recherche par segment, puis une fusion.** Une requête kNN
   (`KnnFloatVectorQuery`, ou `DiversifyingChildrenFloatKnnVectorQuery`
   pour le `childrenOf` de Solr) parcourt le graphe de chaque segment, puis
   garde les `k` meilleurs de l'ensemble. Depuis Lucene 10.3, la file de
   chaque segment n'est **pas** `k` mais une part de `k` proportionnelle à la
   taille du segment, plus une marge (stratégie « optimiste », détail
   ci-dessous) [Lucene-changes] [Lucene-src]. Elasticsearch ajoute un niveau : `k` et
   `num_candidates` s'entendent **par shard**, et le shard parcourt chacun
   de ses segments [Elasticsearch-knn].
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
   | File à la recherche | `num_candidates` = 1,5 × `k`, porté à `k × oversample` = **3 × `k`** par le rescoring `bbq` [Elasticsearch-knn] | `index.knn.algo_param.ef_search` = **100**, quel que soit `k` | **`topK`** : la file vaut le nombre de résultats demandés |

Conséquence : **le nombre et la taille des segments changent la quantité
d'exploration.** Lucene 10.4 (celui de Solr 10.1) calcule la file de chaque
segment ainsi (`AbstractKnnVectorQuery.perLeafTopKCalculation`) [Lucene-src] :

    file_segment = max(1, k × p + 16 × √(k × p × (1 − p)))
    p = documents du segment / documents de l'index (maxDoc, supprimés compris)

- `k × p` est la part attendue du top `k` dans ce segment si les bons
  documents y étaient répartis au hasard ; le second terme est une marge de
  16 écarts-types (loi binomiale), pour couvrir les segments plus riches
  que la moyenne.
- Si toutes les réponses d'un segment battent le `k`-ième score global, ce
  segment est **recherché une seconde fois**, avec une file de `k`, en
  partant des meilleurs résultats déjà trouvés (« optimistic with
  checking », GITHUB#14226, étendu aux requêtes sur enfants par
  GITHUB#15063).
- Un segment qui a moins de vecteurs candidats que sa file est parcouru en
  **recherche exacte** ; c'est aussi le repli quand la recherche dans le
  graphe dépasse sa limite de nœuds visités.

**Avec un seul segment, p = 1 : la marge disparaît et la file vaut
exactement `k`.** Avec plusieurs segments, le plus gros reçoit une file
plus large que `k`. Pour l'index des chunks mesuré ci-dessous (`k = 5`) :

| Index | Segments (documents, parents et chunks) | File de chaque segment |
|---|---|---|
| 7 segments | 3 741 · 298 · 37 · 34 · 17 · 5 · 3 | **15** · 9 · 3 · 3 · 2 · 1 · 1 |
| 1 segment (`optimize`) | 4 135 | **5** |
| 1 segment, `topK = 15` | 4 135 | 15 |

Le segment qui porte 90 % des chunks était donc parcouru avec une file de
15 avant la fusion, puis de 5 après. C'est ce qui fait baisser le rappel de
0,90 à 0,76 : fusionner **réduit** l'exploration, contrairement à
l'intuition. Remonter `topK` à 15 sur l'index fusionné rend la même file au
gros segment et redonne un rappel de 0,88. Les petits segments, eux, sont
presque parcourus en entier quelle que soit leur file.

La segmentation, elle, n'est pas maîtrisée :

- elle dépend du rythme d'ingestion (flush du tampon mémoire, lots `_bulk`,
  commits), des réingestions, des suppressions et de la politique de fusion
  de chaque moteur ;
- deux moteurs qui reçoivent les mêmes documents n'ont donc pas les mêmes
  segments (au moment de la mesure : 5 dans Elasticsearch, 9 dans OpenSearch, 7 puis 1
  dans Solr), ni les mêmes graphes ;
- un même index change de comportement au fil des fusions automatiques, sans
  rien changer aux données.

Historique : Lucene 9.11 faisait partager aux segments le score minimal
compétitif global, pour arrêter plus tôt les segments peu prometteurs
(GITHUB#12962, GITHUB#13121). Lucene 10.3 a remplacé ce partage par la
stratégie optimiste ci-dessus (GITHUB#14226, GITHUB#15063), plus rapide et
déterministe : à segmentation égale, la même requête donne le même
résultat, ce que le partage entre threads ne garantissait pas
[Lucene-changes]. La recherche reste approximative et dépendante des
segments.

### Cycle de vie des segments dans Solr

Ce qui crée, fusionne ou modifie les segments d'un core Solr, et donc les
graphes HNSW et la file de chaque segment :

- **Création à chaque commit.** Un segment est écrit quand le tampon
  d'indexation est vidé : commit explicite, `autoSoftCommit` (3 s dans le
  configset `search-proxy`), `autoCommit` (15 s, `openSearcher=false`), ou
  tampon plein (`ramBufferSizeMB`, 100 Mo par défaut). Une ingestion longue
  produit donc un segment toutes les quelques secondes, dont la taille dépend
  du débit de l'ingestion, pas des données.
- **Fusions en arrière-plan.** `TieredMergePolicy` (défaut, environ 10
  segments par palier) regroupe les petits segments au fil des commits. Le
  nombre et la taille des segments changent **sans changement des
  données**, et donc la file de chaque segment et les graphes.
- **Visibilité.** Une fusion n'a d'effet sur les requêtes qu'à l'ouverture
  d'un nouveau searcher (soft commit, commit avec `openSearcher`). La même
  requête peut changer de résultat d'une minute à l'autre sur un core où
  rien n'a été réindexé, dès que cette ouverture suit une fusion.
- **Mises à jour = suppression + ajout.** Réingérer un document de même
  `id` marque l'ancien comme supprimé et ajoute le nouveau dans un nouveau
  segment. Avec des chunks enfants, c'est **tout le bloc** (parent et
  chunks) qui est supprimé et réécrit. Les vecteurs supprimés restent dans
  le graphe jusqu'à la fusion : ils servent encore de points de passage
  mais ne sont pas retournés, et ils comptent dans `p` (calcul sur
  `maxDoc`).
- **Graphe d'un segment fusionné.** Lucene ne reconstruit pas le graphe de
  zéro. Il part du graphe du plus gros segment fusionné, s'il n'a pas de
  suppressions (GITHUB#12050), puis, depuis Lucene 10.2, insère les autres
  segments en s'appuyant sur leurs propres graphes : un ensemble de
  jonction inséré directement, les autres sommets en partant de leurs
  voisins (GITHUB#14331, Search Labs,
  [Speeding up merging of HNSW graphs](https://www.elastic.co/search-labs/blog/hnsw-graphs-speed-up-merging)) ;
  Lucene 10.4 évite aussi la reconstruction pour une fusion d'un seul
  segment avec suppressions (GITHUB#15003). Correction du 2026-11-30 : ce
  passage décrivait une insertion un à un des vecteurs des autres segments,
  dépassée depuis 10.2. Le graphe obtenu dépend toujours de l'historique
  des fusions : il n'est pas celui qu'une indexation en une fois aurait
  construit.
- **`optimize`** (`/update?optimize=true&maxSegments=1`) fusionne tout en
  un segment : résultat stable tant qu'on n'indexe plus, mais file réduite
  à `k` (voir plus haut).
- **SolrCloud** (non testé ici, core autonome) : les réplicas de type NRT
  indexent chacun de leur côté et ont leurs propres segments, donc leurs
  propres graphes. Deux requêtes identiques servies par deux réplicas
  peuvent différer. Les réplicas TLOG et PULL copient les segments du
  leader et n'ont pas cet écart.

### Les trois moteurs face au cycle de vie des segments

Le principe d'un index vectoriel par segment vaut pour les trois moteurs ;
ce que chacun en fait diffère (relevé du 2026-11-28, documentation et code
cités ; ✓ vérifié, ? non vérifié).

| | Solr 10.1 | Elasticsearch 9.4 | OpenSearch 3.10 (faiss) |
|---|---|---|---|
| Structure par segment | graphe HNSW Lucene ✓ | graphe HNSW Lucene ✓ | fichier natif faiss ✓ (moteur `lucene` possible) |
| Création d'un segment | commit, soft commit (3 s ici) ✓ | refresh, 1 s par défaut sur un index interrogé ? | refresh ? |
| File de chaque segment | proportionnelle à sa taille, marge, 2ᵉ passe (Lucene 10.4) ✓ | formule Lucene 10.4 appliquée à `num_candidates` (`ESKnnFloatVectorQuery` ne la surcharge pas ; lu dans le code, non mesuré) | `ef_search` = 100 par segment, quelle que soit sa taille ✓ ; `k` = maximum rendu **par segment** avec faiss |
| Effet d'une fusion en un segment | file ramenée à `k` : rappel en baisse ✓ (mesuré) | résultats modifiés ✓ (mesuré, §3) ; sens de l'effet non isolé | file inchangée (100) ; effet non mesuré |
| Petits segments sans graphe | non (recherche exacte seulement si segment ≤ file) ✓ | `flat_index_threshold` (9.4, défaut propre au format) ✓ | `index.knn.advanced.approximate_threshold` (défaut 0 : graphe toujours construit) ✓ |
| Graphe à la fusion | initialisé depuis le plus gros segment sans suppressions ✓ | idem (Lucene) ✓ | reconstruit par faiss ✓ (doc) |
| Construction déportée | — | — | « remote index build » sur GPU, désactivé par défaut, segments ≥ 50 Mo ✓ ; statut (expérimental ?) ? |
| Copies identiques entre réplicas | réplicas TLOG ou PULL ✓ | non par défaut (réplication des documents) ✓ | avec la réplication des segments ? |

Écarts avec une explication répandue (« chaque segment cherche ses `k`
voisins, une fusion ne change que la vitesse, les résultats ne bougent que
légèrement ») :

- Depuis Lucene 10.3, un segment ne cherche pas `k` voisins mais une part
  de `k` proportionnelle à sa taille, plus une marge (voir plus haut).
- Une fusion ne change pas seulement la latence : sous Solr, elle a fait
  passer le rappel@5 de la recherche par chunks de 0,90 à 0,76, avec un 0/5
  sur une requête. Sur un graphe de quelques milliers de chunks et un petit
  `k`, l'écart n'est pas « léger ». Le levier qui le corrige est la file de
  candidats (`topK`, `num_candidates`, `ef_search`), plus que la
  segmentation.
- Une fusion ne reconstruit pas toujours le graphe de zéro (GITHUB#12050,
  GITHUB#14331, GITHUB#15003 côté Lucene) ; elle reste coûteuse, car les
  vecteurs des autres segments sont réinsérés, même guidés par leurs
  graphes.
- Les documents supprimés restent dans le graphe jusqu'à la fusion : vrai
  pour Lucene, et ils faussent aussi le calcul de la file (`p` sur
  `maxDoc`).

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
| meilleur chunk, `topK=15` (file d'Elasticsearch pour `k=5`) | — | 0,88 |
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
  - Elasticsearch : `num_candidates` (par défaut 1,5 × `k`). Pour les vecteurs
    quantifiés `bbq_hnsw`, la relecture des vecteurs complets
    (`rescore_vector`) porte `num_candidates` à au moins `k × oversample`
    [Elasticsearch-knn] ;
  - Solr : seul `topK` a été utilisé ici. Demander `topK` plus grand que le
    nombre de résultats voulus et ne garder que les premiers revient au même
    (`topK=50` : rappel 1,00). Alternative native non essayée, relevée le
    2026-11-30 : `efSearchScaleFactor` (Solr 10.0,
    [SOLR-17928](https://issues.apache.org/jira/browse/SOLR-17928) :
    « The effective `efSearch` value is calculated internally as
    `efSearchScaleFactor * topK` », défaut 1,0) ;
  - OpenSearch : `ef_search` (100 par défaut) donne déjà une file bien plus
    large que celle d'Elasticsearch pour un top 5 ou un top 10. Non modifié.
- **Solution appliquée à l'adaptateur Solr** (2026-11-27) : il demandait
  `topK = k`. Il demande maintenant `topK = 3 × k`, la file effective d'Elasticsearch
  avec `bbq_hnsw`, et ne garde que les `k` premiers (constante
  `KNN_CANDIDATES_FACTOR`, en `semantic` comme dans la jambe vectorielle de
  l'hybride). Résultats :
  - rappel@5 de la recherche par chunks, index en un segment : 0,76 → 0,88
    (`topK=15`) ;
  - recouvrement moyen de `solr-chunks` avec Elasticsearch sur 10 requêtes : 0,66 →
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

Mesure en attente : le rappel d'Elasticsearch et d'OpenSearch face à leur propre
recherche exhaustive, pour séparer l'effet du découpage de celui de
l'approximation. Objectif et méthode : [`OUT_OF_SCOPE.md`](../OUT_OF_SCOPE.md)
(« Rappel kNN des trois moteurs face à une recherche exhaustive »).

### Références

- [HNSW] Yu. A. Malkov, D. A. Yashunin, *Efficient and robust approximate
  nearest neighbor search using Hierarchical Navigable Small World graphs*,
  [arXiv:1603.09320](https://arxiv.org/abs/1603.09320) : recherche
  gloutonne, file de candidats `ef`, minima locaux.
- [Elasticsearch-knn] Elasticsearch, *knn query* : `k` et `num_candidates` par shard,
  `num_candidates` par défaut à 1,5 × `k`, effet de `rescore_vector`
  ([doc](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-knn-query),
  source `docs/reference/query-languages/query-dsl/query-dsl-knn-query.md`
  du dépôt `elastic/elasticsearch`).
- [Elasticsearch-dense-vector] Elasticsearch, *dense_vector*, section « Updatable field
  type » : le type d'index vectoriel s'applique par segment, réindexer ou
  fusionner pour convertir l'existant
  ([doc](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/dense-vector)).
- [Lucene-changes] Apache Lucene, `lucene/CHANGES.txt`
  ([10.4.0](https://lucene.apache.org/core/10_4_0/changes/Changes.html)) :
  GITHUB#12962 et GITHUB#13121 (9.11, partage du score minimal entre
  segments), GITHUB#14226 et GITHUB#15063 (10.3, stratégie « optimistic
  with checking » qui les remplace), GITHUB#12050 (9.6, graphe fusionné
  initialisé depuis le plus gros segment), GITHUB#15003 (10.4, pas de
  reconstruction pour une fusion d'un seul segment avec suppressions),
  GITHUB#12434 (`KnnCollector`, `ToParentBlockJoinFloatKnnVectorQuery`,
  base du `childrenOf` de Solr).
- [Lucene-src] Apache Lucene 10.4.0,
  `lucene/core/src/java/org/apache/lucene/search/AbstractKnnVectorQuery.java`
  (tag `releases/lucene/10.4.0`) : `perLeafTopKCalculation` (`LAMBDA = 16`),
  seconde passe sur les segments « saturés », repli en recherche exacte.
- Solr, *Dense Vector Search* : paramètre `topK` des requêtes kNN
  ([doc](https://solr.apache.org/guide/solr/latest/query-guide/dense-vector-search.html)).
- Mesures : script `themes/search_proxy/poc/knn-recall-solr.py` (rappel kNN Solr face au calcul exact,
  10 requêtes), exécuté le 2026-11-27 avant et après
  `/update?optimize=true&maxSegments=1` sur `crawl-semantic-m3-fr-elastic-blog-fr`.
  Files par segment du tableau calculées le 2026-11-28 avec la formule de
  [Lucene-src] sur les tailles de segments relevées pendant la mesure.
- [Elasticsearch-dense-vector] également pour `flat_index_threshold` (9.4) ;
  Elasticsearch, *Distributed Architecture Guide*, « Segment Merges »
  (`docs/internal/DistributedArchitectureGuide.md`).
- [OS-knn] OpenSearch, *Vector search settings* (`approximate_threshold`,
  `ef_search`, réglages « remote index build ») et *Building vector indexes
  remotely using GPUs*, dépôt `opensearch-project/documentation-website`,
  `_vector-search/settings.md` et `_vector-search/remote-index-build.md`.
- Compléments du 2026-11-30 :
  - OpenSearch, [Approximate k-NN search](https://docs.opensearch.org/latest/vector-search/vector-search-techniques/approximate-knn/) :
    « a native library index … for each knn-vector field/Lucene segment
    pair » ; « For the NMSLIB and Faiss engines, `k` represents the maximum
    number of documents returned for each segment of a shard. For the
    Lucene engine, `k` represents the number of documents returned for a
    shard » ; `ef_search` « cannot be lower than … k », défaut 100 ;
    `performance-tuning-indexing.md` : structures faiss « rebuilt during
    force merge ». [k-NN#3705](https://github.com/opensearch-project/k-NN/issues/3705)
    (fermée le 2026-11-17, PR #3706 sur `main`, version non indiquée) : si
    `k > ef_search`, faiss n'explorait que `ef_search` candidats ; sans effet
    pour `k ≤ 100`. [k-NN#2407](https://github.com/opensearch-project/k-NN/issues/2407)
    (ouverte) : rappel différent entre Lucene et faiss à `ef_search` égal.
    OpenSearch 3.10.0 embarque Lucene 10.6.0 (Elasticsearch 9.4.1 : 10.4.0).
  - Elasticsearch, [elastic/elasticsearch#119180](https://github.com/elastic/elasticsearch/issues/119180)
    (« Recurring searches with the same request for dense_vector exhibit
    consistency issues », fermée le 2025-09-29) : résultats instables,
    stabilisés par un force merge en un segment ; cause reliée par Elastic
    au partage du score minimal (lucene#12962), corrigé par lucene#14226
    (10.3). Confirme l'historique ci-dessus.
  - Solr 10.x, autres leviers non essayés : `earlyTermination`
    ([SOLR-17814](https://issues.apache.org/jira/browse/SOLR-17814)),
    `seedQuery` ([SOLR-17813](https://issues.apache.org/jira/browse/SOLR-17813)),
    `knnAlgorithm="flat"` (recherche exacte pour tout le champ,
    [SOLR-18267](https://issues.apache.org/jira/browse/SOLR-18267), 10.1).
  - **Aucune source trouvée** sur le cas mesuré ici : un rappel qui
    **baisse** après fusion en un segment parce que la file par segment se
    réduit à `k`. La littérature (LUCENE-9937, blog Search Labs ci-dessus :
    « After merging to a single segment recall curves are almost identical »)
    présente la fusion comme neutre ou favorable, à file égale. Recherches :
    discuss.elastic.co, forum.opensearch.org, GitHub elastic / opensearch
    k-NN / lucene, JIRA.

## 8. Hybride : fenêtre de fusion RRF

| | Elasticsearch | OpenSearch | Solr |
|---|---|---|---|
| Mécanisme | retriever `rrf` | requête `hybrid` + `score-ranker-processor` (technique `rrf`) | `/hybrid` (`CombinedQuerySearchHandler`), `combiner.algorithm=rrf` |
| Constante | `rank_constant` | `rank_constant` | `combiner.rrf.k` |
| Fenêtre | `rank_window_size` | `pagination_depth` ; en 3.10, aussi `fusion.window_size` du mode « fusion » (sans pipeline, défaut 100) | `shards.rows` (opt-in, sans défaut, SOLR-18290) ; sinon chaque sous-requête rend `start + rows` (`limit`) documents |

- **Solution** : côté Solr, `limit` sert de fenêtre RRF
  (`max(RRF_RANK_WINDOW, size)`), et l'adaptateur tronque à `size`.
  Correction du 2026-11-30 : le document disait « aucun paramètre » de
  fenêtre dans Solr ; `shards.rows` en est un depuis 10.1 (voir
  « Documentation »). Il n'a pas été essayé ; `limit` reste la solution en
  place. Dans les trois moteurs, le `k` / `topK` d'une sous-requête kNN
  plafonne aussi son apport à la fusion.
- **Résultat** : la fusion se comporte de façon comparable. Les écarts en
  `hybrid` (2/5 à 4/5) viennent surtout de la jambe sémantique (§5 à §7).
- **Biais découvert le 2026-11-30** (§20) : jusque-là, la jambe sémantique
  d'Elasticsearch n'apportait que `size` documents à la fusion (10), contre la
  fenêtre RRF (50) pour OpenSearch et Solr. Les recouvrements `hybrid` et
  `hybrid_rerank` mesurés aux lots 2 à 4 portent ce biais ; corrigé depuis.
- **Documentation** (recherche du 2026-11-30) :
  - Elasticsearch, [RRF retriever](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/retrievers/rrf-retriever) :
    `rank_window_size` « determines the size of the individual result sets
    per query » (défaut 10, ≥ `size`), `rank_constant` 60 par défaut.
  - OpenSearch, [Hybrid search pagination](https://docs.opensearch.org/latest/vector-search/ai-search/hybrid-search/pagination/)
    (`pagination_depth`, « maximum number of search results that can be
    retrieved from each shard per subquery », 2.19) ; mode « fusion »
    introduit en 3.10 (`_vector-search/ai-search/hybrid-search/fusion-mode.md`
    du dépôt `opensearch-project/documentation-website` :
    `fusion.window_size`, rend `pagination_depth` sans effet ; « A `knn` or
    `neural` subquery returns at most `k` results from each shard »).
  - Solr, [JSON Combined Query DSL](https://solr.apache.org/guide/solr/10_1/query-guide/json-combined-query-dsl.html)
    (`combiner.algorithm` défaut `rrf`, `combiner.rrf.k` défaut 60 ; « Consider
    setting `shards.rows` to at least your deepest expected start + rows to
    enlarge the per-shard candidate pool used for fusion ») ;
    [notes Solr 10](https://solr.apache.org/guide/solr/latest/upgrade-notes/major-changes-in-solr-10.html).
- **Tickets Solr** (état au 2026-11-30) :
  [SOLR-17319](https://issues.apache.org/jira/browse/SOLR-17319)
  (introduction du RRF, fermé, 10.1 et 9.11) ;
  [SOLR-18290](https://issues.apache.org/jira/browse/SOLR-18290)
  (« configurable fusion candidate pool », fermé, 10.1 et 9.11 ; PR
  [apache/solr#4546](https://github.com/apache/solr/pull/4546) : le
  paramètre `combiner.queryDepth` proposé a été abandonné au profit de
  `shards.rows`) ; [SOLR-18542](https://issues.apache.org/jira/browse/SOLR-18542)
  (RRF pondéré) et [SOLR-18550](https://issues.apache.org/jira/browse/SOLR-18550)
  (`numFound` faux) corrigés en 10.2, absents de 10.1 ;
  [SOLR-18688](https://issues.apache.org/jira/browse/SOLR-18688)
  (erreur sur `facet.query` avec une sous-requête kNN) ouvert.

## 9. Hybride : score RRF faux dans Solr

- **Constat** (POC) : avec `fields: ["id","score"]` seuls, Solr renvoie le
  score d'une des sous-requêtes et non le score RRF (le `maxScore` est juste).
- **Cause** : `/hybrid` force la recherche distribuée (`setForcedDistrib(true)`),
  même sur un seul cœur, et la fusion n'a lieu que sur le coordinateur
  (`CombinedQueryComponent.mergeIds`). Avec `fl=id,score`, la recherche se
  fait en une seule passe, sans phase de récupération des champs : le score
  brut de la première passe n'est pas remplacé par le score fusionné.
- **Contournement** : demander au moins un champ stocké en plus de `id` et
  `score`. Avec cela, le score vaut bien `1/(k+r1) + 1/(k+r2)` (2/61 attendu,
  vérifié).
- **Bug connu en amont** :
  [SOLR-18676](https://issues.apache.org/jira/browse/SOLR-18676), ouvert le
  2026-11-20 (« A single-pass distributed combined query (e.g. fl=id,score)
  returns one sub-query's raw score […] instead of its fused (RRF) score; a
  two-pass request returns the fused score »). Correctifs proposés :
  [apache/solr#5366](https://github.com/apache/solr/pull/5366) (main) et
  [apache/solr#5367](https://github.com/apache/solr/pull/5367) (backport
  10.x), non fusionnés au 2026-11-30, sans version cible. Le contournement
  reste donc nécessaire. Le même ticket fait fusionner `distrib=false`, qui
  renvoie aujourd'hui une union non triée.
- **SolrCloud n'évite pas le bug** : le titre du ticket (« fuse on a single
  core in standalone and embedded Solr ») vise la fusion locale en
  standalone, mais le bug de score est dans le chemin distribué, celui de
  SolrCloud. Le passage à SolrCloud + ZooKeeper ne le corrige pas (déduit
  du ticket, non testé ici).

## 10. Rerank : pas de cross-encoder dans Solr

| | Elasticsearch | OpenSearch | Solr |
|---|---|---|---|
| Natif | retriever `text_similarity_reranker` (endpoints `rerank-fr` / `rerank-en`, service `hugging_face` → TEI `/rerank`) | processeur de réponse `rerank` (`ml_opensearch`) + connecteur TEI `/rerank` | **absent** : seulement LTR ou late-interaction (modèle de type ColBERT, autre modèle) |
| Retenu | natif | natif (pré/post-traitement Painless pour le format TEI) | **fallback applicatif** : l'adaptateur appelle TEI `/rerank` sur les `rerank_window(size)` premiers documents |

- **Résultat** : en `bm25_rerank`, le top 5 est identique dans les quatre
  configurations (5/5 après l'alignement BM25) : le fallback reproduit le
  rerank natif. En `hybrid_rerank`, l'écart restant vient du pool de
  candidats de la fusion, pas du reranker.
- **`semantic_rerank`** (lot 4, 2026-11-29) : le rerank ne réaligne pas les
  moteurs (top 5 : 2/5 OS, 1/5 Solr par rapport à Elasticsearch). Le pool soumis au
  reranker est le top 20 sémantique de chaque moteur, qui ne se recouvre
  qu'à 12/20 (OS) et 8/20 (Solr) avec Elasticsearch : l'écart sémantique (§5 à §7)
  passe tel quel au reranker. En `bm25_rerank` et `hybrid_rerank`, la part
  lexicale du pool, identique, compense. Une seule requête : indicatif.
  Mesure biaisée côté Elasticsearch (pool limité à `size`, §20) : à refaire.
- **Impossible** : rerank cross-encoder exécuté par Solr lui-même.
- **Implémentation** : rerank applicatif `_rerank` de
  `themes/search_proxy/backends/solr.py` (signalé `fallback=True`) ;
  `semantic_rerank` : `themes/semantic_search/modules/nlp_semantic_search/semantic_rerank.py`
  (Elasticsearch), branches `semantic_rerank` des adaptateurs OpenSearch et Solr.
- **Documentation** (recherche du 2026-11-30) : Solr,
  [Query Re-Ranking](https://solr.apache.org/guide/solr/latest/query-guide/query-re-ranking.html)
  (« Three rank queries are currently included » : `rerank`, `xport`,
  `ltr`) et [Text to Vector](https://solr.apache.org/guide/solr/latest/query-guide/text-to-vector.html)
  (le module language-models ne fait que de l'embedding) ; late
  interaction : [SOLR-17975](https://issues.apache.org/jira/browse/SOLR-17975)
  (fermé, 10.1). Elasticsearch, service
  [`hugging_face`](https://www.elastic.co/docs/api/doc/elasticsearch/operation/operation-inference-put-hugging-face)
  (tâche `rerank`). OpenSearch,
  [Rerank processor](https://docs.opensearch.org/latest/search-plugins/search-pipelines/rerank-processor/)
  (`ml_opensearch`, « Applies an OpenSearch-provided cross-encoder model »,
  2.12).
- **Tickets** : aucun ticket JIRA SOLR ni message solr-user sur un rerank
  par cross-encoder (recherche « cross-encoder », « reranker »,
  « language-models rerank »). Voisins sans rapport direct, ouverts au
  2026-11-30 : [SOLR-18424](https://issues.apache.org/jira/browse/SOLR-18424)
  (rerank natif = suréchantillonnage de vecteurs quantifiés),
  [SOLR-9403](https://issues.apache.org/jira/browse/SOLR-9403)
  (classifieur au rerank, 2016).

## 11. Rerank : texte soumis au reranker

- **Constat** (POC) : le processeur `rerank` d'OpenSearch assemble lui-même
  les `document_fields` (par exemple `title` + `body`). L'ordre obtenu est
  bon, mais les scores diffèrent d'un appel TEI direct.
- **Cause** (code lu le 2026-11-30) : `DocumentContextSourceFetcher` de
  [opensearch-project/neural-search](https://github.com/opensearch-project/neural-search/blob/main/src/main/java/org/opensearch/neuralsearch/processor/rerank/context/DocumentContextSourceFetcher.java)
  (identique au tag `3.10.0.0`) concatène les champs **sans séparateur**
  (« TitreCorps… ») ; les valeurs d'un champ multivalué sont jointes par
  une espace. La [doc du processeur](https://docs.opensearch.org/latest/search-plugins/search-pipelines/rerank-processor/)
  ne décrit pas cet assemblage. Aucune issue sur le séparateur ; voisines
  ouvertes : [neural-search#2038](https://github.com/opensearch-project/neural-search/issues/2038)
  et PR [#2039](https://github.com/opensearch-project/neural-search/pull/2039)
  (rerank de chunks nested).
- **Solution** : reranker sur un champ unique `rerank_text`
  (titre + `. ` + meta description), calculé à l'ingestion par le même script
  qu'Elasticsearch (`elasticsearch/pipelines/rerank-text.json`), et en Python pour
  Solr. Les trois moteurs soumettent alors exactement le même texte.

### FirstP et MaxP (2026-12-01)

Choix du texte reranké à la requête (`rerank_input`, spec §4.8) :
`title_meta`, FirstP (titre + 500 premiers mots), MaxP (meilleur passage).

- **FirstP** : natif dans Elasticsearch et OpenSearch (champ `rerank_firstp`
  calculé par la même fonction Python, `firstp_text`), fallback Solr calculé
  depuis `body`. Même texte partout (vérifié : 10/10 identiques entre le
  champ OpenSearch et le calcul Python).
- **MaxP** : **natif dans Elasticsearch seulement** (`chunk_rescorer` du
  `text_similarity_reranker` : passages notés par BM25 dans un index Lucene
  temporaire en mémoire, seul le meilleur va au reranker). OpenSearch n'a
  rien d'équivalent (le processeur `rerank` concatène des champs entiers,
  sans sélection ni troncature) ; Solr n'a pas de rerank. **Contournement** :
  fallback applicatif `best_passage` (`themes/search_proxy/backends/rerank_input.py`),
  même découpage par phrases (250 mots, 1 phrase de recouvrement), BM25 Python
  (k1 1,2, b 0,75) sur les passages du document. **Écart restant** : la
  sélection du passage n'est pas identique à celle d'Elasticsearch. Notre BM25
  découpe en mots `\w+` en minuscules, sans l'analyseur `french` ni
  racinisation ; l'analyseur et les statistiques du `chunk_rescorer` ne sont
  pas documentés. Mesure (index de test de 10 articles, `hybrid_rerank`,
  top 3) : les trois fallbacks concordent entre eux, 2/3 avec Elasticsearch.
- **Scores d'Elasticsearch décalés de 1** : en `text_similarity_reranker`
  vers TEI, Elasticsearch renvoie 1 + le score TEI (1,0039 pour 0,0039 chez
  OpenSearch et Solr). L'ordre n'est pas touché ; seuls les seuils
  (`min_score`) et l'affichage diffèrent. Cause non recherchée.
- **Caractères altérés par le connecteur de rerank OpenSearch** (constat et
  correctif du 2026-12-01, défaut antérieur à FirstP, touchait aussi
  `title_meta`) : un document dont le texte contient `"` recevait d'OpenSearch
  un score différent de l'appel direct à TEI (0,00223 contre 0,00242), ce qui
  inversait des quasi-égalités (top 3 FirstP : 2/3 avec Elasticsearch et
  Solr). Mesuré par `_predict/text_similarity` : `"` arrivait à TEI sous la
  forme `\"`, `\` doublé, et la requête subissait le même sort ; le
  pré-traitement remplaçait en plus les retours à la ligne par des espaces.
  **Cause** : ml-commons échappe déjà `text_docs` et `query_text` en JSON
  avant d'exécuter le script (écarts §15) ; la fonction `esc` du script
  échappait une seconde fois. **Correctif** : le script de
  `opensearch/connectors/bge-reranker-v2-m3.json` insère les valeurs telles
  quelles ; connecteur du modèle déployé mis à jour en place (`_undeploy`,
  `PUT _plugins/_ml/connectors/<id>`, `_deploy`). **Vérification** : douze cas
  (guillemets, barre oblique inverse, retour à la ligne, apostrophe, requête
  avec guillemets), score OpenSearch égal à l'appel direct à TEI à moins de
  0,001 près. Le connecteur d'embedding (fonctions intégrées
  `connector.pre_process.openai.embedding`) n'était pas touché : cosinus 1,0
  avec TEI sur les mêmes caractères.
- **Sources** (2026-12-01) : Elasticsearch,
  [text_similarity_reranker, `chunk_rescorer`](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/retrievers/text-similarity-reranker-retriever)
  et [Search Labs](https://www.elastic.co/search-labs/blog/llm-chunking-snippet-extraction)
  (BM25 sur index temporaire ; analyseur non précisé) ; OpenSearch,
  [Rerank processor](https://docs.opensearch.org/latest/search-plugins/search-pipelines/rerank-processor/)
  (pas de sélection de passage) et
  [neural-search#2038](https://github.com/opensearch-project/neural-search/issues/2038) /
  PR [#2039](https://github.com/opensearch-project/neural-search/pull/2039)
  (rerank de chunks nested, ouverts au 2026-11-30) ; décalage de 1 : aucune
  source trouvée ; double échappement : code ml-commons (écarts §15).

## 12. Rerank : latence d'Elasticsearch

- **Constat initial** : `bm25_rerank` Elasticsearch à 7,9 s puis 30 ms sur la même
  requête rejouée ; OpenSearch et Solr vers 4,5 à 5 s (rerank TEI sur CPU).
  Puis, TEI sur le GPU de laumou (2026-11-29) : Elasticsearch 8,8 à 10 s sur une requête
  neuve (10 résultats, fenêtre de 30), OpenSearch et Solr 80 à 160 ms.
- **Cause vérifiée** (2026-11-29) : le modèle de rerank d'Elasticsearch tournait sur
  le **nœud ML d'Elasticsearch**, CPU seulement (import Eland en FR, `.rerank-v1` en
  EN, `num_threads=2`), environ 200 ms par paire requête-document. Les
  nœuds ML d'un cluster auto-hébergé n'utilisent pas de GPU (libtorch CPU) ;
  le GPU n'existe que dans le service managé EIS (Elastic Cloud, ou Cloud
  Connect depuis un cluster auto-hébergé ≥ 9.3 avec une licence Enterprise
  **ou d'essai** et un compte Elastic Cloud, catalogue de modèles
  partiel ; précision du 2026-11-30, voir « Documentation »). Les 30 ms au second appel viennent
  du **cache d'inférence** du déploiement ML : il fausse toute mesure
  répétée.
- **Solution retenue** : `rerank-fr` et `rerank-en` deviennent des endpoints
  externes, service `hugging_face`, qui appellent le même `tei-rerank` que
  OpenSearch et Solr (`make crawl-setup-rerank`). Même requête Elasticsearch : 10 s →
  70 à 110 ms, top 10 identique (10/10, deux requêtes). Les trois moteurs
  utilisent désormais le même modèle sur le même GPU, en FR comme en EN
  (l'EN utilisait `.rerank-v1`, autre modèle). L'erreur 408 à froid
  disparaît avec le déploiement ML.
- **Effet de bord corrigé** : `tei-rerank` refusait plus de 32 textes par
  appel (422) ; la fenêtre de rerank monte à 100 documents à partir de
  34 résultats demandés, pour les trois moteurs. `--max-client-batch-size 100`
  dans `llamacpp/docker-compose.yml`.
- **Implémentation** : `elasticsearch/inference-endpoints/rerank-{fr,en}.json`
  (service `hugging_face`, `http://infer-host:8091/rerank`) ; cible
  `make crawl-setup-rerank` (DELETE puis PUT : le type de service ne se
  modifie pas en place), qui remplace `crawl-setup-rerank-fr` ; `rerank-en`
  retiré de `setup-semantic-stack.sh`. Même schéma que l'embedding `bge-m3`
  (service `openai` → TEI).
- **Documentation** (recherche du 2026-11-30) :
  - Aucune page officielle ne dit en toutes lettres que les nœuds ML
    auto-hébergés n'utilisent pas de GPU. Indices concordants : forums
    Elastic ([2022](https://discuss.elastic.co/t/does-nlp-in-elasticsearch8-5-1-support-gpu/319898),
    « Elasticsearch only runs on CPU » ;
    [2024](https://discuss.elastic.co/t/elastic-machine-learning-need-gpu/359471)) ;
    blog [Elastic Inference Service](https://www.elastic.co/blog/elastic-inference-service)
    (2025-10-09 : « from self-managed, CPU-based workflows to the
    GPU-optimized … Elastic Inference Service ») ; build de libtorch de
    `elastic/ml-cpp` (`build-setup/linux.md`, MKL / MKLDNN « for PyTorch CPU
    inference », sans CUDA). Le GPU d'Elasticsearch sert à l'indexation vectorielle
    (cuVS, [GPU vector indexing](https://www.elastic.co/docs/solutions/search/vector/gpu-vector-indexing)),
    pas à l'inférence.
  - [Connect self-managed cluster to EIS](https://www.elastic.co/docs/explore-analyze/elastic-inference/connect-self-managed-cluster-to-eis) :
    Elasticsearch ≥ 9.3, « Enterprise self-managed license or an active self-managed
    trial license », compte Elastic Cloud.
  - Cache d'inférence : `cache_size` de
    [start trained model deployment](https://www.elastic.co/docs/api/doc/elasticsearch/operation/operation-ml-start-trained-model-deployment)
    (« inference cache size … per node », défaut = taille du modèle,
    `0b` le désactive).
  - TEI, [CLI arguments](https://huggingface.co/docs/text-embeddings-inference/cli_arguments) :
    `--max-client-batch-size` « maximum number of inputs that a client can
    send in a single request », défaut 32 (d'où le 422).

## 13. Ingestion : coût des appels d'inférence

| | Elasticsearch | OpenSearch | Solr natif | Solr fallback |
|---|---|---|---|---|
| Qui appelle TEI | endpoint `_inference` (service `openai`) | connecteur ml-commons | `TextToVectorUpdateProcessorFactory` (LangChain4j) | l'application |
| Regroupement | chunks accumulés sur le lot `_bulk` (`indices.inference.batch_size`, 1 Mo), jusqu'à 2 048 entrées par appel, non réglable | `input_docs_processed_step_size` (32 au plus, la limite par requête du `tei-embed` de la stack) | **un document par appel** | lots de 16 chunks |
| Délai | — | `client_config.read_timeout` à 300 s (30 s par défaut, insuffisant sur CPU) | `timeout` du modèle (60 s) | 300 s |

- **Constat commun** : sur CPU, TEI met plusieurs minutes pour 10 articles ;
  l'ingestion des 490 articles n'est réaliste qu'avec TEI sur GPU (mode
  indexation, génération LLM arrêtée).
- **Constat GPU** : avec `TEI_MAX_BATCH_TOKENS=262144`, TEI sature une carte
  de 8 Go (CUDA OOM) dès que les lots sont gros. Contournement : petits lots
  (`--batch-size 2` OpenSearch, `1` Elasticsearch, 10 Solr). Correctif durable
  appliqué depuis (profils GPU du 2026-11-30, journal) :
  `TEI_MAX_BATCH_TOKENS=65536` dans `llamacpp/gpu-profiles/*.env`.
- **Limite TEI par requête** (corrigée le 2026-11-30) : le défaut de TEI
  est de 32 entrées par requête (`--max-client-batch-size`) ; au-delà,
  TEI rejette la requête (422 « batch size … > maximum allowed batch
  size »), il ne la découpe pas. Le chiffre de 64 cité auparavant est un
  réglage local (`TEI_MAX_CLIENT_BATCH_SIZE=64` dans le `llamacpp/.env` du
  poste) ; `.env.example` et le compose gardent 32.
- **Sources** (recherche du 2026-11-30) :
  - TEI, [CLI arguments](https://huggingface.co/docs/text-embeddings-inference/cli_arguments)
    (`--max-client-batch-size` 32, `--max-batch-tokens` 16 384, « cannot
    infer this number automatically ») ; OOM :
    [text-embeddings-inference#760](https://github.com/huggingface/text-embeddings-inference/issues/760)
    (images `turing-`, fermée par la PR #953, jalon 1.10.0).
  - Elasticsearch, code v9.4.1 : `OpenAiServiceFields.EMBEDDING_MAX_BATCH_SIZE = 2048`
    (repris de la limite d'OpenAI), passé à `EmbeddingRequestChunker` ;
    réglage de cluster `indices.inference.batch_size`
    (`ShardBulkInferenceActionFilter`, absent de la doc publique). Le
    service `custom` a un `batch_size` (défaut 10), contournement natif
    possible, non essayé
    ([elasticsearch-specification#5526](https://github.com/elastic/elasticsearch-specification/pull/5526/files)).
    Aucune issue trouvée sur un batch réglable pour le service `openai`.
  - OpenSearch, [batch ingestion](https://docs.opensearch.org/latest/ml-commons-plugin/remote-models/batch-ingestion/)
    (`input_docs_processed_step_size`, sans défaut documenté : sans lui,
    tout le lot du processeur part en un appel, `RemoteConnectorExecutor`) ;
    [Create connector](https://docs.opensearch.org/latest/ml-commons-plugin/api/connector-apis/create-connector/)
    (`client_config.read_timeout` « Default is 30 »).
  - Solr, [Text to Vector](https://solr.apache.org/guide/solr/latest/query-guide/text-to-vector.html)
    (« It will slow down substantially your indexing pipeline » ; conseille
    une seconde passe pour les vecteurs ; rien sur le regroupement). Code
    10.1 : `TextToVectorUpdateProcessor.processAdd` → `EmbeddingModel.embed`
    de LangChain4j, un appel par document. En cas d'échec (timeout, 422),
    l'exception est seulement journalisée (« Could not vectorise… ») et le
    document est **indexé sans vecteur**. Aucun ticket JIRA sur le
    regroupement ; voisin ouvert :
    [SOLR-18127](https://issues.apache.org/jira/browse/SOLR-18127)
    (interface native découplée de LangChain4j, PR apache/solr#4161).

## 14. Ingestion : création d'index OpenSearch

- **Constat** : la création implicite d'un index par `_bulk` échoue avec un
  champ `semantic` (« Failed to find model »).
- **Solution** : créer l'index explicitement (`PUT`, le template s'applique),
  et attendre l'état `DEPLOYED` des modèles avant d'ingérer.
- **Sources** (2026-11-30) : OpenSearch,
  [semantic field type](https://docs.opensearch.org/latest/mappings/supported-field-types/semantic/),
  « Limitations » : « does not support dynamic mappings… must be explicitly
  defined in the index mapping », modèle configuré au préalable. Le
  message « Failed to find model » vient de ml-commons
  (`GetModelTransportAction`, `TransportPredictionTaskAction`), ce qui va
  dans le sens d'un modèle pas encore chargé. Aucune issue GitHub trouvée
  sur la création implicite par `_bulk` avec un champ `semantic`.

## 15. Configuration : connecteurs OpenSearch

- Un connecteur exige un champ `credential` non vide, même sans
  authentification : valeur factice. Documenté (« Required for all
  protocols except `google_cloud` »,
  [Create connector](https://docs.opensearch.org/latest/ml-commons-plugin/api/connector-apis/create-connector/)) ;
  aucune issue ne demande de le rendre optionnel pour `http`.
- La `description` d'un connecteur refuse `[ ] { }`, et plus largement
  tout ce qui n'est pas lettre, chiffre, espace ou `.,!?():@-_/'"`
  (`SAFE_INPUT_PATTERN` de ml-commons, message « can only contain letters,
  numbers, spaces, and basic punctuation »). Origine : protection XSS,
  [ml-commons#3639](https://github.com/opensearch-project/ml-commons/issues/3639)
  fermée par la PR #3805 (2025-05-15) ; `/` ajouté ensuite (#3853, #3854).
- Painless n'accepte que `\\`, `\'` (chaîne entre apostrophes) et `\"`
  (chaîne entre guillemets) comme échappements ; ni `\n`, ni `\t`, ni
  `\uXXXX` (correction du 2026-11-30 : `\"` manquait ;
  [Painless literals](https://www.elastic.co/docs/reference/scripting-languages/painless/painless-literals),
  lexer `PainlessLexer.g4`). Les caractères de contrôle passent par
  `Character.toString((char) N)` ; ml-commons injecte aussi une fonction
  `escape()` dans les scripts de pré/post-traitement qui l'appellent
  (non essayée).
- **Pas d'échappement dans un script de pré-traitement** (2026-12-01) :
  ml-commons échappe lui-même `text_docs` et `query_text` en JSON avant le
  script (`ConnectorUtils.escapeMLInput` → `StringUtils.processTextDoc`,
  `gson.toJson` sans les guillemets extérieurs), décode la sortie du script
  (`gson.fromJson`), réencode les listes (`convertScriptStringToJsonString`)
  et n'échappe qu'une fois les chaînes simples (`escapeRemoteInferenceInputData`).
  Le script doit donc insérer les valeurs telles quelles ; les échapper
  produit `\"` côté serveur (constat et correctif : §11, « FirstP et MaxP »).
  La fonction `escape()` injectée par ml-commons ne l'est que dans les scripts
  de post-traitement. Sources : code ml-commons, branche `main`
  ([ConnectorUtils](https://github.com/opensearch-project/ml-commons/blob/main/ml-algorithms/src/main/java/org/opensearch/ml/engine/algorithms/remote/ConnectorUtils.java),
  [StringUtils](https://github.com/opensearch-project/ml-commons/blob/main/common/src/main/java/org/opensearch/ml/common/utils/StringUtils.java),
  [HttpConnector](https://github.com/opensearch-project/ml-commons/blob/main/common/src/main/java/org/opensearch/ml/common/connector/HttpConnector.java)),
  comportement vérifié sur OpenSearch 3.10.0 ; la doc des connecteurs ne le
  dit pas ; aucune issue trouvée sur ce piège.
- Les réglages ml-commons à ouvrir : `only_run_on_ml_node: false`,
  `connector.private_ip_enabled: true`, `trusted_connector_endpoints_regex`
  ([Cluster settings](https://docs.opensearch.org/latest/ml-commons-plugin/cluster-settings/) ;
  la doc ne lie `only_run_on_ml_node` qu'aux modèles locaux ; la liste de
  regex « replaces the entire default list » ; blog
  [private ML endpoints](https://opensearch.org/blog/connect-opensearch-to-private-ml-endpoints/)).

## 16. Configuration : Solr et le module language-models

- **Configset partagé** : le `configSetBaseDir` est
  `/var/solr/data/configsets`, pas `server/solr/configsets` (utilisé par
  `solr-precreate`). Un core par index est créé par CoreAdmin
  `CREATE configSet=search-proxy`.
- **Model store en mémoire** : quand le dossier de configuration du core
  n'est pas inscriptible (ici, le configset partagé), Solr bascule le
  model store en mémoire (« Cannot write to config directory … ;
  switching to use InMemory storage instead ») ; le modèle est perdu à
  chaque redémarrage. Un fichier
  `_schema_text-to-vector-model-store.json` statique dans le configset n'est
  **pas** relu dans ce mode (essayé ; `InMemoryStorageIO` ne lit jamais le
  disque). Contournement : l'adaptateur vérifie et
  réenregistre le modèle avant chaque usage. Piste non essayée, lue dans
  le code et absente du guide : `<restManager>` dans `solrconfig.xml` avec
  un `storageDir` inscriptible garderait le stockage sur fichier.
  Sources (2026-11-30) : `ManagedResourceStorage.newStorageIO` (10.1) ;
  repli introduit par [SOLR-6179](https://issues.apache.org/jira/browse/SOLR-6179)
  (4.10) ; même message dans
  [SOLR-15375](https://issues.apache.org/jira/browse/SOLR-15375), ouvert
  depuis 2021 ; [SOLR-15445](https://issues.apache.org/jira/browse/SOLR-15445)
  (stockage via ConfigSetService) ouvert.
- **Langue par core** : propriété de core `search.proxy.lang`, substituée dans
  l'attribut `type` du schéma (`text_${search.proxy.lang:fr}`).
- **CombinedQuery** fait toujours une recherche distribuée, même en
  standalone : chaque URL d'accès au nœud doit être dans
  `-Dsolr.security.allow.urls` (sinon 403). Le correctif proposé pour
  [SOLR-18676](https://issues.apache.org/jira/browse/SOLR-18676) (voir §9)
  ferait fusionner sur le core local, sans appel HTTP du nœud vers
  lui-même ; ce réglage deviendrait alors inutile.
- **Champs inconnus** : la chaîne `textToVector` ne crée pas de champs ;
  l'adaptateur filtre les champs envoyés.
- **Dates** : `pdate` exige le format ISO complet (`2023-03-08T00:00:00Z`).
- Un core créé par `solr-precreate` garde une copie du configset : le
  modifier ensuite n'a pas d'effet sur ce core.
- **Sources** (2026-11-30) :
  - [Configuring solr.xml](https://solr.apache.org/guide/solr/latest/configuration-guide/configuring-solr-xml.html)
    (`configSetBaseDir` = `$SOLR_HOME/configsets`) ; script
    `solr/docker/scripts/precreate-core` (10.1 : `cp -r` du configset dans
    le core).
  - [Property Substitution](https://solr.apache.org/guide/solr/latest/configuration-guide/property-substitution.html)
    (`${prop:default}` « in any XML configuration file ») ; l'usage dans
    l'attribut `type` du schéma n'est pas décrit, rien ne le contredit.
  - `allowUrls` : guide (propriété `solr.security.allow.urls`, liste vide
    par défaut en standalone) ; code `AllowListUrlChecker` 10.1 :
    `-Dsolr.security.allow.urls.enabled=false` désactive le contrôle (les
    noms 9.x `solr.allowUrls` / `solr.disable.allowUrls` ont changé en 10).
  - [Date Formatting & Date Math](https://solr.apache.org/guide/solr/latest/indexing-guide/date-formatting-math.html)
    (`YYYY-MM-DDThh:mm:ssZ`) ; alternative non utilisée :
    `ParseDateFieldUpdateProcessorFactory` du configset `_default`.
  - Champs inconnus avec `textToVector` : aucune littérature trouvée
    (comportement standard d'un schéma sans mode schemaless).

## 17. Fonctions sans équivalent dans Solr

| Fonction | Elasticsearch | OpenSearch | Solr 10.1 |
|---|---|---|---|
| Sparse (type ELSER) | ELSER | neural sparse | **absent** |
| Highlight sémantique | highlighter `semantic` | semantic highlighting (modèle dédié, non testé) | **absent** (highlighters lexicaux seulement) |
| Indexation vectorielle GPU | — | — | cuVS **inopérant en 10.1** (pas de build compatible Lucene 10.4) ; rester en 10.0.x |

- **Conséquence** : l'axe de comparaison commun se limite à dense `bge-m3` +
  BM25 + RRF (+ rerank, fallback dans Solr).
- **Sources** (recherche du 2026-11-30) :
  - cuVS : [notes Solr 10](https://solr.apache.org/guide/solr/latest/upgrade-notes/major-changes-in-solr-10.html)
    (« does not work in Solr 10.1 », « a cuVS-lucene library version
    compatible with Lucene 10.4 is not available », « skip Solr 10.1 and
    stay on Solr 10.0.x ») ;
    [SOLR-18556](https://issues.apache.org/jira/browse/SOLR-18556) ouvert
    (`NoSuchMethodError` au commit ; correctif attendu côté cuvs-lucene
    v26.12, sans version Solr cible).
  - Sparse : aucun ticket JIRA SOLR ni page du guide sur un champ sparse /
    SPLADE ; seul voisin, `RankField` / FeatureField
    ([SOLR-14590](https://issues.apache.org/jira/browse/SOLR-14590), 8.6),
    sans littérature sur un usage SPLADE.
  - Highlight sémantique : Elasticsearch,
    [highlighting](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/highlighting)
    (« By default, semantic and semantic_text fields use the semantic
    highlighter ») ; OpenSearch, highlighter `semantic` introduit en 3.0,
    avec un modèle de « sentence highlighting » déployé
    ([Highlight](https://docs.opensearch.org/latest/search-plugins/searching-data/highlight/)).
    Solr : aucun ticket.

## 18. Licence Elasticsearch

- **Constat** : le laboratoire fonctionne avec une licence d'essai Elasticsearch. À son
  expiration, la stack a dû être renouvelée par sauvegarde → réinitialisation
  → restauration (2026-11-27), et Kibana était indisponible entre-temps.
  OpenSearch et Solr n'ont pas de licence à gérer. Cette procédure n'est
  pas une procédure Elastic : elle contourne la règle d'un seul essai par
  version majeure (voir « Sources »).
- **Licence en cours** (2026-11-29) : essai, expiration le 2026-12-27.
- **Niveau exigé** (tranché le 2026-11-30 sur la grille officielle, qui
  remplace le « à confirmer » précédent) : toutes les fonctions Elasticsearch
  utilisées ici exigent **Enterprise**. C'est le cas du retriever `rrf`, du
  `text_similarity_reranker` et de l'API d'inférence avec des services
  tiers (`openai`, `hugging_face`). EIS (GPU) et l'indexation vectorielle
  sur GPU sont aussi Enterprise. Platinum ne couvre qu'ELSER et e5
  déployés sur les nœuds ML, et le ML. La recherche vectorielle, `knn` et
  le type `dense_vector` sont Basic. Les sources secondaires qui citaient
  Platinum pour l'API d'inférence sont contredites par la grille. Cas non
  tranché : `semantic_text` avec ELSER sur un nœud ML (ELSER est Platinum,
  mais il passe par l'API d'inférence, Enterprise).
- **Sources** (2026-11-30) :
  - [Elastic self-managed subscriptions](https://www.elastic.co/subscriptions)
    (PDF `subscriptions-2026-08-04.pdf`) : lignes « Retrievers: linear,
    rule, RRF, text similarity re-ranker », « Reciprocal Rank Fusion (RRF)
    for hybrid search », « Inference API - support for Elastic managed,
    third party, and self managed embeddings, reranking, and LLM
    providers », « Elastic Inference Service », « Indexing vectors with
    GPUs » cochées en Enterprise seulement.
  - [Semantic text field type](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/semantic-text) :
    mapping possible quelle que soit la licence, mais l'API d'inférence
    « requires an appropriate license » ; sans elle, l'indexation échoue.
  - Essai : [Start trial API](https://www.elastic.co/docs/api/doc/elasticsearch/operation/operation-license-post-start-trial)
    (30 jours, un essai par version majeure, extension sur demande) ;
    [Manage your license in a self-managed cluster](https://www.elastic.co/docs/deploy-manage/license/manage-your-license-in-self-managed-cluster)
    (à l'expiration, « your subscription level reverts to Basic ») ;
    [Start basic API](https://www.elastic.co/docs/api/doc/elasticsearch/operation/operation-license-post-start-basic).
    Kibana indisponible : seule l'ancienne page
    [License expiration](https://www.elastic.co/guide/en/elastic-stack-overview/current/license-expiration.html)
    (7.x, non maintenue) décrit le blocage des API de santé et de
    statistiques du cluster avec une licence expirée. Aucune source 9.x
    trouvée sur ce point.

## 19. Facettes : comptes `terms` approximatifs dans OpenSearch

- **Constat** (lot 7, 2026-11-30) : sur le corpus franceinfo identique, les
  comptes d'auteurs d'Elasticsearch et de Solr sont égaux ; ceux d'OpenSearch sont
  plus bas en fin de liste (ex. 30 au lieu de 34) et un auteur sort du top
  50. `doc_count_error_upper_bound` vaut 13.
- **Cause** (établie le 2026-11-30 par la documentation et le code ; elle
  remplace « non élucidée ») : la **recherche concurrente par segments**.
  - Depuis OpenSearch 3.0, elle est active par défaut en mode `auto`.
    Ce mode l'applique aux requêtes qui portent des agrégations.
  - En mode concurrent, `shard_size` s'applique à chaque *slice* de
    segments, pas au shard entier. Une erreur apparaît donc même sur un
    seul shard.
  - Dans le code 3.10.0 (`InternalTerms`), un seul résultat partiel donne
    toujours une erreur de 0. Une erreur de 13 sur un index à un shard ne
    peut venir que de la réduction de plusieurs slices.
  - Seul `shard_size` agit : 85 (défaut, 1,5 × size + 10) → erreur 13 ;
    200 → erreur 3 ; 1000 → erreur 0, comptes exacts.
  - Vérifié le 2026-11-30, en lecture seule : avec `request_cache=false`,
    l'erreur vaut 13 à `shard_size` 85 et 0 à 1000. Le profil de la
    requête montre des temps par slice, donc une exécution concurrente.
  - **Reste à expliquer** : l'essai du lot 7, où le mode passé à `none`
    n'avait rien changé. Aucun réglage d'index ne prime sur le cluster
    (vérifié). L'explication probable, non vérifiée, est le **cache de
    requêtes**. La requête est en `size: 0`, donc mise en cache, et la
    doc ne cite pas un changement de réglage de cluster parmi les causes
    d'invalidation : le résultat calculé avant, en mode concurrent, a pu
    être resservi. `shard_size`, lui, change la clé du cache.
    Contre-vérification à faire : `none` plus `request_cache=false`.
  - Ni `execution_hint` ni `collect_mode` n'agissent sur ce mécanisme.
  - La piste des chunks imbriqués (173 227 documents Lucene pour 74 356
    articles) n'a aucun appui : l'erreur ne dépend que du nombre de
    résultats partiels réduits.
- **Solution** : `shard_size: 1000` dans les agrégations de présélection
  (`agg_facets`, `themes/search_proxy/backends/base.py`, commun à Elasticsearch et
  à OpenSearch ; sans effet sur Elasticsearch). Auteurs et années sont alors
  identiques dans les trois moteurs.
- **Pour l'article** : une agrégation `terms` n'est exacte que si sa marge
  d'erreur est nulle ; la demander (`show_term_doc_count_error`) avant de
  comparer des comptes. Dans OpenSearch ≥ 3.0, cela vaut même sur un seul
  shard.
- **Sources** (2026-11-30) : OpenSearch,
  [Concurrent segment search](https://docs.opensearch.org/latest/search-plugins/concurrent-segment-search/),
  section « Terms aggregations ». Extraits : « the `shard_size` parameter
  is applied at the segment slice level. Because of this, concurrent
  search may introduce an additional document count error » ; mode `auto`
  par défaut depuis 3.0 ; le réglage d'index prime sur celui du cluster ;
  slices par défaut `max(1, min(processeurs/2, 4))`. Voir aussi
  [Terms aggregation](https://docs.opensearch.org/latest/aggregations/bucket/terms/)
  et [Index request cache](https://docs.opensearch.org/latest/search-plugins/caching/request-cache/)
  (« only requests with size=0 are cacheable »). Historique :
  [OpenSearch#11680](https://github.com/opensearch-project/OpenSearch/issues/11680)
  (« Doc count error needs to be computed at the slice level »), fermée le
  2024-01-11 par la PR
  [#11732](https://github.com/opensearch-project/OpenSearch/pull/11732)
  (2.12.0, heuristique `slice_size == shard_size`). Le
  [commentaire de jed326](https://github.com/opensearch-project/OpenSearch/issues/11680#issuecomment-1885882985)
  décrit exactement nos symptômes : comptes plus bas, erreur plus haute.
  C'est un comportement documenté, pas un bug ouvert.

## 20. Sémantique : fenêtre réelle de la jambe sémantique dans Elasticsearch

- **Constat** (lot 7, 2026-11-30) : avec une fenêtre de rerank de 60, le
  top 10 Elasticsearch `semantic_rerank` était identique à celui d'une fenêtre de 10
  (10/10), alors qu'OpenSearch et Solr changent (1/10) ; le debug montrait
  10 candidats seulement.
- **Cause** (vérifiée) : sur un `semantic_text` **dense**, la requête
  `semantic` règle le `k` de son kNN sur le `size` de la requête de premier
  niveau, pas sur la fenêtre du retriever parent. Mesures : `semantic` seul
  à `size` 10 → 10 documents ; même requête sous un
  `text_similarity_reranker` de fenêtre 60, `size` 10 → 10 documents ; sous
  un `rrf` de fenêtre 50 → 10 documents. Conséquences : le reranker de
  `semantic_rerank` ne voyait que `size` candidats, et la jambe sémantique
  de `hybrid` / `hybrid_rerank` n'apportait que `size` documents à la
  fusion (§8).
- **Lecture du code** (2026-11-30, Elasticsearch v9.4.1) : `SemanticTextFieldMapper.semanticQuery`
  construit un `KnnVectorQueryBuilder` avec `k = max(size, 10)` et
  `num_candidates` nul, `size` étant celui du contexte de recherche du
  shard. Donc `k` = 10 pour tout `size` de 0 à 10. Mais
  `CompoundRetrieverBuilder` fixe le `size` des recherches internes à
  `rank_window_size` : le code prédirait un `k` égal à la fenêtre sous un
  retriever, ce qui contredit la mesure (10 documents). Le chemin qui
  ramène `k` à 10 n'est pas élucidé ; la mesure fait foi. À lire avec
  `profile: true` si le point doit figurer dans un article.
- **Solution** : requête `knn` sur le même champ `semantic_text`, avec `k`
  explicite (fenêtre de rerank, ou fenêtre RRF) et
  `query_vector_builder.text_embedding`. À `k` égal, elle rend exactement
  le même classement que `semantic` (même ordre, mêmes scores, 3 requêtes)
  et le surlignage `semantic` fonctionne. En sparse (ELSER), `semantic` n'a
  pas de `k` : elle est conservée.
- **Implémentation** : `BaseSemanticSearch._semantic_leg` (dense ou sparse
  lu dans le mapping, mis en cache), utilisé par `semantic_rerank.py`,
  `hybrid.py`, `hybrid_rerank.py` du prototype
  (`themes/semantic_search/modules/nlp_semantic_search/`) ; la page `/`
  en bénéficie aussi. Le mode `semantic` seul garde la requête `semantic`.
- **Pour l'article** : la même intention (« fournir N candidats
  sémantiques à l'étape suivante ») s'écrit `k` dans `knn` (Elasticsearch),
  `k` dans `neural` (OpenSearch), `topK` dans `knn_text_to_vector` (Solr) ;
  la requête `semantic`, plus simple, le masque.
- **Sources** (2026-11-30) : la doc de la
  [requête `semantic`](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-semantic-query)
  la qualifie de « legacy query type », recommande `match`, et n'a que
  `field` et `query` (pas de `k`) ; [knn query](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-knn-query)
  (`k` « Defaults to search request size ») ; réponse d'Elastic sur le
  [forum](https://discuss.elastic.co/t/367169) (2024 : « If you want to
  fine-tune your query, use the appropriate vector query against your
  semantic_text field ») ; `knn` sur `semantic_text` introduit par
  [elastic/elasticsearch#119011](https://github.com/elastic/elasticsearch/pull/119011)
  (8.18 / 9.0). Aucune issue trouvée sur le `k` de la requête `semantic`
  sous un retriever.

## 21. Filtres : pré-filtrage de la recherche vectorielle

Une présélection (auteur, rubrique, année) doit filtrer **avant** le kNN :
filtrée après, une recherche des 10 plus proches voisins d'un auteur de 25
articles ne rend presque rien. Vérifié le 2026-11-30 sur franceinfo, 4
moteurs × 6 modes : 10 résultats, tous conformes au filtre, y compris pour
un auteur de 25 articles.

| | Elasticsearch | OpenSearch | Solr | Solr chunks |
|---|---|---|---|---|
| Lexical | `bool.filter` | `bool.filter` | `fq` | `fq` |
| Vectoriel | `knn.filter` (avec `knn`) ; `bool.filter` autour de `semantic` | `filter` de la requête `neural` (faiss) | `preFilter` du kNN | `preFilter` sur les **enfants** : `{!child of=…}` des parents retenus |
| Piège | `bool.filter` autour d'un **`knn`** filtre *après* : 0 résultat mesuré | — | `fq` seul n'est un pré-filtre que si le kNN est la requête principale (pas dans l'hybride) | les filtres portent sur les parents, le kNN sur les chunks |

- **Implémentation** : clauses de filtre communes à Elasticsearch et à OpenSearch
  (`BaseSemanticSearch._filter_clauses_by_facet`, clé `section` ajoutée) ;
  `filter_queries` et `_chunk_params` de
  `themes/search_proxy/backends/solr.py`. Champ rubrique
  `url_path_dir1` ajouté au schéma Solr : vide tant que le core n'est pas
  réingéré (lot 6).
- **Défaut Elasticsearch rencontré** : un `text_similarity_reranker` posé sur un
  `rrf` sans aucun candidat (filtre qui n'admet aucun document) répond 400
  « [rank] requires [size] greater than [0] » au lieu d'une liste vide
  (vérifié aussi avec l'ancienne requête `semantic`). Contournement :
  `_rerank_search` rend une réponse vide. **Corrigé en amont** :
  [elastic/elasticsearch#155099](https://github.com/elastic/elasticsearch/pull/155099)
  (« Fix error caused by empty reranker results », fusionnée le
  2026-07-27, versions 9.4.5, 9.5.1 et 9.6.0 ; aucune issue liée) : la
  taille interne vaut le nombre de candidats, 0, avec un `rankBuilder`
  posé, ce qui déclenche la validation de `SearchSourceBuilder`. Le
  contournement reste nécessaire en 9.4.1 et devient inutile à partir de
  9.4.5.
- **Sources** (recherche du 2026-11-30) :
  - Elasticsearch, [knn query](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-knn-query),
    « Pre-filters and post-filters » (« All other filters found in the
    Query DSL tree are applied as post-filters ») ;
    [semantic_text](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/semantic-text),
    « Pre-filtering for dense vector queries » (9.3, PR
    [#138989](https://github.com/elastic/elasticsearch/pull/138989) : les
    clauses du `bool` parent servent de pré-filtre à `semantic` / `match`,
    mais pas à une requête `knn` directe ; pas de pré-filtrage automatique
    pour `nested`).
  - OpenSearch, [Efficient k-NN filtering](https://docs.opensearch.org/latest/vector-search/filter-search-knn/efficient-knn-filtering/)
    (faiss depuis 2.9 : recherche exacte pré-filtrée ou approximation
    « with modified post-filtering » selon la sélectivité). Ouvert :
    [k-NN#3606](https://github.com/opensearch-project/k-NN/issues/3606)
    (2026-09-28 : rappel faiss de 0,78 à 5 % de filtre en kNN **imbriqué**,
    cas du champ `semantic` découpé).
  - Solr, [Dense Vector Search 10.1](https://solr.apache.org/guide/solr/10_1/query-guide/dense-vector-search.html),
    « Implicit Pre-Filtering » (« When a vector search query parser is used
    as an `fq` param, or as a subquery clause in a larger query: No
    implicit Pre-Filter is used ») ; `parents.preFilter` de `childrenOf`
    ([SOLR-17736](https://issues.apache.org/jira/browse/SOLR-17736), 10.1 ;
    valeurs répétées corrigées par SOLR-18039) : équivalent natif possible
    du `{!child of=…}` de `solr-chunks`, non essayé.

## 22. Pagination : paginer un classement kNN, hybride ou reranké

> Candidat à un article (« Paginer des résultats rerankés »). Recherche
> documentaire du 2026-11-30 ; sources en fin de section.

### Le problème

Une recherche lexicale se pagine par `from` / `size` (Elasticsearch, OpenSearch) ou
`start` / `rows` (Solr) : chaque page relance la requête et le classement
reste le même tant que l'index ne change pas. Ce n'est plus vrai dès qu'une
étape ne classe qu'une **fenêtre** de candidats :

- **kNN** : seuls `k` documents existent. Pour la page 2, il faut agrandir
  `k`, et un HNSW plus large explore autrement (§7) : la page 1 recalculée
  n'est plus la même, d'où doublons ou trous entre pages.
- **Rerank** : le classement dépend de la fenêtre soumise au cross-encoder.
  Mesure du lot 7 : fenêtre 10 → 60, top 10 commun de 1/10 à 3/10 dans les
  trois moteurs. Une fenêtre qui grandit avec les pages donne des pages
  incohérentes.
- **Hybride RRF** : la fusion ne porte que sur la fenêtre RRF ; au-delà,
  pas de rang fusionné.

### Ce que fait chaque moteur

| | Elasticsearch | OpenSearch | Solr |
|---|---|---|---|
| Rerank / rescore | `rescore.window_size` à garder **constant** d'une page à l'autre (doc) ; LTR : `window_size ≥ from + size` | processeur `rerank` = processeur de réponse : il reclasse les seuls hits de la page rendue ; avec `from`, chaque page est reclassée à part (vérifié dans le code, `RescoringRerankProcessor`) | ReRank : `reRankDocs` est un **minimum**, porté automatiquement à `start + rows` : pas de page vide, mais la fenêtre change d'une page à l'autre |
| Hybride | retriever `rrf` : `from + size > rank_window_size` → 0 résultat ; cohérence garantie seulement à `rank_window_size` constant | `pagination_depth` (2.19) : à garder **identique** entre pages ; l'augmenter pour aller plus loin | `/hybrid` : sans `shards.rows`, la réserve de fusion suit `start + rows` (fenêtre élargie) ; avec `shards.rows` ≥ la page la plus profonde, fenêtre fixe (doc, non testé) ; pas de `cursorMark` |
| kNN | `k` vaut par défaut le `size` de la requête (pas `from + size`) et borne les résultats (doc) | `k` | `topK` |
| Pagination profonde | `search_after` + PIT : stable pour le lexical, ne lève pas la borne `k` | idem | `cursorMark` (non supporté par `/hybrid`) |

Deux familles s'opposent : **fenêtre fixe** (Elasticsearch, OpenSearch : cohérent,
mais rien au-delà de la fenêtre) et **fenêtre élargie à la demande** (Solr
ReRank : jamais vide, mais le classement peut bouger entre pages). Vespa
reclasse globalement un nombre fixe de documents (`rerank-count`, 100 par
défaut) ; pas d'énoncé trouvé sur la cohérence au-delà.

### Solution retenue dans `/compare` (2026-11-30)

**Récupérer une fois, paginer dans l'application** — la solution suggérée
sur le forum Elastic pour le rescore, et cohérente avec la règle « fenêtre
constante » d'Elasticsearch et d'OpenSearch :

- une seule requête par colonne et par recherche, qui rend W documents
  classés (« profondeur », 100 au plus = limite de `tei-rerank`) ; avec
  rerank, la fenêtre avant rerank est ≥ W ;
- l'UI découpe ces W documents en pages de n, sans rappeler les moteurs :
  ni doublon ni trou, un seul rerank ;
- au-delà de W : « fin de la liste classée », pas de rang comparable ;
- le rang dans les autres colonnes porte sur les W documents.

Avantage pour la comparaison : un mécanisme **identique dans les trois
moteurs**, quand leurs mécanismes natifs diffèrent (`rank_window_size`,
`pagination_depth`, `reRankDocs` élargi). Limite assumée : pas de
pagination au-delà de 100 documents ; une pagination profonde n'aurait de
sens qu'en BM25 seul.

### Sources

- Elasticsearch, [Rescore search results](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/rescore-search-results)
  (window_size constant entre pages ; même avertissement en
  [6.8](https://www.elastic.co/guide/en/elasticsearch/reference/6.8/search-request-rescore.html)) ;
  [Learning To Rank, search usage](https://www.elastic.co/guide/en/elasticsearch/reference/8.18/learning-to-rank-search-usage.html)
  (`window_size ≥ from + size`) ; forum
  [Questions about LTR rescore](https://discuss.elastic.co/t/questions-about-ltr-rescore/371972.md)
  (fenêtre couvrant la page la plus profonde, ou pagination dans
  l'application).
- Elasticsearch, [Reciprocal rank fusion](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion)
  (9.x : `from + size > rank_window_size` → 0 résultat ; cohérence
  garantie seulement si `rank_window_size` reste le même ; déjà en
  [8.15](https://www.elastic.co/guide/en/elasticsearch/reference/8.15/rrf.html)) ;
  [text_similarity_reranker](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/retrievers/text-similarity-reranker-retriever)
  (pas d'énoncé explicite sur la pagination).
- Elasticsearch, kNN : forum
  [size et from dans une recherche knn](https://discuss.elastic.co/t/the-use-of-size-and-from-parameter-in-a-knn-search/343962),
  [plus de 10 résultats en ANN](https://discuss.elastic.co/t/not-able-to-get-more-than-10-results-in-ann-search-using-es-8-5-0-docker-image/318429) ;
  Search Labs, [How to choose the best k and num_candidates](https://www.elastic.co/search-labs/blog/elasticsearch-knn-and-num-candidates-strategies) ;
  énoncé officiel (ajouté le 2026-11-30) :
  [knn query](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-knn-query)
  (`k` « Defaults to search request size » ; dans le code v9.4.1,
  `KnnVectorQueryBuilder` et `KnnSearchBuilder` prennent `k = size`, et
  non `from + size`) ; J. Tibshirani, forum,
  [kNN et search_after](https://discuss.elastic.co/t/does-k-nearest-neighbor-knn-search-supports-search-after-pagination/315222)
  (2022 : « with approximate kNN search it is not possible to page through
  all documents in order of their vector similarity »).
- OpenSearch, [Hybrid search pagination](https://docs.opensearch.org/3.3/vector-search/ai-search/hybrid-search/pagination/) ;
  blog [Navigating pagination in hybrid queries with pagination_depth](https://opensearch.org/blog/navigating-pagination-in-hybrid-queries-with-the-pagination_depth-parameter/) ;
  forum [Hybrid search: pagination best practices](https://forum.opensearch.org/t/hybrid-search-pagination-best-practices/23545),
  [k et pagination_depth](https://forum.opensearch.org/t/optimal-k-and-pagination-depth-for-a-hybrid-search-that-blends-a-lexical-match-query-with-knn/25428) ;
  [Rerank processor](https://docs.opensearch.org/3.2/search-plugins/search-pipelines/rerank-processor/)
  (rien sur la pagination ; code `RescoringRerankProcessor.rerank` de
  `opensearch-project/neural-search` : tri des seuls hits de la réponse ;
  choix de conception de la RFC
  [neural-search#485](https://github.com/opensearch-project/neural-search/issues/485),
  « if user is getting X documents from opensearch, we should re-rank all
  of them », PR #494 ; aucune issue sur rerank et pagination) ;
  [Paginate results](https://opensearch.org/docs/2.4/opensearch/search/paginate) (PIT).
- Solr, [Query Re-Ranking](https://solr.apache.org/guide/6_6/query-re-ranking.html)
  (`reRankDocs` minimum porté à `start + rows` ; même texte en
  [7.4](https://solr.apache.org/guide/7_4/query-re-ranking.html)) ;
  [JSON Combined Query DSL](https://solr.apache.org/guide/solr/10_1/query-guide/json-combined-query-dsl.html)
  (10.1 : « unsupported for grouping and Cursors » ; `shards.rows` « to at
  least your deepest expected start + rows … giving more consistent
  ordering across pages », SOLR-18290, voir §8).
- Vespa, [Phased ranking](https://docs.vespa.ai/en/ranking/phased-ranking.html)
  (`rerank-count`) ; [Query API](https://docs.vespa.ai/en/reference/api/query.html)
  (`offset`, `hits`).

## 23. Passage qui a motivé le match

Retrouver, pour un document classé par la recherche vectorielle, le chunk
dont la similarité a donné son score (option « Passages sémantiques » de
`/compare`, spec §4.9).

| | Elasticsearch | OpenSearch | Solr (`solr`) | Solr (`solr-chunks`) |
|---|---|---|---|---|
| Mécanisme | surligneur `semantic` sur le champ `semantic_text` : chunks triés par score, dans la requête elle-même | pas de surligneur sans modèle dédié ; requête `nested` + `inner_hits` sur les chunks du champ `semantic` | **aucun** : un vecteur par article, pas de passage | kNN sur les chunks enfants des hits, meilleur enfant par parent |
| Requête de plus | non | oui | oui (passage indicatif) | oui |
| Score du chunk | non renvoyé | oui, égal au score du document | — | oui, égal au score du document |

- **Elasticsearch** : le surligneur `semantic` renvoie directement les chunks
  les mieux alignés avec la requête, sans score. Il est déjà dans les
  requêtes du prototype.
- **OpenSearch** : le surligneur sémantique exige un modèle de surlignage de
  phrases (inférence dans le moteur ou modèle distant dédié), contraire au
  §2.1 de la spec. **Contournement** : réécrire la requête `neural` du champ
  `semantic` en `nested` sur `body_semantic_semantic_info.chunks`
  (`score_mode: max`, `inner_hits` de taille 1). Vérifié : mêmes scores que la
  requête `semantic`. **Piège** : le filtre des documents affichés doit être
  dans le `neural` (filtrage efficace) ; placé à l'extérieur du `nested`, le kNN
  global sur les chunks ne retrouvait que 3 documents sur 6 (ceux éloignés de
  la requête manquaient). Les vecteurs des chunks ne sont pas dans `_source`
  (valeur de remplacement à la place) : impossible de recalculer côté
  application.
- **Solr natif** : la chaîne `textToVector` produit un vecteur par article ;
  aucun passage n'a motivé le match. `/compare` affiche le meilleur chunk de
  `solr-chunks` (même core), marqué « indicatif ».
- **Implémentation** : `_best_chunks` de `themes/search_proxy/backends/elasticsearch.py`,
  `opensearch.py`, `solr.py` ; réduction à la phrase la plus proche, commune,
  dans `passages.py` (TEI, application).
- **Sources** (2026-12-01) : Elasticsearch,
  [highlighting, semantic highlighter](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/highlighting) ;
  OpenSearch, [nested k-NN, `inner_hits` et `score_mode: max`](https://docs.opensearch.org/latest/vector-search/specialized-operations/nested-search-knn/)
  et [Highlight](https://docs.opensearch.org/latest/search-plugins/searching-data/highlight/)
  (surligneur `semantic` avec un modèle de « sentence highlighting ») ;
  `inner_hits` sur les chunks d'un champ `semantic` et vecteurs absents de
  `_source` : constatés, non décrits dans la doc du champ
  [`semantic`](https://docs.opensearch.org/latest/mappings/supported-field-types/semantic/) ;
  Solr, [Dense Vector Search](https://solr.apache.org/guide/solr/latest/query-guide/dense-vector-search.html)
  (`childrenOf`). Aucune issue trouvée sur ces points.

## Pistes pour la synthèse

- Le **lexical est entièrement alignable** : même analyse, même similarité ;
  il faut seulement reproduire la logique de combinaison des champs et
  partir d'index sans suppressions.
- Le **rerank est alignable** dès que le texte soumis est le même, y compris
  quand il sort du moteur (Solr).
- Le **sémantique ne l'est qu'en partie** : découpage propre à chaque moteur,
  quantification, nature approximative de HNSW. C'est là que se jouent les
  vraies différences « produit ».
- **Point d'attention : la recherche sémantique dépend du cycle de vie des
  segments Lucene** (§7). Dans les moteurs à HNSW Lucene (Elasticsearch, Solr), la
  file de candidats de chaque segment est une part de `k` proportionnelle à
  sa taille (Lucene ≥ 10.3) : le nombre et la taille des segments, donc le
  rythme d'ingestion, les commits et les fusions automatiques, changent le
  résultat sans que les données changent ; fusionner en un segment
  *réduit* l'exploration (rappel 0,90 → 0,76 mesuré dans Solr). Avec faiss
  (OpenSearch), chaque segment garde un `ef_search` fixe (100), quelle que
  soit sa taille : effet attendu plus faible, non mesuré. Traitement :
  élargir la file indépendamment du nombre de résultats (Solr
  `topK = 3 × k`, aligné sur la file effective d'Elasticsearch), relever l'état des
  segments avec chaque série de mesures ; une recherche exacte est le seul
  résultat indépendant des segments. Reste à mesurer : rappel d'Elasticsearch et
  d'OpenSearch face à leur recherche exhaustive.
- **Ce que l'on paie en contournements** : Solr exige du code applicatif
  pour le découpage et le rerank ; OpenSearch demande des connecteurs et du
  Painless ; Elasticsearch demande une licence.
