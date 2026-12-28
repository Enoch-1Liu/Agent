from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
import flet as ft
import httpx

load_dotenv()

CONFIG_PATH = Path.home() / ".personal_agent_desktop.json"


def load_config() -> dict[str, str]:
    saved: dict[str, str] = {}
    if CONFIG_PATH.exists():
        try:
            saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            saved = {}
    return {
        "backend_url": (
            saved.get("backend_url") or os.getenv("BACKEND_URL", "")
        ).strip().rstrip("/"),
        "api_key": (
            saved.get("api_key") or os.getenv("BACKEND_API_KEY", "")
        ).strip(),
    }


def save_config(backend_url: str, api_key: str) -> None:
    payload = {
        "backend_url": backend_url.strip().rstrip("/"),
        "api_key": api_key.strip(),
    }
    CONFIG_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


async def main(page: ft.Page) -> None:
    page.title = "Agent"
    page.theme_mode = ft.ThemeMode.SYSTEM
    page.window.width = 1040
    page.window.height = 720
    page.window.min_width = 780
    page.window.min_height = 540
    page.padding = 0

    config = load_config()
    chat_history: list[tuple[str, str]] = []
    deadlines_days = 7

    status_bar = ft.ProgressBar(visible=False)

    def notify(message: str) -> None:
        page.show_dialog(ft.SnackBar(ft.Text(message)))
        page.update()

    def set_loading(loading: bool) -> None:
        status_bar.visible = loading
        page.update()

    async def api_request(
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        auth: bool = True,
        timeout: float = 60.0,
    ) -> Any:
        base_url = config["backend_url"]
        if not base_url:
            raise RuntimeError("Set your Railway Backend URL in the Settings tab first.")
        headers: dict[str, str] = {}
        if auth:
            if not config["api_key"]:
                raise RuntimeError("Set your Backend API Key in the Settings tab first.")
            headers["X-API-Key"] = config["api_key"]

        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.request(
                method,
                f"{base_url}{path}",
                params=params,
                json=json_body,
                headers=headers,
            )
            resp.raise_for_status()
            return resp.json()

    # --- 1. Briefing View ---
    briefing_meta = ft.Text("", size=12, color=ft.Colors.GREY_500)
    briefing_md = ft.Markdown(
        value="Loading your latest briefing...",
        selectable=True,
        extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
    )

    async def load_briefing(refresh: bool = False) -> None:
        set_loading(True)
        try:
            data = await api_request(
                "GET", "/briefing", params={"refresh": str(refresh).lower()}
            )
            briefing_md.value = data.get("content", "No briefing content returned.")
            created = data.get("created_at")
            briefing_meta.value = (
                f"Generated: {created}" if created else "Freshly generated"
            )
        except Exception as exc:
            briefing_md.value = f"**Could not load briefing:** {exc}"
        finally:
            set_loading(False)

    async def handle_sync(_e: ft.ControlEvent) -> None:
        set_loading(True)
        try:
            data = await api_request("POST", "/sync", timeout=120.0)
            email_stats = data.get("email_triage", {})
            notify(
                f"Synced! Canvas: {data.get('canvas_events_synced', 0)} | "
                f"Emails: {email_stats.get('processed', 0)} | "
                f"New drafts: {email_stats.get('drafts_created', 0)}"
            )
            await load_briefing(refresh=False)
        except Exception as exc:
            notify(f"Sync failed: {exc}")
        finally:
            set_loading(False)

    briefing_view = ft.Column(
        expand=True,
        spacing=12,
        controls=[
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Column(
                        spacing=2,
                        controls=[
                            ft.Text("Today's Briefing", size=24, weight=ft.FontWeight.BOLD),
                            briefing_meta,
                        ],
                    ),
                    ft.Row(
                        spacing=8,
                        controls=[
                            ft.OutlinedButton(
                                content="Sync Now",
                                icon=ft.Icons.SYNC,
                                on_click=handle_sync,
                            ),
                            ft.Button(
                                content="Refresh Briefing",
                                icon=ft.Icons.REFRESH,
                                on_click=lambda _e: page.run_task(load_briefing, True),
                            ),
                        ],
                    ),
                ],
            ),
            ft.Divider(height=1),
            ft.Container(
                expand=True,
                padding=16,
                border_radius=10,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                content=ft.Column(scroll=ft.ScrollMode.AUTO, controls=[briefing_md]),
            ),
        ],
    )

    # --- 2. Deadlines View ---
    deadlines_list = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, spacing=10)

    async def load_deadlines(days: int | None = None) -> None:
        nonlocal deadlines_days
        if days is not None:
            deadlines_days = days
        set_loading(True)
        try:
            items = await api_request(
                "GET", "/deadlines", params={"days": deadlines_days}
            )
            deadlines_list.controls.clear()
            if not items:
                deadlines_list.controls.append(
                    ft.Text(
                        f"No deadlines in the next {deadlines_days} days.",
                        color=ft.Colors.GREY_500,
                    )
                )
            else:
                for item in items:
                    course = item.get("course") or item.get("source", "Canvas")
                    title = item.get("title", "Untitled")
                    due_at = item.get("due_at", "")
                    desc = (item.get("description") or "").strip()

                    card_lines: list[ft.Control] = [
                        ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            controls=[
                                ft.Text(title, size=15, weight=ft.FontWeight.W_600, expand=True),
                                ft.Text(due_at, size=12, color=ft.Colors.PRIMARY),
                            ],
                        ),
                        ft.Text(course, size=12, color=ft.Colors.GREY_500),
                    ]
                    if desc:
                        card_lines.append(ft.Text(desc[:240], size=13, selectable=True))

                    deadlines_list.controls.append(
                        ft.Container(
                            padding=14,
                            border_radius=10,
                            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                            content=ft.Column(spacing=4, controls=card_lines),
                        )
                    )
        except Exception as exc:
            deadlines_list.controls = [ft.Text(f"Could not load deadlines: {exc}")]
        finally:
            set_loading(False)

    deadlines_view = ft.Column(
        expand=True,
        spacing=12,
        controls=[
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text("Upcoming Deadlines", size=24, weight=ft.FontWeight.BOLD),
                    ft.Row(
                        spacing=8,
                        controls=[
                            ft.OutlinedButton(
                                content="7 Days",
                                on_click=lambda _e: page.run_task(load_deadlines, 7),
                            ),
                            ft.OutlinedButton(
                                content="14 Days",
                                on_click=lambda _e: page.run_task(load_deadlines, 14),
                            ),
                            ft.OutlinedButton(
                                content="30 Days",
                                on_click=lambda _e: page.run_task(load_deadlines, 30),
                            ),
                        ],
                    ),
                ],
            ),
            ft.Divider(height=1),
            deadlines_list,
        ],
    )

    # --- 3. Drafts View ---
    drafts_list = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, spacing=12)

    async def update_draft(draft_id: int, status: str) -> None:
        set_loading(True)
        try:
            await api_request(
                "PATCH", f"/drafts/{draft_id}", json_body={"status": status}
            )
            notify(f"Draft #{draft_id} marked as {status}.")
            await load_drafts()
        except Exception as exc:
            notify(f"Failed to update draft: {exc}")
        finally:
            set_loading(False)

    async def load_drafts() -> None:
        set_loading(True)
        try:
            drafts = await api_request("GET", "/drafts")
            drafts_list.controls.clear()
            if not drafts:
                drafts_list.controls.append(
                    ft.Text("No pending email drafts.", color=ft.Colors.GREY_500)
                )
            else:
                for draft in drafts:
                    draft_id = draft["id"]
                    sender = draft.get("sender", "Unknown")
                    subject = draft.get("subject", "(No subject)")
                    body = (draft.get("draft_body") or "").strip()

                    drafts_list.controls.append(
                        ft.Container(
                            padding=16,
                            border_radius=10,
                            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                            content=ft.Column(
                                spacing=8,
                                controls=[
                                    ft.Text(
                                        f"#{draft_id} — {subject}",
                                        size=15,
                                        weight=ft.FontWeight.W_600,
                                    ),
                                    ft.Text(f"From: {sender}", size=12, color=ft.Colors.GREY_500),
                                    ft.TextField(
                                        value=body,
                                        multiline=True,
                                        min_lines=3,
                                        max_lines=10,
                                        read_only=True,
                                    ),
                                    ft.Row(
                                        spacing=8,
                                        controls=[
                                            ft.Button(
                                                content="Approve",
                                                icon=ft.Icons.CHECK,
                                                on_click=lambda _e, d_id=draft_id: page.run_task(
                                                    update_draft, d_id, "approved"
                                                ),
                                            ),
                                            ft.OutlinedButton(
                                                content="Dismiss",
                                                icon=ft.Icons.CLOSE,
                                                on_click=lambda _e, d_id=draft_id: page.run_task(
                                                    update_draft, d_id, "dismissed"
                                                ),
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                        )
                    )
        except Exception as exc:
            drafts_list.controls = [ft.Text(f"Could not load drafts: {exc}")]
        finally:
            set_loading(False)

    drafts_view = ft.Column(
        expand=True,
        spacing=12,
        controls=[
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text("Email Drafts", size=24, weight=ft.FontWeight.BOLD),
                    ft.OutlinedButton(
                        content="Refresh",
                        icon=ft.Icons.REFRESH,
                        on_click=lambda _e: page.run_task(load_drafts),
                    ),
                ],
            ),
            ft.Divider(height=1),
            drafts_list,
        ],
    )

    # --- 4. Chat View ---
    chat_list = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, spacing=10)
    chat_input = ft.TextField(
        hint_text="Ask your agent about deadlines, emails, or drafts...",
        expand=True,
        autofocus=False,
    )

    def render_chat() -> None:
        chat_list.controls.clear()
        if not chat_history:
            chat_list.controls.append(
                ft.Text(
                    "Ask anything—for example: 'What do I have due this week?'",
                    color=ft.Colors.GREY_500,
                )
            )
            return
        for role, text in chat_history:
            is_user = role == "user"
            chat_list.controls.append(
                ft.Row(
                    alignment=(
                        ft.MainAxisAlignment.END
                        if is_user
                        else ft.MainAxisAlignment.START
                    ),
                    controls=[
                        ft.Container(
                            padding=12,
                            border_radius=10,
                            width=640,
                            bgcolor=(
                                ft.Colors.PRIMARY_CONTAINER
                                if is_user
                                else ft.Colors.SURFACE_CONTAINER_HIGHEST
                            ),
                            content=ft.Markdown(
                                value=text,
                                selectable=True,
                                extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
                            ),
                        )
                    ],
                )
            )

    async def send_chat(_e: ft.ControlEvent) -> None:
        msg = (chat_input.value or "").strip()
        if not msg:
            return
        chat_input.value = ""
        chat_history.append(("user", msg))
        render_chat()
        set_loading(True)
        try:
            data = await api_request("POST", "/chat", json_body={"message": msg})
            chat_history.append(("agent", data.get("reply", "(No reply)")))
        except Exception as exc:
            chat_history.append(("agent", f"**Error:** {exc}"))
        finally:
            render_chat()
            set_loading(False)

    chat_input.on_submit = send_chat
    render_chat()

    chat_view = ft.Column(
        expand=True,
        spacing=12,
        controls=[
            ft.Text("Chat with Agent", size=24, weight=ft.FontWeight.BOLD),
            ft.Divider(height=1),
            chat_list,
            ft.Row(
                spacing=8,
                controls=[
                    chat_input,
                    ft.Button(
                        content="Send",
                        icon=ft.Icons.SEND,
                        on_click=send_chat,
                    ),
                ],
            ),
        ],
    )

    # --- 5. Settings View ---
    url_field = ft.TextField(
        label="Railway Backend URL",
        hint_text="https://your-app.up.railway.app",
        value=config["backend_url"],
    )
    key_field = ft.TextField(
        label="Backend API Key (X-API-Key)",
        value=config["api_key"],
        password=True,
        can_reveal_password=True,
    )

    async def handle_save_settings(_e: ft.ControlEvent) -> None:
        config["backend_url"] = (url_field.value or "").strip().rstrip("/")
        config["api_key"] = (key_field.value or "").strip()
        save_config(config["backend_url"], config["api_key"])
        notify(f"Saved settings to {CONFIG_PATH.name}")

    async def handle_test_connection(_e: ft.ControlEvent) -> None:
        config["backend_url"] = (url_field.value or "").strip().rstrip("/")
        config["api_key"] = (key_field.value or "").strip()
        set_loading(True)
        try:
            health = await api_request("GET", "/health", auth=False, timeout=15.0)
            await api_request("GET", "/deadlines", params={"days": 1}, timeout=15.0)
            notify(f"Connected! Server status: {health.get('status', 'ok')}")
        except Exception as exc:
            notify(f"Connection failed: {exc}")
        finally:
            set_loading(False)

    settings_view = ft.Column(
        expand=True,
        spacing=14,
        controls=[
            ft.Text("Settings", size=24, weight=ft.FontWeight.BOLD),
            ft.Divider(height=1),
            url_field,
            key_field,
            ft.Row(
                spacing=10,
                controls=[
                    ft.Button(
                        content="Save",
                        icon=ft.Icons.SAVE,
                        on_click=handle_save_settings,
                    ),
                    ft.OutlinedButton(
                        content="Test Connection",
                        icon=ft.Icons.CHECK_CIRCLE_OUTLINE,
                        on_click=handle_test_connection,
                    ),
                ],
            ),
            ft.Text(
                f"Config file: {CONFIG_PATH}",
                size=12,
                color=ft.Colors.GREY_500,
            ),
        ],
    )

    # --- Navigation Layout ---
    views = [briefing_view, deadlines_view, drafts_view, chat_view, settings_view]
    content_host = ft.Container(expand=True, padding=20, content=briefing_view)

    async def on_nav_change(e: ft.ControlEvent) -> None:
        idx = e.control.selected_index
        content_host.content = views[idx]
        page.update()
        if idx == 0:
            await load_briefing(refresh=False)
        elif idx == 1:
            await load_deadlines()
        elif idx == 2:
            await load_drafts()

    rail = ft.NavigationRail(
        selected_index=0,
        label_type=ft.NavigationRailLabelType.ALL,
        min_width=92,
        destinations=[
            ft.NavigationRailDestination(
                icon=ft.Icons.WB_SUNNY_OUTLINED,
                selected_icon=ft.Icons.WB_SUNNY,
                label="Briefing",
            ),
            ft.NavigationRailDestination(
                icon=ft.Icons.EVENT_NOTE_OUTLINED,
                selected_icon=ft.Icons.EVENT_NOTE,
                label="Deadlines",
            ),
            ft.NavigationRailDestination(
                icon=ft.Icons.MAIL_OUTLINE,
                selected_icon=ft.Icons.MAIL,
                label="Drafts",
            ),
            ft.NavigationRailDestination(
                icon=ft.Icons.CHAT_BUBBLE_OUTLINE,
                selected_icon=ft.Icons.CHAT_BUBBLE,
                label="Chat",
            ),
            ft.NavigationRailDestination(
                icon=ft.Icons.SETTINGS_OUTLINED,
                selected_icon=ft.Icons.SETTINGS,
                label="Settings",
            ),
        ],
        on_change=on_nav_change,
    )

    page.add(
        ft.Column(
            expand=True,
            spacing=0,
            controls=[
                status_bar,
                ft.Row(
                    expand=True,
                    spacing=0,
                    controls=[rail, ft.VerticalDivider(width=1), content_host],
                ),
            ],
        )
    )

    # Initial load
    if config["backend_url"] and config["api_key"]:
        await load_briefing(refresh=False)
    else:
        rail.selected_index = 4
        content_host.content = settings_view
        page.update()
        notify("Enter your Railway URL and API Key to get started.")


if __name__ == "__main__":
    ft.run(main)