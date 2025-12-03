📘 md2word：Action + Microservice 版本（Open WebUI 專用）

本模組提供「在 Open WebUI 中一鍵將 Markdown 文稿轉換為 Word（.docx）」的功能。
使用者可在任意文案生成模型（會議紀錄、新聞稿、報告段落、致詞稿…）生成 Markdown 文稿後，
直接按下 Action 按鈕，將文稿送往後端 md2word 微服務，由 Pandoc 轉檔並上傳 Google Cloud Storage，最後回傳可下載的 Word 連結。

1. 系統架構（Action + Microservice 版本）
Open WebUI  
│
├── ① 使用者使用任意文案生成模型生成 Markdown 文稿
│
├── ② 使用者按下 Action「轉成 Word」
│
├── ③ Action 將真正的文案內容（MD_BEGIN ~ MD_END）送至微服務
│
├── ④ md2word Microservice
│       ├── 解析 JSON {markdown, file_name}
│       ├── Pandoc + reference.docx → output.docx
│       ├── 上傳至 Google Cloud Storage
│       └── 產生 1 hr Signed URL
│
└── ⑤ Action 接收 Word 下載 URL → 在聊天室插入訊息

⚙️ 2. 功能流程摘要
✔ 支援所有生成模型
Action 與模型無綁定，可在任何模型下方顯示轉檔按鈕。

✔ md2word 微服務
接收 Markdown 文字
Pandoc 轉成 Word
套用 reference.docx（政府公文 / 報告格式）
上傳 Google Cloud Storage
回傳 Word 檔下載連結（Signed URL，有效 1 小時）

✔ 自動檔名註記
Action 可根據模型產出的 Markdown 標題與使用者識別碼
自動產生如：{{模型名稱}}_u12345_1111.docx

🚀 3. 安裝部署
Docker Compose（md2word 微服務）
建立：docker compose build
啟動：docker compose up -d

🧰 4. Open WebUI — Action 設定
進入：管理員控制台 → 函式 → 新增函式
完整 Action 程式碼於/actions/action.py

🌐 5. md2word 微服務（FastAPI）
API 端點：POST /convert-md

🧾 6. 生成模型 Prompt 的 Markdown 輸出規範

為了讓 Action 能精準擷取文案內容
（避免取到對話紀錄 / 系統訊息 / 前言 / 道歉句），
所有文案生成模型都必須加入以下規範：

📌 強制 Markdown 定界規則
模型必須將 Markdown 文案包在：
<<<MD_BEGIN>>>
（Markdown 文案）
<<<MD_END>>>
範例（模型輸出應長這樣）：
<<<MD_BEGIN>>>
# 台灣國際智慧移動展新聞稿

## 活動亮點
- 五大主題展示
- 產業聯盟攜手亮相

## 發布單位
交通部 × STTC
<<<MD_END>>>

原則：
標記必須獨立成行
標記外不得出現任何模型前後文
只有標記中間是要送給 md2word 的文稿
不允許冒出額外回應（例如：「好的，我將為您撰寫…」）

📩 7. Action 擷取文案的邏輯（重點）
Action 會擷取：<<<MD_BEGIN>>>    ...<<<MD_END>>>的內容作為 Markdown 文稿
