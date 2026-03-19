import os
import re
import json
import logging
from datetime import timedelta
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, make_response, request
from openai import OpenAI

DEFAULT_MODEL = "mistral:7b"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_CHAT_TIMEOUT = "120m"
DEFAULT_SYSTEM_PROMPT = "You are a bestselling author. You are known for your compelling storytelling, rich characters, and immersive worlds. Your writing captivates readers and keeps them hooked from the first page to the last. You have a deep understanding of narrative structure, pacing, and character development, allowing you to craft stories that resonate emotionally with your audience. Your creativity knows no bounds, and you are always eager to explore new genres and themes in your writing."
FILES_DIR = (Path(__file__).resolve().parent / "files").resolve()
BOOKS_DIR = (FILES_DIR / "books").resolve()
logger = logging.getLogger(__name__)

def get_env(key: str, fallback: str) -> str:
    value = os.getenv(key, "").strip()
    return value if value else fallback


def get_ollama_base_url() -> str:
    return get_env("OLLAMA_URL", DEFAULT_OLLAMA_URL).rstrip("/")


def get_ollama_openai_base_url() -> str:
    base_url = get_ollama_base_url()
    if base_url.endswith("/v1"):
        return base_url
    return f"{base_url}/v1"


def get_openai_client() -> OpenAI:
    return OpenAI(
        base_url=get_ollama_openai_base_url(),
        api_key=get_env("OPENAI_API_KEY", "ollama"),
    )


def parse_duration_seconds(value: str) -> float:
    duration = value.strip().lower()
    match = re.fullmatch(r"(\d+)(ms|s|m|h)", duration)
    if not match:
        return 300.0

    amount = int(match.group(1))
    unit = match.group(2)
    mapping = {
        "ms": timedelta(milliseconds=amount),
        "s": timedelta(seconds=amount),
        "m": timedelta(minutes=amount),
        "h": timedelta(hours=amount),
    }
    return max(mapping[unit].total_seconds(), 0.001)


def get_ollama_chat_timeout() -> float:
    configured = get_env("OLLAMA_CHAT_TIMEOUT", DEFAULT_OLLAMA_CHAT_TIMEOUT)
    seconds = parse_duration_seconds(configured)
    return seconds if seconds > 0 else 300.0


def error_response(status: int, message: str):
    return jsonify({"error": message}), status


def _safe_files_path(file_path: str) -> Path:
    target = (FILES_DIR / file_path).resolve()
    if target == FILES_DIR or FILES_DIR in target.parents:
        return target
    raise RuntimeError("invalid file path")


def write_file_tool(file_path: str, content: str) -> dict[str, Any]:
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    safe_target = _safe_files_path(file_path)
    safe_target.parent.mkdir(parents=True, exist_ok=True)
    safe_target.write_text(content, encoding="utf-8")
    relative_path = safe_target.relative_to(FILES_DIR)
    return {
        "ok": True,
        "path": str(relative_path),
        "saved_to": str(safe_target),
        "bytes": len(content.encode("utf-8")),
    }


def _normalize_chapter_number(value: Any) -> int:
    try:
        chapter_number = int(value)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("chapter_number must be an integer") from exc
    if chapter_number <= 0:
        raise RuntimeError("chapter_number must be greater than zero")
    return chapter_number


def _parse_novel_chapters(raw_text: str) -> list[dict[str, Any]]:
    chapter_matches = list(
        re.finditer(r"(?m)^##\\s*Chapter\\s+(\\d+)(?:\\s*-\\s*(.*?))?\\s*$", raw_text)
    )
    parsed: list[dict[str, Any]] = []
    for index, match in enumerate(chapter_matches):
        chapter_start = match.start()
        content_start = match.end()
        content_end = chapter_matches[index + 1].start() if index + 1 < len(chapter_matches) else len(raw_text)
        chapter_title = (match.group(2) or "").strip()
        parsed.append(
            {
                "chapter_number": int(match.group(1)),
                "chapter_title": chapter_title,
                "start": chapter_start,
                "end": content_end,
                "content": raw_text[content_start:content_end].strip(),
            }
        )
    return parsed


def _chapter_header(chapter_number: int, chapter_title: str) -> str:
    title = chapter_title.strip()
    if title:
        return f"## Chapter {chapter_number} - {title}"
    return f"## Chapter {chapter_number}"


def _render_novel_document(chapters: list[dict[str, Any]]) -> str:
    section_blocks: list[str] = []
    for chapter in chapters:
        header = _chapter_header(chapter["chapter_number"], chapter.get("chapter_title", ""))
        body = str(chapter.get("content") or "").strip()
        section_blocks.append(f"{header}\n\n{body}".rstrip())
    return "\n\n".join(section_blocks).strip() + "\n"


def manage_novel_chapter_tool(
    action: str,
    file_path: str,
    chapter_number: Any | None = None,
    chapter_title: str = "",
    content: str = "",
) -> dict[str, Any]:
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    BOOKS_DIR.mkdir(parents=True, exist_ok=True)

    safe_target = _safe_files_path(file_path)
    relative_path = safe_target.relative_to(FILES_DIR)
    relative_path_str = str(relative_path)
    if not (relative_path_str == "books" or relative_path_str.startswith("books/")):
        raise RuntimeError("novel chapters must be saved under books/")

    normalized_action = action.strip().lower()
    if normalized_action not in {"read", "save", "update"}:
        raise RuntimeError("action must be one of: read, save, update")

    if normalized_action == "read":
        if not safe_target.exists():
            raise RuntimeError("novel file does not exist")

        raw_text = safe_target.read_text(encoding="utf-8")
        chapters = _parse_novel_chapters(raw_text)
        if chapter_number is None:
            return {
                "ok": True,
                "action": "read",
                "path": relative_path_str,
                "chapter_count": len(chapters),
                "content": raw_text,
            }

        normalized_chapter_number = _normalize_chapter_number(chapter_number)
        for chapter in chapters:
            if chapter["chapter_number"] == normalized_chapter_number:
                return {
                    "ok": True,
                    "action": "read",
                    "path": relative_path_str,
                    "chapter_number": normalized_chapter_number,
                    "chapter_title": chapter.get("chapter_title", ""),
                    "content": chapter.get("content", ""),
                }
        raise RuntimeError("requested chapter was not found")

    normalized_chapter_number = _normalize_chapter_number(chapter_number)
    chapter_body = content.strip()
    if not chapter_body:
        raise RuntimeError("content is required for save/update")

    existing_text = ""
    if safe_target.exists():
        existing_text = safe_target.read_text(encoding="utf-8")
    chapters = _parse_novel_chapters(existing_text)

    chapter_found = False
    for chapter in chapters:
        if chapter["chapter_number"] == normalized_chapter_number:
            chapter["content"] = chapter_body
            if chapter_title.strip():
                chapter["chapter_title"] = chapter_title.strip()
            chapter_found = True
            break

    if normalized_action == "update" and not chapter_found:
        raise RuntimeError("cannot update a chapter that does not exist")

    if normalized_action == "save" and not chapter_found:
        chapters.append(
            {
                "chapter_number": normalized_chapter_number,
                "chapter_title": chapter_title.strip(),
                "content": chapter_body,
            }
        )
        chapters.sort(key=lambda chapter: chapter["chapter_number"])

    rendered = _render_novel_document(chapters)
    safe_target.parent.mkdir(parents=True, exist_ok=True)
    safe_target.write_text(rendered, encoding="utf-8")

    return {
        "ok": True,
        "action": normalized_action,
        "path": relative_path_str,
        "chapter_number": normalized_chapter_number,
        "chapter_title": chapter_title.strip(),
        "bytes": len(rendered.encode("utf-8")),
    }


def get_tools() -> list[dict[str, Any]]:
    return [
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": (
                "Write text content to a file under backend/files only. "
                "The 'content' field MUST contain the exact text generated "
                "in response to the user's request."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": (
                            "Relative file path under backend/files only "
                            "(example: notes/output.txt). Must not contain '..' "
                            "or absolute paths."
                        ),
                        "pattern": "^(?!.*\\.\\.)(?!\\/).*"
                    },
                    "content": {
                        "type": "string",
                        "description": (
                            "The exact text content generated from the user's prompt. "
                            "This must be the full response text to be saved in the file."
                        ),
                    },
                },
                "required": ["file_path", "content"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manage_novel_chapter",
            "description": (
                "Manage chapter-based novel writing under backend/files/books. "
                "Use action='read' to load existing chapters for coherence before writing. "
                "Use action='save' to save a chapter (creates or replaces). "
                "Use action='update' to revise an existing chapter when coherence issues are found."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["read", "save", "update"],
                        "description": "Operation to execute on the novel file.",
                    },
                    "file_path": {
                        "type": "string",
                        "description": (
                            "Relative file path under backend/files/books (example: books/my_novel.txt). "
                            "Must not contain '..' or absolute paths."
                        ),
                        "pattern": "^(?!.*\\.\\.)(?!\\/).*"
                    },
                    "chapter_number": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "Chapter number to read/save/update. Optional when reading full novel.",
                    },
                    "chapter_title": {
                        "type": "string",
                        "description": "Optional chapter title used when saving or updating a chapter.",
                    },
                    "content": {
                        "type": "string",
                        "description": "Chapter content used when saving or updating.",
                    },
                },
                "required": ["action", "file_path"],
                "additionalProperties": False,
            },
        },
    },
]


def _wants_file_save(messages: list[dict[str, Any]]) -> bool:
    latest_user_text = ""
    for message in reversed(messages):
        if not isinstance(message, dict):
            continue
        if str(message.get("role") or "").strip() != "user":
            continue
        latest_user_text = str(message.get("content") or "").lower()
        break

    if not latest_user_text:
        return False

    file_terms = ["file", "save", "write", "store", "stoor", "lêer", "leer", "bewaar"]
    return any(term in latest_user_text for term in file_terms)


def _wants_novel_chapter_management(messages: list[dict[str, Any]]) -> bool:
    latest_user_text = ""
    for message in reversed(messages):
        if not isinstance(message, dict):
            continue
        if str(message.get("role") or "").strip() != "user":
            continue
        latest_user_text = str(message.get("content") or "").lower()
        break

    if not latest_user_text:
        return False

    has_story_context = any(
        marker in latest_user_text
        for marker in ["novel", "story", "book"]
    )
    has_chapter_context = "chapter" in latest_user_text
    has_update_intent = any(
        marker in latest_user_text
        for marker in ["coherent", "coherence", "revise", "update", "edit", "continue"]
    )
    return (has_story_context and has_chapter_context) or (has_chapter_context and has_update_intent)


def _attempt_execute_textual_write_file_tool(content: str) -> tuple[str, bool]:
    pattern = re.compile(
        r"\[\s*\{\s*\"name\"\s*:\s*\"write_file\"\s*,\s*\"arguments\"\s*:\s*(\{.*?\})\s*\}\s*\]",
        re.DOTALL,
    )
    match = pattern.search(content)
    if match is None:
        return content, False

    try:
        payload = json.loads(match.group(0))
        if not isinstance(payload, list) or not payload:
            return content, False

        first = payload[0] if isinstance(payload[0], dict) else {}
        if str(first.get("name") or "").strip() != "write_file":
            return content, False

        arguments = first.get("arguments")
        if isinstance(arguments, str):
            arguments = json.loads(arguments)
        if not isinstance(arguments, dict):
            return content, False

        file_path = str(arguments.get("file_path") or "").strip()
        file_content = str(arguments.get("content") or "")
        if not file_path:
            return content, False

        write_file_tool(file_path=file_path, content=file_content)
    except Exception:
        return content, False

    cleaned = f"{content[:match.start()]}{content[match.end():]}".strip()
    return cleaned, True


def call_ollama(model: str, messages: list[dict[str, Any]]) -> str:
    client = get_openai_client()
    system_prompt = get_env("SYSTEM_PROMPT", DEFAULT_SYSTEM_PROMPT)
    must_save_to_file = _wants_file_save(messages)
    must_manage_novel = _wants_novel_chapter_management(messages)
    if must_save_to_file:
        system_prompt = (
            f"{system_prompt}\n"
            "If the user asks to save output to a file, you must call the write_file tool. "
            "Do not only describe how to save; perform the save via tool call."
        )
    if must_manage_novel:
        system_prompt = (
            f"{system_prompt}\n"
            "For novel writing requests, use manage_novel_chapter to keep chapters coherent. "
            "Read existing novel content first (action='read') before writing a new chapter. "
            "Save each chapter with action='save'. "
            "If a chapter conflicts with prior story context, revise it with action='update'."
        )
    prepared_messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt}
    ]
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or "").strip()
        content = str(message.get("content") or "").strip()
        if role and content:
            prepared_messages.append({"role": role, "content": content})

    if not prepared_messages:
        raise RuntimeError("messages are required")

    try:
        response = client.chat.completions.create(
            model=model,
            messages=prepared_messages,
            tools=get_tools(),
            tool_choice="required" if (must_save_to_file or must_manage_novel) else "auto",
            timeout=get_ollama_chat_timeout(),
        )
    except Exception as exc:
        raise RuntimeError("failed to reach ollama. ensure ollama is running") from exc

    choice = response.choices[0] if response.choices else None
    if choice is None or choice.message is None:
        raise RuntimeError("unexpected ollama response")

    tool_calls = choice.message.tool_calls or []
    executed_any_tool = False
    executed_write_file_tool = False
    saved_file_paths: list[str] = []
    if tool_calls:
        assistant_message: dict[str, Any] = {
            "role": "assistant",
            "content": choice.message.content or "",
            "tool_calls": [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.function.name,
                        "arguments": call.function.arguments,
                    },
                }
                for call in tool_calls
            ],
        }
        prepared_messages.append(assistant_message)

        for call in tool_calls:
            result_payload: dict[str, Any]
            if call.function.name == "write_file":
                try:
                    args = json.loads(call.function.arguments or "{}")
                    file_path = str(args.get("file_path") or "").strip()
                    content = str(args.get("content") or "")
                    if not file_path:
                        raise RuntimeError("file_path is required")
                    result_payload = write_file_tool(file_path=file_path, content=content)
                    if result_payload.get("ok"):
                        executed_any_tool = True
                        executed_write_file_tool = True
                        saved_path = str(result_payload.get("path") or "").strip()
                        if saved_path:
                            saved_file_paths.append(saved_path)
                except Exception as exc:
                    result_payload = {"ok": False, "error": str(exc)}
            elif call.function.name == "manage_novel_chapter":
                try:
                    args = json.loads(call.function.arguments or "{}")
                    action = str(args.get("action") or "").strip()
                    file_path = str(args.get("file_path") or "").strip()
                    chapter_number = args.get("chapter_number")
                    chapter_title = str(args.get("chapter_title") or "")
                    content = str(args.get("content") or "")
                    if not action:
                        raise RuntimeError("action is required")
                    if not file_path:
                        raise RuntimeError("file_path is required")
                    result_payload = manage_novel_chapter_tool(
                        action=action,
                        file_path=file_path,
                        chapter_number=chapter_number,
                        chapter_title=chapter_title,
                        content=content,
                    )
                    if result_payload.get("ok"):
                        executed_any_tool = True
                        saved_path = str(result_payload.get("path") or "").strip()
                        if saved_path and saved_path not in saved_file_paths:
                            saved_file_paths.append(saved_path)
                except Exception as exc:
                    result_payload = {"ok": False, "error": str(exc)}
            else:
                result_payload = {"ok": False, "error": "unsupported tool"}

            prepared_messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result_payload),
                }
            )

        try:
            response = client.chat.completions.create(
                model=model,
                messages=prepared_messages,
                tools=get_tools(),
                tool_choice="none",
                timeout=get_ollama_chat_timeout(),
            )
        except Exception as exc:
            raise RuntimeError("failed to complete response after tool call") from exc

    choice = response.choices[0] if response.choices else None
    if choice is None or choice.message is None:
        raise RuntimeError("unexpected ollama response")

    content_raw = choice.message.content
    if isinstance(content_raw, str):
        content = content_raw.strip()
    else:
        content_parts: list[str] = []
        if isinstance(content_raw, list):
            for part in content_raw:
                text = getattr(part, "text", "")
                if text:
                    content_parts.append(str(text))
        content = "".join(content_parts).strip()

    if must_save_to_file and not executed_write_file_tool:
        content, executed_write_file_tool = _attempt_execute_textual_write_file_tool(content)
        if not content:
            content = "Saved your response to the requested file."

    if not content:
        if (must_save_to_file and executed_write_file_tool) or (must_manage_novel and executed_any_tool):
            if saved_file_paths:
                return f"Saved your response to {saved_file_paths[-1]}."
            return "Saved your response to the requested file."
        raise RuntimeError("empty response from ollama")

    return content


def fetch_available_models() -> list[str]:
    client = get_openai_client()

    try:
        response = client.models.list(timeout=30)
    except Exception as exc:
        raise RuntimeError("failed to reach ollama tags endpoint") from exc

    models: list[str] = []
    for item in response.data:
        model_id = str(getattr(item, "id", "") or "").strip()
        if model_id:
            models.append(model_id)

    if not models:
        raise RuntimeError("no models found in ollama tags response")

    return models
