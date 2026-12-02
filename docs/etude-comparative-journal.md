# Journal de l'étude comparative Elasticsearch / OpenSearch / Solr

> Journal de bord des lots `search_proxy` et de l'infrastructure qui les
> sert. Il sert de matière première à l'étude comparative et aux articles de
> blog. Règle de tenue consignée dans `CLAUDE.md`.

## Ce qui va où (aucun doublon)

| Sujet | Où il est décrit | Dans ce journal |
|---|---|---|
| Écart de comportement entre moteurs, y compris son contournement et son implémentation | [`etude-comparative-ecarts-moteurs.md`](etude-comparative-ecarts-moteurs.md), qui fait autorité | une ligne datée : titre + lien §n |
| Problème qui ne tient pas aux moteurs (infra, outillage, environnement) et sa résolution | **ici uniquement** | entrée complète |
| Architecture, lots, résultats chiffrés | [`specs-search-multi-backend.md`](specs-search-multi-backend.md) | rien |

Un sujet traité ailleurs n'est jamais résumé ici : le lien suffit. Si une
entrée d'infra révèle un écart entre moteurs, l'écart part dans le document
des écarts et l'entrée y renvoie.

## Points d'attention pour les articles

Sujets à traiter dans les articles, repérés au fil des lots. Une ligne par
sujet ; l'analyse est dans le document indiqué.

| Point d'attention | Où |
|---|---|
| La recherche sémantique des moteurs Lucene (Elasticsearch, Solr) dépend du cycle de vie des segments (file kNN par segment, fusions), à la différence de faiss (OpenSearch, `ef_search` fixe par segment) ; comment c'est traité | [écarts §7](etude-comparative-ecarts-moteurs.md#7-sémantique--hnsw-approximatif-et-segmentation-de-lindex-lucene), [synthèse](etude-comparative-ecarts-moteurs.md#pistes-pour-la-synthèse) |
| Nœuds ML d'Elasticsearch limités au CPU en auto-hébergé : inférence sortie du cluster (TEI) | [écarts §12](etude-comparative-ecarts-moteurs.md#12-rerank--latence-delasticsearch) |
| Solr sans découpage en chunks ni cross-encoder : code applicatif (`solr-chunks`, rerank) | [écarts §5](etude-comparative-ecarts-moteurs.md#5-sémantique--découpage-en-chunks), [§10](etude-comparative-ecarts-moteurs.md#10-rerank--pas-de-cross-encoder-dans-solr) |
| La même intention « N candidats sémantiques pour l'étape suivante » s'écrit différemment dans chaque moteur, et la requête `semantic` d'Elasticsearch la masque | [écarts §20](etude-comparative-ecarts-moteurs.md#20-sémantique--fenêtre-réelle-de-la-jambe-sémantique-dans-elasticsearch) |
| **Brouillon d'article** : paginer des résultats rerankés, hybrides ou kNN — fenêtre fixe (Elasticsearch, OpenSearch) contre fenêtre élargie (Solr ReRank), solution « récupérer une fois, paginer dans l'application », sources | [écarts §22](etude-comparative-ecarts-moteurs.md#22-pagination--paginer-un-classement-knn-hybride-ou-reranké) |
| Filtrer avant le kNN, pas après : un piège par moteur | [écarts §21](etude-comparative-ecarts-moteurs.md#21-filtres--pré-filtrage-de-la-recherche-vectorielle) |
| Licence Elasticsearch pour le sémantique, le rerank et l'inférence externe | [écarts §18](etude-comparative-ecarts-moteurs.md#18-licence-elasticsearch) |

## Chronologie

Plus récent en haut. Type : **écart** (renvoi) ou **infra** (entrée
complète ci-dessous).

| Date | Lot | Sujet | Type | Où |
|---|---|---|---|---|
| 2026-12-01 | — | Passage qui a motivé le match : surligneur `semantic` (Elasticsearch), `nested` + `inner_hits` avec filtre dans le `neural` (OpenSearch), aucun en Solr natif | écart | [écarts §23](etude-comparative-ecarts-moteurs.md#23-passage-qui-a-motivé-le-match) |
| 2026-12-01 | — | Connecteur de rerank OpenSearch : double échappement de `"`, `\` et de la requête (ml-commons échappe déjà avant le script) corrigé ; modèle déployé mis à jour | écart | [écarts §11](etude-comparative-ecarts-moteurs.md#firstp-et-maxp-2026-12-01), [§15](etude-comparative-ecarts-moteurs.md#15-configuration--connecteurs-opensearch) |
| 2026-12-01 | — | Texte reranké au choix (titre + meta, FirstP, MaxP) : MaxP natif dans Elasticsearch seul (`chunk_rescorer`), fallback ailleurs ; scores Elasticsearch décalés de 1 ; guillemets droits altérés par le connecteur de rerank OpenSearch | écart | [écarts §11](etude-comparative-ecarts-moteurs.md#firstp-et-maxp-2026-12-01) |
| 2026-12-01 | — | Crawler : correctif #579 revu après relecture (seuls les noms de 251 à 255 octets changent, suffixe d'empreinte d'URL ; plus de renommage ni d'écrasement) | infra | [crawler](#2026-11-30--crawler--pages-perdues-sur-nom-de-fichier-trop-long) |
| 2026-11-30 | — | Crawler : correctif des noms de fichiers trop longs proposé en amont (elastic/crawler#579) ; image du lab `eslabs/crawler:1.1-fix579` construite depuis le fork | infra | [crawler](#2026-11-30--crawler--pages-perdues-sur-nom-de-fichier-trop-long) |
| 2026-11-30 | — | Littérature citée pour chaque écart (§1 à §22) et chaque entrée infra ; corrections listées ci-dessous | écart | [écarts](etude-comparative-ecarts-moteurs.md) |
| 2026-11-30 | — | Facettes OpenSearch : cause établie (recherche concurrente, `shard_size` appliqué par slice, défaut depuis 3.0) | écart | [écarts §19](etude-comparative-ecarts-moteurs.md#19-facettes--comptes-terms-approximatifs-dans-opensearch) |
| 2026-11-30 | — | Licence Elasticsearch : `rrf`, `text_similarity_reranker` et inférence tierce exigent Enterprise (grille officielle), pas Platinum | écart | [écarts §18](etude-comparative-ecarts-moteurs.md#18-licence-elasticsearch) |
| 2026-11-30 | — | Solr 10.1 a un paramètre de fenêtre RRF (`shards.rows`, SOLR-18290), non essayé | écart | [écarts §8](etude-comparative-ecarts-moteurs.md#8-hybride--fenêtre-de-fusion-rrf) |
| 2026-11-30 | — | Erreur 400 du reranker Elasticsearch sans candidat corrigée en 9.4.5 (elastic/elasticsearch#155099) | écart | [écarts §21](etude-comparative-ecarts-moteurs.md#21-filtres--pré-filtrage-de-la-recherche-vectorielle) |
| 2026-11-30 | — | HNSW : fusion des graphes guidée depuis Lucene 10.2 (GITHUB#14331) ; `efSearchScaleFactor` dans Solr 10 ; aucune source sur la baisse de rappel après fusion | écart | [écarts §7](etude-comparative-ecarts-moteurs.md#7-sémantique--hnsw-approximatif-et-segmentation-de-lindex-lucene) |
| 2026-11-30 | — | Découpage : vecteurs multivalués dans Solr 10.1 (SOLR-18074), découpage par phrase partiel dans OpenSearch (`delimiter`) | écart | [écarts §5](etude-comparative-ecarts-moteurs.md#5-sémantique--découpage-en-chunks) |
| 2026-11-30 | — | Corrections factuelles : limite TEI de 32 entrées (64 = réglage local), `TEI_MAX_BATCH_TOKENS` déjà corrigé, échappement `\"` en Painless, cause du model store Solr en mémoire, EIS accessible en licence d'essai | écart | [écarts §13](etude-comparative-ecarts-moteurs.md#13-ingestion--coût-des-appels-dinférence), [§15](etude-comparative-ecarts-moteurs.md#15-configuration--connecteurs-opensearch), [§16](etude-comparative-ecarts-moteurs.md#16-configuration--solr-et-le-module-language-models), [§12](etude-comparative-ecarts-moteurs.md#12-rerank--latence-delasticsearch) |
| 2026-11-30 | — | Tests Python : cause corrigée (client absent, pas de masquage par le dossier du projet, PEP 420) ; date de la 1.1.0 d'Open Crawler corrigée | infra | [tests](#2026-11-30--tests-python-impossibles-sur-le-poste), [crawler](#2026-11-30--crawler--pages-perdues-sur-nom-de-fichier-trop-long) |
| 2026-11-30 | 6 | Taille des index pour un même corpus : Elasticsearch 660 Mo, OpenSearch 1,6 Go, Solr 2,7 Go (franceinfo) | écart | [écarts §6](etude-comparative-ecarts-moteurs.md#6-sémantique--quantification-des-vecteurs) |
| 2026-11-30 | 6 | Post-traitement du crawl : dernier lot partiel écrasant le dernier lot complet (10 documents perdus par corpus) ; articles RFI sans rubrique dans l'URL | infra | [ci-dessous](#2026-11-30--post-traitement--documents-perdus-et-rubriques-rfi-erronées) |
| 2026-11-30 | 6 | Crawler : pages perdues quand le nom de fichier dépasse 255 octets (bug de troncature d'Open Crawler 1.0.0) ; correctif prévu pour les prochains crawls | infra | [ci-dessous](#2026-11-30--crawler--pages-perdues-sur-nom-de-fichier-trop-long) |
| 2026-11-30 | — | Score RRF faux dans Solr : bug amont identifié (SOLR-18676, correctif non publié) | écart | [écarts §9](etude-comparative-ecarts-moteurs.md#9-hybride--score-rrf-faux-dans-solr) |
| 2026-11-30 | 7 | Pagination d'un classement kNN, hybride ou reranké : mécanismes natifs divergents ; liste figée paginée dans l'UI | écart | [écarts §22](etude-comparative-ecarts-moteurs.md#22-pagination--paginer-un-classement-knn-hybride-ou-reranké) |
| 2026-11-30 | 7 | Elasticsearch : la requête `semantic` limite le kNN au `size` de la requête (rerank et RRF privés de candidats) ; passage à `knn` | écart | [écarts §20](etude-comparative-ecarts-moteurs.md#20-sémantique--fenêtre-réelle-de-la-jambe-sémantique-dans-elasticsearch) |
| 2026-11-30 | 7 | Pré-filtrage de la recherche vectorielle : syntaxe et pièges par moteur ; défaut Elasticsearch du reranker sans candidat | écart | [écarts §21](etude-comparative-ecarts-moteurs.md#21-filtres--pré-filtrage-de-la-recherche-vectorielle) |
| 2026-11-30 | 7 | Comptes `terms` d'OpenSearch approximatifs sur un seul shard | écart | [écarts §19](etude-comparative-ecarts-moteurs.md#19-facettes--comptes-terms-approximatifs-dans-opensearch) |
| 2026-11-30 | — | Réglages GPU de la stack IA choisis selon la carte de l'hôte (profils GPU) | infra | [ci-dessous](#2026-11-30--réglages-gpu-choisis-selon-la-carte-de-lhôte) |
| 2026-11-30 | — | Stack IA réduite à llama.cpp (retrait d'ollama et de vLLM, `ollama/` → `llamacpp/`) | infra | [ci-dessous](#2026-11-30--stack-ia-réduite-à-llamacpp) |
| 2026-11-30 | — | Tests Python impossibles sur le poste (pas de venv, paquet `elasticsearch` masqué) | infra | [ci-dessous](#2026-11-30--tests-python-impossibles-sur-le-poste) |
| 2026-11-29 | 4 | `tei-rerank` limité à 32 textes par appel (fenêtres de rerank > 32 en 422) | écart | [écarts §12](etude-comparative-ecarts-moteurs.md#12-rerank--latence-delasticsearch) |
| 2026-11-29 | 4 | Rerank Elasticsearch ≈ 100× plus lent : nœuds ML sur CPU seulement, passage par TEI externe | écart | [écarts §12](etude-comparative-ecarts-moteurs.md#12-rerank--latence-delasticsearch) |
| 2026-11-29 | 4 | Licence Elasticsearch d'essai, échéance 2026-12-27 ; GPU réservé au service managé | écart | [écarts §18](etude-comparative-ecarts-moteurs.md#18-licence-elasticsearch) |
| 2026-11-29 | — | Image TEI GPU incompatible avec la carte de laumou | infra | [ci-dessous](#2026-11-29--image-tei-gpu-incompatible-avec-laumou) |
| 2026-11-29 | — | Mode tout-GPU llama.cpp + TEI sur une carte de 16 Go | infra | [ci-dessous](#2026-11-29--mode-tout-gpu-llamacpp--tei-sur-16-go) |
| 2026-11-29 | — | Modèle llama.cpp introuvable, téléchargement en faux succès | infra | [ci-dessous](#2026-11-29--modèle-llamacpp-introuvable-téléchargement-en-faux-succès) |
| 2026-11-29 | 4 | `semantic_rerank` : le rerank ne réaligne pas le sémantique | écart | [écarts §10](etude-comparative-ecarts-moteurs.md#10-rerank--pas-de-cross-encoder-dans-solr) |
| 2026-11-29 | 4 | Fallbacks Solr de `search_api` toujours dirigés vers le TEI local | infra | [ci-dessous](#2026-11-29--fallbacks-solr-de-search_api-dirigés-vers-le-tei-local) |
| 2026-11-27 | 3 | Pas de découpage en chunks dans Solr : variante `solr-chunks` | écart | [écarts §5](etude-comparative-ecarts-moteurs.md#5-sémantique--découpage-en-chunks) |
| 2026-11-27 | 3 | Pas de cross-encoder dans Solr : rerank applicatif | écart | [écarts §10](etude-comparative-ecarts-moteurs.md#10-rerank--pas-de-cross-encoder-dans-solr) |
| 2026-11-27 | 3 | HNSW approximatif et cycle de vie des segments Lucene (vs faiss), file kNN Solr alignée | écart | [écarts §7](etude-comparative-ecarts-moteurs.md#7-sémantique--hnsw-approximatif-et-segmentation-de-lindex-lucene) |
| 2026-11-27 | 3 | Model store Solr perdu au redémarrage et autres pièges Solr | écart | [écarts §16](etude-comparative-ecarts-moteurs.md#16-configuration--solr-et-le-module-language-models) |
| 2026-11-27 | 3 | Score RRF faux dans Solr | écart | [écarts §9](etude-comparative-ecarts-moteurs.md#9-hybride--score-rrf-faux-dans-solr) |
| 2026-11-27 | 2 | BM25 : combinaison des champs, documents supprimés, scores ×2,2 | écart | [écarts §1 à §3](etude-comparative-ecarts-moteurs.md#1-bm25--requête-centrée-sur-les-termes-ou-sur-les-champs) |
| 2026-11-27 | 2 | Connecteurs OpenSearch, création d'index `semantic` | écart | [écarts §14, §15](etude-comparative-ecarts-moteurs.md#14-ingestion--création-dindex-opensearch) |
| 2026-11-27 | 1-2 | Coût des appels d'inférence à l'ingestion | écart | [écarts §13](etude-comparative-ecarts-moteurs.md#13-ingestion--coût-des-appels-dinférence) |

## Entrées infra

Modèle :

```markdown
### AAAA-MM-JJ — Titre court
- **Constat** : symptôme, mesure ou message d'erreur.
- **Cause** : vérifiée ou supposée (le dire).
- **Résolution** : ce qui a été fait.
- **Implémentation** : fichiers, cibles make, réglages.
```

### 2026-11-30 — Post-traitement : documents perdus et rubriques RFI erronées
- **Constat** : au post-traitement du lot 6, le nombre de documents relus
  dans `data/output-clean/` était inférieur de 10 au nombre « Accepted »
  annoncé, pour chacun des deux corpus. Par ailleurs, 241 documents RFI
  avaient pour rubrique (`url_path_dir1`) le titre de l'article.
- **Cause** (vérifiée) :
  - le dernier lot partiel était écrit sous le numéro du dernier lot
    complet (`output_count` non incrémenté) et l'écrasait. Bug ancien :
    tous les corpus post-traités jusqu'ici ont perdu un lot complet ;
  - RFI publie quelques articles directement sous `/en/<titre>`, sans
    rubrique ; après retrait du préfixe de langue, le titre devenait la
    rubrique.
- **Résolution** : dernier lot écrit sous `output_count + 1` ; une URL
  `/en/<titre>` n'a plus de rubrique (240 documents RFI sans
  `url_path_dir1`). Les deux corpus du lot 6 ont été post-traités de
  nouveau : 84 908 documents franceinfo et 96 945 RFI, tous relus, ids
  uniques. Les anciens corpus (`elastic-blog`, `franceinfo` de 2025) ne
  sont pas repris.
- **Implémentation** : `shared/post_process/crawler_post_process.py`
  (`main`, `strip_lang_prefix`).
- **Sources** (recherche du 2026-11-30) : sans objet pour le lot écrasé
  (bug du code du projet). Aucune littérature trouvée sur les URL RFI
  `/en/<titre>` sans rubrique ; le site refuse les accès automatisés (403),
  le constat repose sur les données du crawl.

### 2026-11-30 — Crawler : pages perdues sur nom de fichier trop long
- **Constat** : pendant le crawl franceinfo du lot 6, 161 pages sur
  96 399 à écrire (0,17 %) n'ont pas été écrites : « Unexpected exception
  while sending crawl results to the output sink: File name too long ».
  Aucune perte côté RFI (URL plus courtes). Le crawl continue malgré
  l'erreur.
- **Cause** (vérifiée dans l'image `docker.elastic.co/integrations/crawler:1.0.0`,
  `/home/app/lib/crawler/output_sink/file.rb`, `generate_filename_from_url`) :
  le nom est dérivé de l'URL et tronqué au-delà de 255 caractères, mais
  **avant** l'ajout de `.json`. Un nom de base de 251 à 255 caractères
  n'est pas tronqué et dépasse la limite ext4 de 255 octets une fois
  l'extension ajoutée (exemple : 259). Les noms plus longs sont tronqués
  correctement.
- **Résolution** : perte acceptée pour le corpus du lot 6 (décision du
  2026-11-30) ; l'identité entre moteurs n'est pas touchée, le corpus de
  référence étant l'ensemble des fichiers écrits. Les noms de fichiers perdus
  sont extraits des logs dans `data/output/franceinfo-fr-2026-11.lost-files.txt`.
- **Correctif pour les prochains crawls** (2026-11-30) :
  - Correction du code du crawler dans le fork `bejean/crawler`, branche
    `fix/579-file-sink-filename-length` (partie de `main`). Seuls les noms de
    base de 251 à 255 octets, qui ne pouvaient pas être écrits, changent :
    128 premiers caractères + 112 derniers + `__` + 8 caractères de
    l'empreinte de l'URL (`URL#normalized_hash`), soit 250 octets. Les noms
    jusqu'à 250 octets et le format historique au-delà de 255 (128 + 121 =
    249 octets) sont inchangés. Une première version (tronquer tout nom
    au-delà de 250 octets à 128 + 122) a été écartée après relecture le
    2026-12-01 : elle renommait tous les fichiers déjà tronqués (doublons si
    l'on recrawle dans le même dossier) et pouvait faire écraser un document
    par un autre (un nom tronqué devenait identique au nom non tronqué de
    250 octets d'une autre URL). Le suffixe ne peut collisionner avec aucun
    des deux autres formats : la normalisation ne produit jamais `__`, et
    les noms historiques font 249 octets. Specs : noms de 250, 251 et
    255 caractères, format historique, et trois cas passant par `write` dans
    un dossier temporaire (écriture d'un nom de 252 caractères, absence
    d'écrasement dans les deux cas de collision). Sur le code d'origine,
    4 échecs ; sur la première version, 5 ; avec le correctif, 0 ; suite
    complète 701 exemples, 0 échec. Proposée en PR vers
    `elastic/crawler:main`, avec demande de backport vers 1.1 et 1.0 : c'est
    le circuit du dépôt (PR sur `main`, labels `auto-backport` + versions,
    backports ouverts par un bot).
  - Image du lab `eslabs/crawler:1.1-fix579`, construite par
    `make crawler-image` (`crawler/crawl.sh -b`) depuis la branche
    `lab/1.1-fix579` du fork : branche `1.1` amont + le commit du correctif.
    `crawler/crawl.sh` l'utilise par défaut (surcharge : variable
    `CRAWLER_IMAGE`). Revenir à `docker.elastic.co/integrations/crawler` dès
    qu'une 1.1.x contient le correctif. Vérifié le 2026-12-01 avec l'image
    reconstruite sur la version revue : `urltest` sur une page perdue au
    lot 6 (nom de 259 caractères avec l'image 1.0.0) écrit le document sous
    un nom de 255 caractères terminé par `__24afab9d`, JSON complet.
  - Build avec le `Dockerfile` public du dépôt (base `jruby:9.4.16.0-jdk21`,
    Debian), et non `Dockerfile.wolfi` dont est issue l'image publiée : son
    image de construction `docker.elastic.co/wolfi/jdk:openjdk-21-jmods-dev`
    est refusée sans compte Elastic (« pull access denied … may require
    'docker login' »). Même code, même `/home/app` et même point d'entrée
    `bash` ; seules la base système et la surface de CVE diffèrent. Ce
    `Dockerfile` exige BuildKit (`COPY --chmod`, « the --chmod option
    requires BuildKit », [doc Dockerfile](https://docs.docker.com/reference/dockerfile/#copy---chmod)) :
    le client docker de l'environnement de dev n'avait que le builder legacy,
    le plugin `docker-buildx` (v0.39.1, sha256 vérifié) a été installé dans
    `~/.docker/cli-plugins`. Aucune
    documentation du dépôt ne signale que `Dockerfile.wolfi` n'est pas
    constructible hors Elastic (recherche du 2026-11-30, `docs/DEVELOPER_GUIDE.md`
    et `Makefile` : cible `build-docker-wolfi` sans prérequis).
  - L'idée initiale (copie corrigée de `file.rb` montée dans l'image
    officielle) est abandonnée : un correctif amont testé évite un patch à
    revérifier à chaque version.
  - Amont (vérifié le 2026-11-30) : le code fautif vient de la PR
    [elastic/crawler#311](https://github.com/elastic/crawler/pull/311)
    (« File sink generates human-readable filenames », fusionnée le
    2025-06-09 ; « Implemented truncation if filenames are over 256
    characters ») ; il est inchangé dans la version 1.1.0 (release GitHub
    créée le 2026-09-21, publiée le 2026-11-26) et sur `main`
    ([file.rb](https://github.com/elastic/crawler/blob/main/lib/crawler/output_sink/file.rb) :
    `if filename.length > 255`, l'extension n'est réservée que dans la
    branche tronquée). Aucune issue ni discussion sur discuss.elastic.co ne
    le signalait : signalé le 2026-11-30 par
    [elastic/crawler#579](https://github.com/elastic/crawler/issues/579)
    (ouverte, label `bug`, « Backlog », sans réponse ni PR au 2026-11-30).
    Limite ext4 : « file names cannot be longer than 255 bytes »
    ([doc du noyau](https://www.kernel.org/doc/html/latest/filesystems/ext4/directory.html)).
    Le passage à 1.1.0 ne corrige donc pas ce point. Aucune PR ouverte ne
    touchait `file.rb` au 2026-11-30 (ouvertes : #582, #578, #533, #162).
    #537 a ajouté une mention « crawler discontinued » : seuls les
    correctifs de maintenance sont encore intégrés.
  - Dans le même lot : `crawl.sh` lance `docker run -it`, qui échoue sans
    terminal (lancement par Claude ou en tâche de fond) ; passer `-it`
    seulement si `[ -t 0 ]`. Pour le lot 6, contourné par un
    `docker run -d` direct avec les mêmes montages. Le message « the input
    device is not a TTY » n'est pas dans la
    [doc de `docker run`](https://docs.docker.com/reference/cli/docker/container/run/)
    (qui décrit `-i` et `-t`) mais est largement rapporté, avec le même
    remède (retirer `-t` hors terminal) :
    [Baeldung](https://www.baeldung.com/linux/docker-run-interactive-tty-options),
    [forum Let's Encrypt](https://community.letsencrypt.org/t/fixed-crontab-renewal-with-docker-container/211014/1).

### 2026-11-30 — Réglages GPU choisis selon la carte de l'hôte
- **Constat** : l'image TEI GPU, la taille de lot TEI et le mode tout-GPU
  dépendent de la carte (8 Go Turing sur le poste, 16 Go Blackwell sur
  laumou) mais vivaient dans le `.env` de chaque machine, réglé à la main ;
  une erreur de recopie avait déjà cassé laumou (entrée du 2026-11-29).
- **Résolution** : un profil versionné par type de carte, choisi par le
  Makefile d'après `nvidia-smi` (capacité de calcul + VRAM) ; le `.env` de
  la machine garde la priorité pour une surcharge ponctuelle ; pas de
  profil pour la carte → arrêt explicite. Le `.env`, désormais identique
  pour toutes les machines, est de nouveau envoyé par `push-to-remote`
  (exclusion du 2026-11-29 levée).
- **Implémentation** : `llamacpp/gpu-profiles/cc7.5-8g.env`,
  `cc12.0-16g.env` ; `llamacpp/Makefile` (`GPU_DETECTED`, `GPU_PROFILE`,
  `--env-file <profil> --env-file .env`, cibles `gpu-info` et
  `gpu-profile-check`) ; `llamacpp/.env.example`, `llamacpp/README.md`.
- **Sources** (2026-11-30) : TEI publie une image par architecture
  ([Supported models](https://huggingface.co/docs/text-embeddings-inference/supported_models) :
  `turing-*` et `120-*` « Blackwell 12.0 (GeForce RTX 50X0) », toutes deux
  « experimental » ; version courante 1.10, le projet est en 1.9) ;
  correspondance architecture → `runtime_compute_cap` (75, 120) dans
  [Custom container](https://huggingface.co/docs/text-embeddings-inference/custom_container).
  `nvidia-smi --query-gpu=name,compute_cap --format=csv` est l'exemple du
  [CUDA Programming Guide](https://docs.nvidia.com/cuda/cuda-programming-guide/05-appendices/compute-capabilities.html).

### 2026-11-30 — Stack IA réduite à llama.cpp
- **Constat** : la stack IA proposait trois moteurs de génération exclusifs
  (profils `ollama`, `vllm`, `llamacpp`). Seul llama.cpp servait le RAG
  (gemma-3-4b) ; ollama s'appuie sur llama.cpp et ggml (source llama.cpp
  épinglée et patchée, plus un moteur Go natif sur ggml) ; vLLM ne tient
  ni sur la carte de 8 Go du poste ni de façon utile sur les 16 Go de laumou.
- **Résolution** : ollama et vLLM retirés de la stack et du code RAG
  (sélecteur de serveurs : llama.cpp + API distantes) ; dossier `ollama/`
  renommé `llamacpp/` ; cible distante de `push-to-remote` renommée
  `REMOTE_HOST` / `REMOTE_USER` / `REMOTE_DEST` (`~/llamacpp`). Sans
  `LLAMACPP_SERVERS`, le serveur « Défaut (env) » est dérivé de
  `LLM_BASE_URL` comme serveur llama.cpp.
- **Implémentation** : `llamacpp/docker-compose.yml` (profil unique
  `llamacpp`), `llamacpp/Makefile`, `llamacpp/.env.example`,
  `scripts/start-vllm.sh` supprimé ; `themes/semantic_search/rest_api/rag.py`
  (plus de `OLLAMA_SERVERS` / `VLLM_SERVERS`, ni de dimensionnement
  `num_ctx`), templates `_rag_options.html` / `_rag_shared.js.html` ;
  `Makefile`, `docker-compose.yml`, `.env.example` racine. Volumes
  `eslabs-ollama-models`, `eslabs-open-webui-{ollama,vllm}-data`,
  `eslabs-vllm-{models,hf-cache}` laissés en place, à supprimer à la main.
- **Sources** (2026-11-30) : README d'ollama, section « Supported
  backends », et `llama/README.md` (« `LLAMA_CPP_VERSION` pins Ollama's
  llama.cpp source ») dans [ollama/ollama](https://github.com/ollama/ollama) ;
  vLLM réserve par défaut 0,92 de la VRAM (`--gpu-memory-utilization`,
  [engine args](https://docs.vllm.ai/en/latest/configuration/engine_args.html)).
  Aucune mesure publiée trouvée pour vLLM sur 8 ou 16 Go.

### 2026-11-30 — Tests Python impossibles sur le poste
- **Constat** : `python3 -m venv` échoue (`ensurepip` absent, paquet
  `python3.13-venv` non installé) ; lancé depuis la racine du dépôt,
  `import elasticsearch` trouve le dossier `elasticsearch/` du projet
  (paquet d'espace de noms), et non un client Python.
- **Cause** (corrigée le 2026-11-30 d'après PEP 420) : le client
  `elasticsearch` n'est pas installé dans le Python du poste (ni venv, ni
  `pip`). Un dossier sans `__init__.py` ne masque pas un paquet installé :
  [PEP 420](https://peps.python.org/pep-0420/) poursuit le parcours de
  `sys.path` et ne crée le paquet d'espace de noms que si rien d'autre
  n'est trouvé. Le dossier du projet n'est donc retenu que faute de client
  (depuis un autre dossier : `ModuleNotFoundError`). `ensurepip` est
  désactivé par Debian pour le Python système
  ([patch `ensurepip-disabled`](https://sources.debian.org/src/python3.13/3.13.7-1/debian/patches/ensurepip-disabled.diff)) ;
  remède documenté : paquet `python3.X-venv`.
- **Résolution** : tests pytest et appels Python lancés dans le conteneur
  `search_api` (dépôt monté dans `/app`, dépendances installées) ; `pytest`
  y est installé à la main (`pip install pytest`), perdu à la recréation du
  conteneur.
- **Implémentation** : `docker exec eslabs-search-api sh -c 'cd /app &&
  python -m pytest -q themes/search_proxy/tests'`.

### 2026-11-29 — Image TEI GPU incompatible avec laumou
- **Constat** : `tei-embed` et `tei-rerank` ne démarrent pas sur laumou :
  « Runtime compute cap 120 is not compatible with compile time compute
  cap 75 ».
- **Cause** : vérifiée. L'image `turing-1.9` (compute capability 7.5, carte
  8 Go du poste) avait été recopiée sur laumou (RTX 5060 Ti, Blackwell,
  12.0) avec le `.env` par `push-to-remote`.
- **Résolution** : `TEI_IMAGE_GPU=…:120-1.9` dans le `.env` de laumou ; le
  `.env` n'est plus envoyé (chaque machine garde le sien) ; aperçu de ce que
  le push écraserait.
- **Implémentation** : `llamacpp/Makefile` (`push-to-remote --exclude=.env`,
  cible `diff-remote` ; rsync marque un envoi par `<`).
- **Sources** (2026-11-30) : aucune issue GitHub de
  `huggingface/text-embeddings-inference` sur « compute cap 120 » ; même
  message avec d'autres valeurs (« Runtime compute cap 89 is not compatible
  with compile time compute cap 75 ») sur le
  [forum Hugging Face](https://discuss.huggingface.co/t/thenlper-gte-large-model-not-initializing-on-hugging-face-endpoints/134920)
  (2025-01-08, sans réponse). Cause conforme à la doc TEI (une image par
  compute capability, voir l'entrée « Réglages GPU » du 2026-11-30).

### 2026-11-29 — Mode tout-GPU llama.cpp + TEI sur 16 Go
- **Constat** : sur laumou, alterner mode indexation (TEI sur GPU) et mode
  recherche (LLM sur GPU) est inutile : gemma-3-4b et les deux TEI tiennent
  ensemble.
- **Résolution** : `LLAMACPP_TEI_GPU=1` fait lancer par `make llamacpp-up`
  llama.cpp, `tei-embed` et `tei-rerank` sur le GPU ;
  `TEI_MAX_BATCH_TOKENS ≤ 65536` pour partager la carte.
- **Implémentation** : `llamacpp/Makefile`,
  `llamacpp/docker-compose.embed-gpu.yml` (bloc GPU `tei-rerank`),
  `llamacpp/.env.example`, `llamacpp/README.md`.
- **Sources** (2026-11-30) : `--max-batch-tokens` vaut 16 384 par défaut,
  et TEI « cannot infer this number automatically » : l'empreinte mémoire
  dépend du modèle
  ([CLI arguments](https://huggingface.co/docs/text-embeddings-inference/cli_arguments)).
  [huggingface/text-embeddings-inference#760](https://github.com/huggingface/text-embeddings-inference/issues/760)
  (fermée le 2026-11-05 par la PR #953, jalon v1.10.0) : en 1.9, la
  mémoire est réservée au démarrage en proportion de `--max-batch-tokens`
  (OOM rapportés sur T4 et CPU). Le plafond de 65 536 (4 × le défaut) reste
  à vérifier en 1.9 à côté de llama.cpp. Aucune doc trouvée sur le partage
  d'un GPU entre TEI et llama.cpp.

### 2026-11-29 — Modèle llama.cpp introuvable, téléchargement en faux succès
- **Constat** : « model file not found » au démarrage de llama.cpp ;
  `llamacpp-pull` affichait « download complete » après un 404.
- **Cause** : vérifiée. Dépôt Hugging Face inexistant dans le `.env`
  (`Gemma3/gemma-3-4b-it-Q4_K_M`) ; le script, lancé par `bash script.sh`,
  ignorait le `-e` du shebang.
- **Résolution** : dépôt `ggml-org/gemma-3-4b-it-GGUF` ; échec explicite du
  script.
- **Implémentation** : `llamacpp/scripts/download-llamacpp.sh`
  (`set -euo pipefail`), `.env`.
- **Sources** (2026-11-30) : [ggml-org/gemma-3-4b-it-GGUF](https://huggingface.co/ggml-org/gemma-3-4b-it-GGUF)
  existe (Q4_K_M 2,49 Go) ; `Gemma3/gemma-3-4b-it-Q4_K_M` répond 401 à
  l'API Hugging Face (réponse donnée pour un dépôt inexistant ou privé).
  Options du shebang ignorées par `sh script` / `bash script` : « In this
  case `-e` on the shebang is ignored »
  ([Debian initramfs-tools !146](https://salsa.debian.org/kernel-team/initramfs-tools/-/merge_requests/146)).

### 2026-11-29 — Fallbacks Solr de `search_api` dirigés vers le TEI local
- **Constat** : avec l'inférence basculée sur laumou, le rerank et
  l'embedding faits par l'application pour Solr appelaient encore le TEI de
  l'hôte local.
- **Résolution** : passer par l'alias `infer-host`, comme les endpoints Elasticsearch
  et les connecteurs OpenSearch.
- **Implémentation** : `docker-compose.yml`, service `search_api` :
  `TEI_EMBED_URL` / `TEI_RERANK_URL` = `http://infer-host:809x`.
- **Sources** : sans objet (configuration propre au projet).
