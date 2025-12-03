import os
import tempfile
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel
from google.cloud import storage


app = FastAPI(title="md2word text service")

# ========= 請在這裡設定 Service Account JSON 與 GCS Bucket =========

# 1. Service Account JSON 憑證檔路徑
#    請改成你實際的 JSON 檔路徑，例如：
#    SERVICE_ACCOUNT_JSON = ""
SERVICE_ACCOUNT_JSON = "/secrets/service-account.json"

# 2. GCS Bucket 名稱
#    請改成你在 GCP 建好的 bucket 名稱，例如：
#    GCS_BUCKET = "public-its-files"
GCS_BUCKET = "public-its-files"


# ========= 專案路徑與 reference.docx 設定 =========

# 專案根目錄：假設結構為 ~/github/md2word/
#   md2word/
#     ├── app/
#     │    └── app.py
#     └── pandoc_code/
#          └── reference.docx
BASE_DIR = Path(__file__).resolve().parent.parent
PANDOC_REFERENCE_DOC = BASE_DIR / "pandoc_code" / "reference.docx"


class Md2WordRequest(BaseModel):
    markdown: str
    file_name: str | None = None  # 不含副檔名，預設會加 .docx


class Md2WordResponse(BaseModel):
    success: bool
    file_url: str | None = None
    message: str | None = None
    file_name: str | None = None


def run_pandoc(input_md: str, output_docx: str):
    """
    使用 pandoc 將 markdown 轉 docx
    """
    cmd = [
        "pandoc",
        input_md,
        "-o",
        output_docx,
        "--reference-doc",
        PANDOC_REFERENCE_DOC,
        "--standalone",
    ]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"pandoc 轉檔失敗：{result.stderr.strip()}"
        )

# ========= GCS 上傳 + Signed URL =========

def get_gcs_client() -> storage.Client:
    """
    使用 Service Account JSON 建立 GCS Client。
    不依賴 GOOGLE_APPLICATION_CREDENTIALS 環境變數。
    """
    if not os.path.exists(SERVICE_ACCOUNT_JSON):
        raise RuntimeError(f"找不到 Service Account JSON 檔案：{SERVICE_ACCOUNT_JSON}")

    return storage.Client.from_service_account_json(SERVICE_ACCOUNT_JSON)

def upload_to_gcs(local_path: str, dest_path: str) -> str:
    """
    上傳檔案到 GCS，並回傳一個限時下載的 Signed URL（v4，預設 1 小時有效）。
    不更動 IAM / ACL，適用於啟用 Uniform bucket-level access 的 bucket。
    """
    if not GCS_BUCKET:
        raise RuntimeError("未設定 GCS_BUCKET，請在 app.py 內指定 GCS Bucket 名稱")

    client = get_gcs_client()
    bucket = client.bucket(GCS_BUCKET)
    blob = bucket.blob(dest_path)

    # 上傳檔案
    blob.upload_from_filename(local_path)

    # 產生限時下載的簽名網址
    signed_url = blob.generate_signed_url(
        version="v4",
        expiration=timedelta(hours=1),
        method="GET",
    )

    return signed_url


@app.post("/convert-md", response_model=Md2WordResponse)
async def convert_md(req: Md2WordRequest):
    """
    接收 Markdown 文字，轉成 Word，上傳到 GCS，回傳下載 URL
    """
    if not req.markdown or not req.markdown.strip():
        return Md2WordResponse(
            success=False,
            message="Markdown 內容為空，無法轉換。",
        )
    
    
    # 檔名處理
    base_name = (req.file_name or "output").strip()
    print(f'base_name: {base_name}')
    
    print(f'message: {req.markdown}')

    # 避免奇怪字元
    safe_name = "".join(c for c in base_name if c not in r'\/:*?"<>|')
    if not safe_name:
        safe_name = "output"
    final_file_name = f"{safe_name}.docx"

    # 你可以選擇加上日期目錄，避免衝突
    today_str = datetime.utcnow().strftime("%Y%m%d")
    gcs_object_name = f"md2word/{today_str}/{final_file_name}"

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            md_path = os.path.join(tmpdir, "input.md")
            docx_path = os.path.join(tmpdir, "output.docx")

            # 寫入 markdown 檔
            with open(md_path, "w", encoding="utf-8") as f:
                f.write(req.markdown)

            # 1. pandoc 轉檔
            run_pandoc(md_path, docx_path)

            # 2. 上傳 GCS + 取得簽名網址
            file_url = upload_to_gcs(docx_path, gcs_object_name)

        return Md2WordResponse(
            success=True,
            file_url=file_url,
            message="轉檔成功。",
            file_name=final_file_name,
        )
    except Exception as e:
        return Md2WordResponse(
            success=False,
            file_url=None,
            message=f"處理失敗：{e}",
            file_name=None,
        )