import io
import json
import math
import re
import wave
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory


RECORDING_ID = r'[0-9a-f]{32}'


def describe(folder):
    if not folder.is_dir():
        raise FileNotFoundError(folder)
    info = json.loads((folder / 'recording.json').read_text(encoding='utf-8'))
    info['training_path'] = str(folder / 'training') if (folder / 'training' / 'manifest.jsonl').is_file() else None
    info['folder'] = str(folder)
    return info


def latest_recording(root):
    saved = [path for path in root.glob('*/recording.json') if re.fullmatch(RECORDING_ID, path.parent.name)]
    return describe(max(saved, key=lambda item: item.stat().st_mtime_ns).parent) if saved else None


def save_recording(root, content_type, content):
    message = BytesParser(policy=policy.default).parsebytes(
        f'Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n'.encode('ascii') + content
    )
    if message.get_content_type() != 'multipart/form-data':
        raise ValueError('錄音上傳格式不正確。')
    parts = list(message.iter_parts())
    raw_metadata = next((p.get_payload(decode=True) for p in parts if p.get_param('name', header='content-disposition') == 'metadata'), None)
    if not raw_metadata or len(raw_metadata) > 200_000:
        raise ValueError('找不到錄音文稿資料。')
    metadata = json.loads(raw_metadata)
    identifier, mode, rows = metadata['id'], metadata['mode'], metadata['rows']
    if not re.fullmatch(RECORDING_ID, identifier) or mode not in {'continuous', 'line'} or not 0 < len(rows) <= 180:
        raise ValueError('錄音資訊不完整。')
    folder = root / identifier
    if folder.is_dir():
        return describe(folder)
    files = [p.get_payload(decode=True) for p in parts if p.get_param('name', header='content-disposition') == 'audio']
    if len(files) != (1 if mode == 'continuous' else len(rows)):
        raise ValueError('音檔數量與稿件不符。')
    stored_rows = []
    for row in rows:
        text = row['text'].strip()
        if not text or len(text) > 8000:
            raise ValueError('錄音稿件不能空白。')
        end = row.get('end_seconds')
        stored_rows.append({'text': text, 'end_seconds': end if isinstance(end, (int, float)) and math.isfinite(end) else None})
    audio = []
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root) as temp:
        stage = Path(temp) / 'recording'
        stage.mkdir()
        for index, data in enumerate(files, 1):
            with wave.open(io.BytesIO(data), 'rb') as sample:
                if sample.getsampwidth() != 2 or sample.getnchannels() not in (1, 2) or not 8000 <= sample.getframerate() <= 96000 or not sample.getnframes():
                    raise ValueError('請使用錄音室產生的有效 WAV 音檔。')
                audio.append({'index': index, 'seconds': sample.getnframes()/sample.getframerate()})
            (stage / f'{index}.wav').write_bytes(data)
        info = {'id': identifier, 'mode': mode, 'rows': stored_rows, 'audio': audio,
                'created': datetime.now(timezone.utc).isoformat()}
        (stage / 'recording.json').write_text(json.dumps(info, ensure_ascii=False), encoding='utf-8')
        try:
            stage.rename(folder)
        except FileExistsError:
            pass
    return describe(folder)


def prepare_recording(folder, review):
    import numpy as np
    from scipy.signal import resample_poly

    info = describe(folder)
    if info['training_path']:
        return info
    rows = review.get('rows', [])
    if review.get('confirmed') is not True or len(rows) != len(info['rows']):
        raise ValueError('請先逐段試聽並核對文稿。')
    if not any(row.get('include') is True for row in rows):
        raise ValueError('至少選一段加入訓練資料。')

    def read_wav(index):
        with wave.open(str(folder / f'{index}.wav'), 'rb') as audio:
            rate = audio.getframerate()
            mono = np.frombuffer(audio.readframes(audio.getnframes()), dtype='<i2').reshape(-1, audio.getnchannels()).mean(axis=1)
        return rate, mono

    continuous = info['mode'] == 'continuous'
    if continuous:
        rate, source = read_wav(1)
    start = 0
    destination = folder / 'training'
    with TemporaryDirectory(dir=folder.parent) as temp:
        stage = Path(temp) / 'training'
        (stage / 'wavs').mkdir(parents=True)
        manifest = []
        for index, row in enumerate(rows, 1):
            if continuous:
                value = row.get('end_seconds')
                if not isinstance(value, (float, int)) or not math.isfinite(value):
                    raise ValueError(f'請填寫第 {index} 段的結束時間。')
                end = round(value * rate)
                if not start < end <= len(source):
                    raise ValueError(f'第 {index} 段的時間必須依序增加，並落在錄音長度內。')
                audio = source[start:end]
                start = end
            elif row.get('include') is True:
                rate, audio = read_wav(index)
            if row.get('include') is not True:
                continue
            text = row['text'].strip()
            if not text or len(text) > 8000 or len(audio) < rate * .35:
                raise ValueError(f'第 {index} 段的文稿為空，或錄音短於 0.35 秒。')
            if np.max(np.abs(audio)) < 32:
                raise ValueError(f'第 {index} 段幾乎沒有聲音。')
            divisor = math.gcd(rate, 44100)
            clip = resample_poly(audio, 44100//divisor, rate//divisor) if rate != 44100 else audio
            name = f'clip-{index:03d}.wav'
            with wave.open(str(stage / 'wavs' / name), 'wb') as sample:
                sample.setparams((1, 2, 44100, 0, 'NONE', 'not compressed'))
                sample.writeframes(np.rint(clip).clip(-32768, 32767).astype('<i2').tobytes())
            manifest.append({'audio': (destination / 'wavs' / name).as_posix(), 'text': text, 'duration': len(clip)/44100})
        (stage / 'manifest.jsonl').write_text(''.join(json.dumps(row, ensure_ascii=False)+'\n' for row in manifest), encoding='utf-8')
        try:
            stage.rename(destination)
        except FileExistsError:
            pass
    return describe(folder)
