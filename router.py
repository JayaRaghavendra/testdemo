import json
import os
import re
from typing import Any, Dict, Optional
from dotenv import load_dotenv

try:
    from openai import AzureOpenAI
except Exception:
    AzureOpenAI = None  # type: ignore

# Tools available to the router
TOOLS = [
    {
        "name": "duplicates_check",
        "args": {"type": "object", "properties": {"dataset_name": {"type": "string"}, "columns": {"type": "array", "items": {"type": "string"}}, "allowed": {"type": "boolean"}}, "required": ["dataset_name", "columns"  ]},
        "description": "Validate emails in a column against a basic regex pattern.",
    },
    
    {
        "name": "match_master_on_keys",
        "args": {"type": "object", "properties": {"dataset_name": {"type": "string"}, "keys": {"type": "array", "items": {"type": "string"}}, "column": {"type": "string"}}, "required": ["dataset_name", "keys", "column"]},
        "description": "Join the selected dataset to master on keys and compare a column (dates supported).",
    },
    {
        "name": "validate_email_format",
        "args": {"type": "object", "properties": {"dataset_name": {"type": "string"}, "columns": {"type": "array", "items": {"type": "string"}}, "allowed": {"type": "boolean"}}, "required": ["dataset_name", "columns"  ]},
        "description": "Validate that the specified column in the chosen dataset contains properly formatted email addresses.",
    },
]

SYSTEM_PROMPT = (
    "You are a precise SOP check intent router. "
    "Read the user 'Check:' and the <metadata> describing uploaded files. "
    "Pick one validation tool from <tools> and return strict JSON only: {\"tool\": <name>, \"args\": {...}}. "
    "Select the target dataset via \"dataset_name\" using a file name from <metadata>. "
    "If no tool clearly applies or no dataset matches the check, return {\"tool\": \"none\", \"args\": {}}. "
    "If no column names in <metadata> match any tool requirements, return {\"tool\": \"none\", \"args\": {}}. Do not include explanations or any text outside the JSON.")

_last_error: Optional[str] = None


def _client_from_env():
    load_dotenv(override=True)
    key = os.getenv("LLMFOUNDRY_TOKEN") or os.getenv("OPENAI_API_KEY")
    endpoint = os.getenv("base_url") or os.getenv("OPENAI_BASE_URL")
    api_version = os.getenv("AZURE_API_VERSION") or os.getenv("OPENAI_API_VERSION")
    model = os.getenv("OPENAI_MODEL") or "gpt-4o-mini"
    if AzureOpenAI is None or not key or not endpoint or not api_version:
        return None, None, None, None
    try:
        client = AzureOpenAI(api_key=key, azure_endpoint=endpoint, api_version=api_version)
        return client, model, endpoint, api_version
    except Exception as e:
        global _last_error
        _last_error = f"client_init_error: {e}"
        return None, None, None, None


def route_check(text: str, metadata: Optional[str] = None) -> Optional[Dict[str, Any]]:
    client, model, _, _ = _client_from_env()
    if client is None:
        return None
    tools_desc = [{"name": t["name"], "args": t["args"], "description": t["description"]} for t in TOOLS]
    meta_block = f"\n<metadata>\n{metadata}\n</metadata>" if metadata else ""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT + "\n<tools>\n" + json.dumps(tools_desc) + "\n</tools>"},
        {"role": "user", "content": f"Check: {text}{meta_block}"},
    ]
    try:
        resp = client.chat.completions.create(model=model, messages=messages, temperature=0)
        content = resp.choices[0].message.content if resp.choices else None
        if not content:
            return None
        try:
            data = json.loads(content)
        except Exception:
            m = re.search(r"\{[\s\S]*\}", content)
            if not m:
                return None
            data = json.loads(m.group(0))
        if isinstance(data, dict) and "tool" in data and "args" in data:
            return data
        return None
    except Exception as e:
        global _last_error
        _last_error = f"llm_error: {e}"
        return None


def has_llm() -> bool:
    client, _, _, _ = _client_from_env()
    return client is not None

# Optional helper to introspect last router error (for debugging UI)
def last_router_error() -> Optional[str]:
    return _last_error




