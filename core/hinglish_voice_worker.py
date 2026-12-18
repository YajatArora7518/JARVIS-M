"""Local OmniVoice worker. Run with the dedicated voice-runtime Python."""
import base64
import json
import os
import sys
from contextlib import redirect_stdout


def main():
    wire = sys.stdout
    with redirect_stdout(sys.stderr):
        import numpy as np
        import torch
        from omnivoice import OmniVoice

        device = "cuda" if torch.cuda.is_available() else "cpu"
        dtype = torch.float16 if device == "cuda" else torch.float32
        model = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map=device, dtype=dtype)
        # The conditioning audio is generated here from an original stock phrase.
        anchor_text = "Good morning. I'm ready to help with your next question."
        torch.manual_seed(27)
        anchor = model.generate(text=anchor_text, instruct="female, moderate pitch, indian accent")[0]
        prompt = model.create_voice_clone_prompt(ref_audio=(anchor, 24000), ref_text=anchor_text)
        print(json.dumps({"ready": device}), file=wire, flush=True)
        for raw in sys.stdin:
            try:
                text = json.loads(raw)["text"]
                if not isinstance(text, str) or not 0 < len(text) <= 250:
                    raise ValueError("Invalid request length")
                audio = model.generate(text=text, voice_clone_prompt=prompt, num_step=20)[0]
                samples = np.asarray(audio).reshape(-1)
                if not np.isfinite(samples).all() or not 0 < samples.size <= 24000 * 60:
                    raise ValueError("Invalid generated audio")
                pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes()
                print(json.dumps({"pcm": base64.b64encode(pcm).decode("ascii")}), file=wire, flush=True)
            except Exception as error:
                print(json.dumps({"error": type(error).__name__}), file=wire, flush=True)


if __name__ == "__main__":
    # Initial setup alone enables model downloads.
    if "--download" not in sys.argv:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
    main()
