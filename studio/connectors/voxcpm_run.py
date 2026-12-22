"""Run by the Python of VoxCPM2, never by the Studio itself."""
import json
import sys

import soundfile
from voxcpm import VoxCPM

order = json.load(open(sys.argv[1], encoding="utf-8"))
model = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False)
sample = {"reference_wav_path": order["sample"]} if order.get("sample") else {}
sound = model.generate(text=order["text"], cfg_value=2.0, inference_timesteps=10, seed=order["seed"], **sample)
soundfile.write(order["target"], sound, model.tts_model.sample_rate)
