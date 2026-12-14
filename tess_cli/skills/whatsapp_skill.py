from abc import ABC, abstractmethod
from typing import Dict, List, Optional
from .base_skill import BaseSkill


_BULK_KEYWORDS = {"all", "everyone", "everybody", "broadcast", "all contacts"}


def is_bulk_recipient(contact) -> bool:
    """Reject multi-recipient lists or bulk-broadcast keywords."""
    if isinstance(contact, (list, tuple, set)):
        return True
    raw = str(contact or "").strip()
    if not raw:
        return False
    if any(sep in raw for sep in (",", ";", "\n")):
        return True
    return raw.lower() in _BULK_KEYWORDS


class WhatsAppAdapter(ABC):
    """Swappable backend interface for WhatsApp contact resolution and sending."""

    @abstractmethod
    def search_contacts(self, query: str) -> List[Dict[str, str]]:
        """Return matching contacts as [{'name': ..., 'id': ...}, ...]."""

    @abstractmethod
    def send_message(self, contact_id: str, message: str) -> str:
        """Send a single message to resolved contact_id."""


class DryRunWhatsAppAdapter(WhatsAppAdapter):
    """In-memory dry-run adapter that records messages without sending anything live."""

    def __init__(self, contacts: Optional[List[Dict[str, str]]] = None):
        self.contacts = list(contacts or [])
        self.sent: List[Dict[str, str]] = []

    def search_contacts(self, query: str) -> List[Dict[str, str]]:
        q = str(query or "").strip().lower()
        if not q:
            return []
        return [
            c for c in self.contacts
            if q in str(c.get("name", "")).lower() or q in str(c.get("id", "")).lower()
        ]

    def send_message(self, contact_id: str, message: str) -> str:
        self.sent.append({"contact_id": contact_id, "message": message})
        return f"[DRY RUN] Would send WhatsApp message to {contact_id}: {message}"


class WhatsAppClientAdapter(WhatsAppAdapter):
    """Adapter wrapping TESS's existing WhatsAppClient."""

    def __init__(self, client, contacts: Optional[List[Dict[str, str]]] = None):
        self.client = client
        self.contacts = list(contacts or [])

    def search_contacts(self, query: str) -> List[Dict[str, str]]:
        q = str(query or "").strip()
        if not q:
            return []
        if self.contacts:
            ql = q.lower()
            return [
                c for c in self.contacts
                if ql in str(c.get("name", "")).lower() or ql in str(c.get("id", "")).lower()
            ]
        return [{"name": q, "id": q}]

    def send_message(self, contact_id: str, message: str) -> str:
        return str(self.client.send_message(contact_id, message))


class WhatsAppSkill(BaseSkill):
    """
    Draft, resolve contact (disambiguate if >1 match), preview, and send a single
    WhatsApp message behind a swappable WhatsAppAdapter with dry-run support.
    """

    name = "whatsapp_skill"
    description = (
        "Draft, preview, and send a single WhatsApp message via a swappable adapter "
        "with contact disambiguation and dry-run support."
    )
    intents = ["whatsapp_send_op", "whatsapp_draft_op"]
    risk_level = "send_delete_pay"
    timeout_seconds = 30.0
    schema = {
        "type": "object",
        "properties": {
            "sub_action": {"type": "string"},
            "contact": {"type": "string"},
            "message": {"type": "string"},
            "dry_run": {"type": "boolean"},
        },
        "required": ["contact", "message"],
    }

    def __init__(self, brain=None, config=None, adapter: Optional[WhatsAppAdapter] = None):
        super().__init__(brain=brain, config=config)
        self.adapter = adapter

    def describe_confirmation(self, action_data: dict) -> str:
        return (
            f"[WHATSAPP SEND] Recipient: {action_data.get('contact')} | "
            f"Message: {action_data.get('message')}"
        )

    @staticmethod
    def _resolve_single_contact(adapter: WhatsAppAdapter, query: str):
        matches = adapter.search_contacts(query)
        if not matches:
            return None, f"Error: No contact found matching '{query}'."
        if len(matches) == 1:
            return matches[0], None
        ql = str(query).strip().lower()
        exact = [
            m for m in matches
            if str(m.get("name", "")).strip().lower() == ql
            or str(m.get("id", "")).strip().lower() == ql
        ]
        if len(exact) == 1:
            return exact[0], None
        options = ", ".join(f"{m.get('name')} ({m.get('id')})" for m in matches)
        return None, (
            f"Ambiguous contact '{query}'. Multiple matches found: {options}. "
            "Please specify which exact contact."
        )

    def execute(self, action_data: dict, context: dict) -> str:
        contact = action_data.get("contact")
        message = str(action_data.get("message") or "").strip()
        sub = str(action_data.get("sub_action") or "").lower()
        dry_run = bool(action_data.get("dry_run", False))

        if is_bulk_recipient(contact):
            return "Error: Bulk messaging is disabled. Specify a single contact."
        if not message:
            return "Error: Message content cannot be empty."

        comps = (context or {}).get("components", {})
        base_adapter = comps.get("whatsapp_adapter") or self.adapter
        if base_adapter is None and comps.get("whatsapp") is not None:
            base_adapter = WhatsAppClientAdapter(comps["whatsapp"])

        if dry_run:
            contacts = getattr(base_adapter, "contacts", None)
            if contacts is None and base_adapter is None:
                contacts = [{"name": str(contact), "id": str(contact)}]
            adapter = DryRunWhatsAppAdapter(contacts=contacts if contacts is not None else [{"name": str(contact), "id": str(contact)}])
        else:
            adapter = base_adapter

        if adapter is None:
            return "Error: No WhatsApp adapter or client configured."

        resolved, err = self._resolve_single_contact(adapter, str(contact))
        if err:
            return err

        if sub == "draft" or action_data.get("action") == "whatsapp_draft_op":
            return (
                f"[WHATSAPP DRAFT PREVIEW]\n"
                f"To: {resolved['name']} ({resolved['id']})\n"
                f"Message: {message}\n"
                f"Reply 'yes' to send."
            )

        if dry_run:
            dry_res = adapter.send_message(resolved["id"], message)
            return f"[DRY RUN] Would send WhatsApp message to {resolved['name']} ({resolved['id']}): {message}"

        return adapter.send_message(resolved["id"], message)
