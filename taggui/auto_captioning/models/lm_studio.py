"""Captioning with a model running in LM Studio (including LM Studio Bionic).

LM Studio runs GGUF/MLX models with llama.cpp and exposes them through its
"Local API server". TagGUI Plus sends each image and the prompt to that server
instead of loading a model itself, so any image-capable model the user runs in
LM Studio can be used for captioning.

Only LM Studio's native REST API (`/api/v1/...`) is used, because it can list
which models accept images, turn a model's "thinking" off, unload models, and
stream progress events (which lets a cancel request stop generation at once).
"""
import base64
import http.client
import io
import json
import re
import socket
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from PIL import Image as PilImage

from auto_captioning.auto_captioning_model import (AutoCaptioningModel,
                                                   release_memory)
from utils.enums import CaptionDestination
from utils.image import Image
from utils.lm_studio_token import get_saved_token
from utils.settings import DEFAULT_SETTINGS, get_settings

# Model IDs in the Model dropdown that start with this prefix are run in LM
# Studio. The rest of the ID is the model key reported by LM Studio.
MODEL_ID_PREFIX = 'LM Studio: '
# Images are scaled down so their longest side is at most this many pixels
# before being sent. Vision models resize images to far fewer pixels anyway,
# and this keeps requests for very large images small and fast.
MAX_IMAGE_SIDE = 2048
# Seconds to wait for the server to accept a connection or answer a short
# request (listing or unloading models).
SHORT_TIMEOUT = 10


class LmStudioError(Exception):
    pass


def is_unreachable_error(error: LmStudioError) -> bool:
    """Whether LM Studio could not be reached at all (for example because it
    was closed), as opposed to answering with an error."""
    cause = error.__cause__
    return (isinstance(cause, OSError)
            and not isinstance(cause, urllib.error.HTTPError))


def is_lm_studio_model_id(model_id: str) -> bool:
    return model_id.strip().lower().startswith(MODEL_ID_PREFIX.strip().lower())


def get_model_key(model_id: str) -> str:
    return model_id.strip()[len(MODEL_ID_PREFIX.strip()):].strip()


def get_server_settings() -> dict:
    settings = get_settings()
    return {
        'enabled': settings.value(
            'lm_studio_enabled',
            defaultValue=DEFAULT_SETTINGS['lm_studio_enabled'], type=bool),
        'server_url': settings.value(
            'lm_studio_server_url',
            defaultValue=DEFAULT_SETTINGS['lm_studio_server_url'], type=str),
        'api_token': get_saved_token(),
        'auto_unload': settings.value(
            'lm_studio_auto_unload',
            defaultValue=DEFAULT_SETTINGS['lm_studio_auto_unload'], type=bool),
    }


def normalize_server_url(server_url: str) -> str:
    """Return the server's root address (e.g. `http://127.0.0.1:1234`).

    Users may paste the OpenAI-compatible base URL shown in LM Studio (ending
    in `/v1`), leave out `http://`, or add a trailing slash; all of these are
    accepted.
    """
    server_url = server_url.strip() or DEFAULT_SETTINGS['lm_studio_server_url']
    if '://' not in server_url:
        server_url = f'http://{server_url}'
    server_url = server_url.rstrip('/')
    for suffix in ('/api/v1', '/api/v0', '/v1'):
        if server_url.lower().endswith(suffix):
            server_url = server_url[:-len(suffix)]
            break
    return server_url.rstrip('/')


class LmStudioClient:
    def __init__(self, server_url: str, api_token: str = ''):
        self.server_url = normalize_server_url(server_url)
        self.api_token = api_token.strip()

    def get_headers(self) -> dict:
        headers = {'Content-Type': 'application/json'}
        if self.api_token:
            headers['Authorization'] = f'Bearer {self.api_token}'
        return headers

    def describe_connection_error(self, error: Exception) -> str:
        if isinstance(error, urllib.error.HTTPError):
            if error.code in (401, 403):
                return (f'LM Studio at {self.server_url} refused the request '
                        f'(HTTP {error.code}). If LM Studio requires an API '
                        f'token, enter it in TagGUI Plus\'s settings.')
            detail = ''
            try:
                body = json.loads(error.read().decode('utf-8'))
                detail = body.get('error', {}).get('message', '') or ''
            except Exception:
                pass
            message = f'LM Studio returned an error (HTTP {error.code})'
            return f'{message}: {detail}' if detail else f'{message}.'
        return (f'Could not connect to LM Studio at {self.server_url}. Make '
                f'sure LM Studio is open and its "Local API server" is '
                f'running, and that the server address in TagGUI Plus\'s '
                f'settings matches the one shown in LM Studio. ({error})')

    def request_json(self, method: str, path: str, body: dict | None = None,
                     timeout: float = SHORT_TIMEOUT) -> dict:
        data = json.dumps(body).encode('utf-8') if body is not None else None
        request = urllib.request.Request(
            f'{self.server_url}{path}', data=data, method=method,
            headers=self.get_headers())
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode('utf-8') or '{}')
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise LmStudioError(self.describe_connection_error(error)) from error

    def list_models(self, timeout: float = SHORT_TIMEOUT) -> list[dict]:
        return self.request_json('GET', '/api/v1/models',
                                 timeout=timeout).get('models', [])

    def list_vision_model_keys(self, timeout: float = SHORT_TIMEOUT
                               ) -> list[str]:
        keys = []
        for model in self.list_models(timeout):
            if model.get('type', 'llm') != 'llm':
                continue
            capabilities = model.get('capabilities') or {}
            if not capabilities.get('vision', False):
                continue
            key = model.get('key')
            if key:
                keys.append(key)
        return sorted(set(keys), key=str.lower)

    def unload_all_models(self, timeout: float = SHORT_TIMEOUT) -> list[str]:
        """Unload every loaded language model and return the unloaded instance
        IDs."""
        unloaded_instance_ids = []
        for model in self.list_models(timeout):
            if model.get('type', 'llm') != 'llm':
                continue
            for instance in model.get('loaded_instances') or []:
                instance_id = instance.get('id')
                if not instance_id:
                    continue
                self.request_json('POST', '/api/v1/models/unload',
                                  {'instance_id': instance_id},
                                  timeout=timeout)
                unloaded_instance_ids.append(instance_id)
        return unloaded_instance_ids

    def stream_chat(self, payload: dict, is_canceled, on_event):
        """POST a streaming chat request and call `on_event(event_type, data)`
        for every server-sent event. Returns the final `chat.end` result, or
        `None` if `is_canceled()` became true (the connection is then closed,
        which makes LM Studio stop generating)."""
        parsed_url = urllib.parse.urlsplit(self.server_url)
        connection_class = (http.client.HTTPSConnection
                            if parsed_url.scheme == 'https'
                            else http.client.HTTPConnection)
        connection = connection_class(parsed_url.hostname, parsed_url.port,
                                      timeout=SHORT_TIMEOUT)
        path = f'{parsed_url.path}/api/v1/chat'
        finished = threading.Event()

        def watch_for_cancel():
            # Reading the stream blocks while the model loads or processes the
            # image, so close the socket from here when the user cancels.
            while not finished.wait(0.2):
                if is_canceled():
                    try:
                        if connection.sock is not None:
                            connection.sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    return

        try:
            try:
                connection.request('POST', path,
                                   body=json.dumps(payload).encode('utf-8'),
                                   headers=self.get_headers())
                # Loading a large model or reading a large image can take
                # minutes, so only the connection itself uses a timeout.
                connection.sock.settimeout(None)
                watcher = threading.Thread(target=watch_for_cancel,
                                           daemon=True)
                watcher.start()
                response = connection.getresponse()
            except OSError as error:
                if is_canceled():
                    return None
                raise LmStudioError(
                    self.describe_connection_error(error)) from error
            if response.status != 200:
                raise LmStudioError(self.describe_connection_error(
                    urllib.error.HTTPError(
                        self.server_url, response.status, response.reason,
                        response.headers, response)))
            event_type = None
            result = None
            try:
                for raw_line in response:
                    line = raw_line.decode('utf-8').rstrip('\r\n')
                    if line.startswith('event:'):
                        event_type = line[len('event:'):].strip()
                    elif line.startswith('data:'):
                        data = json.loads(line[len('data:'):].strip())
                        event_type = data.get('type', event_type)
                        if event_type == 'error':
                            error = data.get('error') or {}
                            raise LmStudioError(
                                'LM Studio returned an error: '
                                f'{error.get("message", data)}')
                        if event_type == 'chat.end':
                            result = data.get('result') or {}
                        on_event(event_type, data)
                    if is_canceled():
                        return None
            except (OSError, http.client.HTTPException, ValueError) as error:
                if is_canceled():
                    return None
                raise LmStudioError(
                    f'The connection to LM Studio was interrupted. LM Studio '
                    f'may have been closed or its "Local API server" '
                    f'stopped. ({error})'
                ) from error
            if is_canceled():
                return None
            if result is None:
                raise LmStudioError(
                    'The connection to LM Studio ended before the caption '
                    'was finished. LM Studio may have been closed or its '
                    '"Local API server" stopped.')
            return result
        finally:
            finished.set()
            connection.close()


def unload_lm_studio_models_before_local_model(thread_parent) -> None:
    """Free LM Studio's GPU memory before TagGUI Plus loads one of its own
    models, if TagGUI Plus used LM Studio earlier in this session."""
    unload_thread = getattr(thread_parent, 'lm_studio_unload_thread', None)
    if unload_thread is not None and unload_thread.is_alive():
        # "Unload model" is still freeing LM Studio's memory.
        print('Waiting for LM Studio to finish unloading its models...')
        unload_thread.join()
    if not getattr(thread_parent, 'lm_studio_was_used', False):
        return
    server_settings = get_server_settings()
    if not server_settings['auto_unload']:
        return
    client = LmStudioClient(server_settings['server_url'],
                            server_settings['api_token'])
    print('Unloading models in LM Studio to free up memory...')
    try:
        unloaded_instance_ids = client.unload_all_models()
    except LmStudioError as error:
        print(f'Could not unload the models in LM Studio: {error}')
        if is_unreachable_error(error):
            # LM Studio was most likely closed, which frees its memory, so
            # don't keep trying (and waiting) on every later run.
            thread_parent.lm_studio_was_used = False
        return
    thread_parent.lm_studio_was_used = False
    if unloaded_instance_ids:
        print(f'Unloaded {", ".join(unloaded_instance_ids)} in LM Studio.')


def strip_reasoning(text: str) -> str:
    # Some models write their reasoning inline instead of in a separate
    # reasoning block. Remove it, including an unfinished block when the token
    # limit was reached while the model was still thinking.
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL)
    text = re.sub(r'<think>.*', '', text, flags=re.DOTALL)
    if '</think>' in text:
        text = text.split('</think>', 1)[1]
    return text.strip()


class LmStudioModel(AutoCaptioningModel):
    def __init__(self, captioning_thread_, caption_settings: dict):
        super().__init__(captioning_thread_, caption_settings)
        self.model_key = get_model_key(self.model_id)
        server_settings = get_server_settings()
        self.client = LmStudioClient(server_settings['server_url'],
                                     server_settings['api_token'])
        self.reasoning_setting: str | None = None
        self.ignore_system_prompt = caption_settings.get(
            'ignore_system_prompt', False)

    def get_device_warning(self) -> str | None:
        return None

    @staticmethod
    def get_default_prompt() -> str:
        return 'Describe this image in detail.'

    def get_error_message(self) -> str | None:
        if not self.model_key:
            return ('Choose a model after "LM Studio:" in the Model '
                    'dropdown.')
        return None

    def load_processor_and_model(self):
        self.thread.clear_console_text_edit_requested.emit()
        # LM Studio and TagGUI Plus share the same GPU, so free any model
        # TagGUI Plus itself still has loaded.
        if self.thread_parent.model is not None:
            print(f'Unloading {self.thread_parent.model_id} from TagGUI Plus '
                  f'to free up memory for LM Studio...')
            self.thread_parent.processor = None
            self.thread_parent.model = None
            self.thread_parent.model_id = None
            self.thread_parent.model_device_type = None
            self.thread_parent.is_model_loaded_in_4_bit = None
            self.thread_parent.processor_cache_key = None
            release_memory()
        print(f'Connecting to LM Studio at {self.client.server_url}...')
        models = self.client.list_models()
        model = next((model for model in models
                      if model.get('key') == self.model_key), None)
        if model is None:
            raise LmStudioError(
                f'LM Studio does not have a model called "{self.model_key}". '
                f'Open the Model dropdown to see the models LM Studio has '
                f'available.')
        capabilities = model.get('capabilities') or {}
        if not capabilities.get('vision', False):
            print(f'Warning: LM Studio reports that {self.model_key} cannot '
                  f'read images.')
        reasoning = capabilities.get('reasoning') or {}
        if 'off' in (reasoning.get('allowed_options') or []):
            # Captions don't benefit much from "thinking", which would make
            # every caption many times slower.
            self.reasoning_setting = 'off'
        self.thread_parent.lm_studio_was_used = True

    def get_captioning_message(self, are_multiple_images_selected: bool,
                               captioning_start_datetime: datetime) -> str:
        message = f'Captioning with {self.model_key} in LM Studio...'
        if are_multiple_images_selected:
            start_time = self.get_captioning_start_datetime_string(
                captioning_start_datetime)
            message = f'{message} (start time: {start_time})'
        return message

    def get_model_inputs(self, image_prompt: str, image: Image) -> dict:
        pil_image = self.load_image(image)
        if max(pil_image.size) > MAX_IMAGE_SIDE:
            pil_image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE),
                                PilImage.Resampling.LANCZOS)
        buffer = io.BytesIO()
        pil_image.save(buffer, format='JPEG', quality=95)
        encoded_image = base64.b64encode(buffer.getvalue()).decode('ascii')
        text = image_prompt or self.get_default_prompt()
        if self.caption_start.strip():
            text = (f'{text}\n\nStart your answer with exactly: '
                    f'{self.caption_start.strip()}')
        return {'image_data_url': f'data:image/jpeg;base64,{encoded_image}',
                'text': text}

    def get_payload(self, model_inputs: dict) -> dict:
        parameters = self.generation_parameters
        payload = {
            'model': self.model_key,
            'input': [
                {'type': 'image', 'data_url': model_inputs['image_data_url']},
                {'type': 'text', 'content': model_inputs['text']},
            ],
            'stream': True,
            'store': False,
            'max_output_tokens': parameters['max_new_tokens'],
            'repeat_penalty': parameters['repetition_penalty'],
        }
        if parameters['do_sample']:
            payload['temperature'] = min(parameters['temperature'], 1.0)
            payload['top_p'] = parameters['top_p']
            if parameters['top_k'] > 0:
                payload['top_k'] = parameters['top_k']
        else:
            payload['temperature'] = 0
        if self.reasoning_setting:
            payload['reasoning'] = self.reasoning_setting
        if self.ignore_system_prompt:
            # Without this, LM Studio uses the system prompt set for the
            # model in LM Studio.
            payload['system_prompt'] = ''
        return payload

    def on_stream_event(self, event_type: str, data: dict):
        if event_type == 'model_load.start':
            print(f'Loading {self.model_key} in LM Studio...')
        elif event_type == 'model_load.progress':
            print('\x1b[A', end='')
            print(f'Loading {self.model_key} in LM Studio... '
                  f'{data.get("progress", 0):.0%}')
        elif event_type == 'model_load.end':
            print(f'Loaded the model in '
                  f'{data.get("load_time_seconds", 0):.1f} s.')

    def generate_caption(self, model_inputs: dict,
                         image_prompt: str) -> tuple[str, str]:
        result = self.client.stream_chat(
            self.get_payload(model_inputs),
            lambda: self.thread.is_canceled, self.on_stream_event)
        if result is None:
            return '', ''
        messages = [item.get('content', '') for item in result.get('output', [])
                    if item.get('type') == 'message']
        generated_text = strip_reasoning(''.join(messages))
        if not generated_text:
            stats = result.get('stats') or {}
            if stats.get('reasoning_output_tokens'):
                print('Warning: the model used up the "Maximum tokens" limit '
                      'while thinking, so no caption was written. Raise '
                      '"Maximum tokens" in the advanced settings or turn '
                      'thinking off for this model in LM Studio.')
        caption_start = self.caption_start.strip()
        if caption_start and not generated_text.startswith(caption_start):
            caption = f'{caption_start} {generated_text}'.strip()
        else:
            caption = generated_text
        if (self.remove_tag_separators
                and self.caption_destination == CaptionDestination.TAGS):
            caption = caption.replace(self.thread.tag_separator, ' ')
        return caption, caption
