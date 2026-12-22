# La suite du Studio

[English](ROADMAP.md)

Ce qui manque, dans l'ordre conseillé. Rien n'est promis ni daté : l'ordre change avec les retours. « Fait » veut dire essayé pour de vrai.

**Vous voulez aider ?** Les lignes 🖐 n'attendent que quelqu'un qui a le bon ordinateur. Voir [Contribuer](CONTRIBUTING.fr.md).

## 1. Marcher sur plus d'ordinateurs

| Système | État | Ce qu'il reste |
| --- | --- | --- |
| Windows 11 | Fait | |
| Linux 🖐 | Les tests automatiques passent (Ubuntu, avec le simulateur) ; jamais essayé par une personne | Lancer `start.sh`, faire un film avec le simulateur, puis avec ComfyUI ; une voix gratuite, car celle de Windows n'y existe pas |
| Mac (puce Apple) 🖐 | Prévu dans le code, jamais essayé | La même chose ; mesurer si la vidéo locale est utilisable |
| Android, iPhone | Pas possible comme programme : Claude Code, FFmpeg et les IA demandent un ordinateur | Étudier une **télécommande** : regarder et corriger depuis le téléphone, sur le réseau de la maison. Le Studio ne répond aujourd'hui qu'à son propre ordinateur ; l'ouvrir demande un vrai travail de sécurité |

| Carte graphique | Images, vidéo, agrandissement (ComfyUI) | Voix d'acteur (VoxCPM2) |
| --- | --- | --- |
| NVIDIA | Fait avec une RTX 5080 | Prévu, pas essayé |
| AMD 🖐 | Prise en charge par ComfyUI (sous Windows : RX 6000 et plus récentes) ; pas essayée avec le Studio | L'installation du Studio est faite pour NVIDIA : à adapter |
| Intel Arc 🖐 | Prise en charge par ComfyUI ; pas essayée avec le Studio | À adapter |
| Puce Apple 🖐 | Prise en charge par ComfyUI ; pas essayée avec le Studio | À adapter |
| Une autre marque | Dès que ComfyUI la prend en charge : le Studio ne parle jamais directement à la carte | |
| Aucune | IA en ligne, ou simulateur | Voix de Windows |

À construire :
- Reconnaître la carte et sa mémoire au premier lancement, puis conseiller les IA qui y tiennent.
- Installer ComfyUI depuis « Outils et budget », dans la version qui convient à la carte.
- Des recettes pour 8 et 12 Go de mémoire (Wan 2.2 5B, versions allégées).

## 2. Ajouter une IA en quelques minutes

Aujourd'hui : une fiche dans `ai/`, et souvent aucun code ([Ajouter une IA](ADD-AN-AI.fr.md)). À construire :
- **Un bouton « Ajouter une IA »** : on dépose un workflow ComfyUI, le Studio reconnaît les champs, écrit la fiche et fait un essai.
- **Un contrôle de la fiche** qui dit en clair ce qui manque.
- **Un essai comparatif** : la même image et le même mouvement avec deux IA, côte à côte, avec le temps et le prix.
- **Une liste commune de fiches**, chacune avec les ordinateurs où elle a marché (`tested_on`).
- Une alerte quand le prix d'une fiche n'a pas été vérifié depuis trois mois.

### Choisir son assistant : ChatGPT et les autres

Aujourd'hui, seul **Claude Code** peut travailler derrière la page. Le but : que chacun utilise l'assistant qu'il a déjà, comme ChatGPT, Gemini, ou une IA gratuite sur son propre ordinateur.

- Le Studio parle à Claude par MCP, un standard ouvert, dans un seul fichier à part (`studio/bridge_mcp.py`). Le démarrage (`studio/launch.py`), la boucle d'attente (`studio/hooks.py`) et les consignes (`CLAUDE.md`) sont encore faits pour Claude Code.
- À construire : une fiche par assistant, comme pour les IA d'image et de vidéo, et un choix dans « Outils et budget ».
- À vérifier pour chacun : reste-t-il à l'écoute, a-t-on le droit de l'utiliser ainsi avec l'abonnement de la personne, peut-on le limiter aux outils du Studio, sans accès aux fichiers ni aux commandes ?
- Un nouvel assistant est accepté quand il réussit les mêmes 30 phrases d'essai que Claude (`tests/phrases.py`), en anglais et en français.

## 3. Améliorer le workflow

**Le workflow actuel est un point de départ, sûrement pas le meilleur.** Il n'a jamais été testé de bout en bout avec des IA payantes. Chaque étape peut être remise en question : son ordre, ce qu'on demande à la personne, ce que Claude fait seul, les liaisons avec les IA.

Points faibles connus :

| Liaison | Aujourd'hui | À améliorer |
| --- | --- | --- |
| Claude ↔ Higgsfield | Par clé d'API, testée avec un faux service seulement. Avec l'abonnement, chaque clip se crée sur le site, se télécharge et s'importe à la main | L'essayer pour de vrai ; trouver plus simple pour l'abonnement, dans le respect des règles du service ; garder les brouillons plus longtemps que ses 7 jours |
| Claude ↔ fal.ai | Par clé d'API, testée avec un faux service seulement | L'essayer pour de vrai, comparer qualité, temps et prix avec Higgsfield |
| Claude ↔ ComfyUI | Images, clips et agrandissement vraiment essayés sur un ordinateur | Installation plus simple, autres cartes, recettes plus rapides |
| Claude ↔ la personne | Questions, remarques sur l'image en pause, voix | Moins de questions et de clics, moins de plans à refaire |

**Vous avez trouvé mieux ?** Partagez vos étapes (`my-workflow.json`) et votre retour d'essai : temps, coût, plans refaits. Vous utilisez d'autres outils ? [Votre expérience](https://github.com/TotoSniZ/anime-video-studio/issues/new?template=01-experience.yml) aide tout autant.

À construire :
- Essayer pour de vrai Kling 4.5 avec un dialogue, et l'ouverture du montage dans DaVinci Resolve et Premiere Pro.
- Garder le même visage d'un plan à l'autre : comparer les méthodes d'images de référence.
- Une banque de bruitages libres, et des bruitages créés par une IA locale.
- Sous-titres en plusieurs langues, couleur par personnage, police au choix.
- Plusieurs épisodes dans un projet, avec les mêmes personnages et décors.
- Reprendre un modèle d'étapes partagé par quelqu'un d'autre.
- Rendu de nuit : lancer tous les clips gratuits le soir, avec un résumé le matin.

### Dessiner directement sur un plan 🖐 (on cherche quelqu'un qui dessine)

Aujourd'hui, vous pouvez entourer un défaut et le décrire, ou importer une image corrigée dans votre propre logiciel (Krita, Photoshop, Clip Studio...). On ne peut pas dessiner dans le Studio.

**Cet outil doit être imaginé par quelqu'un qui dessine, pas seulement par un développeur.** Si c'est votre cas, dites-nous comment vous travaillez, même sans écrire de code : vos commentaires et vos croquis suffisent pour commencer.

Premières idées, à changer par cette personne :
- **Calques :** le plan en dessous, le dessin au-dessus ; afficher, cacher, opacité, ordre.
- **Papier calque (pelure d'oignon) :** voir les images d'avant et d'après à travers le dessin.
- **Outils de base :** pinceau sensible à la pression du stylet, gomme, pipette, sélection, annuler, zoom et rotation.
- **Du dessin au film :** un croquis guide l'IA d'image, qui le met au propre dans le style du film ; ou le dessin fini est gardé tel quel. Le clip est ensuite refait à partir de lui, avec son prix affiché avant s'il est payant.
- **Ouvrir ailleurs :** envoyer les calques dans un logiciel de dessin, puis les reprendre.
- L'original est toujours gardé, comme pour chaque version.

## 4. Parler toutes les langues 🖐

| Partie | Anglais | Français | Autres langues |
| --- | --- | --- | --- |
| La page | Fait, par défaut | Fait | Un fichier chacune, à traduire |
| Le guide et les documents | Fait, la référence | Fait | À traduire |
| Les ordres parlés (« pause », « plan suivant ») | Fait | Fait | À écrire |
| Voix et sous-titres du film | Selon la voix choisie | Selon la voix choisie | Selon la voix choisie |

Conseillées d'abord : espagnol, portugais, allemand, japonais, chinois, coréen. Ensuite les langues écrites de droite à gauche, comme l'arabe, qui demandent aussi d'adapter la page. Comment faire : [Traduire](CONTRIBUTING.fr.md#traduire). À construire : un tableau qui montre où en est chaque traduction, et lesquelles sont en retard.

## 5. Vérifier que c'est mieux

Un changement du workflow entre dans la version officielle s'il améliore une de ces mesures sans abîmer les autres : étapes terminées sans aide, temps de la personne, nombre de plans refaits, coût, note du résultat. Le même petit film (7 plans, 19 secondes) sert de comparaison à chaque version.

## Ce qui ne changera pas

Rien de payant sans votre clic. Pas de mesure d'audience. Pas de compte à créer pour le Studio. Vos projets restent chez vous, dans des fichiers lisibles.
