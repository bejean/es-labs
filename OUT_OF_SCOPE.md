# Hors périmètre

Registre des tâches, fonctionnalités ou idées **écartées** lors de l'élaboration
d'un plan (cf. règle globale `documentation-sync`). Chaque entrée : ce qui a été
écarté, la raison, la date et le contexte. Consulter ce fichier avant de
planifier un nouveau lot ; ne jamais réintroduire silencieusement un élément
écarté.

## Sélection explicite de l'index (2026-07-02)

- **Entrée « Tous les index »** dans le sélecteur — *écartée*.
  - Raison : hors périmètre demandé. Le besoin est de choisir **un** index
    concret pour charger ses facettes plein-index et interroger cet index seul.
    Une entrée « Tous » impliquerait des facettes cross-index et une requête
    multi-cible côté UI, non demandées.
  - Contexte : plan « Sélection explicite de l'index dans l'interface de
    recherche ». La cible multi-index reste disponible côté **API directe**
    (`index` omis ⇒ patterns `CRAWL_INDEX_*` joints), mais l'UI n'expose pas
    cette option.

## Préfixes des modèles d'embedding asymétriques (2026-11-26)

- **Gestion des préfixes `query: ` / `passage: ` par le projet** (application, pipeline ou option Eland) — *écartée*.
  - Raison : inutile pour les modèles en service. L'endpoint `e5-multi` utilise le modèle intégré `.multilingual-e5-small`, dont Elasticsearch applique lui-même les préfixes (`prefix_strings` : `search` → `query: `, `ingest` → `passage: `) ; BGE-M3 (endpoint externe `bge-m3`) et ELSER n'en ont pas ; les rerankers n'en ont pas besoin.
  - Contexte : analyse des préfixes menée pour l'article « Recherche vectorielle avec Solr, Elasticsearch et OpenSearch : les bases » (eolya.fr). À reprendre si un modèle asymétrique (e5, par exemple) est importé par Eland (options `--ingest-prefix` et `--search-prefix` d'`eland_import_hub_model`, que le service `eland` du `docker-compose.yml` ne passe pas) ou servi en externe (TEI, llama.cpp) : sans préfixes, la qualité se dégrade sans erreur visible.
