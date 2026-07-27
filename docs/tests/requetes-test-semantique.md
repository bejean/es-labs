# Jeu de requêtes de test — recherche sémantique / hybride

Corpus : 75 000 articles de presse généraliste (société, politique, sport, culture, science).

Principe : les requêtes sont conçues pour que le vocabulaire de la requête **ne recouvre pas** celui des documents attendus, sauf pour les requêtes de contrôle (catégorie 7).

## 1. Synonymie / reformulation lexicale

| Requête | Correspondances sémantiques attendues |
|---|---|
| hausse du coût de la vie | inflation, pouvoir d'achat, prix à la consommation, IPC |
| licenciements massifs | plan social, PSE, suppressions de postes, restructuration |
| réchauffement de la planète | changement climatique, dérèglement climatique, GES, COP |
| voitures qui roulent toutes seules | véhicule autonome, conduite autonome, Waymo, Tesla FSD |
| argent liquide numérique | cryptomonnaie, bitcoin, euro numérique, MNBC |

## 2. Hyperonymie / hyponymie (concept ↔ instances)

| Requête | Correspondances sémantiques attendues |
|---|---|
| maladies transmises par les moustiques | dengue, chikungunya, paludisme, Zika, moustique tigre |
| sports de glisse | surf, snowboard, skateboard, kitesurf |
| énergies renouvelables | éolien, photovoltaïque, hydroélectricité, géothermie |
| scandales politiques | affaire X, mise en examen, financement illégal, prise illégale d'intérêts |
| catastrophes naturelles en Europe | inondations Allemagne, séisme Turquie, canicule, feux de forêt Grèce |

## 3. Requêtes conceptuelles / abstraites

Le terme de la requête n'apparaît presque jamais dans les articles.

| Requête | Correspondances sémantiques attendues |
|---|---|
| fracture entre générations | conflit boomers/millennials, retraites, logement des jeunes, précarité étudiante |
| désinformation en ligne | fake news, complotisme, fact-checking, modération réseaux sociaux |
| déclin de la presse écrite | crise des médias, chute des ventes de journaux, gratuité de l'info |
| tensions entre grandes puissances | Chine/USA, Taïwan, guerre commerciale, OTAN, Ukraine |
| malaise du monde agricole | manifestations agriculteurs, revenus, normes environnementales, FNSEA |

## 4. Questions en langage naturel

| Requête | Correspondances sémantiques attendues |
|---|---|
| pourquoi les prix de l'immobilier baissent | taux d'intérêt, crédit immobilier, marché du logement |
| qui a gagné le dernier tournoi de Roland-Garros | finale, vainqueur, tennis, Grand Chelem |
| comment l'IA change le travail | automatisation, ChatGPT en entreprise, emplois menacés, productivité |
| quels pays quittent le charbon | sortie du charbon, transition énergétique, fermeture de centrales |

## 5. Périphrases / descriptions sans le nom propre

Le modèle doit relier la description à l'entité.

| Requête | Correspondances sémantiques attendues |
|---|---|
| le président russe | Poutine, Kremlin |
| l'homme le plus riche du monde | Musk (ou Arnault selon période), fortune, milliardaires |
| la plus haute compétition de football européen | Ligue des champions, UEFA |
| le télescope spatial qui a remplacé Hubble | James Webb, JWST |

## 6. Ambiguïté / désambiguïsation contextuelle

| Requête | Attendu | Piège lexical |
|---|---|---|
| avocat spécialisé en droit du travail | articles juridiques | articles cuisine/agriculture (le fruit) |
| la bourse s'effondre | marchés financiers, CAC 40 | bourse d'études |
| vague de chaleur | canicule, météo | figuré (« vague de chaleur humaine ») |
| mercure en hausse | températures, météo | le métal, la planète |

## 7. Requêtes de contrôle (BM25 devrait gagner ou faire jeu égal)

Indispensables pour valider que l'hybride ne dégrade pas le lexical.

| Requête | Pourquoi |
|---|---|
| Emmanuel Macron réforme retraites | entités nommées exactes |
| PSG OM classico | noms propres, jargon sportif précis |
| article 49.3 | terme technique exact, aucune paraphrase utile |
| Nobel de physique 2025 | correspondance exacte requise |

## 8. Cas limites attendus en échec ou faibles

Utiles pour documenter les limites du modèle (E5-small notamment).

| Requête | Limite testée | Comportement attendu |
|---|---|---|
| pays sans énergie nucléaire | négation | les modèles denses ignorent souvent la négation et remontent des articles sur le nucléaire tout court |
| avant la pandémie | temporalité | la sémantique ne gère pas les contraintes temporelles |
| plus grand stade de France | comparatif / superlatif | remonte des articles sur les stades, pas forcément le superlatif |

## Notes d'exploitation

- Pour chaque requête, constituer un jugement de pertinence (qrels) sur 10-20 documents via pooling des top-k des systèmes comparés, puis évaluer avec `_rank_eval` et nDCG@10. Juger à l'aveugle.
- Viser 30-40 requêtes minimum pour des moyennes nDCG stables.
- Les catégories 1-3 maximisent l'écart sémantique vs BM25 ; la catégorie 7 sert de garde-fou pour valider RRF.
- Adapter les entités des catégories 4-5 à la période de couverture du corpus.



# Jeu de requêtes de test – Recherche sémantique / Recherche hybride

## Société

| ID | Requête | Correspondances sémantiques attendues |
|----|----------|---------------------------------------|
| SOC-001 | hausse du coût de la vie | inflation, hausse des prix, pouvoir d'achat, prix de l'énergie, alimentation, loyers |
| SOC-002 | les ménages ont du mal à boucler les fins de mois | précarité, inflation, baisse du pouvoir d'achat, dépenses contraintes, pauvreté |
| SOC-003 | crise du logement pour les étudiants | pénurie de logements, loyers élevés, résidences universitaires, colocation, logement étudiant |
| SOC-004 | violences dans les manifestations | affrontements, maintien de l'ordre, interpellations, casseurs, policiers blessés |
| SOC-005 | cyberharcèlement chez les adolescents | harcèlement en ligne, réseaux sociaux, intimidation numérique, victimes mineures |

## Politique

| ID | Requête | Correspondances sémantiques attendues |
|----|----------|---------------------------------------|
| POL-001 | le gouvernement recule après la contestation | retrait d'une réforme, suspension d'un projet de loi, concessions gouvernementales |
| POL-002 | tensions entre l'exécutif et les syndicats | conflit social, négociations, grèves, réforme contestée |
| POL-003 | polémique autour d'une loi sur l'immigration | débat parlementaire, politique migratoire, régularisation, contrôle des frontières |
| POL-004 | accusations de conflit d'intérêts | favoritisme, prise illégale d'intérêts, soupçons de corruption |
| POL-005 | enquête judiciaire visant un élu | mise en examen, perquisition, corruption, financement illégal |

## International

| ID | Requête | Correspondances sémantiques attendues |
|----|----------|---------------------------------------|
| INT-001 | tensions diplomatiques entre deux pays | sanctions, crise diplomatique, ambassade, relations internationales |
| INT-002 | cessez-le-feu fragile | trêve, négociations de paix, reprise des combats, conflit armé |
| INT-003 | nouvelles sanctions économiques | embargo, restrictions commerciales, mesures de rétorsion |

## Économie

| ID | Requête | Correspondances sémantiques attendues |
|----|----------|---------------------------------------|
| ECO-001 | entreprise en difficulté financière | faillite, redressement judiciaire, pertes, licenciements |
| ECO-002 | ralentissement de la croissance | récession, baisse du PIB, activité économique, conjoncture |
| ECO-003 | pénurie de main-d'œuvre | difficultés de recrutement, emplois vacants, marché du travail |

## Environnement

| ID | Requête | Correspondances sémantiques attendues |
|----|----------|---------------------------------------|
| ENV-001 | catastrophe naturelle liée au climat | inondations, sécheresse, incendies, tempêtes, canicule |
| ENV-002 | conséquences du réchauffement sur l'agriculture | baisse des récoltes, sécheresse, irrigation, adaptation climatique |
| ENV-003 | protection de la biodiversité | espèces menacées, réserves naturelles, écosystèmes, faune sauvage |

## Sciences et technologies

| ID | Requête | Correspondances sémantiques attendues |
|----|----------|---------------------------------------|
| SCI-001 | avancée médicale contre le cancer | immunothérapie, traitement innovant, essai clinique, recherche médicale |
| SCI-002 | inquiétudes autour de l'intelligence artificielle | régulation de l'IA, biais algorithmiques, automatisation, emplois |
| SCI-003 | découverte scientifique majeure | chercheurs, étude publiée, laboratoire, innovation |
| SCI-004 | cyberattaque contre un service public | rançongiciel, piratage, fuite de données, système informatique |

## Culture

| ID | Requête | Correspondances sémantiques attendues |
|----|----------|---------------------------------------|
| CULT-001 | succès inattendu d'un film français | box-office, récompenses, festival, critique favorable |
| CULT-002 | fermeture d'un musée pour rénovation | travaux, restauration, patrimoine, réouverture |
| CULT-003 | polémique autour d'un artiste | controverse, accusations, boycott, annulation d'événement |

## Sport

| ID | Requête | Correspondances sémantiques attendues |
|----|----------|---------------------------------------|
| SPORT-001 | une équipe arrache la victoire dans les dernières minutes | but en fin de match, victoire au suspense, temps additionnel |
| SPORT-002 | favori éliminé prématurément | surprise, contre-performance, outsider, élimination |
| SPORT-003 | retour gagnant après une blessure | reprise de compétition, convalescence, retour au plus haut niveau |
| SPORT-004 | record battu en compétition | meilleure performance, exploit sportif, nouveau record |

# Requêtes courtes

Ces requêtes permettent de comparer les performances entre BM25, recherche vectorielle et recherche hybride.

| ID | Requête | Correspondances attendues |
|----|----------|--------------------------|
| SHORT-001 | pouvoir d'achat | inflation, salaires, prix, consommation |
| SHORT-002 | crise agricole | agriculteurs, sécheresse, revenus agricoles, manifestations |
| SHORT-003 | tensions diplomatiques | sanctions, conflit, ambassade, négociations |
| SHORT-004 | scandale politique | affaire, corruption, enquête judiciaire |
| SHORT-005 | menace climatique | réchauffement climatique, émissions de CO₂, canicule |
| SHORT-006 | exploit sportif | victoire surprise, record, performance exceptionnelle |
| SHORT-007 | santé mentale jeunes | anxiété, dépression, étudiants, adolescents |
| SHORT-008 | fracture numérique | accès à Internet, zones rurales, inclusion numérique |
| SHORT-009 | violences scolaires | harcèlement, agressions, sécurité dans les établissements |
| SHORT-010 | transition énergétique | nucléaire, énergies renouvelables, sobriété énergétique |

# Cas particulièrement intéressants pour évaluer la sémantique

| ID | Requête | Les articles attendus ne contiennent pas forcément... |
|----|----------|-------------------------------------------------------|
| SEM-001 | les Français n'arrivent plus à vivre de leur salaire | « inflation », « pouvoir d'achat » |
| SEM-002 | un élu accusé d'avoir favorisé ses proches | « corruption », « conflit d'intérêts » |
| SEM-003 | les forêts brûlent de plus en plus chaque été | « changement climatique » |
| SEM-004 | une maladie soignée grâce à une nouvelle technique | « innovation médicale », « essai clinique » |
| SEM-005 | un sportif retrouve son meilleur niveau | « retour de blessure » |
| SEM-006 | les citoyens ne croient plus aux informations diffusées sur Internet | « fake news », « désinformation » |
| SEM-007 | un conflit qui risque de s'étendre | « escalade militaire », « guerre » |
| SEM-008 | des prix qui flambent dans les supermarchés | « inflation », « hausse des prix » |
| SEM-009 | une ville paralysée après une attaque informatique | « cyberattaque », « rançongiciel » |
| SEM-010 | une réforme rejetée par la population | « manifestations », « mobilisation sociale », « contestation » |