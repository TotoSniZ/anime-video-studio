# Contribuer

[English](CONTRIBUTING.md)

Chacun peut copier le Studio et en faire ce qu'il veut, dans le respect de la licence MIT. L'auteur garde la version officielle et est seul à y accepter des changements. Le projet est bénévole : les retours sont lus environ une fois par mois, sans garantie de réponse ni de délai.

**Deux façons d'aider, au choix :** donner un retour, sans toucher à rien, ou changer le projet vous-même.

**Où écrire**

| Vous avez | Où | Ce qui le fait avancer |
| --- | --- | --- |
| De l'expérience en vidéos IA, avec ou sans le Studio | [Le formulaire « Mon expérience »](https://github.com/TotoSniZ/anime-video-studio/issues/new?template=01-experience.yml), ou [FEEDBACK.md](FEEDBACK.md) donné à Claude | Elle est lue avec les autres ; 👍 = « pareil pour moi » |
| Une idée | Discussions, catégorie Ideas | Les votes ↑. Cherchez d'abord : voter vaut mieux que répéter |
| Un problème | Issues, « Bug / Problème » | Une deuxième personne le confirme : 👍 et son ordinateur en commentaire |
| Un film essayé, ou un ordinateur 🖐 de la [feuille de route](ROADMAP.fr.md) | Issues, « Retour d'essai » | Il est compté avec les autres |
| Un changement prêt : logiciel, guide, traduction, feuille de route | Une Pull Request | Les votes 👍 : à partir de deux personnes, il entre dans le classement |
| Une nouvelle IA | Une fiche et ses essais : [Ajouter une IA](ADD-AN-AI.fr.md) | Une autre personne l'essaie sur un autre ordinateur |

Chaque jour, un programme compte les votes et met à jour le **classement public**, dans une Issue épinglée. Personne ne peut confirmer son propre problème. L'auteur lit d'abord les problèmes confirmés, puis les idées les plus votées. Les votes donnent un ordre, pas une décision. **Vous voulez aider sans écrire de code ?** Confirmez des problèmes, signalez les doublons, répondez aux questions.

## Changer le logiciel, le guide ou tout le reste

Vous décidez comment faire, et vous pouvez tout mettre à jour : logiciel, guide, README, feuille de route, traductions. Pas besoin d'être développeur : Claude Code peut écrire le changement avec vous.

1. Pour quelque chose de gros, proposez d'abord l'idée et attendez des votes, pour ne pas travailler pour rien.
2. Copiez le projet (« Fork »), changez-le, et mettez le guide à jour **dans la même proposition** quand le logiciel change.
3. Ouvrez une Pull Request. La communauté vote 👍 dessus et l'essaie.
4. Environ une fois par mois, le propriétaire prend les propositions les plus votées, les fait relire en entier par Claude avec les tests, puis dit oui ou non. L'orthographe et les petites traductions n'ont pas besoin de votes.
5. Votre nom reste sur votre changement, dans l'historique du projet.

Un vote ouvre la porte, la relecture décide : un changement populaire mais dangereux, ou qui casse quelque chose, est refusé avec la raison.

## Traduire

L'anglais est la base. Une traduction peut être incomplète : ce qui manque s'affiche en anglais.

- **La page :** copiez `studio/web/locales/en.json` sous le code de votre langue (`es.json`, `de.json`…), écrivez son nom dans `language_name`, traduisez les valeurs et gardez les mots entre `{ }`. Elle apparaît toute seule dans la liste des langues.
- **Le guide :** `GUIDE.es.md`, avec les mêmes titres que `GUIDE.md`. Écrivez en haut la version traduite.
- Une autre personne qui parle la langue la relit avant qu'elle soit acceptée.
- Les ordres parlés (« pause », « plan suivant ») existent en anglais et en français : `studio/speech.py`. Dans une autre langue, Claude comprend les phrases, mais les ordres immédiats restent à ajouter.

## Règles

- **Un essai vaut mieux qu'un avis.** Remplissez le modèle « Retour d'essai » dans les Issues, sans nom, adresse, chemin de dossier ni clé.
- **Un sujet par proposition**, petite et facile à lire.
- Tests réussis : `.venv\Scripts\python.exe -m unittest discover -t . -s tests`
- Textes affichés dans `en.json` au moins. Code, fichiers et champs JSON en anglais.
- Pas de nouvelle dépendance ni de nouvelle adresse Internet sans l'expliquer.
- Personnages, voix et images originaux seulement.

**Aucun changement n'est accepté automatiquement**, car le Studio s'exécute sur l'ordinateur des utilisateurs. Un problème de sécurité se signale en privé : voir [SECURITY.md](SECURITY.md).
