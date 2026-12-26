# Alam Voice Studio

**A local Windows voiceover editor for Hindi, Hinglish and English.** Type a script in Roman Hindi, review the pronunciation in Devanagari, preview the first line and export a 24 kHz mono WAV.

When you rewrite a sentence, the engine can reuse unchanged sections. The cache key includes the reference recording, text, language, delivery style and rendering mode. You can change the pauses between sections without synthesizing all the speech again.

## Try the text pipeline

On Windows x64, install Python 3.12 and .NET Framework 4.8. Open PowerShell in the repository folder.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B test_text.py
.\Build.cmd
```

Open **Alam Voice Studio.exe**, select Hinglish and enter `Aaj kahani shuru hai.` Choose **Review pronunciation** to see `आज कहानी शुरू है.` The text review works without a voice reference or model weights.

## Set up local speech

1. Put the [Chatterbox Multilingual V3 ONNX export](https://huggingface.co/Masterx/chatterbox-multilingual-v3-ONNX) in `model/`. Include `speech_encoder.onnx`, `embed_tokens.onnx`, `language_model_q4.onnx`, `conditional_decoder.onnx`, their accompanying external data files and `tokenizer.json`.
2. Save a short, clear recording as `data/voice/reference.wav` in mono, 16-bit PCM at 24 kHz. Use your own voice or a recording you have permission to use. This repository contains no personal recordings or voice embeddings.
3. Start with **Full detail**. Review the first line, adjust pacing and delivery, then render the script. Check names and mixed-language phrases by ear before using the WAV.

**Optional fast mode.** Install `onnx` in the virtual environment and run `.\.venv\Scripts\python.exe make_fast_decoder.py` to produce `model/conditional_decoder_fast.onnx` from the compatible ten-step decoder. The five-step version shares its external weights. Select **Fast render** only after that file exists.

## Code and data

- `Studio.cs` and `Studio.xaml` implement the WPF editor. `desktop_worker.py` handles text review, previews and rendering.
- `pronunciation.py` maps common Hindi words and phrases. An optional Hindi lexicon from [Dakshina](https://github.com/google-research-datasets/dakshina) can be placed at `data/hindi-roman.tsv` with native text, Roman text and vote count separated by tabs.
- `voice_engine.py` runs the [Chatterbox](https://github.com/resemble-ai/chatterbox) ONNX pipeline on CPU. The draft, generated audio, reference conditioning and section cache stay in `data/`.

Keep `data/` and `model/` private. Neither directory is needed to run the tests.
