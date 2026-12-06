# Personal Voice Workflow: AI Installation Runbook

This document is the operational source of truth for an AI agent or engineer
setting up the local personal-voice workflow. The HTML page is a user-facing
guide; this file contains the commands, constraints, paths, and known fixes.

## Non-negotiable Rules

1. Use only the owner's recorded voice for training data and prompt audio.
2. Do not use Edge, Melo, OpenVoice, RVC, or another person's TTS output as a
   source, prompt, or audio underlayer.
3. Keep the transcript exactly aligned with the audio. Delete bad clips instead
   of guessing text.
4. Run a two-step smoke test before every new training configuration.
5. Preserve checkpoints and listen to a generated sample before continuing.

## Official Sources

- VoxCPM source and issues: https://github.com/OpenBMB/VoxCPM
- VoxCPM documentation: https://voxcpm.readthedocs.io/en/latest/
- VoxCPM1.5 model weights: https://huggingface.co/openbmb/VoxCPM1.5
- Official fine-tuning guide: https://voxcpm.readthedocs.io/en/latest/finetuning/finetune.html
- PyTorch install selector: https://pytorch.org/get-started/locally/

## Supported Local Baseline

The validated local configuration is:

| Item | Value |
| --- | --- |
| OS | Windows 10/11 |
| GPU | NVIDIA RTX 3080 Ti |
| VRAM | 12 GB |
| Python | 3.10 to 3.12; do not use 3.13 |
| Runtime | PyTorch 2.5+ with CUDA 12+ support |
| Model | VoxCPM1.5 |
| Audio | 44.1 kHz, one speaker, clean mono WAV preferred |
| LoRA | LM + DiT, rank 8, alpha 16 |
| Stable batch | `batch_size: 1` |

Conservative hardware policy:

- No NVIDIA GPU: record and curate data locally; do not attempt local VoxCPM
  LoRA training.
- 6-8 GB VRAM: only attempt short inference after a smoke test. Do not assume
  LoRA fine-tuning fits.
- 10-12 GB VRAM: use the exact conservative settings in this repository.
- 16 GB+ VRAM: start with the same conservative settings and increase only one
  limit at a time after a passing smoke test.

## Repository Layout

Run commands from the workspace root:

```powershell
Set-Location "<workspace folder>"
```

Important paths:

```text
work\VoxCPM\                                      # checked-out VoxCPM source
work\voxcpm-env\                                  # dedicated Python environment
work\models\VoxCPM1.5\                            # local base model
work\voxcpm_data\user_voice_clean_emotion_v1\     # manifest and train configs
work\voxcpm_checkpoints\user_voice_clean_emotion_lora_v1\
outputs\                                           # probes, scripts, and logs
```

## Local Workflow Page

Run these commands from the cloned repository. Creating projects, saving audio
and opening folders require the local server.

```powershell
py -m pip install numpy scipy
py server.py
```

Open http://127.0.0.1:8765/. In the project picker, choose **新增專案** to create
a project, or use the dropdown to switch. Each project has its own drafts,
recording batches, and prepared training datasets. Open the recording studio,
save the recording, then listen to the saved clips and confirm their transcripts
before preparing the training manifest.

The default data directory is `voice-training-data/`. The built-in **原專案**
uses its root. Named projects are stored under `voice-training-data/projects/`.
If you already have a local Voice Workflow data directory, point the server to
that folder to reuse your projects and recordings.

```powershell
py server.py --port 18766 --data-dir ".\voice-training-data"
```

The default project can still open the old training folder at
`../work/voxcpm_data/user_voice_clean_emotion_v1/wavs` if it has no local
training clips and that folder exists. Training data, audio and checkpoints
should be kept on your machine.

## Install Commands (Windows PowerShell)

### 1. Verify the GPU first

```powershell
nvidia-smi
py --version
```

Stop if `nvidia-smi` does not show the NVIDIA GPU. Install or update the NVIDIA
driver before installing Python packages.

### 2. Create an isolated environment

```powershell
py -3.11 -m venv work\voxcpm-env
.\work\voxcpm-env\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

If PowerShell blocks activation, use the interpreter directly in every command:

```powershell
& .\work\voxcpm-env\Scripts\python.exe --version
```

### 3. Install PyTorch and VoxCPM

Choose the CUDA wheel that matches the installed NVIDIA driver using the
official PyTorch selector. This is an example for CUDA 12.1; do not copy it if
the selector gives a different command for the machine.

```powershell
python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu121
python -m pip install -e .\work\VoxCPM
python -m pip install huggingface_hub soundfile
```

Do not run `pip install -U transformers` as a generic repair step. Keep the
versions resolved by the VoxCPM package unless a tested compatibility fix is
being applied in a fresh environment.

### 4. Download the base model to the local model directory

```powershell
python -c "from huggingface_hub import snapshot_download; snapshot_download(repo_id='openbmb/VoxCPM1.5', local_dir='work/models/VoxCPM1.5')"
```

If Hugging Face authentication is requested, complete it before retrying. Do
not point the training config at a partial model download.

### 5. Verify Python, CUDA, and the installed package

```powershell
python -c "import torch, voxcpm; print('cuda=', torch.cuda.is_available()); print('gpu=', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none')"
voxcpm --help
```

## Data Preparation Workflow

1. Generate or select a script in the workflow UI.
2. Record only the owner in the recording studio.
3. Use 44.1 kHz audio and a matching transcript for every clip.
4. Remove clips with room echo, fan noise, clipping, missing words, another
   speaker, long silence, or a transcript mismatch.
5. Build the manifest, then validate it before training.

Current validated dataset:

```text
Manifest: work\voxcpm_data\user_voice_clean_emotion_v1\manifest.jsonl
Core clips: 34
Emotion clips: 15
Total: 49 clips, about 6 minutes
Validation: 49/49 passed
```

Validate a manifest:

```powershell
& .\work\voxcpm-env\Scripts\voxcpm.exe validate --manifest .\work\voxcpm_data\user_voice_clean_emotion_v1\manifest.jsonl
```

## Training Workflow for 12 GB VRAM

Use the existing 12 GB config as the starting point:

```text
work\voxcpm_data\user_voice_clean_emotion_v1\train_lora_12gb.yaml
```

Required conservative fields:

```yaml
sample_rate: 44100
batch_size: 1
grad_accum_steps: 1
num_workers: 0
max_batch_tokens: 8192
learning_rate: 0.0001
warmup_steps: 50
lora:
  enable_lm: true
  enable_dit: true
  enable_proj: false
  r: 8
  alpha: 16
```

Run the smoke test first:

```powershell
& .\work\voxcpm-env\Scripts\python.exe .\work\VoxCPM\scripts\train_voxcpm_finetune.py --config_path .\work\voxcpm_data\user_voice_clean_emotion_v1\smoke_lora_12gb.yaml
```

Only after the smoke test passes, run the real configuration:

```powershell
& .\work\voxcpm-env\Scripts\python.exe .\work\VoxCPM\scripts\train_voxcpm_finetune.py --config_path .\work\voxcpm_data\user_voice_clean_emotion_v1\train_lora_12gb.yaml
```

Train in reviewable chunks, for example 200 steps at a time. Save and inspect a
sample before deciding whether to continue to 600 or 800 steps. The existing
checkpoint is:

```text
work\voxcpm_checkpoints\user_voice_clean_emotion_lora_v1\step_0000400
```

## Inference Workflow

1. Use a clean owner-only reference clip and its exact transcript.
2. Keep prompt enhancement / denoising disabled for 44.1 kHz cloning.
3. Start with a short, complete sentence. Then test a paragraph.
4. Listen for identity, missing words, electronic artifacts, clipping, room
   echo, and emotional range.
5. Keep the original WAV. If a faster final deliverable is needed, make a
   separate 1.05x to 1.10x WSOLA copy without changing pitch.

This workspace includes inference examples under `outputs`, including:

```text
outputs\probe_voxcpm15.py
outputs\synthesize_voxcpm15_continuous.py
outputs\synthesize_voxcpm15_lora_emotion.py
```

## Known Failures and Fixed Responses

| Symptom | Cause seen in this workspace | Required response |
| --- | --- | --- |
| CUDA out of memory during inference | Denoiser and base model consume too much of 12 GB VRAM | Set `load_denoiser=False` or use the CLI `--no-denoiser`. Do not enable `--denoise` for the 44.1 kHz path. |
| CUDA out of memory during training | Batch or audio-token budget is too large | Return to `batch_size: 1`, `num_workers: 0`, and `max_batch_tokens: 8192`; rerun the two-step smoke test. |
| Model config or import errors after an upgrade | Uncontrolled package upgrades change compatibility | Recreate the dedicated environment and install the VoxCPM project requirements. Do not mix dependencies from unrelated voice projects. |
| `fatal: detected dubious ownership` | Git is opening a repository owned by a different Windows identity | Only if this exact Git error occurs, add the specific folder: `git config --global --add safe.directory "<VoxCPM directory>"`. Do not use a wildcard. |
| Voice has a foreign accent or does not resemble the owner | External TTS/RVC audio or the wrong reference was used | Rebuild data and prompts using only owner-recorded audio. Never use external voices as a base layer. |
| Missing words, electronic sounds, bursts, or unstable long text | Bad transcript alignment, noisy clips, overly long input, or unreviewed checkpoints | Correct the manifest manually, remove poor clips, test short complete sentences first, and inspect a probe after each training chunk. |
| Prompt speech becomes audible in the output | Prompt/reference text and generated text were handled as separate sentence fragments | Generate the target paragraph continuously with one clean reference clip and its exact transcript. |

## Handoff Checklist for an AI Agent

Before declaring the workflow ready, verify all of the following:

- [ ] `nvidia-smi` sees the intended GPU.
- [ ] `torch.cuda.is_available()` is `True`.
- [ ] Base model is complete and local.
- [ ] Manifest validation passes.
- [ ] Two-step smoke training passes without OOM.
- [ ] A short owner-voice inference sample is generated.
- [ ] A human listens to the sample before training is continued.
- [ ] No external voice audio was introduced at any stage.
