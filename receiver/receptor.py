#!/usr/bin/env python3
"""receptor.py — recebe avisos do painel Comunicador (C#) via TCP/JSON.

Roda em segundo plano (pensado para pythonw.exe, sem console), aceita
conexões concorrentes de vários painéis ao mesmo tempo, responde a
descoberta UDP e mostra os avisos numa janela simples do Tkinter.

Uso normal (produção):
    pythonw.exe receptor.py

Uso em teste automatizado (sem GUI, respostas simuladas):
    python receptor.py --test-mode --port 0 --udp-port 0 --config-dir <tmp>
"""

from __future__ import annotations

import argparse
import base64
import re
import hashlib
import ctypes
import io
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import ntpath
import os
import queue
import shlex
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zlib
import webbrowser
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import protocolo
from protocolo import ErrorCode, MessageType, ProtocolError

APP_NAME = "Comunicador Receptor"
RECEIVER_VERSION = "2.5.36"
REPLY_WAIT_SECONDS = 300
PANEL_RESCAN_SECONDS = 60
DEFAULT_PANEL_PORT = 57933
NO_REPLY_AUTO_CLOSE_SECONDS = 20
SUPABASE_URL = "https://yofxuiajeyxeacophgdy.supabase.co"
SUPABASE_KEY = "sb_publishable_9vE6ehPLNhoByGInnUAlug_Ndd_fTam"
CLOUD_POLL_SECONDS = 5
MAX_REMOTE_COMMAND_LENGTH = 500
MAX_REMOTE_RESULT_LENGTH = 950
MAX_REMOTE_COMMAND_SECONDS = 300
AUDIO_CONTROL_ZLIB = "eNrtWltv2zgWfvev4Hq6sIxGGvluJ21nHF8KzzQXxEkLbDcoaJFKuJVFLyU7MTp9ml8y2Id92j+wr/lje0hKtiVLieu2WCywRhBLIs/huXz8eEj5BzS+xYISNFmi8JaiGfaph7BP1F0QwhX2uE+RoA5lCyosdDH3A8R81cGZC0H9EM0DKlBAg4Bx3yr8gAY+mXEGDdSfT6nAITz/ccE9uJF9lSzhDtz6IQze44Ki7pwwjrrno8BC75hP+F0AfWiAfB6Cytl84rHgFmyTfZDLBXJusX/D/Btt6zII6RQR6uK5JwfWFhyhc+4xZ9njvstu0BQvEWGuSwWonNDwjlJ/NZqgHsXgxQEKOHIx8+YChofwQMuMC2lpyPVgoB5iUXg2EIKLriP9OxcU1FLfoeglKo1DPisVnp0LfgNKglQj88BxTxoVMn9OS4X3cBlwj14fHp7Nw9k8HPgOJ9K3l+iU3plnk79RJ0Rj5aR1Se9D6+py2I57Gc9c7AW0XOgSYl4uZxSp/33qMp9J49DPpcI8kPq0iqPEndXjnkeVF4H1mvpUMCfVA7Iesim1RpAwwWdjKhbMocFRoaAS40ishPDleDgIIKHTuc8cTCA4Mq2FTwUEH/ByOprKUB6g13NGjOJxrz+wa52GOWhUh2a92eqZ7UGtb/bqjVan2qk0O9VBsXytpGeCLXBIoyH6VBowiPDFRU89/YQ+F3KG6nYazWa9XzU7zUrdrA9rDbPbqjfN/qDdP27WmpXWoFksHyDloYsdKiNoSDWbD6zV3SgYXfkffX7np+xjcQ80Shup+ulYyM+CM4JkqwpSPGkCQ84c1+N3B1KXiiw9QHwexgrX6QK8qzyUj5JKX9Owr2dCQnVKswDEJRRH6jK1yQbj/QkWwS32uoFx5U+xj28oUWF5c/5uHIryNVgrJGwY2UXxBb1hAC8R23fKQ+YCbqRrPex5E+x8NCDi5yHMdo/BpElruPLFvjpykWIf91vdyvHAhP9ds17vH5vtWqdl9nqNWqdaa7eOG4Pvg5R1YrOQAmnocZiHhgyszJ8j79IRGcF0VXkGVqP3j2Qh1/9+s9m0m7WhWWm0W2Z9UK+Z7cqwYh536u1B227VoO37+J/ltWRX2dsAClUGIibBpfz3gl54rwyR2cW6p+RiLPAUeDwXrmuDVHy4plcmbUnH82xGgdv5jIpwCawuqAoudmDWBVF0E83gnbpjmbNyRHaYQ1Lpah5lKBlLRlihQPHDUzltt5ukTenEbDtuFTANxNcmdtV0yARXyIQ4bqfzrXOaCMv+gIZe3TCN6Fj3r3SJPtJlhsxb7M01aFJ91wreYsEw6F3IrmkV40dVxA8fVQHhm7LQSOUGcjx3wjd4CWYY+utX8Mwa07/PgZ0Y9lIhDZRAwoZPKFp21YRwpyEjR/EjGamZvP/8+HiD+xl0Z2H+aLFzn9D7IaMeOXPdgIaGDRCNV/1bwBhaQJmV6NFe94jmZggly8qivudpdBpFWIFqVYt4XlGKrExQtQSIUOErfzas6UGRJoy8+OfAv9HrD6u9dtVs1ysDs94A+Hda1app94atut1qV6ud7reGf7wgvVV1bxb+4+VP1oGwFvdkPUvV+rVcrVjRCpa/7u0hLOcddIdSf4fpB/PgBMuBtB9v6IJ6BtQQOESevF7RrwOGQMp2kR+DZZDEp7Xk81nLxkBZjllpVYhZdzvUxK5NTNqsEbduO9WJ08kuHDf3A08WjW672eq4DdtsN2xs1iuOa3acFhBozXarHRv+nPY3p80NA3NY84TdD7mY4vDLCrIoxK4SzS3y9tE84dyTe68nxrigwf6jZABrf4MjM+Nt4urBlN1nBAaYRi73IHwOeyNOvjI4el8tyMaoPpvOpxkeft3IkfqZEs0qJOTm/4QTupfaKQhmmPztleoMqMVPL8lfHv5A1iDrZXuvcuB72rBTPTFe7epWG7ovsiLe82XoXS1WLGAT5rFwuYeDCynspWrR1KIeyQwF7MSItzzFU2qkticp0kuV1yqKawe0jLVdpdsHUR0NNxsOh2K5ul6PIT+pnKCXyKd3qapLVVpRi14hcL3hVBt1ahK34ph16hKzbVdts9kilXoTw7pBbblCzJRcpY4+H22Nmkh6slmZbyXK2RVm0xiJ3AMzBQ3nUDlFCbRgXl3ysQr8lc8MJWepVRb99BMqGgGdIp9PabkYl2jxx2U+1BBSZWYFFlmwIbS+WovGZlzo8zVYHfVxlhHlJhKK8ZI4T4rg8gZKHWMLGOnjldVxI1y+RMZWe1mmLfPgyNgJIdvHL87qMpmGtSFWxvkOQLOiU7iW385j4j5pyIYxqzNYAOXc8462+kURjLqNSG5HDZ0Ny/MOkTbM10ohhdGVpbe4G20jUk6DSn4cHDq3yOidnQzuHTpTEVCFWLrjGkbMRUbs7J+0E+V8bK1N29a5qnWPNhJgJXaj6VI4/kggvtAhfYU85tMgYoPNBiNDUB5Y600sCNhH8PUitoE9f17e6r+d8M2ka9ZLmK/PfXRetk7bHoPW4yNuQEjuKSO6Xac5UZelPypAVpcQw2DoOaqU4V/RQkX4SiwAkb3w2JA0+XIDrcBP6P15t3/x8PvZdREdomKxnDPi58ynO/BQHK4MDdtPIm7VrinASINtaegp9W/nU0RYMOMBC9mCQ7xQgB/+RTDC8t6SHuhwWr/AZDKKf/WLB5GyS94VAi+NtH95lJyP/Q1W2Zeb1zywE0GPqRxRARwEJ1T8n6y/EeNI2tMhBcaooN9+iwKMXkUiKLwV/E6RUFfcqHdqK041iqcP/wbnAIg8gUvmLx7+8BjhFroKKMLq5Vv0MsEqZpjxFPNERplxsHIpKIt+sqlnL9pJbJ/RTN0ofG0+V9jaOggw8glTln4xgcsKWnO4unqBavoKWDwaz8oo1GWRrGvv/XlKa8/VEDFTcawJB6jn4Q+V10BOTsgUJvgwl3yPduC+/bn0f4HD9AGVyjGU/I6sHlIkJudi1AR5t+VkjG9foYptPzEX9QASzBRRGFtyYAhbGhtRKZ2Yd/8tvowneB5DPl0UZuLpaYqMX+0kdle7ndtuQzd6oaN/cqDRsN0pIpXECyb1bqlai48jrL8Ad0a7rQ1dWfyYPO6NuqtMJVvKjxulyUb3sR45O41x96NEjpuwN5MgdpguetBM6ZhaYgTjuKqZYSIe/sE1rcQ2QZH35+JX1jAZPPL1c/9zofRzoaBCrJ4Ed0xtQ55Rf3EIe5Gr01Gv2z+7+NC96o/OPnR7l6Oz0/IGWEselPkl+UIk/ROH68NDvUk9QhNB8ccNa0uKf3PFotLpPSDkOseQt903V4MszTpleZojQttHc/w7mk8Ro5W6D/+EPG8sKoQGDvdvYWEh2CqtQxxt7XTM3gkWUlP/pAUZpSH2bqES5uqUH1ZDYECt7RCVADXPPlgrtrROaBDgm+g0iN6zEFUgf/8BsyNjfg=="


def remote_command_is_fresh(expires_at):
    try:
        expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        return expiry.tzinfo is not None and now <= expiry <= now + timedelta(minutes=6)
    except (AttributeError, TypeError, ValueError):
        return False


def remote_command_cancel_path(request_id):
    try:
        request_id = uuid.UUID(str(request_id)).hex
    except (ValueError, TypeError, AttributeError):
        return None
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return base / "Comunicador" / "RemoteCmdCancel" / f"{request_id}.cancel"


def request_remote_command_cancel(request_id):
    path = remote_command_cancel_path(request_id)
    if path is None:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(datetime.now(timezone.utc).isoformat(), encoding="ascii")
        return True
    except OSError:
        logging.exception("Não foi possível registrar o cancelamento do comando remoto.")
        return False


def remote_command_cancel_requested(request_id):
    path = remote_command_cancel_path(request_id)
    if path is None:
        return False
    try:
        if datetime.now(timezone.utc).timestamp() - path.stat().st_mtime <= 300:
            return True
        path.unlink(missing_ok=True)
    except FileNotFoundError:
        pass
    except OSError:
        logging.debug("Não foi possível verificar o marcador de cancelamento remoto.", exc_info=True)
    return False


def clear_remote_command_cancel(request_id):
    path = remote_command_cancel_path(request_id)
    if path is not None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def parse_audio_command(command):
    """Commands built into the terminal; everything else goes to ordinary CMD."""
    text = command.strip().lower()
    if text == "audio devices":
        return "list", "", None
    match = re.fullmatch(r"audio select\s+(\d+)", text)
    if match:
        number = int(match.group(1))
        return ("select", str(number), None) if 1 <= number <= 50 else (None, None, "Escolha um dispositivo entre 1 e 50.")
    match = re.fullmatch(r"volume\s+(\d+)", text)
    if match:
        number = int(match.group(1))
        return ("volume", str(number), None) if number <= 100 else (None, None, "Volume deve estar entre 0 e 100.")
    if text.startswith("audio ") or text.startswith("volume "):
        return None, None, "Use audio devices, audio select N ou volume N."
    return None, None, None


def parse_browser_start(command: str):
    """Recognize `start \"\" <browser> [--new-window] <http(s)-url>`."""
    try:
        parts = shlex.split(command, posix=False)
    except ValueError:
        return None
    if len(parts) < 4 or parts[0].casefold() != "start" or parts[1].strip('"'):
        return None

    browser_path = parts[2].strip('"')
    browser_id = ntpath.basename(browser_path).casefold()
    browsers = {
        "msedge": ("msedge.exe", "Microsoft Edge"),
        "msedge.exe": ("msedge.exe", "Microsoft Edge"),
        "chrome": ("chrome.exe", "Google Chrome"),
        "chrome.exe": ("chrome.exe", "Google Chrome"),
        "firefox": ("firefox.exe", "Mozilla Firefox"),
        "firefox.exe": ("firefox.exe", "Mozilla Firefox"),
    }
    browser = browsers.get(browser_id)
    if browser is None:
        return None

    arguments = [part.strip('"') for part in parts[3:]]
    if len(arguments) == 2 and arguments[0].casefold() in {
        "--new-window", "-new-window", "--new-tab", "-new-tab",
    }:
        arguments = arguments[1:]
    if len(arguments) != 1:
        return None

    url = arguments[0]
    parsed_url = urllib.parse.urlsplit(url)
    if parsed_url.scheme.casefold() not in {"http", "https"} or not parsed_url.netloc:
        return None
    return browser[0], browser[1], browser_path, url


def _find_browser_executable(executable_name: str, requested_path: str) -> Optional[str]:
    if ntpath.dirname(requested_path):
        return requested_path if os.path.isfile(requested_path) else None

    found = shutil.which(executable_name)
    if found:
        return found

    if os.name == "nt":
        import winreg

        registry_path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{executable_name}"
        views = [0]
        for view_name in ("KEY_WOW64_64KEY", "KEY_WOW64_32KEY"):
            view = getattr(winreg, view_name, 0)
            if view and view not in views:
                views.append(view)
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for view in views:
                try:
                    with winreg.OpenKey(hive, registry_path, 0, winreg.KEY_READ | view) as key:
                        registered_path, _ = winreg.QueryValueEx(key, None)
                    if os.path.isfile(registered_path):
                        return registered_path
                except OSError:
                    continue

    relative_paths = {
        "msedge.exe": (r"Microsoft\Edge\Application\msedge.exe",),
        "chrome.exe": (r"Google\Chrome\Application\chrome.exe",),
        "firefox.exe": (r"Mozilla Firefox\firefox.exe", r"Programs\Mozilla Firefox\firefox.exe"),
    }.get(executable_name, ())
    roots = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
             os.environ.get("LOCALAPPDATA")]
    for root in filter(None, roots):
        for relative_path in relative_paths:
            candidate = os.path.join(root, relative_path)
            if os.path.isfile(candidate):
                return candidate
    return None


def _open_browser_start(request) -> str:
    executable_name, browser_name, requested_path, url = request
    executable = _find_browser_executable(executable_name, requested_path)
    if executable is None:
        return f"Navegador não encontrado nesta sessão: {browser_name}."
    if os.name != "nt":
        return "A abertura remota de navegadores está disponível somente no Windows."

    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell_execute = shell32.ShellExecuteW
        shell_execute.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
                                  ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_int)
        shell_execute.restype = ctypes.c_void_p
        result = shell_execute(None, "open", executable, subprocess.list2cmdline([url]), None, 1)
        result_code = int(result or 0)
        if result_code <= 32:
            reason = {2: "arquivo não encontrado", 3: "pasta não encontrada",
                      5: "acesso negado nesta sessão", 31: "não foi possível abrir o navegador"}
            return f"Falha ao abrir {browser_name}: {reason.get(result_code, f'erro do Windows {result_code}')} (código {result_code})."
        return f"Código de saída: 0\nURL aberta no {browser_name}."
    except (OSError, AttributeError, TypeError, ValueError) as exc:
        return f"Falha ao abrir {browser_name}: {exc}"


def executar_cmd_local(command, request_id=None):
    """Roda CMD na sessão atual, sem pedir elevação e sem janela de console."""
    if not isinstance(command, str) or not command.strip() or len(command) > MAX_REMOTE_COMMAND_LENGTH or "\0" in command:
        return "Comando vazio ou longo demais (máximo de 500 caracteres)."
    if os.name != "nt":
        return "CMD remoto disponível somente no Windows."
    if remote_command_cancel_requested(request_id):
        clear_remote_command_cancel(request_id)
        return "Comando cancelado pelo OWNER."
    import ctypes
    if ctypes.windll.shell32.IsUserAnAdmin():
        return "Comando recusado: o receptor está aberto como administrador. Inicie-o normalmente."
    audio_action, audio_value, audio_error = parse_audio_command(command)
    if audio_error:
        return audio_error
    browser_request = parse_browser_start(command)
    if browser_request is not None:
        return _open_browser_start(browser_request)
    env = None
    encoding = "oem"
    if audio_action:
        script = zlib.decompress(base64.b64decode(AUDIO_CONTROL_ZLIB)).decode("utf-8")
        encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]
        env = os.environ.copy()
        env["COMUNICADOR_AUDIO_ACTION"] = audio_action
        env["COMUNICADOR_AUDIO_VALUE"] = audio_value
        encoding = "utf-8"
    else:
        args = [os.environ.get("ComSpec", "cmd.exe"), "/d", "/c", command]
    try:
        proc = subprocess.Popen(
            args, env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            shell=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        captured = bytearray()

        def drain_output():
            while True:
                chunk = proc.stdout.read(4096)
                if not chunk:
                    return
                remaining = MAX_REMOTE_RESULT_LENGTH * 4 - len(captured)
                if remaining > 0:
                    captured.extend(chunk[:remaining])

        reader = threading.Thread(target=drain_output, daemon=True, name="cmd-output")
        reader.start()
        deadline = time.monotonic() + MAX_REMOTE_COMMAND_SECONDS
        cancelled = False
        while proc.poll() is None:
            if remote_command_cancel_requested(request_id):
                cancelled = True
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                proc.wait(timeout=min(0.2, remaining))
            except subprocess.TimeoutExpired:
                continue
        if cancelled or proc.poll() is None:
            try:
                subprocess.run(["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=5, check=False,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.TimeoutExpired):
                pass
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            reader.join(timeout=5)
            return "Comando cancelado pelo OWNER." if cancelled else "Comando encerrado após 5 minutos."
        reader.join(timeout=5)
        text = bytes(captured).decode(encoding, errors="replace").strip()
        return f"Código de saída: {proc.returncode}\n{text}"[:MAX_REMOTE_RESULT_LENGTH]
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return f"Falha ao executar CMD: {exc}"[:MAX_REMOTE_RESULT_LENGTH]
    finally:
        clear_remote_command_cancel(request_id)
CAROUSEL_WORKER_ZLIB = "eNrtG11z2zbyXb8C4+pGZCwyclL3MvZ4JorltG7j2GM5TXuJxwOLsI2EIlgAsq22/jG9e7i55/4E/7FbAPwASVCSm+buHk6TiUVysdhd7PdSKeZ46nUQfN4JyWlyedo9ZkweYXmFdpD3LaNJoC+6JLneenW4O3w1PDoaDU+GqLfLprOETnDE+PtdzNlMkLjn9zNsN1ROrk67h8mE1G6N+Px4lnT8Tqe7xznjw4mkLDni5IJwAuCwcW8sWdrrvCY3wb4kU6T/P5mnBI0oJxPJ+BwFLxkH4Iy8gupf0eFMBq9ncdzpxmzyMWPF4qQA7d0w/pHwUIH1Ol1z9QouAL6bKAwXjCOviyXsnkq4O9hGxVUQS7Q5QAFOIgONAvITsrCUsOvrPvpFC0EC4eab+lS3fDeeCwAP9w/DlzQmp1tbhylJvIKLPuqpG4d8lxMsSQ+ujwmO3nJqLl6zhPR8jfwOTTDI2ka5f7h3OyGpEvWpRcJYYi6DcUxIioIDGsdUkAlLIoGeDAboCzS8nGEeYcSQoRXhRBJOQS7wZ0oTDHfS+98FWhsREdNLzNdCQ0LnrkMvQHou0YA4ELmlEg2QgQoSJlGmGbmshlEU6DMPhkKQ6Xk8f42nBGUsvaVJxG5ECFowFSvAjzi+Af2uQR7nShdlaygRzh36VTRIrx+RC5pQJVL0vNeZCfXAtXi7k84A9QQJgmMSoUmMhUC5zZxwTGMFh7aQ/mPYTzmToOoAzq4J5zQi6JyxGI2v2M1bKq/YTCrLucZ6/1/QJZHwPydyxhPQsxnZBjW4a0NldOhI2b+oXpS6oTEWV+pTAUzVHwJqIEB5z7Egof14u7KwhA33bsdyHhP0K5jT7eDZAD5DsKvHj1HCEDYckb66mCrxIJqkM6mvJRYfzzGvIM74LfGX+94Veth7bjyQ62zCYZrC0WgpgsntJfg8Jt9TMcOxplN4PmDoigmnqdyaZGemzyn3EvWHL6ic4rTx+JoKCrjfJJLGytxHwOcJnSpDP6DJ9ziekQJW5jqhZKvc4OH5BzhBcIyGhV0Wx0T7TRF+TRKwyEn4igr5jmm4014V05gIobQEPGvtyX4SkVvl2YrboJtSq+QRuEzZ4KJ4PJRtTHQuZommDSn/FOR6/q1giVeEGeXRcksvPEDTBe7dAlfCM+B+qeDGrZgjzm55XxMZ7DLwT0B28Aq8Isexcfn6/+AY36BgL5mwSBnqm5OXzyBawAKwCfmSs2mgKFSnXTIwxtdkAQN9lAu8q1nPGeoqt884Bm+/g9Y0aCin6VpFDUsmtQsfxvEJuZVeubYP3lOjLck8YZpIFIzAlV+hZ36/QKcWh4qpnENAnJAbr3uBY0F8v2XvXZbOK3tmjHWVC2lbNCIxGJu1rCq13ZgJEBtRoWJ/ii+Jdc5ZPEgIctmUbzmcMi44AMN9MaIihX0ipRVOEE2G52daos/FBZbh8fyFYIUhlK5lMTvGC9gMuSFW2L/mUHK3ZgucYB5os9Tyzr045C8EQx7gQfqmUg+aoKaHcctcLwhdoraeOCRsPXUwZp46GTc4muSFmjmvqmHHZAqhzOJ4KL134K5Ou9qhFXZo2N5xoH1nIE87n8x2O8uL2HUwapgCTjImKhy/SSNwte4zhvOlmR93yY/NlENEG5CQGrAALHKQXwVBRUcXSYyWEiv03ykwFABRdmx4Iyev2Y3eOFuhw6Bfyy8cx5pRWQGDBFXSBCJNNdQb+mOcKgqgenERkG+v814/PGESx3baWyLiZIohu4NIsVOwaWJ34GBtISrIvy45hGAVMA/Au5pg6W30S3Ifo6eDgW0o2DCxoXbL1hyxG09dF/j66GnFaUByCUvCzU20jsIvN9GjDI9VcNBIl0PaVnK8x6AgkbcB+f6jDIuF9YrQyyvZsuSJc0nFUihcjenPxCpwshw6VLfzIKUJ6+fbuZFB5WCS3SYqnatkuCqqkq0/YkLn6eEPSp4KNtsSBP8kq1nblvxYLsmEoda4STxM8YTKuX3Q+NYLB3DU1ZOv7Gg/sjTiyZeDvq2HcOerge/7jgCgigLLbBpZilNc3ZxFAIgYVCjktDs2upsb5s0VBHxQ/1avAga9qdyjy3IHuYM8z+NXnQ4NCYyr7EulFlme5yqVL0wMtnLhRv1UBdYH8oLxiHBTcOxkJXINTIluPzkxtYVyfDpfqgGdsPSACZ0Nq7yo9vQFnnyEjJxxB4v6vmJxNrkSFNfxcpwIKF6gBJ1/R+YPXr+qfW1u9tFXX/l11pUTzJVAyecAJ1D31CW0ot11K0b25K8qlbRt6OnT+v6ltYCFWO6STiChJ9XTdtZuRwbyBbttrA5HpqvSA72yOcofK+EcsEirxd8YmzpA/tCx5otN3ruTK3/93CCCcRZD9RlFXr7Gd2imIyu0jFCtfpeKyUxINs0qkefVkJrnrgrjNiozSUPWNrKOvziuCgKtJLVSz8S8beSqZc0zRVrmS7zCqZTxutqmssz8vC0nllec3bR5PqvUaLg+7elqbq1RoPx5fgpsGVsYqvo6nnBCkgyRth3PDbg740LrV34kfviW8Y9AyxDwO+K5FUHsyJPL862GW4eQ0ldhxe/nEU2Rmz19hAbhM98Z+pdg/8YAGvQbz+ros8cN/E2X7pSFw7WrWlcZrj6XKYoYsprRveVx4CW9JdGI4phd1qGBLzoF3wA+5TMGAzj+Ib889/R5PIM8ruGbPz1z+gwuvpon6cN9RS7UyZvzruhTkKmn78qxNBwIsr4005Wg4KeebP2vBIfP4N+N+ijndcJAQ8A5LG9JXFSMo7VvUCdyeUtymRv/M3y3ar3Oi/aa233nlyeYXxLZ4s91JVqdHuR9fmdD0HOOg7DqBJMoVF7BR4Fpva1lO/+qCVrrVBvPVueiHoiyrmNOqmK8q9vbZNFIykCEHwRLVKdW6n56O7gGyKH5LDE5ZO+b73bfbL0fswt5A1b1/oBOOBNw9T6zkPcQXyDnlN8TrvrC70FuvU4ZyPKsX7cALXlWQ52xY00v7Nlo9SKL28qa2lQow6A6BqYFk4mA6E687r2cg2f4aBX5BZYMVOoT0stpgp57vYk+hjOqzkGNxvQk4UwnTj2/3nRQny/QiAisZg+g1hyEJe7/RYUadtFLJrZRQpKr2TSfgSXsmoEwwGcihkCbIf7Av9z7NJDXOGqGlSLVqnebbRnm3xurHPOzvBxTY9MjzlLCIcvOlCfTkkAPx+whbjHDRYE1l0Vj0IVExvPdrOlSOwf10edTubv8rODoq8fiOJVuwm6cbskpg9xVbG3tCzX/PeRvr8Dmx1BkWG4lP4vblHIizrA8m8mJr9SvgbQgQVW5NhFHmIulKCG6vUngPhc4Vus8p+I9SD/+uI78b+iJsbRDpMcGSKqGWT5GRmB4nOL7f97/A4yJIG26CVgeFugnQPbh/jdEhISnLVgBhSQx4AErBFyzacohMxRkhlJ+/3vKKcu2BeTklp5TvVXoxJb5P1tY2Zy/vQ8i0aDtfNWn2b5tBV1lTDlie9cgbWEF2YaitE72NwfORe7zatq2G1bbuGvmqGYjdVMR5tkZjdpk5q7QmlC1uYfbvtyj0HailmMpx6aLQBuj1Gqekg8xEQFjh8sVS8GWg3rAgHa103S9k9HYNC1LixXJd+OJdLWV2h0ktxTDH1oQzCsIfmxH8GMLAgrJlHn9yK5xoUJ7oKU6ivyCLj98oTrnIiuRoLbZDAd+q7v2lFweaemsaxbV97mvA5JXUvyopN7XjqqVYs/EM5eyOCYYep+NjYWOrUvNMGoH8q7cksytdtekzcAAreo/TYEEblmHI8t4DZp3Duv8C6rscboQt04gyjn3kVGAr4l8me3pFbv7ZtxbXv5iChzVXgba8uA1RTS5vv8tphELey02WxViI9F3limNvOOCxRHhkF0UJC3ldMnLFgU1fsncWtZrwRD6wSlvlbutLWGuNpuwmS3dh1dMIPI8US0wGfyZqPcPV/PP6+srLWi+8JIuclWL/a2yr9Zldw+IuyskDNWFeRjprByVe86ke3lMbX+1qJ06U8q668Siyl1UJpr1qko0X61wbexxpdSiIKPZNUcWwh0HOlUE3sqzfNA+yK5Ntq/Zrx9I5+G1TDea6aaSYdHeQBdMPSOA9pqkudBRhzTFHFXr/NItZcyapouFuzmTL/168YpBIyAYR/z/MugBabUz5lWk2ngt478X0j53GPuPhC5HU9JmrEG3aWj4KHv/KLsbzbiu1dpjlzk2R4z6NCsq1TtbxUlKsFyYwtUNW5me28JdSwoPqPyS3TBeLBDwS2MtSa/HegvK2Kahl11R87V1beM9oeVht3B5g1WMc3XBdadAiNR5srZLWzTw6Cx/rNx89SG+zR+2nWEbsiYHrhQh/6i3Z4+hdmBT1S5I6HQ2bacTHIYelDVhSnKhZNnwHyjFhi4dGFxeLr9lavNQdWkL2c3xxh8YKBS/L6nMExzvpVWZAhfodc/C4vca4QEkIWD6/lpbgqRfP1W8tec8Nfm6Rz25tDc+n5jvOqv2GD6hD7b8RWN3mewtedV44XuNjpma706wF7W22iSlf0nlGoZ8gcYQ2z7ghMS4j7Bud4Jl4jxkq67pb3BfGxATKpirZsH935MJxVuIk2j2M+UICwtjTKgEf62BrYnU43LcpJ5s6p9doA2UglQEuVSDkNCalLK42k3YWaEcUT+pMm5qpZfF9a+UigbaxmAwsCTT3gFt0JYPJ9EFTXAczxe+J+KukKyfN1kj0LvOvwGfT3Oe"
_carousel_lock = threading.RLock()

MEDIA_PLAYER_SCRIPT = r'''param(
    [Parameter(Mandatory=$true)][string]$MediaPath,
    [Parameter(Mandatory=$true)][string]$Kind,
    [int]$X = 0, [int]$Y = 0, [int]$MonitorWidth = 1280, [int]$MonitorHeight = 720,
      [int]$WidthPercent = 70, [switch]$Loop, [double]$DurationSeconds = 0,
    [switch]$AllowClose, [switch]$BlockCloseDuringTransition,
    [string]$TransitionIn = 'none', [string]$TransitionOut = 'none',
    [int]$InSpeedPercent = 100, [int]$OutSpeedPercent = 100,
    [string]$InTimingMode = 'speed', [string]$OutTimingMode = 'speed',
    [int]$InDurationMs = 600, [int]$OutDurationMs = 600
)
Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName PresentationCore
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class ReceiverOverlayNativeMethods {
    const int GWL_EXSTYLE = -20;
    const long WS_EX_TRANSPARENT = 0x00000020L;
    const long WS_EX_TOOLWINDOW = 0x00000080L;
    const long WS_EX_NOACTIVATE = 0x08000000L;
    [DllImport("user32.dll", EntryPoint="GetWindowLongPtrW", SetLastError=true)]
    static extern IntPtr GetWindowLongPtr64(IntPtr hWnd, int index);
    [DllImport("user32.dll", EntryPoint="SetWindowLongPtrW", SetLastError=true)]
    static extern IntPtr SetWindowLongPtr64(IntPtr hWnd, int index, IntPtr value);
    [DllImport("user32.dll", EntryPoint="GetWindowLongW", SetLastError=true)]
    static extern int GetWindowLong32(IntPtr hWnd, int index);
    [DllImport("user32.dll", EntryPoint="SetWindowLongW", SetLastError=true)]
    static extern int SetWindowLong32(IntPtr hWnd, int index, int value);
    public static void EnableClickThrough(IntPtr hWnd) {
        long style = IntPtr.Size == 8
            ? GetWindowLongPtr64(hWnd, GWL_EXSTYLE).ToInt64()
            : GetWindowLong32(hWnd, GWL_EXSTYLE);
        style |= WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE;
        if (IntPtr.Size == 8)
            SetWindowLongPtr64(hWnd, GWL_EXSTYLE, new IntPtr(style));
        else
            SetWindowLong32(hWnd, GWL_EXSTYLE, unchecked((int)style));
    }
}
"@
$window = New-Object System.Windows.Window
$window.WindowStyle = [System.Windows.WindowStyle]::None
$window.ResizeMode = [System.Windows.ResizeMode]::NoResize
$window.ShowInTaskbar = $false
$window.ShowActivated = $false
$window.Topmost = $true
$window.AllowsTransparency = $true
$window.Background = [System.Windows.Media.Brushes]::Transparent
if (-not $AllowClose) {
    $window.IsHitTestVisible = $false
    $window.Add_SourceInitialized({
        $handle = (New-Object System.Windows.Interop.WindowInteropHelper($window)).Handle
        [ReceiverOverlayNativeMethods]::EnableClickThrough($handle)
    })
}
$media = New-Object System.Windows.Controls.MediaElement
$media.LoadedBehavior = [System.Windows.Controls.MediaState]::Manual
$media.UnloadedBehavior = [System.Windows.Controls.MediaState]::Manual
$media.Stretch = [System.Windows.Media.Stretch]::Uniform
$media.Source = [Uri]::new($MediaPath)
$window.Content = $media
$transitionState = @{ Timer = $null; Closing = $false; Entered = $false; IsTransitioning = $false }
$isAudio = $Kind -eq 'audio'
if ($isAudio) {
    $window.Width = 1; $window.Height = 1; $window.Left = -32000; $window.Top = -32000
    $window.Opacity = 0; $window.IsHitTestVisible = $false
} else {
    $window.Width = [Math]::Max(160, $MonitorWidth * $WidthPercent / 100.0)
    $window.Height = [Math]::Min($MonitorHeight, [Math]::Max(90, $window.Width * 9.0 / 16.0))
    $window.Left = $X + ($MonitorWidth - $window.Width) / 2.0
    $window.Top = $Y + ($MonitorHeight - $window.Height) / 2.0
    $window.Opacity = 0
    if ($AllowClose) {
        $window.Cursor = [System.Windows.Input.Cursors]::Hand
        $window.Add_MouseLeftButtonDown({ Finish-Media $true })
        $window.Add_KeyDown({ param($sender, $eventArgs); if ($eventArgs.Key -eq [System.Windows.Input.Key]::Escape) { Finish-Media $true } })
    }
}
function Start-MediaTransition([bool]$Entering, [scriptblock]$OnFinished) {
    $effect = if ($Entering) { $TransitionIn } else { $TransitionOut }
    $speed = if ($Entering) { $InSpeedPercent } else { $OutSpeedPercent }
    $timingMode = if ($Entering) { $InTimingMode } else { $OutTimingMode }
    $durationValue = if ($Entering) { $InDurationMs } else { $OutDurationMs }
    if ($isAudio -or $effect -eq 'none') {
        $transitionState.IsTransitioning = $false
        if (-not $isAudio) { $window.Opacity = 1 }
        if ($OnFinished) { & $OnFinished }
        return
    }

    $startX = [double]$window.Left; $startY = [double]$window.Top
    $endX = $startX; $endY = $startY
    $offsetX = [double]$MonitorWidth; $offsetY = [double]$MonitorHeight
    if ($Entering) {
        switch ($effect) {
            'top' { $startY = $Y - $window.Height }
            'bottom' { $startY = $Y + $MonitorHeight }
            'left' { $startX = $X - $window.Width }
            'right' { $startX = $X + $MonitorWidth }
        }
    } else {
        switch ($effect) {
            'top' { $endY = $startY - $offsetY }
            'bottom' { $endY = $startY + $offsetY }
            'left' { $endX = $startX - $offsetX }
            'right' { $endX = $startX + $offsetX }
        }
    }
    if ($Entering) { $endX = [double]$window.Left; $endY = [double]$window.Top }
    $startOpacity = if ($Entering) { 0.0 } else { [double]$window.Opacity }
    $endOpacity = if ($Entering) { 1.0 } else { 0.0 }
    $durationMs = if ($timingMode -eq 'duration') {
        [Math]::Max(50, [Math]::Min(10000, $durationValue))
    } else {
        [Math]::Max(50, [Math]::Min(10000, 60000 / [Math]::Max(25, [Math]::Min(250, $speed))))
    }
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    $timer = New-Object System.Windows.Threading.DispatcherTimer
    $timer.Interval = [TimeSpan]::FromMilliseconds(16)
    $state = @{ Clock=$clock; Timer=$timer; X0=$startX; Y0=$startY; X1=$endX; Y1=$endY;
        Opacity0=$startOpacity; Opacity1=$endOpacity; Duration=$durationMs; Entering=$Entering; Callback=$OnFinished }
    $tick = {
        $progress = [Math]::Min(1.0, $state.Clock.Elapsed.TotalMilliseconds / $state.Duration)
        if ($state.Entering) { $eased = 1 - [Math]::Pow(1 - $progress, 3) }
        else { $eased = [Math]::Pow($progress, 2) }
        $window.Left = $state.X0 + ($state.X1 - $state.X0) * $eased
        $window.Top = $state.Y0 + ($state.Y1 - $state.Y0) * $eased
        $window.Opacity = $state.Opacity0 + ($state.Opacity1 - $state.Opacity0) * $eased
        if ($progress -ge 1) {
            $state.Timer.Stop()
            $transitionState.Timer = $null
            $transitionState.IsTransitioning = $false
            if ($state.Callback) { & $state.Callback }
        }
    }.GetNewClosure()
    $timer.Add_Tick($tick)
    if ($transitionState.Timer) { $transitionState.Timer.Stop() }
    $transitionState.Timer = $timer
    $transitionState.IsTransitioning = $true
    if ($Entering) { $window.Left = $startX; $window.Top = $startY }
    $timer.Start()
}
function Finish-Media([bool]$Manual = $false) {
    if ($Manual -and $BlockCloseDuringTransition -and $transitionState.IsTransitioning) { return }
    if ($transitionState.Closing) { return }
    $transitionState.Closing = $true
    if ($isAudio) { $window.Close(); return }
    Start-MediaTransition $false { $window.Close() }
}
$media.add_MediaOpened({
    if (-not $isAudio -and $media.NaturalVideoWidth -gt 0 -and $media.NaturalVideoHeight -gt 0) {
        $maxW = [Math]::Max(1, $MonitorWidth * $WidthPercent / 100.0)
        $maxH = [Math]::Max(1, $MonitorHeight - 20)
        $scale = [Math]::Min($maxW / $media.NaturalVideoWidth, $maxH / $media.NaturalVideoHeight)
        $window.Width = [Math]::Max(1, $media.NaturalVideoWidth * $scale)
        $window.Height = [Math]::Max(1, $media.NaturalVideoHeight * $scale)
        $window.Left = $X + ($MonitorWidth - $window.Width) / 2.0
        $window.Top = $Y + ($MonitorHeight - $window.Height) / 2.0
    }
    if (-not $isAudio -and -not $transitionState.Entered) {
        $transitionState.Entered = $true
        Start-MediaTransition $true { }
    }
})
$media.add_MediaEnded({
    if ($Loop) { $media.Position = [TimeSpan]::Zero; $media.Play() }
    else { Finish-Media }
})
$media.add_MediaFailed({ $window.Close() })
$timer = $null
if ($DurationSeconds -gt 0) {
    $timer = New-Object System.Windows.Threading.DispatcherTimer
    $timer.Interval = [TimeSpan]::FromSeconds($DurationSeconds)
    $timer.Add_Tick({ $timer.Stop(); Finish-Media })
}
$window.Add_Loaded({ if ($timer) { $timer.Start() }; $media.Play() })
$window.Add_Closed({ if ($timer) { $timer.Stop() }; if ($transitionState.Timer) { $transitionState.Timer.Stop() }; $media.Stop(); $media.Close() })
$null = $window.ShowDialog()
'''


def obter_monitores() -> list[dict]:
    """Coleta a topologia de monitores com APIs normais do Windows.

    O índice retornado também é usado para posicionar imagens recebidas. Em caso
    de falha, devolve o monitor principal para o painel continuar utilizável.
    """
    if os.name != "nt":
        return []

    try:
        import ctypes
        from ctypes import wintypes

        class MonitorInfoEx(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
                ("szDevice", wintypes.WCHAR * 32),
            ]

        encontrados = []
        callback_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HANDLE, wintypes.HDC,
            ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

        def callback(handle, _hdc, _rect, _data):
            info = MonitorInfoEx()
            info.cbSize = ctypes.sizeof(MonitorInfoEx)
            if ctypes.windll.user32.GetMonitorInfoW(handle, ctypes.byref(info)):
                rect = info.rcMonitor
                encontrados.append({
                    "index": len(encontrados),
                    "name": info.szDevice or f"Monitor {len(encontrados) + 1}",
                    "width": rect.right - rect.left,
                    "height": rect.bottom - rect.top,
                    "x": rect.left,
                    "y": rect.top,
                    "primary": bool(info.dwFlags & 1),
                })
            return True

        callback_ref = callback_type(callback)
        ctypes.windll.user32.EnumDisplayMonitors(None, None, callback_ref, 0)
        if encontrados:
            return encontrados[:protocolo.MAX_MONITORS]
    except Exception as exc:
        logging.warning("Não foi possível coletar os monitores: %s", exc)

    return [{
        "index": 0,
        "name": "Monitor principal",
        "width": 0,
        "height": 0,
        "x": 0,
        "y": 0,
        "primary": True,
    }]


def aplicar_atualizacao_oficial(msg: dict, test_mode: bool = False) -> str:
    """Valida sintaxe e substitui apenas receptor.py/protocolo.py no diretório atual.

    O pacote já passou pela validação de nome, tamanho e SHA-256 do protocolo.
    Mantemos cópias .bak e restauramos tudo se qualquer substituição falhar.
    """
    destino = Path(__file__).resolve().parent
    conteudos: dict[str, bytes] = {}
    for arquivo in msg["update_files"]:
        nome = arquivo["name"]
        dados = base64.b64decode(arquivo["content_base64"], validate=True)
        texto = dados.decode("utf-8", errors="strict")
        compile(texto, nome, "exec")
        conteudos[nome] = dados

    versao = msg["target_version"]
    if test_mode:
        logging.info("Atualização %s validada em modo de teste.", versao)
        return versao

    temporarios: dict[str, Path] = {}
    backups: dict[str, Path] = {}
    substituidos: list[str] = []
    try:
        for nome, dados in conteudos.items():
            temporario = destino / f".{nome}.update.tmp"
            with temporario.open("wb") as stream:
                stream.write(dados)
                stream.flush()
                os.fsync(stream.fileno())
            temporarios[nome] = temporario

        for nome in ("protocolo.py", "receptor.py"):
            atual = destino / nome
            backup = destino / f"{nome}.bak"
            if atual.exists():
                backup.write_bytes(atual.read_bytes())
                backups[nome] = backup
            os.replace(temporarios[nome], atual)
            substituidos.append(nome)

        logging.info("Receptor atualizado para %s; reinício agendado.", versao)
        return versao
    except Exception:
        for nome in reversed(substituidos):
            backup = backups.get(nome)
            if backup is not None and backup.exists():
                os.replace(backup, destino / nome)
        raise
    finally:
        for temporario in temporarios.values():
            try:
                temporario.unlink(missing_ok=True)
            except OSError:
                pass


def agendar_reinicio() -> None:
    """Reinicia o mesmo receptor depois de a confirmação chegar ao painel."""
    def reiniciar():
        time.sleep(1.0)
        script = str(Path(__file__).resolve())
        os.execv(sys.executable, [sys.executable, script, *sys.argv[1:]])

    threading.Thread(target=reiniciar, daemon=True, name="reinicio-atualizacao").start()


def coletar_logs_receptor(config: "Config", limite: int = protocolo.MAX_SYNC_ENTRIES) -> list[dict]:
    """Converte avisos/erros do arquivo local em registros deduplicáveis pelo painel."""
    caminho = config.directory / "receptor.log"
    try:
        linhas = caminho.read_text(encoding="utf-8", errors="replace").splitlines()[-5000:]
    except OSError:
        return []

    registros = []
    padrao = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),?\d* \[(WARNING|ERROR|CRITICAL)\] (.*)$")
    atual = None
    for linha in linhas:
        correspondencia = padrao.match(linha)
        if not correspondencia:
            if atual is not None and len(atual["details"]) < protocolo.MAX_LOG_DETAIL_LENGTH:
                atual["details"] = (atual["details"] + "\n" + linha)[:protocolo.MAX_LOG_DETAIL_LENGTH]
            continue
        data_texto, nivel_python, mensagem = correspondencia.groups()
        try:
            data = datetime.strptime(data_texto, "%Y-%m-%d %H:%M:%S").astimezone(timezone.utc)
            timestamp = data.isoformat().replace("+00:00", "Z")
        except ValueError:
            timestamp = protocolo.now_iso()
        identificador = str(uuid.uuid5(
            uuid.NAMESPACE_URL, f"comunicador:{config.computer_id}:{linha}"))
        atual = {
            "id": identificador,
            "timestamp": timestamp,
            "level": "erro" if nivel_python in {"ERROR", "CRITICAL"} else "aviso",
            "origin_type": "receiver",
            "origin_id": config.computer_id,
            "origin_name": config.computer_name,
            "category": "receptor",
            "message": mensagem[:protocolo.MAX_MESSAGE_LENGTH],
            "details": linha[:protocolo.MAX_LOG_DETAIL_LENGTH],
        }
        registros.append(atual)
    return list(reversed(registros[-limite:]))


# --------------------------------------------------------------------------- config

def default_config_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "Comunicador" / "Receptor"


def mensagem_tem_midia(msg: dict) -> bool:
    return bool(msg.get("image") or msg.get("screen_images")
                or msg.get("video") or msg.get("screen_videos") or msg.get("audio"))


def _resolver_midias_cache(msg: dict, config: "Config", download_storage=None,
                          delete_storage=None) -> None:
    """Só libera a notificação para a interface depois de validar o arquivo inteiro."""
    conteudos = []
    if isinstance(msg.get("image"), dict):
        conteudos.append((msg["image"], "image"))
    conteudos.extend((item.get("image"), "image") for item in msg.get("screen_images") or []
                     if isinstance(item, dict) and isinstance(item.get("image"), dict))
    if isinstance(msg.get("video"), dict):
        conteudos.append((msg["video"], "video"))
    conteudos.extend((item.get("video"), "video") for item in msg.get("screen_videos") or []
                     if isinstance(item, dict) and isinstance(item.get("video"), dict))
    if isinstance(msg.get("audio"), dict):
        conteudos.append((msg["audio"], "audio"))

    for conteudo, tipo in conteudos:
        storage_path = conteudo.get("media_storage_path")
        if storage_path is not None:
            digest_storage = conteudo.get("media_storage_sha256", "").lower()
            if (download_storage is None or not isinstance(storage_path, str)
                    or not re.fullmatch(r"[0-9a-fA-F-]{36}/[0-9a-f]{32}", storage_path)
                    or not re.fullmatch(r"[0-9a-f]{64}", digest_storage)
                    or storage_path.split("/", 1)[0].lower() != config.computer_id.lower()):
                raise ProtocolError(ErrorCode.CONTENT_BLOCKED, "Referência da mídia remota inválida.")
            cache_path = config.directory / "media-cache" / digest_storage
            try:
                cache_valid = hashlib.sha256(cache_path.read_bytes()).hexdigest() == digest_storage
            except OSError:
                cache_valid = False
            if not cache_valid:
                dados_storage = download_storage(storage_path)
                if hashlib.sha256(dados_storage).hexdigest() != digest_storage:
                    raise ProtocolError(ErrorCode.CONTENT_BLOCKED, "A mídia remota chegou incompleta.")
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                temporary = cache_path.with_name(f"{digest_storage}.{uuid.uuid4().hex}.tmp")
                try:
                    temporary.write_bytes(dados_storage)
                    os.replace(temporary, cache_path)
                finally:
                    temporary.unlink(missing_ok=True)
            conteudo["media_cache_id"] = digest_storage
            conteudo.pop("media_storage_path", None)
            conteudo.pop("media_storage_sha256", None)
        digest = conteudo.get("media_cache_id")
        if digest is None:
            continue
        mime = conteudo.get("mime_type")
        caminho = config.directory / "media-cache" / digest.lower()
        try:
            dados = caminho.read_bytes()
        except OSError as exc:
            raise ProtocolError(ErrorCode.CONTENT_BLOCKED,
                                "MEDIA_NOT_READY: mídia ainda não foi carregada por completo.") from exc

        limite = (protocolo.MAX_VIDEO_BYTES if tipo == "video" else
                  protocolo.MAX_AUDIO_BYTES if tipo == "audio" else
                  protocolo.MAX_GIF_BYTES if mime == "image/gif" else protocolo.MAX_IMAGE_BYTES)
        if tipo == "image":
            assinatura_valida = protocolo._assinatura_imagem_valida(mime, dados)
        elif tipo == "audio":
            assinatura_valida = (
                mime == "audio/mpeg" and (
                    dados.startswith(b"ID3") or (len(dados) >= 2 and dados[0] == 0xff and dados[1] & 0xe0 == 0xe0))
            ) or (
                mime == "audio/wav" and len(dados) >= 12
                and dados[:4] == b"RIFF" and dados[8:12] == b"WAVE"
            )
        else:
            assinatura_valida = (
                mime == "video/mp4" and len(dados) >= 12 and dados[4:8] == b"ftyp"
            ) or (
                mime == "video/x-ms-wmv" and dados.startswith(
                    b"\x30\x26\xb2\x75\x8e\x66\xcf\x11\xa6\xd9\x00\xaa\x00\x62\xce\x6c")
            )
        if (not dados or len(dados) > limite
                or hashlib.sha256(dados).hexdigest().lower() != digest.lower()
                or not assinatura_valida):
            raise ProtocolError(ErrorCode.CONTENT_BLOCKED,
                                "MEDIA_NOT_READY: mídia em cache incompleta ou inválida.")
        conteudo["data_base64"] = base64.b64encode(dados).decode("ascii")
        conteudo.pop("media_cache_id", None)
        if storage_path is not None and delete_storage is not None:
            try:
                delete_storage(storage_path)
            except (OSError, urllib.error.URLError, ValueError) as exc:
                logging.warning("Mídia recebida; a limpeza do arquivo temporário será repetida: %s", exc)


def processar_upload_midia_cache(msg: dict, config: "Config") -> dict:
    if not config.token_is_valid(msg["token"]):
        raise ProtocolError(ErrorCode.UNAUTHORIZED, "Token inválido ou painel não pareado.")
    if config.is_owner_device():
        raise ProtocolError(ErrorCode.CONTENT_BLOCKED, "O OWNER está protegido e não recebe envios.")
    test_only = bool(msg["media_test_only"])
    if not test_only and config.media_blocked and not config.sender_is_owner(msg):
        raise ProtocolError(ErrorCode.CONTENT_BLOCKED,
                            "Este computador bloqueou imagens, vídeos e áudios.")

    dados = base64.b64decode(msg["media_data_base64"], validate=True)
    if not test_only:
        pasta = config.directory / "media-cache"
        pasta.mkdir(parents=True, exist_ok=True)
        digest = msg["media_sha256"].lower()
        if hashlib.sha256(dados).hexdigest().lower() != digest:
            raise ProtocolError(ErrorCode.INVALID_FIELD_TYPE, "A mídia não corresponde ao identificador informado.")
        cache_path = pasta / digest
        cache_valido = False
        try:
            cache_valido = (cache_path.stat().st_size == len(dados)
                            and hashlib.sha256(cache_path.read_bytes()).hexdigest().lower() == digest)
        except OSError:
            pass
        if not cache_valido:
            temporario = pasta / f"{digest}.{uuid.uuid4().hex}.tmp"
            try:
                with temporario.open("wb") as arquivo:
                    arquivo.write(dados)
                    arquivo.flush()
                    os.fsync(arquivo.fileno())
                os.replace(temporario, cache_path)
            finally:
                temporario.unlink(missing_ok=True)

        limite_cache = 256 * 1024 * 1024
        arquivos = sorted(pasta.glob("*"), key=lambda caminho: caminho.stat().st_mtime)
        tamanho_cache = sum(arquivo.stat().st_size for arquivo in arquivos if arquivo.is_file())
        for arquivo in arquivos:
            if tamanho_cache <= limite_cache:
                break
            if arquivo != cache_path and arquivo.is_file():
                tamanho_cache -= arquivo.stat().st_size
                arquivo.unlink(missing_ok=True)

    ack = protocolo.base_message(MessageType.ACK)
    ack["in_reply_to"] = msg["id"]
    ack["status"] = "media_test_received" if test_only else "media_cached"
    ack["media_sha256"] = msg["media_sha256"].lower()
    ack["bytes_received"] = len(dados)
    return ack


def aplicar_papel_parede(image: dict, config: "Config") -> None:
    if os.name != "nt":
        raise OSError("Alteração remota do papel de parede requer Windows.")
    mime = image.get("mime_type")
    extensao = ".png" if mime == "image/png" else ".jpg" if mime == "image/jpeg" else None
    if extensao is None:
        raise ValueError("Formato de papel de parede não suportado.")
    dados = base64.b64decode(image["data_base64"], validate=True)
    destino = config.directory.parent / f"wallpaper{extensao}"
    backup = config.directory.parent / "wallpaper-original.txt"
    if not backup.exists():
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
            original, _ = winreg.QueryValueEx(key, "WallPaper")
        if original and Path(original).is_file():
            backup.write_text(original, encoding="utf-8")
    temporario = destino.with_suffix(extensao + ".tmp")
    temporario.write_bytes(dados)
    temporario.replace(destino)
    import ctypes
    if not ctypes.windll.user32.SystemParametersInfoW(20, 0, str(destino), 3):
        raise OSError("O Windows recusou a alteração do papel de parede.")


def assinatura_papel_parede() -> Optional[tuple]:
    """Identifica alterações do papel de parede sem ler ou transferir a imagem."""
    if os.name != "nt":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
            caminho, _ = winreg.QueryValueEx(key, "WallPaper")
        arquivo = Path(caminho) if caminho else None
        if arquivo is None or not arquivo.is_file():
            return (caminho or "", 0, 0)
        info = arquivo.stat()
        return (str(arquivo).casefold(), info.st_mtime_ns, info.st_size)
    except (OSError, ValueError):
        return None


def obter_miniatura_papel_parede(config: Optional["Config"] = None) -> Optional[dict]:
    """Cria uma miniatura JPEG pequena para o painel; nunca altera a tela local."""
    if os.name != "nt":
        return None
    try:
        import winreg
        from io import BytesIO
        from PIL import Image
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
            caminho, _ = winreg.QueryValueEx(key, "WallPaper")
        if not caminho or not Path(caminho).is_file():
            temas = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Themes"
            transcoded = temas / "TranscodedWallpaper"
            cached = temas / "CachedFiles"
            caminho = transcoded if transcoded.is_file() else (
                max((item for item in cached.iterdir() if item.is_file()),
                    key=lambda item: item.stat().st_mtime_ns, default=None)
                if cached.is_dir() else None)
            if caminho is None:
                return None
        with Image.open(caminho) as original:
            original.thumbnail((480, 270), Image.Resampling.LANCZOS)
            if original.mode not in ("RGB", "L"):
                original = original.convert("RGB")
            elif original.mode == "L":
                original = original.convert("RGB")
            output = BytesIO()
            original.save(output, format="JPEG", quality=72, optimize=True)
        dados = output.getvalue()
        if not dados or len(dados) > 512 * 1024:
            return None
        if config is not None:
            cache = Path(config.directory) / "wallpaper-preview.jpg"
            temporario = cache.with_name(
                f".{cache.name}.{os.getpid()}.{time.time_ns()}.tmp")
            try:
                cache.parent.mkdir(parents=True, exist_ok=True)
                temporario.write_bytes(dados)
                os.replace(temporario, cache)
            except OSError:
                logging.warning("Não foi possível guardar localmente a miniatura do papel de parede.",
                                exc_info=True)
            finally:
                try:
                    temporario.unlink(missing_ok=True)
                except OSError:
                    pass
        return {
            "name": Path(caminho).name[:240] or "papel-de-parede.jpg",
            "mime_type": "image/jpeg",
            "data_base64": base64.b64encode(dados).decode("ascii"),
        }
    except (OSError, ValueError, ImportError):
        logging.debug("Não foi possível gerar a miniatura do papel de parede.", exc_info=True)
        return None


def restaurar_papel_parede(config: "Config") -> str:
    backup = config.directory.parent / "wallpaper-original.txt"
    if not backup.is_file():
        raise FileNotFoundError("Este computador ainda não tem um papel de parede anterior salvo.")
    original = backup.read_text(encoding="utf-8").strip()
    if not original or not Path(original).is_file():
        raise FileNotFoundError("O arquivo do papel de parede anterior não está mais disponível.")
    import ctypes
    if not ctypes.windll.user32.SystemParametersInfoW(20, 0, original, 3):
        raise OSError("O Windows recusou a restauração do papel de parede anterior.")
    backup.unlink()
    return original


def aplicar_tela_bloqueio(image: dict, config: "Config") -> None:
    if os.name != "nt":
        raise OSError("Alteração remota da tela de bloqueio requer Windows.")
    mime = image.get("mime_type")
    extensao = ".png" if mime == "image/png" else ".jpg" if mime == "image/jpeg" else None
    if extensao is None:
        raise ValueError("Use uma imagem PNG ou JPEG para a tela de bloqueio.")
    dados = base64.b64decode(image["data_base64"], validate=True)
    destino = config.directory.parent / f"lock-screen-{uuid.uuid4().hex}{extensao}"
    destino.write_bytes(dados)
    # Windows PowerShell 5.1 inclui a projeção WinRT necessária. Executar na
    # sessão deste usuário altera somente a tela de bloqueio desta conta.
    script = r'''
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$storage = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$lockScreen = [Windows.System.UserProfile.LockScreen,Windows.System.UserProfile,ContentType=WindowsRuntime]
$methods = [System.WindowsRuntimeSystemExtensions].GetMethods()
$loadMethod = $methods | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetParameters().Count -eq 1 } | Select-Object -First 1
$loadTask = $loadMethod.MakeGenericMethod($storage).Invoke($null, @($storage::GetFileFromPathAsync($env:COMUNICADOR_LOCK_IMAGE_PATH)))
$loadTask.Wait()
$applyMethod = $methods | Where-Object { $_.Name -eq 'AsTask' -and -not $_.IsGenericMethodDefinition -and $_.GetParameters().Count -eq 1 } | Select-Object -First 1
$applyTask = $applyMethod.Invoke($null, @($lockScreen::SetImageFileAsync($loadTask.Result)))
$applyTask.Wait()
'''
    ambiente = os.environ.copy()
    ambiente["COMUNICADOR_LOCK_IMAGE_PATH"] = str(destino)
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    try:
        resultado = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-EncodedCommand",
             base64.b64encode(script.encode("utf-16-le")).decode("ascii")],
            env=ambiente, capture_output=True, text=True, timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        try:
            destino.unlink()
        except OSError:
            pass
        raise OSError("O Windows demorou demais para alterar a tela de bloqueio.") from exc
    if resultado.returncode != 0:
        try:
            destino.unlink()
        except OSError:
            pass
        raise OSError("O Windows recusou a imagem da tela de bloqueio: " + resultado.stderr.strip())
    for antigo in config.directory.parent.glob("lock-screen-*"):
        if antigo != destino:
            try:
                antigo.unlink()
            except OSError:
                pass


def _carousel_json(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def _save_carousel_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def _carousel_autostart(root: Path, enable: bool) -> None:
    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        if enable:
            powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
            command = (f'"{powershell}" -NoProfile -NonInteractive -Sta -WindowStyle Hidden '
                       f'-ExecutionPolicy Bypass -File "{root / "carousel-worker.ps1"}"')
            winreg.SetValueEx(key, "ComunicadorCarousel", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "ComunicadorCarousel")
            except FileNotFoundError:
                pass


def _wait_for_carousel_worker(root: Path, timeout_seconds: float = 5.0) -> None:
    """Wait for the old worker's exclusive lock before starting the new UI."""
    deadline = time.monotonic() + timeout_seconds
    lock_path = root / "worker.lock"
    while True:
        try:
            with lock_path.open("a+b"):
                return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise OSError("O carrossel anterior ainda está encerrando. Tente novamente.")
            time.sleep(0.1)


def disable_legacy_carousel(root: Path, test_mode: bool = False) -> bool:
    """Stop older wallpaper/lock-screen carousels when this version starts."""
    with _carousel_lock:
        active_path = root / "active.json"
        active = _carousel_json(active_path)
        if not active or not active.get("enabled") or active.get("target") in {"center_image", "mouse_trail"}:
            return False
        active["enabled"] = False
        _save_carousel_json(active_path, active)
        if not test_mode:
            _carousel_autostart(root, False)
        return True


def open_button_link(address: str) -> None:
    """Open only a validated web link through the user's default browser."""
    if not protocolo.url_permitida(address):
        raise ValueError("Este botão não contém um link http ou https válido.")
    if not webbrowser.open(address, new=2):
        raise OSError("O Windows não conseguiu abrir o navegador padrão.")


def handle_carousel(command: dict, image: Optional[dict], config: "Config",
                    test_mode: bool = False) -> str:
    """Stage each image independently; only commit replaces the running set."""
    with _carousel_lock:
        root = (config.directory if test_mode else config.directory.parent) / "Carousel"
        root.mkdir(parents=True, exist_ok=True)
        active_path = root / "active.json"
        action = command["action"]
        if action == "stop":
            active = _carousel_json(active_path)
            if active:
                active["enabled"] = False
                _save_carousel_json(active_path, active)
            if not test_mode:
                _carousel_autostart(root, False)
                _wait_for_carousel_worker(root)
            return "carousel_stopped"

        folder_name = "session-" + uuid.UUID(command["session_id"]).hex
        folder = root / folder_name
        stage_path = folder / "stage.json"
        if action == "begin":
            if folder.exists():
                raise ProtocolError(ErrorCode.INVALID_FIELD_TYPE, "Essa transferência já foi iniciada.")
            folder.mkdir()
            stage = {
                "session_id": command["session_id"], "folder": folder_name,
                "target": command["target"], "count": command["count"],
                "duration_seconds": command["duration_seconds"],
                "trail_minutes": command.get("trail_minutes"),
                "trail_image_seconds": command.get("trail_image_seconds"),
                "min_minutes": command["min_minutes"], "max_minutes": command["max_minutes"],
                "repeat": command["repeat"], "enabled": False,
                "received": {}, "images": [],
            }
            _save_carousel_json(stage_path, stage)
            return "carousel_staged"

        stage = _carousel_json(stage_path)
        if stage is None or stage["session_id"] != command["session_id"]:
            raise ProtocolError(ErrorCode.INVALID_FIELD_TYPE, "Inicie o carrossel antes de enviar imagens.")
        if action == "item":
            index = command["index"]
            if index >= stage["count"]:
                raise ProtocolError(ErrorCode.INVALID_FIELD_TYPE, "Índice fora do carrossel.")
            extension = ".png" if image["mime_type"] == "image/png" else ".jpg"
            file_name = f"{index:08d}{extension}"
            image_path = folder / file_name
            temporary = folder / (file_name + ".tmp")
            temporary.write_bytes(base64.b64decode(image["data_base64"], validate=True))
            temporary.replace(image_path)
            previous = stage["received"].get(str(index))
            if previous and previous != file_name:
                (folder / previous).unlink(missing_ok=True)
            stage["received"][str(index)] = file_name
            _save_carousel_json(stage_path, stage)
            return "carousel_item_saved"

        if action != "commit":
            raise ProtocolError(ErrorCode.INVALID_FIELD_TYPE, "Ação do carrossel inválida.")
        if len(stage["received"]) != stage["count"]:
            raise ProtocolError(ErrorCode.MISSING_FIELD,
                                "Ainda há imagens pendentes; o carrossel anterior continua ativo.")
        stage["images"] = [stage["received"].get(str(index), "")
                           for index in range(stage["count"])]
        if not all(name and (folder / name).is_file() for name in stage["images"]):
            raise ProtocolError(ErrorCode.MISSING_FIELD,
                                "Ainda há imagens pendentes; o carrossel anterior continua ativo.")
        if not test_mode:
            worker = zlib.decompress(base64.b64decode(CAROUSEL_WORKER_ZLIB)).decode("utf-8")
            worker_path = root / "carousel-worker.ps1"
            temporary = worker_path.with_suffix(".ps1.tmp")
            temporary.write_text(worker, encoding="utf-8")
            temporary.replace(worker_path)
        if stage["target"] == "mouse_trail":
            stage["expires_at_utc"] = (datetime.now(timezone.utc)
                                       + timedelta(minutes=stage["trail_minutes"])).isoformat()
        stage["enabled"] = True
        _save_carousel_json(active_path, stage)
        if not test_mode:
            try:
                _carousel_autostart(root, True)
                powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
                subprocess.Popen(
                    [str(powershell), "-NoProfile", "-NonInteractive", "-Sta", "-WindowStyle", "Hidden",
                     "-ExecutionPolicy", "Bypass", "-File", str(root / "carousel-worker.ps1")],
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, ValueError):
                stage["enabled"] = False
                _save_carousel_json(active_path, stage)
                _carousel_autostart(root, False)
                raise
        return "carousel_started"


class Config:
    def __init__(self, directory: Path):
        self.directory = directory
        self.path = directory / "config.json"
        self.data: dict = {}
        self._lock = threading.Lock()
        self.load()

    def load(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                self.data = {}
        else:
            self.data = {}

        changed = False
        # O painel grava a identidade em %LOCALAPPDATA%\Comunicador\device.json.
        # O receptor fica em ...\Comunicador\Receptor, portanto o arquivo
        # compartilhado está exatamente um nível acima.
        shared_identity = self.directory.parent / "device.json"
        try:
            identity = json.loads(shared_identity.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            identity = {}
        shared_id = identity.get("device_id")
        if isinstance(shared_id, str) and protocolo.is_valid_uuid(shared_id):
            if self.data.get("computer_id") != shared_id:
                self.data["computer_id"] = shared_id
                changed = True
            self.data["has_panel"] = bool(identity.get("has_panel", False))
            self.data["panel_version"] = identity.get("panel_version")
            self.data["panel_uninstalled"] = bool(identity.get("panel_uninstalled", False))
            self.data["media_blocked"] = bool(identity.get("media_blocked", self.data.get("media_blocked", False)))
        elif "computer_id" not in self.data:
            self.data["computer_id"] = str(uuid.uuid4())
            changed = True
        if "computer_name" not in self.data:
            self.data["computer_name"] = socket.gethostname()
            changed = True
        if "paired_panels" not in self.data:
            self.data["paired_panels"] = {}
            changed = True
        if changed:
            self.save()
        self.cloud_worker = None

    def save(self) -> None:
        with self._lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)

    @property
    def computer_id(self) -> str:
        return self.data["computer_id"]

    @property
    def computer_name(self) -> str:
        return self.data["computer_name"]

    @property
    def has_panel(self) -> bool:
        return bool(self.data.get("has_panel", False))

    @property
    def panel_version(self) -> Optional[str]:
        value = self.data.get("panel_version")
        return value if isinstance(value, str) and value else None

    @property
    def panel_uninstalled(self) -> bool:
        return bool(self.data.get("panel_uninstalled", False))

    @property
    def media_blocked(self) -> bool:
        self.refresh_shared_preferences()
        return bool(self.data.get("media_blocked", False))

    def refresh_shared_preferences(self) -> None:
        """Panel settings can change while the receiver stays in the tray."""
        try:
            identity = json.loads((self.directory.parent / "device.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        shared_id = identity.get("device_id")
        if not isinstance(shared_id, str) or not protocolo.is_valid_uuid(shared_id):
            return
        changed = False
        if shared_id != self.computer_id:
            # O painel instalado nesta mesma conta passa a ser a identidade
            # compartilhada do computador. Um receptor que já estava aberto
            # adota o mesmo ID sem exigir reinicialização manual.
            if not identity.get("has_panel", False):
                return
            self.data["computer_id"] = shared_id
            changed = True
        has_panel = bool(identity.get("has_panel", self.data.get("has_panel", False)))
        panel_version = identity.get("panel_version", self.data.get("panel_version"))
        panel_uninstalled = bool(identity.get("panel_uninstalled", self.data.get("panel_uninstalled", False)))
        media_blocked = bool(identity.get("media_blocked", self.data.get("media_blocked", False)))
        if self.data.get("has_panel") != has_panel:
            self.data["has_panel"] = has_panel
            changed = True
        if self.data.get("panel_version") != panel_version:
            self.data["panel_version"] = panel_version
            changed = True
        if self.data.get("panel_uninstalled", False) != panel_uninstalled:
            self.data["panel_uninstalled"] = panel_uninstalled
            changed = True
        if self.data.get("media_blocked") != media_blocked:
            self.data["media_blocked"] = media_blocked
            changed = True
        if changed:
            self.save()

    def clear_panel_uninstalled_marker(self) -> None:
        """Remove the retry marker only after the cloud confirms the uninstall."""
        self.data["panel_uninstalled"] = False
        shared_path = self.directory.parent / "device.json"
        try:
            identity = json.loads(shared_path.read_text(encoding="utf-8"))
            if identity.get("device_id") != self.computer_id:
                self.save()
                return
            identity["panel_uninstalled"] = False
            temporary = shared_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(identity, indent=2, ensure_ascii=False), encoding="utf-8")
            temporary.replace(shared_path)
        except (OSError, json.JSONDecodeError):
            logging.exception("Não foi possível limpar o marcador local de desinstalação do painel.")
        self.save()

    @property
    def paired_panels(self) -> dict:
        return self.data["paired_panels"]

    def is_paired_with(self, panel_id: str) -> bool:
        return panel_id in self.paired_panels

    def token_is_valid(self, token: str) -> bool:
        return any(p.get("token") == token for p in self.paired_panels.values())

    def sender_is_owner(self, msg: dict) -> bool:
        panel_id = msg.get("panel_id")
        token = msg.get("token")
        if not panel_id or not token or self.cloud_worker is None:
            return False
        paired = self.paired_panels.get(panel_id)
        if not paired or paired.get("token") != token:
            return False
        try:
            return self.cloud_worker.is_current_owner(panel_id)
        except (OSError, urllib.error.URLError, ValueError, KeyError):
            logging.exception("Falha ao confirmar OWNER; mantendo bloqueio de mídia.")
            return False

    def is_owner_device(self) -> bool:
        if not self.computer_id or self.cloud_worker is None:
            return False
        try:
            return self.cloud_worker.is_current_owner(self.computer_id)
        except (OSError, urllib.error.URLError, ValueError, KeyError, IndexError):
            logging.exception("Falha ao confirmar se este computador é OWNER.")
            return False

    def sender_can_change_wallpaper(self, msg: dict) -> bool:
        panel_id = msg.get("panel_id")
        token = msg.get("token")
        if not panel_id or not token or self.cloud_worker is None:
            return False
        paired = self.paired_panels.get(panel_id)
        if not paired or paired.get("token") != token:
            return False
        try:
            return self.cloud_worker.can_change_wallpaper(panel_id)
        except (OSError, urllib.error.URLError, ValueError, KeyError, TypeError):
            logging.exception("Falha ao validar permissão para alterar o papel de parede.")
            return False

    def pair(self, panel_id: str, panel_name: str) -> str:
        token = uuid.uuid4().hex + uuid.uuid4().hex
        with self._lock:
            self.paired_panels[panel_id] = {
                "token": token,
                "panel_name": panel_name,
                "paired_at": datetime.now(timezone.utc).isoformat(),
            }
        self.save()
        return token

    @property
    def panel_hosts(self) -> list:
        return self.data.setdefault("panel_hosts", [])

    def remember_panel_host(self, host: str) -> None:
        if host and host not in self.panel_hosts:
            self.panel_hosts.append(host)
            self.save()

    def token_for_panel_host(self) -> Optional[str]:
        for p in self.paired_panels.values():
            if p.get("token"):
                return p["token"]
        return None

    def store_reverse_token(self, token: str, panel_name: str, panel_id: str = "") -> None:
        with self._lock:
            if panel_id:
                self.paired_panels.pop(f"reverso:{panel_name}", None)
            self.paired_panels[panel_id or f"reverso:{panel_name}"] = {
                "token": token,
                "panel_name": panel_name,
                "paired_at": datetime.now(timezone.utc).isoformat(),
            }
        self.save()


class CloudDeliveryWorker(threading.Thread):
    """Fila persistente usada quando o painel está fechado.

    A sessão anônima e o identificador ficam no diretório compartilhado do
    Comunicador, portanto painel e receptor representam o mesmo computador.
    """

    def __init__(self, config: Config, ui: "NotificationUi"):
        super().__init__(daemon=True, name="supabase-entregas")
        self.config = config
        self.ui = ui
        self._stop_event = threading.Event()
        self._session_path = config.directory.parent / "cloud_session.json"
        self._session_lock = threading.Lock()
        self._session = None
        self._auto_update_policy = "ask"
        self._last_policy_refresh = 0.0
        self._next_receiver_update_check = 0.0
        self._on_open_update_checked = False
        self._receiver_update_started = False
        self._activity_wake = threading.Event()
        self._next_device_registration = 0.0
        self._quota_retry_at = 0.0

    def stop(self):
        self._stop_event.set()

    def _json_request(self, path, method="GET", body=None, access_token=None):
        if time.monotonic() < self._quota_retry_at:
            raise OSError("Supabase suspenso por limite de tráfego; aguardando nova tentativa.")
        dados = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"apikey": SUPABASE_KEY, "Content-Type": "application/json"}
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        request = urllib.request.Request(
            SUPABASE_URL + path, data=dados, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                conteudo = response.read()
                return json.loads(conteudo.decode("utf-8")) if conteudo else None
        except urllib.error.HTTPError as exc:
            if exc.code == 402:
                self._quota_retry_at = time.monotonic() + 15 * 60
            raise

    def _download_delivery_media(self, path: str) -> bytes:
        session = self._obter_sessao()
        request = urllib.request.Request(
            f"{SUPABASE_URL}/storage/v1/object/authenticated/delivery-media/{path}",
            headers={"apikey": SUPABASE_KEY,
                     "Authorization": f"Bearer {session['access_token']}"})
        with urllib.request.urlopen(request, timeout=90) as response:
            data = response.read(max(protocolo.MAX_VIDEO_BYTES,
                                     protocolo.MAX_GIF_BYTES) + 1)
        if len(data) > max(protocolo.MAX_VIDEO_BYTES, protocolo.MAX_GIF_BYTES):
            raise ProtocolError(ErrorCode.CONTENT_BLOCKED, "Mídia remota acima do limite permitido.")
        return data

    def _delete_delivery_media(self, path: str) -> None:
        session = self._obter_sessao()
        body = json.dumps({"prefixes": [path]}).encode("utf-8")
        request = urllib.request.Request(
            f"{SUPABASE_URL}/storage/v1/object/delivery-media",
            data=body, method="DELETE",
            headers={"apikey": SUPABASE_KEY,
                     "Authorization": f"Bearer {session['access_token']}",
                     "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=15):
            pass

    def _salvar_sessao(self, session):
        temporario = self._session_path.with_name(
            f"{self._session_path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
        recuperacao = self._session_path.with_name(self._session_path.name + ".recovery")
        snapshot_retido = False
        try:
            self._session_path.parent.mkdir(parents=True, exist_ok=True)
            temporario.write_text(json.dumps(session, indent=2), encoding="utf-8")
            try:
                temporario.replace(self._session_path)
            except OSError:
                try:
                    temporario.replace(recuperacao)
                except OSError:
                    # A escrita terminou; o arquivo exclusivo também serve como
                    # cópia persistente quando o Windows impede renomeações.
                    snapshot_retido = temporario.is_file()
            else:
                try:
                    if recuperacao.stat().st_mtime_ns <= self._session_path.stat().st_mtime_ns:
                        recuperacao.unlink()
                except OSError:
                    pass
        except OSError as exc:
            logging.warning("Sessão da nuvem não pôde ser salva localmente: %s", exc)
        finally:
            if not snapshot_retido:
                try:
                    temporario.unlink(missing_ok=True)
                except OSError:
                    pass
            try:
                snapshots = self._session_snapshot_paths()
                snapshots.sort(key=lambda path: path.stat().st_mtime_ns, reverse=True)
                for antigo in snapshots[3:]:
                    try:
                        antigo.unlink()
                    except OSError:
                        pass
            except OSError:
                pass

    def _session_snapshot_paths(self):
        padrao = re.compile(
            rf"{re.escape(self._session_path.name)}\.\d+\.[0-9a-f]{{32}}\.tmp",
            re.IGNORECASE)
        return [path for path in self._session_path.parent.glob(
            self._session_path.name + ".*.tmp") if padrao.fullmatch(path.name)]

    def _ler_sessao_arquivo(self):
        recuperacao = self._session_path.with_name(self._session_path.name + ".recovery")
        arquivos = [self._session_path, recuperacao]
        try:
            arquivos.extend(self._session_snapshot_paths())
        except OSError:
            pass

        def data_modificacao(path):
            try:
                info = path.stat()
                return (info.st_mtime_ns, info.st_ctime_ns, path == recuperacao)
            except OSError:
                return (-1, -1, False)

        arquivos.sort(key=data_modificacao, reverse=True)
        for arquivo in arquivos:
            try:
                session = json.loads(arquivo.read_text(encoding="utf-8"))
                if isinstance(session, dict) and session.get("access_token"):
                    int(session.get("expires_at", 0))
                    return session
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                continue
        return None

    def _obter_sessao(self):
        if time.monotonic() < getattr(self, "_quota_retry_at", 0.0):
            raise OSError("Supabase suspenso por limite de tráfego; aguardando nova tentativa.")
        with self._session_lock:
            if self._session is None:
                self._session = self._ler_sessao_arquivo()
            agora = int(time.time())
            if self._session and int(self._session.get("expires_at", 0)) > agora + 60:
                return self._session
            salva = self._ler_sessao_arquivo()
            if salva and (self._session is None or
                          int(salva.get("expires_at", 0)) > int(self._session.get("expires_at", 0))):
                self._session = salva
                if int(self._session.get("expires_at", 0)) > agora + 60:
                    return self._session
            if self._session and self._session.get("refresh_token"):
                try:
                    self._session = self._json_request(
                        "/auth/v1/token?grant_type=refresh_token", "POST",
                        {"refresh_token": self._session["refresh_token"]})
                except urllib.error.HTTPError as exc:
                    if exc.code not in (400, 401, 403):
                        raise
                    salva = self._ler_sessao_arquivo()
                    if (salva and salva.get("refresh_token") != self._session.get("refresh_token")
                            and int(salva.get("expires_at", 0)) > agora + 60):
                        self._session = salva
                        return self._session
                    self._session = None
            if self._session is None:
                self._session = self._json_request("/auth/v1/signup", "POST", {})
            self._session["expires_at"] = agora + max(60, int(self._session.get("expires_in", 3600)))
            self._salvar_sessao(self._session)
            return self._session

    def _autorizado(self, path, method="GET", body=None):
        session = self._obter_sessao()
        try:
            return self._json_request(path, method, body, session["access_token"])
        except urllib.error.HTTPError as exc:
            if exc.code != 401:
                raise
            self._session = None
            session = self._obter_sessao()
            return self._json_request(path, method, body, session["access_token"])

    def _registrar(self):
        self.config.refresh_shared_preferences()
        self._autorizado("/rest/v1/rpc/register_device_status", "POST", {
            "p_device_id": self.config.computer_id,
            "p_machine_name": self.config.computer_name,
            "p_panel_version": self.config.panel_version,
            "p_receiver_version": RECEIVER_VERSION,
            "p_has_panel": self.config.has_panel,
            "p_media_blocked": self.config.media_blocked,
        })
        if self.config.panel_uninstalled:
            self._autorizado("/rest/v1/rpc/unregister_panel", "POST", {
                "p_device_id": self.config.computer_id,
            })
            self.config.clear_panel_uninstalled_marker()

    def is_current_owner(self, panel_id: str) -> bool:
        now = time.monotonic()
        if now < getattr(self, "_owner_state_cache_until", 0):
            owner_id = getattr(self, "_owner_device_id_cache", None)
            return bool(owner_id and str(owner_id).lower() == panel_id.lower())

        state = self._autorizado("/rest/v1/rpc/get_admin_state", "POST", {}) or []
        owner_id = next((item.get("admin_device_id") for item in state
                         if isinstance(item, dict) and item.get("admin_device_id")), None)
        self._owner_device_id_cache = owner_id
        self._owner_state_cache_until = now + 5
        return bool(owner_id and str(owner_id).lower() == panel_id.lower())

    def can_change_wallpaper(self, panel_id: str) -> bool:
        if not isinstance(panel_id, str) or not panel_id.strip():
            return False

        state = self._autorizado("/rest/v1/rpc/get_global_config", "POST", {}) or []
        config = state[0].get("config", {}) if state and isinstance(state[0], dict) else {}
        if not isinstance(config, dict):
            return False
        if config.get("permitir_papel_parede_remoto",
                      config.get("PermitirPapelParedeRemoto", True)) is False:
            return False
        if self.is_current_owner(panel_id):
            return True

        return self.has_panel_permission(panel_id, "change_wallpaper", config)

    def has_panel_permission(self, panel_id: str, permission: str, global_config=None) -> bool:
        if not isinstance(panel_id, str) or not panel_id.strip():
            return False
        if self.is_current_owner(panel_id):
            return True

        query_id = urllib.parse.quote(panel_id, safe="")
        profiles = self._autorizado(
            f"/rest/v1/panel_profiles?device_id=eq.{query_id}&select=device_id,badges") or []
        profile = next((item for item in profiles
                        if isinstance(item, dict)
                        and str(item.get("device_id", "")).lower() == panel_id.lower()), None)
        if profile is None:
            return False

        badges = profile.get("badges")
        if not isinstance(badges, list):
            return False
        role_ids = set()
        for badge in badges:
            if not isinstance(badge, dict):
                continue
            if badge.get("id") == "__individual_permissions":
                permissions = badge.get("permissoes_individuais") or []
                if isinstance(permissions, list) and permission in permissions:
                    return True
            if badge.get("id") == "admin" and permission == "remote_command":
                return True
            role_id = badge.get("role_id")
            if isinstance(role_id, str) and role_id:
                role_ids.add(role_id)

        if not role_ids:
            return False
        if global_config is None:
            state = self._autorizado("/rest/v1/rpc/get_global_config", "POST", {}) or []
            global_config = state[0].get("config", {}) if state and isinstance(state[0], dict) else {}
        if not isinstance(global_config, dict):
            return False
        roles = global_config.get("modelos_badge", global_config.get("ModelosBadge", []))
        if not isinstance(roles, list):
            return False
        return any(
            isinstance(role, dict)
            and str(role.get("id", "")) in role_ids
            and isinstance(role.get("permissoes"), list)
            and permission in role["permissoes"]
            for role in roles
        )

    def _atualizar_entrega(self, delivery_id, resposta):
        status = "responded" if resposta else "delivered"
        body = {
            "status": status,
            "delivered_at": datetime.now(timezone.utc).isoformat(),
        }
        if resposta:
            body["response_text"] = str(resposta)[:1000]
            body["responded_at"] = datetime.now(timezone.utc).isoformat()
        filtro = urllib.parse.quote(delivery_id, safe="-")
        self._autorizado(f"/rest/v1/deliveries?id=eq.{filtro}", "PATCH", body)

    def _adiar_entrega(self, delivery_id):
        filtro = urllib.parse.quote(delivery_id, safe="-")
        self._autorizado(f"/rest/v1/deliveries?id=eq.{filtro}", "PATCH", {
            "status": "pending", "delivered_at": None,
            "deliver_at": (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat(),
        })

    def _buscar_entregas(self):
        # No computador OWNER o painel é quem consome as entregas. Se este
        # receptor as reivindicar primeiro, a resposta com miniatura pode ser
        # recusada como envio ao OWNER antes de chegar ao painel.
        if getattr(self.config, "has_panel", False) and self.is_current_owner(self.config.computer_id):
            return []
        return self._autorizado(
            "/rest/v1/rpc/claim_due_deliveries", "POST", {}) or []

    def _buscar_respostas(self):
        device = urllib.parse.quote(self.config.computer_id, safe="-")
        # Painel e receptor podem compartilhar o mesmo device_id. Se o receptor
        # confirmar uma resposta administrativa, o painel perde o resultado do CMD.
        # Filtrar no servidor evita que essas respostas ocupem o limite da busca.
        filtro = urllib.parse.quote(
            "(payload->>kind.is.null,payload->>kind.neq.admin_command)", safe="")
        caminho = ("/rest/v1/deliveries?select=id,target_device_id,payload,response_text"
                   f"&sender_device_id=eq.{device}&status=eq.responded"
                   f"&sender_notified_at=is.null&or={filtro}"
                   "&order=responded_at.asc&limit=20")
        return self._autorizado(caminho) or []

    def _confirmar_resposta(self, delivery_id):
        self._autorizado("/rest/v1/rpc/acknowledge_response", "POST", {
            "p_delivery_id": delivery_id,
        })

    def _listen_realtime(self):
        try:
            import websocket
        except ImportError:
            logging.warning("websocket-client ausente; entregas usarão a busca de segurança de %s s.",
                            CLOUD_POLL_SECONDS)
            return

        retry_delay = 1
        while not self._stop_event.is_set():
            if time.monotonic() < self._quota_retry_at:
                self._stop_event.wait(self._quota_retry_at - time.monotonic())
                continue
            connection = None
            try:
                session = self._obter_sessao()
                access_token = str(session["access_token"])
                topic = f"realtime:comunicador-{self.config.computer_id}"
                reference = "1"
                url = ("wss://yofxuiajeyxeacophgdy.supabase.co/realtime/v1/websocket"
                       f"?apikey={urllib.parse.quote(SUPABASE_KEY, safe='')}&vsn=2.0.0")
                connection = websocket.create_connection(url, timeout=10, enable_multithread=True)
                connection.settimeout(2)
                join = [reference, reference, topic, "phx_join", {
                    "config": {
                        "broadcast": {"ack": False, "self": False},
                        "presence": {"enabled": False},
                        "postgres_changes": [
                            {"event": "*", "schema": "public", "table": "deliveries",
                             "filter": f"target_device_id=eq.{self.config.computer_id}", "select": ["id"]},
                            {"event": "*", "schema": "public", "table": "deliveries",
                             "filter": f"sender_device_id=eq.{self.config.computer_id}", "select": ["id"]},
                        ],
                        "private": False,
                    },
                    "access_token": access_token,
                }]
                connection.send(json.dumps(join, separators=(",", ":")))
                joined = False
                next_reference = 2
                next_heartbeat = time.monotonic() + 20
                next_auth_refresh = time.monotonic() + 45 * 60
                logging.info("Conectando canal Realtime para entregas do receptor.")

                while not self._stop_event.is_set():
                    agora = time.monotonic()
                    if agora >= next_heartbeat:
                        connection.send(json.dumps(
                            [reference, str(next_reference), "phoenix", "heartbeat", {}],
                            separators=(",", ":")))
                        next_reference += 1
                        next_heartbeat = agora + 20
                    if agora >= next_auth_refresh:
                        renewed = str(self._obter_sessao()["access_token"])
                        connection.send(json.dumps(
                            [reference, str(next_reference), topic, "access_token",
                             {"access_token": renewed}], separators=(",", ":")))
                        next_reference += 1
                        next_auth_refresh = agora + 45 * 60
                        access_token = renewed

                    try:
                        raw = connection.recv()
                    except websocket.WebSocketTimeoutException:
                        continue
                    if not raw:
                        raise OSError("Canal Realtime encerrado pelo servidor.")
                    message = json.loads(raw)
                    if not isinstance(message, list) or len(message) < 5:
                        continue
                    event, payload = message[3], message[4]
                    if event == "phx_reply" and isinstance(payload, dict):
                        if payload.get("status") == "error":
                            raise OSError(f"Inscrição Realtime recusada: {payload}")
                        if payload.get("status") == "ok":
                            joined = True
                            retry_delay = 1
                            self._activity_wake.set()
                            logging.info("Canal Realtime do receptor conectado.")
                    elif joined and event == "postgres_changes":
                        self._activity_wake.set()
                    elif event in ("phx_error", "phx_close"):
                        raise OSError("O Supabase encerrou o canal Realtime.")
            except Exception as exc:
                if not self._stop_event.is_set():
                    logging.warning("Canal Realtime indisponível; será reconectado: %s", exc)
                    self._stop_event.wait(retry_delay)
                    retry_delay = min(30, retry_delay * 2)
            finally:
                if connection is not None:
                    try:
                        connection.close()
                    except Exception:
                        pass

    def _mostrar_entrega(self, delivery):
        payload = delivery.get("payload") or {}
        delivery_id = delivery["id"]
        try:
            target_is_owner = self.is_current_owner(self.config.computer_id)
        except Exception as exc:
            logging.warning("Entrega cloud bloqueada: não foi possível validar se o destino é OWNER: %s", exc)
            self._atualizar_entrega(
                delivery_id, "Entrega recusada: não foi possível validar a proteção do OWNER.")
            return
        if target_is_owner:
            self._atualizar_entrega(
                delivery_id, "Entrega recusada: o OWNER está protegido e não recebe envios.")
            return

        if payload.get("kind") == "wallpaper_preview_request":
            sender_id = delivery.get("sender_device_id", "")
            request_id = payload.get("request_id", "")
            monitor_index = payload.get("monitor_index", -1)
            try:
                valid_request = (self.is_current_owner(sender_id)
                                 and uuid.UUID(str(request_id)).hex == str(request_id).replace("-", "").lower()
                                 and isinstance(monitor_index, int) and 0 <= monitor_index < 16)
                expires_at = datetime.fromisoformat(
                    str(payload.get("expires_at", "")).replace("Z", "+00:00"))
                valid_request = valid_request and expires_at >= datetime.now(timezone.utc)
                if valid_request:
                    image = obter_miniatura_papel_parede(self.config)
                    if image:
                        self._autorizado("/rest/v1/deliveries", "POST", {
                            "sender_device_id": self.config.computer_id,
                            "target_device_id": sender_id,
                            "deliver_at": datetime.now(timezone.utc).isoformat(),
                            "payload": {"kind": "wallpaper_preview_result",
                                        "request_id": request_id,
                                        "monitor_index": monitor_index,
                                        "image_base64": image["data_base64"]},
                        })
            except (OSError, ValueError, TypeError, urllib.error.URLError) as exc:
                logging.warning("Não foi possível responder à solicitação de miniatura: %s", exc)
            self._atualizar_entrega(delivery_id, None)
            return

        if payload.get("kind") == "active_media_snapshot_request":
            sender_id = delivery.get("sender_device_id", "")
            request_id = payload.get("request_id", "")
            try:
                expires_at = datetime.fromisoformat(
                    str(payload.get("expires_at", "")).replace("Z", "+00:00"))
                valid = (isinstance(sender_id, str) and uuid.UUID(str(request_id))
                         and expires_at.tzinfo is not None
                         and datetime.now(timezone.utc) <= expires_at
                         and self.has_panel_permission(sender_id, "send_media"))
                if valid:
                    path = self.ui._active_media_path
                    items = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else []
                    if not isinstance(items, list):
                        items = []
                    self._autorizado("/rest/v1/deliveries", "POST", {
                        "sender_device_id": self.config.computer_id,
                        "target_device_id": sender_id,
                        "deliver_at": datetime.now(timezone.utc).isoformat(),
                        "payload": {"kind": "active_media_snapshot_result",
                                    "request_id": request_id, "items": items[:16]},
                    })
            except (OSError, ValueError, TypeError, urllib.error.URLError) as exc:
                logging.warning("Não foi possível responder sobre as mídias ativas: %s", exc)
            self._atualizar_entrega(delivery_id, None)
            return

        if payload.get("kind") == "admin_command":
            threading.Thread(target=self._executar_comando_admin,
                             args=(delivery,), daemon=True,
                             name=f"comando-admin-{delivery_id[:8]}").start()
            return

        if payload.get("kind") == "persistent_image_control":
            result = self.ui.controlar_imagem(
                payload.get("image_control_id"), payload.get("image_control_action"),
                payload.get("image_control_x_percent"), payload.get("image_control_y_percent"),
                payload.get("image_control_width_percent"),
                payload.get("image_control_duration_seconds"))
            self._atualizar_entrega(delivery_id, result)
            return

        if payload.get("kind") == "active_media_snapshot_result":
            try:
                request_id = str(uuid.UUID(str(payload.get("request_id"))))
                folder = self.config.directory / "active-media-responses"
                folder.mkdir(parents=True, exist_ok=True)
                for stale in folder.glob("*.json"):
                    try:
                        if time.time() - stale.stat().st_mtime > 600:
                            stale.unlink(missing_ok=True)
                    except OSError:
                        pass
                path = folder / f"{request_id}.json"
                temporary = path.with_suffix(".tmp")
                temporary.write_text(json.dumps({
                    "sender_device_id": delivery.get("sender_device_id"),
                    "payload": payload,
                }), encoding="utf-8")
                os.replace(temporary, path)
                self._autorizado(f"/rest/v1/deliveries?id=eq.{urllib.parse.quote(delivery_id, safe='-')}",
                                 "PATCH", {"payload": {"kind": "active_media_snapshot_result"}})
            except (OSError, ValueError, TypeError, urllib.error.URLError) as exc:
                logging.warning("Falha ao entregar estado das mídias ao painel local: %s", exc)
            self._atualizar_entrega(delivery_id, None)
            return

        if payload.get("kind") not in (None, "notification"):
            # Internal requests/results are never user reminders. A stale or
            # unmatched wallpaper preview must not become a visible toast.
            self._atualizar_entrega(delivery_id, None)
            return

        if payload.get("kind") == "notification":
            image = payload.get("image")
            screen_images = payload.get("screen_images") or []
            video = payload.get("video")
            screen_videos = payload.get("screen_videos") or []
            audio = payload.get("audio")
            mode = payload.get("display_mode", "toast")
            has_media = bool(image or screen_images or video or screen_videos or audio)
            sender_id = delivery.get("sender_device_id", "")
            sender_can_change_wallpaper = False
            sender_is_owner = False
            wallpaper_modes = (
                protocolo.DISPLAY_MODE_WALLPAPER,
                protocolo.DISPLAY_MODE_LOCK_SCREEN,
                protocolo.DISPLAY_MODE_RESTORE_WALLPAPER,
            )
            if mode in wallpaper_modes:
                try:
                    sender_can_change_wallpaper = self.can_change_wallpaper(sender_id)
                except (OSError, urllib.error.URLError, ValueError, IndexError, KeyError) as exc:
                    logging.warning("Não foi possível validar a permissão de papel de parede: %s", exc)
            elif has_media and self.config.media_blocked:
                try:
                    sender_is_owner = self.is_current_owner(sender_id)
                except (OSError, urllib.error.URLError, ValueError, IndexError, KeyError) as exc:
                    logging.warning("Não foi possível validar o OWNER da entrega cloud: %s", exc)

            if mode in wallpaper_modes:
                if not sender_can_change_wallpaper:
                    self._atualizar_entrega(
                        delivery_id, "Ação recusada: este painel não tem permissão para alterar o papel de parede ou a tela de bloqueio.")
                    return
                if mode == protocolo.DISPLAY_MODE_RESTORE_WALLPAPER:
                    try:
                        restaurar_papel_parede(self.config)
                        result = "Papel de parede restaurado."
                    except (OSError, ValueError, KeyError, TypeError) as exc:
                        result = f"Não foi possível restaurar o papel de parede: {exc}"
                    self._atualizar_entrega(delivery_id, result)
                    return
                try:
                    _resolver_midias_cache(payload, self.config,
                                           self._download_delivery_media,
                                           self._delete_delivery_media)
                except ProtocolError as exc:
                    logging.warning("Entrega cloud %s recusada: %s", delivery_id, exc)
                    self._atualizar_entrega(delivery_id, "A imagem não está completa no cache local; a entrega não foi exibida.")
                    return
                except (OSError, urllib.error.URLError) as exc:
                    logging.warning("Download da mídia %s será repetido: %s", delivery_id, exc)
                    self._adiar_entrega(delivery_id)
                    return
                if not image:
                    self._atualizar_entrega(delivery_id, "Ação recusada: a imagem não foi recebida.")
                    return
                try:
                    if mode == protocolo.DISPLAY_MODE_LOCK_SCREEN:
                        aplicar_tela_bloqueio(image, self.config)
                        result = "Tela de bloqueio atualizada."
                    else:
                        aplicar_papel_parede(image, self.config)
                        result = "Papel de parede atualizado."
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    result = f"Não foi possível aplicar a imagem: {exc}"
                self._atualizar_entrega(delivery_id, result)
                return

            if has_media and self.config.media_blocked and not sender_is_owner:
                image = None
                screen_images = []
                video = None
                screen_videos = []
                audio = None
                mode = "toast"
                if not payload.get("title"):
                    payload["title"] = "Mídia bloqueada neste computador"
                if not payload.get("message"):
                    payload["message"] = "Este computador bloqueou a mídia enviada."
            elif has_media:
                try:
                    _resolver_midias_cache(payload, self.config,
                                           self._download_delivery_media,
                                           self._delete_delivery_media)
                    image = payload.get("image")
                    screen_images = payload.get("screen_images") or []
                    video = payload.get("video")
                    screen_videos = payload.get("screen_videos") or []
                    audio = payload.get("audio")
                except ProtocolError as exc:
                    logging.warning("Entrega cloud %s recusada: %s", delivery_id, exc)
                    self._atualizar_entrega(delivery_id, "A mídia não está completa no cache local; a entrega não foi exibida.")
                    return
                except (OSError, urllib.error.URLError) as exc:
                    logging.warning("Download da mídia %s será repetido: %s", delivery_id, exc)
                    self._adiar_entrega(delivery_id)
                    return

        def concluir(resposta):
            threading.Thread(
                target=self._atualizar_entrega, args=(delivery_id, resposta),
                daemon=True, name=f"resposta-cloud-{delivery_id[:8]}").start()

        self.ui.mostrar(
            payload.get("sender", "Comunicador"), payload.get("title", "Lembrete"),
            payload.get("message", ""), bool(payload.get("allow_reply", True)),
            concluir,
            buttons=payload.get("buttons"),
            display_mode=mode if payload.get("kind") == "notification" else payload.get("display_mode", "toast"),
            image=image if payload.get("kind") == "notification" else None,
            screen_images=screen_images if payload.get("kind") == "notification" else None,
            image_duration_seconds=payload.get("image_duration_seconds"),
            allow_manual_close=payload.get("allow_manual_close"),
            appearance=payload.get("appearance") or {},
            video=video if payload.get("kind") == "notification" else None,
            screen_videos=screen_videos if payload.get("kind") == "notification" else None,
            video_loop=payload.get("video_loop", False),
            audio=audio if payload.get("kind") == "notification" else None,
            audio_loop=payload.get("audio_loop", False),
            confirmation_required=payload.get("confirmation_required", False))

    def _executar_comando_admin(self, delivery):
        """Executa CMD remoto somente para OWNER ou painel com permissão remota."""
        payload = delivery.get("payload") or {}
        command = payload.get("command")
        if command in {"run_cmd", "cancel_cmd"}:
            try:
                sender_id = delivery.get("sender_device_id", "")
                request_id = payload.get("request_id")
                if not self.has_panel_permission(sender_id, "remote_command"):
                    result = "Comando recusado: o remetente não tem permissão para CMD remoto."
                elif not remote_command_is_fresh(payload.get("expires_at")):
                    result = "Pedido de cancelamento expirado." if command == "cancel_cmd" else "Comando expirado. Envie novamente."
                elif command == "cancel_cmd":
                    result = "Pedido de cancelamento recebido pelo computador." if request_remote_command_cancel(request_id) \
                        else "Pedido de cancelamento inválido."
                else:
                    result = executar_cmd_local(payload.get("line"), request_id)
                logging.info("CMD remoto %s de %s", "recusado" if result.startswith("Comando recusado") else "concluído",
                             delivery.get("sender_device_id", "remetente"))
                self._atualizar_entrega(delivery["id"], result)
            except (OSError, ValueError, urllib.error.URLError, IndexError, KeyError) as exc:
                logging.warning("CMD remoto recusado: validação da permissão indisponível: %s", exc)
                self._atualizar_entrega(delivery["id"], "Comando recusado: não foi possível validar a permissão.")
            return
        base = "https://raw.githubusercontent.com/enzoicao2-star/COMUNICADOR/main"
        relative = {
            "install_panel": "ABRIR_COMUNICADOR.bat",
            "reinstall_receiver": "receiver/INSTALAR_RECEPTOR.bat",
        }.get(command)
        if not relative:
            self._atualizar_entrega(delivery["id"], "Comando incompatível com uma máquina somente receptora.")
            return
        try:
            request = urllib.request.Request(
                f"{base}/{relative}?t={int(time.time())}",
                headers={"User-Agent": "Comunicador-Receiver"})
            with urllib.request.urlopen(request, timeout=30) as response:
                content = response.read(2 * 1024 * 1024 + 1)
            if not content or len(content) > 2 * 1024 * 1024:
                raise ValueError("O instalador baixado está vazio ou excede o limite permitido.")
            installer = Path(tempfile.gettempdir()) / f"Comunicador-{command}-{uuid.uuid4().hex[:8]}.bat"
            installer.write_bytes(content)
            if b"REPO_RAW" not in content and command == "install_panel":
                raise ValueError("O arquivo recebido não parece ser o instalador oficial do painel.")
            startupinfo = None
            if os.name == "nt":
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = 0  # SW_HIDE
            subprocess.Popen(
                ["cmd.exe", "/d", "/c", str(installer)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                startupinfo=startupinfo,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                close_fds=True)
            resposta = "Instalador oficial iniciado neste computador."
            logging.info("Comando administrativo %s iniciado por %s", command,
                         delivery.get("sender_device_id", "remetente"))
            self._atualizar_entrega(delivery["id"], resposta)
        except (OSError, ValueError, urllib.error.URLError, subprocess.SubprocessError) as exc:
            logging.exception("Falha no comando administrativo %s", command)
            self._atualizar_entrega(delivery["id"], f"Falha ao iniciar o instalador: {exc}"[:1000])

    def _mostrar_resposta(self, delivery):
        payload = delivery.get("payload") or {}
        if payload.get("kind") == "admin_command":
            return
        self._confirmar_resposta(delivery["id"])
        if (payload.get("kind") not in (None, "notification")
                or delivery.get("response_text") in (
                    "Miniatura recebida.", "Solicitação de miniatura processada.")):
            return
        texto = delivery.get("response_text") or "O usuário confirmou o recebimento."
        self.ui.mostrar(
            "Comunicador", f"Resposta: {payload.get('title', 'mensagem')}", texto,
            False, lambda _resultado: None, display_mode="toast")

    @staticmethod
    def _policy_value(config, snake_key, pascal_key):
        for key in (snake_key, pascal_key):
            value = config.get(key)
            if value in ("ask", "on_open", "available"):
                return value
        return "ask"

    def _atualizar_receptor_automaticamente(self):
        agora = time.monotonic()
        if self._receiver_update_started:
            return

        if agora >= self._last_policy_refresh and agora >= self._quota_retry_at:
            self._last_policy_refresh = agora + 60
            try:
                state = self._autorizado("/rest/v1/rpc/get_global_config", "POST", {}) or []
                config = state[0].get("config", {}) if state and isinstance(state[0], dict) else {}
                if isinstance(config, dict):
                    nova_politica = self._policy_value(
                        config, "politica_atualizacao_receptor", "PoliticaAtualizacaoReceptor")
                    if nova_politica != self._auto_update_policy:
                        self._auto_update_policy = nova_politica
                        self._on_open_update_checked = False
                        self._next_receiver_update_check = agora
            except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError) as exc:
                logging.info("Política de atualização do receptor indisponível: %s", exc)
                return

        politica = self._auto_update_policy
        deve_verificar = (
            politica == "on_open" and not self._on_open_update_checked
            or politica == "available" and agora >= self._next_receiver_update_check
        )
        if not deve_verificar:
            return

        self._next_receiver_update_check = agora + 120
        try:
            teste = "comunicador-teste" in str(self.config.directory).casefold()
            base = "https://raw.githubusercontent.com/enzoicao2-star/COMUNICADOR/main/"
            manifest_path = "release/teste/receiver/version.json" if teste else "receiver/version.json"
            installer_path = "release/teste/INSTALAR_RECEPTOR_TESTE.bat" if teste else "receiver/INSTALAR_RECEPTOR.bat"
            request = urllib.request.Request(
                f"{base}{manifest_path}?t={int(time.time())}",
                headers={"User-Agent": "Comunicador-Receiver"})
            with urllib.request.urlopen(request, timeout=15) as response:
                manifest = json.loads(response.read(16 * 1024 + 1).decode("utf-8"))
            version = str(manifest.get("version", ""))
            if not re.fullmatch(r"\d+(?:\.\d+){2,3}", version):
                raise ValueError("manifesto de versão do receptor inválido")
            if tuple(int(part) for part in version.split(".")) <= tuple(
                    int(part) for part in RECEIVER_VERSION.split(".")):
                if politica == "on_open":
                    self._on_open_update_checked = True
                return

            request = urllib.request.Request(
                f"{base}{installer_path}?t={int(time.time())}",
                headers={"User-Agent": "Comunicador-Receiver"})
            with urllib.request.urlopen(request, timeout=30) as response:
                installer_bytes = response.read(2 * 1024 * 1024 + 1)
            if not installer_bytes or len(installer_bytes) > 2 * 1024 * 1024 \
                    or b"--automatic" not in installer_bytes:
                raise ValueError("instalador automático do receptor inválido")

            installer = Path(tempfile.gettempdir()) / f"Comunicador-atualizacao-receptor-{uuid.uuid4().hex[:8]}.bat"
            installer.write_bytes(installer_bytes)
            command = f'""{installer}" --automatic"'
            startupinfo = None
            if os.name == "nt":
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = 0
            subprocess.Popen(
                ["cmd.exe", "/d", "/s", "/c", command],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                startupinfo=startupinfo,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                close_fds=True)
            self._receiver_update_started = True
            logging.info("Atualização automática do receptor %s iniciada em segundo plano.", version)
        except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError, subprocess.SubprocessError) as exc:
            logging.warning("Não foi possível verificar/baixar a atualização automática do receptor: %s", exc)
            if politica == "on_open":
                self._on_open_update_checked = False

    def run(self):
        threading.Thread(target=self._listen_realtime, daemon=True,
                         name="supabase-realtime-entregas").start()
        while not self._stop_event.is_set():
            try:
                heartbeat = self.config.directory / "receiver-heartbeat"
                heartbeat.touch()
                local_inbox = self.config.directory / "panel-forwarded-deliveries"
                if local_inbox.exists():
                    for local_file in list(local_inbox.glob("*.json"))[:8]:
                        try:
                            forwarded = json.loads(local_file.read_text(encoding="utf-8"))
                            self._mostrar_entrega(forwarded)
                            local_file.unlink(missing_ok=True)
                        except (OSError, ValueError, TypeError, KeyError) as exc:
                            logging.warning("Entrega local será tentada novamente: %s", exc)
                self._atualizar_receptor_automaticamente()
                if time.monotonic() >= self._quota_retry_at:
                    if time.monotonic() >= self._next_device_registration:
                        self._registrar()
                        self._next_device_registration = time.monotonic() + 20
                    self._activity_wake.clear()
                    for delivery in self._buscar_entregas():
                        self._mostrar_entrega(delivery)
                    for delivery in self._buscar_respostas():
                        self._mostrar_resposta(delivery)
            except (OSError, ValueError, KeyError, urllib.error.URLError) as exc:
                logging.warning("Sincronização Supabase indisponível: %s", exc)
            self._activity_wake.wait(CLOUD_POLL_SECONDS)

# --------------------------------------------------------------------------- notificações (UI)

class NotificationUi:
    """Interface Tkinter das notificações. Roda inteiramente na thread principal;
    threads de rede só enfileiram pedidos via `mostrar()` (thread-safe)."""

    def __init__(self, test_mode: bool, config_dir: Optional[Path] = None):
        self.test_mode = test_mode
        self._pending: "queue.Queue[tuple]" = queue.Queue()
        self._pending_image_controls: "queue.Queue[tuple]" = queue.Queue()
        self._active_pinned_images: dict[str, dict] = {}
        self._root = None
        self._pinned_image_path = config_dir / "pinned-image.json" if config_dir else None
        self._active_media_path = config_dir / "active-media.json" if config_dir else None
        self._active_media_controls_path = config_dir / "active-media-controls" if config_dir else None
        self._write_active_media_snapshot()
        if not test_mode:
            import tkinter as tk
            self._tk = tk
            self._root = tk.Tk()
            self._root.withdraw()
            self._root.after(100, self._poll)
            if self._pinned_image_path is not None:
                self._root.after(500, self._restaurar_imagem_fixada)

    def _restaurar_imagem_fixada(self):
        caminho = self._pinned_image_path
        if caminho is None or not caminho.exists():
            return
        try:
            estado = json.loads(caminho.read_text(encoding="utf-8"))
            imagens = estado.get("screen_images")
            if not isinstance(imagens, list) or not imagens:
                caminho.unlink(missing_ok=True)
                return
            self._exibir_imagens_monitores(
                "Comunicador", "", "", False, lambda _resultado: None, [], None,
                imagens, None, True, estado.get("appearance") or {})
        except (OSError, ValueError, TypeError, KeyError):
            logging.exception("Não foi possível restaurar a imagem fixada.")

    def mostrar(
            self, sender: str, title: str, message: str, allow_reply: bool, on_result,
            buttons=None, display_mode="toast", image=None, screen_images=None,
            image_duration_seconds=None, allow_manual_close=None, appearance=None,
            video=None, screen_videos=None, video_loop=False, audio=None, audio_loop=False,
            confirmation_required=False):
        """Agenda a exibição de um aviso. `on_result(reply_text_or_None)` é chamado
        quando o usuário responde, clica num botão, fecha a janela, ou o tempo esgota."""
        if self.test_mode:
            resposta_teste = (buttons or [{}])[0].get("label") if buttons else (
                "Recebido automaticamente (modo de teste)." if allow_reply else
                "Confirmado" if confirmation_required else None)
            on_result(resposta_teste)
            return
        self._pending.put((
            sender, title, message, allow_reply, on_result, buttons or [], display_mode,
            image, screen_images or [], image_duration_seconds, allow_manual_close,
            appearance or {}, video, screen_videos or [], video_loop, audio, audio_loop,
            confirmation_required))

    def controlar_imagem(self, image_id, action, x_percent=None, y_percent=None,
                         width_percent=None, duration_seconds=None):
        if not isinstance(image_id, str) or not image_id.strip() or len(image_id) > 64:
            return "Identificador da imagem inválido."
        if action not in {"move", "resize", "remove", "set_timeout"}:
            return "Ação de controle de imagem inválida."

        def percentual_valido(valor, minimo, maximo):
            return (isinstance(valor, (int, float)) and not isinstance(valor, bool)
                    and math.isfinite(valor) and minimo <= valor <= maximo)

        if action == "move" and not (
                percentual_valido(x_percent, 0, 100) and percentual_valido(y_percent, 0, 100)):
            return "Posição da imagem inválida."
        if action == "resize" and not percentual_valido(
                width_percent, protocolo.MIN_IMAGE_WIDTH_PERCENT, protocolo.MAX_IMAGE_WIDTH_PERCENT):
            return "Tamanho da imagem inválido."
        if action == "set_timeout" and (not isinstance(duration_seconds, int)
                or isinstance(duration_seconds, bool) or not 1 <= duration_seconds <= 86400):
            return "Informe de 1 a 86400 segundos para remover a imagem."
        if self.test_mode or self._root is None:
            return "Receptor sem uma imagem ativa para controlar."
        resposta = queue.Queue(maxsize=1)
        self._pending_image_controls.put((image_id, action, x_percent, y_percent,
                                          width_percent, duration_seconds, resposta))
        try:
            return resposta.get(timeout=10)
        except queue.Empty:
            return "O Receptor demorou para aplicar o controle da imagem."

    def _poll(self):
        if self._active_media_controls_path is not None:
            try:
                for command_file in list(self._active_media_controls_path.glob("*.json"))[:16]:
                    try:
                        command = json.loads(command_file.read_text(encoding="utf-8"))
                        self._controlar_imagem_na_ui(
                            command.get("image_control_id"), command.get("image_control_action"),
                            command.get("image_control_x_percent"), command.get("image_control_y_percent"),
                            command.get("image_control_width_percent"),
                            command.get("image_control_duration_seconds"))
                    except (OSError, ValueError, TypeError):
                        logging.exception("Falha ao aplicar controle local de mídia.")
                    finally:
                        command_file.unlink(missing_ok=True)
            except OSError:
                logging.exception("Falha ao consultar controles locais de mídia.")
        try:
            while True:
                item = self._pending.get_nowait()
                try:
                    self._exibir_janela(*item)
                except Exception:
                    logging.exception("Falha isolada ao montar uma janela de notificação.")
                    try:
                        item[4](None)
                    except Exception:
                        logging.exception("Falha ao devolver o resultado da notificação.")
        except queue.Empty:
            pass
        try:
            while True:
                image_id, action, x_percent, y_percent, width_percent, duration_seconds, resposta = \
                    self._pending_image_controls.get_nowait()
                try:
                    resposta.put_nowait(self._controlar_imagem_na_ui(
                        image_id, action, x_percent, y_percent, width_percent, duration_seconds))
                except Exception as exc:
                    logging.exception("Falha ao controlar imagem fixada.")
                    resposta.put_nowait(f"Não foi possível controlar a imagem: {exc}")
        except queue.Empty:
            pass
        self._root.after(100, self._poll)

    def _salvar_controle_imagem_fixada(self, image_id, remover, item=None):
        caminho = self._pinned_image_path
        if caminho is None or not caminho.exists():
            return
        try:
            estado = json.loads(caminho.read_text(encoding="utf-8"))
            imagens = estado.get("screen_images")
            if not isinstance(imagens, list):
                return
            if remover:
                imagens = [imagem for imagem in imagens
                           if imagem.get("persistent_id") != image_id]
            else:
                for imagem in imagens:
                    if imagem.get("persistent_id") == image_id:
                        for chave in ("x_percent", "y_percent", "width_percent"):
                            imagem[chave] = item.get(chave)
            if not imagens:
                caminho.unlink(missing_ok=True)
                return
            estado["screen_images"] = imagens
            temporario = caminho.with_suffix(".tmp")
            temporario.write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
            os.replace(temporario, caminho)
        except (OSError, ValueError, TypeError):
            logging.exception("Não foi possível salvar o controle da imagem fixada.")

    def _write_active_media_snapshot(self):
        """Keep the receiver's actual visible windows in a local, replaceable file."""
        if self._active_media_path is None:
            return
        try:
            items = []
            for image_id, active in self._active_pinned_images.items():
                window, monitor = active["window"], active["monitor"]
                if not window.winfo_exists():
                    continue
                item = active["item"]
                placement = next((entry for entry in active.get("janelas", [])
                                  if entry[0] is window), None)
                if placement is None:
                    width, height = window.winfo_width(), window.winfo_height()
                    x, y = window.winfo_x(), window.winfo_y()
                else:
                    _, _, x, y, width, height = placement
                items.append({
                    "id": image_id, "name": item["image"].get("name", "Imagem"),
                    "monitor_index": monitor["index"],
                    "x_percent": item.get("x_percent", 50),
                    "y_percent": item.get("y_percent", 50),
                    "width_percent": item.get("width_percent", 70),
                    "left_percent": max(0, 100 * (x - monitor["x"]) / monitor["width"]),
                    "top_percent": max(0, 100 * (y - monitor["y"]) / monitor["height"]),
                    "display_width_percent": min(100, 100 * width / monitor["width"]),
                    "display_height_percent": min(100, 100 * height / monitor["height"]),
                    "thumbnail_base64": active.get("thumbnail_base64", ""),
                    "expires_at": active.get("expires_at"),
                    "keep_until_removed": bool(item.get("keep_until_removed")),
                })
            self._active_media_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._active_media_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, self._active_media_path)
        except (OSError, ValueError, TypeError):
            logging.exception("Não foi possível salvar a lista local das mídias na tela.")

    @staticmethod
    def _miniatura_imagem(image):
        try:
            from PIL import Image
            raw = base64.b64decode(image["data_base64"], validate=True)
            with Image.open(io.BytesIO(raw)) as source:
                source.thumbnail((320, 180))
                thumbnail = source.convert("RGB")
                output = io.BytesIO()
                thumbnail.save(output, "JPEG", quality=65, optimize=True)
                return base64.b64encode(output.getvalue()).decode("ascii")
        except (KeyError, ValueError, OSError, TypeError):
            logging.warning("Não foi possível criar a miniatura da mídia ativa.")
            return ""

    def _controlar_imagem_na_ui(self, image_id, action, x_percent, y_percent,
                               width_percent, duration_seconds=None):
        ativo = self._active_pinned_images.get(image_id)
        if ativo is None:
            return "A imagem não está mais na tela."
        janela = ativo["window"]
        item = ativo["item"]
        monitor = ativo["monitor"]

        if action == "remove":
            if ativo.get("timeout_after_id"):
                try:
                    janela.after_cancel(ativo["timeout_after_id"])
                except self._tk.TclError:
                    pass
            try:
                janela.destroy()
            except self._tk.TclError:
                pass
            janelas = ativo.get("janelas")
            if janelas is not None:
                janelas[:] = [entrada for entrada in janelas if entrada[0] is not janela]
            self._active_pinned_images.pop(image_id, None)
            self._salvar_controle_imagem_fixada(image_id, remover=True)
            self._write_active_media_snapshot()
            if janelas is not None and not janelas and ativo.get("on_empty"):
                ativo["on_empty"]()
            return "Imagem removida."

        if action == "set_timeout":
            if ativo.get("timeout_after_id"):
                try:
                    janela.after_cancel(ativo["timeout_after_id"])
                except self._tk.TclError:
                    pass
            ativo["expires_at"] = (datetime.now(timezone.utc)
                                   + timedelta(seconds=duration_seconds)).isoformat()
            ativo["timeout_after_id"] = janela.after(
                duration_seconds * 1000,
                lambda: self._controlar_imagem_na_ui(image_id, "remove", None, None, None))
            self._salvar_controle_imagem_fixada(image_id, remover=True)
            self._write_active_media_snapshot()
            return f"Imagem será removida em {duration_seconds} segundo(s)."

        if action == "move":
            item["x_percent"] = x_percent
            item["y_percent"] = y_percent
        elif action == "resize":
            tamanho_anterior = item.get("width_percent", 70)
            item["width_percent"] = width_percent
            item.setdefault("x_percent", 50)
            item.setdefault("y_percent", 50)
            quadros = self._fotos_tk(
                item["image"], monitor["width"] * width_percent / 100,
                monitor["height"] * .9)
            if not quadros:
                item["width_percent"] = tamanho_anterior
                return "Não foi possível redimensionar esta imagem."
            ativo["frame_state"]["frames"] = quadros
            ativo["frame_state"]["indice"] = 0
            ativo["label"].configure(image=quadros[0][0])
            janela._image_refs = [quadro for quadro, _ in quadros]
        else:
            return "Ação de controle de imagem desconhecida."

        foto = ativo["frame_state"]["frames"][0][0]
        largura, altura = foto.width(), foto.height()
        x_porcento = item.get("x_percent")
        y_porcento = item.get("y_percent")
        centro_x = monitor["x"] + round(monitor["width"] * x_porcento / 100)
        centro_y = monitor["y"] + round(monitor["height"] * y_porcento / 100)
        x = min(max(monitor["x"], centro_x - largura // 2),
                monitor["x"] + monitor["width"] - largura)
        y = min(max(monitor["y"], centro_y - altura // 2),
                monitor["y"] + monitor["height"] - altura)
        janela.geometry(f"{largura}x{altura}{x:+d}{y:+d}")
        if ativo.get("janelas") is not None:
            for indice, entrada in enumerate(ativo["janelas"]):
                if entrada[0] is janela:
                    ativo["janelas"][indice] = (janela, monitor, x, y, largura, altura)
                    break
        self._salvar_controle_imagem_fixada(image_id, remover=False, item=item)
        self._write_active_media_snapshot()
        return "Imagem atualizada."

    @staticmethod
    def _aparencia(appearance):
        transicao = appearance.get("visual_transition") or {}
        return {
            "accent_color": appearance.get("accent_color", "#0067C0"),
            "font_scale_percent": appearance.get("font_scale_percent", 100),
            "play_sound": appearance.get("play_sound", True),
            "sound_type": appearance.get("sound_type", "information"),
            "toast_duration_seconds": appearance.get("toast_duration_seconds", NO_REPLY_AUTO_CLOSE_SECONDS),
            "toast_position": appearance.get("toast_position", "bottom_right"),
            "visual_transition": {
                "entrance_effect": transicao.get("entrance_effect", "none"),
                "exit_effect": transicao.get("exit_effect", "none"),
                "entrance_speed_percent": transicao.get("entrance_speed_percent", 100),
                "exit_speed_percent": transicao.get("exit_speed_percent", 100),
                "entrance_timing_mode": transicao.get("entrance_timing_mode", "speed"),
                "exit_timing_mode": transicao.get("exit_timing_mode", "speed"),
                "entrance_duration_ms": transicao.get("entrance_duration_ms", 600),
                "exit_duration_ms": transicao.get("exit_duration_ms", 600),
                "block_close_during_transition": transicao.get("block_close_during_transition", True),
            },
        }

    @staticmethod
    def _tocar_som(tipo="information"):
        if os.name != "nt":
            return
        try:
            import winsound
            codigo = {
                "warning": winsound.MB_ICONEXCLAMATION,
                "error": winsound.MB_ICONHAND,
            }.get(tipo, winsound.MB_ICONASTERISK)
            winsound.MessageBeep(codigo)
        except Exception:
            logging.debug("Som da notificação não pôde ser reproduzido.")

    @staticmethod
    def _monitor_por_indice(indice):
        monitores = obter_monitores()
        return next((m for m in monitores if m["index"] == indice), None) \
            or next((m for m in monitores if m["primary"]), None) \
            or (monitores[0] if monitores else {
                "index": 0, "width": 1280, "height": 720, "x": 0, "y": 0, "primary": True})

    @staticmethod
    def _fotos_tk(imagem_obj, largura_maxima, altura_maxima):
        from PIL import Image, ImageSequence, ImageTk

        dados = base64.b64decode(imagem_obj["data_base64"], validate=True)
        fotos = []
        with Image.open(io.BytesIO(dados)) as original:
            filtro = getattr(Image, "Resampling", Image).LANCZOS
            limite_largura = max(1, int(largura_maxima))
            limite_altura = max(1, int(altura_maxima))
            escala = min(limite_largura / max(1, original.width),
                         limite_altura / max(1, original.height))
            tamanho = (max(1, round(original.width * escala)),
                       max(1, round(original.height * escala)))
            for quadro in ImageSequence.Iterator(original):
                imagem = quadro.convert("RGBA")
                if tamanho != imagem.size:
                    imagem = imagem.resize(tamanho, filtro)
                duracao = max(20, int(quadro.info.get("duration", original.info.get("duration", 100))))
                fotos.append((ImageTk.PhotoImage(imagem), duracao))
        return fotos

    def _exibir_janela(
            self, sender, title, message, allow_reply, on_result, buttons=None,
            display_mode="toast", image=None, screen_images=None,
            image_duration_seconds=None, allow_manual_close=None, appearance=None,
            video=None, screen_videos=None, video_loop=False, audio=None, audio_loop=False,
            confirmation_required=False):
        if display_mode in (protocolo.DISPLAY_MODE_WALLPAPER, protocolo.DISPLAY_MODE_LOCK_SCREEN):
            # O tratamento de rede aplica a imagem do sistema antes de chegar aqui.
            on_result(None)
            return
        visual = self._aparencia(appearance or {})
        if display_mode == protocolo.DISPLAY_MODE_CENTER_IMAGE:
            self._exibir_imagens_monitores(
                sender, title, message, allow_reply, on_result, buttons or [], image,
                screen_images or [], image_duration_seconds or 15,
                allow_manual_close is not False, visual)
            return
        if display_mode == protocolo.DISPLAY_MODE_CENTER_VIDEO:
            self._reproduzir_midia_windows(
                on_result, video=video, screen_videos=screen_videos or [],
                repetir=bool(video_loop), duracao=image_duration_seconds,
                permitir_fechar=allow_manual_close is not False,
                transicao_visual=visual["visual_transition"])
            return
        if display_mode == protocolo.DISPLAY_MODE_AUDIO:
            self._reproduzir_midia_windows(
                on_result, audio=audio, repetir=bool(audio_loop),
                duracao=image_duration_seconds, permitir_fechar=False)
            return
        if display_mode == protocolo.DISPLAY_MODE_CENTER_ALERT:
            self._exibir_alerta_obrigatorio(sender, title, message, on_result, appearance or {})
            return

        if (display_mode in {protocolo.DISPLAY_MODE_TOAST, protocolo.DISPLAY_MODE_CENTER_MESSAGE}
                and not confirmation_required and not allow_reply and not buttons
                and visual["sound_type"] in {"warning", "error"} and os.name == "nt"):
            import ctypes
            icone = 0x10 if visual["sound_type"] == "error" else 0x30
            corpo = f"{title}\n\n{message}" if title else message
            ctypes.windll.user32.MessageBoxW(None, corpo, sender, icone | 0x00040000)
            on_result(None)
            return

        self._exibir_toast(sender, title, message, allow_reply, on_result, buttons or [], appearance or {},
                           centralizado=display_mode == protocolo.DISPLAY_MODE_CENTER_MESSAGE,
                           confirmation_required=confirmation_required)

    @staticmethod
    def _gravar_midia_temporaria(conteudo):
        mime = conteudo.get("mime_type", "")
        extensao = {
            "video/mp4": ".mp4", "video/x-ms-wmv": ".wmv",
            "audio/mpeg": ".mp3", "audio/wav": ".wav",
        }.get(mime, ".bin")
        dados = base64.b64decode(conteudo["data_base64"], validate=True)
        pasta = Path(tempfile.gettempdir()) / "Comunicador" / "midia"
        pasta.mkdir(parents=True, exist_ok=True)
        caminho = pasta / f"{uuid.uuid4().hex}{extensao}"
        caminho.write_bytes(dados)
        return caminho

    @staticmethod
    def _script_player_path():
        pasta = Path(tempfile.gettempdir()) / "Comunicador"
        pasta.mkdir(parents=True, exist_ok=True)
        caminho = pasta / f"media-player-{RECEIVER_VERSION}.ps1"
        caminho.write_text(MEDIA_PLAYER_SCRIPT, encoding="utf-8")
        return caminho

    def _reproduzir_midia_windows(
            self, on_result, video=None, screen_videos=None, repetir=False,
            duracao=None, permitir_fechar=True, audio=None, transicao_visual=None):
        if os.name != "nt":
            on_result(None)
            return

        itens = []
        if audio is not None:
            itens.append(("audio", audio, self._monitor_por_indice(0), 100))
        elif screen_videos:
            for item in screen_videos:
                itens.append((
                    "video", item["video"],
                    self._monitor_por_indice(item.get("monitor_index", 0)),
                    item.get("width_percent", 70)))
        elif video is not None:
            itens.append(("video", video, self._monitor_por_indice(0), 70))

        if not itens:
            on_result(None)
            return

        temporarios = []
        processos = []
        try:
            script = self._script_player_path()
            for tipo, conteudo, monitor, percentual in itens:
                arquivo = self._gravar_midia_temporaria(conteudo)
                temporarios.append(arquivo)
                comando = [
                    "powershell.exe", "-NoProfile", "-NonInteractive",
                    "-ExecutionPolicy", "Bypass", "-STA", "-File", str(script),
                    "-MediaPath", str(arquivo), "-Kind", tipo,
                    "-X", str(monitor.get("x", 0)), "-Y", str(monitor.get("y", 0)),
                    "-MonitorWidth", str(max(1, monitor.get("width", 1280))),
                    "-MonitorHeight", str(max(1, monitor.get("height", 720))),
                    "-WidthPercent", str(percentual),
                      "-DurationSeconds", str(float(duracao or 0)),
                ]
                if tipo == "video":
                    transicao = transicao_visual or {}
                    comando.extend([
                        "-TransitionIn", str(transicao.get("entrance_effect", "none")),
                        "-TransitionOut", str(transicao.get("exit_effect", "none")),
                        "-InSpeedPercent", str(transicao.get("entrance_speed_percent", 100)),
                        "-OutSpeedPercent", str(transicao.get("exit_speed_percent", 100)),
                        "-InTimingMode", str(transicao.get("entrance_timing_mode", "speed")),
                        "-OutTimingMode", str(transicao.get("exit_timing_mode", "speed")),
                        "-InDurationMs", str(transicao.get("entrance_duration_ms", 600)),
                        "-OutDurationMs", str(transicao.get("exit_duration_ms", 600)),
                    ])
                    if transicao.get("block_close_during_transition", True):
                        comando.append("-BlockCloseDuringTransition")
                if repetir:
                    comando.append("-Loop")
                if permitir_fechar:
                    comando.append("-AllowClose")
                processos.append(subprocess.Popen(
                    comando, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
        except Exception:
            logging.exception("Não foi possível iniciar a reprodução da mídia recebida.")
            for caminho in temporarios:
                try:
                    caminho.unlink(missing_ok=True)
                except OSError:
                    pass
            on_result(None)
            return

        def aguardar():
            for processo in processos:
                try:
                    processo.wait()
                except Exception:
                    logging.exception("Falha ao aguardar o player de mídia.")
            for caminho in temporarios:
                try:
                    caminho.unlink(missing_ok=True)
                except OSError:
                    pass
            on_result(None)

        threading.Thread(target=aguardar, daemon=True, name="reproducao-midia").start()

    def _nova_janela(self):
        tk = self._tk
        win = tk.Toplevel(self._root)
        win.title(APP_NAME)
        win.attributes("-topmost", True)
        win.resizable(False, False)
        win.overrideredirect(True)
        win.configure(bg="#2C2C2C")
        return win

    def _exibir_toast(self, sender, title, message, allow_reply, on_result, buttons, appearance,
                      centralizado=False, confirmation_required=False):
        tk = self._tk
        visual = self._aparencia(appearance)
        escala = visual["font_scale_percent"] / 100.0
        win = self._nova_janela()
        corpo = tk.Frame(win, bg="#2C2C2C", highlightbackground="#484848", highlightthickness=1)
        corpo.pack(fill="both", expand=True)

        result_holder = {"done": False}

        def finish(value):
            if result_holder["done"]:
                return
            result_holder["done"] = True
            try:
                win.destroy()
            except tk.TclError:
                pass
            on_result(value)

        cabecalho = tk.Frame(corpo, bg="#2C2C2C")
        cabecalho.pack(fill="x", padx=14, pady=(12, 4))
        tk.Label(cabecalho, text=sender, font=("Segoe UI", 9),
                 fg="#C8C8C8", bg="#2C2C2C").pack(side="left")
        if not confirmation_required:
            tk.Button(cabecalho, text="×", command=lambda: finish(None), bd=0, relief="flat",
                      bg="#2C2C2C", activebackground="#454545", fg="#DDDDDD",
                      activeforeground="white", font=("Segoe UI", 12)).pack(side="right")
        tk.Label(corpo, text=title, font=("Segoe UI", max(10, round(14 * escala)), "bold"),
                 wraplength=350, justify="left", fg="white", bg="#2C2C2C").pack(
            anchor="w", padx=14, pady=(2, 6))
        tk.Label(corpo, text=message, font=("Segoe UI", max(9, round(12 * escala))),
                 wraplength=350, justify="left", fg="#E2E2E2", bg="#2C2C2C").pack(
            anchor="w", padx=14)

        # Botões de resposta rápida enviados junto com o aviso. Se o botão tiver
        # link, além de responder ele abre o endereço no navegador padrão — e a
        # URL é revalidada aqui, porque veio pela rede.
        botoes_frame = tk.Frame(corpo, bg="#2C2C2C")
        if buttons:
            botoes_frame.pack(fill="x", padx=10, pady=(10, 0))
        for botao in (buttons or []):
            rotulo = botao.get("label", "")
            url = botao.get("url")
            texto = f"{rotulo}  ↗" if url else rotulo

            def ao_clicar(rot=rotulo, endereco=url):
                if endereco:
                    try:
                        open_button_link(endereco)
                    except (OSError, ValueError) as exc:
                        logging.warning("Falha ao abrir link no botão '%s': %s", rot, exc)
                        from tkinter import messagebox
                        messagebox.showerror("Abrir link", str(exc), parent=win)
                        return
                finish(rot)

            tk.Button(botoes_frame, text=texto, font=("Segoe UI", max(9, round(10 * escala))), command=ao_clicar,
                      bg="#3B3B3B", activebackground="#4A4A4A", fg="white", activeforeground="white",
                      relief="flat", bd=0).pack(side="left", fill="x", expand=True, padx=4)

        if allow_reply:
            entry = tk.Entry(corpo, font=("Segoe UI", max(9, round(10 * escala))), bg="#3B3B3B",
                             fg="white", insertbackground="white", relief="flat")
            entry.pack(fill="x", padx=14, pady=(12, 6))
            entry.focus_set()

            def responder():
                texto = entry.get().strip()
                finish(texto or ("Confirmado" if confirmation_required else None))

            btns = tk.Frame(corpo, bg="#2C2C2C")
            btns.pack(pady=6)
            tk.Button(btns, text="Responder / confirmar" if confirmation_required else "Responder",
                      width=22 if confirmation_required else 12,
                      command=responder,
                      bg=visual["accent_color"], fg="white", relief="flat").pack(side="left", padx=4)
            if not confirmation_required:
                tk.Button(btns, text="Fechar", width=12, command=lambda: finish(None),
                          bg="#3B3B3B", fg="white", relief="flat").pack(side="left", padx=4)
            entry.bind("<Return>", lambda _e: responder())
        elif not buttons:
            tk.Button(corpo, text="OK", width=12,
                      command=lambda: finish("Confirmado" if confirmation_required else None),
                      bg="#3B3B3B", fg="white", relief="flat").pack(pady=14)
            if not confirmation_required:
                win.after(visual["toast_duration_seconds"] * 1000, lambda: finish(None))

        win.protocol("WM_DELETE_WINDOW", lambda: None if confirmation_required else finish(None))
        win.update_idletasks()
        largura = max(380, win.winfo_reqwidth())
        altura = win.winfo_reqheight()
        tela_largura = win.winfo_screenwidth()
        tela_altura = win.winfo_screenheight()
        if centralizado:
            x = max(0, (tela_largura - largura) // 2)
            y = max(0, (tela_altura - altura) // 2)
        else:
            x = tela_largura - largura - 18
            y = 18 if visual["toast_position"] == "top_right" else tela_altura - altura - 58
        win.geometry(f"{largura}x{altura}+{x}+{y}")
        if visual["play_sound"]:
            self._tocar_som(visual["sound_type"])

    def _exibir_imagens_monitores(
            self, sender, title, message, allow_reply, on_result, buttons, image,
            screen_images, duration, manual_close, appearance):
        tk = self._tk
        visual = self._aparencia(appearance)
        transicao = visual["visual_transition"]
        itens = list(screen_images)
        if not itens and image is not None:
            principal = self._monitor_por_indice(0)
            itens = [{"monitor_index": principal["index"], "width_percent": 70, "image": image}]

        grupos = {}
        for item in itens:
            grupos.setdefault(item.get("monitor_index", 0), []).append(item)

        janelas = []
        restabelecer = any(item.get("restore_after_restart") for item in itens)
        permanente = any(item.get("keep_until_removed") for item in itens)
        finalizado = {"done": False, "closing": False, "pinned": restabelecer}
        bloquear_fechar_transicao = bool(transicao.get("block_close_during_transition", True))

        if restabelecer and self._pinned_image_path is not None:
            try:
                self._pinned_image_path.parent.mkdir(parents=True, exist_ok=True)
                temporario = self._pinned_image_path.with_suffix(".tmp")
                temporario.write_text(json.dumps({
                    "screen_images": itens,
                    "appearance": appearance,
                }, ensure_ascii=False), encoding="utf-8")
                os.replace(temporario, self._pinned_image_path)
            except (OSError, TypeError, ValueError):
                logging.exception("Não foi possível salvar a imagem para restauração após reiniciar.")
                restabelecer = False
                finalizado["pinned"] = False

        def finish(value, manual=False):
            if manual and bloquear_fechar_transicao and any(
                    getattr(janela, "_transition_active", False) for janela, *_ in janelas):
                return
            if finalizado["done"] or finalizado["closing"]:
                return
            finalizado["closing"] = True
            finalizado["remaining"] = len(janelas)
            finalizado["value"] = value

            def concluir_saida():
                finalizado["remaining"] -= 1
                if finalizado["remaining"] > 0 or finalizado["done"]:
                    return
                finalizado["done"] = True
                for janela, *_ in list(janelas):
                    try:
                        janela.destroy()
                    except tk.TclError:
                        pass
                for image_id, ativo in list(self._active_pinned_images.items()):
                    if any(ativo.get("window") is janela for janela, *_ in janelas):
                        self._active_pinned_images.pop(image_id, None)
                self._write_active_media_snapshot()
                if finalizado.get("pinned") and self._pinned_image_path is not None:
                    try:
                        self._pinned_image_path.unlink(missing_ok=True)
                    except OSError:
                        logging.exception("Não foi possível remover a configuração da imagem fixada.")
                on_result(finalizado["value"])

            if not janelas:
                finalizado["done"] = True
                on_result(value)
                return
            for janela, monitor, x, y, largura, altura in list(janelas):
                try:
                    self._animar_janela_transicao(
                        janela, monitor, x, y, largura, altura,
                        transicao["exit_effect"], transicao["exit_speed_percent"],
                        transicao.get("exit_timing_mode", "speed"),
                        transicao.get("exit_duration_ms", 600),
                        entrada=False, ao_concluir=concluir_saida)
                except tk.TclError:
                    concluir_saida()

        # Cada arquivo recebe uma janela exatamente do tamanho da imagem. Assim
        # não existe painel, cabeçalho, botão, borda ou retângulo preto ao redor.
        for indice, imagens in grupos.items():
            monitor = self._monitor_por_indice(indice)
            colunas = 1 if len(imagens) == 1 else 2
            linhas = max(1, (len(imagens) + colunas - 1) // colunas)
            espaco = 12
            largura_celula = max(1, (monitor["width"] - 40 - espaco * (colunas - 1)) // colunas)
            altura_celula = max(1, (monitor["height"] - 40 - espaco * (linhas - 1)) // linhas)

            fotos = []
            for posicao, item in enumerate(imagens):
                max_largura = min(
                    monitor["width"] * item.get("width_percent", 70) / 100,
                    largura_celula)
                max_altura = altura_celula
                quadros = self._fotos_tk(item["image"], max_largura, max_altura)
                if quadros:
                    # Keep the configuration next to its decoded frames. Using
                    # the loop's leftover `item` later made every image inherit
                    # the final item's coordinates (or silently center).
                    fotos.append((posicao, item, quadros))

            largura_grade = colunas * largura_celula + espaco * (colunas - 1)
            altura_grade = linhas * altura_celula + espaco * (linhas - 1)
            origem_x = monitor["x"] + (monitor["width"] - largura_grade) // 2
            origem_y = monitor["y"] + (monitor["height"] - altura_grade) // 2

            for posicao, item, quadros in fotos:
                foto = quadros[0][0]
                largura = foto.width()
                altura = foto.height()
                coluna = posicao % colunas
                linha = posicao // colunas
                x = origem_x + coluna * (largura_celula + espaco) + (largura_celula - largura) // 2
                y = origem_y + linha * (altura_celula + espaco) + (altura_celula - altura) // 2
                if item.get("x_percent") is not None and item.get("y_percent") is not None:
                    centro_x = monitor["x"] + round(monitor["width"] * item["x_percent"] / 100)
                    centro_y = monitor["y"] + round(monitor["height"] * item["y_percent"] / 100)
                    x = min(max(monitor["x"], centro_x - largura // 2),
                            monitor["x"] + monitor["width"] - largura)
                    y = min(max(monitor["y"], centro_y - altura // 2),
                            monitor["y"] + monitor["height"] - altura)

                win = tk.Toplevel(self._root)
                win.title(APP_NAME)
                win.attributes("-topmost", True)
                win.resizable(False, False)
                win.overrideredirect(True)
                chave_transparente = "#010203"
                win.configure(bg=chave_transparente)
                win.attributes("-alpha", 0 if transicao["entrance_effect"] != "none" else 1)
                try:
                    win.wm_attributes("-transparentcolor", chave_transparente)
                except tk.TclError:
                    pass

                label = tk.Label(win, image=foto, bg=chave_transparente,
                                 bd=0, relief="flat", highlightthickness=0)
                label.pack()
                win._image_refs = [quadro for quadro, _ in quadros]
                estado_animacao = {"indice": 0, "frames": quadros}
                if len(quadros) > 1:
                    def criar_animacao(rotulo, estado, janela):
                        def proximo_quadro():
                            frames = estado["frames"]
                            if finalizado["done"] or not janela.winfo_exists() or not frames:
                                return
                            estado["indice"] = (estado["indice"] + 1) % len(frames)
                            imagem_atual, atraso = frames[estado["indice"]]
                            rotulo.configure(image=imagem_atual)
                            janela.after(atraso, proximo_quadro)
                        return proximo_quadro

                    animar = criar_animacao(label, estado_animacao, win)
                    win.after(quadros[0][1], animar)
                win.geometry(f"{largura}x{altura}{x:+d}{y:+d}")
                if manual_close or permanente:
                    label.configure(cursor="hand2")
                    label.bind("<Button-1>", lambda _e: finish(None, manual=True))
                    win.bind("<Escape>", lambda _e: finish(None, manual=True))
                win.protocol("WM_DELETE_WINDOW", lambda: finish(None, manual=True)
                             if manual_close or permanente else None)
                win.lift()
                janelas.append((win, monitor, x, y, largura, altura))
                persistent_id = item.get("persistent_id")
                if not isinstance(persistent_id, str) or not persistent_id or len(persistent_id) > 64:
                    persistent_id = uuid.uuid4().hex
                anterior = self._active_pinned_images.get(persistent_id)
                if anterior is not None:
                    try:
                        anterior["window"].destroy()
                    except tk.TclError:
                        pass
                self._active_pinned_images[persistent_id] = {
                    "window": win, "label": label, "monitor": monitor, "item": item,
                    "frame_state": estado_animacao, "janelas": janelas,
                    "thumbnail_base64": self._miniatura_imagem(item["image"]),
                    "on_empty": lambda: finish(None),
                }
                self._animar_janela_transicao(
                    win, monitor, x, y, largura, altura,
                    transicao["entrance_effect"], transicao["entrance_speed_percent"],
                    transicao.get("entrance_timing_mode", "speed"),
                    transicao.get("entrance_duration_ms", 600),
                    entrada=True, ao_concluir=lambda: None)

        if not janelas:
            on_result(None)
            return
        if duration is not None:
            actual_duration = max(3, int(duration))
            expiry = (datetime.now(timezone.utc) + timedelta(seconds=actual_duration)).isoformat()
            for image_id, active in self._active_pinned_images.items():
                if active["window"] in [entry[0] for entry in janelas] \
                        and not active["item"].get("keep_until_removed"):
                    active["expires_at"] = expiry
                    active["timeout_after_id"] = active["window"].after(
                        actual_duration * 1000,
                        lambda target_id=image_id: self._controlar_imagem_na_ui(
                            target_id, "remove", None, None, None))
        self._write_active_media_snapshot()
        if visual["play_sound"]:
            self._tocar_som(visual["sound_type"])

    def _animar_janela_transicao(
            self, janela, monitor, x_destino, y_destino, largura, altura,
            efeito, velocidade, modo_tempo, duracao_ms, entrada, ao_concluir):
        if efeito == "none" or not janela.winfo_exists():
            janela._transition_active = False
            ao_concluir()
            return

        largura_monitor = max(720, int(monitor.get("width", 0)))
        altura_monitor = max(480, int(monitor.get("height", 0)))
        deslocamentos = {
            "top": (0, -altura_monitor),
            "bottom": (0, altura_monitor),
            "left": (-largura_monitor, 0),
            "right": (largura_monitor, 0),
        }
        dx, dy = deslocamentos.get(efeito, (0, 0))
        if entrada:
            x_inicio, y_inicio = x_destino + dx, y_destino + dy
            x_final, y_final = x_destino, y_destino
            alpha_inicio, alpha_final = 0.0, 1.0
        else:
            try:
                x_inicio, y_inicio = janela.winfo_x(), janela.winfo_y()
                alpha_inicio = float(janela.attributes("-alpha"))
            except Exception:
                x_inicio, y_inicio, alpha_inicio = x_destino, y_destino, 1.0
            x_final, y_final = x_inicio + dx, y_inicio + dy
            alpha_final = 0.0

        duracao = (max(0.05, min(10.0, int(duracao_ms) / 1000.0))
                   if modo_tempo == "duration"
                   else max(0.05, min(10.0, 0.6 * 100 / max(25, min(250, int(velocidade))))))
        iniciou = time.monotonic()
        estado = {"concluido": False}
        janela._transition_active = True

        def concluir():
            if estado["concluido"]:
                return
            estado["concluido"] = True
            janela._transition_active = False
            ao_concluir()

        def quadro():
            try:
                if not janela.winfo_exists():
                    concluir()
                    return
                progresso = min(1.0, (time.monotonic() - iniciou) / duracao)
                suave = 1 - (1 - progresso) ** 3 if entrada else progresso ** 2
                x = round(x_inicio + (x_final - x_inicio) * suave)
                y = round(y_inicio + (y_final - y_inicio) * suave)
                alpha = alpha_inicio + (alpha_final - alpha_inicio) * suave
                janela.geometry(f"{largura}x{altura}{x:+d}{y:+d}")
                janela.attributes("-alpha", max(0.0, min(1.0, alpha)))
                if progresso >= 1.0:
                    concluir()
                else:
                    janela.after(16, quadro)
            except self._tk.TclError:
                concluir()

        quadro()

    def _exibir_alerta_obrigatorio(self, sender, title, message, on_result, appearance):
        tk = self._tk
        visual = self._aparencia(appearance)
        escala = visual["font_scale_percent"] / 100.0
        monitor = self._monitor_por_indice(0)
        win = self._nova_janela()
        win.configure(bg="#111111")
        win.geometry(
            f"{max(640, monitor['width'])}x{max(480, monitor['height'])}"
            f"{monitor['x']:+d}{monitor['y']:+d}")

        finalizado = {"done": False}

        def finish():
            if finalizado["done"]:
                return
            finalizado["done"] = True
            try:
                win.grab_release()
            except tk.TclError:
                pass
            win.destroy()
            on_result(None)

        cartao = tk.Frame(win, bg="#2C2C2C", highlightbackground=visual["accent_color"],
                          highlightthickness=2, padx=28, pady=24)
        cartao.place(relx=0.5, rely=0.5, anchor="center", width=min(620, monitor["width"] - 60))
        tk.Label(cartao, text="Comunicador", bg="#2C2C2C", fg="#C8C8C8",
                 font=("Segoe UI", 10)).pack(anchor="w")
        tk.Label(cartao, text=title, bg="#2C2C2C", fg="white",
                 font=("Segoe UI", max(14, round(22 * escala)), "bold"),
                 wraplength=540, justify="left").pack(anchor="w", pady=(14, 8))
        tk.Label(cartao, text=message, bg="#2C2C2C", fg="#EEEEEE",
                 font=("Segoe UI", max(10, round(14 * escala))),
                 wraplength=540, justify="left").pack(anchor="w")
        tk.Button(cartao, text="OK", command=finish, bg=visual["accent_color"], fg="white",
                  activeforeground="white", relief="flat", font=("Segoe UI", 11, "bold"),
                  height=2).pack(fill="x", pady=(22, 0))

        def clique(event):
            atual = event.widget
            while atual is not None:
                if atual == cartao:
                    return
                atual = getattr(atual, "master", None)
            self._tocar_som("warning")

        win.bind("<Button-1>", clique, add="+")
        win.protocol("WM_DELETE_WINDOW", lambda: self._tocar_som("warning"))
        try:
            win.grab_set_global()
        except tk.TclError:
            win.grab_set()
        win.focus_force()
        if visual["play_sound"]:
            self._tocar_som(visual["sound_type"])

    def run_forever(self):
        if self._root is not None:
            self._root.mainloop()
        else:
            try:
                while True:
                    time.sleep(0.5)
            except KeyboardInterrupt:
                pass

    def stop(self):
        if self._root is not None:
            self._root.after(0, self._root.quit)


# --------------------------------------------------------------------------- TCP

class ReceptorTcpHandler(socketserver.BaseRequestHandler):
    def handle(self):
        server: ReceptorTcpServer = self.server  # type: ignore[assignment]
        self.request.settimeout(REPLY_WAIT_SECONDS + 10)
        buffer = b""

        try:
            payload = self._read_message(buffer)
        except (ProtocolError, ConnectionError, OSError) as exc:
            self._safe_send_error(exc)
            return
        if payload is None:
            return

        try:
            msg = protocolo.parse_and_validate(payload, is_udp=False)
        except ProtocolError as exc:
            logging.warning("Mensagem inválida de %s: %s", self.client_address, exc)
            self._safe_send(protocolo.make_error(exc.code, exc.message))
            return

        msg_type = msg.get("type")
        logging.info("TCP %s de %s (id=%s)", msg_type, self.client_address, msg.get("id"))

        try:
            if msg_type == MessageType.PING:
                self._handle_ping(msg, server)
            elif msg_type == MessageType.WALLPAPER_PREVIEW_REQUEST:
                self._handle_wallpaper_preview_request(msg, server)
            elif msg_type == MessageType.MEDIA_CACHE_UPLOAD:
                self._handle_media_cache_upload(msg, server)
            elif msg_type == MessageType.PAIR_REQUEST:
                self._handle_pair_request(msg, server)
            elif msg_type == MessageType.NOTIFICATION:
                self._handle_notification(msg, server)
            elif msg_type == MessageType.REMOTE_COMMAND:
                self._handle_remote_command(msg, server)
            elif msg_type == MessageType.UPDATE_REQUEST:
                self._handle_update_request(msg, server)
            elif msg_type == MessageType.SYNC_REQUEST:
                self._handle_sync_request(msg, server)
            else:
                raise ProtocolError(
                    ErrorCode.UNKNOWN_TYPE, f"Tipo não esperado nesta conexão: '{msg_type}'")
        except ProtocolError as exc:
            logging.warning("Erro de protocolo (%s): %s", self.client_address, exc)
            self._safe_send(protocolo.make_error(exc.code, exc.message, in_reply_to=msg.get("id")))
        except Exception:
            # Uma mensagem defeituosa jamais deve encerrar o servidor receptor.
            # Os detalhes completos ficam no log; a rede recebe apenas um erro
            # genérico, sem expor caminhos ou dados internos da máquina.
            logging.exception(
                "Falha isolada ao processar %s de %s (id=%s).",
                msg_type, self.client_address, msg.get("id"))
            self._safe_send(protocolo.make_error(
                ErrorCode.INTERNAL_ERROR,
                "O receptor não conseguiu processar esta solicitação.",
                in_reply_to=msg.get("id")))

    def _handle_media_cache_upload(self, msg: dict, server: "ReceptorTcpServer") -> None:
        if not server.config.token_is_valid(msg["token"]):
            raise ProtocolError(ErrorCode.UNAUTHORIZED, "Token inválido ou painel não pareado.")
        if getattr(server.config, "is_owner_device", lambda: False)():
            raise ProtocolError(ErrorCode.CONTENT_BLOCKED, "O OWNER está protegido e não recebe envios.")
        test_only = bool(msg["media_test_only"])
        if not test_only and server.config.media_blocked and not server.config.sender_is_owner(msg):
            raise ProtocolError(ErrorCode.CONTENT_BLOCKED,
                                "Este computador bloqueou imagens, vídeos e áudios.")

        dados = base64.b64decode(msg["media_data_base64"], validate=True)
        cache_path = None
        if not test_only:
            pasta = server.config.directory / "media-cache"
            pasta.mkdir(parents=True, exist_ok=True)
            digest = msg["media_sha256"].lower()
            if hashlib.sha256(dados).hexdigest().lower() != digest:
                raise ProtocolError(ErrorCode.INVALID_FIELD_TYPE, "A mídia não corresponde ao identificador informado.")
            cache_path = pasta / digest
            cache_valido = False
            try:
                cache_valido = (cache_path.stat().st_size == len(dados)
                                and hashlib.sha256(cache_path.read_bytes()).hexdigest().lower() == digest)
            except OSError:
                pass
            if not cache_valido:
                temporario = pasta / f"{digest}.{uuid.uuid4().hex}.tmp"
                try:
                    temporario.write_bytes(dados)
                    os.replace(temporario, cache_path)
                finally:
                    temporario.unlink(missing_ok=True)

            limite_cache = 256 * 1024 * 1024
            arquivos = sorted(pasta.glob("*"), key=lambda caminho: caminho.stat().st_mtime)
            tamanho_cache = sum(arquivo.stat().st_size for arquivo in arquivos if arquivo.is_file())
            for arquivo in arquivos:
                if tamanho_cache <= limite_cache:
                    break
                if arquivo != cache_path and arquivo.is_file():
                    tamanho_cache -= arquivo.stat().st_size
                    arquivo.unlink(missing_ok=True)

        ack = protocolo.base_message(MessageType.ACK)
        ack["in_reply_to"] = msg["id"]
        ack["status"] = "media_test_received" if test_only else "media_cached"
        ack["media_sha256"] = msg["media_sha256"].lower()
        ack["bytes_received"] = len(dados)
        self._safe_send(ack)

    def _handle_wallpaper_preview_request(self, msg: dict, server: "ReceptorTcpServer") -> None:
        if not server.config.token_is_valid(msg["token"]):
            raise ProtocolError(ErrorCode.UNAUTHORIZED, "Token inválido ou painel não pareado.")
        if getattr(server.config, "is_owner_device", lambda: False)():
            raise ProtocolError(ErrorCode.CONTENT_BLOCKED, "O OWNER está protegido e não recebe solicitações.")
        imagem = obter_miniatura_papel_parede(server.config)
        ack = protocolo.base_message(MessageType.ACK)
        ack["in_reply_to"] = msg["id"]
        ack["status"] = "wallpaper_preview" if imagem else "wallpaper_preview_unavailable"
        if imagem:
            ack["image"] = imagem
        self._safe_send(ack)

    def _read_message(self, buffer: bytes) -> Optional[bytes]:
        line, _rest = read_framed_message(self.request, buffer, allow_unterminated=True)
        return line

    def _handle_ping(self, msg: dict, server: "ReceptorTcpServer") -> None:
        token = msg["token"]
        if not server.config.token_is_valid(token):
            raise ProtocolError(ErrorCode.UNAUTHORIZED, "Token inválido ou painel não pareado.")

        pong = protocolo.base_message(MessageType.PONG)
        pong["computer_id"] = server.config.computer_id
        pong["computer_name"] = server.config.computer_name
        pong["has_panel"] = server.config.has_panel
        pong["monitors"] = obter_monitores()
        pong["receiver_version"] = RECEIVER_VERSION
        if server.config.panel_version:
            pong["panel_version"] = server.config.panel_version
        pong["status"] = "online"
        self._safe_send(pong)

    def _handle_pair_request(self, msg: dict, server: "ReceptorTcpServer") -> None:
        panel_id = msg["panel_id"]
        panel_name = msg["panel_name"]
        token = server.config.pair(panel_id, panel_name)
        logging.info("Pareado com painel '%s' (%s)", panel_name, panel_id)

        response = protocolo.base_message(MessageType.PAIR_RESPONSE)
        response["accepted"] = True
        response["computer_id"] = server.config.computer_id
        response["computer_name"] = server.config.computer_name
        response["has_panel"] = server.config.has_panel
        response["monitors"] = obter_monitores()
        response["receiver_version"] = RECEIVER_VERSION
        if server.config.panel_version:
            response["panel_version"] = server.config.panel_version
        response["token"] = token
        self._safe_send(response)

    def _handle_notification(self, msg: dict, server: "ReceptorTcpServer") -> None:
        token = msg["token"]
        if not server.config.token_is_valid(token):
            raise ProtocolError(ErrorCode.UNAUTHORIZED, "Token inválido ou painel não pareado.")
        if getattr(server.config, "is_owner_device", lambda: False)():
            raise ProtocolError(ErrorCode.CONTENT_BLOCKED,
                                "O OWNER está protegido e não recebe envios.")
        if msg.get("display_mode") == protocolo.DISPLAY_MODE_IMAGE_CONTROL:
            status = server.ui.controlar_imagem(
                msg["image_control_id"], msg["image_control_action"],
                msg.get("image_control_x_percent"), msg.get("image_control_y_percent"),
                msg.get("image_control_width_percent"),
                msg.get("image_control_duration_seconds"))
            if not status.startswith("Imagem "):
                raise ProtocolError(ErrorCode.INVALID_FIELD_TYPE, status)
            ack = protocolo.base_message(MessageType.ACK)
            ack["in_reply_to"] = msg["id"]
            ack["status"] = "image_control_applied"
            self._safe_send(ack)
            return
        wallpaper_modes = (
            protocolo.DISPLAY_MODE_WALLPAPER,
            protocolo.DISPLAY_MODE_LOCK_SCREEN,
            protocolo.DISPLAY_MODE_RESTORE_WALLPAPER,
        )
        wallpaper_action = msg.get("display_mode") in wallpaper_modes
        if wallpaper_action and not getattr(server.config, "sender_can_change_wallpaper", lambda _msg: True)(msg):
            raise ProtocolError(ErrorCode.CONTENT_BLOCKED,
                                "Este painel não tem permissão para alterar o papel de parede.")
        if server.config.media_blocked and mensagem_tem_midia(msg) \
                and not server.config.sender_is_owner(msg) and not wallpaper_action:
            raise ProtocolError(ErrorCode.CONTENT_BLOCKED,
                                "Este computador bloqueou imagens, vídeos e áudios.")
        _resolver_midias_cache(msg, server.config)
        if msg.get("display_mode") == protocolo.DISPLAY_MODE_CAROUSEL:
            status = handle_carousel(msg["carousel"], msg.get("image"),
                                     server.config, server.ui.test_mode)
            ack = protocolo.base_message(MessageType.ACK)
            ack["in_reply_to"] = msg["id"]
            ack["status"] = status
            self._safe_send(ack)
            return
        if msg.get("display_mode") in (protocolo.DISPLAY_MODE_WALLPAPER, protocolo.DISPLAY_MODE_LOCK_SCREEN):
            tela_bloqueio = msg["display_mode"] == protocolo.DISPLAY_MODE_LOCK_SCREEN
            if tela_bloqueio:
                aplicar_tela_bloqueio(msg["image"], server.config)
            else:
                aplicar_papel_parede(msg["image"], server.config)
            ack = protocolo.base_message(MessageType.ACK)
            ack["in_reply_to"] = msg["id"]
            ack["status"] = "lock_screen_applied" if tela_bloqueio else "wallpaper_applied"
            self._safe_send(ack)
            return

        allow_reply = msg["allow_reply"]
        notification_id = msg["id"]
        result_queue: "queue.Queue[Optional[str]]" = queue.Queue()

        server.ui.mostrar(
            sender=msg["sender"], title=msg["title"], message=msg["message"],
            allow_reply=allow_reply, on_result=lambda value: result_queue.put(value),
            buttons=msg.get("buttons"), display_mode=msg.get("display_mode", "toast"),
            image=msg.get("image"), screen_images=msg.get("screen_images"),
            image_duration_seconds=msg.get("image_duration_seconds"),
            allow_manual_close=msg.get("allow_manual_close"), appearance=msg.get("appearance"),
            video=msg.get("video"), screen_videos=msg.get("screen_videos"),
            video_loop=msg.get("video_loop", False), audio=msg.get("audio"),
            audio_loop=msg.get("audio_loop", False),
            confirmation_required=msg.get("confirmation_required", False))

        ack = protocolo.base_message(MessageType.ACK)
        ack["in_reply_to"] = notification_id
        ack["status"] = "shown"
        self._safe_send(ack)

        if not allow_reply and not msg.get("buttons") and not msg.get("confirmation_required"):
            return

        try:
            reply_text = result_queue.get(timeout=REPLY_WAIT_SECONDS)
        except queue.Empty:
            return

        if reply_text is None:
            return

        reply = protocolo.base_message(MessageType.REPLY)
        reply["in_reply_to"] = notification_id
        reply["computer_id"] = server.config.computer_id
        reply["computer_name"] = server.config.computer_name
        reply["reply_text"] = reply_text
        self._safe_send(reply)

    def _handle_remote_command(self, msg: dict, server: "ReceptorTcpServer") -> None:
        panel_id = msg["panel_id"]
        paired = server.config.paired_panels.get(panel_id)
        if not paired or paired.get("token") != msg["token"]:
            raise ProtocolError(ErrorCode.UNAUTHORIZED, "Token inválido ou painel não pareado.")
        if not remote_command_is_fresh(msg.get("expires_at")):
            raise ProtocolError(ErrorCode.CONTENT_BLOCKED, "Comando expirado. Envie novamente.")
        acknowledgement = protocolo.base_message(MessageType.ACK)
        acknowledgement["in_reply_to"] = msg["id"]
        acknowledgement["status"] = "accepted"
        self._safe_send(acknowledgement)

        try:
            if server.config.is_owner_device():
                result = "Comando recusado: o OWNER está protegido e não recebe comandos."
            elif server.cloud_worker is None or not server.cloud_worker.has_panel_permission(
                    panel_id, "remote_command"):
                result = "Comando recusado: o remetente não tem permissão para CMD remoto."
            else:
                result = executar_cmd_local(msg["command_line"], msg["request_id"])
        except Exception:
            logging.exception("Não foi possível validar ou executar CMD remoto de %s.", panel_id)
            result = "Comando recusado: não foi possível validar a permissão ou executar o CMD."

        reply = protocolo.base_message(MessageType.REPLY)
        reply["in_reply_to"] = msg["id"]
        reply["computer_id"] = server.config.computer_id
        reply["computer_name"] = server.config.computer_name
        reply["reply_text"] = str(result)[:950]
        self._safe_send(reply)

    def _handle_update_request(self, msg: dict, server: "ReceptorTcpServer") -> None:
        if not server.config.token_is_valid(msg["token"]):
            raise ProtocolError(ErrorCode.UNAUTHORIZED, "Token inválido ou painel não pareado.")

        resposta = protocolo.base_message(MessageType.UPDATE_STATUS)
        resposta["in_reply_to"] = msg["id"]
        resposta["receiver_version"] = RECEIVER_VERSION
        try:
            nova_versao = aplicar_atualizacao_oficial(msg, server.ui.test_mode)
            resposta["success"] = True
            resposta["status"] = "updated"
            resposta["receiver_version"] = nova_versao
            resposta["message"] = "Atualização instalada; o receptor vai reiniciar."
            self._safe_send(resposta)
            if not server.ui.test_mode:
                agendar_reinicio()
        except Exception as exc:
            logging.exception("Falha ao aplicar atualização oficial do receptor.")
            resposta["success"] = False
            resposta["status"] = "failed"
            resposta["message"] = f"Falha ao aplicar atualização: {exc}"
            self._safe_send(resposta)

    def _handle_sync_request(self, msg: dict, server: "ReceptorTcpServer") -> None:
        if not server.config.token_is_valid(msg["token"]):
            raise ProtocolError(ErrorCode.UNAUTHORIZED, "Token inválido ou painel não pareado.")
        resposta = protocolo.base_message(MessageType.SYNC_RESPONSE)
        resposta["in_reply_to"] = msg["id"]
        resposta["history_entries"] = []
        resposta["log_entries"] = coletar_logs_receptor(server.config) if msg["include_logs"] else []
        self._safe_send(resposta)

    def _safe_send(self, message: dict) -> None:
        try:
            self.request.sendall(protocolo.frame(message))
        except OSError:
            pass

    def _safe_send_error(self, exc: Exception) -> None:
        code = exc.code if isinstance(exc, ProtocolError) else ErrorCode.INVALID_JSON
        message = str(exc)
        self._safe_send(protocolo.make_error(code, message))


class ReceptorTcpServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, config: Config, ui: NotificationUi):
        super().__init__(address, ReceptorTcpHandler)
        self.config = config
        self.ui = ui


# --------------------------------------------------------------------------- UDP (descoberta)

class DiscoveryResponder(threading.Thread):
    def __init__(self, address, config: Config, tcp_port: int):
        super().__init__(daemon=True)
        self.config = config
        self.tcp_port = tcp_port
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(address)
        self._running = True

    @property
    def bound_port(self) -> int:
        return self._sock.getsockname()[1]

    def run(self) -> None:
        while self._running:
            try:
                data, addr = self._sock.recvfrom(4096)
            except OSError:
                return

            try:
                msg = protocolo.parse_and_validate(data, is_udp=True)
            except ProtocolError as exc:
                logging.debug("Pacote UDP inválido de %s: %s", addr, exc)
                continue

            if msg.get("type") != MessageType.DISCOVER:
                continue

            announce = protocolo.base_message(MessageType.ANNOUNCE)
            announce["computer_id"] = self.config.computer_id
            announce["computer_name"] = self.config.computer_name
            announce["has_panel"] = self.config.has_panel
            announce["monitors"] = obter_monitores()
            announce["receiver_version"] = RECEIVER_VERSION
            if self.config.panel_version:
                announce["panel_version"] = self.config.panel_version
            announce["tcp_port"] = self.tcp_port
            announce["paired"] = self.config.is_paired_with(msg["panel_id"])

            try:
                self._sock.sendto(protocolo.frame(announce)[: protocolo.MAX_UDP_MESSAGE_BYTES], addr)
            except OSError as exc:
                logging.warning("Falha ao responder descoberta para %s: %s", addr, exc)

    def stop(self) -> None:
        self._running = False
        try:
            self._sock.close()
        except OSError:
            pass


# --------------------------------------------------------------------------- conexão reversa

class ReverseConnection(threading.Thread):
    """Disca do receptor PARA o painel e mantém a conexão aberta.

    É o caminho que dispensa qualquer porta de entrada liberada nesta máquina:
    quem inicia a conexão é o receptor, e firewall doméstico praticamente nunca
    bloqueia conexões de saída. O painel manda as notificações de volta por
    essa mesma conexão, e as respostas do usuário sobem por ela.
    """

    RECONNECT_SECONDS = 15

    def __init__(self, config: Config, ui: "NotificationUi", host: str, port: int):
        super().__init__(daemon=True)
        self.config = config
        self.ui = ui
        self.host = host
        self.port = port
        self._running = True
        self._sock: Optional[socket.socket] = None
        self._send_lock = threading.Lock()

    def stop(self) -> None:
        self._running = False
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass

    def run(self) -> None:
        while self._running:
            try:
                self._sessao()
            except (OSError, ProtocolError) as exc:
                logging.debug("Conexão reversa com %s:%s caiu: %s", self.host, self.port, exc)
            except Exception:
                logging.exception("Falha isolada na conexão reversa com %s:%s.", self.host, self.port)
            finally:
                if self._sock is not None:
                    try:
                        self._sock.close()
                    except OSError:
                        pass
                    self._sock = None

            if not self._running:
                return

            for _ in range(self.RECONNECT_SECONDS):
                if not self._running:
                    return
                time.sleep(1)

    def _sessao(self) -> None:
        self._sock = socket.create_connection((self.host, self.port), timeout=10)
        self._sock.settimeout(None)

        registro = protocolo.base_message(MessageType.REGISTER)
        registro["computer_id"] = self.config.computer_id
        registro["computer_name"] = self.config.computer_name
        registro["has_panel"] = self.config.has_panel
        registro["monitors"] = obter_monitores()
        registro["receiver_version"] = RECEIVER_VERSION
        if self.config.panel_version:
            registro["panel_version"] = self.config.panel_version
        token = self.config.token_for_panel_host()
        if token:
            registro["token"] = token
        self._sock.sendall(protocolo.frame(registro))

        buffer = b""
        resposta, buffer = self._ler(buffer)

        # O host pode ser outro RECEPTOR (também escuta nesta porta) e não um
        # painel: nesse caso ele responde UNKNOWN_TYPE. Desistimos dele de vez,
        # em vez de ficar reconectando para sempre.
        if resposta is not None and resposta.get("type") == MessageType.ERROR:
            logging.info(
                "%s:%s não é um painel (%s); parando de tentar.",
                self.host, self.port, resposta.get("code"))
            self._running = False
            return

        if resposta is None or resposta.get("type") != MessageType.REGISTER_ACK:
            tipo = resposta.get("type") if resposta else "nenhuma"
            logging.warning("Registro recusado por %s:%s (resposta: %s)", self.host, self.port, tipo)
            return

        if resposta.get("accepted") is not True:
            logging.warning("Painel %s recusou o registro.", self.host)
            self._running = False
            return

        self.config.store_reverse_token(resposta["token"], resposta.get("computer_name", self.host),
                                        resposta.get("computer_id", ""))
        self.config.remember_panel_host(self.host)
        logging.info("Registrado no painel %s:%s via conexão reversa.", self.host, self.port)

        # Publica a miniatura ao iniciar (inclusive depois de uma atualização) e
        # avisa novamente quando o papel de parede mudar.
        if not self.ui.test_mode and os.name == "nt":
            threading.Thread(
                target=self._monitorar_papel_de_parede,
                args=(resposta["token"],),
                daemon=True,
                name=f"miniatura-papel-{self.config.computer_id[:8]}").start()

        # A partir daqui a conexão fica aberta recebendo notificações do painel.
        while self._running:
            msg, buffer = self._ler(buffer)
            if msg is None:
                return
            if msg.get("type") == MessageType.NOTIFICATION:
                threading.Thread(
                    target=self._tratar_notificacao_segura, args=(msg,), daemon=True,
                    name=f"aviso-{msg.get('id', '')[:8]}").start()
            elif msg.get("type") == MessageType.MEDIA_CACHE_UPLOAD:
                threading.Thread(
                    target=self._tratar_upload_cache_segura, args=(msg,), daemon=True,
                    name=f"cache-midia-{msg.get('id', '')[:8]}").start()
            elif msg.get("type") == MessageType.UPDATE_REQUEST:
                threading.Thread(
                    target=self._tratar_atualizacao_segura, args=(msg,), daemon=True,
                    name=f"atualizacao-{msg.get('id', '')[:8]}").start()
            elif msg.get("type") == MessageType.SYNC_REQUEST:
                self._tratar_sync(msg)
            elif msg.get("type") == MessageType.PING:
                self._tratar_ping(msg)
            elif msg.get("type") == MessageType.WALLPAPER_PREVIEW_REQUEST:
                threading.Thread(
                    target=self._tratar_pedido_miniatura_seguro, args=(msg,), daemon=True,
                    name=f"miniatura-papel-{msg.get('id', '')[:8]}").start()
            else:
                self._enviar(protocolo.make_error(
                    ErrorCode.UNKNOWN_TYPE,
                    f"Tipo não esperado na conexão reversa: '{msg.get('type')}'",
                    in_reply_to=msg.get("id")))

    def _tratar_ping(self, msg: dict) -> None:
        if not self.config.token_is_valid(msg["token"]):
            self._enviar(protocolo.make_error(
                ErrorCode.UNAUTHORIZED, "Token inválido ou painel não pareado.", msg["id"]))
            return
        pong = protocolo.base_message(MessageType.PONG)
        pong["computer_id"] = self.config.computer_id
        pong["computer_name"] = self.config.computer_name
        pong["has_panel"] = self.config.has_panel
        pong["monitors"] = obter_monitores()
        pong["receiver_version"] = RECEIVER_VERSION
        if self.config.panel_version:
            pong["panel_version"] = self.config.panel_version
        pong["status"] = "online"
        self._enviar(pong)

    def _monitorar_papel_de_parede(self, token: str) -> None:
        assinatura_anterior = object()
        while self._running and self._sock is not None:
            assinatura = assinatura_papel_parede()
            if assinatura is not None and assinatura != assinatura_anterior:
                imagem = obter_miniatura_papel_parede(self.config)
                if imagem is not None:
                    mensagem = protocolo.base_message(MessageType.WALLPAPER_CHANGED)
                    mensagem["token"] = token
                    mensagem["computer_id"] = self.config.computer_id
                    mensagem["monitor_index"] = 0
                    mensagem["image"] = imagem
                    try:
                        with socket.create_connection((self.host, self.port), timeout=5) as client:
                            client.settimeout(5)
                            client.sendall(protocolo.frame(mensagem))
                            resposta, _ = read_framed_message(client, b"", allow_unterminated=True)
                            if resposta:
                                try:
                                    resposta_json = json.loads(resposta)
                                    if resposta_json.get("type") != MessageType.ERROR.value:
                                        assinatura_anterior = assinatura
                                except (json.JSONDecodeError, AttributeError, TypeError):
                                    pass
                    except (OSError, ProtocolError):
                        logging.debug("Não foi possível atualizar a miniatura em %s.", self.host)
            for _ in range(15):
                if not self._running or self._sock is None:
                    return
                time.sleep(1)

    def _tratar_pedido_miniatura_seguro(self, msg: dict) -> None:
        try:
            if not self.config.token_is_valid(msg.get("token", "")):
                self._enviar(protocolo.make_error(
                    ErrorCode.UNAUTHORIZED, "Token inválido ou painel não pareado.", msg.get("id")))
                return
            ack = protocolo.base_message(MessageType.ACK)
            ack["in_reply_to"] = msg["id"]
            ack["image"] = obter_miniatura_papel_parede(self.config)
            ack["status"] = "wallpaper_preview" if ack["image"] else "wallpaper_preview_unavailable"
            self._enviar(ack)
        except Exception:
            logging.exception("Falha ao preparar miniatura do papel de parede.")
            self._enviar(protocolo.make_error(
                ErrorCode.INTERNAL_ERROR, "Não foi possível obter a miniatura.", msg.get("id")))

    def _tratar_notificacao_segura(self, msg: dict) -> None:
        try:
            self._tratar_notificacao(msg)
        except ProtocolError as exc:
            self._enviar(protocolo.make_error(exc.code, str(exc), msg.get("id")))
        except Exception:
            logging.exception("Falha isolada ao tratar notificação reversa %s.", msg.get("id"))
            self._enviar(protocolo.make_error(ErrorCode.INTERNAL_ERROR,
                                              "Não foi possível aplicar a operação.", msg.get("id")))

    def _tratar_upload_cache_segura(self, msg: dict) -> None:
        try:
            self._enviar(processar_upload_midia_cache(msg, self.config))
        except ProtocolError as exc:
            self._enviar(protocolo.make_error(exc.code, str(exc), msg.get("id")))
        except Exception:
            logging.exception("Falha ao pré-carregar mídia pela conexão reversa %s.", msg.get("id"))
            self._enviar(protocolo.make_error(ErrorCode.INTERNAL_ERROR,
                                              "Não foi possível guardar a mídia.", msg.get("id")))

    def _tratar_notificacao(self, msg: dict) -> None:
        if self.config.is_owner_device():
            self._enviar(protocolo.make_error(
                ErrorCode.CONTENT_BLOCKED,
                "O OWNER está protegido e não recebe envios.", msg.get("id")))
            return
        wallpaper_modes = (
            protocolo.DISPLAY_MODE_WALLPAPER,
            protocolo.DISPLAY_MODE_LOCK_SCREEN,
            protocolo.DISPLAY_MODE_RESTORE_WALLPAPER,
        )
        wallpaper_action = msg.get("display_mode") in wallpaper_modes
        if wallpaper_action and not self.config.sender_can_change_wallpaper(msg):
            self._enviar(protocolo.make_error(
                ErrorCode.CONTENT_BLOCKED,
                "Este painel não tem permissão para alterar o papel de parede.", msg["id"]))
            return
        if self.config.media_blocked and mensagem_tem_midia(msg) \
                and not self.config.sender_is_owner(msg) and not wallpaper_action:
            self._enviar(protocolo.make_error(
                ErrorCode.CONTENT_BLOCKED,
                "Este computador bloqueou imagens, vídeos e áudios.", msg["id"]))
            return
        try:
            _resolver_midias_cache(msg, self.config)
        except ProtocolError as exc:
            self._enviar(protocolo.make_error(exc.code, str(exc), msg.get("id")))
            return
        if msg.get("display_mode") == protocolo.DISPLAY_MODE_CAROUSEL:
            status = handle_carousel(msg["carousel"], msg.get("image"),
                                     self.config, self.ui.test_mode)
            ack = protocolo.base_message(MessageType.ACK)
            ack["in_reply_to"] = msg["id"]
            ack["status"] = status
            self._enviar(ack)
            return
        if msg.get("display_mode") == protocolo.DISPLAY_MODE_RESTORE_WALLPAPER:
            restaurar_papel_parede(self.config)
            ack = protocolo.base_message(MessageType.ACK)
            ack["in_reply_to"] = msg["id"]
            ack["status"] = "wallpaper_restored"
            self._enviar(ack)
            return
        if msg.get("display_mode") in (protocolo.DISPLAY_MODE_WALLPAPER, protocolo.DISPLAY_MODE_LOCK_SCREEN):
            tela_bloqueio = msg["display_mode"] == protocolo.DISPLAY_MODE_LOCK_SCREEN
            if tela_bloqueio:
                aplicar_tela_bloqueio(msg["image"], self.config)
            else:
                aplicar_papel_parede(msg["image"], self.config)
            ack = protocolo.base_message(MessageType.ACK)
            ack["in_reply_to"] = msg["id"]
            ack["status"] = "lock_screen_applied" if tela_bloqueio else "wallpaper_applied"
            self._enviar(ack)
            return
        allow_reply = msg.get("allow_reply", False)
        notification_id = msg["id"]
        result_queue: "queue.Queue[Optional[str]]" = queue.Queue()

        self.ui.mostrar(
            sender=msg.get("sender", "Painel"), title=msg.get("title", ""),
            message=msg.get("message", ""), allow_reply=allow_reply,
            on_result=lambda value: result_queue.put(value),
            buttons=msg.get("buttons"), display_mode=msg.get("display_mode", "toast"),
            image=msg.get("image"), screen_images=msg.get("screen_images"),
            image_duration_seconds=msg.get("image_duration_seconds"),
            allow_manual_close=msg.get("allow_manual_close"), appearance=msg.get("appearance"),
            video=msg.get("video"), screen_videos=msg.get("screen_videos"),
            video_loop=msg.get("video_loop", False), audio=msg.get("audio"),
            audio_loop=msg.get("audio_loop", False),
            confirmation_required=msg.get("confirmation_required", False))

        ack = protocolo.base_message(MessageType.ACK)
        ack["in_reply_to"] = notification_id
        ack["status"] = "shown"
        self._enviar(ack)

        if not allow_reply and not msg.get("buttons") and not msg.get("confirmation_required"):
            return

        try:
            reply_text = result_queue.get(timeout=REPLY_WAIT_SECONDS)
        except queue.Empty:
            return

        if reply_text is None:
            return

        reply = protocolo.base_message(MessageType.REPLY)
        reply["in_reply_to"] = notification_id
        reply["computer_id"] = self.config.computer_id
        reply["computer_name"] = self.config.computer_name
        reply["reply_text"] = reply_text
        self._enviar(reply)

    def _tratar_atualizacao_segura(self, msg: dict) -> None:
        resposta = protocolo.base_message(MessageType.UPDATE_STATUS)
        resposta["in_reply_to"] = msg["id"]
        resposta["receiver_version"] = RECEIVER_VERSION
        try:
            if not self.config.token_is_valid(msg["token"]):
                raise ProtocolError(ErrorCode.UNAUTHORIZED, "Token inválido ou painel não pareado.")
            nova_versao = aplicar_atualizacao_oficial(msg, self.ui.test_mode)
            resposta["success"] = True
            resposta["status"] = "updated"
            resposta["receiver_version"] = nova_versao
            resposta["message"] = "Atualização instalada; o receptor vai reiniciar."
            self._enviar(resposta)
            if not self.ui.test_mode:
                agendar_reinicio()
        except Exception as exc:
            logging.exception("Falha ao aplicar atualização recebida pela conexão reversa.")
            resposta["success"] = False
            resposta["status"] = "failed"
            resposta["message"] = f"Falha ao aplicar atualização: {exc}"
            self._enviar(resposta)

    def _tratar_sync(self, msg: dict) -> None:
        if not self.config.token_is_valid(msg["token"]):
            self._enviar(protocolo.make_error(
                ErrorCode.UNAUTHORIZED, "Token inválido ou painel não pareado.", msg["id"]))
            return
        resposta = protocolo.base_message(MessageType.SYNC_RESPONSE)
        resposta["in_reply_to"] = msg["id"]
        resposta["history_entries"] = []
        resposta["log_entries"] = coletar_logs_receptor(self.config) if msg["include_logs"] else []
        self._enviar(resposta)

    def _enviar(self, mensagem: dict) -> None:
        if self._sock is None:
            return
        try:
            with self._send_lock:
                if self._sock is not None:
                    self._sock.sendall(protocolo.frame(mensagem))
        except OSError:
            pass

    def _ler(self, buffer: bytes):
        """Lê uma mensagem completa, devolvendo (mensagem, buffer_restante)."""
        if self._sock is None:
            return None, buffer
        linha, resto = read_framed_message(self._sock, buffer)
        if linha is None:
            return None, resto
        try:
            msg = protocolo.parse(linha)
            protocolo.validate(msg)
            return msg, resto
        except ProtocolError as exc:
            logging.warning("Mensagem inválida do painel %s: %s", self.host, exc)
            return None, resto


def read_framed_message(sock, buffer: bytes, allow_unterminated: bool = False):
    """Lê até o próximo delimitador sem recopiar a mensagem a cada recv."""
    delimiter = buffer.find(b"\n")
    if delimiter >= 0:
        protocolo.validate_size(delimiter + 1, is_udp=False)
        return buffer[:delimiter], buffer[delimiter + 1:]

    pending = bytearray(buffer)
    protocolo.validate_size(len(pending), is_udp=False)
    while True:
        chunk = sock.recv(64 * 1024)
        if not chunk:
            return (bytes(pending) if pending and allow_unterminated else None,
                    bytes(pending) if not allow_unterminated else b"")
        delimiter = chunk.find(b"\n")
        if delimiter >= 0:
            protocolo.validate_size(len(pending) + delimiter + 1, is_udp=False)
            pending.extend(chunk[:delimiter])
            return bytes(pending), chunk[delimiter + 1:]
        protocolo.validate_size(len(pending) + len(chunk), is_udp=False)
        pending.extend(chunk)


def descobrir_paineis(port: int, timeout: float = 4.0) -> list:
    """Procura painéis na LAN testando a porta conhecida do protocolo.

    Usado quando o receptor ainda não sabe o IP de nenhum painel — evita
    exigir configuração manual do endereço.
    """
    encontrados = []
    redes = set()

    for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
        ip = info[4][0]
        if ip.startswith("127."):
            continue
        redes.add(".".join(ip.split(".")[:3]))

    def testar(alvo: str) -> None:
        try:
            with socket.create_connection((alvo, port), timeout=timeout):
                encontrados.append(alvo)
        except OSError:
            pass

    threads = []
    for rede in redes:
        for ultimo in range(1, 255):
            alvo = f"{rede}.{ultimo}"
            t = threading.Thread(target=testar, args=(alvo,), daemon=True)
            t.start()
            threads.append(t)

    for t in threads:
        t.join(timeout=timeout + 1)

    return encontrados


# --------------------------------------------------------------------------- main

def setup_logging(config_dir: Path, test_mode: bool) -> None:
    config_dir.mkdir(parents=True, exist_ok=True)
    log_path = config_dir / "receptor.log"
    if log_path.exists() and log_path.stat().st_size > 8 * 1024 * 1024:
        # O log antigo não tinha limite; conserve os eventos recentes na primeira
        # abertura após atualizar, sem carregar o arquivo inteiro na memória.
        temporary = log_path.with_suffix(".log.compact")
        try:
            with log_path.open("rb") as original:
                original.seek(-4 * 1024 * 1024, os.SEEK_END)
                recent = original.read()
            first_line = recent.find(b"\n")
            temporary.write_bytes(recent[first_line + 1:] if first_line >= 0 else recent)
            os.replace(temporary, log_path)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
    handlers = [RotatingFileHandler(log_path, maxBytes=4 * 1024 * 1024,
                                    backupCount=3, encoding="utf-8")]
    # Test hosts read stdout only until the READY line. Logging every request
    # there eventually fills their pipe and blocks a receiver thread mid-send.
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", handlers=handlers)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Comunicador Receptor")
    parser.add_argument("--version", action="version", version=RECEIVER_VERSION)
    parser.add_argument("--port", type=int, default=protocolo.TCP_PORT)
    parser.add_argument("--udp-port", type=int, default=protocolo.UDP_DISCOVERY_PORT)
    parser.add_argument("--config-dir", type=str, default=None)
    parser.add_argument("--computer-name", type=str, default=None)
    parser.add_argument("--test-mode", action="store_true")
    parser.add_argument(
        "--painel", action="append", default=None, metavar="IP",
        help="IP de um painel para conexao reversa (pode repetir). Se omitido, "
             "o receptor procura paineis na rede automaticamente.")
    parser.add_argument(
        "--painel-porta", type=int, default=None,
        help=f"Porta TCP em que o painel escuta (padrao: {DEFAULT_PANEL_PORT}).")
    parser.add_argument(
        "--sem-conexao-reversa", action="store_true",
        help="Nao disca para paineis; so espera conexoes de entrada.")
    return parser.parse_args(argv)


def panel_port(args) -> int:
    return args.painel_porta if args.painel_porta is not None else DEFAULT_PANEL_PORT


_receiver_instance_mutex = None


def claim_single_instance(port: int) -> bool:
    """Prevent duplicate Windows logon and panel-recovery launches."""
    global _receiver_instance_mutex
    if os.name != "nt":
        return True

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    kernel32.CloseHandle.restype = ctypes.c_int
    ctypes.set_last_error(0)
    mutex_name = f"Local\\Comunicador.Receptor.{port}"
    handle = kernel32.CreateMutexW(None, 1, mutex_name)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return False

    kernel32.ReleaseMutex.argtypes = (ctypes.c_void_p,)
    kernel32.ReleaseMutex.restype = ctypes.c_int
    _receiver_instance_mutex = (kernel32, handle)
    return True


def release_single_instance() -> None:
    global _receiver_instance_mutex
    if _receiver_instance_mutex is None:
        return
    kernel32, handle = _receiver_instance_mutex
    _receiver_instance_mutex = None
    kernel32.ReleaseMutex(handle)
    kernel32.CloseHandle(handle)


def main(argv=None) -> int:
    args = parse_args(argv)
    config_dir = Path(args.config_dir) if args.config_dir else default_config_dir()
    setup_logging(config_dir, args.test_mode)
    if not args.test_mode and not claim_single_instance(args.port):
        logging.info("Já existe um Receptor ativo na porta %s; esta inicialização duplicada será encerrada.", args.port)
        return 0

    config = Config(config_dir)
    if not args.test_mode:
        try:
            disable_legacy_carousel(config_dir.parent / "Carousel")
        except (OSError, ValueError) as exc:
            logging.warning("Não foi possível desativar o carrossel antigo: %s", exc)
    if args.computer_name:
        config.data["computer_name"] = args.computer_name
        config.save()

    ui = NotificationUi(test_mode=args.test_mode, config_dir=config.directory)
    cloud_worker = None
    if not args.test_mode:
        cloud_worker = CloudDeliveryWorker(config, ui)
        config.cloud_worker = cloud_worker
        cloud_worker.start()
    try:
        tcp_server = ReceptorTcpServer(("0.0.0.0", args.port), config, ui)
    except OSError as exc:
        # Um painel aberto nesta mesma máquina já pode estar usando a porta
        # principal. O receptor continua útil pela conexão reversa e, por isso,
        # ocupa uma porta livre em vez de encerrar ou disputar a porta.
        logging.warning(
            "Porta TCP %s ocupada (%s). Receptor continuará em uma porta automática.",
            args.port, exc)
        tcp_server = ReceptorTcpServer(("0.0.0.0", 0), config, ui)
    tcp_thread = threading.Thread(target=tcp_server.serve_forever, daemon=True)
    tcp_thread.start()

    discovery = DiscoveryResponder(("0.0.0.0", args.udp_port), config, tcp_server.server_address[1])
    discovery.start()

    # Conexão reversa: o receptor disca para o painel e mantém a conexão aberta.
    # Assim esta máquina não precisa de nenhuma porta de entrada liberada.
    conexoes_reversas = []

    porta_painel = panel_port(args)

    def iniciar_conexoes_reversas():
        """Mantém conexão com os painéis, procurando de novo enquanto não achar.

        A varredura precisa repetir: é normal o painel ainda não estar aberto
        quando o receptor sobe (ex.: logo após o login). Procurar só uma vez
        deixaria o receptor invisível até alguém reiniciá-lo.
        """
        tentando = set()

        while True:
            # Descarta as conexões que já morreram para não acumular threads
            # nem impedir uma nova tentativa para o mesmo endereço.
            vivas = [c for c in conexoes_reversas if c.is_alive()]
            conexoes_reversas[:] = vivas
            tentando &= {c.host for c in vivas}

            hosts = list(args.painel) if args.painel else list(config.panel_hosts)

            # Sem nenhuma conexão viva, vale varrer a rede de novo: o painel
            # pode ter aberto agora, ou mudado de IP desde a última vez.
            if not vivas:
                encontrados = descobrir_paineis(porta_painel)
                if encontrados:
                    logging.info("Painéis encontrados na rede: %s", encontrados)
                for host in encontrados:
                    if host not in hosts:
                        hosts.append(host)

            for host in hosts:
                if host in tentando:
                    continue
                tentando.add(host)
                conexao = ReverseConnection(config, ui, host, porta_painel)
                conexao.start()
                conexoes_reversas.append(conexao)

            time.sleep(PANEL_RESCAN_SECONDS)

    if args.painel:
        logging.info("Painel informado explicitamente: %s", args.painel)

    # Em modo de teste so conectamos se o painel foi informado explicitamente,
    # para os testes automatizados poderem exercitar este caminho sem varrer a rede.
    reverso_habilitado = not args.sem_conexao_reversa and (not args.test_mode or args.painel)
    if reverso_habilitado:
        # em thread separada: a varredura da rede leva alguns segundos e o
        # receptor ja deve estar respondendo enquanto isso.
        threading.Thread(target=iniciar_conexoes_reversas, daemon=True).start()

    def shutdown():
        if cloud_worker is not None:
            cloud_worker.stop()
        for conexao in conexoes_reversas:
            conexao.stop()
        discovery.stop()
        tcp_server.shutdown()
        tcp_server.server_close()
        ui.stop()

    logging.info(
        "Comunicador Receptor pronto. computer_id=%s nome=%s tcp=%s udp=%s",
        config.computer_id, config.computer_name, tcp_server.server_address[1], discovery.bound_port)

    if args.test_mode:
        print(f"COMUNICADOR_RECEPTOR_READY tcp={tcp_server.server_address[1]} udp={discovery.bound_port}", flush=True)

    try:
        ui.run_forever()
    except KeyboardInterrupt:
        pass
    finally:
        shutdown()
        release_single_instance()

    return 0


if __name__ == "__main__":
    sys.exit(main())
