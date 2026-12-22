"""What every connector offers. See ADD-AN-AI.md."""


class Connector:
    def __init__(self, card):
        self.card = card

    def status(self):
        """{"ready": True} or {"ready": False, "reason": "<key of the locale files>"}"""
        return {"ready": True}

    async def run(self, request, job):
        """Do the work. Return {"file": path, "meta": {...}, "cost": real price or None}.

        `job` offers: job.folder (temporary files), await job.progress(0 to 1), job.key (access key),
        job.remote (saved numbers, to find an online task again after a restart), job.save_remote({...}).
        """
        raise NotImplementedError
