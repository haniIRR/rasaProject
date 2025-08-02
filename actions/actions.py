from typing import Any, Dict, List, Text
from rasa_sdk import Action, Tracker, FormValidationAction
from rasa_sdk.executor import CollectingDispatcher
from rasa_sdk.events import SlotSet, FollowupAction
from bs4 import BeautifulSoup
import sqlite3
import requests
import re
import json
from datetime import datetime
import os

# ✅ لاگ‌برداری از مکالمات در فایل JSONL
def log_conversation(user_msg, bot_msg, tracker: Tracker, tag="general"):
    os.makedirs("logs", exist_ok=True)
    log_entry = {
        "timestamp": datetime.now().isoformat(),
        "sender_id": tracker.sender_id,
        "user_message": user_msg,
        "bot_response": bot_msg,
        "intent": tracker.latest_message.get("intent", {}).get("name", ""),
        "entities": tracker.latest_message.get("entities", []),
        "tag": tag
    }
    with open("logs/conversations.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")


# ✅ شمارنده پیام‌های کاربر
class ActionCountUserMessages(Action):
    def name(self) -> str:
        return "action_count_user_messages"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[str, Any]) -> List[Dict[str, Any]]:
        count = tracker.get_slot("user_message_count") or 0
        count += 1
        events = [SlotSet("user_message_count", count)]

        if count >= 5 and not tracker.active_loop.get("name"):
            dispatcher.utter_message(text="📝 لطفاً در نظرسنجی شرکت کنید.")
            events.append(FollowupAction("feedback_form"))

        return events


# ✅ بررسی اینکه وقت نظرسنجی شده یا نه
class ActionCheckForFeedback(Action):
    def name(self) -> str:
        return "action_check_for_feedback"

    def run(self, dispatcher, tracker, domain):
        count = tracker.get_slot("user_message_count") or 0
        if count >= 5 and not tracker.active_loop.get("name"):
            dispatcher.utter_message(text="💬 برای بهبود ربات، لطفاً در نظرسنجی شرکت کنید:")
            return [FollowupAction("feedback_form")]
        return []


# ✅ ثبت بازخورد کاربر
class ActionHandleFeedback(Action):
    def name(self) -> str:
        return "action_handle_feedback"

    def run(self, dispatcher, tracker, domain):
        rating = tracker.get_slot("feedback_rating")
        dispatcher.utter_message(response="utter_thanks_for_feedback")

        try:
            conn = sqlite3.connect("feedback.db")
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    rating TEXT
                )
            """)
            cursor.execute("INSERT INTO feedback (rating) VALUES (?)", (rating,))
            conn.commit()
            conn.close()
        except Exception as e:
            dispatcher.utter_message(text=f"❗ خطا در ذخیره بازخورد: {str(e)}")

        return [SlotSet("user_message_count", 0), SlotSet("feedback_rating", None)]


class ActionSmartSearch(Action):
    def name(self) -> Text:
        return "action_smart_web_search"

    def run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:
        user_query = tracker.latest_message.get("text", "")
        search_query = f"{user_query} site:shariaty.ac.ir OR site:tvu.ac.ir"

        # کلیدها به صورت ثابت (اینجا جایگزین با کلیدهای خودت کن)
        serper_api_key = ""
        cse_api_key = "AIzaSyC-"
        cse_cx = ""

        # --- تلاش اول: Serper.dev ---
        serper_headers = {
            "X-API-KEY": serper_api_key,
            "Content-Type": "application/json"
        }
        serper_payload = {
            "q": search_query,
            "gl": "ir",
            "hl": "fa"
        }

        try:
            ai_response = requests.post("https://google.serper.dev/search", headers=serper_headers, json=serper_payload)
            if ai_response.status_code == 200:
                ai_data = ai_response.json()
                ai_results = ai_data.get("organic", [])
                if ai_results:
                    top = ai_results[0]
                    title = top.get("title", "")
                    snippet = top.get("snippet", "")
                    link = top.get("link", "")

                    if snippet and len(snippet.strip()) > 30 and not any(bad_word in title for bad_word in ["اطلاعیه", "تعطیلی"]):
                        dispatcher.utter_message(f"🔍 {title}\n{snippet}\n🌐 {link}")
                        log_conversation(user_query, snippet, tracker, tag="ai")
                        return []
                    else:
                        return self.extract_from_link(link, dispatcher, tracker, user_query)

        except Exception as e:
            print(f"⚠️ خطا در جستجوی Serper: {e}")

        # --- تلاش دوم: Google CSE ---
        try:
            url = f"https://www.googleapis.com/customsearch/v1?q={search_query}&cx={cse_cx}&key={cse_api_key}"
            response = requests.get(url)
            results = response.json().get("items", [])

            if results:
                link = results[0].get("link", "")
                return self.extract_from_link(link, dispatcher, tracker, user_query)
            else:
                dispatcher.utter_message("❗ هیچ نتیجه‌ای در سایت دانشگاه پیدا نشد.")
        except Exception as e:
            print(f"⚠️ خطا در جستجوی CSE: {e}")
            dispatcher.utter_message("❗ خطای غیرمنتظره در جستجو.")

        return []

    def extract_from_link(self, link: str, dispatcher: CollectingDispatcher, tracker: Tracker, user_msg: str) -> List[Dict[Text, Any]]:
        try:
            response = requests.get(link, timeout=10)
            soup = BeautifulSoup(response.content, "html.parser")
            text = soup.get_text(separator="\n")

            # جستجوی پاسخ‌های کلیدی (مثلا کارآموزی + واحد)
            for line in text.split("\n"):
                if "کارآموزی" in line and "واحد" in line and len(line.strip()) > 30:
                    dispatcher.utter_message(f"📘 {line.strip()}\n🌐 {link}")
                    log_conversation(user_msg, line.strip(), tracker, tag="keyword_match")
                    return []

            # پیدا کردن ایمیل‌ها (حداکثر 3 ایمیل)
            emails = re.findall(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", text)
            if emails:
                email_text = "\n".join(emails[:3])
                dispatcher.utter_message(f"📧 ایمیل‌های پیدا شده:\n{email_text}\n🌐 {link}")
                log_conversation(user_msg, email_text, tracker, tag="email_found")
                return []

            # استخراج پاراگراف معنی‌دار (بیشتر از 60 کاراکتر)
            for p in soup.find_all("p"):
                clean_text = p.get_text(strip=True)
                if len(clean_text) > 60:
                    dispatcher.utter_message(f"📄 {clean_text}\n🌐 {link}")
                    log_conversation(user_msg, clean_text, tracker, tag="paragraph")
                    return []

        except Exception as e:
            print(f"⚠️ خطا در پردازش لینک: {e}")

        dispatcher.utter_message(f"🔗 متن خلاصه پیدا نشد، اما این لینک ممکن است کمک‌کننده باشد:\n🌐 {link}")
        log_conversation(user_msg, "link_only", tracker, tag="fallback")
        return []