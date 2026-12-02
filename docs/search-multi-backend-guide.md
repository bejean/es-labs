# Guide d'utilisation de la page `/compare`

## À quoi sert cette page

`/compare` compare le **fonctionnement** d'Elasticsearch, d'OpenSearch et de
Solr. Les trois moteurs reçoivent la même requête, sur le même corpus, avec
un même ensemble de choix communs : type de recherche, rerank, pagination,
présélection, génération RAG. Les colonnes affichées côte à côte montrent
alors ce qui change d'un moteur à l'autre (classement, latence, briques que
l'application doit compléter), toutes choses égales par ailleurs.

Les conditions communes sont fixées en amont :

- **même corpus** dans les quatre index (`search-proxy check` le vérifie) ;
- **mêmes modèles**, servis par TEI : `bge-m3` pour les embeddings,
  `bge-reranker-v2-m3` pour le rerank ; aucun moteur n'exécute de modèle
  ([spec §2.1](specs-search-multi-backend.md#21-où-tourne-linférence--jamais-dans-les-moteurs)) ;
- **mêmes réglages** : requête lexicale, fenêtres de fusion et de rerank,
  texte soumis au reranker, présélection, passages sémantiques.

Ce qui reste différent est le comportement propre de chaque moteur : les
écarts constatés, leurs causes et leurs contournements sont dans
[`etude-comparative-ecarts-moteurs.md`](etude-comparative-ecarts-moteurs.md).

## Accès

- URL : `http://<hôte>:5001/` (service `search_ui`) ; l'ancienne adresse
  `/compare` y redirige. La page Elasticsearch seule (5 modes, facettes) est
  à `/elasticsearch`, liée depuis l'en-tête.
- Prérequis : la stack de recherche avec OpenSearch et Solr
  (`make up-dev-proxy`), et les services de modèles (TEI, llama.cpp).
- Index proposés : `crawl-semantic-m3-{langue}-<corpus>` (blog Elastic FR,
  franceinfo, RFI English). Un moteur injoignable ou sans l'index est signalé
  dans la liste et dans sa colonne.

## Lancer une recherche

| Champ | Rôle | Défaut |
|---|---|---|
| Requête | texte libre | vide |
| Langue | `fr` ou `en` ; filtre la liste des index | `fr` |
| Index | corpus interrogé, commun à toutes les colonnes ; « (absent : …) » signale les moteurs qui ne l'ont pas | blog Elastic s'il existe dans la langue, sinon le premier par ordre alphabétique |
| Par page | résultats affichés par page | 10 (choix : 5, 10, 20, 30, 50) |
| Profondeur | documents classés récupérés par colonne (voir « Pagination ») | « 1 page » (choix : 20, 30, 50, 100) |

## Deux façons de comparer

- **Les approches d'un moteur** (vue par défaut) : un seul moteur, une colonne
  par type de recherche coché (bm25, semantic, hybrid, tous cochés par
  défaut). Montre ce que chaque approche apporte dans un même moteur.
- **Les moteurs sur une approche** : un seul type de recherche (hybrid par
  défaut), une colonne par moteur coché (Elasticsearch, OpenSearch et Solr
  cochés par défaut ; « Solr (chunks applicatifs) » en option). Montre ce qui
  change d'un moteur à l'autre.

Moteurs proposés : **Elasticsearch**, **OpenSearch**, **Solr** (un vecteur par
article, natif) et **Solr (chunks applicatifs)** (`solr-chunks` : l'article est
découpé et vectorisé par l'application, faute de découpage natif dans Solr).

## Types de recherche

| Type | Principe | Particularités par moteur |
|---|---|---|
| `bm25` | recherche lexicale sur `title` (×3), `meta_description` (×2), `headings` (×2), `body` (meilleur champ) | même requête partout ; Solr la reproduit par un `edismax` par champ |
| `semantic` | recherche vectorielle kNN sur les embeddings `bge-m3` | Elasticsearch et OpenSearch : chunks du corps (découpage natif) ; `solr` : un vecteur par article ; `solr-chunks` : meilleur chunk |
| `hybrid` | fusion RRF de `bm25` et `semantic` | `rank_constant` 60 ; fenêtre de fusion de 50 documents par jambe (davantage si la fenêtre de rerank l'exige), non réglable dans la page |

Détails et écarts : découpage (écarts §5), quantification (§6), HNSW et
segments (§7), fenêtre RRF (§8), jambe sémantique d'Elasticsearch (§20).

## Rerank

Case **« Rerank des résultats »** (décochée par défaut) : un second étage,
le cross-encoder `bge-reranker-v2-m3`, reclasse les premiers documents de la
1re étape, dans toutes les colonnes.

| Option | Rôle | Défaut et bornes |
|---|---|---|
| Documents avant rerank | taille de la fenêtre soumise au reranker | vide = min(100, max(20, 3 × profondeur)), affiché dans le champ ; de la profondeur à 100 |
| Texte reranké | texte lu par le cross-encoder | « FirstP » |

Les trois textes rerankés ([spec §4.8](specs-search-multi-backend.md#48-choix-du-texte-reranké-à-la-requête-fait-le-2026-12-01)) :

- **titre + description** : titre et meta description, court et rapide ;
- **FirstP** : titre + 500 premiers mots du corps ;
- **MaxP** : meilleur passage du corps (natif dans Elasticsearch ; complété
  par l'application dans OpenSearch et Solr).

Le texte reranké change fortement le classement ; lequel est le meilleur
n'est pas encore mesuré (lot 5). FirstP est le défaut parce que c'est le
seul texte identique dans les trois moteurs : un écart de classement vient
alors du moteur, pas du texte reranké
([spec §4.8](specs-search-multi-backend.md#48-choix-du-texte-reranké-à-la-requête-fait-le-2026-12-01)). Dans Solr, le rerank est toujours fait par
l'application (pas de cross-encoder natif, écarts §10).

## Pagination

Chaque colonne récupère **une seule fois** « Profondeur » documents classés,
puis la page les découpe en tranches de « Par page ». Le classement est donc
figé : ni doublon ni trou entre les pages, et un seul rerank par colonne.

- « 1 page » : la profondeur vaut « Par page ».
- Le pagineur est commun aux colonnes ; la dernière page indique « fin de la
  liste classée ». Pour aller plus loin, augmenter la profondeur (100 au
  plus) et relancer.
- Avec rerank, la fenêtre de rerank est au moins égale à la profondeur.

Pourquoi ce choix plutôt que la pagination native de chaque moteur :
[écarts §22](etude-comparative-ecarts-moteurs.md#22-pagination--paginer-un-classement-knn-hybride-ou-reranké).

## Présélection

Panneau repliable **« Présélection : auteur, rubrique, année »**, appliqué à
toutes les colonnes, **avant** la recherche vectorielle (pré-filtrage, écarts §21).

- Auteurs et rubriques : les 50 premières valeurs de l'index ; années : histogramme.
- OU entre les valeurs d'une même liste, ET entre les listes.
- **⚠** sur une valeur dont le compte diffère d'un moteur à l'autre (le survol
  donne le détail).

## Lire les résultats

- **En-tête de colonne** : moteur et mode (par exemple `hybrid_rerank`),
  latence, nombre de hits, rappel du rerank (« rerank MaxP sur 30 docs »),
  présélection active, et **recouvrement** avec la 1re colonne sur la liste
  classée entière.
- **Badge `fallback`** : une étape a été faite par l'application et non par le
  moteur (rerank Solr, chunks de `solr-chunks`, MaxP d'OpenSearch) ; le survol
  explique laquelle.
- **Sous chaque résultat** : score, auteur, et **rang du même document dans les
  autres colonnes** (« ailleurs · os : 3 · solr : — », « — » = absent).
- **Survol d'un résultat** : le même document est surligné dans les autres colonnes.
- **Extrait** : passage du corps surligné quand le moteur le fournit
  (Elasticsearch), sinon la meta description.

## Passages sémantiques

Case **« Passages sémantiques »** (ligne « Affichage », décochée par défaut).
Sous chaque résultat des colonnes **semantic** et **hybrid** (avec ou sans
rerank), un bloc vert montre le passage qui a motivé le match :

1. le **meilleur chunk** du document, désigné par le moteur lui-même
   (Elasticsearch : surligneur `semantic` ; OpenSearch : chunk renvoyé par la
   requête sur les chunks ; Solr : meilleur chunk enfant) ;
2. dans ce chunk, la **phrase la plus proche de la requête**, surlignée entre
   ses voisines (similarité des embeddings `bge-m3`, calculée par
   l'application) ; « passage complet » déplie le chunk entier.

- **Solr natif** (un vecteur par article) : aucun passage n'a servi au
  classement ; le bloc, en pointillés, montre le meilleur chunk de `solr-chunks`
  avec la mention « indicatif ».
- **bm25** : pas de bloc, le match est lexical (l'extrait le montre).
- **hybrid** : un document venu de la seule recherche lexicale reçoit le chunk
  sémantiquement le plus proche, qui ne l'a pas forcément fait entrer dans la liste.
- **Coût** : affiché à part dans l'en-tête (« passages … ms »), hors latence de
  recherche ; environ 0,2 à 0,5 s pour 10 documents, 2,5 à 3,5 s pour une
  profondeur de 100.

Détails : [spec §4.9](specs-search-multi-backend.md#49-passages-sémantiques-qui-ont-motivé-le-match-fait-le-2026-12-01),
[écarts §23](etude-comparative-ecarts-moteurs.md#23-passage-qui-a-motivé-le-match).

## Debug

Case **« debug de chaque recherche »** (décochée par défaut) : un bloc
repliable en tête de chaque colonne montre, étape par étape, la requête
native envoyée au moteur, la latence et le nombre de documents de chaque
étape (1re étape, rerank, étape applicative chronométrée le cas échéant).

## Génération RAG

Bouton **« 🤖 RAG »** dans chaque colonne : un LLM répond à la requête à
partir des **premiers résultats de cette colonne**, sans relancer la
recherche. La réponse s'affiche en tête de colonne, avec ses citations ;
plusieurs colonnes se comparent ainsi côte à côte.

Options du panneau **« RAG options »** :

| Option | Rôle | Défaut |
|---|---|---|
| Consigne | comment répondre (préréglages : Synthèse, Points clés, Réponse directe) | « Réponds de façon directe et concise. » (requise) |
| System prompt | prompt système, `{lang_name}` = langue de la requête | prompt par défaut du projet (requis ; bouton ↺ pour le rétablir) |
| Passages utilisés | nombre de premiers résultats envoyés au LLM | 5 (de 1 à 50) |
| Serveur LLM | llama.cpp local ou serveur distant | serveur par défaut de la configuration |
| Modèle LLM | modèle utilisé | « Défaut (env) » |

Chaque passage envoyé contient le titre, l'URL et le **texte complet** de
l'article relu dans le moteur, **tronqué à 2 000 caractères**
(`BODY_TRUNCATE_CHARS`, réglable dans le compose).

## Récapitulatif des options

| Option | Défaut | Réglable |
|---|---|---|
| Langue | `fr` | `fr`, `en` |
| Par page | 10 | 5, 10, 20, 30, 50 |
| Profondeur | 1 page | 20, 30, 50, 100 |
| Vue | approches d'un moteur | ou moteurs sur une approche |
| Colonnes | bm25, semantic, hybrid / Elasticsearch, OpenSearch, Solr | cases à cocher |
| Rerank | non | case |
| Documents avant rerank | min(100, max(20, 3 × profondeur)) | de la profondeur à 100 |
| Texte reranké | FirstP | titre + description, MaxP |
| Fenêtre de fusion RRF | 50 par jambe | non (code) |
| Présélection | aucune | auteur, rubrique, année |
| Passages sémantiques | non | case (colonnes semantic et hybrid) |
| Debug | non | case |
| Passages RAG | 5 | 1 à 50 |
| Texte par passage RAG | 2 000 caractères | variable `BODY_TRUNCATE_CHARS` |

## Pour aller plus loin

- API utilisée par la page (`/api/proxy/*`) et implémentation :
  [spec §4.3, §4.5, §4.8](specs-search-multi-backend.md).
- Écarts entre moteurs : [`etude-comparative-ecarts-moteurs.md`](etude-comparative-ecarts-moteurs.md).
- Schémas des flux par moteur : [`search-multi-backend-schemas.md`](search-multi-backend-schemas.md).
- Même comparaison en ligne de commande : `python -m themes.search_proxy compare`
  ([spec §4.1](specs-search-multi-backend.md)).
