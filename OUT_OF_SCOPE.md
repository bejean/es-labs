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
