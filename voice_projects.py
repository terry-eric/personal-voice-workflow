import json
import re
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock


DEFAULT_ID = 'default'
DEFAULT_NAME = '原專案'
PROJECT_ID = re.compile(r'[0-9a-f]{32}')
_create_lock = Lock()


def project_directory(dataset, identifier):
    if identifier == DEFAULT_ID:
        return dataset
    if not PROJECT_ID.fullmatch(identifier):
        raise FileNotFoundError(identifier)
    base = (dataset / 'projects').resolve()
    directory = (base / identifier).resolve()
    if directory.parent != base or not (directory / 'project.json').is_file():
        raise FileNotFoundError(identifier)
    return directory


def list_projects(dataset):
    projects = [{'id': DEFAULT_ID, 'name': DEFAULT_NAME}]
    for file in (dataset / 'projects').glob('*/project.json'):
        if not PROJECT_ID.fullmatch(file.parent.name):
            continue
        try:
            data = json.loads(file.read_text(encoding='utf-8'))
            if data['id'] == file.parent.name and data['name'].strip():
                projects.append(data)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return sorted(projects, key=lambda item: item.get('created', ''))


def write_json(path, data):
    handle = NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False)
    temporary = Path(handle.name)
    try:
        with handle as file:
            json.dump(data, file, ensure_ascii=False)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def create_project(dataset, data):
    identifier, name = data['id'], data['name'].strip()
    if not PROJECT_ID.fullmatch(identifier):
        raise ValueError('專案識別碼不正確。')
    if not 0 < len(name) <= 60 or any(ord(char) < 32 for char in name):
        raise ValueError('請輸入 1 至 60 個字的專案名稱。')
    directory = dataset / 'projects' / identifier
    with _create_lock:
        for project in list_projects(dataset):
            if project['id'] == identifier and project['name'] == name:
                return project
            if project['id'] == identifier or project['name'].casefold() == name.casefold():
                raise ValueError('已有同名專案，請切換到該專案或另取名稱。')
        directory.mkdir(parents=True, exist_ok=True)
        project = {'id': identifier, 'name': name, 'created': datetime.now(timezone.utc).isoformat()}
        write_json(directory / 'project.json', project)
    return project


def read_draft(directory):
    draft = directory / 'draft.json'
    return json.loads(draft.read_text(encoding='utf-8')) if draft.is_file() else None


def save_draft(directory, draft):
    limits = {'text': 16000, 'imported_transcript': 16000, 'prompt': 1300, 'scene_label': 140, 'length_label': 50,
              'scene': 80, 'emotion': 30, 'length': 12}
    cleaned = {}
    for key, maximum in limits.items():
        text = draft.get(key, '')
        if not isinstance(text, str) or len(text) > maximum:
            raise ValueError('稿件太長或格式不正確。')
        cleaned[key] = text
    scenes = draft.get('custom_scenes', [])
    if not isinstance(scenes, list) or len(scenes) > 30 or any(not isinstance(name, str) or not 0 < len(name) <= 80 for name in scenes):
        raise ValueError('自訂情境超出上限或格式不正確。')
    cleaned['custom_scenes'] = scenes
    segments = draft.get('segments', [])
    if (not isinstance(segments, list) or len(segments) > 500
            or any(not isinstance(segment, str) for segment in segments)
            or sum(map(len, segments)) > 16000):
        raise ValueError('切句稿件超出上限或格式不正確。')
    cleaned['segments'] = segments
    directory.mkdir(parents=True, exist_ok=True)
    write_json(directory / 'draft.json', cleaned)
    return cleaned
