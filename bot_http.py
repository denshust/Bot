# bot_http.py  — простий, надійний бот через Telegram HTTP API (requests)
# ПРИМІТКА: зупини будь-який інший процес, що використовує той же токен, перед запуском.

import time
import requests
import json
import os
from typing import Dict, Any, List

# ========== Налаштування ==========
API_TOKEN = os.getenv("TOKEN")
ADMIN_ID = int(os.getenv("TelegramID", "0"))    # заміни на свій Telegram ID (@userinfobot допоможе)

POLL_INTERVAL = 1.0  # сек між викликами getUpdates якщо немає результатів
MAPPING_FILE = "mapping.json"
RECENT_FILE = "recent.json"
RECENT_LIMIT = 200
DEFAULT_IMAGE_REPLY = (
    "✅ Спасибо! Для анализа нужно прислать ДВА скриншота:\n\n"
    "1️⃣ Скрин с результатами по 3 эмблемам (видно очки, которые они принесли).\n"
    "2️⃣ Скрин с прогнозом по 5 эмблемам.\n\n"
    "⚡ Если уже прислали ДВА - просто ждите !\n\n"
    "⏳ Анализ может занять до 12 часов — по готовности вы получите рекомендации: "
    "кого из игроков лучше поменять и какие эмблемы оптимальнее использовать."
)

# ==================================

BASE = f"https://api.telegram.org/bot{API_TOKEN}"

def api(method: str, params: dict = None, files: dict = None) -> dict:
    url = f"{BASE}/{method}"
    try:
        if files:
            r = requests.post(url, data=params or {}, files=files, timeout=30)
        else:
            r = requests.post(url, data=params or {}, timeout=30)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print("API ERROR:", e)
        raise

def load_json(path: str, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"Не вдалося прочитати {path}: {e}")
    return default

def save_json(path: str, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"Saved {path} (items={len(data) if hasattr(data,'__len__') else 'n/a'})")
    except Exception as e:
        print("Save error:", e)

mapping: Dict[str, Dict[str, Any]] = load_json(MAPPING_FILE, {})
recent: List[Dict[str, Any]] = load_json(RECENT_FILE, [])

def add_or_update_recent(user: Dict[str, Any]):
    uid = int(user["id"])
    uname = user.get("username") or ""
    name = (user.get("first_name","") + " " + user.get("last_name","")).strip()
    # remove old
    global recent
    recent = [r for r in recent if r.get("user_id") != uid]
    recent.insert(0, {"user_id": uid, "username": uname, "name": name})
    recent = recent[:RECENT_LIMIT]
    save_json(RECENT_FILE, recent)
    print("Recent updated:", uid, name, uname)

def forward_message_to_admin(from_chat_id: int, message_id: int) -> Dict[str, Any]:
    # forwardMessage
    res = api("forwardMessage", {"chat_id": ADMIN_ID, "from_chat_id": from_chat_id, "message_id": message_id})
    return res

def send_message_to(user_id: int, text: str) -> Dict[str, Any]:
    return api("sendMessage", {"chat_id": user_id, "text": text})

def print_raw_update(u: Dict[str, Any]):
    print("=== Raw update ===")
    print(json.dumps(u, ensure_ascii=False, indent=2))
    print("==================")

def main():
    print("Starting simple HTTP bot. Make sure no other process uses this token.")
    offset = None
    global mapping, recent

    # Try to get last update_id to avoid processing old ones (optional)
    try:
        r = api("getUpdates", {"limit": 1})
        if r.get("ok") and r.get("result"):
            last_id = r["result"][-1]["update_id"]
            offset = last_id + 1
            print("Initial offset set to", offset)
    except Exception as e:
        print("Initial getUpdates failed:", e)

    while True:
        params = {"timeout": 30}
        if offset:
            params["offset"] = offset
        try:
            r = api("getUpdates", params)
        except Exception as e:
            print("getUpdates error:", e)
            time.sleep(POLL_INTERVAL)
            continue

        if not r.get("ok"):
            print("getUpdates not ok:", r)
            time.sleep(POLL_INTERVAL)
            continue

        results = r.get("result", [])
        if not results:
            # nothing new
            continue

        for upd in results:
            print_raw_update(upd)
            offset = upd["update_id"] + 1  # next offset
            # handle message
            msg = upd.get("message") or upd.get("edited_message")
            if not msg:
                print("No message in update, skipping.")
                continue

            chat = msg.get("chat", {})
            from_user = msg.get("from", {})
            chat_id = chat.get("id")
            user_id = from_user.get("id")
            print(f"Message from chat_id={chat_id} user_id={user_id}")

            # --- ADMIN handling (замініть поточний admin-блок цим) ---
            if user_id == ADMIN_ID:
                # Якщо адмін робить Reply на переслане повідомлення
                replied = msg.get("reply_to_message")
                if replied:
                    replied_id = replied.get("message_id")
                    key = str(replied_id)
                    if key in mapping:
                        target_user = mapping[key]["user_id"]
                        orig_msg_id = mapping[key].get("orig_msg_id")  # це message_id в чаті користувача
                        try:
                            # копіюємо саме admin-message (твою відповідь) в чат користувача
                            # і вказуємо reply_to_message_id=orig_msg_id — тоді у користувача буде "цитата"
                            params = {
                                "chat_id": target_user,
                                "from_chat_id": chat_id,            # це = ADMIN_ID
                                "message_id": msg.get("message_id"),
                                "reply_to_message_id": orig_msg_id
                            }
                            res = api("copyMessage", params)
                            if res.get("ok"):
                                send_message_to(ADMIN_ID, f"✅ Відправлено користувачу {target_user} як reply (прив'язано до orig_msg_id={orig_msg_id}).")
                                print("Reply-copied to", target_user, res)
                            else:
                                send_message_to(ADMIN_ID, f"❌ copyMessage не вдався: {res}")
                                print("copyMessage failed:", res)
                        except Exception as e:
                            send_message_to(ADMIN_ID, f"❌ Помилка при відправці через Reply: {e}")
                            print("Error on copyMessage:", e)
                        continue
                    else:
                        send_message_to(ADMIN_ID, "Не знайдено mapping для цього Reply — будь ласка, reply на саме переслане повідомлення (те з картинкою).")
                        continue

                # 2) Існуючі admin-команди (як /msg, /msgidx, /recent)
                text = (msg.get("text") or "").strip()
                if text.startswith("/msg "):
                    # ... (скопіюй сюди існуючу обробку /msg з твого скрипта)
                    parts = text.split(maxsplit=2)
                    if len(parts) < 3:
                        send_message_to(ADMIN_ID, "Використання: /msg <user_id> <текст>")
                        continue
                    try:
                        target = int(parts[1])
                    except:
                        send_message_to(ADMIN_ID, "Невірний user_id (має бути число).")
                        continue
                    body = parts[2]
                    try:
                        res = send_message_to(target, body)
                        send_message_to(ADMIN_ID, f"✅ Відправлено користувачу {target}.")
                        print("Sent /msg to", target, res)
                    except Exception as e:
                        send_message_to(ADMIN_ID, f"❌ Помилка відправки: {e}")
                        print("Send error:", e)
                    continue

                if text.startswith("/msgidx "):
                    # ... (скопіюй існуючу реалізацію /msgidx)
                    parts = text.split(maxsplit=2)
                    if len(parts) < 3:
                        send_message_to(ADMIN_ID, "Використання: /msgidx <index> <текст>")
                        continue
                    try:
                        idx = int(parts[1]) - 1
                    except:
                        send_message_to(ADMIN_ID, "Невірний індекс.")
                        continue
                    if idx < 0 or idx >= len(recent):
                        send_message_to(ADMIN_ID, "Індекс поза діапазоном. /recent щоб побачити список.")
                        continue
                    target = recent[idx]["user_id"]
                    body = parts[2]
                    try:
                        res = send_message_to(target, body)
                        send_message_to(ADMIN_ID, f"✅ Відправлено користувачу {target}.")
                        print("Sent /msgidx to", target, res)
                    except Exception as e:
                        send_message_to(ADMIN_ID, f"❌ Помилка відправки: {e}")
                        print("Send error:", e)
                    continue

                if text == "/recent":
                    if not recent:
                        send_message_to(ADMIN_ID, "Recent порожній.")
                    else:
                        lines = []
                        for i, r in enumerate(recent[:50], start=1):
                            lines.append(f"{i}. id={r['user_id']} name='{r.get('name','')}' @{r.get('username','') or '-'}")
                        send_message_to(ADMIN_ID, "Останні користувачі:\n" + "\n".join(lines))
                    continue

                # інші адмін-повідомлення — ігнор або лог
                continue

            # Non-admin user message in private chat
            if chat.get("type") == "private":
                # forward to admin
                try:
                    fwd = forward_message_to_admin(chat_id, msg.get("message_id"))
                    if not fwd.get("ok"):
                        print("forwardMessage failed:", fwd)
                        continue
                    fwd_msg = fwd["result"]
                    admin_forward_id = fwd_msg["message_id"]
                    mapping[str(admin_forward_id)] = {
                        "user_id": int(user_id),
                        "orig_msg_id": int(msg.get("message_id")),
                        "username": from_user.get("username",""),
                        "name": (from_user.get("first_name","") + " " + from_user.get("last_name","")).strip()
                    }
                    save_json(MAPPING_FILE, mapping)
                    add_or_update_recent(from_user)
                    # notify admin with helper text
                    send_message_to(ADMIN_ID,
                                    f"(FORWARDED id={admin_forward_id}) From user_id={user_id} {from_user.get('first_name','')} @{from_user.get('username','-')}\n"
                                    f"Використай /msg <user_id> <текст> або /msgidx <номер> <текст> (дивись /recent).")
                    print("Forwarded and mapping saved:", admin_forward_id, "->", user_id)
                except Exception as e:
                    print("Forward error:", e)

                # auto reply on photo
                if msg.get("photo"):
                    try:
                        send_message_to(user_id, DEFAULT_IMAGE_REPLY)
                        print("Auto-reply sent to", user_id)
                    except Exception as e:
                        print("Auto-reply error:", e)

        # short sleep to avoid tight loop
        time.sleep(0.1)

if __name__ == "__main__":
    main()
