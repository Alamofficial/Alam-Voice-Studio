"""Local, CPU-based inference for the Chatterbox multilingual ONNX export."""

import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import wave

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer


APP = Path(__file__).resolve().parent
MODEL = APP / "model"
VOICE = APP / "data" / "voice"
CACHE = APP / "data" / "section-cache"
RATE = 24000
START = 6561
STOP = 6562
STYLES = {"soft": .30, "natural": .45, "expressive": .61}


def emit(**event):
    print(json.dumps(event, ensure_ascii=True), flush=True)


def session(filename, *, compact=False):
    options = ort.SessionOptions()
    options.intra_op_num_threads = min(4, os.cpu_count() or 2)
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.enable_cpu_mem_arena = not compact
    options.enable_mem_pattern = not compact
    return ort.InferenceSession(str(MODEL / filename), options, providers=["CPUExecutionProvider"])


def conditioning():
    ref = VOICE / "reference.wav"
    fingerprint = hashlib.sha256(ref.read_bytes()).hexdigest()
    file = VOICE / "conditioning.npz"
    if file.exists():
        try:
            with np.load(file, allow_pickle=False) as cached:
                if str(cached["reference_hash"]) == fingerprint:
                    return tuple(cached[key] for key in ("prefix", "prompt", "speaker", "mel"))
        except (ValueError, KeyError, OSError):
            pass
    emit(stage="Preparing voice profile", progress=2)
    with wave.open(str(ref), "rb") as input_file:
        if (input_file.getnchannels(), input_file.getsampwidth(), input_file.getframerate()) != (1, 2, RATE):
            raise ValueError("The voice reference must be a 24 kHz mono PCM file.")
        audio = np.frombuffer(input_file.readframes(input_file.getnframes()), "<i2").astype(np.float32) / 32768
    encoder = session("speech_encoder.onnx", compact=True)
    prefix, prompt, speaker, mel = encoder.run(None, {"audio_values": audio[None, :]})
    del encoder
    gc.collect()
    temp = file.with_suffix(".pending")
    with temp.open("wb") as stream:
        np.savez_compressed(stream, prefix=prefix, prompt=prompt, speaker=speaker,
                            mel=mel, reference_hash=fingerprint)
    temp.replace(file)
    return prefix, prompt, speaker, mel


def script_parts(script, max_chars=185, max_words=29):
    script = script.replace("\r\n", "\n").strip()
    parts = []
    for line in re.split(r"\n+", script):
        sentences = re.split(r"(?<=[.!?।…])\s+", line.strip())
        pending = ""
        for sentence in sentences:
            if not sentence:
                continue
            if len(sentence) > max_chars or len(sentence.split()) > max_words:
                if pending:
                    parts.append(pending)
                    pending = ""
                while len(sentence) > max_chars or len(sentence.split()) > max_words:
                    hits = list(re.finditer(r"\S+", sentence))
                    cap = min(max_chars, hits[min(max_words,len(hits))-1].end())
                    soft = max(sentence.rfind(mark, 48, cap) for mark in (",", ";", ":", "—", "–"))
                    stop = soft + 1 if soft >= 50 else sentence.rfind(" ", 0, cap+1)
                    if stop <= 0:
                        stop = cap
                    parts.append(sentence[:stop].strip())
                    sentence = sentence[stop:].strip()
                pending = sentence
            elif pending and (len(pending)+len(sentence)+1 > max_chars or
                              len((pending + " " + sentence).split()) > max_words):
                parts.append(pending)
                pending = sentence
            else:
                pending = (pending + " " + sentence).strip()
        if pending:
            parts.append(pending)
    return parts


class SpeechTokens:
    def __init__(self):
        self.embed = session("embed_tokens.onnx")
        self.decoder = session("language_model_q4.onnx")
        self.tokenizer = Tokenizer.from_file(str(MODEL / "tokenizer.json"))
        self.cache_keys = [field.name for field in self.decoder.get_inputs() if field.name.startswith("past_key_values.")]
        self.output_names = [field.name for field in self.decoder.get_outputs()]

    def generate(self, text, language, exaggeration, on_token, *, sampling=False):
        text = text.strip()
        if not re.search(r"[.!?।…]$", text):
            text += "।" if language == "hi" else "."
        token_ids = self.tokenizer.encode("[" + language + "]" + text).ids
        ids = np.array([token_ids], dtype=np.int64)
        positions = np.where(ids >= START, 0, np.arange(ids.shape[1],dtype=np.int64)[None,:]-1)
        feeling = np.array([exaggeration], dtype=np.float32)
        inputs = {"input_ids": ids, "position_ids": positions, "exaggeration": feeling}
        empty = ort.OrtValue.ortvalue_from_numpy(np.empty((1,16,0,64), dtype=np.float32))
        cache = dict.fromkeys(self.cache_keys, empty)
        embedded = np.concatenate((self.prefix, self.embed.run(None, inputs)[0]), axis=1)
        length = embedded.shape[1]
        spoken = []
        reasonable_limit = max(124, min(520, len(text)*4+45))
        minimum = max(11, min(29, len(text.split())*4))
        random = np.random.default_rng(int.from_bytes(hashlib.sha256(text.encode()).digest()[:8],"little"))
        for index in range(reasonable_limit):
            # Pass attention caches between steps in ONNX Runtime memory.
            logits,*past = self.decoder.run_with_ort_values(self.output_names, {
                "inputs_embeds": ort.OrtValue.ortvalue_from_numpy(embedded),
                "attention_mask": ort.OrtValue.ortvalue_from_numpy(np.ones((1,length),dtype=np.int64)),
                **cache,
            })
            cache = dict(zip(self.cache_keys,past))
            scores = logits.numpy()[0,-1,:STOP+1].copy()
            scores[START] = -np.inf
            if index < minimum:
                scores[STOP] = -np.inf
            if spoken:
                recent = np.unique(spoken[-140:])
                scores[recent] = np.where(scores[recent]<0,scores[recent]*1.19,scores[recent]/1.19)
            if sampling:
                top = np.argpartition(scores, -12)[-12:]
                values = np.exp((scores[top] - scores[top].max()) / .68)
                token = int(random.choice(top,p=values/values.sum()))
            else:
                token = int(scores.argmax())
            if index % 12 == 0:
                on_token(index,reasonable_limit)
            if token == STOP:
                break
            spoken.append(token)
            embedded = self.embed.run(None, {"input_ids":np.array([[token]],dtype=np.int64),
                "position_ids":np.array([[index+1]],dtype=np.int64),"exaggeration":feeling})[0]
            length += 1
        if len(spoken) <= minimum:
            raise RuntimeError("The voice model ended before it could complete a line. Try a shorter sentence.")
        if len(spoken) == reasonable_limit:
            if not sampling:
                emit(stage="Retrying a line with the alternate decoder settings")
                return self.generate(text,language,exaggeration,on_token,sampling=True)
            raise RuntimeError("The voice model could not finish a line. Break it into shorter sentences.")
        return np.asarray([spoken],dtype=np.int64)


def clean_edges(audio):
    audio = np.asarray(audio,dtype=np.float32).reshape(-1)
    if len(audio) < 1440 or not np.isfinite(audio).all():
        raise RuntimeError("The model generated an invalid audio segment.")
    step = 240
    shaped = audio[:len(audio)//step*step].reshape(-1,step)
    level = np.sqrt(np.mean(shaped*shaped,axis=1))
    active = np.flatnonzero(level > max(.003, float(level.max())*.034))
    if not len(active):
        raise RuntimeError("The model produced a silent segment.")
    start = max(0,int(active[0])*step-840)
    stop = min(len(audio),(int(active[-1])+1)*step+1008)
    audio = audio[start:stop].copy()
    ramp = np.linspace(0,1,96,dtype=np.float32)
    audio[:len(ramp)] *= ramp
    audio[-len(ramp):] *= ramp[::-1]
    return audio


def read_cached(path):
    try:
        audio = np.load(path, allow_pickle=False)
        if audio.dtype == np.float32 and audio.ndim == 1 and 0 < len(audio) <= RATE * 22 and np.isfinite(audio).all():
            return audio
    except (OSError, ValueError, EOFError):
        pass
    return None


def cache_section(path, audio):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=CACHE, suffix=".tmp", delete=False) as file:
            temporary = Path(file.name)
            np.save(file, audio, allow_pickle=False)
        temporary.replace(path)
    except OSError:
        pass
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def render(script, language, style, pacing, destination, *, quality="full"):
    if quality not in {"fast", "full"}:
        raise ValueError("Choose Fast render or Full detail.")
    if language == "hi":
        script = re.sub(r"(?<=[\u0900-\u097f])\.(?=\s|$)", "।", script)
    parts = script_parts(script)
    if not parts:
        raise ValueError("Paste a script before generating.")
    CACHE.mkdir(parents=True, exist_ok=True)
    # Cache rendered sections by voice, text, language and delivery. Pauses are joined separately.
    voice_hash = hashlib.sha256((VOICE / "reference.wav").read_bytes()).hexdigest()
    cache_version = "v3-q4-fast-1" if quality == "fast" else "v3-q4-1"
    keys = [CACHE / (hashlib.sha256(f"{cache_version}\0{voice_hash}\0{language}\0{style}\0{part}".encode()).hexdigest()+".npy")
            for part in parts]
    sections = {path: read_cached(path) for path in dict.fromkeys(keys)}
    first_missing = {}
    for i, path in enumerate(keys):
        if sections[path] is None:
            first_missing.setdefault(path, i)
    pending = list(first_missing.values())
    if pending:
        prefix,prompt,speaker,mel = conditioning()
        emit(stage="Loading narration model",progress=5,total=len(parts))
        model = SpeechTokens()
        model.prefix = prefix
        tokens_for = {}
        for work, i in enumerate(pending):
            def progress(step, cap):
                value = 8+62*(work+min(.9,step/max(1,cap)))/len(pending)
                emit(stage="Generating speech",progress=round(value),part=i+1,total=len(parts))
            tokens_for[i] = model.generate(parts[i],language,STYLES[style],progress)
        del model, prefix
        gc.collect()
        emit(stage="Loading audio decoder",progress=71)
        decoder_name = "conditional_decoder_fast.onnx" if quality == "fast" else "conditional_decoder.onnx"
        decoder = session(decoder_name)
        for work, i in enumerate(pending):
            tokens = tokens_for[i]
            emit(stage="Rendering WAV audio",progress=72+round(25*work/len(pending)),part=i+1,total=len(parts))
            waveform, = decoder.run(None, {
                "speech_tokens":np.concatenate((prompt,tokens),axis=1),
                "speaker_embeddings":speaker,
                "speaker_features":mel,
            })
            cut = min(waveform.size,(tokens.shape[1]-1)*960)
            section = clean_edges(waveform.reshape(-1)[:cut])
            sections[keys[i]] = section
            cache_section(keys[i], section)
    emit(stage="Joining audio sections", progress=98, reused=len(parts)-len(pending))
    chunks = []
    for i,part in enumerate(parts):
        chunks.append(sections[keys[i]])
        if i+1<len(parts):
            phrase_break = part.endswith((".", "!", "?", "।", "…"))
            gap = (.17 if phrase_break else .08) if pacing=="tight" else (.29 if phrase_break else .13)
            chunks.append(np.zeros(round(gap*RATE),dtype=np.float32))
    mix = np.concatenate(chunks)
    peak_gain = .946 / float(np.max(np.abs(mix)))
    target_gain = 1.
    if quality == "fast":
        rms = float(np.sqrt(np.mean(mix * mix)))
        target_gain = min(4., max(1., .09 / rms))
    gain = min(target_gain, peak_gain)
    tmp = destination.with_suffix(".partial")
    destination.parent.mkdir(parents=True,exist_ok=True)
    with wave.open(str(tmp),"wb") as out:
        out.setparams((1,2,RATE,0,"NONE","not compressed"))
        out.writeframes(np.round(mix*gain*32767).astype("<i2").tobytes())
    tmp.replace(destination)
    duration = round(len(mix)/RATE,3)
    emit(stage="Ready",progress=100,seconds=duration,parts=len(parts),file=destination.name)
    return duration


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--profile-only",action="store_true")
    args.add_argument("--request",type=Path)
    args.add_argument("--output",type=Path)
    opts = args.parse_args()
    if opts.profile_only:
        arrays = conditioning()
        emit(stage="Voice profile ready",progress=100,shapes=[list(item.shape) for item in arrays])
    else:
        request = json.loads(opts.request.read_text(encoding="utf-8-sig"))
        render(request["text"],request["language"],request["style"],request["pacing"],opts.output)
