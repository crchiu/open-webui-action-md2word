"""
title: Markdown 轉 Word（md2word）
author: @md2word
version: 0.3.0
description: 從目前對話中抓取最新的 Markdown 內容，傳給 md2word 微服務轉成 Word，並回傳下載連結。
requirements: requests
"""

from typing import Optional, List, Any, Dict
from pydantic import BaseModel, Field
import requests
import json
import re


class Action:
    class Valves(BaseModel):
        md2word_url: str = Field(
            default="http://192.168.50.42:8899/convert-md",
            description="md2word FastAPI 的 /convert-md 端點 URL（吃 JSON: {markdown, file_name}）",
        )
        default_file_name: str = Field(
            default="output",
            description="找不到適合的檔名時使用的預設檔名（不含副檔名）",
        )

    class UserValves(BaseModel):
        pass

    def __init__(self):
        self.valves = self.Valves()
        self.user_valves = self.UserValves()

    # 如果你有多個按鈕，可以在這裡定義；這裡先簡化一個
    actions = [
        {
            "id": "md2word",
            "name": "將Markdown轉成Word檔案",
            "icon_url": "https://cdn.jsdelivr.net/npm/heroicons@2.1.1/24/outline/document-text.svg",
        }
    ]

    # ------------ 工具函式：從 message 結構中抽 content ------------
    def _extract_content_from_message(self, msg: Dict[str, Any]) -> Optional[str]:
        if not isinstance(msg, dict):
            return None

        content = msg.get("content")
        # 最常見情況：content 是字串
        if isinstance(content, str):
            return content if content.strip() else None

        # 有些版本 content 可能是 list of {type, text}
        if isinstance(content, list):
            parts: List[str] = []
            for seg in content:
                if isinstance(seg, dict):
                    if seg.get("type") == "text" and "text" in seg:
                        parts.append(seg["text"])
            joined = "\n".join(parts).strip()
            return joined or None

        return None

    def _guess_markdown_from_body_and_request(
        self, body: Dict[str, Any], request: Optional[Dict[str, Any]] = None
    ) -> Optional[str]:
        text: Optional[str] = None

        # 1) 直接從 body["content"]
        if isinstance(body, dict):
            text = self._extract_content_from_message(body)
            if text:
                return text

            # 2) 有些情況會包在 body["message"]
            if "message" in body and isinstance(body["message"], dict):
                text = self._extract_content_from_message(body["message"])
                if text:
                    return text

            # 3) 有些情況會是 body["messages"]（陣列）
            msgs = body.get("messages")
            if isinstance(msgs, list) and msgs:
                # 先找最後一個 role=assistant 的
                assistant_msgs = [
                    m
                    for m in msgs
                    if isinstance(m, dict) and m.get("role") == "assistant"
                ]
                target = assistant_msgs[-1] if assistant_msgs else msgs[-1]
                text = self._extract_content_from_message(target)
                if text:
                    return text

        # 4) 從 __request__ 裡找（通常是整個 chat-completion payload）
        if isinstance(request, dict):
            msgs = request.get("messages")
            if isinstance(msgs, list) and msgs:
                # 同樣先找最後一個 assistant
                assistant_msgs = [
                    m
                    for m in msgs
                    if isinstance(m, dict) and m.get("role") == "assistant"
                ]
                target = assistant_msgs[-1] if assistant_msgs else msgs[-1]
                text = self._extract_content_from_message(target)
                if text:
                    return text

        return None

    async def action(
        self,
        body: dict,
        __user__=None,
        __event_emitter__=None,
        __event_call__=None,
        __model__=None,
        __request__=None,
        __id__=None,
    ):
        # 僅處理我們定義的這顆按鈕
        if __id__ != "md2word":
            return {"content": "Unknown action id."}

        # --- ① 從 body + __request__ 裡面盡可能找出 Markdown 文字 ---
        message_content = self._guess_markdown_from_body_and_request(body, __request__)
        pattern = r"<<<MD_BEGIN>>>(.*?)<<<MD_END>>>"
        m = re.search(pattern, message_content, re.DOTALL)
        if not m:
            msg = (
                "⚠️ 無法取得可轉換的內容（content 為空或位置不明）。\n\n"
                f"Debug: {debug_info}"
            )
            print(mag)
            return None

        markdown_text = m.group(1).strip()

        print(f"markdown_text = {message_content}")

        if not markdown_text or not markdown_text.strip():
            # 除了提示錯誤，也順便把 body / request 的 keys 回傳，方便你 debug
            debug_info = f"body keys: {list(body.keys())}"
            if isinstance(__request__, dict):
                debug_info += f", request keys: {list(__request__.keys())}"

            msg = (
                "⚠️ 無法取得可轉換的內容（content 為空或位置不明）。\n\n"
                f"Debug: {debug_info}"
            )

            if __event_emitter__:
                await __event_emitter__(
                    {
                        "type": "notification",
                        "data": {"type": "warning", "content": msg},
                    }
                )
            return {"content": msg}

        # --- ② 告知前端進行中 ---
        if __event_emitter__:
            await __event_emitter__(
                {
                    "type": "status",
                    "data": {
                        "description": "正在將 Markdown 內容轉成 Word 檔...",
                        "done": False,
                        "hidden": False,
                    },
                }
            )

        # --- ③ 推測檔名（從第一行 # 標題取） ---
        # file_name = self.valves.default_file_name
        # first_line = markdown_text.strip().splitlines()[0]
        # if first_line.startswith("#"):
        #    name = first_line.lstrip("#").strip()
        #    if name:
        #        file_name = name

        # --- ③ 推測檔名（從模型名稱取得） ---
        model_name = None
        if isinstance(__model__, dict):
            model_name = __model__.get("name") or "unknown_model"
        # 清理不合法字元
        model_name = "".join(c for c in model_name if c.isalnum() or c in "-_")[:20]

        # 避免奇怪字元
        user_tag = "user"
        if isinstance(__user__, dict):
            # 優先順序：id > username > name > email
            user_tag = (
                __user__.get("id")
                or __user__.get("username")
                or __user__.get("name")
                or __user__.get("email")
                or "user"
            )

        # 簡化一下，避免太長：只取前 8 碼
        user_tag = str(user_tag).replace(" ", "_")[:8]

        # 原本的檔名再加上使用者 tag
        # 例如：台灣國際智慧移動展_u98f3a12b
        combined_name = f"{model_name}_{user_tag}"

        chat_id = body.get("chat_id")
        if chat_id:
            chat_tag = str(chat_id)[:6]
            combined_name = f"{model_name}_{user_tag}_{chat_tag}"

        safe_name = "".join(c for c in combined_name if c not in r'\/:*?"<>|')
        if not safe_name:
            safe_name = "output"

        # --- ④ 呼叫 md2word 微服務 ---
        try:
            resp = requests.post(
                self.valves.md2word_url,
                json={"markdown": markdown_text, "file_name": safe_name},
                timeout=300,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            msg = f"❌ 轉檔失敗：無法呼叫 md2word 服務：{e}"
            if __event_emitter__:
                await __event_emitter__(
                    {
                        "type": "notification",
                        "data": {"type": "error", "content": msg},
                    }
                )
            return {"content": msg}

        # --- ⑤ 解析微服務回應 ---
        # 這個版本假設 md2word 回傳格式是：
        # { "success": true, "file_name": "...", "file_url": "...", "message": "..." }
        success = data.get("success", False)
        file_url = data.get("file_url")
        result_file_name = data.get("file_name", f"{safe_name}.docx")
        message = data.get("message", "")

        if not success or not file_url:
            msg = f"❌ 轉檔失敗：{message or '未知錯誤。'}"
            if __event_emitter__:
                await __event_emitter__(
                    {
                        "type": "notification",
                        "data": {"type": "error", "content": msg},
                    }
                )
            return {"content": msg}

        final_text = (
            f"✅ **md2word 轉檔完成**\n\n"
            f"- 檔名：`{result_file_name}`\n"
            f"- 下載連結：{file_url}\n\n"
            f"（此為 Google Cloud Storage Signed URL，請在有效期限內下載）"
        )

        # --- ⑥ 用事件插入一則新訊息到聊天室 ---
        if __event_emitter__:
            await __event_emitter__(
                {
                    "type": "status",
                    "data": {
                        "description": "md2word 轉檔完成，已產生下載連結。",
                        "done": True,
                        "hidden": False,
                    },
                }
            )
            await __event_emitter__(
                {
                    "type": "chat:message",
                    "data": {
                        "content": final_text,
                    },
                }
            )

        # 也回傳一次（某些 UI 路徑可能會用到）
        return {"content": final_text}
