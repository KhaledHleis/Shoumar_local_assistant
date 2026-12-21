import soundfile as sf
from kokoro_onnx import Kokoro

k = Kokoro("kokoro-v1.0.onnx", "voices-v1.0.bin")
for v in ["af_heart", "af_bella", "am_michael", "bm_george"]:
    samples, rate = k.create("Hello Khaled, dinner is ready.", voice=v, lang="en-us")
    sf.write(f"{v}.wav", samples, rate)
