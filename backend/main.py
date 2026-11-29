import os
import uuid
import shutil
from pathlib import Path
from typing import Optional, List
from datetime import datetime

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Query, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from PIL import Image, ImageOps, ImageDraw

from database import (
    init_db,
    list_projects,
    create_project,
    update_project,
    delete_project,
    set_project_archive,
    list_photos,
    get_photo,
    insert_photo,
    update_photo,
    soft_delete_photo,
    restore_photo,
    delete_photo_record,
    empty_trash_records,
    get_trash_count
)

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
PHOTOS_DIR = DATA_DIR / "photos"
ORIGINALS_DIR = PHOTOS_DIR / "originals"
THUMBS_DIR = PHOTOS_DIR / "thumbs"
FRONTEND_DIR = Path(os.environ.get("FRONTEND_DIR", "/app/frontend"))

# Ensure directories exist
for d in (ORIGINALS_DIR, THUMBS_DIR):
    d.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Pro Gallery", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
def on_startup():
    init_db()

# --- Pydantic Schemas ---

class ProjectCreate(BaseModel):
    code: str
    name: Optional[str] = None
    description: Optional[str] = ""

class ProjectUpdate(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None

class ProjectArchive(BaseModel):
    is_archived: bool

class PhotoUpdate(BaseModel):
    project_id: Optional[int] = None
    note: Optional[str] = None

# --- API Endpoints: Projects ---

@app.get("/api/projects")
def api_list_projects(archived: Optional[bool] = Query(None)):
    return list_projects(archived=archived)

@app.patch("/api/projects/{project_id}")
def api_update_project(project_id: int, payload: ProjectUpdate):
    try:
        project = update_project(
            project_id,
            code=payload.code,
            name=payload.name,
            description=payload.description
        )
        if not project:
            raise HTTPException(status_code=404, detail="Projet introuvable.")
        return project
    except HTTPException:
        raise
    except Exception as e:
        if "UNIQUE" in str(e):
            raise HTTPException(status_code=409, detail=f"Le code projet '{payload.code}' existe déjà.")
        raise HTTPException(status_code=500, detail=str(e))

@app.patch("/api/projects/{project_id}/archive")
def api_archive_project(project_id: int, payload: ProjectArchive):
    project = set_project_archive(project_id, payload.is_archived)
    if not project:
        raise HTTPException(status_code=404, detail="Projet introuvable.")
    return project

@app.post("/api/projects", status_code=status.HTTP_201_CREATED)
def api_create_project(payload: ProjectCreate):
    if not payload.code or not payload.code.strip():
        raise HTTPException(status_code=400, detail="Le code du projet est requis.")
    try:
        project = create_project(payload.code, payload.name, payload.description or "")
        return project
    except Exception as e:
        if "UNIQUE" in str(e):
            raise HTTPException(status_code=409, detail=f"Le projet '{payload.code}' existe déjà.")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/projects/{project_id}")
def api_delete_project(project_id: int):
    success = delete_project(project_id)
    if not success:
        raise HTTPException(status_code=404, detail="Projet introuvable.")
    return {"message": "Projet supprimé avec succès."}

# --- API Endpoints: Photos ---

@app.get("/api/photos")
def api_list_photos(
    project_id: Optional[int] = Query(None),
    archived: Optional[bool] = Query(None),
    trashed: bool = Query(False)
):
    return list_photos(project_id=project_id, archived_projects=archived, trashed=trashed)

@app.get("/api/trash/count")
def api_trash_count():
    return {"count": get_trash_count(), "retention_days": 30}

@app.get("/api/photos/{photo_id}")
def api_get_photo(photo_id: int):
    photo = get_photo(photo_id)
    if not photo:
        raise HTTPException(status_code=404, detail="Photo introuvable.")
    return photo

def extract_photo_datetime(img: Image.Image, client_last_modified: Optional[str] = None) -> str:
    # 1. Try to extract original shooting date from EXIF tags
    try:
        exif = img._getexif()
        if exif:
            # 36867 = DateTimeOriginal, 36868 = DateTimeDigitized, 306 = DateTime
            for tag_id in (36867, 36868, 306):
                val = exif.get(tag_id)
                if val and isinstance(val, str):
                    try:
                        # Format standard EXIF: 'YYYY:MM:DD HH:MM:SS'
                        dt = datetime.strptime(val.strip()[:19], "%Y:%m:%d %H:%M:%S")
                        return dt.strftime("%Y-%m-%d %H:%M:%S")
                    except Exception:
                        pass
    except Exception:
        pass

    # 2. Try client-provided lastModified timestamp (file.lastModified in ms or ISO string)
    if client_last_modified:
        try:
            ms = float(client_last_modified)
            dt = datetime.fromtimestamp(ms / 1000.0)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            try:
                dt = datetime.fromisoformat(client_last_modified.replace("Z", "+00:00"))
                return dt.strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                pass

    # 3. Fallback to server UTC now
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

def generate_video_placeholder_thumb(thumb_path: Path):
    img = Image.new("RGB", (480, 480), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    # Draw circle and play triangle
    cx, cy, r = 240, 240, 68
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(30, 41, 59), outline=(56, 189, 248), width=4)
    draw.polygon([(cx - 20, cy - 32), (cx - 20, cy + 32), (cx + 34, cy)], fill=(56, 189, 248))
    img.save(thumb_path, "WEBP", quality=85)

async def save_and_process_photo(
    file: UploadFile,
    project_id: Optional[int],
    note: Optional[str] = "",
    last_modified: Optional[str] = None,
    thumbnail: Optional[UploadFile] = None
) -> dict:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Fichier manquant.")

    content_type = (file.content_type or "").lower()
    file_ext = Path(file.filename).suffix.lower()
    is_video = content_type.startswith("video/") or file_ext in [".mp4", ".webm", ".mov", ".mkv", ".avi", ".m4v"]

    if not file_ext:
        file_ext = ".mp4" if is_video else ".jpg"
    
    unique_id = uuid.uuid4().hex
    safe_name = f"{unique_id}{file_ext}"
    thumb_name = f"{unique_id}_thumb.webp"

    original_path = ORIGINALS_DIR / safe_name
    thumb_path = THUMBS_DIR / thumb_name

    # Save original to disk
    try:
        with open(original_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur d'écriture disque: {e}")

    file_size = original_path.stat().st_size
    width, height = 0, 0
    photo_date = None

    if is_video:
        # Handle video date from client_last_modified
        if last_modified:
            try:
                ms = float(last_modified)
                photo_date = datetime.fromtimestamp(ms / 1000.0).strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                pass

        # Save client-provided video thumbnail if given, else generate placeholder
        if thumbnail and thumbnail.filename:
            try:
                with Image.open(thumbnail.file) as t_img:
                    t_img.load()
                    t_img.thumbnail((480, 480), Image.Resampling.LANCZOS)
                    t_img.convert("RGB").save(thumb_path, "WEBP", quality=82)
            except Exception:
                generate_video_placeholder_thumb(thumb_path)
        else:
            generate_video_placeholder_thumb(thumb_path)
    else:
        # Process image (EXIF orientation auto-rotation + generate thumbnail + date extraction)
        try:
            with Image.open(original_path) as img:
                img.load()
                photo_date = extract_photo_datetime(img, client_last_modified=last_modified)

                transposed_img = ImageOps.exif_transpose(img)
                if transposed_img is None:
                    transposed_img = img

                width, height = transposed_img.size

                if file_ext in [".jpg", ".jpeg"]:
                    transposed_img.convert("RGB").save(original_path, "JPEG", quality=95)
                elif file_ext == ".png":
                    transposed_img.save(original_path, "PNG")

                thumb = transposed_img.copy()
                thumb.thumbnail((480, 480), Image.Resampling.LANCZOS)
                thumb.convert("RGB").save(thumb_path, "WEBP", quality=82)

        except Exception:
            try:
                shutil.copyfile(original_path, thumb_path)
            except Exception:
                pass

    if not photo_date:
        photo_date = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    resolved_mime = file.content_type
    if not resolved_mime:
        resolved_mime = "video/mp4" if is_video else "image/jpeg"

    return insert_photo(
        project_id=project_id,
        filename=safe_name,
        original_name=file.filename,
        file_path=str(original_path),
        thumb_path=str(thumb_path),
        file_size=file_size,
        width=width,
        height=height,
        mime_type=resolved_mime,
        note=note or "",
        created_at=photo_date
    )

@app.post("/api/photos/upload", status_code=status.HTTP_201_CREATED)
async def api_upload_photo(
    file: UploadFile = File(...),
    project_id: Optional[int] = Form(None),
    note: Optional[str] = Form(""),
    last_modified: Optional[str] = Form(None),
    thumbnail: Optional[UploadFile] = File(None)
):
    return await save_and_process_photo(
        file, project_id, note, last_modified=last_modified, thumbnail=thumbnail
    )

@app.post("/api/photos/upload-batch", status_code=status.HTTP_201_CREATED)
async def api_upload_photos_batch(
    files: List[UploadFile] = File(...),
    project_id: Optional[int] = Form(None),
    note: Optional[str] = Form(""),
    last_modified: Optional[str] = Form(None)
):
    if not files:
        raise HTTPException(status_code=400, detail="Aucun fichier fourni.")
    results = []
    for f in files:
        if f.filename:
            rec = await save_and_process_photo(f, project_id, note, last_modified=last_modified)
            results.append(rec)
    return results

@app.patch("/api/photos/{photo_id}")
def api_update_photo(photo_id: int, payload: PhotoUpdate):
    updated = update_photo(photo_id, project_id=payload.project_id, note=payload.note)
    if not updated:
        raise HTTPException(status_code=404, detail="Photo introuvable.")
    return updated

@app.get("/api/photos/{photo_id}/download")
def api_download_photo(photo_id: int):
    photo = get_photo(photo_id)
    if not photo or not os.path.exists(photo["file_path"]):
        raise HTTPException(status_code=404, detail="Fichier introuvable.")
    
    clean_filename = photo["original_name"]
    # Add project prefix if available
    if photo.get("project_code"):
        clean_filename = f"{photo['project_code']}_{clean_filename}"

    return FileResponse(
        path=photo["file_path"],
        filename=clean_filename,
        media_type=photo.get("mime_type") or "application/octet-stream",
        content_disposition_type="attachment"
    )

@app.get("/api/photos/{photo_id}/file")
def api_view_photo(photo_id: int):
    photo = get_photo(photo_id)
    if not photo or not os.path.exists(photo["file_path"]):
        raise HTTPException(status_code=404, detail="Photo introuvable.")
    return FileResponse(
        path=photo["file_path"],
        media_type=photo.get("mime_type") or "image/jpeg",
        content_disposition_type="inline"
    )

@app.get("/api/photos/{photo_id}/thumb")
def api_view_thumb(photo_id: int):
    photo = get_photo(photo_id)
    if not photo or not os.path.exists(photo["thumb_path"]):
        raise HTTPException(status_code=404, detail="Miniature introuvable.")
    return FileResponse(
        path=photo["thumb_path"],
        media_type="image/webp",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
        content_disposition_type="inline"
    )

@app.delete("/api/photos/{photo_id}")
def api_delete_photo(photo_id: int, permanent: bool = Query(False)):
    existing = get_photo(photo_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Photo introuvable.")

    # If not permanent and not already in trash -> soft delete (30-day trash)
    if not permanent and not existing.get("deleted_at"):
        trashed = soft_delete_photo(photo_id)
        return {"message": "Placée dans la corbeille (30 jours).", "trashed": True, "photo": trashed}

    # Permanent delete from DB and disk
    photo = delete_photo_record(photo_id)
    if photo:
        for p in (photo.get("file_path"), photo.get("thumb_path")):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass

    return {"message": "Photo supprimée définitivement.", "trashed": False}

@app.post("/api/photos/{photo_id}/restore")
def api_restore_photo(photo_id: int):
    restored = restore_photo(photo_id)
    if not restored:
        raise HTTPException(status_code=404, detail="Photo introuvable.")
    return {"message": "Photo restaurée avec succès.", "photo": restored}

@app.delete("/api/trash/empty")
def api_empty_trash():
    deleted_items = empty_trash_records()
    for photo in deleted_items:
        for p in (photo.get("file_path"), photo.get("thumb_path")):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass
    return {"message": f"{len(deleted_items)} élément(s) supprimé(s) définitivement.", "count": len(deleted_items)}

@app.get("/api/health")
def api_health():
    return {"status": "ok", "app": "pro-gallery"}

# Mount frontend static files
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    NO_CACHE_HEADERS = {"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache", "Expires": "0"}

    @app.get("/")
    def serve_index():
        return FileResponse(str(FRONTEND_DIR / "index.html"), headers=NO_CACHE_HEADERS)

    @app.get("/manifest.json")
    def serve_manifest():
        return FileResponse(str(FRONTEND_DIR / "manifest.json"), headers=NO_CACHE_HEADERS)

    @app.get("/sw.js")
    def serve_sw():
        return FileResponse(str(FRONTEND_DIR / "sw.js"), media_type="application/javascript", headers=NO_CACHE_HEADERS)
