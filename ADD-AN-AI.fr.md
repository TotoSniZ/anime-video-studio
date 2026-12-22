# Ajouter une IA

[English](ADD-AN-AI.md)

Rien à changer dans le reste du programme. Une fiche, et un connecteur si aucun ne convient. Ce texte est écrit pour que votre propre Claude Code puisse le faire : ouvrez-le dans ce dossier et dites « lis ADD-AN-AI.fr.md et ajoute <nom de l'IA> ».

## 1. Lire la documentation officielle

Celle du jour, pas de mémoire : entrées, limites, prix, licence, ce qu'elle fait des images envoyées. N'ajoutez pas une IA que vous ne pouvez pas essayer ou dont vous ne connaissez pas le prix.

## 2. Écrire la fiche `ai/<id>.json`

```json
{
  "format": 1, "id": "my-video-ai", "name": { "fr": "Mon IA vidéo", "en": "My video AI" },
  "connector": "my_video_ai", "tasks": ["video"], "access": "online", "lane": "online",
  "inputs": ["text", "start_image"], "duration_s": [1, 10], "draft": false, "sound": false,
  "price": { "per_s": 0.1 }, "key": "my-service", "checked_on": "2026-12-22"
}
```

Tous les champs : [FORMAT.md](FORMAT.md). Les écrans suivent la fiche : pas de bouton brouillon si `draft` vaut false, un plan de plus de 10 secondes est refusé avant tout paiement, le champ de la clé apparaît seul.

Quatre connecteurs peuvent déjà suffire :
- `comfyui` : placez un workflow exporté au **format API** dans `ai/workflows/`, remplacez les valeurs par `"{prompt}"`, `"{negative}"`, `"{seed}"`, `"{width}"`, `"{height}"`, `"{frames}"`, `"{seconds}"`, `"{start_image}"`, `"{source_image}"`, `"{reference_1}"`, et indiquez les `models` nécessaires. Exemple : `ai/comfyui-anime.json`. Pour proposer un bouton « Installer », ajoutez `downloads` (`url` sur huggingface.co avec une version fixe, `to`, `bytes`, `sha256`) et `install`, égal à l’`id`. Exemple : `ai/wan-2.2.json`.
- `fal` : décrivez le modèle et ses champs dans `requests`. Exemple : `ai/fal-kling.json`.
- `higgsfield` : les mêmes mots que `fal`. Exemple : `ai/higgsfield-kling.json`.
- `simulator` : faux résultats, pour essayer une fiche sans rien dépenser.

## 3. Sinon, écrire `studio/connectors/<connecteur>.py`

```python
from .base import Connector as Base


class Connector(Base):
    def status(self):
        return {"ready": True}                       # ou {"ready": False, "reason": "not_installed"}

    async def run(self, request, job):
        target = job.folder / "clip.mp4"             # dossier temporaire, vidé ensuite
        ...
        await job.progress(0.5)
        return {"file": target, "meta": {"seed": 1}, "cost": None}     # prix réel si le service le donne
```

`request["task"]` vaut `image`, `video`, `convert`, `voice` ou `music`. Champs utiles : `prompt`, `negative`, `size`, `seed`, `references`, `source_image`, `start_image`, `duration_s`, `draft`, `draft_file`, `draft_id`, `text`, `voice`, `language`. Les images sont des chemins de fichiers.

Règles :
- Erreurs : `raise Problem("ai_failed", detail="...")`, ou `ai_refused` si le service a dit non. Jamais de clé dans un message.
- La clé vient de `job.key("my-service")` et ne part que vers ce service.
- **Service payant :** appelez `job.save_remote({...})` dès qu'il donne un numéro de tâche, et utilisez `job.remote` s'il existe au lieu de renvoyer. Après une coupure, le travail est ainsi retrouvé et pas payé deux fois. Si vous ne savez pas si la demande est arrivée, `raise Problem("interrupted_paid")` : ne la renvoyez jamais.
- Le contrôle du prix et le clic de l'utilisateur sont faits par le Studio avant `run`.

## 4. Essayer

1. `.venv\Scripts\python.exe -m unittest discover -t . -s tests`
2. D'abord sans payer : remplacez le service par un faux, comme dans `tests/test_ais.py`.
3. Relancez le Studio, choisissez l'IA dans « Outils et budget », puis « Essayer une autre IA » sur un plan pour comparer côte à côte.
4. Notez dans `tested_on` votre système, votre carte graphique et sa mémoire, seulement après un vrai résultat. Une autre personne ajoute le sien à la suite.
5. Un seul essai payant, le plus petit possible, et seulement avec l'accord du propriétaire.
