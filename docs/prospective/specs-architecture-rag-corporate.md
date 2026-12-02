# Étude d'architecture — RAG documentaire d'entreprise

> **Cible** : extension conceptuelle du prototype
> [`themes/semantic_search/`](../../themes/semantic_search/) vers un outil
> RAG "type Claude.ai" sur **documentation interne hétérogène**
> d'entreprise (docs techniques, projets clients, e-mails, wikis, CRM,
> Drive), **100 % on-premise**.
> **Statut** : étude (pas d'implémentation). Aucun code applicatif
> n'est modifié par ce livrable. Les évolutions du prototype feront
> l'objet de plans dédiés.
> **Référence amont** :
> [`docs/specs-plan-prototype-blog-search.md`](../specs-plan-prototype-blog-search.md).

---

## 1. Objectif & cas d'usage

### 1.1 Contexte produit

Le prototype `semantic_search` couvre aujourd'hui un corpus
**homogène** (articles de blog Elastic bilingues FR/EN) et compare 5
modes de recherche (`bm25`, `bm25_rerank`, `semantic`, `hybrid`,
`hybrid_rerank`) avec une couche RAG simple (top-k → contexte
numéroté `[n]` → LLM OpenAI-compatible local/distant, citations
cliquables). L'extension visée déplace ce socle vers un assistant
documentaire d'entreprise :

- corpus **hétérogène** (formats, sources, métiers) ;
- volumes potentiellement de plusieurs ordres de grandeur supérieurs ;
- accès **contrôlé** (ACL utilisateur/groupe) ;
- exécution **100 % on-premise** (pas d'appel sortant vers
  OpenAI/Anthropic/Gemini en production — l'OpenAI-compat reste utile
  côté dev/test).

### 1.2 Deux questions-type & parcours fonctionnels

| Cas d'usage              | Question utilisateur                                                                                                              | Parcours attendu                                                                                                                                                                |
|--------------------------|-----------------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Q&R analytique multi-projets** | "Trouve des projets passés qui répondent même partiellement à ce brief client, liste les points clés et les points d'attention". | Upload PDF/Word du brief → extraction des axes → N sous-requêtes parallèles → fusion + dédup + re-ranking → synthèse comparative tableau avec citations cliquables.            |
| **Capitalisation / REX**       | "A-t-on déjà proposé une solution à ce besoin technique, quels positifs, quelles erreurs à éviter ?".                          | Chat conversationnel (mémoire de session) → retrieval sur docs techniques + e-mails + post-mortems → synthèse "ce qui a marché / ce qui a coincé" avec liens vers les sources. |

### 1.3 Personae

| Persona              | Besoin principal                                                                  | Fréquence | Sensibilité ACL |
|----------------------|-----------------------------------------------------------------------------------|-----------|-----------------|
| Avant-vente          | Comparer un brief reçu à des projets passés, sortir un dossier "similaires + risques". | Quotidien | Forte (clients/concurrents) |
| Ingénieur projet     | Retrouver une solution technique déjà mise en œuvre, retrouver une décision archivée. | Hebdo     | Moyenne |
| Support / SAV        | Retrouver un cas analogue, un workaround, une note client.                        | Quotidien | Moyenne |
| Manager / RSSI       | Tracer "qui a vu quoi", auditer l'usage du système.                               | Mensuel   | Critique |

---

## 2. Périmètre fonctionnel

### 2.1 Sources couvertes

| Famille     | Sources visées                                                                                                   |
|-------------|------------------------------------------------------------------------------------------------------------------|
| Fichiers    | PDF, Word/Excel/PowerPoint, Markdown/HTML, e-mails (`.eml`, `.mbox`, PST), pièces jointes.                       |
| Wikis       | Confluence (Atlassian), Notion, SharePoint pages.                                                                |
| Drive       | Google Drive, OneDrive, Dropbox.                                                                                 |
| CRM         | Salesforce, HubSpot, Zoho — objets `Account`, `Opportunity`, `Note`, `Attachment`.                               |
| Mail        | IMAP/JMAP standard, Exchange (EWS — on-prem) ; **Microsoft Graph et Gmail API** sont **à challenger** en 100 % on-prem (transit cloud côté éditeur). |

### 2.2 Périmètre par version

| Version | Fonctionnalités incluses                                                                                                                                          |
|---------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **v1**  | Q&R conversationnel mono-tour et multi-tour (mémoire RAM par session) ; **brief-as-query** (upload PDF/Word → multi-retrieval → synthèse) ; connecteur fichiers + un connecteur SaaS pilote. |
| **v2**  | Synthèse multi-docs avancée (table comparative structurée) ; connecteurs SaaS étendus ; ACL OIDC propagées ; mémoire conversationnelle persistante optionnelle. |
| **cible** | Audit/traçabilité, observabilité, multi-tenant, agents spécialisés par métier.                                                                                  |

### 2.3 Hors périmètre

- Génération de **livrables** (rédaction d'une proposition commerciale complète).
- **Traduction automatique** du corpus à l'ingest (le multilingue est géré côté retrieval/E5).
- **Fine-tuning** du LLM (on s'appuie sur des modèles open weights tels quels).
- Indexation d'images/vidéos en tant que telles (l'OCR PDF/JPG reste possible, mais pas de retrieval visuel).

---

## 3. Architecture cible (vue logique)

### 3.1 Diagramme global

```mermaid
flowchart LR
    subgraph S["1. Sources"]
        F[Fichiers PDF/Office/Mail]
        W[Wikis: Confluence/Notion/SharePoint]
        D[Drive: Google/OneDrive/Dropbox]
        C[CRM: Salesforce/HubSpot/Zoho]
        M[Mail: IMAP/EWS]
    end
    subgraph I["2. Ingestion / ETL"]
        EXT[Extraction Tika/Unstructured]
        NORM[Normalisation + dates FR]
        LANG[Lang-detect par chunk]
        CHK[Chunking stratifie]
        ENR[NER + Keywords + doc_type]
    end
    subgraph X["3. Stockage / Index Elasticsearch"]
        IDX[(alias corpus-all)]
        DT[(docs-tech)]
        PC[(projects-client)]
        MA[(mail-archive)]
    end
    subgraph R["4. Retrieval"]
        FIVE[5 modes BM25/sem/hybrid/+rerank]
        PC2[Parent/Child]
        MQE[Multi-query expansion]
        MV[Multi-vector brief]
        ACL[Filtre ACL]
    end
    subgraph G["5. Generation RAG"]
        ROUT[Routeur cas d'usage]
        COMP[Compression contexte]
        LLM[LLM local Ollama/vLLM]
        GUARD[Garde-fous citations]
    end
    subgraph U["6. UI"]
        CHAT[Chat + upload]
        CMP[Mode comparateur diag.]
    end
    S --> I --> X --> R --> G --> U
    U -- requete --> R
    U -- upload brief --> G
```

### 3.2 Découpage en 6 plans

| Plan              | Rôle                                                                                                       | Composant principal                                                                  |
|-------------------|------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| 1. Sources        | Inventaire des systèmes amont, droits d'accès, fréquence de mise à jour.                                   | Connecteurs (Elastic Connectors Framework + maison).                                  |
| 2. Ingestion/ETL  | Extraction texte, normalisation, langue, chunking, enrichissement NER/keywords.                            | Pipeline Python s'appuyant sur `shared/post_process/` + `themes/enrichment/`.        |
| 3. Stockage/Index | Modèle d'index Elasticsearch (un index par famille + alias commun), ACL, `semantic_text`, `rerank_text`.              | Elasticsearch 9.4.x, mappings ré-utilisés du blog.                                              |
| 4. Retrieval      | 5 modes existants + parent/child + multi-query + multi-vector + pre-filter ACL.                            | `themes/semantic_search/modules/nlp_semantic_search/` + extensions.                  |
| 5. Génération RAG | Routage, compression, prompt templates, LLM local, garde-fous citations.                                   | Évolution de `themes/semantic_search/rest_api/rag.py` + `rag_config.yaml`.           |
| 6. Présentation   | UI chat + upload pièce jointe, citations cliquables, filtres, mode comparateur conservé pour diagnostic.    | `themes/semantic_search/web/`.                                                       |

---

## 4. Connecteurs de sources

### 4.1 Inventaire & choix candidats

| Source                | Format extrait               | Connecteur candidat                                              | Fréquence sync | ACL native | Payload typique |
|-----------------------|------------------------------|------------------------------------------------------------------|----------------|------------|-----------------|
| Fichiers locaux/NFS   | Texte + structure + tables   | [Unstructured](https://docs.unstructured.io/) (préféré) ou Apache Tika | Watch dossier + cron | Filesystem | 10 ko – 50 Mo |
| `.eml` / `.mbox`      | Headers + body + PJ          | `mailparser` / `python-eml-parser` / `mailbox` stdlib            | Cron           | Non (NTFS/IMAP) | 2–500 ko |
| PST (Outlook archive) | Headers + body + PJ          | `libpst` (`readpst`)                                             | One-shot       | Non        | 1–20 Mo |
| Confluence Cloud/DC   | Pages, espaces, commentaires | **Elastic Connector** *Confluence* (Atlassian)                   | Incrémental    | Oui (groupes) | 5–200 ko |
| SharePoint Online     | Pages, sites, fichiers       | **Elastic Connector** *SharePoint Online*                        | Incrémental    | Oui (AAD)  | variable |
| Notion                | Pages, bases, blocs          | **Elastic Connector** *Notion* (officiel)                        | Incrémental    | Oui (workspaces) | 1–50 ko |
| Google Drive          | Docs, Sheets, PDF            | **Elastic Connector** *Google Drive*                             | Incrémental    | Oui (DriveACL) | variable |
| OneDrive / Dropbox    | Idem                         | Elastic Connectors natifs                                        | Incrémental    | Oui        | variable |
| Salesforce / HubSpot  | `Account/Opportunity/Note/Attachment` | Connecteurs Elastic natifs ; fallback REST API (ETL maison) | Incrémental    | Oui (sharing rules) | 1–30 ko |
| Zoho CRM              | Idem                         | API REST (pas de connecteur Elastic packagé)                     | Cron           | Oui        | 1–30 ko |
| IMAP / JMAP           | Messages + PJ                | Connecteur Elastic *Network Drive / IMAP* ou `imap-tools` maison | Cron + IDLE    | Au login utilisateur | 2–500 ko |
| Exchange (on-prem)    | Messages + PJ                | **EWS** (`exchangelib`)                                          | Cron           | Oui (Mailbox) | idem |
| Microsoft 365 (cloud) | Messages + PJ                | **Graph API** — **à challenger en on-prem** (transit cloud)      | Cron           | Oui (AAD)  | idem |

> **Note Elastic Connectors** : le *Connectors Framework* Elastic
> (Python, open source, self-hosted) couvre nativement Confluence,
> SharePoint, Notion, Google Drive, OneDrive, Dropbox, Salesforce,
> HubSpot, ServiceNow, Slack, Outlook, etc., **avec ACL document-level
> sync**. C'est le **standard** retenu pour cette architecture : il
> évite d'écrire un harness OAuth + pagination + ACL par source.

### 4.2 Threading e-mail

Pour la cohérence des résultats sur la famille `mail-archive`, le
**threading** est calculé à l'ingest :

- clé de fil = `Thread-Index` (Exchange) ou hash des en-têtes
  `In-Reply-To` / `References` (RFC 5322) ;
- regroupement en `thread_id` partagé pour tous les messages d'un fil ;
- recherche par défaut : un hit = un message, mais affichage du fil
  complet via `inner_hits` côté UI.

### 4.3 ETL maison : règles de cadrage

- Un connecteur maison **ne** sera écrit que si l'**Elastic Connectors
  Framework** n'a pas d'implémentation pour la source (cas pressenti :
  Zoho CRM, certaines instances Notion privées). Le squelette suit le
  contrat *Connectors Framework* pour rester branchable au même
  pipeline de scheduling et d'ACL.

---

## 5. Pipeline d'ingestion & ETL

### 5.1 Diagramme

```mermaid
flowchart TD
    A[Connecteur source] --> B[Extraction Tika/Unstructured]
    B --> C[Texte + structure + tables]
    C --> D[Normalisation: encoding/unicode/dates]
    D --> E[Detection langue par chunk]
    E --> F[Chunking stratifie par doc_type]
    F --> G[Enrichissement: NER + Keywords + doc_type ML]
    G --> H[Calcul ACL: principals utilisateur/groupe]
    H --> I[Indexation bulk Elasticsearch + semantic_text inline]
    I --> J[(blog-* / docs-tech / projects-client / mail-archive)]
```

### 5.2 Extraction

| Type de doc        | Outil candidat              | Justification                                                                                  |
|--------------------|-----------------------------|------------------------------------------------------------------------------------------------|
| PDF / Office       | **Unstructured** (préféré) ou Apache Tika | Unstructured conserve la **structure** (titres, listes, tables) → meilleur chunking aval. Tika reste plus simple à déployer en mode service.   |
| HTML wiki          | Unstructured + nettoyage    | Conserve hiérarchie titres `h1..h6`.                                                            |
| Tables (XLS/CSV)   | Extraction cellule + en-tête → linéarisation `colonne: valeur` par ligne                       | Évite que le retrieval ne perde le contexte ligne/colonne.                                     |
| Images (en PJ)     | OCR Tesseract (optionnel)   | OCR coûteux : flag `enable_ocr=true` par connecteur, désactivé par défaut.                     |
| E-mail             | `mailparser` / `eml-parser` | En-têtes typés (`from`, `to`, `cc`, `date`, `subject`, `message-id`, `in-reply-to`).           |

### 5.3 Normalisation

Réutilisation immédiate de
[`shared/post_process/crawler_post_process.py`](../../shared/post_process/crawler_post_process.py)
qui dispose déjà de `parse_french_date` (dates FR
littérales — leçon retenue du prototype blog, cf. plan, §"Avancement").
À étendre pour :

- normalisation Unicode (NFC) et suppression des contrôles ;
- harmonisation des fuseaux horaires (UTC interne) ;
- déduplication par hash de contenu + URL canonique.

### 5.4 Détection de langue

Détection **par chunk** (utile pour les fils mixtes FR/EN typiques en
contexte multi-pays) via l'Inference API moderne Elasticsearch
`POST /_inference/text_classification/lang-ident` — déjà identifié
comme dette dans `[[followups-out-of-scope]]` du prototype. La langue
détectée :

- pilote l'analyzer (`french`/`english`) appliqué au chunk ;
- conditionne le choix d'embedding au retrieval (ELSER pour EN, E5
  multi pour FR/autres) — voir §6.

### 5.5 Chunking stratifié par `doc_type`

| `doc_type`     | Stratégie                                                                                                          | Taille cible | Overlap |
|----------------|--------------------------------------------------------------------------------------------------------------------|--------------|---------|
| Doc technique  | Recursive splitter par titres `h1..h6`, fallback paragraphes.                                                      | 500–1000 tokens | 50 |
| Brief client   | Découpe par sections fonctionnelles : *besoin*, *contexte*, *technologies*, *contraintes*, *livrables*, *budget*.  | 1 chunk = 1 section | 0 |
| E-mail         | 1 chunk = 1 message du fil + en-tête (`from`, `date`, `subject`) ; pas de coupe à l'intérieur d'un message court.  | adaptatif    | 0 |
| Code / snippet | Chunk = bloc complet (fence ```` ``` ```` ou indentation cohérente) — pas de coupe en plein milieu.                | adaptatif    | 0 |
| Tableur (ligne)| 1 chunk = N lignes (1–10) avec en-têtes répétés.                                                                   | adaptatif    | 0 |
| Page wiki      | Recursive splitter par titres + paragraphes.                                                                       | 500–1000 tokens | 50 |

Le chunking est implémenté **en Python** (pas en ingest pipeline Elasticsearch,
trop limité côté logique). Chaque chunk est indexé comme document
enfant rattaché à un `parent_id` correspondant au document source —
voir §6 (relation parent/child).

### 5.6 Enrichissement

| Tâche                | Source du composant                                              | Champ Elasticsearch cible                       |
|----------------------|------------------------------------------------------------------|--------------------------------------|
| NER (PER/ORG/LOC)    | [`themes/enrichment/ner/`](../../themes/enrichment/ner/)            | `entities.persons`, `.orgs`, `.locs` |
| Keywords             | [`themes/enrichment/keywords/`](../../themes/enrichment/keywords/)  | `keywords`                           |
| Détection `doc_type` | Règles fichier/extension/header en v1 + **ML léger** (scikit-learn / fastText) en v2 | `doc_type` (`mail`, `brief`, `spec`, `slides`, `email_reply`, `crm_note`, …) |
| `client_id` / `project_id` | Extrait des chemins, métadonnées CRM, ou tag manuel ; règle de priorité documentée par source. | `client_id`, `project_id`            |

### 5.7 Indexation

Réutilisation directe de
[`shared/indexer/elasticsearch_indexer.py`](../../shared/indexer/elasticsearch_indexer.py)
(bulk avec retry/backoff) — déjà éprouvé sur le prototype blog. Les
embeddings ELSER/E5 restent générés **inline** par `semantic_text` au
moment de l'indexation (pas de double passe), comme dans le blog.

---

## 6. Modèle d'index Elasticsearch

### 6.1 Stratégie multi-index + alias

```mermaid
erDiagram
    "corpus-all (alias)" ||--o{ "docs-tech" : contient
    "corpus-all (alias)" ||--o{ "projects-client" : contient
    "corpus-all (alias)" ||--o{ "mail-archive" : contient
    "docs-tech" {
        keyword doc_type
        keyword lang
        keyword source
        keyword acl_principals
        keyword parent_id
        keyword chunk_id
        text title
        text body
        semantic_text body_semantic
        text rerank_text
        keyword product
        keyword version
        date created_at
    }
    "projects-client" {
        keyword doc_type
        keyword lang
        keyword source
        keyword acl_principals
        keyword parent_id
        keyword chunk_id
        text title
        text body
        semantic_text body_semantic
        text rerank_text
        keyword client_id
        keyword project_id
        keyword project_phase
        keyword opportunity_id
        date created_at
    }
    "mail-archive" {
        keyword doc_type
        keyword lang
        keyword source
        keyword acl_principals
        keyword parent_id
        keyword chunk_id
        text subject
        text body
        semantic_text body_semantic
        text rerank_text
        keyword from
        keyword to
        keyword thread_id
        keyword message_id
        date sent_at
    }
```

**Pourquoi un index par famille + alias commun** :
- chaque famille a des champs spécifiques (mail vs brief vs doc tech)
  → mapping différent, mais aligné sur un **socle commun** ;
- l'alias `corpus-all` permet la recherche cross-famille en un appel ;
- isolement ACL et rétention par famille (mail = 5 ans, projets = 10
  ans, doc tech = pas de TTL) ;
- montée en charge ciblée (sharder uniquement `mail-archive` si c'est
  cette famille qui explose).

### 6.2 Composant `common-fields` (mapping partagé)

```yaml
# elasticsearch/components/common-fields (illustratif)
mappings:
  dynamic: false
  properties:
    doc_type:        { type: keyword }
    lang:            { type: keyword }
    source:          { type: keyword }            # confluence|gdrive|salesforce|...
    source_id:       { type: keyword }            # id natif côté source
    acl_principals:  { type: keyword }            # liste : user:alice, group:avant-vente
    parent_id:       { type: keyword }            # id du doc source (chunk → parent)
    chunk_id:        { type: keyword }            # id chunk unique
    title:           { type: text }
    body:            { type: text, copy_to: body_semantic }
    body_semantic:   { type: semantic_text, inference_id: e5-multi }
    rerank_text:     { type: text }               # title + meta + abstract
    entities:
      properties:
        persons: { type: keyword }
        orgs:    { type: keyword }
        locs:    { type: keyword }
    keywords:        { type: keyword }
    created_at:      { type: date }
    updated_at:      { type: date }
```

`body_semantic` réutilise le pattern `semantic_text` éprouvé du
prototype (un `inference_id` mappé). En multilingue d'entreprise,
l'**E5 multilingue** est retenu comme défaut, ELSER restant possible
pour un sous-index purement EN (ex. `docs-tech-en`).

### 6.3 Champs ACL

```yaml
acl_principals: [ "user:alice@corp", "group:avant-vente", "group:R&D" ]
```

Au moment de la requête, on **pre-filter** systématiquement par :

```json
{
  "bool": {
    "filter": [
      { "terms": { "acl_principals": ["user:alice@corp", "group:avant-vente", "group:R&D"] }}
    ]
  }
}
```

Avantages :
- **simple** (RBAC document-level, pas de row-level) ;
- compatible avec le `terms` filter d'Elasticsearch, indexé sur `keyword` ;
- s'appuie sur les **connecteurs Elastic** qui poussent déjà
  `_allow_access_control` au moment de la sync.

---

## 7. Couche retrieval — extensions des 5 modes existants

### 7.1 Modes hérités du prototype (réutilisés tels quels)

| Mode             | Fichier de référence                                                                                  | Conservation |
|------------------|--------------------------------------------------------------------------------------------------------|--------------|
| `bm25`           | [`modules/nlp_semantic_search/bm25.py`](../../themes/semantic_search/modules/nlp_semantic_search/bm25.py) | ✓            |
| `semantic`       | `semantic.py`                                                                                          | ✓            |
| `hybrid`         | `hybrid.py` (RRF)                                                                                      | ✓            |
| `bm25_rerank`    | `bm25_rerank.py` (`text_similarity_reranker`)                                                          | ✓            |
| `hybrid_rerank`  | `hybrid_rerank.py` (RRF puis reranker)                                                                 | ✓            |

Le pattern factory
[`NlpSemanticSearchFactory`](../../themes/semantic_search/modules/nlp_semantic_search/factory.py)
est conservé et étendu (ajout des modes ci-dessous via le même
`registry`).

### 7.2 Nouveaux modes / extensions

| Mode                       | Description                                                                                                                              | Implémentation candidate                                  |
|----------------------------|------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------|
| **Parent/Child retrieval** | Chercher sur les chunks (granularité fine pour le recall), retourner les documents parents (granularité utile pour la synthèse).         | Elasticsearch `collapse: { field: "parent_id" }` + `inner_hits`.     |
| **Multi-query expansion**  | LLM reformule la requête en N variations → union dédupliquée. Utile pour briefs longs ou jargon métier.                                  | Étape pré-retrieval dans `rag.py`. Cache LRU par requête. |
| **Multi-vector query**     | Pour un brief avec K sections (besoin, contraintes, livrables, …) → K embeddings → K retrievals parallèles → fusion par RRF.             | Boucle async sur les sections, fusion via `retriever.rrf`.|
| **Filtrage ACL**           | Pre-filter `terms` sur `acl_principals`, **systématique** (jamais une option utilisateur).                                               | Injection dans `_build_filters` de tous les retrievers.   |
| **Filtrage `doc_type`/famille** | Restriction (mail uniquement, projets uniquement, etc.) — filtre `terms` similaire.                                                 | Idem.                                                     |

### 7.3 Diagramme — flux retrieval enrichi

```mermaid
flowchart TD
    Q[Requete utilisateur] --> EXP[Multi-query expansion LLM]
    EXP --> N{N sous-requetes}
    N -->|q1| R1[Retrieval mode hybrid_rerank]
    N -->|q2| R2[Retrieval mode hybrid_rerank]
    N -->|q3| R3[Retrieval mode hybrid_rerank]
    R1 --> F[Fusion + dedup + RRF global]
    R2 --> F
    R3 --> F
    F --> PC[Collapse parent_id + inner_hits]
    PC --> ACL[Pre-filter ACL terms]
    ACL --> CTX[Top-K chunks + parents]
```

> Note : le **pre-filter ACL** est en fait appliqué **dans** chaque
> retrieval Elasticsearch (via `bool.filter`), pas en post-fusion — illustré ici
> pour la lisibilité.

---

## 8. Couche RAG — orchestration & contrôle

### 8.1 Pipeline étendu

Évolution de
[`themes/semantic_search/rest_api/rag.py`](../../themes/semantic_search/rest_api/rag.py) :

```mermaid
flowchart TD
    A[POST /api/rag] --> B[Routeur cas d'usage]
    B -->|Q&R simple| C1[Retrieval mono-query]
    B -->|Analyse comparative| C2[Multi-query + multi-retrieval]
    B -->|REX/capitalisation| C3[Mail + docs tech + post-mortems]
    C1 --> D[Compression de contexte]
    C2 --> D
    C3 --> D
    D --> E[Prompt template par cas d'usage]
    E --> F[LLM local Ollama/vLLM]
    F --> G[Garde-fous: verif citations, fallback IDK]
    G --> H[Reponse + citations + sources]
```

### 8.2 Routage de la requête

| Détection                                  | Cas d'usage         | Template prompt                       |
|--------------------------------------------|---------------------|---------------------------------------|
| Pièce jointe `application/pdf|docx|md`     | brief-as-query      | `rag_brief.j2` (table comparative)    |
| Requête courte + verbe ("trouve", "liste") | Q&R simple          | `rag_qa.j2` (réponse concise)         |
| Mots-clés "leçon", "REX", "déjà fait"      | Capitalisation      | `rag_rex.j2` (positifs / attentions)  |
| Sinon                                      | Q&R simple (défaut) | `rag_qa.j2`                           |

Le routeur peut être **règles + LLM léger** (un appel `system: classify`
sur un modèle 3B pour les cas ambigus). Les templates sont externalisés
dans `resources/rag_config.yaml` — extension du pattern déjà appliqué
au prototype blog (cf. plan, *Config RAG centralisée*).

### 8.3 Compression de contexte

Au-delà de ~3000 tokens de contexte récupérés, on **comprime** pour
tenir dans la fenêtre du LLM local :

| Méthode                                  | Latence            | Perte qualité        | Quand l'utiliser                                                 |
|------------------------------------------|--------------------|----------------------|------------------------------------------------------------------|
| **Résumé extractif** (LexRank/TextRank)  | très faible        | modérée              | Par défaut (rapide, déterministe).                               |
| **LLMLingua** (Microsoft, open source)   | faible             | faible               | Quand le LLM principal a fenêtre limitée (8B local en 8k).       |
| **LLM résumeur dédié** (3B Mistral/Qwen) | moyenne (1–3 s)    | très faible          | Pour briefs > 20k tokens ou multi-docs longs.                    |

Le mode est sélectionné dans `rag_config.yaml` (`compression.strategy`).

### 8.4 Prompt template par cas d'usage

Pattern déjà éprouvé sur le prototype (cf.
[`themes/semantic_search/rest_api/prompts/`](../../themes/semantic_search/rest_api/prompts/)
et la migration vers `rag_config.yaml`). Exemple `rag_brief.j2` :

```yaml
# rag_config.yaml (extrait)
prompts:
  rag_brief: |
    Tu reçois un BRIEF utilisateur et un CONTEXTE composé d'extraits
    de projets passés (numérotés [1], [2], ...).
    Produis une **réponse JSON** structurée :
    {
      "matches": [
        {
          "project_id": "...",
          "title": "...",
          "coverage_pct": 0..100,
          "key_points": ["..."],
          "attention_points": ["..."],
          "citations": [n, m, ...]
        }
      ],
      "summary": "..."
    }
    Ne cite que des passages présents dans le CONTEXTE.
    Réponds dans la langue du BRIEF ({lang_name}).
```

### 8.5 LLM local — choix par palier

| Palier docs   | Modèle recommandé                                    | Runtime       | VRAM/RAM      | Latence cible/réponse |
|---------------|------------------------------------------------------|---------------|---------------|-----------------------|
| < 1 000       | Llama 3.2 3B / Qwen 2.5 3B (GGUF Q4)                 | **Ollama**    | 4–6 Go (CPU OK) | 5–15 s |
| 1 k – 10 k    | Llama 3.1 8B / Mistral 7B (GGUF Q4 ou FP16)          | Ollama        | 8–12 Go GPU   | 3–8 s  |
| 10 k – 100 k  | Mixtral 8x7B / Qwen 2.5 14B-32B (AWQ)                | **vLLM**      | 24–48 Go GPU  | 2–5 s  |
| > 100 k       | Llama 3.1 70B (AWQ) ou Qwen 2.5 72B                  | vLLM multi-GPU| 2 × 80 Go HBM | 2–5 s  |

Tous restent **OpenAI-compatibles** (`/v1/chat/completions`), donc
la signature du client `openai.OpenAI(base_url=..., api_key=...)`
déjà dans
[`rag.py`](../../themes/semantic_search/rest_api/rag.py) **ne change
pas**. Le sélecteur de modèle UI éprouvé sur le prototype est réutilisé
tel quel ; le catalogue distant (OpenAI/Gemini/Anthropic) est
**désactivable** par configuration (gros bouton "production
on-premise" qui masque les options réseau).

### 8.6 Garde-fous post-génération

Inspirés des bonnes pratiques RAG :

1. **Vérification de citations** : toute occurrence `[n]` dans la
   réponse doit pointer vers un passage du contexte. Sinon : retrait
   silencieux + log d'audit. Implémentable en quelques lignes Python
   (regex `\[(\d+)\]` + bornes du contexte).
2. **Détection "je ne sais pas"** : si le top-1 retrieval score est en
   dessous d'un seuil par mode, on **court-circuite** le LLM avec un
   message standardisé "Aucune source pertinente trouvée pour cette
   question."
3. **Logging des prompts** : prompt système + user envoyés au LLM
   stockés dans un index `rag-audit` (rétention 90 j), pour l'audit
   `[[memoire-rag-audit]]`. Pas de contenu utilisateur en clair en
   dehors de cet index (chiffré au repos).
4. **Limite de tokens** : refus dur > N tokens en entrée (DoS interne).

### 8.7 Mémoire conversationnelle

- v1 : history en **RAM par session** (clé = cookie session ID),
  condensation par LLM tous les 6 tours.
- v2 : persistance optionnelle dans Redis ou un index Elasticsearch
  `rag-sessions`, **opt-in** utilisateur (toggle dans l'UI).
- Pas de mémoire inter-conversations en v1 (évite les fuites
  cross-utilisateur tant que l'ACL session n'est pas formalisée).

---

## 9. Feature "brief en pièce jointe" (critique v1)

### 9.1 Séquence

```mermaid
sequenceDiagram
    actor U as Utilisateur (avant-vente)
    participant UI as UI chat
    participant API as search_api
    participant EX as Extracteur (Unstructured/Tika)
    participant LLM as LLM local
    participant ES as Elasticsearch

    U->>UI: Glisse-depose brief.pdf + question
    UI->>API: POST /api/rag/with-attachment (multipart)
    API->>EX: extract(file)
    EX-->>API: texte structure (sections)
    API->>LLM: analyse_brief(texte) -> JSON sections
    LLM-->>API: {besoin, contexte, techno, contraintes, livrables, budget}
    par Pour chaque section
        API->>ES: retrieve(mode=hybrid_rerank, section_k)
        ES-->>API: top-K chunks + parents
    end
    API->>API: fusion + dedup + RRF global + ACL filter
    API->>LLM: synthese(brief, contexte_numerote, prompt=rag_brief)
    LLM-->>API: JSON {matches[], summary}
    API->>API: verif citations [n]
    API-->>UI: 200 {answer_json, citations, sources}
    UI-->>U: Tableau comparatif + liens cliquables
```

### 9.2 Endpoint dédié

```
POST /api/rag/with-attachment
Content-Type: multipart/form-data

- file: brief.pdf (binaire)
- question: texte libre (ex. "trouve des projets similaires")
- top_k_per_section: int (def. 5)
- mode: string (def. "hybrid_rerank")
- model: string (def. = env)
```

### 9.3 Réponse — JSON structuré

Contrairement à `/api/rag` qui renvoie texte + citations, ce endpoint
renvoie un **JSON structuré** pour permettre à l'UI de rendre un
tableau comparatif :

```json
{
  "brief_sections": { "besoin": "...", "contraintes": "...", "...": "..." },
  "answer": {
    "matches": [
      {
        "project_id": "P-2024-042",
        "title": "Refonte SI client X",
        "coverage_pct": 78,
        "key_points": ["..."],
        "attention_points": ["..."],
        "citations": [1, 3, 7]
      }
    ],
    "summary": "3 projets fortement similaires, 2 partiellement."
  },
  "citations": [
    { "n": 1, "id": "...", "url": "...", "title": "...", "snippet": "..." }
  ],
  "model": "ollama:llama3.1:8b",
  "took_ms": 4231
}
```

### 9.4 Points de vigilance

- **Coût LLM** : 1 analyse brief + N sous-requêtes embeddings + 1
  synthèse → budgéter ≈ 3 appels LLM par requête brief. Cache LRU sur
  l'analyse brief (clé = hash fichier).
- **Sections vides** : si l'analyse brief renvoie 0 section
  exploitable, fallback sur le mode `/api/rag` standard avec la
  question utilisateur seule.
- **Briefs très longs** (> 20 pages) : compression de contexte
  obligatoire avant l'analyse brief (résumé extractif).

---

## 10. UI conversationnelle & présentation

### 10.1 Évolution depuis l'UI comparateur

L'UI actuelle
[`themes/semantic_search/web/templates/index.html`](../../themes/semantic_search/web/templates/index.html)
est un **comparateur** (5 colonnes côte-à-côte, un panneau RAG par
mode). Pour le RAG d'entreprise, on bascule vers une **UI chat
classique**, mais on **garde** le comparateur en mode "diagnostic
admin" :

| Surface           | Cible                                                                                                                                                                |
|-------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `/` (utilisateur) | UI chat plein écran (timeline), zone d'upload PJ glisser-déposer, panneau de citations à droite, filtres globaux en haut (`doc_type` / client / projet / période).   |
| `/admin/compare`  | UI comparateur 5 colonnes (héritée) — diagnostic, A/B test sur une requête, debug retrieval. Réservé `group:admin`.                                                  |

### 10.2 Composants réutilisés

| Composant existant prototype                                                                                  | Réutilisation              |
|---------------------------------------------------------------------------------------------------------------|----------------------------|
| Citations `[n]` cliquables (`index.html`)                                                                     | ✓ tel quel                 |
| Sélecteur de modèle LLM (Ollama + catalogue distant)                                                          | ✓ avec toggle on-prem      |
| Mode debug (`<details class="debug">`) — JSON `_search`, étapes pipeline, prompts envoyés                     | ✓ exposé en `/admin/compare`|
| Facettes multi-select (`author`, `url_host`, histogramme dates)                                               | Transposé : `client`, `doc_type`, `année` |
| System prompt éditable (textarea pré-remplie via `/api/rag/default-prompt`)                                   | ✓ déplacé en `/admin/compare` (pas exposé utilisateur final) |

### 10.3 Zone d'upload PJ

Glisser-déposer sur la timeline → POST `/api/rag/with-attachment`
(§9.2). Pendant l'extraction + analyse, indicateur "Analyse du brief en
cours…" (peut prendre 5–10 s sur 8B Ollama, 2–3 s sur vLLM).

---

## 11. Sécurité / ACL on-premise

### 11.1 Authentification

- **OIDC** devant l'UI (Keycloak en exemple : self-hosted, gratuit, OIDC
  + SAML 2.0, fédération AD/LDAP, brokering Google/Microsoft).
- Token JWT propagé au backend `search_api` (FastAPI middleware).
- Pas de comptes locaux applicatifs : tout passe par l'IdP.

### 11.2 Propagation des principals au retriever

```mermaid
flowchart LR
    U[Utilisateur] -->|OIDC| KC[Keycloak]
    KC -->|JWT: sub, groups| API[search_api]
    API -->|principals = user:alice + groupes| RET[Retriever]
    RET -->|terms acl_principals| ES[(Elasticsearch)]
```

Le retriever construit la liste des principals à filtrer à partir du
JWT à **chaque** requête (pas de cache : les groupes peuvent changer).

### 11.3 Chiffrement

- **TLS** entre client/Keycloak/API/Elasticsearch (certifs internes ou Let's
  Encrypt si DNS interne avec ACME).
- **Volumes Elasticsearch** chiffrés (LUKS au niveau host, ou Elasticsearch Stack Encryption
  pour clusters licenciés).
- **LLM local strict** : le service LLM (Ollama/vLLM) tourne sur un
  réseau **isolé** sans route sortante (`iptables -P OUTPUT DROP` sauf
  vers Elasticsearch et `search_api`). Le catalogue distant
  (OpenAI/Gemini/Anthropic) est désactivable en production via flag
  `rag_config.yaml` (`remote_models: []`).

### 11.4 Audit & rétention

- Index Elasticsearch dédié `rag-audit` : qui a posé quelle requête, sur quels
  documents (ids retournés, pas contenus en clair), quel modèle, quels
  prompts (§8.6). Rétention 90 j en v1, alignée RGPD.
- Index `rag-sessions` (v2) : mémoire conversation persistée
  **opt-in** utilisateur, chiffrement applicatif additionnel
  (AES-GCM, clé par utilisateur).

### 11.5 Pas-de-fuite : preuve réseau

- Test d'isolement automatisé : depuis le pod LLM, `curl -m 5
  https://api.openai.com` doit échouer (timeout DNS ou connect
  refused). Test exécuté à chaque démarrage du service via un
  healthcheck dédié `llm-network-isolation`.

---

## 12. Sizing par paliers

### 12.1 Tableau de sizing

| Palier docs  | Chunks ~       | RAM Elasticsearch         | Modèle dense                         | LLM                                          | Hardware                              | Coût indicatif (CapEx) |
|--------------|----------------|----------------|--------------------------------------|----------------------------------------------|---------------------------------------|------------------------|
| < 1 000      | 5 k – 20 k     | 8 Go           | E5-small / ELSER                     | 3–8B GGUF Ollama **CPU**                     | 1 machine 32 Go RAM, 8 cores          | ~1 500 €               |
| 1 k – 10 k   | 50 k – 200 k   | 16 Go          | E5-base + reranker Elastic           | 8B Ollama **GPU** 8–12 Go (RTX 3060/4060)    | 1 GPU consumer + 64 Go RAM            | ~3 500 €               |
| 10 k – 100 k | 0,5 M – 2 M    | 64 Go          | E5-large + rerank Elastic            | 13–34B vLLM (RTX 4090 ou L40S)               | GPU pro 24–48 Go + 128 Go RAM         | ~10 000–15 000 €       |
| > 100 k      | 5 M+           | 128+ Go (shardé)| Multi-vector / ColBERT              | 70B quantisé multi-GPU (2× A100/H100)        | Cluster 2 nœuds GPU + 256 Go RAM/nœud | 80 000 €+              |

> Le coût indicatif est en CapEx matériel hors maintenance/énergie. En
> location cloud privé (OVH GPU, Scaleway), prévoir 600–3 000 € / mois
> pour les paliers 1–10 k et 10–100 k.

### 12.2 CapEx vs cloud privé

- **CapEx on-prem** : intéressant > 18 mois d'usage continu, ROI
  ~12 mois sur palier 1 k–10 k vs A100 cloud à 2 €/h.
- **Cloud privé** (OVH/Scaleway/Outscale en France, T3 souveraineté) :
  utile pour le **pic** (élasticité) mais à challenger sur la
  contrainte "100 % on-premise" si elle inclut "sur **notre** matériel"
  (souvent oui chez les clients défense/santé).

---

## 13. Comparaison marché

### 13.1 Tableau de positionnement

| Solution                                | On-prem possible | Multi-sources                              | ACL native    | Multilingue (FR/EN)         | Brief-as-query  | Coût indicatif       | Vendor lock-in |
|-----------------------------------------|------------------|--------------------------------------------|---------------|-----------------------------|-----------------|----------------------|----------------|
| **Glean**                               | Non (SaaS US)    | ✓✓✓ (très large catalogue)                 | ✓ (héritée)   | Bon (modèle US-centric)     | Partiel         | $$$ (~40 €/user/mois) | Fort           |
| **Notion AI Q&A**                       | Non (SaaS)       | Notion uniquement                          | ✓ (Notion)    | Bon                         | Non             | $ (~8 €/user/mois)   | Fort (sur Notion) |
| **Microsoft 365 Copilot**               | Non (SaaS US)    | Microsoft 365 + Graph + connecteurs Graph  | ✓ (AAD)       | Très bon                    | Partiel         | $$$ (~25 €/user/mois)| Très fort (M365)|
| **Onyx (ex-Danswer)** (open source)     | ✓✓ (Docker)      | ✓✓ (~40 connecteurs)                       | ✓ (basique)   | Correct                     | Non (en cours)  | Gratuit (infra)      | Faible         |
| **Vectara**                             | Non (SaaS)       | Via API                                    | Au client     | Très bon                    | Non             | $$ (API tokens)      | Moyen          |
| **Hebbia**                              | Non (SaaS, US)   | Upload + connecteurs entreprise            | ✓             | Très bon                    | ✓ (cas usage)   | $$$$ (entreprise)    | Fort           |
| **Cohere North**                        | ✓ (VPC client)   | Via connecteurs Cohere                     | ✓             | Très bon (multilingue Cohere)| Partiel        | $$$ (entreprise)     | Moyen (modèles Cohere) |
| **Solution cible (cette étude)**        | ✓✓✓ (100 % air-gap possible) | Via Elastic Connectors Framework + maison  | ✓ (RBAC `acl_principals`) | Très bon (ELSER + E5 + reranker FR) | ✓ (différenciant) | Coût hardware uniquement | Nul (stack ouverte) |

### 13.2 Critère discriminant par solution

| Solution                | Critère qui tranche                                                                                                  |
|-------------------------|----------------------------------------------------------------------------------------------------------------------|
| Glean                   | Catalogue de connecteurs le plus riche, mais SaaS US → **disqualifié** sur contrainte on-premise.                    |
| Notion AI Q&A           | Excellent sur Notion seul, **impossible hors Notion** → ne couvre pas le cas multi-sources.                          |
| M365 Copilot            | Si la DSI est 100 % Microsoft, le ROI court terme est imbattable, mais **lock-in** Microsoft + SaaS US.              |
| Onyx (Danswer)          | Le **plus proche** de la cible (open source, on-prem, multi-sources), mais **brief-as-query** n'est pas natif.        |
| Vectara                 | Excellent moteur de retrieval, mais **API only** : tout le pipeline ETL + ACL + UI reste à faire côté client.        |
| Hebbia                  | Excellent UX sur briefs/M&A, mais **SaaS US** + coût entreprise.                                                     |
| Cohere North            | Peut tourner en VPC client (proche on-prem), mais **dépendance modèles Cohere** (pas de switch facile vers Llama).   |
| **Solution cible**      | Seule à cocher **simultanément** : on-prem strict + multi-sources + brief-as-query + stack 100 % ouverte.            |

### 13.3 Build vs Buy — justification

- **Build justifié** par les contraintes cumulées : (1) on-prem strict
  élimine 5 solutions sur 7 ; (2) brief-as-query natif élimine Onyx ;
  (3) la stack Elasticsearch + Elastic Connectors + LLM local couvre déjà 80 % du
  besoin sans coût de licence.
- **Buy à reconsidérer** si la contrainte on-prem se relâche (alors
  Onyx ou Cohere North deviennent crédibles) ou si le besoin
  brief-as-query disparaît (Onyx + LLM local font le job).

---

## 14. Réutilisation depuis le prototype actuel

### 14.1 Tableau Réutilisable / À étendre / À ajouter

| Composant                                                                                                                          | Statut         | Fichier(s) source / cible                                                                                  |
|------------------------------------------------------------------------------------------------------------------------------------|----------------|-----------------------------------------------------------------------------------------------------------|
| Factory retrieval `NlpSemanticSearchFactory`                                                                                       | Réutilisable   | [`modules/nlp_semantic_search/factory.py`](../../themes/semantic_search/modules/nlp_semantic_search/factory.py) |
| 5 modes (`bm25`, `semantic`, `hybrid`, `bm25_rerank`, `hybrid_rerank`)                                                             | Réutilisable   | [`modules/nlp_semantic_search/`](../../themes/semantic_search/modules/nlp_semantic_search/)                  |
| Indexer bulk partagé                                                                                                               | Réutilisable   | [`shared/indexer/elasticsearch_indexer.py`](../../shared/indexer/elasticsearch_indexer.py)                   |
| Normalisation dates FR (`parse_french_date`)                                                                                       | Réutilisable   | [`shared/post_process/crawler_post_process.py`](../../shared/post_process/crawler_post_process.py)           |
| Config RAG YAML + `pydantic-settings`                                                                                              | Réutilisable   | [`rest_api/rag_config.py`](../../themes/semantic_search/rest_api/rag_config.py) + `resources/rag_config.yaml`|
| Client OpenAI-compatible avec cache par `base_url`                                                                                 | Réutilisable   | [`rest_api/rag.py`](../../themes/semantic_search/rest_api/rag.py) (`_clients`, `_client_for`, `resolve_model`) |
| UI citations cliquables `[n]`                                                                                                       | Réutilisable   | [`web/templates/index.html`](../../themes/semantic_search/web/templates/index.html)                          |
| Sélecteur de modèle LLM (Ollama auto-découverts ∪ catalogue distant)                                                               | Réutilisable   | `rag_config.yaml` + `rag.py` (`list_models`/`resolve_model`)                                              |
| Mode debug (steps + JSON `_search` + prompts envoyés)                                                                              | Réutilisable   | `search_router.py` + `index.html`                                                                          |
| NER + Keywords                                                                                                                     | Réutilisable   | [`themes/enrichment/ner/`](../../themes/enrichment/ner/), [`themes/enrichment/keywords/`](../../themes/enrichment/keywords/) |
| Mapping Elasticsearch (`semantic_text` + `rerank_text` + pipeline `rerank-text` `default_pipeline`)                                           | À étendre      | + `acl_principals`, `parent_id`/`chunk_id`, champs spécifiques par famille (mail/CRM/projet)              |
| Endpoint `/api/rag`                                                                                                                | À étendre      | + routeur cas d'usage, + endpoint `/api/rag/with-attachment`, + JSON structuré pour brief                  |
| UI                                                                                                                                 | À étendre      | + mode chat plein écran, + upload PJ glisser-déposer, + panneau citations latéral                          |
| Connecteurs sources                                                                                                                | À ajouter      | Elastic Connectors Framework (Confluence, Drive, CRM, Notion) + harness fichiers/mail/Zoho maison         |
| Parser Unstructured / Tika                                                                                                         | À ajouter      | Nouveau service worker Python                                                                              |
| Pipeline ACL (calcul `acl_principals` par doc, propagation principals du JWT au retriever)                                         | À ajouter      | Nouveau module `auth/acl.py`                                                                              |
| Chunking stratifié par `doc_type`                                                                                                  | À ajouter      | Nouveau module `ingest/chunking.py`                                                                       |
| Classification automatique `doc_type` (règles + ML léger)                                                                          | À ajouter      | Nouveau module `ingest/doc_type_classifier.py`                                                            |
| Compression de contexte (résumé extractif / LLMLingua / LLM résumeur)                                                              | À ajouter      | Nouveau module `rag/compression.py`                                                                       |
| Garde-fous hallucinations (vérif citations, fallback IDK, audit)                                                                   | À ajouter      | Extension `rag.py`                                                                                         |
| Mémoire conversationnelle (RAM v1, persistée v2)                                                                                   | À ajouter      | Nouveau module `rag/memory.py`                                                                            |
| Auth OIDC + propagation principals                                                                                                 | À ajouter      | Middleware FastAPI + intégration Keycloak                                                                  |
| Détection langue par chunk via Inference API moderne (`POST /_inference/text_classification/lang-ident`)                           | À ajouter      | Migration depuis `_ml/trained_models/.../_infer` legacy ; déjà tracé dans `[[followups-out-of-scope]]`     |

> **Continuité forte** avec le prototype : ~50 % des composants
> structurants (factory retrieval, modes, indexer, RAG, UI citations,
> config YAML, sélecteur de modèle) sont **conservés tels quels** ; le
> reste est soit une **extension** des points d'entrée existants
> (`/api/rag`, UI, mapping Elasticsearch), soit du **net add** clairement
> identifié (connecteurs, ACL, compression).

---

## 15. Diagrammes Mermaid récapitulatifs

Les 4 diagrammes principaux sont placés au plus près de leur section
d'usage pour la lisibilité :

| Diagramme                                          | Section |
|----------------------------------------------------|---------|
| Architecture globale (flowchart)                   | §3.1    |
| Pipeline d'ingestion détaillé (flowchart)          | §5.1    |
| Modèle d'index Elasticsearch (erDiagram)                      | §6.1    |
| Flux **brief-as-query** (sequenceDiagram)          | §9.1    |
| (bonus) Flux retrieval enrichi (flowchart)         | §7.3    |
| (bonus) Pipeline RAG étendu (flowchart)            | §8.1    |
| (bonus) Propagation ACL OIDC → Elasticsearch (flowchart)      | §11.2   |

> Vérification de rendu suggérée : `mmdc -i <fichier>.md -o
> <fichier>.png` (`@mermaid-js/mermaid-cli`) ou aperçu Markdown
> compatible Mermaid (VSCode "Markdown Preview Mermaid Support",
> GitHub, GitLab).

---

## 16. Roadmap indicative (non engageante)

| Sprint   | Objectif                                                                                                | Livrable                                                                                       |
|----------|---------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------|
| **S0**   | Choix LLM local, dimensionnement infra, **design ACL** (formats principals, sync depuis IdP).            | ADR validés ; un POC Ollama+vLLM choisi ; matrice ACL.                                          |
| **S1**   | Connecteur fichiers local + UI chat + Q&R simple sur 1 famille (`docs-tech`).                            | Démo : poser une question, citations cliquables, ACL minimale.                                  |
| **S2**   | Connecteur **mail** (IMAP) + threading + `mail-archive`.                                                | Démo : recherche dans archive mail avec fil reconstitué.                                        |
| **S3**   | **Brief-as-query** (`/api/rag/with-attachment`), JSON structuré, UI upload.                              | Démo : déposer un brief PDF, sortir un tableau comparatif vs `projects-client`.                  |
| **S4**   | Connecteurs SaaS : Confluence + Drive + Salesforce via Elastic Connectors Framework.                     | Démo : recherche cross-source, ACL héritée.                                                     |
| **S5**   | Compression de contexte, observabilité (audit `rag-audit`), test isolement réseau LLM, durcissement.    | Stack démontrable en démo client ; report d'audit ACL/réseau.                                   |
| **S6+**  | Multi-tenant, agents spécialisés, mémoire persistée opt-in, ML léger pour `doc_type`/`client_id`.       | Évolutions v2.                                                                                 |

---

## Vérification

Cette étude est **correcte** au sens des critères énoncés dans le
plan amont si :

1. Un lecteur technique peut, après lecture, lancer un projet
   d'implémentation sans recherche additionnelle structurante. Chaque
   composant a un choix candidat nommé et justifié (cf. §4, §5, §8,
   §11, §12).
2. Les contraintes utilisateur sont **toutes** traitées :
   - **100 % on-premise** → §8.5 (LLM local), §11 (isolement réseau,
     toggle catalogue distant), §13 (justifie le build vs SaaS US).
   - **Brief-as-query** → §9 (endpoint dédié, sequenceDiagram, JSON
     structuré).
   - **Multi-sources** → §4 (inventaire connecteurs), §6 (multi-index +
     alias).
3. Les 4 diagrammes Mermaid principaux (§3.1, §5.1, §6.1, §9.1) +
   bonus (§7.3, §8.1, §11.2) sont prêts à rendre (syntaxe Mermaid
   compatible CommonMark + extension Mermaid).
4. La §14 trace chaque composant à un fichier existant de
   [`themes/semantic_search/`](../../themes/semantic_search/) ou
   [`themes/enrichment/`](../../themes/enrichment/) (liens cliquables).
5. La §13 contient **8 solutions** comparées avec **un critère
   discriminant par solution**.

---

## Annexes

### A. Glossaire

| Terme              | Définition                                                                                                                |
|--------------------|---------------------------------------------------------------------------------------------------------------------------|
| RAG                | Retrieval-Augmented Generation : retrieval Elasticsearch + génération LLM contrainte par le contexte récupéré.                       |
| ELSER              | Elastic Learned Sparse EncodeR — embeddings sparses anglais natifs Elastic.                                              |
| E5                 | `multilingual-e5-*` — embeddings denses multilingues (Hugging Face), couvre 100+ langues.                                |
| `semantic_text`    | Champ Elasticsearch qui gère inline embedding + chunking automatique via un `inference_id` mappé.                                   |
| ACL document-level | Liste de principals (`user:`, `group:`) attachée au document, filtrée à la requête.                                       |
| Brief-as-query     | Cas d'usage : la requête utilisateur **est** un document complet (PDF brief client), pas une phrase courte.               |

### B. Variables d'environnement RAG (extension du prototype)

```bash
# LLM local strict
LLM_BASE_URL=http://ollama:11434/v1
LLM_MODEL=llama3.1:8b
LLM_API_KEY=ollama           # factice
LLM_TIMEOUT=60

# Catalogue distant — désactivé en production
RAG_REMOTE_MODELS_ENABLED=false
# OPENAI_API_KEY=...         # commenté en prod on-prem
# GEMINI_API_KEY=...
# ANTHROPIC_API_KEY=...

# Auth
OIDC_ISSUER=https://keycloak.corp/realms/main
OIDC_AUDIENCE=rag-corporate
OIDC_JWKS_URL=https://keycloak.corp/realms/main/protocol/openid-connect/certs

# ACL
ACL_DEFAULT_DENY=true        # tout doc sans acl_principals -> invisible

# Retrieval
RETRIEVAL_DEFAULT_MODE=hybrid_rerank
RETRIEVAL_TOP_K=10
RERANK_WINDOW=20

# Compression
COMPRESSION_STRATEGY=extractive   # extractive | llmlingua | llm_summary
COMPRESSION_THRESHOLD_TOKENS=3000

# Audit
AUDIT_INDEX=rag-audit
AUDIT_RETENTION_DAYS=90
```

### C. Références utiles

- Elastic Connectors Framework :
  <https://www.elastic.co/guide/en/enterprise-search/current/connectors-references.html>
- Unstructured : <https://docs.unstructured.io/>
- vLLM : <https://docs.vllm.ai/>
- Ollama : <https://github.com/ollama/ollama>
- Onyx (ex-Danswer) — comparable open source : <https://github.com/onyx-dot-app/onyx>
- LLMLingua : <https://github.com/microsoft/LLMLingua>
- Keycloak : <https://www.keycloak.org/>
