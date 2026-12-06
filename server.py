"""Run the personal voice workspace on Windows using a loopback HTTP server."""

import argparse
import json
import re
import subprocess
import wave
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import recording_workflow as recordings
import voice_projects as projects


APP_DIR = Path(__file__).resolve().parent
WORKFLOW_PAGE = APP_DIR / 'index.html'
RECORDER_SCRIPT = WORKFLOW_PAGE.with_name('recorder-flow.js')
PROJECT_SCRIPT = WORKFLOW_PAGE.with_name('project-flow.js')
DEFAULT_DATASET = APP_DIR / 'voice-training-data'
LEGACY_DATASET = APP_DIR.parent / 'work' / 'voxcpm_data' / 'user_voice_clean_emotion_v1'


def is_training_wav(path):
    try:
        with wave.open(str(path), 'rb') as audio:
            return (
                audio.getframerate() == 44100
                and audio.getnchannels() == 1
                and audio.getnframes() > 0
            )
    except (OSError, EOFError, wave.Error):
        return False


def training_status(dataset):
    wavs = (dataset / 'wavs').resolve()
    wav_count = sum(is_training_wav(path) for path in wavs.glob('*.wav'))
    manifest = dataset / 'manifest.jsonl'
    status = {
        'folder_exists': dataset.is_dir(),
        'path': str(dataset),
        'wav_count': wav_count,
        'manifest_state': 'missing',
        'manifest_count': 0,
    }
    if not manifest.is_file():
        return status

    try:
        with manifest.open(encoding='utf-8-sig') as file:
            rows = [json.loads(line) for line in file if line.strip()]
        if not rows:
            raise ValueError('Empty manifest')
        for row in rows:
            audio = (dataset / row['audio']).resolve()
            if not audio.is_relative_to(wavs) or not is_training_wav(audio):
                raise ValueError('Invalid audio reference')
            if not row['text'].strip() or row.get('status') == 'needs_audio_alignment':
                raise ValueError('Transcript needs review')
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        status['manifest_state'] = 'invalid'
    else:
        status.update(manifest_state='ready', manifest_count=len(rows))
    return status


class WorkflowHandler(BaseHTTPRequestHandler):
    dataset = DEFAULT_DATASET

    def allow_local_api(self):
        port = self.server.server_port
        if self.headers.get('Host') in {f'127.0.0.1:{port}', f'localhost:{port}'}:
            return True
        self.send_error(HTTPStatus.FORBIDDEN)
        return False

    def project_from_query(self, query):
        identifier = parse_qs(query, keep_blank_values=True).get('project', [projects.DEFAULT_ID])
        try:
            if len(identifier) != 1:
                raise FileNotFoundError
            return projects.project_directory(self.dataset, identifier[0])
        except FileNotFoundError:
            self._json(HTTPStatus.NOT_FOUND, {'error': '找不到這個錄音專案。'})
            return None

    def send_recording_audio(self, directory, recording_id, index):
        path = directory / 'recordings' / recording_id / f'{index}.wav'
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        size = path.stat().st_size
        start, end = 0, size-1
        requested = self.headers.get('Range')
        if requested:
            match = re.fullmatch(r'bytes=(\d{1,12})-(\d{0,12})', requested)
            if match:
                start = int(match[1])
                end = min(end, int(match[2])) if match[2] else end
            if not match or not 0 <= start <= end < size:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header('Content-Range', f'bytes */{size}')
                self.end_headers()
                return
        remaining = end-start+1
        self.send_response(HTTPStatus.PARTIAL_CONTENT if requested else HTTPStatus.OK)
        if requested:
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Type', 'audio/wav')
        self.send_header('Content-Length', str(remaining))
        self.end_headers()
        with path.open('rb') as audio:
            audio.seek(start)
            while remaining:
                piece = audio.read(min(remaining, 512*1024))
                if not piece:
                    break
                self.wfile.write(piece)
                remaining -= len(piece)

    def do_GET(self):
        parsed = urlsplit(self.path)
        path, query = parsed.path, parsed.query
        if path.startswith('/api/'):
            if self.allow_local_api():
                self.handle_api_get(path, query)
            return
        assets = {'/': WORKFLOW_PAGE, '/index.html': WORKFLOW_PAGE,
                  '/recorder-flow.js': RECORDER_SCRIPT, '/project-flow.js': PROJECT_SCRIPT}
        if path not in assets:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        page = assets[path].read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header('Content-Type', 'text/javascript; charset=utf-8' if path.endswith('.js') else 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def handle_api_get(self, path, query):
        if path == '/api/projects':
            self._json(HTTPStatus.OK, {'projects': projects.list_projects(self.dataset)})
            return
        directory = self.project_from_query(query)
        if directory is None:
            return
        match = re.fullmatch(rf'/api/recordings/({recordings.RECORDING_ID})/audio/([1-9][0-9]{{0,2}})\.wav', path)
        if match:
            self.send_recording_audio(directory, match[1], match[2])
        elif path == '/api/project-draft':
            self._json(HTTPStatus.OK, {'draft': projects.read_draft(directory)})
        elif path == '/api/recording-latest':
            self._json(HTTPStatus.OK, {'recording': recordings.latest_recording(directory / 'recordings')})
        elif path == '/api/training-status':
            self._json(HTTPStatus.OK, training_status(self.training_directory(directory)))
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def training_directory(self, directory):
        latest = recordings.latest_recording(directory / 'recordings')
        if latest and latest['training_path']:
            return Path(latest['training_path'])
        if (directory == self.dataset == DEFAULT_DATASET
                and not (directory / 'manifest.jsonl').exists()
                and not any((directory / 'wavs').glob('*.wav'))
                and (LEGACY_DATASET / 'wavs').is_dir()):
            return LEGACY_DATASET
        return directory

    def do_POST(self):
        parsed = urlsplit(self.path)
        if not self.allow_local_api():
            return
        origin = self.headers.get('Origin')
        if origin is not None and origin != f"http://{self.headers['Host']}":
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if parsed.path == '/api/projects':
            self.handle_project_post()
            return
        directory = self.project_from_query(parsed.query)
        if directory is None:
            return
        if parsed.path == '/api/project-draft':
            self.handle_project_post(directory)
            return
        match = re.fullmatch(rf'/api/recordings/({recordings.RECORDING_ID})/(prepare|open)', parsed.path)
        if parsed.path == '/api/recordings' or match:
            self.handle_recording_post(directory, match)
            return
        if parsed.path != '/api/open-training-folder':
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if self.headers.get('X-Voice-Workflow') != 'open-folder':
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        folder = self.training_directory(directory)
        try:
            (folder / 'wavs').mkdir(parents=True, exist_ok=True)
            target = folder / 'wavs' if folder == LEGACY_DATASET else folder
            subprocess.Popen(['explorer.exe', str(target)])
        except OSError:
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {
                'ok': False, 'error': '無法開啟訓練資料夾', 'path': str(folder),
            })
            return
        self._json(HTTPStatus.OK, {'ok': True, 'path': str(folder)})

    def handle_project_post(self, directory=None):
        if self.headers.get('X-Voice-Workflow') != 'project':
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 150_000:
                raise ValueError('專案資料為空或超過大小限制。')
            data = json.loads(self.rfile.read(size))
            if directory is None:
                result = {'project': projects.create_project(self.dataset, data)}
            else:
                result = {'draft': projects.save_draft(directory, data)}
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            message = str(exc) if re.search(r'[\u4e00-\u9fff]', str(exc)) else '專案資料格式不正確。'
            self._json(HTTPStatus.BAD_REQUEST, {'error': message})
        except OSError:
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': '無法儲存專案或稿件。'})
        else:
            self._json(HTTPStatus.OK, result)

    def handle_recording_post(self, directory, match):
        if self.headers.get('X-Voice-Workflow') != 'recording':
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        try:
            root = directory / 'recordings'
            if match and match[2] == 'open':
                info = recordings.describe(root / match[1])
                subprocess.Popen(['explorer.exe', info['training_path'] or info['folder']])
            else:
                maximum = 200_000 if match else 100_000_000
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= maximum:
                    raise ValueError('錄音資料為空或超出本機儲存限制。')
                body = self.rfile.read(size)
                if match:
                    info = recordings.prepare_recording(root / match[1], json.loads(body))
                else:
                    info = recordings.save_recording(root, self.headers.get('Content-Type', ''), body)
        except (ValueError, TypeError, KeyError, AttributeError, EOFError, wave.Error) as exc:
            message = str(exc) if re.search(r'[\u4e00-\u9fff]', str(exc)) else '錄音格式或段落資料有誤。'
            self._json(HTTPStatus.BAD_REQUEST, {'error': message})
        except FileNotFoundError:
            self._json(HTTPStatus.NOT_FOUND, {'error': '找不到這次錄音。'})
        except (OSError, ImportError):
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': '本機無法完成錄音儲存或音檔整理。'})
        else:
            self._json(HTTPStatus.OK, {'recording': info})

    def _json(self, status, payload):
        content = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', default=8765, type=int, help='local HTTP port')
    parser.add_argument('--data-dir', type=Path, default=DEFAULT_DATASET,
                        help='local directory for project drafts, recordings and training datasets')
    options = parser.parse_args()
    WorkflowHandler.dataset = options.data_dir.resolve()
    with ThreadingHTTPServer(('127.0.0.1', options.port), WorkflowHandler) as server:
        print(f'Voice workflow available at http://127.0.0.1:{server.server_port}/', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
