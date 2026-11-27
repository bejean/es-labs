"""FastAPI shell for the *enrichment* family.

Provides auth, CRUD on items, file upload/download. NER and Keyword endpoints
are mounted from per-subtheme routers.
"""
import io
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import uvicorn
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, StreamingResponse

from auth import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    create_access_token,
    fake_users_db,
    get_current_user,
    pwd_context,
)
from models import (
    BaseResponse,
    ErrorResponse,
    FileInfo,
    FileUploadResponse,
    HealthResponse,
    Item,
    ItemCreate,
    ItemListResponse,
    ItemResponse,
    ItemUpdate,
    PaginationInfo,
    Token,
    TokenRequest,
    TokenResponse,
    User,
)
from ner_router import router as ner_router
from keywords_router import router as keywords_router


logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

fake_items_db: List[Item] = []
fake_files_db: Dict[int, FileInfo] = {}
file_storage: Dict[int, bytes] = {}

startup_time = time.time()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting up REST API server...")
    for i in range(1, 11):
        item = Item(
            id=i,
            name=f"Sample Item {i}",
            description=f"This is a sample item #{i} for demonstration",
            category="general",
            status="active",
            tags=[f"tag{i}", "sample"],
            metadata={"sample": True, "index": i},
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        fake_items_db.append(item)
    logger.info(f"Initialized {len(fake_items_db)} sample items")
    yield
    logger.info("Shutting down REST API server...")


app = FastAPI(
    title="ElasticStack NLP Lab REST API",
    description="A comprehensive REST API demonstrating best practices with NLP and Elasticsearch functionality",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["*"])


@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc):
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            message=exc.detail,
            error_code=f"HTTP_{exc.status_code}",
        ).dict(),
    )


@app.exception_handler(Exception)
async def general_exception_handler(request, exc):
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(
            message="Internal server error",
            error_code="INTERNAL_ERROR",
        ).dict(),
    )


@app.get("/api/health", response_model=HealthResponse, tags=["Health"])
async def health_check():
    """Health check endpoint to verify API status"""
    uptime = time.time() - startup_time
    return HealthResponse(status="healthy", uptime_seconds=uptime, message="API is running normally")


@app.post("/api/auth/token", response_model=TokenResponse, tags=["Authentication"])
async def login(token_request: TokenRequest):
    """Authenticate user and return JWT token"""
    user_data = fake_users_db.get(token_request.username)
    if not user_data or not pwd_context.verify(token_request.password, user_data["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token(
        data={"sub": token_request.username},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return TokenResponse(
        data=Token(access_token=access_token, expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60),
        message="Authentication successful",
    )


@app.get("/api/auth/me", response_model=User, tags=["Authentication"])
async def get_current_user_info(current_user: User = Depends(get_current_user)):
    """Get current authenticated user information"""
    return current_user


@app.get("/api/items", response_model=ItemListResponse, tags=["Items"])
async def get_items(
    page: int = 1,
    page_size: int = 10,
    category: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    current_user: User = Depends(get_current_user),
):
    """Get paginated list of items with optional filtering"""
    filtered_items = fake_items_db.copy()
    if category:
        filtered_items = [it for it in filtered_items if it.category == category]
    if status:
        filtered_items = [it for it in filtered_items if it.status == status]
    if search:
        s = search.lower()
        filtered_items = [
            it for it in filtered_items
            if s in it.name.lower() or (it.description and s in it.description.lower())
        ]
    total_items = len(filtered_items)
    total_pages = (total_items + page_size - 1) // page_size
    start_idx = (page - 1) * page_size
    items_page = filtered_items[start_idx:start_idx + page_size]
    pagination = PaginationInfo(
        page=page,
        page_size=page_size,
        total_items=total_items,
        total_pages=total_pages,
        has_next=page < total_pages,
        has_previous=page > 1,
    )
    return ItemListResponse(data=items_page, pagination=pagination, message=f"Retrieved {len(items_page)} items")


@app.get("/api/items/{item_id}", response_model=ItemResponse, tags=["Items"])
async def get_item(item_id: int, current_user: User = Depends(get_current_user)):
    """Get a specific item by ID"""
    item = next((it for it in fake_items_db if it.id == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return ItemResponse(data=item, message=f"Retrieved item {item_id}")


@app.post("/api/items", response_model=ItemResponse, status_code=201, tags=["Items"])
async def create_item(item_data: ItemCreate, current_user: User = Depends(get_current_user)):
    """Create a new item"""
    new_id = max([it.id for it in fake_items_db]) + 1 if fake_items_db else 1
    new_item = Item(
        id=new_id,
        **item_data.dict(),
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    fake_items_db.append(new_item)
    return ItemResponse(data=new_item, message=f"Item {new_id} created successfully")


@app.put("/api/items/{item_id}", response_model=ItemResponse, tags=["Items"])
async def update_item(item_id: int, item_update: ItemUpdate, current_user: User = Depends(get_current_user)):
    """Update an existing item"""
    item_index = next((i for i, it in enumerate(fake_items_db) if it.id == item_id), None)
    if item_index is None:
        raise HTTPException(status_code=404, detail="Item not found")
    existing_item = fake_items_db[item_index]
    for field, value in item_update.dict(exclude_unset=True).items():
        setattr(existing_item, field, value)
    existing_item.updated_at = datetime.now(timezone.utc)
    fake_items_db[item_index] = existing_item
    return ItemResponse(data=existing_item, message=f"Item {item_id} updated successfully")


@app.delete("/api/items/{item_id}", response_model=BaseResponse, tags=["Items"])
async def delete_item(item_id: int, current_user: User = Depends(get_current_user)):
    """Delete an item"""
    item_index = next((i for i, it in enumerate(fake_items_db) if it.id == item_id), None)
    if item_index is None:
        raise HTTPException(status_code=404, detail="Item not found")
    deleted_item = fake_items_db.pop(item_index)
    return BaseResponse(message=f"Item {item_id} '{deleted_item.name}' deleted successfully")


@app.post("/api/upload", response_model=FileUploadResponse, tags=["Files"])
async def upload_file(
    file: UploadFile = File(...),
    description: Optional[str] = None,
    current_user: User = Depends(get_current_user),
):
    """Upload a file and return file information"""
    content = await file.read()
    file_id = max(fake_files_db.keys()) + 1 if fake_files_db else 1
    file_info = FileInfo(
        id=file_id,
        filename=file.filename or "unknown",
        content_type=file.content_type or "application/octet-stream",
        size=len(content),
        description=description,
        upload_date=datetime.now(timezone.utc),
        download_count=0,
    )
    fake_files_db[file_id] = file_info
    file_storage[file_id] = content
    return FileUploadResponse(data=file_info, message=f"File '{file.filename}' uploaded successfully")


@app.get("/api/download/{file_id}", tags=["Files"])
async def download_file(file_id: int, current_user: User = Depends(get_current_user)):
    """Download a file by ID (returns octet-stream)"""
    if file_id not in fake_files_db:
        raise HTTPException(status_code=404, detail="File not found")
    file_info = fake_files_db[file_id]
    file_content = file_storage.get(file_id)
    if not file_content:
        raise HTTPException(status_code=404, detail="File content not found")
    file_info.download_count += 1
    fake_files_db[file_id] = file_info
    return StreamingResponse(
        io.BytesIO(file_content),
        media_type=file_info.content_type,
        headers={
            "Content-Disposition": f"attachment; filename={file_info.filename}",
            "Content-Length": str(file_info.size),
        },
    )


@app.get("/api/files", response_model=List[FileInfo], tags=["Files"])
async def list_files(current_user: User = Depends(get_current_user)):
    """List all uploaded files"""
    return list(fake_files_db.values())


# Per-subtheme routers
app.include_router(ner_router)
app.include_router(keywords_router)


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    openapi_schema = get_openapi(
        title="ElasticStack NLP Lab REST API",
        version="1.0.0",
        description="""
        A comprehensive REST API demonstrating best practices with NLP and Elasticsearch functionality.

        ## Authentication
        This API uses JWT (JSON Web Tokens) for authentication.
        - Use `/api/auth/token` endpoint to get a token
        - Include the token in the Authorization header: `Bearer <token>`

        ## Features
        - **CRUD Operations**: Complete Create, Read, Update, Delete operations for items
        - **File Handling**: Upload and download files with proper content-type handling
        - **NLP Processing**: Named Entity Recognition and Keyword Extraction (enrichment family)
        - **Authentication**: JWT-based security
        - **Pagination**: Efficient data pagination
        - **Error Handling**: Structured error responses
        - **OpenAPI**: Auto-generated documentation

        ## Default Credentials
        - Username: `admin`
        - Password: `admin123`
        """,
        routes=app.routes,
    )
    openapi_schema["info"]["x-logo"] = {
        "url": "https://fastapi.tiangolo.com/img/logo-margin/logo-teal.png"
    }
    app.openapi_schema = openapi_schema
    return app.openapi_schema


app.openapi = custom_openapi


if __name__ == "__main__":
    uvicorn.run("rest_api:app", host="0.0.0.0", port=8002, reload=True, log_level="info")
