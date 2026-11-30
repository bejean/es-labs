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
> Dernière mise à jour : 2026-11-30 (lot 7 : facettes OpenSearch §19, fenêtre sémantique ES §20, pré-filtrage vectoriel §21, pagination §22 ; avant : lots 1 à 4, HNSW et segments, rerank ES sur TEI).

## Conditions de comparaison

- **Corpus** : blog Elastic en français, 490 articles
  (`data/output-clean/elastic-blog-fr`), même index logique
  `crawl-semantic-m3-fr-elastic-blog-fr` dans les trois moteurs.
- **Modèles communs** (règle d'équité) : les trois moteurs appellent les
  mêmes serveurs TEI, `BAAI/bge-m3` (embeddings, 1024 dims) et
  `BAAI/bge-reranker-v2-m3` (cross-encoder). Le rerank de l'ES passe lui aussi
  par TEI depuis le 2026-11-29 (endpoints `rerank-fr` / `rerank-en`, service
  `hugging_face`) ; il tournait avant sur le nœud ML de l'ES (voir §10).
- **Mêmes réglages applicatifs** : requête lexicale, fenêtres RRF et rerank,
  `rank_constant` repris du prototype `themes/semantic_search`.
- **Mesure** : recouvrement du top 5 avec l'ES et latence côté client, sur la
  requête « comment améliorer la pertinence de la recherche sémantique ».
  Une seule requête : les chiffres sont indicatifs (pas encore d'évaluation
  nDCG ; lot 5 planifié, spec §4.6).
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
| 7 | Sémantique | HNSW approximatif : résultats qui bougent avec le cycle de vie des segments Lucene (ES, Solr) ; faiss (OS) à `ef_search` fixe | en partie (file de candidats, segments relevés) | file Solr alignée sur l'ES ; ES/OS non mesurés |
| 8 | Hybride | Fenêtre RRF exprimée différemment ; pas de fenêtre dans Solr | oui | aligné par `limit` |
| 9 | Hybride | Score RRF faux dans Solr avec `fields: ["id","score"]` | oui | contourné |
| 10 | Rerank | Pas de cross-encoder natif dans Solr | non | fallback applicatif, même ordre |
| 11 | Rerank | Texte soumis au reranker assemblé par OpenSearch | oui | aligné (`rerank_text`) |
| 12 | Rerank | Rerank ES sur le CPU du nœud ML (≈100× plus lent) | oui | **aligné** : ES appelle TEI |
| 13 | Ingestion | Coût et limites des appels d'inférence à l'indexation | oui | contourné |
| 14 | Ingestion | OpenSearch : création implicite d'index impossible avec `semantic` | oui | contourné |
| 15 | Configuration | Particularités des connecteurs OpenSearch | oui | contourné |
| 16 | Configuration | Particularités du module language-models de Solr | oui | contourné |
| 17 | Fonctions | Sparse, highlight sémantique, GPU : absents dans Solr | non | hors axe commun |
| 18 | Licence | Fonctions ES utilisées soumises à licence | non | constat |
| 19 | Facettes | Comptes `terms` d'OpenSearch approximatifs sur un seul shard | oui | **aligné** (`shard_size` 1000) ; cause non élucidée |
| 20 | Sémantique | ES : la requête `semantic` limite le kNN au `size` de la requête, pas à la fenêtre du rerank ou du RRF | oui | **corrigé** (requête `knn`, `k` explicite) |
| 21 | Filtres | Pré-filtrage de la recherche vectorielle : syntaxe et pièges propres à chaque moteur | oui | **aligné** (pré-filtre dans les 4 moteurs) |
| 22 | Pagination | Paginer un classement kNN, hybride ou reranké : mécanisme différent dans chaque moteur | oui | **aligné** : liste figée une fois, paginée dans l'UI |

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
- **Implémentation** : moteur `solr-chunks` de
  `themes/search_proxy/backends/solr.py` (`chunk_text`, vectorisation TEI par
  lots, chunks en documents enfants, requête `knn_text_to_vector` +
  `childrenOf`).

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
   (`KnnFloatVectorQuery`, ou `DiversifyingChildrenFloatKnnVectorQuery`
   pour le `childrenOf` de Solr) parcourt le graphe de chaque segment, puis
   garde les `k` meilleurs de l'ensemble. Depuis Lucene 10.3, la file de
   chaque segment n'est **pas** `k` mais une part de `k` proportionnelle à la
   taille du segment, plus une marge (stratégie « optimiste », détail
   ci-dessous) [Lucene-changes] [Lucene-src]. L'ES ajoute un niveau : `k` et
   `num_candidates` s'entendent **par shard**, et le shard parcourt chacun
   de ses segments [ES-knn].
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
  segments (au moment de la mesure : 5 dans l'ES, 9 dans OpenSearch, 7 puis 1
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
- **Graphe d'un segment fusionné.** Lucene n'assemble pas les graphes
  existants. Il part du graphe du plus gros segment fusionné, s'il n'a pas
  de suppressions (GITHUB#12050), puis y insère les vecteurs des autres
  segments ; sinon il reconstruit le graphe (Lucene 10.4 évite cette
  reconstruction pour une fusion d'un seul segment avec suppressions,
  GITHUB#15003). Le graphe obtenu dépend donc de l'historique des fusions :
  il n'est pas celui qu'une indexation en une fois aurait construit.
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
| File de chaque segment | proportionnelle à sa taille, marge, 2ᵉ passe (Lucene 10.4) ✓ | dépend de `num_candidates` ; formule Lucene appliquée ou non ? | `ef_search` = 100 par segment, quelle que soit sa taille ✓ |
| Effet d'une fusion en un segment | file ramenée à `k` : rappel en baisse ✓ (mesuré) | résultats modifiés ✓ (mesuré, §3) ; sens de l'effet non isolé | file inchangée (100) ; effet non mesuré |
| Petits segments sans graphe | non (recherche exacte seulement si segment ≤ file) ✓ | `flat_index_threshold` (9.4, défaut propre au format) ✓ | `index.knn.advanced.approximate_threshold` (défaut 0 : graphe toujours construit) ✓ |
| Graphe à la fusion | initialisé depuis le plus gros segment sans suppressions ✓ | idem (Lucene) ✓ | reconstruit par faiss ? |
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
  GITHUB#15003 côté Lucene) ; elle reste coûteuse, car les vecteurs des
  autres segments sont réinsérés un à un.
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
- [ES-dense-vector] également pour `flat_index_threshold` (9.4) ;
  Elasticsearch, *Distributed Architecture Guide*, « Segment Merges »
  (`docs/internal/DistributedArchitectureGuide.md`).
- [OS-knn] OpenSearch, *Vector search settings* (`approximate_threshold`,
  `ef_search`, réglages « remote index build ») et *Building vector indexes
  remotely using GPUs*, dépôt `opensearch-project/documentation-website`,
  `_vector-search/settings.md` et `_vector-search/remote-index-build.md`.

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
- **Biais découvert le 2026-11-30** (§20) : jusque-là, la jambe sémantique
  de l'ES n'apportait que `size` documents à la fusion (10), contre la
  fenêtre RRF (50) pour OpenSearch et Solr. Les recouvrements `hybrid` et
  `hybrid_rerank` mesurés aux lots 2 à 4 portent ce biais ; corrigé depuis.

## 9. Hybride : score RRF faux dans Solr

- **Constat** (POC) : avec `fields: ["id","score"]` seuls, Solr renvoie le
  score d'une des sous-requêtes et non le score RRF (le `maxScore` est juste).
- **Contournement** : demander au moins un champ stocké en plus de `id` et
  `score`. Avec cela, le score vaut bien `1/(k+r1) + 1/(k+r2)` (2/61 attendu,
  vérifié).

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
  moteurs (top 5 : 2/5 OS, 1/5 Solr par rapport à l'ES). Le pool soumis au
  reranker est le top 20 sémantique de chaque moteur, qui ne se recouvre
  qu'à 12/20 (OS) et 8/20 (Solr) avec l'ES : l'écart sémantique (§5 à §7)
  passe tel quel au reranker. En `bm25_rerank` et `hybrid_rerank`, la part
  lexicale du pool, identique, compense. Une seule requête : indicatif.
  Mesure biaisée côté ES (pool limité à `size`, §20) : à refaire.
- **Impossible** : rerank cross-encoder exécuté par Solr lui-même.
- **Implémentation** : rerank applicatif `_rerank` de
  `themes/search_proxy/backends/solr.py` (signalé `fallback=True`) ;
  `semantic_rerank` : `themes/semantic_search/modules/nlp_semantic_search/semantic_rerank.py`
  (ES), branches `semantic_rerank` des adaptateurs OpenSearch et Solr.

## 11. Rerank : texte soumis au reranker

- **Constat** (POC) : le processeur `rerank` d'OpenSearch assemble lui-même
  les `document_fields` (par exemple `title` + `body`). L'ordre obtenu est
  bon, mais les scores diffèrent d'un appel TEI direct.
- **Solution** : reranker sur un champ unique `rerank_text`
  (titre + `. ` + meta description), calculé à l'ingestion par le même script
  que l'ES (`elasticsearch/pipelines/rerank-text.json`), et en Python pour
  Solr. Les trois moteurs soumettent alors exactement le même texte.

## 12. Rerank : latence de l'ES

- **Constat initial** : `bm25_rerank` ES à 7,9 s puis 30 ms sur la même
  requête rejouée ; OpenSearch et Solr vers 4,5 à 5 s (rerank TEI sur CPU).
  Puis, TEI sur le GPU de laumou (2026-11-29) : ES 8,8 à 10 s sur une requête
  neuve (10 résultats, fenêtre de 30), OpenSearch et Solr 80 à 160 ms.
- **Cause vérifiée** (2026-11-29) : le modèle de rerank de l'ES tournait sur
  le **nœud ML de l'ES**, CPU seulement (import Eland en FR, `.rerank-v1` en
  EN, `num_threads=2`), environ 200 ms par paire requête-document. Les
  nœuds ML d'un cluster auto-hébergé n'utilisent pas de GPU (libtorch CPU) ;
  le GPU n'existe que dans le service managé EIS (Elastic Cloud, ou Cloud
  Connect avec une licence Enterprise). Les 30 ms au second appel viennent
  du **cache d'inférence** du déploiement ML : il fausse toute mesure
  répétée.
- **Solution retenue** : `rerank-fr` et `rerank-en` deviennent des endpoints
  externes, service `hugging_face`, qui appellent le même `tei-rerank` que
  OpenSearch et Solr (`make crawl-setup-rerank`). Même requête ES : 10 s →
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
- **Licence en cours** (2026-11-29) : essai, expiration le 2026-12-27.
- **À préciser avant publication** : quelles fonctions utilisées ici
  (retriever `rrf`, `text_similarity_reranker`, services `openai` et
  `hugging_face` de l'inférence) exigent un abonnement payant. La page
  tarifs d'Elastic place l'inférence via services tiers et le rerank en
  Enterprise ; des sources secondaires citent Platinum pour l'API
  d'inférence. Le GPU (EIS) exige Enterprise. À confirmer sur la grille en
  vigueur.

## 19. Facettes : comptes `terms` approximatifs dans OpenSearch

- **Constat** (lot 7, 2026-11-30) : sur le corpus franceinfo identique, les
  comptes d'auteurs de l'ES et de Solr sont égaux ; ceux d'OpenSearch sont
  plus bas en fin de liste (ex. 30 au lieu de 34) et un auteur sort du top
  50. `doc_count_error_upper_bound` vaut 13.
- **Cause** : non élucidée. L'index n'a qu'un shard (le partage entre shards
  n'explique donc rien) ; ni `execution_hint` (`map`, `global_ordinals`), ni
  `collect_mode`, ni la recherche concurrente par segments
  (`search.concurrent_segment_search.mode` passé à `none`, puis rétabli)
  ne changent le résultat. Seul `shard_size` agit : 85 (défaut, 1,5 × size
  + 10) → erreur 13 ; 200 → erreur 3 ; 1000 → erreur 0, comptes exacts.
  L'index contient 173 227 documents Lucene pour 74 356 articles (chunks
  imbriqués du champ `semantic`), piste possible non vérifiée.
- **Solution** : `shard_size: 1000` dans les agrégations de présélection
  (`agg_facets`, `themes/search_proxy/backends/base.py`, commun à l'ES et
  à OpenSearch ; sans effet sur l'ES). Auteurs et années sont alors
  identiques dans les trois moteurs.
- **Pour l'article** : une agrégation `terms` n'est exacte que si sa marge
  d'erreur est nulle ; la demander (`show_term_doc_count_error`) avant de
  comparer des comptes.

## 20. Sémantique : fenêtre réelle de la jambe sémantique dans l'ES

- **Constat** (lot 7, 2026-11-30) : avec une fenêtre de rerank de 60, le
  top 10 ES `semantic_rerank` était identique à celui d'une fenêtre de 10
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
  sémantiques à l'étape suivante ») s'écrit `k` dans `knn` (ES),
  `k` dans `neural` (OpenSearch), `topK` dans `knn_text_to_vector` (Solr) ;
  la requête `semantic`, plus simple, le masque.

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

- **Implémentation** : clauses de filtre communes à l'ES et à OpenSearch
  (`BaseSemanticSearch._filter_clauses_by_facet`, clé `section` ajoutée) ;
  `filter_queries` et `_chunk_params` de
  `themes/search_proxy/backends/solr.py`. Champ rubrique
  `url_path_dir1` ajouté au schéma Solr : vide tant que le core n'est pas
  réingéré (lot 6).
- **Défaut ES rencontré** : un `text_similarity_reranker` posé sur un
  `rrf` sans aucun candidat (filtre qui n'admet aucun document) répond 400
  « [rank] requires [size] greater than [0] » au lieu d'une liste vide
  (vérifié aussi avec l'ancienne requête `semantic`). Contournement :
  `_rerank_search` rend une réponse vide.

## 22. Pagination : paginer un classement kNN, hybride ou reranké

> Candidat à un article (« Paginer des résultats rerankés »). Recherche
> documentaire du 2026-11-30 ; sources en fin de section.

### Le problème

Une recherche lexicale se pagine par `from` / `size` (ES, OpenSearch) ou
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
| Rerank / rescore | `rescore.window_size` à garder **constant** d'une page à l'autre (doc) ; LTR : `window_size ≥ from + size` | processeur `rerank` = processeur de réponse : il reclasse les hits de la réponse ; avec `from`, chaque page serait reclassée à part (déduction, **non vérifiée**) | ReRank : `reRankDocs` est un **minimum**, porté automatiquement à `start + rows` : pas de page vide, mais la fenêtre change d'une page à l'autre |
| Hybride | retriever `rrf` : `from + size > rank_window_size` → 0 résultat | `pagination_depth` (2.19) : à garder **identique** entre pages ; l'augmenter pour aller plus loin | `/hybrid` : non vérifié |
| kNN | résultats bornés par `k` / `num_candidates` (forum ; pas d'énoncé officiel trouvé) | `k` | `topK` |
| Pagination profonde | `search_after` + PIT : stable pour le lexical, ne lève pas la borne `k` | idem | `cursorMark` |

Deux familles s'opposent : **fenêtre fixe** (ES, OpenSearch : cohérent,
mais rien au-delà de la fenêtre) et **fenêtre élargie à la demande** (Solr
ReRank : jamais vide, mais le classement peut bouger entre pages). Vespa
reclasse globalement un nombre fixe de documents (`rerank-count`, 100 par
défaut) ; pas d'énoncé trouvé sur la cohérence au-delà.

### Solution retenue dans `/compare` (2026-11-30)

**Récupérer une fois, paginer dans l'application** — la solution suggérée
sur le forum Elastic pour le rescore, et cohérente avec la règle « fenêtre
constante » d'ES et d'OpenSearch :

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
- Elasticsearch, [Reciprocal rank fusion](https://www.elastic.co/guide/en/elasticsearch/reference/8.15/rrf.html)
  (`from + size > rank_window_size` → 0 résultat) ;
  [text_similarity_reranker](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/retrievers/text-similarity-reranker-retriever)
  (pas d'énoncé explicite sur la pagination).
- Elasticsearch, kNN : forum
  [size et from dans une recherche knn](https://discuss.elastic.co/t/the-use-of-size-and-from-parameter-in-a-knn-search/343962),
  [plus de 10 résultats en ANN](https://discuss.elastic.co/t/not-able-to-get-more-than-10-results-in-ann-search-using-es-8-5-0-docker-image/318429) ;
  Search Labs, [How to choose the best k and num_candidates](https://www.elastic.co/search-labs/blog/elasticsearch-knn-and-num-candidates-strategies).
- OpenSearch, [Hybrid search pagination](https://docs.opensearch.org/3.3/vector-search/ai-search/hybrid-search/pagination/) ;
  blog [Navigating pagination in hybrid queries with pagination_depth](https://opensearch.org/blog/navigating-pagination-in-hybrid-queries-with-the-pagination_depth-parameter/) ;
  forum [Hybrid search: pagination best practices](https://forum.opensearch.org/t/hybrid-search-pagination-best-practices/23545),
  [k et pagination_depth](https://forum.opensearch.org/t/optimal-k-and-pagination-depth-for-a-hybrid-search-that-blends-a-lexical-match-query-with-knn/25428) ;
  [Rerank processor](https://docs.opensearch.org/3.2/search-plugins/search-pipelines/rerank-processor/) ;
  [Paginate results](https://opensearch.org/docs/2.4/opensearch/search/paginate) (PIT).
- Solr, [Query Re-Ranking](https://solr.apache.org/guide/6_6/query-re-ranking.html)
  (`reRankDocs` minimum porté à `start + rows` ; même texte en
  [7.4](https://solr.apache.org/guide/7_4/query-re-ranking.html)).
- Vespa, [Phased ranking](https://docs.vespa.ai/en/ranking/phased-ranking.html)
  (`rerank-count`) ; [Query API](https://docs.vespa.ai/en/reference/api/query.html)
  (`offset`, `hits`).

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
  segments Lucene** (§7). Dans les moteurs à HNSW Lucene (ES, Solr), la
  file de candidats de chaque segment est une part de `k` proportionnelle à
  sa taille (Lucene ≥ 10.3) : le nombre et la taille des segments, donc le
  rythme d'ingestion, les commits et les fusions automatiques, changent le
  résultat sans que les données changent ; fusionner en un segment
  *réduit* l'exploration (rappel 0,90 → 0,76 mesuré dans Solr). Avec faiss
  (OpenSearch), chaque segment garde un `ef_search` fixe (100), quelle que
  soit sa taille : effet attendu plus faible, non mesuré. Traitement :
  élargir la file indépendamment du nombre de résultats (Solr
  `topK = 3 × k`, aligné sur la file effective de l'ES), relever l'état des
  segments avec chaque série de mesures ; une recherche exacte est le seul
  résultat indépendant des segments. Reste à mesurer : rappel de l'ES et
  d'OpenSearch face à leur recherche exhaustive.
- **Ce que l'on paie en contournements** : Solr exige du code applicatif
  pour le découpage et le rerank ; OpenSearch demande des connecteurs et du
  Painless ; l'ES demande une licence.
